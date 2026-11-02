"""Regression tests for portable carriers and CI/CD release boundaries."""

import re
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
    assert 'collect_data_files("dnachisel")' in spec
    assert 'collect_data_files("python_codon_tables")' in spec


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
    assert 'tags: ["v*.*.*"]' in workflow
    assert "Validate release tag and reviewed commit" in workflow
    assert "scripts/verify-release-ref.py" in workflow
    assert "Fast API smoke and scientific ablation" in workflow
    assert "tests/test_ci_gates.py" in workflow
    assert "fetch-depth: 0" in workflow
    assert "workflow_dispatch:" in workflow
    assert "windows-2022" in workflow
    assert "macos-15-intel" in workflow
    assert "ubuntu-22.04" in workflow
    assert "msys2/setup-msys2@" in workflow
    assert "ilammy/msvc-dev-cmd@" in workflow
    assert "Build Windows Primer3 command binaries" in workflow
    assert "actions/upload-artifact@" in workflow
    assert "Upload candidate artifact" in workflow
    assert "prepare_release:" in workflow
    assert "gh release upload" in workflow
    assert "actions/download-artifact@v4" not in workflow
    assert "merge-multiple: true" not in workflow
    assert "actions/cache@" in workflow
    assert "blast_platform: linux-x86_64" in workflow
    assert "setuptools>=84.0.0" in workflow
    assert "Verify all release assets were uploaded" in workflow
    assert "primer-workbench-linux-x86_64.tar.gz.sha256" in workflow
    assert "primer-workbench-windows-x86_64.zip.sha256" in workflow
    assert "primer-workbench-macos-x86_64.tar.gz.sha256" in workflow
    assert "softprops/action-gh-release@" in workflow
    assert "# v3.0.3" in workflow
    assert "scripts/release-intent.py" in workflow
    assert "Evaluate explicit main release request" in workflow
    assert "Create annotated tag from fully verified main HEAD" in workflow
    assert "git ls-remote origin refs/heads/main" in workflow
    assert "needs.verify.outputs.release_tag" in workflow
    assert "Build and smoke Docker container" in workflow
    assert "github.event_name == 'push'" in workflow



def test_all_critical_github_actions_are_pinned_to_exact_commits():
    # Actions' floating version tags are mutable. Pin all external action steps.
    for file in (".github/workflows/build-desktop.yml", ".github/workflows/quality-baseline.yml"):
        content = Path(file).read_text(encoding="utf-8")
        actions = re.findall(r"^\s+- uses:\s+(\S+)", content, flags=re.MULTILINE)
        assert actions, file
        for action in actions:
            assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", action), (file, action)



def test_quality_workflow_is_a_pr_gate_and_builds_companion_binaries():
    workflow = Path(".github/workflows/quality-baseline.yml").read_text(encoding="utf-8")

    assert "pull_request:" in workflow
    assert 'branches: [main]' in workflow
    assert "Build Primer3 command-line binaries from source" in workflow
    assert "Fast API smoke and scientific ablation" in workflow
    assert "tests/test_ci_gates.py" in workflow
    assert "make -C primer3/src/libprimer3 clean all" in workflow
    assert "python -m pytest tests/ -q" in workflow
    assert "PR quality gate" in workflow
    assert "needs: [backend, frontend, wheel, docker, assets-sync]" in workflow
    assert "assets-sync:" in workflow
    assert "needs: frontend" in workflow
    assert "Sync reviewed PR web assets" in workflow
    assert "git ls-remote origin" in workflow
    assert "test \"$ASSETS_SYNC\" = success || test \"$ASSETS_SYNC\" = skipped" in workflow
    assert "bash scripts/ci-docker-smoke.sh" in workflow
    assert 'base + "/"' in Path("scripts/ci-docker-smoke.sh").read_text(encoding="utf-8")
    assert "test \"$DOCKER\" = success" in workflow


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
    assert "smoke-portable.py" in windows
    assert "taskkill /f /t /im" not in windows
    assert "smoke-portable.py" in linux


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


