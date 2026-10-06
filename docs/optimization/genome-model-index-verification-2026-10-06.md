# 基因模型匹配索引与保存模板翻译补验

> 日期：2026-10-06
> 状态：模型匹配索引已实施；前端回归及浏览器文案已验证。整页 10⁵ 模型渲染未验证。
> 基线提交：`ae2447a`，开始时工作树干净。

## 改动与保持的语义

`GenomeContextPanel` 的结构锚点匹配从每个 gene/transcript 扫描全部模型，改为 `structureAnchors.js:buildStructureAnchors` 预建两个 Map 和一个 Set。查找阶段从 O(G×M + T×G) 改为预期 O(G+T+M)，新增 O(G+T+M) 索引空间；排序、`packRows`、SVG 和 DOM 未改。

保留输入顺序、首个匹配模型、首个备用转录本、无 gene 的 transcript 锚点、未认领模型以及 selectionId。不能直接用最后写入覆盖前项的 Map 构造来替代 Array.find。新增测试覆盖数字/字符串 ID、重复模型、孤儿模型、无模型转录本、特殊 ID、冻结输入及空输入。

先将旧实现抽取为同接口函数：2,000 组的访问量测试失败，标识读取 4,006,000 次，超过线性预算 12,000；接入索引后通过（10,000 次读取）。保留旧扫描仅作独立基准，不在生产界面调用。

## 测量

命令：`node scripts/benchmark-structure-anchors.mjs`，exit 0。

环境：AMD EPYC 7763 64-Core Processor，Linux 7.0.0-34-generic x64，Node v24.19.0。每档 5 次预热、25 次采样，nearest-rank P50/P95。前三档同数据对旧/新实现做完整结果深比较，全部一致；10⁵ 档只测新实现，不外推旧实现数字。基准有额外索引分配成本且包含输出锚点构造；排除排序、轨道排布、React、SVG、DOM。跑测时另有前端测试，数字不是隔离硬件的性能承诺。

| gene/transcript/model 各自数量 | 旧扫描 P50/P95 (ms) | 索引 P50/P95 (ms) |
|---|---|---|
| 500 | 4.295 / 4.488 | 0.170 / 0.410 |
| 2,000 | 40.640 / 40.967 | 0.689 / 1.397 |
| 10,000 | 1,129.976 / 1,193.396 | 6.086 / 9.220 |
| 100,000 | 未测 | 95.456 / 113.346 |

输入指纹（JSON，SHA-256）：

```text
500    688efaa55fbbcf28103b418efbe71aed1440b03e683ca95f2cbc0e19204c21c5
2000   d3824be7095b20ecc3b1d483aa9cd4780f312e84b6057a2d10b8cd4993e05f00
10000  abe23c83276ae146eb480ee3ff9f116604d927baf5968e1c1a841889a4ad54b2
100000 d41409b36c36311a20c7381f6167b1d16d587aa0afa4c2c675cc9728dad0c059
```

10,000 档 P50 约快 186 倍，仅指上述匹配算法。没有证明整个面板线性，也没有验证 100,000 个 SVG 模型同时绘制；`packRows` 仍有逐行扫描，保留为下一项性能分析候选。

## 保存模板翻译纠正

上轮 `ae2447a` 完成保存控件，但三项翻译只存在测试 mock，真实 `i18n.jsx` 未定义。此前“前端完成”的结论覆盖了控件和传参，却没有覆盖真实文案。新增 `synthesis.templateName/saveTemplate/templateSaved` 中英文定义，并用真实 LanguageProvider 写测试：修复前两种语言均失败，修复后通过。

复用上一轮唯一 browser session，服务 `http://127.0.0.1:8767/#/synthesis`。同 URL 的 `open` 未刷新旧文档，仍出现键名；执行 `reload` 后真实优化完成，中文 label 为“模板名称”、button 为“保存为模板”，英文切换后为“Template name”和“Save as template”；均无原始键名，空名称禁用按钮。未点保存，未新增模板或修改真实基因组。收尾 `agent-browser close --all` exit 0。

## 门禁与边界

- `cd frontend && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`：exit 0，69 files / 511 tests，29.10 s；完整日志 `/tmp/primer-model-index-vitest.log`（临时运行证据，不作为仓库长期工件）。
- `cd frontend && npm run lint`：exit 0。
- `cd frontend && npm run build`：exit 0，2.62 s。
- `node scripts/sync-web-assets.mjs`、`node scripts/check-frontend-budget.mjs`：均 exit 0。
- `diff -rq frontend/dist primer3/web_assets`、`git diff --check`：均 exit 0，无差异/空白错误。
- 定向测试先红后绿：旧扫描访问量失败 1 项；真实翻译缺失失败 2 项；最终新增 5 项随全量门禁通过。
- 资源同步 35 assets；包体 gzip 272,152 B，相对既有基线增量 5,719 B，低于 15,360 B 限制；Vite 5.4.21、Vitest 2.1.9。
- 本轮后端、科学规则、默认参数和坐标转换无改动，未重跑后端全量门禁。
- 保存的成功/失败浏览器闭环、取消 HTTP、非 standard 密码表、reader registry 并发仍开放。
- 回滚单元：本轮算法/测试/翻译/文档与同步资产作为一个提交；恢复源代码时须同时恢复构建资源，不保留混合版本。
