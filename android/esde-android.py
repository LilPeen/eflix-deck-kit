#!/usr/bin/env python3
"""E-Flix: ES-DE + RomM on an Android device WITHOUT E-Mirror (tablet, or any phone), run from a computer over adb.

The Steam Deck kit (lib/esde-romm + lib/decksync.py) does this on the Deck itself; Android has no launch wrappers,
so this tool runs on a computer that can reach the device with adb (USB, Wi-Fi or Tailscale) and brings the device in
step every time it runs. It shares the kit's maps (SYSTEMS, M3U_OK, BIOS_NAMES from lib/esde-romm and the save tags
from lib/decksync.py), read from this checkout, so the Deck and the device always agree.

  esde-android.py pair   --device NAME --serial HOST:PORT --romm URL [--web URL]
  esde-android.py run    --device NAME [--serial HOST:PORT] [--game ROM_ID ...] [--big-ok] [--theme] [--collection NAME] [--dry-run]
  esde-android.py status --device NAME [--serial HOST:PORT]

What `run` does (safe to repeat; every step checks first and only adds what's missing):
  1. Games: every game in your RomM collection "My <Device>" (e.g. "My Tablet"; also "Send to <device>") plus any
     --game ids is copied to /sdcard/ROMs/<system>/ (ES-DE's folder layout). Games over 1 GB ask first (or --big-ok).
     Multi-disc games get an .m3u where the system reads playlists. Nothing on the device is ever deleted.
  2. ES-DE lists: name, description, details, cover and screenshot from RomM for those games, plus the custom
     collection "On this <Device>". Skipped while ES-DE is open (it rewrites its files on exit).
  3. BIOS: RomM's firmware files to RetroArch/system (missing ones only) and the names cores look for (BIOS_NAMES).
  4. RetroArch: quit with Select+Start, menu with L3+R3, on-screen buttons hidden with a controller, and (once) "pick
     up where you left off" (save + load state on close/start). Its config is backed up once (*.bak-eflix).
  6. --theme: the Deck's look. Canvas (Siddy212/canvas-es-de, CC0) from its official GitHub source at the commit
     E-Mirror uses, the E-FLIX splash (android/branding/splash.svg), and ES-DE set to Canvas dark-capsule /
     carousel-carousel / aspect automatic - only over ES-DE's first-run theme; a theme you picked stays.
  5. Saves: RetroArch battery saves (.srm) sync with RomM exactly like decksync (same core tags, so the Deck, the TV,
     the browser and this device share one save). Both changed: the newer wins. The device copy is always backed up
     first (on this computer: ~/.local/share/eflix-android/<device>/history/).
     Standalone emulators too (adb can reach their Android/data folders; apps can't): Switch in Eden, Wii in Dolphin,
     PSP in PPSSPP as decksync's "<rom> [<emu> <time>].saves.zip" (Eden's user folder is renamed to/from the one the
     other devices use, this device's profile list is never replaced), GameCube = RomM's shared Dolphin card, merged
     per GCI file. Games put there by E-Vault or by hand count too. Not possible: PSX in DuckStation (its cards are
     private, mode 600; PCSX ReARMed/SwanStation .srm work), PS2 (no Android emulator uses a folder card), 3DS.

The difference from the Deck / E-Mirror: there is no "download when you start it" (Android ES-DE can't run a script
before a game). Pick games on the E-Flix Games site (collection "My Tablet") and run this; or use E-Mirror.

The RomM sign-in is a device pairing the RomM owner approves (`pair` shows a code + link). Its token is kept in
~/.config/eflix-android/<device>.token (mode 600; override the folder with ESDE_ANDROID_SECRETS) and never printed.
"""
import argparse, ast, hashlib, html, io, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, \
    urllib.parse, urllib.request, uuid, zipfile
from datetime import datetime, timezone

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF_DIR = os.path.expanduser('~/.config/eflix-android')
SECRETS = os.environ.get('ESDE_ANDROID_SECRETS', CONF_DIR)
DATA = os.path.expanduser('~/.local/share/eflix-android')
UA = {'User-Agent': 'eflix-esde-android/1.0'}
SCOPES = ['roms.read', 'platforms.read', 'assets.read', 'assets.write', 'firmware.read', 'collections.read', 'me.read',
          'devices.read', 'devices.write']
SD = '/sdcard'
ROMS = SD + '/ROMs'
ESDE = SD + '/ES-DE'
RA_PKG = 'com.retroarch.aarch64'
RA_CFG = SD + '/Android/data/%s/files/retroarch.cfg' % RA_PKG
RA_SAVES = SD + '/RetroArch/saves'
RA_SYSTEM = SD + '/RetroArch/system'
BIG = 1 << 30
CLOUD_MARK = '☁ '
SAVE_MARK = '\U0001F4BE '
DISC_EXT = ('.cue', '.chd', '.gdi', '.ccd', '.cdi', '.pbp', '.rvz', '.gcz', '.wia', '.wbfs', '.ciso', '.gcm')
# folder per core (RetroArch "sort saves by core"): where a save from RomM goes when the device has none yet
CORE_DIR = {'snes9x': 'Snes9x', 'parallel_n64': 'ParaLLEl N64', 'mupen64plus_next': 'Mupen64Plus-Next',
            'genesis_plus_gx': 'Genesis Plus GX', 'pcsx_rearmed': 'PCSX-ReARMed', 'mgba': 'mGBA', 'gambatte': 'Gambatte',
            'fceumm': 'FCEUmm', 'picodrive': 'PicoDrive', 'mednafen_pce': 'Beetle PCE', 'stella2014': 'Stella 2014',
            'mednafen_ngp': 'Beetle NeoPop', 'mednafen_wswan': 'Beetle WonderSwan', 'bluemsx': 'blueMSX', 'flycast': 'Flycast'}
FLYCAST_OPT = SD + '/RetroArch/config/Flycast/Flycast.opt'


# ---------------- the Deck kit's maps (one source) ----------------
def kit_maps():
    src = open(os.path.join(KIT, 'lib', 'esde-romm'), encoding='utf-8').read()
    out = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and \
                node.targets[0].id in ('SYSTEMS', 'M3U_OK', 'BIOS_NAMES'):
            out[node.targets[0].id] = ast.literal_eval(node.value)
    ds = open(os.path.join(KIT, 'lib', 'decksync.py'), encoding='utf-8').read()
    # decksync P: folder -> (RomM slug, 'ra'|'raw', {'core': ...}); .srm systems only (+ psx: PCSX ReARMed's .srm
    # is the same memory card decksync uploads from DuckStation)
    out['SAVE_CORE'] = {m.group(2): m.group(4) for m in re.finditer(
        r"'([\w-]+)': \('([\w-]+)', '(ra|raw)', \{'core': '(\w+)'", ds) if m.group(3) == 'ra' or m.group(2) in ('psx', 'dc')}
    # Dreamcast (decksync raw_path/dc_serial): RetroArch Flycast with one VMU per game, named after the disc's product
    # number (IP.BIN 0x40), e.g. MK-51058.A1.bin; RomM keeps it as <rom>.srm tagged flycast
    return out


M = kit_maps()


