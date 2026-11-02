# 基因组、载体与引物工作流扩展：设计及消融门禁

> 日期：2026-10-03
> 状态：**方案设计完成；实施未完成**。区间批次已验证；P1-a 常驻库选择/筛选/分页源码与前端门禁已完成，见 [P1-a 验证](genome-library-selection-verification.md)。基因组浏览器 P2-a…P2-f 已分批实施，且已做过一轮**真实浏览器验收**（20/20 通过，见 [浏览器验收记录](genome-browser-acceptance-verification.md)）。**P3 虚拟酶切已实施**（酶目录 + `POST /cloning/digest` + 克隆检查页 + `cloning` extra，见 [P3 验证](cloning-digest-p3-verification.md)）；§C 的克隆引物检查（annealing 与 5′ tail 分离）与 P4 环状向外扩增的**几何层已实施并通过消融验证**（`circular.py` 纯坐标变换 + 穷举 oracle + 端到端坐标回读），但 §D line 224 的生产准入停止条件被触发：实测 vendored binding 无法把 `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST` 送达引擎，无前缀写法则被静默忽略（三种约束返回同一对引物），故端点存在而 UI 未开提交入口，见 [P4 验证](outward-amplification-p4-verification.md)。**P5 合成优化已实施**（`POST /synthesis/optimize` 异步任务 + 独立复核 + `#/synthesis` 页面 + 验收测量 60 次蛋白恒等率 100%），见 [P5 验证](synthesis-optimization-p5-verification.md)；P5 的无解/阶段超时/取消状态及派生模板后端与前端入口已实施；2026-10-06 已补完整请求身份与运行中取消真实 TCP HTTP 验证，见 [身份与取消补验](synthesis-job-identity-cancellation-verification-2026-10-06.md)。2026-10-07 已用隔离真实后端验过保存待处理/成功/错误重试、首次进入模板库可见条目及三态呈现，并修正警报参数，见 [合成浏览器与警报修复](synthesis-browser-alert-verification-2026-10-07.md)；375 导航遮罩、预热库缓存与任务历史真实取消已收口，见 [窄屏遮罩与预热缓存](mobile-nav-and-library-cache-verification-2026-10-07.md)；派生模板索引语义与真正 200% 缩放仍开放。2026-10-07 已分开冻结酵母使用表与 NCBI 2 遗传表并完成离线检查，且默认表增加固定摘要漂移阻断，见 [表锁定与离线验收](synthesis-table-locks-verification-2026-10-07.md)；生产仍只支持 standard/e_coli，非默认准入链路尚未开放。Biopython / DnaChisel 已集成到克隆/合成路径；其余能力以本文门禁分批实施
> 设计版本：v2；设计阶段仅更改设计及隔离实验文件。后续目标轮次 2–7 已分批实施 P1-a、[P2-a 缺失结合区修复](genome-browser-binding-verification.md)、[P2-b 已加载模型完整性及有效 SVG](genome-model-completeness-verification.md)、[P2-c 窗口注释快照隔离](genome-annotation-snapshot-verification.md)、[P2-d 窗口注释分页](genome-feature-pagination-verification.md)、[P2-e 翻页保持所选基因模型](genome-annotation-selection-verification.md)、[P2-f 重复轨道分页复核](genome-repeat-pagination-verification.md)、[P2-g 每页条数](genome-page-size-verification.md)、[P2-h 注释类型目录](genome-feature-type-catalog-verification.md) 和 [P2-i 类型筛选](genome-feature-type-filter-verification.md)，以各批次验证记录为准
> 基线提交：`4d18630`；工作树非干净，保留全部已有改动

## 范围与准入规则

所有者要求：已上传模板库和参考资源库都完善；优化基因组浏览器、性能、布局；评估六个候选项目；支持向外扩增。后端上传/解压 IO 优化 A1/A2/A3 按所有者决定本轮全部延后，不借本任务重写解压或校验。

任何新增依赖先在隔离实验中对比当前实现。功能增量、正确性、耗时、峰值内存、构建体积、离线行为都要记录。技术调研不等于消融，安装成功不等于完成集成，许可类别也不是功能价值判据。没有实测增量就留在实验层；不预建空插件、通用适配器或闲置 fallback。

不改既有 Tm、3′ 规则、评分和默认科学判据。DnaChisel 的序列结构启发式也不替代 Primer3 热力学评估。预测结果、缺失模型、未表征酶和失败证据有独立状态，绝不借空结果表示通过。

## 已落地区间批次

- 两页共享 `frontend/src/shared/lib/regions.js`：`100-250` -> `[100,250)`，提交为 `[100,150]`；兼容 `100,150`，分号分隔多个区间。
- 批量页提交全部目标和排除区间，含错误输入时阻止提交。批量包含区域仍为单区间；多个包含区域需另定义多任务编排，不取首项、不扩为包围盒。
- 后端在行循环前校验共享区域；字符串、布尔值、小数和结构损坏的约束报错，不截断或静默放宽。
- 恢复前轮误嵌套的 `_parse_region` / `_parse_product_size_range` 类方法；专门验证表格列路径。
- 无新增生产依赖、引擎或 subprocess 回退。消融脚本使用 subprocess 只是为了各次实验的引擎状态隔离。

### 引擎契约纠正

`read_boulder.c` 中 `SEQUENCE_INCLUDED_REGION` 使用 `parse_int_pair`；`SEQUENCE_TARGET` 和 `SEQUENCE_EXCLUDED_REGION` 使用 `COMPARE_INTERVAL_LIST`。多目标是候选目标集合：每对引物覆盖至少一个目标，不保证一对同时覆盖全部目标。源码 `libprimer3.c` 的 `pair_spans_target` 明确为 “spans any target”。多区间列表保持嵌套，由 formatter 输出 `start,length start,length`。

