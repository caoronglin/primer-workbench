# v3.9.0 现有代码复核与精简 CI 增量

- 日期：2026-10-09
- 状态：**本轮静态代码复核已完成；新增 smoke/ablation 测试与 CI 正在 PR 中等待验收**
- 审查基线：\`main@d68bf24558dc74781a713f87217354d68ef6c331\`
- 范围：单设计 API/Schema、前端表单、BLAST/Bowtie 判定、调度、模板与甲基化、CLI/Docker/发布门禁、文档同步。
- **证据等级**：以下标记“静态确认”的缺陷由当前源码直接推导；测试通过只能以本 PR 最新 HEAD 的 GitHub Actions 记录为准。**本轮不声称执行了新的真实参考基因组 BLAST E2E 或浏览器真机测试**。

## 1. 已确认的具体问题与缺口

| 严重性 | 定位与事实 | 影响 / 最小处理 | 证据与状态 |
|---|---|---|---|
| P0-契约 | \`primer3/web/api/v1/design.py\` 在成功设计后按 \`bowtie_enabled\` 选择组合任务或自动 \`queue_automatic_blast\`，**未使用**请求字段 \`screen_specificity\` 作为排队条件；\`primer3/web/schemas/design.py\` 将其默认为 false，\`frontend/src/features/primer-design/PrimerDesignPage.jsx\` 初值亦为 false | 关闭筛查仍可能由后端发起完整基因组任务；下一 PR 为开关增加强制条件和负例，文案与既有客户端迁移要一致 | **静态确认，修复未实施** |
| P1-默认差异 | Schema \`specificity_max_mismatches=2\`；前端单设计初始 \`0\`，并显式提交该值 | UI 与直接 API 客户端计算范围可能不同；先定义产品默认与性能/召回含义，再统一；**不能在文档 PR 偷改科学默认** | **静态确认，决策待定** |
| P1-现有测试盲点 | \`tests/test_design_api_specificity.py::test_design_queues_only_blast_by_default\` 将“\`screen_specificity\` 默认 false 仍调 queue 函数”写成当前通过预期 | 当前测试固定了互相冲突的语义；S0 需将它替换为真正 opt-in/opt-out 表格，而不是删掉测试 | **静态确认** |
| P1-科学完整性 | \`primer3/web/services/blast_service.py:_build_amplicons\` 的产物配对仅针对 F 在 +、R 在 - 的组合；NCBI Primer-BLAST 明确额外分析 F/F 和 R/R 类非预期组合 | 增加独立的方向/复用查询案例；先确定 D509 目标覆盖范围和假阴性，再决定是否扩展，不直接套用 NCBI 评分 | **范围缺口，潜在风险需真值验证** |
| P1-真实数据缺口 | 既有 \`tests/test_blast_service.py\` 的部分条目用假工具校验 sidecar/解析；\`tests/benchmark/test_b1_offtarget.py\` 用真实 Bowtie，不能据此推断完整基因组 BLAST 灵敏度 | 补固定合成参考与真实 BLAST 端到端真值：目标、重复、gap、限制、无索引、截断、差异化的报告来源 | **真实 B1 有 CI 证据；新 BLAST E2E 未验证** |
| P2-扩展复杂度 | \`docs/operations/capacity-and-runtime.md\` 说明 \`JobExecutor\` 状态、去重和 owner 都是单进程，\`thermo\` 有全局互斥，禁直接 \`uvicorn --workers N\` | 加线程或进程可能破坏任务查询与状态；先压测记录队列/内存/时间，禁止无基线重写调度 | **架构约束已明确，负载验收未做** |
| P2-文档漂移 | \`docs/architecture/overview.md\` 声称 React 19，但 \`frontend/package.json\` 是 React 18；\`docs/project-architecture.md\` 描述默认自动 BLAST，\`docs/user-guide/primer-design.md\` 声称需显式启用；\`docs/README.md\` 顶部仍称 Actions 计费阻断/最新版为 v3.8.3，实际上 v3.9.0 发布已完成 | 运行行为以源码为准；修文档需按最新实际接口和 GitHub CI/Release 核验；禁止复制过期“已验证”报告 | **静态确认，本 PR 修正 docs/README.md 当前状态横幅；其余留单独 docs PR** |
| P2-实验模块 | \`frontend/src/app/navigation.js\` 的甲基化页面隐藏，标为 Experimental；\`api/v1/methylation.py\` 已接线 | 不应作为“尚无功能”重写，也不能当成成熟产物宣传；须有独立实验真值和 UI 测试才解除实验标识 | **静态确认** |
| P2-UI验收 | React 主流程有 jsdom Vitest 与无障碍扫描，尚无覆盖最新界面的真实浏览器视觉/键盘/Zoom/LCP 证据 | 不以单次截图为验收；未来 S2 用少量关键真实浏览器场景实现 Playwright（非全面截图流水线） | **未验证** |

## 2. CI 前后对比（本 PR 即时执行）

**既有**：PR quality workflow 有全量 Python/Ruff、真实 Bowtie B1、前端 lint/Vitest/build、wheel/sdist、Docker 健康、ready/engine/design smoke、静态资源同步与 PR gate；发布流水线再运行跨平台包、SHA-256 校验与正式 Release。必须保留这些门禁。

**新增，仅三处小改**：

1. \`tests/test_ci_gates.py\`：不需要网路/基因组的 API 最小 smoke（\`health\`、\`ready\`、\`engine\` + 错误输入拒绝）与**真正减去** Bowtie、BLAST 的独立消融对照；
2. 质量和 Portable 两个已有 workflow 在 Python 原生扩展可导入后各增加一个执行步骤：\`python -m pytest tests/test_ci_gates.py -q\`，失败阻断；既有全量套件仍完整运行；
3. \`scripts/ci-docker-smoke.sh\` 在原健康/引擎/设计 API 之前增加真实容器 SPA 首页 HTML 探测，避免容器启动正常而网站入口实际不可用。

不增加 runner、workflow、外部依赖、算法分支、任何人工人工审批绕过、额外提交 token 或更宽权限。

### 2.1 消融“必须保留的差异”

| 实验 | 固定变量 | 删除/替换 | 预期状态 |
|---|---|---|---|
| A 完整科学证据 | BLAST 成功、引物与参数相同 | Bowtie 不在 / Bowtie 脱靶 0 分 | 两条均保持同一 BLAST-authoritative verdict 与分数 |
| B 缺少权威引擎 | 引物与 Bowtie pass 相同 | 删除 BLAST | \`not_screened\`，特异性分数为 null |
| C 指定未筛查 | 引物与 Bowtie pass 相同 | BLAST \`status=not_screened\` | 仍 \`not_screened\`，不能借 Bowtie 进入 pass |
| D 运行烟测 | 同容器/进程 | 真实调用 \`/\` 与三个健康/引擎 API、空序列 | 页面返回 HTML，API 返回 JSON，错误输入 4xx |

**不能将模拟消融写成真实科研准确率测量**。后续 S1 的 BLAST 真实 E2E 加入同一权威质量门禁。

### 2.2 验收命令与停止规则

\`\`\`bash
python -m ruff check primer3 tests
python -m pytest tests/test_ci_gates.py -q
python -m pytest tests/ -q
cd frontend && npm ci --no-audit --no-fund && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build
# 回到仓库根目录
node scripts/check-frontend-budget.mjs
node scripts/sync-web-assets.mjs
bash scripts/ci-docker-smoke.sh
\`\`\`

所有平台只根据环境实际可执行的命令标状态；本地没有 Docker 则 Docker 标“未验证”，须由 GitHub Actions 真实 runner 通过。**本 PR 完成判据**：\`PR quality gate=success\`、Docker job=success、Python smoke/ablation=success、真实 Bowtie B1 success、最新 HEAD 无静态资源漂移，且 \`docs/README.md\` 记录最终证据。

若消融失败：不要删掉测试、不要让 \`pytest.skip\` 或 \`continue-on-error\` 假装成功；修最小与科学裁决相关的代码，并另开实施 PR。本次计划 PR 不改科学逻辑。

## 3. 何时可以声称项目“更可靠”

- 只能陈述**实际验证过**的范围：上述 smoke 能证明“能启动与输入处理”；模拟消融能证明“证据缺失时不会误升格”；真实 B1 仅证明其确定性样本。
- **必须等 S1**（真实 BLAST 对照、预期目标分类、反向组合、重复/截断、真实基因组数据规模）才可宣称相应脱靶搜索经过科学全链路验证。
- 大规模负载、外网安全、湿实验从来不属于本轮门禁，不得拿当前 CI 代替这些结论。

## 4. 后续行动边界

1. 本 PR 只添加测试/工作流小步改动与计划文档。
2. 下一 PR 先修 P0 开关契约与过时测试预期；对用户可见的默认改变单独记录。
3. 随后的 S1 将扩展真实引擎案例，再按 [PLAN](../roadmap/2026-10-09-PLAN.md) 推进功能。
4. 任何新增性能优化只有真实观测和回滚后才能进入主线。
