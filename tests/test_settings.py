from __future__ import annotations


def test_default_upload_limit_supports_large_genomes(monkeypatch):
    monkeypatch.delenv("PRIMER_MAX_UPLOAD_SIZE", raising=False)

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)

    assert settings.max_upload_size == 4 * 1024 * 1024 * 1024
    assert settings.max_upload_size > 2148532224



def test_scheduler_settings_have_safe_defaults_and_validate_bounds():
    import pytest

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)
    assert settings.max_workers >= 1
    assert settings.job_queue_size >= 0
    assert settings.job_io_workers >= 1
    assert settings.job_external_workers >= 1
    assert settings.job_progress_persist_interval >= 0

    with pytest.raises(ValueError):
        Settings(_env_file=None, max_workers=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, job_queue_size=-1)
