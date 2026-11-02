# 图标、首次帮助、P4 与上传 IO 实施验证

> 日期：2026-10-16
> 状态：已实施；本地后端/前端门禁通过，HTTP 已验收；当前真实浏览器、跨平台和长期验收仍开放
> 基线提交：`0d7c117`，承接既有未提交 CDS / 模板库工作树；未提交、未发布
> 设计：[用户确认并修订的设计](2026-10-16-brand-help-p4-design.md)

## 1. 实施与回滚单元

| 单元 | 文件 / 关键符号 | 结果与回滚范围 |
|---|---|---|
| P4 | `services/outward_design_service.py` 的 `design/_resolve_sequence/_design_pairs/_read_pairs`；`schemas/cloning.py` 的 `OutwardDesignRequest`；`api/v1/cloning.py` 的异步路由；jobs schema/executor；`features/outward/`、App/navigation、任务历史/i18n | 正确四值窗口传入真实引擎；越界与回读不一致明确失败；保存模板读取限制 500,000 bp；前后检查取消。独立入口在批量设计下方，与单设计同为左侧最多 480px 的响应式双栏。页头载入与编辑区双向同步，换序列清除旧结果。以上文件的 P4 片段独立回滚，保留既有 CDS 工作 |
| 首次帮助 | `ContextHelp`；`FormField` 可选 `hintPopover`；单设计和克隆坐标说明 | 首次可见时显示，关闭/Esc/外部点击后按功能版本存储；问号可重看。存储失败时会话记忆。只有说明折叠；风险、校验错误和缺失证据仍常驻。可按组件和接入点回滚 |
| 图标 | `packaging/icons/`、`scripts/build-icons.py`、网页 public/static、index、Sidebar | 幼苗 + DNA 矢量母版与 PNG/ICO/ICNS。格式/尺寸可解码；不代表桌面安装运行已验收。来源见[图标记录](2026-10-16-icon-source.md)；资源与引用一起回滚 |
| 上传 IO | `storage/uploads.py` 的 `_complete_upload_locked/save_stream` | 拼接时流式 SHA256；payload 未变化时复用摘要。gzip 解压内容另算。只回滚这两段，保留格式校验、扩展上限、失败清理 |
| 测量 | `scripts/benchmarks/specificity-inputs.py` | 可复现 B1 输入与 BLAST hit 测量，不改变生产筛选。独立移除即可 |

未改动 Tm 模型、3′ 判据、评分常数或科学默认值。窗口“已约束”只指设计位置，不表示全基因组特异性通过。产物按实际结合位置计算；未覆盖完整骨架时页面明确标注。不同 FASTA 条目不能拼成一个环。

## 2. 环境与复现

机器 `rlcao-ubuntu`，AMD Ryzen 7 8845HS，Linux 7.0.0-38 / glibc 2.43；Python 3.14.6；Node 24.12.0；Vite 5.4.21 / Vitest 2.1.9。图标导出 CairoSVG 2.9.1 / Pillow 12.3.0。SMB 上脚本执行位不可直接使用，因此前端用同版本 Node 调用工具 CLI；后端在本地隔离副本执行，避免把 SMB 原生工具权限错误当成业务回归。未覆盖原有工作树，未对无关脚本执行位作功能性修改。

后端目录 `/tmp/primer-closeout-20261015/snapshot`，本轮修改覆盖到该副本；打包另用 `/tmp/primer-next-20261016/package-snapshot`，不向测试目录写 egg-info。

```bash
export PYTHONPATH=/tmp/primer-closeout-20261015/pinned-deps:/tmp/primer-closeout-20261015/python-deps:/tmp/primer-closeout-20261015:/mnt/smb/t25ronglin/code/primer/.venv/lib/python3.14/site-packages
export PATH=/tmp/primer-closeout-20261015/tools/ncbi-blast-2.17.0+/bin:/tmp/primer-closeout-20261015/tools/bowtie:$PATH
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset ALL_PROXY all_proxy HTTP_PROXY http_proxy HTTPS_PROXY https_proxy
```

前端命令在 `frontend/` 执行，Node CLI 为 `/tmp/primer-closeout-20261015/node-v24.12.0-linux-x64/bin/node`，设置 `ESBUILD_BINARY_PATH=/tmp/primer-closeout-20261015/esbuild`。保留已安装且与当前 lock 对应的依赖，没有重复执行 `npm ci`。

## 3. 实跑门禁

