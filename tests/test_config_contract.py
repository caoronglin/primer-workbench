"""Configuration contract: env names, aliases, CLI precedence, and docs.

The application has four configuration surfaces (CLI flags, environment
variables / .env, Docker deploy files, and the Settings model). These tests
keep the documented names, the accepted aliases, and the CLI precedence in
sync; failures here mean a documented variable no longer works or a real
variable is no longer documented.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from pydantic import AliasChoices

from primer3.web import parse_cli_args, should_open_browser
from primer3.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]

# Real environment variables that intentionally do not map to a Settings field.
NON_SETTINGS_ENV_WHITELIST = {
    "PRIMER_CORS_ORIGINS",  # read directly in app.py while the app is built
    "PRIMER_HOST",          # frozen/portable backend entry point only
    "PRIMER_PORT",          # frozen/portable backend entry point only
}


def env_names_for(field_name: str, field) -> set[str]:
    """Return every env var name a Settings field accepts."""
    alias = field.validation_alias
    if isinstance(alias, AliasChoices):
        return set(alias.choices)
    if isinstance(alias, str):
        return {alias}
    return {f"PRIMER_{field_name.upper()}"}


def all_settings_env_names() -> set[str]:
    names: set[str] = set()
    for field_name, field in Settings.model_fields.items():
        names |= env_names_for(field_name, field)
    return names


def readme_table_env_names() -> set[str]:
    names: set[str] = set()
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        match = re.match(r"\|\s*`([A-Z0-9_]+)`", line)
        if match and match.group(1).startswith("PRIMER"):
            names.add(match.group(1))
    return names


def env_example_names() -> set[str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^([A-Z][A-Z0-9_]+)=", text, re.MULTILINE))


def build_settings(monkeypatch, **env) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


class TestEnvironmentNames:
    def test_web_port_and_open_browser_relolve_from_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_WEB_PORT="9123", PRIMER_OPEN_BROWSER="false")
        assert settings.web_port == 9123
        assert settings.open_browser is False

    def test_core_path_accepts_canonical_name(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER3_CORE_PATH="/canonical/primer3_core")
        assert settings.primer3_core_path == "/canonical/primer3_core"

    def test_core_path_accepts_derived_name(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_PRIMER3_CORE_PATH="/derived/primer3_core")
        assert settings.primer3_core_path == "/derived/primer3_core"

    def test_core_path_canonical_name_wins(self, monkeypatch):
        settings = build_settings(
            monkeypatch,
            PRIMER3_CORE_PATH="/canonical/primer3_core",
            PRIMER_PRIMER3_CORE_PATH="/derived/primer3_core",
        )
        assert settings.primer3_core_path == "/canonical/primer3_core"

    def test_thermo_cache_accepts_canonical_name(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_THERMO_CACHE_SIZE="123")
        assert settings.thermo_cache_size == 123

    def test_thermo_cache_accepts_legacy_name(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_THERMO_CACHE="456")
        assert settings.thermo_cache_size == 456

    def test_thermo_cache_canonical_name_wins(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_THERMO_CACHE_SIZE="123", PRIMER_THERMO_CACHE="456")
        assert settings.thermo_cache_size == 123


class TestCliPrecedence:
    def test_port_default_comes_from_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_WEB_PORT="9123")
        assert parse_cli_args([], settings).port == 9123

    def test_explicit_port_overrides_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_WEB_PORT="9123")
        assert parse_cli_args(["--port", "9999"], settings).port == 9999

    def test_host_default_comes_from_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_WEB_HOST="0.0.0.0")
        assert parse_cli_args([], settings).host == "0.0.0.0"

    def test_no_browser_flag_wins(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_OPEN_BROWSER="true")
        args = parse_cli_args(["--no-browser"], settings)
        assert should_open_browser(args, settings) is False

    def test_open_browser_defaults_to_enabled(self, monkeypatch):
        settings = build_settings(monkeypatch)
        args = parse_cli_args([], settings)
        assert should_open_browser(args, settings) is True

    def test_open_browser_false_from_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_OPEN_BROWSER="false")
        args = parse_cli_args([], settings)
        assert should_open_browser(args, settings) is False


class TestDocumentedConfiguration:
    def test_readme_table_names_are_settings_or_whitelisted(self):
        allowed = all_settings_env_names() | NON_SETTINGS_ENV_WHITELIST
        unknown = readme_table_env_names() - allowed
        assert unknown == set(), f"README documents unknown variables: {sorted(unknown)}"

    def test_env_example_names_are_settings_or_whitelisted(self):
        allowed = all_settings_env_names() | NON_SETTINGS_ENV_WHITELIST
        unknown = env_example_names() - allowed
        assert unknown == set(), f".env.example defines unknown variables: {sorted(unknown)}"

    def test_every_settings_field_is_documented(self):
        documented = readme_table_env_names() | env_example_names()
        missing = {
            field_name: sorted(env_names_for(field_name, field))
            for field_name, field in Settings.model_fields.items()
            if not (env_names_for(field_name, field) & documented)
        }
        assert missing == {}, f"Settings fields missing from docs: {missing}"


class TestModuleEntryPoint:
    def test_python_m_primer3_web_help(self):
        result = subprocess.run(
            [sys.executable, "-m", "primer3.web", "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=ROOT,
        )
        assert result.returncode == 0, result.stderr
        assert "--port" in result.stdout
        assert "--no-browser" in result.stdout
