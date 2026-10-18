# 2026-10-18 远程 RTT 分片上传 + 远程 gzip 墙钟证据

> 日期：2026-10-18（性能证据，任务 A/B）
> 状态：**测量完成**；本目录只含证据与测量脚本，**未改任何产品代码、未做 git 操作**
> 基线提交：`573ed9c`（`perf: complete accumulated optimization, audit and UI work`）
> 机器：AMD EPYC 7763（`nproc`=256）/ Linux 7.0.0-38-generic / Python 3.14.8
> 版本：fastapi 0.141.1、starlette 1.7.0、httpx 0.28.1、uvicorn 0.54.0
> 数据集指纹：真实库 3 个基因组（genome_id 即 FASTA 内容哈希，非合成库）：
> `52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11` = mazie_b73_v5_gnome（Zm-B73-REFERENCE-NAM-5.0，7.0 GB）、
> `dd3af60fd17f4c4c0a50d0d0e849ea6c226b6732b0f8b80836192fe7fc85c1ec` = Ntabacumvar_NtaSR1v1.0.fa（6.5 GB）、
> `fdc8c5db423929d9a959505284c21d82e9834ee90679636a786c26d13525ee2b` = Gmax_880_v6.0.fa（2.3 GB）

## 0. 结论摘要

| 任务 | 关键数字 | 判定 |
|---|---|---|
| A 串行 vs 有界 4 并发（模拟 ~77 ms RTT） | 12×256 KiB：2.128 s → 0.593 s（**3.59×**）；8×1 MiB：3.879 s → 1.029 s（**3.77×**）；失败 0 | 4 并发在有 RTT 的链路上确实省墙钟，收益接近 4 并发的理论上界 |
| A loopback 对照（无代理） | 12×256 KiB：0.094 s → 0.100 s；8×1 MiB：0.075 s → 0.086 s | 无 RTT 时 4 并发**略慢**，与"并发只买 RTT"的判断一致 |
| A 正确性（乱序到达 finalize） | 到达序 `[8,10,9,11,7,6,5,4,3,2,1,0]`，12/12 → 200；`/complete` 202 → job `completed` → samtools fai 索引成功 → DELETE 后 `total=0` | 服务端分片顺序无关语义在真实 HTTP + 延迟链路上成立 |
| B 远程 gzip 线缆字节 | 全量列表 80,465→15,280 B（5.27×）；summary 78,429→14,338 B（5.47×）；B73 features 172,175→7,566 B（22.76×）；B73 region 2,000,278→512,882 B（3.90×） | 远程确实拿到 4–23× 传输缩减 |
| B loopback 豁免 | 4 个端点 × `Accept-Encoding: gzip` 下 loopback 客户端 `content-encoding` 全为 `null`，字节数不变 | `_RemoteOnlyGZipMiddleware` 豁免仍然生效 |
| B 压缩 CPU 代价 | level 9：1.5 / 1.5 / 4.0 ms（80 KB 级）、**1366.4 ms**（2 MB DNA 序列） | 大 DNA 载荷上 level 9 是 1.37 s 的 CPU，远端 2 MB region 响应从 23 ms 变成 1448 ms |
| B 是否阻塞事件循环 | 4 个并发 gzip 请求总墙钟 1.509 s，串行 1 个 1.461 s | 压缩在 worker 线程并行，**不阻塞**事件循环（并发仍是吞吐，不是延迟） |

---

## 1. 任务 A：模拟远程 RTT 下的分片上传（串行 vs 有界 4 并发）

### 1.1 方法

- **真实后端**：`.venv/bin/python -m primer3.web --no-browser --host 127.0.0.1 --port 8826`，
  `PRIMER_DATA_DIR=$PWD/.tool-tmp/rtt-data`（新建、可写）。健康检查
  `GET /api/v1/health` → **HTTP 200** `{"status":"ok","service":"primer-web"}`。
