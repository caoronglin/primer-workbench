# 2026-10-17 Browser acceptance — Primer3 Workbench / D509 引物设计平台

| 日期 | 状态 | 基线提交 | 执行方式 |
| --- | --- | --- | --- |
| 2026-10-17 | 完成（证据已记录；后续修复已复核） | `0d7c117`（worktree 含 Lead 的既有未提交改动；本次仅新增本目录） | 真实 Chromium（agent-browser 0.27.0），复用 Lead 的共享会话 |

本文件是**浏览器验收证据**，不是产品文档。所有结论只覆盖本文件明确写出的观察；未观察到的项目在 §6 中列为 `未验证`。

> 2026-10-18 更新：本文件 §5 记录的 D1（展开侧栏版本号缺 `V`）与 D2（编辑序列后文件名徽标过期）已在真实浏览器中复核修复，
> 证据见[前端修复复核](../2026-10-17-frontend-fixes/README.md)。本文件的原始截图与描述保留为验收当时的状态。

---

## 1. 环境

| 项 | 值 |
| --- | --- |
| 应用 URL | `http://127.0.0.1:8788/`（隔离数据目录，后端由 Lead 的长驻 job 提供） |
| 后端健康检查 | `GET /api/v1/health` → `200`，body `{"status":"ok","service":"primer-web"}` |
| 前端形态 | 8788 直接服务构建产物（hashed assets，如 `/assets/OutwardDesignPage-E0S45a1d.js`），不是 Vite dev server |
| 浏览器驱动 | `agent-browser 0.27.0`（`.tool-tmp/ab.sh --version`） |
| 浏览器内核 | `HeadlessChrome/154.0.0.0`；可执行文件 `chrome-154.0.8037.92/chrome`；UA `Mozilla/5.0 (X11; Linux x86_64) … HeadlessChrome/154.0.0.0 Safari/537.36` |
| Python | `Python 3.14.8`（`.venv/bin/python`，仅用于生成测试数据与读取 JSON） |
| 视口 | 1280×577（清单 1/3 的加载尺寸）、1280×800（清单 4 结束后的恢复尺寸）、375×812（清单 4 窄屏）；DPR = 1 |
| 媒体 | 测试开始为 light；清单 4 先 `set media dark`，再通过 UI 切到 dark；结束时 `set media light` |
| 语言 / 主题 | `zh` / `light`（结束时已恢复；dark 期间截图见 §5） |
| 共享会话初态 | `localStorage` 中**没有**任何 `primer3-help-v1:*` key；侧栏为 collapsed；主题 key `primer3-theme=light` |

`agent-browser console` / `errors` 可用（`--help` 中列出 `console [--clear]`、`errors [--clear]`）。本次先写入 `console.error("ACCEPTANCE-PROBE")`，确认 `console` 输出 `[error] ACCEPTANCE-PROBE`，再清空；说明“0 条 console error”不是采集器失效导致的假阴性。

---

## 2. 关键命令（可复现）

所有浏览器命令都通过 `.tool-tmp/ab.sh`；本地 HTTP 的 curl 均去掉代理变量。截图目录简写为 `EVID`。

