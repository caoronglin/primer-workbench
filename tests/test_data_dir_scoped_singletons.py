"""Process-wide storage/service singletons must follow the active data root.

Multiple TestClient apps in one pytest process use distinct PRIMER_DATA_DIR
values. Reusing the first app's UploadRepository silently sends later uploads to
the wrong tree (chunk tests fail with FileNotFoundError; lookups miss manifests).
"""
from __future__ import annotations


def test_upload_repository_and_genome_service_follow_current_data_dir(tmp_path, monkeypatch):
    import primer3.web.repositories.upload_repository as repository_module
    import primer3.web.services.genome_service as service_module

    previous_repo = getattr(repository_module, "_repo", None)
    previous_repo_root = getattr(repository_module, "_repo_data_dir", None)
    previous_service = getattr(service_module, "_service", None)
    previous_service_root = getattr(service_module, "_service_data_dir", None)
    try:
        first_root = tmp_path / "first-app"
        second_root = tmp_path / "second-app"
        monkeypatch.setenv("PRIMER_DATA_DIR", str(first_root))
        first_repo = repository_module.get_upload_repository()
        first_service = service_module.get_genome_service()
        assert first_repo.storage.uploads_dir == first_root / "uploads"
        assert first_service._uploads is first_repo

        monkeypatch.setenv("PRIMER_DATA_DIR", str(second_root))
        second_repo = repository_module.get_upload_repository()
        second_service = service_module.get_genome_service()

        assert second_repo is not first_repo
        assert second_repo.storage.uploads_dir == second_root / "uploads"
        assert second_repo.storage.tmp_dir == second_root / "tmp"
        assert second_service is not first_service
        assert second_service._uploads is second_repo
        assert second_repo.storage.uploads_dir.is_dir()
        assert second_repo.storage.tmp_dir.is_dir()
        assert first_repo.storage.uploads_dir == first_root / "uploads"
    finally:
        # Keep this process-scoped test isolated from the rest of pytest, which
        # may already have initialized the original singleton for another root.
        repository_module._repo = previous_repo
        if hasattr(repository_module, "_repo_data_dir") or previous_repo_root is not None:
            repository_module._repo_data_dir = previous_repo_root
        service_module._service = previous_service
        if hasattr(service_module, "_service_data_dir") or previous_service_root is not None:
            service_module._service_data_dir = previous_service_root
