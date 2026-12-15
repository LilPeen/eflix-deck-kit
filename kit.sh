#!/bin/bash
# E-Flix Deck Kit: one-run setup for a Steam Deck (Desktop Mode). https://github.com/LilPeen/eflix-deck-kit
# Run:  bash <(curl -fsSL https://raw.githubusercontent.com/LilPeen/eflix-deck-kit/main/install.sh)
# Re-running is safe: every step checks what is already there.
K="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
E="$HOME/.local/share/eflix"          # where the kit's own tools live
LOG="$HOME/eflix-kit.log"
ICON="$K/eflix-192.png"
T="E-Flix Deck Kit"
DATE=$(date +%Y%m%d)
mkdir -p "$E" "$HOME/.config/systemd/user" "$HOME/.local/share/applications"
exec > >(tee -a "$LOG") 2>&1
echo "=== $T $(date '+%F %T') ==="

z() { zenity --window-icon="$ICON" --title="$T" "$@" 2>/dev/null; }
say() { echo ">> $*"; }

if [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ]; then
  echo "Run this in Desktop Mode (Steam button > Power > Switch to Desktop), inside Konsole."; exit 1
fi

# ---------- admin (sudo) password ----------
if passwd -S "$USER" 2>/dev/null | awk '{exit !($2=="NP" || $2=="L")}'; then
  z --info --width=420 --text="Your Deck doesn't have an admin password yet.\n\nIn the Konsole window, type a new password, press Enter, then type it again.\n(Nothing shows while you type; that's normal.)\n\nWrite it down. You'll need it for things like this."
  until passwd; do echo "Let's try that again."; done
fi
ok=0
for i in 1 2 3; do
  pw=$(z --password --text="Admin (sudo) password for this Deck:") || exit 1
  if printf '%s\n' "$pw" | sudo -S -v 2>/dev/null; then ok=1; break; fi
  z --error --text="That password didn't work. Try again."
done
unset pw
[ $ok = 1 ] || { z --error --text="No admin password, stopping."; exit 1; }
( while sleep 50; do sudo -n -v 2>/dev/null || exit; done ) & KEEP=$!
trap 'kill $KEEP 2>/dev/null' EXIT

# ---------- pick what to install ----------
PICK=$(z --list --checklist --width=760 --height=460 \
  --text="Pick what to set up. Everything can be re-run or undone later (see the README)." \
  --column="" --column="key" --column="What it does" --hide-column=2 --print-column=2 --separator=" " \
  TRUE decky   "Decky Loader + the E-Flix plugin set (ProtonDB, HowLongToBeat, artwork, themes, frame-gen, ...)" \
  TRUE games   "E-Optimizer: best settings for every game you have installed (+ a desktop button for new games)" \
  TRUE epic    "Epic Games Store in your library (Junk-Store) + an 'Epic Login' button" \
  FALSE emudeck "EmuDeck: retro and console emulators (opens its own installer at the end)" \
  FALSE esde   "ES-DE makeover (needs EmuDeck): Canvas theme, every E-Flix Games game ready to download, L3+R3 quits to the list, 'Game Over' cleanup tile, Emulation tab in Steam" \
  FALSE romm   "E-Flix Games: a full-screen E-Flix Games tile in Steam, and save sync so emulator saves follow you between Deck, TV and browser (account needed)" \
  FALSE twoxko  "2XKO (free fighting game by Riot): unofficial setup, you sign in to Riot during it" \
  FALSE rustdesk "RustDesk remote help, and the Deck stays awake while someone is connected" \
  TRUE power   "Battery care: Steam's battery charge limit at 80 %, and no sleep while on the charger (Steam > Settings > Power)" \
  TRUE tidy    "Tidy up: retire CryoUtilities, move old desktop icons into a folder") || exit 0
has() { [[ " $PICK " == *" $1 "* ]]; }
say "picked: $PICK"
DONE=(); SKIP=()