```bash
EVID=/mnt/data02/T25ronglin/code/primer/docs/optimization/evidence/2026-10-17-browser

# 基础设施
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8788/api/v1/health
for p in / /static/favicon.png /static/brand-icon.svg; do
  env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
    curl -s -o /dev/null -w "$p -> %{http_code}\n" "http://127.0.0.1:8788$p"
done

# 浏览器与会话
.tool-tmp/ab.sh --version
.tool-tmp/ab.sh open http://127.0.0.1:8788/
.tool-tmp/ab.sh snapshot -i
.tool-tmp/ab.sh eval 'JSON.stringify({...})'
.tool-tmp/ab.sh click @e2                       # 展开侧栏
.tool-tmp/ab.sh screenshot --full $EVID/01-root-1280x577-light.png

# ContextHelp 首次出现 / 关闭 / 重载 / 手动打开
.tool-tmp/ab.sh eval 'document.querySelectorAll("button[aria-label^=\"查看说明\"]")[1].scrollIntoView({block:"center"})'
.tool-tmp/ab.sh press Escape
.tool-tmp/ab.sh reload
.tool-tmp/ab.sh click @e23                      # 坐标提示的 ? 按钮
.tool-tmp/ab.sh click "h1"                      # outside click

# P4 outward
.tool-tmp/ab.sh click @e46                      # 侧栏 环状扩增
.tool-tmp/ab.sh upload "header input[type=file]" "$EVID/template-720bp.fasta"
.tool-tmp/ab.sh keyboard type A                 # 在 #outward-sequence 末尾追加一个碱基
.tool-tmp/ab.sh select "#outward-operation" linearize
.tool-tmp/ab.sh select "#outward-operation" delete
.tool-tmp/ab.sh click "button[type=submit]"
.tool-tmp/ab.sh network requests --filter outward

# 同一请求的 API 相关性证据
EVID="$EVID" .venv/bin/python - <<'PY'
import json, os
EVID = os.environ["EVID"]
seq = "".join(line.strip() for line in open(f"{EVID}/template-720bp.fasta") if not line.startswith(">"))
payload = {"sequence": seq, "operation": "delete", "start": 0, "end": 100,
           "forward_window": 60, "reverse_window": 60, "num_return": 3,
           "forward_tail": "", "reverse_tail": ""}
open(f"{EVID}/outward-api-request.json", "w").write(json.dumps(payload, indent=2))
PY
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  curl -s -X POST http://127.0.0.1:8788/api/v1/cloning/outward-design \
  -H 'Content-Type: application/json' --data-binary @"$EVID/outward-api-request.json"

# 深色 / 窄屏 / 恢复
.tool-tmp/ab.sh set media dark
.tool-tmp/ab.sh click @e7                       # 主题切换（stored light 优先，见 §3.4）
.tool-tmp/ab.sh set viewport 375 812
.tool-tmp/ab.sh eval 'JSON.stringify({docSW:document.documentElement.scrollWidth, iw:innerWidth, ...})'
.tool-tmp/ab.sh screenshot $EVID/08-primer-design-375x812-dark.png
.tool-tmp/ab.sh set viewport 1280 800
.tool-tmp/ab.sh set media light
.tool-tmp/ab.sh click @e8                       # 恢复 light
```

---

## 3. 验收清单逐项结果

### 3.1 App shell — **PASS**（含 1 个 cosmetic 缺陷 D1）

| 检查点 | 实测 |
| --- | --- |
| root title | `document.title = "D509引物设计平台"`；header `h1` 文本同为 `D509引物设计平台` |
| 版本 | collapsed 侧栏（默认）文本为 `⋯\nV3.9.0` → **V3.9.0 可见**；expanded 侧栏底部为 `D509引物设计平台 · 3.9.0`（见 D1） |
| favicon | `GET /static/favicon.png` → **200**；浏览器 network 也记录 `/static/favicon.png` 200 |
| brand icon | `GET /static/brand-icon.svg` → **200**；`[...document.images]` → `{src:"/static/brand-icon.svg", naturalWidth:150, complete:true}` |
| header brand mark | 实际渲染尺寸 32×32，`naturalWidth=150 > 0` |
| console errors | 清空后重载 `#/primer-design`，`console` 0 条、`errors` 0 条；探针 `console.error("ACCEPTANCE-PROBE")` 能被捕获，说明采集链路有效 |
| 布局 | 1280×577、collapsed 侧栏 `docSW=1280`；无横向溢出 |

证据：`01-root-1280x577-light.png`（collapsed）、`02-root-1280x577-light-sidebar-expanded.png`（expanded）、`14-final-restored-1280x800-light.png`（结束时恢复态）。

### 3.2 首次运行坐标 ContextHelp — **PASS**（等价首次运行；未新建 Chrome profile）

