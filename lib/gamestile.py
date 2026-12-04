#!/usr/bin/env python3
"""E-Flix Games tile in Steam: the E-Flix Games site full screen in Chrome, for Game Mode. Idempotent.
   gamestile.py          add the tile if missing (address from ~/.config/eflix/decksync.conf), fix it if there
   gamestile.py --fix    only fix an existing tile (used by the weekly kit update)
Standard launch: E-FLIX intro (games-intro.sh), then Chrome (flatpak) with its own Game Mode profile, so a Chrome left
open in Desktop Mode can't lock it, logins saved without the KDE wallet (not running in Game Mode); zoom 1.15 fits the
site's top bar. Steam art (cover, wide, hero, logo, icon) from art/games, applied once per tile."""
import base64, json, os, re, sys
sys.path.insert(0, os.path.expanduser('~/.local/share/eflix'))
from steamjs import run

NAME = 'E-Flix Games'
E = os.path.expanduser('~/.local/share/eflix/')
A = E + 'art/games/'
PROFILE = os.path.expanduser('~/.var/app/com.google.Chrome/config/eflix-gamemode')
FLAGS = ('run --branch=stable --arch=x86_64 --command=/app/bin/chrome com.google.Chrome --user-data-dir=%s '
         '--password-store=basic --no-first-run --kiosk --start-fullscreen --force-device-scale-factor=1.15 '
         # the site may talk to this Deck's own Deck Play helper (127.0.0.1) without a local-network prompt
         '--disable-features=WebAssemblyTrapHandler,DesktopPWAsRunOnOsLogin,LocalNetworkAccessChecks '
         # real touch (games-intro.sh keeps Game Mode's touch on "native" for this tile) + hardware video decode for streams
         '--touch-events=enabled --ignore-gpu-blocklist '
         '--enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL,VaapiIgnoreDriverChecks' % PROFILE)
ART = {0: 'games_p.png', 3: 'games_w.png', 1: 'games_hero.jpg', 2: 'games_logo.png'}
ART_VERSION = '2'          # bump when the art changes, so --fix re-applies it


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


def launch(url):
    url = url.split('?')[0].rstrip('/') + '/?eflix-deck=1'       # tells the site it runs on a Deck (Deck Play)
    intro = E + 'games-intro.sh'
    pre = '"%s" %%command%% ' % intro if os.path.isfile(intro) and os.access(intro, os.X_OK) else ''
    return '%s%s %s' % (pre, FLAGS, url)


def art(appid):
    mark = A + '.applied-%d' % appid
    if not os.path.isdir(A) or (os.path.exists(mark) and open(mark).read().strip() == ART_VERSION):
        return False
    for t, f in ART.items():
        if os.path.exists(A + f):
            b = base64.b64encode(open(A + f, 'rb').read()).decode()
            run('await SteamClient.Apps.SetCustomArtworkForApp(%d, "%s", "%s", %d); return 1;'
                % (appid, b, 'jpg' if f.endswith('.jpg') else 'png', t))
    if os.path.exists(A + 'games_icon.png'):
        run('SteamClient.Apps.SetShortcutIcon(%d, %s); return 1;' % (appid, json.dumps(A + 'games_icon.png')))
    open(mark, 'w').write(ART_VERSION)
    return True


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
    want = launch(url)
    if cur.strip() != want:
        run('SteamClient.Apps.SetShortcutLaunchOptions(%d, %s); return 1;' % (tile, json.dumps(want)))
    print(json.dumps({'tile': tile, 'changed': cur.strip() != want, 'art': art(tile)}))
    sys.exit(0)

if '--fix' in sys.argv:
    sys.exit(0)
url = web_url()
if not url:
    sys.exit('no E-Flix Games address (pick E-Flix Games in the kit and enter it)')
tile = run('const id = await SteamClient.Apps.AddShortcut(%s, "/usr/bin/flatpak", "/usr/bin/", ""); '
           'SteamClient.Apps.SetShortcutName(id, %s); return id;' % (json.dumps(NAME), json.dumps(NAME)))
run('SteamClient.Apps.SetShortcutLaunchOptions(%d, %s); return 1;' % (tile, json.dumps(launch(url))))
print(json.dumps({'tile': tile, 'added': True, 'art': art(tile)}))