- **延迟代理**：`docs/optimization/evidence/2026-10-18-remote-rtt-gzip/rtt_proxy.py`，
  监听 `127.0.0.1:8827` → 转发 `127.0.0.1:8826`。字节透明（不解析 HTTP），每读满 64 KiB
  在**每个方向** `await asyncio.sleep(0.025)`，标称 RTT ≈ 50 ms。
- **端点**（实读 `primer3/web/api/v1/genome.py`，不存在 `/api/v1/uploads/init`）：
  - init：`POST /api/v1/uploads`（form `filename`、`file_size`）→ `upload_id`、`chunk_size`
    （实测协商值 **4,194,304 B**，`Settings.chunk_size` 默认 4 MiB）；
  - 分片：`POST /api/v1/uploads/{upload_id}/chunks?chunk_index=i`（raw body，可选 `X-Chunk-SHA256`）；
  - 收尾用 **`DELETE /api/v1/uploads/{upload_id}`**。**没有调用 `/complete`**：finalize 会做拼接/展开/校验/哈希/索引，
    那测的是服务端计算而不是传输；`/complete` 的正确性由 §1.4 单独验证。
- **载荷**：确定性伪随机（不可压缩）字节，所有 run 完全相同；分片形状 12×256 KiB 与 8×1 MiB。
- **客户端**：httpx 0.28.1，keep-alive，`Limits(max_connections=16)`。
- **重复**：每格 **n=3**，run 顺序按 repeat 交替（serial→conc4 / conc4→serial）以抵消热身漂移。
  不是 n=1；仍未达到统计检验级别，见 §3。

### 1.2 代理 RTT 实测（keep-alive 小请求 `GET /api/v1/health`，n=12）

| 链路 | P50 | P95 | min | max | mean |
|---|---:|---:|---:|---:|---:|
| 经代理 8827（标称 ~50 ms） | **77.39 ms** | 77.95 ms | 77.16 ms | 77.97 ms | 77.48 ms |
| 直连 8826（loopback 对照） | 1.10 ms | 1.22 ms | 1.01 ms | 1.28 ms | 1.12 ms |

实测 77 ms > 标称 50 ms 的原因：延迟按"每方向每 64 KiB 读"施加，而一次 HTTP 请求/响应中
请求头与响应体通常分属不同 TCP 读批次，因此实际付了 3 次而非 2 次 25 ms。**下文所有"模拟 RTT"一律指这条 77 ms 实测链路。**

### 1.3 墙钟结果

| 载荷 | 模式 | n | 墙钟 (s) 逐次 | P50 | 成功率 |
|---|---|---:|---|---:|---|
| 12×256 KiB（3 MiB） | 严格串行 | 3 | 2.1194 / 2.1276 / 2.2570 | **2.128** | 36/36 分片 200 |
| 12×256 KiB | 有界 4 并发 | 3 | 0.5931 / 0.5903 / 0.5952 | **0.593** | 36/36 分片 200 |
| 8×1 MiB（8 MiB） | 严格串行 | 3 | 3.9262 / 3.8794 / 3.8763 | **3.879** | 24/24 分片 200 |
| 8×1 MiB | 有界 4 并发 | 3 | 1.0288 / 1.0320 / 1.0232 | **1.029** | 24/24 分片 200 |
| 12×256 KiB | 串行（**loopback 对照**） | 3 | 0.0939 / 0.0925 / 0.1384 | 0.094 | 36/36 |
| 12×256 KiB | 4 并发（loopback 对照） | 3 | 0.0996 / 0.0984 / 0.2084 | 0.100 | 36/36 |
| 8×1 MiB | 串行（loopback 对照） | 3 | 0.0753 / 0.0772 / 0.0732 | 0.075 | 24/24 |
| 8×1 MiB | 4 并发（loopback 对照） | 3 | 0.0847 / 0.0863 / 0.1063 | 0.086 | 24/24 |

- 12×256 KiB：**3.59×**（2.128 → 0.593）；8×1 MiB：**3.77×**（3.879 → 1.029）；**失败分片 0**，
  最大在飞请求数实测 = 4（`max_inflight` 字段），证明并发确实发生而不是串行退化。
