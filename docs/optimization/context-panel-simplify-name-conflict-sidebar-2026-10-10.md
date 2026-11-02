---
日期: 2026-10-10
状态: 已实施并验证
基线提交: a21adf1
---

# 基因组上下文面板简化、同名冲突处理与侧边栏层级

本记录覆盖一轮用户界面修正，分三部分：引物设计页的基因组上下文面板、基因组
库的同名条目处理、以及全局侧边栏的层级与强调显示。每项都先写失败测试再实现，
并在真实浏览器中复测，而不是从代码推断。

## 环境

| 项 | 值 |
|---|---|
| 机器 | x86_64 Linux，Python 3.14.6，Node 24.12.0（`/usr/local/bin/node`） |
| 后端 | uvicorn 0.54.0，pytest 9.1.1，ruff |
| 前端 | Vite 5.4.21，vitest 2.1.9，jsdom 25.0.1 |
| 浏览器 | Chrome / HeadlessChrome 154.0.0.0，视口 1781×1198 |
| 服务 | `http://127.0.0.1:8000`，数据集 `mazie_b73_v5_gnome`（chr1，已索引，含 GFF/CDS 与 TE 注释） |
| 证据目录 | `docs/optimization/evidence/context-panel-simplify-2026-10-10/`、`docs/optimization/evidence/sidebar-hierarchy-2026-10-10/` |

## 一、基因组上下文面板

### 1.1 控件裁切（真实测量）

自定义下拉的触发器用 `truncate`（`searchable-select.jsx:220`）显示当前值，而三个
控件的固定宽度小于自身文案宽度。Chrome 154 实测触发器内文字 span：

| 控件 | 触发器宽 | 文案 | 文字可用宽 | 被裁切 |
|---|---|---|---|---|
| 每页条数 | 72 px | `500 条` | 22 px | **24 px** |
| 注释类型 | 128 px | `全部类型（1 条）` | 78 px | **40 px** |
| 图谱窗口 | 88 px | `10 kb` | 38 px | 1 px |

用户看到的是 `5…` 与 `全部类型…`——控件没有显示自己当前选中了什么。

改为 `w-[6.5rem]` / `w-[6.5rem]` / `w-[9.5rem]`，并把「全部类型（{total} 条）」
缩短为「全部」（计数已由同一行的页摘要给出）。改后实测三个控件被裁切 **0 px**，
触发器宽均为 104 px。

### 1.2 类型目录不可用时的死控件

`catalogAvailable` 为假时（本次实测的 `mazie_b73_v5_gnome` 正是此状态），类型下拉
的唯一选项是选不掉的「全部类型」。一个什么也做不了的控件，比没有更容易被误读成
功能缺失。现在该状态下不再渲染类型筛选。

### 1.3 内联英文长句 → 可悬浮且可展开的 chip

原实现把 136 字符的英文说明内联渲染，实测宽 **711 px**，正好挤在需要空间的控件条
里。现在改为 chip「类型筛选不可用」，实测宽 **99 px**。

这里有一处必须记录的取舍：把文字移到 `title` 会造成无障碍回退——非交互元素上的
`title` 对触屏不可见、对键盘不可达，而这恰恰是唯一需要重建注释库的人要读的信息。
因此 chip 是真正的 `<button>`，`aria-expanded` 指示状态，点击展开原句；同时携带
完整 `aria-label` 与 `title`。浏览器实测点击后可展开并显示原句，再次点击收起。

### 1.4 悬浮化与空间回收

- 标题下的阅读说明段落 → 标题旁 ⓘ 悬浮（`title` + `sr-only`，读屏仍可读）。
- 图例右侧的长提示句 → 图例条右端 ⓘ 悬浮。
- 轨道图高度：没有候选引物时不再预留一整行加 42px 尾部。实测
  **269 px → 209 px**（四种轨道，窗口 10 kb）。
- 「设计结果」空卡片：`py-12` + 40px 图标 → `py-6` + 20px 图标。此前它占用的竖向
  空间比上方的上下文图还大。

### 1.5 门禁

新增 `GenomeContextPanel.density.test.jsx`（5 项）。更新
`FeatureTypeFilter.integration.test.jsx` 三处旧文案断言，保留其原意（目录原因由
服务原样透传、「全部」仍居首、真实类型仍带目录计数、repeat 仍是轨道而非类型），
其中一条拆为两条，新增一条断言目录不可用时根本不提供类型控件。

## 二、同名条目冲突处理

### 2.1 冲突如何产生（已验证，非假设）

`store_fasta` 按**内容哈希**去重而非名字（`genome_service.py:605`）。因此「同名
不同内容」必然产生两条并列条目——一次优化运行一个条目、共用一个家族名，是正常
用法而非误操作。`rename_genome` 同样没有唯一性校验。

