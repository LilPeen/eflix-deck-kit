#!/bin/bash
# E-Flix: keep the Deck awake (no sleep, no screen lock) while someone is connected over RustDesk (E-Flix Deck Kit).
# RustDesk starts its connection manager ("rustdesk --cm") for each incoming session and closes it when the session ends.
pid=""
while true; do
  if pgrep -f '^/app/share/rustdesk/rustdesk --cm' >/dev/null; then
    if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
      if command -v kde-inhibit >/dev/null; then
        systemd-inhibit --what=idle:sleep:handle-lid-switch --who=RustDesk --why="Remote session" kde-inhibit --power --screenSaver sleep infinity &
      else
        systemd-inhibit --what=idle:sleep:handle-lid-switch --who=RustDesk --why="Remote session" sleep infinity &
      fi
      pid=$!; echo "$(date '+%F %T') remote session: staying awake"
    fi
  elif [ -n "$pid" ]; then
    pkill -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null; pid=""; echo "$(date '+%F %T') session over: normal sleep again"
  fi
  sleep 10
done
