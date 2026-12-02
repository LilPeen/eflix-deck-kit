#!/bin/bash
# Re-adds the E-Flix save-sync hook to EmuDeck launchers (EmuDeck reinstalls/updates rewrite them). Idempotent.
L=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" | head -1)/tools/launchers
for f in retroarch.sh duckstation.sh melonds.sh eden.sh cemu.sh rpcs3.sh ppsspp.sh; do
  p="$L/$f"; [ -f "$p" ] || continue
  grep -q '>>> eflix-decksync' "$p" && continue
  block='# >>> eflix-decksync (save sync with RomM; re-added automatically)
__EFX=("$@"); "$HOME/.local/share/eflix/decksync" pre "${__EFX[@]}" </dev/null >/dev/null 2>&1
trap '"'"'"$HOME/.local/share/eflix/decksync" post "${__EFX[@]}" </dev/null >/dev/null 2>&1'"'"' EXIT
# <<< eflix-decksync'
  tmp=$(mktemp)
  if head -1 "$p" | grep -q '^#!'; then { head -1 "$p"; echo "$block"; tail -n +2 "$p"; } > "$tmp"
  else { echo '#!/bin/bash'; echo "$block"; cat "$p"; } > "$tmp"; fi
  cat "$tmp" > "$p"; rm -f "$tmp"; chmod +x "$p"; echo "hooked $f"
done
# Download-on-start for every emulator launcher: ES-DE sometimes starts with EmuDeck's own launchers (EmuDeck rewrites
# ES-DE's custom systems on start), and those would hand the emulator the 122-byte placeholder instead of the game.
for p in "$L"/*.sh; do
  [ -f "$p" ] || continue
  grep -q '>>> eflix-fetch v2' "$p" && continue
  sed -i '/# >>> eflix-fetch/,/# <<< eflix-fetch/d' "$p"     # replace an older version of the block
  block='# >>> eflix-fetch v2 (download an E-Flix Games placeholder first + controller hotkeys; re-added automatically)
/usr/bin/python3 "$HOME/.local/share/eflix/esde-romm" fetch "$@" </dev/null || exit 1
/usr/bin/python3 "$HOME/.local/share/eflix/padkeys.py" $$ '"$(basename "$p" .sh)"' </dev/null >/dev/null 2>&1 &
# <<< eflix-fetch'
  tmp=$(mktemp)
  if head -1 "$p" | grep -q '^#!'; then { head -1 "$p"; echo "$block"; tail -n +2 "$p"; } > "$tmp"
  else { echo '#!/bin/bash'; echo "$block"; cat "$p"; } > "$tmp"; fi
  cat "$tmp" > "$p"; rm -f "$tmp"; chmod +x "$p"; echo "fetch hook $(basename "$p")"
done
