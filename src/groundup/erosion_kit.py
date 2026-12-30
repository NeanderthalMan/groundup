#!/usr/bin/env python3
"""Landscape evolution for the site scenes' ground.

ETOPO 2022 at 15 arc-seconds resolves nothing under ~450 m, so every site plan generates its own
detail below that (``site_scene_kit.DemGround.provenance``). Until now that detail was drawn by
hand: sines, smoothsteps and a river cut. This module grows it instead, with a landscape-evolution
model run on the scene's own ground:

    1. sample the scene's ground (the DEM plus the plan's relief) on a regular grid
    2. roughen it with band-limited noise under the DEM's cut-off, the seed of the drainage net
    3. evolve it: stream-power channel incision (Braun & Willett 2013) plus hillslope diffusion,
       or, on the Landlab engine, SPACE's coupled bedrock/sediment erosion and deposition
       (Shobe et al. 2017) with soil production and depth-dependent creep
    4. each step, pull the large shapes back toward the input (spectral nudging, the same
       idea as nudging a regional climate model to its driving field), so ETOPO keeps every
       wavelength above the cut-off and the model only writes what ETOPO cannot see
    5. hold the plan's locked ground (canon heights, footprints, the vale floor) at the input
    6. optionally finish with a droplet pass (hydraulic particles, Beyer 2015) for gullies
       finer than the model's grid resolves

and returns the evolved height plus the masks the fill and a later ecosystem layer read:
drainage area, channels, cumulative incision and deposition, slope, scree, curvature,
topographic wetness (Beven & Kirkby 1979) and, on Landlab, soil depth.

Engines: ``fastscape`` (fastscapelib, C++; fast), ``landlab`` (Landlab components; slower,
carries sediment and soil) and ``native`` (this file, numpy only: D8 plus the implicit
stream-power solve and explicit diffusion; small grids, the selftest and any host without the
other two). Each step of every engine reports incision (>= 0) and the diffusion change
(signed), so the masks mean the same whichever engine made them.

numpy is needed here (unlike site_scene_kit). The scene side reads results through
``ErodedField``, which is plain Python, so a scene's spec still builds without numpy.

Arrays are [row, col] = [y, x]: x = x0 + col*step, y = y0 + row*step, in whatever metre frame the
caller samples (the plan's u, v for the first site). Heights are metres above the period's sea.
"""
import array
import hashlib
import json
import math
import os

try:
    import numpy as np
except ImportError:          # ErodedField (the scene-side reader) needs no numpy
    np = None

KIT_VERSION = 1

CITATIONS = {
    "braun2013": "Braun & Willett 2013, A very efficient O(n), implicit and parallel method to solve the "
                 "stream power equation governing fluvial incision and landscape evolution, "
                 "Geomorphology 180-181:170-179, doi:10.1016/j.geomorph.2012.10.008",
    "fastscapelib": "fastscapelib (Bovy et al.), https://github.com/fastscape-lem/fastscapelib",
    "hobley2017": "Hobley et al. 2017, Creative computing with Landlab, Earth Surf. Dynam. 5:21-46, "
                  "doi:10.5194/esurf-5-21-2017",
    "barnhart2020": "Barnhart et al. 2020, Short communication: Landlab v2.0, Earth Surf. Dynam. 8:379-397, "
                    "doi:10.5194/esurf-8-379-2020",
    "shobe2017": "Shobe, Tucker & Barnhart 2017, The SPACE 1.0 model, Geosci. Model Dev. 10:4577-4604, "
                 "doi:10.5194/gmd-10-4577-2017",
    "perron2009": "Perron, Kirchner & Dietrich 2009, Formation of evenly spaced ridges and valleys, "
                  "Nature 460:502-505, doi:10.1038/nature08174",
    "beven1979": "Beven & Kirkby 1979, A physically based, variable contributing area model of basin "
                 "hydrology, Hydrol. Sci. Bull. 24:43-69, doi:10.1080/02626667909491834",
    "beyer2015": "Beyer 2015, Implementation of a method for hydraulic erosion (BSc thesis, TU Munich)",
}

DEFAULTS = {
    # Tuned on the first site (a Black Sea upland vale), 2026-12-25: 60 kyr at kd 0.004 left the seed noise
    # unrelaxed; K 4e-6 left the escarpment a comb of parallel one-cell rills (too weak for
    # channels to compete); K 6e-5 ran away (100+ m of lake fill). K 2e-5 with kd 0.02 gives
    # branching gully systems with spurs, valley spacing ~150-300 m, and drift ~0.16 m rms.
    "years": 300000.0,       # model years; the nudge keeps the large shapes, so this sets texture, not relief
    "dt": 1000.0,            # years a step
    "k": 2e-5,               # stream-power erodibility, m^(1-2m)/yr (A in m^2)
    "m": 0.45,               # area exponent (concavity m/n ~ 0.45)
    "n": 1.0,                # slope exponent
    "kd": 0.02,              # hillslope diffusivity, m^2/yr (soil creep; 1e-3..5e-2 in the literature)
    "uplift": 0.0,           # m/yr, uniform; the nudge stands in for it by default
    "noise_m": 3.0,          # rms of the seed roughness, metres
    "noise_lo_m": 0.0,       # shortest wavelength of the seed (0: two grid steps)
    # ETOPO 15s samples every ~460 m, so by Nyquist it describes nothing shorter than ~920 m:
    # between 450 and 900 m the input is the bilinear interpolation's facets and creases, which
    # channels would otherwise follow as straight diagonal valleys. The nudge holds what is longer
    # than this; the DEM part of the input is de-faceted below it before the run.
    "cutoff_m": 900.0,
    "defacet_m": 900.0,      # low-pass applied to the DEM part of the input (0: none)
    "nudge": 0.25,           # fraction of the large-scale misfit removed each step
    "channel_area_m2": 4e4,  # drainage area where a channel begins (the channel mask's threshold)
    "scree_deg": 33.0,       # angle of repose for dry loose rock, ~30-35 degrees
    "seed": 1,
    # Closed depressions left at the end (a plan ridge damming a valley the DEM drains through,
    # as at the first site) fill to their spill level as flat sediment floors: what 300 kyr does to
    # a basin with no outlet. Locked cells are left as drawn. 0 leaves them as pits.
    "fill_pits": 1,
    # Flow is routed each step on the surface plus white noise of this rms (metres), new every
    # step: storm-to-storm variability in where water runs. Without it D8 locks rills on a
    # smooth uniform slope to the grid rows (a comb of parallel one-cell gullies).
    "route_jitter_m": 0.5,
    # fastscape only: "multi" splits each cell's flow among its downhill neighbours by slope^p
    # (Quinn et al. 1991; Freeman 1991), after the sink resolver, which takes away the grid's
    # preferred directions; "single" is D8 steepest descent. On the first site's escarpment, which
    # faces along a grid axis, D8 left a comb of straight parallel gullies that neither more creep
    # nor 2 m of routing jitter broke; "multi" gave wider gullies that curve and fan.
    "router": "multi", "mfd_p": 1.1,
    # the riparian mask: valley bottoms with a real catchment, wet, and concave across (1/m).
    # The filled basin and a rim of rim_cells round it are left out: where its flat floor meets
    # the slopes the break is concave and multiple-flow area pools along it, which drew the
    # basin's outline as a stream in the first render.
    "riparian_m2": 1.5e5, "riparian_wet": 13.0, "riparian_concave": 5e-4, "riparian_rim_cells": 2,
    "riparian_min_cells": 6,     # shorter pieces read as dashes, not streams
    # Lithology (differential erosion): a seeded stack of beds, hard or soft, gently dipping and
    # warped. The bed at the surface sets erodibility and creep each step, so a valley cutting
    # down into a hard bed slows and leaves it standing as a ledge, bench or outcrop, and soft
    # beds wear back between. GENERATED: nothing a caller supplies names the rock under a place.
    "strata": 1,                 # 0: uniform rock, as before
    "strata_thick_m": 9.0,       # mean bed thickness (lognormal)
    "strata_hard_frac": 0.25,    # share of beds that are hard
    "strata_crumbly_frac": 0.25,  # and crumbly (jointed, shedding scree); the rest soft
    "granite_frac": 0.18,        # share of the ground over granite stocks (vertical contacts)
    "granite_lambda_m": 2500.0,  # the stocks' size scale
    # A first 10 m run without joints made cliffs on 0.12% of the ground: the first site's relief
    # is gentle, and plain hard rock rarely gets the height to stand as a wall. Jointing gives
    # granite tors on modest relief, the way granite country looks.
    "joint_m": 60.0,             # the granite's joint-block spacing
    "core_share": 0.38,          # the fresh core's radius, a share of the spacing; the rest is grus
    "debris_cover_m": 0.5,       # debris this thick buries the rock: it erodes and rests as loose ground
    "failure_iters": 3,          # slope-failure passes a step
    "rock": None,                # a preset's overrides of ROCK_TYPES: {type name: {field: value}}
    "strata_drape": 0.0,         # 1: beds run parallel to the smoothed starting ground (a volcano's flows)
    "drape_lambda_m": 400.0,     # how smooth the ground the beds drape over
    # the sea (formations on a coast): cells within wave_band_m above sea_m next to the sea are
    # cut back wave_cut_rate m/yr, leaving a platform; slope failure raises the cliff behind it
    "sea_m": 0.0, "wave_cut_rate": 0.0, "wave_band_m": 6.0,
    # karst: collapse dolines (cenotes), flat-floored with near-vertical walls, kept open
    "sinkholes_per_km2": 0.0, "sinkhole_r_m": (12.0, 40.0), "sinkhole_depth_m": (8.0, 25.0),
    # glaciated ground: streamlined relief along the ice flow (whalebacks, roches moutonnees)
    # and erratics, the boulders the ice dropped (a mask; the scene places them)
    "ice_relief_m": 0.0, "ice_flow_az_deg": 160.0, "ice_stretch": 2.5, "erratics_per_km2": 0.0,
    "ice_lo_m": 120.0, "ice_hi_m": 1200.0,   # whalebacks run 100-500 m; 40 m gave a field of streaks
    # ── the formation processes below are all off by default: each is real change the ground
    # only shows at certain places, and each is turned on by its preset (PRESETS below).
    # River terraces: a base level that moves. base_levels is a list of (model years, metres
    # above sea_m); the river's graded surface is that level plus base_grad times the distance
    # from the outlet (the ground under sea_m at the start). When it rises the valley floor
    # aggrades to it; when it falls the channel cuts down and the old floodplain is left as a
    # terrace. Only ground within terrace_band_m of that surface reacts: a channel high on a
    # hillside is the stream-power engine's, and would otherwise be trenched to the sea.
    "base_levels": None, "base_grad": 0.004, "aggrade_rate": 0.004, "incise_rate": 0.003,
    "floodplain_m": 400.0, "incise_width_m": 60.0, "terrace_band_m": 30.0, "terrace_deg": 4.0,
    "terrace_every": 5,          # steps between re-routing the channels the valley follows
    # Coral reef: growth upward through the lit band below the sea, fastest where open deep water
    # is near (the exposed edge: the opposite of wave_cut), capped reef_crest_m under the sea.
    # The rim outgrows the water behind it, which is left as a lagoon.
    "reef_rate": 0.0, "reef_depth_m": 25.0, "reef_crest_m": 0.5, "reef_exposure_m": 300.0,
    # Coastal dunes: a ridge field drawn on the ground behind the beach (dune_zone_m deep, under
    # dune_zone_h_m): transverse ridges dune_lambda_m apart across the wind (dune_wind_az_deg is
    # where it blows TO, clockwise from +y), dune_h_m high, lee at dune_lee_deg, crests warped by
    # dune_warp wavelengths and broken where seeded supply is thin; and beach_ridges shore-parallel
    # ridges next to the sea. Drawn, not simulated: a Werner slab model leaked its sand off the
    # downwind edge and stayed speckle at any iteration count a run could afford.
    # Laid after the erosion: dunes are a few centuries' work, short beside it.
    "dune_h_m": 0.0, "dune_zone_m": 700.0, "dune_zone_h_m": 15.0, "dune_wind_az_deg": 90.0,
    "dune_lambda_m": 180.0, "dune_lee_deg": 30.0, "dune_warp": 0.3, "dune_break": 0.4,
    "beach_ridges": 0, "beach_ridge_m": 60.0, "beach_ridge_h_m": 2.0,
    # Till plain and drumlins: what ice LAYS DOWN, the opposite of ice_relief's scour. A till
    # sheet till_m thick that fills the hollows (till_fill of the way to the till_lambda_m
    # smoothed ground), and drumlins: positive-only streamlined hills, drumlin_stretch times as
    # long as wide along ice_flow_az_deg, drumlin_h_m high. Laid before the erosion and held as
    # real change by the nudge.
    "till_m": 0.0, "till_fill": 0.7, "till_lambda_m": 500.0,
    "drumlin_h_m": 0.0, "drumlin_stretch": 3.0, "drumlin_lo_m": 100.0, "drumlin_hi_m": 700.0,
    "drumlin_thr": 1.0,
    # Caldera or crater: a stamp, not erosion. A rim at caldera_r_m round caldera_xy_m (None:
    # the summit), a flat floor caldera_depth_m under the rim over caldera_floor_share of the
    # radius (0 gives a bowl: a crater), rim raised caldera_rim_m. Stamped before the run, so
    # the walls fail and gully; its floor is kept out of fill_pits, and the lake mask is what
    # would pond in it.
    "caldera_r_m": 0.0, "caldera_xy_m": None, "caldera_depth_m": 120.0, "caldera_floor_share": 0.65,
    "caldera_rim_m": 15.0,
    # Lava tubes: the tube is underground and the heightmap cannot hold it. What shows is a line
    # of collapse skylights down the flank where the roof fell in, which this marks and carves;
    # the tube's path is a mask (lava_tube) for whatever builds the cave itself.
    "lava_tubes": 0, "tube_skylight_m": 250.0, "skylight_r_m": (5.0, 14.0), "skylight_depth_m": (4.0, 10.0),
    "rockfall": 1.0,             # scales every rock type's fall rate (0: no rockfall)
    "rockfall_deg": 24.0,        # a bare face this steep sheds debris (28 at 20 m left almost no talus)
    "cliff_deg": 45.0,           # the cliff mask: rock (not debris) at least this steep
    "talus_min_m": 0.3,          # the talus masks: at least this much fallen debris
    "strata_dip_deg": 1.5, "strata_dip_az_deg": 30.0,
    "strata_warp_m": 6.0,        # rms warping of the beds (wavelengths 600 m-3 km)
    "patch_m": 0.12,             # lateral variation in hardness within a bed (rms share)
    # A soil and loess mantle covers rock on gentle ground and creeps the same over hard or soft:
    # the rock's hardness acts in full only once the slope strips the mantle. First run without
    # this: hard flats kept their seed roughness as lumps (creep too low) and read as rock.
    "mantle_deg": 3.0, "mantle_over_deg": 10.0,   # no effect below 3 deg, full by 13 deg
    "rock_slope_deg": 16.0,      # hard rock shows bare above this slope,
    "rock_convex": 2e-4,         # or where the ground is this convex (1/m) on at least
    "rock_convex_slope_deg": 8.0,  # this slope, soil being thin there
    "crag_m": 1.6, "crag_lambda_m": 120.0,      # ridged roughness on exposed rock (0: none)
    # Landlab SPACE
    "k_sed": 6e-6, "k_br": 2e-6, "f_fine": 0.2, "phi": 0.3, "h_star": 0.5, "v_s": 1.0,
    "soil0_m": 0.5, "soil_prod": 2e-4, "soil_decay_m": 0.5, "soil_trans_m": 0.3,
    # droplets (0 = no droplet pass)
    "droplets": 0, "drop_inertia": 0.05, "drop_capacity": 4.0, "drop_erode": 0.3,
    "drop_deposit": 0.3, "drop_evap": 0.02, "drop_steps": 64, "drop_scale_m": 0.35,
}


