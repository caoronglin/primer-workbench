# 文档索引

> 本次更新：2026-10-05（轮次 17），**浏览器验收：克隆页与合成页真实跑通，并抓出「目标函数原始分 0」这个真缺陷**（`browser-acceptance-cloning-synthesis-2026-10-05.md`）。资源按上一轮的约束执行：全程**单个 agent-browser 会话**、绝不 close+open 循环、结束时 `close --all` 实测残留 **0 个 Chrome 进程**；顺便查明 `--disable-gpu --renderer-process-limit=1` 会被守护进程忽略（上次能开是因为沿用了已在运行的守护进程配置，不是参数生效）。**合成优化页一次跑通**（种子 7、33 aa、酶 BsaI+EcoRI、同聚物 8）：蛋白完全一致、改 26 密码子 / 31 碱基、耗时 12.121 ms、三条约束优化前后均 0 处违规。**克隆页逐个核对了三类突出端，全部正确**：EcoRI 5′ 突出 bottom=top−4（1/−3）、KpnI 3′ 突出 bottom=top+4（51/55）、SmaI 平端 bottom=top（45/45），每行片段都求和到 64。**缺陷一**：界面「目标函数原始分：0」——经服务层实测这不是本次优化不好，而是这条路径下 `objective_score_raw` **恒为 0.0**（3 种子 × 2 长度全部 0.0）。根因是 `CodonOptimize` 展开为 `MaximizeCAI`，分数 = `-(log_best − log_current).sum()`，优化器把每个密码子换成最高频密码子后非最优性全 0，**这个 0 是「已完全密码子最优」、是最好结果**，而 `mean_codon_usage_frequency=0.536765` 与之不矛盾（e_coli 很多氨基酸最高频率本身只有 0.3–0.5）。原 note 没说方向，0 在评分语境里读作失败。已改 note + 界面标签「非最优惩罚（0 = 无非最优密码子）」+ 父方案 line 242。**测试原本没有牙**（`isinstance(float)` 让 0.0 通过），补的第二项**从锁定表重算**非最优密码子数并断言为 0——说明文字只有在序列真的没有非最优密码子时才值得发布。**缺陷二（本轮未修）**：`overhang` 取自 Bio.Restriction 的 `enzyme.ovhg`，**带符号**（5′ 突出为负），公式 `bottom = top + overhang` 正确，但界面文案没说符号，用户会算成 1+4=5 而实测 −3；属可读性非正确性缺陷，留作下一轮第一件事。另修一处自己的测试：`DenseModelPerformance` 断言「重挂载显著快于首挂载」连跑两次会抖——实测样本 337/277/311/282/271 ms，首挂载只比热 P50 慢约 1.6×，因为成本是**每次渲染重算**而非一次性初始化；改为「热不比冷慢 2 倍以上」的回归护栏并改名。门禁：后端 **1466 passed / 1 skipped / 34 deselected**（278.75 s）、ruff exit 0、前端 **66 files / 498 tests**、lint exit 0、build exit 0、体积 +4,827 B（限 15,360 B，未重新基线）。未做已登记：P1 删除入口与 P2-j 快照绑定的浏览器验收（本机基因组库为空，需先上传并索引真实基因组）、无截图、仅默认 8 酶、环形拓扑未点、窄屏/主题/键盘未查、浏览器版本与窗口尺寸未记录。
>
> 轮次 16，**P2 密集模型性能已测> 本次更新：2026-10-05（轮次 16），**P2 密集模型性能已测：基因×模型配对是二次的，10⁵ 规模外推约 61 秒，故未实测**（`genome-dense-model-performance-verification.md`）。`GenomeContextPanel.jsx:696` 为每个基因用 `transcriptModels.find(...)` 找它的模型，是 (基因数 × 模型数) 的线性搜索套在循环里，无缓存无索引、每次渲染重算。隔离测查找本身（不含 jsdom DOM 成本，否则形状会被盖住）：125/250/500/1000/2000 每边 → 0.3/0.4/1.8/6.9/24.0 ms，**拟合指数 1.80**（1=线性，2=二次），换成 Map 会压到 1 附近。按实测每对成本外推，**10⁵ 基因 × 10⁵ 模型一次配对约 61 秒**——不是「慢一点」，是占住页面线程一分钟。所以本记录不写 10⁵ 实测数字而写外推值和依据：在这个实现下跑 10⁵ 只会得到一个超时，而超时不构成关于性能的证据；外推值写进测试并断言它必须始终远超一次页面加载，否则「不测 10⁵」这个决定就不成立。面板本身 40 基因 × 12 isoform（480 模型）：首次挂载 401 ms、SVG 后代 5,897、重挂载 5 次 284/239/249/253/229 ms、**热 P50 249 ms**——冷热只差 1.6×，说明主要成本是每次重算而非一次性初始化；jsdom 的 DOM 开销远大于 Chrome，所以这些数字只作同机对比而非真实首屏。**一处测试自身的问题**：第一版用最小规模（125，只有 0.3 ms）当分母算指数，量出 1.8 却断言 `growth > rowGrowth*4`，实测 57.5 差一点点失败——那是计时噪声让测试失败，不是代码不达标；改为用最后两档算指数并断言落在 1.5–2.5，判据落在正确位置。门禁：前端 **66 files / 498 tests**、lint exit 0、build exit 0、体积 +4,777 B（限 15,360 B，未重新基线）、`sync-web-assets` 35 assets。新增 4 项测试，**无生产代码改动**。未做已登记：10⁵ 实测、真实浏览器数字、**翻页耗时**（测试名写了 pages 但只测了首屏）、commit 次数（需 Profiler）、缓存开关/折叠/页限逐项对比、以及把 `find` 改成 `Map`。
>
> 轮次 15，**P1 参考安装刷新恢复已实施> 本次更新：2026-10-05（轮次 15），**P1 参考安装刷新恢复已实施，并抓出一个会让失败提示直接崩溃的缺陷**（`genome-reference-install-recovery-verification.md`）。参考安装在服务器上跑（下载+建索引，可能几分钟），但 `GenomeWorkspace.jsx` 把任务 id 放在纯 React state 里——**页面一刷新任务还在跑，UI 却完全失联**：进度没了、结果没了、连失败提示都没有，而「安装」按钮因 `resourceJobId == null` 又变回可点，看起来像从没装过。对照之下同一组件的**索引任务早就做了持久化**（`primer3-genome-index-progress-v1`），参考安装是同一种长耗时场景唯独漏了。现按同样的做法补上：提交时写入、挂载时恢复、交付结果时删除，key 与索引任务分开（串台比丢失更难查）。**先复杂后简化的一处**：第一版给记录加 `terminal: true` 用来区分「刷新时还在跑」和「完成后再刷新」，但删除和结果生效在同一个同步块里，该标记永远不会真的出现在记录里——它区分的是一个不存在的事件，已删掉并把理由写进注释。**顺带修掉一个真实崩溃**：`resourceJob.error` 是 `{code, message, details}` 对象，原代码整个塞进 `status.message`，React 渲染对象作为 child 会**抛异常**而不是显示失败——所以参考安装失败时页面不是显示错误而是炸掉，这条路径此前无任何测试覆盖。4 项测试（修复前 4 项失败），其中「恢复后认领安装结果」是关键：只恢复轮询却不认领结果的话，刷新回来的用户会看到一个装好了但没被选中的基因组，等于没装。门禁：前端 **65 files / 494 tests**、lint exit 0、build exit 0、体积 +4,777 B（限 15,360 B，未重新基线）、`sync-web-assets` 35 assets。**无后端改动**。未做已登记：真实浏览器验收、多标签页（没有 `storage` 事件监听，第二个标签页看不到进度）、取消路径、服务器重启后 `interrupted` 的恢复。
>
> 轮次 14，**P1 库规模基准已测完> 本次更新：2026-10-05（轮次 14），**P1 库规模基准已测完：10,000 行有真实瓶颈，服务端分页从此有依据**（`genome-library-scale-benchmark-verification.md`）。父方案 line 264 要求的 10/1000/10000 三档全部实测，n=30、冷热分开（冷 = 丢三个缓存后完整调一次，热 = 缓存命中，冷热不是同一函数的快慢版）。结果：10 行 5.4 KB / 热 P95 1.16 ms，1,000 行 545 KB / 热 P95 118.20 ms，**10,000 行 5.48 MB / 热 P95 1,380.05 ms**。增长是**线性**的（行数 ×100 对应耗时 ×100，每行约 0.11 ms / 547 B），不是二次；1,000 行仍可用、**不需要**服务端分页，10,000 行是人眼能感到的停顿加 5.5 MB 响应体、**有依据**加。冷比热贵约 35%，差的是每行的 `stat()` 版本校验——那是发现外部改动的正确性成本，不为了数字好看去掉。前端侧另测 DOM：1 万行时 DOM 仍是 50 行，**DOM 这侧没有瓶颈**，服务端分页要解决的是 payload 和接口耗时；单页时不渲染翻页控件；搜索是子串匹配（`Assembly 42` 在 1,000 行里命中 11 项，是既有设计，测试用补零形式唯一定位以固定该行为）。**两个假设被自己的数据推翻**（都已写进记录）：①「列表对遗留 id 是二次的」——错，第一版 fixture 用了 21 字符 id 导致 `resolve_genome_id` 快速路径失效、10 行打出 8,000 次 `json.load`；换成真实 64 字符 content hash 后消失，因为 `list_genomes` 传的是磁盘目录名、永远是 hash，根本进不去那个分支（实测严格线性）。该分支成本仍真实但属于**单条引用**：20/40/80/160 行 → 0.62/0.99/2.07/3.60 ms。②「有阈值会挡住」——没有，是我把 `hot_p95_ms < 500` 对三档一刀切写死了，断言会把「这里有问题」变成「这里不许有问题」，已改为只在 ≤1,000 行设门槛。门禁：基准 8 passed（113.63 s）、前端 **64 files / 490 tests**、lint exit 0。新增 16 项测试，**未改生产代码**——本文档是服务端分页的依据，不是它的验收。
>
> 轮次 13，**已发布 3.9.0**> 本次更新：2026-10-05（轮次 13），**已发布 3.9.0**（P3/P4/P5 三个功能），并**记录了一处版本元数据遮蔽缺陷**。浏览器验收**部分完成**。
>
> **3.9.0 发布**：版本号在 `pyproject.toml`、`frontend/package.json` 及其 lock、`Dockerfile`、`docker-compose.yml`、`primer3/web/_version.py`、`README.md`、`SECURITY.md` 八处同步，`check-version-sync.py` exit 0。CHANGELOG 条目里 P4 明确写了**该端点未达生产准入且无 UI 入口**，并附停止条件的实测结果——把它写成可用功能就是虚假宣传。门禁实测：后端 **1456 passed / 1 skipped / 34 deselected**（160.66 s，exit 0）、ruff exit 0、前端 63 files / 482 tests、lint 与 build exit 0、35 个同步资源、体积 +4,683 B（限 15,360 B，未重新基线）。
>
> **一个此前从未暴露的缺陷**：仓库根目录有个 2026-09-26 遗留的 `primer_web.egg-info`（版本 3.8.5），而工作目录排在 `sys.path` 首位，`importlib.metadata` 读到的是它而不是 site-packages 里的 dist-info——升到 3.9.0 后 `app_version()` 仍返回 3.8.5，而 CI 里的 dist-info 是对的，**没有任何一个测试会报这个错**。历次升版之所以没被它拦住，是因为遗留物恰好带着当时正在安装的同一版本号。已删除该构建产物（git-ignored），并新增 `test_no_stale_build_metadata_shadows_the_version`：一旦根目录再出现 `*.egg-info`/`*.dist-info`，测试会**指名道姓**报错而不是让应用报出一个从未有任何产物携带过的版本号。
>
> **浏览器验收（部分完成，因环境中断）**：用 `agent-browser` 驱动真实 Chrome（`--no-sandbox`），服务以 `create_app()` 起在 `127.0.0.1:8765`。已核实：`GET /` 返回 200、标题正确、**版本显示 V3.9.0**（证明升版在真实运行路径上闭环，不只是元数据对了）、侧边栏「克隆检查」「合成优化」两个新入口均渲染为可点击 button、设计页控件正常。**未完成**：点进 `#/synthesis` 后的「填表 → 运行 → 读报告」交互——`agent-browser snapshot` 连续返回 `spawn bash EAGAIN`，Chrome 进程耗尽了本机配额，连 `echo` 都无法启动新 shell。因此**不能宣称合成页在真实浏览器里可用**；现有证据是 jsdom 装配级 + 上表，不等于浏览器验收。克隆页、删除入口、P2-j 三个功能的浏览器验收仍**未做**。
>
> 轮次 12，**P5 密码子与合成优化已实施（后端 + 前端页面 + 导航入口）**（`synthesis-optimization-p5-verification.md`）：`POST /api/v1/synthesis/optimize` 异步任务（长 CDS + 同聚物限制会跑几十秒，同步请求占住 worker 且无法取消），四阶段进度上报，执行顺序按父方案 line 240 固定且**每步由没跑过优化器的代码重新检查**——翻译用 Biopython 重新翻译、酶位点用 `Bio.Restriction` 重新搜、同聚物自己扫，不采信"同一条序列既由 DnaChisel 写又由 DnaChisel 说过了"。三个实测发现：`reverse_translate` 的 `randomize_codons` **默认 False**，不显式打开则每个氨基酸都取表里第一个密码子、seed 完全不生效（不同 seed 给出逐碱基相同的基线）；反向翻译走 `np.random.randint`，seed 必须喂 numpy 而非 `random`，故 `synthesis` extra 必须声明 numpy 并有依赖契约测试盯着；`EnzymeSitePattern`/`HomopolymerPattern` 是模式类不是 specification，直接塞进 constraints 会以 `'EnzymeSitePattern' object has no attribute 'initialized_on_problem'` 打挂任务，须先 `.all_variants()` 展开成 `AvoidPattern`。**记录了一处"测试全绿但什么都没测"**：第一版 31 项里 `assert satisfied_after == (translate(...) == ...)` 在把复核换成硬编码 `True` 后**仍全过**（真实运行下诚实答案与假定答案恰好一致）；改为注入会说谎的求解器（破坏蛋白/留 `GAATTC`/留 14 个 A/留 `GAGACC`）后 5 项说谎测试成立，换回硬编码 `True` 如期失败。评分口径按父方案 line 242：`objective_score_raw` 是 `CodonOptimize` 原值并附注**不是 CAI、不是表达概率**；`mean_codon_usage_frequency` 命名与 `interpretation` 都点明未按组内最优归一故不是 CAI；表按 SHA256 锁定进报告；未用 `MaximizeCAI`。验收测量：3 fixture × 4 约束组合 × 5 seed = **60 次运行，蛋白恒等率 100%、零残留违规**；450 aa 三项全开 p50 62.0 / p95 68.8 ms，107 aa 同聚物约束使 usage 从 0.5151 降到 0.4881 而 450 aa 几乎不变（0.5670→0.5649，长序列替换空间更多），每加一类约束耗时近线性上升；33aa 无约束 p95 131.7 ms 是 DnaChisel 首次惰性初始化（同 fixture 后三组 p95 回落到 5–7 ms）。约束是声明式白名单，无 `extra_args` 逃逸口（测试直接断言 `model_fields` 的集合）。门禁实测：后端 **1455 passed / 1 skipped / 34 deselected**（195.89 s，exit 0）、ruff exit 0、新增 43 项测试；新增 `dnachisel==3.2.16` + `numpy==2.5.3`（`synthesis` extra）。前端：`#/synthesis` 独立页 + 侧边栏入口，报告区**每条约束展示优化前后违规计数**（不是只给对勾）、分数旁**永远跟着"不是 CAI 不是表达概率"的解释**、蛋白不一致时 warning 渲染成 `role="alert"` 并明确写"不能下单"、任务失败不显示任何结果块；8 项前端测试其中三项专测诚实性。门禁：前端 63 files / 482 tests、lint exit 0、build exit 0、体积 +4,629 B（限 15,360 B，未重新基线）、`sync-web-assets` 35 assets。未做已逐条登记：不可解场景、超时、取消、保存为派生模板、非 standard 密码表、e_coli 表与 NCBI 原始数据的离线比对（浏览器验收见本轮 13 的记录，为部分完成）。
> 此前 2026-10-05（轮次 11），**P4 向外扩增：几何层已验证，生产准入按父方案停止条件未开放**（`outward-amplification-p4-verification.md`）：`POST /api/v1/cloning/outward-design` 能跑通真实 Primer3，800 bp 随机环上 delete `[300,380)` 的坐标回读**逐碱基一致**（产物按两段读回原环 == backbone 上两引物之间的区间；左引物 == 原环切片，右引物反向互补 == 原环切片），跨原点产物正确拆成 `[(429,800),(0,300)]`。但父方案 §D line 224 的生产准入条件被触发：实测 vendored primer3-py 2.3.0 下 `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST` 被引擎直接拒绝（`Illegal ... value`），`PRIMER_PAIR_OK_REGION_LIST` 接受却**静默无效**——同一 540 bp backbone 在三种截然不同的约束下返回完全相同的 `LEFT=[275,20] RIGHT=[390,20]`。能力在引擎里是有的（`read_boulder.c:329` 解析、`libprimer3.c:3561-3578` 强制），**丢在 binding 的参数编组上**。因此没有"设计后过滤再报告成功"（父方案明确禁止的伪造强制成功），而是让响应用 `position_constraint_enforced: false` 如实说明窗口是设计后施加的，把被否掉的候选列进 `rejected_candidates`，空结果时报"没有候选落在你声明的窗口内"而非"没有引物"。顺带修掉一处真实缺陷：不设 `PRIMER_PRODUCT_SIZE_RANGE` 时 Primer3 按普通 PCR 的绝对窗口在 720 bp 骨架中段选点，三个候选全在两端窗口外；现默认收窄为 `retained - 两窗口` 到 `retained` 并回显实际范围。另记一处易错点：binding 的 `COORDS` 是 `[position, length]`，但**左侧是 5' 端、右侧是 3' 端**（两条 oracle 写进测试）。消融按父方案做三处（去旋转/去 split/去右端转换），主 oracle 为保留骨架上全部非空区间的穷举比对；fixture 从父方案 41 bp 换成 80 bp（41 bp 上任何删除都留不下 40 bp 骨架，计数不可直接对比）。门禁实测：后端 **1412 passed / 1 skipped / 34 deselected**（183.23 s，exit 0）、ruff exit 0、新增 47 项测试（几何 24 + 服务与 HTTP 23）。**本轮无前端改动**，UI 未开提交入口。恢复准入的三条路与推荐方案写在验证记录里。
> 此前 2026-10-05（轮次 10），**P2-j 注释修订号纳入查询身份已实施**（`annotation-revision-query-identity-verification.md`）：P2-h 的目录响应带了 `annotation_revision` 但 P2-i 的页面从未消费它，`useGenomeFeatures` 的查询身份里没有 revision，于是**类型下拉来自修订 A、表格行来自修订 B** 这种两个快照并排的情形会安静地给出错误筛选结果。现由 `useGenomeFeatures` 的 `revision` 参数入身份（**不发往服务端**，服务无此参数，只用于区分客户端缓存），页面上把目录调用上移到 features 之前以取到 revision；repeat 轨道不共用 reference 的 revision（不同 store、各有 generation，混用会让一个轨道的发布作废另一个轨道的缓存）。**核实并撤回了一个误判**：原以为 `useUploadGenomeSupportingFiles` 漏失效类型目录，实际它失效 `genomeDetail`=`["genomes", id]` 前缀，本就覆盖 feature-types。测试验证力问题一并登记：第一版按"请求数增加"断言，把 `revision` 置 null 照样通过（catalog 自身重取即增加了计数），改为只统计 `/features?` 端点并断言渲染结果（窗口共 1,200 → 999 条），置 null 后如期失败。门禁实测：前端 62 files / 474 tests / lint exit 0 / build exit 0 / 体积增量 +670 B（限 15360 B）/ `sync-web-assets` 34 assets；本轮无后端 diff。P2 剩余的密集模型冷/热性能测量仍未做。
> 此前 2026-10-05（轮次 9），**P1 删除入口与删除-设计并发保护已实施**（`genome-library-delete-concurrency-verification.md`）：修掉 `delete_genome`「先删载荷、再清元数据」且无任何检查的竞态——后台任务（索引/特异性扫描/注释发布）此刻可能在读即将消失的字节。新增 `primer3/web/genome/references.py` 读者引用注册表（读者 `finally` 释放、删除排他窗口、检查与删除同窗口、删除窗口打开时新读者快速失败）与 409 `resource_busy`（`details.job_ids` 点名阻塞任务）；挂载点是**执行器 `_worker_loop` 本身**而非逐个服务，故所有带 `genome_id` 的后台任务自动受保护；计数纯内存不持久化，重启不会变成永久占用。前端删除入口走二次确认，**当前选中的模板不给入口**（正被使用、必然 409），能力由 `onDeleteGenome` prop 注入使面板不依赖 QueryClient。门禁实测：后端 1365 passed / 1 skipped / ruff exit 0 / 版本同步 exit 0；前端 61 files / 469 tests / lint exit 0 / build exit 0 / 体积增量 +683 B（限 15360 B）/ `sync-web-assets` 34 assets。破坏既有测试之处已登记：新增按钮使 14 处 `/Template \d/` 选择器不再唯一，改为 `/^Template/`。未做：服务端分页（10/1000/10000 基准）、参考安装刷新恢复、真实浏览器验收、并发压测。
> 此前 2026-10-05（轮次 8），**P3 虚拟酶切与克隆检查已实施**（`cloning-digest-p3-verification.md`）：新增 `GET /cloning/enzymes` 与 `POST /cloning/digest`、前端「克隆检查」页与侧边栏入口，酶库为 Biopython 1.88（`cloning` extra，同时写入 `requirements.txt`，缺库时端点返回 `available:false` 而非空结果）。实现上的三个要点：切点**不**取自 `Bio.Restriction.search()`（它返回切点+1 且不报链向），而由 `fst5` 元数据推导后与 `catalyse()` 的片段边界交叉校验，不一致即隐藏坐标；`cut_twice` 是方法不是属性，库中 334 个酶 `fst5/fst3` 为 `None`，两者都必须报能力状态；线性/环状片段数学自研纯 Python，装不装酶库都有测试覆盖。偏离父方案一处：端点为同步而非 JobExecutor（实测全库 1088 酶 P95 233.7 ms，亚秒操作不值得引入排队/取消/恢复），已在验证记录登记。门禁实测：后端 1355 passed / 1 skipped / ruff exit 0 / 版本同步 exit 0；前端 60 files / 465 tests / lint exit 0 / build exit 0 / bundle 预算 OK（新增 lazy chunk 3,125 B gzip，总增量 +21,590 B 已按流程重新基线）/ `sync-web-assets` 后 34 assets、`dist==web_assets`。未验证：真实浏览器验收、多酶容量、模板来源端到端、环状跨界位点。
> 此前 2026-10-03（轮次 7），五件事：① **基因组浏览器真实浏览器验收已完成**（`genome-browser-acceptance-verification.md`）——真实 Chromium + 真实后端 + 真实上传注释，20 项全部通过、0 控制台错误（四档宽度 375/768/1440/1920、深浅主题、键盘 Enter/Esc、模型选中、100→200 % 缩放、导出 SVG 并在浏览器中打开、密集窗口两页分页与跨页身份提示与恢复），边界是本机 `pids.max=1024` 下 Chromium 只能单进程启动，且模型选择的一次点击为派发事件。② **P2-f 重复轨道分页复核与修正**（`genome-repeat-pagination-verification.md`）——该切片由另一方在基线提交前 6 分钟写入工作树、被 `git add -A` 一并入库，带进 3 个红测试；本轮修掉 2 个真实缺陷（翻页控件整行卸载、下一页目标页号取自在途不可知的响应页，末页从慢响应出发不可达）与 1 个错误预期，并更正 P2-d 记录里“末页提示消失”的不实描述。③ **P2-g 每页条数**（`genome-page-size-verification.md`）——参考注释与 TE 轨道共用一个每页条数（100/250/500，封顶为服务端上限），改尺寸回到第 1 页；控件位置被真实浏览器抓出一个缺陷（仅有 TE 注释的窗口里不可达）并修正。④ **P2-h 注释类型目录接口**（`genome-feature-type-catalog-verification.md`）——`GET /genomes/{id}/feature-types` 返回整个 seqid/track 的类型计数（不是窗口统计），计数是发布那一遍分区分发的副产物，接口不读任何注释记录（旧 store 直接报 `available:false`，不扫描凑数）；7 项接口测试含“禁止扫描”强制桩，后端 1321 passed / ruff exit 0，前端未改动。⑤ **P2-i 类型筛选**（`genome-feature-type-filter-verification.md`）——下拉选项来自目录、改类型回到第 1 页、目录不可用时不编造类型；**真实浏览器抓出后端缺陷：`?type=gene` 一直被忽略（只有 orf/bed/gff/cds 四个格式选择器生效），chip 会写“仅显示 gene”却返回全部 670 条**，已修为按记录 type 匹配（格式选择器语义保留），6 项后端测试 + 3 项前端装配 + 浏览器 4 项全绿。门禁实测：后端 1327 passed / 1 skipped / ruff exit 0；前端 59 files / 456 tests / lint exit 0 / build exit 0 / `sync-web-assets` 后 `dist` 与 `web_assets` 无差异。
> 此前 2026-10-03，登记浏览器 P2-e（`genome-annotation-selection-verification.md`）：窗口注释翻页时所选基因模型的 ID 跨页保留，新页仍含它则继续高亮、不含则显式提示「所选注释不在当前页」，总页数为 1 时不提示，可一键撤回。门禁实测：前端 56 files / 445 tests / lint exit 0 / build exit 0 / `sync-web-assets` 后 `dist` 与 `web_assets` 无差异。修正一处此前的表述：引物行选中态实测与注释分页无关，翻页丢的是作为参照系的模型身份。
> 此前 2026-10-02：登记 P1 缺陷修复与配置契约收口（`p1-corrections-2026-10-02.md`）：5 项 P1 + 4 项 P2，均先有失败测试再修。门禁实测：后端 1269 passed / ruff exit 0、前端 49 files 360 tests / lint exit 0 / build exit 0 / `sync-web-assets` 后 `dist` 与 `web_assets` 无差异。该轮同时记录三项**复核后撤回**的判断（`SpecificityNote` 的 `data-specificity-note="clear"`、`PromoterDesignResult` 坐标字段类型、`plan.md` 数字漂移）——均经验证不构成缺陷，未改动。
> 此前 2026-09-29：登记异步基因组 finalize 与 `get_genome_dir` 读写语义分离（`async-genome-upload-2026-09-29.md`）；该轮门禁已由收尾复核实测：后端 1225 passed / ruff exit 0、前端 47 files 347 tests / lint exit 0 / build exit 0（并修掉 `PrimerDesignPage.jsx` 该轮引入的 1 条 `react-hooks/exhaustive-deps` warning）。同日登记设计稿 `genome-upload-annotation-region-2026-09-29.md`（上传/解压优化、CDS/protein 注释、三区间输入），状态为待确认、未实施。
> 此前 2026-09-26：按复核结果回写 plan §7/§11、BLAST-only 记录与 remaining-gaps 状态；确认 GitHub Actions 自 2026-09-25T16:20Z 起因账户计费拦截，v3.8.4/v3.8.5 便携包与 GitHub Release 未产出（最新 release 为 v3.8.3）；3.8.5 发布记录已登记（全站下拉统一、下拉键盘导航修复、侧边栏默认折叠）。既有批次的历史验证结果未重新全量核验。
> 状态口径：`参考` 当前有效；`已实施` 已落地并有验证记录；`历史` 保留为证据，不指导施工；
> `已被取代` 由其它文档接替；`开放` 仍有未完成事项。