撤回此前对“目标区域只支持单对”和“直接 CLI 返回 rc=0 即支持多包含区域”的判断：Primer3 可以在 rc=0 时于 stdout 返回 `PRIMER_ERROR`。验收必须检查解析结果和真实产物，不能只看退出码或输入回显。

### 实际消融结果

脚本：`scripts/benchmark-region-ablation.py`；完整结果：`region-ablation-2026-10-02.json`。

数据：800 bp，随机种子 20261002，SHA256 `fb45675a346346a95ed2dc5029429482dd40dde859ac9667d6d439d912db5e8f`。目标 `[220,240)`、`[400,420)`；排除引物落点 `[0,300)`，使首目标不可设计但备选目标仍可设计。每组 7 次，P95 使用 nearest-rank。

机器：Linux 7.0.0-34 x86_64 / glibc 2.43；Python 3.14.6；libprimer3 2.6.1；隔离 core 子进程。时延包含进程启动，不是 Web API 延迟。

| 变体 | 每次有效候选数 | P50 ms | P95 ms | 结论 |
|---|---:|---:|---:|---|
| 旧逻辑，仅首目标 | 0 | 5.560 | 5.860 | 丢掉可用备选目标 |
| 保留全部目标 | 5 | 17.620 | 18.245 | 7/7 次产生候选 |
| 仅第二目标 oracle | 5 | 17.124 | 17.491 | 首次产物区间与多目标组完全一致 |

这是约束完整性的功能增量，不是提速。此前另一个普通数据对照两组均产生同样的首目标候选，也说明多目标不应宣传为总能提高产物数，更不应误标为“覆盖全部目标”。脚本断言上述三组的功能结果，失败时退出非零。

