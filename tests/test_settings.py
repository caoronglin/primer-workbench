from __future__ import annotations


def test_default_upload_limit_supports_large_genomes(monkeypatch):
    monkeypatch.delenv("PRIMER_MAX_UPLOAD_SIZE", raising=False)

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)

    assert settings.max_upload_size == 4 * 1024 * 1024 * 1024
    assert settings.max_upload_size > 2148532224


def test_bowtie_build_timeout_is_configurable_and_finite(monkeypatch):
    import pytest

    from primer3.web.settings import Settings

    monkeypatch.delenv("PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS", raising=False)
    assert Settings(_env_file=None).bowtie_build_timeout_seconds == 4 * 60 * 60

    monkeypatch.setenv("PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS", "17")
    assert Settings(_env_file=None).bowtie_build_timeout_seconds == 17

    for value in ("0", "-1"):
        monkeypatch.setenv("PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS", value)
        with pytest.raises(ValueError, match="bowtie_build_timeout_seconds"):
            Settings(_env_file=None)

    with pytest.raises(ValueError, match="bowtie_build_timeout_seconds"):
        Settings(_env_file=None, bowtie_build_timeout_seconds=0)
    with pytest.raises(ValueError, match="bowtie_build_timeout_seconds"):
        Settings(_env_file=None, bowtie_build_timeout_seconds=-1)


def test_bowtie_build_threads_are_configurable_and_bounded(monkeypatch):
    import pytest

    from primer3.web.settings import Settings

    monkeypatch.delenv("PRIMER_BOWTIE_BUILD_THREADS", raising=False)
    assert Settings(_env_file=None).bowtie_build_threads == 4

    monkeypatch.setenv("PRIMER_BOWTIE_BUILD_THREADS", "2")
    assert Settings(_env_file=None).bowtie_build_threads == 2
    monkeypatch.setenv("PRIMER_BOWTIE_BUILD_THREADS", "16")
    assert Settings(_env_file=None).bowtie_build_threads == 16

    for value in ("0", "-1", "17"):
        monkeypatch.setenv("PRIMER_BOWTIE_BUILD_THREADS", value)
        with pytest.raises(ValueError, match="bowtie_build_threads"):
            Settings(_env_file=None)

    with pytest.raises(ValueError, match="bowtie_build_threads"):
        Settings(_env_file=None, bowtie_build_threads=0)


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
