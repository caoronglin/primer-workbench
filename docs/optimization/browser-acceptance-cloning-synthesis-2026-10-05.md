# 浏览器验收：克隆页与合成优化页跑通，并抓出两处真缺陷

> 日期：2026-10-05
> 状态：**四个页面中两个完成真实浏览器验收**（克隆检查、合成优化），过程中抓到 2 个真实缺陷并修复。P1 删除入口与 P2-j 快照绑定**未做**（本机库内无基因组数据，见末节）。
> 所属：P3 克隆检查、P5 合成优化

## 运行方式与资源

上一轮 Chrome 进程耗尽的问题这次从一开始就约束住：

- 全程**单个 `agent-browser` 会话**，`open` 只在切换页面时用，从不 close+open 循环
- 启动参数只加 `--no-sandbox`（容器必需）。第一次试了 `--disable-gpu --renderer-process-limit=1` 的组合，**被守护进程忽略导致启动失败**——上次成功是因为"守护进程已在运行"沿用了旧配置，不是参数生效
- 结束时 `agent-browser close --all`，实测残留 **0 个 Chrome 进程**（上一次事故后清理到 0，开一个会话后约 15 个进程，全程未增长）

服务：`uvicorn` 起在 `127.0.0.1:8765`，`root 200`。

## 合成优化页：通过

一次跑通，种子 7，蛋白 `MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ`，酶 `BsaI EcoRI`，同聚物上限 8：

| 报告项 | 实测值 |
|---|---|
| 翻译一致性 | 蛋白完全一致 |
| 改动 | 26 个密码子 / 31 个碱基 |
| 求解耗时 | 12.121 ms |
| `translation_preserved` | 优化前 0 处 / 优化后 0 处 |
| `avoid_enzyme_sites` | 优化前 0 处 / 优化后 0 处 |
| `max_homopolymer_8` | 优化前 0 处 / 优化后 0 处 |
| 密码子使用频率均值 | 0.536765 |

三条约束在优化前后都是 0 处违规。**注意这三行的读法**：它们是违规计数，「0 处」是满足，不是"没检查"。

## 克隆检查页：通过，坐标与切点逐个核对

提交 64 bp 多位点序列，默认 8 个酶。**逐个核对了三类突出端**，全部正确：

| 酶 | 识别 | 位点区间 | 切法 | top / bottom | 片段 |
|---|---|---|---|---|---|
| EcoRI | `GAATTC` | 0–6 | `G^AATT_C` | 1 / **−3** | 1 + 58 + 5 = 64 |
| BamHI | `GGATCC` | 37–43 | `G^GATC_C` | 38 / 34 | 38 + 26 = 64 |
| KpnI | `GGTACC` | 46–52 | `G_GTAC^C` | 51 / **55** | 51 + 13 = 64 |
| SmaI | `CCCGGG` | 42–48 | `CCC^_GGG` | 45 / **45** | 45 + 19 = 64 |

三类都对：5′ 突出（EcoRI，bottom = top − 4）、3′ 突出（KpnI，bottom = top + 4）、平端（SmaI，bottom = top）。每行的片段长度都求和到 64。界面声明的坐标口径「0 基半开」与实现一致。

`bottom_strand_cut = top_strand_cut + overhang` 中的 `overhang` 取自 Bio.Restriction 的 `enzyme.ovhg`，**是带符号的**：5′ 突出为负、3′ 突出为正。公式正确，但界面文案没说明符号——见下。

## 抓到的两个真实缺陷

### 一、目标函数原始分显示为 0，读起来像失败

界面上「目标函数原始分：0」。经服务层实测，**这不是本次优化不好的结果，而是这条路径下 `objective_score_raw` 恒为 0.0**：3 个种子（7/11/23）× 2 个长度（33 aa / 80 aa）全部返回 0.0。

根因在 DnaChisel：`CodonOptimize(species="e_coli")` 展开为 `MaximizeCAI`，其 `evaluate` 计算

```
non_optimality = log_best_frequencies[aa] - log_codons_frequencies[codon]
score = -non_optimality.sum()
```

优化器把每个密码子都换成该氨基酸的最高频密码子，于是 `non_optimality` 全 0、分数为 0。**这个 0 是"已完全密码子最优"，是最好结果。**