> **关于 “fresh profile”**：本次没有新建 Chrome profile（Lead 要求复用共享会话，且禁止 `ab.sh close`）。测试开始时该会话的 `localStorage` 中没有任何 `primer3-help-v1:*`，模块级 `dismissed` 集合也为空，因此对该功能等价于首次运行；这是本项结论成立的前提，特此记录。

源码依据（只读）：`frontend/src/shared/components/feedback/ContextHelp.jsx`
- 存储 key：`primer3-help-v1:${helpId}`，dismiss 值 `"dismissed"`。
- 自动出现：`firstVisit` + `IntersectionObserver`，trigger 进入视口时 `setOpen(true)`。
- 关闭：Escape 调 `close(true)`（并回焦 trigger）；`pointerdown` 在 anchor/panel 之外调 `close()`。
- 集成：`frontend/src/features/primer-design/PrimerDesignPage.jsx:1811`，`helpId="design-coordinates"`，trigger 的 accessible name 为 `查看说明: 区间坐标`。
- 页面内还有 `helpId="genome-coordinates"`（line 1579，`firstVisit={false}`），它不会自动出现，本次自动出现测试针对 `design-coordinates`。

实测步骤与观察：

1. **初态无 key**：`Object.keys(localStorage)` 中没有 `primer3-help-v1:*`。
2. **自动出现**：把第二个 `查看说明: 区间坐标` 滚入视口后 ≤1 s，DOM 出现 `role="dialog"`，`aria-expanded` 从 `false` 变 `true`。文本：
   > 区间坐标
   > 从 0 开始，左闭右开。100–250 表示 [100,250)；多个区间用分号分隔。
   > 旧格式说明
3. **内容真实性**：trigger 旁边同一行显示 `0-based · [start, end)`；popover 明确说“从 0 开始 / 左闭右开 / [100,250) / 多个区间用分号分隔”，与源码 `help.coordinateShort` 和 Primer3 区间约定一致；`旧格式说明` 展开后是 `design.coordinateHint`（`start,length` 旧写法）。未发现表述与实现矛盾。
4. **Escape 关闭**：`[role=dialog]` 数量 0，两个 trigger `aria-expanded` 均 `false`，焦点回到 `查看说明: 区间坐标`；`localStorage["primer3-help-v1:design-coordinates"]="dismissed"`。
5. **reload 后不自动出现**：重新加载 `#/primer-design`，再把 trigger 滚入视口，1.2 s 后 `[role=dialog]` 仍为 0，两个 `aria-expanded` 均 `false`。
6. **"?" 重新打开**：点击该 trigger，dialog 再次出现，文本与第 2 步一致。
7. **outside click 关闭**：点击 `h1`（在 panel/anchor 之外）后 `[role=dialog]` 为 0。

未清空 localStorage：测试开始时本来就没有 `primer3-help-v1:*`；测试过程中通过正常关闭动作写入了 `design-coordinates`（以及 outward/cloning 的 key），记录见 §7。

证据：`03-context-help-first-run-autoshow.png`、`12-context-help-after-reload-no-autoshow.png`、`13-context-help-reopened-by-question-mark.png`。

### 3.3 P4 环状扩增 `#/outward` — **PASS**（UI 与 API 双向相关；含 minor D2）