def _load_cnb_yaml():
    """读取 .cnb.yml，容忍 CNB 自定义标签（如 `!reference`）。"""
    import yaml

    class _CnbLoader(yaml.SafeLoader):
        """让 SafeLoader 容忍 CNB 自定义标签。"""

    _CnbLoader.add_multi_constructor("!", lambda loader, suffix, node: None)
    return yaml.load(Path(".cnb.yml").read_text(encoding="utf-8"), Loader=_CnbLoader)


def test_cloud_dev_vscode_event_is_declared_for_only_preview_mode():
    """云原生开发（仅预览）必须以 `$: vscode:` 事件声明在其自己的 YAML 文档中。

    历史问题：`$: vscode:` 段与 `$: tag_push:` 曾被分别写入两份配置，合并时
    只保留了 tag_push，导致「点击云原生开发按钮仍是编辑器」。该用例把
    「事件存在 + services 声明 vscode + onlyPreview + 8686 launch」钉死为回归断言。
    """
    cnb = _load_cnb_yaml()

    assert "vscode" in cnb["$"], "云原生开发事件缺失：$ 下必须有 vscode"
    assert "tag_push" in cnb["$"], "Tag 发布事件缺失：$ 下必须有 tag_push"

    job = cnb["$"]["vscode"][0]
    services = job["services"]
    vscode_service = next(s for s in services if isinstance(s, dict) and s["name"] == "vscode")

    assert vscode_service["options"]["onlyPreview"] is True
    assert vscode_service["options"]["launch"].endswith("scripts/cloud-dev-launch.sh")
    assert job["stages"], "云原生开发必须包含准备环境的 stages"

    # 服务必须在 stages 里启动：launch 位于 Prepare（早于 stages），
    # 在那里起的进程会随 Prepare 结束而消失，8686 探测必然失败。
    scripts = " ".join(
        str(item) for stage in job["stages"] for item in (stage.get("script") or [])
    )
    assert "cloud-dev-serve.sh" in scripts, (
        "stages 必须调用 scripts/cloud-dev-serve.sh（setup → start → 8686 自检）"
    )

    # 8686 探测属于 Prepare，而 stages 异步执行；stages 最后一项必须是
    # `type: vscode:go`，否则探测会在环境就绪前开始并超时（见下方用例）。
    assert job["stages"][-1].get("type") == "vscode:go", (
        "stages 最后一项必须是 type: vscode:go，用于把 8686 探测推迟到环境就绪之后"
    )


def test_cloud_dev_defers_port_8686_probe_by_reaching_vscode_go_last():
    """stages 必须以 `type: vscode:go` 收尾，否则 Prepare 会先于环境就绪探测 8686。

    事故（2026-09-12，构建 cnb-ef8-1k29qvmlm）：仅预览模式下 8686 探测属于
    **Prepare 阶段**，stages 是**异步**跑的。没有 `vscode:go` 时，平台「进入
    开发环境」的时机为「prepare 完成后、stages 执行前」（官方文档「自定义可用
    时机」），Prepare 会在 launch 退出后立即轮询 8686，而此刻 stages 才刚开始
    装依赖（首次安装 + 编译 libprimer3 / Cython 常超过 5 分钟）：

      * 侥幸在窗口内就绪 → Prepare 成功（表现为 Prepare 单独耗时约 213s）；
      * 起不来 → 轮询约 200s 后报
        `Preview startup detection timed out: no service listening on port 8686
        within the expected time`，stages 被一并取消（日志里全为 0ms/skipped）。

    `vscode:go` 把「进入开发环境」推迟到 stages 之后，平台随之等 stages 结束
    才开始探测 8686；同时它之前的 stages 失败会销毁开发环境，语义也更合理。
    """
    job = _load_cnb_yaml()["$"]["vscode"][0]
    stages = job["stages"]

    assert stages, "云原生开发必须包含准备环境的 stages"
    assert stages[-1].get("type") == "vscode:go", (
        "stages 最后一项必须是 `type: vscode:go`（平台仅支持 vscode 事件）"
    )
    assert str(stages[-1].get("name") or ""), "vscode:go 这一项应当有可读的 name"

    # 启动服务的 tasks 必须排在 vscode:go 之前，否则探测依然会先开始。
    serve_index = next(
        index
        for index, stage in enumerate(stages)
        if "cloud-dev-serve.sh"
        in " ".join(str(item) for item in (stage.get("script") or []))
    )
    assert serve_index < len(stages) - 1, "cloud-dev-serve.sh 必须排在 vscode:go 之前"

    launch = Path("scripts/cloud-dev-launch.sh").read_text(encoding="utf-8")
    assert "vscode:go" in launch, "launch 注释必须说明 vscode:go 的存在理由"

    serve = Path("scripts/cloud-dev-serve.sh").read_text(encoding="utf-8")
    assert "vscode:go" in serve, "serve 脚本必须提示调用方追加 vscode:go"

    diagnose = Path("scripts/cloud-dev-diagnose.sh").read_text(encoding="utf-8")
    assert "port 8686" in diagnose, "诊断脚本必须覆盖 8686 探测超时这一类失败"


