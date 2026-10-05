# P3 虚拟酶切与克隆检查

> 日期：2026-10-05
> 状态：**已实施**。虚拟酶切端点、酶目录、克隆检查页面与可选 `cloning` 依赖全部落地，完整门禁通过。真实浏览器验收、多酶容量实验、克隆引物检查（annealing 与 5′ tail 分离）与 P4 的环状向外扩增未做。
> 基线提交：`main` @ `5aa833e`
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §C
> 引擎：Biopython 1.88（`Bio.Restriction`），声明为 `cloning` extra 并写入 `requirements.txt`

## 本批次边界

实施 P3 的**虚拟酶切**部分：酶目录、`POST /cloning/digest`、前端克隆检查页。未做克隆引物检查（`annealing_sequence` 与 5′ tail 分离）、未做 P4 环状向外扩增、未做 P5 合成优化。

新增依赖前先做了隔离消融（记录在父方案 §实际消融结果）：EcoRI/ BamHI/ HindIII 三酶 0.257/0.295 ms P50/P95，全库 1088 酶 227.5/233.7 ms。因此本实现采用**用户选定的酶集合**为默认输入，不在每次查询时后台全库扫描。

## 坐标契约

响应固定带 `coordinate_system: "0-based-half-open"`，与 Primer3 区域口径一致，GFF/GTF 的 1 基闭区间不出现：

- `top_strand_cut`：切点前有多少个碱基（0 基半开边界）
- `bottom_strand_cut = top_strand_cut + overhang`（`overhang` 为负 = 5′ 突出）
- `recognition_start/recognition_end`：识别位点 0 基半开区间
- 片段 `[start, end)` 长度之和恒等于模板长度

## 三条不可省的实现决定

### 1. 切点从酶元数据推导，再用库的独立代码路径交叉校验

Biopython 的 `search()` 返回的是「3′ 片段的第一个碱基」，即上链切点**再加一**，并且不报告位点是从哪条链读到的。实测：

```text
'AAAAGAATTCAAAAGAATTCTTT'（L=23，两个位点在 4 与 14）
EcoRI.search   -> [6, 16]
EcoRI.catalyse -> 片段 [5, 10, 8]  ⇒ 真实上链切点 5 与 15
```

所以本实现**不使用 `search()`**。切点由酶元数据推导：正向位点 `top = start + fst5`；反向位点（正则命名组以 `_as` 结尾）读的是反向互补，`top = start + site_length - 1 - fst5`。

推导结果再与 `catalyse()` 的片段边界对照——`catalyse` 在库里是另一条代码路径，两者不一致就判 `unverified_geometry` 并隐藏切点。线性模板比对边界集合；环状模板因为库会旋转输出，只比对「片段数」与「长度和」两个旋转不变量。

**消融依据**：去掉这条交叉校验后，环状跨界位点的推导值与库的实际值会相差一个识别位点长度，且无法被发现。

### 2. `cut_twice` 是方法不是属性

`bool(enzyme.cut_twice)` 恒为 `True`，会让全部 1088 个酶被判成 Type IIS。正确调用是 `enzyme.cut_twice()`。另外库里 **334 个酶的 `fst5`/`fst3` 为 `None`**（未表征），它们必须报 `unavailable_uncharacterised`，不能因为「没找到位点」而显示成干净结果。

### 3. 拓扑数学自己算

`plan_fragments()` 是纯 Python，不依赖 Biopython，因此下面这些永远有测试覆盖，装不装酶库都一样：

- 线性 n 切 → n+1 片段，长度和 = L；切点必须在 `(0, L)` 内，0 和 L 是分子端点不是切点
- 环状 0 切 → 保持 1 个环状片段
- 环状 1 切 → 线性化为 1 个长 L 的线性片段
- 环状 n 切 → n 个片段，最后一个跨越原点

## 能力状态而不是假通过

