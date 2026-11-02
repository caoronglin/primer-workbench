# P5 派生模板落盘：保留原始数据与父 hash

> 日期：2026-10-05
> 状态：**后端与前端入口已实施，完整浏览器保存闭环仍开放**。后端曾通过真实服务验收；前端控件在 `ae2447a` 接入，但真实翻译键遗漏、mock 掩盖了缺口。2026-10-06 已补齐并在真实浏览器验证中英文标签与空名称禁用，见 [补验记录](genome-model-index-verification-2026-10-06.md)；尚未在浏览器点击保存并核对库条目。
> 基线提交：`8825c74`
> 上游：[P5 取消/超时/无解](synthesis-cancel-timeout-infeasible-2026-10-05.md)

## 规格的三个限定词都是要求，不是修饰

§E 原文是「保存为新派生模板，保留原始数据及父 hash」。三段各自对应一个可检验的性质：

- **新** — 派生的是新条目，不覆盖原条目
- **保留原始数据** — 原始序列必须还在，而不是只留下一句「它存在过」
- **父 hash** — 血缘关系要能被重新推导，不能只靠一个标签

## 实现

新增 `POST /api/v1/synthesis/jobs/{job_id}/save-template`（`body: {name}`），返回 `{genome_id, name, parent_sha256, source_job_id, optimized_sha256}`。

落盘的 FASTA **含两条记录**：

```
>1d1fbd26b460b946 role=optimized derived_from=950408460b9f5930… job=…
ATGAAAACCGCGTAT…
>950408460b9f5930 role=baseline job=…
ATGAAAACTGCTTAT…
```

只存优化后一条会让「保留原始数据」退化成一句声明——库里就再也拿不回原始序列了。父 hash 完整 64 位写进 header 的 `derived_from=`，而不是只写前 16 位，因为前 16 位是 seqid 用的短标识，不足以做碰撞防护。

`parent_sha256` = `sha256(baseline_dna)`，即**被派生的那条序列**的哈希，不是 job id 也不是优化后序列的哈希。`Job.error` 式的「显示名」在这里没有位置。

## 一处不能复用既有 API

`GenomeService.save_pasted_template(name, sequence)`（`genome_service.py:564`）签名收的是**序列**而不是 FASTA，内部 `clean_sequence` 会剥掉记录头。传一份两条记录的 FASTA 进去会得到一条 204 bp 的序列——**原始数据在这个路径上被静默丢弃**。

新增 `GenomeService.store_fasta(name, fasta)` 接受已成形的多记录 FASTA，校验首字符是 `>`、至少一条记录、每条记录有 header，然后走同一套 `save_file` + `_publish_genome_metadata`。内容寻址意味着重复保存返回同一个 `genome_id`，库不会因为多点一次就分叉。

## 三个被实测打回的错误

**一、`str(bytes)` 的经典陷阱。** 服务侧构造完 FASTA 顺手 `.encode()`，`store_fasta` 里 `body = str(fasta or "").strip()` 于是得到 `"b'>1d1fbd26…\\nATG…'"`，以 `b'` 开头，被自己的首字符校验拒绝。报出来的是 `A FASTA must start with '>'`——**错误信息完全正确，只是没人相信它**，因为调用方刚写的字符串确实以 `>` 开头。

**二、荒谬的错误消息。** `Job.to_dict()` 里的 `result` 是 `SynthesisReport` **对象**，不是 JSON 客户端看到的 dict。我用 `isinstance(report, dict)` 判断，于是每一个真实成功运行都被判为「结果不可用」，并抛出：

```
Job 6de51b33… is 'completed', not 'completed'
```

状态确实通过了一次检查，却因为**另一个**原因落到同一个错误里。拆成两个错误类型后语义才对：`SynthesisNotSavableError`（没跑完）和 `SynthesisResultUnavailableError`（跑完了但报告读不回来，500）。前者是用户的请求问题，后者是我们的读取问题，混在一起既误导用户也误导排查的人。

**三、路由前缀。** 端点挂在 `/jobs/{job_id}/save-template`，而调用方按 `/synthesis/jobs/...` 访问，结果是 **405**——路径匹配到了 jobs router 的某个 GET 路由。挂在 `/synthesis/` 前缀下才自洽。

另外 `store_fasta` 第一版里我写了 `if not body.startswith(">") or not body.endswith(">")`——**FASTA 本来就不该以 `>` 结尾**，这个条件会拒绝所有合法输入。一并改掉。

## 实测（真实服务，非 TestClient）

提交 33 aa 蛋白 → 保存 → 读回落盘文件：

| 项 | 实测值 |
|---|---|
| `genome_id` | `7945968b1efcf786043a7ae80a8ff18444dffb83b5ac5c1a475237c023e67b65` |
| 记录数 | **2**（optimized + baseline） |
| 每条长度 | 102 bp（33 aa + 终止密码子） |
| optimized 的 seqid | `1d1fbd26b460b946` = `sha256(该序列)[:16]` |
| baseline 的 seqid | `950408460b9f5930` = `sha256(该序列)[:16]` |
| `derived_from=` | `950408460b9f5930…` = baseline 的完整 SHA-256 |

每条记录的 seqid 都等于它自己序列的哈希前 16 位，说明 header 与内容是自洽的，不是随手编的标识。

测试条目已删除，`primer-data/uploads/` 回到原状（`52`/`dd`/`fd` 三个真实基因组各 1 条，无残留）。

