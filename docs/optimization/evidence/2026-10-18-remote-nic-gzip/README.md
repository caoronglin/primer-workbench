# 2026-10-18 真实网卡路径 gzip 与 RTT 交叉点（实测）

> 日期：2026-10-18（第 51 轮，测量）
> 状态：**真实 socket 路径已验证**；**延迟模型（纯 latency）未验证**（代理端断连，见 §6）
> 基线提交：`b353a19`；无产品代码改动
> 环境：AMD EPYC 7763 / 256 核 / HPC20D509 / Linux 7.0.0-38-generic；Python 3.14.8；httpx 0.28.1；FastAPI 0.141.1 / Starlette 1.7.0 / uvicorn 0.54.0
> 数据：真实 B73 v5 v5（`.tool-tmp/real-check/data/uploads` → `primer-data/uploads`），3 个基因组

## 1. 为什么必须重做第 49 轮

第 49 轮的"远程"是用 `httpx.ASGITransport(client=("10.0.0.5", ...))` 在**进程内**伪造对端 IP，
`rtt_proxy.py` 是自写的 asyncio 延迟代理。两者都没有经过真实网卡与内核 TCP 栈。
本轮把两端都换成真实路径：

- 后端绑定 `0.0.0.0:8832`（**同一进程**同时在 `127.0.0.1:8832` 与 `10.133.20.92:8832` 可达）；
  中间件按**观察到的对端 IP** 决定是否压缩，于是同一个服务端可构成对照组。
  （只绑定网卡地址会让 `127.0.0.1` 上没有监听，无法做对照组——这正是上一轮布局失败的原因。）
- 客户端 `httpx.Client(trust_env=False)`，`NO_PROXY=*`。本机设了
  `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY=http://127.0.0.1:10808`，不关掉代理就会测到代理服务器而不是后端。

网卡（原文见 `raw/stage1-network.json`）：`eno8303 UP 10.133.20.92/22`、`tailscale0 100.77.182.76/32`。
实测 RTT（同主机，n=30，keep-alive）：

| 目标 | P50 | P95 |
|---|---:|---:|
| HTTP `127.0.0.1:8832` | 1.0387 ms | 4.5247 ms |
| HTTP `10.133.20.92:8832` | 1.0938 ms | 1.2979 ms |
| TCP 握手 loopback / 网卡 | 0.0341 / 0.0356 ms | 0.0542 / 0.0449 ms |

**同主机不同网卡 IP ≠ 跨主机**：网卡地址上的请求仍由本机协议栈回环，这个 1.09 ms 只能证明
"非 loopback 对端 IP 会让中间件走 gzip 分支"，不能外推广域网。

## 2. 四个端点 × loopback/NIC × identity/gzip（n=5，真实 B73）

服务端 `x-response-time` 是服务端自计时，`wall_ms` 是客户端下载墙钟。

| 端点 | 客户端 | 线上字节 | `Content-Encoding` | `Vary` | wall P50 | `x-response-time` P50 | 客户端解压 P50 | 客户端 JSON 解析 P50 | `zlib(level=9)` CPU P50 |
|---|---|---:|---|---|---:|---:|---:|---:|---:|
| `/api/v1/genomes` | loopback gzip | 80,465 | 无 | `Origin` | 5.93 ms | 5.1 ms | 0 | 0.29 ms | 1.50 ms |
| `/api/v1/genomes` | loopback identity | 80,465 | 无 | `Origin` | 6.01 ms | 5.2 ms | 0 | 0.33 ms | 1.51 ms |
| `/api/v1/genomes` | **NIC gzip** | **15,280** | **gzip** | `Accept-Encoding, Origin` | 7.55 ms | 5.1 ms | 0.19 ms | 0.31 ms | 1.49 ms |
| `/api/v1/genomes` | NIC identity | 80,465 | 无 | `Accept-Encoding, Origin` | 6.05 ms | 5.1 ms | 0 | 0.49 ms | 1.50 ms |
| `/api/v1/genomes?view=summary` | loopback gzip | 78,429 | 无 | `Origin` | 5.78 ms | 5.0 ms | 0 | 0.25 ms | 1.39 ms |
| `/api/v1/genomes?view=summary` | **NIC gzip** | **14,338** | **gzip** | `Accept-Encoding, Origin` | 7.25 ms | 4.9 ms | 0.17 ms | 0.24 ms | 1.51 ms |
| `/genomes/{gid}/features?limit=500` | loopback gzip | 172,175 | 无 | `Origin` | 14,686.77 ms | 14,685.1 ms | 0 | 1.20 ms | 4.33 ms |
| `/genomes/{gid}/features?limit=500` | **NIC gzip** | **7,566** | **gzip** | `Accept-Encoding, Origin` | 14,820.32 ms | 14,813.2 ms | 0.38 ms | 1.17 ms | 4.31 ms |
| `/genomes/{gid}/region?…`（2 MB DNA） | loopback gzip | 2,000,278 | 无 | `Origin` | 24.96 ms | 22.7 ms | 0 | 3.82 ms | **1,465.84 ms** |
| `/genomes/{gid}/region?…` | **NIC gzip** | **512,882** | **gzip** | `Accept-Encoding, Origin` | **1,498.22 ms** | 22.5 ms | 6.82 ms | 4.76 ms | 1,471.53 ms |

