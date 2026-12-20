# Security policy

> 状态：**参考** ｜ 更新：2026-11-05
> 支持的部署形态、数据敏感性与上报流程以本文件为准；使用与开发入口见
> [README](README.md)。

## Supported deployment model

Primer3 Workbench v4.0.0 is a **local-first, single-user application**. The
supported default is a loopback-only listener (`127.0.0.1`) or the supplied
Docker Compose mapping (`127.0.0.1:8000:8000`).

Do **not** expose this service directly to the Internet or a shared network:
it has no built-in account, authorization, or rate-limiting layer. A shared or
remote deployment must be placed behind an authenticated TLS reverse proxy,
with request-size/concurrency limits and an access-control policy appropriate
to the data being handled.

## Reporting a vulnerability

For this repository, report security issues to the repository owner
through a private GitHub security advisory or private contact channel. Do not
publish exploit details before a fix is available.

## Security boundaries

- Upload paths and biological file formats are validated, but uploaded genomes
  and sequences remain sensitive local research data.
- Primer-design output is computational guidance, not clinical or diagnostic
  validation. Experimental validation remains the user's responsibility.
