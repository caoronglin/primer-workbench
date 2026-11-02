# 基因组浏览器：真实浏览器验收（目标轮次 7）

> 日期：2026-10-03 21:30 CST；目标轮次 7
> 状态：**已完成一轮真实浏览器验收**，20 项全部通过、0 项失败、控制台 0 错误；受本机资源上限所限，属于“受限浏览器”运行，边界见下
> 基线提交：`4d18630`；本轮与 [P2-f 修正](genome-repeat-pagination-verification.md) 同批
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

前三轮（P2-a…P2-e）都把这条验收挂着“真实浏览器仍开放”。本轮把它跑掉了：真实 Chromium、真实后端、真实上传的注释数据，只有浏览器启动方式受本机资源限制。

## 环境与做法

- **浏览器**：Playwright 1.62.1 的 `chrome-headless-shell-1234`，单进程启动参数 `--single-process --no-zygote --disable-gpu --in-process-gpu --renderer-process-limit=1 --disable-dev-shm-usage --disable-features=NetworkService,NetworkServiceInProcess`。不是默认启动方式，原因见“边界”。
- **后端**：仓库内 `.venv/bin/python -m primer3.web`，`PRIMER_DATA_DIR=/tmp/p2-browser/data`，监听 `127.0.0.1:8231`，前端取仓库内已同步的 `web_assets`（与生产静态资源同一份）。
- **数据**：脚本生成后经**真实 API** 上传——`POST /api/v1/genomes`（FASTA 81,374 B：chr1 60 kb / 10 个基因模型，chrDENSE 20 kb / 130 个模型）与 `POST /api/v1/genomes/{id}/supporting-files`（`genes.gff3` 1,400 条参考记录、`repeats.gff3` 39 条 TE 记录）。页面上可见 `已建立索引 / GFF/CDS: genes.gff3 / TE / 重复序列: repeats.gff3 / FAI: 已附加`，即上传—索引—注释发布整条链路都在真实 UI 里生效。
- **操作路径**：设计页 → 选参考模板 `ref.fa` → 打开“按染色体坐标设计” → 填坐标 → 提取区域 → 设计引物 → 操作基因组上下文图谱。

## 20 项结果

| # | 项目 | 结果 | 实测证据 |
|---|---|---|---|
| 1 | 提取区域 | PASS | 编辑器得到 1,001 字符的基因组片段 |
| 2 | 设计引物 | PASS | 图谱上出现 3 行引物候选 |
| 3 | 主图渲染 | PASS | 3 个基因结构行、6 个 exon、6 个 CDS 段、7 条 TE；Stat 显示 `目标注释 A5 · 4,981 bp` |
| 4 | 375 px | PASS | 文档横向溢出 0 px，图谱容器内滚动，卡片宽 285 px |
| 5 | 768 px | PASS | 溢出 0 px，卡片 622 px |
| 6 | 1440 px | PASS | 溢出 0 px，卡片 798 px |
| 7 | 1920 px | PASS | 溢出 0 px，卡片 1,278 px |
| 8 | 浅色主题 | PASS | 页面底色 `rgb(246,248,250)`，TE 色块填充解析为实色 |
| 9 | 深色主题 | PASS | 底色 `rgb(16,24,39)`，同一色块换成浅色系取值 |
| 10 | 键盘聚焦 | PASS | 聚焦模型 A4 即显示详情：`基因A4 窗口相对坐标：[0, 3,781) 基因组区间：chr1:17,001–21,981 长度：4,981 bp` |
| 11 | Enter 固定 / Esc 关闭 | PASS | Enter 后出现 dialog，Esc 后消失 |
| 12 | 键盘选中模型 | PASS | Enter 同时完成选中：锚点 `aria-current="true"`，结构行 `data-annotation-selected="true"` |
| 13 | 模型选择切换 | PASS | 再点一次取消（0），再点一次恢复（1） |
| 14 | 缩放 100 %→200 % | PASS | SVG 宽度逐级 1200/1500/1800/2400/3000（100/125/150/200/250 %），重置回 1200 |
| 15 | 导出 SVG 并打开 | PASS | `chr1-10kb-amplicon-map.svg` 163,773 B，单一 `xmlns`；用第二个页面 `file://` 打开后根节点是 `svg`、无 parsererror、44 个 rect、17 个 text、6 个 exon-box |
| 16 | 英文界面 | PASS | Stat 变为 `Target annotation A4 · 4,981 bp · clipped` |
| 17 | TE 轨道分页（单页） | PASS | `TE / 重复序列：第 1 / 1 页 · 本页 7 条 · 窗口共 7 条`，7 条绘制，无翻页按钮 |
| 18 | 密集窗口分页 | PASS | chrDENSE：`第 1 / 2 页 · 本页 500 条注释（另含 0 条祖先记录）· 窗口共 670 条`，本页绘制 51 个结构行 |
| 19 | 跨页模型身份 | PASS | 翻到第 2 页（`第 2 / 2 页 · 本页 170 条注释（另含 2 条祖先记录）· 窗口共 670 条`）：提示 `所选注释不在当前页（第 2 / 2 页）：D27`，无任何模型被高亮，Stat 不再显示别的模型顶替 |
| 20 | 切回原页恢复 | PASS | 翻回第 1 页：选中恢复、提示消失 |

