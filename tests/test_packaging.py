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


def test_cloud_dev_launch_script_is_resilient_to_missing_backend_deps():
    """launch 脚本必须在缺依赖时自愈，而不是直接以非 0 退出。

    事故（2026-09-11，构建 cnb-74o-1k28dipun-001）：`.cnb.yml` 的
    `$: vscode: -> options.launch` 会在 **Prepare 阶段**（stages 之前）
    就执行 scripts/cloud-dev-start.sh，一旦它以非 0 退出，流水线立即报
    "Preview launch script execution failed"，连「准备开发环境」stage 都会被
    跳过。当时的实际输出只有：

        ==> Starting Primer3 Workbench on 0.0.0.0:8686
        ==> Backend exited early; last log lines:
        /usr/local/bin/python3: No module named uvicorn

    本用例把「启动前自检依赖 + 失败时给出可操作诊断」钉死为回归断言。
    """
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")

    # 启动前必须自检 uvicorn 可导入，并在缺失时就地安装。
    assert "import uvicorn" in script
    assert "ensure_backend_deps" in script
    assert "requirements.txt" in script

    # 失败路径要打印后端日志与提示，便于从平台日志定位。
    assert "fail_with_logs" in script
    assert "cloud-dev-setup.sh" in script


def test_cloud_dev_setup_asserts_uvicorn_is_importable():
    """环境准备脚本必须显式断言后端硬依赖，避免「装成功但没装上」静默通过。"""
    setup = Path("scripts/cloud-dev-setup.sh").read_text(encoding="utf-8")

    # 依赖声明必须写进 pyproject/requirements，供 setup 与 start 共同依赖。
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    requirements = Path("requirements.txt").read_text(encoding="utf-8")

    assert "uvicorn" in pyproject
    assert "uvicorn" in requirements

    # setup 需要显式校验 uvicorn / fastapi / pydantic 可导入。
    assert "REQUIRED" in setup
    assert "uvicorn" in setup
    assert "find_spec" in setup


def test_dev_extras_declare_every_module_imported_by_the_test_suite():
    """测试套件直接 import 的模块必须在 `[dev]` 声明，或由运行时依赖传递提供。

    历史问题：tests/test_packaging.py 新增 `import yaml`（用于解析 .cnb.yml），
    却没人把 PyYAML 写进 dev extras，于是精简镜像里的门禁会以
    ModuleNotFoundError 失败——本地装了 pyyaml 的开发机完全无感。

    判定规则：只有在依赖闭包里「谁都提供不了」的模块才算漏声明。
    运行时依赖（pyproject 的 dependencies / requirements.txt）及其直接
    传递依赖都视为已提供，避免把 click、pandas 这类传递依赖误报。
    """
    import ast
    import re

    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")


    def _requirements(block: str) -> set[str]:
        names: set[str] = set()
        for raw in block.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.endswith("["):
                continue
            if line.startswith("["):
                continue
            line = line.rstrip(",").strip().strip('"').strip("'")
            if not line:
                continue
            name = re.split(r"[<>=!\[;]", line)[0].strip().lower().replace("_", "-")
            if name:
                names.add(name)
        return names

    dev_block = re.search(r"^dev = \[(.*?)^\]", pyproject, re.S | re.M)
    assert dev_block, "pyproject.toml 缺少 [project.optional-dependencies].dev"
    declared = _requirements(dev_block.group(1))

    runtime_block = re.search(r"^dependencies = \[(.*?)^\]", pyproject, re.S | re.M)
    runtime = _requirements(runtime_block.group(1)) if runtime_block else set()
    runtime |= _requirements(Path("requirements.txt").read_text(encoding="utf-8"))

    # pytest 及其插件是测试运行器的基本盘；setuptools 由构建后端自带。
    provided = declared | runtime | {
        "pytest",
        "pytest-asyncio",
        "pytest-cov",
        "setuptools",
        "wheel",
    }

    imported: set[str] = set()
    for path in sorted(Path("tests").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])

    import sys

    internal = {"primer3", "tests", "conftest", "scripts", "packaging"}
    # tests/benchmark/ 下的辅助模块会被 benchmark 用例直接 import。
    internal |= {p.stem for p in Path("tests").rglob("*.py") if p.parent != Path("tests")}
    # import 名 -> 发行名 的常见映射。
    aliases = {"yaml": "pyyaml", "pytest_asyncio": "pytest-asyncio", "PIL": "pillow"}

    candidates = {
        name
        for name in imported
        if name not in sys.stdlib_module_names
        and name not in internal
        and not name.startswith("_")
    }
    # 仓库内的顶层模块（如 tests 里直接 import 的同名包）不参与判定。
    candidates = {name for name in candidates if not (Path(name) / "__init__.py").exists()}
    # 这些只被 tests 下的独立运维脚本 import（checkdatasets.py / save_thermo_values.py），
    # 不属于 pytest 用例依赖，不要求写进 dev extras。
    ops_only = {"click", "tomli"}

    undeclared = sorted(
        name
        for name in candidates
        if name not in ops_only
        and aliases.get(name, name).lower().replace("_", "-") not in provided
    )
    assert not undeclared, (
        f"测试套件 import 但未在任何依赖声明中提供: {undeclared}"
    )
