#!/usr/bin/env python3
"""E-Flix Deck Play: lets the E-Flix Games site (in the Steam tile) start a game ON the Deck instead of streaming it.
   deckplay.py serve     tiny local helper on 127.0.0.1:47991 (user service eflix-deckplay), only for the site's own origin:
                           GET  /ping            -> {"ok": true}
                           GET  /can?rom=<id>    -> can this Deck run it? {"ok", "name", "system", "local", "emulator"}
                           POST /play?rom=<id>   -> start it through Steam (tile "E-Flix Play"), with the same emulator
                                                    ES-DE would use; a game not on the Deck yet downloads first
   deckplay.py run       what the "E-Flix Play" Steam tile runs (reads the queued game)
   deckplay.py cmd <id>  print the command it would run (testing)
Emulator choice = ES-DE's: custom_systems overrides, then the bundled es_systems.xml (read from the ES-DE AppImage once,
cached), the system's alternative emulator and a game's own <altemulator> from ES-DE's gamelists."""
import glob, json, os, re, shlex, shutil, subprocess, sys, time, urllib.parse
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.path.expanduser('~/.local/share/eflix/')
sys.path.insert(0, E)
from importlib.machinery import SourceFileLoader
er = SourceFileLoader('esderomm', E + 'esde-romm').load_module()
ds = er.ds
HOME = os.path.expanduser('~')
ESDE = os.path.join(HOME, 'ES-DE')
D = ds.D
CACHE = os.path.join(D, 'esde-bundled')
NEXT = os.path.join(D, 'deckplay-next.json')
LOGF = os.path.join(D, 'deckplay.log')
PORT = 47991
TILE = 'E-Flix Play'


def log(m):
    with open(LOGF, 'a') as f:
        f.write('%s %s\n' % (time.strftime('%F %T'), m))


# ---------------- ES-DE rules ----------------
def bundled():
    """es_systems.xml + es_find_rules.xml from the ES-DE AppImage (cached; refreshed when the AppImage changes)."""
    app = (glob.glob(os.path.join(HOME, 'Applications', 'ES-DE*.AppImage')) or [None])[0]
    if not app:
        return None
    sig = '%s:%d' % (app, os.path.getmtime(app))
    os.makedirs(CACHE, exist_ok=True)
    if not (os.path.exists(os.path.join(CACHE, 'sig')) and open(os.path.join(CACHE, 'sig')).read() == sig):
        tmp = os.path.join(CACHE, 'x')
        shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
        subprocess.run([app, '--appimage-extract', 'usr/share/es-de/resources/systems/linux/*'], cwd=tmp,
                       capture_output=True, timeout=120)
        src = os.path.join(tmp, 'squashfs-root', 'usr/share/es-de/resources/systems/linux')
        if not os.path.exists(os.path.join(src, 'es_systems.xml')):     # older AppImage tool: extract all (big, rare)
            shutil.rmtree(tmp); os.makedirs(tmp)
            subprocess.run([app, '--appimage-extract'], cwd=tmp, capture_output=True, timeout=300)
            src = (glob.glob(os.path.join(tmp, '*', 'usr/share/es-de/resources/systems/linux')) or [src])[0]
        for f in ('es_systems.xml', 'es_find_rules.xml'):
            shutil.copy(os.path.join(src, f), os.path.join(CACHE, f))
        shutil.rmtree(tmp, ignore_errors=True)
        open(os.path.join(CACHE, 'sig'), 'w').write(sig)
    return CACHE


def systems():
    out = {}
    for f in (os.path.join(bundled() or '', 'es_systems.xml'), os.path.join(ESDE, 'custom_systems', 'es_systems.xml')):
        if os.path.exists(f):
            for s in ET.parse(f).getroot().findall('system'):
                out[s.findtext('name')] = s          # custom ones replace bundled ones of the same name
    return out


