# 上传、索引与界面可读性优化验证

> 日期：2026-09-25
> 状态：已实施，定向验证通过；完整发布门禁仍待核实
> 基线提交：`main` @ `c48cca0`

## 改动与边界

- 浏览器对大于 8 MiB 的 FASTA 使用服务端协商的分片大小；默认由 1 MiB 提至 4 MiB。按 4 GiB 上限估算，请求数从 4096 降为 1024；这是协议计数，尚无耗时基准。
- `UploadStorage` 持久记录 `received_bytes`，覆盖重传的分片替换；旧会话缺少字段时扫描一次现有分片。取消或传输失败时由浏览器调用 `DELETE /api/v1/uploads/{id}` 清理临时块。发布后的基因组不会被这个接口删除。
- FASTA 索引完成后只预备 BLAST 数据库；Bowtie 索引在独立 Bowtie 检查时按需构建。BLAST `unavailable`/`error` 继续显式保留，不能解释为特异性通过。
- 引物设计页面与 API 请求模型的自动全基因组默认值均设置 `bowtie_enabled: false`，由 BLAST 单独提供真实特异性评分；显式 `bowtie_enabled: true` 的旧 API 证据路径及手动 Bowtie 检查仍独立，且不参与真实特异性计分。页面中“综合 Bowtie/BLAST”描述已改为 BLAST。
- 全局正文基准字体改为 16px，`text-xs` 改为 13px，`text-sm` 改为 15px；模板库与设计页的 10/11px 辅助文本统一提升到 13px，并增加上传按钮与进度控件高度。现有 HarmonyOS Sans 字体继续使用。
- 更新上传/索引说明、4 GiB 上限与 4 MiB 默认分片配置；同步前端构建资源。

## 改动文件与符号

| 部位 | 文件 / 符号 |
|---|---|
| 后端上传 | `primer3/web/storage/uploads.py` 的 `init_upload`、`_write_chunk_file_locked`、`_write_chunk_locked`、`cancel_upload`、`_complete_upload_locked`；`primer3/web/api/v1/genome.py` 的 `cancel_upload`；`primer3/web/settings.py` 的 `chunk_size` |
| 索引 | `primer3/web/services/genome_service.py` 的 `_prepare_specificity_indexes` |
| 默认特异性引擎 | `primer3/web/schemas/design.py` 的 `bowtie_enabled` 默认值；`tests/test_design_api_specificity.py` 的默认 BLAST 与显式 Bowtie 回归测试 |
| 前端传输 | `frontend/src/shared/api/hooks.js` 的 `uploadGenomeInChunks`；`frontend/src/features/primer-design/PrimerDesignPage.jsx` 与 `frontend/src/features/genome/GenomeWorkspace.jsx` 的上传/进度与字级 |
| 文案和样式 | `frontend/src/shared/lib/i18n.jsx`、`frontend/src/shared/styles/theme.css` |
| 配置/文档/资源 | `.env.example`、`README.md`、`docs/operations/{development,large-files}.md`、`docs/user-guide/genome-promoter.md`、`primer3/web_assets/` |

## 已完成验证

