# P4 向外扩增：生产约束和独立页面已接入

> 2026-10-16 当前复核：正确四元组已接入生产服务；独立“环状扩增”页位于批量设计下方，提供异步任务。真实引擎窗口、坐标/序列回读、普通与跨原点删除、线性化和 HTTP 已通过。详见[新验证记录](2026-10-16-brand-help-p4-verification.md)。当前浏览器会话不可用，视觉与窄屏运行验收开放。下文为 10 月 5 日历史实验，旧“binding 不支持”归因已被推翻，不作为当前能力结论。

> 日期：2026-10-05
> 状态：**历史记录，已被 2026-10-16 新验证取代**。当时停止条件与错误输入保留于下文，不能沿用为当前阻塞。
> 基线提交：`ce09c14`（P2-j 注释修订号入查询身份）
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §D line 216

## 结论先说

`POST /api/v1/cloning/outward-design` 能跑通真实 Primer3，坐标回读逐碱基一致，跨原点产物正确拆成两段。但**它不满足父方案 line 224 的生产准入条件**，所以没有在 UI 上开提交入口，也没有在导航里挂出。

## 触发停止条件的实测

父方案 line 224 要求先核实引擎的 F/R 位置约束，不支持就停。核实结果（vendored primer3-py 2.3.0 over libprimer3 2.6.1，540 bp 随机 backbone，seed 7）：

| 写法 | 结果 |
|---|---|
| `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST=0,70 ; 470,70` | 引擎直接拒绝：`Illegal SEQUENCE_PRIMER_PAIR_OK_REGION_LIST value: 0,70 ; 470,70` |
| `PRIMER_PAIR_OK_REGION_LIST='0,70 ; 470,70'`（global args） | 接受，**静默无效** |
| `PRIMER_PAIR_OK_REGION_LIST`（seq args，list 形式） | 接受，**静默无效** |
| 不传 | 基准 |

"静默无效"的判据是同一 backbone 在三种截然不同的约束下返回**完全相同**的引物：

```
none                     LEFT=[275, 20] RIGHT=[390, 20]
left0-70/right470-540    LEFT=[275, 20] RIGHT=[390, 20]
left300/right400         LEFT=[275, 20] RIGHT=[390, 20]
```

能力在引擎里是存在的：`read_boulder.c:329` 用 `COMPARE_2_INTERVAL_LIST("SEQUENCE_PRIMER_PAIR_OK_REGION_LIST", &sa->ok_regions)` 解析，`libprimer3.c:3561-3578` 用它过滤左右引物。**约束丢在 binding 的参数编组上**——`SEQUENCE_` 前缀的 tag 被当成 global 写进 boulder，落到标量解析器 `tag_syntax_error`（`read_boulder.c:1059`）；无前缀的那个走 global 参数表里的 `_check_and_adjust_1_interval`（`libprimer3.c:8248`），只校验不约束。

所以我没有做的事：跑完 Primer3 再过滤出窗口内的候选，然后报告"已按你的窗口约束设计"。那正是父方案禁止的"靠设计后静默过滤来伪造强制成功"。

实际做法是**如实报告**：响应用 `position_constraint_enforced: false` 说清楚窗口是设计后施加的，把被窗口否掉的候选原样列进 `rejected_candidates`，并在 `warnings` 里点明"N 对落在窗口外未采纳"。空结果时报的是"没有候选落在你声明的窗口内"，不是"没有引物"。

## 另一处不靠 filter 修正的真实缺陷

即使约束可用，**默认产品尺寸范围也会毁掉向外扩增**。在 720 bp 保留骨架上不设 `PRIMER_PRODUCT_SIZE_RANGE`，Primer3 按自己那套为普通 PCR 定的绝对窗口，返回了三个**都在中段**的候选，三个都落在两端窗口外，`pairs` 为空。原因是它压根不知道这个实验要"两端贴边"。

所以服务在调用方没给范围时，默认收窄为 `retained - forward_window - reverse_window` 到 `retained`（实测 720 bp 骨架、两个 70 bp 窗口 → `580-720`），并把实际用的范围回显在 `product_size_range` 上。这是请求的默认值，不是科学判据，调用方仍可覆盖。

## 端点契约

`POST /api/v1/cloning/outward-design`，请求：环状序列或 `template_id`+`seqid`、`operation`（`delete`/`linearize`）、`start`、`end`（仅 delete）、`forward_window`/`reverse_window`、显式 `forward_tail`/`reverse_tail`、`num_return`、`product_size_range`、`extra_args`。

坐标：全链路 0-based half-open，环上切点规范范围 0..L-1，产物跨原点时 `amplicon_segments` 返回**两段**而不是一个不存在的 start/end 对。5′ tail 只拼进 `oligo`，不进 `annealing_seq`。