复现：

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/benchmark-region-ablation.py
```

## 外部项目：窄集成，而非整包照搬

初步联网调查只作候选筛选。本轮已补跑 Biopython / DnaChisel 隔离消融（见下文），其余项目未测，不提前进入主程序。五份子调查包含未经主流程复核的兼容性推断，不能直接当作硬阻塞；例如运行期离线与首次构建联网不同，GPL 兼容性要结合本项目现有 GPL-2.0-or-later，React 18 的旧 API 警告也不等于 API 已移除。

| 候选 | 实验范围 | 生产准入条件 | 当前状态 |
|---|---|---|---|
| [Biopython](https://github.com/biopython/biopython) | Bio.Restriction，酶库、唯一切点与环状虚拟酶切 | 与手工已知切点 oracle 一致；边界跨原点、IUPAC、未表征酶、Type IIS 单独验收；选定酶扫描的时延/内存可接受 | 隔离 EcoRI oracle 与三酶/全库消融通过；生产准入仍有边界验证 |
| [DnaChisel](https://github.com/Edinburgh-Genome-Foundry/DnaChisel) | 独立蛋白→CDS 优化任务 | 固定遗传密码表，翻译保持原蛋白；各约束逐项开关消融，记录求解失败；禁用隐式联网密码子表下载 | 隔离位点回避/同聚物增量已证实；不放进引物热路径 |
| [openVectorEditor](https://github.com/TeselaGen/openVectorEditor) | 与现有 SVG 视图对照圆形载体展示；评估继任 tg-oss | 实测懒加载、样式隔离、编辑持久化、inclusive→half-open 边界、构建增量；收益大于依赖和维护成本 | 原仓库已迁移；整包接入未批准 |
| [rust-bio](https://github.com/rust-bio/rust-bio) | 仅针对实测热点的单算法替代 | Python 基线存在真实热点；相同数据和结果下证明 CPU/内存增量，验证多平台发布成本 | 不重建已移除的 Rust 层 |
| [PerlPrimer](https://github.com/owenjm/perlprimer) | 工作流参考，既有功能差分 | 新需求未被既有 Primer3 覆盖才考虑代码复用；不新增第二套 Tm 模型或 Perl/Tk 运行时 | 无新增生产依赖 |
| [Spliceformer](https://github.com/benniatli/Spliceformer) | 独立剪接预测实验，不替代注释 | 权重来源和版本锁定；与已知注释对照；按物种和训练域标明适用性；测 CPU/GPU 内存与时延 | 已补查 README；未跑模型 |

Spliceformer 的 GitHub API 显示 MIT、未归档，最近 push 2025-07-24；README 描述 PyTorch、45k 上下文、notebook 与 Results/PyTorch_Models 权重。模型可用性和计算预算仍需实际验证，不能把训练论文成绩当成当前项目收益。

Biopython 自带随版本发布的 REBASE 派生数据，不应声称“完整且实时 REBASE”。切点从 1-based 生物坐标转为具名 0-based 边界，未知切点为 unavailable。禁止“引物引入位点”只能在用户显式选择酶及克隆模式时作为新约束执行，不改变普通 PCR 默认筛选。

[知乎参考文章](https://zhuanlan.zhihu.com/p/528247097) 本轮读取返回 HTTP 403，仅得到站点欢迎语；未取得正文，设计不引用该文观点或实验参数。文章不是向外扩增准入的唯一依据。

## 后续实施与消融顺序

1. 模板库：复用当前 GET/PATCH/DELETE 和资源 install 流程，补搜索、状态、摘要、引用中删除提示。先量测真实列表规模，再决定服务器分页或虚拟列表，避免双缓存和无用标签系统。
2. 浏览器：类型筛选、CDS/protein 属性展示、截断提示、区域缩放和请求取消。大基因组只取窗口；仅显示已有 translation 属性，不现场翻译 CDS。比较缓存开关、窗口范围、标签密度和轨道渲染数，保持所有可见注释与坐标一致。
3. 虚拟酶切：已知线性/环状小载体 oracle；依次增加唯一位点筛选、选定酶集合、全酶集合。报告导入耗时、扫描 P50/P95、内存、位点正确率与包装增量。没有测量就不加入全酶自动扫描。
4. 向外扩增：定义环状模板长度 L、旋转原点、向外引物方向、产物跨原点映射和 5′ 尾巴；用具名坐标边界还原到原始载体。对照手工已知闭环产物，逐项消融旋转/方向/拼接逻辑，禁用任何近似包围区间。
5. 密码子优化：基线反向翻译、仅 CodonOptimize、逐项增加位点回避/同聚物/GC 窗口。每次验证蛋白恒等、约束满足率、可解率和时延；无解不是“已优化”。物种表和遗传密码必须明确。
6. 载体编辑器和剪接模型：只有前述窄能力仍满足不了已确认流程才做重型依赖实验；实验代码与主程序分离。

## 本轮验证与回滚单元

- 后端：`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q`，exit 0：1314 passed、1 skipped、34 deselected。
- 前端：`npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`，exit 0：51 files / 401 tests。
- `ruff check primer3 tests scripts/benchmark-region-ablation.py`、`npm run lint`、`npm run build`，均 exit 0。
- 区间脚本与保存结果命令，exit 0；只验证固定数据，不泛化为全基因组或湿实验正确性。
- `node scripts/sync-web-assets.mjs`，exit 0：33 assets；`diff -rq frontend/dist primer3/web_assets`，exit 0，内容一致。
- `git diff --check` 全工作树 exit 2：已有 `tests/test_upload_chunk_api.py:121` 末尾空行；未修改该文件。限定本轮受版本控制文件的 `git diff --check -- ...` exit 0。
- 真实浏览器、外部依赖消融、资源库操作和向外扩增仍未验证；不将本批次标为整项完成。

回滚仅限本批次区间改动：共享 parser 与两页调用、批量共享区域校验、相关新增测试/文案和对应构建产物。实验脚本/JSON/本文是独立回滚单元。工作树已有其他用户修改不在回滚范围。

## 第二批实际消融：候选依赖

隔离环境 `/tmp/primer-extension-ablation`，未修改项目 `.venv`、依赖清单或锁文件。脚本 [extension-dependency-ablation.py](extension-dependency-ablation.py)，完整结果 [extension-dependency-ablation-2026-10-02.json](extension-dependency-ablation-2026-10-02.json)。安装版本为 Biopython 1.88 / DnaChisel 3.2.16 / NumPy 2.5.3 / python-codon-tables 0.1.18。平台和 Python 同前；5 次每组，nearest-rank P95 即本组最大值，样本不足以推断生产尾延迟。

```bash
uv venv /tmp/primer-extension-ablation --python .venv/bin/python
uv pip install --python /tmp/primer-extension-ablation/bin/python biopython==1.88 dnachisel==3.2.16
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /tmp/primer-extension-ablation/bin/python docs/optimization/extension-dependency-ablation.py
```

以上命令均 exit 0。导入和计算期间屏蔽 Python socket 连接；实验使用包内 e_coli 表成功执行。这只证明该路径没有通过 Python socket 联网，不代表所有物种表或外部二进制都已离线验证。

### 酶切：选定集合优先

线性 `GAATTC` 的 EcoRI 正链切点边界为 1；两位点样本为 1、11；跨原点环状 `TTCAAAAAAGAA` 的切点为 10；无位点环状样本为空，全部与独立字符串 oracle 一致。未表征酶检查 `fst5 is None`，记录 unavailable，不执行“无切点即通过”的判断。这里只验证 EcoRI 正链切点；Type IIS、双切、酶敏感性和 IUPAC 不确定序列仍有门禁。

固定 5000 bp 数据 SHA256 `eaeeefac28b7aa2b13aca750b9f78e26c23494bf5bf3ae153cedbdc597ec53b2`；每次新建 RestrictionBatch，排除已有结果缓存。开启 tracemalloc 时测得：

| 变体 | P50 ms | P95 ms | Python 分配峰值 bytes |
|---|---:|---:|---:|
| EcoRI / BamHI / HindIII 三酶 | 0.257 | 0.295 | 29,574 |
| AllEnzymes 1088 种 | 227.521 | 233.742 | 2,322,306 |

两组搜索范围不同，不是同等功能的算法加速比；该消融用于选择默认工作量。tracemalloc 不是 RSS，且会扰动时延。决策：用户选定酶集合为默认输入，全库扫描显式触发，不能在每次浏览器窗口变化时后台启动。

### 合成优化：证明约束增量，而非只看优化成功

363 bp 测试 CDS：`ATG + GAATTC×20 + AAAAAA×20 + GGCCCC×20`，SHA256 `e1920e372b87674bf5a4930f39e36eb5b46b23ebcc006d8ccb13c3ef4266643d`。标准密码表；全部变体均锁定翻译结果及 e_coli 优化目标；随机种子 0–4。

| 变体 | P50 / P95 ms | ApoI 切点 | 最长同聚物 nt | 蛋白恒等 |
|---|---:|---:|---:|---|
| 仅密码子目标 | 3.761 / 4.212 | 20 | 120 | 5/5 |
| 加 ApoI 位点回避 | 8.490 / 8.721 | 0 | 120 | 5/5 |
| 再加四种碱基的 6 nt 同聚物回避 | 24.111 / 24.195 | 0 | 5 | 5/5 |

每次独立断言翻译恒等、所有声明约束通过；位点回避及同聚物各自有增量。相同种子/结果并不证明优化有全局唯一解。

前一轮仅用 EcoRI 时，密码子目标本身就清掉该位点，加 EcoRI 约束没有观测增量；因此调整实验为 ApoI 以检测约束是否真正作用。两者认识均保留：某样本上冗余不意味着该约束对所有样本冗余。生产仍只启用用户选择的回避位点，不默认塞入任意酶名单。当前实验不证明密码子偏好提高表达量，也未验证 GC 窗口、非标准遗传密码、长序列和无解输入。

## 产品结构与既有实现归属

架构仍为 React + TanStack Query → FastAPI → 现有服务 / JobExecutor → 本地内容寻址数据。无新守护进程、数据库、插件框架、通用生信任务引擎、全局前端状态库或必需联网服务。

以下表格记录 v2 施工前基线；P1-a 已落地的列表增量及剩余验收以其独立验证文档为准。

| 现有归属 | 核实的能力 | 最小改变 |
|---|---|---|
| `GenomeWorkspace.jsx` | 上传、改名、参考安装；仅无当前详情时展示前五项 Recent；参考入口在 indexed 时隐藏 | 将库选择作为常驻独立区块，复用 hooks；解除详情存在时的隐藏，不重写上传 |
| `api/v1/genome.py` / `genome_service.py` | GET genomes、PATCH 名称、DELETE、资源安装、分页 feature/type/track/祖先闭包 | CRUD 继续复用；补删除一致性与必要类型目录，不造第二个 genome registry |
| `shared/api/hooks.js` | 已有 useGenomes/useDeleteGenome/useReferenceResources，region window 传播 AbortSignal | 无取消信号的相关 GET 补传 signal；同一 queryKey 作为唯一服务器状态 |
| `feature_store.py` | 按 seqid 分区；不是完整区间索引 | 先测冷/热分区；需要类型统计时只增加派生元数据，不重写全量加载 |
| `GenomeContextPanel.jsx` | SVG、祖先详情、protein_id、重复轨道；当前结构模型 slice(0,12) | 延续图形 owner；可见限额、分页、类型区分；不再静默截断 |
| `design_service.py` / 现有 runner | 普通线性模板与热力学设计 | 保持原路径；环状向外扩增只增加显式拓扑变换和回映射 |

业务必要性：现有列表被详情遮蔽及限制为五项，用户不能完整管理已有模板；同聚物实验表明“密码子优化成功”并不满足合成约束；环状跨原点区间也不能用单 coordinate_offset 正确表达。因此需要窄 UI 与数据契约改变，而非仅改文案。重型第三方编辑器和预测模型没有已验证需求增量，暂不需要生产代码。

当前源文件已较大（Workspace 898 行、ContextPanel 1419 行），新增库区块建议独立 `GenomeLibraryPanel.jsx`；环状坐标变换建议独立 `primer3/web/genome/circular.py`。只抽取新增独立责任，不对未相关代码大规模重构。LibraryPanel 已在目标轮次 2 创建；circular.py 仍仅为实施方案，未创建。

## A. 模板库管理规格

### 信息与动作

左栏常驻两个页签：已安装模板 / 参考资源。搜索只检索元数据，默认名称排序；已安装来源支持全部、上传、参考资源，选择后右栏显示现有统计和注释概览。移动端顺序为选择 → 详情，不同时挤放两栏；所有库项可达，不因当前选择而隐藏。

每项显示名称、来源、序列数、总 bp、注释与特异性索引状态、当前选择标识。主动作是“使用此模板”；重命名/删除放到菜单，上传与安装分别位于对应页签。删除确认明确 FASTA、注释、索引将一并删除；失败保留选择和条目，成功才清理本地选择及相关 query cache。无静默删除、自动清理或新回收站。

参考资源按 resource_id 标识，不按名称猜已安装。安装继续复用异步任务及 dedupe_key；安装期间呈现 queued/running/failed/cancelled 状态、实际 progress 和可取消动作。重新进入页面按已有 job id 恢复，而不是再次提交安装。已安装项优先“使用”，内容/版本不一致时提示重新安装，不暗示 manifest 与现有文件相同。

### 数据与一致性

保留 `GET /api/v1/genomes` 的 `{genomes:[...]}`，不改为分页对象破坏现有调用。第一版用元数据本地过滤 + 每页 50 条渲染，不新增 virtualization 依赖。10/1000/10000 条基准若表明 payload/服务扫描为瓶颈，再增加可选服务端列表接口；该接口单独验收，不能先把客户端过滤说成后端提速。

名字修改保持 genome_id 内容寻址不变，200 字符上限沿用现有服务。参考来源使用现有 resource_id / is_demo_resource；拓扑不能根据资源名或 FASTA header 自动猜定。多 seqid 基因组不设“整个基因组 circular”这种布尔值。

删除存在检查-使用竞争：现有服务目前先删除再清元数据，没有显示活动任务引用保护。实施时先检查上传仓储锁及执行器现状，复用可满足的机制；需新增保护时，仅为 genome_id 增加读者引用及删除互斥，同一保护涵盖设计、索引、注释发布及删除。忙碌返回 409 与 job id；设计开始登记引用、finally 释放，删除检查与实际删除在同一互斥边界完成。页面按钮禁用不是并发保护。重启后对残存任务采取现有恢复/终止语义，不把内存计数持久化为永久占用。

验收：第六项及以后可搜索、选择；当前详情存在时也可切换；名称重排不换选中 ID；404 清理状态不假装加载；409 不移除条目；安装刷新恢复；取消未当成功；删除与设计同时起跑只允许一致结果。

## B. 基因组浏览器规格

主图保留目标、当前 pair_id、产物长度、坐标/链及风险摘要。全局窗口决定服务端取数，缩放只改变图形视口，两者分别标注。选中模型/候选不受显示上限限制；“源文件第一条”可作为默认选择理由，但不称 canonical。

类型第一版为单选（全部、gene、transcript/mRNA、exon、CDS、protein/polypeptide、实际自定义类型），继续调用既有 `type` 参数。repeat 是 track，不与 type 混成同一筛选。未知类型显示原字符串；exon 与 CDS 画法和图例区分。protein 从注释 feature/属性展示，已有 protein_id 继续复用；没有 translation 就不生成蛋白序列。

类型目录拟增 `GET /api/v1/genomes/{id}/feature-types?seqid=...&track=...`，返回 type/count 及 annotation_revision，count 是整个选定 seqid/track 的 feature 数，不是当前窗口统计。优先利用现有解析/分区派生计数；旧元数据可显式重建，禁止每次缩放扫完整 GFF。若只需固定类型选择即可覆盖首版，目录接口延后，不预建空 API。

复用 `/features?seqid&type&track&start&end&page&page_size&include_ancestors=true`。接口的 start/end 仍为 1-based closed；转成图层 0-based half-open 只经具名函数。total 是查询匹配项总数，祖先闭包使 items.length 可能大于 page_size；已加载主项、祖先项、绘制模型数分别统计，不能直接用 items.length 判断分页完成。unresolved_parent_ids 明示，不伪造父节点。

分页代替静默 slice(0,12)：主图默认选中模型，其他模型按页查看；保留全数据入口和已加载/总数。SVG 导出注明“当前视图”，全注释导出不从被裁剪 SVG 反推。

2026-10-03 轮次 7（同批续三）：**P2-i 注释类型筛选**——面板分页行内的单选下拉，选项与计数全部来自 P2-h 目录（含实际自定义类型），筛选走既有 `type` 参数；改类型与改每页条数共用同一个回到第 1 页的动作；目录 `available:false` 时只留“全部类型”并透出服务端的重建说明，不编造列表。**本轮的真实收获来自浏览器**：装配测试绿着的时候，真实点击 `gene` 发现 chip 写“仅显示 gene”却返回全部 670 条——服务端 `type` 只有 orf/bed/gff/cds 四个格式选择器生效，普通注释类型（gene/exon/mRNA/UTR/自定义）一直被忽略。已改为按记录 `type` 匹配（大小写不敏感、响应保留原拼写），四个格式选择器语义显式保留（`LEGACY_TYPE_SELECTORS`），祖先闭包与分页计数不变。前端 3 项装配 + 后端 6 项（含“目录计数与过滤查询逐类型核对一致”）+ 浏览器 4 项（670 → 68 条，0 控制台错误），完整门禁后端 1327 passed / 前端 59 files / 456 tests。注意：筛选是**记录级**的，选 gene 时每个基因锚点各占一行且没有 exon/CDS 段，因此结构行数可能上升而不是下降；界面不宣称模型级筛选。见 [P2-i 验证](genome-feature-type-filter-verification.md)。

2026-10-03 轮次 7（同批续二）：**P2-h 注释类型目录接口**——`GET /api/v1/genomes/{id}/feature-types?seqid=&track=`，返回该 seqid/track 的**全量**类型计数（接口不接受窗口参数，从契约上排除了“把窗口数字当总量”），类型串原样保留、repeat 仍为 track、未知 track 返回 422。计数是发布注释时**本来就走一遍**的分区写入的副产物（manifest 里的 `type_counts`），读取路径不碰任何注释记录；测试用“被调用即失败”的桩强制这一点。旧 store（没有该直方图）返回 `available:false` + `rebuild_required:true` + 空列表 + 重建提示，而不是扫一遍 GFF 凑数字；重建路径复用既有的重新附加注释，不新增端点。7 项接口测试 + 完整后端 1321 passed / ruff exit 0，`docs/api/backend-reference.md` 已刷新。前端类型筛选控件仍未接入，`annotation_revision` 目前取自 manifest generation、尚未纳入查询身份。见 [P2-h 验证](genome-feature-type-catalog-verification.md)。

2026-10-03 轮次 7（同批续）：**P2-g 每页条数**——参考注释与 TE 轨道共用一个每页条数（100/250/500，上限取服务端 `page_size` 的 `le=500`），改尺寸时两条轨道一同回到第 1 页（第 3 页/500 与第 3 页/100 是不同记录）。装配层 4 项 + 完整 58 files / 453 tests；真实浏览器在仅有 TE 注释的 contig（chrTE，20 kb / 1,400 条 TE）上复核：`第 1 / 2 页 · 本页 500 条 · 窗口共 715 条` → 翻页 `第 2 / 2 页 · 本页 215 条` → 改成 100 后 `第 1 / 8 页 · 本页 100 条`，375 px 无溢出。浏览器同时抓出一个装配层盖不到的缺陷：控件原本寄生在参考注释那一行，纯 TE 窗口里不可达，已修并补测。见 [P2-g 验证](genome-page-size-verification.md)。

2026-10-03 轮次 7：一、**真实浏览器验收完成**——真实 Chromium + 真实后端 + 经真实 API 上传的 1,400 条参考注释 / 39 条 TE 注释，20 项全部通过、0 控制台错误：四档宽度（375/768/1440/1920）无横向溢出、深浅主题取值确实切换、键盘 Enter 固定 / Esc 关闭、键盘与点击均可选中模型、缩放 100→200 %、导出 SVG 并在第二个页面 `file://` 打开（根节点 svg、无 parsererror）、chrDENSE 窗口两页分页（第 1 页 500 条 / 窗口共 670 条）与跨页身份提示与切回恢复。边界：本机 `user-1001.slice` 的 `pids.max=1024` 下 Chromium 只能单进程启动，且模型选择的一次点击为派发 DOM 事件（键盘路径为原生），详见 [浏览器验收记录](genome-browser-acceptance-verification.md)。二、**P2-f 复核与修正**——该切片由另一方在基线提交前 6 分钟写入工作树并被 `git add -A` 一并入库，带进 3 个红测试；本轮修掉两个真实缺陷（翻页时控件整行卸载；“下一页”目标页号取自在途不可知的响应页，导致慢响应下末页不可达，均改为使用 owner 正在请求的页 + 最近一次已知总页数控制挂载），并把 1 个“末页提示应消失”的错误预期改为“末页提示必须在场、单页才消失”，顺带更正本文件 P2-d 记录里同源的错误描述；重复轨道的分页文案与单测断言对齐。57 files / 449 tests。见 [P2-f 复核](genome-repeat-pagination-verification.md)。