| 检查点 | 实测 |
| --- | --- |
| 导航位置 | 侧栏文本顺序：`引物设计（单）` → `引物设计（多）` → `环状扩增`；即紧接 batch 条目之下。 |
| 1280×577 双栏 | expanded sidebar 下 `main` 1056px；左卡片 480px @x248，右卡片 504px @x744（均在 main 内）。1280×800 + collapsed sidebar 复核：main 1224px，左 480 @x80，右 672 @x576。 |
| 圆形模板选择 | `#outward-source` options：`输入序列` / `模板库`；另有必填确认复选框 `我确认输入为环状 DNA`。隔离库为空（`GET /api/v1/genomes` → `200 {"genomes":[]}`），因此实际用粘贴序列执行。 |
| delete vs linearize | `#outward-operation` options：`删除片段` / `单点线性化`。切到 `单点线性化` 后 `#outward-end` 从 DOM 移除（`end:false`），起点标签保持 `起点 / 断点`；切回 `删除片段` 后 `#outward-end` 恢复。 |
| 四个位置值 | `#outward-start` = 0、`#outward-end` = 100、`#outward-forward_window` = 60、`#outward-reverse_window` = 60；均为 `type=number`、`required`，并显示 `0-based · [start, end)`。 |
| 可选 tail | 展开 `更多选项`（`<details>`）后出现 `#outward-forward_tail`（label `正向 5′ 尾序列`）与 `#outward-reverse_tail`（label `反向 5′ 尾序列`），placeholder `ACGT…`，非必填；同一区域还有 `产物范围（可选）` 与 `返回对数`。 |
| header ↔ edit area 同步 | 通过 header 的 `input[type=file]` 上传 `template-720bp.fasta` 后：header badge 显示 `template-720bp.fasta`，按钮从 `载入序列` 变为 `更换序列`；outward `#outward-sequence` 值长度 775（原始 FASTA 文本，含 `>outward-test-720bp…` 头与换行）。聚焦末尾输入 `A` 后长度 776、尾部 `"GCA\nA"`。切到 `#/primer-design`：`#design-sequence` 长度同为 776、尾部同为 `"GCA\nA"`，表单状态显示 `序列有效 · 721 bp`（720 个碱基 + 新增 A）。内容方向双向一致。 |

**真实设计（UI 观察）**：粘贴 720 bp 测试模板，`delete`、`start=0,end=100`、前后窗口 60、`num_return=3`、空 tail。点击 `设计引物` 后：

- 浏览器 network：`POST /api/v1/cloning/outward-design/jobs` → **202**；随后 `GET /api/v1/jobs/9b2c13c2-0cc9-46ec-ac2e-798803bb5c65` → **200**。
- UI 结果显示：`保留骨架: 620 bp · 0-based-half-open`；3 对引物：
  - `#1 · 586 bp · 未覆盖完整骨架`，正向 `ACATGTCCTAGGTTTGTTTCGT` Tm 57.9 °C GC 40.9%，骨架结合区 `[22, 44)`；反向 `CGACCCTCTTCTCCACCCTA` Tm 60.0 °C GC 60.0%，`[588, 608)`。
  - `#2 · 569 bp`，正向同上，反向 `CTAACCTCCGCCCACTTCAG` Tm 60.1 °C，`[571, 591)`。
  - `#3 · 572 bp`，正向 `TGTTTCGTATGAATGGGTTTGACC` Tm 59.8 °C，`[36, 60)`；反向同 `#1`。
- 提示文案：`此结果未做全基因组特异性检查；5′ 尾序列不参与结合区 Tm 计算。`（与本轮未配置 BLAST/全基因组索引一致，未把它当成“已做特异性检查”）。

**API 相关性（补充证据）**：用同一 720 bp 序列、同样参数调用同步接口 `POST /api/v1/cloning/outward-design` → **200**，保存为 `outward-api-response.json`；字段与 UI 完全对应：

| 字段 | API 值 | UI 观察 |
| --- | --- | --- |
| `status` | `completed` | 结果卡出现 |
| `coordinate_system` | `0-based-half-open` | 原样显示 |
| `topology` | `circular` | 页面语境（环状扩增） |
| `transformation.retained_length` | `620` | `保留骨架: 620 bp` |
| `pairs.length` | `3` | 3 对 |
| pair 0 forward / reverse | `ACATGTCC…` [22,44) Tm 57.918… / `CGACCC…` [588,608) Tm 60.033… | UI 四舍五入为 57.9 / 60.0 |
| `position_constraint_enforced` | `true`，note=`SEQUENCE_PRIMER_PAIR_OK_REGION_LIST (four-value windows); coordinates independently verified.` | UI 未直接显示该字段（仅展示结果） |
| `product_size_range` | `500-620` | 表单留空，由服务默认推导 |