# ── formation presets ───────────────────────────────────────────────────────────────────
# Each is a named set of DEFAULTS overrides for one kind of ground, with the sites that stand on
# it. "base" inherits another preset; the user's own --set values go on top. All of it is
# GENERATED: a caller names the landform at a place, never the rock sequence under it.

PRESETS = {
    "pontic_tuff": {
        "desc": "soft tuff with welded and crumbly beds, cut by jointed granite stocks: benches, "
                "rimrock, tors and block fields on gentle hill country",
        "sites": ["Anatolian welded-tuff uplands (the Cappadocia type): soft pale tuff under resistant rimrock"],
        "params": {}},
    "granite_tors": {
        "desc": "granite country: the weathering front leaves fresh cores as tors and domes, "
                "the grus between washes out, block fields below",
        "sites": ["any granite upland with tors (the Dartmoor type)"],
        "params": {"granite_frac": 0.65, "strata_hard_frac": 0.15, "strata_crumbly_frac": 0.15}},
    "glaciated_granite": {
        "desc": "ice-scoured granite a few thousand years after the ice left: whalebacks and "
                "roches moutonnees streamlined along the flow, thin soil, ponds in the rock "
                "hollows, erratics; almost no fluvial dissection yet",
        "sites": ["a granite coast a few thousand years after the ice left it (the Gulf of Maine)"],
        "params": {"years": 4000.0, "dt": 200.0, "granite_frac": 0.95, "core_share": 0.62,
                   "joint_m": 35.0, "ice_relief_m": 4.0, "ice_flow_az_deg": 160.0,
                   "erratics_per_km2": 12.0, "fill_pits": 0, "noise_m": 0.6, "rockfall": 0.3}},
    "granite_coast": {
        "base": "glaciated_granite",
        "desc": "the same, at the sea: low granite cliffs and a narrow wave-cut bench",
        "sites": ["a young granite cove and headland soon after deglaciation (the Gulf of Maine)"],
        "params": {"wave_cut_rate": 0.002, "wave_band_m": 5.0}},
    "basalt_caprock": {
        "desc": "thick flat-lying lava flows over softer beds: columnar rimrock cliffs, mesas "
                "and benches, coarse block talus",
        "sites": ["the basalt cliff over the Chignecto narrows (Bay of Fundy)",
                  "lava plateaus on a volcanic Atlantic island"],
        "params": {"granite_frac": 0.0, "strata_thick_m": 22.0, "strata_hard_frac": 0.45,
                   "strata_crumbly_frac": 0.0, "strata_dip_deg": 0.4, "strata_warp_m": 3.0,
                   "rock": {"hard bed": {"sc_deg": 84.0, "fall": 3e-5, "k": 0.08}}}},
    "basalt_sea_cliffs": {
        "base": "basalt_caprock",
        "desc": "the same, at the sea: sheer columnar cliffs over a boulder beach",
        "sites": ["the Fundy shore",
                  "a volcanic island's outer bay, where the coast turns to cliff"],
        "params": {"wave_cut_rate": 0.0012}},
    "stratovolcano": {
        "desc": "a young volcano's flank: lava and ash beds draped parallel to the slope, radial "
                "barrancos, hard flows standing as ledges; little time to erode",
        "sites": ["a young ~2,400 m Atlantic island volcano (the Pico, Azores, type)",
                  "a tropical island's volcanic peaks"],
        "params": {"granite_frac": 0.0, "strata_drape": 1.0, "strata_thick_m": 6.0,
                   "strata_hard_frac": 0.4, "strata_crumbly_frac": 0.15, "strata_dip_deg": 0.0,
                   "years": 120000.0, "k": 3e-5}},
    "volcanic_coast": {
        "base": "stratovolcano",
        "desc": "the same, at the sea: high cliffs cut into the flank, a wide platform",
        "sites": ["sea-cliffs cut into a volcanic island's flank"],
        "params": {"wave_cut_rate": 0.0015}},
    "limestone_plateau": {
        "desc": "flat-lying limestone over marl in a dry climate: a stepped escarpment, benches, "
                "steep dry wadis cut by rare floods; little creep",
        "sites": ["the Giza plateau, 40-60 m over the Nile",
                  "the Mediterranean limestone islands"],
        "params": {"granite_frac": 0.0, "strata_thick_m": 12.0, "strata_hard_frac": 0.5,
                   "strata_crumbly_frac": 0.2, "strata_dip_deg": 0.3, "kd": 0.006, "k": 2.5e-5,
                   "rockfall": 0.5}},
    "karst_plain": {
        "desc": "a low limestone plain: rain sinks rather than runs, so almost no valleys; "
                "collapse dolines (cenotes) with sheer walls; thin red soil",
        "sites": ["the Yucatan karst and its cenotes",
                  "a karst hinterland behind a Yucatan Channel harbour"],
        "params": {"granite_frac": 0.0, "strata_hard_frac": 0.85, "strata_crumbly_frac": 0.0,
                   "strata_thick_m": 20.0, "k": 3e-6, "kd": 0.004, "sinkholes_per_km2": 1.2,
                   "fill_pits": 0, "noise_m": 1.0, "rock": {"hard bed": {"sc_deg": 85.0}}}},
    "loess_steppe": {
        "desc": "wind-laid silt over the steppe: a smooth tableland, gullies (balkas) cut sharp "
                "into its edges; no rock at the surface",
        "sites": ["the loess steppe round a Black Sea upland vale"],
        "params": {"strata": 0, "kd": 0.05, "k": 3e-5, "noise_m": 1.5}},
    "river_terraces": {
        "desc": "a river valley whose base level rose and fell with the climate: flat floodplain "
                "fill at the river, older fills left as terraces stepping up the valley sides",
        "sites": ["the Nile below Giza, with the plateau ~40-60 m above the floodplain",
                  "an upland vale's river"],
        # Two highstands and two cuts over 120 kyr: the levels are a shape, not a sea-level curve,
        # chosen so each fill outlasts the next cut by a few metres and shows as a step
        "params": {"years": 120000.0, "base_levels": [(0, 0.0), (25000, 22.0), (50000, 6.0),
                                                       (80000, 14.0), (120000, 0.0)],
                   "strata": 0, "kd": 0.01}},
    "reef_lagoon": {
        "desc": "a fringing reef grown up to just under the sea on the exposed edge of the shelf, "
                "a sheltered lagoon behind it; the land behind barely touched",
        "sites": ["a tropical island's reef ~1.6 km out, with a long reach of flats inside it"],
        # 10 kyr of growth at up to 4 mm/yr: the exposed edge reaches the cap, the back-reef
        # at a tenth of that rate stays metres deep
        "params": {"years": 10000.0, "dt": 100.0, "reef_rate": 0.004, "strata": 0, "noise_m": 1.0}},
    "coastal_dunes": {
        "desc": "beach ridges along the shore and, behind them, transverse dune ridges across an "
                "onshore wind with slip faces to leeward",
        "sites": ["a barrier spit of dunes across an Atlantic inlet (the Bay of Cadiz type)",
                  "the Sundaland shores"],
        "params": {"years": 20000.0, "strata": 0, "dune_h_m": 8.0, "dune_wind_az_deg": 90.0, "dune_zone_m": 1000.0, "dune_zone_h_m": 35.0,
                   "beach_ridges": 4, "noise_m": 1.0}},
    "till_drumlins": {
        "desc": "a till plain the ice laid down as it melted off: hollows filled, the ground "
                "smoothed, drumlins drawn out along the ice flow, almost no valleys yet",
        "sites": ["Doggerland and the drumlin fields of the British Isles"],
        "params": {"years": 4000.0, "dt": 200.0, "strata": 0, "till_m": 3.0, "drumlin_h_m": 12.0,
                   "ice_flow_az_deg": 160.0, "fill_pits": 0, "noise_m": 0.6, "erratics_per_km2": 4.0}},
    "caldera": {
        "base": "stratovolcano",
        "desc": "a volcano whose summit collapsed: a ring wall, a flat floor, a lake in it, the "
                "walls failing and gullied; caldera_floor_share=0 gives a bowl crater",
        "sites": ["any summit caldera or crater: a stamp, not grown"],
        "params": {"caldera_r_m": 700.0, "caldera_depth_m": 90.0, "years": 30000.0}},
    "lava_tubes": {
        "base": "stratovolcano",
        "desc": "lava tubes down a young flank, shown as lines of collapse skylights; the tubes "
                "themselves are underground, a mask for the scene to build",
        "sites": ["spring galleries in a volcanic island's lava tubes",
                  "ice caves in the lava of a cold volcanic coast"],
        "params": {"lava_tubes": 4}},
}


