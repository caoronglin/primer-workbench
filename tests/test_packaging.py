"""Regression tests for portable carriers and CI/CD release boundaries."""

from pathlib import Path


def test_current_pyinstaller_spec_requires_runtime_data_and_platform_binaries():
    spec = Path("packaging/primer-backend.spec").read_text(encoding="utf-8")

    assert "primer-backend-entry.py" in spec
    assert '"primer3/web_assets"' in spec
    assert '"primer3_config"' in spec
    assert "required_binaries" in spec
    assert "primer3_core" in spec
    assert "exe_suffix" in spec
    assert "*.pyd" in spec
    assert "extension_files" in spec
    assert "primer3.web" in spec
    assert "bin/blast" in spec
    assert "tool_payloads" in spec


def test_current_packaged_entry_sets_runtime_data_dir_and_starts_app():
    entry = Path("packaging/primer-backend-entry.py").read_text(encoding="utf-8")

    assert "PRIMER_DATA_DIR" in entry
    assert "PRIMER_PORT" in entry
    assert "_MEIPASS" in entry
    assert '"primer3.web.app:create_app"' in entry
    assert "uvicorn.run" in entry


def test_portable_workflow_has_candidate_and_tag_release_boundaries():
    workflow = Path(".github/workflows/build-desktop.yml").read_text(encoding="utf-8")

    assert 'branches: [main]' in workflow
    assert 'tags: ["v*"]' in workflow
    assert "workflow_dispatch:" in workflow
    assert "windows-2022" in workflow
    assert "macos-15-intel" in workflow
    assert "ubuntu-22.04" in workflow
    assert "msys2/setup-msys2@v2" in workflow
    assert "ilammy/msvc-dev-cmd@v1" in workflow
    assert "Build Windows Primer3 command binaries" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert "Upload candidate artifact" in workflow
    assert "prepare_release:" in workflow
    assert "gh release upload" in workflow
    assert "actions/download-artifact@v4" not in workflow
    assert "merge-multiple: true" not in workflow
    assert "actions/cache@v4" in workflow
    assert "blast_platform: linux-x86_64" in workflow
    assert "setuptools>=84.0.0" in workflow
    assert "Verify all release assets were uploaded" in workflow
    assert "primer-workbench-linux-x86_64.tar.gz.sha256" in workflow
    assert "primer-workbench-windows-x86_64.zip.sha256" in workflow
    assert "primer-workbench-macos-x86_64.tar.gz.sha256" in workflow
    assert "softprops/action-gh-release@v2" in workflow
    assert "github.event_name == 'push'" in workflow


def test_quality_workflow_is_a_pr_gate_and_builds_companion_binaries():
    workflow = Path(".github/workflows/quality-baseline.yml").read_text(encoding="utf-8")

    assert "pull_request:" in workflow
    assert 'branches: [main]' in workflow
    assert "Build Primer3 command-line binaries from source" in workflow
    assert "make -C primer3/src/libprimer3 clean all" in workflow
    assert "python -m pytest tests/ -q" in workflow
    assert "PR quality gate" in workflow
    assert "needs: [backend, frontend, wheel]" in workflow


def test_platform_scripts_keep_platform_specific_native_boundaries():
    linux = Path("scripts/build-portable.sh").read_text(encoding="utf-8")
    macos = Path("scripts/build-portable-macos.sh").read_text(encoding="utf-8")
    windows = Path("scripts/build-portable-win.bat").read_text(encoding="utf-8")

    assert 'sha256sum "$FINAL.tar.gz"' in linux
    assert "shasum -a 256" in macos
    assert "native macOS arm64 release is unavailable" in macos
    assert 'TRIPLE="macos-x86_64"' in macos
    assert "scripts/prepare_tools.py" in linux
    assert "scripts/prepare_tools.py" in macos
    assert "prepare_tools.py" in windows
    assert "for %%F in (primer3_core ntthal ntdpal oligotm amplicon3_core long_seq_tm_test)" in windows
    assert "%%F.exe" in windows
    assert "Get-FileHash -Algorithm SHA256" in windows
    assert "/api/v1/ready" in windows


def test_release_gate_prepares_platform_blast_assets():
    gate = Path("scripts/release-gate.sh").read_text(encoding="utf-8")

    assert "prepare_tools.py" in gate
    assert "linux-x86_64" in gate
    assert "macos-x86_64" in gate


def test_windows_subprocess_fallback_uses_the_bundled_exe_name():
    app = Path("primer3/web/app.py").read_text(encoding="utf-8")
    adapter = Path("primer3/web/primer3_adapter/__init__.py").read_text(encoding="utf-8")

    assert '"primer3_core.exe" if os.name == "nt"' in app
    assert '"primer3_core.exe" if os.name == "nt"' in adapter



def test_amplicon_native_source_avoids_a_msvc_incompatible_variable_length_array():
    source = Path("primer3/src/libprimer3/amplicontm.c").read_text(encoding="utf-8")

    assert "AMP_ALLOC_BOX_CAPACITY" in source
    assert "void *alloc_box[max_count]" not in source

def test_masker_source_has_a_windows_file_mapping_path():
    source = Path("primer3/src/libprimer3/masker.c").read_text(encoding="utf-8")

    assert "#ifdef _WIN32" in source
    assert "CreateFileMappingA" in source
    assert "MapViewOfFile" in source
    assert "UnmapViewOfFile" in source


def test_cloud_dev_vscode_event_is_declared_for_only_preview_mode():
    """云原生开发（仅预览）必须以 `$: vscode:` 事件声明在其自己的 YAML 文档中。

    历史问题：`$: vscode:` 段与 `$: tag_push:` 曾被分别写入两份配置，合并时
    只保留了 tag_push，导致「点击云原生开发按钮仍是编辑器」。该用例把
    「事件存在 + services 声明 vscode + onlyPreview + 8686 launch」钉死为回归断言。
    """
    import yaml

    class _CnbLoader(yaml.SafeLoader):
        """让 SafeLoader 容忍 CNB 自定义标签（如 `!reference`）。"""

    _CnbLoader.add_multi_constructor("!", lambda loader, suffix, node: None)

    cnb = yaml.load(Path(".cnb.yml").read_text(encoding="utf-8"), Loader=_CnbLoader)

    assert "vscode" in cnb["$"], "云原生开发事件缺失：$ 下必须有 vscode"
    assert "tag_push" in cnb["$"], "Tag 发布事件缺失：$ 下必须有 tag_push"

    job = cnb["$"]["vscode"][0]
    services = job["services"]
    vscode_service = next(s for s in services if isinstance(s, dict) and s["name"] == "vscode")

    assert vscode_service["options"]["onlyPreview"] is True
    assert vscode_service["options"]["launch"].endswith("scripts/cloud-dev-start.sh")
    assert job["stages"], "云原生开发必须包含准备环境的 stages"


def test_cloud_dev_scripts_exist_and_bind_the_preview_port():
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")
    setup = Path("scripts/cloud-dev-setup.sh").read_text(encoding="utf-8")

    # 平台要求业务服务监听 8686，否则只会停在 loading 页
    assert "8686" in script
    assert "0.0.0.0" in script
    assert "/api/v1/ready" in script
    assert "cloud-dev-setup.sh" in setup or "libprimer3" in setup
    assert Path("scripts/cloud-dev-setup.sh").is_file()