# ---------- battery care (Steam's own Power settings) ----------
if has power; then
  install -m644 "$K/lib/steamjs.py" "$E/"; install -m755 "$K/lib/power.py" "$E/"
  mkdir -p "$HOME/.config/eflix"
  [ -f "$HOME/.config/eflix/power.conf" ] || printf '# E-Flix battery care (power.py). CHARGE_LIMIT: 50-100, 0 = leave alone. PLUGGED_SLEEP: never | keep\nCHARGE_LIMIT=80\nPLUGGED_SLEEP=never\n' > "$HOME/.config/eflix/power.conf"
  cp "$K/units/eflix-power.service" "$K/units/eflix-power.timer" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now eflix-power.timer >/dev/null 2>&1
  if python3 "$E/power.py" setup; then
    DONE+=("Battery care: charging stops at 80 %, and the Deck stays awake on the charger (change either in Steam > Settings > Power)")
  else
    SKIP+=("Battery care: Steam wasn't reachable, run in Game Mode later: python3 $E/power.py setup")
  fi
fi

# ---------- E-Flix Games: what it is (no address here on purpose) ----------
if has romm || has esde; then
  z --info --width=520 --text="<b>About E-Flix Games</b>\n\nE-Flix Games is a private game library: thousands of retro and console games you can play in a browser, on the TV, or here on your Deck.\n\nWith an account, this kit:\n  • lists every game in ES-DE, and downloads one the first time you start it\n  • keeps your saves in sync, so you can stop on the Deck and carry on on the TV or in a browser (and back)\n  • backs up every save, so a lost or wiped Deck never loses your progress\n\nYou'll need the E-Flix Games address and an account. If you don't have them, ask the person who sent you this kit.\n(No account? Everything else still works; save sync just waits until you add one.)"
fi

# ---------- kit self-update (everyone) ----------
install -m755 "$K/lib/kit-update.sh" "$E/kit-update.sh"
cp "$K/units/eflix-kit-update.service" "$K/units/eflix-kit-update.timer" "$HOME/.config/systemd/user/"
PD="$HOME/.config/systemd/user/plasma-xdg-desktop-portal-kde.service.d"   # Game Mode: KDE portal headless instead of crashing
mkdir -p "$PD" && cp "$K/units/dropins/portal-kde-eflix-gamemode.conf" "$PD/eflix-gamemode.conf"
systemctl --user daemon-reload; systemctl --user enable --now eflix-kit-update.timer >/dev/null 2>&1

# ---------- Decky + plugins ----------
if has decky; then
  if ! systemctl is-active --quiet plugin_loader; then
    say "installing Decky Loader"
    curl -fsSL https://github.com/SteamDeckHomebrew/decky-installer/releases/latest/download/install_release.sh | sh \
      && DONE+=("Decky Loader") || SKIP+=("Decky Loader (install failed, see $LOG)")
  else
    DONE+=("Decky Loader (already there)")
  fi
  PLUG=("ProtonDB Badges" "HLTB for Deck" "SteamGridDB" "TabMaster" "CSS Loader" "Audio Loader" "Game Theme Music"
        "Storage Cleaner" "Wine Cellar" "AutoFlatpaks" "Deck Settings" "Decky LSFG-VK" "Decky-Framegen"
        "Controller Tools" "Bluetooth")
  has epic && PLUG+=("Junk-Store")
  has emudeck && PLUG+=("EmuDecky")
  if systemctl is-active --quiet plugin_loader; then
    say "installing plugins"
    out=$(sudo python3 "$K/lib/plugins.py" "${PLUG[@]}"); echo "$out"; DONE+=("$(echo "$out" | head -1)")
    echo "$out" | grep -q skipped && SKIP+=("$(echo "$out" | grep skipped)")
  fi
fi

# ---------- Epic ----------
if has epic; then
  flatpak info com.github.derrod.legendary >/dev/null 2>&1 || flatpak install -y --user --noninteractive flathub com.github.derrod.legendary
  install -m755 "$K/lib/epic-login.sh" "$E/epic-login.sh"
  cat > "$HOME/.local/share/applications/eflix-epic-login.desktop" <<D
[Desktop Entry]
Name=Epic Login (Junk-Store)
Comment=Sign Junk-Store into your Epic account
Exec=konsole --hide-menubar -e $E/epic-login.sh
Icon=com.github.derrod.legendary
Terminal=false
Type=Application
Categories=Game;
D
  install -m755 "$HOME/.local/share/applications/eflix-epic-login.desktop" "$HOME/Desktop/Epic Login.desktop"
  DONE+=("Epic Login button (use it once, then open Junk-Store > Epic in Game Mode)")
  # Epic cloud saves: newer save wins before and after each Junk-Store game (the one replaced is kept)
  install -m755 "$K/lib/epic-saves.sh" "$E/epic-saves.sh"
  cp "$K/units/eflix-epic-hook.path" "$K/units/eflix-epic-hook.service" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now eflix-epic-hook.path >/dev/null 2>&1
  "$E/epic-saves.sh" hook
  DONE+=("Epic cloud saves for Junk-Store games (same saves as the Epic launcher on your PC)")