class _SameHostAuth(urllib.request.HTTPRedirectHandler):
    """urllib copies every header (the RomM token too) onto a redirect, even to another host: keep it same-origin only."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            a, b = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(new.full_url)
            if (a.scheme, a.netloc.lower()) != (b.scheme, b.netloc.lower()):
                for k in [k for k in new.headers if k.lower() == 'authorization']:
                    del new.headers[k]
        return new


OPENER = urllib.request.build_opener(_SameHostAuth)


def log(dev, msg):
    line = '%s %s' % (time.strftime('%F %T'), msg)
    print(line, flush=True)
    try:
        os.makedirs(os.path.join(DATA, dev), exist_ok=True)
        with open(os.path.join(DATA, dev, 'esde-android.log'), 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass


def load(p, d):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return d


def save_json(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w') as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(p + '.tmp', p)


# ---------------- device (adb) ----------------
class Dev:
    def __init__(self, name, serial, dry):
        self.name, self.serial, self.dry = name, serial, dry
        self.adb = shutil.which('adb') or '/opt/android-sdk/platform-tools/adb'

    def run(self, *a, data=None, timeout=600):
        return subprocess.run([self.adb, '-s', self.serial] + list(a), input=data, capture_output=True, timeout=timeout)

    def sh(self, cmd, timeout=120):
        r = self.run('shell', cmd, timeout=timeout)
        return r.stdout.decode('utf-8', 'replace')

    def q(self, p):
        return "'" + p.replace("'", "'\\''") + "'"

    def exists(self, p):
        return self.sh('[ -e %s ] && echo y' % self.q(p)).strip() == 'y'

    def real(self, p):
        """There and not an E-Vault / E-Mirror placeholder (a tiny file starting with #EFLIX-ROMM-PLACEHOLDER)."""
        q = self.q(p)
        return self.sh('[ -e %s ] || exit; [ -f %s ] && [ $(stat -c %%s %s) -lt 4096 ] && [ "$(head -c 23 %s)" = "#EFLIX-ROMM-PLACEHOLDER" ] '
                       '&& echo stub || echo y' % (q, q, q, q)).strip() == 'y'

    def roms(self):
        """ES-DE's ROM folder: its ROMDirectory setting (E-Vault puts it on the SD card), else /sdcard/ROMs."""
        return rom_dir((self.read(ESDE + '/settings/es_settings.xml') or b'').decode('utf-8', 'replace'))

    def read(self, p):
        r = self.run('exec-out', 'cat ' + self.q(p))
        return r.stdout if r.returncode == 0 and not self.sh('[ -f %s ] || echo n' % self.q(p)).strip() else None

    def write(self, p, data, what=''):
        if self.dry:
            log(self.name, 'dry-run: would write %s (%d bytes) %s' % (p, len(data), what))
            return
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(data)
        try:
            self.sh('mkdir -p %s' % self.q(os.path.dirname(p)))
            r = self.run('push', f.name, p + '.eflix-tmp')
            if r.returncode != 0:
                raise RuntimeError('push failed: ' + r.stderr.decode(errors='replace')[-200:])
            self.sh('mv -f %s %s' % (self.q(p + '.eflix-tmp'), self.q(p)))
        finally:
            os.unlink(f.name)

    def push_path(self, local, remote):
        """Copy a file or folder to `remote` via `remote`.eflix-part, so a cut-off copy never looks like a finished
        game (or turns a placeholder into a broken one). A folder that is already there gets the files merged in
        (adb push into an existing folder would nest it: Game/Game/...); a placeholder file in the way is replaced."""
        if self.dry:
            log(self.name, 'dry-run: would copy %s to %s' % (os.path.basename(local), remote))
            return
        part, R = self.q(remote + '.eflix-part'), self.q(remote)
        self.sh('mkdir -p %s; rm -rf %s' % (self.q(os.path.dirname(remote)), part))
        r = self.run('push', local, remote + '.eflix-part', timeout=7200)
        if r.returncode != 0:
            self.sh('rm -rf %s' % part)
            raise RuntimeError('push failed: ' + r.stderr.decode(errors='replace')[-200:])
        if os.path.isdir(local) and self.exists(remote) and not self.isdir(remote) and not self.real(remote):
            self.sh('rm -f %s' % R)                     # an E-Vault placeholder where the folder goes
        out = self.sh('if [ -d %s ] && [ -d %s ]; then cp -a %s/. %s/ && rm -rf %s && echo ok; '
                      'elif [ ! -d %s ]; then mv -f %s %s && echo ok; fi' % (R, part, part, R, part, R, part, R))
        if out.strip() != 'ok':
            raise RuntimeError('copied, but could not move it into place (left as %s.eflix-part)' % os.path.basename(remote))

    def isdir(self, p):
        return self.sh('[ -d %s ] && echo y' % self.q(p)).strip() == 'y'

    def mtime(self, p):
        try:
            return int(self.sh('stat -c %%Y %s' % self.q(p)).strip() or 0)
        except ValueError:
            return 0

    def free(self, path=SD):
        """Free bytes where `path` lives (ES-DE's ROM folder may be on the SD card, not /sdcard)."""
        try:
            return int(self.sh("(df -k %s 2>/dev/null || df -k /sdcard) | tail -1 | awk '{print $4}'" % self.q(path)).strip()) * 1024
        except ValueError:
            return 0

    def running(self, pkg):
        return bool(self.sh('pidof %s' % pkg).strip())

    def in_use(self, pkg):
        """Open on screen or in recents with a live activity, not just a cached process Android keeps around after the
        player left (2026-12-14: a cached Eden process blocked Switch save sync for hours)."""
        if not self.running(pkg):
            return False
        out = self.sh('dumpsys activity activities 2>/dev/null | grep -c "ActivityRecord{[^}]* %s/"' % pkg).strip()
        try:
            return int(out or 0) > 0
        except ValueError:
            return True

    def installed(self, pkg):
        return ('package:' + pkg) in self.sh('pm list packages %s' % pkg)

    def ls(self, d):
        out = self.sh('ls -1a %s 2>/dev/null' % self.q(d))
        return [x for x in out.splitlines() if x and x not in ('.', '..')]


# ---------------- RomM ----------------
class Romm:
    def __init__(self, conf, dev):
        self.url = conf['romm'].rstrip('/')
        self.web = conf.get('web', self.url[:-4] if self.url.endswith('/api') else self.url).rstrip('/')
        self.tokf = os.path.join(SECRETS, '%s.token' % dev)

    def token(self):
        return open(self.tokf).read().strip()

    def api(self, method, path, body=None, form=None, raw=False, timeout=60):
        h = dict(UA, Authorization='Bearer ' + self.token())
        data = None
        if body is not None:
            data = json.dumps(body).encode(); h['Content-Type'] = 'application/json'
        if form is not None:
            b = uuid.uuid4().hex
            data = b''.join(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: '
                             'application/octet-stream\r\n\r\n' % (b, n, fn)).encode() + c + b'\r\n'
                            for n, (fn, c) in form.items()) + ('--%s--\r\n' % b).encode()
            h['Content-Type'] = 'multipart/form-data; boundary=' + b
        r = OPENER.open(urllib.request.Request(self.url + path, data=data, method=method, headers=h), timeout=timeout)
        out = r.read()
        return out if raw else (json.loads(out) if out else None)

    def download(self, path, dest, total, progress=True):
        req = urllib.request.Request(self.url + path, headers=dict(UA, Authorization='Bearer ' + self.token()))
        done, t0 = 0, time.time()
        with OPENER.open(req, timeout=120) as r, open(dest, 'wb') as f:
            while True:
                b = r.read(4 << 20)
                if not b:
                    break
                f.write(b); done += len(b)
                if progress and total:
                    print('\r  %3d%%  %s of %s' % (done * 100 // total, gb(done), gb(total)), end='', flush=True)
        if progress and total:
            print('  (%.0f MB/s)' % (done / 1e6 / max(0.5, time.time() - t0)))


def gb(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, n / 1e6)


def ts(s):
    try:
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, AttributeError, TypeError):
        return 0.0


def rom_dir(settings_xml):
    """ES-DE's ROMDirectory setting (an XML attribute, so &amp; etc. are escaped), else /sdcard/ROMs."""
    m = re.search(r'<string name="ROMDirectory" value="([^"]+)"', settings_xml or '')
    v = html.unescape(m.group(1)).strip().rstrip('/') if m else ''
    return v or SD + '/ROMs'


def coll_setting(x, coll):
    """es_settings.xml with custom collection `coll` switched on (CollectionSystemsCustom), or None if it already is."""
    m = re.search(r'<string name="CollectionSystemsCustom" value="([^"]*)" />', x)
    names = [html.unescape(n) for n in (m.group(1).split(',') if m else []) if n]
    if coll in names:
        return None
    names.insert(0, coll)
    tag = '<string name="CollectionSystemsCustom" value="%s" />' % html.escape(','.join(names), quote=True)
    if m:
        return x.replace(m.group(0), tag, 1)
    return x.replace('</config>', tag + '\n</config>') if '</config>' in x else x + tag + '\n'


def pick_saves(tree, local_name, core):
    """The device's save files for one game: same name, in this core's RetroArch folder or the saves root, never in
    another core's folder (Tetris.srm of the Game Boy is not Tetris.srm of the NES)."""
    others = {v for k, v in CORE_DIR.items() if k != core and v != CORE_DIR.get(core)}
    out = []
    for p in tree:
        p = p.strip()
        if os.path.basename(p) != local_name:
            continue
        parent = os.path.dirname(p).rstrip('/')
        if parent != RA_SAVES.rstrip('/') and os.path.basename(parent) in others:
            continue
        out.append(p)
    return out


def ra_settings(s, resume_done):
    """retroarch.cfg text with the kit's keys set (and once, the auto save/load state keys)."""
    keys = [('input_quit_gamepad_combo', '4'), ('quit_press_twice', 'false'), ('input_menu_toggle_gamepad_combo', '2'),
            ('input_overlay_hide_when_gamepad_connected', 'true')]
    if not resume_done:
        keys += [('savestate_auto_save', 'true'), ('savestate_auto_load', 'true')]
    for k, v in keys:
        line = '%s = "%s"' % (k, v)
        s = re.sub(r'(?m)^%s = .*$' % k, lambda _m: line, s) if re.search(r'(?m)^%s = ' % k, s) else s.rstrip('\n') + '\n' + line + '\n'
    return s


# ---------------- pair ----------------
def pair(a):
    conf = {'romm': a.romm.rstrip('/'), 'serial': a.serial}
    if a.web:
        conf['web'] = a.web.rstrip('/')
    if not conf['romm'].endswith('/api'):
        conf['romm'] += '/api'
    rm = Romm(conf, a.device)
    req = urllib.request.Request(rm.url + '/auth/device/init', method='POST', headers=dict(UA, **{'Content-Type': 'application/json'}),
                                 data=json.dumps({'client_device_identifier': 'esde-android-' + a.device + '-' + socket.gethostname(),
                                                  'name': 'ES-DE ' + a.device.title(), 'client': 'eflix-esde-android',
                                                  'platform': 'Android', 'client_version': '1.0', 'requested_scopes': SCOPES}).encode())
    d = json.load(urllib.request.urlopen(req, timeout=30))
    print('CODE %s  approve at %s%s (expires in %d min)' % (d['user_code'], rm.web, d['verification_path_complete'], d['expires_in'] // 60), flush=True)
    end = time.time() + d['expires_in']
    while time.time() < end:
        time.sleep(max(5, d.get('interval', 5)))
        try:
            t = json.load(urllib.request.urlopen(urllib.request.Request(
                rm.url + '/auth/device/token', method='POST', headers=dict(UA, **{'Content-Type': 'application/json'}),
                data=json.dumps({'device_code': d['device_code']}).encode()), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code in (400, 428, 429):
                continue
            raise
        except (urllib.error.URLError, OSError):
            continue                                   # network blip while waiting for approval: keep polling
        tok = t.get('access_token') or t.get('token') or t.get('raw_token')
        if not tok:
            continue
        os.makedirs(SECRETS, mode=0o700, exist_ok=True)
        fd = os.open(rm.tokf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, tok.encode()); os.close(fd)
        conf['device_id'] = t.get('device_id') or (t.get('device') or {}).get('id')
        save_json(os.path.join(CONF_DIR, a.device + '.json'), conf)
        print('PAIRED (token saved, %d characters)' % len(tok))
        return
    print('EXPIRED: code not approved in time')


# ---------------- gamelists ----------------
GL_EMPTY = '<?xml version="1.0"?>\n<gameList>\n</gameList>\n'


def esc(s):
    return html.escape(s, quote=False)


def gl_norm(s):
    s = re.sub(r'<gameList\s*/>', '<gameList>\n</gameList>', s or '')
    return s if '</gameList>' in s else (s.rstrip('\n') + '\n<gameList>\n</gameList>\n' if s.strip() else GL_EMPTY)


def meta_tags(it):
    m = it.get('metadatum') or {}
    out = {}
    d = m.get('first_release_date')
    if d:
        try:
            out['releasedate'] = time.strftime('%Y%m%dT000000', time.gmtime(d / 1000 if d > 1e11 else d))
        except (OverflowError, OSError, ValueError):
            pass
    comp = m.get('companies') or []
    if comp:
        out['developer'] = comp[0]
    if len(comp) > 1:
        out['publisher'] = comp[1]
    if m.get('genres'):
        out['genre'] = ', '.join(m['genres'][:2])
    if m.get('player_count'):
        out['players'] = str(m['player_count'])
    return out


def gamelist_merge(s, games):
    """games = {rel: {'name', 'desc', 'meta', 'save'}}. New entries are added; existing ones only get missing tags and
    the save line at the top of the description. Everything ES-DE (or you) wrote stays."""
    s = gl_norm(s)
    seen, parts, last, changed = set(), [], 0, 0
    for m in re.finditer(r'<game(?:\s[^>]*)?>(.*?)</game>', s, re.S):
        body0 = body = m.group(1)
        pm = re.search(r'<path>\./([^<]*)</path>', body)
        rel = html.unescape(pm.group(1)) if pm else None
        if rel not in games:
            continue
        seen.add(rel)
        g = games[rel]
        for tag, val in [('name', g.get('name'))] + list((g.get('meta') or {}).items()):
            if val and '<%s>' % tag not in body:
                body = body.rstrip('\n\t') + '\n\t\t<%s>%s</%s>\n\t' % (tag, esc(val), tag)
        dm = re.search(r'<desc>(.*?)</desc>', body, re.S)
        old = html.unescape(dm.group(1)) if dm else ''
        rest = re.sub(r'^(' + re.escape(SAVE_MARK) + '|' + re.escape(CLOUD_MARK) + r')[^\n]*\n*', '', old) or g.get('desc') or ''
        want = (SAVE_MARK + g['save'] + ('\n\n' + rest if rest else '')) if g.get('save') else rest
        if want and want != old:
            tag = '<desc>%s</desc>' % esc(want)
            body = body.replace(dm.group(0), tag, 1) if dm else body.rstrip('\n\t') + '\n\t\t' + tag + '\n\t'
        if body != body0:
            parts.append(s[last:m.start(1)] + body); last = m.end(1); changed += 1
    s = ''.join(parts) + s[last:]
    add = []
    for rel, g in games.items():
        if rel in seen:
            continue
        x = '\t<game>\n\t\t<path>./%s</path>\n\t\t<name>%s</name>\n' % (esc(rel), esc(g.get('name') or os.path.splitext(rel)[0]))
        d = ((SAVE_MARK + g['save'] + '\n\n') if g.get('save') else '') + (g.get('desc') or '')
        if d.strip():
            x += '\t\t<desc>%s</desc>\n' % esc(d.strip())
        for tag, val in (g.get('meta') or {}).items():
            if val:
                x += '\t\t<%s>%s</%s>\n' % (tag, esc(val), tag)
        add.append(x + '\t</game>\n')
    if add:
        i = s.index('</gameList>')
        s = s[:i] + ''.join(add) + s[i:]
    return s, changed + len(add)


# ---------------- run ----------------
def want_games(rm, dev, extra, collection=None):
    names = (collection.strip().lower(),) if collection else ('my ' + dev.lower(), 'send to ' + dev.lower(), 'send to my ' + dev.lower())
    ids = list(extra)
    try:
        cols = rm.api('GET', '/collections') or []
    except urllib.error.HTTPError as e:
        cols = []
        log(dev, 'collections: RomM said %d' % e.code)
    found = [c for c in cols if (c.get('name') or '').strip().lower() in names]
    if not found:
        log(dev, 'no RomM collection "%s" yet: make one on the E-Flix Games site and add games to it' % (collection or 'My ' + dev.title()))
    for c in found:
        ids += c.get('rom_ids') or []
    return list(dict.fromkeys(int(i) for i in ids))


def copy_game(rm, d, a, rom, st):
    """One game onto the device. Returns (system, rel path of the file ES-DE lists) or None."""
    folder = M['SYSTEMS'].get(rom.get('platform_fs_slug') or rom.get('platform_slug'))
    if not folder:
        log(d.name, 'skip %s: %s isn\'t a system ES-DE runs here' % (rom.get('name'), rom.get('platform_slug')))
        return None
    folder = folder.split('/')[0]
    fs = rom['fs_name']
    multi = bool(rom.get('has_multiple_files'))
    rel = (fs + '.m3u') if multi and folder in M['M3U_OK'] else fs
    have = st.setdefault('games', {}).get(str(rom['id']))
    if have and d.real('%s/%s/%s' % (ROMS, folder, have['rel'])):
        return folder, have['rel']
    if d.real('%s/%s/%s' % (ROMS, folder, fs)) and not multi:
        st['games'][str(rom['id'])] = {'sys': folder, 'rel': fs, 'slug': rom.get('platform_slug')}
        return folder, fs
    if multi and d.real('%s/%s/%s' % (ROMS, folder, rel)) and (rel == fs or d.isdir('%s/%s/%s' % (ROMS, folder, fs))):
        st['games'][str(rom['id'])] = {'sys': folder, 'rel': rel, 'slug': rom.get('platform_slug')}
        return folder, rel                 # already there (state was lost): don't download it again
    size = rom.get('fs_size_bytes') or 0
    if size > BIG and not a.big_ok:
        if not sys.stdin.isatty():
            log(d.name, 'skip %s (%s): over 1 GB, run again with --big-ok' % (rom.get('name'), gb(size)))
            return None
        if input('%s is %s. Copy it to the %s? [y/N] ' % (rom.get('name'), gb(size), d.name)).strip().lower() != 'y':
            return None
    if d.free(ROMS) - size < 3e9:
        log(d.name, 'skip %s: not enough free space on the device (%s)' % (rom.get('name'), gb(size)))
        return None
    log(d.name, 'copying %s (%s) to %s' % (rom.get('name'), gb(size), folder))
    with tempfile.TemporaryDirectory(prefix='esde-android-') as tmp:
        dl = os.path.join(tmp, fs + ('.zip' if multi else ''))
        if not a.dry_run:
            rm.download('/roms/%d/content/%s' % (rom['id'], urllib.parse.quote(fs)), dl, size)
        if multi:
            out = os.path.join(tmp, fs)
            if not a.dry_run:
                with zipfile.ZipFile(dl) as z:
                    root = os.path.realpath(out) + os.sep
                    for n in z.namelist():
                        if not os.path.realpath(os.path.join(out, n)).startswith(root):
                            raise RuntimeError('bad zip entry')
                    z.extractall(out)
                os.unlink(dl)
            d.push_path(out, '%s/%s/%s' % (ROMS, folder, fs))
            if rel.endswith('.m3u') and not a.dry_run:
                discs = sorted(os.path.relpath(os.path.join(dp, f), os.path.join(tmp))
                               for dp, _, fl in os.walk(out) for f in fl if f.lower().endswith(DISC_EXT)) or \
                    sorted(os.path.relpath(os.path.join(dp, f), tmp) for dp, _, fl in os.walk(out) for f in fl if f.lower().endswith('.iso'))
                d.write('%s/%s/%s' % (ROMS, folder, rel), ''.join(x + '\n' for x in discs).encode())
                d.write('%s/%s/%s/noload.txt' % (ROMS, folder, fs), b'')      # ES-DE lists the .m3u, not the folder too
            elif not rel.endswith('.m3u'):
                rel = fs
        else:
            d.push_path(dl, '%s/%s/%s' % (ROMS, folder, fs))
    if not a.dry_run:
        st['games'][str(rom['id'])] = {'sys': folder, 'rel': rel, 'slug': rom.get('platform_slug')}
    return folder, rel


def media(rm, d, folder, rel, rom):
    stem = os.path.splitext(rel)[0]
    for kind, path in (('covers', rom.get('path_cover_large') or rom.get('path_cover_small')),
                       ('screenshots', (rom.get('merged_screenshots') or [None])[0])):
        if not path or not str(path).startswith('/'):
            continue
        base = '%s/downloaded_media/%s/%s/%s' % (ESDE, folder, kind, stem)
        if any(d.exists(base + e) for e in ('.png', '.jpg')):
            continue
        try:
            u = rm.url[:-4] + path.split('?')[0] if rm.url.endswith('/api') else rm.url + path.split('?')[0]
            b = OPENER.open(urllib.request.Request(urllib.parse.quote(u, safe=':/%'),
                                                              headers=dict(UA, Authorization='Bearer ' + rm.token())), timeout=30).read()
            ext = '.jpg' if b[:3] == b'\xff\xd8\xff' else '.png' if b[:4] == b'\x89PNG' else None
            if ext:
                d.write(base + ext, b)
        except Exception as ex:
            log(d.name, 'picture for %s: %s' % (stem, str(ex)[:100]))


def retroarch(d, st):
    if not d.installed(RA_PKG):
        return 'RetroArch (com.retroarch.aarch64) not installed'
    raw = d.read(RA_CFG)
    if raw is None:
        return 'RetroArch has no config yet: open it once'
    s = ra_settings(raw.decode('utf-8', 'replace'), st.get('resume_set'))
    fo = (d.read(FLYCAST_OPT) or b'').decode('utf-8', 'replace')
    want = 'reicast_per_content_vmus = "VMU A1"'
    if want not in fo:       # Deck kit.sh: one memory card per Dreamcast game, so its save can sync
        fo = re.sub(r'(?m)^reicast_per_content_vmus = .*$', want, fo) if 'reicast_per_content_vmus' in fo else fo.rstrip('\n') + ('\n' if fo.strip() else '') + want + '\n'
        d.write(FLYCAST_OPT, fo.encode(), 'Flycast per-game memory card')
    if s.encode() == raw:
        st['resume_set'] = st.get('resume_set') or time.strftime('%F')
        return 'RetroArch settings already set'
    if d.running(RA_PKG):
        return 'RetroArch is open: settings next time'      # resume keys not marked done: they go in next time
    if not d.exists(RA_CFG + '.bak-eflix') and not d.dry:
        d.sh('cp -p %s %s' % (d.q(RA_CFG), d.q(RA_CFG + '.bak-eflix')))
    d.write(RA_CFG, s.encode(), 'RetroArch settings')
    st['resume_set'] = st.get('resume_set') or time.strftime('%F')
    return 'RetroArch settings set (backup retroarch.cfg.bak-eflix)'


def bios(rm, d, plats):
    got, names = 0, 0
    have = set(d.ls(RA_SYSTEM))
    md5s = {}
    for p in plats:
        if p.get('fs_slug') not in M['SYSTEMS'] or not p.get('firmware_count', 1):
            continue
        try:
            fw = rm.api('GET', '/firmware?platform_id=%d' % p['id']) or []
        except urllib.error.HTTPError:
            continue
        for f in fw:
            n = f.get('file_name') or ''
            if not n or '/' in n or (f.get('file_size_bytes') or 0) > 64 << 20:
                continue
            if f.get('md5_hash'):
                md5s[f['md5_hash'].lower()] = n
            if n in have:
                continue
            b = rm.api('GET', '/firmware/%d/content/%s' % (f['id'], urllib.parse.quote(n)), raw=True)
            md5s[hashlib.md5(b).hexdigest()] = n
            d.write('%s/%s' % (RA_SYSTEM, n), b, 'BIOS'); got += 1; have.add(n)
    for md5, want in M['BIOS_NAMES'].items():
        src = md5s.get(md5)
        if not src:
            continue
        for n in want:
            if n not in have and not d.dry:
                d.sh('cp -n %s %s' % (d.q(RA_SYSTEM + '/' + src), d.q(RA_SYSTEM + '/' + n))); names += 1; have.add(n)
    return '%d BIOS file(s) copied, %d name(s) added' % (got, names)


def dc_serial(d, path, st):
    """decksync dc_serial on the device: the disc's product number (first IP.BIN, 'SEGA SEGAKATANA ' + 0x40)."""
    cache = st.setdefault('dcserial', {})
    if path in cache:
        return cache[path]
    p = path
    if p.lower().endswith('.m3u'):
        first = [l.strip() for l in (d.read(p) or b'').decode(errors='replace').splitlines() if l.strip() and not l.startswith('#')]
        p = os.path.join(os.path.dirname(p), first[0]) if first else p
    if p.lower().endswith('.gdi'):
        rows = [l.split() for l in (d.read(p) or b'').decode(errors='replace').splitlines()][1:]
        t3 = [r for r in rows if len(r) >= 5 and r[0] == '3']
        p = os.path.join(os.path.dirname(p), t3[0][4].strip('"')) if t3 else p
    out = d.sh('o=$(grep -abo -m1 "SEGA SEGAKATANA " %s | head -1 | cut -d: -f1); [ -n "$o" ] && '
               'dd if=%s bs=1 skip=$((o+64)) count=10 2>/dev/null' % (d.q(p), d.q(p)), timeout=300).strip()
    ser = re.sub(r'[^A-Za-z0-9-]', '', out) or None
    if ser:
        cache[path] = ser
    return ser


def srm_games(rm, d, st):
    """Games with RetroArch-style saves on the device: copied by this tool, or placed by E-Vault / by hand (2026-12-14:
    those were skipped, so an E-Vault game's .srm never synced through this tool)."""
    games = {rid: g for rid, g in st.get('games', {}).items() if M['SAVE_CORE'].get(g.get('slug'))}
    have = set(d.sh('for x in %s/*/; do ls -A "$x" 2>/dev/null | grep -q . && basename "$x"; done' % d.q(ROMS)).split())
    slugs = [sl for sl in M['SAVE_CORE'] if M['SYSTEMS'].get(sl, sl).split('/')[0] in have]
    if slugs:
        for rid, g in device_games(rm, d, {}, slugs).items():
            games.setdefault(rid, g)
    return games


def save_sync(rm, d, st, conf):
    """decksync reconcile for each game on the device whose system shares .srm saves."""
    hist = os.path.join(DATA, d.name, 'history')
    tree = d.sh('find %s -maxdepth 2 \\( -name "*.srm" -o -name "*.A1.bin" \\) 2>/dev/null' % RA_SAVES).splitlines()
    up = down = 0
    errs = []
    for rid, g in srm_games(rm, d, st).items():
        try:
            n_up, n_down = srm_sync_one(rm, d, st, conf, rid, g, tree, hist)
            up += n_up; down += n_down
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return 'RomM refused saves (pair again with save access)'
            errs.append('%s: HTTP %d' % (os.path.splitext(g['rel'])[0], e.code))
        except Exception as ex:                    # one game's trouble never stops the others
            errs.append('%s: %s' % (os.path.splitext(g['rel'])[0], str(ex)[:120]))
    for x in errs:
        log(d.name, 'save: ' + x)
    return '%d save(s) sent, %d taken%s' % (up, down, (', %d problem(s)' % len(errs)) if errs else '')


def is_flycast_zip(s):
    return s.get('emulator') == 'flycast' and s.get('file_name', '').lower().endswith('.saves.zip')


def flycast_vmu(data, ser):
    """The game's own VMU from a stream (broker) Flycast archive: flycast/<disc product number>_vmu_save_A1.bin."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        for n in z.namelist():
            if n.lower() == ('flycast/%s_vmu_save_a1.bin' % ser).lower():
                b = z.read(n)
                return b if len(b) == 131072 else None
    except zipfile.BadZipFile:
        pass
    return None


def push_flycast_zip(rm, d, conf, rid, stem, ser, vmu, allr):
    """decksync push_flycast_zip: the VMU as a stream-node Flycast archive (+ the last stream's dc_nvmem.bin), so the
    stream boots the game with this newer VMU. Returns RomM's answer, or None."""
    try:
        files = {'flycast/%s_vmu_save_A1.bin' % ser: vmu}
        old = [x for x in allr if is_flycast_zip(x)]
        if old:
            newest = max(old, key=lambda x: ts(x.get('updated_at')))
            try:
                z = zipfile.ZipFile(io.BytesIO(rm.api('GET', '/saves/%d/content' % newest['id'], raw=True, timeout=60)))
                if 'flycast/dc_nvmem.bin' in z.namelist():
                    files['flycast/dc_nvmem.bin'] = z.read('flycast/dc_nvmem.bin')
            except (zipfile.BadZipFile, urllib.error.URLError):
                pass
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for k in sorted(files):
                z.writestr(k, files[k])
            z.writestr('.broker-manifest.json', json.dumps({
                'version': 1, 'created_at': time.time(),
                'session': {'emulator': 'flycast', 'core': None, 'platform': 'dc', 'rom_id': int(rid), 'rom': stem,
                            'rom_file': None, 'state_slot': None, 'device': d.name},
                'files': [{'path': k, 'kind': 'save'} for k in sorted(files)]}, indent=2))
        q = {'rom_id': rid, 'emulator': 'flycast', 'autocleanup': 'true', 'autocleanup_limit': 10}
        if conf.get('device_id'):
            q['device_id'] = conf['device_id']
        name = '%s [flycast %s].saves.zip' % (stem[:150], time.strftime('%Y-%m-%d %H-%M-%S'))
        return rm.api('POST', '/saves?' + urllib.parse.urlencode(q), form={'saveFile': (name, buf.getvalue())}, timeout=120)
    except Exception as ex:
        log(d.name, 'save: flycast archive for %s not sent: %s' % (stem, str(ex)[:150]))
        return None


def srm_sync_one(rm, d, st, conf, rid, g, tree, hist):
    core = M['SAVE_CORE'].get(g.get('slug'))
    stem = os.path.splitext(os.path.basename(g['rel']))[0]
    local_name = stem + '.srm'
    if g.get('slug') == 'dc':
        ser = dc_serial(d, '%s/%s/%s' % (ROMS, g['sys'], g['rel']), st)
        if not ser:
            return 0, 0
        local_name = ser + '.A1.bin'
    cands = pick_saves(tree, local_name, core)
    local = max(cands, key=d.mtime) if cands else None
    lb = d.read(local) if local else None
    lh = hashlib.md5(lb).hexdigest() if lb else None
    rec = st.setdefault('saves', {}).setdefault(rid, {})
    allr = rm.api('GET', '/saves?rom_id=%s' % rid, timeout=15) or []
    srms = [s for s in allr if s.get('file_name', '').lower().endswith('.srm')]
    # Dreamcast (2026-12-14): the stream nodes' Flycast keeps this game's VMU in its own exit archive, count those too
    rs = srms + ([s for s in allr if is_flycast_zip(s)] if g.get('slug') == 'dc' else [])
    s = max(rs, key=lambda x: (ts(x.get('updated_at')), x.get('file_name', '').lower().endswith('.srm'))) if rs else None
    local_changed = lh is not None and lh != rec.get('local')
    # RomM 5.5 replaces '<rom>.srm' IN PLACE (same id, new bytes) when another device uploads it: compare the
    # content hash too (an .srm's content_hash is its md5), not only the id (2026-12-14 chain test)
    remote_changed = s is not None and (s['id'] != rec.get('remote') or
                                        bool(s.get('content_hash')) and s['content_hash'] != rec.get('remote_hash', rec.get('local')))
    if remote_changed and lh and lh == s.get('content_hash'):
        # same bytes on both sides (first sync of a save copied by hand, or both got it elsewhere): just remember it
        if not d.dry:
            rec.update(remote=s['id'], remote_hash=lh, local=lh, at=time.time())
        return 0, 0
    pull = remote_changed and (not local_changed or ts(s.get('updated_at')) > d.mtime(local))
    if pull:
        data = rm.api('GET', '/saves/%d/content' % s['id'], raw=True)
        if is_flycast_zip(s):
            data = flycast_vmu(data, local_name[:-len('.A1.bin')])
            if data is None:      # an older stream archive without this game's own VMU: the newest .srm instead
                s2 = max(srms, key=lambda x: ts(x.get('updated_at'))) if srms else None
                if s2 is None or s2['id'] == rec.get('remote'):
                    if not d.dry:
                        rec.update(remote=s['id'], remote_hash=s.get('content_hash'))
                    return 0, 0
                s, data = s2, rm.api('GET', '/saves/%d/content' % s2['id'], raw=True)
        dest = local or '%s/%s/%s' % (RA_SAVES, CORE_DIR.get(core, ''), local_name)
        if lb:
            bd = os.path.join(hist, rid, time.strftime('%Y%m%d-%H%M%S'))
            os.makedirs(bd, exist_ok=True)
            open(os.path.join(bd, local_name), 'wb').write(lb)
        d.write(dest.replace('//', '/'), data, 'save from RomM')
        if not d.dry:
            rec.update(remote=s['id'], remote_hash=s.get('content_hash') or hashlib.md5(data).hexdigest(),
                       local=hashlib.md5(data).hexdigest(), at=time.time())
        log(d.name, 'save: took RomM\'s save for %s' % stem)
        return 0, 1
    elif local_changed:
        q = {'rom_id': rid, 'emulator': core, 'autocleanup': 'true', 'autocleanup_limit': 10}
        if conf.get('device_id'):
            q['device_id'] = conf['device_id']
        if remote_changed:
            # both changed and this device's save is newer: keep RomM's copy in history, then replace it
            # (RomM answers 409 to a device that hasn't seen the server's latest copy unless told to overwrite)
            q['overwrite'] = 'true'
            old = rm.api('GET', '/saves/%d/content' % s['id'], raw=True)
            bd = os.path.join(hist, rid, time.strftime('%Y%m%d-%H%M%S'))
            os.makedirs(bd, exist_ok=True)
            open(os.path.join(bd, 'romm-%d-%s' % (s['id'], s.get('file_name') or local_name)), 'wb').write(old)
            log(d.name, 'save: both changed, the %s copy of %s is newer: RomM\'s copy kept in history' % (d.name, stem))
        if not d.dry:
            r = rm.api('POST', '/saves?' + urllib.parse.urlencode(q), form={'saveFile': (stem + '.srm', lb)}, timeout=120)
            if g.get('slug') == 'dc':   # same second as the .srm, which wins the tie above and is what's recorded
                push_flycast_zip(rm, d, conf, rid, stem, local_name[:-len('.A1.bin')], lb, allr)
            rec.update(remote=(r or {}).get('id', rec.get('remote')), remote_hash=(r or {}).get('content_hash') or lh,
                       local=lh, at=time.time())
        log(d.name, 'save: sent the %s save for %s' % (d.name, stem))
        return 1, 0
    return 0, 0


# ---------------- standalone emulators (2026-12-14) ----------------
# adb's shell user can read and write the emulators' own folders under Android/data (apps, even with All files access,
# can't on Android 11+). Same archives as decksync, so the Deck, the stream nodes and this device share one save:
#   Switch (Eden), Wii (Dolphin), PSP (PPSSPP): "<rom> [<emu> <time>].saves.zip", paths relative to the emulator's
#   user folder + .broker-manifest.json; GameCube: RomM's shared Dolphin memory card (GCI files, merged per file).
# Not here: PSX in DuckStation (its memory cards are mode 600, unreadable even for adb), PS2 (no PS2 emulator keeps a
# folder card on Android), 3DS (Azahar keeps its user folder where you pick it; not installed on the tablet yet).
AD = SD + '/Android/data'
EMU_ZIP = {
    'switch': {'emu': 'eden', 'pkg': 'dev.eden.eden_emulator', 'roots': [AD + '/dev.eden.eden_emulator/files'],
               'subtrees': ['nand/user/save', 'nand/system/save/8000000000000010'],
               'always': ['nand/system/save/8000000000000010']},
    'wii': {'emu': 'dolphin', 'pkg': 'org.dolphinemu.dolphinemu', 'roots': [AD + '/org.dolphinemu.dolphinemu/files'],
            'subtrees': ['Wii/title'], 'always': []},
    'psp': {'emu': 'ppsspp', 'pkg': 'org.ppsspp.ppsspp', 'roots': [AD + '/org.ppsspp.ppsspp/files/PSP',
                                                                  AD + '/org.ppsspp.ppssppgold/files/PSP', SD + '/PSP'],
            'subtrees': ['SAVEDATA'], 'always': []},
}
GC_ROOT = AD + '/org.dolphinemu.dolphinemu/files/GC'   # Dolphin's default slot A = GCI folder GC/<region>/Card A
EDEN_USER = 'nand/user/save/0000000000000000/'
ZERO_UUID = '0' * 32


def dev_root(d, info):
    for r in info['roots']:
        if d.sh('[ -d %s ] && echo y' % d.q(r)).strip() == 'y':
            return r
    return None


def dev_tree(d, base):
    """{path relative to base: (size, mtime)} for every file under base (one adb call)."""
    out = {}
    for ln in d.sh('[ -d %s ] && find %s -type f -exec stat -c "%%s %%Y %%n" {} + 2>/dev/null' % (d.q(base), d.q(base)),
                   timeout=300).splitlines():
        p = ln.split(' ', 2)
        if len(p) == 3 and p[2].startswith(base + '/'):
            out[p[2][len(base) + 1:]] = (int(p[0]), int(p[1]))
    return out


def romm_index(rm, d, slugs):
    """RomM rom id per file name for these platforms (decksync index), cached 6 h."""
    f = os.path.join(DATA, d.name, 'romidx.json')
    c = load(f, {})
    if time.time() - c.get('at', 0) < 6 * 3600 and all(s in c.get('plat', {}) for s in slugs):
        return c['plat']
    plats = {p['fs_slug']: p['id'] for p in rm.api('GET', '/platforms') or []}
    out = c.get('plat', {}) if time.time() - c.get('at', 0) < 6 * 3600 else {}
    for slug in slugs:
        names, off = {}, 0
        while slug in plats:
            r = rm.api('GET', '/roms?' + urllib.parse.urlencode({'platform_ids': plats[slug], 'limit': 500, 'offset': off}))
            items = r.get('items', r) if isinstance(r, dict) else r
            for it in items:
                names[it['fs_name']] = it['id']
                names.setdefault(it.get('fs_name_no_ext') or os.path.splitext(it['fs_name'])[0], it['id'])
            off += 500
            if not isinstance(r, dict) or off >= (r.get('total') or 0):
                break
        out[slug] = names
    if not d.dry:
        save_json(f, {'at': time.time(), 'plat': out})
    return out


def device_games(rm, d, st, slugs):
    """Games really on the device (copied by this tool, E-Vault or by hand; placeholders skipped) -> RomM ids."""
    games = {}
    for rid, g in st.get('games', {}).items():
        if g.get('slug') in slugs:
            games[rid] = dict(g)
    idx = romm_index(rm, d, slugs)
    for slug in slugs:
        folder = M['SYSTEMS'].get(slug, slug)
        for ln in d.sh('find %s -mindepth 1 -maxdepth 1 -size +4k 2>/dev/null' % d.q('%s/%s' % (ROMS, folder))).splitlines():
            rel = os.path.basename(ln.strip())
            rid = idx.get(slug, {}).get(rel) or idx.get(slug, {}).get(os.path.splitext(rel)[0])
            if rid:
                games[str(rid)] = {'slug': slug, 'sys': folder, 'rel': rel}
    return games


def backup_dev(d, rid, files):
    if not files:
        return
    bd = os.path.join(DATA, d.name, 'history', str(rid), time.strftime('%Y%m%d-%H%M%S'))
    os.makedirs(bd, exist_ok=True)
    with zipfile.ZipFile(os.path.join(bd, 'local.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)


def eden_profile(d, root):
    """The device's Eden user folder name (the one non-zero folder under nand/user/save/0000000000000000)."""
    ps = [x for x in d.ls(root + '/' + EDEN_USER.rstrip('/')) if re.fullmatch(r'[0-9A-Fa-f]{32}', x) and x != ZERO_UUID]
    return ps[0] if len(ps) == 1 else None


def wii_dirs(d, path):
    """Wii/title/00010000/<game id as hex> from the disc header (ISO/RVZ/WBFS)."""
    off = {'.iso': 0, '.rvz': 0x58, '.wia': 0x58, '.wbfs': 0x200}.get(os.path.splitext(path)[1].lower())
    if off is None:
        return []
    gid = d.sh('dd if=%s bs=1 skip=%d count=4 2>/dev/null' % (d.q(path), off)).strip()
    if not re.fullmatch(r'[A-Z0-9]{4}', gid):
        return []
    return ['Wii/title/00010000/' + gid.encode().hex()]


def title_dirs(d, st, rid, g, slug, root):
    dirs = set(st.get('titles', {}).get(rid, []))
    if slug == 'switch':
        m = re.search(r'\[(0100[0-9A-Fa-f]{12})\]', g['rel'])
        prof = eden_profile(d, root)
        if m and prof:
            tid = m.group(1).upper()
            dirs |= {EDEN_USER + prof + '/' + tid, EDEN_USER + ZERO_UUID + '/' + tid}
    elif slug == 'wii':
        dirs |= set(wii_dirs(d, '%s/%s/%s' % (ROMS, g['sys'], g['rel'])))
    return sorted(dirs)


def learn(st, rid, names, slug):
    dirs = set()
    for n in names:
        p = n.split('/')
        if slug == 'wii' and n.startswith('Wii/title/') and len(p) >= 5:
            dirs.add('/'.join(p[:4]))
        elif slug == 'psp' and n.startswith('SAVEDATA/') and len(p) >= 3:
            dirs.add('/'.join(p[:2]))
    if dirs:
        t = st.setdefault('titles', {})
        t[rid] = sorted(set(t.get(rid, [])) | dirs)


def zip_sync_one(rm, d, st, conf, rid, g, slug, info, root):
    rec = st.setdefault('saves', {}).setdefault(rid, {})
    dirs = title_dirs(d, st, rid, g, slug, root)
    tree = {}
    for t in dirs + info['always']:
        tree.update({t + '/' + k: v for k, v in dev_tree(d, root + '/' + t).items()})
    prof = eden_profile(d, root) if slug == 'switch' else None
    files = {k: d.read(root + '/' + k) for k in sorted(tree)}
    files = {k: v for k, v in files.items() if v is not None}
    game = {k: v for k, v in files.items() if not any(k.startswith(a + '/') for a in info['always'])}
    lh = hashlib.md5(b''.join(k.encode() + b'\0' + hashlib.md5(v).digest() for k, v in sorted(game.items()))).hexdigest() if game else None
    lt = max([tree[k][1] for k in game] or [0])
    rs = [s for s in rm.api('GET', '/saves?rom_id=%s' % rid, timeout=15) or []
          if s.get('emulator') == info['emu'] and s.get('file_name', '').lower().endswith('.zip')]
    s = max(rs, key=lambda x: ts(x.get('updated_at'))) if rs else None
    local_changed = lh is not None and lh != rec.get('local')
    remote_changed = s is not None and s['id'] != rec.get('remote')
    stem = os.path.splitext(g['rel'])[0]
    if remote_changed and (not local_changed or ts(s.get('updated_at')) > lt):
        data = rm.api('GET', '/saves/%d/content' % s['id'], raw=True, timeout=120)
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if not n.endswith('/') and n != '.broker-manifest.json'
                 and any(n.startswith(t + '/') for t in info['subtrees'])]
        out = {}
        for n in names:
            dest = n
            if slug == 'switch':
                if any(n.startswith(a + '/') for a in info['always']):
                    continue        # keep this device's own Eden profile list
                m = re.match(re.escape(EDEN_USER) + r'([0-9A-Fa-f]{32})/(.*)$', n)
                if m and m.group(1) != ZERO_UUID:
                    if not prof:
                        log(d.name, 'save: %s: Eden has no user profile yet (start Eden once), skipped' % stem)
                        return 0, 0
                    st.setdefault('eden', {})['romm_profile'] = m.group(1)
                    dest = EDEN_USER + prof + '/' + m.group(2)
            if '..' in dest.split('/'):
                continue
            out[dest] = z.read(n)
        backup_dev(d, rid, files)
        for dest, b in out.items():
            d.write(root + '/' + dest, b, 'save from RomM')
        learn(st, rid, names, slug)
        newgame = {k: v for k, v in out.items() if not any(k.startswith(a + '/') for a in info['always'])}
        if not d.dry:
            merged = dict(game, **newgame)
            rec.update(remote=s['id'], local=hashlib.md5(b''.join(k.encode() + b'\0' + hashlib.md5(v).digest()
                                                                  for k, v in sorted(merged.items()))).hexdigest(), at=time.time())
        log(d.name, 'save: took RomM\'s %s save for %s (RomM save %d)' % (info['emu'], stem, s['id']))
        return 0, 1
    if local_changed and game:
        up = dict(files)
        if slug == 'switch':
            # name the user folder like the other devices do (RomM's Eden profile) and send their profile list
            canon = st.get('eden', {}).get('romm_profile')
            ref = s
            if not canon or not ref:
                ref = ref or next((x for x in sorted(rm.api('GET', '/saves?limit=200', timeout=30) or [],
                                                     key=lambda x: ts(x.get('updated_at')), reverse=True)
                                   if x.get('emulator') == 'eden' and x.get('file_name', '').endswith('.zip')), None)
            if ref:
                rz = zipfile.ZipFile(io.BytesIO(rm.api('GET', '/saves/%d/content' % ref['id'], raw=True, timeout=120)))
                for n in rz.namelist():
                    m = re.match(re.escape(EDEN_USER) + r'([0-9A-Fa-f]{32})/', n)
                    if m and m.group(1) != ZERO_UUID:
                        canon = m.group(1)
                    if n.startswith(info['always'][0] + '/'):
                        up[n] = rz.read(n)
                if canon:
                    st.setdefault('eden', {})['romm_profile'] = canon
            if canon and prof:
                up = {(EDEN_USER + canon + k[len(EDEN_USER) + 32:] if k.startswith(EDEN_USER + prof + '/') else k): v
                      for k, v in up.items()}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for k in sorted(up):
                z.writestr(k, up[k])
            z.writestr('.broker-manifest.json', json.dumps({
                'version': 1, 'created_at': time.time(),
                'session': {'emulator': info['emu'], 'core': None, 'platform': slug, 'rom_id': int(rid), 'rom': stem,
                            'rom_file': None, 'state_slot': None, 'device': d.name},
                'files': [{'path': k, 'kind': 'save'} for k in sorted(up)]}, indent=2))
        name = '%s [%s %s].saves.zip' % (stem[:150], info['emu'], time.strftime('%Y-%m-%d %H-%M-%S'))
        q = {'rom_id': rid, 'emulator': info['emu'], 'autocleanup': 'true', 'autocleanup_limit': 10}
        if conf.get('device_id'):
            q['device_id'] = conf['device_id']
        if d.dry:
            log(d.name, 'dry-run: would send the %s save for %s (%d files)' % (info['emu'], stem, len(up)))
            return 0, 0
        r = rm.api('POST', '/saves?' + urllib.parse.urlencode(q), form={'saveFile': (name, buf.getvalue())}, timeout=120)
        rec.update(remote=(r or {}).get('id', rec.get('remote')), local=lh, at=time.time())
        log(d.name, 'save: sent the %s %s save for %s (RomM save %s)' % (d.name, info['emu'], stem, (r or {}).get('id')))
        return 1, 0
    if lh and not rec.get('local') and s is None:
        pass
    return 0, 0


def gc_card_sync(rm, d, st, conf):
    """decksync card_sync for Dolphin's GCI folder: per save file, the newer side wins; the device copy is backed up."""
    if not d.installed('org.dolphinemu.dolphinemu'):
        return 'GameCube: Dolphin not installed'
    if d.in_use('org.dolphinemu.dolphinemu'):
        return 'GameCube: Dolphin is open, card left alone'
    cards = [x for x in (rm.api('GET', '/memory-cards?emulator=dolphin') or []) if x.get('slot', 1) == 1]
    card = sorted(cards, key=lambda x: x['id'])[0] if cards else None
    remote, rdates = {}, {}
    if card:
        z = zipfile.ZipFile(io.BytesIO(rm.api('GET', '/memory-cards/%d/content' % card['id'], raw=True, timeout=60)))
        for zi in z.infolist():
            if not zi.is_dir() and zi.filename != '.broker-manifest.json':
                remote[zi.filename] = z.read(zi)
                rdates[zi.filename] = time.mktime(zi.date_time + (0, 0, -1))
    tree = {k: v for k, v in dev_tree(d, GC_ROOT).items() if re.match(r'[^/]+/Card A/[^/]+\.gci$', k)}
    local = {k: d.read(GC_ROOT + '/' + k) for k in tree}
    local = {k: v for k, v in local.items() if v is not None}
    rec = st.setdefault('cards', {}).setdefault('gc', {})
    seen = rec.get('units', {})
    h = lambda b: hashlib.md5(b).hexdigest()
    took = sent = 0
    for u, b in remote.items():
        if not u.endswith('.gci') or (u in local and h(local[u]) == h(b)):
            continue
        if u in local and h(local[u]) != seen.get(u) and tree[u][1] >= rdates.get(u, 0):
            continue                                       # the device's copy changed and is newer: it goes up below
        if u in local:
            backup_dev(d, 'card-gc', {u: local[u]})
        d.write(GC_ROOT + '/' + u, b, 'GameCube save from RomM')
        local[u] = b; took += 1
    if any(remote.get(u) is None or h(remote[u]) != h(b) for u, b in local.items()):
        allf = dict(remote, **local)
        if not d.dry:
            if not card:
                plats = {p['fs_slug']: p['id'] for p in rm.api('GET', '/platforms')}
                card = rm.api('POST', '/memory-cards', body={'name': 'dolphin memory card', 'emulator': 'dolphin',
                                                             'platform_id': plats.get('ngc'), 'is_public': False})
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                for r in sorted(allf):
                    z.writestr(r, allf[r])
            rm.api('POST', '/memory-cards/%d/versions' % card['id'], form={'cardFile': (
                'dolphin memory card [%s %s].card.zip' % (d.name, time.strftime('%Y-%m-%d %H-%M-%S')), buf.getvalue())}, timeout=120)
        sent = sum(1 for u, b in local.items() if remote.get(u) is None or h(remote[u]) != h(b))
    if not d.dry:
        st['cards']['gc'] = {'card_id': card and card['id'], 'units': {u: h(b) for u, b in local.items()}, 'at': time.time()}
    return 'GameCube card: %d save(s) taken, %d sent' % (took, sent)


def emu_save_sync(rm, d, st, conf):
    out = []
    slugs = [s for s, i in EMU_ZIP.items() if d.installed(i['pkg'])]
    games = device_games(rm, d, st, slugs) if slugs else {}
    for slug in slugs:
        info = EMU_ZIP[slug]
        root = dev_root(d, info)
        mine = {rid: g for rid, g in games.items() if g['slug'] == slug}
        if not mine:
            continue
        if not root:
            out.append('%s: no %s folder yet' % (slug, info['emu'])); continue
        if d.in_use(info['pkg']):
            out.append('%s: %s is open, saves left alone' % (slug, info['emu'])); continue
        up = down = 0
        for rid, g in mine.items():
            try:
                u, dn = zip_sync_one(rm, d, st, conf, rid, g, slug, info, root)
                up += u; down += dn
            except Exception as ex:
                log(d.name, 'save: %s %s: %s' % (slug, g['rel'], str(ex)[:200]))
        out.append('%s: %d sent, %d taken' % (slug, up, down))
    try:
        out.append(gc_card_sync(rm, d, st, conf))
    except Exception as ex:
        out.append('GameCube card: %s' % str(ex)[:200])
    return '; '.join(out) or 'no standalone emulator saves'


CANVAS_COMMIT = 'c615aa94313646199f1b0e6c5478b7fe6839e8c4'      # same as E-Mirror's ViviEsdeTheme
GIF_OK = bytes.fromhex('47494638396101000100800000000000ffffff21f90401640000002c000000000100010000020144003b')


def theme(d, st):
    """The Deck's look (kit theme()): Canvas + E-FLIX splash + settings (first time only, your choice stays)."""
    out = []
    tdir = ESDE + '/themes/canvas-es-de'
    if (d.read(tdir + '/.vivi-commit') or b'').decode().strip() != CANVAS_COMMIT:
        cache = os.path.join(DATA, 'canvas-%s.zip' % CANVAS_COMMIT[:12])
        if not os.path.exists(cache):
            log(d.name, 'downloading Canvas from GitHub (about 155 MB)')
            os.makedirs(DATA, exist_ok=True)
            urllib.request.urlretrieve('https://codeload.github.com/Siddy212/canvas-es-de/zip/' + CANVAS_COMMIT, cache + '.part')
            os.replace(cache + '.part', cache)
        with tempfile.TemporaryDirectory(prefix='canvas-') as tmp:
            try:
                z = zipfile.ZipFile(cache)
            except zipfile.BadZipFile:
                os.unlink(cache)                       # broken download: fetch it again next run
                raise
            with z:
                root = os.path.realpath(tmp) + os.sep
                if any(not os.path.realpath(os.path.join(tmp, n)).startswith(root) for n in z.namelist()):
                    raise RuntimeError('bad zip entry')
                z.extractall(tmp)
            top = [os.path.join(tmp, x) for x in os.listdir(tmp)][0]
            ad = os.path.join(top, 'wallpapers', 'animated')
            os.makedirs(ad, exist_ok=True)
            for n in set(re.findall(r'wallpapers/animated/([\w-]+)<', open(os.path.join(top, 'colors.xml')).read())):
                open(os.path.join(ad, n + '.gif'), 'wb').write(GIF_OK)    # 1 s delay; 0 ms hangs ES-DE (kit note)
            open(os.path.join(top, '.vivi-commit'), 'w').write(CANVAS_COMMIT)
            if not d.dry:
                d.sh('rm -rf %s' % d.q(ESDE + '/themes/.canvas-new'))
            d.push_path(top, ESDE + '/themes/.canvas-new')
            if not d.dry:
                d.sh('mkdir -p %s/themes/.canvas-new/wallpapers/animated; for f in %s/wallpapers/animated/*; do [ -f "$f" ] && '
                     '! cmp -s "$f" %s/themes/.canvas-new/wallpapers/animated/"$(basename "$f")" && cp -n "$f" %s/themes/.canvas-new/'
                     'wallpapers/animated/ ; done 2>/dev/null; rm -rf %s; mv %s/themes/.canvas-new %s' % (
                         ESDE, d.q(tdir), ESDE, ESDE, d.q(tdir), ESDE, d.q(tdir)))
        out.append('Canvas installed')
    else:
        out.append('Canvas there')
    splash = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'branding', 'splash.svg'), 'rb').read()
    sp = ESDE + '/resources/graphics/splash.svg'
    cur = d.read(sp)
    if cur != splash:
        if cur and not d.exists(sp + '.bak-eflix'):
            d.write(sp + '.bak-eflix', cur)
        d.write(sp, splash, 'E-FLIX splash'); out.append('E-FLIX splash set')
    sf = ESDE + '/settings/es_settings.xml'
    x = (d.read(sf) or b'').decode('utf-8', 'replace')
    m = re.search(r'<string name="Theme" value="([^"]*)" />', x)
    curt = m.group(1) if m else ''
    if not x:
        out.append('ES-DE settings missing (start ES-DE once)')
    elif d.running('org.es_de.frontend'):
        out.append('ES-DE is open: theme settings next time')
    elif curt != 'canvas-es-de' and (st.get('theme_set') or curt not in ('', 'linear-es-de', 'slate-es-de')):
        out.append('your theme (%s) stays' % curt)
    else:
        want = [('SplashScreenProgressBarColor', '22E6F0')]
        if curt != 'canvas-es-de':
            want += [('Theme', 'canvas-es-de'), ('ThemeSet', 'canvas-es-de'), ('ThemeColorScheme', 'dark-capsule'),
                     ('ThemeVariant', 'carousel-carousel'), ('ThemeAspectRatio', 'automatic'), ('ThemeFontSize', 'medium')]
        y = x
        for k, v in want:
            tag = '<string name="%s" value="%s" />' % (k, v)
            pat = r'<string name="%s" value="[^"]*" />' % k
            y = re.sub(pat, tag, y) if re.search(pat, y) else y.replace('</config>', tag + '\n</config>') if '</config>' in y else y.rstrip() + '\n' + tag + '\n'
        if y != x:
            if not d.exists(sf + '.bak-eflix-theme'):
                d.write(sf + '.bak-eflix-theme', x.encode())
            d.write(sf, y.encode(), 'theme settings')
            st['theme_set'] = time.strftime('%F')
            out.append('Canvas chosen (restart ES-DE)')
    return ', '.join(out)


def touch(d, st):
    """ES-DE's touch overlay (virtual buttons, ES-DE ANDROID.md): kept on and faded after 4 s instead of the default 6,
    only while it still has the default and this tool never set it. A tap brings it back; controllers are unaffected."""
    sf = ESDE + '/settings/es_settings.xml'
    x = (d.read(sf) or b'').decode('utf-8', 'replace')
    if not x:
        return 'ES-DE settings missing'
    if d.running('org.es_de.frontend'):
        return 'ES-DE is open: touch settings next time'
    y = x
    put = lambda s, tag: s.replace('</config>', tag + '\n</config>') if '</config>' in s else s.rstrip() + '\n' + tag + '\n'
    if 'name="InputTouchOverlay"' not in y:
        y = put(y, '<bool name="InputTouchOverlay" value="true" />')
    if not st.get('touch_set'):
        if 'name="InputTouchOverlayFadeTime"' not in y:
            y = put(y, '<int name="InputTouchOverlayFadeTime" value="4" />')
        else:
            y = re.sub(r'<int name="InputTouchOverlayFadeTime" value="6" />', '<int name="InputTouchOverlayFadeTime" value="4" />', y)
        st['touch_set'] = time.strftime('%F')
    if y == x:
        return 'touch overlay as it was'
    if not d.exists(sf + '.bak-eflix-touch'):
        d.write(sf + '.bak-eflix-touch', x.encode())
    d.write(sf, y.encode(), 'touch overlay')
    return 'touch overlay on, fades after 4 s'


def run(a):
    conf = load(os.path.join(CONF_DIR, a.device + '.json'), None)
    if not conf:
        sys.exit('not paired: run pair first')
    serial = a.serial or conf.get('serial')
    d = Dev(a.device, serial, a.dry_run)
    if 'device' not in d.run('get-state').stdout.decode():
        sys.exit('adb can\'t reach %s (%s): turn on Wireless debugging / connect it first' % (a.device, serial))
    rm = Romm(conf, a.device)
    global ROMS
    ROMS = d.roms()                       # E-Vault may have moved ES-DE's ROM folder to the SD card
    if ROMS != SD + '/ROMs':
        log(a.device, 'ES-DE\'s ROM folder is %s' % ROMS)
    stf = os.path.join(DATA, a.device, 'state.json')
    st = load(stf, {})
    if not d.installed('org.es_de.frontend'):
        log(a.device, 'ES-DE is not installed on the device')
    elif not d.exists(ESDE + '/settings/es_settings.xml'):
        log(a.device, 'ES-DE hasn\'t had its first start yet (pick ES-DE + ROMs folders in it), lists skipped')
    plats = rm.api('GET', '/platforms') or []
    by_id = {p['id']: p for p in plats}
    placed = []
    for rid in want_games(rm, a.device, a.game or [], a.collection):
        try:
            rom = rm.api('GET', '/roms/%d' % rid)
            rom['platform_fs_slug'] = (by_id.get(rom.get('platform_id')) or {}).get('fs_slug') or rom.get('platform_slug')
            r = copy_game(rm, d, a, rom, st)
            if r:
                placed.append((r[0], r[1], rom))
        except Exception as ex:
            log(a.device, 'game %s: %s' % (rid, str(ex)[:200]))
        if not a.dry_run:
            save_json(stf, st)
    if a.theme:
        try:
            log(a.device, 'theme: ' + theme(d, st))
        except Exception as ex:
            log(a.device, 'theme: %s' % str(ex)[:200])
    try:
        log(a.device, 'touch: ' + touch(d, st))
    except Exception as ex:
        log(a.device, 'touch: %s' % str(ex)[:200])
    try:
        log(a.device, retroarch(d, st))
    except Exception as ex:
        log(a.device, 'RetroArch: %s' % str(ex)[:200])
    try:
        log(a.device, bios(rm, d, plats))
    except Exception as ex:
        log(a.device, 'BIOS: %s' % str(ex)[:200])
    try:
        log(a.device, save_sync(rm, d, st, conf))
    except Exception as ex:
        log(a.device, 'saves: %s' % str(ex)[:200])
    try:
        log(a.device, 'emulator saves: ' + emu_save_sync(rm, d, st, conf))
    except Exception as ex:
        log(a.device, 'emulator saves: %s' % str(ex)[:200])
    if d.exists(ESDE + '/settings/es_settings.xml'):
        if d.running('org.es_de.frontend'):
            log(a.device, 'ES-DE is open: its lists update on the next run (close ES-DE first)')
        else:
            lines = {}
            when = lambda t: time.strftime('%b %-d, %Y %-I:%M %p', time.localtime(t))
            per = {}
            for folder, rel, rom in placed:
                rec = st.get('saves', {}).get(str(rom['id'])) or {}
                per.setdefault(folder, {})[rel] = {
                    'name': rom.get('name') or rel, 'desc': rom.get('summary') or '', 'meta': meta_tags(rom),
                    'save': ('Save backed up to E-Flix Games · %s' % when(rec['at'])) if rec.get('remote') and rec.get('at') else ''}
                media(rm, d, folder, rel, rom)
                lines.setdefault('%ROMPATH%/' + folder + '/' + rel, 1)
            for folder, games in per.items():
                gp = '%s/gamelists/%s/gamelist.xml' % (ESDE, folder)
                old = d.read(gp)
                new, n = gamelist_merge(old.decode('utf-8', 'replace') if old else '', games)
                if n:
                    if old and not d.exists(gp + '.bak-eflix'):
                        d.write(gp + '.bak-eflix', old)
                    d.write(gp, new.encode(), 'list %s' % folder)
            coll = 'On this %s' % a.device.title()
            cf = '%s/collections/custom-%s.cfg' % (ESDE, coll)
            cur = (d.read(cf) or b'').decode('utf-8', 'replace').split('\n')
            allc = sorted(set(x for x in cur if x.strip()) | set(lines), key=str.lower)
            d.write(cf, ''.join(x + '\n' for x in allc).encode(), 'collection')
            sp = ESDE + '/settings/es_settings.xml'
            x = (d.read(sp) or b'').decode('utf-8', 'replace')
            y = coll_setting(x, coll)
            if y is not None:
                if not d.exists(sp + '.bak-eflix'):
                    d.write(sp + '.bak-eflix', x.encode())
                d.write(sp, y.encode(), 'ES-DE collection setting')
    if not a.dry_run:
        st['last_run'] = time.strftime('%F %T')
        save_json(stf, st)
    log(a.device, 'done: %d game(s) on the device from RomM' % len(st.get('games', {})))


def status(a):
    conf = load(os.path.join(CONF_DIR, a.device + '.json'), {})
    serial = a.serial or conf.get('serial')
    print('paired:', bool(conf) and os.path.exists(os.path.join(SECRETS, a.device + '.token')))
    st = load(os.path.join(DATA, a.device, 'state.json'), {})
    print('games copied by this tool:', len(st.get('games', {})), '| last run:', st.get('last_run', 'never'))
    if serial:
        d = Dev(a.device, serial, True)
        if 'device' in d.run('get-state').stdout.decode():
            for pkg in ('org.es_de.frontend', RA_PKG):
                print('%s installed: %s' % (pkg, d.installed(pkg)))
            print('ES-DE first start done:', d.exists(ESDE + '/settings/es_settings.xml'))
            print('ES-DE ROM folder:', d.roms())
            print('free space:', gb(d.free()))
        else:
            print('device not reachable over adb')
    print('kit maps:', len(M['SYSTEMS']), 'systems,', len(M['BIOS_NAMES']), 'BIOS checksums,', len(M['SAVE_CORE']), 'save systems')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('pair'); p.add_argument('--device', required=True); p.add_argument('--serial', required=True)
    p.add_argument('--romm', required=True, help='RomM address, e.g. https://games.example.com/api'); p.add_argument('--web')
    r = sp.add_parser('run'); r.add_argument('--device', required=True); r.add_argument('--serial')
    r.add_argument('--game', type=int, action='append'); r.add_argument('--big-ok', action='store_true')
    r.add_argument('--dry-run', action='store_true')
    r.add_argument('--collection', help='RomM collection to copy (default "My <Device>"), e.g. "My Deck" = same games as the Deck')
    r.add_argument('--theme', action='store_true', help="the Steam Deck's look: Canvas theme + E-FLIX splash")
    s = sp.add_parser('status'); s.add_argument('--device', required=True); s.add_argument('--serial')
    a = ap.parse_args()
    {'pair': pair, 'run': run, 'status': status}[a.cmd](a)


if __name__ == '__main__':
    main()