- 测试先于上传实现增加并确认失败：前端 `uploadGenomeInChunks` 回归测试在导出实现前 1 failed；修复后通过。
- 使用本机缓存依赖的 Python 解释器：`python3 -m pytest tests/test_upload_storage_batch_persistence.py tests/test_feature_store.py tests/test_config_contract.py -q` → exit 0，58 passed。该命令设置 `PYTHONPATH` 指向 `/media/rlcao/Data/cache/uv/archive-v0` 内的 FastAPI 等已缓存包；仓库 `.venv` 仍缺失。
- 同一 Python 环境，在允许本机事件循环的执行环境运行 `python3 -m pytest tests/test_upload_chunk_api.py -q` → exit 0，4 passed，1 个 Starlette 弃用警告；覆盖分片上传、取消清理与完成后排队索引。受限沙盒内的 TestClient 会挂起。
- `python3 -m ruff check primer3/web/storage/uploads.py primer3/web/api/v1/genome.py primer3/web/services/genome_service.py primer3/web/settings.py tests/test_upload_storage_batch_persistence.py tests/test_upload_chunk_api.py tests/test_feature_store.py` → exit 0。
- 前端 `vitest run src/features/genome/GenomeWorkspace.test.jsx src/features/primer-design/PrimerDesignPage.test.jsx src/features/primer-design/PrimerDesignPage.a11y.test.jsx --pool=threads --poolOptions.threads.singleThread=true` → exit 0，28 passed（3 files）；全量 `vitest run --pool=threads --poolOptions.threads.singleThread=true` → exit 0，187 passed（28 files）。
- 前端 ESLint → exit 0；Vite build → exit 0，1677 modules；`node scripts/check-frontend-budget.mjs --report` → exit 0，代码 gzip 总计 245232 B，相对基线增加 389 B；`node scripts/sync-web-assets.mjs` → exit 0，30 assets；`diff -qr frontend/dist primer3/web_assets` → exit 0。
- 本地预览浏览器检查了引物设计页和模板库在 1280×720 深色视图下的文字、上传区域与导航，并复查设计页浅色主题；最终构建的正文实际为 16px，辅助文字为 13px，模板库无横向溢出，设计页已显示 BLAST 单引擎文案。预览时后端未连接，故此项只验证可见布局，不代表真实上传完成或索引进度的浏览器端到端验证。
- 使用上述 Python 缓存依赖运行 `python3 -m pytest tests/ -q` → exit 1，580 passed、1 skipped、34 deselected、14 failed、2 errors；这次全量运行先于最后增加的上传完成接口和 API 默认引擎测试，两组测试随后定向通过。失败/报错集中在 SMB 挂载上的 `primer3_core`、`ntthal`、Bowtie/BLAST 原生可执行文件缺少执行权限，并非这次上传/索引定向测试失败。完整后端门禁仍为未通过。
- 从仓库缓存的 BLAST+ 2.17.0+ 安装包仅提取 `blastn` 与 `makeblastdb` 到 `/tmp`；两个版本命令均 exit 0。以显式 `PRIMER_BLASTN_BIN` / `PRIMER_MAKEBLASTDB_BIN` 运行 `python3 -m pytest tests/benchmark/test_b1_gapped_blast.py -q` → exit 0，1 passed。
- 使用同一真实 BLAST+，对 `tests/benchmark/genomes/synthetic_10kb.fa` 在 `/tmp` 做上传后索引烟测 → exit 0：FASTA 内容哈希 `211aed1e9482ed391d18140b15add849c52d9ecf8c7692b926cb01c7e88e97b0`、24 条序列、`indexed=true`、BLAST `ready`、Bowtie `not_prepared`。此为功能烟测，不报告为性能基准。
- `python3 -m pytest tests/test_design_api_specificity.py -q` → exit 0，10 passed；`python3 -m pytest tests/test_design_p0_validation.py -q` → exit 0，5 passed。默认 API 只排队 BLAST，显式请求 Bowtie 的旧路径保持可用。

## 仍需验证

- 在可执行原生工具的本地文件系统复测完整后端套件；真实大 FASTA 上传与 BLAST 数据库构建的计时和资源占用、浏览器连接后端的中断/恢复流程、窄屏以及 Docker 发布路径仍未验证。未测项目保持 `未验证`。
- 当前工作区原有未提交内容包含测试、脚本文件模式和未跟踪 crate；本轮没有清理或覆盖。

## 回滚单元

上传协议与清理可按本记录的上传后端、前端 hook、配置和上传测试一起回滚；索引变化可按 `genome_service.py` 与对应测试回滚；字级和页面文案可按样式、页面、国际化文案及构建资源一起回滚。保留其他既有工作区改动。
