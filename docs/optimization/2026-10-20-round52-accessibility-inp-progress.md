# 第 52 轮验证记录：键盘/分页修复、长交互跑法与 CE Design 评估

> 日期：2026-10-20
> 状态：本轮请求范围已实施/评估并验证；标准 INP、真实慢盘/跨主机及新克隆功能不宣称已验证
> 基线提交：`52cc21f739e7d9631c2b84e4bd8f333b6a468ea3`；任务开始时工作树干净
> 范围：前端交互修复、测量方案与功能评估；无后端产品或科学判据改动，未推送/发布

## 1. 修复与根因

- [SearchableSelect](../../frontend/src/components/ui/searchable-select.jsx)：搜索框 Home/End 在光标已位于对应边界且无选区时直达首/末项；其他情况保留文本编辑行为，非 searchable 路径不变。[组件测试](../../frontend/src/components/ui/searchable-select.test.jsx)新增 3 项。
- [分页焦点 hook](../../frontend/src/shared/lib/paging-focus.js)：原实现只记录“按过哪个按钮”，延迟响应会把已移开的焦点抢回。新增回归先复现 **3 failed / 13 passed，exit 1**；经用户确认最小方案后，只记录实际持有焦点的按钮，focusin 到别处就取消待转移，仅预期页码到达、原按钮 disabled、焦点仍属于该操作时转移。
- 接入 [GenomeContextPanel](../../frontend/src/features/primer-design/GenomeContextPanel.jsx) 的注释/repeat 分页及 [GenomeLibraryPanel](../../frontend/src/features/genome/GenomeLibraryPanel.jsx)。保留原生 disabled 语义，不改成 aria-disabled，不新增全局焦点管理器。
- 验证覆盖 [注释分页](../../frontend/src/features/primer-design/FeaturePagination.integration.test.jsx)、[repeat 双向分页](../../frontend/src/features/primer-design/RepeatPagination.integration.test.jsx)、[模板库消费端](../../frontend/src/features/genome/GenomeLibraryPanel.test.jsx)。3 个焦点文件合计 **26 passed，exit 0**，包括响应前移到输入框、随后再 blur 到 BODY、未聚焦的程序点击都不能抢焦点。

变更必要性：修复已有键盘一致性和真实焦点丢失；既有组件/消费端仍为唯一行为所有者。无公共 API、持久化或科学参数契约变化，无需架构迁移。TDD 自动模式 off；先复现失败用于诊断，不额外引入严格 TDD 流程。

## 2. 前端回归与资产

环境：Node v26.10.0、Vitest 2.1.9、Vite 5.4.21；HPC20D509。

| 精确命令（frontend 目录，另注者除外） | 退出码 / 实际结果 |
|---|---|
| `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **1**；默认 Node 26 Web Storage 全局冲突，失败日志保留，不冒充通过 |
| `NODE_OPTIONS=--no-experimental-webstorage npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **0；87 files / 637 tests passed，收口复跑 36.21 s（前一次 35.68 s）** |
| `npm run lint` | **0** |
| `npm run build` | **0** |
| `node ../scripts/sync-web-assets.mjs` | **0** |
| `diff -rq dist ../primer3/web_assets` | **0；一致** |
| 根目录 `node scripts/check-frontend-budget.mjs` | **0**；code gzip 292122 B，较预算基线 +10099 B < 15360 B，字体预算通过 |
| 根目录 `git diff --check` | **0** |

Node 26 探针：默认有 localStorage 全局属性但值 undefined；禁用实验性 webstorage 后属性不存在，使 jsdom 可提供存储。未为此修改产品逻辑、依赖或测试配置。[完整门禁与失败日志](evidence/2026-10-20-round52-validation/)。637 相比任务基线 627 增加 10 个测试。

后端全量、Docker、跨平台本轮未重跑。资产是有意更新；与 Git 旧版存在差异不等于打包漂移，实际用 dist/打包目录逐文件比较。

## 3. 新构建的真实浏览器验收