def find_rules():
    emu, core = {}, {}
    for f in (os.path.join(bundled() or '', 'es_find_rules.xml'), os.path.join(ESDE, 'custom_systems', 'es_find_rules.xml')):
        if not os.path.exists(f):
            continue
        r = ET.parse(f).getroot()
        for e in r.findall('emulator'):
            emu[e.get('name')] = [(x.get('type'), [y.text for y in x.findall('entry')]) for x in e.findall('rule')]
        for c in r.findall('core'):
            core[c.get('name')] = [(x.get('type'), [y.text for y in x.findall('entry')]) for x in c.findall('rule')]
    return emu, core


def find_emulator(rules):
    for typ, entries in rules or []:
        for e in entries:
            e = os.path.expanduser(e or '')
            if typ == 'staticpath':
                for p in sorted(glob.glob(e)):
                    if os.access(p, os.X_OK):
                        return p
            elif typ == 'systempath':
                p = shutil.which(e)
                if p:
                    return p
    return None


def system_for(folder):
    """ES-DE system whose path is %ROMPATH%/<folder>."""
    for name, s in systems().items():
        p = (s.findtext('path') or '').replace('\\', '/')
        if p.rstrip('/').endswith('%ROMPATH%/' + folder) or p.rstrip('/') == '%ROMPATH%/' + folder:
            return name, s
    return None, None


def gamelist_choice(system, rel):
    """(system-wide alternative label, this game's own altemulator label) from ES-DE's gamelist."""
    f = os.path.join(ESDE, 'gamelists', system, 'gamelist.xml')
    if not os.path.exists(f):
        return None, None
    try:
        txt = open(f, encoding='utf-8', errors='replace').read()
        m = re.search(r'<alternativeEmulator>\s*<label>([^<]+)</label>', txt)
        sysalt = m.group(1).strip() if m else None
        root = ET.fromstring('<r>' + re.sub(r'<\?xml[^>]*\?>', '', txt) + '</r>')
        for g in root.iter('game'):
            if (g.findtext('path') or '').lstrip('./') == rel:
                return sysalt, (g.findtext('altemulator') or None)
        return sysalt, None
    except Exception:
        return None, None


def _folder_game(p):
    """The base game file (or its placeholder) in a game folder such as switch/<game>/ (not an update or DLC)."""
    exts = getattr(er, 'GAME_EXT_SWITCH', ('.nsp', '.xci'))
    games = sorted(g for g in os.listdir(p) if g.lower().endswith(exts) and os.path.isfile(os.path.join(p, g)))
    if not games:
        return None
    pick = getattr(er, 'switch_base', None)
    return os.path.join(p, pick(games) if pick else games[0])


def locate(rid):
    """Placeholder or real file for this E-Flix Games id: (folder, abs path)."""
    names = er.load(er.STATE, {}).get('names', {})
    for folder, m in names.items():
        hit = [n for n, i in m.items() if i == rid]
        if not hit:
            continue
        d = os.path.join(er.ROMS, folder)
        for n in hit:
            for p in (os.path.join(d, n), *glob.glob(os.path.join(d, glob.escape(n) + '.*'))):
                if os.path.isfile(p):
                    return folder, p
        for n in hit:                                   # Switch etc.: a folder named after the game
            if os.path.isdir(os.path.join(d, n)):
                b = _folder_game(os.path.join(d, n))
                if b:
                    return folder, b
    # games kept as a folder (Switch copies from My Deck) have no placeholder entry: ask E-Flix Games for its name
    try:
        rom = ds.api('GET', '/roms/%d' % rid)
        folder = er.SYSTEMS.get(rom.get('platform_fs_slug') or '') or er.SYSTEMS.get(rom.get('platform_slug') or '')
        if folder and rom.get('fs_name'):
            p = os.path.join(er.ROMS, folder, rom['fs_name'])
            if os.path.isfile(p):
                return folder, p
            if os.path.isdir(p) and _folder_game(p):
                return folder, _folder_game(p)
    except Exception:
        pass
    return None, None


