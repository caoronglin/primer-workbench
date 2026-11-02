"""Keep pyproject.toml and requirements.txt dependency declarations in sync.

`requirements.txt` is the pinned input for the container/release path, while
`pyproject.toml` carries the runtime ranges used by `pip install -e .`.
These tests fail when a dependency is added to only one side, when a pin no
longer satisfies its declared range, or when a new specifier/marker needs
explicit handling.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_SPECIFIER_RE = re.compile(r"^(>=|<=|==|>|<)\s*([0-9][0-9A-Za-z.\-+]*)$")


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def split_requirement(text: str) -> tuple[str, str, str]:
    """Return (normalized name, specifier string, marker string)."""
    match = re.match(r"^\s*([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*?)\s*(?:;\s*(.*))?$", text.strip())
    assert match, f"Unparseable requirement: {text!r}"
    name, _extras, specifiers, marker = match.groups()
    return normalize_name(name), specifiers or "", marker or ""


def parse_specifiers(specifiers: str) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for chunk in specifiers.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = _SPECIFIER_RE.match(chunk)
        assert match, (
            f"Unsupported specifier {chunk!r}; extend tests/test_dependency_contract.py "
            "instead of leaving the comparison incomplete."
        )
        parsed.append((match.group(1), match.group(2)))
    return parsed


def version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def satisfies(version: str, specifiers: str) -> bool:
    current = version_tuple(version)
    for operator, expected in parse_specifiers(specifiers):
        target = version_tuple(expected)
        if operator == ">=" and not current >= target:
            return False
        if operator == "<=" and not current <= target:
            return False
        if operator == ">" and not current > target:
            return False
        if operator == "<" and not current < target:
            return False
        if operator == "==" and not current == target:
            return False
    return True


def read_pyproject_dependencies() -> dict[str, str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps: dict[str, str] = {}
    for text in data["project"]["dependencies"]:
        name, specifiers, _marker = split_requirement(text)
        deps[name] = specifiers
    return deps


def read_dev_dependencies() -> dict[str, str]:
    return _read_optional_dependencies("dev")


def read_cloning_dependencies() -> dict[str, str]:
    return _read_optional_dependencies("cloning")


def read_synthesis_dependencies() -> dict[str, str]:
    return _read_optional_dependencies("synthesis")


def _read_optional_dependencies(extra: str) -> dict[str, str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = data["project"].get("optional-dependencies", {}).get(extra, [])
    deps: dict[str, str] = {}
    for text in declared:
        name, specifiers, _marker = split_requirement(text)
        deps[name] = specifiers
    return deps


def read_requirements() -> dict[str, str]:
    """Return pinned name -> version for `name==version` lines."""
    pins: dict[str, str] = {}
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, specifiers, _marker = split_requirement(line)
        match = re.fullmatch(r"==\s*([0-9][0-9A-Za-z.\-+]*)", specifiers.strip())
        assert match, f"requirements.txt must pin with ==, got: {line!r}"
        pins[name] = match.group(1)
    return pins


class TestDependencyContract:
    def test_every_runtime_dependency_is_pinned_in_requirements(self):
        runtime = read_pyproject_dependencies()
        pins = read_requirements()
        missing = sorted(set(runtime) - set(pins))
        assert missing == [], f"Runtime dependencies missing from requirements.txt: {missing}"

    def test_every_pin_satisfies_its_declared_range(self):
        runtime = read_pyproject_dependencies()
        extras = {**read_dev_dependencies(), **read_cloning_dependencies(), **read_synthesis_dependencies()}
        pins = read_requirements()
        declared = {**runtime, **extras}
        mismatches = {
            name: {"pin": pins[name], "declared": declared[name]}
            for name in sorted(set(declared) & set(pins))
            if not satisfies(pins[name], declared[name])
        }
        assert mismatches == {}, f"Pins outside the declared range: {mismatches}"

    def test_requirements_has_no_unknown_packages(self):
        allowed = (
            set(read_pyproject_dependencies())
            | set(read_dev_dependencies())
            | set(read_cloning_dependencies())
            | set(read_synthesis_dependencies())
        )
        unknown = sorted(set(read_requirements()) - allowed)
        assert unknown == [], f"requirements.txt pins undeclared packages: {unknown}"

    def test_no_environment_markers_in_declarations(self):
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        declared = (
            list(data["project"]["dependencies"])
            + [text for group in data["project"].get("optional-dependencies", {}).values()
               for text in group]
        )
        marked = [entry for entry in declared if ";" in entry]
        assert marked == [], (
            f"Environment markers found in pyproject dependencies: {marked}; "
            "extend tests/test_dependency_contract.py to evaluate them."
        )

    def test_cloning_extra_provides_the_enzyme_library(self):
        # The cloning check degrades to `available: false` when the extra is
        # absent, so the extra must exist and must actually name Biopython.
        assert "biopython" in read_cloning_dependencies()


def test_synthesis_extra_provides_the_solver_and_its_seed_source():
    """The back-translation seed only works if numpy is there.

    DnaChisel's `reverse_translate` draws from `numpy.random.randint`, and
    `randomize_codons` defaults to False. Without numpy the seed a caller
    supplies would be recorded in the report and control nothing, which is
    worse than not offering a seed at all.
    """
    declared = read_synthesis_dependencies()
    assert "dnachisel" in declared, "the solver must be declared, not assumed present"
    assert "numpy" in declared, "the seed has to reach the RNG that actually draws"
    assert "biopython" in declared, "the independent recheck needs its own translation and enzyme code"
