#!/bin/bash
# E-Optimizer: scan installed games, look up the best settings, apply them (Steam closes for a few seconds), show the report.
E="$HOME/.local/share/eflix"
echo "== E-Optimizer =="
[ -x "$E/geproton.sh" ] && "$E/geproton.sh"
echo "Looking up your games..."
python3 "$E/eoptimizer.py" plan || { echo "Lookup failed."; [ "$1" = "--kit" ] || read -rp "Press Enter to close..."; exit 1; }
echo "Steam closes for a few seconds while settings are written."
if pgrep -x steam >/dev/null; then
  steam -shutdown >/dev/null 2>&1 &
  for i in $(seq 1 60); do pgrep -x steam >/dev/null || break; sleep 1; done
  pgrep -x steam >/dev/null && { pkill -TERM -x steam; sleep 5; }
fi
if pgrep -x steam >/dev/null; then
  echo "Steam would not close, nothing changed. Close Steam and press E-Optimizer again."; rc=1
else
  python3 "$E/eoptimizer.py" apply; rc=$?
  [ $rc -ne 0 ] && echo "Something went wrong; Steam's files were backed up as *.bak-eflix-<date> next to the originals."
fi
setsid -f steam -silent >/dev/null 2>&1
python3 "$E/eoptimizer.py" report && setsid -f xdg-open "$E/E-Optimizer report.html" >/dev/null 2>&1
[ "$1" = "--kit" ] || read -rp "Press Enter to close..."
exit $rc