2026-10-03 P2-e 小批次：所选基因模型 ID 由 `PrimerDesignPage` 单点持有（面板完全受控），翻页后新页仍含该模型则继续高亮，不含则显式提示“所选注释不在当前页（第 N / M 页）：<id>”，总页数为 1 时不提示，并提供撤回按钮；无显式选择时仍按页派生默认目标注释，但默认不带高亮、不产生提示。计数/分页/祖先口径沿用 P2-d，未改回 items.length。真实装配层 5 项 + 完整 56 files / 445 tests。同时纠正一处描述：引物行选中态与注释分页无关（实测每步均保持），翻页丢的是作为参照系的模型身份。重复轨道分页、类型目录与真实浏览器验收仍待实施，见 [P2-e 验证](genome-annotation-selection-verification.md)。

2026-10-03 P2-d 小批次：窗口注释按服务端 `total/total_pages` 分页，scope 变化复位到第 1 页；本页主记录数按 `items.length − annotation_context.ancestors_included` 计算，不用 items.length 判分页完成；未解析父 id 具名显示；末页时“部分视图”与导出范围提示消失。真实装配层 4 项 + 完整 55 files / 440 tests。跨页模型选择、重复轨道分页与真实浏览器仍待实施，见 [P2-d 验证](genome-feature-pagination-verification.md)。

