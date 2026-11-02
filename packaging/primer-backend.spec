# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for primer-backend.

Produces a standalone `primer-backend` executable that the portable release
scripts bundle as the local server entry point.

Usage:
    pyinstaller packaging/primer-backend.spec --clean --noconfirm

Output:
    dist/primer-backend/primer-backend   (Linux/macOS)
    dist/primer-backend/primer-backend.exe (Windows)
"""

import platform
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent

# Ensure the root is importable so PyInstaller can see primer3.*
sys.path.insert(0, str(ROOT))

block_cipher = None

# Hidden imports that PyInstaller misses with dynamic imports
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "fastapi",
    "pydantic",
    "multipart",
    "anyio",
    "starlette",
    # optional lazy deps used by some routes
    "openpyxl",
    "pandas",
    # Collect all primer3 subpackages explicitly
    "primer3",
    "primer3.web",
    "primer3.web.api",
    "primer3.web.api.v1",
    "primer3.web.schemas",
    "primer3.web.services",
    "primer3.web.repositories",
    "primer3.web.workers",
    "primer3.web.storage",
    "primer3.web.primer3_adapter",
    "primer3.web.genome",
    "primer3.analysis",
]

# These engines load CSV tables via package-relative paths at import/runtime.
# Collecting Python modules alone yields a healthy server but a broken synthesis
# endpoint (missing dnachisel/biotools/data/complements.csv).
datas = collect_data_files("dnachisel") + collect_data_files("python_codon_tables")

# Bundle the compiled web_assets directory if present
web_assets = ROOT / "primer3" / "web_assets"
if web_assets.exists():
    datas.append((str(web_assets), "primer3/web_assets"))

# Bundle only the host-platform NCBI BLAST+ archive; it is lazily extracted
# into the user data directory on first Primer-BLAST-style specificity run.
blast_dir = ROOT / "bin" / "blast"
if blast_dir.exists():
    host_machine = platform.machine().lower()
    native_blast_target = not (sys.platform == "darwin" and host_machine in {"arm64", "aarch64"})
    platform_token = "win64" if sys.platform.startswith("win") else ("macosx" if sys.platform == "darwin" else "linux")
    if native_blast_target:
        for archive in blast_dir.glob(f"*{platform_token}*.gz"):
            datas.append((str(archive), "bin/blast"))

# Keep optional third-party tools in the same bin/ tree when a release builder
# stages them. Only the host target is copied into the frozen application.
tool_target = (
    "windows-x86_64" if sys.platform.startswith("win")
    else (
        "macos-arm64"
        if platform.machine().lower() in {"arm64", "aarch64"}
        else "macos-x86_64"
    ) if sys.platform == "darwin"
    else "linux-x86_64"
)
tool_payloads = {
    "bowtie": [
        "bowtie", "bowtie-build", "bowtie-inspect",
        "bowtie-align-l", "bowtie-align-s",
        "bowtie-build-l", "bowtie-build-s",
        "bowtie-inspect-l", "bowtie-inspect-s",
    ],
    "samtools": ["samtools"],
    "seqkit": ["seqkit"],
}
for tool, filenames in tool_payloads.items():
    tool_dir = ROOT / "bin" / tool
    target_dir = tool_dir / tool_target
    if target_dir.is_dir():
        datas.append((str(target_dir), f"bin/{tool}"))
    else:
        # Stage only explicitly supported executables. This prevents a local
        # Conda environment at bin/bowtie/ from pulling Python and every
        # unrelated package into the frozen release.
        for filename in filenames:
            candidate = tool_dir / filename
            if candidate.is_file():
                datas.append((str(candidate), f"bin/{tool}"))
manifest = ROOT / "bin" / "tools-manifest.json"
if manifest.is_file():
    datas.append((str(manifest), "bin"))

# Primer3 config, thermodynamic parameters, and companion binaries.
src_dir = ROOT / "primer3" / "src" / "libprimer3"
required_binaries = [
    "primer3_core", "ntthal", "ntdpal", "oligotm",
    "amplicon3_core", "long_seq_tm_test",
]
# Primer3's Windows make target does not build primer3_masker. Resolve each
# required companion executable according to the host suffix, then preserve its
# executable filename inside the bundle for platform-aware callers. On Windows,
# these files must already have been produced by the MSYS2 build step.
exe_suffix = ".exe" if sys.platform.startswith("win") else ""
resolved_binaries = []
missing_binaries = []
for name in required_binaries:
    binary = src_dir / f"{name}{exe_suffix}"
    if binary.is_file():
        resolved_binaries.append(binary)
    else:
        missing_binaries.append(binary.name)
if missing_binaries:
    make_hint = "make -C primer3/src/libprimer3 clean all"
    if exe_suffix:
        make_hint += " TESTOPTS=--windows"
    raise SystemExit(
        "Missing Primer3 binaries: " + ", ".join(missing_binaries)
        + f". Run `{make_hint}` before PyInstaller."
    )
for binary in resolved_binaries:
    datas.append((str(binary), "primer3/src/libprimer3"))
for sub in ["primer3_config"]:
    p = src_dir / sub
    if p.exists():
        datas.append((str(p), f"primer3/src/libprimer3/{sub}"))

# Collect Cython binary modules (.so on POSIX, .pyd on Windows).
import glob
extension_patterns = ["*.so", "*.pyd"]
extension_files = [
    path for pattern in extension_patterns
    for path in glob.glob(str(ROOT / "primer3" / pattern))
]
binaries = [(path, "primer3") for path in extension_files]

# Collect all pure-Python sources under primer3/ (excluding __pycache__, src C sources, web_assets)
primer3_tree = Tree(
    str(ROOT / "primer3"),
    prefix="primer3",
    excludes=["__pycache__", "*.pyc", "*.c", "*.h", "*.o", "*.a", "web_assets"],
)

a = Analysis(
    [str(ROOT / "packaging" / "primer-backend-entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Stuff we don't need in the desktop binary
        "tkinter", "pytest", "pip", "setuptools", "wheel",
        "IPython", "jupyter", "notebook",
        "matplotlib", "scipy",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Merge the primer3 Python source tree into the bundle
a.datas.extend(primer3_tree)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="primer-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,  # console for logging; the carrier captures or hides it on Windows
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="primer-backend",
)
