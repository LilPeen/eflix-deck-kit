#!/usr/bin/env python3
"""E-Flix Steam-side setup for ES-DE (live, no Steam restart): art, Free Up Space shortcut, Emulation collection,
favorite, purge empty Steam ROM Manager collections. Idempotent."""
import base64, json, os, re, subprocess, sys
sys.path.insert(0, os.path.expanduser('~/.local/share/eflix'))
from steamjs import run

A = os.path.expanduser('~/.local/share/eflix/art/esde/')
E = os.path.expanduser('~/.local/share/eflix/')


def b64(f):
    return base64.b64encode(open(A + f, 'rb').read()).decode()


def art(appid, files):
    # SetCustomArtworkForApp asset types: 0 portrait grid, 1 hero, 2 logo, 3 wide grid, 4 icon
    for t, f in files.items():
        if t == 4:   # shortcuts take an icon file path, not custom artwork
            run('SteamClient.Apps.SetShortcutIcon(%d, "%s"); return 1;' % (appid, A + f)); continue
        ext = 'jpg' if f.endswith('.jpg') else 'png'
        run('await SteamClient.Apps.SetCustomArtworkForApp(%d, "%s", "%s", %d); return 1;' % (appid, b64(f), ext, t))


def intro(appid):
    """E-FLIX intro video before ES-DE, via the shortcut's launch options. Never replaces options someone set."""
    if not appid or not os.path.exists(E + 'esde-intro.sh'):
        return
    want = E + 'esde-intro.sh %command%'
    cur = run('return await new Promise(r=>{const h=SteamClient.Apps.RegisterForAppDetails(%d,x=>{h.unregister();'
              'r(x.strLaunchOptions||"")})});' % appid)
    if cur == '':
        run('SteamClient.Apps.SetAppLaunchOptions(%d, %s); return 1;' % (appid, json.dumps(want)))


apps = run('return collectionStore.allAppsCollection.allApps.filter(a=>a.app_type==1073741824)'
           '.map(a=>[a.appid,a.display_name]);')
by = {n: i for i, n in apps}
esde = next((i for i, n in apps if re.search(r'ES-DE|EmulationStation|Retro Vault', n, re.I)), None)
if '--intro' in sys.argv:
    intro(esde); sys.exit(0)
if not esde:
    import glob
    sh = (glob.glob(os.path.expanduser('~/*/Emulation/tools/launchers/es-de/es-de.sh')) +
          glob.glob('/run/media/*/*/Emulation/tools/launchers/es-de/es-de.sh') +
          glob.glob('/run/media/deck/*/Emulation/tools/launchers/es-de/es-de.sh') +
          glob.glob(os.path.expanduser('~/Emulation/tools/launchers/es-de/es-de.sh')))
    exe = sh[0] if sh else os.path.expanduser('~/Applications/ES-DE.AppImage')
    if not os.path.exists(exe):
        sys.exit('ES-DE not installed (run EmuDeck first)')
    esde = run('const id = await SteamClient.Apps.AddShortcut("E-Flix Retro Vault", "%s", "%s", ""); '
               'SteamClient.Apps.SetShortcutName(id, "E-Flix Retro Vault"); return id;' % (exe, os.path.dirname(exe)))
free = by.get('Game Over') or by.get('Free Up Space')
if not free:
    free = run('const id = await SteamClient.Apps.AddShortcut("Game Over", "%s", "%s", ""); '
               'SteamClient.Apps.SetShortcutName(id, "Game Over"); '
               'SteamClient.Apps.SetShortcutExe(id, "\\"%s\\""); SteamClient.Apps.SetShortcutStartDir(id, "\\"%s\\""); '
               'return id;' % (E + 'esde-free.sh', E, E + 'esde-free.sh', E))
art(esde, {0: 'p.png', 3: 'w.png', 1: 'hero.jpg', 2: 'logo.png', 4: 'icon_out.png'})
intro(esde)
art(free, {0: 'free_p.png', 3: 'free_w.png', 1: 'free_hero.jpg', 2: 'free_logo.png', 4: 'free_icon.png'})
keep = [esde, free] + [by[n] for n in ('E-Flix Games',) if n in by]
res = run('''
const ids = %s;
const ovs = ids.map(id => appStore.GetAppOverviewByAppID(id)).filter(Boolean);
const out = {deleted: []};
for (const c of collectionStore.userCollections.slice()) {
  if (c.id.startsWith('from-tag-') && c.allApps.length === 0) { await c.Delete(); out.deleted.push(c.displayName); }
}
let col = collectionStore.userCollections.find(c => c.displayName === 'Emulation');
if (!col) { col = collectionStore.NewUnsavedCollection('Emulation', undefined, ovs); await col.Save(); }
else { col.AsDragDropCollection().AddApps(ovs); }
col = collectionStore.userCollections.find(c => c.displayName === 'Emulation');
out.collection = [col.id, col.allApps.map(a => a.display_name)];
const fav = collectionStore.GetCollection('favorite');
if (!fav.allApps.some(a => a.appid === %d)) fav.AsDragDropCollection().AddApps([appStore.GetAppOverviewByAppID(%d)]);
out.favorite = collectionStore.GetCollection('favorite').allApps.some(a => a.appid === %d);
return out;''' % (json.dumps(keep), esde, esde, esde))
res.update({'esde': esde, 'free': free})
print(json.dumps(res, indent=1))
os.makedirs(os.path.join(E, 'decksync-data'), exist_ok=True)
json.dump(res, open(os.path.join(E, 'decksync-data', 'steamside.json'), 'w'))


def tabmaster(colid):
    """'Emulation' tab first in the Library (TabMaster plugin). Shows after Decky restarts / next boot."""
    f = os.path.expanduser('~/homebrew/settings/TabMaster/settings.json')
    if not os.path.exists(f):
        return False
    d = json.load(open(f))
    changed = False
    for u in d.get('usersDict', {}).values():
        tabs = u.setdefault('tabs', {})
        if 'eflix-emulation' in tabs:
            continue
        for t in tabs.values():
            if t.get('position', -1) > -1:
                t['position'] += 1
        tabs['eflix-emulation'] = {'id': 'eflix-emulation', 'title': 'Emulation', 'position': 0,
                                   'filters': [{'type': 'collection', 'inverted': False, 'params': {'id': colid}}],
                                   'filtersMode': 'and', 'categoriesToInclude': 3, 'autoHide': False,
                                   'visibleToOthers': False, 'sortByOverride': -1}
        changed = True
    if changed:
        stopped = subprocess.run(['sudo', '-n', 'systemctl', 'stop', 'plugin_loader']).returncode == 0
        json.dump(d, open(f, 'w'), indent=4)
        if stopped:
            subprocess.run(['sudo', '-n', 'systemctl', 'start', 'plugin_loader'])
    return changed


print('tabmaster tab added:', tabmaster(res['collection'][0]))
