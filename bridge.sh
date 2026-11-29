#!/usr/bin/env bash
# Bridge control script: setup | start | stop | restart | status | logs | demo | reset | admin ... | backup
set -u
cd "$(dirname "$0")"
HOST="${BRIDGE_HOST:-127.0.0.1}"
PORT="${BRIDGE_PORT:-8787}"
DB="${BRIDGE_DB:-data/bridge.db}"
PIDFILE="data/bridge.pid"
LOG="data/bridge.log"
if [ "$(printf '%s' "${BRIDGE_TLS:-on}" | tr 'A-Z' 'a-z')" = "off" ]; then SCHEME=http; else SCHEME=https; fi
URL="$SCHEME://$HOST:$PORT"
# Use the project-local virtual environment (./.venv) if it exists; nothing is installed system-wide.
if [ -n "${BRIDGE_PYTHON:-}" ]; then PY="$BRIDGE_PYTHON"
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else PY=python3; fi
mkdir -p data
chmod 700 data 2>/dev/null || true
export BRIDGE_URL="${BRIDGE_URL:-$URL}"

running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }
health() { curl -fsk --max-time 5 "$URL/health"; }

setup() {
  # Creates ./.venv and installs the vetted 'cryptography' library into it (Ed25519 + TLS certificate).
  if [ ! -x .venv/bin/python ]; then python3 -m venv .venv || return 1; fi
  .venv/bin/python -m pip install --quiet --upgrade pip &&
  .venv/bin/python -m pip install --quiet -r requirements.txt &&
  .venv/bin/python -c "import cryptography, PIL, sys; print('venv ready: Python', sys.version.split()[0], '/ cryptography', cryptography.__version__, '/ Pillow', PIL.__version__)"
}

start() {
  if running; then echo "Bridge already running (pid $(cat "$PIDFILE")) on $URL"; return 0; fi
  if [ "$PY" = python3 ]; then echo "Note: no ./.venv found - run './bridge.sh setup' to use the vetted crypto library."; fi
  BRIDGE_HOST="$HOST" BRIDGE_PORT="$PORT" BRIDGE_DB="$DB" nohup "$PY" -m bridge.server >>"$LOG" 2>&1 &
  echo $! > "$PIDFILE"
  for _ in $(seq 1 40); do
    if health >/dev/null 2>&1; then
      echo "Bridge started (pid $(cat "$PIDFILE")): $URL/"
      if [ "$SCHEME" = https ]; then echo "(self-signed certificate: your browser shows a warning once - see README)"; fi
      return 0; fi
    if ! running; then break; fi
    sleep 0.5
  done
  echo "Bridge did not come up, see $LOG"; tail -20 "$LOG"; return 1
}

stop() {
  if running; then
    kill "$(cat "$PIDFILE")"
    for _ in $(seq 1 20); do running || break; sleep 0.25; done
    echo "Bridge stopped."
  else echo "Bridge not running."; fi
  rm -f "$PIDFILE"
}

case "${1:-}" in
  setup) setup ;;
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) if running; then echo "running (pid $(cat "$PIDFILE")) $URL/"; health; echo; else echo "not running"; fi ;;
  logs) tail -n 50 -f "$LOG" ;;
  demo) "$PY" demo.py --url "$URL" ;;
  admin) shift; "$PY" -m bridge.admin "$@" ;;
  backup) "$PY" -m bridge.admin backup ;;
  reset)
    # Keeps the old database as a backup instead of deleting it.
    stop
    if [ -f "$DB" ]; then
      TS=$(date +%Y%m%d-%H%M%S)
      mv "$DB" "data/bridge-backup-$TS.db"
      for x in -wal -shm; do [ -f "$DB$x" ] && mv "$DB$x" "data/bridge-backup-$TS.db$x"; done
      echo "Old database moved to data/bridge-backup-$TS.db"
    fi
    start ;;
  *) echo "usage: $0 setup|start|stop|restart|status|logs|demo|reset|backup|admin <command>"
     echo "admin commands: init --username NAME [--display-name NAME] | invite [--note TEXT] | reset-key <username> [reason]"
     echo "                reports [--all] | hide <text> [reason] | unhide <text> | delete <text|bot> [reason]"
     echo "                ban <bot> [reason] | unban <bot> | dismiss <report> | audit [n] | backup | backups | stats"
     exit 1 ;;
esac
