# 派生模板落盘的边界：取消拒绝、大产物与失败回滚

> 日期：2026-10-10
> 状态：**P1(b) 结清**。§E「保存为新派生模板，保留原始数据及父 hash」的主体早在 2026-10-05 实施、2026-10-07 补上前端入口，本轮补齐的是记录里一直挂着的三条边界：cancelled 拒绝、30,000 aa 产物落盘、元数据发布失败的回滚。其中**回滚是真缺陷**，先写失败测试再修；另两条经实测产品行为本就正确，只是缺测试。
> 基线提交：`ed4e889`
> 上游：[派生模板落盘](synthesis-derived-template-2026-10-05.md)、[合成浏览器与警报修复](synthesis-browser-alert-verification-2026-10-07.md)、父方案 §E line 240

## 起点：实施完了，边界没测

核对三份记录，P1(b) 的未验证清单收敛为可执行的具体项：

- **cancelled 保存拒绝未单独测**（只测了 failed）
- **30,000 aa 产物落盘路径未测**
- **`_publish_genome_metadata` 失败是否留孤儿目录未验证**
- 同名条目冲突、索引语义与归类存疑、`record_count` 未进响应 schema

后两项本轮不处理，理由见文末「未做」。

## 真缺陷：元数据发布失败留下不可见孤儿目录

`store_fasta` 先把字节写进内容寻址目录，再发布 `genome_meta.json`。两步之间没有事务边界：

```python
result = self._uploads.save_file(f"{safe_name}.fa", body.encode() + b"\n", "text/x-fasta")
genome_id = result["file_hash"]
self._publish_genome_metadata(genome_id, {...})   # ← 失败则前一步的字节留在盘上
```

`list_genomes` **只列出带 `genome_meta.json` 的目录**（`genome_service.py:947`），所以失败留下的目录：库里看不见、没人清理、却在占盘。用户拿到一个 500，重试一次多一个。

先写失败测试，运行确认以真实原因失败：

```text
FAILED test_a_failed_metadata_publish_leaves_no_orphan_directory
E  AssertionError: failed publish left [PosixPath('.../uploads/9a/9a9297653484298...')] behind
```

## 修复：回滚，且只回滚本次新建的目录

朴素写法是「发布失败就删目录」。**这会误删数据**：内容寻址下同一份字节二次保存会命中既有目录，那次调用的元数据写失败却删掉目录，等于删掉一个已发布、别的设计仍在引用的条目。

所以判定必须在**存储层**——那里 `mkdir(parents=True, exist_ok=True)` 才是事实所在：

- `primer3/web/storage/uploads.py`：`save_stream` 在 mkdir 前记录 `created_directory`，放进返回 dict。理由写进注释：不在事实发生的层判定，就只能让调用方重算哈希再祈祷它对得上。
- `primer3/web/services/genome_service.py`：`store_fasta` 仅在 `created_directory` 为真时包回滚；既有目录走原来的重新发布路径，异常直接上抛不改行为。

## 两个边界实测下来是产品本来就对

**cancelled 拒绝**：第一版夹具是错的——直接注入 `JobCancelledError` 得到的是 `failed` 而不是 `cancelled`。这不是缺陷：执行器只在任务自己的取消令牌置位时才归类为 cancelled，注入异常确实就是一次失败。改用真实取消路径：屏障卡住求解器 → `POST /jobs/{id}/cancel` → 放行 → 等终态。断言 `status=cancelled`、保存返回 422 `synthesis_not_savable`、**库仍为空**。一次通过。

**30,000 aa 产物**：构造 `ATG + GCT×29999 + TAA`（≈90 kb）双记录 FASTA，经 `storage.get_path(genome_id)` 按内容哈希取回落盘文件（不用拼文件名，公共入口更可靠）。断言 `record_count == 2`、文件内 `>` 数为 2、`role=optimized`/`role=baseline` 都在、两条序列都在。一次通过。

## 两个用例都有保护力，不是摆设

按「先写失败测试」的要求，负向对照是把修复摘掉再看测试是否如期失败：

| 摘掉什么 | 哪个测试失败 |
|---|---|
| 回滚（`if True:` 绕过 `created_directory` 守卫） | `test_a_failed_rename_keeps_the_entry_that_was_already_there` — 误删了既有条目 |
| 不摘（保留修复） | 4 passed |

`test_a_failed_rename_keeps_the_entry_that_was_already_there` 是这轮补的第二条测试，专门盯「同字节二次保存 + 元数据失败」，断言既有条目的载荷仍在、库列表名称不变。

## 门禁

```text
.venv/bin/python -m ruff check primer3 tests     → All checks passed!, exit 0
.venv/bin/python -m pytest tests/ -q             → 1566 passed, 1 skipped, 34 deselected, 300.53 s, exit 0
```

1566 较上一轮 1562 增加 4 项，即本轮新增的四个测试。全量在 Python 3.14.6 / pytest 9.1.1 下运行。

**本轮无前端改动**，未重跑前端门禁，也不声称前端计数。

## 未做

- **同名条目冲突**：内容不同则 `genome_id` 不同而显示名相同，库列表会出现两个同名项。修它等于定一套命名/消歧策略（自动加后缀？提示重名？按父 hash 命名？），这是产品决策不是缺陷修复，本轮不擅自决定。
- **合成产物进入基因组库的归类存疑**：102 bp 合成片段与参考基因组同库，索引语义与特异性筛查是否合理需要产品定夺。真实条目的 `specificity_indexes` 为空这一事实仍待查。
- `record_count` 仍未进响应 schema。
- 保存闭环的**真实浏览器**复验沿用 2026-10-07 的记录，本轮未重跑浏览器。

回滚单元：`primer3/web/storage/uploads.py` 的 `save_stream` 返回值、`primer3/web/services/genome_service.py` 的 `store_fasta`，加一个新测试文件。回滚后行为与修复前一致（留孤儿目录）。
