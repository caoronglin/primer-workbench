# 接续收尾：酶切模板、流式边界与运行验收

> 日期：2026-10-16
> 状态：酶切与流式读取修复已完成，后端门禁、HTTP 与本地打包通过；Python 3.15 按用户要求挂起；平台与长期验收开放
> 基线提交：`0d7c117`，继承前轮全部未提交修改

## 1. 修改与回滚边界

| 文件 / 符号 | 修改与验证 | 回滚单元 |
| --- | --- | --- |
| `primer3/web/services/cloning_service.py::_resolve_template` | 跳过 FASTA 条目时消费共享 chunk 迭代器，所选条目增量检查现有 2,000,000 bp 酶切上限；与粘贴输入一致 | 该函数与 `tests/test_cloning_digest.py` 三项回归一起回滚 |
| `primer3/web/genome/fasta_stream.py::stream_sequences` | 序列改为 `readline(chunk_size)`，防止无换行染色体一次读入；仅物理行首识别头部，保留跨块头部完整 ID/描述 | 该函数与 `tests/test_fasta_indexer.py` 七项回归一起回滚 |
| `plan.md`、`docs/README.md`、本记录 | 标记 3.15 挂起、记录当轮证据，旧结果保留为历史 | 文档独立回滚，不撤销前轮 CDS/P4/图标/UI 工作 |

不改变 Tm、3′规则、酶切判据、评分、坐标或科学默认。新的大小检查沿用既有粘贴输入上限。FASTA 序列读取有界；头部仍按原规则完整保留，不宣称任意恶意超长头部也有固定内存上界。

## 2. 环境与命令

执行目录：当前工作树的本地隔离副本 `/tmp/primer-followup-20261016/snapshot`；没有提交、推送或发布。SMB 文件执行位问题仅在本地副本恢复，不批量改仓库执行位。依赖漂移后重新安装 `requirements.txt` 到隔离目录；Python 3.14.6、pandas 2.3.3、pydantic 2.13.4、uvicorn 0.52.3、pytest 9.1.1、Ruff 0.17.1，完整版本与源码摘要见 [environment.json](evidence/2026-10-16-followup/environment.json)。

以下命令中的 `P` 为 `/tmp/primer-followup-20261016`，`R` 为当前仓库绝对路径。后端设置 `PYTHONPATH=$P/deps:$R/.venv/lib/python3.14/site-packages`，独立脚本再将 `$P/snapshot` 放在最前；`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`。HTTP 检查清除代理变量。工具目录使用 `$P/tools/ncbi-blast-2.17.0+/bin` 和 `$P/tools/bowtie`。TestClient 在允许本地线程/套接字的环境执行。

| 命令（均为实际执行） | 结果 / 退出码 |
| --- | --- |
| 修复流式读取前：`python3 -m pytest tests/test_cloning_digest.py tests/test_fasta_indexer.py -q -o addopts=''` | 1 failed / 40 passed / 1 skipped；退出 1；4 KiB 读取预算实际读出 1,048,577 字节，见 [失败证据](evidence/2026-10-16-followup/reproduced-red.log) |
| `python3 -m pytest tests/test_cloning_digest.py tests/test_fasta_indexer.py tests/test_p1_bgzf.py tests/test_outward_design.py tests/test_gene_cds.py -q -o addopts=''` | 119 passed / 2 skipped；退出 0；[日志](evidence/2026-10-16-followup/focused.log) |
| `timeout 900 python3 -m pytest tests/ -q -rs -o faulthandler_timeout=120` | **1612 passed / 8 skipped**，333.30 s；退出 0；[全量日志](evidence/2026-10-16-followup/backend-full.log) |
| 将已有 BLAST 二进制链接到测试约定的本地 `primer-data/tools/ncbi-blast-2.17.0+` 后，`python3 -m pytest tests/test_p1_bgzf_aligners.py tests/test_p1_blast_expected_target.py -q -rs` | **14 passed**，包含上述全量中因发现路径不符而跳过的 4 项；退出 0；[补验日志](evidence/2026-10-16-followup/blast-supplement.log)。不把补验数字与全量通过数直接相加 |
| `python3 -m ruff check primer3 tests` | All checks passed；退出 0；[日志](evidence/2026-10-16-followup/ruff-final.log) |
| `python3 $P/stream-benchmark.py` | 全部样本摘要相等；退出 0；[测量脚本](evidence/2026-10-16-followup/stream-benchmark.py)、[原始样本](evidence/2026-10-16-followup/stream-benchmark.json) |
| `python3 $P/large-http.py` | 500 MiB 实际 HTTP 功能检查通过；退出 0；[脚本](evidence/2026-10-16-followup/large-http.py)、[结果](evidence/2026-10-16-followup/large-http.json) |
| 在独立 `package-snapshot` 中 `python3 -m build --no-isolation --outdir $P/packages` | wheel + sdist 构建成功；退出 0；[日志](evidence/2026-10-16-followup/package-build.log) |
| `python3 scripts/verify-wheel.py $P/packages/primer_web-3.9.0-cp314-cp314-linux_x86_64.whl`；`python3 scripts/verify-sdist.py $P/packages/primer_web-3.9.0.tar.gz` | 两项结构检查均退出 0；见同目录 `verify-wheel.log`、`verify-sdist.log` |
| `python3 $P/verify-package-content.py` | 两个修复源码 + 41 个静态文件，在 wheel/sdist 中逐字节相等；退出 0；[结果及包摘要](evidence/2026-10-16-followup/package-content.json) |
| `timeout 60 python3 $P/wheel-smoke.py` | 从解包 wheel 导入原生模块、Tm 计算、健康页与首页检查；退出 0；[日志](evidence/2026-10-16-followup/wheel-smoke.log) |

