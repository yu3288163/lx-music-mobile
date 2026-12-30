#!/usr/bin/env bash
# 不用 Docker 时：有 python3.9+ 就能跑（飞牛等拉不到镜像的 NAS 用这条）
# 用法：bash start.sh    改端口：LX_PORT=9000 bash start.sh    停止：bash stop.sh
set -e
cd "$(dirname "$0")"
DIR="$PWD"

PY=$(command -v python3 || command -v python)
echo "[lx-tvbox] python: $PY ($($PY --version 2>&1))"

# 尽量用虚拟环境，失败则退回系统 pip
VENV="$DIR/.venv"
if "$PY" -m venv "$VENV" >/dev/null 2>&1; then
  PIP="$VENV/bin/pip"
  PYRUN="$VENV/bin/python"
  echo "[lx-tvbox] 使用虚拟环境 $VENV"
else
  echo "[lx-tvbox] 无法创建虚拟环境，改用系统 pip"
  PIP="$PY -m pip"
  PYRUN="$PY"
fi

$PIP install --upgrade pip >/dev/null 2>&1 || true

echo "[lx-tvbox] 安装依赖（默认源慢/失败会自动换清华镜像）..."
if ! $PIP install -r "$DIR/requirements.txt" >/dev/null 2>&1; then
  if ! $PIP install -r "$DIR/requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple; then
    echo "[lx-tvbox] 依赖安装失败！请确认 NAS 能访问 pypi.org" >&2
    exit 1
  fi
fi

PORT="${LX_PORT:-8899}"

# ---- 依赖自检：pyquery 与 cssselect 版本不配套时，爱听源会报
#      "XPathExpr.join() got an unexpected keyword argument 'closing_combiner'"
#      先用 CSS 选择器解析验证，不通过就强制重装配套版本 ----
sel_selftest() {
  "$PYRUN" - >/dev/null 2>&1 <<'PYTEST'
from pyquery import PyQuery as P
d = P('<div><ul><li class="x">a</li></ul></div>')
assert d('ul li.x').text() == 'a'
assert len(d('div:has(p)')) >= 0
PYTEST
}

echo "[lx-tvbox] 依赖自检（pyquery/cssselect 版本一致性）..."
if ! sel_selftest; then
  echo "[lx-tvbox] 自检失败：依赖版本不匹配，强制重装配套版本..."
  $PIP install --force-reinstall "pyquery==2.0.0" "cssselect==1.2.0" >/dev/null 2>&1 \
    || $PIP install --force-reinstall "pyquery==2.0.0" "cssselect==1.2.0" -i https://pypi.tuna.tsinghua.edu.cn/simple
  if ! sel_selftest; then
    echo "[lx-tvbox] 依赖修复失败！请手动执行：" >&2
    echo "  $PIP install --force-reinstall pyquery==2.0.0 cssselect==1.2.0" >&2
    echo "然后重新 bash start.sh" >&2
    exit 1
  fi
fi
echo "[lx-tvbox] 依赖自检通过"

# 启动前先停掉旧实例（避免端口冲突 / 重复进程）
if [ -f "$DIR/lx-tvbox.pid" ]; then
  OLD=$(cat "$DIR/lx-tvbox.pid" 2>/dev/null || true)
  if [ -n "$OLD" ] && kill -0 "$OLD" 2>/dev/null; then
    echo "[lx-tvbox] 停止旧进程 PID $OLD"
    kill "$OLD" 2>/dev/null || true
    sleep 1
  fi
  rm -f "$DIR/lx-tvbox.pid"
fi

echo "[lx-tvbox] 启动服务，端口 $PORT，日志: $DIR/lx-tvbox.log"
LX_PORT="$PORT" LX_SOURCES_DIR="$DIR/sources" nohup "$PYRUN" "$DIR/server.py" > "$DIR/lx-tvbox.log" 2>&1 &
echo $! > "$DIR/lx-tvbox.pid"
echo "[lx-tvbox] 已启动，PID $(cat "$DIR/lx-tvbox.pid")"
echo "[lx-tvbox] 浏览器访问 http://NAS的IP:$PORT/health 验证（应返回 {\"ok\":true,...}）"