def test_cloud_dev_declares_a_docker_image_so_stages_and_launch_share_a_container():
    """云原生开发必须声明容器化环境（docker.image / docker.build）。

    事故（2026-09-11，构建 cnb-hv7-1k28e092r-001）：云原生开发段落没有声明
    `docker`，而 stages 出现在 DebugDetection 之后——stages 与 Prepare 阶段的
    `options.launch` **不在同一个容器里**，依赖装在了 A 容器、服务在 B 容器启动。
    同时 B 容器是 uv 托管的 Python（PEP 668），连兜底的 pip 安装也会报
    `error: externally-managed-environment`。声明 docker.image 是让 stages 的
    workspace（含 .venv）对 launch 可见的必要条件，必须钉死。
    """
    job = _load_cnb_yaml()["$"]["vscode"][0]
    docker = job.get("docker") or {}
    assert docker.get("image") or docker.get("build"), (
        "云原生开发必须声明 docker.image / docker.build，"
        "否则 stages 与 launch 不会共享 workspace"
    )


def test_cloud_dev_setup_uses_a_workspace_virtualenv():
    """依赖必须装进 workspace 的 .venv，而不是平台托管解释器。

    平台托管 Python 由 uv 管理并带 EXTERNALLY-MANAGED 标记（PEP 668），
    `pip install` 会以非 0 退出；`--break-system-packages` 属禁止用法。
    """
    setup = Path("scripts/cloud-dev-setup.sh").read_text(encoding="utf-8")
    env_helper = Path("scripts/cloud-dev-env.sh").read_text(encoding="utf-8")

    assert "python3 -m venv .venv" in setup, "setup 必须创建工作区虚拟环境"
    assert "cloud-dev-env.sh" in setup
    assert "activate_venv" in env_helper
    assert "detect_venv_python" in env_helper

    for name in (
        "scripts/cloud-dev-setup.sh",
        "scripts/cloud-dev-start.sh",
        "scripts/cloud-dev-env.sh",
    ):
        body = Path(name).read_text(encoding="utf-8")
        assert "--break-system-packages" not in body, (
            f"{name} 不得用 --break-system-packages 绕过 PEP 668"
        )


