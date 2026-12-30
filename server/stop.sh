#!/usr/bin/env bash
# 停止 lx-tvbox 网关（配合 start.sh 使用）
cd "$(dirname "$0")"
if [ -f lx-tvbox.pid ]; then
  PID=$(cat lx-tvbox.pid)
  if kill "$PID" 2>/dev/null; then
    echo "已停止 PID $PID"
  else
    echo "进程 $PID 已不在"
  fi
  rm -f lx-tvbox.pid
else
  echo "没有 lx-tvbox.pid，服务可能没在跑"
fi
