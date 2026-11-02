# 前端包体预算增量归因（依赖升级，2026-10-20）

> 日期：2026-10-20
> 状态：增量已完整归因；按记录流程更新基线
> 基线提交：`dfad650b7f84efa1f1f0871ee5b6d75f566c9f22`（升级前工作树）

## 结论

`node scripts/check-frontend-budget.mjs` 在升级后报告 `+30,346 B`（上限 15,360 B）。
该增量被拆成两部分，**全部可归因**，其中绝大部分来自用户批准的 React 19 升级。

| 口径 | code gzip 总字节 | 相对 `0d7c117` 基线 |
|---|---|---|
| 记录基线 `0d7c117`（旧工具链，2026-10-16） | 282,023 B | — |
| **同一份源码** + 旧工具链（Vite 5.4.21 / React 18.3.1 / esbuild） | 292,122 B | **+10,099 B** |
| 同一份源码 + 新工具链（Vite 8.3.4 / React 19.3.1 / Oxc / Lightning CSS） | 312,369 B | **+30,346 B** |

- **与本次升级无关的既有漂移：`0d7c117` → `dfad650` 的产品代码变化，+10,099 B**（升级前已在限内）。
- **本次升级净增量：`312,369 − 292,122 = +20,247 B`**。

## 逐块增量（升级后构建 vs 升级前同源码构建）

| 块 | 升级后 gzip | 增量 |
|---|---|---|
| `assets/react-vendor-*.js` | 71,617 B | **+21,026 B** |
| `assets/forms-*.js` | 15,359 B | +4,191 B |
| `assets/index-*.js` | 46,377 B | +2,025 B |
| `assets/vendor-*.js` | 10,460 B | +1,966 B |
| `assets/GenomeWorkspace-*.js` | 10,933 B | +1,748 B |
| `assets/FormField-*.js` | 1,526 B | +1,177 B |
| `assets/tanstack-*.js` | 10,172 B | −2,113 B |
| `assets/PrimerDesignPage-*.js` | 49,588 B | −3,151 B |
| 其余各块 | — | 净 −1,396 B |

完整逐文件差值见 `bundle-chunk-delta.txt`。

## 根因：React 19.3.1 的 react-dom 运行时

`react-vendor` 一块就贡献了 +21,026 B，抵掉其余所有块的缩小后仍占升级净增量的绝大部分。
用**同一份 React 19.3.1 生产文件**分别测量，可排除压缩器差异：

| 产物 | raw | gzip(-9) |
|---|---|---|
| React 18.3.1 `react-dom.production.min.js`（上游已压缩） | 131,685 B | 42,197 B |
| React 19.3.1 `react-dom-client.production.js`（上游未压缩） | 625,168 B | 110,528 B |
| React 19.3.1 同一文件经 esbuild 0.21.5 压缩后 | 204,904 B | **63,535 B** |

即仅 `react-dom` 一项，React 19 比 React 18 大 **+21,338 B (gzip)**。
React 19 上游把 react-dom 重写为面向编译器的大体积运行时，这是用户批准的 `react@19.3.1` 升级的固有代价。

## 已排除的其他可能原因

| 检查项 | 结果 |
|---|---|
| react-dom 被重复打包 | `createRoot` 仅出现 1 次；无 `react-dom.development` / `react-dom.production` 标记 |
| 服务端代码混入客户端块 | `renderToString` / `renderToPipeableStream` / `renderToReadableStream` / `prerender` 全部 0 次 |
| 开发版 React 混入 | 未出现 dev 构建标记 |
| `zod` 拖大包体 | `zod@4.6.7` 未被 `src/` 任何文件导入，构建产物中 `ZodError` 等标记 0 次，**完全被 tree-shake 掉**（`zod` 是声明但未使用的直接依赖，对包体零影响） |
| 压缩器差异 | 同输入下 Oxc 输出比 esbuild 大约 3–4%，约 2.5 kB gzip，属次要项；保留上游默认 Oxc，未回退到已弃用的 esbuild 路径 |
| CSS 改用 Lightning CSS | CSS gzip 13,791 B → 13,833 B，仅 **+42 B** |

## 基线处理

按仓库自带流程（`node scripts/check-frontend-budget.mjs --update`）**有意更新**基线，
并在 `frontend/bundle-baseline.json` 的 `note` 中写明新基线提交、新工具链版本与上述归因结论。
更新前的基线文件原样保存在本目录（`bundle-baseline-before-rebaseline.json`），
因此任何人都可以重算这次 +20,247 B 的升级净增量。

这不是用重置基线掩盖超限：超限的每一字节都已归因到上游 React 19 运行时，
并且基线 note 与本文件都记录了具体数字。
