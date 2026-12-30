"""Look plugins for the site scenes: how library models are painted, chosen by the caller.

The kit draws a scene's library models (proclib.py) with their own materials. A
*look* repaints them in another style. The kit holds no look of its own: a look is a plugin
module the caller supplies, and this module finds and checks it. A plugin is a Python module
with these three functions:

    look_for(root, variant)   plain Python, the spec side. What the look needs of one library
                              variant (``root`` the library folder, ``variant`` its library.json
                              row): a JSON-able dict, at least {"kinds": [...]}, or None to draw
                              that variant unlooked. site_scene_kit stores it on the kind as
                              ``library.look``, adding ``plugin`` (the module's file)
    prepare(path, name, look) the bpy side. Import the .glb at ``path`` and return
                              [(object, ...), ...]: the parts the look paints, already named for
                              apply() to find
    apply(scene)              the bpy side, after the build: paint what prepare() made

Which look: ``$GROUNDUP_SITE_LOOK`` (empty: none; the older ``$D5A_SITE_LOOK`` is read when it is
unset). Its value is a path to a plugin's .py file, or a name NAME, which is the module
``site_look_NAME`` on the caller's sys.path. The Blender half loads the plugin from the file the
spec names, so it needs nothing on its own path. A caller's look lives in the caller's repo, for
example a ``site_look_watercolour.py`` chosen with GROUNDUP_SITE_LOOK=watercolour.

Plain Python.
"""

import importlib
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

ENV = "GROUNDUP_SITE_LOOK"
REQUIRED = ("look_for", "prepare", "apply")

_LOADED = {}


def _check(mod, where):
    missing = [f for f in REQUIRED if not callable(getattr(mod, f, None))]
    if missing:
        raise ImportError("look plugin %s lacks %s" % (where, ", ".join(missing)))
    return mod


def load_path(path):
    """The plugin module in the file ``path`` (loaded once per path)."""
    path = os.path.abspath(path)
    if path not in _LOADED:
        name = "site_look_plugin_" + os.path.splitext(os.path.basename(path))[0]
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ImportError("no look plugin at %s" % path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _LOADED[path] = _check(mod, path)
    return _LOADED[path]


def resolve(value=None):
    """The plugin ``value`` (else $GROUNDUP_SITE_LOOK) names, or None when no look is asked for."""
    value = (paths.getenv(ENV, "") if value is None else value).strip()
    if not value:
        return None
    if value.endswith(".py"):
        return load_path(value)
    mod = importlib.import_module("site_look_" + value.lower())
    return _check(mod, value)


def plugin_file(mod):
    return os.path.abspath(mod.__file__)
