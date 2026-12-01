#!/bin/bash
# E-Flix Game Settings: closes Steam, applies the best known settings to installed games, starts Steam again.
E="$HOME/.local/share/eflix"
echo "== E-Flix Game Settings =="
echo "Steam closes for a few seconds while settings are written."
if pgrep -x steam >/dev/null; then
  steam -shutdown >/dev/null 2>&1 &
  for i in $(seq 1 60); do pgrep -x steam >/dev/null || break; sleep 1; done
  pgrep -x steam >/dev/null && { pkill -TERM -x steam; sleep 5; }
fi
if pgrep -x steam >/dev/null; then
  echo "Steam would not close, nothing changed. Close Steam and press the button again."; rc=1
else
  [ -x "$E/geproton.sh" ] && "$E/geproton.sh"
  python3 "$E/gamesettings.py"; rc=$?
  [ $rc -ne 0 ] && echo "Something went wrong; Steam's files were backed up as *.bak-eflix-<date> next to the originals."
fi
setsid -f steam -silent >/dev/null 2>&1
[ "$1" = "--kit" ] || read -rp "Press Enter to close..."
exit $rc
