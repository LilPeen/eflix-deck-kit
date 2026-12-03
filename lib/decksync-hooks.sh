#!/bin/bash
# Adds the E-Flix hook to every EmuDeck launcher (download-on-start, save sync, controller hotkeys). EmuDeck reinstalls
# and updates rewrite the launchers, so a path watcher re-runs this. Idempotent.
# The hook is one exec line right after the shebang: bash has read nothing else of the file when it jumps to
# launch-hook, which runs a clean private copy (EmuDeck rewrites the launcher while it runs).
L=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" | head -1)/tools/launchers
for p in "$L"/*.sh; do
  [ -f "$p" ] || continue
  case "$(basename "$p")" in .eflix-run-*) continue ;; esac
  grep -q '>>> eflix-hook v3' "$p" && continue
  sed -i '/^# >>> eflix-/,/^# <<< eflix-/d' "$p"       # drop older E-Flix blocks
  block='# >>> eflix-hook v3 (E-Flix: download on start, save sync, controller hotkeys; re-added automatically)
exec "$HOME/.local/share/eflix/launch-hook" "$0" "$@"
# <<< eflix-hook'
  tmp=$(mktemp)
  if head -1 "$p" | grep -q '^#!'; then { head -1 "$p"; echo "$block"; tail -n +2 "$p"; } > "$tmp"
  else { echo '#!/bin/bash'; echo "$block"; cat "$p"; } > "$tmp"; fi
  cat "$tmp" > "$p"; rm -f "$tmp"; chmod +x "$p"; echo "hooked $(basename "$p")"
done
# Junk-Store Epic launcher: Epic cloud saves (only when that kit option is installed)
[ -x "$HOME/.local/share/eflix/epic-saves.sh" ] && "$HOME/.local/share/eflix/epic-saves.sh" hook
exit 0