def test_cloud_dev_launch_uses_a_materialized_venv_interpreter():
    """launch 必须用 .venv 内「不会被平台改写」的解释器副本启动 uvicorn。

    事故（2026-09-11，构建 cnb-hv7-1k28e092r-001）：平台解析 `options.launch`
    时会先把 `.venv/bin/python` / `python3` 解引用成平台自带解释器；那两个
    软链还会和 `python3.11 -> python3` 组成环，任何「顺着软链找真实文件」的
    探测都拿不到结果。因此必须在 stages 里趁解释器可用时落一份实体副本
    （`.venv/bin/python-venv`）并把路径记录进 `.venv/cloud-dev-python`，
    launch 只认这份记录。
    """
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")
    env_helper = Path("scripts/cloud-dev-env.sh").read_text(encoding="utf-8")

    # stages 侧：复用修复后的 .venv 解释器，不再用平台 python3
    assert "activate_venv" in script
    assert "venv_python" in script
    assert '"$PY" -m uvicorn' in script
    assert "python3 -m uvicorn" not in script
    assert "ensure_backend_deps" not in script, "不再就地 pip 安装（PEP 668）"

    # launch 侧：Prepare 阶段不依赖任何 workspace 文件、且不启动服务。
    launch = Path("scripts/cloud-dev-launch.sh").read_text(encoding="utf-8")
    assert "uvicorn" not in launch, "launch 不得在 Prepare 阶段启动后端服务"
    assert "cloud-dev-env.sh" not in launch, "launch 不得 source 尚未同步的 workspace 脚本"
    assert "exit 0" in launch, "launch 必须正常退出，避免 Prepare 失败跳过 stages"
    assert "cloud-dev-serve.sh" in launch, "launch 只提示服务由 stages 启动"

    # env 侧：必须落实体副本 + 记录文件，且不做软链解析兜底
    assert "python-venv" in env_helper, "必须落一份解释器实体副本"
    assert "cloud-dev-python" in env_helper, "必须记录解释器路径"
    assert "cp -f" in env_helper
    assert "readlink -f" in env_helper, "全是软链时要能解析出真实解释器"


def _executable_lines(script: str) -> str:
    """返回脚本的可执行内容（去掉注释与空行），避免注释里的字面量误判。"""
    return "\n".join(
        line
        for line in script.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )


def test_cloud_dev_start_does_not_depend_on_curl_or_wget():
    """就绪探测不得依赖 curl / wget：预览镜像 python:3.14-slim 两者都没有。

    事故（2026-09-12，构建 cnb-578-1k29q9kq8-001）：`scripts/cloud-dev-start.sh`
    用 `curl -sf` 轮询 `/api/v1/ready` 判断就绪，但预览镜像里既没有 `curl`
    也没有 `wget`，探测**恒为失败**。后果是后端其实已经
    `Application startup complete` + `Uvicorn running on 0.0.0.0:8686`，
    脚本却空等到 120s 超时，报 `Backend did not become ready in time`
    并以非 0 退出，stages 随之失败、预览页打不开。

    实测（容器内 `command -v curl` → MISSING）：
    * 修复前：后端日志显示 startup complete，脚本仍 `START_EXIT=1`；
    * 修复后：`START_EXIT=0`，且紧跟其后的 8686 探测返回 200。

    探测必须只用 .venv 解释器的 stdlib（urllib），零额外依赖。
    """
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")
    code = _executable_lines(script)

    assert "curl" not in code, "就绪探测不得调用 curl：预览镜像里没有该命令"
    assert "wget" not in code, "就绪探测不得调用 wget：预览镜像里没有该命令"
    assert "urllib.request" in script, "必须用 stdlib urllib 做 HTTP 探测"
    assert "probe" in code, "就绪探测必须抽成 probe 并复用"
    # 进程存活 + 端口可达 的双重判定都要保留
    assert "kill -0" in code
    # 超时必须可配置，便于测试与平台调优
    assert "PRIMER_PREVIEW_READY_TIMEOUT" in code


