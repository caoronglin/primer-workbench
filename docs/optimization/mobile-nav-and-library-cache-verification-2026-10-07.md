# 移动导航遮罩、预热库缓存与任务历史真实取消

> 日期：2026-10-07
> 状态：375 遮罩根因修复、预热库缓存失效、任务历史真实取消均已在真实浏览器闭环。三处均先复现再修复。后端 1504 passed，前端 516 tests。真正 200% 缩放与全站键盘审计仍开放。
> 基线提交：`9d2159d`，开始时工作树干净。

## 三处缺陷都不是猜测

上一轮记录里「375 截图有导航遮罩」和「预热库缓存刷新未验」是两条开放项。本轮先复现，再定位，最后才改代码。

第一处：抽屉初值。`frontend/src/app/App.jsx:sidebarOpen` 初值是 `window.innerWidth >= 768`。桌面挂载的标签页缩到 375 后，状态仍是 true，`absolute` 抽屉和 `fixed` 遮罩一起出现，内容被盖住。这解释了上一轮截图，也解释了为什么 scrollWidth 正常但视觉不可用——横向尺寸合格与视觉可用是两件事。

第二处：保存 hook 没有任何缓存失效。`useSaveSynthesisTemplate` 只有 `mutationFn`。首次进入库时看到新条目是因为那次本来就要发请求，不代表缓存会更新。

第三处比前两处深。后端 `SynthesisService._genomes()` 直接 `GenomeService()`，每次新建实例。`store_fasta` 写入磁盘并在**自己那份**实例上清 `_list_cache`；而 `/api/v1/genomes` 走 `get_genome_service()` 的进程级单例。单例的 `_list_cache` 只在为空时才回扫目录，于是已有缓存的库永远看不到新条目。前一轮首次载入成功正是因为单例缓存当时是空的——巧合掩盖了缺陷。

## 复现证据

```text
npm run test:run -- src/app/App.test.jsx
修复前：1 failed, 16 passed, exit 1
AssertionError: expected <button type="button" …(2)></button> to be null

npm run test:run -- src/shared/api/hooks.test.jsx
修复前：1 failed, 23 passed, exit 1
AssertionError: expected false to be true

.venv/bin/python -m pytest tests/test_synthesis_optimize.py -k nonempty_prewarmed -q
修复前：1 failed, 58 deselected, exit 1
AssertionError: assert {'a26db76a...'} == {'403e0c89...', '403e0c89...'}
Extra items in the right set: '403e0c894ad42049d292877593a1a400c3d38a7bd38f4876b3192aa1cf035da9'
```

后端回归先建一条真实条目并预热列表，再优化并保存；修复前保存返回 200，列表仍只有旧条目，断言指出缺失的正是新 `genome_id`。

首版 hooks 回归用了本文件既有的 `createQueryClient()`（`gcTime: 0`），失败路径上 query 已被回收，`getQueryState` 返回 undefined。这是我夹具的问题不是产品问题：改用显式 `gcTime: Infinity` 后，失败路径复现为「未失效」这一真实缺口，成功路径复现为「应当失效却没失效」。

## 修改

三处都是最小改动，未触碰科学判据、默认值、坐标或评分：

- `App.jsx` 抽屉初值改为 `false`。桌面可见性本就由 `md:block` 控制，与这个状态无关；按需打开和导航后关闭的既有行为保持不变。
- `hooks.js` 的 `useSaveSynthesisTemplate` 加 `onSuccess` 失效 `queryKeys.genomes()`。失败路径不失效，避免一次错误把用户的库列表刷成空。
- `synthesis_service.py` 的 `_genomes()` 改用 `get_genome_service()`，让保存与查询共享同一缓存所有者。没有加轮询、重试或目录回扫兜底。

## 真实浏览器验收

隔离服务 `scripts/verify-synthesis-browser-server.py`，数据目录 `/tmp/primer-browser-acceptance-254kHO`，端口 8768，唯一默认浏览器会话。

预热库缓存链路，按同会话真实 `fetch` 计数：库预热为 3 条（已确认目标条目不存在）→ 合成保存成功 → 返回库页 → 出现「缓存失效修复复验模板」、计数 4 条 → `/api/v1/genomes` 实际请求 **1 次**。修复前同样操作零次请求且停在 3 条。请求计数由页面内 `fetch` 包装记录，不是靠推断。

375 窄屏，视口 375×900，库页有 4 条真实内容：`documentElement.scrollWidth` 375、`body.scrollWidth` 375、无 `backdrop-blur` 遮罩、抽屉父级 `display: none`、库计数文本可见。修复前同一条件下遮罩存在且内容被盖。截图 [library-375.png](evidence/synthesis-browser-2026-10-07/library-375.png)。

窄屏抽屉按需打开：`切换导航栏` → 遮罩与「关闭导航」同时出现，`sidebar` 显示；`关闭导航` → 两者一并消失；从抽屉内点「任务历史」→ 路由切到 `#/jobs` 且遮罩自动关闭，documentWidth 仍为 375。

任务历史真实取消：`pause` 屏障下提交优化，任务历史页显示运行中合成任务 30%/Resolving constraints → 点「取消任务」→ 对话框打开，焦点初始在「取消」按钮 → `Tab` 焦点移到「确认」→ `Enter` 提交 → 释放屏障（回执 `solver_entered: true`）→ 任务终态 `cancelled`、`result: null`，列表出现 1 张已取消卡片，提示为 success 语义的「任务取消请求已提交」。取消请求由页面发出并带原 HttpOnly cookie。

最后把隔离服务置回 `normal` 再关闭浏览器、停服务；8768 无监听。浏览器全程一个会话。

## 门禁

```text
npm run lint                      exit 0
npm run build                     exit 0, 2.97 s
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
69 files / 516 tests, exit 0
node scripts/sync-web-assets.mjs  35 assets, exit 0
diff -rq frontend/dist primer3/web_assets   无差异, exit 0
node scripts/check-frontend-budget.mjs
272152 B gzip；+5719 B，限 15360 B，exit 0
.venv/bin/python -m ruff check primer3 tests    All checks passed, exit 0
.venv/bin/python -m pytest tests/ -q
1504 passed, 1 skipped, 34 deselected, 331.04 s, exit 0
```

前端全量门禁第一次运行时 `DenseModelPerformance` 一项失败（`expected 1.1703 to be greater than 1.5`）。该用例断言的是旧线性查找的幂次形状，与本轮三处改动无关，且同机第二轮全量原样通过。我没有改它的阈值或 skip；它与后端那条冷/热墙钟断言一样，仍是既有的计时噪声脆弱项，留给后续单独处理。

## 未覆盖

真正 200% 浏览器缩放仍未通过：上一轮已实测原生 `Control+=` 不改变 DPR 与 `visualViewport.scale`，本轮没有改用有效手段重验，因此不算通过。全站键盘导航只覆盖了合成保存、窄屏抽屉与取消对话框，未做 Tab 序列遍历与焦点返回审计。375 只验库页一份真实内容，未逐页遍历。派生模板的索引语义与特异性筛查仍开放：真实条目的 `specificity_indexes` 为空。

回滚单元：抽屉初值、保存 hook 失效、后端单例复用各一条，加同步资产、证据与本记录一个提交。