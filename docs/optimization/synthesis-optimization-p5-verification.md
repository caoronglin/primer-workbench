# P5 密码子与合成优化：后端与页面已实施

> 日期：2026-10-05
> 状态：**已实施**（后端 + 前端页面 + 导航入口），随 3.9.0 发布。60 次运行蛋白恒等率 100%、零残留违规。**浏览器验收只完成了一部分**（首页与导航已核实，合成页交互未走完），详见「浏览器验收」一节。
> 基线提交：`68736f6`（P4 向外扩增几何层）
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §E line 234

## 做了什么

两种输入，因为它们是不同的请求：蛋白需要反向翻译（所以 seed 和表版本是答案的一部分），CDS 已经存在、只是被改写。

`POST /api/v1/synthesis/optimize` 是**异步任务**（父方案要求复用 jobs）。长 CDS 带同聚物限制能跑几十秒，同步请求会让一个 worker 整个占住且无法取消。执行过程中上报四个阶段：基线 DNA → 解析约束 → 优化 → 独立复核。

执行顺序按父方案 line 240 固定，**每一步都由没跑过优化器的代码重新检查**：

| 步骤 | 独立复核用什么 |
|---|---|
| 翻译保持 | Biopython `Seq.translate` 重新翻译，逐残基比较 |
| 酶位点回避 | `Bio.Restriction` 重新搜索（不是 DnaChisel 的 `EnzymeSitePattern`） |
| 同聚物限制 | 自己扫最长同串 |
| 禁用模式 | 自己做子串扫描 |

同一条序列既由 DnaChisel 写、又由 DnaChisel 说"我的约束过了"，那不叫证据。

## 三个实测发现（都是先错了才对的）

**`reverse_translate` 默认不随机。** 签名是 `reverse_translate(protein, randomize_codons=False, table='Standard')`，默认返回每个氨基酸表里的第一个密码子。我最初没传这个开关，于是 seed 1 和 seed 2 给出**逐碱基相同**的基线——而"不同 seed 给出不同基线"这条测试当时是失败的，正好暴露了它。现在显式传 `randomize_codons=True`。

**seed 要喂给 numpy，不是 `random`。** 反向翻译走 `np.random.randint`，`random.seed()` 完全不生效。`synthesis` extra 因此必须声明 numpy，否则调用方填的 seed 会被记进报告却控制不了任何东西。已写成依赖契约测试。

**`EnzymeSitePattern` 和 `HomopolymerPattern` 不是 specification。** 直接塞进 constraints 会炸：`'EnzymeSitePattern' object has no attribute 'initialized_on_problem'`，整个任务挂掉。它们是模式类，要先用 `.all_variants()` 展开成具体 DNA 串再包成 `AvoidPattern`。

## 测试的验证力：第一版是废的

第一版 31 项测试里有一句 `assert status.satisfied_after == (translate(...) == ...)`。我试着把服务里的复核换成硬编码 `True`（即采信优化器），**31 项全过**。原因是真实运行下"诚实答案"和"假定答案"恰好一致，断言两边都成立。

改成注入一个**会说谎的求解器**（`SynthesisService(engine_loader=...)`），让它返回破坏蛋白、留下 `GAATTC`、留下 14 个 A、留下 `GAGACC` 的序列，然后断言报告如实报失败：5 项说谎测试。再把复核换回硬编码 `True`，这 5 项如期失败。

这是本轮唯一一处"测试全绿但什么都没测"的记录。

## 评分口径

`objective_score_raw` 是 DnaChisel `CodonOptimize` 的原始值，报告里附 `objective_score_note` 写明它**不是 CAI、不是表达概率、不是逐密码子指数**，只用于同一张表、同一组约束下的横向比较。后续浏览器验收发现它计的是**非最优惩罚**：0 是最好结果（优化后无非最优密码子），不是零分；该说明与界面标签已据此改写，见 [浏览器验收](browser-acceptance-cloning-synthesis-2026-10-05.md)。

`mean_codon_usage_frequency` 是锁定表里所用密码子的相对频率均值。命名和 `interpretation` 字段都点明它**不是 CAI**（CAI 要再除以该氨基酸组内最高频的那个），也不是表达概率。表按 SHA256 锁定进报告（`codon_table_id = dnachisel:e_coli`），换表会换 hash，diff 里看得见。

没有用 `MaximizeCAI`——那需要 CAI 权重表，而 CAI 的定义争议正是父方案 line 242 要避开的地方。

## 验收测量

12 组（3 fixture × 4 约束组合）× 5 seed = 60 次运行，机器为开发容器、Python 3.14、DnaChisel 3.2.16、e_coli 内置表。fixture 指纹：33 aa 手写序列、107 aa 拼接序列、450 aa `random.Random(99)` 固定生成。