补充观测：无 TE 覆盖的 chrDENSE 上，页面给出的是“未加载重复注释”这类诚实空态，而不是“没有重复风险”；注释分页提示在页面上同时在场。整轮浏览器控制台错误 **0** 条。

原始运行日志（本轮粘贴，未改写）：`docs/optimization/browser-acceptance-2026-10-03.log`。截图在 `/tmp/p2-browser/shots/`（11 张，含 375/768/1440/1920、深浅主题、200 % 缩放、英文页、密集页），属临时产物，未入库。

## 边界（必须一起读）

1. **受限浏览器。** 本机 `user-1001.slice` 的 `pids.max=1024` 常被其它服务占满（实测 clickhouse 211 线程、uvicorn 133、tailscaled 106、xray 80、primer 75、cloudflared 75）。Chromium 启动需要约 40 个线程的瞬时余量：余量 ≈35–45 时以 `pthread_create ... Resource temporarily unavailable` 失败，余量降到 149–155（负载回落）时以上单进程参数才能稳定启动，并且必须**先起浏览器、再起后端**，否则后端的 12 个线程会把启动余量吃掉。因此本轮是软件渲染、单进程、无 GPU 的运行，不是桌面 Chrome 的等价物；布局、CSS 变量、SVG 与真实点击/键盘事件都在真实引擎里执行，但没有覆盖 GPU 合成路径。
2. **模型选择的一次点击是派发 DOM 事件。** Playwright 的可操作性等待（“等待元素可见/可用/稳定”）在这个 SVG 分组上超时——它每帧都在被重新测量。键盘 Enter 选中是原生路径（第 12 项），点击切换用 `dispatchEvent(new MouseEvent("click"))` 在真实元素上触发（第 13 项）。**没有**用真实指针按下验证过这一项。
3. **缩放级别是产品定义的五档**（100/125/150/200/250 %），本轮只走到 250 %，未验证 300 % 档与极端缩放下的密集模型性能。
4. **未覆盖**：浏览器里的重复轨道跨页翻页（夹具的 TE 只有 39 条，只有一页）、密集模型冷热性能、375 px 下的横向滚动是否易用（只测了不溢出且可滚动）、Firefox / WebKit、真实大基因组（8 GiB 级）、上传取消与断点续传的浏览器路径。
5. 本轮没有修改产品代码来“配合”验收；发现的问题都落在 [P2-f 复核](genome-repeat-pagination-verification.md) 里并单独修复。

## 回滚单元

无（验收轮次，不改产品）。若需重跑，脚本与夹具在 `/tmp/p2-browser/`（`acceptance.mjs`、`ref.fa`、`genes.gff3`、`repeats.gff3`），均为临时目录，重启机器后需重新生成。

## 置信度

B。20 项都有真实引擎里的实测值、0 控制台错误、证据日志入库；扣分项是第 1、2 条边界（受限浏览器、点击为派发事件）与未覆盖清单。**§B 的浏览器验收项按本轮结果可以视为已完成，但页面尺寸只测到“不溢出且可滚动”，未做人工可用性判断。**
