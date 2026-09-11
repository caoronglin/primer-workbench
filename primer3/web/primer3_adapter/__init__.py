"""Primer3 adapter abstraction - wraps Cython bindings and subprocess runner."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# libprimer3 thermoanalysis is not reentrant: native calls use process-global
# scratch state. Keep configuration and the corresponding call atomic.
_THERMO_NATIVE_LOCK = threading.RLock()

_THERMO_CAPABILITY = "thermodynamics"
_SUBPROCESS_THERMO_REASON = "subprocess_thermo_not_supported"

# Try Cython bindings first (absolute imports for reliability)
_bindings_available = False
_core_module = None

try:
    from primer3 import bindings as _bindings
    from primer3 import thermoanalysis as _thermoanalysis
    _bindings_available = True
except (ImportError, Exception):
    logger.warning("Cython bindings not available, will fall back to subprocess")

try:
    from primer3 import core as _core_module
except (ImportError, Exception):
    _core_module = None


class Primer3Runner:
    """Abstract interface for running Primer3 operations."""

    def capabilities(self) -> dict[str, Any]:
        """Describe capabilities without implying unsupported fallbacks."""
        return {
            "backend": type(self).__name__.removesuffix("Runner").lower(),
            "primer_design": False,
            "thermodynamics": False,
        }

    def design_primers(self, seq_args: dict[str, Any], global_args: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def calc_tm(self, sequence: str, **kwargs) -> float:
        raise NotImplementedError

    def calc_hairpin(self, sequence: str, **kwargs) -> dict[str, Any]:
        raise NotImplementedError

    def calc_homodimer(self, sequence: str, **kwargs) -> dict[str, Any]:
        raise NotImplementedError

    def calc_heterodimer(self, seq1: str, seq2: str, **kwargs) -> dict[str, Any]:
        raise NotImplementedError

    def calc_end_stability(self, seq1: str, seq2: str, **kwargs) -> dict[str, Any]:
        raise NotImplementedError


class BindingsRunner(Primer3Runner):
    """Uses in-process Cython bindings (fast, default)."""

    def __init__(self):
        if not _bindings_available:
            raise RuntimeError("Cython bindings not available")
        # Create a fresh ThermoAnalysis instance to avoid shared mutable state
        self._thermo = _thermoanalysis.ThermoAnalysis()
        # Cache of the last applied thermo conditions (see _configure_thermo).
        self._applied_thermo_args: tuple | None = None
        self._thermo_args_applied = False

    def capabilities(self) -> dict[str, Any]:
        return {
            "backend": "bindings",
            "primer_design": True,
            "thermodynamics": True,
        }

    def design_primers(self, seq_args: dict, global_args: dict) -> dict:
        return _bindings.design_primers(seq_args, global_args)

    def calc_tm(self, sequence: str, **kwargs) -> float:
        with _THERMO_NATIVE_LOCK:
            self._configure_thermo(**kwargs)
            return self._thermo.calc_tm(sequence)

    def calc_hairpin(self, sequence: str, **kwargs) -> dict:
        with _THERMO_NATIVE_LOCK:
            self._configure_thermo(**kwargs)
            return self._thermo.calc_hairpin(sequence)

    def calc_homodimer(self, sequence: str, **kwargs) -> dict:
        with _THERMO_NATIVE_LOCK:
            self._configure_thermo(**kwargs)
            return self._thermo.calc_homodimer(sequence)

    def calc_heterodimer(self, seq1: str, seq2: str, **kwargs) -> dict:
        with _THERMO_NATIVE_LOCK:
            self._configure_thermo(**kwargs)
            return self._thermo.calc_heterodimer(seq1, seq2)

    def calc_end_stability(self, seq1: str, seq2: str, **kwargs) -> dict:
        with _THERMO_NATIVE_LOCK:
            self._configure_thermo(**kwargs)
            return self._thermo.calc_end_stability(seq1, seq2)

    def _configure_thermo(
        self,
        mv_conc=50.0,
        dv_conc=1.5,
        dntp_conc=None,
        dna_conc=50.0,
        dmso_conc=0.0,
        dmso_fact=0.6,
        formamide_conc=0.0,
        annealing_temp_c=-10.0,
        temp_c=37.0,
        max_nn_length=60,
        max_loop=30,
        tm_method="santalucia",
        salt_correction_method=None,
        salt_corrections_method="santalucia",
        **_kw,
    ):
        """Apply the complete Primer3 ThermoAnalysis condition set.

        Primer3-py exposes these through set_thermo_args. Falling back
        to attribute assignment keeps lightweight test doubles and older
        bindings usable while ensuring the installed 2.x bindings receive
        magnesium, dNTP, solvent, nearest-neighbor, and salt-model settings.

        The arguments are identical for every default call, and a design
        request issues thousands of thermo calls, so the resolved tuple is
        compared against the last applied one before touching the native
        structure.
        """
        salt_method = salt_correction_method or salt_corrections_method
        if dntp_conc is None:
            dntp_conc = 0.6 if os.getenv("PRIMER_LEGACY_DNTP") == "1" else 0.25
        resolved = (
            mv_conc, dv_conc, dntp_conc, dna_conc, dmso_conc, dmso_fact,
            formamide_conc, annealing_temp_c, temp_c, max_nn_length, max_loop,
            tm_method, salt_method,
        )
        if resolved == self._applied_thermo_args and self._thermo_args_applied:
            return
        args = {
            "mv_conc": mv_conc,
            "dv_conc": dv_conc,
            "dntp_conc": dntp_conc,
            "dna_conc": dna_conc,
            "dmso_conc": dmso_conc,
            "dmso_fact": dmso_fact,
            "formamide_conc": formamide_conc,
            "annealing_temp_c": annealing_temp_c,
            "temp_c": temp_c,
            "max_nn_length": max_nn_length,
            "max_loop": max_loop,
            "tm_method": tm_method,
            "salt_corrections_method": salt_method,
        }
        setter = getattr(self._thermo, "set_thermo_args", None)
        if callable(setter):
            setter(**args)
        else:
            for key, value in args.items():
                if key == "salt_corrections_method":
                    key = "salt_correction_method"
                setattr(self._thermo, key, value)
        self._applied_thermo_args = resolved
        self._thermo_args_applied = True


class SubprocessRunner(Primer3Runner):
    """Use primer3_core for design; thermo operations are unsupported."""

    def __init__(self, core_path: str | None = None):
        self._core_path = core_path
        if core_path and os.path.exists(core_path):
            try:
                os.chmod(core_path, 0o755)
            except Exception:
                pass

    def capabilities(self) -> dict[str, Any]:
        return {
            "backend": "subprocess",
            "primer_design": _core_module is not None,
            # primer3_core's Boulder interface designs primers but does not
            # expose the thermo operations represented by Primer3Runner.
            "thermodynamics": False,
            "thermodynamics_reason": _SUBPROCESS_THERMO_REASON,
        }

    def _thermo_unavailable(self, operation: str):
        from ..errors import Primer3Error

        return Primer3Error(
            f"Thermodynamic operation '{operation}' is unavailable for the subprocess runner; "
            "the subprocess adapter has no safe companion-binary implementation.",
            details={
                "capability": _THERMO_CAPABILITY,
                "operation": operation,
                "runner": "subprocess",
                "reason": _SUBPROCESS_THERMO_REASON,
            },
        )

    def design_primers(self, seq_args: dict, global_args: dict) -> dict:
        if _core_module is None:
            from ..errors import Primer3Error
            raise Primer3Error(
                "Primer3 engine not available. Cython bindings not loaded and primer3_core binary not found."
            )
        return _core_module.design_primers_core(seq_args, global_args, core_path=self._core_path)

    def calc_tm(self, sequence: str, **kwargs) -> float:
        raise self._thermo_unavailable("calc_tm")

    def calc_hairpin(self, sequence: str, **kwargs) -> dict:
        raise self._thermo_unavailable("calc_hairpin")

    def calc_homodimer(self, sequence: str, **kwargs) -> dict:
        raise self._thermo_unavailable("calc_homodimer")

    def calc_heterodimer(self, seq1: str, seq2: str, **kwargs) -> dict:
        raise self._thermo_unavailable("calc_heterodimer")

    def calc_end_stability(self, seq1: str, seq2: str, **kwargs) -> dict:
        raise self._thermo_unavailable("calc_end_stability")


class RunnerPool:
    """Pool of Primer3 runners with one runner per thread (thread-local).

    Each calling thread gets its own dedicated runner instance to avoid
    shared mutable state in BindingsRunner (which mutates ThermoAnalysis
    parameters between calls).
    """

    def __init__(self, use_bindings: bool = True, core_path: str | None = None, pool_size: int = 4):
        self._use_bindings = use_bindings
        self._core_path = core_path
        self._pool_size = pool_size
        self._local = threading.local()
        self._runners: list[Primer3Runner] = []
        self._lock = threading.Lock()
        self._init_runners()

    def _init_runners(self):
        # Pre-create a pool of runners for back-compat; actual per-thread
        # instances are created lazily in get()
        for _ in range(self._pool_size):
            self._runners.append(self._create_runner())

    def _create_runner(self) -> Primer3Runner:
        if self._use_bindings and _bindings_available:
            try:
                return BindingsRunner()
            except Exception:
                logger.warning("Failed to create bindings runner, falling back")
        # Default core path
        core_path = self._core_path
        if not core_path:
            # Look for bundled binary
            pkg_dir = Path(__file__).parent.parent
            core_name = "primer3_core.exe" if os.name == "nt" else "primer3_core"
            candidate = pkg_dir / "src" / "libprimer3" / core_name
            if candidate.exists():
                core_path = str(candidate)
        return SubprocessRunner(core_path=core_path)

    def get(self) -> Primer3Runner:
        """Get a runner dedicated to the calling thread (thread-safe)."""
        runner = getattr(self._local, "runner", None)
        if runner is None:
            runner = self._create_runner()
            self._local.runner = runner
        return runner


# Global pool instance (lazy init, thread-safe)
_pool: RunnerPool | None = None
_pool_lock = threading.Lock()


def get_runner_pool() -> RunnerPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                from ..settings import get_settings
                settings = get_settings()
                _pool = RunnerPool(
                    use_bindings=settings.use_bindings,
                    core_path=settings.primer3_core_path,
                    pool_size=settings.max_workers,
                )
    return _pool


def get_runner() -> Primer3Runner:
    return get_runner_pool().get()