def command(rid):
    folder, path = locate(rid)
    if not path:
        return {'ok': False, 'why': 'not in this Deck\'s library'}
    system, s = system_for(folder.split('/')[0])
    if s is None:
        return {'ok': False, 'why': 'no ES-DE system for %s' % folder}
    cmds = [(c.get('label') or '', c.text or '') for c in s.findall('command')]
    if not cmds:
        return {'ok': False, 'why': 'ES-DE has no command for %s' % system}
    rel = os.path.relpath(path, os.path.join(er.ROMS, folder.split('/')[0]))
    sysalt, gamealt = gamelist_choice(system, rel)
    label, cmd = cmds[0]
    for want in (gamealt, sysalt):
        hit = [c for c in cmds if want and c[0] == want]
        if hit:
            label, cmd = hit[0]; break
    emu, core = find_rules()
    out = cmd
    for name in re.findall(r'%EMULATOR_([A-Z0-9_-]+)%', cmd):
        p = find_emulator(emu.get(name))
        if not p:
            return {'ok': False, 'why': '%s is not installed' % name.title()}
        out = out.replace('%%EMULATOR_%s%%' % name, shlex.quote(p))
    for name in re.findall(r'%CORE_([A-Z0-9_-]+)%', cmd):
        dirs = [os.path.expanduser(e) for typ, ent in core.get(name, []) for e in ent if typ == 'corepath']
        m = re.search(r'%%CORE_%s%%/(\S+)' % re.escape(name), cmd)
        lib = m.group(1) if m else ''
        d = next((x for x in dirs if os.path.isfile(os.path.join(x, lib))), None)
        if not d:
            return {'ok': False, 'why': 'RetroArch core %s is missing' % lib}
        out = out.replace('%%CORE_%s%%' % name, shlex.quote(d))
    base = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r'%INJECT%=(\S+)', out)
    if m:
        inj = os.path.join(os.path.dirname(path), m.group(1).replace('%BASENAME%', base))
        out = out.replace(m.group(0), open(inj).read().strip() if os.path.isfile(inj) else '')
    startdir = None
    m = re.search(r'%STARTDIR%=(\S+)', out)
    if m:
        startdir = m.group(1).replace('%GAMEDIR%', os.path.dirname(path)).replace('%EMUDIR%', '')
        out = out.replace(m.group(0), '')
    for tok in ('%HIDEWINDOW%', '%ESCAPESPECIALS%', '%RUNINBACKGROUND%', '%ENABLESHORTCUTS%', '%PRECOMMAND_[A-Z0-9_-]+%'):
        out = re.sub(tok, '', out)
    out = (out.replace('%ROM%', shlex.quote(path)).replace('%ROMRAW%', shlex.quote(path))
           .replace('%ROMPATH%', shlex.quote(er.ROMS)).replace('%BASENAME%', shlex.quote(base))
           .replace('%FILENAME%', shlex.quote(os.path.basename(path))).replace('%GAMEDIR%', shlex.quote(os.path.dirname(path)))
           .replace('%ESPATH%', shlex.quote(os.path.join(HOME, 'Applications'))))
    if re.search(r'%[A-Z_]+%', out):
        return {'ok': False, 'why': 'unsupported ES-DE setting in %s command' % label}
    return {'ok': True, 'cmd': ' '.join(out.split()), 'cwd': startdir, 'path': path, 'system': system,
            'emulator': label, 'local': not er.is_stub(path), 'folder': folder}


# ---------------- Steam ----------------
def steam(js):
    from steamjs import run
    return run(js)


def tile():
    apps = steam('return collectionStore.allAppsCollection.allApps.filter(a=>a.app_type==1073741824)'
                 '.map(a=>[a.appid,a.display_name]);')
    t = next((i for i, n in apps if n == TILE), None)
    if not t:
        t = steam('const id = await SteamClient.Apps.AddShortcut(%s, "/usr/bin/python3", "%s", ""); '
                  'SteamClient.Apps.SetShortcutName(id, %s); return id;' % (json.dumps(TILE), E, json.dumps(TILE)))
        if os.path.exists(E + 'tileart.py'):           # cover, wide, hero, logo, icon (art/play)
            subprocess.run([sys.executable, E + 'tileart.py'], capture_output=True, timeout=120)
        elif os.path.exists(E + 'art/games/games_icon.png'):
            steam('SteamClient.Apps.SetShortcutIcon(%d, %s); return 1;' % (t, json.dumps(E + 'art/games/games_icon.png')))
    steam('SteamClient.Apps.SetShortcutLaunchOptions(%d, %s); return 1;' % (t, json.dumps('"%sdeckplay.py" run' % E)))
    return t


