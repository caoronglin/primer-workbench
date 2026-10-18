# 2026-10-17 前端修复的真实浏览器复核

> 环境：真实 Chromium（agent-browser 0.27.0，HeadlessChrome 154），后端 `127.0.0.1:8789`（隔离数据目录，服务的是本轮重新构建并同步后的 `primer3/web_assets`）。
> 本目录只记录修复后的复核截图与观察；完整浏览器验收清单见 [../2026-10-17-browser/README.md](../2026-10-17-browser/README.md)。

## 缺陷与修复

| 缺陷 | 修复 | 复核证据 |
|---|---|---|
| D1 展开侧栏页脚显示 `D509引物设计平台 · 3.9.0`，折叠态却是 `V3.9.0` | `Sidebar.jsx` 展开态补 `V` 前缀 | `01-sidebar-footer-and-badge.png`：展开侧栏页脚为 `D509引物设计平台 · V3.9.0`（DOM 读取一致） |
| D2 手动编辑序列后，顶部仍显示上传文件名徽标（过期来源信息） | `usePersistentSequence.update()`：无显式 name 且值真的变化时清除文件名；显式 name 仍设置；同名同值保留 | `01`：上传 `reaccept.fa` 后徽标显示 `reaccept.fa`；`02`：在同一编辑器追加 1 个碱基后徽标消失、长度从 123→124 bp |
| F3 任务状态轮询失败时表单永久禁用、旧取消失败错误残留 | 两个异步页面把 `job.isError` 视为非运行态，显示「无法获取任务状态」+ 重试；提交/重置时 `cancel.reset()` | jsdom 回归（Lead 全量 82 files / 599 tests）；真实浏览器未人为制造持久 404，未声称已浏览器验收 |
| F4 环状删除区间可超出模板长度 | 前端按粘贴序列长度（或单 seqid 模板的 `total_length`）校验 `start/end`，越界提交被拦并给出中文提示；`end == length` 允许 | `03-outward-out-of-circle-blocked.png`：720 bp 粘贴序列 + `end=5000` 提交后显示「删除区间超出环状模板长度（模板 720 bp）。」，未发出请求 |

## 复核命令（实际执行）

```bash
cd /mnt/data02/T25ronglin/code/primer
# 浏览器会话：.tool-tmp/ab.sh（HOME/XDG 指向工作区可写目录，Chrome 需 --no-sandbox）
.tool-tmp/ab.sh open "http://127.0.0.1:8789/#/primer-design"
.tool-tmp/ab.sh click '[aria-label="展开导航栏"]'
.tool-tmp/ab.sh upload "input[type=file]" "$PWD/.tool-tmp/reaccept.fa"
# 用原生 setter + input 事件触发 React onChange 追加一个碱基
.tool-tmp/ab.sh screenshot --full docs/optimization/evidence/2026-10-17-frontend-fixes/01-sidebar-footer-and-badge.png
.tool-tmp/ab.sh screenshot --full docs/optimization/evidence/2026-10-17-frontend-fixes/02-badge-cleared-after-edit.png
.tool-tmp/ab.sh open "http://127.0.0.1:8789/#/outward"
# fill 720 bp 序列、start=10、end=5000、勾选环状确认、提交
.tool-tmp/ab.sh screenshot --full docs/optimization/evidence/2026-10-17-frontend-fixes/03-outward-out-of-circle-blocked.png
```

## DOM 观察（与截图同时记录）

- 展开侧栏宽度 224 px，页脚文本 `D509引物设计平台 · V3.9.0`。
- 上传后标题区徽标文本 `reaccept.fa`；编辑后同一查询返回空数组，页头按钮恢复为「载入序列」。
- 越界提交后错误文本 `删除区间超出环状模板长度（模板 720 bp）。`。
- 有效区间 `start=500,end=720` 提交后任务进入完成态，结果区显示 `保留骨架: 500 bp · 0-based-half-open` 与「未找到符合条件的引物对」告警（该 720 bp ACGT 重复模板的真实引擎结果，未做特异性筛查）。

## 未验证

- F3 的持久轮询失败只在 jsdom 中覆盖，未在真实浏览器人为制造持久 404。
- F4 模板库来源的多 seqid 场景：Genome API 只有全基因组 `total_length`，无每条序列长度，UI 保持宽松（不猜测）；粘贴序列路径已验。
- 暗色/375px 视觉回归未在本次修复后重拍（修复不涉及布局与配色，上一轮验收见 `../2026-10-17-browser/`）。