2026-10-03 P2-c 小批次：实测并移除 `useGenomeFeatures` 的跨查询占位数据，换染色体/基因组/窗口后不再把旧注释重投影到新窗口；按查询键命中的原生缓存保留，旧请求 signal 仍 abort。真实装配层 7 项 + 完整 54 files / 436 tests。分页 UI 与模型选择协作仍待实施，见 [P2-c 验证](genome-annotation-snapshot-verification.md)。

2026-10-03 P2-b 小批次：先移除已证实丢结构的 slice，恢复所有已加载且按原 source-order 选中的模型，并修复重复 xmlns 导出错误。13/166 模型受控消融无遗漏；166 组 jsdom P50/P95 104.067/114.329 → 113.020/126.704 ms，属于有成本的证据完整性修复，不是提速。分页、密集模型/冷热性能及真实浏览器验收仍待实施，详见 [P2-b 验证](genome-model-completeness-verification.md)。

窗口/seqid/genome/annotation_revision/track/type/page 纳入查询身份。任意身份变化取消旧请求，序列与注释只能从同一窗口快照组合；更新注释显式失效所有受影响 genome feature 查询，不只等 staleTime。主图与各轨道分别呈现 loading/empty/error/truncated，repeat 失败不阻断参考轨道，但摘要保留失败。