def preset_params(name):
    """The merged DEFAULTS overrides of a preset, its bases first."""
    if name not in PRESETS:
        raise KeyError("no preset %r (have: %s)" % (name, ", ".join(sorted(PRESETS))))
    pr = PRESETS[name]
    out = preset_params(pr["base"]) if pr.get("base") else {}
    for k, v in pr["params"].items():
        if k == "rock" and out.get("rock"):
            merged = {t: dict(f) for t, f in out["rock"].items()}
            for t, f in v.items():
                merged.setdefault(t, {}).update(f)
            out["rock"] = merged
        else:
            out[k] = v
    return out


# ── spectral helpers ──────────────────────────────────────────────────────────────────────

def _pad(z, w):
    return np.pad(z, w, mode="reflect")


def lowpass(z, step, cutoff_m):
    """Gaussian low-pass whose response is one half at ``cutoff_m`` wavelength: what survives is
    what a grid of that resolution resolves. Reflect-padded so the edges do not wrap."""
    sigma = cutoff_m * math.sqrt(math.log(2) / 2) / math.pi          # metres
    w = min(int(3 * sigma / step) + 1, min(z.shape) - 1)
    p = _pad(z, w)
    ky = np.fft.fftfreq(p.shape[0], d=step)[:, None]
    kx = np.fft.rfftfreq(p.shape[1], d=step)[None, :]
    H = np.exp(-2 * (math.pi * sigma) ** 2 * (kx * kx + ky * ky))
    out = np.fft.irfft2(np.fft.rfft2(p) * H, s=p.shape)
    return out[w:-w, w:-w] if w else out


def band_noise(shape, step, seed, lo_m, hi_m, beta=2.0):
    """Unit-rms noise with a power-law spectrum (P ~ k^-beta, natural terrain is ~2) kept to
    wavelengths in [lo_m, hi_m]. Deterministic for a seed."""
    rng = np.random.default_rng(seed)
    ky = np.fft.fftfreq(shape[0], d=step)[:, None]
    kx = np.fft.rfftfreq(shape[1], d=step)[None, :]
    k = np.sqrt(kx * kx + ky * ky)
    k[0, 0] = 1.0
    amp = k ** (-beta / 2.0)
    lo_k, hi_k = 1.0 / hi_m, 1.0 / max(lo_m, 2 * step)
    amp *= (k >= lo_k) & (k <= hi_k)
    spec = amp * (rng.standard_normal(amp.shape) + 1j * rng.standard_normal(amp.shape))
    out = np.fft.irfft2(spec, s=shape)
    sd = out.std()
    return out / sd if sd > 0 else out


# ── lithology: hard and soft beds ─────────────────────────────────────────────────────────

# Rock types. Each has a hardness (what the masks and the K/kd scaling read), its
# erodibility and creep as shares of soft rock's, and the steepest slope it holds (degrees):
# loose soil and soft tuff fail past ~32 deg; crumbly jointed rock stands ~40 deg and sheds fine
# scree; a hard bed ~60 deg; massive granite near vertical, failing by exfoliation into blocks.
SOFT, CRUMBLY, HARD, GRANITE = 0, 1, 2, 3
ROCK_TYPES = {
    SOFT: {"name": "soft", "hardness": 0.1, "k": 1.0, "kd": 1.0, "sc_deg": 32.0, "fall": 0.0},
    CRUMBLY: {"name": "crumbly", "hardness": 0.55, "k": 0.45, "kd": 1.3, "sc_deg": 40.0, "fall": 8e-5},
    HARD: {"name": "hard bed", "hardness": 0.85, "k": 0.12, "kd": 0.03, "sc_deg": 60.0, "fall": 2e-5},
    GRANITE: {"name": "granite", "hardness": 1.0, "k": 0.06, "kd": 0.05, "sc_deg": 78.0, "fall": 1.2e-5},
}
# Granite's kd stands for exfoliation: sheets peel parallel to the surface and round every edge,
# so tors and domes have blunt tops over steep sides. At kd 0.01 (no rounding) and k 0.04 the
# first 10 m run grew spiky cones 20-30 m high; real tors here would be 5-15 m and rounded.
# At kd 0.15 and k 0.09 they slumped into low domes; 0.05 and 0.06 sit between.
# "fall" (m/yr) is rockfall off a bare face steeper than rockfall_deg: frost-shattering on
# crumbly rock, block fall off a hard bed, exfoliation sheets off granite. It is what feeds the
# talus; slope failure alone left almost none, the relief being gentle.
def rock_table(p):
    """ROCK_TYPES with a preset's overrides (``p["rock"]``: {type name: {field: value}}), as
    arrays indexed by type: hardness, k, kd, sc_deg, fall."""
    over = p.get("rock") or {}
    rows = []
    for i in sorted(ROCK_TYPES):
        r = dict(ROCK_TYPES[i])
        r.update(over.get(r["name"], {}))
        rows.append(r)
    return {f: np.array([r[f] for r in rows]) for f in ("hardness", "k", "kd", "sc_deg", "fall")}
# Creep is a soil process: bare hard rock barely creeps and retreats by falling blocks, which is
# what keeps a cliff steep while the soft beds under it wear back. A first run with hard and
# granite creep at 25% and 12% of soft rock's rounded every edge and made no cliff at all.
DEBRIS_SC_DEG = 35.0              # talus rests at the angle of repose, whatever it lies on


def worley(shape, step, spacing, seed):
    """Distance from each cell to the nearest point of a jittered lattice of ``spacing`` metres,
    as a share of the spacing (0 at a point, ~0.7 at the farthest)."""
    rng = np.random.default_rng(seed)
    ny, nx = shape
    gy, gx = int(ny * step / spacing) + 3, int(nx * step / spacing) + 3
    jit = rng.random((gy, gx, 2))
    y, x = np.mgrid[0:ny, 0:nx] * step / spacing
    iy, ix = np.floor(y).astype(int), np.floor(x).astype(int)
    best = np.full(shape, 9.0)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cy, cx = np.clip(iy + dy, 0, gy - 1), np.clip(ix + dx, 0, gx - 1)
            py, px = cy + jit[cy, cx, 0], cx + jit[cy, cx, 1]
            best = np.minimum(best, np.hypot(y - py, x - px))
    return best


class Strata:
    """The rock under a grid. A seeded stack of beds (soft, crumbly or hard) lies on the dip's
    offset plus a smooth warp, and granite intrudes it in a few stocks whose contacts are
    vertical: ``rtype(z)`` is the rock at height ``z`` in each cell. ``hardness(z)`` reads the
    type's hardness, varied a little across the grid by a lateral patchiness."""

    def __init__(self, shape, step, p, zmin, zmax, z_init=None):
        rng = np.random.default_rng(p["seed"] + 7)
        self.table = rock_table(p)
        ny, nx = shape
        y, x = np.mgrid[0:ny, 0:nx] * step
        a = math.radians(p["strata_dip_az_deg"])
        tilt = math.tan(math.radians(p["strata_dip_deg"])) * (x * math.sin(a) + y * math.cos(a))
        warp = band_noise(shape, step, p["seed"] + 8, 600.0, 3000.0) * p["strata_warp_m"]
        self.offset = tilt + warp
        if p["strata_drape"] and z_init is not None:
            # beds laid down on the ground as it was (lava flows and ash on a volcano's flank,
            # a fan's gravels): they run parallel to the smoothed starting surface
            smooth = lowpass(np.asarray(z_init, dtype=np.float64), step, p["drape_lambda_m"])
            self.offset = self.offset - p["strata_drape"] * (smooth - smooth.min())
            zmin, zmax = zmin - (smooth.max() - smooth.min()), zmax
        lo = zmin + self.offset.min() - 200.0
        hi = zmax + self.offset.max() + 50.0
        tops, kinds = [lo], []
        ph, pc = p["strata_hard_frac"], p["strata_crumbly_frac"]
        while tops[-1] < hi:
            tops.append(tops[-1] + max(1.0, rng.lognormal(math.log(p["strata_thick_m"]), 0.5)))
            r = rng.random()
            kinds.append(HARD if r < ph else CRUMBLY if r < ph + pc else SOFT)
        self.tops = np.array(tops)
        self.kinds = np.array(kinds)
        self.patch = 1.0 + band_noise(shape, step, p["seed"] + 9, 80.0, 800.0) * p["patch_m"]
        g = band_noise(shape, step, p["seed"] + 12, 400.0, p["granite_lambda_m"])
        stock = (g > np.quantile(g, 1.0 - p["granite_frac"])) if p["granite_frac"] > 0 else np.zeros(shape, bool)
        # the weathering front: granite rots to soft grus along its joints and stays fresh in the
        # blocks between, so erosion strips the joints and leaves the cores as tors and knobs.
        # Joint blocks are a jittered lattice (Worley distance); a core is the inner share of one
        core = worley(shape, step, p["joint_m"], p["seed"] + 13) < p["core_share"]
        self.granite = stock & core
        self.grus = stock & ~core

    def rtype(self, z):
        s = z + self.offset
        i = np.clip(np.searchsorted(self.tops, s) - 1, 0, len(self.kinds) - 1)
        return np.where(self.granite, GRANITE, np.where(self.grus, SOFT, self.kinds[i]))

    def hardness(self, z):
        return np.clip(self.table["hardness"][self.rtype(z)] * self.patch, 0.0, 1.0)

    def coefs(self, z, step, p, debris):
        """Per-cell (k, kd, tan of the critical slope). Rock properties act in full once the
        slope strips the mantle (see ``effective``); cells under debris thicker than
        ``debris_cover_m`` behave as soft loose ground."""
        t = self.rtype(z)
        km, dm, sc = self.table["k"][t], self.table["kd"][t], self.table["sc_deg"][t]
        s = slope_deg(z, step)
        m = np.clip((s - p["mantle_deg"]) / p["mantle_over_deg"], 0.0, 1.0)
        m = m * m * (3 - 2 * m)
        # fresh granite cores are corestones in the grus, bare once it goes: no mantle hides them
        m = np.where(t == GRANITE, 1.0, m)
        cov = debris > p["debris_cover_m"]
        m = np.where(cov, 0.0, m)
        k = p["k"] * (1 - m + m * km)
        kd = p["kd"] * (1 - m + m * dm)
        sc = np.where(cov, DEBRIS_SC_DEG, sc)
        return k, kd, np.tan(np.radians(sc))

    def effective(self, z, step, p):
        """Hardness as erosion feels it: the bed's, times how far the slope has stripped the
        mantle (0 on gentle ground, 1 on steep)."""
        s = slope_deg(z, step)
        t = np.clip((s - p["mantle_deg"]) / p["mantle_over_deg"], 0.0, 1.0)
        return self.hardness(z) * t * t * (3 - 2 * t)