## 本轮扩展

| 文档 | 状态 | 说明 |
|---|---|---|
| [基因组扩展与消融设计](optimization/genome-extension-ablation-2026-10-02.md) | 方案设计完成；实施大部分落地，剩余项见各切片记录 | v2 明确模板库、浏览器、酶切、环状向外扩增、合成优化契约及验收；P1/P2/P3/P5 已实施（P4 仅几何层、生产准入未开放） |
| [依赖与环状映射消融结果](optimization/extension-dependency-ablation-2026-10-02.json) | 隔离实测 | Biopython 选定/全库扫描、DnaChisel 逐约束增量、2697 个环状区间；未接入生产 |
| [依赖消融脚本](optimization/extension-dependency-ablation.py) | 复现实验 | 在隔离环境运行，不导入主程序、不改变项目依赖 |
| [区间消融原始结果](optimization/region-ablation-2026-10-02.json) | 验证记录 | 机器、版本、数据指纹、各组 P50/P95 和产物区间 |
| [模板库 P1-a 验证](optimization/genome-library-selection-verification.md) | 源码与回归完成；完整浏览器验收开放 | 常驻列表、搜索/来源/分页、第六项可达、GET 取消；已补验真实页面基本控件和产物一致；浏览器会话已清理 |
| [浏览器 P2-a 结合区验证](optimization/genome-browser-binding-verification.md) | 已实施；真实详情验收开放 | 缺失侧不伪造 chr1:1–1，单侧/双侧/合法零起点回归；53 files / 422 tests；限制构建线程后打包通过 |
| [浏览器 P2-b 模型与 SVG 验证](optimization/genome-model-completeness-verification.md) | 已实施；分页/性能/真实详情仍开放 | 恢复第13项后结构、XMLNS正确声明；53 files / 429 tests；性能成本如实记录 |
| [模型完整性受控消融](optimization/genome-model-ablation.json) | 原始结果 | 13/166模型，n=7，旧新DOM与P50/P95；不是提速结论 |
| [模型完整性实验源](optimization/genome-model-ablation.test.jsx) | 隔离实验 | 实际React组件单变量对照，仅在临时前端测试路径执行，不进入生产 |
| [浏览器 P2-c 注释快照验证](optimization/genome-annotation-snapshot-verification.md) | 已实施；分页 UI 已由 P2-d 接续；模型选择协作见 P2-e；真实浏览器仍开放 | 移除跨窗口占位数据，阻止旧染色体注释串图；54 files / 436 tests |
| [浏览器 P2-d 注释分页验证](optimization/genome-feature-pagination-verification.md) | 已实施；跨页模型选择已由 P2-e 接续；重复轨道分页/真实浏览器仍开放 | 服务端口径计数、本页主记录=items−祖先、可达末页、未解析父记录具名；55 files / 440 tests |
| [浏览器 P2-e 跨页模型选择验证](optimization/genome-annotation-selection-verification.md) | 已实施 | 所选模型身份跨页保留、不在本页时具名提示、1 页无提示、可撤回；56 files / 445 tests；并纠正「引物对定位随翻页丢失」的表述 |
| [浏览器 P2-f 重复轨道分页复核](optimization/genome-repeat-pagination-verification.md) | 已实施；已随轮次 7 修正 | TE 轨道按服务端 total/total_pages 分页；修掉“控件随数据卸载 + 下一页目标取自在途响应页”两个缺陷；1 个错误预期与 1 条过期文案；57 files / 449 tests |
| [基因组浏览器真实浏览器验收](optimization/genome-browser-acceptance-verification.md) | 已执行（受限浏览器） | 真实 Chromium + 真实后端：20/20 通过、0 控制台错误；四档宽度、深浅主题、键盘、缩放、SVG 打开、密集分页与跨页身份；边界为本机 pids.max=1024 |
| [浏览器 P2-g 每页条数验证](optimization/genome-page-size-verification.md) | 已实施；浏览器已复核 | 参考注释与 TE 轨道共用一个每页条数（100/250/500，服务端上限）；改尺寸回到第 1 页；控件在仅有 TE 的窗口也可达（浏览器抓到的缺陷）；58 files / 453 tests |
| [浏览器 P2-h 类型目录接口验证](optimization/genome-feature-type-catalog-verification.md) | 已实施；前端筛选控件已接入 | `GET /genomes/{id}/feature-types` 返回整个 seqid/track 的类型计数（不是窗口统计），计数由发布那一遍分区分发附带，读取不碰注释记录；旧 store 报 `available:false` 而不扫描；后端 1321 passed |
| [浏览器 P2-i 类型筛选验证](optimization/genome-feature-type-filter-verification.md) | 已实施；浏览器已复核 | 下拉选项来自目录；改类型回到第 1 页；**修掉后端 `type` 对普通注释类型形同虚设的缺陷**（浏览器抓出，chip 说仅 gene 却返回全部）；59 files / 456 tests + 后端 1327 passed |
| [浏览器验收（克隆+合成）](optimization/browser-acceptance-cloning-synthesis-2026-10-05.md) | 两页通过；2 处缺陷已修 1 处待修 | 克隆页三类突出端逐个核对正确；修复「目标函数原始分 0」被读作失败（实际是最好结果）；overhang 符号文案未修；删除入口与 P2-j 因库为空未验 |
| [P2 密集模型性能](optimization/genome-dense-model-performance-verification.md) | 测量完成；未改生产代码 | 基因×模型配对拟合指数 1.80（二次）；10⁵ 外推约 61 秒故未实测；480 模型首屏 401 ms / 热 P50 249 ms；前端 66 files / 498 tests |
| [P1 参考安装刷新恢复](optimization/genome-reference-install-recovery-verification.md) | 已实施；浏览器验收未做 | 任务 id 持久化 + 挂载恢复 + 交付后删除；顺带修掉 `job.error` 对象作为 React child 导致的崩溃；前端 65 files / 494 tests |
| [P1 库规模基准](optimization/genome-library-scale-benchmark-verification.md) | 测量完成；未改生产代码 | 10/1000/10000 三档冷热实测；10,000 行热 P95 1,380 ms / 5.48 MB payload → 服务端分页有依据，1,000 行不需要；DOM 侧每页硬上限 50 行、无瓶颈；后端 8 + 前端 8 项测试 |
| [P5 密码子与合成优化](optimization/synthesis-optimization-p5-verification.md) | 已实施（后端 + 页面 + 导航），随 3.9.0 发布；浏览器验收部分完成 | 异步任务 + 四阶段进度；每步独立复核（Biopython 重译/重搜酶位点/自扫同聚物），不采信优化器自述；约束为声明式白名单无逃逸口；`objective_score_raw` 附注非 CAI 非表达概率；表 SHA256 锁定；60 次运行蛋白恒等率 100% 零残留违规；后端 1455 passed / 前端 63 files 482 tests |
| [P4 向外扩增（环状）](optimization/outward-amplification-p4-verification.md) | 几何层已实施并消融验证；**生产准入未开放**（引擎位置约束不可用，父方案停止条件已触发） | `circular.py` 纯坐标变换 + 穷举 oracle；a==b 与 start+L 判为歧义；跨原点产物两段；left COORDS 是 5' 端、right 是 3' 端（双 oracle）；`position_constraint_enforced: false` 如实报告窗口为设计后施加；默认收窄 `PRIMER_PRODUCT_SIZE_RANGE` 使两端贴边；后端 1412 passed / 新增 47 项测试 |
| [P3 虚拟酶切与克隆检查](optimization/cloning-digest-p3-verification.md) | 已实施；真实浏览器验收开放 | 切点由酶元数据推导并与 `catalyse` 交叉校验；拓扑数学自研（环状 0/1/n 切）；Type IIS / 未表征 / 含 N 模板都是能力状态而非假通过；`cloning` extra（Biopython 1.88），缺库时报 unavailable；同步端点（偏离父方案的 job 化，已登记）；后端 1355 passed / 前端 60 files 465 tests |