| fixture / 约束 | aa | p50 ms | p95 ms | 蛋白恒等 | 平均改动密码子 | 平均 usage | 残留违规 |
|---|---|---|---|---|---|---|---|
| 33aa / 无约束 | 33 | 2.6 | 131.7 | 100% | 22.4 | 0.5368 | 0 |
| 33aa / 仅酶 | 33 | 4.1 | 5.0 | 100% | 22.4 | 0.5368 | 0 |
| 33aa / 同聚物 8 | 33 | 4.8 | 5.4 | 100% | 22.4 | 0.5368 | 0 |
| 33aa / 三项全开 | 33 | 6.1 | 6.9 | 100% | 22.4 | 0.5368 | 0 |
| 107aa / 无约束 | 107 | 7.8 | 8.3 | 100% | 71.6 | 0.5151 | 0 |
| 107aa / 仅酶 | 107 | 11.9 | 12.7 | 100% | 71.6 | 0.5151 | 0 |
| 107aa / 同聚物 8 | 107 | 15.7 | 16.3 | 100% | 70.0 | 0.4881 | 0 |
| 107aa / 三项全开 | 107 | 18.9 | 19.9 | 100% | 70.0 | 0.4881 | 0 |
| 450aa / 无约束 | 450 | 27.6 | 64.6 | 100% | 256.6 | 0.5670 | 0 |
| 450aa / 仅酶 | 450 | 42.2 | 44.9 | 100% | 255.6 | 0.5663 | 0 |
| 450aa / 同聚物 8 | 450 | 50.9 | 53.6 | 100% | 255.8 | 0.5656 | 0 |
| 450aa / 三项全开 | 450 | 62.0 | 68.8 | 100% | 255.0 | 0.5649 | 0 |

几点读法：

- **蛋白恒等率 60/60 = 100%**，这是父方案 line 267 的硬门禁。失败不计入分母——本轮没有失败可排除。
- **残留违规 0/60**。同聚物约束的代价看得见：107aa 从 usage 0.5151 掉到 0.4881，而 450aa 几乎不变（0.5670 → 0.5649），因为长序列本来就有更多替换空间。
- 33aa 无约束的 p95（131.7 ms）远高于 p50（2.6 ms），是 DnaChisel 首次调用的惰性初始化，不是求解本身；同 fixture 后三组 p95 都回落到 5–7 ms。
- 每加一类约束，耗时近似线性上升（450aa：27.6 → 42.2 → 50.9 → 62.0 ms），没有出现某类约束把搜索打爆的情况。

## 门禁实测

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1455 passed, 1 skipped, 34 deselected**（195.89 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed（exit 0） |
| `tests/test_synthesis_optimize.py` | 42 passed |
| `tests/test_dependency_contract.py` | 6 passed |
| `cd frontend && npm run test:run -- …singleThread=true` | **63 files / 482 tests passed**（exit 0） |
| `npm run lint` | exit 0 |
| `npm run build` | exit 0 |
| `node scripts/check-frontend-budget.mjs` | **increment +4,629 B**（限 15,360 B，未重新基线） |
| `node scripts/sync-web-assets.mjs` | 35 assets |

新增依赖：`dnachisel==3.2.16`、`numpy==2.5.3`（`requirements.txt` + `pyproject.toml` 的 `synthesis` extra），`biopython` 复用 `cloning` extra 已有的 pin。

## 前端

`#/synthesis` 独立页面（`SynthesisPage.jsx`），侧边栏「合成优化」在克隆检查之后、任务历史之前。表单：输入类型（蛋白/CDS）、序列、种子、回避的酶、同聚物上限、回避片段。种子字段只对蛋白出现——CDS 不反向翻译，seed 传 `null`。

报告区按父方案 line 242 的要求把每样东西都摊开：蛋白一致性的 Badge（不一致时是 `destructive` 变体而不是绿色）、改动密码子/碱基数、耗时、**每条约束的优化前后违规计数**（不是只给一个对勾）、基线 DNA、优化后 DNA、改动位点表。

三处刻意不做的事：

- 分数那一块**永远带着解释**。`objective_score_raw` 后面紧跟 `objective_score_note`，`mean_codon_usage_frequency` 后面紧跟 `interpretation`。一个 0 到 1 之间的数字裸着放在界面上，读起来就是 CAI。测试断言这两句解释在页面上真的出现了。
- 报告的 `warnings` 渲染成 `role="alert"`。蛋白不一致时后端会写"这条序列不能拿去下单"，那句话必须让人看见。
- 任务失败显示错误原文并**不显示任何结果块**，不留一个空白的结果区假装跑过了。