def slope_failure(z, step, tan_sc, free, iters, coarse):
    """Threshold slope failure (thermal erosion, after Musgrave et al. 1989): wherever a cell
    stands steeper than its rock holds (``tan_sc``) above a neighbour, half its largest excess
    falls, shared among the lower neighbours by their excess. ``free`` (0..1) scales what may
    move and what may receive. ``coarse`` marks donors whose debris is blocks (granite, hard
    beds) rather than scree. Returns the new z and the coarse and fine debris each cell got."""
    ny, nx = z.shape
    z = z.copy()
    got_c = np.zeros_like(z)
    got_f = np.zeros_like(z)
    dist = [step * math.hypot(dy, dx) for dy, dx in _NB]
    for _ in range(int(iters)):
        pz = np.pad(z, 1, mode="edge")
        exc = np.stack([np.maximum(z - pz[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] - tan_sc * d, 0.0)
                        for (dy, dx), d in zip(_NB, dist)])
        tot = exc.sum(0)
        move = 0.5 * exc.max(0) * free
        if not move.any():
            break
        share = exc / np.where(tot > 0, tot, 1.0)
        z -= move
        acc_c = np.zeros((ny + 2, nx + 2))
        acc_f = np.zeros((ny + 2, nx + 2))
        for k, (dy, dx) in enumerate(_NB):
            g = move * share[k]
            acc_c[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] += np.where(coarse, g, 0.0)
            acc_f[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] += np.where(coarse, 0.0, g)
        rc, rf = acc_c[1:-1, 1:-1] * free, acc_f[1:-1, 1:-1] * free
        z += rc + rf
        got_c += rc
        got_f += rf
    return z, got_c, got_f


def rockfall(z, step, rate, dt, free, coarse):
    """Debris shed off bare faces: each cell loses ``rate * dt`` metres (0 where it is not a face)
    to its lower neighbours, shared by drop. Returns z and the coarse and fine debris received."""
    ny, nx = z.shape
    move = rate * dt * free
    if not move.any():
        return z, np.zeros_like(z), np.zeros_like(z)
    pz = np.pad(z, 1, mode="edge")
    drops = np.stack([np.maximum(z - pz[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx], 0.0) / math.hypot(dy, dx)
                      for dy, dx in _NB])
    tot = drops.sum(0)
    move = np.where(tot > 0, move, 0.0)
    share = drops / np.where(tot > 0, tot, 1.0)
    acc_c = np.zeros((ny + 2, nx + 2))
    acc_f = np.zeros((ny + 2, nx + 2))
    for k, (dy, dx) in enumerate(_NB):
        g = move * share[k]
        acc_c[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] += np.where(coarse, g, 0.0)
        acc_f[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] += np.where(coarse, 0.0, g)
    rc, rf = acc_c[1:-1, 1:-1] * free, acc_f[1:-1, 1:-1] * free
    return z - move + rc + rf, rc, rf


def streamlined(shape, step, seed, az_deg, stretch, lo_m, hi_m, beta=2.0):
    """Unit-rms noise elongated ``stretch`` times along the azimuth ``az_deg`` (clockwise from
    +y): what ice leaves, whalebacks and grooves drawn out along its flow."""
    rng = np.random.default_rng(seed)
    ky = np.fft.fftfreq(shape[0], d=step)[:, None]
    kx = np.fft.rfftfreq(shape[1], d=step)[None, :]
    a = math.radians(az_deg)
    kpar = kx * math.sin(a) + ky * math.cos(a)
    kper = kx * math.cos(a) - ky * math.sin(a)
    k = np.sqrt((kpar * stretch) ** 2 + kper ** 2)
    k[0, 0] = 1.0
    amp = k ** (-beta / 2.0) * ((k >= 1.0 / hi_m) & (k <= 1.0 / max(lo_m, 2 * step)))
    out = np.fft.irfft2(amp * (rng.standard_normal(amp.shape) + 1j * rng.standard_normal(amp.shape)), s=shape)
    sd = out.std()
    return out / sd if sd > 0 else out


def wave_cut(z, step, p, dt, free):
    """Cut back the land just above the sea where it meets the sea: a platform forms at the
    sea's level and slope failure raises the cliff behind it as the foot retreats."""
    sea = z < p["sea_m"]
    q = np.pad(sea, 1).astype(np.int8)
    ny, nx = z.shape
    wet = sum(q[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx] for dy, dx in _NB)   # sea neighbours, 0..8
    band = ~sea & (wet > 0) & (z <= p["sea_m"] + p["wave_band_m"])
    # waves work hardest where the land juts into them: the cut scales with the sea neighbours,
    # and a sliver of land with the sea on most sides (a one-cell stack) goes whatever its height.
    # A first try cut every shore cell alike and left the coast speckled with one-cell islets
    rate = p["wave_cut_rate"] * dt * np.clip(wet / 3.0, 0.0, 2.0)
    cut = np.where(band, np.minimum(rate, np.maximum(z - (p["sea_m"] - 1.0), 0.0)), 0.0)
    cut = np.where(~sea & (wet >= 6), np.maximum(z - (p["sea_m"] - 1.0), 0.0), cut)
    return z - cut * free


def carve_sinkholes(z, step, p, rng, free):
    """Collapse dolines: flat floors and near-vertical walls, on free ground above the sea.
    Returns z and a mask of the holes."""
    ny, nx = z.shape
    n = int(round(p["sinkholes_per_km2"] * ny * nx * step * step / 1e6))
    mask = np.zeros(z.shape)
    if n <= 0:
        return z, mask
    ok = np.argwhere((free > 0.5) & (z > p["sea_m"] + 5.0))
    if not len(ok):
        return z, mask
    y, x = np.mgrid[0:ny, 0:nx] * step
    z = z.copy()
    for j, i in ok[rng.choice(len(ok), size=min(n, len(ok)), replace=False)]:
        R = rng.uniform(*p["sinkhole_r_m"])
        D = rng.uniform(*p["sinkhole_depth_m"])
        r = np.hypot(x - i * step, y - j * step) / R
        inside = r < 1.0
        z = z - np.where(inside, D * (1.0 - np.clip(r, 0, 1) ** 8), 0.0) * free
        mask = np.maximum(mask, inside.astype(np.float64))
    return z, mask


def erratics(z, step, p, rng, slope_d, free):
    """Cells where an erratic lies: seeded points on free ground gentle enough to hold one."""
    ny, nx = z.shape
    n = int(round(p["erratics_per_km2"] * ny * nx * step * step / 1e6))
    mask = np.zeros(z.shape)
    ok = np.argwhere((free > 0.5) & (slope_d < 15.0) & (z > p["sea_m"]))
    if n > 0 and len(ok):
        for j, i in ok[rng.choice(len(ok), size=min(n, len(ok)), replace=False)]:
            mask[j, i] = 1.0
    return mask


# ── grid helpers for the formation processes ─────────────────────────────────────────────

def _shift(a, dy, dx, fill=0.0):
    """``a`` moved by (dy, dx) cells, the cells it leaves filled with ``fill``:
    out[j, i] = a[j - dy, i - dx]."""
    out = np.full_like(a, fill)
    ny, nx = a.shape
    sy0, sy1 = max(0, -dy), ny - max(0, dy)
    sx0, sx1 = max(0, -dx), nx - max(0, dx)
    if sy1 > sy0 and sx1 > sx0:
        out[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = a[sy0:sy1, sx0:sx1]
    return out


def _dilate(m, n):
    """``m`` grown by ``n`` cells (8-connected)."""
    m = m.astype(bool)
    for _ in range(int(n)):
        g = m.copy()
        for dy, dx in _NB:
            g |= _shift(m, dy, dx, False)
        m = g
    return m


def _dist(src, step):
    """Chamfer distance (metres) from every cell to the nearest cell of ``src``; inf if none."""
    d = np.where(src, 0.0, np.inf)
    if not src.any():
        return d
    diag = step * math.sqrt(2.0)
    while True:
        old = d
        for dy, dx in _NB:
            d = np.minimum(d, _shift(d, dy, dx, np.inf) + (diag if dy and dx else step))
        if np.array_equal(d, old):
            return d


def _grow(seed, through):
    """The cells of ``through`` 8-connected to ``seed`` (seed cells count only if in it)."""
    m = seed & through
    while True:
        g = _dilate(m, 1) & through
        if np.array_equal(g, m):
            return m
        m = g


def _boxmean(a, r):
    """Mean of ``a`` over a (2r+1)-cell square, edges clamped."""
    r = int(max(1, r))
    p = np.pad(a, r, mode="edge")
    c = np.cumsum(np.cumsum(np.pad(p, ((1, 0), (1, 0))), 0), 1)
    n = 2 * r + 1
    return (c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]) / (n * n)


def _pit(z, step, xi, yj, R, D, free):
    """A flat-floored, steep-walled pit of radius R and depth D at (xi, yj) metres; returns
    z and the pit's cells."""
    ny, nx = z.shape
    y, x = np.mgrid[0:ny, 0:nx] * step
    r = np.hypot(x - xi, y - yj) / R
    inside = r < 1.0
    return z - np.where(inside, D * (1.0 - np.clip(r, 0, 1) ** 8), 0.0) * free, inside


