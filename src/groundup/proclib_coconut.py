"""The coconut palm on Infinigen's CoconutTreeFactory, for proclib.py.

    (no command line: proclib.py bakes it through a preset with ``"coconut": NAME``)

Infinigen ships ``tropic_plants.CoconutTreeFactory``, but as it stands it cannot be baked and does
not look like the palms of a tropical reef island's harbour:

1. Its trunk is always 5 m tall, with a lean drawn from normal(0, 1) m at the top, so a quarter of
   its palms lean past 25 degrees and none reaches grove height. A coconut in a grove stands about
   10-25 m and leans a little; one on a shore bows out over the water and turns its crown back up.
2. Its ``create_asset`` deletes the frond and nut objects its geometry nodes still instance. The
   modifier keeps pointing at freed data, and the first ``to_mesh`` on an instance segfaults
   (build host, 2026-12-28: signal 11 in the engine's survey, 60 s after a clean generate).

``patch(name, seed)`` replaces both, in place on the module, before the example module resolves
the factory. ``geometry`` is Infinigen's ``geometry_coconut_tree_nodes`` (BSD-3-Clause, Princeton
University; author Beining Han) with its drawn numbers read from the variant's parameters instead:
height, lean, bow, trunk radius, crown rows and segments (the frond count), frond and nut scale.
Every other node group is Infinigen's own, called from its module. ``create_asset`` keeps the frond
and nut objects alive, hidden from render and outside the asset, so the instances stay valid; the
engine's walk only reads the asset's own instances, so they are never baked twice.

The parameters are drawn with stdlib ``random`` from the variant's seed (``draw``), so the selftest
checks their ranges without Blender, and the engine writes the drawn set to the sidecar as
``coconut_params``. Infinigen's own draws (frond shape, bark colour, which fronds drop) still come
from its factory seed. The nuts' material is named for coconut, a drop word, so a preset keeps them
by listing ``coconut`` as an accent.
"""
import math
import random

# Ranges are (low, high), drawn uniform. Heights in metres. Sources: the reference photos in
# proclib_refs/coconut_palm.json and the habit as commonly described (tall
# coconuts 15-25 m with 25-35 fronds 4-6 m long; a trunk 0.3-0.4 m across with a swollen foot).
PARAMS = {
    "coconut_palm": {
        "height": (9.0, 20.0),        # trunk, ground to crown
        "lean_deg": (2.0, 22.0),      # chord from foot to crown, from vertical
        "shore_lean": 0.3,            # chance of a shore palm: lean_deg drawn from shore_deg
        "shore_deg": (24.0, 38.0),
        "bow": (0.55, 0.9),           # where the bend's control point sits along the lean (0.5 is
                                      # straight; higher leans at the foot and lifts the crown)
        "mid_z": (0.30, 0.50),        # the control point's height as a share of the trunk's
        "radius": (0.18, 0.23),       # trunk radius at mid-height, before Infinigen's foot swell
        "segments": (7, 9),           # crown sphere segments: fronds per row (about 4.5 rows)
        "rings": (9, 11),             # crown sphere rings; the lowest four rows grow no fronds
        "frond_scale": (1.9, 2.4),    # Infinigen's frond is ~2 m; a coconut's is 4-6 m
        "nut_scale": (1.6, 2.0),      # nuts grow with the crown they hang in
        "core_radius": (0.28, 0.36),  # the crown's heart, where the frond bases meet
    },
}


def draw(name, seed):
    """The parameters one variant is built with: a dict of plain numbers, the same for a seed."""
    if name not in PARAMS:
        raise ValueError("unknown coconut %r (known: %s)" % (name, ", ".join(PARAMS)))
    p = PARAMS[name]
    rng = random.Random("coconut:%s:%d" % (name, int(seed)))

    def u(key):
        lo, hi = p[key]
        return rng.uniform(lo, hi)

    shore = rng.random() < p["shore_lean"]
    lean = rng.uniform(*p["shore_deg"]) if shore else u("lean_deg")
    out = {"height": u("height"), "lean_deg": lean, "shore": shore,
           "azimuth_deg": rng.uniform(0.0, 360.0), "bow": u("bow"), "mid_z": u("mid_z"),
           "radius": u("radius"), "segments": rng.randint(*p["segments"]),
           "rings": rng.randint(*p["rings"]), "frond_scale": u("frond_scale"),
           "nut_scale": u("nut_scale"), "core_radius": u("core_radius")}
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def trunk_points(q):
    """(start, middle, end) of the trunk's quadratic Bezier, in metres, for drawn params ``q``."""
    h = q["height"]
    off = h * math.tan(math.radians(q["lean_deg"]))
    az = math.radians(q["azimuth_deg"])
    dx, dy = math.cos(az), math.sin(az)
    end = (off * dx, off * dy, h)
    mid = (off * q["bow"] * dx, off * q["bow"] * dy, h * q["mid_z"])
    return (0.0, 0.0, 0.0), mid, end