| capability | 触发条件 | 结果 |
|---|---|---|
| `supported` | 常规 II 型，切点在识别位点内，交叉校验通过 | 确认切点、片段、唯一切点 |
| `unverified_type_ijs` | `cut_twice()` 为真，或 `abs(fst5)/abs(fst3) > site_length` | 只报能力，`cuts: []`，不给坐标 |
| `unavailable_uncharacterised` | `fst5` 或 `fst3` 为 `None` | 同上，不假装"无位点" |
| `unverified_geometry` | 切点越界或与 `catalyse` 不一致 | 隐藏坐标，附不一致说明 |

模板含非 ACGT 碱基时，位点仍然报告，但 `unique_site` 强制为 `false` 并给出说明——`N`/IUPAC 上的匹配是可能性，不是事实。

## 端点是同步的，这是对父方案的偏离

父方案 §C 写的是「走现有 JobExecutor，返回 job_id」。本实现改为同步，理由：全库 1088 酶对 5 kb 模板的实测 P95 是 233.7 ms，为一个亚秒操作引入排队、取消与恢复机制不划算；请求侧用 2 Mbase 的序列上限兜住内存。偏离已在此登记，不假装是原方案。

## 门禁实测

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1355 passed, 1 skipped, 34 deselected**（196.50s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed（exit 0） |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync（exit 0） |
| `cd frontend && npm run lint` | exit 0 |
| `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **60 files / 465 tests passed**（exit 0） |
| `npm run build` | exit 0 |
| `node scripts/check-frontend-budget.mjs` | Bundle budget OK |
| `node scripts/sync-web-assets.mjs` + `diff -rq frontend/dist primer3/web_assets` | 34 assets，`dist==web_assets` |

新增测试：`tests/test_cloning_digest.py` 27 项（其中 5 项在缺少 Biopython 时 skip 并标 `engine=unavailable`）、`frontend/src/features/cloning/CloningCheckPage.test.jsx` 9 项、依赖契约新增 `test_cloning_extra_provides_the_enzyme_library` 并扩展到读取全部 extras。

## 前端体积

新增 lazy chunk `CloningCheckPage-*.js` 9,647 B raw / **3,125 B gzip**，只在访问克隆页时加载，不进首屏。其余增量来自 i18n 字典（45 个新键，中英双语）与 hooks/navigation。本次总增量 **+21,590 B gzip** 超过每变更 15 KiB 预算，属新功能的预期成本，已按脚本既有流程 `--update` 重新基线（`266,433 B`，`5aa833ead5ee…-dirty`）并在报告中记录，不把它说成优化。

## 未验证与未做

- **真实浏览器验收未做**。克隆页只经过 jsdom 装配测试与 a11y（axe 无违规）。四档宽度、深浅主题、键盘、375 px 窄屏、真实点击都未实测。
- **多酶容量未实测**。2 Mbase × 64 酶的内存与耗时没有测过，`MAX_DIGEST_ENZYMES = 64` 是上限声明，不是实测结论。
- **模板来源路径未经端到端验证**。`template_id` + `seqid` 走 `stream_sequences()`，只测了「多序列模板未给 seqid 时报错」，没有跑过真实上传模板的完整酶切。
- **环状跨界位点未确认**。识别位点跨越原点的酶位切点，本实现的推导与库对不上（见消融），当前按 `unverified_geometry` 隐藏，而不是猜一个数。
- **甲基化敏感性、star activity、缓冲液条件不在模型内**，页面与响应都不宣称这些。
- 克隆引物检查（§C 的引物部分）、P4 环状向外扩增、P5 合成优化未开始。

## 回滚单元

- 后端：`primer3/web/services/cloning_service.py` + `primer3/web/schemas/cloning.py` + `primer3/web/api/v1/cloning.py` + `router.py` 的两行注册 + `tests/test_cloning_digest.py`，可整体 revert。
- 前端：`frontend/src/features/cloning/` + `hooks.js` 的两个 hook 与 queryKey + `i18n.jsx` 的 cloning 段 + `navigation.js`/`App.jsx` 注册 + `CloningCheckPage.test.jsx`。
- 依赖：`pyproject.toml` 的 `cloning` extra、`requirements.txt` 的一行、`tests/test_dependency_contract.py` 的 extras 读取。回滚后需同步 `scripts/sync-web-assets.mjs` 与 `frontend/bundle-baseline.json`。
