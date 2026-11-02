# 设计页布局与 CDS 提取解析优化

> 日期：2026-10-20
> 状态：本轮范围实施与验证完成；性能、前后端门禁和浏览器几何验收通过
> 基线提交：`f0f89a0`

## 范围与决策

用户要求把克隆检查、合成优化移入常规导航，优化截图中的界面布局，并加速 CDS 提取。保留路由、已归档甲基化入口、转录本选择、正负链、phase、坐标、科学判据和内存预算；不改变宿主环境或真实注释文件。

TaskStartSnapshot：开始本轮时工作树已包含前序侧栏改动及对应资源，后端未改；应用监听 `0.0.0.0:8000`。本轮布局与紧凑 JSON 解码是 owner-local 变更，无新增存储/缓存/依赖，ArchitectureReviewRequired=false。保留现有单遍/两遍算法，避免为局部加速引入持久关系索引。

## 已实施

- `navigation.js`：克隆检查、合成优化从 `group: other` 移到主列表，原有位置顺序/路由保持；归档甲基化仍折叠。
- `Select` / `SearchableSelect`：新增显式 `triggerClassName`，区分布局容器尺寸与实际按钮尺寸。上下文面板三个下拉统一 32px，去除图谱窗口的重复外框。
- `GenomeContextPanel`：统计卡片按面板可用宽度自动排布，数值可换行，不再强制三列或截断坐标/GC；分页摘要与筛选控件分行，避免挤压。
- `feature_store._iter_compact_feature_lines`：输入已 strip，局部复用 `JSONDecoder.raw_decode`，省略逐行 loads 调度和重复空白扫描；**检查 consumed == len(stripped)**，保留单行额外内容的快路径拒绝、原错误边界与通用 JSON 回退；不声称修复历史解析器对缺失逗号/闭合符或数组尾部内容的宽容行为。每个迭代器独立 decoder，不新增共享状态。

## 浏览器布局证据

真实 B73 模板、chr4:55，Chrome，1742/1280/768/390 CSS px；自动化为 CDP 合成输入，不是 trusted INP 或辅助技术验收。

- 修前每页条数、注释类型：按钮 40px / 外层 28px，向下溢出 **12px**；修后按钮与外层均 **32px，溢出 0px**。
- 修前 1280px 坐标/GC 横向裁切 69/48px，768px 74/53px；修后四档均 **0px**，页面横向溢出均 0px。
- [原始测量](evidence/2026-10-20-layout-cds/layout-before.json) / [修后测量](evidence/2026-10-20-layout-cds/layout-after.json)；[修前](evidence/2026-10-20-layout-cds/layout-before-1280.png) / [修后](evidence/2026-10-20-layout-cds/layout-after-1280.png)。图谱自身的水平滚动保持，不把它误计为页面溢出。

## 性能与门禁

### 真实数据性能

AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；B73 v5，1,143,803 特性、403,367 CDS、190 分区；manifest SHA-256 `6319a2e56ef5b49fba15ab82ff3444310f8d2b65848ad6446e4d67a2133ea4fd`。本机热 OS 缓存、同解释器、交替顺序、每臂 n=5，计时未与全量回归并跑。

| 实际代码 | P50 | P95（nearest rank） |
|---|---:|---:|
| `f0f89a0` 解码器 | 5.014864 s | 5.062178 s |
| 本轮解码器 | 4.240148 s | 4.385514 s |

P50 **−15.45%，1.183×**，节省约 0.775 s。P95 在 n=5 时等于最大样本，不是稳定尾延迟估计。三项成功基因、两项无 CDS 错误与强制 two-pass 的完整载荷哈希/错误信息均一致；主结果为 `Zm00001eb000010_T001`、1842 bp、7 片段，payload SHA-256 `3d2c91bf2894f2e08f66246bdbabc864a80c94c2b8434d7f1524c1d1a755c230`。原始数据见 [cds-benchmark.json](evidence/2026-10-20-layout-cds/cds-benchmark.json)。

`benchmark_cds.py` 从基线提交读取原函数，在同一解释器内交替对比当前真实函数；只读数据，不实例化服务或重建注释边车。原型 13.8% 仅用来选方案，不用作交付成绩。首次运行基准因与回归争 CPU 主动取消；另一次发现旧 manifest 不含 type_counts，修基准读取已发布 histogram 后重新完成上表样本，未修改产品或数据以迎合测试。

