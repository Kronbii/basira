#!/usr/bin/env bash
# Basira dev runner — starts the four dev processes in one terminal with
# prefixed, colored logs. Ctrl-C (or any one process dying) stops them all.
#
#   ml        uvicorn service.main:app        :8001
#   backend   uvicorn app.main:app            :8000
#   worker    python -m app.workers.runner
#   frontend  npm run dev                     :3000
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Share one config across all four processes. Precedence (compose semantics):
# shell-provided env > .env file > built-in default.
_sh_data_dir="${DATA_DIR:-}"
_sh_ml_url="${ML_SERVICE_URL:-}"
_sh_api_url="${NEXT_PUBLIC_API_URL:-}"
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi
export DATA_DIR="${_sh_data_dir:-${DATA_DIR:-$ROOT/data}}"
export ML_SERVICE_URL="${_sh_ml_url:-${ML_SERVICE_URL:-http://localhost:8001}}"
export NEXT_PUBLIC_API_URL="${_sh_api_url:-${NEXT_PUBLIC_API_URL:-http://localhost:8000}}"
mkdir -p "$DATA_DIR"

# --- Preflight -------------------------------------------------------------
missing=0
if [[ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]]; then
  echo "error: backend/.venv is missing (or has no uvicorn)" >&2
  missing=1
fi
# The ML service runs from .venv-models when it exists (torch installed -> real
# foundation models, for members that also have a trained head) and otherwise from
# .venv (stub mode). Override with ML_VENV=.venv to force stub mode even when the
# real weights are present — useful for reproducing the no-GPU deployment path.
ML_VENV="${ML_VENV:-$([[ -x "$ROOT/ml/.venv-models/bin/uvicorn" ]] && echo .venv-models || echo .venv)}"
if [[ ! -x "$ROOT/ml/$ML_VENV/bin/uvicorn" ]]; then
  echo "error: ml/$ML_VENV is missing (or has no uvicorn)" >&2
  missing=1
fi
if [[ ! -d "$ROOT/frontend/node_modules" ]]; then
  echo "error: frontend/node_modules is missing" >&2
  missing=1
fi
if [[ $missing -ne 0 ]]; then
  echo "hint: run 'make install' first" >&2
  exit 1
fi

if [[ ! -f "$DATA_DIR/basira.db" ]]; then
  echo "note: no database at $DATA_DIR/basira.db yet — run 'make seed' (in another" >&2
  echo "      terminal is fine) to create demo data: demo@basira.health / demo1234" >&2
fi

# --- Process management ----------------------------------------------------
PIDS=()

prefix() { # prefix <name> <ansi-color>: prepend "[name]" to every stdin line
  local name=$1 color=$2 line
  while IFS= read -r line; do
    printf '\033[%sm[%-8s]\033[0m %s\n' "$color" "$name" "$line"
  done
}

start() { # start <name> <ansi-color> <workdir> <cmd...>
  local name=$1 color=$2 dir=$3
  shift 3
  ( cd "$dir" && exec "$@" ) > >(prefix "$name" "$color") 2>&1 &
  PIDS+=($!)
  printf '\033[%sm[%-8s]\033[0m started: %s (pid %s)\n' "$color" "$name" "$*" "$!"
}

kill_tree() { # kill a process and all of its descendants (uvicorn --reload,
  local pid=$1 child #                          npm -> next spawn subprocesses)
  for child in $(pgrep -P "$pid" 2>/dev/null || true); do
    kill_tree "$child"
  done
  kill "$pid" 2>/dev/null || true
}

cleanup() {
  trap - INT TERM EXIT
  echo ""
  echo "Shutting down all services..."
  local pid
  for pid in "${PIDS[@]}"; do
    kill_tree "$pid"
  done
  wait 2>/dev/null || true
  echo "All services stopped."
}
trap cleanup INT TERM EXIT

# --- Launch ----------------------------------------------------------------
start ml       36 "$ROOT/ml"       "$ML_VENV/bin/uvicorn" service.main:app --host 0.0.0.0 --port 8001 --reload
start backend  32 "$ROOT/backend"  .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
start worker   33 "$ROOT/backend"  .venv/bin/python -m app.workers.runner
start frontend 35 "$ROOT/frontend" npm run dev

echo ""
echo "Basira dev stack is starting:"
echo "  frontend   http://localhost:3000"
echo "  backend    http://localhost:8000/api/v1"
echo "  ml service http://localhost:8001/health   (venv: ml/$ML_VENV)"
if [[ "$ML_VENV" == ".venv-models" ]]; then
  echo "  models     real weights available — GET /v1/models shows which members"
  echo "             serve real predictions (stub=false) vs the deterministic mock."
  echo "             Non-commercial licences: development use only."
fi
echo "  DATA_DIR   $DATA_DIR"
echo "Press Ctrl-C to stop everything."
echo ""

# If any one process exits, take the whole stack down (EXIT trap cleans up).
wait -n || true
echo "A service exited — stopping the rest." >&2
exit 1