def running():
    """A game started from the site is still going (its 'deckplay.py run' became the emulator's shell)."""
    try:
        st = os.stat(NEXT + '.running')
    except OSError:
        return False
    try:
        pid = int(open(NEXT + '.running').read().strip())
        os.kill(pid, 0)
        return True
    except Exception:
        return False


# ---------------- download first (games not on the Deck yet) ----------------
# Started from the site, the download runs here, before Steam is involved: the site shows its progress (GET /progress)
# with a Cancel button (POST /cancel). Inside a Steam launch the progress window could not be shown.
DL = {'state': None}


class _SiteProgress:
    def __init__(self, title):
        DL.update(state='downloading', pct=0, text=title)

    def cancelled(self):
        return bool(DL.get('cancel'))

    def set(self, pct, text):
        DL.update(pct=pct, text=text)

    def close(self):
        pass


def _download_then_play(rid, name, path):
    import threading
    def work():
        er.Progress = _SiteProgress
        er.error = lambda msg: (er.log('fetch: ' + msg), DL.update(state='error', text=msg))
        try:
            rc = er.fetch([path])
        except Exception as ex:
            rc = 3; DL.update(state='error', text=str(ex)[:200])
        if DL.get('cancel'):
            DL.update(state='cancelled', text='Download cancelled'); return
        if rc != 0 or er.is_stub(path):
            if DL.get('state') != 'error':
                DL.update(state='error', text='The download did not finish.')
            return
        DL.update(state='starting', pct=100, text='Starting %s' % (name or 'the game'))
        try:
            r = play(rid, name)
            DL.update(state='started' if r.get('ok') else 'error', text=r.get('why') or DL['text'])
        except Exception as ex:
            DL.update(state='error', text=str(ex)[:200])
    DL.clear(); DL.update(state='downloading', rid=rid, pct=0, text='Getting ready...', at=time.time())
    threading.Thread(target=work, daemon=True).start()


def play(rid, name):
    if running() or (os.path.exists(NEXT) and time.time() - os.path.getmtime(NEXT) < 30):
        log('play %s ignored: a game from the site is already starting/running' % rid)
        return {'ok': True, 'already': True}
    c = command(rid)
    if not c.get('ok'):
        return c
    if not c['local']:
        if DL.get('state') in ('downloading', 'starting'):
            return {'ok': True, 'already': True}
        _download_then_play(rid, name, c['path'])
        log('download %s (%s) for %s' % (rid, name, c['emulator']))
        return {'ok': True, 'downloading': True, 'emulator': c['emulator'], 'local': False}
    t = tile()
    try:     # Steam adds two pages per launch; run_next steps back over them when the game ends
        hist = steam('return SteamUIStore.GetFocusedWindowInstance().m_history.location.key || null')
    except Exception:
        hist = None
    json.dump({'rid': rid, 'name': name, 'cmd': c['cmd'], 'cwd': c.get('cwd'), 'at': time.time(), 'hist': hist},
              open(NEXT, 'w'))
    # a previous E-Flix Play session still closing down makes Steam refuse with "Game already running"
    for _ in range(40):
        if subprocess.run(['pgrep', '-f', 'reaper SteamLaunch AppId=%d ' % t], capture_output=True).returncode != 0:
            break
        time.sleep(0.5)
    gid = str((t << 32) | 0x02000000)
    steam('SteamClient.Apps.RunGame(%s, "", -1, 100); return 1;' % json.dumps(gid))
    log('play %s (%s) via %s: %s' % (rid, name, c['emulator'], c['cmd']))
    return {'ok': True, 'emulator': c['emulator'], 'local': c['local']}


