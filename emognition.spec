# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
# PyInstaller build spec for Emognition.
#
# Why a hand-written spec (not just `pyinstaller script.py`)? PsychoPy and its
# audio/visual backends are PyInstaller's worst-case: hundreds of data files,
# compiled extensions (PsychoToolbox, libsndfile via soundfile), and lots of
# dynamic imports PyInstaller's static analysis can't see. We therefore
# force-collect the troublesome packages wholesale with collect_all(), and bundle
# our own assets/ tree.
#
# Build (one directory, recommended for PsychoPy):
#     pyinstaller emognition.spec
# Result: dist/emognition/emognition   (run with --selfcheck to verify the bundle)

import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = []
binaries = []
hiddenimports = []

# Note: the macOS psychtoolbox wheel (3.0.22.2, universal2: Apple Silicon and
# Intel) is "delocated" — it ships libusb in psychtoolbox/.dylibs/ and links
# PortAudio statically — so collect_all() below pulls everything PsychHID and
# PsychPortAudio need, and PyInstaller rewrites their @loader_path references.
# No manual dylib bundling is required.

# Packages PyInstaller can't figure out on its own -> grab everything.
for pkg in (
    "psychopy",
    "psychtoolbox",
    "pyglet",
    "soundfile",      # bundles libsndfile
    "freetype",       # freetype-py, used by PsychoPy text
    "questplus",
    "json_tricks",
    "openpyxl",       # ships .xlsx template files that static analysis misses
    "fpdf",           # fpdf2's import name (data: an sRGB ICC profile for PDF/A)
    "imageio_ffmpeg", # video stimuli: its binaries/ folder holds the ffmpeg program
):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# macOS: PsychoPy's window backend imports AppKit as it loads, and
# psychopy.iohub (reached from core.quit()) imports objc -- that's PyObjC. Its
# framework wrappers load lazily, which static analysis only partly follows, so
# take them whole.
if sys.platform == "darwin":
    for pkg in ("objc", "Foundation", "CoreFoundation", "AppKit", "Quartz"):
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden

# The audio backend we actually use is imported lazily by PsychoPy -- since
# 2026.2 by name, from prefs.hardware["audioLib"], for both the Sound and the
# speaker device behind it -- so static analysis never sees these imports.
hiddenimports += ["psychopy.sound.backend_ptb",
                  "psychopy.hardware.speaker.speaker_psychtoolbox"]
# psychopy.core.quit() -> psychopy.iohub -> pythoncom (Windows COM; pywin32).
hiddenimports += ["pythoncom", "pywintypes"]
# Report writers and naming module are imported lazily from app.py.
hiddenimports += [
    "emognition.reports",
    "emognition.naming",
    "emognition.audio",
]

# Our own package + its asset tree (audio clips, audiovisual samples, emoticon
# images, backgrounds), and the notices that go with them.
# Output of a developer's own runs (calibrated copies, imported databases:
# gitignored *_calibrated/ and *_emognition/ folders) is left out.
hiddenimports += collect_submodules("emognition")
for entry in sorted(os.listdir("assets")):
    if not entry.endswith(("_calibrated", "_emognition")):
        source = os.path.join("assets", entry)
        datas.append((source, os.path.join("assets", entry) if os.path.isdir(source) else "assets"))
datas += [("LICENSE", "."), ("THIRD_PARTY_NOTICES.md", ".")]

a = Analysis(
    ["scripts/emognition_launcher.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # Drop heavyweight packages PsychoPy only imports lazily for features we
    # don't use (its own movie players, camera, the Coder IDE, Arrow/HDF5 data
    # export). This is the difference between a ~1.1 GB and a ~0.55 GB bundle.
    # wxPython is likewise unused (we build the UI on PyQt6). Video stimuli need
    # only imageio-ffmpeg's ffmpeg program (collected above, ~30 MB), not these.
    excludes=[
        "wx",
        "cv2", "opencv_python",          # camera / OpenCV
        "ffpyplayer", "moviepy", "proglog",  # PsychoPy's movie playback
        "pyarrow", "tables", "numexpr", "blosc2",  # Arrow / HDF5 data export
        "jedi", "parso", "IPython",      # Coder IDE autocomplete
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="emognition",
    debug=False,
    strip=False,
    upx=False,
    console=True,       # keep a console during bring-up so errors are visible
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="emognition",
)
