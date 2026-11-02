# 基因组浏览器 P2-b：模型完整性及有效 SVG 导出

> 日期：2026-10-03；目标轮次 4
> 状态：已实施并通过前端回归；完整浏览器/分页/密集模型验收仍开放
> 基线提交：`4d18630`；施工前已有大量未提交修改，未覆盖、未提交
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

## 必要性、边界与最小改动

施工前真实组件渲染基线：13 个 gene 锚点都存在，但只有 12 个 exon-box。`transcriptModels.slice(0,12)` 仅丢掉后续结构，不限制 geneStructures/基因行数；缺失 gene 或 mRNA 时还会丢掉整个 orphan-model 锚点。本批次移除此截断，保留每个基因按源文件顺序选择首个 mRNA、注释图谱、轨道、坐标函数和原 API 页大小。

新增 SVG 回读回归另发现既有导出错误：`DOMParser(...,"image/svg+xml")` 返回 `1:291: duplicate attribute: xmlns.`。原 serializer 用无命名空间的 setAttribute 设置 xmlns，XMLSerializer 自动补齐 SVG 命名空间后产生重复声明。修成 XMLNS 命名空间下的 setAttributeNS，声明内容和图形样式不变；不删除 XML 解析断言或把坏 SVG 当作成功导出。

归属仍为 [GenomeContextPanel.jsx](../../frontend/src/features/primer-design/GenomeContextPanel.jsx) 的 transcriptModels 和 serializeSvgForExport。生产变化仅移除一个 slice、替换两条命名空间声明；没有新增 owner、helper、依赖、fallback、列表状态或科学判据。没有改 Tm、3′规则、评分、默认值、Primer3 参数或坐标转换。TDD off/skipped；先运行旧诊断，再做有界实现与验证。

## 实际消融

实验源：[隔离渲染消融](genome-model-ablation.test.jsx)；完整原始结果：[JSON](genome-model-ablation.json)。实验文件保存在 docs，不进入生产或常规前端测试集；执行时临时复制到 frontend/src/test-utils，完成后删除临时副本。

同数据比较实际旧/新 React 组件挂载及 commit。两组最终均使用正确的 namespace serializer，只有恢复/移除 slice 一项不同，实验断言完整源文本除此单变量完全一致；不是从缺损组件上另造一个轻量 mock。首次真实旧组件已记录 13 锚点/12 外显子，原副本另保留在 /tmp 实验目录。

机器 HPC20D509 / Linux x64 / AMD EPYC 7763 / 256 logical CPUs；Node v24.19.0、React18.3.1、Vitest2.1.9、jsdom25.0.1。单线程 Vitest、RAYON_NUM_THREADS=2、GOMAXPROCS=2。每组 n=7、每 variant 一次 warm-up、逐轮交替顺序；nearest-rank P50/P95。时间仅包括 jsdom render/mount/commit，不含浏览器 paint、网络、export 或 DOM 查询与 cleanup。内存、RSS、真实浏览器帧耗时未测。

| 已加载模型/feature数 | 对照外显子/缺失 | 完整组外显子/缺失 | 对照 P50/P95 ms | 完整组 P50/P95 ms |
|---|---|---|---|---|
| 13 / 39 | 12 / 1 | 13 / 0 | 14.818 / 16.320 | 13.646 / 37.838 |
| 166 / 498 | 12 / 154 | 166 / 0 | 104.067 / 114.329 | 113.020 / 126.704 |

所有测量循环均断言锚点数、外显子数一致，两个数据组没有模型遗漏；166 组 SVG descendants 从1873到2027，反映恢复154个绘制元素的成本。498 是本实验完整 feature 对象数，不等同于 API 主项总量或全基因组完备性。

输入指纹：13模型 `e13778727a630cdea7f3e7c8bb931214285629f5f8d9941052136f37f5e215a0`；166模型 `f1cd916c38bc5cd4cce069fcc3a43e8b53ee8aee8f3178ea50d3bae842e88a9f`。最终对照/完整组件 SHA256 均在 JSON；源码和硬件事实不等于稳定 SLO。

