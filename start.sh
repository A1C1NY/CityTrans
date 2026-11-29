#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
UVICORN_BIN="$BACKEND_DIR/.venv/bin/uvicorn"

if [[ ! -x "$UVICORN_BIN" ]]; then
  echo "错误: 未找到 $UVICORN_BIN，请先初始化后端虚拟环境。" >&2
  exit 1
fi

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "错误: 未找到 $FRONTEND_DIR/node_modules，请先在 frontend 目录执行 npm install。" >&2
  exit 1
fi

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  local exit_code=$?
  trap - INT TERM EXIT
  echo ""
  echo "正在停止前后端服务..."
  if [[ -n "$FRONTEND_PID" ]] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
  exit "$exit_code"
}

trap cleanup INT TERM EXIT

echo "启动后端服务 (http://localhost:8000)..."
(
  cd "$BACKEND_DIR"
  exec "$UVICORN_BIN" app.main:app --reload --host 0.0.0.0 --port 8000
) &
BACKEND_PID=$!

echo "启动前端服务 (http://localhost:5173)..."
(
  cd "$FRONTEND_DIR"
  exec npm run dev
) &
FRONTEND_PID=$!

echo "前后端已启动："
echo "  前端页面: http://localhost:5173"
echo "  后端接口: http://localhost:8000/docs"
echo "按 Ctrl+C 可同时停止两个服务。"

while true; do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "后端进程已退出。" >&2
    wait "$BACKEND_PID" || true
    exit 1
  fi
  if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    echo "前端进程已退出。" >&2
    wait "$FRONTEND_PID" || true
    exit 1
  fi
  sleep 1
done
