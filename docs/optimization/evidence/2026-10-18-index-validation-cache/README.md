# 2026-10-18 FASTA 索引校验缓存（真实数据上的坐标读取）

> 状态：已实施并通过门禁；真实参考基因组只读测量。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；`primer-data` 三个真实参考基因组。

## 问题

`GenomeService._load_index` 每次坐标读取都执行 `index_source_matches`。当索引记录了
`metadata.source.sha256`（新版本索引）时，该校验会调用 `payload_sha256`。

**第 27 轮更正**：`payload_sha256` 自带进程级摘要缓存（stat 身份 key），所以只有**进程内第一次读取（或 stat 变化后第一次）**
才做整份 SHA-256（烟草 4.4 GiB 实测 3,712.7 ms）；之后即使关闭索引缓存，重复读取也只有 **~8–10 ms**
（`load_index` JSON 解析 + 校验调用）。索引缓存的作用是把重复读取降到 **0.3 ms**，并让并发首读只校验一次。
直接测量：`index_source_matches` 烟草首次 3,712.7 ms；`PRIMER_INDEX_CACHE_TTL_SECONDS=0` 时两次读取 9.57/8.12 ms
（详见 `../2026-10-18-index-cache-ttl-and-memory/`）。

## 变更

`GenomeService` 增加进程内**已验证索引缓存**（`_index_cache`）：

- key = `(genome_id, index mtime_ns/size, payload size/mtime_ns)`；`OrderedDict` LRU（上限 8）+ `threading.Lock`；
- 命中且未过 TTL（`_INDEX_CACHE_TTL_SECONDS = 30`）→ 直接返回索引，跳过 `load_index` 与整份 SHA；
- 重新索引/替换 payload 会改变 stat → 立即失效并重新校验；`delete_genome` 清理对应条目；
- 取舍：**原地改写 payload 且恢复旧 mtime** 的情况最多可能滞后 30 s 才被发现（原先每次读取都校验）。
  这是为把 4.4 GiB 的重复哈希从每次读取降为每 TTL 一次而做的显式取舍。

## 结果（真实数据，同一 service 实例，read-only）

| 基因组 | 索引 sha 指纹 | 首次读取（冷缓存） | 第二次读取（缓存命中） |
|---|---:|---:|---:|
| `52f066…` B73 maize | 无 | 3.3 ms | **0.28 ms** |
| `dd3af6…` tobacco | 有（4.4 GiB） | **3,923.2 ms**（进程首次 SHA） | **0.31 ms**（TTL=0 时 ~8–10 ms） |
| `fdc8c5…` soybean | 无 | 0.4 ms | **0.23 ms** |

三次读取长度一致（200 bp）。烟草进程首次读取 3.9 s（一次 SHA）；重复读取从「关闭索引缓存时 ~8–10 ms」变为「TTL 内 0.31 ms」。

## 测试

`tests/test_genome_index_cache.py`（4 项）：第二次读取复用校验结果（`index_source_matches` 只调一次）；
索引文件变化后重新校验；payload 追加后仍以「FASTA changed after indexing」拒绝；TTL 过期后重新校验。
定向回归（索引缓存 + `test_p1_genome_dir_no_litter` + feature store + 列表分页）：**69 passed**。

## 复现

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python docs/optimization/evidence/2026-10-18-index-validation-cache/bench.py
.venv/bin/python -m pytest tests/test_genome_index_cache.py -q -o addopts=''
```

原始结果：[result.json](result.json)；脚本：[bench.py](bench.py)。

## 第 25 轮加固（同日）

- **并发首读只校验一次**：`_index_cache_load_lock` 串行化 cache miss，多个线程同时首次读取同一 genome 时
  只有第一个执行 `load_index` + SHA 校验，其余等待后命中缓存（此前会各自校验/哈希）；
- **新索引立即入缓存**：`index_genome` 写完 `fasta_index.json` 后调用 `_remember_validated_index`，
  本进程紧接着的首次坐标读取不再重复整份 SHA（索引刚由同一 payload 构建，stat 身份仍防替换/重索引）；
- **LRU 上限**：超过 `_INDEX_CACHE_MAX_ENTRIES = 8` 时淘汰最久未用条目，被淘汰的 genome 下次读取重新校验。
- 新增 3 项测试（并发共享一次校验、新建索引首读不重哈希、LRU 淘汰后重校验），`tests/test_genome_index_cache.py` 共 **7 passed**。

## 未验证 / 限制

- 单机/warm page cache；未做并发读取压测（缓存有锁，理论上是短临界区）。
- 30 s TTL 的取舍见上；若需要「每次读取都校验整份 SHA」，需接受烟草每次 ~3.9 s 的成本。
- 未测 BGZF 索引 sha 指纹场景（同一代码路径）；未测多个 genome 超过 LRU 8 的淘汰行为。