另外用浏览器自身的 capability（owner-scoped）执行 `fetch('/api/v1/jobs/9b2c…')` → **200**，完整结果保存为 `outward-job-owner-fetch.json`（`metadata.owner_id` 存在）。注意：不携带浏览器 capability 的 curl 请求同 id 返回 `404 not_found`，这是 owner 隔离的预期行为，不是缺陷。

证据：`04-outward-1280x577-form.png`、`05-outward-result-1280x577.png`、`07-outward-1280x577-dark.png`、`15-outward-1280x800-collapsed-light.png`、`outward-api-request.json`、`outward-api-response.json`、`outward-job-owner-fetch.json`、`template-720bp.fasta`。

### 3.4 深色模式 + 375×812 窄屏 — **PASS**

**深色模式说明**：`set media dark` 后 `matchMedia("(prefers-color-scheme: dark)").matches === true`，但页面仍为 light —— 因为共享会话里 `localStorage["primer3-theme"]="light"`，`useTheme` 的 `readStoredTheme()` 明确优先已存偏好（源码注释也说明 system preference 只在没有 explicit value 时生效）。因此 dark 截图是通过 UI 的 `切换主题` 得到的：`<html class="dark" data-theme="dark">`，`localStorage["primer3-theme"]="dark"`，body 背景 `rgb(16, 24, 39)`。这不是缺陷，而是“显式偏好优先”的预期行为；系统深色且无显式偏好的路径未验证（§6）。

| 页面 | innerWidth | `document.documentElement.scrollWidth` | `main.clientWidth / scrollWidth` | 超出 `window.innerWidth+1` 或 `left<-1` 的可见元素 |
| --- | --- | --- | --- | --- |
| `#/primer-design` | 375 | **375** | 367 / 367 | **0** |
| `#/outward` | 375 | **375** | 367 / 367 | **0** |
| `#/genome` | 375 | **375** | 367 / 367 | **0** |

- 窄屏时侧栏默认隐藏（`aside` rect 0×0），header 出现汉堡按钮（accessible name `切换导航栏`）。
- 点击汉堡后 drawer 以 overlay 形式打开：`aside` 224×810 @x0，遮罩按钮 `关闭导航` 存在；`docSW` 仍为 375。点击遮罩后 drawer 关闭（`aside` 宽度回到 0，遮罩消失）。
- 未发现任何元素越出 `main` 右边界，也没有页面级横向滚动。

证据：`06-root-1280x577-dark.png`、`07-outward-1280x577-dark.png`、`08-primer-design-375x812-dark.png`、`09-outward-375x812-dark.png`、`10-genome-375x812-dark.png`、`11-genome-375x812-drawer-dark.png`。

结束恢复：`set viewport 1280 800`、`set media light`、点击主题切回 light、语言切回 `zh`、侧栏恢复 collapsed；最终观测 `iw=1280, ih=800, data-theme=light, localStorage.primer3-theme=light, prefersDark=false, asideW=56, docSW=1280`（`14-final-restored-1280x800-light.png`）。

### 3.5 横切检查 — **PASS（未观察到问题）**

- **未翻译 key**：在 1280×800 下逐一导航 12 个侧栏/文档路由（`primer-design, batch, outward, genome, presets, specificity, quality-review, thermo, cloning, synthesis, jobs, usage`），对 `document.body.innerText` 用正则匹配 `\b[a-z][a-zA-Z0-9]*\.[a-zA-Z][a-zA-Z0-9]*\b`（排除 `*.fasta/*.gz/*.js` 等文件名）→ 每页 `raw: []`；已知前缀（`header.`、`genome.`、`outward.` 等）单独扫描也全部为空。切到 English 后再扫 `primer-design, outward, genome, batch, cloning, thermo` → `keys: []`。
- **图片**：每个路由 `[...document.images].filter(i => i.complete && i.naturalWidth === 0)` 均为 `[]`；全页唯一的 `<img>` 是 `/static/brand-icon.svg`（桌面 collapsed 下渲染 32×32；375 窄屏 drawer 关闭时渲染宽 0），`naturalWidth=150`、`complete=true`。
- **console / page errors**：重载后 `console` 0 条、`errors` 0 条；探针验证见 §1。
- 没有可截图的“未翻译 key / 破图 / console error”实例，因此本节没有对应缺陷截图。