[浏览器证据](evidence/2026-10-20-round52-ui-browser/README.md)：`bash docs/optimization/evidence/2026-10-20-round52-ui-browser/run_browser.sh` 最终 **exit 0 / 7 checks passed**。在 Chrome 154、真实 B73 数据上验证 searchable/非 searchable Home/End、Escape 焦点归还、repeat 首末页 disabled 焦点转移；305 条 repeat、100 条/页，4 页往返含 5 次 Enter。11 click/11 keydown 全部 trusted；打包入口 SHA 与浏览器实际加载资源绑定一致。

初期 selector、refetch 等待、raw Enter 输入序列问题均为脚本问题；失败 JSON 保留，未修改产品来迎合 harness。后端/浏览器会话在退出时清理。未验证 Safari/Firefox 或屏幕阅读器，置信度 B（目标与回归证据充分，剩余风险为跨浏览器行为）。

## 4. 长交互跑法：做完，但纠正 INP 前提

[长序列记录](evidence/2026-10-20-round52-inp-50windows/README.md)：设计并执行正常/CPU 4×+RTT 50 ms+10 Mbps 两档，每档 80/80 有效轮；观察交互 ID 153/155，各 80 个自定义 4 秒窗口，窗口 P50/P95/P98 **32/48/56 ms** 与 **112/200/224 ms**。

**撤回此前“≥50 交互 + ≥50 窗口即可认证 INP”的说法**：[官方 INP](https://web.dev/articles/inp)不按 4 秒窗口最大值计算，也不要求 50 窗口。旧分析器与运行日志曾输出 `constitutes_inp=true`，是误把自定义样本门槛当标准认证；现已修正分析器、复算 JSON，保留原始 raw/log 以追溯。统计测试 **3 passed / exit 0**。

长序列实验发生于本轮 build/sync 之前，只测已有静态资产，不证明新修复后的性能。观察 ID 公式估计 48/208 ms 不是标准 INP。**本轮完成的是“更长序列跑法及实验”，没有交付标准 INP 数字。** 后续若要该指标，应另用官方 collector/等价实现，覆盖完整计数、页面隐藏/结束回报和生命周期；不必为满足不存在的 50 窗口规则继续空转。

## 5. 功能评估与环境交接

- [慢盘/跨主机交接](2026-10-20-round52-slow-disk-cross-host-handoff.md)：列明新环境、runner 参数化和证据要求，本机不再重复测量；撤回早稿不存在的 CLI 参数与不安全设备示例。真实慢盘/跨主机仍未验证，属于换环境后的独立工作，不登记成已测。
- [单酶切与 CE Design 评估](2026-10-20-round52-single-enzyme-ce-design-evaluation.md)：官方单酶流程是线性化载体 + 同源重组引物，不是给两条引物加酶识别位点。已有 digest 支持单酶；建议新增的闭环是切口→同源臂→退火引物→产物/junction 复核。只评估，不实施新科学规则或声称与商业工具等价。
- 用户追加要求派遣 `mm/minimax-3.1f`：路由查询返回 not allowed；未派遣、未擅自替换模型。本轮为主线程 diff 审查，不冒充独立子代理审查。

## 6. 交付与回滚

本轮停止边界：两项 UI 修复及组件/消费端/浏览器验证、长交互跑法与诚实统计、外部环境交接、CE Design 评估。没有把后续标准 collector、新克隆实现或新硬件测量夹带成本轮完成条件，也没有声称它们已完成。

回滚单位：combobox 源码+测试一组；分页 hook+两个消费组件+三个对应测试文件一组；资产随源码重新 build/sync；文档/原始实验为独立证据组。仅暂存任务路径，计划形成一个本地提交，SHA/实际 Git 结果以会话最终回执为准；不推送、不发布。

复杂度控制：一个共享 hook，不复制三套焦点修复；focusin 监听随组件卸载清理，条件守卫只修复持有焦点的分页操作。保留原生 disabled 与非 searchable 既有导航，无兼容 fallback 链。

下一步最有价值的验证：Firefox/Safari + 屏幕阅读器；若另要性能指标，用标准 collector 而非继续扩充自定义窗口数。
