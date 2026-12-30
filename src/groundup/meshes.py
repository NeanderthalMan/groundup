#!/usr/bin/env python3
"""Premade meshes — the one intake every pinned mesh comes through, animal or figure. NO bpy.

The world was first ruled 100% procedural; that was amended 2026-09-13 — "definitely okay with
premade models, as long as they can fit into our procedural methodology". The fauna work cashed that out first, inside `fauna_build.py` and `fauna.check_animals`. This
module lifts the parts that were never about animals out of there, so a head or a hand comes
in under exactly the same rules a horse does:

  * A MESH IS AN INPUT PINNED BY HASH. The bytes live in the caller's media vault; git
    holds `<path>.md`, the sidecar, with the sha256. `fetch` refuses bytes whose digest is not
    that one — whether they came down from the vault, out of the local cache, or were sitting
    on disk already — and refuses a sidecar that records no digest at all, because a mesh with
    nothing to be compared against is not pinned.
  * THE LICENCE MUST PERMIT A COMMERCIAL RELEASE. CC0, CC-BY with its credit line, or a paid
    Standard licence; never NonCommercial, editorial-only, a game rip, or an upload with no
    stated licence (a rule since 2026-09-13). `licence_problems` also refuses a table and a sidecar
    that disagree about the licence, and a CC-BY mesh whose sidecar carries no `attribution:`
    — the sidecar's credit line is the one copy a release prints.
  * MOTION IS CODE. Nothing here moves anything. A format that can carry baked animation has
    it stripped by whoever builds it (`fauna_build.append`); an OBJ cannot carry any.

`read_obj` is here because OBJ is the one mesh format that needs no Blender to read, which is
what lets a premade head be fitted and measured by plain python3 before a render (`mesh_fit`).
"""
import os
import sys
from pathlib import Path

LIB = os.path.dirname(os.path.abspath(__file__))
if LIB not in sys.path:
    sys.path.insert(0, LIB)
import paths  # noqa: E402

# Mesh paths are relative to the caller's project (paths.project_root()), read when needed.

# A shot that ships may only carry these (surveyed 2026-09-13). The two
# Generated-* strings are meshes an image-to-mesh engine made from the caller's own plates; both
# engines' output was admitted on 2026-12-18. TripoSR is MIT. Hunyuan3D-2 is
# under the Tencent Hunyuan 3D 2.0 Community License (release 2025-01-21; ~/tools/Hunyuan3D-2/
# LICENSE at engine commit f8db630). §4(d) says Tencent "claims no rights in Outputs You
# generate", but the territory exclusion DOES reach the output, whatever an earlier reading
# said. Definition (l) makes the Territory "worldwide … excluding the territory of the European
# Union, United Kingdom and South Korea", and §5(c) reads: "You must not use, reproduce,
# modify, distribute, or display the Tencent Hunyuan 3D 2.0 Works, Output or results of the
# Tencent Hunyuan 3D 2.0 Works outside the Territory." Making a mesh in Canada is licensed.
# Publishing anything that shows one where it can be seen or bought in the EU, UK or South
# Korea is not. Whether the string stays admitted is the publisher's call.
GENERATED_LICENCES = ("Generated-Hunyuan3D-2", "Generated-TripoSR-MIT")
COMMERCIAL_LICENCES = ("CC0-1.0", "CC-BY-4.0", "Sketchfab-Standard") + GENERATED_LICENCES
# ...and these ones only with the credit line in the sidecar.
ATTRIBUTION_LICENCES = ("CC-BY-4.0",)
# ...and a generated mesh only with what made it: the provenance.json fields that say exactly
# which plate, engine and seed, so it can be made again and traced back to its plate.
GENERATED_PROVENANCE = ("generator_engine", "generator_commit", "generator_input_sha256",
                        "generator_seed")


class MeshError(RuntimeError):
    """A pinned mesh cannot be used: unpinned, changed under its sidecar, or not licensed to ship."""


def _vault():
    """The caller's media vault module (``media_vault``: SIDECAR_SUFFIX, read_sidecar, fetch,
    sha256, is_lfs_pointer, MediaVaultError). It is found on sys.path, after the folder
    $GROUNDUP_MEDIA_VAULT names is put at its front. The library ships none."""
    extra = paths.getenv("GROUNDUP_MEDIA_VAULT")
    if extra and extra not in sys.path:
        sys.path.insert(0, extra)
    try:
        import media_vault
    except ImportError as e:
        raise MeshError("no media_vault module: put the caller's on sys.path or name its folder "
                        "in $GROUNDUP_MEDIA_VAULT (%s)" % e) from e
    return media_vault


def sidecar_path(path, root=None):
    return os.path.join(root or paths.project_root(), path + _vault().SIDECAR_SUFFIX)


def sidecar(path, root=None):
    """The sidecar's front matter for a repo-relative mesh path. Raises MeshError if absent."""
    mv = _vault()
    side = sidecar_path(path, root)
    if not os.path.isfile(side):
        raise MeshError(f"no sidecar at {path}{mv.SIDECAR_SUFFIX} - the pinned mesh cannot be "
                        "fetched from the media vault")
    return mv.read_sidecar(side)


# --- the licence -------------------------------------------------------------

