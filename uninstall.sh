#!/bin/bash
# E-Flix Deck Kit: remove the kit's own pieces (buttons, timers, save-sync hooks). Decky, its plugins, EmuDeck,
# RustDesk and your game settings stay (remove plugins in Decky, apps in Discover). Saves are never deleted.
E="$HOME/.local/share/eflix"
systemctl --user disable --now decksync.timer decksync-rehook.path eflix-rustdesk-awake.service 2>/dev/null
rm -f "$HOME"/.config/systemd/user/{decksync.service,decksync.timer,decksync-rehook.path,decksync-rehook.service,eflix-rustdesk-awake.service}
systemctl --user daemon-reload
L=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" 2>/dev/null | head -1)/tools/launchers
for p in "$L"/*.sh; do [ -f "$p" ] && sed -i '/# >>> eflix-decksync/,/# <<< eflix-decksync/d' "$p"; done
rm -f "$HOME"/.local/share/applications/eflix-*.desktop "$HOME/Desktop/E-Flix Game Settings.desktop" "$HOME/Desktop/E-Optimizer.desktop" "$HOME/Desktop/Epic Login.desktop"
rm -f "$E"/{decksync,decksync-hooks.sh,pair.sh,gamesettings.py,gamesettings.sh,eoptimizer.py,eoptimizer.sh,geproton.sh,epic-login.sh,rustdesk-awake.sh}
echo "E-Flix Deck Kit pieces removed. Save-sync data (incl. local save history) stays in $E/decksync-data."
