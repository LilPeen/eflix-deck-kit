#!/bin/bash
# E-Flix: Epic cloud saves for Junk-Store games (E-Flix Deck Kit).
#   epic-saves.sh pre  <AppName>   before the game: take the cloud save if it is newer
#   epic-saves.sh post <AppName>   after the game:  upload the Deck save if it is newer
#   epic-saves.sh hook             add the two calls to Junk-Store's Epic launcher (idempotent)
# Same rule as the emulator saves: the newer save wins, and the save that gets replaced is kept first
# (~/.local/share/eflix/decksync-data/epic-bak, last 5 per game). Uses the Epic login you made with "Epic Login".
# Games without Epic cloud saves are skipped by Epic itself. A save is never sent anywhere else.
set -u
E="$HOME/.local/share/eflix"; D="$E/decksync-data"; B="$D/epic-bak"
LOG="$D/epic-saves.log"
JS="$HOME/homebrew/plugins/Junk-Store/scripts/Extensions/Epic/epic-launcher.sh"
INST="$HOME/.var/app/com.github.derrod.legendary/config/legendary/installed.json"
mkdir -p "$D" "$B"
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

if [ "${1:-}" = hook ]; then
  [ -f "$JS" ] || exit 0
  grep -q '>>> eflix-epic v1' "$JS" && exit 0
  sed -i '/^# >>> eflix-epic/,/^# <<< eflix-epic/d' "$JS"
  grep -q '^source "${DECKY_PLUGIN_DIR}/scripts/Extensions/Epic/settings.sh"' "$JS" || { log "hook: Junk-Store launcher changed, not hooked"; exit 0; }
  # Junk-Store calls its own empty sync-saves once before and once after the game; this replaces it
  tmp=$(mktemp)
  awk '/^source "\$\{DECKY_PLUGIN_DIR\}\/scripts\/Extensions\/Epic\/settings.sh"/ && !d {
         print "# >>> eflix-epic v1 (E-Flix: Epic cloud saves; re-added automatically)"
         print "function sync-saves(){ _EFX=$(( ${_EFX:-0} + 1 )); [ -x \"$HOME/.local/share/eflix/epic-saves.sh\" ] && \"$HOME/.local/share/eflix/epic-saves.sh\" $([ $_EFX = 1 ] && echo pre || echo post) \"$ID\" </dev/null >/dev/null 2>&1; true; }"
         print "# <<< eflix-epic"; d=1 }
       { print }' "$JS" > "$tmp" && bash -n "$tmp" && cat "$tmp" > "$JS"
  rm -f "$tmp"; log "hook: Junk-Store Epic launcher hooked"; exit 0
fi

mode=${1:-}; app=${2:-}
[ -n "$app" ] && [[ "$mode" =~ ^(pre|post)$ ]] || { echo "usage: $0 pre|post <AppName> | hook"; exit 2; }
[ -n "${STEAM_COMPAT_DATA_PATH:-}" ] || { log "$app $mode: no Proton prefix in the environment, skipped"; exit 0; }
[ "$mode" = pre ] && [ ! -d "$STEAM_COMPAT_DATA_PATH/pfx/drive_c" ] && { log "$app pre: first start (no prefix yet), nothing to compare"; exit 0; }

L() { timeout 120 flatpak run --env=STEAM_COMPAT_DATA_PATH="$STEAM_COMPAT_DATA_PATH" com.github.derrod.legendary "$@" 2>&1 \
        | grep -v -E 'ld\.so|Gamescope WSI|Getting locale failed'; }

save_path() { python3 - "$INST" "$app" <<'P' 2>/dev/null
import json,sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2],{}).get('save_path') or '')
except Exception: print('')
P
}
backup() {   # keep the save that is about to be replaced
  local p; p=$(save_path)
  [ -n "$p" ] && [ -d "$p" ] && [ -n "$(ls -A "$p" 2>/dev/null)" ] || return 0
  tar -czf "$B/$app-$(date +%Y%m%d-%H%M%S).tgz" -C "$p" . 2>/dev/null
  ls -1t "$B/$app-"*.tgz 2>/dev/null | tail -n +6 | xargs -r rm -f
}

if [ "$mode" = pre ]; then
  # look first (no download, no upload); only download after the Deck copy is backed up
  out=$(L sync-saves "$app" --yes --accept-path --skip-upload --skip-download)
  if echo "$out" | grep -q 'Cloud save for .* is newer'; then
    backup; out="$out
$(L sync-saves "$app" --yes --accept-path --skip-upload)"
  fi
else
  out=$(L sync-saves "$app" --yes --accept-path --skip-download)
fi
if echo "$out" | grep -q 'in conflict'; then
  # both changed since the last sync (e.g. played on the PC and the Deck): newer one wins
  r=$(echo "$out" | grep -oP 'Cloud save date: \K[0-9: -]+' | head -1); l=$(echo "$out" | grep -oP 'Local save date: \K[0-9: -]+' | head -1)
  if [[ "$r" > "$l" ]]; then backup; out="$out
$(L sync-saves "$app" --yes --accept-path --force-download)"; log "$app $mode: conflict, cloud save newer ($r > $l), took it (Deck copy backed up)"
  else out="$out
$(L sync-saves "$app" --yes --accept-path --force-upload)"; log "$app $mode: conflict, Deck save newer ($l >= $r), uploaded it"; fi
fi
echo "$out" | grep -q 'Downloading remote savegame' && log "$app $mode: took the newer cloud save"
echo "$out" | grep -q 'Uploading local savegame' && log "$app $mode: uploaded the Deck save"
echo "$out" | grep -q -E 'up to date' && log "$app $mode: up to date"
echo "$out" | grep -q 'No cloud or local savegame' && log "$app $mode: no saves yet"
echo "$out" | grep -q -E 'unprocessed variables' && log "$app $mode: Epic's save folder couldn't be worked out, skipped"
echo "$out" | grep -q -E 'ERROR|Traceback' && log "$app $mode: error: $(echo "$out" | grep -E 'ERROR' | head -1)"
exit 0