def licence_problems(asset, root=None, allow_noai=False):
    """Why a pinned asset may not ship, as strings. Empty when it may.

    `asset` needs `path` and `licence`. Reports rather than raises, so a shot with three bad
    meshes hears about all three. `allow_noai` exists for the fauna sculpts CGreature tags
    `noai`, which the pipeline README admits as Blender-only inputs; nothing else passes it.
    """
    problems = []
    lic = asset.get("licence")
    if lic not in COMMERCIAL_LICENCES:
        problems.append(f"{asset['path']} is licensed {lic}, which does not permit a commercial "
                        "release")
    try:
        front = sidecar(asset["path"], root)
    except MeshError as e:
        return problems + [str(e)]
    if not front.get("sha256"):
        problems.append(f"{asset['path']}.md records no sha256 - the mesh is not pinned")
    if front.get("licence") != lic:
        problems.append(f"{asset['path']}.md says the licence is {front.get('licence')} and the "
                        f"table says {lic} - one of them is wrong, and it decides what may ship")
    if lic in ATTRIBUTION_LICENCES and not front.get("attribution"):
        problems.append(f"{asset['path']} is {lic} and its sidecar carries no attribution: line - "
                        "a release cannot print a credit nobody recorded")
    if lic in GENERATED_LICENCES:
        missing = [k for k in GENERATED_PROVENANCE if front.get(k) in (None, "")]
        if missing:
            problems.append(f"{asset['path']} is {lic} and its sidecar is missing {missing} - "
                            "a generated mesh ships only with the record of what made it")
    if (asset.get("noai") or front.get("noai")) and not allow_noai:
        problems.append(f"{asset['path']} is tagged noai, which the intake does not admit here")
    return problems


def pinned_asset_problems(rec):
    """Why a pinned image asset (an HDRI or a PBR material) may not ship, as strings.

    `rec` is the record `polyhaven.py` or `ambientcg.py` returns from
    `fetch_pinned`: those assets are pinned in a committed JSON table and re-fetched from their
    source, not vaulted with a `.md` sidecar, so `licence_problems` cannot read them. The rule is
    the same one: a licence on the commercial list, a credit line where the licence
    needs one, and a sha256 on every file, because an unpinned file is not the file that was
    judged.
    """
    name = "%s %s" % (rec.get("source") or "asset", rec.get("id"))
    problems = []
    lic = rec.get("licence")
    if lic not in COMMERCIAL_LICENCES or lic in GENERATED_LICENCES:
        problems.append(f"{name} is licensed {lic}, which does not permit a commercial release")
    if lic in ATTRIBUTION_LICENCES and not rec.get("credit"):
        problems.append(f"{name} is {lic} and carries no credit line")
    files = rec.get("files") or ()
    if not files:
        problems.append(f"{name} has no files")
    for f in files:
        sha = f.get("sha256") or ""
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            problems.append(f"{name} {f.get('name')} records no sha256 - it is not pinned")
    return problems


# --- fetch and verify --------------------------------------------------------

def fetch(path, root=None):
    """(local path, sha256) of a pinned mesh, refused unless the bytes are the pinned bytes.

    `path` is repo-relative. The vault's own fetch returns a file already on disk untouched and
    trusts a cached copy it cannot hash against anything, so the digest is checked HERE, on
    whatever came back, every time.
    """
    mv = _vault()
    root = root or paths.project_root()
    want = sidecar(path, root).get("sha256")
    if not want:
        raise MeshError(f"{path}.md records no sha256 - refusing a mesh that is not pinned")
    on_disk = Path(root) / path
    was_pointer = on_disk.is_file() and mv.is_lfs_pointer(on_disk)
    try:
        local = Path(mv.fetch(on_disk, root=Path(root)))
    except mv.MediaVaultError as e:
        if was_pointer:
            # The vault treats a pointer as absent and re-downloads; with no vault copy that
            # surfaces as "download failed". Say what the file on disk actually is.
            raise MeshError(f"{path}: {on_disk} is a git-LFS pointer, not the mesh, and the vault "
                            f"has no copy ({e}) - fetch from a checkout with real bytes") from e
        raise MeshError(f"{path}: {e}") from e
    if mv.is_lfs_pointer(local):
        raise MeshError(f"{path}: {local} is a git-LFS pointer, not the mesh - fetch from a "
                        "checkout with real bytes, never publish or fetch through a pointer")
    got = mv.sha256(local)
    if got != want:
        raise MeshError(f"{path}: sha256 {got[:12]} is not the pinned {want[:12]} - the mesh "
                        "changed under its sidecar")
    return str(local), got


# --- OBJ ---------------------------------------------------------------------

def read_obj(path, group=None):
    """(verts, faces) from a Wavefront OBJ: `v` and `f` lines only, re-indexed compactly.

    `group` keeps only the faces under that `g` name (MakeHuman's base mesh carries its skin as
    `body` beside ~170 helper and joint groups). Texture and normal indices are dropped: the
    watercolour surface is procedural and recomputes normals.
    """
    verts, faces, cur = [], [], None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            t = line.split()
            if not t:
                continue
            if t[0] == "v":
                verts.append((float(t[1]), float(t[2]), float(t[3])))
            elif t[0] == "g":
                cur = " ".join(t[1:])
            elif t[0] == "f" and (group is None or cur == group):
                face = []
                for tok in t[1:]:
                    i = int(tok.split("/")[0])
                    face.append(i - 1 if i > 0 else len(verts) + i)
                faces.append(face)
    if not faces:
        raise MeshError(f"{path}: no faces" + (f" in group {group!r}" if group else ""))
    remap, out_v = {}, []
    out_f = []
    for f in faces:
        nf = []
        for i in f:
            if i not in remap:
                remap[i] = len(out_v)
                out_v.append(verts[i])
            nf.append(remap[i])
        out_f.append(tuple(nf))
    return out_v, out_f