---

## 4. 实际发现的问题

### D1（minor，cosmetic）展开侧栏时版本号丢失 `V` 前缀

- **症状**：collapsed 侧栏底部显示 `V3.9.0`；展开后显示 `D509引物设计平台 · 3.9.0`，没有 `V`。
- **复现**：根页面 → 点击 `展开导航栏` → 看侧栏底部；再 `收起导航栏`，变回 `V3.9.0`。
- **疑似文件**：`frontend/src/shared/components/layout/Sidebar.jsx:160`
  ```jsx
  {collapsed ? `V${__APP_VERSION__}` : `D509引物设计平台 · ${__APP_VERSION__}`}
  ```
  两个分支对版本号的写法不一致。
- **证据**：`01-root-1280x577-light.png` / `14-final-restored-1280x800-light.png`（collapsed，`V3.9.0`）vs `02-root-1280x577-light-sidebar-expanded.png` / `05-outward-result-1280x577.png`（expanded，`3.9.0`）。
- **影响**：仅一致性/文案，不影响功能；清单 1 的“V3.9.0 可见”在默认 collapsed 状态下成立。

### D2（minor，provenance）header 的序列文件名 badge 不会随编辑失效

- **症状**：通过 header 上传 `template-720bp.fasta` 后 badge 显示该文件名；随后在页面编辑区手动修改序列（本次在 `#outward-sequence` 末尾追加 `A`，长度 775 → 776），badge 仍显示 `template-720bp.fasta`，没有提示“已被修改”。设计页同步到 776 字符后，状态显示 `序列有效 · 721 bp`，但 header 仍宣称是原文件的序列。
- **复现**：header `载入序列` 上传 FASTA → 观察 badge；在 `#/outward` 或 `#/primer-design` 编辑序列 → badge 不变。
- **疑似文件**：`frontend/src/shared/components/layout/Header.jsx`（badge 直接来自 `sequenceName`）与 `frontend/src/app/App.jsx`（`onSequenceChange={setSequence}` 只更新内容，不清空/不改名）。
- **证据**：`04-outward-1280x577-form.png`（badge=filename、textarea 775 chars）→ 编辑后 DOM `len=776, tail="GCA\nA"`、`badge` 仍为 `template-720bp.fasta`；`08-primer-design-375x812-dark.png` 显示 `序列有效 · 721 bp`。
- **影响**：内容同步本身是通过的（header→edit area、edit area→design page 均一致）；这里只是来源标签在编辑后变得不准确。是否视为“缺陷”取决于产品是否把文件名定义为“来源”而非“内容标识”。

> 未发现功能级 FAIL、页面破图、未翻译 key 或 console error。`set media dark` 不覆盖显式 light 偏好属于设计行为，不计为缺陷。

---

## 5. 截图索引

| 文件 | 内容 |
| --- | --- |
| `01-root-1280x577-light.png` | 根页面，1280×577，light，默认 collapsed 侧栏 |
| `02-root-1280x577-light-sidebar-expanded.png` | 同上，展开侧栏（D1 对照） |
| `03-context-help-first-run-autoshow.png` | 首次运行坐标提示自动出现 |
| `04-outward-1280x577-form.png` | `#/outward` 1280×577，双栏、表单顶部、`0-based · [start, end)` |
| `05-outward-result-1280x577.png` | 同一页面，设计成功后的结果（620 bp，3 对） |
| `06-root-1280x577-dark.png` | 根页面 dark（通过 UI toggle） |
| `07-outward-1280x577-dark.png` | `#/outward` dark |
| `08-primer-design-375x812-dark.png` | `#/primer-design` 375×812 dark，单栏 |
| `09-outward-375x812-dark.png` | `#/outward` 375×812 dark，单栏 |
| `10-genome-375x812-dark.png` | `#/genome` 375×812 dark |
| `11-genome-375x812-drawer-dark.png` | 375 窄屏 drawer 打开 + 遮罩 |
| `12-context-help-after-reload-no-autoshow.png` | reload 后 trigger 可见但不自动弹（closed） |
| `13-context-help-reopened-by-question-mark.png` | 点击 `?` 后重新打开 |
| `14-final-restored-1280x800-light.png` | 结束恢复态（1280×800，light，collapsed） |
| `15-outward-1280x800-collapsed-light.png` | 1280×800 + collapsed 侧栏下的双栏复核 |

