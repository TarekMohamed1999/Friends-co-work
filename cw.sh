#!/usr/bin/env bash
# Friends Co-worker dev launcher (no sudo, no Docker). Modelled on contracting-hub's hub.sh.
#   ./cw.sh start     PostgreSQL :5440, Redis :6390, migrations, API :8200, 2 workers
#   ./cw.sh dev       start + Vite :5180
#   ./cw.sh stop | status | logs | test
set -uo pipefail
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN="$ROOT/.run"; BE="$ROOT/backend"; VENV="$BE/.venv"
API_PORT="${CW_API_PORT:-8200}"; VITE_PORT="${CW_VITE_PORT:-5180}"
PG_PORT="${CW_PG_PORT:-5440}"; REDIS_PORT="${CW_REDIS_PORT:-6390}"
PGBIN="$(ls -d "$VENV"/lib/python3*/site-packages/pgserver/pginstall/bin 2>/dev/null | head -1)"
PGDATA="$RUN/pg"; WORKERS="${CW_WORKERS:-2}"
mkdir -p "$RUN/logs"

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*"; }
die()  { printf '\033[1;31mxx\033[0m  %s\n' "$*"; exit 1; }
port_pid() { ss -ltnp 2>/dev/null | grep -E ":$1\b" | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2; }
envval() { grep -E "^$1=" "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2-; }

check_erp() {
	local url host; url="$(envval CW_BOOTSTRAP_ERP_URL)"; url="${url:-http://127.0.0.1:3000}"
	host="$(envval CW_BOOTSTRAP_ERP_HOST)"; host="${host:-site1.local}"
	if curl -fsS -m 5 -H "Host: $host" "$url/api/method/frappe.ping" >/dev/null 2>&1; then echo "  ERP:        up ($url, $host)"
	else warn "ERP did not answer at $url (Host: $host); logins will fail until it is up."; fi
}

start_pg() {
	[ -n "$PGBIN" ] || die "backend venv missing: cd backend && uv venv --python 3.12 .venv && uv pip install -e ."
	if [ -n "$(port_pid "$PG_PORT")" ]; then echo "  postgres:   already on :$PG_PORT"; return; fi
	if [ ! -f "$PGDATA/PG_VERSION" ]; then
		say "Initialising PostgreSQL data in .run/pg"
		"$PGBIN/initdb" -D "$PGDATA" -U cw --auth=trust -E UTF8 >"$RUN/logs/initdb.log" 2>&1 || die "initdb failed (see .run/logs/initdb.log)"
	fi
	mkdir -p "$RUN/pgsock"
	"$PGBIN/pg_ctl" -D "$PGDATA" -l "$RUN/logs/postgres.log" -w \
		-o "-p $PG_PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=$RUN/pgsock -c shared_buffers=64MB -c max_connections=40 -c work_mem=4MB" start >/dev/null || die "postgres failed to start"
	"$PGBIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U cw -d postgres -tAc "select 1 from pg_database where datname='cw'" | grep -q 1 \
		|| "$PGBIN/createdb" -h 127.0.0.1 -p "$PG_PORT" -U cw cw
	echo "  postgres:   up on :$PG_PORT"
}

start_redis() {
	if [ -n "$(port_pid "$REDIS_PORT")" ]; then echo "  redis:      already on :$REDIS_PORT"; return; fi
	redis-server --port "$REDIS_PORT" --bind 127.0.0.1 --dir "$RUN" --dbfilename cw.rdb --appendonly yes --appendfilename cw.aof \
		--maxmemory 128mb --daemonize yes --pidfile "$RUN/redis.pid" --logfile "$RUN/logs/redis.log" >/dev/null
	sleep 0.5; echo "  redis:      up on :$REDIS_PORT"
}

migrate() { say "Migrating database"; (cd "$BE" && "$VENV/bin/alembic" upgrade head >>"$RUN/logs/migrate.log" 2>&1) || die "migration failed (see .run/logs/migrate.log)"; }

build_frontend() {
	local fe="$ROOT/frontend"
	[ -f "$fe/package.json" ] || return 0
	[ -d "$fe/node_modules" ] || { say "Installing frontend packages"; (cd "$fe" && npm ci --no-audit --no-fund >>"$RUN/logs/npm.log" 2>&1) || die "npm install failed (see .run/logs/npm.log)"; }
	# rebuild when dist is missing or any source file is newer than it
	if [ ! -f "$fe/dist/index.html" ] || [ -n "$(find "$fe/src" "$fe/public" "$fe/index.html" "$fe/package.json" "$fe/vite.config.ts" -newer "$fe/dist/index.html" -print -quit 2>/dev/null)" ]; then
		say "Building frontend"
		if ! (cd "$fe" && npm run build >>"$RUN/logs/build.log" 2>&1); then
			[ -f "$fe/dist/index.html" ] && warn "frontend build failed; serving the previous build (see .run/logs/build.log)" || die "frontend build failed (see .run/logs/build.log)"
		fi
	else
		echo "  frontend:   build is up to date"
	fi
}

start_api() {
	if [ -n "$(port_pid "$API_PORT")" ]; then echo "  api:        already on :$API_PORT"; return; fi
	say "Starting API on :$API_PORT"
	(cd "$BE"; nohup "$VENV/bin/uvicorn" app.main:app --host 0.0.0.0 --port "$API_PORT" >>"$RUN/logs/api.log" 2>&1 </dev/null & echo $! >"$RUN/api.pid")
	for _ in $(seq 1 30); do curl -fsS -m 2 -o /dev/null "http://127.0.0.1:$API_PORT/healthz" 2>/dev/null && { echo "  api:        up"; return; }; sleep 0.5; done
	warn "API did not answer yet; see ./cw.sh logs"
}

start_workers() {
	for i in $(seq 1 "$WORKERS"); do
		if [ -f "$RUN/worker$i.pid" ] && kill -0 "$(cat "$RUN/worker$i.pid")" 2>/dev/null; then continue; fi
		(cd "$BE"; nohup "$VENV/bin/arq" app.worker.WorkerSettings >>"$RUN/logs/worker$i.log" 2>&1 </dev/null & echo $! >"$RUN/worker$i.pid")
	done
	echo "  workers:    $WORKERS"
}

start_vite() {
	[ -d "$ROOT/frontend/node_modules" ] || { say "Installing frontend packages"; (cd "$ROOT/frontend" && npm install) || die "npm install failed"; }
	[ -n "$(port_pid "$VITE_PORT")" ] && { echo "  vite:       already on :$VITE_PORT"; return; }
	(cd "$ROOT/frontend"; nohup npm run dev -- --host 0.0.0.0 --port "$VITE_PORT" >>"$RUN/logs/vite.log" 2>&1 </dev/null & echo $! >"$RUN/vite.pid"); sleep 3
}

# Redis holds the job queue and sessions in an append-only file; stop it gracefully so the file is never left half-written (a corrupt file stops Redis starting).
# `shutdown save` flushes first; if Redis does not answer, fall back to a plain TERM (which Redis also handles by saving), and only then to nothing.
stop_redis() {
	if command -v redis-cli >/dev/null 2>&1 && redis-cli -h 127.0.0.1 -p "$REDIS_PORT" ping >/dev/null 2>&1; then
		redis-cli -h 127.0.0.1 -p "$REDIS_PORT" shutdown save >/dev/null 2>&1
		for _ in 1 2 3 4 5 6 7 8 9 10; do [ -z "$(port_pid "$REDIS_PORT")" ] && break; sleep 0.3; done
	elif [ -f "$RUN/redis.pid" ]; then
		kill "$(cat "$RUN/redis.pid")" 2>/dev/null
	fi
	rm -f "$RUN/redis.pid"
}

stop_all() {
	say "Stopping"
	for n in api vite worker1 worker2 worker3; do
		[ -f "$RUN/$n.pid" ] && { pid="$(cat "$RUN/$n.pid")"; kill "$pid" 2>/dev/null; pkill -P "$pid" 2>/dev/null; rm -f "$RUN/$n.pid"; }
	done
	for p in "$API_PORT" "$VITE_PORT"; do pid="$(port_pid "$p")"; [ -n "$pid" ] && kill "$pid" 2>/dev/null; done  # anything started by hand
	pkill -f "[a]rq app.worker" 2>/dev/null
	stop_redis
	[ -n "$PGBIN" ] && [ -f "$PGDATA/postmaster.pid" ] && "$PGBIN/pg_ctl" -D "$PGDATA" -m fast stop >/dev/null 2>&1
	echo "  stopped"
}

status() {
	for p in "$API_PORT:api" "$VITE_PORT:vite(dev)" "$PG_PORT:postgres" "$REDIS_PORT:redis"; do
		pid="$(port_pid "${p%%:*}")"; [ -n "$pid" ] && echo "  ${p#*:}: running on :${p%%:*} (pid $pid)" || echo "  ${p#*:}: not running"
	done
	for f in "$RUN"/worker*.pid; do [ -f "$f" ] && { kill -0 "$(cat "$f")" 2>/dev/null && echo "  $(basename "$f" .pid): running" || echo "  $(basename "$f" .pid): dead"; }; done
	ps -eo rss,args | grep -E "[p]ostgres -D|[r]edis-server .*$REDIS_PORT|[u]vicorn app.main|[a]rq app.worker" | awk '{s+=$1} END{printf "  memory (co-worker processes): %d MB\n", s/1024}'
}

case "${1:-start}" in
	start) say "Starting Friends Co-worker"; check_erp; start_pg; start_redis; migrate; build_frontend; start_api; start_workers; status ;;
	dev)   "$0" start; start_vite ;;
	stop)  stop_all ;;
	restart) stop_all; "$0" start ;;
	status) status ;;
	logs)  tail -n 50 -f "$RUN/logs/api.log" ;;
	test)  start_pg; start_redis; (cd "$BE" && "$VENV/bin/pytest" -q "${@:2}") ;;
	*) echo "usage: $0 {start|dev|stop|restart|status|logs|test}"; exit 1 ;;
esac