草稿按 `primer3-synthesis-draft-v1` 持久化。测试用 `cleanup()` + `localStorage.clear()` 隔离——`Select` 是应用自绘的 listbox 而非原生 `<select>`，所以选 CDS 要点开触发器再点选项，这条写进了测试代码。

8 项前端测试，其中三项专门测诚实性：分数解释必须在场、蛋白不一致时不能显示成功、任务失败时不能出现结果块。

## 契约

请求：`input_kind`（`protein`/`cds`）、`sequence`、`genetic_code`（只开放 `standard`）、`seed`（`protein` 必填）、`constraints`、`include_stop_codon`。

约束是**声明式白名单**，没有 `extra_args` 之类的逃逸口——测试直接断言 `SynthesisRequest.model_fields` 的集合就是这六个，`SynthesisConstraints` 就是那三个。长任务里塞调用方提供的可执行逻辑，其攻击面远大于这个功能本身。

显式拒绝而不是猜的输入：蛋白里的 `?`（缺信息，随机补残基会造出一个看起来合理但不是被要求的那一个分子）、内部 stop、长度不是 3 倍数的 CDS（截断会丢掉调用方没打算丢的碱基）、`genetic_code` 非 standard。歧义碱基 `N` 接受但计数并在报告里警告。

`a == b` 式歧义在 P4 已有先例；这里对应的是"蛋白已以 `*` 结尾还要求 `include_stop_codon=False`"，直接拒。

## 浏览器验收（部分完成，中途中断）

用 `agent-browser` 驱动真实 Chrome（`--no-sandbox`，容器内无用户命名空间）。服务以 `create_app()` 工厂起在 `127.0.0.1:8765`。

**已核实**（真实浏览器证据）：

| 项 | 结果 |
|---|---|
| `GET /` | 200，标题「D509引物设计平台」 |
| 版本显示 | **V3.9.0**（与 `pyproject.toml` 一致，说明升版与陈旧元数据问题在真实运行路径上已闭环） |
| 侧边栏条目 | 「克隆检查」「合成优化」「任务历史」均在，均为可点击 button |
| 设计页渲染 | 参考模板 combobox、模板序列 textbox、返回最佳引物对数 spinbutton、任务模式/引物类型 combobox 均正常渲染 |

**未完成**：点进 `#/synthesis` 后的完整交互（填序列 → 运行 → 读报告区）没有走完。原因是 `agent-browser snapshot` 连续返回 `spawn bash EAGAIN` 与 `subprocess scope exited before its bootstrap consumed the launch request`——Chrome 拉起的进程耗尽了本机进程/命名空间配额，连 `echo` 都无法再启动新 shell，会话在资源恢复前中断。

因此**「合成页在真实浏览器里可用」这一句现在还不能写**。已有证据是 63 files / 482 tests 的 jsdom 装配级证据加上上面这张表，两者都不等于真实浏览器验收。

克隆页、删除入口、P2-j 快照绑定三个功能的浏览器验收同样**未做**（本轮之前就未做，状态不变）。

## 未验证

- **浏览器验收未完成**，详见上一节。合成页的交互路径、克隆页、删除入口、P2-j 都还没有真实浏览器证据。
- **没有不可解场景的测试**。没构造出必然无解的约束组合（翻译保持 + 某模式的唯一编码），DnaChisel 的 `NoSolutionError` 路径未跑通、未测。
- **没有超时**。首版不设迭代上限；450 aa 三项全开 68.8 ms 看不出问题，但更长的 CDS（父方案上限 30,000 nt = 10,000 aa）未测，可能线性放大到分钟级。父方案 line 240 的"超时返回原样可追踪状态"未实现。
- **取消未验证**。任务走执行器，`/jobs/{id}/cancel` 存在，但没测优化中的取消行为，也没确认取消后不会留下半成品模板。
- **保存为派生模板未做**。父方案 line 240 的"保存为新派生模板，保留原始数据及父 hash"未实现——目前结果只在任务结果里，没有落成模板。**因此"未完成的序列不覆盖原模板"是平凡成立的**：根本没写盘。
- **只用 protein 输入跑了验收测量**。CDS 路径有单元测试和 HTTP 测试，但没有进入 60 次测量表。
- **非 standard 密码子表未开放也未验证**。DnaChisel 内置多张表，但每张都需要单独锁定与离线验收，本轮一张都没验。
- e_coli 表是 DnaChisel 内置的，SHA256 已记进报告，但**没有与 NCBI 原始数据做过离线比对**。
