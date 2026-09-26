#!/usr/bin/env python
"""Generate a traceable backend function/API reference from the live AST.

Output: docs/api/backend-reference.md

Every entry carries a ``source: path:line`` anchor so a reader can verify a
claim without trusting the doc.  Run with the project venv:

    .venv/bin/python scripts/docgen_backend_reference.py
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "primer3" / "web"
OUT = ROOT / "docs" / "api" / "backend-reference.md"

SERVICE_FILES = sorted(WEB.glob("services/*.py"))
SCHEMA_FILES = sorted(WEB.glob("schemas/*.py"))
ROUTE_FILES = sorted(WEB.glob("api/v1/*.py"))

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def clean_doc(node: ast.AST) -> str:
    doc = ast.get_docstring(node) or ""
    para: list[str] = []
    for line in doc.splitlines():
        if line.strip():
            para.append(line.strip())
        elif para:
            break
    return " ".join(para)


def render_annotation(node: ast.AST | None) -> str:
    if node is None:
        return ""
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive
        return "?"


def render_signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    a = fn.args
    parts: list[str] = []
    pos = list(getattr(a, "posonlyargs", [])) + list(a.args)
    defaults: list[str | None] = [None] * (len(pos) - len(a.defaults)) + [
        render_annotation(d) for d in a.defaults
    ]
    for arg, default in zip(pos, defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += f": {render_annotation(arg.annotation)}"
        if default is not None:
            text += f" = {default}"
        parts.append(text)
    if a.vararg is not None:
        parts.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        parts.append("*")
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        text = arg.arg
        if arg.annotation is not None:
            text += f": {render_annotation(arg.annotation)}"
        if default is not None:
            text += f" = {render_annotation(default)}"
        parts.append(text)
    if a.kwarg is not None:
        parts.append("**" + a.kwarg.arg)
    ret = f" -> {render_annotation(fn.returns)}" if fn.returns is not None else ""
    prefix = "async def" if isinstance(fn, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {fn.name}({', '.join(parts)}){ret}"


def raised_exceptions(fn: ast.AST) -> list[str]:
    found: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc
            if isinstance(exc, ast.Call):
                exc = exc.func
            if isinstance(exc, (ast.Name, ast.Attribute)):
                found.add(ast.unparse(exc))
    return sorted(found)


def field_constraints(call: ast.Call) -> str:
    keys = ("ge", "gt", "le", "lt", "min_length", "max_length", "pattern")
    out = []
    for kw in call.keywords:
        if kw.arg in keys:
            out.append(f"{kw.arg}={render_annotation(kw.value)}")
    return ", ".join(out)


def field_default(value: ast.AST | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
        if value.func.id == "Field":
            for kw in value.keywords:
                if kw.arg == "default":
                    return render_annotation(kw.value)
                if kw.arg == "default_factory":
                    return f"factory({render_annotation(kw.value)})"
            return "—"
        return render_annotation(value)
    return render_annotation(value)


def docstrings_section() -> list[str]:
    lines: list[str] = []
    lines.append("## 服务层公开 API")
    lines.append("")
    lines.append("按模块列出 `primer3/web/services/` 的模块级公开函数/类。下划线前缀的内部符号已省略；参数/返回标注原样取自源码签名。")
    lines.append("")
    for path in SERVICE_FILES:
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        symbols = [
            n
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and not n.name.startswith("_")
        ]
        if not symbols:
            continue
        mod_doc = clean_doc(tree)
        lines.append(f"### `{rel(path)}`")
        lines.append("")
        if mod_doc:
            lines.append(f"_{mod_doc}_")
            lines.append("")
        for node in symbols:
            if isinstance(node, ast.ClassDef):
                bases = ", ".join(render_annotation(b) for b in node.bases)
                header = f"#### class `{node.name}`" + (f" ({bases})" if bases else "")
                lines.append(header)
                lines.append("")
                lines.append(f"- 来源：`{rel(path)}:{node.lineno}`")
                if clean_doc(node):
                    lines.append(f"- 说明：{clean_doc(node)}")
                methods = [
                    m
                    for m in node.body
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not m.name.startswith("_")
                ]
                for m in methods:
                    lines.append(f"- `{render_signature(m)}` — 来源 `{rel(path)}:{m.lineno}`")
                lines.append("")
            else:
                lines.append("```python")
                lines.append(render_signature(node))
                lines.append("```")
                lines.append("")
                lines.append(f"- 来源：`{rel(path)}:{node.lineno}`")
                if clean_doc(node):
                    lines.append(f"- 说明：{clean_doc(node)}")
                exc = raised_exceptions(node)
                if exc:
                    lines.append(f"- 可能抛出：{', '.join('`'+e+'`' for e in exc)}")
                lines.append("")
    return lines


def schemas_section() -> list[str]:
    lines: list[str] = []
    lines.append("## 请求 / 响应模型（Pydantic）")
    lines.append("")
    lines.append("字段的默认值与校验约束直接取自 `Field(...)`；`—` 表示无显式默认（必填或继承）。")
    lines.append("")
    for path in SCHEMA_FILES:
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        if not classes:
            continue
        lines.append(f"### `{rel(path)}`")
        lines.append("")
        for cls in classes:
            lines.append(f"#### `{cls.name}` — 来源 `{rel(path)}:{cls.lineno}`")
            lines.append("")
            if clean_doc(cls):
                lines.append(clean_doc(cls))
                lines.append("")
            rows = []
            for stmt in cls.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    name = stmt.target.id
                    if name.startswith("_"):
                        continue
                    ann = render_annotation(stmt.annotation)
                    default = field_default(stmt.value)
                    constraints = (
                        field_constraints(stmt.value)
                        if isinstance(stmt.value, ast.Call)
                        else ""
                    )
                    rows.append((name, ann, default, constraints or "—"))
            if rows:
                lines.append("| 字段 | 类型 | 默认 | 约束 |")
                lines.append("|---|---|---|---|")
                for name, ann, default, constraints in rows:
                    lines.append(f"| `{name}` | `{ann}` | `{default}` | `{constraints}` |")
                lines.append("")
    return lines


def routes_section() -> list[str]:
    lines: list[str] = []
    lines.append("## v1 端点")
    lines.append("")
    lines.append("由 `api/v1/*.py` 的 `@router.<method>` 装饰器抽取。")
    lines.append("")
    lines.append("| Method | Path | 处理函数 | 说明 | 来源 |")
    lines.append("|---|---|---|---|---|")
    rows = []
    for path in ROUTE_FILES:
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call):
                    continue
                func = dec.func
                if not isinstance(func, ast.Attribute) or func.attr not in HTTP_METHODS:
                    continue
                route_path = render_annotation(dec.args[0]) if dec.args else "?"
                route_path = route_path.strip("'\"")
                rows.append(
                    (
                        func.attr.upper(),
                        route_path,
                        node.name,
                        clean_doc(node) or "—",
                        f"{rel(path)}:{node.lineno}",
                    )
                )
    for method, route_path, handler, doc, src in sorted(rows, key=lambda r: (r[1], r[0])):
        lines.append(f"| `{method}` | `{route_path}` | `{handler}` | {doc} | `{src}` |")
    lines.append("")
    return lines


def settings_section() -> list[str]:
    path = WEB / "settings.py"
    if not path.exists():
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = ["## 配置项（Settings）", ""]
    lines.append(f"来源：`{rel(path)}`。环境变量前缀与派生规则见 `primer3/web/settings.py`。")
    lines.append("")
    target = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            target = node
            break
    if target is None:
        return lines + ["", "_未找到 `Settings` 类。_", ""]
    rows = []
    for stmt in target.body:
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            name = stmt.target.id
            if name.startswith("_"):
                continue
            ann = render_annotation(stmt.annotation)
            default = field_default(stmt.value)
            rows.append((name, ann, default, f"{rel(path)}:{stmt.lineno}"))
    lines.append("| 字段 | 类型 | 默认 | 来源 |")
    lines.append("|---|---|---|---|")
    for name, ann, default, src in rows:
        lines.append(f"| `{name}` | `{ann}` | `{default}` | `{src}` |")
    lines.append("")
    return lines


def main() -> None:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    body: list[str] = []
    body.append("# 后端函数 / API 参考")
    body.append("")
    body.append(
        "> 本文件由 `scripts/docgen_backend_reference.py` 从源码 AST 生成；"
        f"生成时间 {stamp}。"
    )
    body.append("> 状态：`参考`。无 `spec.md`，行为以当前实现为准（来源逐条标注）。")
    body.append("")
    body.append("## 范围与约定")
    body.append("")
    body.append("- 覆盖 `primer3/web/api/v1/`、`primer3/web/services/`、`primer3/web/schemas/`、`primer3/web/settings.py`。")
    body.append("- 不含 vendored `primer3/src/`（C 库）与前端。")
    body.append("- 每条目的 `来源：path:line` 可点击到源码核对；标注 `待确认` 表示来源中未给出明确说明。")
    body.append("")
    body.extend(routes_section())
    body.extend(docstrings_section())
    body.extend(schemas_section())
    body.extend(settings_section())
    body.append("## 资料来源")
    body.append("")
    body.append("- 全部条目来自上述源码文件的 AST 抽取（见生成脚本）。")
    body.append("- 端点汇总可与 `docs/api/openapi.md` 交叉核对。")
    body.append("")
    OUT.write_text("\n".join(body), encoding="utf-8")
    print(f"wrote {rel(OUT)} ({len(body)} lines)")


if __name__ == "__main__":
    main()
