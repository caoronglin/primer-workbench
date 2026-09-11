# Primer3 Workbench 项目架构与工具选型

## 1. 目标与边界

Primer3 Workbench 是一个由 Python/FastAPI 服务、Primer3 引擎适配层和 React/Vite 客户端组成的本地优先工作台。大型 FASTA、GFF3/BED 和 BLAST 数据库属于持久化工作区资源；浏览器只提交任务并订阅 Host 的任务状态，不承担索引或长时间计算。

工具的职责边界如下：

- **Primer3**：引物设计、热力学计算、发卡/二聚体/末端稳定性。
- **Bowtie 1**：短引物的快速 mismatch/off-target 筛查，以及保留的 10 KB 窗口规则。
- **NCBI BLAST+**：全基因组短序列局部比对和 Primer-BLAST 风格的 forward-plus/reverse-minus 产物配对。
- **samtools/HTSlib FAIDX**：FASTA 的标准随机访问索引（.fai）。
- **SeqKit**：可选的 FASTA/Q 管理和 faidx 后端；不替代 BLAST 或注释索引。
- **Python streaming fallback**：没有外部二进制时保证可移植性；只扫描文件，不把整个 FASTA 读入内存。

计算特异性是筛查证据，不是 PCR 实验结论。3′ mismatch、单个位点或 BLAST 命中都不应直接解释为固定的 PCR 成功/失败概率；MIQE、样本质量和实验验证仍需单独记录。

## 2. 目录职责

~~~text
primer3/
├── web/
│   ├── api/v1/                 # FastAPI 路由、请求校验、任务提交
│   ├── schemas/                # 可复用的 Pydantic 请求/响应模型
│   ├── services/               # 业务编排；外部进程在 worker 中运行
│   ├── genome/
│   │   ├── fasta_stream.py     # JSON 索引、FASTA 随机区间读取、流式记录
│   │   ├── fasta_indexer.py    # samtools/SeqKit/Python 后端选择与 .fai 解析
│   │   ├── gff_parser.py       # GFF3/GTF/BED 解析与区间查询
│   │   ├── feature_store.py    # 按 seqid 分区的注释持久化
│   │   ├── promoter.py         # CDS/启动子区域和 Primer3 参数构造
│   │   └── orf.py              # 六框 ORF 扫描与翻译（纯 Python，独立于 Rust 实现）
│   ├── primer3_adapter.py      # bindings/core 的统一 Primer3 runner
│   ├── data/primer3_params.json# 内置参数注册表（随包发布）
│   ├── workers.py              # CPU/外部命令任务、进度和取消
│   ├── storage/                # content-addressed upload 和工作区路径
│   └── repositories/           # 上传/任务等持久化接口
├── frontend/src/
│   ├── features/               # design、thermo、specificity、results 等页面
│   └── shared/                 # API client、i18n、共用组件
├── crates/                     # Rust 原生加速层（primer-core + PyO3 primer-py）
├── src-tauri/                  # 桌面壳/打包集成
├── bin/                        # 第三方工具与平台发布资产
│   ├── blast/                  # NCBI BLAST+ archives（仅构建时下载）
│   ├── bowtie/                 # 可选 Bowtie 1 staged payload
│   ├── samtools/               # 可选 samtools/HTSlib staged payload
│   ├── seqkit/                 # 可选 SeqKit staged payload
│   └── tools-manifest.json     # 版本、来源和目标平台清单
├── primer3/web_assets/         # 发布时由 frontend/dist 同步的静态资源
├── tests/                      # backend/API/回归测试
└── docs/                       # 设计、工具选型和实验说明
~~~

### Rust 加速层

`crates/` 是可选的原生加速层，**不是**大 FASTA 的默认路径（默认仍是
samtools/SeqKit/Python 三级后端，见 §3）。

~~~text
crates/primer-core/src/
├── lib.rs       # crate root + 桥接用扁平接口（gc_sliding/tm_wallace/pack_seq/…）
├── seq.rs       # complement、reverse_complement、GC、Hamming
├── kmer.rs      # 2-bit 打包 k-mer 索引，支持双链与符号化坐标
├── fasta.rs     # 流式解析 + .fai 兼容索引 + 随机区间读取
├── orf.rs       # 六框 ORF 扫描（可配置起始/终止密码子）
├── errors.rs    # 唯一的 PrimerError
└── gpu.rs       # wgpu 滑窗（当前为 CPU 桩，无加速）
~~~

接入方式：`primer3/_rust.py` 是唯一入口，有原生 wheel 时调用 `primer_py`，
否则回退到纯 Python。调用点不需要知道自己走的是哪条路径。

当前唯一接入的真实调用点是 `services/methylation_service.py` 的 CpG 岛扫描：
用 O(n) 滚动 GC 窗口替代 O(n·window) 的逐窗重算，作为 `obs_exp` 计算前的预筛。

> 契约（两实现必须一致的行为）、缺陷修复记录与已知限制见
> [`docs/optimization/rust-acceleration.md`](optimization/rust-acceleration.md)。
> 改动任一侧前必须先读该文的 §2。