验收：13 个转录本均有可达入口；CDS/exon 不混称；缺失右引物不产生 R=1–1；跨窗口旧响应不串图；带祖先分页总数一致；100%/200% 缩放、键盘/Esc、375px/768px/1440px、zh/en、深浅主题均检查。

## C. 虚拟酶切与克隆检查规格

使用独立“克隆检查”分析页，与普通引物设计分开；选定模板、显式 linear/circular、酶集合，再运行。输入为保存模板或用户 DNA，初版不增加 GenBank 导入。未选择酶不自动全库扫描。来源与数据表版本随报告记录。

拟新增 `POST /api/v1/cloning/digest`，走现有 JobExecutor，返回 job_id；结果经现有 jobs 查询/事件流读取。请求包含 sequence 或 template_id（二选一）、topology、enzymes；新契约所有 interval 明示 coordinate_system。容量/酶数/任务预算在多规模实验后定，保持有界，超限显式报错。

结果分别为 recognition span、top/bottom strand cut boundaries、切点顺序、fragment intervals/lengths、overhang 与 unavailable 原因。正链边界范围线性 0..L；环状规范为 0..L-1。Biopython search 单链位置不是完整双链信息，需根据酶元数据及方向派生并独立校验；不要用识别位点起点替代切点。

同一酶恰好一个实际可解析切割位点才称“唯一切点”；单酶多个 cleavage event、别名和 isoschizomer 不随意合并。线性 fragments 长度和为 L；环状 0 切保留环状状态，1 切得到一个 L 长线性片段，n 切产生 n 个片段。断点不能重复计算零长度片段。

Type IIS、双切型和位点越出线性模板分别有 capability 状态；未覆盖到 oracle 的类型先 unavailable，不把它们当通过。甲基化、star activity、buffer/实验反应条件不从软件位点模拟推断。含 N/IUPAC 模板先说明不确定匹配语义并建立 oracle，未验证前不给 confirmed unique 标签。

