#!/usr/bin/env bash
# 云原生开发的「解释器选择 + .venv 修复」共享逻辑。
#
# 背景（2026-09-11 两次事故，构建 cnb-74o-1k28dipun-001 / cnb-hv7-1k28e092r）：
#   1. `$: vscode: -> options.launch` 在 Prepare 阶段、**早于 stages** 执行，
#      而且**不在 stages 的容器里**。平台解析这条命令时就先给
#      `/workspace/.venv/bin/python` 建了一个指向平台自带解释器的占位软链
#      （那时 stages 还没建 .venv），那台解释器没有 uvicorn。
#   2. 平台托管的 Python 由 uv 管理并带 EXTERNALLY-MANAGED 标记，`pip install`
#      会报 `error: externally-managed-environment`（PEP 668）并以非 0 退出。
#      因此「就地 pip 安装」这条老兜底路径在本环境里根本不成立。
#   3. `python -m venv` 生成的 python / python3 是相对软链，且可能互相指来指去
#      （python -> python3 -> python3.11 -> python3），一旦被平台改写就会成环，
#      任何「顺着软链找真实文件」的探测都拿不到结果；只有 python3.x 是解释器
#      实体（要么是 ELF 副本，要么是指向平台解释器的软链）。
#
# 结论：解释器以「文件路径」的形式记录在 workspace 里（setup 阶段写一次），
# 之后所有脚本只认这份记录；记录缺失时退回「.venv/bin 下第一个真实可执行的
# 解释器文件」。全程不使用平台 python3，也不做 pip 就地安装。
# 本文件被各脚本 source，不要直接执行。

_cloud_dev_root() {
  if [ -n "${ROOT:-}" ]; then
    printf '%s\n' "$ROOT"
  else
    (cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
  fi
}

# 解释器记录文件（workspace 内，随 .venv 一起跨阶段 / 跨容器可见）。
_cloud_dev_python_record() {
  printf '%s/.venv/cloud-dev-python\n' "$(_cloud_dev_root)"
}

# 在候选里挑「真实存在的可执行文件」，跳过软链。
# 用 `case` + 显式命令替换，避免 `[ ! -L ]` 与 `!` 在嵌套 if 中的坑。
_not_a_symlink() {
  local p="$1"
  [ -L "$p" ] && return 1
  return 0
}

# 备份解释器：把 .venv/bin 下第一个真实可执行文件复制成 python-venv。
# 之所以复制而不是软链：平台会解引用 `.venv/bin/python*` 并把它们改回自己的
# 解释器；只有「非软链的实体文件」不会被改写，且位于 .venv/bin 下去执行时
# 依然会被当作 venv（sys.prefix 指向 .venv）。
_materialize_venv_python() {
  local root src dst real
  root="$(_cloud_dev_root)"
  dst="$root/.venv/bin/python-venv"

  if [ -f "$dst" ]; then
    if _not_a_symlink "$dst" && [ -x "$dst" ]; then
      printf '%s\n' "$dst"
      return 0
    fi
  fi

  # 候选来源：优先 .venv/bin 下的实体解释器；全是软链（本机构建 venv 的常见
  # 形态）时，退而把 `readlink -f` 解析出的真实解释器复制过来——复制到
  # `.venv/bin/python-venv` 后它依然会以 venv 身份运行（sys.prefix=.venv）。
  for src in "$root"/.venv/bin/python3.* "$root"/.venv/bin/python3 \
             "$root"/.venv/bin/python; do
    if [ ! -f "$src" ]; then
      continue
    fi
    if [ -L "$src" ]; then
      continue
    fi
    if [ ! -x "$src" ]; then
      continue
    fi
    cp -f "$src" "$dst" || return 1
    chmod +x "$dst"
    printf '%s\n' "$dst"
    return 0
  done

  # 全是软链：解析出真实解释器再复制
  for src in "$root"/.venv/bin/python3.* "$root"/.venv/bin/python3 \
             "$root"/.venv/bin/python; do
    if [ ! -e "$src" ]; then
      continue
    fi
    real="$(readlink -f "$src" 2>/dev/null)" || continue
    if [ -z "$real" ]; then
      continue
    fi
    if [ ! -f "$real" ]; then
      continue
    fi
    if [ ! -x "$real" ]; then
      continue
    fi
    cp -f "$real" "$dst" || return 1
    chmod +x "$dst"
    printf '%s\n' "$dst"
    return 0
  done
  return 1
}

# 读取记录文件里的解释器路径；只要可执行就复用它。
_recorded_venv_python() {
  local record py
  record="$(_cloud_dev_python_record)"
  [ -s "$record" ] || return 1
  py="$(head -n 1 "$record")"
  [ -n "$py" ] || return 1
  [ -f "$py" ] && [ -x "$py" ] || return 1
  printf '%s\n' "$py"
}

# 定位可用的 .venv 解释器（绝对路径）。顺序：
#   1. setup 阶段写下的记录；
#   2. .venv/bin 下现成的 python-venv 备份；
#   3. 现场把 .venv/bin 里的解释器实体备份成 python-venv。
detect_venv_python() {
  local root resolved
  root="$(_cloud_dev_root)"

  if resolved="$(_recorded_venv_python)"; then
    printf '%s\n' "$resolved"
    return 0
  fi

  if resolved="$(_materialize_venv_python)"; then
    printf '%s\n' "$resolved"
    return 0
  fi

  return 1
}

# 把 .venv/bin/{python,python3} 重新指向可用解释器，导出 VIRTUAL_ENV/PATH，
# 并把解释器路径写进记录文件（供后续无软链依赖地取用）。
activate_venv() {
  local root py_abs link
  root="$(_cloud_dev_root)"
  # 先落一份「不会被平台改写 / 不会成环」的解释器副本作为唯一入口。
  py_abs="$(_materialize_venv_python)" || py_abs="$(detect_venv_python)" || return 1

  # 用**绝对路径**建软链：平台会解引用相对软链并把它改回自己的解释器。
  for link in python python3; do
    if [ -e "$root/.venv/bin/$link" ]; then
      if _not_a_symlink "$root/.venv/bin/$link"; then
        continue
      fi
    fi
    [ "$(readlink "$root/.venv/bin/$link" 2>/dev/null)" = "$py_abs" ] && continue
    ln -sfn "$py_abs" "$root/.venv/bin/$link"
  done

  mkdir -p "$root/.venv" 2>/dev/null || true
  printf '%s\n' "$py_abs" >"$(_cloud_dev_python_record)" 2>/dev/null || true

  export VIRTUAL_ENV="$root/.venv"
  export PATH="$VIRTUAL_ENV/bin:$PATH"
  export PY_VENV_PYTHON="$py_abs"
  return 0
}

# 统一的解释器入口（绝对路径，不受软链改写影响）。
venv_python() {
  if [ -n "${PY_VENV_PYTHON:-}" ]; then
    if [ -x "$PY_VENV_PYTHON" ]; then
      printf '%s\n' "$PY_VENV_PYTHON"
      return 0
    fi
  fi
  detect_venv_python
}