## 入口

| 文档 | 状态 | 说明 |
|---|---|---|
| [../README.md](../README.md) | 参考 | 安装、配置、API、开发与发布入口 |
| [../plan.md](../plan.md) | 开放 | 第二轮 Batch A/B/C/D 已实施；§10 复核已执行（含区域序列化缺陷修复），§11 完整发布门禁已随 3.8.5 通过；开放项为 §7 环境验收（Docker/真实浏览器/压测/长驻）与 GitHub Actions 计费阻塞 |
| [../AGENTS.md](../AGENTS.md) | 参考 | Agent/贡献者协作约定与门禁命令 |

## 架构与参考

| 文档 | 状态 | 说明 |
|---|---|---|
| [project-architecture.md](project-architecture.md) | 参考 | 目录职责、FASTA 索引、BLAST/Bowtie 流程 |
| [architecture/overview.md](architecture/overview.md) | 参考 | 总体架构 |
| [architecture/backend.md](architecture/backend.md) | 参考 | 后端分层 |
| [architecture/frontend.md](architecture/frontend.md) | 参考 | 前端结构 |
| [api/openapi.md](api/openapi.md) | 参考 | REST API 摘要 |
| [api/backend-reference.md](api/backend-reference.md) | 参考 | 后端函数 / v1 端点 / Pydantic 模型 / Settings 参考（AST 生成，逐条 `file:line` 来源）；由 `scripts/docgen_backend_reference.py` 刷新 |
| [bowtie-primer-specificity.md](bowtie-primer-specificity.md) | 参考 | Bowtie 打分规则的文献与案例依据 |
| [repository-cleanup.md](repository-cleanup.md) | 历史 | 2026-09 仓库清理记录 |