数据文件：
- `template-720bp.fasta` — 720 bp、GC 47.4% 的确定性测试模板。
- `outward-api-request.json` — 同步 API 请求体。
- `outward-api-response.json` — 同步 API 200 响应（与 UI 相关）。
- `outward-job-owner-fetch.json` — 浏览器 owner capability 下 `GET /api/v1/jobs/9b2c…` 的完整 job（202 + 200 链路）。

---

## 6. 未能验证 / 限制

1. **模板库来源的环状设计**：隔离后端 `GET /api/v1/genomes` 返回 `{"genomes":[]}`，因此只验证了“粘贴序列”路径；`模板库` 下拉可展开但无可选模板。
2. **5′ tail 参与设计**：只确认了 tail 输入框存在且非必填；真实运行使用空 tail，未验证带 tail 的 oligo 拼接。
3. **product_size_range 的实际解析**：表单留空；API 返回默认 `500-620`，未专门测试非法/边界区间。
4. **窄屏仅 375×812**：未测试 414、768 等中间宽度，也未测试横屏。
5. **系统深色且无显式主题偏好**：共享会话已有 `primer3-theme=light`，`set media dark` 被显式偏好覆盖；未删除该 key 去验证“纯系统偏好”路径（为不破坏共享会话，未做）。
6. **console 历史**：只验证了“清空 → reload → 0 条”；测试开始前的浏览器 console 缓冲不可追溯。
7. **任务取消 / SSE / 队列**：未覆盖；本轮 job 完成得很快（`completed_at - started_at ≈ 11 ms`），无需取消。
8. **引擎科学正确性**：只核对 UI/API 的一致性与坐标格式，没有独立复算 Tm/GC 或 primer3 打分。

---

## 7. 对共享会话所做的状态变更（均已记录）

| Key / 状态 | 开始 | 测试中 | 结束 |
| --- | --- | --- | --- |
| `primer3-sidebar-collapsed-v2` | `"true"` | 展开以检查导航/版本 | 恢复 `"true"` |
| `primer3-theme` | `"light"` | 切 dark 截图 | 恢复 `"light"` |
| `primer3-language` | `"zh"` | 切 `en` 扫未翻译 key | 恢复 `"zh"` |
| `primer3-help-v1:design-coordinates` | 不存在 | 关闭时写入 `"dismissed"` | 保留（未清空） |
| `primer3-help-v1:outward-input` | 不存在 | 关闭时写入 `"dismissed"` | 保留（未清空） |
| `primer3-help-v1:cloning-coordinates` | 不存在 | 关闭时写入 `"dismissed"` | 保留（未清空） |
| 共享序列 | 空 | 上传 `template-720bp.fasta` 并追加 `A`（776 chars / 721 bp） | 保留为测试模板；header badge 仍为该文件名 |
| 视口 / 媒体 | 1280×577 / light | 375×812 / dark | 1280×800 / light |

- **没有清空任何 localStorage**；上表三个 help key 是通过正常 UI 关闭动作产生的。
- 未修改任何产品代码、测试或 `docs/` 下本目录之外的文件；`git status --porcelain -- docs/optimization/evidence/2026-10-17-browser` 仅显示 `?? docs/optimization/evidence/2026-10-17-browser/`。
