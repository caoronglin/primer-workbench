# 2026-10-18 基因组库列表：缓存签名 + 分页/过滤 API

> 基线：`main` @ `0d7c117` + 既有未提交工作树。列表字段、排序、同名冲突标记、404/删除语义与既有 API 兼容性保持不变；
> 新增参数仅为向后兼容的可选参数。

## 问题（本轮性能画像实测，10,000 个合成 genome）

- `GenomeService.list_genomes()`：冷 2,626 ms，热 **1,205–1,315 ms**。
- `GET /api/v1/genomes`（10,000 行）：**P50 2,002 ms / P95 2,120 ms**，payload **5.48 MB**。
- 热点：每行都执行 `get_genome_info` → 多次 `deepcopy` 嵌套元数据 + **每次都重跑** `_refresh_metadata_snapshot`
  （annotation partition 计数 ~30,000 次 `Path.exists`、specificity 目录检查），最后整表再 deepcopy 两次。

## 修复

1. **刷新签名缓存**：每个 genome 记录 `(genome_meta.json 的 (mtime_ns,size), 基因组目录 mtime_ns)` 签名；
   签名未变时直接返回已刷新快照并跳过 manifest 重算。目录 mtime 覆盖 annotation 分区/specificity 索引目录的增删改；
   元数据文件版本覆盖元数据/注释发布。删除窗口仍保留 `disk_version is not None` 守卫。
2. **列表快速路径**：列表用 `os.stat`（字符串路径，无 pathlib/resolver）验证签名，命中时只复制顶层 dict；
   `_list_cache` 只保存 id（兼容既有测试里注入 dict 的写法），避免 10,000 行整表 deepcopy 两次。
3. **分页/过滤 API**：`GET /api/v1/genomes` 新增可选 `limit`（1..500）、`offset`、`q`（大小写不敏感，匹配
   name/filename/annotation 文件名）；响应新增 `total`、`limit`、`offset`。无参数时仍返回全部行（保持兼容）。

## 结果（10,000 行合成库）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 服务层 `list_genomes` 热 P50 | 1,205–1,315 ms | **155–168 ms（7.8×）** |
| 服务层冷首调 | 2,626 ms | 2,018 ms |
| HTTP 全量列表 P50 / P95 | 2,002 / 2,120 ms | **546 / 633 ms（3.7×）**，5.48 MB |
| HTTP `?limit=50&offset=0` P50 / P95 | — | **191–211 / 194–220 ms**，**27,952 B** |
| HTTP `?limit=50&offset=9950` | — | 190 / 201 ms，28,027 B |
| HTTP `?q=strain 123&limit=50` | — | 199 / 288 ms，6,178 B（total=11） |
| HTTP `?q=E. coli&limit=50` | — | 199 / 207 ms（total=1,682） |
| 服务层 `list_genomes_page(limit=50)` | — | 138 / 144 ms（只复制请求页；全量构建仍 155–168 ms） |
| HTTP `?source=reference` | — | 206 / 224 ms（total=0；无参考资源的合成库） |

测量为同机（AMD EPYC 7763 / Python 3.14.8）TestClient 进程内请求，n=7；warm page cache。
HTTP 全量仍为 5.48 MB，因此列表页真正改观需要前端改用分页参数（见“仍开放”）。

## 正确性与回归

- 新增 `tests/test_genome_list_pagination.py`（10 项）：排序/缓存复用；元数据重写（mtime/size 变化）后刷新；
  外部新增 annotation partition（只改目录 mtime）后 `features_count`/`has_gff` 刷新；`rename_genome` 使列表缓存失效；
  分页 `total/offset/limit`、越界 offset、大小写不敏感 q、annotation 文件名匹配、非法参数 422、同名冲突标记跨页仍按全库计算。
- 定向回归：`test_genome_list_pagination + test_genome_delete_concurrency + test_genome_registry_pressure +
  test_genome_name_conflict_reporting + test_synthesis_derived_template_persistence + tests/benchmark/test_p1_library_scale.py`
  → **47 passed**（含 10,000 行库基准；`hot_p95 < 500 ms` 断言继续通过，实际远低于）。
- `ruff check primer3 tests`：All checks passed。

## 复现

```bash
# 造 10,000 个合成 genome（复用基准测试的生成器）并测服务层
.venv/bin/python docs/optimization/evidence/2026-10-18-genome-list-fast/bench_service_list.py
# 通过 TestClient 测 HTTP 全量/分页/过滤（脚本会在 .tool-tmp/list-http-root 建 uploads 软链）
.venv/bin/python docs/optimization/evidence/2026-10-18-genome-list-fast/bench_http_list.py
.venv/bin/python -m pytest tests/test_genome_list_pagination.py -q -o addopts=''
```

## 页缓存 TTL（同日第 5 轮）

第 4 轮之后仍有一个 138 ms 的页请求成本：每次请求都要对全库逐条做 2 次 `os.stat` 签名校验（10,000 行 = 20,000 次）。
第 5 轮增加**短 TTL 记录快照**：`list_genomes_page` 复用同一份已排序记录索引最多 **2 s**；任何服务层变更（上传/改名/删除/注释发布，
都会把 `_list_cache` 置空或改变 id 集）立即使其失效；`list_genomes()`（全量、既有调用方）仍走**逐请求即时刷新**路径，语义不变。
直接改磁盘的编辑最多滞后 2 s，属明确取舍，并有测试钉住（TTL 前后、服务变更立即失效、全量仍即时）。

