# 2026-10-17—18 前端修复、真实浏览器验收与独立审计缺陷收口

> 日期：2026-10-18（工作起于 2026-10-17 23:25，跨零点）
> 状态：**已实施并通过本地全量门禁与真实浏览器复核**；工作树未提交、未推送、未发布；浏览器/容器/跨平台/湿实验等环境项仍开放
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交工作树修改
> 科学边界：未修改 Tm 模型、3′ 规则、评分常数、坐标语义或任何默认设计参数

## 1. 本轮范围与交付

| 交付 | 内容 | 回滚单元 |
|---|---|---|
| A. FASTA 索引构建有界读取 | `primer3/web/genome/fasta_stream.py::index_fasta` 从无界 `readline()` 改为 1 MiB 分块状态机；未换行染色体不再整行进内存，未换行 BGZF 记录也可索引；几何字段语义逐字节保持 | 该函数 + `tests/test_fasta_indexer.py` 的 4 组新回归（30 tests，原 17） |
| B. 真实浏览器验收 | 真实 Chromium 驱动构建产物（非 dev server）：应用外壳、首次坐标帮助、P4 环状扩增端到端、暗色/375×812、i18n/图标/控制台错误。所有清单项 PASS，另发现 2 个真实缺陷 | 只新增 `docs/optimization/evidence/2026-10-17-browser/` |
| C. 前端修复 | D1 侧栏展开态版本号缺 `V`；D2 编辑序列后过期的文件名徽标；F3 任务轮询失败导致表单永久禁用/旧取消失败错误残留；F4 环状删除区间未按模板长度约束 | `Sidebar.jsx`；`usePersistentSequence.js`；`OutwardDesignPage.jsx`、`GeneCdsExtractor.jsx`、`i18n.jsx` 及各自测试（独立回滚） |
| D. 独立审计缺陷 | 4 项已复现缺陷：Gene ID CDS 嵌合拼接、环状 `end > L` 被取模折叠、保留骨架 40–59 bp 产物区间倒置、缺 `seqids` 时静默读第一条记录 | 每项「产品修复 + 测试」独立回滚，见[证据](../optimization/evidence/2026-10-18-audit-fixes/README.md) |
| E. 开发环境文档 | Node 26 的 vitest/jsdom 不兼容给出可选 `NODE_OPTIONS=--no-experimental-webstorage` 路径；正式门禁仍为 Node 22/24 | `docs/operations/development.md` 单条 |

未提交、未推送、未发布：本轮没有 `git commit`，没有替换用户环境，没有触发远端 CI/Release。

## 2. 门禁结果（实际执行）

后端（Python 3.14.8，`.venv/bin/python`；命令清除 `*_PROXY`/`NO_PROXY` 等变量）：

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120` | **1657 passed, 1 skipped, 34 deselected, 1 warning, 320.03 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `git diff --check` | 无输出 | 0 |

- 唯一 skip：`tests/test_p1_fasta_validator_equivalence.py:378`，需 `PRIMER_REAL_GENOME_TIMING=1` 的 4 GiB 计时，属既有 opt-in；34 deselected 为 `pyproject.toml` 的 `-m 'not legacy'`。
- 警告为第三方 `StarletteDeprecationWarning`（fastapi.testclient/httpx），非本轮引入。

前端（Node 24.12.0，项目支持范围；`.tool-tmp/node24` 为本地验证用安装，gitignored）：

| 命令 | 结果 | 退出码 |
|---|---|---|
| `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **82 files / 599 tests passed** | 0 |
| `npm run lint` | 无告警 | 0 |
| `npm run build` | 构建成功（约 2.8 s） | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 37 文件全一致，无输出 | 0 |
| `node scripts/check-frontend-budget.mjs` | Bundle budget OK；gzip 增量 **+9,673 B**（上限 15,360 B） | 0 |
| Node 26.10.0 + `NODE_OPTIONS=--no-experimental-webstorage` 同命令 | 82 files / 599 tests passed（仅作本机兼容证据，不替代正式门禁） | 0 |

## 3. 真实浏览器验收（2026-10-17，修复前基线）

证据：[浏览器验收记录](../optimization/evidence/2026-10-17-browser/README.md)，15 张截图 + 关联 API JSON。
清单结果：应用外壳 PASS；首次坐标帮助（自动出现→Esc/外部点击关闭→重载不再自动出现→问号重开）PASS；
P4 环状扩增（导航位置、双栏、删除/线性化、四值窗口、tails、头部与编辑器同步、真实任务 3 对引物与同步 API 一致、`position_constraint_enforced=true`）PASS；
暗色/375×812（docSW=375、0 溢出、抽屉）PASS；跨 12 中文 + 6 英文路由无原始 i18n key、无坏图、0 console/page error PASS。
有限边界：模板库为空故模板来源未验；tails 未在真实运行中使用；仅 375/1280 两档；未做独立科学复算。

## 4. 修复与复核

### 4.1 前端（用户指令「优化好前端」）

