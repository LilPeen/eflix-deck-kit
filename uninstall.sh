#!/bin/bash
# E-Flix Deck Kit: remove the kit's own pieces (buttons, timers, save-sync hooks). Decky, its plugins, EmuDeck,
# RustDesk and your game settings stay (remove plugins in Decky, incl. E-Flix Mods; apps in Discover). Saves are never deleted.
E="$HOME/.local/share/eflix"
systemctl --user disable --now esde-romm-mydeck.timer eflix-kit-update.timer decksync.timer decksync-rehook.path esde-romm.timer esde-romm-setup.path eflix-rustdesk-awake.service eflix-epic-hook.path eflix-deckplay.service eflix-emu-update.timer eflix-power.timer 2>/dev/null
rm -f "$HOME"/.config/systemd/user/{esde-romm-mydeck.service,esde-romm-mydeck.timer,eflix-kit-update.service,eflix-kit-update.timer,decksync.service,decksync.timer,decksync-rehook.path,decksync-rehook.service,esde-romm.service,esde-romm.timer,esde-romm-setup.path,esde-romm-setup.service,eflix-rustdesk-awake.service,eflix-epic-hook.path,eflix-epic-hook.service,eflix-deckplay.service,eflix-emu-update.service,eflix-emu-update.timer,eflix-power.service,eflix-power.timer}
rm -f "$HOME/.config/systemd/user/plasma-xdg-desktop-portal-kde.service.d/eflix-gamemode.conf"
systemctl --user daemon-reload
L=$(grep -oP '^emulationPath="?\K[^"]*' "$HOME/.config/EmuDeck/settings.sh" 2>/dev/null | head -1)/tools/launchers
for p in "$L"/*.sh; do [ -f "$p" ] && sed -i '/^# >>> eflix-/,/^# <<< eflix-/d' "$p"; done   # launch hooks (all versions)
rm -f "$L"/.eflix-run-*.sh
JS="$HOME/homebrew/plugins/Junk-Store/scripts/Extensions/Epic/epic-launcher.sh"
[ -f "$JS" ] && sed -i '/^# >>> eflix-/,/^# <<< eflix-/d' "$JS"                    # Epic cloud-save hook
# Switch mod pack: remove only the mods the kit added (Eden keeps your own)
python3 - <<'P' 2>/dev/null
import json, os, re, shutil
h = os.path.expanduser('~'); st = os.path.join(h, '.local/share/eflix/decksync-data/switchmods.json')
try: mine = json.load(open(st)).get('installed', [])
except Exception: mine = []
load = os.path.join(h, '.local/share/eden/load')
try:
    m = re.search(r'^load_directory=(.+)$', open(os.path.join(h, '.config/eden/qt-config.ini')).read(), re.M)
    if m and m.group(1).strip(): load = m.group(1).strip()
except Exception: pass
for k in mine:
    tid, name = k.split('|', 1); shutil.rmtree(os.path.join(load, tid, name), ignore_errors=True)
P
rm -f "$HOME"/.local/share/applications/eflix-*.desktop "$HOME/Desktop/E-Flix Game Settings.desktop" "$HOME/Desktop/E-Optimizer.desktop" "$HOME/Desktop/Epic Login.desktop"
# ES-DE: put back EmuDeck's own emulator rules (the E-Flix block is removed; EmuDeck re-adds its rules on its next update)
for f in "$HOME"/ES-DE/custom_systems/es_find_rules.xml "$HOME"/ES-DE/custom_systems/es_systems.xml; do
  if [ -f "$f.bak-eflix" ]; then cp "$f.bak-eflix" "$f"
  elif [ -f "$f" ]; then sed -i '/<!-- >>> eflix -->/,/<!-- <<< eflix -->/d' "$f"; fi
done
rm -rf "$E/esde-bin" "$E/pylib"
# ES-DE intro: take the intro out of the Retro Vault tile's launch options before its script goes (needs Steam running)
[ -f "$E/steamjs.py" ] && python3 - "$E" <<'PY' 2>/dev/null || echo "If the Retro Vault tile won't start: Properties > Launch Options, clear the line."
import json, sys; sys.path.insert(0, sys.argv[1]); from steamjs import run
want = sys.argv[1] + '/esde-intro.sh %command%'
run('for (const a of collectionStore.allAppsCollection.allApps.filter(a=>a.app_type==1073741824)) {'
    ' const lo = await new Promise(r=>{const h=SteamClient.Apps.RegisterForAppDetails(a.appid,x=>{h.unregister();r(x.strLaunchOptions||"")})});'
    ' if (lo === %s) SteamClient.Apps.SetAppLaunchOptions(a.appid, ""); } return 1;' % json.dumps(want))
PY
rm -f "$HOME/Desktop/RetroAchievements.desktop" "$E"/decksync-data/perf-*.json
rm -f "$E"/{perfpreset.py,ra-login.py,kit-update.sh,launch-hook,padkeys.py,deckart.py,esde-romm,steamjs.py,steamside.py,esde-free.sh,esde-intro.sh,decksync,decksync-hooks.sh,pair.sh,gamesettings.py,gamesettings.sh,eoptimizer.py,eoptimizer.sh,geproton.sh,epic-login.sh,epic-saves.sh,switchmods.py,rustdesk-awake.sh,gamestile.py,games-intro.sh,deckplay.py}
echo "In Steam, remove the 'E-Flix Retro Vault' and 'Game Over' tiles yourself (Manage > Remove non-Steam game)."
echo "E-Flix Deck Kit pieces removed. Save-sync data (incl. local save history) stays in $E/decksync-data."