TRUNK_SUBDIV = 2   # Infinigen's trunk subdivides level 5 for its bark cracks
# Each frond and nut is decimated to this before it is placed, so the engine keeps every copy
# whole ("full"): left at 30k a frond, the budget forced crossed cards, a crown of green boxes.
FROND_TRIS = 400
NUT_TRIS = 60
# Infinigen grows no fronds on the crown sphere's lowest four rows, so its crown is a V of
# upward fronds; a coconut's lower fronds spread level and droop. Two of those rows are kept.
DROOP_ROWS = 2

LAST = {}   # the drawn params of the variant this process built, for the engine's result


def patch(name, seed):
    """Make Infinigen's CoconutTreeFactory build coconut ``name`` for ``seed`` (Blender only)."""
    q = draw(name, seed)
    LAST.clear()
    LAST.update({"name": name, "params": q})
    import bpy
    from mathutils import Matrix
    from infinigen.assets.objects.tropic_plants import coconut_tree as CT
    from infinigen.core import surface
    from infinigen.core.nodes.node_wrangler import Nodes
    from infinigen.core.util import blender as butil

    def geometry(nw, **kwargs):
        leaf = kwargs["leaf"][0]
        coconut = kwargs["coconut"][0]
        start, mid, end = trunk_points(q)

        bezier = nw.new_node(Nodes.QuadraticBezier,
                             input_kwargs={"Start": start, "Middle": mid, "End": end})
        resample = nw.new_node(Nodes.ResampleCurve, input_kwargs={"Curve": bezier, "Length": 0.05},
                               attrs={"mode": "LENGTH"})
        set_position = nw.new_node(Nodes.SetPosition, input_kwargs={"Geometry": resample})

        top_segment = nw.new_node(Nodes.Integer, label="TopSegment")
        top_segment.integer = q["segments"]
        top_ring = nw.new_node(Nodes.Integer, label="TopRing")
        top_ring.integer = q["rings"]
        sphere = nw.new_node(Nodes.MeshUVSphere, input_kwargs={
            "Segments": top_segment, "Rings": top_ring, "Radius": q["core_radius"]})
        core = nw.new_node(Nodes.Transform, input_kwargs={"Geometry": sphere,
                                                          "Scale": (1.0, 1.0, 1.3)})
        core_mat = nw.new_node(Nodes.SetMaterial, input_kwargs={
            "Geometry": core, "Material": surface.shaderfunc_to_material(CT.shader_top_core)})

        nuts = nw.new_node(CT.nodegroup_coconut_group(coconut=coconut).name)
        nuts_flip = nw.new_node(Nodes.Transform, input_kwargs={"Geometry": nuts,
                                                               "Scale": (-1.0, -1.0, -1.0)})
        normal = nw.new_node(Nodes.InputNormal)
        align = nw.new_node(Nodes.AlignEulerToVector, input_kwargs={"Vector": normal},
                            attrs={"axis": "Z"})
        nut_scale = nw.new_node(Nodes.Value)
        nut_scale.outputs[0].default_value = 0.2
        nut_inst = nw.new_node(Nodes.InstanceOnPoints, input_kwargs={
            "Points": core, "Instance": nuts_flip, "Rotation": align, "Scale": nut_scale})
        pick = nw.new_node(Nodes.RandomValue, input_kwargs={5: 3}, attrs={"data_type": "INT"})
        nut_some = nw.new_node(Nodes.ScaleInstances, input_kwargs={
            "Instances": nut_inst, "Selection": pick.outputs[2], "Scale": (0.0, 0.0, 0.0)})
        nut_rows = nw.new_node(CT.nodegroup_coconut_instance_on_points().name,
                               input_kwargs={"Ring": top_ring, "Segment": top_segment})
        nut_kept = nw.new_node(Nodes.ScaleInstances, input_kwargs={
            "Instances": nut_some, "Selection": nut_rows, "Scale": (0.0, 0.0, 0.0)})

        leaf_info = nw.new_node(Nodes.ObjectInfo, input_kwargs={"Object": leaf})
        fronds = nw.new_node(CT.nodegroup_leaf_on_top().name, input_kwargs={
            "Points": core, "Value": top_segment, "Ring": top_segment, "Segment": q["rings"] + DROOP_ROWS,
            "Instance": leaf_info.outputs["Geometry"]})

        if kwargs.get("part") == "crown":            # the fronds and nuts, read and placed
            crown = nw.new_node(Nodes.JoinGeometry, input_kwargs={"Geometry": [nut_kept, fronds]})
            nw.new_node(Nodes.GroupOutput, input_kwargs={"Geometry": nw.new_node(
                Nodes.Transform, input_kwargs={"Geometry": crown, "Translation": end})})
            return
        on_top = nw.new_node(Nodes.Transform, input_kwargs={"Geometry": core_mat,
                                                            "Translation": end})

        trunk_ng = CT.nodegroup_tree_trunk_geometry(radius=q["radius"])
        for node in trunk_ng.nodes:     # level 5 realises a 20 m trunk at 26 M triangles, all
            if node.bl_idname == "GeometryNodeSubdivideMesh":    # decimated to ~10k anyway
                node.inputs["Level"].default_value = TRUNK_SUBDIV
        trunk = nw.new_node(trunk_ng.name, input_kwargs={"Curve": set_position})
        trunk_mat = nw.new_node(Nodes.SetMaterial, input_kwargs={
            "Geometry": trunk.outputs["Geometry"],
            "Material": surface.shaderfunc_to_material(CT.shader_trunk)})
        geos = [on_top, trunk_mat]
        # Infinigen's collar of cut frond bases (nodegroup_truncated_stem_geometry) is left out:
        # as instances it segfaults the walk like the crown did, and realised it took the
        # generate past 12 GB (build host, 2026-12-28).
        joined = nw.new_node(Nodes.JoinGeometry, input_kwargs={"Geometry": geos})
        nw.new_node(Nodes.GroupOutput, input_kwargs={"Geometry": joined})

    def grow(src, k, tris):
        """Scale a source's own mesh (Object Info reads it in its original space, so the
        object's scale would be ignored) and decimate it to about ``tris`` triangles: Infinigen's
        frond is 0.8 M vertices, and every copy of it is a separate object in the bake."""
        butil.apply_modifiers(src)
        src.data.transform(Matrix.Scale(k, 4))
        n = sum(len(f.vertices) - 2 for f in src.data.polygons)
        if n > tris:
            dec = src.modifiers.new("gu_decimate", "DECIMATE")
            dec.ratio = tris / float(n)
            butil.apply_modifiers(src)

    def place_crown(obj, params, sources):
        """Run the crown's nodes on a scratch object, read every frond and nut instance's world
        matrix from the depsgraph, and put a linked duplicate of its source there as a child of
        ``obj``. to_mesh on these geometry-node instances segfaults in Infinigen's bpy 4.2
        (build host, 2026-12-28), while a real object with shared mesh data is what TreeFactory's
        twigs already are, so the engine bakes these like any tree's foliage."""
        bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, 0))
        tmp = bpy.context.active_object
        surface.add_geomod(tmp, geometry, selection=None, attributes=[],
                           input_kwargs=dict(params, part="crown"))
        by_data = {s.data.name: s for s in sources}
        found = []
        dg = bpy.context.evaluated_depsgraph_get()
        for inst in dg.object_instances:
            if not inst.is_instance or inst.parent is None or inst.parent.original != tmp:
                continue
            data = inst.object.data
            src = by_data.get(data.name) if data is not None else None
            if src is not None:
                found.append((src, inst.matrix_world.copy()))
        butil.delete([tmp])
        kept = {}
        for src, m in found:
            if m.to_scale().length < 1e-4:          # an instance the nodes scaled to nothing
                continue
            dup = bpy.data.objects.new("%s.%03d" % (src.name, len(kept)), src.data)
            dup.matrix_world = m
            bpy.context.scene.collection.objects.link(dup)
            dup.parent = obj
            dup.matrix_parent_inverse = obj.matrix_world.inverted()
            kept[src.name] = kept.get(src.name, 0) + 1
        return kept

    def create_asset(self, params={}, **kwargs):
        params = dict(params)
        bpy.ops.mesh.primitive_plane_add(size=1, enter_editmode=False, align="WORLD",
                                         location=(0, 0, 0), scale=(1, 1, 1))
        obj = bpy.context.active_object
        lf_seed = CT.randint(0, 1000, size=(1,))[0]
        leaf = CT.LeafPalmTreeFactory(factory_seed=lf_seed).create_asset(
            {"leaf_x_curvature": CT.uniform(0.3, 0.8)})
        grow(leaf, q["frond_scale"], FROND_TRIS)
        leaf.name = "gu_coconut_frond"
        co_seed = CT.randint(0, 1000, size=(1,))[0]
        nut = CT.FruitFactoryCoconutgreen(factory_seed=co_seed).create_asset()
        grow(nut, q["nut_scale"], NUT_TRIS)
        nut.name = "gu_coconut_nut"
        params["leaf"], params["coconut"] = [leaf], [nut]
        surface.add_geomod(obj, geometry, selection=None, attributes=[],
                           input_kwargs=dict(params, part="body"))
        counts = place_crown(obj, params, [leaf, nut])
        LAST["params"]["fronds"] = counts.get(leaf.name, 0)
        LAST["params"]["nuts"] = counts.get(nut.name, 0)
        with butil.SelectObjects(obj):
            bpy.ops.object.material_slot_remove()
            bpy.ops.object.shade_flat()
        for src in (leaf, nut):                  # their data lives on in the duplicates
            bpy.data.objects.remove(src, do_unlink=True)
        return obj

    CT.geometry_coconut_tree_nodes = geometry
    CT.CoconutTreeFactory.create_asset = create_asset
    create_asset.gu_coconut = name
    return q