# ── river terraces ────────────────────────────────────────────────────────────────────────

def base_level_at(sched, t):
    """The base level (metres above sea_m) at model year ``t`` from (years, level) pairs."""
    ts = [float(a) for a, _ in sched]
    ls = [float(b) for _, b in sched]
    return float(np.interp(t, ts, ls))


def valley_floor(z, step, p, R, chan, dt, free):
    """One step of a river answering a moving base level. ``R`` is the graded river surface
    (metres, per cell) and ``chan`` the channel cells. Valley floor under R and joined to a
    channel under R aggrades towards it; a channel and its banks over R, but within
    terrace_band_m of it, cut down towards it. Returns z and the change."""
    near = _dilate(chan, max(1, int(round(p["floodplain_m"] / step))))
    band = (z - R) <= p["terrace_band_m"]
    under = (z < R) & near & band & (z >= p["sea_m"])      # a river fills its valley, not the sea
    floor = _grow(chan & under, under)
    up = np.where(floor, np.minimum(p["aggrade_rate"] * dt, R - z), 0.0)
    bank = _dilate(chan, max(0, int(round(p["incise_width_m"] / (2 * step)))))
    over = bank & (z > R) & band
    down = np.where(over, np.minimum(p["incise_rate"] * dt, z - R), 0.0)
    dz = (up - down) * free
    return z + dz, dz


def outlet_distance(z, step, p):
    """Distance (metres) from each cell to the outlet: ground under sea_m, else the lowest
    edge cell."""
    src = z < p["sea_m"]
    if not src.any():
        edge = np.zeros(z.shape, bool)
        edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
        src = edge & (z <= z[edge].min())
    return _dist(src, step)


# ── coral reef ────────────────────────────────────────────────────────────────────────────

def reef_grow(z, step, p, dt, free):
    """Corals build up through the lit water, fastest near open deep water, capped
    reef_crest_m under the sea. Returns z and the growth."""
    depth = p["sea_m"] - z
    deep = depth > p["reef_depth_m"]
    expo = np.clip(_boxmean(deep.astype(np.float64), p["reef_exposure_m"] / step) * 2.5, 0.0, 1.0)
    light = np.clip(1.2 - depth / p["reef_depth_m"], 0.0, 1.0)
    room = np.maximum(depth - p["reef_crest_m"], 0.0)
    live = (depth > p["reef_crest_m"]) & ~deep
    g = np.where(live, np.minimum(p["reef_rate"] * dt * light * (0.1 + 0.9 * expo), room), 0.0) * free
    return z + g, g


def reef_masks(z, step, p, grown):
    """reef: built at least a metre and now near the surface; lagoon: water behind it, nearer
    the reef crest than open deep water."""
    depth = p["sea_m"] - z
    deep = depth > p["reef_depth_m"]
    crest = (grown >= 1.0) & (depth <= p["reef_crest_m"] + 1.5)
    water = depth > 0.0
    lagoon = water & ~deep & ~crest & (_dist(crest, step) < _dist(deep, step))
    return crest.astype(np.float64), lagoon.astype(np.float64)


# ── coastal dunes ─────────────────────────────────────────────────────────────────────────

def dunes(z, step, p, rng, free):
    """A dune field on the ground behind the beach: transverse ridges across the wind with a
    gentle stoss side and a lee at dune_lee_deg, crests warped and broken by seeded noise, and
    shore-parallel beach ridges next to the sea. Drawn, not simulated. Returns z and the sand."""
    sea = z < p["sea_m"]
    dsea = _dist(sea, step)
    zone = (~sea & (z < p["sea_m"] + p["dune_zone_h_m"]) & (dsea <= p["dune_zone_m"]) & (free > 0.5))
    sand = np.zeros(z.shape)
    if not zone.any():
        return z, sand
    ny, nx = z.shape
    y, x = np.mgrid[0:ny, 0:nx] * step
    a = math.radians(p["dune_wind_az_deg"])
    lam = p["dune_lambda_m"]
    warp = band_noise(z.shape, step, int(rng.integers(1 << 30)), 3 * lam, 15 * lam)
    phase = (x * math.sin(a) + y * math.cos(a)) / lam + p["dune_warp"] * warp
    f = phase - np.floor(phase)                       # 0 at a trough, rising downwind
    H = p["dune_h_m"]
    lee = min(0.45, H / math.tan(math.radians(p["dune_lee_deg"])) / lam)
    prof = np.where(f < 1 - lee, f / (1 - lee), (1 - f) / lee)
    # crests break into barchanoid segments where the seeded supply runs thin
    supply = band_noise(z.shape, step, int(rng.integers(1 << 30)), 2 * lam, 6 * lam)
    amp = np.clip(0.8 + supply * p["dune_break"], 0.2, 1.0)
    # the field fades in from the beach and out at its landward edge and its height limit
    t = np.clip(dsea / max(p["dune_zone_m"], step), 0, 1)
    top = np.clip((p["sea_m"] + p["dune_zone_h_m"] - z) / 3.0, 0, 1)
    env = np.clip(t * 6, 0, 1) * np.clip((1 - t) * 3, 0, 1) * top
    sand = H * prof * amp * env
    if p["beach_ridges"]:
        sp = p["beach_ridge_m"]
        ridge = p["beach_ridge_h_m"] * 0.5 * (1 - np.cos(2 * math.pi * dsea / sp))
        ridge = ridge * (dsea < p["beach_ridges"] * sp) * (dsea > 0.5 * sp)
        sand = np.maximum(sand, ridge)
    sand = np.where(zone, sand, 0.0) * free
    return z + sand, sand


# ── till plain and drumlins ───────────────────────────────────────────────────────────────

def glacial_deposit(z, step, p):
    """What ice lays down: a till sheet that fills the hollows, and drumlins. Returns the
    added height, the till's share of it and the drumlins' share."""
    till = np.zeros(z.shape)
    if p["till_m"]:
        till = p["till_m"] + p["till_fill"] * np.maximum(lowpass(z, step, p["till_lambda_m"]) - z, 0.0)
    drum = np.zeros(z.shape)
    if p["drumlin_h_m"]:
        s = streamlined(z.shape, step, p["seed"] + 17, p["ice_flow_az_deg"], p["drumlin_stretch"],
                        p["drumlin_lo_m"], p["drumlin_hi_m"])
        drum = p["drumlin_h_m"] * np.clip((s - p["drumlin_thr"]) / 1.5, 0.0, None)
    return till + drum, till, drum


# ── caldera or crater ─────────────────────────────────────────────────────────────────────

def caldera(z, step, p):
    """Stamp a caldera (or, at floor share 0, a crater). Returns the added height (negative
    inside), the floor mask and the radius mask."""
    ny, nx = z.shape
    R = p["caldera_r_m"]
    if p["caldera_xy_m"] is not None:
        cx, cy = p["caldera_xy_m"]
    else:
        j, i = np.unravel_index(np.argmax(lowpass(z, step, 2 * R)), z.shape)
        cx, cy = i * step, j * step
    y, x = np.mgrid[0:ny, 0:nx] * step
    d = np.hypot(x - cx, y - cy)
    ring = np.abs(d - R) < max(step, 0.05 * R)
    rim = float(np.median(z[ring])) if ring.any() else float(z.max())
    floor_z = rim - p["caldera_depth_m"]
    rf = R * p["caldera_floor_share"]
    t = np.clip((d - rf) / max(R - rf, step), 0.0, 1.0)
    wall = floor_z + (rim - floor_z) * t ** 3
    inside = d < R
    new = np.where(inside, np.minimum(z, wall), z)
    new = new + p["caldera_rim_m"] * np.exp(-((d - R) / (0.25 * R)) ** 2) * t   # none on the floor
    return new - z, (d < max(rf, 0.3 * R)).astype(np.float64), inside.astype(np.float64)


# ── lava tubes ────────────────────────────────────────────────────────────────────────────

def lava_tubes(z, step, p, rng, free):
    """Tubes run down the flank from high ground (steepest descent on the smoothed surface);
    their roofs have fallen in at skylights. Returns z, the tube path and the skylights."""
    ny, nx = z.shape
    tube = np.zeros(z.shape, bool)
    sky = np.zeros(z.shape, bool)
    zs = lowpass(z, step, 200.0)
    top = np.argwhere((zs >= np.quantile(zs, 0.9)) & (free > 0.5))
    if not len(top) or not p["lava_tubes"]:
        return z, tube.astype(np.float64), sky.astype(np.float64)
    z = z.copy()
    for j, i in top[rng.choice(len(top), size=min(int(p["lava_tubes"]), len(top)), replace=False)]:
        run, nxt = 0.0, p["tube_skylight_m"] * rng.uniform(0.5, 1.5)
        for _ in range(4 * (ny + nx)):
            tube[j, i] = True
            best, bj, bi = zs[j, i], j, i
            for dy, dx in _NB:
                jj, ii = j + dy, i + dx
                if 0 <= jj < ny and 0 <= ii < nx and zs[jj, ii] < best:
                    best, bj, bi = zs[jj, ii], jj, ii
            if (bj, bi) == (j, i) or z[bj, bi] < p["sea_m"]:
                break
            run += step * math.hypot(bj - j, bi - i)
            j, i = bj, bi
            if run >= nxt:
                z, hole = _pit(z, step, i * step, j * step, rng.uniform(*p["skylight_r_m"]),
                               rng.uniform(*p["skylight_depth_m"]), free)
                sky |= hole
                nxt = run + p["tube_skylight_m"] * rng.uniform(0.5, 1.5)
    return z, tube.astype(np.float64), sky.astype(np.float64)


def rock_mask(hard, slope_d, curv, p):
    """1 where hard rock shows: a hard bed at the surface on a steep slope, or on a convex
    patch of a real slope."""
    steep = slope_d >= p["rock_slope_deg"]
    knob = (curv <= -p["rock_convex"]) & (slope_d >= p["rock_convex_slope_deg"])
    return ((hard >= 0.5) & (steep | knob)).astype(np.float64)


# ── terrain attributes ────────────────────────────────────────────────────────────────────

def slope_deg(z, step):
    gy, gx = np.gradient(z, step)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def laplacian(z, step):
    p = _pad(z, 1)
    return (p[2:, 1:-1] + p[:-2, 1:-1] + p[1:-1, 2:] + p[1:-1, :-2] - 4 * z) / (step * step)


def wetness(area, slope_d, step):
    """Topographic wetness index ln(a / tan b), a = specific catchment area (A / contour width)."""
    a = np.maximum(area, step * step) / step
    t = np.tan(np.radians(np.maximum(slope_d, 0.1)))
    return np.log(a / t)


def hillshade(z, step, az=315.0, alt=45.0, exag=1.0):
    gy, gx = np.gradient(z * exag, step)
    # rows run +y (north) upward in the frame, so flip the y gradient for image space
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    a, e = math.radians(az), math.radians(alt)
    s = math.sin(e) * np.cos(slope) + math.cos(e) * np.sin(slope) * np.cos(a - aspect)
    return np.clip(s, 0, 1)


