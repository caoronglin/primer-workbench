# 基因组浏览器 P2-h：注释类型目录接口

> 日期：2026-10-03；目标轮次 7（第三批，接续 P2-f / P2-g 与浏览器验收）
> 状态：已实施并通过完整后端回归；前端类型筛选控件仍未接入（本轮只交付接口）
> 基线提交：`4d18630`；本轮起点为 `8d30a42`
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §B

## 契约

`GET /api/v1/genomes/{genome_id}/feature-types?seqid=&track=reference|repeat|te`

```json
{
  "genome_id": "…", "genome_name": "ref.fa",
  "track": "reference", "seqid": "chr1" | null,
  "annotation_revision": "gff:9f2c…",
  "types": [{"type": "gene", "count": 2}, {"type": "CDS", "count": 2},
            {"type": "custom_wobble", "count": 1}],
  "total": 7, "available": true, "rebuild_required": false, "note": ""
}
```

- **count 是整个 seqid/track 的记录数，不是窗口统计。** 接口没有 `start/end`，因此调用方不可能把窗口数字误当总量；这正是 §B「count 是整个选定 seqid/track 的 feature 数，不是当前窗口统计」的要求。
- **类型串原样返回**（`custom_wobble`、`LTR_retrotransposon` 不被归一化），供前端列出“实际自定义类型”。
- **repeat 是 track，不与 type 混用**：`track=repeat` 只统计 repeat 轨道的 store。
- **未知 track 返回 422**，不静默回落。
- `annotation_revision` 取自分区 manifest 的 `generation`（每次重新发布注释即改变），作为目录自身的身份标识；后端目前没有独立的 `annotation_revision` 字段，这里不凭空造一个持久化字段。

## 实现：计数不来自扫描

- `feature_store._write_partitions` 在**本来就要走一遍**的分区写入过程中，额外累计 `type_counts`（按 seqid）与 `types`（全局），一并写进 manifest。发布注释的路径零额外遍历、零额外 I/O。
- 新增 `load_partition_manifest()`：只读 manifest，不碰任何注释记录。
- `GenomeService.get_feature_types()` 按 track 选择与 `get_features` **同一组 kind**（reference = gff/bed/cds，repeat = repeat），合并各 kind 的直方图后按 count 降序、类型名升序输出。

### 旧数据的诚实处理

manifest 里没有 `type_counts`（本次之前发布的注释）时：返回 `available: false`、`rebuild_required: true`、`types: []`，并给出 `note` 说明“重新附加一次注释文件即可重建”。**不会**为了凑数字去读记录——父方案允许“旧元数据可显式重建”，重建路径就是重新发布注释（既有 `POST /genomes/{id}/supporting-files`），因此没有新增一个只为重建存在的端点。

## 回归（`tests/test_feature_type_catalog.py`，7 项）

1. 参考轨道的全量类型计数，跨两条 contig 合并；自定义类型名原样保留；
2. 按 seqid 收窄（chr1 / chr2 各自计数不同），且 repeat 轨道与 reference 轨道互不串；
3. **计数不来自记录扫描**：把 `load_feature_partition` 与 `iter_feature_json` 替换成“被调用即失败”的桩，目录仍正常返回；
4. 旧 manifest（删掉 `type_counts`）→ `available: false` / `rebuild_required: true` / `types: []` / 有 note；
5. 无注释的基因组 → `available: true`、`types: []`、`total: 0`（是“确实没有”，不是“不知道”）；
6. 未知 track → 422；
7. 分区 manifest 确实带上了直方图（同一遍写入的副产物）。

先写测试、先红：实现前 7 项全红（端点 404、`load_partition_manifest` 不存在）；实现后 7 项全绿。反证：把 `get_feature_types` 改成“顺手读一次分区记录”，第 3 项立即失败（连带 4、5 项），恢复后 0 处 `DE-FIX`。

过程中两次失败属于测试自身：写错了 `write_feature_store` 的参数顺序（`(partition_dir, source_path, features)`）；以及用同一份 FASTA 造“无注释基因组”，而 genome_id 是内容寻址的，返回的是同一个已注释基因组——两处都只改测试。

## 门禁

| 命令 | exit | 结果 |
|---|---|---|
| `OPENBLAS_NUM_THREADS=1 pytest tests/ -q` | 0 | **1321 passed / 1 skipped / 34 deselected**（本轮前 1314 passed） |
| `ruff check primer3 tests` | 0 | 1 处 import 顺序，`--fix` 后通过 |
| `scripts/docgen_backend_reference.py` | 0 | `docs/api/backend-reference.md` 已刷新（+146/−118） |

前端本轮**未改动**，故未重跑前端 gate；`web_assets` 保持上一轮构建产物，`diff -rq frontend/dist primer3/web_assets` 仍为 0。

后端门禁在本机必须加 `OPENBLAS_NUM_THREADS=1`：`test_bowtie_build_serializes_concurrent_processes` 的子进程导入 numpy，在全量负载下 OpenBLAS 无法 `pthread_create` 64 线程而失败（已随 `5b1bfbc` 记录，本轮复现同一现象，未改测试）。

## 边界与未做

- 只做后端接口，**前端类型筛选控件未接入**（§B「类型第一版为单选，继续调用既有 `type` 参数」是下一步）。
- `annotation_revision` 目前是 manifest generation 的拼接，不是独立持久化字段；若后续要把它作为查询身份的一部分（P2 设计里的 “annotation_revision 纳入查询身份”），需要另开一轮。
- CDS/BED store 若只有 legacy JSON 没有分区，目录报 `available: false` 而不是去扫描；这类 store 的重建同样靠重新发布。
- 未做真实浏览器验收（本轮无前端变更）；未做超大基因组（>500 万条注释）下 manifest 体积与读取成本的实测——直方图大小与“类型数 × seqid 数”相关，与记录数无关，但这只是结构推断，未实测。

## 回滚单元

`feature_store` 的 `feature_type_of`、manifest 新增字段与 `load_partition_manifest`；`genome_service.get_feature_types` 与其 import；schemas 的 `FeatureTypeCatalog` / `FeatureTypeCount`；`api/v1/genome.py` 的路由与 Literal 校验；`tests/test_feature_type_catalog.py`；刷新的 `docs/api/backend-reference.md`。manifest 新增字段是纯附加，旧读取方忽略即可；回滚后旧 store 仍可用。

## 置信度

B+。7 项接口级测试含“禁止扫描记录”的强制桩，完整后端回归 1321 passed。反证有效。扣分项：未接前端、未实测超大注释下的 manifest 体积、`annotation_revision` 语义尚未纳入查询身份。