CI 守卫（CNB 与 GitHub Actions 双平台，PR 与 push/main 均执行）：

1. `scripts/check-rust-modules.py` 强制 `crates/*/src/**/*.rs` 都能从 crate root 经
   `mod` 到达。历史上曾有 4 个模块（约 1900 行 / 31 个测试）未声明，导致
   `cargo test` 只跑 10 个用例即通过，并掩盖了 6 个真实缺陷。
2. `cargo test --locked -p primer-core --all-features`（含 `serde` / `gpu` / `rayon`）。
3. `cargo clippy --locked -p primer-core --all-targets --all-features -- -D warnings`。

Rust 门禁使用官方 `rust:1-slim-bookworm` 镜像（Job 级 `image`，Stage 层没有
`docker` 字段），而不是 Python 镜像 + apt 的 `cargo`：发行版 cargo 不含 `clippy`
子命令，且版本低于 workspace 的 `rust-version`。

但仅换镜像还不够 —— 该镜像**既没有 python3**（接线检查是 Python 脚本），其
rustup 又走 **minimal profile，同样不含 clippy**（clippy 属于 default profile）；
且 Job 指定 `image` 后在独立容器中执行，流水线容器的依赖不可见。因此门禁脚本
自行安装 `python3` 并执行 `rustup component add clippy`。任一项缺失都会给出可读
报错，而不是让 `error: no such command: clippy` 把工具链问题伪装成代码失败。

见 [`docs/optimization/rust-acceleration.md`](optimization/rust-acceleration.md) §5.1。

### 请求与任务流

1. React 页面通过 API client 提交已校验的请求。
2. 路由只做 Pydantic 校验和任务入队；FASTA 索引、BLAST 数据库、Bowtie 运行和 Primer3 批量计算均在 worker 中执行。
3. service 读取 content-addressed 资源，生成可审计的参数快照和 sidecar。
4. worker 持续写入任务进度；Host 是任务状态和结算的权威来源，浏览器关闭不会停止任务。
5. 结果将“命中/比对/热力学事实”与“筛查分类/风险提示”分开返回，前端只负责展示和交互。

## 3. FASTA 索引决策

### 3.1 后端优先级

PRIMER_FASTA_INDEXER=auto 的实际顺序为：

1. samtools faidx（HTSlib 标准 .fai）；
2. SeqKit faidx（如果显式安装/配置）；
3. 当前 bounded Python streaming indexer。

也可以显式选择 python、samtools/htslib 或 seqkit；seqtools/seqtols 也会作为 SeqKit 别名处理。显式选择外部工具失败时不会静默换工具；auto 才会记录原因并回退。可执行文件由 PRIMER_SAMTOOLS_BIN 和 PRIMER_SEQKIT_BIN 指定，运行时优先搜索冻结包/源码树的 bin/<tool>，再搜索 PATH。

每个索引任务同时保存：

- fasta_index.json：兼容 Workbench 现有 API 的序列描述、长度、offset、换行宽度；
- fasta_index.fai：外部 FAIDX 生成的标准 sidecar（可选）；
- JSON metadata：requested_backend、实际 backend、format、源文件 size/mtime_ns 和回退原因；
- genome_meta.json：index_backend、index_format、has_fai 等用户可见摘要。

随机区间读取仍使用 .fai 的等价 offset/line geometry 通过 Python seek，不会为每个窗口启动 samtools/SeqKit。FASTA 的 size 或 mtime 与索引记录不一致时，Genome/Bowtie/本地 specificity 服务拒绝读取并要求重新索引；没有 metadata 的旧 JSON 索引保持向后兼容。

### 3.2 为什么不是直接用 SeqKit

SeqKit 很适合 FASTA/Q 清理、统计、抽取和 faidx，但它不是短引物比对器，也不提供 BLAST 的 e-value、HSP、query coverage 或产物几何。故它是索引/文件处理的可选成熟组件，而不是 BLAST、Bowtie 或 GFF 区间索引的替代品。当前环境未假设 SeqKit 必然安装；生产部署应在依赖清单中显式安装并在启动检查中展示版本。

Rust FASTA 实现仍可作为未来优化方向，但当前实现的 index_fasta 会一次性读取文件，不适合成为大型基因组默认索引器。因此本阶段不把它提升为默认后端。

## 4. BLAST 特异性流程

本地 BLAST 使用 blastn -task blastn-short，批量把每对左右引物写为一个 query FASTA，并要求：

- qstart=1、qend=qlen；
- qcovs 达到 query_coverage；
- mismatch + gap 不超过 max_mismatches；
- max_hsps、max_target_seqs、word_size、evalue、dust、strand、num_threads 均可配置；
- 只有同一序列上的 forward-plus 和 reverse-minus 命中才组成 PCR 产物；
- min_amplicon_length 和 max_amplicon_length 在配对阶段过滤产物。

每个命中保留坐标、链、identity、mismatch/gap 数、比对字符串、mismatch positions、3′ seed 证据和 query coverage。每个报告还给出 exact/off-target hit counts、可能被 site limit 截断的 flags，以及产物级的 on_target/off_target/unclassified 分类。