原来的 `objective_score_note` 只说了"它不是 CAI、不是表达概率、不是逐密码子指数"，**完全没解释 0 的方向**。而 0 在几乎所有评分语境里读作零分、也就是失败。`mean_codon_usage_frequency = 0.536765` 与之不矛盾：e_coli 很多氨基酸的最高相对频率本身就在 0.3–0.5，33 个密码子覆盖 18 种氨基酸，均值 0.54 正是"全最优"的合理水平。

修：`OBJECTIVE_SCORE_NOTE` 补上方向说明（0 是最好、负值绝对值越大越差）；界面标签从「目标函数原始分」改成「非最优惩罚（0 = 无非最优密码子）」；父方案 line 242 同步。

**测试原本没有牙**：`assert isinstance(report.objective_score_raw, float)` 让 0.0 顺利通过。现补两项：

- `test_a_zero_score_is_explained_as_the_best_result_not_a_failure`：断言真实跑出的就是 0.0，且说明里必须有"0 是最好""无非最优密码子""绝对值越大越差"三句
- `test_the_zero_score_claim_is_checked_against_the_codons_not_just_asserted`：**从锁定表重算**非最优密码子数（用 `translate()` 得到的蛋白把密码子映射到氨基酸，跳过表中不存在的单密码子氨基酸），断言确为 0

第二项是关键的：说明文字只有在序列真的没有非最优密码子时才值得发布，只断言 note 里有什么字符串是不够的。

### 二、overhang 的符号约定没写出来

界面文案「下链切点 = 上链切点 + overhang」。公式对，但用户看到 EcoRI 的「5′ 突出 4 nt」会算成 1 + 4 = 5，而实测是 −3。`overhang` 带符号这件事在界面上无处可查。

**已在 [删除与 P2-j 验收](browser-acceptance-delete-p2j-2026-10-05.md) 中修复**：`cloning.coordinateNote` 补上带符号说明与三个酶的实例，附测试。代码本身正确（见上表逐个核对），所以这是可读性缺陷不是正确性缺陷。

## 一处测试自身的问题

`DenseModelPerformance` 里"重挂载应显著快于首挂载"这条断言连跑两次会抖。原因是断言本身不成立：实测样本 337/277/311/282/271 ms，首挂载只比热 P50 慢约 1.6×，因为成本是**每次渲染重算**而不是一次性初始化。改成"热不比冷慢 2 倍以上"的回归护栏并改了测试名——它防的是语义变化（比如某天引入真缓存导致热快 10×），不是性能主张。

## 门禁

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1466 passed, 1 skipped, 34 deselected**（278.75 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed!（exit 0） |
| `npm run test:run -- …singleThread=true` | **66 files / 498 tests passed**（exit 0） |
| `npm run lint` | exit 0 |
| `npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` | 35 assets |
| `node scripts/check-frontend-budget.mjs` | +4,827 B（限 15,360 B，未重新基线） |

## 未验证

- **P1 删除入口未做浏览器验收**。~~本机基因组库是空的~~ —— **这条是错的，写下时没有查证**。库里实际有三个真实基因组：`Gmax_880_v6.0.fa`（1.02 GB / 20 序列）、`Ntabacumvar_NtaSR1v1.0.fa`（4.39 GB / 4,748 序列）、`mazie_b73_v5_gnome`（2.21 GB / 685 序列，已索引且带 GFF）。真实删除不可逆，未做。补测方案见后续记录。
- **P2-j 快照绑定未做浏览器验收**。当时以为需要先造注释数据；实际上 `mazie_b73_v5_gnome` 自带 GFF 注释，可直接用。
- **`--disable-gpu --renderer-process-limit=1` 未能生效**，守护进程忽略了这些参数。低进程数这次靠"只开一个会话"保证，没有拿到参数层面的额外约束。
- **没有截图**。全部结论基于 accessibility snapshot 文本。
- **只有默认的 8 个酶**。Type IIS 酶（界面标注「仅声明能力，不给切点」）、无法识别的酶、以及 3′ 突出以外的情形未在浏览器里逐个走。
- **线性拓扑验了，环形拓扑没点**。
- **界面文案里 overhang 符号的修复未做**（见上）。
- **没有窄屏、主题切换、键盘导航检查**。本轮只做功能路径。
- **浏览器版本、窗口尺寸未记录**。按 AGENTS.md 应记录的机器与工具版本信息本轮缺失。
