<p align="center">
  <img src="docs/assets/hero-banner.svg" alt="Primer3 Workbench Banner" width="100%" />
</p>

# Primer3 引物设计平台 / Primer3 Workbench v4.0.0

> **Primer3 2.6.1 (C) 核心 · Go 高并发后端 · MYGO 原生桌面 GUI · React 19 + Tailwind CSS v4 科研界面**
>
> **Authentic Primer3 2.6.1 (C) Core · High-Concurrency Go Backend · MYGO Native Desktop GUI · React 19 + Tailwind CSS v4 Scientific UI**

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-1677ff?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Core](https://img.shields.io/badge/Primer3-2.6.1%20(C)-0958d9)](https://primer3.org/manual.html)
[![Backend](https://img.shields.io/badge/Go-1.27%20(CGO%3D0)-00ADD8?logo=go&logoColor=white)](go.mod)
[![Desktop](https://img.shields.io/badge/GUI-MYGO%20v0.11.1-52c41a)](https://github.com/egoist/mygo)
[![Frontend](https://img.shields.io/badge/UI-React%2019%20%2B%20Tailwind%20v4-1677ff)](frontend/package.json)

---

## 核心特性 / Highlights

- **原汁原味 Primer3 2.6.1 (C) 引擎**：直接由 Go 持久进程池（Boulder-IO stdin/stdout 管道）调度官方 `primer3_core`、`oligotm`、`ntthal` 与 `amplicon3_core`，零精度折损。
- **纯 Go 桌面应用框架 MYGO (`CGO_ENABLED=0`)**：使用 [`github.com/egoist/mygo`](https://github.com/egoist/mygo) 调用系统原生 WebView，实现双模式交付（原生桌面端 `primer-desktop` + 无头 Web 服务 `primer-server`），无需打包 Electron 或 Python 运行时。
- **现代科研界面**：React 19 + Tailwind CSS v4 + Radix UI + TanStack Query/Virtual + Zod，轻量、响应式、支持深色主题与中英文界面。
- **科学诚实原则**：特异性检查默认显式开启（`not_requested`），未安装 NCBI BLAST+ 或 Bowtie 时绝不伪造 `pass`；严格区分 Primer3 0-based 半开区间 `[start, end)` 与 GFF3 1-based 闭区间 `[start, end]`；密码子优化输出均经过独立重翻译复核。
- **本地优先与安全加固**：默认仅绑定回环地址 `127.0.0.1`（序列绝不上传云端），内置 CORS 白名单、Boulder-IO 换行注入拦截、`SafeJoin` 路径穿越防护、CSV 公式注入转义与 HTTP 安全响应头。

---

## 系统架构 / Architecture

```mermaid
flowchart LR
  subgraph UI["React 19 + Tailwind CSS v4 Frontend (Embedded via go:embed)"]
    A["Primer Design / Batch / Thermo / Cloning / Synthesis / Methylation"]
    B["Genome Context / Specificity / Template Library"]
    C["Local Draft Cache (IndexedDB) + i18n (ZH/EN)"]
  end

  subgraph App["Go 1.27 Runtime (CGO_ENABLED=0)"]
    M["MYGO Native WebView (cmd/primer-desktop)"]
    S["HTTP API v1 + Loopback & Security Middleware (cmd/primer-server)"]
    P["Persistent Primer3 C Worker Pool + Bounded LRU Cache"]
    G["Streaming FASTA (.fai O(1) Seek) / REBASE Digest / Codon Verifier"]
  end

  subgraph Core["Official Primer3 2.6.1 (C)"]
    C1["primer3_core"]
    C2["oligotm / ntthal / amplicon3_core"]
  end

  M --> S
  UI --> S
  S --> P
  S --> G
  P -->|"Boulder-IO Pipe"| C1
  P -->|"Thermodynamics & Melt Curve"| C2
```

---

## 快速开始 / Quick Start

### 1. 一键编译（源码构建）
需要本机已安装 `gcc`/`make`、`Go 1.27.4+`、`Node.js 22+`、`pnpm 12+`。

```bash
# 编译 Primer3 2.6.1 C 引擎 + 前端 + Go 桌面/服务端二进制
make all

# 启动 MYGO 原生桌面客户端
make desktop

# 或启动无头 Web 服务端（默认 http://127.0.0.1:8000）
make run
```

### 2. Docker 本地运行（仅监听本机回环）
```bash
docker compose up -d --build
# 访问 http://127.0.0.1:8000
```

### 3. 测试、审计与性能基准
```bash
make test    # Go 生物学/功能/安全/竞态测试 (-race) + 前端 Vitest
make lint    # go vet + 前端 ESLint
make bench   # Primer3 C 进程池微基准测试
```

---

## 真实生物学验证 / Real Biological Validation

所有验证均以 `go test -v -race ./...` 自动化运行，详情见 [`docs/BIOLOGY_VALIDATION.md`](docs/BIOLOGY_VALIDATION.md)：

| 验证项目 | 标准/实测基因 | Primer3 2.6.1 C 实测结果 | 偏差 / 状态 |
| :--- | :--- | :--- | :--- |
| **热力学标准集 (SantaLucia 1998)** | `polyA` / `polyT` (20 bp) | `41.5085°C`（标准值 `41.5085°C`） | `Δ = 0.000000°C` (PASS) |
| **热力学标准集 (SantaLucia 1998)** | `polyG` / `polyC` (20 bp) | `77.8278°C`（标准值 `77.8278°C`） | `Δ = 0.000000°C` (PASS) |
| **发卡二级结构 (`ntthal`)** | `CCGCAGTAAGCTGCGG` | `Tm = 75.23°C`, `ΔG = -5553.0 cal/mol` | 精确匹配 (PASS) |
| **人源看家基因设计** | *Homo sapiens* GAPDH (`NM_002046.7`) | 5 对候选；最优 `307 bp`, `Tm = 59.97 / 60.03°C`, `Penalty = 0.0626` | 坐标与反向互补 100% 校验通过 |
| **病毒 TaqMan qPCR 设计** | SARS-CoV-2 N-gene (`NC_045512.2`) | 扩增子 `138 bp`, `F = 60.04°C`, `R = 59.97°C`, 探针 `Tm = 66.30°C` | 探针严格位于引物区间内 (PASS) |
| **克隆酶切与密码子优化** | 环状 EcoRI+BamHI / GFP (*E. coli*) | 环状片段总和严格守恒；GFP 重翻译 100% 一致、0 禁用酶切位点 | 独立复核通过 (PASS) |

---

## 极端性能与安全测试 / Performance & Security

完整测试方法与安全边界见 [`docs/PERFORMANCE_SECURITY.md`](docs/PERFORMANCE_SECURITY.md)：

- **单次 Primer3 C 设计延迟 (`BenchmarkPrimer3DesignPool`)**：`8.57 ms/op`（`40.4 KB/op`, `157 allocs/op`）
- **5 Mbp 基因组特异性扫描 (`BenchmarkScreen5MbpGenome`)**：`4.40 ms/op`（`337 KB/op`, `172 allocs/op`）
- **100,000 bp FASTA 流式索引与随机读取**：建立 `.fai` 索引 `1.78 ms`；500 次 O(1) 随机切片 `32.6 ms`
- **安全测试**：Boulder-IO 换行注入拦截、CORS 非法来源拒绝（`403`）、`SafeJoin` 路径穿越拦截、CSV 公式注入前缀转义（`=`, `+`, `-`, `@`）、安全响应头（`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`）全量通过。
- **前端质量门禁**：Vitest 94 个测试文件 / 696 个用例通过，ESLint 0 warning。

---

## 目录结构 / Project Structure

```text
├── cmd/
│   ├── primer-desktop/     # MYGO 原生桌面端入口 (CGO_ENABLED=0)
│   └── primer-server/      # 无头 HTTP API 与嵌入式前端服务入口
├── internal/
│   ├── api/                # REST API v1 路由、实时 E2E 与安全测试
│   ├── primer3/            # Primer3 2.6.1 C 持久进程池、Boulder-IO、热力学与生物学测试
│   ├── genome/             # 流式 FASTA (.fai) 索引、GFF3/GTF/BED 解析与内置示例
│   ├── cloning/            # 36 种 REBASE Type-II 虚拟酶切与环状向外扩增
│   ├── synthesis/          # 多宿主密码子优化（1-codon 回溯）与独立重翻译验证
│   ├── methylation/        # 重亚硫酸盐转化、CpG 岛检测与 MSP/BSP 引物设计
│   ├── specificity/        # 诚实的 BLAST+/Bowtie 探测与本地错配脱靶扫描
│   ├── presets/            # 科研参数预设库（常规 PCR、qPCR、高 GC、克隆等）
│   ├── jobs/               # SSE 后台任务管理、取消与重启状态恢复
│   └── security/           # 回环守卫、CORS、SafeJoin、Boulder 清洗、CSV 转义
├── frontend/               # React 19 + Tailwind CSS v4 + Radix UI 源码
├── web/                    # go:embed 静态资源挂载（构建产物位于 web/dist）
├── third_party/primer3/    # 官方 Primer3 2.6.1 C 源码与热力学参数表
├── docs/                   # 架构设计、生物学验证报告、性能与安全报告
├── .github/workflows/      # CI 自动测试与跨平台 MYGO 发布流水线
├── Makefile                # 一键构建、测试与运行命令
├── Dockerfile              # 多阶段容器镜像
└── docker-compose.yml      # 本地回环部署编排
```

---

## 文档索引 / Documentation

- [架构设计说明 (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [真实生物学验证报告 (`docs/BIOLOGY_VALIDATION.md`)](docs/BIOLOGY_VALIDATION.md)
- [极端性能与安全审计报告 (`docs/PERFORMANCE_SECURITY.md`)](docs/PERFORMANCE_SECURITY.md)

## License

Primer3 2.6.1 C source under `third_party/primer3/` is licensed under GPLv2 (see upstream Primer3 license). Application code follows the repository license.