def run_next():
    try:
        j = json.load(open(NEXT))
    except Exception:
        sys.exit('nothing queued')
    if time.time() - j.get('at', 0) > 300:
        sys.exit('queued game is stale')
    os.remove(NEXT)
    open(NEXT + '.running', 'w').write(str(os.getpid()))     # this pid lives until the game exits
    rc = subprocess.call(['bash', '-c', j['cmd']], cwd=j['cwd'] if j.get('cwd') and os.path.isdir(j['cwd']) else None)
    try:
        os.remove(NEXT + '.running')
    except OSError:
        pass
    # each site launch left its pages in Steam's back history, so Back walked E-Flix Games > E-Flix Play > ...;
    # step back over the pages this launch added (focus stays on E-Flix Games)
    try:
        if j.get('hist'):
            steam('const h=SteamUIStore.GetFocusedWindowInstance().m_history; '
                  'for (let i=0; i<4 && h.location.key!==%s; i++) { h.goBack(); await new Promise(r=>setTimeout(r,400)); } '
                  'return h.location.key' % json.dumps(j['hist']))
    except Exception as ex:
        log('history cleanup failed: %s' % ex)
    sys.exit(rc)


# ---------------- local helper ----------------
def allowed():
    hosts = set()
    try:
        for line in open(os.path.expanduser('~/.config/eflix/decksync.conf')):
            k, _, v = line.strip().partition('=')
            if k in ('WEB_URL', 'ROMM_URL') and v.startswith('http'):
                hosts.add(urllib.parse.urlparse(v).netloc)
    except OSError:
        pass
    return hosts


class H(BaseHTTPRequestHandler):
    def _ok_origin(self):
        o = self.headers.get('Origin') or ''
        return o if urllib.parse.urlparse(o).netloc in allowed() and o.startswith('https://') else None

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        o = self._ok_origin()
        if o:
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Vary', 'Origin')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204 if self._ok_origin() else 403)
        o = self._ok_origin()
        if o:
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Access-Control-Allow-Methods', 'GET, POST')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
            self.send_header('Access-Control-Max-Age', '600')
        self.end_headers()

    def _rid(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        try:
            return int(q.get('rom', ['0'])[0]), (q.get('name', [''])[0] or '')[:120]
        except ValueError:
            return 0, ''

    def do_GET(self):
        if not self._ok_origin():
            return self._send(403, {'ok': False})
        p = urllib.parse.urlparse(self.path).path
        if p == '/ping':
            return self._send(200, {'ok': True, 'v': 1})
        if p == '/progress':
            return self._send(200, {k: DL.get(k) for k in ('state', 'pct', 'text', 'rid')})
        if p == '/can':
            rid, _ = self._rid()
            c = command(rid) if rid else {'ok': False}
            out = {k: c.get(k) for k in ('ok', 'why', 'system', 'emulator', 'local')}
            if c.get('ok') and not c.get('local'):      # not on the Deck yet: the site asks before downloading
                try:
                    out['size'] = int(ds.api('GET', '/roms/%d' % rid).get('fs_size_bytes') or 0)
                except Exception:
                    out['size'] = 0
            return self._send(200, out)
        self._send(404, {'ok': False})

    def do_POST(self):
        if not self._ok_origin():
            return self._send(403, {'ok': False})
        if urllib.parse.urlparse(self.path).path == '/cancel':
            DL['cancel'] = True
            return self._send(200, {'ok': True})
        if urllib.parse.urlparse(self.path).path == '/play':
            rid, name = self._rid()
            try:
                return self._send(200, play(rid, name) if rid else {'ok': False})
            except Exception as ex:
                log('play %s failed: %s' % (rid, ex))
                return self._send(200, {'ok': False, 'why': str(ex)[:200]})
        self._send(404, {'ok': False})

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'serve':
        bundled()
        ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
    elif cmd == 'run':
        run_next()
    elif cmd == 'cmd':
        print(json.dumps(command(int(sys.argv[2])), indent=1))
    else:
        sys.exit(__doc__)