全量其余 4 项跳过：缺少 samtools（2 项）、bgzip（1 项）、未准备 4.09 GiB 烟草参考（1 项）。现有 Starlette/httpx 弃用警告未影响结果。当前没有修改前端源码，前端 589 passed/lint/build 属[前轮验证](2026-10-16-brand-help-p4-verification.md)，未冒充本轮重跑；本轮重新核对 `frontend/dist` 与 `primer3/web_assets` 的 41 个文件完全相同，见 [对账](evidence/2026-10-16-followup/asset-reconciliation.json)。

## 3. 测量与真实 HTTP

机器：AMD Ryzen 7 8845HS、Linux x86_64、Python 3.14.6，本地 `/tmp` tmpfs；后端回归同时运行。固定 seed 7，ACGT 合成 DNA、每条序列一整行，每组 5 个独立进程。计时范围为流式读取与 SHA256，不含启动/导入/数据生成；RSS 是进程峰值，包含解释器与导入。基线为当前 HEAD 的原版解析器。P95 使用样本上分位，不用最快一次代表性能。原始 JSON 包含工具、机器、源码/数据摘要及每次样本。

| DNA 大小 | 版本 | P50 / P95 (ms) | 峰值 RSS (KiB) |
| --- | --- | --- | --- |
| 32 MiB | 原版 | 135.36 / 136.19 | 223,060 |
| 32 MiB | 修复 | 43.47 / 46.54 | 123,184 |
| 500 MiB | 原版 | 2183.66 / 2201.03 | 1,659,448 |
| 500 MiB | 修复 | 1708.81 / 1792.09 | 123,476 |

500 MiB DNA SHA256：`b7eab25431136e88f39eb310c56559a4f23b5fb8426cf0adb175de08c20c7f44`。此测量不代表 SMB、磁盘、压缩上传或全链路吞吐承诺。

真实 HTTP 服务监听 `127.0.0.1:8767`，数据目录完全隔离。多条目模板上传并完成索引后，分别选 `first` 和 `second` 做 EcoRI 酶切，与同序列粘贴结果逐项相等：10 bp / 0 切点、23 bp / 2 切点，均 HTTP 200；见 [结果](evidence/2026-10-16-followup/live-cloning.json)。原酶切问题最初失败复现日志在环境中断后已失，当前记录不伪造该旧日志；保留本轮回归和真实 HTTP 结果。

另将 500 MiB DNA 按 80 bp 换行后上传（530,841,607 字节，文件 SHA256 `01ec147893d0bf09790c3dbe83e3c4187261ff57de3e19c097a883ca64bf90b6`）：HTTP 200、索引 completed，上传约 3.19 s、随后索引约 5.77 s；服务器 RSS 145,312 → 峰值 170,552 KiB，采样 181 次。1-based 位置 1 / 123456789 / 524288000 周围读取与独立原始字节一致。超大保存模板酶切返回 422；P4 任务 failed 且没有结果（既有 500,000 bp 上限）。这是一次功能观测，**不报告全链路 P50/P95，不等于默认容量/8 GiB/跨平台验收**。该服务没有配置 BLAST/Bowtie，索引状态明确 missing，不能解释为全基因组特异性通过。

## 4. 仍开放的工作

- Python 3.15：按用户要求挂起，继续 3.14，不重试迁移，也不将其作为其它收尾的前提。
- k-mer：生产排除仍关闭；缺少含 indel 的召回保证，不能为了速度牺牲 BLAST 证据。
- 浏览器工具 inventory 无 app/browser，会话不可用；本轮没有真实明暗/窄屏截图或交互验收。
- Docker/podman、samtools 不在当前环境；Windows/macOS 实际运行、完整平台包、默认容量压力、多日运行清理仍未验证。不得把 Linux wheel 冒充全平台便携包。
- 本轮没有发布、推送或核实远端当前状态；前轮已记录的远端发布与本工作树区分。

原始证据保留在 `docs/optimization/evidence/2026-10-16-followup/`。测试快照、依赖、临时 500 MiB 输入和本地产物留在 `/tmp/primer-followup-20261016`，不纳入源码包。