fi

# ---------- RustDesk ----------
if has rustdesk; then
  flatpak info com.rustdesk.RustDesk >/dev/null 2>&1 || flatpak install -y --user --noninteractive flathub com.rustdesk.RustDesk
  A=$(ls "$HOME"/.local/share/flatpak/exports/share/applications/com.rustdesk.RustDesk.desktop /var/lib/flatpak/exports/share/applications/com.rustdesk.RustDesk.desktop 2>/dev/null | head -1)
  if [ -n "$A" ]; then
    mkdir -p "$HOME/.config/autostart"; cp "$A" "$HOME/.config/autostart/"; install -m755 "$A" "$HOME/Desktop/RustDesk.desktop"
  fi
  install -m755 "$K/lib/rustdesk-awake.sh" "$E/rustdesk-awake.sh"
  cp "$K/units/eflix-rustdesk-awake.service" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now eflix-rustdesk-awake.service
  DONE+=("RustDesk (opens in Desktop Mode; set a permanent password in its Settings > Security)")
fi

# ---------- E-Flix Games save sync ----------
if has romm; then
  install -m755 "$K/lib/decksync.py" "$E/decksync"
  install -m755 "$K/lib/decksync-hooks.sh" "$K/lib/padkeys.py" "$K/lib/eflix-screen.py" "$K/lib/launch-hook" "$E/"
  install -m755 "$K/lib/esde-romm" "$E/esde-romm"              # the launch hook asks it about not-yet-downloaded games
  install -m755 "$K/lib/perfpreset.py" "$K/lib/ra-login.py" "$K/lib/switchmods.py" "$E/"
  if [ -f "$HOME/.config/eden/qt-config.ini" ] && python3 "$E/switchmods.py"; then
    if [ -d "$HOME/homebrew/plugins" ]; then          # on/off switches in Game Mode: ... button > E-Flix Mods
      sudo rm -rf "$HOME/homebrew/plugins/eflix-mods" && sudo cp -r "$K/plugins/eflix-mods" "$HOME/homebrew/plugins/" \
        && sudo chown -R root:root "$HOME/homebrew/plugins/eflix-mods" && sudo systemctl restart plugin_loader
      DONE+=("Switch mod pack for Eden: turn mods on/off in Game Mode with the ... button > E-Flix Mods")
    else
      DONE+=("Switch mod pack for Eden (Properties > Add-Ons per game)")
    fi
  fi
  mkdir -p "$HOME/.config/eflix"
  C="$HOME/.config/eflix/decksync.conf"
  [ -f "$C" ] || cp "$K/lib/decksync.conf" "$C"
  if ! grep -q '^ROMM_URL=.' "$C"; then
    addr=$(z --entry --width=460 --text="E-Flix Games address\n(the site where you play games in the browser, e.g. something.com):") || addr=""
    addr=$(echo "$addr" | tr -d '[:space:]'); addr=${addr%/}; addr=${addr%/api}
    [ -n "$addr" ] && [[ "$addr" != http* ]] && addr="https://$addr"
    if [ -n "$addr" ]; then
      # the site can name a direct download address (no CDN in between); use it for the API and game downloads
      direct=$(curl -fsSL -m 10 "$addr/eflix-deck.json" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("api",""))' 2>/dev/null)
      if [[ "$direct" == https://* ]]; then
        printf 'ROMM_URL=%s\nWEB_URL=%s\nESDE_LIBRARY=1\n' "$direct" "$addr" >> "$C"
      else
        printf 'ROMM_URL=%s/api\nWEB_URL=%s\n' "$addr" "$addr" >> "$C"
      fi
    fi
  fi
  # Decks set up before the direct address existed: switch them over once
  if grep -q '^WEB_URL=.' "$C" && ! grep -q '^ESDE_LIBRARY=' "$C"; then
    w=$(grep -oP '^WEB_URL=\K.*' "$C" | tail -1)
    direct=$(curl -fsSL -m 10 "$w/eflix-deck.json" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("api",""))' 2>/dev/null)
    if [[ "$direct" == https://* ]]; then
      sed -i "s#^ROMM_URL=.*#ROMM_URL=$direct#" "$C"; echo 'ESDE_LIBRARY=1' >> "$C"
    fi
  fi
  if ! grep -q '^ROMM_URL=.' "$C"; then
    SKIP+=("Save sync skipped: no E-Flix Games address entered (run the kit again to add it)")
  else
  cp "$K"/units/decksync.service "$K"/units/decksync.timer "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now decksync.timer
  "$E/decksync-hooks.sh" || true
  # EmuDeck rewrites its launchers (updates, reinstalls): re-add the save-sync hook as soon as one changes
  LD=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" 2>/dev/null | head -1)/tools/launchers
  if [ -d "$LD" ]; then
    { echo '[Unit]'; echo 'Description=E-Flix: re-add save-sync hook when EmuDeck rewrites its launchers'; echo '[Path]'
      for f in "$LD"/*.sh; do case "$f" in */.eflix-run-*) ;; *) echo "PathChanged=$f" ;; esac; done
      echo '[Install]'; echo 'WantedBy=default.target'; } > "$HOME/.config/systemd/user/decksync-rehook.path"
    printf '[Unit]\nDescription=E-Flix: re-add save-sync hook to EmuDeck launchers\n[Service]\nType=oneshot\nExecStartPre=/bin/sleep 2\nExecStart=%%h/.local/share/eflix/decksync-hooks.sh\n' > "$HOME/.config/systemd/user/decksync-rehook.service"
    systemctl --user daemon-reload; systemctl --user enable --now decksync-rehook.path
  fi
  install -m755 "$K/lib/pair.sh" "$E/pair.sh"
  cat > "$HOME/.local/share/applications/eflix-save-sync.desktop" <<D
[Desktop Entry]
Name=E-Flix Save Sync (pair)
Comment=Link this Deck to your E-Flix Games account
Exec=konsole --hide-menubar -e $E/pair.sh
Icon=$E/eflix-192.png
Terminal=false
Type=Application
Categories=Game;
D
  cp "$ICON" "$E/eflix-192.png"
  # E-Flix Games tile in Steam: the site full screen in Chrome (own Game Mode profile, logins kept without the wallet)
  flatpak info com.google.Chrome >/dev/null 2>&1 || flatpak install -y --user --noninteractive flathub com.google.Chrome
  install -m644 "$K/lib/steamjs.py" "$E/"; install -m755 "$K/lib/gamestile.py" "$K/lib/games-intro.sh" "$E/"
  mkdir -p "$E/art/games" "$E/art/esde"; cp "$K"/art/games/* "$E/art/games/"; cp "$K/art/esde/intro.webm" "$E/art/esde/"
  # Deck Play: Play/Stream on the site starts the game on this Deck when it can run it (local helper, 127.0.0.1 only)
  install -m755 "$K/lib/deckplay.py" "$E/"; cp "$K/units/eflix-deckplay.service" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now eflix-deckplay.service
  # Steam art for the E-Flix Play and Moonlight tiles (cover, wide, hero, logo, icon)
  install -m755 "$K/lib/tileart.py" "$E/"; mkdir -p "$E/art/play" "$E/art/moonlight"
  cp "$K"/art/play/* "$E/art/play/"; cp "$K"/art/moonlight/* "$E/art/moonlight/"
  if python3 "$E/gamestile.py" >/dev/null 2>&1; then
    DONE+=("'E-Flix Games' tile in Steam (sign in once from Game Mode; it remembers you)")
  else
    SKIP+=("E-Flix Games tile: Steam wasn't reachable, run later: python3 $E/gamestile.py")
  fi
  python3 "$E/tileart.py" >/dev/null 2>&1 || true
  if [ -s "$HOME/.local/share/eflix/decksync-data/.romm-token" ]; then
    DONE+=("E-Flix Games save sync (already paired)")
  else
    "$E/pair.sh" --kit && DONE+=("E-Flix Games save sync (paired)") || SKIP+=("Save sync not paired yet: use the 'E-Flix Save Sync (pair)' app later")
  fi
  fi
fi

# ---------- tidy ----------
if has tidy; then
  H="$HOME/eflix-kit-old-$DATE"; moved=0
  if [ -d "$HOME/.cryo_utilities" ]; then
    mkdir -p "$H"; mv "$HOME/.cryo_utilities" "$H/cryo_utilities"; moved=1
    for f in "$HOME"/Desktop/*Cryo*.desktop "$HOME"/.local/share/applications/*Cryo*.desktop; do [ -e "$f" ] && mv "$f" "$H/"; done
    DONE+=("CryoUtilities retired (files in ~/$(basename "$H"); its swap/memory tweaks are left as they are)")
  fi
  for f in "$HOME"/Desktop/*.desktop; do       # only shortcut icons: your own files and folders stay
    [ -e "$f" ] || continue
    case "$(basename "$f")" in
      Return.desktop|"Return to Gaming Mode.desktop"|"Epic Login.desktop"|RustDesk.desktop|"E-Optimizer.desktop"|"E-Flix Deck Kit.desktop"|EmuDeck.desktop) ;;
      *) mkdir -p "$H/Desktop"; mv -n "$f" "$H/Desktop/"; moved=1;;
    esac
  done
  [ $moved = 1 ] && DONE+=("Desktop tidied (old icons in ~/$(basename "$H"))")
  if [ -f /home/swapfile ] && swapon --show=NAME --noheadings | grep -qx /home/swapfile; then
    sz=$(stat -c %s /home/swapfile)
    if [ "$sz" -lt 3900000000 ] || [ "$sz" -gt 4400000000 ]; then
      say "resizing swap file to 4 GB"
      if sudo swapoff /home/swapfile && sudo rm -f /home/swapfile && sudo fallocate -l 4G /home/swapfile \
         && sudo chmod 600 /home/swapfile && sudo mkswap /home/swapfile >/dev/null && sudo swapon /home/swapfile; then
        DONE+=("Swap file set to 4 GB (was $((sz/1000000000)) GB)")
      else
        SKIP+=("Swap resize failed; check 'swapon --show' (a reboot restores the default swap)")
      fi
    fi
  fi
fi

# ---------- E-Optimizer (last before EmuDeck: closes and restarts Steam) ----------
if has games; then
  for f in eoptimizer.py eoptimizer.sh geproton.sh; do install -m755 "$K/lib/$f" "$E/$f"; done
  cp "$ICON" "$E/eflix-192.png"
  rm -f "$HOME/Desktop/E-Flix Game Settings.desktop" "$HOME/.local/share/applications/eflix-game-settings.desktop"
  cat > "$HOME/.local/share/applications/eflix-e-optimizer.desktop" <<D
[Desktop Entry]
Name=E-Optimizer
Comment=Scan your games and apply the best Steam Deck settings (closes Steam for a moment)
Exec=konsole --hide-menubar -e $E/eoptimizer.sh
Icon=$E/eflix-192.png
Terminal=false
Type=Application
Categories=Game;
D
  install -m755 "$HOME/.local/share/applications/eflix-e-optimizer.desktop" "$HOME/Desktop/E-Optimizer.desktop"
  "$E/eoptimizer.sh" --kit && DONE+=("E-Optimizer ran (report opened in your browser; button on the desktop for new games)") || SKIP+=("E-Optimizer: see $LOG")
fi

# ---------- EmuDeck (interactive, last) ----------
if has emudeck; then
  z --info --width=420 --text="Next, EmuDeck's own installer opens.\n\nPick 'Easy Mode' and choose where your games go (SD card is fine). For Switch, pick Eden; you need your own keys and firmware (dump them from your Switch).\n\nWhen it finishes, put your games in the Emulation/roms folders and run Steam ROM Manager from EmuDeck."
  curl -fsSL https://raw.githubusercontent.com/dragoonDorise/EmuDeck/main/install.sh | bash
  # Eden (Switch): EmuDeck no longer installs it; pinned build, checksum verified. No keys/firmware (bring your own).
  if ! ls "$HOME"/Applications/[Ee]den*.AppImage >/dev/null 2>&1; then
    mkdir -p "$HOME/Applications"
    if curl -fsSL -o "$HOME/Applications/Eden.AppImage.part" https://stable.eden-emu.dev/v0.2.1/Eden-Linux-v0.2.1-steamdeck-clang-pgo.AppImage \
       && echo "5cc5b358ac6449b40021b20ba2430b4d12302737db15c8cbe5b46ce9aab85ce5  $HOME/Applications/Eden.AppImage.part" | sha256sum -c --status; then
      mv "$HOME/Applications/Eden.AppImage.part" "$HOME/Applications/Eden.AppImage"; chmod +x "$HOME/Applications/Eden.AppImage"
      DONE+=("Eden (Switch emulator) installed: add your own keys + firmware (see README)")
    else
      rm -f "$HOME/Applications/Eden.AppImage.part"; SKIP+=("Eden download failed; run the kit again later")
    fi
  fi
  has romm && "$E/decksync-hooks.sh" || true
  DONE+=("EmuDeck installer opened")
fi

# ---------- emulator updates (everyone with EmuDeck) ----------
# Emulators + ES-DE update themselves while the Deck is idle (never at game start), with their update pop-ups off,
# the previous version kept, a hidden boot test after each update and an automatic rollback (lib/emu-update.py).
if has emudeck || [ -d "$HOME/.config/EmuDeck" ]; then
  install -m755 "$K/lib/emu-update.py" "$E/emu-update.py"
  cp "$K/units/eflix-emu-update.service" "$K/units/eflix-emu-update.timer" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload; systemctl --user enable --now eflix-emu-update.timer >/dev/null 2>&1
  python3 "$E/emu-update.py" quiet >/dev/null 2>&1
  DONE+=("Emulator updates: automatic while the Deck is idle, update pop-ups off (status: python3 ~/.local/share/eflix/emu-update.py status)")
fi

# ---------- ES-DE makeover (after EmuDeck) ----------
if has esde; then
  install -m755 "$K/lib/decksync.py" "$E/decksync"            # wrappers call it (save sync is idle until paired)
  install -m755 "$K/lib/decksync-hooks.sh" "$K/lib/padkeys.py" "$K/lib/eflix-screen.py" "$K/lib/launch-hook" "$E/"
  install -m755 "$K/lib/esde-romm" "$E/esde-romm"
  install -m644 "$K/lib/steamjs.py" "$K/lib/steamside.py" "$E/"
  install -m755 "$K/lib/esde-free.sh" "$K/lib/esde-intro.sh" "$E/"
  mkdir -p "$E/art/esde"; cp "$K"/art/esde/* "$E/art/esde/"
  install -m755 "$K/lib/deckart.py" "$K/lib/perfpreset.py" "$K/lib/ra-login.py" "$E/"
  cat > "$HOME/.local/share/applications/eflix-retroachievements.desktop" <<D
[Desktop Entry]
Name=E-Flix: RetroAchievements login
Comment=Sign in once: achievements in RetroArch, PS1, PS2, GameCube/Wii and PSP
Exec=python3 $E/ra-login.py
Icon=$E/art/esde/icon_out.png
Type=Application
Categories=Game;
D
  install -m755 "$HOME/.local/share/applications/eflix-retroachievements.desktop" "$HOME/Desktop/RetroAchievements.desktop"
  if [ ! -f "$E/decksync-data/.ra-asked" ]; then
    mkdir -p "$E/decksync-data"; touch "$E/decksync-data/.ra-asked"
    z --question --width=420 --text="Have a RetroAchievements account?\n\nSign in once and achievements pop up while you play (RetroArch, PS1, PS2, GameCube/Wii, PSP).\nYou can also do it later with the RetroAchievements icon on the desktop." \
      && python3 "$E/ra-login.py"
  fi
  # Pillow (from PyPI, checked against its sha256) so the "On this Deck" tile can show your own games' covers
  if ! PYTHONPATH="$E/pylib" python3 -c 'import PIL' 2>/dev/null; then
    python3 - "$E/pylib" <<'PYEOF' || say "Pillow not installed: the On this Deck tile stays the stock one"
import hashlib, json, sys, urllib.request, zipfile, io, sysconfig
tag = 'cp%d%d' % sys.version_info[:2]
d = json.load(urllib.request.urlopen('https://pypi.org/pypi/pillow/json', timeout=30))
u = next(u for u in d['urls'] if '-%s-%s-manylinux' % (tag, tag) in u['filename'] and u['filename'].endswith('x86_64.whl'))
b = urllib.request.urlopen(u['url'], timeout=120).read()
assert hashlib.sha256(b).hexdigest() == u['digests']['sha256']
zipfile.ZipFile(io.BytesIO(b)).extractall(sys.argv[1])
PYEOF
  fi
  if ! ls "$HOME"/Applications/ES-DE*.AppImage >/dev/null 2>&1 || [ ! -f "$HOME/ES-DE/custom_systems/es_find_rules.xml" ] || [ ! -f "$HOME/ES-DE/settings/es_settings.xml" ]; then
    SKIP+=("ES-DE makeover: install EmuDeck and open ES-DE once, then run the kit again")
  else
    pkill -f 'ES-DE.AppImage' 2>/dev/null; sleep 1
    python3 "$E/esde-romm" setup && python3 "$E/esde-romm" theme
    # Dreamcast (RetroArch Flycast): one memory card per game so its save can sync
    FO="$HOME/.var/app/org.libretro.RetroArch/config/retroarch/config/Flycast/Flycast.opt"
    if [ -f "$FO" ]; then sed -i 's/^reicast_per_content_vmus = .*/reicast_per_content_vmus = "VMU A1"/' "$FO"
    else mkdir -p "$(dirname "$FO")"; echo 'reicast_per_content_vmus = "VMU A1"' > "$FO"; fi
    # Eden: View+Menu (Minus+Plus) quits back to ES-DE
    QC="$HOME/.config/eden/qt-config.ini"
    [ -f "$QC" ] && sed -i 's/^Shortcuts\\Main%20Window\\Exit%20Eden\\Controller_KeySeq=.*/Shortcuts\\Main%20Window\\Exit%20Eden\\Controller_KeySeq=Minus+Plus/' "$QC"
    cp "$K"/units/esde-romm.service "$K"/units/esde-romm.timer "$K"/units/esde-romm-setup.path "$K"/units/esde-romm-setup.service "$HOME/.config/systemd/user/"
    cp "$K"/units/esde-romm-mydeck.service "$K"/units/esde-romm-mydeck.timer "$HOME/.config/systemd/user/"
    systemctl --user daemon-reload; systemctl --user enable --now esde-romm.timer esde-romm-setup.path esde-romm-mydeck.timer
    cat > "$HOME/.local/share/applications/eflix-free-space.desktop" <<D
[Desktop Entry]
Name=E-Flix: Free up space
Comment=Remove emulator games you have not played lately
Exec=$E/esde-free.sh
Icon=$E/art/esde/free_icon.png
Type=Application
Categories=Game;
D
    if python3 "$E/steamside.py" >/dev/null 2>&1; then
      DONE+=("ES-DE makeover: Canvas theme, app folders hidden, 'Emulation' collection + tab in Steam, 'E-Flix Retro Vault' + 'Game Over' tiles")
    else
      DONE+=("ES-DE makeover done; Steam tiles skipped (run in Game Mode later: python3 $E/steamside.py)")
    fi
  fi
fi

# ---------- 2XKO (interactive, very last) ----------
if has twoxko; then
  if ! ls "$HOME"/Downloads/*[2][Xx][Kk][Oo]*.exe >/dev/null 2>&1; then
    setsid -f xdg-open https://2xko.riotgames.com >/dev/null 2>&1
    z --info --width=460 --text="2XKO: in the browser that just opened, press 'Play for free', sign in to Riot and download 'Install 2XKO.exe' (it goes to Downloads).\n\nPress OK when the download has finished."
  fi
  if ls "$HOME"/Downloads/*[2][Xx][Kk][Oo]*.exe >/dev/null 2>&1; then
    say "2XKO setup (follow the steps below)"
    bash <(curl -fsSL https://raw.githubusercontent.com/LilPeen/2xko-steamdeck/main/setup-2xko.sh) </dev/tty \
      && DONE+=("2XKO tile added (Non-Steam in your library)") || SKIP+=("2XKO setup didn't finish; run the kit again with only 2XKO ticked")
  else
    SKIP+=("2XKO: installer not downloaded; run the kit again with only 2XKO ticked")
  fi
fi

# ---------- summary ----------
sum="Done!\n\n"; for d in "${DONE[@]}"; do sum+="✔ $d\n"; done
[ ${#SKIP[@]} -gt 0 ] && { sum+="\nNeeds a look:\n"; for s in "${SKIP[@]}"; do sum+="• $s\n"; done; }
sum+="\nOne thing only you can do: for the smoothest games, set the Deck's video memory to 4 GB in the BIOS (power off, hold Volume Up + Power, Setup Utility > Advanced > UMA Frame buffer Size > 4G, save). See the README.\n"
sum+="\nGo back to Game Mode with the 'Return to Gaming Mode' icon.\nDecky is under the ⋯ button (plug icon).\nLog: ~/eflix-kit.log"
echo -e "$sum"
z --info --width=520 --text="$sum"