存储层不丢数据：各自保留哈希，引用 `genome_id` 的设计仍解析到正确内容。代价完全
落在用户读到的列表上：两行写着同样的字，各带一个删除按钮，点错即不可恢复地毁掉
一次运行的产物。

### 2.2 处理方式

**不拦截、不自动改名。** 服务在 `list_genomes` 中为每条标注 `name_conflict` /
`name_conflict_count`；库列表在冲突行显示警示徽章与内容哈希前 8 位，删除按钮的
无障碍名称也带上同样的区分符。未冲突的行完全不变。

新增 `tests/test_genome_name_conflict_reporting.py`（5 项）与
`GenomeLibraryPanel.nameConflict.test.jsx`（4 项）。后端一项曾因服务是模块级单例、
测试名跨用例重复而全量下失败（`assert 3 == 2`），已改为每个用例使用互不重叠的名字，
并保留一条断言专门验证缓存失效后冲突计数仍然正确。

## 三、侧边栏层级

1. **使用帮助移出侧边栏**。它是文档而非工作区，此前在每一屏都占一整行。`#/usage`
   路由与页内所有链接照常可用。
2. **克隆检查、合成优化、甲基化引物折进「其他功能」**，默认折叠，组内任一视图激活
   时自动展开，避免书签路由把自己藏起来。
3. **折叠态悬浮显示功能名称**。这里修正了一个会静默失效的实现：纯 CSS 的
   `group-hover:` 被 Tailwind 编译进 `@media (hover:hover)`，而本机无头客户端实测
   `hover: none` / `pointer: coarse`（`matchMedia` 量得），该规则整条不生效，标签
   根本不会出现。改用 React 状态驱动，同时覆盖键盘聚焦。实测悬浮后标签
   `display: block`，83 px 宽，x=55（紧贴 56 px 宽的折叠栏）。
4. **突出强调显示**。原激活行「一半高亮」：`--primary` 在本主题中**根本没有定义**
   （`getComputedStyle` 取到空串），`text-primary` 是空操作，而按钮变体自身的颜色
   又在层叠中胜出，于是文字与图标是正文深色 `rgb(23,33,43)`，旁边却配着 teal 边框
   `rgb(15,118,110)`。改从真实存在的令牌 `--sidebar-active-fg` 内联取色，并移除
   与激活态竞争的 `bg-primary/5` 优先级底色。实测激活行文字 `rgb(17,94,89)`、
   边框 `rgb(15,118,110)`、底色 `rgb(230,245,242)`，未激活行文字 `rgb(23,33,43)`。

## 四、其他页面检查

对 10 条路由逐一扫描：控件文字裁切（比较 `.truncate` span 的 `scrollWidth` 与
`clientWidth`）与容器溢出（`scrollWidth > clientWidth` 且 `overflow-x: visible`）。

- **有内容态的 5 页**（引物设计、批量设计、模板库、参数模板、克隆检查）：裁切 0 处，
  溢出 0 处。
- **克隆检查页的 2 处超宽文本不成立**：950 px / 896 px 的两段是卡片顶部的正常说明
  文案，不与任何控件争空间，与上下文页那类缺陷成因不同，不作修改。
- **4 页处于空状态**（特异性检查、质量复核、热力学检查、合成优化、任务历史），需要
  输入或历史数据才能渲染结果态。**未验证**：这些页面的内容态是否存在同类裁切。

## 五、门禁结果

```
后端   .venv/bin/python -m pytest tests/ -q        → 1571 passed, 1 skipped, 34 deselected（306.54 s，exit 0）
后端   .venv/bin/python -m ruff check primer3 tests → All checks passed!（exit 0）
前端   npm run lint                                  → exit 0
前端   npm run test:run                              → 555 passed | 1 failed（78 文件）
前端   npm run build                                 → exit 0
前端   node scripts/sync-web-assets.mjs             → Synced（35 assets）
```

唯一失败项是 `HeaderCompressed.review.test.jsx` 的多成员 gzip 用例，是此前已定性
的运行时契约差异（Chrome 对拼接 gzip 成员抛 `Junk found after end of compressed
data`，Node 24 静默拼接），与本轮改动无关，本轮未触碰该文件。

## 回滚单元

- 上下文面板：`frontend/src/features/primer-design/GenomeContextPanel.jsx`、
  `frontend/src/features/results/ResultsPanel.jsx`、
  `frontend/src/shared/lib/i18n.jsx` 的上下文相关键。
- 同名冲突：`primer3/web/services/genome_service.py` 的 `_mark_name_conflicts`、
  `frontend/src/features/genome/GenomeLibraryPanel.jsx`。
- 侧边栏：`frontend/src/app/navigation.js`、`frontend/src/shared/components/layout/Sidebar.jsx`。

三部分互不依赖，可单独回滚。
