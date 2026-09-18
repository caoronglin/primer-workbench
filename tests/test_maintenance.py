"""Batch C regression tests: retention sweeps, private data dirs, cookie/log config.

See plan.md (2026-09-16) P2-4 / P2-5 / P3-1 / P3-5.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from primer3.web.maintenance import prune_directory_cache, run_maintenance
from primer3.web.settings import Settings


def _aged(path: Path, seconds: float) -> None:
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))


class TestDirectoryCachePruning:
    def test_keeps_newest_entries_and_removes_the_rest(self, tmp_path):
        cache = tmp_path / "bowtie_windows"
        for index in range(5):
            entry = cache / f"window{index}"
            entry.mkdir(parents=True)
            _aged(entry, 3600 * (5 - index))

        removed = prune_directory_cache(cache, 2)

        assert removed == 3
        assert sorted(p.name for p in cache.iterdir()) == ["window3", "window4"]

    def test_zero_limit_disables_pruning(self, tmp_path):
        cache = tmp_path / "bowtie_windows"
        (cache / "window0").mkdir(parents=True)
        assert prune_directory_cache(cache, 0) == 0
        assert (cache / "window0").is_dir()

    def test_missing_directory_is_not_an_error(self, tmp_path):
        assert prune_directory_cache(tmp_path / "absent", 4) == 0

    def test_loose_files_are_left_alone(self, tmp_path):
        cache = tmp_path / "bowtie_windows"
        cache.mkdir()
        (cache / "manifest.json").write_text("{}", encoding="utf-8")
        (cache / "window0").mkdir()
        assert prune_directory_cache(cache, 1) == 0
        assert (cache / "manifest.json").is_file()


class TestMaintenanceSweep:
    def _settings(self, tmp_path, monkeypatch, **env) -> Settings:
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return Settings(_env_file=None)

    def test_stale_uploads_are_removed_and_fresh_ones_kept(self, tmp_path, monkeypatch):
        settings = self._settings(tmp_path, monkeypatch, PRIMER_UPLOAD_TTL_HOURS="72")
        settings.ensure_dirs()
        stale = settings.tmp_dir / "stale-upload"
        fresh = settings.tmp_dir / "fresh-upload"
        stale.mkdir(parents=True)
        fresh.mkdir(parents=True)
        _aged(stale, 73 * 3600)

        summary = run_maintenance(settings)

        assert summary["uploads"] == 1
        assert not stale.exists()
        assert fresh.exists()

    def test_window_caches_are_pruned_per_genome(self, tmp_path, monkeypatch):
        settings = self._settings(tmp_path, monkeypatch, PRIMER_BOWTIE_WINDOW_CACHE_LIMIT="2")
        settings.ensure_dirs()
        for genome in ("aa/genome-a", "bb/genome-b"):
            cache = settings.uploads_dir / genome / "bowtie_windows"
            for index in range(3):
                entry = cache / f"window{index}"
                entry.mkdir(parents=True)
                _aged(entry, 60 * (3 - index))

        summary = run_maintenance(settings)

        assert summary["windows"] == 2
        for genome in ("aa/genome-a", "bb/genome-b"):
            kept = sorted(p.name for p in (settings.uploads_dir / genome / "bowtie_windows").iterdir())
            assert kept == ["window1", "window2"]

    def test_sweep_is_idempotent(self, tmp_path, monkeypatch):
        settings = self._settings(tmp_path, monkeypatch)
        settings.ensure_dirs()
        assert run_maintenance(settings) == {"uploads": 0, "windows": 0}


class TestPrivateDataDirectories:
    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits are not enforced on Windows")
    def test_ensure_dirs_creates_private_directories(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "private"))
        settings = Settings(_env_file=None)
        settings.ensure_dirs()
        for directory in (
            settings.data_dir,
            settings.local_data_dir,
            settings.uploads_dir,
            settings.jobs_dir,
            settings.tmp_dir,
        ):
            assert directory.is_dir()
            assert (directory.stat().st_mode & 0o777) == 0o700, directory

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits are not enforced on Windows")
    def test_existing_directory_is_not_rechmodded(self, tmp_path, monkeypatch):
        target = tmp_path / "existing"
        target.mkdir(mode=0o755)
        os.chmod(target, 0o755)
        monkeypatch.setenv("PRIMER_DATA_DIR", str(target))
        Settings(_env_file=None).ensure_dirs()
        assert (target.stat().st_mode & 0o777) == 0o755


class TestJobOwnerCookieSecurity:
    def _client(self, monkeypatch, tmp_path, base_url):
        from primer3.web.app import create_app

        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        return TestClient(create_app(), base_url=base_url)

    def test_https_requests_get_a_secure_cookie(self, monkeypatch, tmp_path):
        client = self._client(monkeypatch, tmp_path, "https://workbench.example")
        response = client.get("/api/v1/health")
        cookie = response.headers["set-cookie"]
        assert "Secure" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=lax" in cookie

    def test_http_requests_keep_the_cookie_usable(self, monkeypatch, tmp_path):
        client = self._client(monkeypatch, tmp_path, "http://127.0.0.1:8000")
        response = client.get("/api/v1/health")
        assert "Secure" not in response.headers["set-cookie"]


class TestRuntimeSettings:
    def test_log_level_is_normalised_and_validated(self, monkeypatch):
        monkeypatch.setenv("PRIMER_LOG_LEVEL", "debug")
        assert Settings(_env_file=None).log_level == "DEBUG"
        with pytest.raises(ValueError, match="log_level"):
            Settings(_env_file=None, log_level="chatty")

    def test_log_level_maps_to_logging_levels(self):
        from primer3.web.logging import resolve_log_level

        assert resolve_log_level("debug") == 10
        assert resolve_log_level("INFO") == 20
        with pytest.raises(ValueError):
            resolve_log_level("loud")

    @pytest.mark.parametrize(("value", "expected"), [("0", 0.0), ("3600", 3600.0)])
    def test_cleanup_interval_is_configurable(self, monkeypatch, value, expected):
        monkeypatch.setenv("PRIMER_CLEANUP_INTERVAL_SECONDS", value)
        assert Settings(_env_file=None).cleanup_interval_seconds == expected

    def test_cleanup_interval_rejects_negative_values(self):
        with pytest.raises(ValueError, match="cleanup_interval_seconds"):
            Settings(_env_file=None, cleanup_interval_seconds=-1)

    def test_window_cache_limit_rejects_negative_values(self):
        with pytest.raises(ValueError, match="bowtie_window_cache_limit"):
            Settings(_env_file=None, bowtie_window_cache_limit=-1)
