# 2026-10-18（第 21 轮）protein 注释 kind/属性标签补齐 + 跨设备原子替换测试

> 日期：2026-10-18（第 21 轮，功能补齐 + 残留测试）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：仅前端注释展示分类/标签与测试；不改注释解析、坐标语义、科学参数

## 1. protein 注释 kind 与属性标签（设计稿 G5/G6）

设计稿 `genome-upload-annotation-region-2026-09-29.md` 中 G5/G6 仍开放：

- G5：`featureKind()` 只识别 repeat/UTR/CDS/exon/transcript/gene，`polypeptide`、`protein`、
  `mature_peptide`、`signal_peptide` 全部落入通用 `"feature"`；现新增 **`protein` kind** 与
  `design.contextProtein` 标签（zh 蛋白/多肽、en Protein / peptide）。自定义注释轨道仍按 track 分组，配色沿用默认。
- G6：`ANNOTATION_ATTRIBUTE_LABEL_KEYS` 缺 `translation`、`phase`；现补齐中英文标签（"翻译（translation）"/"Translation"、
  "相位（phase）"/"Phase"）。

测试：新增 `GenomeContextPanel.featureKind.test.jsx`（12 例，覆盖 gene/mRNA/CDS/exon/UTR/repeat/未知与 4 种 protein 类型）。
前端全量 **86 files / 622 tests**、lint/build/资源同步/预算通过（gzip +10,445 B，上限 15,360 B）。

## 2. 跨设备原子替换（审计残留项关闭）

`_replace_file_atomically` 的跨设备分支（source 与目标目录不同 mount 时先在目标目录暂存再 `os.replace`）
此前只有代码、无测试。新增 2 项 `/dev/shm`（tmpfs，与 `/tmp` 不同 device）测试：

- 跨设备 source 正常替换：目标内容更新、source 删除、无 `.tmp` 残留；
- 暂存拷贝失败（模拟 disk full）：目标旧内容保持可读、source 保留、无 `.tmp` 残留。

`tests/test_upload_io_passes.py` → **89 passed**（87 + 2，跨设备用例在无 `/dev/shm` 时自动 skip）。

## 3. 文档真实性修正

- `genome-upload-annotation-region-2026-09-29.md` 状态改为「部分实施（2026-10-18 复核）」，并逐项标注：
  上传 IO G1–G3 已完成、**G4 前端分片串行仍开放**；G5/G6 本轮补齐，G7 feature type 筛选 UI 已存在；上传/注释浏览器交互仍开放。
- `docs/README.md` 索引中该设计稿状态从「待确认（设计稿，未实施）」修正为「部分实施（2026-10-18 复核）」。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| 前端全量 `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **86 files / 622 tests passed** | 0 |
| 前端 `npm run lint` / `npm run build` / 资源同步 / 预算 | 通过（gzip +10,445 B，上限 15,360 B） | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（已重新构建同步） | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| 后端定向 `tests/test_upload_io_passes.py` | **89 passed** | 0 |
| 后端全量（最近一次，产品后端本轮未改） | **1901 passed / 1 skipped / 34 deselected, exit 0**（477.06 s，第 20 轮） | 0 |
| `git diff --check` | 无空白错误 | 0 |

## 5. 回滚单元

- 前端：`GenomeContextPanel.jsx` 的 `protein` kind/label、`i18n.jsx` 三个新 key、`GenomeContextPanel.featureKind.test.jsx`，
  重新 build/sync `web_assets`；回滚后 protein 注释回到通用 `feature`。
- 后端：仅新增 `test_upload_io_passes.py` 的跨设备测试（无产品代码改动）。
- 文档：本文件、设计稿/索引状态修正、`plan.md` §43、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 前端分片串行（G4，1024 次往返受 RTT 限制）仍开放；本次未做并发分片上传。
- protein 注释的配色/图例仍沿用自定义轨道默认样式（未做专属配色）。
- 真实浏览器注释交互（protein 展示）未单独复核；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §43；设计稿与索引状态已修正。