- 观察：串行每分片 ≈ 177 ms ≈ 4×25 ms（256 KiB 上行）+ 77 ms（响应路径），与代理模型自洽；
  4 并发时 12 块 = 3 波 ≈ 3×约 195 ms ≈ 0.59 s。收益封顶在 4×（并发度上限），实测 3.6–3.8× 与理论一致。
- **loopback 对照里 4 并发反而慢 6–15%**：无 RTT 时并发只增加线程/连接与调度开销。
  这正是第 22 轮 `GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS = 9` 只在分块数 >8 时才并发的依据方向。
- 注意与前端策略的差异：`8×1 MiB` 这档真实前端仍会**串行**（分块数 ≤8 不启并发），本表照样测了 4 并发，
  只是说明"如果"启用能拿到什么，不代表现状。

### 1.4 正确性：乱序到达仍能 finalize（`upload_finalize_check.py`）

| 项 | 值 |
|---|---|
| 载荷 / 分片 / worker | 49,152 B（4 条 12,288 bp 合成 contig）/ 12×4,096 B / 4 |
| 到达顺序 | `[8,10,9,11,7,6,5,4,3,2,1,0]`（**乱序**，取队列尾部） |
| 分片状态 | `{"200": 12}` |
| 分片阶段墙钟（经代理） | 0.663 s |
| `POST /complete` | **202**，`{"job_id":…,"phase":"finalizing"}`，请求本身 0.084 s |
| 后台 finalize job | **`completed`**，`error=null`，`recovered=false` |
| 索引 | `index_backend=samtools`、`has_fai=true`、`seqids=[synthetic_0..3]` |
| 清理 | `DELETE /api/v1/genomes/{genome_id}` → 200 `deleted=true`；`GET /api/v1/genomes` → `total=0` |
| 残留暂存分片 | `.tool-tmp/rtt-data/tmp` 条目数 **0** |

### 1.5 原始结果

- `task-a-upload-rtt.json`（每 run 的 init/chunk/cleanup 墙钟、每分片 P50/P95/min/max、状态码分布、
  `max_inflight`、吞吐 MB/s、代理 RTT 探针）
- `task-a-finalize-check.json`（乱序 finalize 全过程）

### 1.6 "模拟 RTT" 与真实网络的区别（必读）

- 代理**只**注入传播延迟（每方向每 64 KiB 读 +25 ms）。它**没有**：带宽限制/整形、丢包、乱序抖动、
  TCP 拥塞控制与 BDP 效应、TLS 握手与握手 RTT、DNS、真实 WAN 的非对称 RTT、连接重建抖动。
- 因此上面 3.6–3.8× 是**在"延迟受限、带宽近乎无限"模型下**的收益。真实远程链路上：
  - 若带宽才是瓶颈（例如 1 MB/s 的上传链路），并发不会带来同等倍数收益，甚至因 4 条流共享带宽而收益更小；
  - 真实链路上每分片的实际耗时 = RTT + 字节/带宽 + 服务端处理，串行时这些是**相加**的，
    所以"串行墙钟 ≈ Σ(每块耗时)"这一前提在本代理下成立，在真实网络下依然成立（RTT 部分可并行，带宽部分不可）。
- 唯一可以外推的量级结论：**当每块上传时间 ≳ RTT 且链路带宽不是硬瓶颈时，有界 4 并发能拿到接近 4× 的上界收益。**

---

## 2. 任务 B：远程 gzip 墙钟（`_RemoteOnlyGZipMiddleware`）

### 2.1 方法

- 在进程内用 `httpx.ASGITransport(app=create_app(), client=("10.0.0.5", 12345))` 模拟**非 loopback** 客户端，
  对照客户端 `("127.0.0.1", 54321)`。`PRIMER_DATA_DIR=.tool-tmp/b73-data`（软链真实 `primer-data/uploads`）。
