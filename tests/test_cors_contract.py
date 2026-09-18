"""Contract tests for the CORS origins setting and .env empty-value semantics.

These are the Batch A regression tests from plan.md (2026-09-16 audit):
they must fail before the fixes and pass after them.
"""
from __future__ import annotations

import pytest

from primer3.web.settings import Settings


class TestCorsOriginsSetting:
    """PRIMER_CORS_ORIGINS must be a real Settings field, not os.getenv."""

    def test_env_var_maps_to_settings_field(self, monkeypatch):
        monkeypatch.setenv(
            "PRIMER_CORS_ORIGINS",
            "http://localhost:5173, http://127.0.0.1:3080",
        )
        settings = Settings(_env_file=None)
        assert settings.cors_origins == [
            "http://localhost:5173",
            "http://127.0.0.1:3080",
        ]

    def test_default_cors_origins_do_not_include_unknown_ports(self, monkeypatch):
        monkeypatch.delenv("PRIMER_CORS_ORIGINS", raising=False)
        settings = Settings(_env_file=None)
        assert settings.cors_origins == [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]

    def test_wildcard_origin_is_rejected(self, monkeypatch):
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", "*")
        with pytest.raises(ValueError, match="PRIMER_CORS_ORIGINS"):
            Settings(_env_file=None)

    def test_wildcard_inside_list_is_rejected(self, monkeypatch):
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", "http://localhost:5173, *")
        with pytest.raises(ValueError, match="PRIMER_CORS_ORIGINS"):
            Settings(_env_file=None)

    def test_list_input_is_preserved(self):
        settings = Settings(_env_file=None, cors_origins=[" http://localhost:5173 "])
        assert settings.cors_origins == ["http://localhost:5173"]

    @pytest.mark.parametrize("value", ["", " ", ", ,"])
    def test_empty_list_disables_cross_origin_access(self, monkeypatch, value):
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", value)
        assert Settings(_env_file=None).cors_origins == []

    def test_list_items_are_not_silently_discarded(self):
        with pytest.raises(ValueError):
            Settings(_env_file=None, cors_origins=[None])

    def test_blank_entries_are_dropped(self, monkeypatch):
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", ", http://localhost:5173, ,")
        assert Settings(_env_file=None).cors_origins == ["http://localhost:5173"]


class TestLocalDataRootEmptyValue:
    """PRIMER_LOCAL_DATA_ROOT= (empty) must mean unset, not the CWD."""

    def test_empty_env_value_falls_back_to_data_dir(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setenv("PRIMER_LOCAL_DATA_ROOT", "")
        settings = Settings(_env_file=None)
        assert settings.local_data_dir == tmp_path / "data" / "local-data"

    @pytest.mark.parametrize("value", ["", "  ", None])
    def test_blank_constructor_value_is_unset(self, value):
        assert Settings(_env_file=None, local_data_root=value).local_data_root is None

    def test_explicit_root_is_kept(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setenv("PRIMER_LOCAL_DATA_ROOT", str(tmp_path / "refs"))
        settings = Settings(_env_file=None)
        assert settings.local_data_dir == tmp_path / "refs"


class TestDotenvCorsOrigins:
    """PRIMER_CORS_ORIGINS in .env must work like every other setting."""

    def test_dotenv_value_is_loaded(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text(
            "PRIMER_CORS_ORIGINS=http://example.test\n", encoding="utf-8"
        )
        # Process env would win over .env; make sure it is absent.
        monkeypatch.delenv("PRIMER_CORS_ORIGINS", raising=False)
        settings = Settings()
        assert settings.cors_origins == ["http://example.test"]

    def test_environment_overrides_dotenv_including_empty(self, monkeypatch, tmp_path):
        dotenv = tmp_path / ".env"
        dotenv.write_text("PRIMER_CORS_ORIGINS=http://example.test\n", encoding="utf-8")
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", "http://localhost:5173")
        assert Settings(_env_file=dotenv).cors_origins == ["http://localhost:5173"]
        monkeypatch.setenv("PRIMER_CORS_ORIGINS", "")
        assert Settings(_env_file=dotenv).cors_origins == []

    def test_dotenv_blank_path_and_cors_application_wiring(self, monkeypatch, tmp_path):
        from fastapi.testclient import TestClient

        from primer3.web.app import create_app

        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("PRIMER_CORS_ORIGINS", raising=False)
        monkeypatch.delenv("PRIMER_LOCAL_DATA_ROOT", raising=False)
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        (tmp_path / ".env").write_text(
            "PRIMER_CORS_ORIGINS=http://example.test\nPRIMER_LOCAL_DATA_ROOT=\n",
            encoding="utf-8",
        )
        assert Settings().local_data_dir == tmp_path / "data" / "local-data"
        # Health requests need no shared executor/lifespan; avoid singleton side effects.
        client = TestClient(create_app())
        try:
            response = client.get("/api/v1/health", headers={"Origin": "http://example.test"})
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == "http://example.test"
            assert response.headers["access-control-allow-credentials"] == "true"
        finally:
            client.close()
