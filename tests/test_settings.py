from __future__ import annotations


def test_default_upload_limit_supports_large_genomes(monkeypatch):
    monkeypatch.delenv("PRIMER_MAX_UPLOAD_SIZE", raising=False)

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)

    assert settings.max_upload_size == 8 * 1024 * 1024 * 1024
    assert settings.max_upload_size > 2148532224


def test_default_parse_and_decompression_limits(monkeypatch):
    import pytest

    monkeypatch.delenv("PRIMER_MAX_PARSE_SIZE", raising=False)
    monkeypatch.delenv("PRIMER_MAX_EXPANDED_SIZE", raising=False)
    monkeypatch.delenv("PRIMER_MAX_COMPRESSION_RATIO", raising=False)

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)

    assert settings.max_parse_size == 256 * 1024 * 1024
    assert settings.max_expanded_size == 8 * 1024 * 1024 * 1024
    assert settings.max_compression_ratio == 200
    # Layered budget: upload >= expanded >= parse.
    assert settings.max_parse_size <= settings.max_expanded_size
    assert settings.max_parse_size <= settings.max_upload_size

    for field in ("max_expanded_size", "max_compression_ratio"):
        with pytest.raises(ValueError, match=field):
            Settings(_env_file=None, **{field: 0})
        with pytest.raises(ValueError, match=field):
            Settings(_env_file=None, **{field: -1})

    with pytest.raises(ValueError, match="max_expanded_size"):
        Settings(_env_file=None, max_expanded_size=settings.max_parse_size - 1)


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


class TestDataDirPrecedence:
    """``PRIMER_DATA_DIR`` from ``.env`` must survive the CLI default rule.

    ``main()`` calls ``_resolve_data_dir()`` *before* ``Settings()``, and it
    injects a CWD-derived path into ``os.environ``.  Settings ranks
    ``os.environ`` above its dotenv source, so the injection outranked the
    operator's ``.env`` entry: with ``PRIMER_DATA_DIR=/opt/from-dotenv`` in
    ``.env`` the workbench still resolved to ``$CWD/primer-data`` and created a
    fresh empty tree there, making the previous uploads look deleted.
    """

    def test_dotenv_value_wins_over_the_cwd_default(self, tmp_path, monkeypatch):
        import os

        from primer3.web import _resolve_data_dir
        from primer3.web.settings import Settings

        work = tmp_path / "work"
        work.mkdir()
        (work / ".env").write_text(
            f"PRIMER_DATA_DIR={tmp_path / 'from-dotenv'}\n", encoding="utf-8"
        )
        monkeypatch.delenv("PRIMER_DATA_DIR", raising=False)
        monkeypatch.chdir(work)

        _resolve_data_dir()
        settings = Settings()

        assert str(settings.data_dir) == str(tmp_path / "from-dotenv")
        # The resolved value is also what main() prints.
        assert os.environ["PRIMER_DATA_DIR"] == str(tmp_path / "from-dotenv")

    def test_real_environment_still_wins_over_dotenv(self, tmp_path, monkeypatch):
        import os

        from primer3.web import _resolve_data_dir
        from primer3.web.settings import Settings

        work = tmp_path / "work"
        work.mkdir()
        (work / ".env").write_text(
            f"PRIMER_DATA_DIR={tmp_path / 'from-dotenv'}\n", encoding="utf-8"
        )
        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "from-env"))
        monkeypatch.chdir(work)

        _resolve_data_dir()
        settings = Settings()

        assert str(settings.data_dir) == str(tmp_path / "from-env")
        assert os.environ["PRIMER_DATA_DIR"] == str(tmp_path / "from-env")

    def test_cwd_default_still_applies_without_any_configuration(self, tmp_path, monkeypatch):
        import os

        from primer3.web import _resolve_data_dir
        from primer3.web.settings import Settings

        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.delenv("PRIMER_DATA_DIR", raising=False)
        monkeypatch.chdir(work)

        _resolve_data_dir()
        settings = Settings()

        assert str(settings.data_dir) == str(work / "primer-data")
        assert os.environ["PRIMER_DATA_DIR"] == str(work / "primer-data")

    def test_blank_dotenv_value_does_not_win(self, tmp_path, monkeypatch):
        import os

        from primer3.web import _resolve_data_dir
        from primer3.web.settings import Settings

        work = tmp_path / "work"
        work.mkdir()
        (work / ".env").write_text("PRIMER_DATA_DIR=   \n", encoding="utf-8")
        monkeypatch.delenv("PRIMER_DATA_DIR", raising=False)
        monkeypatch.chdir(work)

        _resolve_data_dir()
        settings = Settings()

        assert str(settings.data_dir) == str(work / "primer-data")
        assert os.environ["PRIMER_DATA_DIR"] == str(work / "primer-data")
