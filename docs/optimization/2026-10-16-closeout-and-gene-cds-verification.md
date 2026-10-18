# 收尾、Gene ID → 最长 CDS 与模板库收简验证

> 日期：2026-10-16
> 状态：CDS 和已确认的模板库收简已实施；本地源码、资源、安装包与所列运行验收通过。独立审查、完整发布及长期项仍开放
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`；未提交工作树

## 交付范围与回滚单元

| 单元 | 文件 / 符号 | 行为与回滚边界 |
|---|---|---|
| Gene ID 提取 | `genome/gene_cds.py::extract_gene_cds`、`GenomeService.extract_gene_cds`、genome schema / API、jobs enum / executor、`tests/test_gene_cds.py` | 默认最长拼接 CDS，等长按 Transcript ID；允许指定转录本；三遍流式注释扫描；负链反向互补，保留 phase 与完整 CDS。按此文件集合回滚，不回滚继承的 repeat 过滤修复。 |
| CDS 界面 | `GeneCdsExtractor`、`GenomeWorkspace`、job history、i18n 及相应测试 | 默认一个 Gene ID 输入；指定转录本与片段详情按需展开；异步任务、取消、复制/下载、错误与旧结果清理。回滚组件、接入点和翻译键。 |
| 模板库收简 | `LocalDataCatalogPanel`、`BundledReferenceResources`、`GenomeOverviewCard`、`useLocalDataCatalog`、集成测试 | 本地目录、预制资源、索引/资源细节默认折叠；大列表展开后才生成；扫描必须显式触发、卸载时中止请求。保留常用操作与现有主题，不引入依赖。 |
| gzip 测试夹具 | `HeaderCompressed.review.test.jsx::localBgzfBlock` | BGZF 增加 XLEN 两字节与 BC 六字节，块长应为原 gzip 长度 +8；原 +6 造成无 bgzip 环境下夹具损坏。只修夹具，不放宽解压断言。 |
| 历史性能测试稳定性 | `DenseModelPerformance.test.jsx` | 历史 `.find` 基线按实际比较次数 `n(n+1)/2` 验证复杂度；毫秒/外推仍打印为诊断，不再要求机器“足够慢”。当前生产索引匹配、实际挂载和分页测试保留。回滚仅此测试文件。 |
| 环境与基础样式 | `frontend/package.json` / lock / `.nvmrc`、`shared/styles/theme.css` | engines 约束 Node 22/24，本地入口 24.12.0；29 项直接依赖与 lock 无版本偏差。表单继承规则移入 base 层，修复它覆盖组件主题色/字号的问题，未换主题；样式文件可独立回滚。 |
| 目录/文档 | `scripts/README.md`、optimization archive 三份历史文档及原路径跳转、plan / docs 索引 | 现行入口与历史证据分开；保留原路径。归档可逐份迁回；未删除 `.hc-run.sh` 或科学合同。 |
| 生成资源 | `frontend/dist` → `primer3/web_assets` | 必须在源码验收后通过同步脚本生成；不能单独回滚资源而保留新源码。 |

继承的 A（注释修订后清旧详情）、B（同名删除确认身份）、C（repeat/TE 闭区间过滤）内容均保留。此次没有另一个独立审查者，不能把自审和测试称为独立质量审查。没有修改 Tm、3′ 规则、评分常数或科学默认值。

## 环境与失败归因

- 主机 `rlcao-ubuntu`，AMD Ryzen 7 8845HS，16 逻辑 CPU，Linux 7.0.0-38-generic x86_64 / glibc 2.43。
- Python 3.14.6；按 `requirements.txt` 钉版隔离安装运行依赖（FastAPI 0.141.1、pandas 2.3.3、NumPy 2.5.3）。原 `.venv` 的 pandas 实际为 3.0.6，不能直接冒充钉版环境。
- Node 24.12.0、Vite 5.4.21、Vitest 2.1.9。CI 使用 Node 22；本机 Node 26 的 localStorage/jsdom 组合不作为本轮支持门禁。没有更换用户的 Node/Python 默认版本。
- SMB 上执行文件显示 664；对 `scripts/serve.sh` chmod 后仍为 664。保留 13 个继承的执行位差异；本地 `/tmp` 快照恢复原生工具权限，esbuild 单独复制后执行。不把这些模式变化混入功能修改。
- sandbox 中最小 `asyncio.to_thread` 程序挂起，sandbox 外正常。因此真实后端门禁在获得执行批准后于隔离快照运行。
- 首轮完整后端 `1586 passed / 1 failed / 8 skipped`，exit 1：TCP 测试继承主机 SOCKS 代理，缺少 socksio，尚未进入业务请求便失败。重跑时清除代理变量，不为此改产品逻辑。
- 原生工具 / 慢 SMB 子进程导入曾造成 EACCES、10 秒超时；先前退出 2/124/130 等失败或中断不算通过。最终结果必须来自修正环境后的命令。
- 前端收简初轮定向失败由 mock 清理返回值、折叠控件时序及标签查找引起；已修正。全量初轮 `580 passed / 2 failed` 是两项旧集成测试未先展开预制资源；补上实际展开交互，保留“可达且上传时禁用”的原断言。
- 随后全量中历史 `.find` 基线实测指数为 1.32（原断言 1.5–2.5），算法未变；用比较次数证明复杂度，保留耗时日志而不拿单次毫秒比例作门禁。新增上传清 CDS 测试还在源码修改期间读取过旧 transform，因此最后冻结源码重新全量运行，不沿用这一轮的失败/通过结果。
- 第二次后端重跑曾为 `1587 passed / 1 failed / 8 skipped`：本轮打包与 pytest 共用快照，打包生成 `primer_web.egg-info`，触发 `test_no_stale_build_metadata_shadows_the_version`。这是验证安排错误；已删除仅本轮构建元数据，之后打包使用另一副本，测试目录保持不变。

## 精确命令与结果

证据目录：`/tmp/primer-closeout-20261015/`。`snapshot` 是 HEAD 导出后叠加当前后端源码/测试与执行位恢复的本地副本；不在原工作区 stash/checkout/reset。Python 命令的环境为：

```bash
cd /tmp/primer-closeout-20261015/snapshot
export PYTHONPATH=/tmp/primer-closeout-20261015/pinned-deps:/tmp/primer-closeout-20261015/python-deps:/tmp/primer-closeout-20261015:/mnt/smb/t25ronglin/code/primer/.venv/lib/python3.14/site-packages
export PATH=/tmp/primer-closeout-20261015/tools/ncbi-blast-2.17.0+/bin:/tmp/primer-closeout-20261015/tools/bowtie:$PATH
export PRIMER_DATA_DIR=/tmp/primer-closeout-20261015/final-backend-data
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset ALL_PROXY all_proxy HTTP_PROXY http_proxy HTTPS_PROXY https_proxy
unset PRIMER_BLASTN_BIN PRIMER_MAKEBLASTDB_BIN PRIMER_BOWTIE_BIN PRIMER_BOWTIE_BUILD
```

`runtime_evidence` 仅记录失败报告，不改变测试行为。前端在主工作区 `frontend` 执行，PATH 前置 `/tmp/primer-closeout-20261015/node-v24.12.0-linux-x64/bin`，并设置 `ESBUILD_BINARY_PATH=/tmp/primer-closeout-20261015/esbuild`。

| 命令 | 结果 / exit |
|---|---|
| `python3 -m pytest tests/test_gene_cds.py tests/test_feature_store.py tests/test_repeat_annotation_api.py tests/test_bowtie_service.py::test_bowtie_build_serializes_concurrent_processes tests/test_config_contract_empty.py::TestEmptyValueIsNotAConfiguredValue::test_a_real_value_still_wins_over_the_alias -q -p runtime_evidence` | 56 passed，1 warning / 0（含 GFF3 双 ID 回归） |
| `timeout 900 python3 -m pytest tests/ -q -p runtime_evidence -o faulthandler_timeout=120 -rs` | 1588 passed / 8 skipped / 1 warning / 0；432.29 s；[原始日志](evidence/2026-10-16-closeout/backend-full-current.log) |
| `PYTHONPATH=.venv/lib/python3.14/site-packages python3 -m ruff check primer3 tests`（原仓库） | All checks passed / 0；默认参数 |
| `node node_modules/eslint/bin/eslint.js 'src/**/*.{js,jsx}'` | 0 |
| `node node_modules/vitest/vitest.mjs run --pool=threads --poolOptions.threads.singleThread=true --reporter=basic` | 80 files / 583 passed / 0；113.12 s |
| `node node_modules/vite/bin/vite.js build` | 0；43.18 s，含最终 base 样式修复 |
| `node scripts/check-frontend-budget.mjs` | 284,814 B gzip，较独立 HEAD 基线 +2,791 B（限 15,360 B）/ 0 |
| `node scripts/sync-web-assets.mjs`、`diff -rq frontend/dist primer3/web_assets` | 最终 35 assets / 0；目录逐文件一致 / 0 |
| `git diff --exit-code -- primer3/web_assets` | 1；当前生成资源尚未提交，预期有新旧哈希差异；不冒称 clean-tree 发布门禁已通过 |
| `PRIMER_REQUIRE_B1_ENGINE=1 PRIMER_DG_CRITERION=1 python3 -m pytest tests/benchmark/test_b1_offtarget.py -q -o addopts=''`（显式指向本地 Bowtie 1.3.1 / BLAST+ 2.17.0+） | 4 passed / 0；1.34 s，不以跳过代替强制真实引擎门禁 |
| `python3 -m pytest tests/test_p1_bgzf_aligners.py tests/test_p1_blast_expected_target.py -q -rs`（另一副本固定路径链接到真实 BLAST） | 13 passed / 1 skipped / 0；59.38 s，补齐全量中的 4 个 BLAST 工具路径 skip；唯一 skip 是本命令 PATH 无 Bowtie |
| `PATH=/tmp/primer-closeout-20261015/tools/bowtie:$PATH python3 -m pytest tests/test_p1_bgzf_aligners.py::test_real_bowtie_build_indexes_a_bgzf_genome -q` | 1 passed / 0；1.18 s，补齐上一行唯一 skip |
| `python3 -m build --no-isolation --outdir /tmp/primer-closeout-20261015/package-current`（`package-snapshot-current`）及 `scripts/verify-wheel.py` / `scripts/verify-sdist.py` | 均 0；wheel 32 JS/CSS 资源、2 个原生扩展；sdist 32 JS/CSS 资源。包内 CDS 模块及全部嵌入资源逐字节匹配当前工作树，见[摘要](evidence/2026-10-16-closeout/package-current.json) |
| `python3 scripts/check-version-sync.py` | 五处版本源均为 3.9.0 / 0 |
| `git diff --check` | 0 |
| `bash scripts/ci-docker-smoke.sh` | 127，Docker 不存在；未验证 |

后端 warning 为既有 Starlette TestClient 对 httpx 的弃用提醒；不在本轮擅自升级 HTTP 依赖。8 个 skip：samtools 两项、bgzip 一项、固定路径 BLAST 四项、未准备 4.09 GiB 烟草数据一项；其中 BLAST 四项另行实跑通过。全量计数保持原样，不把额外结果拼成虚假的“全量零跳过”。[源码快照对账](evidence/2026-10-16-closeout/snapshot-check.json)覆盖受版本管理的后端/测试 Python 文件及新增 CDS 两个文件。原工作区被 .gitignore 排除的 `web_legacy.py` / `test_web.py` 原样保留，未进入 git archive 快照；因此快照日志不出现历史兼容测试的 34 deselected，不将其解释为本轮删除或跳过了新测试。

## 真实运行与性能

- 真 HTTP：上传、索引 18 bp FASTA 与 GFF3 后，默认返回 `t1` / `ATGAAAGGGTAA`（12 bp，比较两个转录本）；显式 `t2` 返回 `ATG`。缺失 Gene ID 为 failed job，空输入 422。FASTA 带 genome_id / annotation_revision；脚本 `verify-live.py` exit 0。
- 浏览器：真实页面已完成最长/指定转录本、缺失 ID 清旧结果、复制、FASTA 下载；下载 `t1.cds.fasta` 的序列已从文件核实。收简后已验证 375px / 768px 无页面横向溢出，本地目录/预制资源/资源索引/转录本/片段默认折叠，转录本输入默认未挂载；展开后 t2=ATG、phase 0 与复制一致。同名删除确认显示 `cds-test.fa · 条目 9826beab`，取消后两条均保留。窄屏长 FASTA 标题改为框内横向滚动，不占满序列可视区。
- 主题样式真实测量：浅色主按钮由错误继承的深色文字 2.98:1 恢复为白字 5.47:1，深色主题为 8.35:1；按钮 15px、FASTA 13px。375px 最终序列区仍能直接看到 `ATGAAAGGGTAA`，页面宽度 375px。主引物设计页结构/操作入口也完成浏览器烟测；原深色主题与视口已恢复。详见[最终界面读数](evidence/2026-10-16-closeout/ui-final.json)。
- repeat/TE 真 HTTP：上传合成 5–10 注释，分别以 repeat/te 且不带 seqid 请求点区间 4、5、10、11，命中数分别为 0/1/1/0；参考注释仍为 5 条。[脚本](evidence/2026-10-16-closeout/verify-repeat-http.py)、[原始结果](evidence/2026-10-16-closeout/repeat-http.json)。
- 真浏览器 CORS/SSE：[验收页](evidence/2026-10-16-closeout/cors-browser.html)、[结果](evidence/2026-10-16-closeout/cors-browser.json)。Origin `http://127.0.0.1:5173` → API `http://127.0.0.1:18765`，fetch credentials=include / EventSource withCredentials=true；POST 202、SSE completed，随后读取结果并核对 `ATGAAAGGGTAA`。只覆盖默认允许的 loopback Origin；不外推到任意域名/跨站 cookie 策略。
- 真 HTTP 429/413：[可复现脚本](evidence/2026-10-16-closeout/verify-admission-http.py)、[测量](evidence/2026-10-16-closeout/admission-http.json)。独立服务 1 worker / queue=1，20,000 条合成注释（1,357,796 B，SHA256 `cc1832fcf1cc839ffcc96187fb2742c364a50f0ee0e2df757c58e7a423c15851`），64 次 / 16 并发：7 次 202、57 次 429，拒绝码为 job_queue_full；已接纳的缺失 ID 任务明确 failed，没有伪造序列。提交 P50 1802.35 ms / P95 2083.33 ms（nearest rank）；这是低容量饱和诊断，不是性能提升。1,024 B 分片限额下，5 次 1,025 B 请求均 413，随后取消上传确认临时块删除。
- HTTP 并发：64 次提交、8 并发客户端，均 202；21 个实际任务，活动任务去重，其余任务完成后可重提。提交耗时 P50 37.29 ms / P95 116.83 ms，SSE 终态 completed；允许的 Origin 带 CORS header，未授权 Origin 无 header。详见[原始测量](evidence/2026-10-16-closeout/http-pressure.json)。这里只覆盖极小数据的 HTTP 服务，不等于饱和 429 实压、跨源浏览器 EventSource 或多用户集群验收。
- CDS 流式扫描：[基准脚本](evidence/2026-10-16-closeout/benchmark-cds.py)、[完整测量](evidence/2026-10-16-closeout/cds-benchmark.json)。20,001 条注释，3,117,944 B，SHA256 `502ce765e89f1bddeaaf085ecea584f5d247c247fa89db3f020a3225a4981aa6`。一次预热、10 次样本，P50 1243.88 ms，P95 1325.92 ms（nearest rank）；另一次 tracemalloc 运行峰值 4,331,359 B。仅是本地热缓存、3 bp 目标 CDS 的合成数据测量，不是整基因组 RSS，也没有声称比旧实现更快。
- HTTP 样本 FASTA SHA256 `6740da29c168d79d7a99bf4266e431a20ed8f203578e9dc32a110140990300de`。同机同工具独立重建干净 HEAD，gzip 基线 282,023 B；当前 284,814 B，15,360 B 增量上限保持不变。