**取舍：保留修改因为恢复已加载证据，而非提速。** 166组 P50/P95 增加约8.6%/10.8%；13组 P95 从16.320增至37.838，尾耗时有明显差异，未证实成因。小样本不可宣称性能通过或优化，未挑选此前更快的试运行替换最终数据。冷/热30+次、100/1000/10000 feature、密集/多外显子模型及真实浏览器成本仍开放；按需分页的方案未完成，删除丢数据上限并不替代完整分页验收。

## 精确复现

从仓库根执行以下独立命令（先在 frontend 安装既有依赖；不新增包）：

```bash
mkdir -p /tmp/primer-model-ablation
node -e 'const fs=require("node:fs"),assert=require("node:assert/strict");const s=fs.readFileSync("frontend/src/features/primer-design/GenomeContextPanel.jsx","utf8"),m="    }))\n    // 2026-09-10 design";assert.equal(s.split(m).length,2);fs.writeFileSync("/tmp/primer-model-ablation/GenomeContextPanel.jsx",s.replace(m,"    })).slice(0, 12)\n    // 2026-09-10 design"));'
ln -s /mnt/data02/T25ronglin/code/primer/frontend/node_modules /tmp/primer-model-ablation/node_modules
cp docs/optimization/genome-model-ablation.test.jsx frontend/src/test-utils/genome-model-ablation.experiment.test.jsx
```

ln 命令仅在实验目录尚未有该链接时执行；已有链接应先检查目标而非覆盖。临时文件也仅在目标不存在时复制。随后工作目录 frontend：

```bash
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true src/test-utils/genome-model-ablation.experiment.test.jsx src/features/primer-design/GenomeContextPanel.review.test.jsx src/features/primer-design/GenomeContextPanel.test.jsx
```

实验自动保存 JSON 到 docs/optimization。运行后从仓库根仅移除本次创建的临时副本：

```bash
rm -- frontend/src/test-utils/genome-model-ablation.experiment.test.jsx
```

## 门禁与覆盖

- 实际施工前：`npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true src/features/primer-design/GenomeContextPanel.review.test.jsx -t '13 transcript'`，exit 0：1 passed/6 skipped，输出13锚点/12外显子，属于诊断基线，不是修复验收。
- 最终定向命令见上：3 files / 38 tests，exit 0；包括隔离消融及实际 ContextPanel 渲染。
- 完整：`RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`，exit 0：53 files / 429 tests。
- `npm run lint` exit 0；`RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run build` exit 0；1681 modules。
- `node scripts/sync-web-assets.mjs` exit 0：33 assets；`diff -rq frontend/dist primer3/web_assets` exit 0；限定源码/测试/索引的 `git diff --check -- ...` exit 0。
- Node 核对最终组件 SHA256、两组所有 P50/P95、模型无遗漏、相对链接与临时实验已移除，exit 0。
- 首次完整回归429项中的1项因重复 xmlns 失败；查明并修复实际 serializer 后重跑全量通过，失败未从分母删除。
- 新回归覆盖13/25/166个有父记录的模型、缺gene/缺mRNA的14个模型、旧上限之后的源顺序 isoform 优先级、窗口从25缩到13、SVG XML有效且保留第13个外显子。

API 页面限制仍为 reference page=1/pageSize=500/includeAncestors=true，祖先使 payload 可能多于500项；has_more 的提示继续保留。此处“完整”仅指加载进组件的已选模型，不保证已获取服务端全部注释或所有 isoform。后端未修改，未重新运行 backend gate。

## 剩余、回滚与状态

真实浏览器详情、SVG原生打开/下载、主题/窄屏/键盘、密集模型成本未验证；上一轮的浏览器线程额度问题不算本轮已完成体验门禁。本轮未再启动 Chrome，也未改系统进程限额。其他已有 evidence-review 缺陷继续保留，不因429项通过而宣称全应用无缺陷。

回滚单元：本轮的 slice 移除、XMLNS声明和 V3-3回归变更及其构建产物；不覆盖同文件的已有坐标/样式/其他工作树修改。没有任务提交：已有大量混合修改且未请求提交。置信度 B：React+XML oracle及全量回归有直接证据，真实浏览器、性能与完整 P2 仍开放。

整体 objective 保持 active。P1 删除/安装恢复、P2 分页/类型/快照完整验收、P3生产酶切、P4真实向外扩增、P5可选合成优化仍未完成，A1/A2/A3保持延后。