def test_cloud_dev_start_runs_under_a_posix_shell():
    r"""stages 脚本必须能被 POSIX shell（dash）执行，而不是只有 bash 能跑。

    平台执行 stages 脚本用的是 `/bin/sh`，在 `python:3.14-slim` 里是 dash。
    bash 专有语法会直接中断：

    * `${VAR//pat/rep}` → `sh: 1: Bad substitution`（退出码 2）
    * `[[ ... ]]`       → `sh: [[: not found`

    事故（2026-09-12）：`scripts/cloud-dev-start.sh` 用
    `${PROXY_URI//\{\{port\}\}/$PORT}` 拼预览地址，在 dash 下报
    `Bad substitution` 并以退出码 2 中断 —— 后端已经起来了，脚本却死在这一行。
    """
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")
    code = _executable_lines(script)

    assert "${" + "PROXY_URI//" not in code, "不得使用 bash 专有的 ${var//pat/rep} 替换语法"
    assert "[[" not in code, "不得使用 bash 专有的 [[ ]] 判断"
    assert "sed" in code, "{{port}} 占位替换应改用 sed 以兼容 dash"

    import shutil
    import subprocess
    import textwrap

    shell = shutil.which("dash")
    if shell is None:
        return

    # `dash -n` 只查语法错误，查不出 `${var//pat/rep}` 这类**运行期**
    # Bad substitution，因此把地址拼接片段真跑一遍。
    syntax = subprocess.run(
        [shell, "-n", "scripts/cloud-dev-start.sh"], capture_output=True, text=True
    )
    assert syntax.returncode == 0, f"POSIX shell 语法检查失败：{syntax.stderr}"

    snippet = textwrap.dedent(
        """
        set -u
        PORT=8686
        PROXY_URI='https://example.cnb.cool/{{port}}/proxy/'
        URL="http://127.0.0.1:$PORT/"
        if [ -n "$PROXY_URI" ]; then
          URL="$(printf '%s' "$PROXY_URI" | sed "s/{{port}}/$PORT/g")"
        fi
        printf '%s' "$URL"
        """
    )
    ran = subprocess.run([shell, "-c", snippet], capture_output=True, text=True)
    assert ran.returncode == 0, (
        f"地址拼接片段在 {shell} 下执行失败（即 Bad substitution 事故）：{ran.stderr}"
    )
    assert ran.stdout == "https://example.cnb.cool/8686/proxy/", ran.stdout


def test_cloud_dev_has_a_failure_diagnosis_stage():
    """依赖安装失败时必须留下可操作的诊断，而不是一行返回码。"""
    job = _load_cnb_yaml()["$"]["vscode"][0]

    fail_stages = job.get("failStages") or []
    assert fail_stages, "云原生开发必须为 stages 失败提供 failStages 诊断"
    scripts = " ".join(
        str(item) for stage in fail_stages for item in (stage.get("script") or [])
    )
    assert "cloud-dev-diagnose.sh" in scripts
    assert Path("scripts/cloud-dev-diagnose.sh").is_file()
    assert Path("scripts/cloud-dev-launch.sh").is_file()


def test_cloud_dev_scripts_exist_and_bind_the_preview_port():
    script = Path("scripts/cloud-dev-start.sh").read_text(encoding="utf-8")
    setup = Path("scripts/cloud-dev-setup.sh").read_text(encoding="utf-8")

    # 平台要求业务服务监听 8686，否则只会停在 loading 页
    assert "8686" in script
    assert "0.0.0.0" in script
    assert "/api/v1/ready" in script
    assert "cloud-dev-setup.sh" in setup or "libprimer3" in setup
    assert Path("scripts/cloud-dev-setup.sh").is_file()

    serve = Path("scripts/cloud-dev-serve.sh").read_text(encoding="utf-8")
    assert "cloud-dev-setup.sh" in serve, "stages 入口必须先装依赖"
    assert "cloud-dev-start.sh" in serve, "stages 入口必须启动服务并自检 8686"


def test_cloud_dev_setup_asserts_uvicorn_is_importable():
    """环境准备脚本必须显式断言后端硬依赖，避免「装成功但没装上」静默通过。"""
    setup = Path("scripts/cloud-dev-setup.sh").read_text(encoding="utf-8")

    # 依赖声明必须写进 pyproject/requirements，供 setup 与 start 共同依赖。
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    requirements = Path("requirements.txt").read_text(encoding="utf-8")

    assert "uvicorn" in pyproject
    assert "uvicorn" in requirements
    assert "REQUIRED" in setup and "uvicorn" in setup
