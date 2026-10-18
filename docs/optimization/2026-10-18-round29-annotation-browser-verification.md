# 2026-10-18（第 29 轮）B73 注释特性浏览器加载/点击验证 + repeat 轨道缓存调优

> 日期：2026-10-18（第 29 轮，验证/配置说明）
> 状态：**无产品行为变更（配置说明与证据）**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改注释解析/坐标语义/科学参数；仅验证既有行为、补充配置说明

## 1. 浏览器链路验证（闭合第 23 轮遗留项）

真实 `primer-data` B73 + 隔离后端 + Chromium，单次长脚本：
选择 B73 → 坐标设计 → chr1:100000 → 提取区域 → 等待注释特性 → 点击首个特性。

| 观察 | 值 |
|---|---|
| 提取序列 | 1,001 bp，707 ms |
| 注释特性元素 | **5 个**（等待 3,154 ms 后出现） |
| `features?type=cds` 首次 | 3,927 ms / 403 B |
| 10 kb 上下文 `region` | 19 ms / 10,571 B |
| `feature-types` | 17 ms / 670 B |
| 500 bp 提取 `region` | 691 ms（浏览器并发观测；service 层 ~6 ms） |
| `features?...track=repeat` 首次 | 3,831 ms / 2,371 B |
| 点击特性 | **详情对话框打开**：`TE / 重复序列 Zm02117_AC177838_1`、`chr1:86,444–98,123`、`Mutator_TIR_transposon`、链 `-`、GFF/GTF 属性 |

截图：[design-real-b73-feature-interaction.png](evidence/2026-10-18-browser-10k-library/design-real-b73-feature-interaction.png)。
B73 的 `feature-types` 仍 `available: false`（旧注释存储无类型直方图），类型筛选不可用是既有数据问题，不是回归。

## 2. repeat 轨道缓存调优（配置说明）

B73 chr1 repeat 分区估算 **518.1 MiB**，超过默认 512 MiB 预算 → 每次窗口查询 read-through（~2.1 s，浏览器并发下 3.8 s）。
实测调高到 1024 后：

| `PRIMER_FEATURE_CACHE_MAX_MB` | 第 1 次 | 第 2 次 | 缓存条目/大小 | RSS |
|---:|---:|---:|---:|---:|
| 512（默认） | 2,418.2 ms | 2,302.5 ms | 0 / 0 | 116.3 MB |
| 1024 | 2,141.9 ms | **53.9 ms** | 1 / 518.1 MiB | 457.3 MB |

默认保持 512（reference 轨道常驻、内存可控）；需要 repeat 轨道常驻时设置 **1024**（代价约 +341 MB RSS）。
`README.md` / `.env.example` / `Settings` 注释已补充该说明，配置契约测试通过。

## 2b. 后续（第 30 轮）

第 30 轮窗口索引实施后，repeat 轨道窗口查询不再需要 1024 MiB 常驻：同进程后续 8.1–8.2 ms、
新进程首查（索引持久化）114.1 ms（见第 30 轮记录）。本轮 1024 调优数据保留作对照。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `.venv/bin/python -m pytest tests/test_config_contract.py tests/test_feature_store.py tests/test_feature_cache_accounting.py -q -o addopts=''` | **67 passed** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮未改前端） | 0 |
| 后端全量（本轮无产品行为变更） | 沿用第 28 轮 **1912 passed / 1 skipped / 34 deselected, exit 0** | 0 |

## 4. 回滚单元

- 本轮无产品行为变更；回滚 = 删除本文件与浏览器交互证据、还原 README/.env/settings 注释中的 repeat 调优说明。

## 5. 未验证 / 仍开放

- 真实鼠标悬停未测（用 DOM 事件验证详情会话）；类型筛选因 `available:false` 无法验证。
- repeat 轨道窗口桶索引（取代「靠提高预算换常驻」）仍未实施；不传 `track` 时同时加载 gff+repeat。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §51；设计稿的状态行同步「注释特性加载/点击已验证」；
  证据目录 `2026-10-18-feature-browser-interaction/`。