## 门禁

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1480 passed, 1 skipped, 34 deselected**（281.46 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed!（exit 0） |
| 前端门禁 | **未重跑**：本轮无前端改动 |

新增测试 4 项（`tests/test_synthesis_optimize.py`）：完成后可保存且父 hash 等于 baseline 的 SHA-256；重复保存复用同一条目；未完成的任务返回 422 `synthesis_not_savable`；无 owner 会话保存他人任务返回 404。

改动文件：`primer3/web/api/v1/synthesis.py`、`primer3/web/schemas/synthesis.py`、`primer3/web/errors.py`、`primer3/web/services/synthesis_service.py`、`primer3/web/services/genome_service.py`、`tests/test_synthesis_optimize.py`。

回滚单元：单个提交 revert。新增端点与可选 schema 字段，不影响既有响应；落盘条目是内容寻址的独立文件，删除该提交不删除已存条目（需要时按 genome_id 单独清理）。


---

## 前端入口（续）

按 goal 里自己写的「用户看不到即等于没做」，只有 curl 能触发的能力不算做完。

新增 `useSaveSynthesisTemplate()`（`frontend/src/shared/api/hooks.js:168`）与 `SaveTemplate` 组件：报告卡片底部一个名称输入 + 「保存为模板」按钮，保存成功后显示条目名。

三个决定：

**job id 显式随请求传**，不传「最近一次结果」。传 id 的理由是服务端的条目就是以它为键，且「保存最近一次」在连跑两次时会存错那一个。测试断言 `payload` 严格等于 `{ jobId, name }`。

**名称为空时按钮 disabled，而不是点了等服务端报错**。服务端确实有这条规则（`ValidationError`），但为了知道它而往返一次是错误的接口形态。测试断言按钮 `disabled === true` 且 `saveTemplate` 未被调用。

**未完成时不渲染这个控件，而不是渲染成 disabled**。没有可保存的东西时，一个灰按钮只会引出「怎样才能启用它」这个问题。这条与上一处相反不是自相矛盾：空名称是**输入未完成**，按钮还指向一个存在的动作；未完成的任务是**动作不存在**。

`Save` 图标带 `aria-hidden="true"`——它旁边有文字标签，是装饰而非控件的唯一内容，与本项目 18 处 `Loader2` 的同类规则一致。

### 门禁（前后端合并）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1480 passed, 1 skipped, 34 deselected**（285.49 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed!（exit 0） |
| `npm run lint` | exit 0 |
| `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **506 tests passed**（29.26 s，67 files） |
| `npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` | Synced 35 assets |
| `node scripts/check-frontend-budget.mjs` | Bundle budget OK |

### 实施中的两个自身失误

**三处措辞不一致。** 真实 i18n 写「没有序列**能**同时满足这些条件」，我先写进 mock 表时成了「没有序列**可以**满足这些条件」，测试断言又写成第三种。一次失败是 mock 表与断言不一致，再改一处后换成另一个测试用旧措辞失败——两次都像功能 bug，实际是我自己的三份文本不一致。**i18n 文案只有一份来源，测试应引用它而不是复述它。**

**`saveTemplate` 忘了加进 `beforeEach` 的 `mockReset()`**。既有的 `optimize` 和 `getJob` 都在清空，新加的 mock 不清会让实现跨测试泄漏。补上后 14 个测试全过。

## 未验证（合并后更新）

- **前端入口未在真实浏览器验收**。本轮前端验证全部是 jsdom：按钮布局、输入框与 `FormField` 的对齐、窄屏换行、英文文案长度导致的按钮换行，都没看过。
- **未验证条目名冲突**、**未验证保存后是否被索引任务处理与是否参与特异性比对**、**30,000 aa 产物落盘未测**、`_publish_genome_metadata` 失败留孤儿目录未验证、**保存拒绝只测了 failed 而 cancelled 未单独测** —— 承自上一节。
- **合成产物进入基因组库的归类本身存疑**。一个 102 bp 的合成片段与 4,748 条序列的参考基因组在同一个库里，这是否符合使用者预期没有验证过。若不合适，`store_fasta` 的落点需要重新决定，而不只是加个标签。

## 原始未验证清单（后端阶段）

- **前端没有入口**。报告页上还没有「保存为模板」按钮，§E 的能力当前只能用 curl 触发。这是最主要的一条。
- **未验证条目名冲突**。同一个 `name` 存两次（内容不同）会得到两个 `genome_id` 而显示名相同，库列表里会看到两个同名项。`save_pasted_template` 原本也有这个行为，不是新引入的，但派生模板会让它更容易发生（每次运行都产生一个新条目）。
- **`GET /genomes` 的 `record_count` 未消费**。`store_fasta` 返回了记录数，响应 schema 里没有这个字段。
- **保存后未验证索引**。派生模板进入库后会不会被索引任务处理、会不会参与特异性比对，**未验证**。33 aa 的短序列进入基因组索引是否合理本身也存疑——合成产物与基因组参考在语义上不是一回事，混在同一库里可能是错的归类。
- **未测大产物的落盘**。30,000 aa 的优化结果（约 90 kb）写入路径与 102 bp 相同，但没有实测。
- **未测落盘失败时的清理**。`_publish_genome_metadata` 失败是否会留下一个无 metadata 的孤儿目录，未验证。
- **取消/超时路径的保存拒绝只有 failed 测过**，cancelled 未单独测。
