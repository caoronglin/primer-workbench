"""Setuptools build entry for platform-specific Primer3 extensions."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_py import build_py as _build_py


def _compile_args() -> list[str]:
    if os.name == "nt":
        return ["/O2"]
    return [
        "-Wno-error=declaration-after-statement",
        "-Wno-unused-function",
        "-O2",
    ]


def _link_args() -> list[str]:
    return [] if os.name == "nt" else ["-lm"]



class CleanWebAssetsBuildPy(_build_py):
    """Prune stale Vite hashes before copying current package data."""

    def run(self) -> None:
        shutil.rmtree(Path(self.build_lib) / "primer3" / "web_assets", ignore_errors=True)
        super().run()


ext_modules = [
    Extension(
        "primer3.p3helpers",
        sources=["primer3/p3helpers.c"],
        include_dirs=["primer3"],
        extra_compile_args=_compile_args(),
    ),
    Extension(
        "primer3.thermoanalysis",
        sources=[
            "primer3/thermoanalysis.c",
            "primer3/src/libprimer3/dpal.c",
            "primer3/src/libprimer3/libprimer3flex.c",
            "primer3/src/libprimer3/oligotm.c",
            "primer3/src/libprimer3/p3_seq_lib.c",
            "primer3/src/libprimer3/read_boulder.c",
            "primer3/src/libprimer3/thal_parameters.c",
            "primer3/src/libprimer3/masker.c",
            "primer3/src/libprimer3/thalflex.c",
            "primer3/src/libprimer3/format_output.c",
            "primer3/src/libprimer3/print_boulder.c",
            "primer3/src/libprimer3/amplicontm.c",
        ],
        include_dirs=[
            "primer3",
            "primer3/src",
            "primer3/src/libprimer3",
            "primer3/src/libprimer3/klib",
        ],
        extra_compile_args=_compile_args(),
        extra_link_args=_link_args(),
    ),
]

setup(ext_modules=ext_modules, cmdclass={"build_py": CleanWebAssetsBuildPy})