## 操作与用户指南

| 文档 | 状态 | 说明 |
|---|---|---|
| [operations/development.md](operations/development.md) | 参考 | 开发环境、配置优先级与测试命令 |
| [operations/ci-cd.md](operations/ci-cd.md) | 参考 | GitHub Actions 与 CNB 流水线 |
| [operations/packaging.md](operations/packaging.md) | 参考 | Docker 与便携包 |
| [operations/large-files.md](operations/large-files.md) | 参考 | 大文件上传与索引 |
| [operations/capacity-and-runtime.md](operations/capacity-and-runtime.md) | 参考 | 单进程约束、并发上限、thermo 锁、磁盘/内存预算与资源经验值 |
| [operations/release-readiness.md](operations/release-readiness.md) | 参考 | 发布门禁与清单 |
| [user-guide/primer-design.md](user-guide/primer-design.md) | 参考 | 引物设计操作 |
| [user-guide/genome-promoter.md](user-guide/genome-promoter.md) | 参考 | 基因组与启动子 |

## 优化文档（`docs/optimization/`）

| 文档 | 状态 | 说明 |
|---|---|---|
| [p1-corrections-2026-10-02.md](optimization/p1-corrections-2026-10-02.md) | 已实施 | 5 项 P1（特异性别名绕过长度上限、批量设计值类型崩溃、本地筛查命中数恒 0 与 `not_screened` 误显、`.env` 数据目录被覆盖、`.env.example` 空值遮蔽 legacy alias）+ 4 项 P2（启动脚本压过 `PRIMER_WEB_HOST`、systemd 干净克隆启动失败、负数输入致槽位错位、分片失败文案虚假承诺）。门禁实测：后端 1269 passed / ruff exit 0、前端 49 files 360 tests / lint exit 0 / build exit 0 |
| [2026-09-17-batch-a-verification.md](optimization/2026-09-17-batch-a-verification.md) | 已实施 | 第二轮 CORS / 空目录配置修复：527 passed，3 skipped；真实浏览器未验证 |
| [2026-09-17-batch-b-verification.md](optimization/2026-09-17-batch-b-verification.md) | 已实施 | 第二轮 413 CORS / 导出公式转义 / 请求长度上限：554 passed，3 skipped |
| [2026-09-17-batch-c-verification.md](optimization/2026-09-17-batch-c-verification.md) | 已实施 | 第二轮 保留策略 / 目录权限 / Cookie 与日志 / Compose 加固：576 passed，3 skipped；容器未验证 |
| [2026-09-17-batch-d-gapped-verification.md](optimization/2026-09-17-batch-d-gapped-verification.md) | 已实施 | 第二轮 BLAST/gapped 判据与“以 BLAST 为准”裁决；B1 期望值已更新，真实 Bowtie 1.3.1 与 BLAST+ 2.17.0+ 复测通过 |
| [2026-09-24-blast-only-specificity-scoring.md](optimization/2026-09-24-blast-only-specificity-scoring.md) | 已实施；静态检查、定向测试与真实引擎运行均已接续验证（2026-09-26 更新） | 特异性计分统一由全基因组 BLAST 驱动；Bowtie 与模板内筛查保留为证据，不参与计分 |
| [2026-09-25-upload-index-readability.md](optimization/2026-09-25-upload-index-readability.md) | 已实施，定向验证通过；发布门禁未完成 | 4 MiB 分片、取消清理、BLAST 索引按需策略及页面字体可读性 |
| [2026-09-25-workspace-revalidation.md](optimization/2026-09-25-workspace-revalidation.md) | 已执行 | plan §10 复核：隔离检出 600 passed + 工作区合并 606 passed、真实引擎基准 15 passed、浏览器验收与进程内边界检查；修复设计区域序列化缺陷；Docker/跨源浏览器/429 实压仍未验证 |
| [2026-09-25-release-3.8.0.md](optimization/2026-09-25-release-3.8.0.md) | 已发布 | v3.8.0 发布门禁（606 passed）、提交/标签已推送 origin、本机 loopback:8080 重新部署通过；Docker 镜像与 GitHub Release 便携包未验证 |
| [2026-09-25-release-3.8.1.md](optimization/2026-09-25-release-3.8.1.md) | 已发布 | 甲基化后端测试 22 项补齐 + 侧边栏「历史记录」归档入口；门禁 628 passed / 前端 189 tests；MSP 严格匹配与低复杂度模板性能限制已如实记录 |
| [2026-09-25-release-3.8.2.md](optimization/2026-09-25-release-3.8.2.md) | 已发布 | 改名 D509引物设计平台、下拉框单一风格（18 个 select 实测唯一风格）、基因区默认展开+分页、特异性报告数量告警改为按返回候选判定；门禁 628 passed / 前端 192 tests |
| [2026-09-25-release-3.8.3.md](optimization/2026-09-25-release-3.8.3.md) | 已发布 | 候选卡片默认折叠（只留模板证据+关键热力学）、下拉字体钉死 15px（修「图谱窗口」10px 根因）、截断证据在可判定非特异时给出 fail 裁决；门禁 628 passed / 前端 194 tests；候选列表合并方案待所有者确认 |
| [2026-09-25-release-3.8.4.md](optimization/2026-09-25-release-3.8.4.md) | 已发布（本地） | 方案 B：基因窗口主图绘制全部候选（选中高亮、可点击切换、整行命中区），移除图谱下方候选列表；门禁 628 passed / 前端 193 tests；GitHub 便携包未产出（CI 计费阻塞） |
| [2026-09-25-release-3.8.5.md](optimization/2026-09-25-release-3.8.5.md) | 已发布（本地） | 全站下拉统一为共享 listbox（含 `aria-activedescendant` / 方向键 / Enter 键盘导航修复）、侧边栏默认折叠；门禁 628 passed / 前端 201 tests；GitHub Actions 因计费未运行（便携包/Release 未产出） |
| [audit-2026-09-26/00-summary.md](optimization/audit-2026-09-26/00-summary.md) | 已执行；Wave 2/3 修复已实施并通过门禁 | 第一轮审计（Wave 1，5 个只读子 Agent：后端/前端/特异性/基线/UI），基线 `e203250`；含 5 份 reports 与 10 份 briefs。目录此前漏登记，2026-09-26 补登 |
| [genome-upload-fixes-2026-09-27.md](optimization/genome-upload-fixes-2026-09-27.md) | 已修复；全量门禁通过（1196 passed / ruff 0 / 前端 332 passed），服务已重启并端到端验证；未提交 | 基因组上传"失败"诊断与修复：FASTA 校验器 9.9 MiB/s → 538 MiB/s（4 GiB 校验 423 s → ~8 s，差分等价 8 万例 0 分歧）、分片断连不再 500、前端瞬时失败不再作废整个上传；含证据链与被否掉的假设 |
| [upload-limits-and-bgzf-2026-09-27.md](optimization/upload-limits-and-bgzf-2026-09-27.md) | 已实施；全量门禁通过（817 passed / ruff 0 / 前端 323 passed / lint 0 / build 0），未提交 | 上传上限调高至 8 GiB（三层对齐）并新增 BGZF（`.bgz`/`.bgzf`）支持：原地随机访问（不展开整份文件）、解压炸弹双上限（四条路径）、外部比对工具按需落纯 FASTA；含对抗验证（后端 8/10、前端 12/12，0 断言放宽）与验证反哺收口（S1 静默数据损坏、nginx 500m 挡 8 GiB、前端同类乱码 bug） |
| [wave2-fixes-2026-09-27.md](optimization/wave2-fixes-2026-09-27.md) | 已实施；全量门禁通过（763 passed / ruff 0 / 前端 288 passed / lint 0 / build 0），未提交 | Wave 2 的 2 条 P1 + 11 条 P2 修复，含验证反哺的第 3 轮收口（1 个真回归、1 处新行为、4 项过度修复、6 条下游缺口全部处理）；0 断言被放宽；含行为变更、已知遗留与回滚单元 |
| [async-genome-upload-2026-09-29.md](optimization/async-genome-upload-2026-09-29.md) | 已实施；全量门禁通过（1225 passed / ruff 0 / 前端 347 passed / lint 0 / build 0）、live smoke 通过；未提交 | `/uploads/{id}/complete` 改为 202 + 单个 finalize+index 后台作业（幂等去重、已发布恢复、finalize 与索引之间的取消检查点、错误码前缀进 `job.error`），`get_genome_dir` 读写语义分离（读路径不再制造空目录，19 处调用点逐点分类）；含服务实测、用户数据现状与遗留风险 |
| [genome-upload-annotation-region-2026-09-29.md](optimization/genome-upload-annotation-region-2026-09-29.md) | **待确认（设计稿，未实施）** | 所有者三项需求的设计方案：上传/解压的 IO 遍数与前端串行分片优化点（含 4 GiB 与 1.19 GiB `.gz` 两条路径的字节流推导）、注释类型缺口定位在前端 `featureKind()` 与缺失的类型筛选器、以及本次发现的**跨页区间语义冲突**（`BatchPage` 把 `100-250` 读成 `[100,350)`，与设计页 `[100,250)` 不一致）；含 5 个待拍板开放点 |
| [wave2-full-repo-review-2026-09-26.md](optimization/wave2-full-repo-review-2026-09-26.md) | 已执行；32 项经独立对抗验证 CONFIRMED（P1×2）、5 项被证伪；**2 条 P1 与 11 条 P2 已修复**（见 wave2-fixes-2026-09-27.md） | 全仓扩展审查：6 个只读分区覆盖 Wave 1 未审的 services/genome/api/schemas/repositories/基础设施 + 前端全部 + `primer3` 核心与构建发布；自评 5 个 P1 仅 2 个成立（空格分隔 BED 静默丢数据、右引物甲基化窗口错位）；含可达性判定与脚本自证偏差分析 |
| [p1-fixes-2026-09-26.md](optimization/p1-fixes-2026-09-26.md) | 已实施；全量门禁通过（670 passed / ruff 0 / vitest 226 / build 0），未提交 | 修复第二轮确认的 5 项 P1（执行器 AB-BA 真死锁、FASTA 行内空白错读、`boundary_protection` 开关失效、strict 坐标漂移、单引物倒挂坐标），含新增 21 条非 legacy 回归测试与 API 行为变更清单 |
| [code-review-ablation-2026-09-26.md](optimization/code-review-ablation-2026-09-26.md) | 已执行；37 项发现经独立对抗验证 CONFIRMED，**5 项 P1 已修复**（见 p1-fixes-2026-09-26.md） | 8 文件 × 5 上下文 arm 的单变量消融审查（`nwafu/DeepSeek-V4.1-Flash`）；3 个验证器 37/37 确认、0 证伪；P1 五项（执行器 AB-BA 真死锁、FASTA 行内空白错读、`boundary_protection` 开关失效、strict 坐标漂移、单引物倒挂坐标） |
| [current-baseline-2026-09-15.md](optimization/current-baseline-2026-09-15.md) | 参考 | 当前 HEAD 的测试、构建与扫描基线 |
| [2026-09-15-audit-execution.md](optimization/2026-09-15-audit-execution.md) | 已实施 | Batch -1 → 3 执行记录与未验证项 |
| [phase-3-verification.md](optimization/phase-3-verification.md) | 已实施 | 2026-09-10 增量实施与验证记录（C01–C08） |
| [phase-3-closeout-plan.md](optimization/phase-3-closeout-plan.md) | 已实施 | 收尾方案，已由验证记录确认 |
| [phase-2-reliability-and-performance.md](optimization/phase-2-reliability-and-performance.md) | 历史 | 第二阶段设计基线，由 phase-3 接续 |
| [phase-2-verification.md](optimization/phase-2-verification.md) | 历史 | 第二阶段验证记录 |
| [pi-agent-optimization-contract.md](optimization/pi-agent-optimization-contract.md) | 历史 | 原始硬约束（第 3 节红线仍有效），已被 phase-2/3 接续 |
| [gene-preview-interaction-spec.md](optimization/gene-preview-interaction-spec.md) | 已被取代 | 交互规格，轨道合并部分由合并轨道设计与 v3.7.2 取代 |
| [gene-preview-merged-tracks-design.md](optimization/gene-preview-merged-tracks-design.md) | 已实施 | 合并轨道设计，随 v3.7.2 发布 |
| [implementation-plan.md](optimization/implementation-plan.md) | 历史 | v3.6.0 整合施工方案 |
| [full-stack-accuracy-plan.md](optimization/full-stack-accuracy-plan.md) | 开放 | B1/B2/B3 证据链；B2 部分覆盖，B3 未建 |
| [parameter-calibration.md](optimization/parameter-calibration.md) | 参考 | 参数校准依据；改动科学参数前必读 |
| [remaining-gaps.md](optimization/remaining-gaps.md) | 开放 | 已核实未完成项（2026-09-26 复核：gapped/samtools/CI 预算门禁已闭环或已由决策关闭；剩余 k-mer 预筛、B3 湿实验、IMA 连接器、BED 坐标回归） |
| [w8-verification.md](optimization/w8-verification.md) | 历史 | 2026-08-29 本机验证记录 |

## 维护规则

1. 新增优化文档必须在文件头部写明 `日期 / 状态 / 基线提交`，并在此索引登记。
2. 方案完成后先写验证文件，再回写方案状态；不要用"尚未实施"覆盖已完成的验证记录。
3. 被取代的文档保留历史证据，标记 `已被取代` 并说明接替文档；不要直接删除。
