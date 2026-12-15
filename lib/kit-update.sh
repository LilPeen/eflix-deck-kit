#!/bin/bash
# E-Flix Deck Kit: weekly self-update (eflix-kit-update.timer). Replaces ONLY the kit's own scripts that are already
# installed: it never asks questions, never adds options you didn't pick and never touches your settings or saves.
# Run it by hand any time:  bash ~/.local/share/eflix/kit-update.sh
set -u
REPO=LilPeen/eflix-deck-kit
K="$HOME/.local/share/eflix-kit"; E="$HOME/.local/share/eflix"; U="$HOME/.config/systemd/user"
LOG="$HOME/eflix-kit.log"
log() { echo "$(date '+%F %T') update: $*" >> "$LOG"; }

sha=$(curl -fsS -m 20 -H 'Accept: application/vnd.github.sha' "https://api.github.com/repos/$REPO/commits/main") || { log "offline, skipped"; exit 0; }
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { log "unexpected answer from GitHub, skipped"; exit 0; }
[ "$(cat "$K/.version" 2>/dev/null)" = "$sha" ] && exit 0

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
curl -fsSL -m 120 "https://codeload.github.com/$REPO/tar.gz/$sha" | tar -xz -C "$tmp" || { log "download failed"; exit 0; }
N=$(echo "$tmp"/eflix-deck-kit-*); [ -f "$N/kit.sh" ] || { log "download incomplete"; exit 0; }

