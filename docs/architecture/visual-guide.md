# D509 图解（源文件可编辑）

- 日期：2026-10-09
- 状态：**当前源码结构及 CI 发布政策示意，不替代真实执行结果**
- 基线：main@d68bf24558dc74781a713f87217354d68ef6c331
- 图中的模块和发布流根据 `primer3/web/api/v1/router.py`、`api/v1/design.py`、`design_specificity_workflow.py` 及 `.github/workflows/*.yml` 整理；S0 筛查开关仍有已知未修复契约差异。

## 现有最小架构

![D509 单机引物设计工作流](../assets/d509-runtime-flow.svg)

```mermaid
flowchart LR
  A["React / Vite<br/>单设计 · 批量 · 模板库"] --> B["FastAPI<br/>/api/v1"]
  B --> C["Primer3<br/>候选与热力学"]
  B --> D["本地 JobExecutor<br/>有界队列 / 可取消"]
  B --> E[("本地 FASTA / 索引 / 任务")]
  D --> F["NCBI BLAST+<br/>全基因组权威证据"]
  D --> G["Bowtie 1<br/>辅助命中"]
  F --> H["结果证据<br/>pass / fail / not_screened"]
  G -.-> H
  C --> H
  classDef core fill:#E7F5F2,stroke:#0F766E,color:#16332F;
  classDef aux fill:#F2F5F8,stroke:#64748B,color:#17212B;
  class F,H core;
  class G,E aux;
```

[Mermaid 源文件](diagrams/d509-runtime-flow.mmd)

## CI/CD 真实门禁与发行条件

![D509 质量与发布门禁](../assets/d509-quality-release.svg)

```mermaid
flowchart TD
  A["PR / 最新 commit"] --> B["backend: smoke + 消融"]
  B --> C["pytest 全量 + 真实 Bowtie B1"]
  A --> D["frontend lint / Vitest / build"]
  A --> E["wheel / sdist"]
  A --> F["真实 Docker SPA + API smoke"]
  D --> G["静态资源同步 / 对照 HEAD"]
  C --> H{"PR quality gate"}
  E --> H
  F --> H
  G --> H
  H -- "success" --> I["合并后 main 重新验收"]
  I --> J{"存在受审查的新版本意图?"}
  J -- "否" --> K["只构建候选 / 不发布"]
  J -- "是且门禁通过" --> L["注释 tag + draft Release"]
  L --> M["Linux / Windows / macOS 原生包与 SHA-256"]
  M --> N{"6 个文件都存在并校验?"}
  N -- "否" --> O["保持草稿 / 失败阻断"]
  N -- "是" --> P["公开 GitHub Release"]
  classDef gate fill:#E7F5F2,stroke:#0F766E,color:#16332F;
  classDef warning fill:#FFF4E5,stroke:#B45309,color:#78420A;
  class H,J,N gate;
  class O warning;
```

[Mermaid 源文件](diagrams/d509-quality-release.mmd)

> 补充：品牌 ICON 设计不是本图描绘的科研流程。参见
> [曹帅课题组元素的 D509 ICON 设计方案](../optimization/2026-10-09-caoslab-icon-design.md)，
> 其 SVG 目前只在 docs/ 供审阅，尚未接入正式网页或任何安装包。

## 读图约束

- NCBI BLAST+ 全基因组筛查和 Bowtie 只出不同级别的**计算证据**，均非湿实验。
- `main` 普通 push 不代表发布；必须存在经过审查、版本一致的新 release intent，且对应 tag 未存在，才允许后续草稿、原生构件和公开发布。
- smoke/ablation 验证接口/证据层级，不证明真实参考灵敏度；真实科学 E2E 测试是后续 S1。
- 图中只列现有能力，不应包含尚未实现的 VCF/转录本/多重 PCR。
- 修改流程/权限前同步更新 `.mmd`、`.svg` 和本文；保留图源，禁止贴没有可维护来源的截图或编造性能数字。