克隆引物检查把 annealing_sequence 与 5′ tail 分开。结合 Tm 用 annealing，完整 oligo 额外走既有发卡/二聚体分析；用户选定的酶在模板、引物及预测最终产物上分别报告命中，不通过统一总分掩盖新增位点。保护碱基长度/酶要求需有独立数据源，不设置万能默认。

## D. 向外扩增规格

首版限制为单条明确环状 DNA 上的逆向 PCR / 删除片段后的保留骨架扩增；普通线性 PCR 不改变。任意多片段组装、突变、自动 Gibson overlap 和 Wet-lab 反应配方不混入首版。

输入：template_id 或 sequence、topology=circular、operation=delete/linearize、删除区间或线性化断点、两端允许结合窗口、现有 Primer3 参数，以及显式 5′ tails。所有内部边界 0-based half-open；UI 用户坐标经具名函数转换。a=b 对 delete 是歧义输入，报错；完整环切开必须用 linearize 和 breakpoint。

对长度 L 的模板 S，delete 指定顺时针区间 a→b，d=(b-a) mod L，要求 0<d<L。令旋转模板 R=S[b:]+S[:b]，保留长度 K=L-d，设计模板 B=R[:K]。保留模板上的普通 F/R 引物在原环上分别朝删除区间两侧向外延伸。Primer3 仅在用户声明的 B 两端窗口内选 binding site；如果选点不紧贴端点，实际扩增覆盖由结果计算，不能把整个 K 自动报为 PCR 产物。

linearize 取 R=S[p:]+S[:p]、K=L。使用既有引擎的允许 F/R 位置约束支持情况必须先核实参数 registry、formatter 和返回错误；若某约束不支持就停止该生产方案，不能靠设计后静默过滤来伪造强制成功。

回映射：R 上 `[s,e)` 的长度 q=e-s，原环起点 m=(b+s) mod L；若 m+q<=L，返回 `[m,m+q)`，否则返回 `[m,L)` 和 `[0,m+q-L)`。right Primer3 `[right_start,length]` 先转 `[right_start-length+1,right_start+1)` 再映射。linearize 时以 p 替代 b。每个结果保存 strand、rotation_origin、sequence_length、original_segments、annealing_seq 及完整 oligo；正负链寡核苷酸方向照现有 engine 返回，不对右引物二次反向互补。

设计期已执行纯回映射消融：41 bp 固定序列 SHA256 `ee7cdc6ebd55e8295416f126b30c5515ccbed9aa396517b660d0334532d837ce`，删除区间 `[2,10)`、跨原点 36→5、0→1、40→0。枚举保留骨架上的 2697 个非空区间，正确回映射全部逐碱基一致；去掉旋转出现 1854 个失败，去掉跨原点拆分出现 62 个失败。数字是这个 fixture 的反例检出量，不是正确率估计。尚未运行真实 Primer3 向外设计，linearize、right binding、tails、特异性及环状导出仍需实施期端到端验证。

拟新增 `POST /api/v1/cloning/outward-design`，独立请求/结果 schema 与 job；实现复用现有 runner 和热力学，而不是重新实现引物设计。结果有 transformation、amplicon segments、tails 和 pair_id；跨原点产物不能塞进一个 chromosome_start/end。普通结果导出不改语义，新增模式的导出必须包含分段与拓扑；旧任务缺 mode 仍按旧线性语义读。

先做纯变换 oracle，再真实 engine 回归：a<b、a>b、边界为 0/L、d=1、保留骨架过短、右引物越界、带尾巴、整环 linearize，以及同一环旋转不同原点。映射后的 binding sequence 必须与原 S 提取/反向互补逐字一致。消融依次去掉旋转、右端转换和 split mapping，应能被对应 oracle 检出；未通过前不开放提交入口。

## E. 密码子与合成优化规格

独立合成任务，输入区分 protein→DNA 与 CDS→optimized CDS；首版聚焦已验证标准密码表/e_coli，其他物种表必须单独锁定与离线验收，不因为库支持而全开放。protein 可选末端终止标记，内部 stop、模糊残基/序列和非完整 CDS 显式校验，不随机补残基。CDS 输入长为 3 的倍数、终止密码子处理与 genetic_code 固定进入快照。

拟新增 `POST /api/v1/synthesis/optimize`，请求含 input_kind、sequence、genetic_code、codon_table_id/version、seed、constraints 和 objective；复用 jobs。约束为声明式白名单，不接受任意 Python 表达式。首批仅翻译保持、选定酶回避、用户指定同聚物限制；GC window 待独立无解/可解消融后加入。不默认套用商业合成公司的未知阈值。

执行顺序：输入校验 → 基线 DNA（反向翻译也要显式 seed/表版本）→ resolve_constraints → optimize → 独立翻译/限制性酶/同聚物复核 → 发布结果。取消、超时、无解返回原样可追踪状态，未完成的序列不覆盖原模板；保存为新派生模板，保留原始数据及父 hash。

报告给 baseline/optimized DNA、蛋白比较、各约束前后状态、目标函数原始分数、改动位点、版本/seed 和求解耗时。CodonOptimize 分数不包装成表达概率或通用 CAI；若新增 CAI 指标需先核实定义和参考表。该分数计的是非最优惩罚：0 是最好结果（优化后无非最优密码子），绝对值越大越差——裸 0 会被读成零分，报告因此必须同时给出这句解释。DnaChisel 不替换 Primer3 热力学，不在普通引物热路径导入。

包策略：若完成下面生产门禁，可添加独立可选 extra（具体依赖 pin 经 wheel/离线 gate 再定），在使用任务时惰性导入。未安装时入口解释 unavailable，而非扫描空结果。PyInstaller/Docker 是否提供 extra 作为明确分发变体，不自动运行 pip 或联网下载表/权重。