# ── the native engine: D8, implicit stream power, explicit diffusion ──────────────────────

_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


class NativeEngine:
    """numpy only. D8 steepest descent, local minima kept as their own outlets (lakes), the
    O(n) implicit stream-power solve of Braun & Willett 2013 for n = 1, and FTCS diffusion with
    as many sub-steps as stability needs. Fixed edges. Small grids: the stack is a Python loop."""

    name = "native"

    def __init__(self, shape, step, p):
        if p["n"] != 1.0:
            raise ValueError("the native engine solves n = 1 only")
        self.shape, self.step, self.p = shape, step, p
        ny, nx = shape
        self.N = ny * nx
        idx = np.arange(self.N).reshape(shape)
        self.edge = np.zeros(shape, bool)
        self.edge[0, :] = self.edge[-1, :] = self.edge[:, 0] = self.edge[:, -1] = True
        self.idx = idx

    @staticmethod
    def fill(z, edge):
        """Priority-flood with a tiny gradient (Barnes, Lehman & Mulla 2014), so every cell drains
        to the edge the way the C++ engines' sink resolvers make it. Used for routing only."""
        import heapq
        ny, nx = z.shape
        f = z.copy()
        seen = edge.copy()
        heap = [(f[j, i], j, i) for j, i in zip(*np.nonzero(edge))]
        heapq.heapify(heap)
        eps = 1e-6
        while heap:
            h, j, i = heapq.heappop(heap)
            for dy, dx in _NB:
                jj, ii = j + dy, i + dx
                if 0 <= jj < ny and 0 <= ii < nx and not seen[jj, ii]:
                    seen[jj, ii] = True
                    if f[jj, ii] <= h:
                        f[jj, ii] = h + eps
                    heapq.heappush(heap, (f[jj, ii], jj, ii))
        return f

    def routes(self, z):
        z = self.fill(z, self.edge)
        ny, nx = self.shape
        best = np.zeros(self.shape)
        rec = self.idx.copy()
        dist = np.full(self.shape, self.step)
        p = np.pad(z, 1, mode="edge")
        for dy, dx in _NB:
            d = self.step * math.hypot(dy, dx)
            nb = p[1 + dy:1 + dy + ny, 1 + dx:1 + dx + nx]
            s = (z - nb) / d
            ok = s > best
            ii = np.clip(np.arange(ny)[:, None] + dy, 0, ny - 1)
            jj = np.clip(np.arange(nx)[None, :] + dx, 0, nx - 1)
            target = ii * nx + jj
            best = np.where(ok, s, best)
            rec = np.where(ok, target, rec)
            dist = np.where(ok, d, dist)
        rec = np.where(self.edge, self.idx, rec).ravel()
        dist = dist.ravel()
        # stack: donors before receivers, built from the outlets up (Braun & Willett 2013, s.3)
        order = np.argsort(rec, kind="stable")
        counts = np.bincount(rec, minlength=self.N)
        start = np.concatenate([[0], np.cumsum(counts)])
        stack, todo = [], [i for i in range(self.N) if rec[i] == i]
        while todo:
            i = todo.pop()
            stack.append(i)
            for j in order[start[i]:start[i + 1]]:
                if j != i:
                    todo.append(j)
        self.rec, self.dist, self.stack = rec, dist, np.array(stack)
        area = np.full(self.N, self.step * self.step)
        for i in self.stack[::-1]:
            r = rec[i]
            if r != i:
                area[r] += area[i]
        self.area = area
        return area.reshape(self.shape)

    def step_once(self, z, dt, route_z=None):
        p, s = self.p, self.step
        self.routes(z if route_z is None else route_z)
        zf = z.ravel().copy()
        k = getattr(self, "k", None)
        k = p["k"] if k is None else k.ravel()
        F = k * dt * self.area ** p["m"] / self.dist
        for i in self.stack:
            r = self.rec[i]
            if r != i:
                zf[i] = (zf[i] + F[i] * zf[r]) / (1.0 + F[i])
        zn = zf.reshape(self.shape)
        inc = np.maximum(z - zn, 0.0)
        z1 = zn
        kd = getattr(self, "kd", None)
        kd = p["kd"] if kd is None else kd
        sub = max(1, int(math.ceil(4 * float(np.max(kd)) * dt / (s * s) / 0.9)))
        h = dt / sub
        z2 = z1.copy()
        for _ in range(sub):
            z2 = z2 + kd * h * laplacian(z2, s)
            z2[self.edge] = z1[self.edge]
        return z2, inc, z2 - z1

    def set_coefs(self, k, kd):
        self.k, self.kd = k, kd


class FastscapeEngine:
    name = "fastscape"

    def __init__(self, shape, step, p):
        import fastscapelib as fs
        self.fs, self.p = fs, p
        self.grid = fs.RasterGrid(list(shape), [step, step], fs.NodeStatus.FIXED_VALUE)
        ops = [fs.SingleFlowRouter(), fs.MSTSinkResolver()]
        if p["router"] == "multi":
            ops.append(fs.MultiFlowRouter(p["mfd_p"]))
        self.flow = fs.FlowGraph(self.grid, ops)
        self.spl = fs.SPLEroder(self.flow, p["k"], p["m"], p["n"])
        self.diff = fs.DiffusionADIEroder(self.grid, p["kd"])
        self.cell = step * step

    def routes(self, z):
        self.flow.update_routes(z)
        return self.flow.accumulate(1.0)        # a unit source per m^2 integrates to area

    def set_coefs(self, k, kd):
        self.spl.k_coef = k
        self.diff.k_coef = kd

    def step_once(self, z, dt, route_z=None):
        area = self.routes(z if route_z is None else route_z)
        e = self.spl.erode(z, area, dt)
        z1 = z - e
        d = self.diff.erode(z1, dt)
        z2 = z1 - d
        return z2, np.maximum(e, 0.0), -d


class LandlabEngine:
    """SPACE (Shobe et al. 2017): bedrock and sediment eroded separately, sediment carried and
    deposited; soil produced from bedrock (exponential weathering) and crept by depth-dependent
    diffusion. Reports soil depth as an extra mask."""

    name = "landlab"

    def __init__(self, shape, step, p):
        from landlab import RasterModelGrid
        from landlab.components import (FlowAccumulator, SpaceLargeScaleEroder,
                                        ExponentialWeatherer, DepthDependentDiffuser)
        self.p = p
        g = RasterModelGrid(shape, xy_spacing=step)
        g.set_closed_boundaries_at_grid_edges(False, False, False, False)
        self.g = g
        self.z = g.add_zeros("topographic__elevation", at="node")
        self.soil = g.add_zeros("soil__depth", at="node")
        self.br = g.add_zeros("bedrock__elevation", at="node")
        self.fa = FlowAccumulator(g, flow_director="D8", depression_finder="DepressionFinderAndRouter")
        self.space = SpaceLargeScaleEroder(g, K_sed=p["k_sed"], K_br=p["k_br"], F_f=p["f_fine"],
                                           phi=p["phi"], H_star=p["h_star"], v_s=p["v_s"],
                                           m_sp=p["m"], n_sp=p["n"])
        self.weather = ExponentialWeatherer(g, soil_production_maximum_rate=p["soil_prod"],
                                            soil_production_decay_depth=p["soil_decay_m"])
        # Landlab's transport velocity times the decay depth is the diffusivity, so kd means the
        # same on every engine
        self.ddd = DepthDependentDiffuser(g, soil_transport_velocity=p["kd"] / p["soil_trans_m"],
                                          soil_transport_decay_depth=p["soil_trans_m"])
        self.started = False
        self.shape = shape

    def _load(self, z):
        if not self.started:
            self.soil[:] = self.p["soil0_m"]
            self.started = True
        self.z[:] = z.ravel()
        self.br[:] = self.z - self.soil

    def routes(self, z):
        self._load(z)
        self.fa.run_one_step()
        return self.g.at_node["drainage_area"].reshape(self.shape).copy()

    def step_once(self, z, dt, route_z=None):
        if route_z is not None:
            self._load(route_z)
            self.fa.run_one_step()
            self.z[:] = z.ravel()
            self.br[:] = self.z - self.soil
        else:
            self._load(z)
            self.fa.run_one_step()
        before = self.z.copy()
        self.space.run_one_step(dt=dt)
        mid = self.z.copy()
        self.weather.calc_soil_prod_rate()
        self.ddd.run_one_step(dt)
        after = self.z.copy()
        fl = (mid - before).reshape(self.shape)
        return (after.reshape(self.shape).copy(), np.maximum(-fl, 0.0),
                (after - mid).reshape(self.shape) + np.maximum(fl, 0.0))

    def extra(self):
        return {"soil_depth": self.soil.reshape(self.shape).copy()}


ENGINES = {"native": NativeEngine, "fastscape": FastscapeEngine, "landlab": LandlabEngine}


def engine_versions():
    out = {"erosion_kit": KIT_VERSION, "numpy": np.__version__}
    for mod in ("fastscapelib", "landlab"):
        try:
            out[mod] = __import__(mod).__version__
        except Exception:
            out[mod] = None
    return out


# ── droplets: hydraulic particles for the finest gullies (Beyer 2015) ─────────────────────

