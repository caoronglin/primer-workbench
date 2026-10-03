# 基因组浏览器 P2-a：缺失结合区呈现修复

> 日期：接续 2026-10-02 设计；目标轮次 3
> 状态：已实施并通过前端回归；真实浏览器详情验收仍开放
> 基线提交：`4d18630`；工作树既有修改全部保留，未提交
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

## 可复现缺陷与最小修复

上一轮完整回归中的 V3-2 实际渲染证据：只有左引物 `[100,120)`，地图没有画右引物，但 hover 显示 `R chr1:1–1`。源码在 hasLeft 时无条件调用右区间格式化；null 经既有 number() 转成零，再加一成为不存在的 1–1 结合范围。右引物单独存在时，旧条件还会省略全部 binding ranges 行。

本批次仅修 [GenomeContextPanel.jsx](../../frontend/src/features/primer-design/GenomeContextPanel.jsx) 的 primerInfo.rows：任一侧存在就展示 binding ranges；各侧只有 hasLeft / hasRight 成立才格式化，否则用既有缺失符号 `—`。坐标转换、图形绘制、Primer3 输入、Tm、评分、筛查结论与设计默认值不变。没有新 helper、依赖或 fallback。

旧复现测试改为正确行为回归，其他 V3-1/V3-3/V3-4 证据测试保留；它们通过仍不代表其他缺陷已修复。测试文件：[GenomeContextPanel.review.test.jsx](../../frontend/src/features/primer-design/GenomeContextPanel.review.test.jsx)。

## 对照与增量

| 同一数据 | 旧行为 | 新实际渲染断言 |
|---|---|---|
| 仅左 `[100,120)` | F chr1:101–120；伪造 R chr1:1–1 | F chr1:101–120；R — |
| 仅右，Primer3 right_start=219 / length=20 | 无 binding ranges 行 | F —；R chr1:201–220 |
| 左 start=0 / length=20，右 right_start=39 / length=20 | 合法零起点 | F chr1:1–20；R chr1:21–40，保持不变 |
| 窗口/模板 offset=99500，仅左 `[100,120)` | 缺失侧仍可被错误格式化 | F chr1:99,601–99,620；R — |

这是证据准确性的修复，不是引物候选质量或性能优化。完整坐标行为依赖既有 view model，相关 19 项测试继续通过；地图真实左/右坐标没有因为空值处理改写。

## 验证记录

```bash
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run lint
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run build
node scripts/sync-web-assets.mjs
```

- 完整前端 exit 0：53 files / 422 tests。
- lint exit 0。
- 默认 `npm run build` 在与测试并行时 exit 134：Rayon 全局线程池创建返回 OS code 11 / Resource temporarily unavailable。该失败记录保留，不记为默认构建通过。
- 限制构建线程后 build exit 0：1681 modules。只改变本次构建进程环境，未改包脚本、系统 cgroup 或生产配置；不据此宣称性能改善。
- sync exit 0：33 assets；`diff -rq frontend/dist primer3/web_assets` exit 0；限定本轮 Panel/测试/文档索引的 `git diff --check -- ...` exit 0。
- Node 检查本轮 P1-a/P2-a 文档的相对文件链接，exit 0；最终既有 8000 health 再检查 exit 0。
- 初次定向测试 48 passed / 1 failed：大坐标预期未包含既有 locale 千位分隔，实际值正确。读取 formatNumber / formatGenomeRange 确认后仅修测试的本地化预期；不删断言或更改坐标逻辑。
- 后端无改动，本批次未重新跑 backend pytest。

## 运行环境与浏览器覆盖

本轮恢复并清理了前轮 Chrome，会话清理记录见 [P1-a 验证补记](genome-library-selection-verification.md)。真实 8000 页面显示常驻已安装列表、搜索与来源控件；尚未完成选中详情、鼠标/键盘、主题、窄屏和控制台检查。本批次新增 tooltip 行为由实际 React 渲染测试验证，没有宣称真实浏览器已经验收。

观察到当前用户 cgroup pids.max=1024。启动 Chrome 后一次采样 pids.current=1022，关闭后 806，独立子上下文也曾报 spawn bash EAGAIN。与进程/线程额度耗尽一致，但没有把全部负载归因于 Chrome或杀其他用户进程。后续构建采用小线程池，浏览器不与测试/打包并行，并先核对资源余量。

## 回滚与下一步

只回滚本批次 primerInfo.rows 缺失侧判断、四项 V3-2 回归及对应构建产物；不覆盖同文件已有修改。旧缺陷展示路径已替换，合法零起点继续保留，未添第二套坐标 owner。

P2 的模型分页、类型筛选、exon/CDS 区分、裁剪提示和快照一致性仍未实施。整体 objective 保持 active，源代码回归通过不等于所有浏览器/基因组能力完成。
