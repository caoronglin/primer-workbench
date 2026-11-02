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

import pytest
from pydantic import AliasChoices, ValidationError

from primer3.web import parse_cli_args, should_open_browser
from primer3.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]

# Real environment variables that intentionally do not map to a Settings field.
NON_SETTINGS_ENV_WHITELIST = {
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

    def test_blastn_bin_accepts_canonical_name(self, monkeypatch):
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        settings = build_settings(monkeypatch, PRIMER_BLASTN_BIN="/canonical/blastn")
        assert settings.blastn_bin == "/canonical/blastn"

    def test_blastn_bin_accepts_legacy_alias(self, monkeypatch):
        # PRIMER_BLAST_BIN is a documented alias, not a raw os.getenv shadow read.
        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        settings = build_settings(monkeypatch, PRIMER_BLAST_BIN="/legacy/blastn")
        assert settings.blastn_bin == "/legacy/blastn"

    def test_blastn_bin_canonical_name_wins(self, monkeypatch):
        settings = build_settings(
            monkeypatch,
            PRIMER_BLASTN_BIN="/canonical/blastn",
            PRIMER_BLAST_BIN="/legacy/blastn",
        )
        assert settings.blastn_bin == "/canonical/blastn"

    def test_blastn_bin_field_name_kwarg_takes_effect(self, monkeypatch):
        # Regression (V9): once blastn_bin declared a validation_alias, pydantic
        # stopped accepting the field name as a constructor key and silently
        # dropped the value. populate_by_name restores it.
        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        assert Settings(_env_file=None, blastn_bin="/x/blastn").blastn_bin == "/x/blastn"


class TestUploadLimitEnvironment:
    """Direct env-read assertions for the decompression-bomb limit settings.

    ``PRIMER_MAX_EXPANDED_SIZE`` / ``PRIMER_MAX_COMPRESSION_RATIO`` used to be
    covered only indirectly by the documentation guard (I4); a typo in either
    name would have kept the guard green while the variable silently did
    nothing.
    """

    def test_expanded_size_and_ratio_resolve_from_environment(self, monkeypatch):
        settings = build_settings(
            monkeypatch,
            PRIMER_MAX_EXPANDED_SIZE="536870912",
            PRIMER_MAX_COMPRESSION_RATIO="37",
        )
        assert settings.max_expanded_size == 536870912
        assert settings.max_compression_ratio == 37

    def test_new_limit_field_name_kwargs_still_work(self, monkeypatch):
        settings = Settings(
            _env_file=None,
            max_expanded_size=536870912,
            max_compression_ratio=11,
        )
        assert settings.max_expanded_size == 536870912
        assert settings.max_compression_ratio == 11

    @pytest.mark.parametrize("value", ["0", "-1"])
    def test_expanded_size_must_be_positive(self, monkeypatch, value):
        with pytest.raises(ValidationError, match="max_expanded_size must be positive"):
            build_settings(monkeypatch, PRIMER_MAX_EXPANDED_SIZE=value)

    @pytest.mark.parametrize("value", ["0", "-200"])
    def test_compression_ratio_must_be_positive(self, monkeypatch, value):
        with pytest.raises(ValidationError, match="max_compression_ratio must be positive"):
            build_settings(monkeypatch, PRIMER_MAX_COMPRESSION_RATIO=value)

    def test_parse_size_must_not_exceed_upload_size(self, monkeypatch):
        with pytest.raises(ValidationError, match="max_parse_size must not exceed max_upload_size"):
            build_settings(
                monkeypatch,
                PRIMER_MAX_UPLOAD_SIZE="1024",
                PRIMER_MAX_PARSE_SIZE="2048",
                PRIMER_MAX_EXPANDED_SIZE="4096",
            )

    def test_expanded_size_must_not_be_smaller_than_parse_size(self, monkeypatch):
        with pytest.raises(ValidationError, match="max_expanded_size must not be smaller than max_parse_size"):
            build_settings(
                monkeypatch,
                PRIMER_MAX_UPLOAD_SIZE="8192",
                PRIMER_MAX_PARSE_SIZE="4096",
                PRIMER_MAX_EXPANDED_SIZE="1024",
            )

    def test_consistent_upload_limits_are_accepted(self, monkeypatch):
        settings = build_settings(
            monkeypatch,
            PRIMER_MAX_UPLOAD_SIZE="8192",
            PRIMER_MAX_PARSE_SIZE="4096",
            PRIMER_MAX_EXPANDED_SIZE="4096",
            PRIMER_MAX_COMPRESSION_RATIO="1",
        )
        assert (
            settings.max_upload_size,
            settings.max_parse_size,
            settings.max_expanded_size,
            settings.max_compression_ratio,
        ) == (8192, 4096, 4096, 1)

    def test_production_defaults_are_the_documented_values(self):
        settings = Settings(_env_file=None)
        assert settings.max_upload_size == 8 * 1024 * 1024 * 1024
        assert settings.max_parse_size == 256 * 1024 * 1024
        assert settings.max_expanded_size == 8 * 1024 * 1024 * 1024
        assert settings.max_compression_ratio == 200


class TestGeneCdsMemoryBudget:
    """``gene_cds_max_in_memory_cds_rows`` gates the two-pass CDS extraction."""

    def test_default_is_the_documented_row_budget(self):
        assert Settings(_env_file=None).gene_cds_max_in_memory_cds_rows == 500000

    def test_resolves_from_environment(self, monkeypatch):
        settings = build_settings(monkeypatch, PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS="0")
        assert settings.gene_cds_max_in_memory_cds_rows == 0

    def test_field_name_kwarg_still_works(self):
        assert Settings(_env_file=None, gene_cds_max_in_memory_cds_rows=0).gene_cds_max_in_memory_cds_rows == 0

    def test_zero_is_allowed_and_means_always_two_pass(self, monkeypatch):
        assert build_settings(monkeypatch, PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS="0") \
            .gene_cds_max_in_memory_cds_rows == 0

    @pytest.mark.parametrize("value", ["-1", "-500000"])
    def test_negative_budget_is_rejected(self, monkeypatch, value):
        with pytest.raises(ValidationError, match="gene_cds_max_in_memory_cds_rows must not be negative"):
            build_settings(monkeypatch, PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS=value)


class TestFieldNameConstruction:
    """By-field-name kwargs must work for fields that declare aliases.

    ``model_config.populate_by_name`` is model-wide (pydantic has no per-field
    switch), so pin the shared contract and check it did not also widen
    environment resolution.
    """

    ALIASED_ENV_NAMES = (
        "PRIMER_BLASTN_BIN",
        "PRIMER_BLAST_BIN",
        "PRIMER_THERMO_CACHE_SIZE",
        "PRIMER_THERMO_CACHE",
        "PRIMER3_CORE_PATH",
        "PRIMER_PRIMER3_CORE_PATH",
    )

    @classmethod
    def _clear_aliased_env(cls, monkeypatch) -> None:
        for name in cls.ALIASED_ENV_NAMES:
            monkeypatch.delenv(name, raising=False)

    def test_aliased_fields_accept_field_name_kwargs(self, monkeypatch):
        self._clear_aliased_env(monkeypatch)
        settings = Settings(
            _env_file=None,
            blastn_bin="/x/blastn",
            thermo_cache_size=321,
            primer3_core_path="/x/primer3_core",
        )
        assert settings.blastn_bin == "/x/blastn"
        assert settings.thermo_cache_size == 321
        assert settings.primer3_core_path == "/x/primer3_core"

    def test_populate_by_name_does_not_widen_environment_names(self, monkeypatch):
        # populate_by_name accepts the Python field name as a *constructor*
        # kwarg only; it must not become an accepted (un-prefixed) env var.
        self._clear_aliased_env(monkeypatch)
        monkeypatch.setenv("blastn_bin", "/not-an-env-var")
        assert Settings(_env_file=None).blastn_bin is None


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
