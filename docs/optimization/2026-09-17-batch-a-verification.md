# 第二轮 Batch A：配置修复验证记录

> 日期：2026-09-17
> 状态：已实施；后端自动化验证通过，真实浏览器跨源验证未执行
> 基线提交：`e5e0123`（`auto/audit-hardening-2026`）；本次修改尚未提交

## 范围与结果

- `primer3/web/settings.py`：`cors_origins` 使用 `Annotated[list[str], NoDecode]`，before validator 拆分逗号字符串，保留直接传入的列表；after validator 去空白并拒绝精确通配符 `*`。
- `primer3/web/app.py:create_app`：由 Settings 读取 CORS，因此环境变量及 `.env` 使用同一配置路径。显式名单允许 credentials；空名单不允许任何跨源 Origin。
- `Settings._empty_local_data_root`：仅将此可选目录的空字符串/纯空白归一为 None。没有启用全局 `env_ignore_empty`，避免改变其他字段的空值与优先级语义。
- 默认来源限于 localhost/127.0.0.1 的 5173 端口；3080 可显式配置。README 与 `.env.example` 已注明兼容性变化。
- `tests/test_config_contract.py`：移除 CORS 的非 Settings 白名单豁免。
- `tests/test_cors_contract.py`：新增 18 项配置与应用连线测试，包括环境覆盖 `.env`、空名单禁用跨源、列表类型验证、空目录回退。

## 故障定位与纠正

初次测试得到 7 failed / 1 passed（此前会话记录）。初次实现后仍有 5 项失败。
本轮单项命令实际 exit 1：

```bash
.venv/bin/python -m pytest tests/test_cors_contract.py::TestCorsOriginsSetting::test_env_var_maps_to_settings_field -q
```

异常链为 `EnvSettingsSource → decode_complex_value → json.loads → SettingsError`。
设置源在字段验证器之前解析 list 为 JSON，故只添加 before validator 不够；必须对该字段使用 NoDecode，保留其他复杂字段原有解码行为。修正后第一轮定向检查 29 passed；补齐边界测试后 39 passed。

原测试曾直接 `os.environ.pop`，现改为 `monkeypatch.delenv`，确保环境在测试后恢复。

## 验证命令与退出码

工作目录为仓库根目录；Python 3.14.6，使用现有 `.venv`，未升级依赖。

| 命令 | exit | 结果 |
|---|---:|---|
| `.venv/bin/python -m pytest tests/test_cors_contract.py tests/test_config_contract.py tests/test_settings.py -q` | 0 | 39 passed，1 条 Starlette TestClient 弃用告警 |
| `.venv/bin/python -m pytest tests/ -q -rs` | 0 | 527 passed，3 skipped，1 warning，58.53s |
| `.venv/bin/python -m ruff check primer3 tests` | 0 | All checks passed |
| `.venv/bin/python scripts/check-version-sync.py` | 0 | 版本一致 |
| `git diff --check` | 0 | 无空白错误 |

3 个 skip：两项 B1 需要 Bowtie/bowtie-build，一项需要 samtools。它们不是通过。
上述耗时只是门禁执行记录，不是性能基准；未测 P50/P95、真实浏览器、Docker 或外部工具。前端和静态资源未修改，本批没有重跑前端门禁。

## 审计措辞修正

- TestClient 的 CORS 响应头不能证明真实浏览器可访问全部任务。网络可达性、浏览器私网限制、SameSite cookie 与任务 owner 校验仍是独立边界。
- 原报告中“公式字符串保留”不等于已证明 Excel/DDE 执行；后续导出修复应区分 CSV 文本、XLSX cell 类型和电子表格软件行为。
- 单一源码 grep 与单元测试不能证明不存在任何科学错误或安全漏洞。本批只确认上述配置修复。

## 回滚与后续

回滚单位为本批配置代码、测试、README、`.env.example` 及对应状态记录；保留用户此前批准的 plan 重写，不做全仓库 reset。没有提交 commit。
Batch B/C/D 未实施；413 的 CORS 中间件顺序、导出格式、同步请求预算、Docker 与缓存清理不在本批变更范围。
