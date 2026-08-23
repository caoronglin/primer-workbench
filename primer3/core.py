# Copyright (C) 2026. Ben Pruitt & Nick Conway
# See LICENSE for full GPLv2 license.
'''
primer3.core
~~~~~~~~~~~~

Small subprocess wrapper for the bundled Primer3 ``primer3_core`` binary.

'''
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict

from primer3 import argdefaults

LOCAL_DIR = Path(__file__).resolve().parent
LIBPRIMER3_DIR = LOCAL_DIR / 'src' / 'libprimer3'
PRIMER3_CORE_PATH = LIBPRIMER3_DIR / (
    'primer3_core.exe' if os.name == 'nt' else 'primer3_core'
)
THERMO_PARAMS_PATH = LIBPRIMER3_DIR / 'primer3_config'


class Primer3CoreError(RuntimeError):
    '''Raised when ``primer3_core`` cannot complete a design request.'''


def primer3_core_available() -> bool:
    '''Return whether the bundled ``primer3_core`` executable is available.'''
    return PRIMER3_CORE_PATH.is_file() and os.access(PRIMER3_CORE_PATH, os.X_OK)


def primer3_core_version() -> str:
    '''Return the bundled Primer3 core version string when available.'''
    if not primer3_core_available():
        return 'primer3_core unavailable'
    try:
        completed = subprocess.run(
            [str(PRIMER3_CORE_PATH), '--help'],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 'primer3_core unavailable'
    output = completed.stdout.decode('utf-8', errors='replace')
    match = re.search(r'This is primer3 \(([^)]+)\)', output)
    return match.group(1) if match else output.strip().splitlines()[-1]


def design_primers(
        seq_args: Dict[str, Any],
        global_args: Dict[str, Any],
        timeout_seconds: int = 60,
) -> Dict[str, Any]:
    '''Design primers with the bundled Primer3 command-line core.'''
    if not primer3_core_available():
        raise Primer3CoreError('Bundled primer3_core executable is unavailable')

    p3_args = dict(global_args)
    p3_args.update(seq_args)
    p3_args.setdefault(
        'PRIMER_THERMODYNAMIC_PARAMETERS_PATH',
        str(THERMO_PARAMS_PATH),
    )
    input_bytes = argdefaults.format_boulder_io(p3_args)

    try:
        with tempfile.TemporaryDirectory(prefix='primer3-core-') as temp_dir:
            completed = subprocess.run(
                [
                    str(PRIMER3_CORE_PATH),
                    '--default_version=2',
                    '--io_version=4',
                ],
                input=input_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=temp_dir,
                check=False,
                timeout=timeout_seconds,
            )
    except subprocess.TimeoutExpired as exc:
        raise Primer3CoreError('primer3_core timed out') from exc
    except OSError as exc:
        raise Primer3CoreError(str(exc)) from exc

    output = completed.stdout or b''
    result = argdefaults.parse_boulder_io(output)
    if completed.returncode != 0 and not result:
        message = output.decode('utf-8', errors='replace').strip()
        raise Primer3CoreError(message or 'primer3_core failed')
    if 'PRIMER_ERROR' in result:
        raise Primer3CoreError(str(result['PRIMER_ERROR']))
    return result
