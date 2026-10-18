# 内置使用帮助重写验收记录

> 2026-10-16 状态复核：相关 PR #1/#14/#17 已于 2026-10-09 合并（GitHub API 已核实）；下文未合并/待验收措辞保留为历史过程。当前工作树验证见 `2026-10-16-closeout-and-gene-cds-verification.md`，历史 CI 不替代本轮门禁。

- 日期：2026-10-09
- 状态：已实施；本 PR 最终 HEAD CI 待复验
- 基线提交：`main@973858f9390a4e31778384da7bb1a9b60378eff3`
- PR：<https://github.com/caoronglin/primer-workbench/pull/14>
- 范围：前端帮助页面、导航、测试、关联用户指南以及安全隔离的 CI 资源同步

## 问题与处理

旧 `frontend/src/features/results/UsagePage.jsx` 是未分组的长篇静态说明，重复介绍坐标但缺少明确的业务入口、可检索结构和排错路径；其关于基因组选择、BLAST、结果证据的措辞易被误解。

1. UI 拆为四步入门、按任务搜索卡片、三层证据说明、可比对坐标卡和可展开的 FAQ。链接均来自 `frontend/src/app/navigation.js` 中真实路由。
2. 默认特异性关闭、BLAST 权威性和辅助 Bowtie/local 证据等级从实际运行逻辑核对；不把计算得分当做 PCR 成功率。
3. 重写中英双语文案，加入基因组上传格式、首次索引、队列容量与 429、刷新/重启中断、结果导出格式和复现所需记录。
4. 将 `usage` 入口加入侧边栏，同时保留现有顶部帮助跳转。
5. 单元/组件测试：导航有效性、双语、功能搜索、FAQ 原生可访问展开，以及 axe 无障碍扫描。
6. `quality-baseline.yml` 仅允许普通同仓库 PR 通过独立 write-token 作业提交经构建的资产；从 fork 和 Dependabot 来源的 PR 不自动写回。前端测试/构建仍使用只读 token，提交前核对 PR HEAD 租约。

## 验收命令与状态

- `cd frontend && npm ci && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build`
- `node scripts/check-frontend-budget.mjs && node scripts/sync-web-assets.mjs`
- 主线质量门禁：Python Ruff、真实 Bowtie 基准、后端全量 pytest、wheel/sdist、Docker smoke、front-end 与 canonical assets。
- 第一轮 [Actions run 37913543818](https://github.com/caoronglin/primer-workbench/actions/runs/37913543818)：前端 226 passed、33 test files，lint/build/budget 成功，wheel 与 Docker 构建成功，资源同步成功；后端与最终 PR gate 结果以其 GitHub Actions 为准。
- 本报告为变更记录，**不预填本轮最新 HEAD 的 CI 通过状态**。

## 剩余边界

- 真实浏览器 Playwright 交互与移动端人工检查未执行；本次 axe 为 jsdom 自动化扫描。
- 真实参考基因组 BLAST 全链路、湿实验和多用户持续压力不在帮助页重写范围内，也不能被帮助文案描述成已验收。
- 变更不涉及 Primer3/BLAST/Bowtie 算法阈值、不包含正式标签或安装包发布。