## 实施包、验收与退休路径

TDD 路由：off / skipped（本会话配置）；先复现实验和已知数据 oracle，再最小实现与回归，不强制制造 RED 仪式。每个实施包保存本轮开始快照，仅改自己负责的文件；当前 dirty worktree 不新建分支、不提交或覆盖已有修改。

| 包 | 文件/owner | 最小交付与验收 | 替代/保留 |
|---|---|---|---|
| P0 区间 | shared regions、BatchPage、batch_service | 已完成；真实 engine 消融 + 两页/表格路径回归 | 私有重复 parser 已退出；legacy start,length 是外部兼容，保留 |
| P1 库 | GenomeWorkspace、新 LibraryPanel、hooks、genome_service/上传/执行器相关 owner | 完整选择、搜索分页、安装刷新、删除冲突和引用竞争；RTL + TestClient + 并发测试 + 浏览器 | 删除前五项 Recent 限制；不建新 genome registry |
| P2 浏览器 | PrimerDesignPage、ContextPanel、hooks、feature_store（仅有必要时） | 分页/类型/坐标/快照一致；既有 review fixture 13 个模型与缺右引物回归 | 去掉静默 slice；保留原 source-order 默认及旧查询字段 |
| P3 酶切 | 新 cloning 路由/schema/service、现有 jobs；独立页面 | 真实酶库 + 手算切点/fragment/Type IIS oracle、离线、取消、报告 | 手工 oracle 只保留测试；不建第二套生产酶库 |
| P4 向外 | circular 变换、cloning schema/service、runner、结果导出/图 | 变换 oracle→真实 engine→UI/导出；旋转等价、方向/尾巴分离 | 原线性设计不动；环状不走旧单 offset |
| P5 合成 | synthesis schema/service/page、可选 extra、现有模板保存 | 翻译/约束独立验证、无解/取消/超时；long CDS、多 seed、多表验证 | baseline 为输入/对照，不是生产失败 fallback |
| P6 重型候选 | 实验区，先无生产文件 | 仅需求缺口与实测增量同时成立才立实施包 | rust-bio、OVE、PerlPrimer、Spliceformer 暂不装入程序 |

P1/P2 无外部依赖，优先改善现有流程。P3 与 P5 有隔离实验支持但还要过生产门禁；P4 依赖 P3 的环状报告边界设计，不强依赖酶库。每包必须先可独立回滚再推进下一包，禁止一次把候选库全部加进 requirements。

### 性能与正确性门禁

- 库：10/1000/10000 条元数据，记录 payload bytes、列表接口 P50/P95、搜索到选择操作数、commit/DOM 数；首版渲染最多 50 行且所有数据可分页到达。服务端分页或 virtualization 只有在对应瓶颈证据出现才加。
- 浏览器：相同窗口下 100/1000/10000 features、不同 seqid 分区大小，各测冷/热至少 30 次；缓存开关、详情折叠、渲染页限逐项对比。分页/折叠不得改变独立总量和数据导出；快照一致是硬门禁。任何区间索引必须保持原始排序及祖先闭包。
- 酶切：线性/环状 5 kb、50 kb、容量边界；3/10/全库酶集合；冷导入与热计算分开，tracemalloc 与进程 RSS 分开，结果正确率相同才谈算法提速。未知类别返回 unavailable 不计入通过率。
- 合成：短/长 CDS、至少两种独立 fixture、5+ seeds、可解/不可解/超时；逐约束开关，蛋白恒等率必须 100%，失败不能进入成功分母。任务完成后回读保存模板及导出，核对 hash/版本。
- UI：zh/en、深浅主题、窄屏/高缩放、键盘、错误/空/恢复状态；真实浏览器覆盖 select→design→result→export。静态 lint/build 与 RTL 不代替浏览器体验验证。
- 无性能硬承诺：本轮小样本只是决策证据，不是 SLO。最终比较在同机器/数据/参数、同输出范围下进行，容差在实验开始前记录；若无增量就不引入，若只换维护成本则明确取舍。

统一回归命令仍为仓库 backend pytest/ruff、frontend lint/Vitest/build、sync-web-assets 及产物一致性检查；各包添加自己的科学 oracle，不用只断言返回 200 的测试。

### 设计结束与整体结束的区别

本轮设计覆盖范围、现有 owner、接口增量、环状映射、信息与错误状态、分发策略、实验对照、施工包、验收及回滚，方案可进入分批实施。没有宣称向外扩增、模板库 UI、浏览器新行为或外部库已经在运行。

整体目标结束需 P1–P5 的适用功能通过真实运行、回读/导出和回归门禁，所有候选形成“集成 / 不集成及理由”的最终决定；未证实候选可以明确不集成，并不要求强行引入六个项目。P6 未做重量级模型/编辑器试验不是已完成集成的证据。知乎正文欠缺仍是资料缺口，不影响通过独立 oracle 核验算法。

本轮第二批改动仅为本文、文档索引、隔离实验脚本和 JSON，独立回滚，不触碰生产文件、依赖清单和上一批区间实现。

设计收尾验证：隔离脚本最终重跑 exit 0；`ruff check docs/optimization/extension-dependency-ablation.py` exit 0；Node 检查五个功能章节、相对链接、表格 P50/P95 与 JSON 一致以及全部优化种子约束状态，exit 0；限定本文/索引/脚本 `git diff --check -- ...` exit 0。第二批没有重新跑全项目测试，上一批全量门禁仅覆盖当时的生产区间代码。未提交 Git：设计尚待分批实施，工作树有大量先前改动，无提交请求。置信范围仅为方案覆盖与小样本实验，不包含新 UI、API 或湿实验效果。