歧义输入：`a == b` 的 delete 被拒（`AmbiguousDeletionError` → 422），并指向 `linearize` + 断点；`start + L` 这种写法在模 L 下同样等于 `a == b`，也走这条路径。删除后剩余不足 40 bp 拒收（`MIN_RETAINED_LENGTH`，可用性下限而非科学判据，Primer3 自己的 `PRIMER_MIN_SIZE` 仍决定寡核苷酸长度）。

## 左/右引物坐标语义不同（踩过的坑）

vendored binding 返回的 `COORDS` 是 `[position, length]`，但**两侧含义不一样**，搞错就会得到一个不报错、坐标全错的报告。540 bp backbone 实测：

```
LEFT  COORDS [275, 20]  backbone[275:295] == PRIMER_LEFT_0.SEQUENCE      → 5' 端
RIGHT COORDS [390, 20]  rc(backbone[371:391]) == PRIMER_RIGHT_0.SEQUENCE   → 3' 端
```

左引物半开区间是 `[start, start+length)`，右引物是 `[start-length+1, start+1)`。两条 oracle 都写进了测试和代码注释。

## 端到端证据（真实 Primer3，非 stub）

800 bp 随机环（seed 11），delete `[300,380)`，两个 70 bp 窗口，5′ tail `gctagc`：

```
TRANS   origin 380  deleted 80  retained 720  range 580-720
ENFORCED false  rejected 0
PAIRS   3
COVERS  False  amp 671  retained 720
SEG     [(429, 800), (0, 300)]      ← 跨原点，两段
FWD     backbone 49-69   → 原环 (429, 449)
REV     backbone 700-720 → 原环 (280, 300)
TAIL    GCTAGC  len 26
AMP     len-ok True  seq-ok True     ← 产物按两段读回原环 == backbone 上两引物之间的区间
PRIMERSEQ True True                  ← 左正链 == 原环切片，右反向互补 == 原环切片
```

`covers_whole_backbone=False` 是**正确结果**：前引物从 49 开始而非 0，产物就比骨架短。父方案 line 222 的"不能把整个 K 自动报为 PCR 产物"在这里生效了。

## 消融

`tests/test_circular_mapping.py`（24 项）按父方案 line 232 做三处消融，每处都有反例检出：

- 去掉旋转 → oracle 判别失败
- 去掉 split mapping → oracle 判别失败
- 去掉右端半开转换 → `right_binding_to_half_open(20,10) == (11,21)` vs 朴素 `(10,20)` 不等

主 oracle 是**穷举**：枚举保留骨架上全部非空区间，逐个从原环读回并与骨架切片比对。fixture 从父方案的 41 bp 换成 80 bp（`"AAAACCCCGGGGTTTT" * 5`）——41 bp 上任何删除都留不下 40 bp 的骨架，那个 fixture 在实施里用不了，数字因此不可与父方案的消融计数直接对比。

## 门禁实测

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1412 passed, 1 skipped, 34 deselected**（183.23 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed（exit 0） |
| `tests/test_outward_design.py` | 23 passed |
| `tests/test_circular_mapping.py` | 24 passed |

本轮**无前端改动**：没有新页面、没有新 hook、没有 i18n、没有导航项。前端门禁未重跑（工作树无前端 diff），`web_assets` 无需同步。

## 恢复生产准入需要做什么

修 binding 的 boulder 参数编组，让 `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST` 真正落到 record 段。三条路，按代价排序：

1. 在 `thermoanalysis.pyx` 的 seq args 序列化里，把区间列表类 tag 与标量 tag 分开编码（当前统一按 global 写出）。改的是 vendored 绑定，需要评估对既有设计路径的影响。
2. 绕开 boulder 文本路径，直接调 `p3_add_to_2_interval_array`（`libprimer3.c:900`）填充 `sa->ok_regions`，绕开解析层。引擎侧已有完整的校验与强制逻辑（`libprimer3flex.c:10070-10092`），这条路改动面最小。
3. 改用 `SEQUENCE_INCLUDED_REGION` 分两次设计再拼接——**不推荐**，那改变了结合位点的真实坐标，与父方案 line 222 的"禁用任何近似包围区间"冲突。

推荐 2。做完之后把 `position_constraint_enforced` 翻成 `true`、删掉 `rejected_candidates` 里"引擎未约束"那层含义，并补一条测试证明去掉 `PRIMER_NUM_RETURN` 之外的窗口收紧确实减少了候选（现在无法断言，因为窗口根本没进引擎）。

## 未验证

- **没有真实浏览器验收**，本轮也没有前端可验收。
- 端点未接入 UI，未做交互验收。
- 模板来源（`template_id` + `seqid`）路径未端到端跑过，只测了粘贴序列。
- 多个酶切位点反向跨原点的场景未做（`map_to_original` 已被穷举覆盖，Primer3 侧只有单次删除的实测）。
- `linearize` 的端到端只在 256 bp 随机序列上通过 HTTP 契约测试，未核对产物是否真的等于整环。
- 修复 binding 后的行为未验证——本文只证明了约束**现在**无效。