### 端到端 HTTP 复核

在重启后的真实服务（`0.0.0.0:8000`）上走真实任务链路：`POST /genomes/{B73}/cds/extract` → 轮询 `GET /jobs/{id}` → 终态 **completed**，提交到终态 **4.717 s**（含 0.2 s 轮询粒度，是上界），返回 `Zm00001eb000010_T001`、1842 bp、7 片段、`selection=longest_cds`、链 `+`、`chr1`，与进程内基准的参考载荷一致。

第 40 轮记录的同一基因 HTTP 链路为 5.52 s，但那属于另一次会话、未做同环境对照，只能作为粗略参照，不能当作本次受控对比。作业接口按浏览器归属 cookie 隔离，复核脚本必须全程使用同一个 cookie jar，否则轮询会得到 404（本次已按此修正）。

### 门禁与命令

以下从仓库根执行，脚本均使用 `set -e`，不以管道最后一个命令掩盖退出码。

```bash
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m ruff check primer3 tests
.venv/bin/python -m pytest tests/test_gene_cds.py tests/test_feature_store.py tests/test_feature_store_stream.py -q
. ./scripts/pnpm-env.sh && primer_pnpm_env "$PWD"
pnpm --dir frontend run lint
pnpm --dir frontend run test:run --pool=threads --maxWorkers=1
pnpm --dir frontend run build
node scripts/check-frontend-budget.mjs
node scripts/sync-web-assets.mjs
.venv/bin/python docs/optimization/evidence/2026-10-20-layout-cds/benchmark_cds.py \
  .tool-tmp/real-check/data/uploads/52/52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11 \
  docs/optimization/evidence/2026-10-20-layout-cds/cds-benchmark.json
```

- 后端全量 **1955 passed / 1 skipped / 34 deselected / exit 0，344.58s**；随后 ruff 首次发现新增测试两处 import 格式问题，修正后 ruff exit 0，最终定向回归 **69 passed / exit 0，1.32s**。
- 前端全量首跑 **638 tests / 87 files / exit 0**，随后补工具栏英文换行的单个 class 修复；最终全量复跑 **638 tests / 87 files / exit 0，103.30s**。lint/build/预算/sync exit 0，最终 gzip 合计 **312486 B，较既有预算基线 +117 B**（上限 +15360 B），未重设预算。
- 浏览器四档布局 + 图谱下拉 ArrowDown/Escape 焦点返回 + 英文深色几何检查 exit 0。英文长工具栏也已在卡片内换行。浏览器脚本曾因返回 DOM 节点导致 CDP 按值序列化失败，改为返回 true 后复跑通过；不是产品失败。
- 应用已重启加载后端改动，仍监听 **0.0.0.0:8000**；health=ok，served index 与嵌入 index SHA-256 均为 `0c691b220d1a6914410c36bd66098b6de6e9bafe840366b1a6047d26ddfdbdd7`。
- [独立只读审查](evidence/2026-10-20-layout-cds/review.md)未报本轮引入的缺陷；其临时 107 输入/1070 独立并发迭代器探针只是补充，不替代主门禁。

浏览器复现：先用 `.tool-tmp/ab.sh --session layout-cds open http://127.0.0.1:8000/#/primer-design` 打开，再把同一 shell 中 `get cdp-url` 的返回值传给 `verify_layout.py <CDP_URL> after`。必须在单次 Bash 内完成，CDP URL 不硬编码。脚本产物在 `.tool-tmp`，已归档的结果/截图见证据目录。

## 回滚与限制

回滚单元：前端导航/布局组件和测试连同重新构建的 web_assets；后端紧凑解析器及新增测试可独立回退。不改科学判据、不更改用户数据格式。未验证跨浏览器、屏幕阅读器、真实慢盘/冷缓存或并发吞吐；仍全量扫描注释，不能承诺毫秒级首次提取。英文深色检查只证明布局与控件几何，截图中既有部分按钮/输入文字对比度问题未在本轮修复，不声称深色主题完整通过可访问性验收。
