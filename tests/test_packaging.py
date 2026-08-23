"""Release-carrier regression tests for the supported PyInstaller workflow."""

from pathlib import Path


def test_current_pyinstaller_spec_requires_runtime_data_and_source_binaries():
    spec = Path("packaging/primer-backend.spec").read_text(encoding="utf-8")

    assert "primer-backend-entry.py" in spec
    assert '"primer3/web_assets"' in spec
    assert '"primer3_config"' in spec
    assert "required_binaries" in spec
    assert "primer3_core" in spec
    assert "make -C primer3/src/libprimer3 clean all" in spec
    assert "primer3.web" in spec
    assert "so_files = glob.glob" in spec


def test_current_packaged_entry_sets_runtime_data_dir_and_starts_app():
    entry = Path("packaging/primer-backend-entry.py").read_text(encoding="utf-8")

    assert "PRIMER_DATA_DIR" in entry
    assert "PRIMER_PORT" in entry
    assert "_MEIPASS" in entry
    assert '"primer3.web.app:create_app"' in entry
    assert "uvicorn.run" in entry


def test_tag_workflow_builds_and_publishes_the_documented_portable_asset():
    workflow = Path(".github/workflows/build-desktop.yml").read_text(encoding="utf-8")

    assert 'tags: ["v*"]' in workflow
    assert "contents: write" in workflow
    assert "ubuntu-22.04" in workflow
    assert "make -C primer3/src/libprimer3 clean all" in workflow
    assert "npm run lint" in workflow
    assert "bash scripts/build-portable.sh" in workflow
    assert "primer-workbench-linux-x86_64.tar.gz" in workflow
    assert "sha256sum" in workflow
    assert "softprops/action-gh-release@v2" in workflow
    assert "generate_release_notes: true" in workflow

def test_quality_workflow_builds_companion_binaries_before_backend_tests():
    workflow = Path(".github/workflows/quality-baseline.yml").read_text(encoding="utf-8")

    assert "Build Primer3 command-line binaries from source" in workflow
    assert "make -C primer3/src/libprimer3 clean all" in workflow
    assert "python -m pytest tests/ -q" in workflow