- 线缆字节 = `sum(len(c) for c in response.aiter_raw())`（未解压的真实传输字节）；
  客户端解压 = `gzip.decompress(线缆字节)`；解析 = `json.loads`；压缩 CPU = 对同载荷 `zlib.compress(level=9)`
  （Starlette `GZipMiddleware` 默认 `compresslevel=9`，应用未覆盖）。
- 每端点：冷请求单独记 1 次，统计用 **n=5** 暖请求；每 repeat 顺序在
  `远程 identity → 远程 gzip → loopback gzip → loopback identity` 与其逆序之间交替。

### 2.2 结果（真实 B73/烟草/大豆 3 基因组库）

| 端点（真实数据） | 客户端 | Accept-Encoding | Content-Encoding | 线缆字节 | 解码后字节 | 墙钟 P50 | 客户端解压 P50 | JSON 解析 P50 |
|---|---|---|---|---:|---:|---:|---:|---:|
| `/api/v1/genomes` | 远程 | identity | — | 80,465 | 80,465 | 5.70 ms | 0.00 ms | 0.27 ms |
| `/api/v1/genomes` | 远程 | gzip | **gzip** | 15,280 | 80,465 | 7.30 ms | 0.14 ms | 0.27 ms |
| `/api/v1/genomes` | loopback | gzip | **—（不压缩）** | 80,465 | 80,465 | 5.70 ms | 0.00 ms | 0.27 ms |
| `/api/v1/genomes?view=summary` | 远程 | identity | — | 78,429 | 78,429 | 5.80 ms | 0.00 ms | 0.25 ms |
| `/api/v1/genomes?view=summary` | 远程 | gzip | **gzip** | 14,338 | 78,429 | 7.30 ms | 0.13 ms | 0.25 ms |
| `/api/v1/genomes?view=summary` | loopback | gzip | **—（不压缩）** | 78,429 | 78,429 | 5.80 ms | 0.00 ms | 0.26 ms |
| `/api/v1/genomes/{B73}/features?limit=500` | 远程 | identity | — | 172,175 | 172,175 | 14,193 ms | 0.00 ms | 1.12 ms |
| `/api/v1/genomes/{B73}/features?limit=500` | 远程 | gzip | **gzip** | 7,566 | 172,175 | 14,015 ms | 0.25 ms | 1.12 ms |
| `/api/v1/genomes/{B73}/features?limit=500` | loopback | gzip | **—（不压缩）** | 172,175 | 172,175 | 14,396 ms | 0.00 ms | 1.14 ms |
| `/api/v1/genomes/{B73}/region?seqid=chr1&position=1000000&upstream=1000000&downstream=1000000` | 远程 | identity | — | 2,000,278 | 2,000,278 | 23.00 ms | 0.00 ms | 2.72 ms |
| 同上 | 远程 | gzip | **gzip** | 512,882 | 2,000,278 | **1,448.5 ms** | 4.84 ms | 2.55 ms |
| 同上 | loopback | gzip | **—（不压缩）** | 2,000,278 | 2,000,278 | 21.60 ms | 0.00 ms | 2.54 ms |

`Vary: Accept-Encoding, Origin` 在全部 16 个测量请求上一致正确。

| 端点 | identity | gzip | 压缩比 | 省下 | level 9 压缩 P50 | 盈亏平衡带宽（推导） |
|---|---:|---:|---:|---:|---:|---:|
| `/api/v1/genomes` | 80,465 | 15,280 | 5.27× | 65,185 B | 1.5 ms | ≈350 Mbit/s |
| `?view=summary` | 78,429 | 14,338 | 5.47× | 64,091 B | 1.5 ms | ≈346 Mbit/s |
| `features?limit=500` | 172,175 | 7,566 | 22.76× | 164,609 B | 4.0 ms | ≈330 Mbit/s |
| `region`（2 MB DNA） | 2,000,278 | 512,882 | 3.90× | 1,487,396 B | **1,366 ms** | ≈8.7 Mbit/s |

