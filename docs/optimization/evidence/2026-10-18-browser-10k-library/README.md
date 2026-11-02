# 2026-10-18 真实浏览器 10,000 行模板库首屏验证

> 环境：agent-browser 0.27.0 / HeadlessChrome 154；隔离后端 `http://127.0.0.1:8793`（`PRIMER_DATA_DIR` 指向 10,000 个合成 genome 的隔离数据目录），
> 服务的是本轮从 `frontend/dist` 同步后的 `primer3/web_assets`。宿主机/浏览器均为 warm cache，非冷盘。
> 目的：在真实 Chromium 中验证第 8–10 轮的「服务端分页 + 懒加载索引 + TTL 版本复用」在 10,000 行库上确实生效，并记录首屏体验数字。

## 结果（冷导航，单次；浏览器缓存可能命中静态资源）

| 指标 | 观察 |
|---|---|
| 首屏行可见（rows visible，相对 navigationStart） | **403 ms** |
| First Contentful Paint | **156 ms** |
| `GET /api/v1/genomes?limit=50` 资源计时 | start 164 ms、duration **222 ms**、transfer **28,252 B** |
| 渲染行数 / 总行数 / 页码 | **50 / 10,000 / 第 1 / 200 页** |
| 计数文案 | `本页 50 条 · 匹配 10000 条 · 库内共 10000 条` |
| 独立 cold server `curl` 首页（另一实例） | 683 ms（宿主负载波动；浏览器内 222 ms 为同一时刻实测） |

截图：[library-10k-first-page.png](library-10k-first-page.png)（50 行、第 1/200 页、计数 10,000）。

## 设计页（`#/primer-design`）在 10,000 行库上的实测（同日第 12 轮，补第 11 轮未验证项）

同一隔离后端/浏览器，10,000 个合成 genome，冷导航到 `#/primer-design`：

| 指标 | 观察 |
|---|---|
| First Contentful Paint | 196 ms |
| `GET /api/v1/genomes`（全量兼容路径，模板选择器用） | start 240 ms、duration **4,172 ms**、transfer **5,575,519 B** |
| 模板选择器 | 存在（`参考模板` combobox），页面文本包含「参考模板」 |
| 截图 | [design-page-10k.png](design-page-10k.png) |

解读：库页走分页接口（28 KB / 222 ms），但**设计页仍走全量列表兼容路径**，在 10,000 行库上冷加载 5.58 MB / 4.17 s。
这是当前最大的剩余前端冷加载热点；优化方向是给选择器提供轻量投影（id/name/indexed/seqids/注释标记）或改用
`useGenome(id)` 详情按需加载，属于跨页面改造，本轮未做（未验证项，不声称已优化）。

### 设计页切换到 summary 视图后的实测（同日第 13 轮）

`useGenomes()`（模板选择器）改为请求 `?view=summary` 后，同一隔离后端/10,000 行合成库、冷导航 `#/primer-design`：

| 指标 | 第 12 轮（全量） | 第 13 轮（summary） |
|---|---:|---:|
| `GET /api/v1/genomes` 资源计时 | 4,172 ms | **764 ms**（`?view=summary`） |
| transfer | 5,575,519 B | **2,481,263 B** |
| FCP | 196 ms | 200 ms |
| 模板选择器 | 存在 | 存在 |
| 截图 | [design-page-10k.png](design-page-10k.png) | [design-page-10k-summary.png](design-page-10k-summary.png) |

约 **5.5× 更快的列表请求、55% 更小 payload**。真实库三行 summary 的 `seqids` 长度 20/4,748/685 已用 curl 验证；
「选中模板→染色体下拉」的真实浏览器功能复核因 CDP 超时未完成（下轮重试）。

## 真实模板选择与移动端复核（同日第 16 轮，补此前未验证项）

同一隔离后端（真实 `primer-data` 三个参考库，只读 symlink；`GET /api/v1/genomes?view=summary` 为 3 行）：

| 项 | 观察 | 判定 |
|---|---|---|
| 设计页选择真实 B73 模板 | 从 summary 列表选中 `mazie_b73_v5_gnome` 后，坐标「染色体 / 序列 ID」下拉出现 **685 个**选项，前三个 `chr1, chr2, chr3`（与 B73 的 `seqids=685` 一致） | PASS |
| summary 请求（loopback） | `?view=summary` 12 ms / 78,729 B（loopback 不 gzip，符合远程压缩策略） | PASS |
| 模板详情请求 | `/api/v1/genomes/52f066…` 14 ms / 8,698 B | PASS |
| 移动端 375×812 库页 | 3 行渲染、页码存在、`scrollWidth <= innerWidth`（无横向溢出） | PASS |
| 截图 | [design-page-real-b73-chromosomes.png](design-page-real-b73-chromosomes.png)、[library-mobile-375.png](library-mobile-375.png) | — |

**说明**：本轮之前「选中模板→染色体下拉」在真实浏览器中连续两轮失败（宿主线程耗尽/浏览器会话变空白）；
第 16 轮在清理残留后台 job 后、用「open 后单次长 eval」的方式复验成功。INP/交互延迟仍未测量。

## 解读

- 首屏只拉 28 KB 的一页，而不是 5.48 MB 全量；403 ms 内 50 行可见，FCP 156 ms。
- 服务端冷首页 222–683 ms（同机不同实例/时刻波动），与 `2026-10-18-library-cold-page` 的 600–681 ms 口径一致量级。
- 本轮未在浏览器中测设计页（`#/primer-design`）的全量列表加载：一次导航后浏览器会话变成 `about:blank`，
  未取得该页的 `/api/v1/genomes` 资源计时；**不声称该页数据**，留待下轮用更稳的会话重测。
- 未测 INP/交互延迟、未测移动端、未测并发多标签。

## 复现

```bash
# 1) 造 10,000 个合成 genome（复用基准生成器）
.venv/bin/python - <<'PY'
import sys; from pathlib import Path
sys.path.insert(0, 'tests')
from benchmark.test_p1_library_scale import _build_library
root = Path('.tool-tmp/browser-10k/data/uploads').resolve(); root.mkdir(parents=True, exist_ok=True)
if len(list(root.glob('*/*'))) < 10000: _build_library(root, 10000)
PY
# 2) 启动隔离服务
PRIMER_DATA_DIR=$PWD/.tool-tmp/browser-10k/data .venv/bin/python -m primer3.web --no-browser --host 127.0.0.1 --port 8793
# 3) agent-browser（自行安装/启动）打开页面，读 performance entries 并截图
```
