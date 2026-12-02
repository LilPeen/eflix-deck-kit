#!/bin/bash
# E-Flix Deck Kit: remove the kit's own pieces (buttons, timers, save-sync hooks). Decky, its plugins, EmuDeck,
# RustDesk and your game settings stay (remove plugins in Decky, apps in Discover). Saves are never deleted.
E="$HOME/.local/share/eflix"
systemctl --user disable --now esde-romm-mydeck.timer eflix-kit-update.timer decksync.timer decksync-rehook.path esde-romm.timer esde-romm-setup.path eflix-rustdesk-awake.service 2>/dev/null
rm -f "$HOME"/.config/systemd/user/{esde-romm-mydeck.service,esde-romm-mydeck.timer,eflix-kit-update.service,eflix-kit-update.timer,decksync.service,decksync.timer,decksync-rehook.path,decksync-rehook.service,esde-romm.service,esde-romm.timer,esde-romm-setup.path,esde-romm-setup.service,eflix-rustdesk-awake.service}
systemctl --user daemon-reload
L=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" 2>/dev/null | head -1)/tools/launchers
for p in "$L"/*.sh; do [ -f "$p" ] && sed -i '/^# >>> eflix-/,/^# <<< eflix-/d' "$p"; done   # launch hooks (all versions)
rm -f "$L"/.eflix-run-*.sh
rm -f "$HOME"/.local/share/applications/eflix-*.desktop "$HOME/Desktop/E-Flix Game Settings.desktop" "$HOME/Desktop/E-Optimizer.desktop" "$HOME/Desktop/Epic Login.desktop"
# ES-DE: put back EmuDeck's own emulator rules (the E-Flix block is removed; EmuDeck re-adds its rules on its next update)
for f in "$HOME"/ES-DE/custom_systems/es_find_rules.xml "$HOME"/ES-DE/custom_systems/es_systems.xml; do
  if [ -f "$f.bak-eflix" ]; then cp "$f.bak-eflix" "$f"
  elif [ -f "$f" ]; then sed -i '/<!-- >>> eflix -->/,/<!-- <<< eflix -->/d' "$f"; fi
done
rm -rf "$E/esde-bin" "$E/pylib"
rm -f "$HOME/Desktop/RetroAchievements.desktop" "$E"/decksync-data/perf-*.json
rm -f "$E"/{perfpreset.py,ra-login.py,kit-update.sh,launch-hook,padkeys.py,deckart.py,esde-romm,steamjs.py,steamside.py,esde-free.sh,decksync,decksync-hooks.sh,pair.sh,gamesettings.py,gamesettings.sh,eoptimizer.py,eoptimizer.sh,geproton.sh,epic-login.sh,rustdesk-awake.sh}
echo "In Steam, remove the 'E-Flix Retro Vault' and 'Game Over' tiles yourself (Manage > Remove non-Steam game)."
echo "E-Flix Deck Kit pieces removed. Save-sync data (incl. local save history) stays in $E/decksync-data."