- 三个 JSON 列表端点：压缩成本 1.5–4.0 ms，客户端解压只要 0.13–0.25 ms，**几乎任何真实远程链路都划算**。
- `features?limit=500` 的 22.76× 是因为注释 JSON 高度重复；但它的 14 s 墙钟由服务端扫描主导，
  gzip 的 4 ms 完全淹没在里面，此端点上 gzip 不改变延迟、只改带宽。
- `region` 的 2 MB 载荷是 DNA 序列：`zlib level 9` 压 2 MB ACGT 要 **1.37 s**，把 23 ms 的响应变成 1448 ms。
  这是本轮唯一的"压缩比换延迟不划算"点：链路快于 ~8.7 Mbit/s 时 gzip 反而更慢。
  （ACGT 对 deflate 近乎高熵，低 level 或只压序列字段会便宜得多——**仅为观察，本轮不改产品行为**。）

### 2.3 压缩是否阻塞事件循环（`gzip_concurrency_probe.py`，2 MB region 端点）

| 模式 | Accept-Encoding | 批墙钟 P50 | 每请求折算 |
|---|---|---:|---:|
| 串行 1 条 | identity | 0.0313 s | 31.3 ms |
| 并发 4 条 | identity | 0.1694 s | 42.3 ms |
| 串行 1 条 | gzip | 1.461 s | 1.461 s |
| 并发 4 条 | gzip | **1.509 s** | 377 ms |

4 条并发 gzip 的总时间与 1 条几乎相同 ⇒ 压缩跑在 Starlette 的 anyio worker 线程里（`thread_minimum_size=131072`），
**不阻塞事件循环**；但单请求延迟仍然是 1.4 s，4 个并发用户各自多付 1.4 s CPU（这台机器 256 线程，线程不是瓶颈；
在 2–4 核的小主机上这一项会明显更差）。

### 2.4 冷请求（单独记录，未混入统计）

| 端点 | identity 冷 | gzip 冷 |
|---|---:|---:|
| `/api/v1/genomes` | **3.3729 s** | 0.0106 s |
| `?view=summary` | 0.0058 s | 0.0071 s |
| `features?limit=500` | 13.9216 s | 13.9861 s |
| `region`（2 MB） | 0.0264 s | 1.4242 s |

`/api/v1/genomes` 的 3.37 s 冷启动是本进程首次索引校验/清单读取，与 gzip 无关（该端点后续 gzip 冷样本已命中缓存）。

### 2.5 限制（必读）

- **ASGITransport 不是网络**：没有 RTT、没有带宽、没有 TCP/TLS，线缆字节是"传输层会给多少字节"的等价物，
  而墙钟是**纯服务端 + 客户端处理时间**。所以本节能回答"压缩是否值得"（字节 + CPU），
  **不能**回答"远程网络端到端能快多少"——那部分需要真实跨网测量，本轮未做（与第 15 轮的同一缺口一致）。
- **压缩耗时包含在响应墙钟内**，`zlib` 独立测量只是隔离估计，不等于中间件真实开销（线程调度、缓冲拷贝未计）。
- 重复样本是**暖缓存**（`index_cache_ttl_seconds=30`），不是每次都冷；冷样本单列于 §2.4。
- 每个格子 n=5，报告 P50/P95/逐次值；单次最快值**不作为结论**。

---

## 3. 与任务书前提的两处偏差（照实记录）

1. **"真实 B73 三个基因组，`?view=summary` 约 2.5 MB"不成立**。2.48 MB 这个数字来自第 15 轮的
   **10,000 行合成库**（`.tool-tmp/design-browser-10k/data` 现已清空，本机不存在）。真实 3 基因组库的
   `?view=summary` 只有 **78,429 B**，全量列表 80,465 B。为不把"几 MB 级 JSON"这一前提丢掉，
   本轮额外用**真实 B73 数据**加了两个端点：`features?limit=500`（172 KB）和
   `region?...upstream=1000000&downstream=1000000`（**2,000,278 B 真实响应**）。