| 精确命令（前端 node 为上述绝对路径） | 结果 / 退出码 |
|---|---|
| `python3 -m pytest tests/test_outward_design.py tests/test_upload_chunk_api.py tests/test_upload_storage_batch_persistence.py tests/test_p1_upload_complete_async.py -q -o addopts=''` | 81 passed / 0；6.66 s |
| `timeout 900 python3 -m pytest tests/ -q -o faulthandler_timeout=120` | **1602 passed / 8 skipped / 0**；488.85 s；1 个第三方弃用警告 |
| `node node_modules/vitest/vitest.mjs run --pool=threads --poolOptions.threads.singleThread=true` | **82 文件 / 589 passed / 0**；292.44 s |
| `node node_modules/eslint/bin/eslint.js 'src/**/*.{js,jsx}'` | 0 |
| `PYTHONPATH=.venv/lib/python3.14/site-packages python3 -m ruff check primer3 tests scripts/build-icons.py scripts/benchmarks/specificity-inputs.py` | All checks passed / 0 |
| `node node_modules/vite/bin/vite.js build` | 0；新页面按需拆包，无新增前端依赖 |
| `python3 scripts/build-icons.py` | 0；ICO 16/32/48/64/128/256；ICNS 最大 1024，可解码 |

保存模板真实 HTTP 后补验曾复现首条字节拼接失败和第二条未消费前序流；新增回归先得到 3 failed / 32 passed，再修复消费/解码及跳过记录期间取消，相关 81 项回归通过。前端补齐页头新序列同步和编辑反向同步，换输入清除旧结果。

首次全量前端为 587 passed / 1 failed：旧克隆测试直接读取常驻坐标说明。调整为先打开帮助再核对带符号 overhang，原有科学文字断言保留，重跑全量通过。首轮 P4 桩坐标有三处本来就在窗口外，原逻辑过滤后测试仍通过；改用合法桩坐标，单独保留越界失败断言。两次测试命令误写不存在的文件名，未执行用例，未计入通过数。Node/npm 包脚本直接执行遇 SMB `Permission denied` 后改用 CLI；一次 Vite 错用 `--root` 退出 1，纠正后构建通过。

静态资源构建后执行 `node scripts/sync-web-assets.mjs`，退出 0；`frontend/dist` 与 `primer3/web_assets` 全部 **41 文件逐字节一致**。`node scripts/check-frontend-budget.mjs` 退出 0：代码 gzip 291,172 B，相对 HEAD 增加 9,149 B，低于 15,360 B 门限。`git diff --exit-code -- primer3/web_assets` 因本轮未提交资源替换预期退出 1，不能将它写成工作树无差异。

原始日志、JSON 和运行探针：[证据目录](evidence/2026-10-16-brand-p4/)。8 个 skip 仍计为 skip，不计作运行通过；前轮 BLAST/Bowtie 补验也不混入本轮数字。

## 4. 运行与性能

真实本机 HTTP `:8767`，仅合成 DNA、隔离数据目录：普通删除、跨原点删除和线性化均 202 入队后 completed，各返回 3 对，引物窗口/尾序列断言通过。首页、SVG、PNG 200 且 MIME 正确。另通过双条目 FASTA 上传→索引→指定第二条 circleB→返回 3 对的保存模板闭环。取消请求实验中 20 kb 设计已在约 9 ms 内完成，取消未抢先成功；不据此宣称真实 HTTP 中途取消已验证。结果发布前取消检查由定向回归覆盖。另验收已完成任务取消返回 false 且保持 completed、另一所有者 GET 404、原始模板参数覆盖 422。

真实 HTTP 慢消费者使用**生产 SSE 路由**，仅注入合成任务/仓库与队列观测：10,000 次 8 KiB 进度，客户端读取首字节后暂停 5 s；队列峰值 32（容量 32），断开后订阅数从 1 归零。该结果验证短时背压与退订，不替代多日运行。

应用生命周期周期清理：间隔 0.05 s、TTL 1 h，手工设置 2 h 前的过期暂存目录；实际周期任务移除过期目录、保留近期目录；4 个窗口缓存仅保留最新 2 个，观测约 0.06 s。加速夹具不代表真实多日老化。

上传对照用本机 `/tmp`、固定 seed 7 DNA、256 KiB/4 MiB/32 MiB 三档，普通/gzip/BGZF，每组 5 次，P95 为最近秩分位。每次校验最终内容摘要一致；只计 finalize，分片写入不计时。基线为 `HEAD:primer3/web/storage/uploads.py`。32 MiB（含头/换行 33,554,444 B）结果：

