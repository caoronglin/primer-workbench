# 视口、键盘与真实 200% 缩放验收

> 日期：2026-10-10
> 状态：P2 视口实测与 200% 缩放、键盘遍历完成；发现并修复一处真实横向溢出；另发现 Node 版本导致的前端门禁漂移。
> 基线提交：`d58197f`（`fix(ui): let every two-column grid child shrink, and test it via the AST`）。

## 任务与范围

本轮只做目标的 P2 验证债：(b) 375/768 布局实测与 1280 右侧空白定性，(c) 键盘导航与真实 200% 缩放。不做导航改版、不做科学判据改动。P1(a)(b)(c) 与 P2(a)(d) 本轮未触碰。

先纠正一条继承结论：**「1280 右侧空白」不是一个缺陷**。此前只有静态推断，实测在折叠与展开两种状态下右侧空白都是 0 px（见下表），该项按「不成立」结案，而不是记作已修复。

## 环境：一次真实的门禁漂移

前端门禁在本机出现 94 项失败，横跨 15 个文件，报错全部是 `window.localStorage` 为 undefined。这不是代码问题，是环境漂移：

| 运行时 | `npm run test:run` 结果 |
|---|---|
| Node v26.10.0（PATH 优先，miniforge） | 15 文件失败 / **94 项失败**，全部 `localStorage` undefined |
| Node v24.12.0（`/usr/local/bin/node`） | 75 文件 / 539 项，**538 通过、1 失败** |

定位过程：

1. 在 `d58197f~1` 的独立 worktree 上跑同一批用例，失败数与形态完全一致 → 不是本轮改动引入。
2. 单独 `new JSDOM('', { url: 'http://localhost:3000' })` 的 `localStorage` 是 `object`，排除 jsdom 25.0.1 自身缺陷。
3. 在 vitest 环境内探测：`window.location.origin` 正常，但 `window.localStorage` 与 `globalThis.localStorage` 都是 `undefined`。
4. 用 `/usr/local/bin/node`（v24.12.0）跑同一个测试文件：6/6 通过。

结论：vitest 2.1.9 的 jsdom 环境把 jsdom window 的属性拷到全局，Node 26 下 `localStorage` 不再是该 window 的自有属性，因此被跳过。**本仓库前端门禁必须在 Node 24 下运行**；这不是可以在仓库内改测试绕过的问题，所以没有加 setup 垫片掩盖它。

Node 24 下仍剩的 1 项失败是 `HeaderCompressed.review.test.jsx > reports multi-member plain gzip with a dedicated message`（`Unable to find role="alert"`）。同样在 `d58197f~1` 复现，属既有问题，与本轮无关，未修。

## 真实缺陷：375 下网格列撑破容器

`main` 的 `overflow-x: auto` 会把溢出的滚动条收在自身内部，于是页面级 `documentElement.scrollWidth > clientWidth` 断言始终为假。上一轮正是被这个假阴性骗过——只测页面级横滚就判定 375 通过。

把断言下沉到 `main` 与元素级后，375 暴露真实问题：

| 指标 | 修复前 | 修复后 |
|---|---:|---:|
| `main.scrollWidth` | 384 | 367 |
| `main.clientWidth` | 367 | 367 |
| `main` 内部横向滚动 | 是 | 否 |
| 溢出 `main` 右缘的元素数 | **13** | **0** |

根因：CSS Grid 项目默认 `min-width: auto`，列不会收缩到轨道宽度。模板页的两列容器用了 `lg:grid-cols-[minmax(0,440px)_1fr]`，`minmax(0, …)` 只约束**轨道**，不给项目的话，长 FASTA 名、ID 和 BED 行会按内容固有最小宽度把左列撑到 360 px（右缘 384），无视父级 319 px 的实际宽度。

修复是给三个页面的直接网格子项加 `min-w-0`，共 5 处：模板库两列、甲基化设计左列、任务历史左列与定义列表。jsdom 不做布局，回归因此断言产生该行为的类名契约（AST 深度扫描直接子级），375 的实际测量由真实浏览器给出。