## 远端与后续工作

- GitHub API 核实 [PR #1](https://github.com/caoronglin/primer-workbench/pull/1)、[#14](https://github.com/caoronglin/primer-workbench/pull/14)、[#17](https://github.com/caoronglin/primer-workbench/pull/17) 均已于 10 月 9 日合并。[v3.9.0](https://github.com/caoronglin/primer-workbench/releases/tag/v3.9.0) 于 `2026-10-09T11:32:29Z` 在仓库发布，非 draft / prerelease，有 Linux/macOS/Windows 包及各自 SHA256 共 6 个 uploaded 资产。[资产摘要及 CI 复核](evidence/2026-10-16-closeout/remote-release-ci.json)在本轮收口前再次核实，状态相同。资产存在不代表本轮工作树已发布，也不代表下载运行验收完成。
- remote main 为 `d58197f1fba5561d884ba23045e39511840bbd5f`；本机 HEAD 领先。最新三次 Quality baseline（10 月 14 日）failure；最近一次 `38510598854` 的 job steps 为空，只确认未进入测试，不推断原因。未提交/推送/发新 Release。
- **P4 新发现**：按 `argdefaults.py::TAGS_SEMI_QUAD` 使用 `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST=[[0,70,470,70]]` 后，真实引擎返回 F=33..53、R=501..521 等窗口内候选；换 `[[300,70,400,70]]` 后候选变为 F=332..352、R=412..432 等。历史 `0,70 ; 470,70` 是错误语法，不能据此继续断言 binding 不支持。现有生产服务仍未传约束，UI 未开放；下一步应依既有 §D 设计完成约束接入、独立回映射与去约束消融后再准入。本轮仅探测，不修改科学路径。
- **上传/解压 IO**：已定位 `UploadStore._complete_upload_locked` 的分片拼接 → 可选压缩字节哈希 → 解压/格式验证 → 规范内容哈希多遍 IO。合并读写/哈希是候选，不删除压缩比/总量限额、原始校验和或取消清理；尚无大文件对照基准，不声称已优化。
- **Python 3.15**：`uv python install 3.15 --no-bin --install-dir /tmp/primer-closeout-20261015/python315` 安装得到 3.15.0rc2；`uv pip install --dry-run --python .../bin/python3.15 --target .../python315-deps -r requirements.txt` exit 0，解析 39 包。这不是原生扩展编译/运行验证，也不是正式版全量兼容；项目仍保持 3.14，native explicit lazy 未实施。
- **k-mer**：现行候选预筛仍是 Python 分数阈值。若另做 k-mer，只能作为保守的性能预筛，必须先取得真实 B1 hit 分布并验证召回；BLAST 仍是唯一自动全基因组权威，不能因预筛或 Bowtie 成功改变 not_screened。
- **运行验收仍开放**：默认容量的大文件压力、慢消费者、长期清理、Docker、完整跨平台产物运行。低容量 429/413 和允许 Origin 的浏览器 CORS/SSE 已按上文范围闭环，不能继续笼统记为“从未实测”，也不等于上述开放条件已通过。B3 湿实验属于外部验证。
