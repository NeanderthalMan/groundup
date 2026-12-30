"""groundup: deterministic, layered site generation.

Real or synthetic terrain, then erosion, then an ecosystem (insolation, soil, water, plant
communities, grazing pressure, fauna, shade), then a procedural plant library, then a Blender
scene with a pluggable look. See README.md.

The modules are flat and import each other by bare name (``import site_scene_kit``), and
Blender runs several of them as plain scripts (``blender -b -P site_scene_blender.py``), where
there is no package to import from. So importing ``groundup`` puts this directory at the front
of ``sys.path``; after that ``import groundup`` followed by ``import erosion_kit`` works, and so
does every module run directly from this directory.
"""

import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

from _version import __version__  # noqa: E402

__all__ = ["__version__"]