## 三档宽度实测（真实按钮驱动）

采集方式：每个宽度都通过真实切换按钮改变侧边栏状态，不直接改 localStorage——实测发现应用会回写 localStorage，直接写入不生效，用写存储的方式采到的「展开」其实是折叠，那批数据已丢弃重采。

| 宽度 | 状态 | 侧栏宽 | main 宽 | 右侧空白 | 页面横滚 | main 内部横滚 | 溢出元素 |
|---:|---|---:|---:|---:|---|---|---:|
| 375 | 抽屉关闭 | 0 | 367 | 0 | 否 | 否 | 0 |
| 375 | 抽屉打开 | 56 | 367 | 0 | 否 | 否 | 0 |
| 768 | 折叠 | 56 | 704 | 0 | 否 | 否 | 0 |
| 768 | 展开 | 224 | 536 | 0 | 否 | 否 | 0 |
| 1280 | 折叠 | 56 | 1216 | 0 | 否 | 否 | 0 |
| 1280 | 展开 | 224 | 1048 | 0 | 否 | 否 | 0 |

768 展开后主区 536 px，仍完整可读、无溢出、无横向滚动；侧栏在 768 常驻是 `md:` 断点的既定设计，折叠按钮同时可用。这是取舍，不是缺陷。

原始 JSON 与截图：[evidence/viewport-keyboard-zoom-2026-10-10/](evidence/viewport-keyboard-zoom-2026-10-10/)。

**一条如实记录但未修的观察**：375 打开抽屉后侧栏只有 56 px 图标条，没有文字标签。原因是抽屉复用同一个 `sidebarCollapsed`（默认 true），移动端打开抽屉并不会展开标签。这是既有设计行为，不是本轮引入；本轮目标是实测而非导航改版，是否让移动抽屉强制展开标签属于产品决定，未擅自扩大范围。

## 真实 200% 浏览器缩放

上一轮结论是「原生 `Control+=` 不改变 DPR 与 `visualViewport.scale`，不算通过」。本轮换用浏览器自身的缩放设置，不再依赖模拟：临时 MV3 扩展在页面加载完成时调用 `chrome.tabs.setZoomSettings(mode: automatic, scope: per-tab)` 与 `chrome.tabs.setZoom(tabId, 2)`，并通过 CDP 在扩展 service worker 内读回 `chrome.tabs.getZoom` 作为浏览器侧证据。

| 证据 | 值 |
|---|---|
| Chrome 版本 | 154.0.8037.92（HeadlessChrome） |
| `chrome.tabs.getZoom`（扩展读回） | **2** |
| `devicePixelRatio` | 2 |
| CSS 视口宽度 | 640（物理 1280 ÷ 2） |
| `visualViewport.scale` | 1 |
| `getComputedStyle(document.body).zoom` | `1` |

`visualViewport.scale = 1` 说明这不是捏合缩放，而是真正的浏览器页面缩放，CSS 视口被真实压缩到一半。

200% 下模板库：页面横滚否、`main` 内部横滚否、溢出元素 0、可聚焦元素 36 个，标题「模板库 / 已安装模板 / 本地数据目录」均可见。

CDP 读回原始输出：[native-zoom-cdp.json](evidence/viewport-keyboard-zoom-2026-10-10/native-zoom-cdp.json)。

## 键盘导航

在真实 200% 缩放下逐次按 Tab 记录焦点：

- 模板库 36 个可聚焦元素，前 18 个焦点逐个记录，**全部 `:focus-visible` 为真**且带可见焦点指示（17 个 `box-shadow`，「使用说明」链接用 `outline: solid`）。
- 焦点顺序覆盖真实操作链：切换导航栏 → 载入序列 → 语言 → 帮助 → 调色盘 → 主题 → 搜索框 → 来源下拉 → 每个库条目及其删除按钮 → 数据目录 → 读取目录 → 安装并索引 → 拖拽区。无一落在视口外。
- 走完 36 个后焦点离开页面进入浏览器栏，再按即回到页首，**无键盘陷阱**。