| 指标（10,000 行） | 第 4 轮 | 第 5 轮（TTL 后） |
|---|---:|---:|
| 服务层 `list_genomes_page(limit=50)` | 138 ms P50 | **0.47 ms P50 / 0.49 ms P95** |
| 服务层 page + `q` 过滤 | ~166 ms | **8.6 ms P50 / 10.2 ms P95** |
| 服务层 page + `source=reference` | ~156 ms | **1.4 ms P50** |
| HTTP `?limit=50&offset=0` | 178 ms / 27,952 B | **6.0 ms / 27,952 B** |
| HTTP `?limit=50&offset=50` | ~178 ms | **5.9 ms** |
| HTTP `?limit=50&q=strain 123` | 206 ms / 6,178 B | **14.2 ms / 6,178 B** |
| HTTP `?limit=50&source=reference` | 206 ms | **5.0 ms**（total=0 的合成库） |
| HTTP 全量（兼容路径，TTL 记录 + 10,000 行复制/序列化） | 546–595 ms / 5.48 MB | 356 ms / 5.48 MB |

新增测试：TTL 内复用、TTL 过期后看到磁盘编辑、`rename_genome` 立即失效、`list_genomes()` 仍即时刷新（`tests/test_genome_list_pagination.py`）。

**同日第 9 轮**：TTL 过期后的重建不再重读全部 `genome_meta.json`，而是按「元数据文件 (mtime,size)」复用上一份索引
（一次 stat/行），并顺带扫描目录以发现外部增删；10,000 行合成库 TTL 过期后首页 **461.9 → 209.4 ms**。
新增 2 项测试（未变行不重读元数据、外部增删在 TTL 后可见），该文件共 **20 项**。

## 冷启动首页懒加载（同日第 8 轮）

TTL 快照解决热路径后，冷进程首次首页仍要 2.18 s：为排序/过滤 10,000 行对每行都做完整 manifest 刷新，而页面只返回 50 行。
第 8 轮改为**懒加载索引**：冷启动只读每行 `genome_meta.json` 的轻量字段（name/filename/annotation 文件名/resource 标记）做排序、
`q`/`source` 过滤与冲突计数，只对实际返回页行做完整刷新；`list_genomes()` 全量路径仍 eager 不变。
10,000 行合成库 fresh process：冷首页 **2,175.7 / 2,230.9 → 600.8 / 681.2 ms（约 3.2–3.6×）**，第二页（TTL 内）15.8 ms，
TTL 过期后首页 461.9 ms。详见 `../2026-10-18-library-cold-page/README.md`。

## 全量 eager 冷加载的刷新优化（同日第 10 轮）

`list_genomes()`（全量、设计页选择器使用）仍是逐行即时刷新路径。第 10 轮减少它每行的固定开销：

- **注释分区检查合并**：`_refresh_annotation_feature_count` 从 3 次 `manifest.json` 存在性检查（3 stat/行）
  改为对 genome 目录做 **1 次 `os.listdir`** 再按目录名判断；10,000 行库少约 20,000–30,000 次文件系统调用（无注释的常见行从 3 次降到 1 次）。
- **去掉冗余嵌套 deepcopy**：内部刷新链改为 `detach=False`（只替换顶层键，不改共享嵌套值），
  并在发布时让缓存直接持有本次调用私有的快照；原先冷行最多做 3 次嵌套 deepcopy，现在只在需要返回 detached 结果时做 1 次。
- **性能**（10,000 行合成库，cProfile 单次冷 `list_genomes`）：服务层 3.786 → **3.037 s（−20%）**；
  `posix.stat` 100,002 → **70,002**；`deepcopy` 调用 820k → **410k**；新增 10,000 次 `listdir`。
  fresh-process HTTP 全量：同脚本第 9 轮 4,313 ms → **4,057 ms**（−6%，宿主负载波动大，不作为干净的墙钟结论）。
- 冷首页/TTL 重建不受影响（仍 ~620 ms / ~218 ms）。新增 2 项测试（每 genome 目录只 listdir 一次、持久化计数缺失时仍能从 manifest 发现分区），该文件共 **22 项**。

## 前端接入（同日第 4 轮已完成）

`useGenomes({limit,offset,q,source})` 分页模式 + `GenomeLibraryPanel` 受控 `serverPaged` 模式 + 工作区状态已接入；
真实浏览器 120 行库：首屏 50 行/页码 1/3、下一页 2/3、搜索与来源过滤均走服务端，页响应 27,952 B。
见 `../2026-10-18-library-pagination-browser/README.md` 与 `../../2026-10-18-round4-library-pagination-frontend.md`。
列表首屏因此由「全量 5.48 MB + 546–595 ms」降为「~28 KB + 178–196 ms（HTTP）」。

## 未验证 / 仍开放

- 服务层页请求仍需 ~138 ms，主要是每请求对全库做 2 次 `os.stat` 签名校验（10,000 行 = 20,000 次）；
  若要在外部改动即时可见的前提下降到 <100 ms，需要 TTL/变更代际类方案，属产品取舍，本轮未做。
- 冷首调仍需 ~2.0 s（一次进程生命周期）；未做跨进程/多实例缓存。
- 未在真实 B73/烟草库上计时（合成数据无文件内容，仅元数据/目录结构）。
- 目录 mtime 只反映目录项变化；若外部工具原地改写 annotation 分区文件内容而不改目录项，刷新可能延迟到元数据或目录变化。
