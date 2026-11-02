# P1 参考安装刷新恢复：安装中途刷新不再失联

> 日期：2026-10-05
> 状态：**已实施**。参考安装任务 id 持久化 + 挂载恢复 + 完成后清理；顺带修掉一个会让失败提示直接崩溃的缺陷。前端门禁通过，**无后端改动**。
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) line 139
> 所属：[P1 删除与并发](genome-library-delete-concurrency-verification.md) 剩余项「参考安装刷新恢复」

## 缺陷

参考安装在服务器上跑（要下载、建索引），可能几分钟。`GenomeWorkspace.jsx` 把任务 id 放在纯 React state 里：

```js
const [resourceJobId, setResourceJobId] = useState(null)   // 修复前
```

页面一刷新，`resourceJobId` 归零，而**任务在服务器上照跑**。用户看到的是：进度条没了、结果没了、连失败提示也没有，而「安装」按钮因为 `resourceJobId == null` 又变回可点——看起来像从没装过。再点一次就是重复安装，或者撞上 409。

对照：同一组件里的**索引任务早就做了持久化**（`primer3-genome-index-progress-v1`，line 347），挂载时恢复、继续轮询。参考安装是同一个组件、同一种「长耗时 + 需要跨刷新跟踪」的场景，唯独它漏了。这不是设计上要区别对待，是漏做。

## 改动

`primer3-genome-resource-install-v1`，与索引任务的 key 分开（两者是不同的任务，串台比丢失更难查）。三处：

- 提交安装时写入 `{ jobId }`
- `useState` 初始值从 localStorage 恢复，`useJob` 照常轮询
- 任务交付结果（completed / failed / cancelled / interrupted）时删除记录

删除而不是标记 `terminal`，是**先复杂后简化**的结果。第一版给记录加 `terminal: true`，理由是区分「刷新时还在跑」和「完成后再刷新」。但删除和结果生效在同一个同步块里，`terminal` 永远不会真的出现在记录里——它区分的是一个不存在的事件。已删掉，理由写在代码注释里，避免下一个人再加回来。

## 顺带修掉的缺陷

`resourceJob.error` 是 API 的错误对象 `{code, message, details, request_id}`，原代码整个塞进 `status.message`：

```js
setStatus({ type: "error", message: resourceJob.error || t("genome.resourceInstallFailed") })   // 修复前
```

React 渲染对象作为 child 会**抛异常**而不是显示失败——所以参考安装失败时，页面不是显示错误，是炸掉。测试第一次跑就撞上了：

```
Objects are not valid as a React child (found: object with keys {message})
```

这条错误路径之前**没有任何测试覆盖**，所以一直没暴露。

## 测试

`frontend/src/features/genome/GenomeWorkspaceResourceRecovery.test.jsx`，4 项。修复前 5 项中 4 项失败（另 1 项是被这个崩溃挡住），修复后全过：

| 测试 | 断言 |
|---|---|
| 提交时记录任务 id | 装完记录里含 `install-1`，且 `mutateAsync("demo")` 收到资源 id |
| 恢复后确实在轮询 | `useJob` 收到 `install-2`，而不是别的 id |
| 恢复后认领安装结果 | 完成的 genome 被写进 `primer3-current-genome` |
| 交付后清除记录 | 记录变 `null`，失败信息可见 |

第三项是「恢复」和「重新安装」的区别：如果只是恢复了轮询却没认领结果，刷新回来的用户会看到一个装好了但没被选中的基因组，等于没装。

## 门禁

| 命令 | 结果 |
|---|---|
| `npm run test:run -- …singleThread=true`（前端全量） | **65 files / 494 tests passed**（exit 0） |
| `npm run lint` | exit 0（含修掉一处新增的 `react-hooks/exhaustive-deps`） |
| `npm run build` | exit 0 |
| `node scripts/check-frontend-budget.mjs` | **+4,777 B**（限 15,360 B，未重新基线） |
| `node scripts/sync-web-assets.mjs` | 35 assets |

**无后端改动**，后端门禁未重跑。

## 未验证

- **没有真实浏览器验收**。这 4 项是 jsdom 装配级证据；真实刷新行为（`beforeunload` 时序、localStorage 在多标签页下的可见性）没验。
- **没有多标签页场景**。两个标签页同时开着参考库页，一个提交安装，另一个会在 localStorage 里看到 jobId——但第二个标签页的 state 不会更新（没有 `storage` 事件监听），仍看不到进度。要真正支持需要监听 `storage` 事件，未做。
- **安装失败后没有重试入口的专门设计**。按钮恢复可点即隐式重试，没有「上次失败的原因」提示。
- **取消安装未测**。`useCancelJob` 在 mock 里，返回 `isPending: false`；真实的取消-再-恢复路径没走。
- **没有后端侧的配合改动**：任务在服务器重启后会被标 `interrupted`，前端会显示失败并清记录——这条路径未测。
