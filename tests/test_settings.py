from __future__ import annotations


def test_default_upload_limit_supports_large_genomes(monkeypatch):
    monkeypatch.delenv("PRIMER_MAX_UPLOAD_SIZE", raising=False)

    from primer3.web.settings import Settings

    settings = Settings(_env_file=None)

    assert settings.max_upload_size == 4 * 1024 * 1024 * 1024
    assert settings.max_upload_size > 2148532224