def droplets(z, step, p, rng):
    """``p['droplets']`` water particles, each rolling downhill with inertia, picking sediment up
    to a capacity set by its speed, slope and water, and dropping it where it slows or climbs.
    Works in grid units; ``drop_scale_m`` scales the metres moved per unit of erosion. Returns
    the new height and the change. A finishing pass: a few hundred per km^2 is plenty."""
    ny, nx = z.shape
    h = z.copy()
    sc = p["drop_scale_m"]
    for _ in range(int(p["droplets"])):
        x, y = rng.uniform(1, nx - 2), rng.uniform(1, ny - 2)
        dx = dy = 0.0
        speed, water, sed = 1.0, 1.0, 0.0
        for _s in range(int(p["drop_steps"])):
            i, j = int(x), int(y)
            if not (0 <= i < nx - 1 and 0 <= j < ny - 1):
                break
            u, v = x - i, y - j
            h00, h10, h01, h11 = h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]
            gx = (h10 - h00) * (1 - v) + (h11 - h01) * v
            gy = (h01 - h00) * (1 - u) + (h11 - h10) * u
            here = h00 * (1 - u) * (1 - v) + h10 * u * (1 - v) + h01 * (1 - u) * v + h11 * u * v
            dx = dx * p["drop_inertia"] - gx * (1 - p["drop_inertia"])
            dy = dy * p["drop_inertia"] - gy * (1 - p["drop_inertia"])
            L = math.hypot(dx, dy)
            if L < 1e-9:
                break
            dx, dy = dx / L, dy / L
            nxp, nyp = x + dx, y + dy
            ni, nj = int(nxp), int(nyp)
            if not (0 <= ni < nx - 1 and 0 <= nj < ny - 1):
                break
            nu, nv = nxp - ni, nyp - nj
            there = (h[nj, ni] * (1 - nu) * (1 - nv) + h[nj, ni + 1] * nu * (1 - nv)
                     + h[nj + 1, ni] * (1 - nu) * nv + h[nj + 1, ni + 1] * nu * nv)
            dh = there - here
            cap = max(-dh / step, 0.01) * speed * water * p["drop_capacity"]
            w = ((1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v)
            cells = ((j, i), (j, i + 1), (j + 1, i), (j + 1, i + 1))
            if sed > cap or dh > 0:
                amt = min(dh, sed) if dh > 0 else (sed - cap) * p["drop_deposit"]
                sed -= amt
                for (cj, ci), ww in zip(cells, w):
                    h[cj, ci] += amt * ww * sc
            else:
                amt = min((cap - sed) * p["drop_erode"], -dh / sc if dh < 0 else 0.0)
                sed += amt
                for (cj, ci), ww in zip(cells, w):
                    h[cj, ci] -= amt * ww * sc
            speed = math.sqrt(max(speed * speed - dh / step, 0.0))
            water *= 1 - p["drop_evap"]
            x, y = nxp, nyp
    return h, h - z


# ── the run ───────────────────────────────────────────────────────────────────────────────

def erode(z0, step, params=None, lock=None, engine="fastscape", log=None, dem=None, keep=None):
    """Evolve ``z0`` (metres, [y, x]) on a grid of ``step`` metres. ``lock`` is a weight in
    [0, 1] per cell: 1 holds the cell at its start height every step, 0 leaves it free.
    ``dem``, when given, is the part of ``z0`` that came from the DEM's bilinear sampling; it is
    replaced by its ``defacet_m`` low-pass before the run, except where ``keep`` (a weight like
    ``lock``; default ``lock``) holds the input exactly. So ``keep`` is ground drawn as it must
    stay (a floor, a river), and ``lock`` alone is a shape held on the de-faceted DEM (a ridge).
    ``delta`` is always against the input ``z0``.
    Returns a dict of arrays (``z``, ``delta``, ``area``, ``channels``, ``incision``,
    ``deposition``, ``slope``, ``scree``, ``curvature``, ``wetness``, engine extras) and
    ``params`` (the merged set, for provenance)."""
    p = dict(DEFAULTS)
    p.update(params or {})
    z0 = np.asarray(z0, dtype=np.float64)
    shape = z0.shape
    eng = ENGINES[engine](shape, step, p)
    w = np.zeros(shape) if lock is None else np.clip(np.asarray(lock, dtype=np.float64), 0, 1)
    kp = w if keep is None else np.clip(np.asarray(keep, dtype=np.float64), 0, 1)
    w = np.maximum(w, kp)
    start = z0
    if dem is not None and p["defacet_m"]:
        dem = np.asarray(dem, dtype=np.float64)
        start = z0 + (lowpass(dem, step, p["defacet_m"]) - dem) * (1 - kp)
    target = lowpass(start, step, p["cutoff_m"])
    lo = p["noise_lo_m"] or 2 * step
    rough = band_noise(shape, step, p["seed"], lo, p["cutoff_m"]) * p["noise_m"]
    z = start + rough * (1 - w)
    if p["ice_relief_m"]:
        z = z + streamlined(shape, step, p["seed"] + 14, p["ice_flow_az_deg"], p["ice_stretch"],
                            p["ice_lo_m"], p["ice_hi_m"]) * p["ice_relief_m"] * (1 - w)
    # stamps laid before the run (till, drumlins, a caldera) are real change at every scale:
    # they go into the nudge's target too, or it would fill the caldera and strip the till
    extra = {}
    nofill = np.zeros(shape, bool)
    if p["till_m"] or p["drumlin_h_m"]:
        add, till, drum = glacial_deposit(z, step, p)
        z = z + add * (1 - w)
        target = target + lowpass(add * (1 - w), step, p["cutoff_m"])
        extra["till"] = till * (1 - w)        # thickness (m): a till plain is till everywhere
        extra["drumlin"] = ((drum > 1.0) * (1 - w) > 0.5).astype(np.float64)
    if p["caldera_r_m"]:
        add, floor, inside = caldera(z, step, p)
        z = z + add * (1 - w)
        target = target + lowpass(add * (1 - w), step, p["cutoff_m"])
        extra["caldera"] = inside
        nofill = inside > 0.5
    z_in = z0
    z0 = start                    # what locked cells are held at from here on
    inc = np.zeros(shape)
    dep = np.zeros(shape)
    jit = np.random.default_rng(p["seed"] + 2)
    strata = None
    if p["strata"]:
        if hasattr(eng, "set_coefs"):
            strata = Strata(shape, step, p, float(z.min()), float(z.max()), z_init=start)
        elif log:
            log("strata: the %s engine takes no per-cell rock; uniform rock this run" % engine)
    debris = np.zeros(shape)      # fallen debris lying on the rock (m)
    sea_cut = np.zeros(shape)     # what the waves have taken (m)
    got_c = np.zeros(shape)       # all the coarse (block) debris a cell ever received
    got_f = np.zeros(shape)       # and the fine (scree)
    made = np.zeros(shape)        # what terraces and reefs built (+) or cut (-): held by the nudge
    grown = np.zeros(shape)       # the reef's growth
    aggraded = np.zeros(shape)    # the river's fill
    sched = p["base_levels"]
    if sched:
        dout = outlet_distance(z, step, p)
        dout = np.where(np.isfinite(dout), dout, dout[np.isfinite(dout)].max(initial=0.0))
        chan = None
    steps = max(1, int(round(p["years"] / p["dt"])))
    for k in range(steps):
        tsc = None
        if strata is not None:
            kk, kdd, tsc = strata.coefs(z, step, p, debris)
            eng.set_coefs(kk, kdd)
        rz = z + jit.standard_normal(shape) * p["route_jitter_m"] if p["route_jitter_m"] else None
        z, e, d = eng.step_once(z, p["dt"], rz)
        if p["uplift"]:
            z = z + p["uplift"] * p["dt"]
        inc += e
        dep += np.maximum(d, 0.0)
        debris = np.maximum(debris - e, 0.0)
        if tsc is not None:
            t = strata.rtype(z)
            coarse = (t == HARD) | (t == GRANITE)
            if p["rockfall"]:
                face = (slope_deg(z, step) >= p["rockfall_deg"]) & (debris <= p["debris_cover_m"])
                rate = np.where(face, strata.table["fall"][t], 0.0) * p["rockfall"]
                z, gc, gf = rockfall(z, step, rate, p["dt"], 1 - w, coarse)
                debris += gc + gf
                got_c += gc
                got_f += gf
            if p["wave_cut_rate"]:
                zc = wave_cut(z, step, p, p["dt"], 1 - w)
                sea_cut += z - zc
                z = zc
            if p["failure_iters"]:
                z, gc, gf = slope_failure(z, step, tsc, 1 - w, p["failure_iters"], coarse)
                debris += gc + gf
                got_c += gc
                got_f += gf
        elif p["wave_cut_rate"]:
            zc = wave_cut(z, step, p, p["dt"], 1 - w)
            sea_cut += z - zc
            z = zc
        if sched:
            if chan is None or k % max(1, int(p["terrace_every"])) == 0:
                chan = eng.routes(z) >= p["channel_area_m2"]
            R = p["sea_m"] + base_level_at(sched, (k + 1) * p["dt"]) + p["base_grad"] * dout
            z, dz = valley_floor(z, step, p, R, chan, p["dt"], 1 - w)
            made += dz
            aggraded += np.maximum(dz, 0.0)
        if p["reef_rate"]:
            z, g = reef_grow(z, step, p, p["dt"], 1 - w)
            made += g
            grown += g
        if p["nudge"]:
            # the sea's work is real change at every scale: the nudge holds the input's large
            # shapes less what the waves took. Without this it lifted the platform back above the
            # water each step and the coast came out speckled. The same for terraces and reefs
            tgt = target - lowpass(sea_cut, step, p["cutoff_m"]) if p["wave_cut_rate"] else target
            if sched or p["reef_rate"]:
                tgt = tgt + lowpass(made, step, p["cutoff_m"])
            z = z + p["nudge"] * (tgt - lowpass(z, step, p["cutoff_m"]))
        z = z * (1 - w) + z0 * w
        if log and (k % max(1, steps // 10) == 0 or k == steps - 1):
            dz = z - z0
            log("step %d/%d  rms change %.2f m  max cut %.1f m  max fill %.1f m"
                % (k + 1, steps, float(np.sqrt((dz * dz).mean())), float(-dz.min()), float(dz.max())))
    if p["droplets"]:
        z, dd = droplets(z, step, p, np.random.default_rng(p["seed"] + 1))
        z = z * (1 - w) + z0 * w
        inc += np.maximum(-dd, 0.0) * (1 - w)
        dep += np.maximum(dd, 0.0) * (1 - w)
    out_pits = None
    if p["fill_pits"]:
        edge = np.zeros(shape, bool)
        edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
        fill = (NativeEngine.fill(z, edge) - z) * (1 - w) * ~nofill
        if p["reef_rate"]:
            fill = fill * (z >= p["sea_m"])          # a lagoon is the sea's, not a pit
        z = z + fill
        dep += fill
        out_pits = fill
    if p["caldera_r_m"]:
        edge = np.zeros(shape, bool)
        edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
        extra["lake"] = (((NativeEngine.fill(z, edge) - z) > 0.5) & nofill).astype(np.float64)
    if p["dune_h_m"]:
        z, sand = dunes(z, step, p, np.random.default_rng(p["seed"] + 18), 1 - w)
        extra["dune"] = (sand > 0.5).astype(np.float64)
        extra["sand"] = sand
    if p["lava_tubes"]:
        z, tube, sky = lava_tubes(z, step, p, np.random.default_rng(p["seed"] + 19), 1 - w)
        extra["lava_tube"] = tube
        extra["skylight"] = sky
    holes = None
    if p["sinkholes_per_km2"]:
        z, holes = carve_sinkholes(z, step, p, np.random.default_rng(p["seed"] + 15), 1 - w)
    area = eng.routes(z)
    sl = slope_deg(z, step)
    out = {
        "z": z, "delta": z - z_in, "area": area,
        "channels": (area >= p["channel_area_m2"]).astype(np.float64),
        "incision": inc, "deposition": dep, "slope": sl,
        "scree": (sl >= p["scree_deg"]).astype(np.float64),
        "curvature": laplacian(z, step), "wetness": wetness(area, sl, step),
    }
    if out_pits is not None:
        out["basin_fill"] = out_pits
    out.update(extra)
    if sched:
        # terraces: river fill left standing over today's graded surface, flat on top;
        # floodplain: flat ground at that surface along the river
        R = p["sea_m"] + base_level_at(sched, steps * p["dt"]) + p["base_grad"] * dout
        flat = sl < p["terrace_deg"]
        land = z >= p["sea_m"]
        out["terrace"] = ((aggraded > 0.5) & flat & (z > R + 2.0) & land).astype(np.float64) * (1 - w)
        near = _dilate(out["channels"] > 0.5, max(1, int(round(p["floodplain_m"] / step))))
        out["floodplain"] = (near & flat & (np.abs(z - R) <= 1.5) & land).astype(np.float64) * (1 - w)
    if p["reef_rate"]:
        out["reef"], out["lagoon"] = reef_masks(z, step, p, grown)
        out["reef_growth"] = grown
    if holes is not None:
        out["sinkhole"] = holes
    if p["erratics_per_km2"]:
        out["erratic"] = erratics(z, step, p, np.random.default_rng(p["seed"] + 16), sl, 1 - w)
    if p["wave_cut_rate"]:
        sea = z < p["sea_m"]
        q = np.pad(sea, 3)
        near = np.zeros(shape, bool)
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                near |= q[3 + dy:3 + dy + shape[0], 3 + dx:3 + dx + shape[1]]
        out["sea_cliff"] = (near & ~sea & (sl >= p["cliff_deg"])).astype(np.float64)
    out["riparian"] = riparian(out, p)
    if strata is not None:
        free = 1 - w
        bare = debris <= p["debris_cover_m"]
        rt = strata.rtype(z)
        out["rocktype"] = rt.astype(np.float64)
        out["hardness"] = strata.hardness(z)
        out["rock"] = rock_mask(out["hardness"], sl, out["curvature"], p) * bare * free
        out["cliff"] = ((sl >= p["cliff_deg"]) & (rt != SOFT) & bare).astype(np.float64) * free
        out["debris"] = debris
        tal = (debris >= p["talus_min_m"]) & (out["cliff"] < 0.5)
        coarse = got_c >= got_f
        out["talus"] = tal.astype(np.float64) * free
        out["block_field"] = (tal & coarse).astype(np.float64) * free
        out["scree_field"] = (tal & ~coarse).astype(np.float64) * free
        if p["crag_m"]:
            # exposed rock is rough where soil is smooth: ridged noise, faded in from the mask's
            # edge, so outcrops stand a little proud and jagged
            soft = np.clip(lowpass(out["rock"], step, 3 * step) * 2.0, 0.0, 1.0) * (1 - w)
            n = band_noise(shape, step, p["seed"] + 11, 2 * step, p["crag_lambda_m"])
            crag = np.abs(n) * p["crag_m"] * soft
            out["z"] = out["z"] + crag
            out["delta"] = out["delta"] + crag
    if hasattr(eng, "extra"):
        out.update(eng.extra())
    out["params"] = p
    out["start"] = start          # z0 de-faceted: what the nudge holds the large shapes of
    return out


def riparian(r, p):
    """1 on damp valley-bottom ground, 0 elsewhere (see DEFAULTS' riparian_* keys)."""
    m = ((r["area"] >= p["riparian_m2"]) & (r["wetness"] >= p["riparian_wet"])
         & (r["curvature"] >= p["riparian_concave"]))
    bf = r.get("basin_fill")
    if bf is not None:
        basin = bf > 0.05
        for _ in range(int(p["riparian_rim_cells"])):
            q = np.pad(basin, 1)
            basin = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:])
        m &= ~basin
    return _drop_small(m, int(p["riparian_min_cells"])).astype(np.float64)


def _drop_small(m, n):
    """``m`` without its 8-connected pieces of fewer than ``n`` cells."""
    if n <= 1:
        return m
    ny, nx = m.shape
    seen = np.zeros_like(m)
    out = m.copy()
    for j0, i0 in zip(*np.nonzero(m)):
        if seen[j0, i0]:
            continue
        comp, todo = [], [(j0, i0)]
        seen[j0, i0] = True
        while todo:
            j, i = todo.pop()
            comp.append((j, i))
            for dy, dx in _NB:
                jj, ii = j + dy, i + dx
                if 0 <= jj < ny and 0 <= ii < nx and m[jj, ii] and not seen[jj, ii]:
                    seen[jj, ii] = True
                    todo.append((jj, ii))
        if len(comp) < n:
            for j, i in comp:
                out[j, i] = False
    return out


def large_scale_drift(z0, z, step, cutoff_m=450.0):
    """rms and max of the change at wavelengths over ``cutoff_m``: what the nudge failed to hold."""
    d = lowpass(z - z0, step, cutoff_m)
    return float(np.sqrt((d * d).mean())), float(np.abs(d).max())


# ── on disk: little-endian f32 fields and a manifest; read back without numpy ─────────────

FIELDS = ("z", "delta", "area", "channels", "incision", "deposition", "slope", "scree",
          "curvature", "wetness", "soil_depth", "basin_fill", "riparian", "hardness", "rock", "talus", "rocktype", "cliff", "debris",
          "block_field", "scree_field", "sinkhole", "erratic", "sea_cliff",
          "terrace", "floodplain", "reef", "reef_growth", "lagoon", "dune", "sand", "till", "drumlin",
          "caldera", "lake", "lava_tube", "skylight")


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def write(out_dir, result, x0, y0, step, provenance):
    os.makedirs(out_dir, exist_ok=True)
    ny, nx = result["z"].shape
    files = {}
    for name in FIELDS:
        if name not in result:
            continue
        b = np.ascontiguousarray(result[name], dtype="<f4").tobytes()
        fn = name + ".f32"
        with open(os.path.join(out_dir, fn), "wb") as fh:
            fh.write(b)
        files[name] = {"file": fn, "sha256": _sha(b)}
    man = {"kit": KIT_VERSION, "x0": x0, "y0": y0, "step": step, "nx": nx, "ny": ny,
           "fields": files, "params": result["params"], "provenance": provenance}
    with open(os.path.join(out_dir, "erosion.json"), "w") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man


class ErodedField:
    """An erosion run read back in plain Python: ``at(name, x, y)`` bilinear in the run's frame,
    0 outside it. What a scene's Ground adds is ``at("delta", u, v)``."""

    def __init__(self, out_dir, fields=("delta",), manifest="erosion.json"):
        # ``manifest``: ecosystem_kit.EcoField reads its own run through this class
        with open(os.path.join(out_dir, manifest)) as fh:
            self.man = json.load(fh)
        m = self.man
        self.x0, self.y0, self.step, self.nx, self.ny = m["x0"], m["y0"], m["step"], m["nx"], m["ny"]
        self.data = {}
        for name in fields:
            a = array.array("f")
            with open(os.path.join(out_dir, m["fields"][name]["file"]), "rb") as fh:
                a.frombytes(fh.read())
            if array.array("f", [1.0]).tobytes() != b"\x00\x00\x80?":
                a.byteswap()
            self.data[name] = a

    def at(self, name, x, y):
        fx, fy = (x - self.x0) / self.step, (y - self.y0) / self.step
        if not (0 <= fx <= self.nx - 1 and 0 <= fy <= self.ny - 1):
            return 0.0
        i, j = min(int(fx), self.nx - 2), min(int(fy), self.ny - 2)
        u, v = fx - i, fy - j
        a, n = self.data[name], self.nx
        return (a[j * n + i] * (1 - u) * (1 - v) + a[j * n + i + 1] * u * (1 - v)
                + a[(j + 1) * n + i] * (1 - u) * v + a[(j + 1) * n + i + 1] * u * v)

    def provenance(self):
        m = self.man
        return {"erosion_kit": m["kit"], "engine": m["provenance"].get("engine"),
                "versions": m["provenance"].get("versions"), "params": m["params"],
                "input_sha256": m["provenance"].get("input_sha256"),
                "delta_sha256": m["fields"]["delta"]["sha256"],
                "citations": m["provenance"].get("citations")}


# ── the sheet: before, after and the masks, side by side ──────────────────────────────────

def _img(a, lo=None, hi=None, cmap="grey"):
    lo = float(np.nanpercentile(a, 1)) if lo is None else lo
    hi = float(np.nanpercentile(a, 99)) if hi is None else hi
    t = np.clip((a - lo) / ((hi - lo) or 1.0), 0, 1)[::-1]
    if cmap == "grey":
        rgb = np.stack([t, t, t], -1)
    elif cmap == "div":               # blue cut, white zero, brown fill
        r = np.where(t < 0.5, 2 * t, 1.0)
        g = np.where(t < 0.5, 2 * t, 1.0 - (t - 0.5) * 0.9)
        b = np.where(t < 0.5, 1.0, 1.0 - (t - 0.5) * 1.6)
        rgb = np.stack([r, g, b], -1)
    elif cmap == "water":
        rgb = np.stack([1 - t * 0.85, 1 - t * 0.55, 1 - t * 0.1], -1)
    else:                             # warm
        rgb = np.stack([1 - t * 0.1, 1 - t * 0.55, 1 - t * 0.9], -1)
    return (rgb * 255).astype(np.uint8)


def sheet(path, z0, result, step, title="", panel_px=520):
    from PIL import Image, ImageDraw
    z = result["z"]
    exag = 3.0
    hs0 = hillshade(z0, step, exag=exag)
    hs1 = hillshade(z, step, exag=exag)
    dl = result["delta"]
    lim = float(np.percentile(np.abs(dl), 99)) or 1.0
    ch = np.log10(np.maximum(result["area"], step * step))
    panels = [
        ("input (hillshade, x3)", _img(hs0, 0, 1)),
        ("eroded (hillshade, x3)", _img(hs1, 0, 1)),
        ("change: blue cut, brown fill (+/-%.1f m)" % lim, _img(dl, -lim, lim, "div")),
        ("drainage area (log10 m^2)", _img(ch, cmap="water")),
        ("deposition (m)", _img(result["deposition"], 0, None, "warm")),
        ("wetness index", _img(result["wetness"], cmap="water")),
    ]
    if "soil_depth" in result:
        panels.append(("soil depth (m)", _img(result["soil_depth"], 0, None, "warm")))
    panels.append(("slope (deg); scree >= %g" % result["params"]["scree_deg"],
                   _img(result["slope"], 0, 45)))
    if "hardness" in result:
        panels.append(("surface rock hardness (soft white, granite black)", _img(1 - result["hardness"], 0, 1)))
        panels.append(("exposed rock (outcrops)", _img(1 - result["rock"], 0, 1)))
        cl = np.stack([1 - result["cliff"] * 0.9 - result["block_field"] * 0.5,
                       1 - result["cliff"] * 0.9 - result["scree_field"] * 0.3 - result["block_field"] * 0.5,
                       1 - result["cliff"] * 0.9 - result["scree_field"] * 0.7], -1)[::-1]
        panels.append(("cliffs black; block fields grey; scree ochre", (np.clip(cl, 0, 1) * 255).astype(np.uint8)))
    cols = 4
    rows = (len(panels) + cols - 1) // cols
    ny, nx = z.shape
    s = panel_px / max(nx, ny)
    pw, ph = int(nx * s), int(ny * s)
    W, H = cols * (pw + 10) + 10, rows * (ph + 34) + 44
    im = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(im)
    d.text((10, 12), title, fill=(235, 235, 235))
    for k, (label, arr) in enumerate(panels):
        r, c = divmod(k, cols)
        x, y = 10 + c * (pw + 10), 44 + r * (ph + 34)
        im.paste(Image.fromarray(arr).resize((pw, ph), Image.BILINEAR), (x, y + 20))
        d.text((x, y + 4), label, fill=(220, 220, 220))
    im.save(path)
    return path