2. **不存在 `POST /api/v1/uploads/init`**；实际 init 是 `POST /api/v1/uploads`（form 字段），见 §1.1。

## 4. 环境问题（已绕过，记录在案）

- **httpx 0.28.1 + Python 3.14.8 在本机无法默认构造 Client**：默认 `trust_env=True` 时
  `Client.__init__` 会构造 `URLPattern(None)`，httpx 0.28 自带的 URL 解析器在 3.14 上抛
  `InvalidURL: Invalid port: ':1]'`。仓库测试不受影响（`TestClient` 总是传入 transport，
  该分支不执行）。本目录所有脚本用 `trust_env=False` 绕过——这同时也是正确做法（本机设了
  `HTTP_PROXY/ALL_PROXY`，测量必须不经代理）。
- 后台进程不跨 Bash 调用存活（每个调用独立 PID 命名空间），因此后端/代理用受管后台作业启动，
  测完已全部停止。

## 5. 复现

```bash
# 后端（任务 A 专用空库）
PRIMER_DATA_DIR=$PWD/.tool-tmp/rtt-data PRIMER_OPEN_BROWSER=false \
  .venv/bin/python -m primer3.web --no-browser --host 127.0.0.1 --port 8826
# 延迟代理
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-rtt-gzip/rtt_proxy.py \
  --listen-port 8827 --target-port 8826 --delay 0.025
# 任务 A
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-rtt-gzip/upload_rtt_bench.py --repeats 3
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-rtt-gzip/upload_finalize_check.py \
  --chunk-bytes 4096 --chunks 12 --contig-length 12288 --reverse-order
# 任务 B（进程内 ASGI，无需起服务）
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-rtt-gzip/gzip_remote_bench.py \
  --data-dir .tool-tmp/b73-data --repeats 5
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-rtt-gzip/gzip_concurrency_probe.py \
  --data-dir .tool-tmp/b73-data
```

`.tool-tmp/b73-data/uploads` 是指向 `primer-data/uploads` 的软链（真实基因组），B 任务的
`PRIMER_DATA_DIR` 只读使用。

## 6. 文件清单

| 文件 | 作用 |
|---|---|
| `rtt_proxy.py` | 仅测量的 asyncio TCP 延迟代理（8827 → 8826，0.025 s/方向/64 KiB） |
| `upload_rtt_bench.py` | 任务 A：串行 vs 4 并发墙钟 + RTT 探针 + loopback 对照 |
| `upload_finalize_check.py` | 任务 A 正确性：乱序到达 → `/complete` → 索引 → 清理 |
| `gzip_remote_bench.py` | 任务 B：ASGI 远程/loopback × identity/gzip 的字节与墙钟 |
| `gzip_concurrency_probe.py` | 任务 B 追加：压缩是否阻塞事件循环 |
| `task-a-upload-rtt.json` | 任务 A 原始结果 |
| `task-a-finalize-check.json` | 任务 A finalize 原始结果 |
| `task-b-gzip-remote.json` | 任务 B 原始结果 |
| `task-b-gzip-concurrency.json` | 任务 B 并发探针原始结果 |

## 7. 未验证 / 仍开放

- **真实跨网络（宽带/VPN/公网/反代/CDN）的端到端墙钟未测**，本轮只是"模拟 RTT"与"进程内 gzip"。
- 任务 A 只覆盖**上传方向**；下载/导出方向的有界并发没有对应证据。
- 任务 A 未测大文件（4 GiB / 4 MiB 分片 = 1024 块）与中途断线、abort、多 worker 部分失败的重试语义。
- 任务 B 未覆盖：反代（X-Forwarded-For/代理自身为非 loopback 时的判定）、静态资源（JS/CSS/字体）再压缩 CPU、
  `Accept-Encoding: br` 等其他编码、`minimum_size=1024` 边界附近的小响应。
- 2 MB region 载荷上 level 9 的 1.37 s CPU 是个真实候选优化点（分级/只压序列字段/限制可压响应体上限），
  但**本轮不做任何产品改动**。
