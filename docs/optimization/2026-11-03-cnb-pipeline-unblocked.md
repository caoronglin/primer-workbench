# CNB 流水线打通：CLI 可读构建历史后暴露并修复两处真实缺陷

- 日期：2026-11-03
- 状态：已实施；CNB 流水线由长期 `state=error` 变为**首次全绿**，三处缺陷已修复
- 基线提交：`main@53a7c79bc5e9207f98dbf349c35dac836bec591f`

## 背景

仓库此前的记录显示：CNB 远端流水线在 `fd016b0`、`e5cb9d4`、`12fd073` 三次连续推送都稳定复现 `state=error`，而根因**不可读**——阶段日志需要 `repo-cnb-trigger:r`、构建历史需要 `repo-cnb-history:r`，当时使用的 token 权限不足（HTTP 403 errcode 10023），因此无法定位。

本次改用 CNB CLI（`@cnbcool/cnb-cli` 1.18.41，`cnb login` 的 OAuth2 设备授权）后，两个权限都具备，流水线终于能跑出真实日志，随即暴露两处此前被误判为“外部问题”的真实缺陷。

## 缺陷一：归档校验的提示信息污染 stdout

`scripts/prepare_bowtie.sh --print-env` 的输出被 `eval "$(...)"` 消费，因此 stdout 上**只能**有 `export ...` 行。而 `scripts/verify_tool_archive.py` 把 `Verified <tool> archive: <path>` 打到了 stdout：

```text
==> Bowtie 1.3.1 ready: /opt/bowtie1/bin/bowtie
sh: 1: eval: Verified: not found
Finished, code: 127
```

`.cnb.yml` 中有 4 处 `eval "$(bash scripts/prepare_bowtie.sh --print-env)"`（后端门禁与三个打包流水线），全部命中。首次安装 Bowtie 时才会触发（`/opt/bowtie1` 不存在 → 走下载 → 调用校验脚本），这解释了为什么它稳定复现。

修复：提示信息改为写 stderr；stdout 只保留机器可读的 `export` 行。新增 `tests/test_tool_archive_cli_output.py` 锁定该契约（撤回修复后失败：`'Verified bow.../bowtie.zip\n' == ''`）。

## 缺陷二：editable 安装的构建中间产物遮蔽版本元数据

修复缺陷一后，CNB 后端门禁第一次真正跑完全量：**1974 passed / 10 skipped / 1 failed**（此前 12.6 s 就退出）。唯一失败是 `tests/test_version_sync.py::test_no_stale_build_metadata_shadows_the_version`：`pip install -e` 在仓库根留下 `primer_web.egg-info`，遮蔽了 site-packages 的 dist-info。

GitHub 三个工作流早已加过同样的清理，`.cnb.yml` 没有。修复：在 `.install-toolchain-script` 的 editable 安装之后删除该中间产物（该锚点被 5 个阶段复用，一处修改覆盖全部）。

## CI/CD 的其他收口（同一轮）

- CNB 的 Node 固定版本此前落后于 GitHub，现已统一为 **Node 26.13.0 LTS**（官方归档 + `libatomic1`），pnpm 保持 12.14.0。
- 推送方式：`git push cnb main`，两端 main SHA 一致（`53a7c79`）。

## 验证

- 定向：`pytest tests/test_tool_archive_cli_output.py tests/test_packaging.py -q` → 22 passed（exit 0）；`ruff check primer3 tests` exit 0。
- 缺陷一修复后 CNB 后端门禁由 12.6 s 失败变为跑完全量 177.23 s（1974 passed / 1 failed），证明 `eval` 不再中断。
- 缺陷二修复后的 CNB 全量与前端门禁结果以本记录更新为准；未验证项不写成通过。
- CNB 全量（HEAD `dbe23dc`，build `cnb-gdm-1k6gmhck9`）：**build = success**
  - `main-verify`：Prepare ✓ → 工具链 ✓ → **后端质量门禁（含 B1 基准）✓** → **前端质量门禁 ✓** → End ✓
  - `main-package-linux`：Prepare ✓ → BLAST+/Bowtie 1.3.1 ✓ → **打包 Linux 便携包（含冻结冒烟）✓** → **校验候选包 ✓** → **上传 commit 附件 ✓**
  - 冻结冒烟 10/10 passed：frozen_help、ready_health_native_bindings、embedded_web_assets、nonempty_design_and_thermo、biopython_cloning、synthesis_csv_tables_and_translation、xlsx_export、multipart_upload_index_region、six_native_companions_load、bundled_blast_offline_index_and_search。
  - CNB 产出的 Linux 便携包已下载到本地 `dist/remote/cnb-dbe23dc/`：364,313,302 B，侧车 `sha256sum -c` **OK**，SHA-256 `69ef64c01215b873c106f3c39e21a41ac942f7f685d261b34e281fb3f946e04e`。
- 最终 HEAD `14b2a41` 的 build `cnb-l31-1k6gna8ht` 同样 **success**（两条流水线全绿），确认修复不依赖具体提交。
- 未验证：真实浏览器交互、跨主机时序、CNB 产物在本机的独立复跑（下载件只做了校验和核对，冒烟由 CNB 流水线自身完成）。

## 缺陷三：冻结冒烟的 BLAST 步骤墙钟预算过紧

打包流水线的冻结冒烟把 `makeblastdb`/`blastn` 各限时 30 s。CNB 容器刚解包 BLAST 归档、又与 verify 流水线共用 CPU，建库实际耗时超过 30 s，于是**功能正常**却因墙钟失败（`TimeoutExpired: ... makeblastdb ... timed out after 30 seconds`）。

修复：`scripts/smoke-portable.py` 的 BLAST 预算改为可配置（`PRIMER_SMOKE_BLAST_TIMEOUT`，默认 180 s）。检查语义不变——仍要求离线建库成功且命中预期序列；放宽的只是时间。新增 `tests/test_portable_smoke.py::test_blast_timeout_budget_is_configurable` 锁定默认值与非法值回退。

## 回滚单元

- 单元 A：`scripts/verify_tool_archive.py` 的输出流 + `tests/test_tool_archive_cli_output.py`。
- 单元 B：`.cnb.yml` 的 `install-toolchain-script` 清理步骤。
- 单元 C：`scripts/smoke-portable.py` 的 BLAST 时间预算 + 对应测试。