| 项 | 修复 | 复核 |
|---|---|---|
| D1 | `Sidebar.jsx` 展开态 `D509引物设计平台 · V${__APP_VERSION__}` | 真实浏览器：展开宽度 224 px，页脚 `D509引物设计平台 · V3.9.0` |
| D2 | `usePersistentSequence.update()`：无显式 `name` 且值变化时清除文件名；同值保留 | 真实浏览器：上传 `reaccept.fa` 后徽标显示，编辑 123→124 bp 后徽标消失；jsdom 2 项回归 |
| F3 | 两页面把 `job.isError` 视为非运行态；显示「无法获取任务状态」+ 重试按钮；提交/重置时 `cancel.reset()` | jsdom 4 项新回归（含中英文案、重试、旧取消错误清除）；真实浏览器未人为制造持久 404（如实标为未验） |
| F4 | 按粘贴序列长度（或单 seqid 模板 `total_length`）校验环状删除区间；`end == length` 合法 | 真实浏览器：720 bp + `end=5000` 被拦，提示「删除区间超出环状模板长度（模板 720 bp）。」；jsdom 1 项 |

证据：[前端修复复核](../optimization/evidence/2026-10-17-frontend-fixes/README.md)，3 张截图。

### 4.2 后端（独立审计）

4 项缺陷的复现、口径、red→green 与回滚单元见[审计修复证据](../optimization/evidence/2026-10-18-audit-fixes/README.md)。定向结果：`tests/test_gene_cds.py tests/test_circular_mapping.py tests/test_outward_design.py` **97 passed / 0 failed**（exit 0）；在隔离副本仅回退 4 处实现时同一命令 **12 failed / 85 passed**（exit 1）。全量结果见 §2（1657 passed）。

关键口径：
1. 基因伪转录本只承接「直接以基因为 Parent」的 CDS，多 Parent 行归入解析到的转录本，杜绝跨转录本嵌合「最长 CDS」。
2. 环状 `end > L` 明确 422；`end == L` 且 `start != 0` 合法；`start == 0, end == L` 保留歧义错误。
3. 无显式 `product_size_range` 且保留骨架 < 60 bp 时，在调用引擎前给出可操作的 422；显式区间仍交给引擎。
4. 缺 `seqids` 且未指定 `seqid` 时探测第二条记录并拒绝静默取第一条。

### 4.3 FASTA 索引构建

- 差分一致性（旧实现 = 基线提交源码，7 种 chunk 大小）：**987 + 24 + 50 + 5 次比较，0 差异**，含 CRLF/空白/空行/无尾换行/跨块 CR/BGZF 与重复 ID 异常消息；Lead 独立复跑 4 个脚本均 exit 0。
- 128 MiB 单行序列：峰值 RSS 增量 **257 MiB → 2 MiB**，索引 0.329 s → 0.180 s（单次运行，非 P50）。
- 32 MiB / 60 bp 换行文件：旧 541.8/567.0 ms，新 368.4/362.9 ms（同机两次，无回退）。
- 未换行 1.6 MiB BGZF 记录由「readline 1 MiB 上限报错」变为可索引。
- 残留下限：header 行仍整行保留（描述文本入索引）；`_INDEX_CHUNK` 是模块常量而非设置项。
- 证据与可复现脚本：[索引证据](../optimization/evidence/2026-10-17-index/README.md)。

## 5. 未验证与开放项

- Docker/podman、Windows/macOS 完整便携包运行、跨平台产物；湿实验真值；真实 AT/屏幕阅读器；Docker 下 CORS/SSE/429 压测；多日长驻清理。均维持**未验证**，不得写成通过。
- F3 的持久轮询失败只在 jsdom 覆盖，未在真实浏览器人为制造；异步任务链路上的 50 bp 新校验未单独覆盖（同步 422 已覆盖）。
- F4 模板来源多 seqid 场景因 API 无每条序列长度而保持宽松。
- 元数据「有但不完整 `seqids`」的边界仍可能静默取第一条（数据一致性问题，未扩大修复范围）。
- Python 3.15 仍是本地隔离验证与独立 CI 定义，远端未跑、容器与默认发布目标未切换。

## 6. 环境事件（如实记录，不当作产品失败）

本轮多次遇到宿主沙箱资源耗尽：`spawn bwrap EAGAIN`、`can't start new thread`。其中一次后端全量出现 4 项线程耗尽失败（3 个 registry 压力用例 + 1 个 legacy 设计用例），在停止并发的浏览器/其他测试负载后**同一全量命令 1657 passed / exit 0**；另一次 Node 26 全量出现 95 项 `localStorage` 失败，根因是 Node 26 全局 experimental webstorage 遮蔽 jsdom。前者按环境问题处理并重跑取得干净结果，后者已写入开发文档的可选 workaround。

## 7. 文档联动

- 本文件已登记到 [docs/README.md](../README.md)。
- [plan.md](../../plan.md) 追加 §23 状态。
- [2026-10-16 区间读取优化](2026-10-16-region-read-optimization.md) 中「索引构建长行处理仍待审计」已标注闭环。
- [开发文档](../operations/development.md) 补充 Node 26 可选运行方式与最终 82/599 计数。