| 格式 | 基线 P50/P95 ms | 当前 P50/P95 ms | 额外完整哈希读取字节（基线 → 当前） |
|---|---|---|---|
| 普通 | 138.31 / 170.22 | 91.15 / 91.87 | 67,108,888 → 0 |
| gzip | 198.97 / 203.50 | 198.05 / 200.88 | 44,707,307 → 33,554,444 |
| BGZF | 169.85 / 177.31 | 154.23 / 161.96 | 20,014,148 → 0 |

这里只统计哈希额外读取，格式校验/解压的 IO 仍存在。gzip 总耗时基本不变；普通与 BGZF 有减少。机器同时有其它验证负载，结果不作为部署吞吐或默认最大容量承诺。全档指纹、P50/P95、实际哈希读字节见 JSON。

B1 测量：固定参考 SHA256 `211aed1e9482ed391d18140b15add849c52d9ecf8c7692b926cb01c7e88e97b0`；BLAST+ 2.17.0+；22 对 / 44 条引物，左 hit 合计 18、右 22，单对最多 4 个 hit，无截断。5 次复用数据库检查 P50/P95 为 15,677 / 21,158 ms，仅代表本轮诊断，不作加速收益结论。尚无含 indel 的 k-mer 召回证明，生产过滤仍关闭。

## 5. Python 3.15 与开放项

正式 [Python 3.15.0](https://www.python.org/downloads/release/python-3150/) 源码 SHA256 `ba4bed1ba346b916890b76d9e320451420aa69f6408997d33c66482eeae3d575`，在 `/tmp` 使用 GCC 15.2.0 编译、未更改默认解释器。uv 0.12.10 尚找不到该版本下载；源码首次使用 conda 编译器缺 zlib 头，改系统编译器后成功。该构建仍缺 `_sqlite3` 等标准库模块。

`python3.15 setup.py build_ext --build-temp .../native315/temp --build-lib .../native315/lib` 两个原生扩展编译成功；独立探针返回 3 对合法窗口引物、Tm 59.597489972131314；`lazy import` 声明后、首次访问前不载入扩展，首次访问后载入。**只验证原生小范围能力**。`uv pip install --python .../venv315/bin/python -r requirements.txt pytest ruff httpx build` 退出 1，pandas 2.3.3/Cython 构建失败；完整依赖与全量兼容未通过，生产 explicit lazy 未接入，继续使用 3.14。

本轮做了主代理自查，独立外部代码审查尚未完成。当前浏览器工具 inventory 为空，尝试选定会话与 iab 均返回不可用；没有声称实际页面截图、明暗/375px 验收完成。Docker、macOS/Windows 全平台包运行、默认容量大文件压力、多日清理仍开放。新图标和包的格式检查不能替代平台运行。


## 6. 打包与资源对账

`python3 -m build --no-isolation --outdir /tmp/primer-next-20261016/packages` 在独立打包副本完成 wheel + sdist，退出 0；`scripts/verify-wheel.py` 和 `scripts/verify-sdist.py` 均退出 0。wheel 含 2 个本平台原生扩展、34 个 JS/CSS 资源。两种包各 41 个网页文件（含 SVG/PNG）加 4 个核心源码，共 45 文件与当前源码/构建逐字节一致；产物 SHA256 见 package-manifest.json。这里只验证 Linux CPython 3.14 wheel 与源码包，不把它记作 Windows/macOS 便携包验收。


后续源码核对还发现旧 `CloningService._resolve_template` 的多条目跳读分支仍未消费共享 chunk 迭代器，与本轮 P4 修复前的调用模式相同。该旧酶切路径尚未单独运行复现，本轮没有把未经验证的推断写为已修复；需另补真实模板酶切回归和有界读取验收。

独立 wheel 运行验收：解包至 `/tmp/primer-next-20261016/wheel-runtime`，从该目录实际加载 `primer3` 和原生扩展，用 TestClient 请求图标与 P4 均 200，返回 3 对（退出 0）。该检查不是浏览器或跨平台便携包运行。

后续状态更新：上述旧酶切多条目跳读和保存模板大小边界已在[接续收尾验证](2026-10-16-followup-closeout-verification.md)中完成修复，并通过回归、真实 HTTP 和 500 MiB 边界验收；本段旧描述保留作当时的审计快照。Python 3.15 按用户要求挂起。
