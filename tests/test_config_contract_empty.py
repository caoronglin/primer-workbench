"""An empty environment value must read as "not set", not as a configured "".

``.env.example`` documents every optional override as a commented-in blank
line (``PRIMER_BLASTN_BIN=``), which is what an operator copies.  pydantic
treats that blank as a present value, and with ``AliasChoices`` the *first*
alias wins -- so the blank canonical name permanently shadowed the legacy
``PRIMER_BLAST_BIN`` path the same file documents two lines below, and the
explicitly configured binary was dropped with no error and no log.

The same class of shadowing applies to every ``AliasChoices`` field, so the fix
belongs in the settings source rather than in one field.
"""
from __future__ import annotations

import pytest


def _build_settings(env_file, **env):
    from primer3.web.settings import Settings

    return Settings(_env_file=env_file, **env)


@pytest.fixture
def env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


class TestEmptyValueIsNotAConfiguredValue:
    def test_blank_canonical_does_not_shadow_the_legacy_alias(self, env_file, monkeypatch):
        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        env_file.write_text(
            "PRIMER_BLASTN_BIN=\nPRIMER_BLAST_BIN=/opt/ncbi-blast-2.17.0+/bin/blastn\n",
            encoding="utf-8",
        )

        settings = _build_settings(env_file)

        assert settings.blastn_bin == "/opt/ncbi-blast-2.17.0+/bin/blastn"

    def test_blank_canonical_in_the_real_environment_also_defers(self, env_file, monkeypatch):
        monkeypatch.setenv("PRIMER_BLASTN_BIN", "")
        monkeypatch.setenv("PRIMER_BLAST_BIN", "/opt/ncbi-blast-2.17.0+/bin/blastn")

        settings = _build_settings(env_file)

        assert settings.blastn_bin == "/opt/ncbi-blast-2.17.0+/bin/blastn"

    def test_whitespace_only_is_treated_as_blank(self, env_file, monkeypatch):
        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        env_file.write_text("PRIMER_BLASTN_BIN=   \nPRIMER_BLAST_BIN=/opt/blastn\n", encoding="utf-8")

        settings = _build_settings(env_file)

        assert settings.blastn_bin == "/opt/blastn"

    def test_a_real_value_still_wins_over_the_alias(self, env_file, monkeypatch):
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        env_file.write_text(
            "PRIMER_BLASTN_BIN=/canonical/blastn\nPRIMER_BLAST_BIN=/legacy/blastn\n",
            encoding="utf-8",
        )

        settings = _build_settings(env_file)

        assert settings.blastn_bin == "/canonical/blastn"

    def test_both_blank_falls_back_to_the_default(self, env_file, monkeypatch):
        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        env_file.write_text("PRIMER_BLASTN_BIN=\nPRIMER_BLAST_BIN=\n", encoding="utf-8")

        settings = _build_settings(env_file)

        assert settings.blastn_bin is None

    def test_the_other_alias_field_behaves_the_same_way(self, env_file, monkeypatch):
        monkeypatch.delenv("PRIMER_THERMO_CACHE_SIZE", raising=False)
        monkeypatch.delenv("PRIMER_THERMO_CACHE", raising=False)
        env_file.write_text("PRIMER_THERMO_CACHE_SIZE=\nPRIMER_THERMO_CACHE=4321\n", encoding="utf-8")

        settings = _build_settings(env_file)

        assert settings.thermo_cache_size == 4321

    def test_a_blank_optional_string_is_not_a_configured_path(self, env_file, monkeypatch):
        """A field with no alias keeps the blank shape it always had.

        ``samtools_bin`` declares no alias, so the blank-alias rule does not
        apply and the value stays falsy rather than being normalised to None.
        That is the pre-existing shape every consumer tests for truthiness;
        what matters is that a blank is never mistaken for a real path.
        """
        monkeypatch.delenv("PRIMER_SAMTOOLS_BIN", raising=False)
        env_file.write_text("PRIMER_SAMTOOLS_BIN=\n", encoding="utf-8")

        settings = _build_settings(env_file)

        assert not settings.samtools_bin

    def test_a_blank_scalar_without_an_alias_still_reports_the_blank(self, env_file, monkeypatch):
        """No alias, no rewrite -- so the blank reaches the typed field.

        Pinned to keep the alias rule from being read as a global one: blank is
        a real value for several settings here (CORS off, local data root
        unset), so only aliased fields are normalised.
        """
        monkeypatch.delenv("PRIMER_WEB_PORT", raising=False)
        env_file.write_text("PRIMER_WEB_PORT=\n", encoding="utf-8")

        with pytest.raises(ValueError):
            _build_settings(env_file)

    def test_a_blank_scalar_with_an_alias_does_not_become_a_parse_error(self, env_file, monkeypatch):
        """``.env.example`` ships blank lines for aliased scalars too."""
        monkeypatch.delenv("PRIMER_THERMO_CACHE_SIZE", raising=False)
        env_file.write_text("PRIMER_THERMO_CACHE_SIZE=\n", encoding="utf-8")

        settings = _build_settings(env_file)

        assert settings.thermo_cache_size == 10000

    def test_the_shipped_env_example_still_resolves_every_documented_alias(self, env_file, monkeypatch):
        """The regression guard is bound to the file the README tells you to copy."""
        from pathlib import Path

        example = Path(__file__).resolve().parents[1] / ".env.example"
        text = example.read_text(encoding="utf-8")
        assert "PRIMER_BLASTN_BIN=" in text, "the documented setup must keep the blank line"

        monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
        monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
        env_file.write_text(
            text + "\nPRIMER_BLAST_BIN=/opt/ncbi-blast-2.17.0+/bin/blastn\n",
            encoding="utf-8",
        )

        settings = _build_settings(env_file)

        assert settings.blastn_bin == "/opt/ncbi-blast-2.17.0+/bin/blastn"