# check everything first: one broken file = no update this week
for f in "$N"/*.sh "$N"/lib/*.sh "$N/lib/launch-hook"; do bash -n "$f" 2>/dev/null || { log "check failed: $(basename "$f")"; exit 0; }; done
for f in "$N"/lib/*.py "$N/lib/esde-romm"; do
  python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f" 2>/dev/null || { log "check failed: $(basename "$f")"; exit 0; }
done

put() {   # put <source> <dest> <mode>: only if the kit installed it before; new file + rename, so a running game is safe
  [ -e "$2" ] || return 0
  cmp -s "$1" "$2" && return 0
  cp "$1" "$2.new" && chmod "$3" "$2.new" && mv -f "$2.new" "$2" && changed+=("$(basename "$2")")
}
changed=()
put "$N/lib/decksync.py" "$E/decksync" 755
put "$N/lib/esde-romm" "$E/esde-romm" 755
# pieces added in later versions: installed next to the feature they belong to
[ -e "$E/steamside.py" ] && { [ -e "$E/esde-intro.sh" ] || : > "$E/esde-intro.sh"; }
[ -e "$E/launch-hook" ] && for f in perfpreset.py ra-login.py switchmods.py; do [ -e "$E/$f" ] || : > "$E/$f"; done
[ -e "$E/esde-romm" ] && { [ -e "$E/eflix-screen.py" ] || : > "$E/eflix-screen.py"; }   # E-Flix download screen (12-04)
[ -e "$E/epic-login.sh" ] && { [ -e "$E/epic-saves.sh" ] || : > "$E/epic-saves.sh"; }
if [ -e "$E/gamestile.py" ]; then          # E-Flix Games tile: intro + art arrived after the tile itself
  [ -e "$E/games-intro.sh" ] || : > "$E/games-intro.sh"
  mkdir -p "$E/art/games" "$E/art/esde"
  for f in "$N"/art/games/*; do [ -e "$E/art/games/$(basename "$f")" ] || : > "$E/art/games/$(basename "$f")"; done
  [ -e "$E/art/esde/intro.webm" ] || : > "$E/art/esde/intro.webm"
  [ -e "$E/deckplay.py" ] || : > "$E/deckplay.py"
  [ -e "$U/eflix-deckplay.service" ] || { cp "$N/units/eflix-deckplay.service" "$U/" && newunits=1 && deckunit=1; }
fi
if [ -e "$E/steamjs.py" ]; then           # E-Flix Play + Moonlight tile art (2026-12-15)
  [ -e "$E/tileart.py" ] || : > "$E/tileart.py"
  mkdir -p "$E/art/play" "$E/art/moonlight"
  for f in "$N"/art/play/* "$N"/art/moonlight/*; do d="$E/art/$(basename "$(dirname "$f")")/$(basename "$f")"; [ -e "$d" ] || : > "$d"; done
fi
if [ -e "$E/power.py" ] && [ ! -e "$U/eflix-power.timer" ]; then   # battery care check timer (2026-12-15)
  cp "$N/units/eflix-power.service" "$N/units/eflix-power.timer" "$U/" && newunits=1 && powerunits=1
fi
if [ -e "$E/epic-login.sh" ] && [ ! -e "$U/eflix-epic-hook.path" ]; then
  cp "$N/units/eflix-epic-hook.path" "$N/units/eflix-epic-hook.service" "$U/" && newunits=1 && epicunits=1
fi
if [ -d "$HOME/.config/EmuDeck" ] && [ ! -e "$U/eflix-emu-update.timer" ]; then   # emulator updates (2026-12): every EmuDeck Deck
  : > "$E/emu-update.py"
  cp "$N/units/eflix-emu-update.service" "$N/units/eflix-emu-update.timer" "$U/" && newunits=1 && emuunits=1
fi
if [ -e "$U/esde-romm.timer" ] && [ ! -e "$U/esde-romm-mydeck.timer" ]; then
  cp "$N/units/esde-romm-mydeck.service" "$N/units/esde-romm-mydeck.timer" "$U/" && newunits=1
fi
for f in emu-update.py launch-hook decksync-hooks.sh padkeys.py eflix-screen.py deckart.py perfpreset.py ra-login.py switchmods.py esde-free.sh esde-intro.sh games-intro.sh deckplay.py pair.sh epic-login.sh epic-saves.sh rustdesk-awake.sh \
         eoptimizer.py eoptimizer.sh geproton.sh kit-update.sh; do
  put "$N/lib/$f" "$E/$f" 755
done
for f in steamjs.py steamside.py; do put "$N/lib/$f" "$E/$f" 644; done
put "$N/lib/gamestile.py" "$E/gamestile.py" 755
put "$N/lib/tileart.py" "$E/tileart.py" 755
put "$N/lib/power.py" "$E/power.py" 755
mkdir -p "$E/art/play" "$E/art/moonlight"
for f in "$N"/art/play/* "$N"/art/moonlight/*; do put "$f" "$E/art/$(basename "$(dirname "$f")")/$(basename "$f")" 644; done
for f in "$N"/art/games/*; do put "$f" "$E/art/games/$(basename "$f")" 644; done
for f in "$N"/art/esde/*; do put "$f" "$E/art/esde/$(basename "$f")" 644; done
units=0
PD="$HOME/.config/systemd/user/plasma-xdg-desktop-portal-kde.service.d"   # Game Mode: KDE portal headless instead of crashing
if ! cmp -s "$N/units/dropins/portal-kde-eflix-gamemode.conf" "$PD/eflix-gamemode.conf"; then
  mkdir -p "$PD" && cp "$N/units/dropins/portal-kde-eflix-gamemode.conf" "$PD/eflix-gamemode.conf" && units=1
fi
for f in "$N"/units/*; do [ -e "$U/$(basename "$f")" ] && ! cmp -s "$f" "$U/$(basename "$f")" && cp "$f" "$U/" && units=1; done
[ $units = 1 ] || [ "${newunits:-0}" = 1 ] && systemctl --user daemon-reload
[ "${newunits:-0}" = 1 ] && [ -e "$U/esde-romm-mydeck.timer" ] && systemctl --user enable --now esde-romm-mydeck.timer >/dev/null 2>&1
[ "${epicunits:-0}" = 1 ] && systemctl --user enable --now eflix-epic-hook.path >/dev/null 2>&1
[ "${emuunits:-0}" = 1 ] && systemctl --user enable --now eflix-emu-update.timer >/dev/null 2>&1
[ "${powerunits:-0}" = 1 ] && systemctl --user enable --now eflix-power.timer >/dev/null 2>&1
[ "${deckunit:-0}" = 1 ] && systemctl --user enable --now eflix-deckplay.service >/dev/null 2>&1
[[ " ${changed[*]} " == *" deckplay.py "* ]] && systemctl --user restart eflix-deckplay.service >/dev/null 2>&1

# E-Flix Mods Decky plugin: Decky 3 only loads it as a module when package.json says so ("Unexpected token" before 12-15).
# Needs root (Decky's folder); done only where sudo works without a password, otherwise running the kit again fixes it.
EP="$HOME/homebrew/plugins/eflix-mods/package.json"
if [ -f "$EP" ] && ! cmp -s "$N/plugins/eflix-mods/package.json" "$EP" && sudo -n true 2>/dev/null; then
  sudo -n install -o root -g root -m644 "$N/plugins/eflix-mods/package.json" "$EP" && sudo -n systemctl restart plugin_loader && changed+=("eflix-mods")
fi

# keep the kit folder current too, so running the kit again uses the newest version
rm -rf "$K.old"; [ -d "$K" ] && mv "$K" "$K.old"; mv "$N" "$K" && rm -rf "$K.old"; echo "$sha" > "$K/.version"

# re-apply what the new scripts set up (same as a normal background run)
[ -x "$E/decksync-hooks.sh" ] && "$E/decksync-hooks.sh" >/dev/null 2>&1
[ -x "$E/esde-romm" ] && [ -d "$HOME/ES-DE" ] && python3 "$E/esde-romm" setup >/dev/null 2>&1
[ -x "$E/epic-saves.sh" ] && "$E/epic-saves.sh" hook >/dev/null 2>&1
[ -s "$E/switchmods.py" ] && python3 "$E/switchmods.py" >/dev/null 2>&1
[ -s "$E/esde-intro.sh" ] && [ -f "$E/steamside.py" ] && python3 "$E/steamside.py" --intro >/dev/null 2>&1
[ -s "$E/gamestile.py" ] && python3 "$E/gamestile.py" --fix >/dev/null 2>&1   # E-Flix Games tile: standard Chrome flags
[ -s "$E/tileart.py" ] && python3 "$E/tileart.py" >/dev/null 2>&1   # E-Flix Play + Moonlight tile art (once per tile)
log "updated to ${sha:0:7}${changed:+: ${changed[*]}}"