可以断言的三件事：

1. **loopback 客户端即使 `Accept-Encoding: gzip` 也不压缩**，且 `Vary` 只有 `Origin`；
   非 loopback 客户端则压缩，`Vary` 正确变成 `Accept-Encoding, Origin`——中间件的豁免判定在真实网卡路径上成立。
2. **压缩比**：列表 5.27× / 5.47×，features 22.76×，region DNA 3.90×（与第 49 轮进程内模拟数值一致）。
3. **region 的 gzip 代价是服务端 CPU，不是客户端**：服务端 `x-response-time` 在 gzip 开关两侧都是 ~22.5 ms，
   客户端多花的 1,473 ms 全部是下载被压小的字节所用的压缩时间（`zlib level=9` 单独测得 1,465.84 ms 与之吻合）。
   也就是说 **LAN 上（~1 ms RTT）远程用户拿到的 2 MB region 响应，多等约 1.47 s 什么也换不到**。

## 3. RTT 注入交叉点（chunk 模型，真实 socket）

chunk 模型：载荷按 64 KiB 分段，每段付一次单程延迟 `D`，等效带宽 `B = 64 KiB / D`。
路径：客户端 → RTT 代理（网卡地址）→ 后端（网卡地址，所以后端确实压缩）。原始数据 `raw/stage3-rtt.json`。

| 单程注入 D | 实测代理 RTT P50 | region gzip P50 | region identity P50 | delta（gzip−identity） | 谁赢 |
|---:|---:|---:|---:|---:|---|
| 20 ms | 92.60 ms | 1,792.5 ms | 731.6 ms | **+1,060.9 ms** | identity |
| 60 ms | 174.73 ms | 2,099.6 ms | 2,024.3 ms | +75.3 ms | identity |
| 80 ms | 213.37 ms | 2,277.5 ms | 2,659.6 ms | −382.1 ms | **gzip** |
| 100 ms | 254.73 ms | 2,456.4 ms | 3,297.8 ms | −841.4 ms | **gzip** |
| 120 ms | 295.74 ms | 2,646.3 ms | 3,951.5 ms | −1,305.2 ms | **gzip** |

**实测交叉点（region 2 MB）**：单程注入 **63.29 ms**（= 实测代理 RTT **181.09 ms**），等效带宽 **8.28 Mbit/s**。
括号内 60–80 ms 两点之间线性插值。

`features?limit=500`（172 KB）交叉更早：单程 **42.22 ms**（实测 RTT 138.22 ms），等效带宽 **12.42 Mbit/s**。

对照（不走代理，直接网卡 IP，RTT ≈ 1.09 ms）：region gzip 1,516.4 ms vs identity 31.9 ms（**gzip 输 1,484.5 ms**），
features gzip 14,947.4 ms vs identity 14,988.5 ms（基本持平，因为 features 自身就要 14.7 s）。

结论与第 49 轮的推算值（~8.7 Mbit/s）在同一量级，但现在是**实测墙钟**，不是解析式。

## 4. 对产品决策的含义（仅陈述，不在本轮改代码）

`_RemoteOnlyGZipMiddleware` 对**任何非 loopback 客户端**无条件压缩，包括 2 MB 的 DNA region：
在快链路上这是纯负收益（服务端 +1.47 s CPU，远端用户 +1.47 s 墙钟）；
收益只在等效带宽低于 ~8.3 Mbit/s（region）或 ~12.4 Mbit/s（features）时才转正。
第 15 轮引入该中间件时的"远程省流量"结论只在慢链路成立——这一点此前没有实测支撑。
是否按载荷大小/压缩比设阈值属于产品决策，需单独设计与验证，**本轮未实施**。

## 5. 复现

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-nic-gzip/stage1_network.py   # 网络与 RTT
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-nic-gzip/stage2_gzip.py      # 四端点 × loopback/NIC
.venv/bin/python docs/optimization/evidence/2026-10-18-remote-nic-gzip/stage3_rtt.py       # RTT 交叉点
```

三个脚本都自己拉起后端与代理并在退出时 kill；端口残留检查写在各阶段的 `port_residue`
（本轮 8832 / 8834 / 8841 / 8842 均确认无残留监听）。

## 6. 未验证 / 限制

- **纯 latency 模型（无带宽限制，只延迟首字节）两个档位都失败**：`RemoteProtocolError: Server disconnected
  without sending a response`，代理端在 delay=20/60 ms 时直接断开。原文错误保留在
  `raw/stage3-rtt.json` 的 `latency_model_levels[].failed`。chunk 模型已完整跑完，结论不受影响。
- 延迟注入是**应用层 `asyncio.sleep`**，不等价 tc/netem：没有丢包、乱序、抖动、拥塞控制、TCP 慢启动、TLS。
- 客户端与服务端同主机，注入延迟之外的真实 RTT 约 1.09 ms；**没有任何跨主机或广域网数据**。
- `n=5`，报告的是 P50；单次 wall 抖动见 `raw/*.json` 的 samples 数组。压缩 CPU 用 `zlib level=9` 单独测，
  与中间件实际使用的压缩等级是否一致未核对（中间件未暴露等级）。
