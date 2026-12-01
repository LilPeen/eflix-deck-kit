#!/usr/bin/env python3
"""E-Flix Deck Kit: install Decky plugins from the official Decky store (zip checked against the store's sha256).
Only installs plugins that aren't there yet; never touches ones you already have. Run as root (sudo)."""
import hashlib, io, json, os, pwd, shutil, subprocess, sys, urllib.request, zipfile
USER = os.environ.get('SUDO_USER') or 'deck'
HOME = pwd.getpwnam(USER).pw_dir
P = HOME + '/homebrew/plugins'
STORE = 'https://plugins.deckbrew.xyz/plugins'
CDN = 'https://cdn.tzatzikiweeb.moe/file/steam-deck-homebrew/versions/%s.zip'
UA = {'User-Agent': 'eflix-deck-kit/1.0'}
want = sys.argv[1:]
store = {p['name']: p for p in json.load(urllib.request.urlopen(urllib.request.Request(STORE, headers=UA), timeout=60))}
os.makedirs(P, exist_ok=True)
have = set()
for d in os.listdir(P):
    try: have.add(json.load(open(os.path.join(P, d, 'plugin.json')))['name'])
    except Exception: pass
todo = [n for n in want if n not in have]
if not todo:
    print('plugins: all %d already installed' % len(want)); sys.exit(0)
subprocess.run(['systemctl', 'stop', 'plugin_loader'])
ok, bad = [], []
try:
    for n in todo:
        p = store.get(n)
        if not p or not p.get('versions'):
            bad.append(n + ' (not in store)'); continue
        v = p['versions'][0]
        try:
            data = urllib.request.urlopen(urllib.request.Request(CDN % v['hash'], headers=UA), timeout=300).read()
        except Exception as e:
            bad.append('%s (download: %s)' % (n, e)); continue
        if hashlib.sha256(data).hexdigest() != v['hash']:
            bad.append(n + ' (checksum mismatch)'); continue
        z = zipfile.ZipFile(io.BytesIO(data)); top = z.namelist()[0].split('/')[0]
        tmp = P + '/.eflix-tmp'; shutil.rmtree(tmp, ignore_errors=True); z.extractall(tmp)
        if os.path.exists(os.path.join(P, top)):
            shutil.rmtree(tmp, ignore_errors=True); bad.append(n + ' (folder already exists)'); continue
        shutil.move(os.path.join(tmp, top), os.path.join(P, top)); shutil.rmtree(tmp, ignore_errors=True)
        ok.append('%s %s' % (n, v['name']))
    subprocess.run(['chown', '-R', '%s:%s' % (USER, USER), P])
finally:
    subprocess.run(['systemctl', 'start', 'plugin_loader'])
print('plugins installed: ' + (', '.join(ok) or 'none'))
if bad: print('plugins skipped: ' + ', '.join(bad))