若请求提供 pair.expected_target，可按 seqid、左右坐标和 product size/tolerance 生成期望目标证据；没有期望目标时不伪造 on-target 结论。BLAST 数据库的 manifest 会校验 FASTA size/mtime、makeblastdb 版本和完整 sidecar 集合，避免沿用过期或混合版本数据库。

BLAST+ 可通过 PRIMER_BLASTN_BIN/PRIMER_MAKEBLASTDB_BIN 配置；运行时优先查找 bin/blast/ 下的 staged executable，其次使用系统 PATH、用户数据缓存或 bin/blast/ 下的官方 archive。发布脚本由 scripts/prepare_tools.py 统一下载/校验 host-platform archive，PyInstaller/Docker/portable carrier 共用这套目录。SeqKit 不参与该流程。

设计请求选择已索引基因组后，特异性检查由一个持久化 worker 在后台执行；Bowtie 1 与 BLAST 会在可用时共同运行，报告完成后再按综合证据重新排序候选。坐标字段用于目标注释、显式区间审计和独立的 10 KB 上下文图，不再在设计请求内同步运行窗口级 mismatch scoring。

## 5. Primer3 内置能力

primer3/web/data/primer3_params.json 是参数注册表的单一前端元数据来源，覆盖序列参数、任务开关、引物/产物约束、盐/浓度、二级结构、masking、质量、internal oligo 和 penalty weights。原始 Primer3 参数仍可通过高级/raw 参数通道传入；服务端不会把未支持的参数默默改名。

低层 thermo API 统一转发 Primer3 chemistry/model 参数，并提供 calc_tm、hairpin、homodimer、heterodimer、end stability 及 reverse complement 操作。默认 chemistry 保持明确可审计：mv_conc=50、dv_conc=1.5、dntp_conc=0.6、dna_conc=50，SantaLucia 参数和 annealing temperature 作为缓存键的一部分。

## 6. Bowtie 规则（后台全基因组；窗口接口兼容）

Bowtie 仍用于 mismatch/off-target 筛查，自动设计默认在全基因组后台任务中与 BLAST 一起运行；显式的坐标/10 KB 接口仍保留原有评分规则，自动综合流程则同时保留两类证据：

- mismatch 数 0/1/2/3 → 100/80/55/25；
- mismatch 位于最后 3 bp 时扣 10；
- D = right.end - left.start + 1；
- D <= 10000 使用 /2，D > 10000 使用 /4；
- 左右引物都参与评分，3′ 方向按实际链方向解释。

## 7. 配置与发布

最小工具配置位于 .env.example：

~~~dotenv
PRIMER_FASTA_INDEXER=auto
PRIMER_SAMTOOLS_BIN=
PRIMER_SEQKIT_BIN=
PRIMER_BLASTN_BIN=
PRIMER_MAKEBLASTDB_BIN=
~~~

发布流程应依次执行：

1. backend pytest（含外部工具可用时的 FAIDX 测试）；
2. frontend lint、Vitest、Vite build；
3. 运行 scripts/prepare_tools.py，把对应平台的 BLAST+ 归档放入 bin/blast/；
4. 将 frontend/dist 同步到 primer3/web_assets；
5. 刷新既有 Web GUI，检查 Thermo、Quality Review、Specificity 和 SVG 导出；
6. 在真实部署中重启 backend worker，使新的 Python route/service 生效。

primer3/web/data/*.json 与 bin/ 的小型 manifest/README 已加入 source distribution；任何新工具二进制仍应通过部署依赖或显式路径提供，而不是提交到源码仓库。

## 8. 后续迭代

- 对本地 specificity 的全染色体扫描继续改为带 overlap 的 bounded chunks，避免加载整条 chromosome；
- 为 BLAST 目标坐标和产品尺寸提供前端输入/可视化；
- 在启动/设置页显示 samtools、SeqKit、BLAST+、Bowtie 和 Primer3 的可用性/版本；
- 为 .fai 与 JSON metadata 增加更强的内容指纹（不改变日常任务的 bounded-memory 特性）；
- Rust 侧改成真正的 streaming/random-access indexer 后，再以 benchmark 结果评估是否替换 Python fallback。

## 参考资料

- [Primer3 Manual](https://primer3.org/manual.html)
- [primer3-py documentation](https://libnano.github.io/primer3-py/)
- [SeqKit usage](https://bioinf.shenwei.me/seqkit/usage)
- [SeqKit GitHub](https://github.com/shenwei356/seqkit)
- [NCBI BLAST+ documentation](https://www.ncbi.nlm.nih.gov/books/NBK279690/)
- [Bowtie paper](https://europepmc.org/article/MED/19261174)
- [SantaLucia nearest-neighbor model](https://doi.org/10.1073/pnas.95.4.1460)
- [Owczarzy salt-correction model](https://doi.org/10.1093/biochemistry/47.19.5336)
- [MIQE guideline](https://pubmed.ncbi.nlm.nih.gov/19246619/)
