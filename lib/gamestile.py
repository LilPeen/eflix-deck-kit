#!/usr/bin/env python3
"""E-Flix Games tile in Steam: the E-Flix Games site full screen in Chrome, for Game Mode. Idempotent.
   gamestile.py          add the tile if missing (address from ~/.config/eflix/decksync.conf), fix it if there
   gamestile.py --fix    only fix an existing tile's launch options (used by the weekly kit update)
Standard launch: Chrome (flatpak) with its own Game Mode profile, so a Chrome left open in Desktop Mode can't lock it,
and logins saved without the KDE wallet (which isn't running in Game Mode); zoom 1.15 fits the site's top bar."""
import json, os, re, sys
sys.path.insert(0, os.path.expanduser('~/.local/share/eflix'))
from steamjs import run

NAME = 'E-Flix Games'
E = os.path.expanduser('~/.local/share/eflix/')
PROFILE = os.path.expanduser('~/.var/app/com.google.Chrome/config/eflix-gamemode')
FLAGS = ('run --branch=stable --arch=x86_64 --command=/app/bin/chrome com.google.Chrome --user-data-dir=%s '
         '--password-store=basic --no-first-run --kiosk --start-fullscreen --force-device-scale-factor=1.15' % PROFILE)


def web_url():
    try:
        for line in open(os.path.expanduser('~/.config/eflix/decksync.conf')):
            if line.startswith('WEB_URL='):
                u = line.split('=', 1)[1].strip()
                if u.startswith('http'):
                    return u
    except OSError:
        pass
    return None


def opts_of(appid):
    return run('return await new Promise(r=>{const h=SteamClient.Apps.RegisterForAppDetails(%d,x=>{h.unregister();'
               'r(x.strLaunchOptions||"")})});' % appid)


apps = run('return collectionStore.allAppsCollection.allApps.filter(a=>a.app_type==1073741824)'
           '.map(a=>[a.appid,a.display_name]);')
tile = next((i for i, n in apps if n == NAME), None)

if tile:
    cur = opts_of(tile)
    if 'com.google.Chrome' not in cur:          # someone's own tile (other browser): leave it alone
        print(json.dumps({'tile': tile, 'changed': False, 'why': 'not a Chrome tile'})); sys.exit(0)
    m = re.search(r'(https?://\S+)\s*$', cur)
    url = m.group(1) if m else web_url()
    if not url:
        sys.exit('no E-Flix Games address')
    want = '%s %s' % (FLAGS, url)
    if cur.strip() != want:
        run('SteamClient.Apps.SetShortcutLaunchOptions(%d, %s); return 1;' % (tile, json.dumps(want)))
    print(json.dumps({'tile': tile, 'changed': cur.strip() != want}))
    sys.exit(0)

if '--fix' in sys.argv:
    sys.exit(0)
url = web_url()
if not url:
    sys.exit('no E-Flix Games address (pick save sync in the kit and enter it)')
tile = run('const id = await SteamClient.Apps.AddShortcut(%s, "/usr/bin/flatpak", "/usr/bin/", ""); '
           'SteamClient.Apps.SetShortcutName(id, %s); return id;' % (json.dumps(NAME), json.dumps(NAME)))
run('SteamClient.Apps.SetShortcutLaunchOptions(%d, %s); return 1;' % (tile, json.dumps('%s %s' % (FLAGS, url))))
if os.path.exists(E + 'eflix-192.png'):
    run('SteamClient.Apps.SetShortcutIcon(%d, %s); return 1;' % (tile, json.dumps(E + 'eflix-192.png')))
print(json.dumps({'tile': tile, 'added': True}))
