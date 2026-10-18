# 2026-10-18 大 JSON 响应压缩（仅远程调用方）

> 状态：已实施并通过测试/门禁；`GZipMiddleware` 的默认行为被改为**仅对非 loopback 客户端压缩**，
> 本地优先（localhost）路径不为零收益的传输支付压缩 CPU。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；10,000 个合成 genome；本机 HTTP（curl）。

## 问题

`GET /api/v1/genomes` 全量响应 5.58 MB、`?view=summary` 2.48 MB（10,000 行），未压缩。
对远程/反代/容器外访问，这是显著传输与浏览器解析成本；对 loopback 访问传输本来为零。

## 变更

`primer3/web/app.py` 新增 `_RemoteOnlyGZipMiddleware`（继承 FastAPI/Starlette `GZipMiddleware`，`minimum_size=1024`）：

- 非 loopback 客户端（`scope["client"]` 不是 127.0.0.1/::1/localhost/::ffff:127.0.0.1/0.0.0.0）→ 正常 gzip；
- loopback 客户端 → 跳过压缩，避免本地请求多付压缩 CPU（本机传输免费）；
- `Vary: Accept-Encoding, Origin` 由中间件/ CORS 正确给出；小体积响应仍按 `minimum_size` 规则。
- CORS 仍是最外层中间件（gzip 注册在其之前），跨域响应头不被压缩破坏。

## 结果（10,000 行合成库，本机 curl，3 次交替，间隔 2.5 s 迫使 TTL 过期）

| 端点 | identity 线缆字节 | gzip 线缆字节 | 压缩比 |
|---|---:|---:|---:|
| 全量 `GET /api/v1/genomes` | 5,575,219 B | **917,855 B** | **6.07×** |
| `GET /api/v1/genomes?view=summary` | 2,480,963 B | **363,748 B** | **6.82×** |

本机 loopback 墙钟（同脚本，仅供取舍参考）：全量 identity 0.63–0.76 s vs gzip 0.79–0.81 s；
summary identity 0.36–0.51 s vs gzip 0.42–0.45 s——**压缩在 loopback 上略慢（CPU）**，这正是把压缩限制到远程客户端的原因。
远程网络的实际墙钟收益未在本机测量（不声称）。

## 测试

`tests/test_api_response_compression.py`（5 项）：TestClient（非 loopback）大列表/summary 有 `content-encoding: gzip` 且 JSON 正确；
`Accept-Encoding: identity` 不压缩；`TestClient(client=("127.0.0.1", …))` loopback 不压缩；小错误 JSON 仍可正确解码。

## 复现

```bash
# 1) 准备 10k 合成库并启动（见 summary 证据/基准脚本）
# 2) 运行
docs/optimization/evidence/2026-10-18-gzip-remote/bench.sh http://127.0.0.1:8799
# 3) 测试
.venv/bin/python -m pytest tests/test_api_response_compression.py -q -o addopts=''
```

## 未验证 / 限制

- 远程/跨网络/反代环境的实际墙钟与 CDN 行为未测；仅测了线缆字节与 loopback 取舍。
- 静态资源（JS/CSS/字体）也会被同一中间件按 `minimum_size` 处理；字体/已压缩二进制有少量再压缩 CPU 成本，未单独测量。
- 压缩仅对 `client` 地址判断；若部署在反向代理后且代理地址不是 loopback（例如 Docker 网桥），会被视为远程并压缩（符合预期），
  但若代理未正确传递客户端/自身地址，判定可能与真实客户端不同。