200% 下纯键盘完成真实任务：聚焦序列框输入蛋白序列 → Tab 至「运行优化」→ `Enter` 提交 → 任务 `completed`，baseline 与 optimized 均 69 bp，结果区与保存控件出现，布局仍无溢出无横滚。截图 [zoom200-synthesis-result.png](evidence/viewport-keyboard-zoom-2026-10-10/zoom200-synthesis-result.png)。

未覆盖：全站 12 个页面逐页遍历。本轮覆盖模板库与合成页两条真实任务链；其余页面的 Tab 序列未逐页记录。

## 附带修复：serve.sh 在严格模式下启动即失败

工作树里 `scripts/serve.sh` 有一处未提交修复，本轮补上回归并提交。缺陷是真实的：脚本 `set -euo pipefail`，但 `HEALTH_URL` / `READY_URL` 用 `${EFFECTIVE_PORT}` 拼装，而 `EFFECTIVE_PORT` 在其后才赋值。

```
scripts/serve.sh: 行 46: EFFECTIVE_PORT: 未绑定的变量
```

任何调用方式（含 `--help`）都在解析参数之前就中止。修复把两个 URL 的拼装移到 `EFFECTIVE_PORT` 赋值之后。

回归 `tests/test_serve_script.py` 只执行变量初始化前导段，不绑端口、不起服务、不写 PID 文件（后端全量 1559 → 1562 的三项增量即来自此文件）。

- `test_serve_prologue_expands_under_strict_mode`：未设 `PORT` 时前导段在 `set -u` 下正常展开，`HEALTH_URL` 为 `http://127.0.0.1:8000/api/v1/health`。
- `test_serve_prologue_honours_explicit_port`：`PRIMER_WEB_PORT=9100` 时 `READY_URL` 为 `http://127.0.0.1:9100/api/v1/ready`。
- `test_serve_prologue_assigns_port_before_first_url_reference`：直接守护赋值顺序，失败信息指向真正的原因。

负对照：把 `scripts/serve.sh` 暂存回缺陷版本后三项全部失败。修复后 `PRIMER_SERVE_WAIT=25 bash scripts/serve.sh` exit 0，health 200、ready `data_dir=ok uploads_dir=ok jobs_dir=ok primer3_engine=ok`。

## 门禁

```text
# 后端
.venv/bin/python -m pytest tests/ -q          1562 passed, 1 skipped, 34 deselected, 283.25 s, exit 0
.venv/bin/python -m ruff check primer3 tests   All checks passed, exit 0

# 前端（Node v24.12.0，见环境一节）
npm run lint                                    exit 0
npm run build                                   exit 0
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
                                                538 passed, 1 failed（既有，见上）, exit 1
node scripts/sync-web-assets.mjs                exit 0
git diff --exit-code -- primer3/web_assets      无差异, exit 0
```

`ruff check` 不接受 `scripts/serve.sh` 作为参数（它是 shell 脚本），首次调用报了 319 个 `invalid-syntax`，属我的命令错误，已按门禁定义重跑。

## 未覆盖与仍开放

- 全站 12 个页面未逐页做 Tab 序列与 200% 记录；本轮覆盖两条真实任务链。
- 375 移动抽屉只有图标条无标签，是否强制展开待产品决定，未改。
- Node 26 会让本仓库前端门禁出现 94 项环境性失败。当前靠选用 Node 24 规避；根治需升级 vitest 或固定工具链版本，属独立变更，未在本轮做。
- `HeaderCompressed.review.test.jsx` 的既有多成员 gzip 用例仍失败，本轮未修。
- P1(a)(b)(c)（三态前端呈现、派生模板落盘、非标准密码表锁定）与 P2(a)(d)（运行中取消端到端、reader-registry 并发）本轮未开始。

回滚单元：`scripts/serve.sh` 赋值顺序 + `tests/test_serve_script.py` 一个提交；网格 `min-w-0` 与其 AST 回归已在 `d58197f`，独立可回滚；本记录与证据目录仅文档。
