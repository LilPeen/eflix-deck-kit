#!/usr/bin/env python3
"""decksync: keep Steam Deck (EmuDeck) game saves in step with RomM (E-Flix).

Same saves on every device: the TV (tvsync), the browser player and the Windows/WSL stream nodes all keep their
saves in RomM. This does the same for the Deck, in the formats those devices already use:
  * RetroArch-style systems: a bare battery save (.srm), tagged with the core name (what the browser/TV read).
  * Standalone emulators (eden, Cemu, RPCS3, PPSSPP): a "<rom> [<emu> <time>].saves.zip" archive laid out like the
    stream broker's (paths relative to the emulator's user folder + .broker-manifest.json), so a node restores it as-is.

Hooks: EmuDeck launchers call `decksync pre "$@"` before the emulator starts and `decksync post "$@"` after it exits.
A systemd user timer runs `decksync sync` every 15 min to catch up after offline play.
Rules per game: only one side changed -> copy it over; both changed -> newest wins, the losing local copy goes to
history/ (RomM keeps its own history), nothing is ever deleted. Offline -> pre is skipped fast, post is queued.
Commands: pair | index | pre ARGS | post ARGS | sync | status
"""
import hashlib, io, json, os, re, socket, sys, time, uuid, zipfile, urllib.request, urllib.parse, urllib.error, shutil
from datetime import datetime, timezone

def _conf():
    # ~/.config/eflix/decksync.conf  KEY=VALUE lines (2026-12-01): ROMM_URL, LAN_ROMM_URL, WEB_URL, LIBRARY, ALLOW_AWAY
    c = {}
    try:
        for line in open(os.path.expanduser('~/.config/eflix/decksync.conf')):
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1); c[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return c


ECONF = _conf()
ROMM = ECONF.get('ROMM_URL', '').rstrip('/')   # set by the kit (or by hand) in ~/.config/eflix/decksync.conf
WEB = ECONF.get('WEB_URL', ROMM[:-4] if ROMM.endswith('/api') else ROMM).rstrip('/')   # where people approve the pairing code
UA = {'User-Agent': 'eflix-decksync/1.0'}
DEVICE_TAG = ECONF.get('DEVICE_TAG', 'steamdeck')     # who made an archive (broker manifest 'device')
HOME = os.path.expanduser('~')
D = os.path.join(HOME, '.local/share/eflix/decksync-data')
# Per-machine paths (2026-12-14): <D>/paths.json, every key optional, absent on the Deck. Used by GLaDOS's EmuDeck for
# Windows, synced from WSL: {"emulation": "/mnt/d/Emulation", "ra_saves": ..., "dolphin": ..., "ppsspp_psp": ...,
# "azahar_sdmc": ..., "cemu_mlc": ..., "rpcs3_hdd0": ..., "eden": ..., "systems": ["snes", ...] (only these folders),
# "catchup": ["switch"] (archive systems fully re-checked every sync run, see sync()),
# "index_from_api": true (rom folders are links WSL can't follow: index RomM's file names instead of listing them),
# "rom_prefixes": {"D:\\Emulation\\esde-roms\\": "/mnt/d/Emulation/roms/"} (Windows paths the hooks get)}
try:
    PATHS = json.load(open(os.path.join(D, 'paths.json')))
except (OSError, ValueError):
    PATHS = {}
TOKEN = os.path.join(D, '.romm-token')
STATE = os.path.join(D, 'state.json')
TITLES = os.path.join(D, 'titles.json')   # learned save folders per game (own file: state.json is rewritten often)
HIST = os.path.join(D, 'history')
LOG = os.path.join(D, 'decksync.log')
SCOPES = ['roms.read', 'platforms.read', 'assets.read', 'assets.write', 'devices.read', 'devices.write',
          'collections.read', 'collections.write', 'me.read']   # collections.write: makes the 'My Deck' collection


def emudeck_path(key, default):
    try:
        for line in open(os.path.join(HOME, '.config/EmuDeck/settings.sh')):
            m = re.match(r'%s=(.*)$' % key, line.strip())
            if m:
                return m.group(1).replace('"', '')
    except OSError:
        pass
    return default


EMU = PATHS.get('emulation') or emudeck_path('emulationPath', '/run/media/deck/sdcard/Emulation')
ROMS = os.path.join(EMU, 'roms')
SAVES = os.path.join(EMU, 'saves')

# EmuDeck rom folder -> RomM platform slug, mode, details.
#   ra:   RetroArch battery save <stem>.srm in saves/retroarch/saves; push tag = core the browser/TV use
#   raw:  standalone emulator battery save (same bytes as .srm): local pattern, push as .srm with the core tag
#   zip:  broker-style archive: emulator tag, local user root, subtrees, per-title filter
def ra_savedir():
    try:
        for line in open(os.path.join(HOME, '.var/app/org.libretro.RetroArch/config/retroarch/retroarch.cfg')):
            m = re.match(r'savefile_directory\s*=\s*"(.*)"', line.strip())
            if m:
                return os.path.expanduser(m.group(1))
    except OSError:
        pass
    return os.path.join(HOME, '.var/app/org.libretro.RetroArch/config/retroarch/saves')


RA_SRM = os.path.join(PATHS.get('ra_saves') or ra_savedir(), '{stem}.srm')
def _eden_root():
    """Eden's data root: EmuDeck points nand at Emulation/storage/eden on the SD (qt-config.ini), else ~/.local/share/eden."""
    if PATHS.get('eden'):
        return PATHS['eden']
    try:
        for ln in open(os.path.join(HOME, '.config/eden/qt-config.ini')):
            if ln.startswith('nand_directory='):
                d = ln.split('=', 1)[1].strip().rstrip('/')
                if d.endswith('/nand'):
                    return d[:-5]
    except OSError:
        pass
    return os.path.join(HOME, '.local/share/eden')


P = {
    'nes': ('nes', 'ra', {'core': 'fceumm'}), 'famicom': ('famicom', 'ra', {'core': 'fceumm'}),
    'snes': ('snes', 'ra', {'core': 'snes9x'}), 'sfc': ('sfam', 'ra', {'core': 'snes9x'}),
    'gb': ('gb', 'ra', {'core': 'gambatte'}), 'gbc': ('gbc', 'ra', {'core': 'gambatte'}),
    'gba': ('gba', 'ra', {'core': 'mgba'}),
    'genesis': ('genesis', 'ra', {'core': 'genesis_plus_gx'}), 'megadrive': ('genesis', 'ra', {'core': 'genesis_plus_gx'}),
    'mastersystem': ('sms', 'ra', {'core': 'genesis_plus_gx'}), 'gamegear': ('gamegear', 'ra', {'core': 'genesis_plus_gx'}),
    'segacd': ('segacd', 'ra', {'core': 'genesis_plus_gx'}), 'sega32x': ('sega32', 'ra', {'core': 'picodrive'}),
    'n64': ('n64', 'ra', {'core': 'mupen64plus_next'}),
    'pcengine': ('tg16', 'ra', {'core': 'mednafen_pce'}), 'atari2600': ('atari2600', 'ra', {'core': 'stella2014'}),
    'ngp': ('neo-geo-pocket', 'ra', {'core': 'mednafen_ngp'}), 'ngpc': ('neo-geo-pocket-color', 'ra', {'core': 'mednafen_ngp'}),
    'wonderswan': ('wonderswan', 'ra', {'core': 'mednafen_wswan'}),
    'wonderswancolor': ('wonderswan-color', 'ra', {'core': 'mednafen_wswan'}),
    'msx': ('msx', 'ra', {'core': 'bluemsx'}), 'msx2': ('msx2', 'ra', {'core': 'bluemsx'}),
    'nds': ('nds', 'raw', {'core': 'melonds', 'local': os.path.join(SAVES, 'melonds/saves/{stem}.sav')}),
    'psx': ('psx', 'raw', {'core': 'pcsx_rearmed', 'local': os.path.join(SAVES, 'duckstation/saves/{stem}_1.mcd')}),
    # Dreamcast (RetroArch Flycast, per-game VMU A1 = reicast_per_content_vmus "VMU A1"; 2026-12-01)
    'dreamcast': ('dc', 'raw', {'core': 'flycast', 'local': os.path.join(SAVES, 'retroarch/saves/{stem}.A1.bin')}),
    'switch': ('switch', 'zip', {'emu': 'eden', 'root': _eden_root(),
                                 'subtrees': ['nand/user/save', 'nand/system/save/8000000000000010'],
                                 'always': ['nand/system/save/8000000000000010'], 'title': 'switch'}),
    'wiiu': ('wiiu', 'zip', {'emu': 'cemu', 'root': PATHS.get('cemu_mlc') or os.path.join(ROMS, 'wiiu/mlc01'), 'subtrees': ['usr/save'], 'title': 'mtime'}),
    'ps3': ('ps3', 'zip', {'emu': 'rpcs3', 'root': PATHS.get('rpcs3_hdd0') or os.path.join(EMU, 'storage/rpcs3/dev_hdd0'), 'subtrees': ['home/00000001/savedata'], 'title': 'mtime'}),
    'psp': ('psp', 'zip', {'emu': 'ppsspp', 'root': PATHS.get('ppsspp_psp') or os.path.join(HOME, '.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP'),
                           'subtrees': ['SAVEDATA'], 'title': 'mtime'}),
}
def _azahar_sdmc():
    # Azahar (3DS) keeps game saves on its virtual SD card; EmuDeck moves it to Emulation/storage
    if PATHS.get('azahar_sdmc'):
        return PATHS['azahar_sdmc']
    for ini in ('.config/azahar-emu/qt-config.ini', '.config/citra-emu/qt-config.ini', '.config/lime3ds-emu/qt-config.ini'):
        try:
            for line in open(os.path.join(HOME, ini)):
                if line.startswith('sdmc_directory='):
                    return line.split('=', 1)[1].strip().rstrip('/')
        except OSError:
            pass
    return os.path.join(EMU, 'storage/azahar/sdmc')


# 3DS: per game = its title save folder + its extdata folder (2026-12-02)
P['n3ds'] = ('3ds', 'zip', {'emu': 'azahar', 'root': _azahar_sdmc(), 'subtrees': ['Nintendo 3DS'], 'title': 'mtime'})
DOLPHIN = PATHS.get('dolphin') or os.path.join(HOME, '.var/app/org.DolphinEmu.dolphin-emu/data/dolphin-emu')
P['wii'] = ('wii', 'zip', {'emu': 'dolphin', 'root': DOLPHIN, 'subtrees': ['Wii/title'], 'title': 'mtime'})
P['gc'] = ('ngc', 'card', {'card': 'gc'})
P['ps2'] = ('ps2', 'card', {'card': 'ps2'})
# Whole memory cards (RomM /api/memory-cards), merged per game: a GameCube GCI file / a PS2 folder-card save folder.
CARDS = {'gc': {'emu': 'dolphin', 'platform': 'ngc', 'root': os.path.join(DOLPHIN, 'GC'), 'unit': 'file'},
         'ps2': {'emu': 'pcsx2', 'platform': 'ps2', 'root': os.path.join(SAVES, 'pcsx2/saves/Mcd001.ps2'), 'unit': 'top'}}
if PATHS.get('systems'):      # this machine syncs only these systems (e.g. GLaDOS: Switch runs Ryujinx, not Eden)
    P = {k: v for k, v in P.items() if k in PATHS['systems']}
    CARDS = {k: v for k, v in CARDS.items() if k in PATHS['systems']}
CONF = os.path.join(D, 'roots.json')   # per-machine overrides, e.g. {"wiiu": "/run/media/.../mlc01"}


def log(msg):
    line = '%s %s' % (time.strftime('%F %T'), msg)
    print(line, flush=True)
    try:
        with open(LOG, 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass


def load(p, default):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return default


def save_json(p, data):
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(tmp, p)


def md5(b):
    return hashlib.md5(b).hexdigest()


def online(timeout=2.0):
    try:
        if not ROMM:
            return False
        u = urllib.parse.urlsplit(ROMM)
        socket.create_connection((u.hostname, u.port or (443 if u.scheme == 'https' else 80)), timeout=timeout).close()
        return True
    except OSError:
        return False


def api(method, path, body=None, form=None, raw=False, timeout=60):
    h = dict(UA, Authorization='Bearer ' + open(TOKEN).read().strip())
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h['Content-Type'] = 'application/json'
    if form is not None:
        b = uuid.uuid4().hex
        parts = [('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: application/octet-stream'
                  '\r\n\r\n' % (b, n, fn)).encode() + c + b'\r\n' for n, (fn, c) in form.items()]
        data = b''.join(parts) + ('--%s--\r\n' % b).encode()
        h['Content-Type'] = 'multipart/form-data; boundary=' + b
    r = urllib.request.urlopen(urllib.request.Request(ROMM + path, data=data, method=method, headers=h), timeout=timeout)
    out = r.read()
    return out if raw else (json.loads(out) if out else None)


def ts(s):
    """RomM updated_at -> epoch (naive times are UTC)."""
    try:
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, AttributeError, TypeError):
        return 0.0


# ---------------- pairing / index ----------------
def pair():
    os.makedirs(D, exist_ok=True)
    req = urllib.request.Request(ROMM + '/auth/device/init', method='POST', headers=dict(UA, **{'Content-Type': 'application/json'}),
                                 data=json.dumps({'client_device_identifier': 'decksync-' + socket.gethostname(),
                                                  'name': ECONF.get('DEVICE_NAME', 'Steam Deck'), 'client': 'eflix-decksync',
                                                  'platform': ECONF.get('DEVICE_PLATFORM', 'SteamOS'),
                                                  'client_version': '1.0', 'requested_scopes': SCOPES}).encode())
    d = json.load(urllib.request.urlopen(req, timeout=30))
    print('CODE %s  approve at %s%s (expires in %d min)' %
          (d['user_code'], WEB, d['verification_path_complete'], d['expires_in'] // 60), flush=True)
    end = time.time() + d['expires_in']
    while time.time() < end:
        time.sleep(max(5, d.get('interval', 5)))
        try:
            t = json.load(urllib.request.urlopen(urllib.request.Request(
                ROMM + '/auth/device/token', method='POST', headers=dict(UA, **{'Content-Type': 'application/json'}),
                data=json.dumps({'device_code': d['device_code']}).encode()), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code in (400, 428, 429):
                continue
            raise
        tok = t.get('access_token') or t.get('token') or t.get('raw_token')
        if not tok:
            continue
        fd = os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, tok.encode()); os.close(fd)
        st = load(STATE, {})
        st['device_id'] = t.get('device_id') or (t.get('device') or {}).get('id')
        save_json(STATE, st)
        print('PAIRED device_id=%s' % st['device_id'])
        return
    print('EXPIRED: code not approved in time')


def index():
    """Map local rom files to RomM rom ids by platform + file name."""
    st = load(STATE, {})
    plats = {p['fs_slug']: p['id'] for p in api('GET', '/platforms')}
    idx = {}
    for folder, (slug, _, _) in P.items():
        d = os.path.join(ROMS, folder)
        if slug not in plats or not (PATHS.get('index_from_api') or os.path.isdir(d)):
            continue
        names = {}
        off = 0
        while True:
            r = api('GET', '/roms?' + urllib.parse.urlencode({'platform_ids': plats[slug], 'limit': 500, 'offset': off}))
            items = r.get('items', r) if isinstance(r, dict) else r
            for it in items:
                names[it['fs_name']] = it['id']
                names[it.get('fs_name_no_ext') or os.path.splitext(it['fs_name'])[0]] = it['id']
            if not isinstance(r, dict) or off + 500 >= (r.get('total') or 0):
                break
            off += 500
        if PATHS.get('index_from_api'):     # the folder IS RomM's library (links): every RomM file name is a local game
            real = lambda f: (lambda x: bool(x) and len(x) <= 6 and ' ' not in x)(os.path.splitext(f)[1])
            stems = {os.path.splitext(f)[0] for f in names if real(f)}
            for f, rid in names.items():
                if real(f) or f not in stems:   # files and game folders, not the extension-less copy of a file name
                    idx[os.path.join(d, f)] = rid
            continue
        for f in os.listdir(d):
            rid = names.get(f) or names.get(os.path.splitext(f)[0])
            if rid:
                idx[os.path.join(d, f)] = rid
    st['index'] = idx
    st['indexed_at'] = time.strftime('%F %T'); st['indexed_epoch'] = time.time()
    save_json(STATE, st)
    log('index: %d games matched to RomM' % len(idx))


def find_rom(args):
    """The rom path a launcher was given (first existing file/dir under the roms folder)."""
    real_roms = os.path.realpath(ROMS)
    for a in args:
        for pre, to in (PATHS.get('rom_prefixes') or {}).items():   # Windows launcher path (\\ or /) -> this machine's
            w, pre = (a or '').replace('\\', '/'), pre.replace('\\', '/')
            if a and w.lower().startswith(pre.lower()):
                a = os.path.join(to, w[len(pre):])
        if a and PATHS.get('index_from_api') and os.path.normpath(a).startswith(ROMS + os.sep):
            return os.path.normpath(a)       # links WSL can't follow: trust the path, the index knows the game
        if not a or not os.path.exists(a):
            continue
        r = os.path.realpath(a)
        if r.startswith(real_roms + os.sep):
            return os.path.join(ROMS, os.path.relpath(r, real_roms))
    return None


def rom_entry(st, path):
    idx = st.get('index', {})
    rid = idx.get(path)
    if rid is None:
        # rom inside a game folder (e.g. switch/<game>/<file>): walk up to the indexed top-level entry
        p = path
        while p.startswith(ROMS) and p != ROMS:
            if p in idx:
                rid = idx[p]; break
            p = os.path.dirname(p)
    folder = os.path.relpath(path, ROMS).split(os.sep)[0]
    if rid is None or folder not in P:
        return None
    top = os.path.join(ROMS, folder, os.path.relpath(path, ROMS).split(os.sep)[1])
    return {'rid': rid, 'folder': folder, 'stem': os.path.splitext(os.path.basename(top))[0], 'path': path}


# ---------------- local save sets ----------------
DCSER = os.path.join(D, 'dcserial.json')


def dc_serial(path):
    """Flycast (per-game VMUs) names the VMU after the disc's product number (IP.BIN 0x40), e.g. MK-51058.A1.bin."""
    cache = load(DCSER, {})
    if path in cache:
        return cache[path]
    p = path
    try:
        if p.lower().endswith('.m3u'):
            first = [l.strip() for l in open(p, errors='replace') if l.strip() and not l.startswith('#')]
            p = os.path.join(os.path.dirname(p), first[0]) if first else p
        if p.lower().endswith('.gdi'):
            rows = [l.split() for l in open(p, errors='replace')][1:]
            t3 = [r for r in rows if len(r) >= 5 and r[0] == '3']
            p = os.path.join(os.path.dirname(p), t3[0][4].strip('"')) if t3 else p
        if os.path.getsize(p) < 1 << 20:
            return None            # placeholder, not downloaded yet
        ser, tail = None, b''
        with open(p, 'rb') as fh:
            while ser is None:
                b = fh.read(8 << 20)
                if not b:
                    break
                buf = tail + b
                i = buf.find(b'SEGA SEGAKATANA ')
                if i >= 0 and len(buf) >= i + 0x4A:
                    ser = buf[i + 0x40:i + 0x4A].decode('ascii', 'ignore').strip() or None
                    break
                tail = buf[i:] if i >= 0 else buf[-64:]
    except (OSError, IndexError):
        return None
    if ser:
        cache[path] = ser
        save_json(DCSER, cache)
    return ser


def raw_path(e, info):
    if e['folder'] == 'dreamcast':
        ser = dc_serial(e['path'])
        if ser:
            return os.path.join(os.path.dirname(info['local']), ser + '.A1.bin')
    stem = e['stem']
    if e['folder'] == 'nds' and e['path'].lower().endswith('.zip'):
        # melonDS names the save after the .nds inside the zip ("0121 - Castlevania ... .sav")
        try:
            inner = [n for n in zipfile.ZipFile(e['path']).namelist() if n.lower().endswith('.nds')]
            if inner:
                stem = os.path.splitext(os.path.basename(inner[0]))[0]
        except (OSError, zipfile.BadZipFile):
            pass
    return info['local'].format(stem=stem)


def zip_root(folder, info):
    over = load(CONF, {})
    return over.get(folder) or info.get('root')


def local_files(e):
    """{relative or absolute path: bytes} of this game's current local save."""
    slug, mode, info = P[e['folder']]
    if mode in ('ra', 'raw'):
        p = (RA_SRM.format(stem=e['stem']) if mode == 'ra' else raw_path(e, info))
        return {p: open(p, 'rb').read()} if os.path.isfile(p) else {}
    root = zip_root(e['folder'], info)
    if not root or not os.path.isdir(root):
        return {}
    dirs = list(titles().get(str(e['rid'])) or [])  # learned title save dirs (relative to root)
    if info['title'] == 'switch':
        # 2026-12-14: also the title id in the file name ("Game [0100...000][v..].nsp") -> nand/user/save/0/<profile>/<id>,
        # so saves made outside the hooks (LaunchBox, Steam, the catch-up below) are found without a learned folder
        m = re.search(r'\[(01[0-9A-Fa-f]{14})\]', e['stem'])
        ub = os.path.join(root, 'nand/user/save/0000000000000000')
        if m and os.path.isdir(ub):
            for prof in sorted(os.listdir(ub)):
                for tid in (m.group(1).upper(), m.group(1).lower()):
                    rel = 'nand/user/save/0000000000000000/%s/%s' % (prof, tid)
                    if os.path.isdir(os.path.join(root, rel)) and rel not in dirs:
                        dirs.append(rel)
    out = {}
    if dirs:
        for rel in dirs + info.get('always', []):
            base = os.path.join(root, rel)
            for dp, _, fs in os.walk(base):
                for f in fs:
                    fp = os.path.join(dp, f)
                    out[os.path.relpath(fp, root)] = open(fp, 'rb').read()
    return out


def set_hash(files):
    h = hashlib.md5()
    for k in sorted(files):
        h.update(k.encode() + b'\0' + hashlib.md5(files[k]).digest())
    return h.hexdigest() if files else None


def learn_titles(e, files_rel):
    """Remember which save dirs belong to this game, from archive member paths."""
    slug, mode, info = P[e['folder']]
    dirs = set()
    for rel in files_rel:
        parts = rel.split('/')
        if info['title'] == 'switch' and rel.startswith('nand/user/save/') and len(parts) >= 6:
            dirs.add('/'.join(parts[:6]))          # nand/user/save/<0>/<profile>/<titleid>
        elif rel.startswith('usr/save/') and len(parts) >= 4:
            dirs.add('/'.join(parts[:4]))          # usr/save/<high>/<low>
        elif rel.startswith('Wii/title/') and len(parts) >= 5:
            dirs.add('/'.join(parts[:4]))          # Wii/title/<type>/<game id>
        elif rel.startswith('Nintendo 3DS/') and len(parts) >= 8 and parts[3:5] == ['title', '00040000'] and parts[6] == 'data':
            dirs.add('/'.join(parts[:7]))          # Nintendo 3DS/<id0>/<id1>/title/00040000/<low>/data (not the game itself)
        elif rel.startswith('Nintendo 3DS/') and len(parts) >= 7 and parts[3:5] == ['extdata', '00000000']:
            dirs.add('/'.join(parts[:6]))          # Nintendo 3DS/<id0>/<id1>/extdata/00000000/<id>
        elif '/savedata/' in rel or rel.startswith('SAVEDATA/'):
            i = parts.index('savedata') if 'savedata' in parts else parts.index('SAVEDATA')
            if len(parts) > i + 1:
                dirs.add('/'.join(parts[:i + 2]))  # savedata/<SERIAL...>
    if dirs:
        t = titles()
        t[str(e['rid'])] = sorted(set(t.get(str(e['rid']), [])) | dirs)
        save_json(TITLES, t)


def titles():
    if not os.path.exists(TITLES):            # older versions kept these inside state.json
        save_json(TITLES, load(STATE, {}).get('titles', {}))
    return load(TITLES, {})


def backup_local(e, files):
    if not files:
        return
    d = os.path.join(HIST, str(e['rid']), time.strftime('%Y%m%d-%H%M%S'))
    os.makedirs(d, exist_ok=True)
    with zipfile.ZipFile(os.path.join(d, 'local.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k.lstrip('/'), v)


# ---------------- remote ----------------
def is_flycast_zip(s):
    return s.get('emulator') == 'flycast' and s.get('file_name', '').lower().endswith('.saves.zip')


def flycast_vmu(e, data):
    """The game's own VMU from a stream (broker) Flycast archive: flycast/<disc product number>_vmu_save_A1.bin."""
    ser = dc_serial(e['path'])
    if not ser:
        return None
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        for n in z.namelist():
            if n.lower() == ('flycast/%s_vmu_save_a1.bin' % ser).lower():
                b = z.read(n)
                return b if len(b) == 131072 else None
    except zipfile.BadZipFile:
        pass
    return None


def remote_newest(e):
    slug, mode, info = P[e['folder']]
    rs = api('GET', '/saves?rom_id=%d' % e['rid'], timeout=8) or []
    if e['folder'] == 'dreamcast':
        # 2026-12-14: the stream nodes play Dreamcast in standalone Flycast and keep the per-game VMU inside their
        # "<rom> [flycast <time>].saves.zip" exit archive: count those too, so a VMU saved on a stream reaches here
        rs = [s for s in rs if s.get('file_name', '').lower().endswith('.srm') or is_flycast_zip(s)]
    elif mode in ('ra', 'raw'):
        rs = [s for s in rs if s.get('file_name', '').lower().endswith('.srm')]
    else:
        rs = [s for s in rs if s.get('emulator') == info['emu'] and s.get('file_name', '').lower().endswith('.zip')]
    rs.sort(key=lambda s: (ts(s.get('updated_at')), s.get('file_name', '').lower().endswith('.srm')), reverse=True)
    return rs[0] if rs else None


def pull(e, s, st):
    slug, mode, info = P[e['folder']]
    data = api('GET', '/saves/%d/content' % s['id'], raw=True, timeout=60)
    if mode == 'raw' and is_flycast_zip(s):
        vmu = flycast_vmu(e, data)
        if vmu is None:
            # an older stream archive without this game's own VMU (shared vmu_save_A1.bin): take the newest .srm
            rs = sorted([x for x in api('GET', '/saves?rom_id=%d' % e['rid'], timeout=8) or []
                         if x.get('file_name', '').lower().endswith('.srm')], key=lambda x: ts(x.get('updated_at')), reverse=True)
            rec = st.setdefault('games', {}).setdefault(str(e['rid']), {})
            if rs and rs[0]['id'] != rec.get('remote_id'):
                return pull(e, rs[0], st)
            rec.update(remote_id=s['id'], remote_hash=s.get('content_hash'))
            return
        data = vmu
    cur = local_files(e)
    backup_local(e, cur)
    if mode in ('ra', 'raw'):
        p = (RA_SRM.format(stem=e['stem']) if mode == 'ra' else raw_path(e, info))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + '.decksync', 'wb') as f:
            f.write(data)
        os.replace(p + '.decksync', p)
    else:
        root = zip_root(e['folder'], info)
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if not n.endswith('/') and n != '.broker-manifest.json'
                 and any(n.startswith(t + '/') for t in info['subtrees'])]
        learn_titles(e, names)
        rr = os.path.normpath(root) + os.sep
        there = {n: os.path.normpath(os.path.join(root, n)) for n in names}
        there = {n: p for n, p in there.items() if p.startswith(rr) and os.path.isfile(p)}
        if there:
            # back up what the archive is about to replace (also saves the sync never saw before)
            backup_local(e, dict(cur, **{n: open(p, 'rb').read() for n, p in there.items()}))
            rec0 = st.get('games', {}).get(str(e['rid']), {})
            always = tuple(t + '/' for t in info.get('always', []))   # emulator system saves: rewritten every boot
            newest = max([os.path.getmtime(p) for n, p in there.items() if not n.startswith(always)] or [0])
            if not rec0.get('remote_id') and newest > ts(s.get('updated_at')) and \
                    any(open(p, 'rb').read() != z.read(n) for n, p in there.items()):
                # first sync of this game and the Deck's save is newer: keep it and upload it instead
                log('kept the newer Deck save for %s (first sync)' % e['stem'])
                push(e, st)
                return
        for n in names:
            dest = os.path.normpath(os.path.join(root, n))
            if not dest.startswith(os.path.normpath(root) + os.sep):
                continue  # never write outside the emulator folder
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'wb') as f:
                f.write(z.read(n))
    rec = st.setdefault('games', {}).setdefault(str(e['rid']), {})
    rec.update(remote_id=s['id'], remote_hash=s.get('content_hash'), local=set_hash(local_files(e)), at=time.time())
    log('pulled %s save for %s (RomM save %d)' % (slug, e['stem'], s['id']))


def push(e, st, files=None, overwrite=False):
    slug, mode, info = P[e['folder']]
    files = files if files is not None else local_files(e)
    if not files:
        return False
    stamp = time.strftime('%Y-%m-%d %H-%M-%S')
    if mode in ('ra', 'raw'):
        data = list(files.values())[0]
        name, tag = e['stem'] + '.srm', info['core']
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for k in sorted(files):
                z.writestr(k, files[k])
            z.writestr('.broker-manifest.json', json.dumps({
                'version': 1, 'created_at': time.time(),
                'session': {'emulator': info['emu'], 'core': None, 'platform': slug, 'rom_id': e['rid'],
                            'rom': e['stem'], 'rom_file': e['path'], 'state_slot': None, 'device': DEVICE_TAG},
                'files': [{'path': k, 'kind': 'save'} for k in sorted(files)]}, indent=2))
        data = buf.getvalue()
        name, tag = '%s [%s %s].saves.zip' % (e['stem'][:150], info['emu'], stamp), info['emu']
    q = {'rom_id': e['rid'], 'emulator': tag, 'autocleanup': 'true', 'autocleanup_limit': 10}
    if st.get('device_id'):
        q['device_id'] = st['device_id']
    if overwrite:
        q['overwrite'] = 'true'   # newer-wins already decided (and the server copy kept in history/): RomM 5.5 says 409 otherwise
    r = api('POST', '/saves?' + urllib.parse.urlencode(q), form={'saveFile': (name, data)}, timeout=120)
    if e['folder'] == 'dreamcast':
        push_flycast_zip(e, data, st)      # the stream's Flycast only restores its own archive format (same second
        #                                    as the .srm: remote_newest prefers the .srm on a tie, recorded below)
    rec = st.setdefault('games', {}).setdefault(str(e['rid']), {})
    rec.update(remote_id=(r or {}).get('id', rec.get('remote_id')), remote_hash=(r or {}).get('content_hash'),
               local=set_hash(files), at=time.time())
    log('pushed %s save for %s' % (slug, e['stem']))
    return True


def push_flycast_zip(e, vmu, st):
    """The VMU as a stream-node Flycast archive (flycast/<serial>_vmu_save_A1.bin, plus the console's dc_nvmem.bin
    from the last stream archive so the BIOS doesn't ask for the date again). No resume state: the stream then boots
    the game fresh with this, newer, VMU. Returns RomM's answer, or None."""
    ser = dc_serial(e['path'])
    if not ser:
        return None
    try:
        files = {'flycast/%s_vmu_save_A1.bin' % ser: vmu}
        old = [x for x in api('GET', '/saves?rom_id=%d' % e['rid'], timeout=8) or [] if is_flycast_zip(x)]
        if old:
            newest = max(old, key=lambda x: ts(x.get('updated_at')))
            try:
                z = zipfile.ZipFile(io.BytesIO(api('GET', '/saves/%d/content' % newest['id'], raw=True, timeout=60)))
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
                'session': {'emulator': 'flycast', 'core': None, 'platform': 'dc', 'rom_id': e['rid'], 'rom': e['stem'],
                            'rom_file': None, 'state_slot': None, 'device': DEVICE_TAG},
                'files': [{'path': k, 'kind': 'save'} for k in sorted(files)]}, indent=2))
        q = {'rom_id': e['rid'], 'emulator': 'flycast', 'autocleanup': 'true', 'autocleanup_limit': 10}
        if st.get('device_id'):
            q['device_id'] = st['device_id']
        name = '%s [flycast %s].saves.zip' % (e['stem'][:150], time.strftime('%Y-%m-%d %H-%M-%S'))
        return api('POST', '/saves?' + urllib.parse.urlencode(q), form={'saveFile': (name, buf.getvalue())}, timeout=120)
    except Exception as ex:
        log('flycast archive for %s not sent: %s' % (e['stem'], str(ex)[:150]))
        return None


def remote_moved(s, rec, files, mode):
    """Has RomM's newest save changed since this machine last synced it? RomM 5.5 replaces a save with the same file
    name IN PLACE (same id, new bytes): every device uploads '<rom>.srm', so the id alone misses another device's
    upload (2026-12-14 chain test). The content hash catches it."""
    if s is None:
        return False
    if s['id'] != rec.get('remote_id'):
        return True
    ch = s.get('content_hash')
    if not ch:
        return False
    if rec.get('remote_hash'):
        return ch != rec['remote_hash']
    if mode in ('ra', 'raw') and len(files) == 1 and set_hash(files) == rec.get('local'):
        return md5(list(files.values())[0]) != ch     # older record: the server copy should still be our last one
    return False


def keep_remote(e, s):
    """Copy RomM's current save into history/ before this machine's newer save replaces it in place."""
    try:
        data = api('GET', '/saves/%d/content' % s['id'], raw=True, timeout=60)
        d = os.path.join(HIST, str(e['rid']), time.strftime('%Y%m%d-%H%M%S'))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'romm-%d-%s' % (s['id'], s.get('file_name') or 'save')), 'wb') as f:
            f.write(data)
    except Exception as ex:
        log('history: could not keep RomM save %s: %s' % (s.get('id'), str(ex)[:120]))


def reconcile(e, st, prefer_pull):
    """Decide direction for one game and do it."""
    rec = st.setdefault('games', {}).get(str(e['rid']), {})
    s = remote_newest(e)
    files = local_files(e)
    lh = set_hash(files)
    local_changed = lh is not None and lh != rec.get('local')
    remote_changed = remote_moved(s, rec, files, P[e['folder']][1])
    if remote_changed and P[e['folder']][1] in ('ra', 'raw') and len(files) == 1 and \
            md5(list(files.values())[0]) == s.get('content_hash'):
        # same bytes on both sides already (e.g. a save copied by hand): just remember it, nothing to move
        st.setdefault('games', {})[str(e['rid'])] = dict(rec, remote_id=s['id'], remote_hash=s['content_hash'], local=lh, at=time.time())
        return
    if remote_changed and not local_changed:
        pull(e, s, st)
    elif local_changed and not remote_changed:
        push(e, st, files)
    elif local_changed and remote_changed:
        root = zip_root(e['folder'], P[e['folder']][2]) or ''
        always = tuple(t + '/' for t in P[e['folder']][2].get('always', []))
        lt = max([os.path.getmtime(p if os.path.isabs(p) else os.path.join(root, p)) for p in files
                  if not p.startswith(always) and os.path.exists(p if os.path.isabs(p) else os.path.join(root, p))]
                 or [rec.get('at', 0)])
        if prefer_pull and ts(s.get('updated_at')) >= lt:
            pull(e, s, st)
        elif ts(s.get('updated_at')) > lt:
            pull(e, s, st)
        else:
            log('both changed, this machine\'s %s save is newer: RomM\'s copy kept in history, sending ours' % e['stem'])
            keep_remote(e, s)
            push(e, st, files, overwrite=True)


# ---------------- memory cards ----------------
def card_unit(c, rel):
    return rel if CARDS[c]['unit'] == 'file' else rel.split('/')[0]


def card_local(c):
    root = CARDS[c]['root']
    files = {}
    sb = os.path.join(root, '_pcsx2_superblock')
    if c == 'ps2' and (not os.path.isfile(sb) or os.path.getsize(sb) == 0):
        return files   # unformatted folder card: PCSX2 formats it on the first save
    if os.path.isdir(root):
        for dp, _, fs in os.walk(root):
            for f in fs:
                fp = os.path.join(dp, f)
                rel = os.path.relpath(fp, root)
                if c == 'gc' and not (rel == 'SRAM.raw' or re.match(r'[^/]+/Card A/[^/]+\.gci$', rel)):
                    continue
                files[rel] = open(fp, 'rb').read()
    return files


def unit_hashes(c, files):
    units = {}
    for rel in sorted(files):
        units.setdefault(card_unit(c, rel), hashlib.md5())
        units[card_unit(c, rel)].update(rel.encode() + b'\0' + files[rel])
    return {u: h.hexdigest() for u, h in units.items()}


def card_sync(c):
    info = CARDS[c]
    if c == 'ps2' and os.path.isfile(info['root']):
        log('card ps2: Mcd001.ps2 is a single-file card; convert it to a folder card in PCSX2 to sync')
        return
    st = load(STATE, {})
    rec = st.setdefault('cards', {}).setdefault(c, {})
    cards = [x for x in (api('GET', '/memory-cards?emulator=' + info['emu']) or []) if x.get('slot', 1) == 1]
    card = sorted(cards, key=lambda x: x['id'])[0] if cards else None
    remote, rdates = {}, {}
    if card:
        try:
            z = zipfile.ZipFile(io.BytesIO(api('GET', '/memory-cards/%d/content' % card['id'], raw=True, timeout=60)))
            for zi in z.infolist():
                if zi.is_dir() or zi.filename == '.broker-manifest.json':
                    continue
                remote[zi.filename] = z.read(zi)
                rdates[card_unit(c, zi.filename)] = time.mktime(zi.date_time + (0, 0, -1))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    local = card_local(c)
    lh, rh, seen = unit_hashes(c, local), unit_hashes(c, remote), rec.get('units', {})
    wrote = 0
    for u, h in rh.items():
        if lh.get(u) == h:
            continue
        local_changed = u in lh and lh[u] != seen.get(u)
        if local_changed:
            lt = max(os.path.getmtime(os.path.join(info['root'], r)) for r in local if card_unit(c, r) == u)
            if lt >= rdates.get(u, 0):
                continue                                   # the Deck's copy is newer: it goes up below
        old = {r: b for r, b in local.items() if card_unit(c, r) == u}
        backup_local({'rid': 'card-' + c}, old)
        for r in old:
            os.remove(os.path.join(info['root'], r))
        for r, b in remote.items():
            if card_unit(c, r) == u:
                dest = os.path.normpath(os.path.join(info['root'], r))
                if not dest.startswith(os.path.normpath(info['root']) + os.sep):
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                open(dest, 'wb').write(b)
        wrote += 1
    local = card_local(c)
    lh = unit_hashes(c, local)
    if wrote:
        log('card %s: took %d newer save(s) from RomM' % (c, wrote))
    if local and any(rh.get(u) != h for u, h in lh.items()):
        if not card:
            plats = {p['fs_slug']: p['id'] for p in api('GET', '/platforms')}
            card = api('POST', '/memory-cards', body={'name': '%s memory card' % info['emu'], 'emulator': info['emu'],
                                                      'platform_id': plats.get(info['platform']), 'is_public': False})
            log('card %s: created RomM card %s' % (c, card.get('id')))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for r in sorted(local):
                z.writestr(r, local[r])
        api('POST', '/memory-cards/%d/versions' % card['id'],
            form={'cardFile': ('%s memory card [deck %s].card.zip' % (info['emu'], time.strftime('%Y-%m-%d %H-%M-%S')),
                               buf.getvalue())}, timeout=120)
        log('card %s: uploaded the Deck card (%d game save(s))' % (c, len(lh)))
    st = load(STATE, {})
    st.setdefault('cards', {})[c] = {'card_id': card and card['id'], 'units': lh, 'at': time.time()}
    save_json(STATE, st)


# ---------------- hooks ----------------
def pre(args):
    st = load(STATE, {})
    path = find_rom(args)
    e = rom_entry(st, path) if path else None
    if not e:
        return
    st['playing'] = {'rid': e['rid'], 'path': path, 'start': time.time()}
    save_json(STATE, st)
    if not os.path.exists(TOKEN) or not online():
        log('pre: offline/unpaired, playing %s with the Deck copy' % e['stem'])
        return
    try:
        if P[e['folder']][1] == 'card':
            card_sync(P[e['folder']][2]['card']); return
        reconcile(e, st, prefer_pull=True)
    except Exception as ex:  # never block a game launch
        log('pre: %s: %s' % (e['stem'], str(ex)[:200]))
    save_json(STATE, st)


def post(args):
    st = load(STATE, {})
    path = find_rom(args) or (st.get('playing') or {}).get('path')
    e = rom_entry(st, path) if path else None
    if not e:
        return
    slug, mode, info = P[e['folder']]
    if mode == 'card':
        st.pop('playing', None); save_json(STATE, st)
        if os.path.exists(TOKEN) and online():
            try:
                card_sync(info['card'])
            except Exception as ex:
                log('post: card %s: %s' % (info['card'], str(ex)[:200]))
        return
    if mode == 'zip':
        # learn which save dirs this game wrote during the session
        root = zip_root(e['folder'], info)
        start = (st.get('playing') or {}).get('start', time.time()) - 5
        touched = []
        if root and os.path.isdir(root):
            for sub in info['subtrees']:
                for dp, _, fs in os.walk(os.path.join(root, sub)):
                    if any(os.path.getmtime(os.path.join(dp, f)) >= start for f in fs):
                        touched += [os.path.relpath(os.path.join(dp, f), root) for f in fs]
        learn_titles(e, touched)
        st = load(STATE, {})
    st.setdefault('queue', [])
    if path not in st['queue']:
        st['queue'].append(path)
    st.pop('playing', None)
    save_json(STATE, st)
    if os.path.exists(TOKEN) and online():
        flush(st)


def flush(st):
    left = []
    for path in st.get('queue', []):
        e = rom_entry(st, path)
        if not e:
            continue
        try:
            reconcile(e, st, prefer_pull=False)
        except Exception as ex:
            log('sync: %s: %s' % (e['stem'], str(ex)[:200])); left.append(path)
    st['queue'] = left
    save_json(STATE, st)


def game_running(path):
    """Is any process still running with this rom on its command line?"""
    if not path:
        return False
    me = str(os.getpid())
    for pid in os.listdir('/proc'):
        if not pid.isdigit() or pid == me:
            continue
        try:
            cmd = open('/proc/%s/cmdline' % pid, 'rb').read().replace(b'\0', b' ').decode('utf-8', 'replace')
        except OSError:
            continue
        if path in cmd and 'decksync' not in cmd and 'esde-romm' not in cmd:
            return True
    return False


def sync():
    st = load(STATE, {})
    if not os.path.exists(TOKEN) or not online(4):
        return
    if time.time() - st.get('indexed_epoch', 0) > 6 * 3600:
        try:
            index(); st = load(STATE, {})
        except Exception as ex:
            log('index: %s' % str(ex)[:200])
    pl = st.get('playing')
    if pl and not game_running(pl.get('path')) and time.time() - pl.get('start', 0) > 60:
        # quit without the post hook (e.g. STEAM > Exit Game kills everything): finish that session now
        log('sync: %s is not running any more, syncing its save' % os.path.basename(pl.get('path') or '?'))
        post([pl.get('path')]); st = load(STATE, {})
    if st.get('playing') and time.time() - st['playing'].get('start', 0) < 8 * 3600:
        return  # mid-game: leave saves alone
    flush(st)
    # catch saves made outside the hooks (e.g. RetroArch opened directly)
    for path in list(st.get('index', {})):
        e = rom_entry(st, path)
        if e and P[e['folder']][1] in ('ra', 'raw'):  # card systems are synced once per run below
            try:
                rec = st.get('games', {}).get(str(e['rid']), {})
                lh = set_hash(local_files(e))
                if lh and lh != rec.get('local'):
                    reconcile(e, st, prefer_pull=False)
            except Exception as ex:
                log('sync: %s: %s' % (e['stem'], str(ex)[:200]))
    # 2026-12-14: per-machine "catchup": ["switch"] in paths.json: full check of every game of those archive systems each
    # run (pull newer RomM saves, push saves made outside the hooks). GLaDOS: LaunchBox/Steam launches have no hooks.
    for path in list(st.get('index', {})):
        e = rom_entry(st, path)
        if e and e['folder'] in (PATHS.get('catchup') or []) and P[e['folder']][1] == 'zip':
            try:
                reconcile(e, st, prefer_pull=False)
            except Exception as ex:
                log('sync: %s: %s' % (e['stem'], str(ex)[:200]))
    save_json(STATE, st)   # keep what was just synced: card_sync below re-reads the state file
    for c in CARDS:
        try:
            card_sync(c)
        except Exception as ex:
            log('sync: card %s: %s' % (c, str(ex)[:200]))
    st = load(STATE, {})
    st['last_sync'] = time.strftime('%F %T')
    save_json(STATE, st)


# ---------------- library (games on the Deck) ----------------
LAN_ROMM = ECONF.get('LAN_ROMM_URL', '').rstrip('/')   # big downloads at home straight from the server ('' = none)
LIBRARY_ON = ECONF.get('LIBRARY', '0') == '1'           # copy games to the Deck (owner only; friends get save sync)
FOLDER = {'switch': 'switch', 'psx': 'psx', 'snes': 'snes', 'nes': 'nes', 'n64': 'n64', 'gba': 'gba', 'gb': 'gb',
          'gbc': 'gbc', 'nds': 'nds', 'ngc': 'gc', 'wii': 'wii', 'ps2': 'ps2', 'ps3': 'ps3', 'psp': 'psp', 'wiiu': 'wiiu',
          'dc': 'dreamcast', 'genesis': 'genesis', 'sms': 'mastersystem', 'gamegear': 'gamegear', 'segacd': 'segacd',
          'sega32': 'sega32x', 'tg16': 'pcengine', 'atari2600': 'atari2600', 'n3ds': 'n3ds', 'xbox': 'xbox',
          'saturn': 'saturn', 'arcade': 'arcade', 'ngp': 'ngp', 'ngpc': 'ngpc', 'sfam': 'sfc', 'famicom': 'famicom',
          'neo-geo-pocket': 'ngp', 'neo-geo-pocket-color': 'ngpc', 'wonderswan': 'wonderswan',
          'wonderswan-color': 'wonderswancolor', 'msx': 'msx', 'msx2': 'msx2'}
KEEP_FREE = 30e9
ALLOW_AWAY = ECONF.get('ALLOW_AWAY', '0') == '1'   # 1 = also copy games when away from home
# every game of these platforms (owner 2026-12-04: none any more; Switch downloads when started, like every other
# system, and the 'My Deck' collection keeps games offline). LIBRARY_PLATFORMS=switch in decksync.conf brings it back.
WANT_PLATFORMS = [p.strip() for p in ECONF.get('LIBRARY_PLATFORMS', '').split(',') if p.strip()]
WANT_COLLECTIONS = ['TV']        # plus the person's own collections with these names
KEEP_COLLECTIONS = ('my deck', 'send to deck', 'send to my deck')   # games here stay when the library lets go of them
KEEP_DAYS = 30                   # ...and so do games played on this Deck in the last 30 days


def at_home():
    try:
        if not LAN_ROMM:
            return False
        u = urllib.parse.urlsplit(LAN_ROMM)
        socket.create_connection((u.hostname, u.port or 80), timeout=2).close()
        return True
    except OSError:
        return False


def wanted(keep=None):
    """Rom ids the library copies. keep (a set) also gets the ids of the person's My Deck collection."""
    ids = set()
    plats = {p['fs_slug']: p['id'] for p in api('GET', '/platforms')}
    for slug in WANT_PLATFORMS:
        off = 0
        while slug in plats:
            r = api('GET', '/roms?' + urllib.parse.urlencode({'platform_ids': plats[slug], 'limit': 500, 'offset': off}))
            items = r.get('items', []) if isinstance(r, dict) else r
            ids |= {it['id'] for it in items}
            off += 500
            if not isinstance(r, dict) or off >= (r.get('total') or 0):
                break
    for c in api('GET', '/collections') or []:
        if c['name'].strip().lower() in [w.lower() for w in WANT_COLLECTIONS]:
            ids |= set(c.get('rom_ids') or [])
        if keep is not None and c['name'].strip().lower() in KEEP_COLLECTIONS:
            keep |= set(c.get('rom_ids') or [])
    return ids


def library():
    import fcntl
    lk = open(os.path.join(D, '.library.lock'), 'w')
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return  # already running
    if not LIBRARY_ON or not os.path.exists(TOKEN) or not online(4):
        return
    st = load(STATE, {})
    want_files = {}   # local path -> (rom id, file id, file name, size)
    tops = {}         # local top-level entry -> rom id (for the save index)
    keep = set()
    for rid in sorted(wanted(keep)):
        rom = api('GET', '/roms/%d' % rid)
        folder = FOLDER.get(rom['platform_fs_slug'])
        if not folder:
            continue
        for f in rom.get('files') or []:
            rel = os.path.relpath(os.path.join(f['file_path'], f['file_name']), rom['fs_path'])
            if rel.startswith('..'):
                continue
            dest = os.path.join(ROMS, folder, rel)
            want_files[dest] = (rid, f['id'], f['file_name'], f.get('file_size_bytes') or 0)
            tops[os.path.join(ROMS, folder, rel.split(os.sep)[0])] = rid
    # games freed with 'Free up space' (esde-romm free) stay placeholders until started again
    freed = set(load(os.path.join(D, 'esde.json'), {}).get('freed', []))
    want_files = {p: v for p, v in want_files.items() if v[0] not in freed}
    mine = st.get('library', {})
    # games taken out of the TV collection: remove only files this tool put there. Games in My Deck or played here
    # lately are handed over instead (they stay as normal downloaded games; 'Game Over' can remove them later).
    gone = [p for p in mine if p not in want_files]
    recent = time.time() - KEEP_DAYS * 86400
    handed = [p for p in gone if mine[p] in keep or
              (st.get('games', {}).get(str(mine[p]), {}).get('at') or 0) > recent]
    for p in handed:
        mine.pop(p, None)
    if handed:
        log('library: kept %d file(s) as downloaded games (My Deck / played lately)' % len(handed))
    gone = [p for p in gone if p not in handed]
    for p in gone:
        try:
            os.remove(p); log('library: removed %s' % os.path.relpath(p, ROMS))
        except OSError:
            pass
        mine.pop(p, None)
    for p in gone:
        d = os.path.dirname(p)
        while d.startswith(ROMS + os.sep) and d.count(os.sep) > ROMS.count(os.sep) + 1:
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)
    todo = sorted([(sz, p, v) for p, v in want_files.items()
                   for sz in [v[3]] if not (os.path.isfile(p) and os.path.getsize(p) == sz)])
    home = at_home()
    go = home or ALLOW_AWAY
    base = LAN_ROMM if home else ROMM
    if todo and not go:
        log('library: %d file(s) to copy, waiting for home Wi-Fi' % len(todo))
    elif todo:
        log('library: %d file(s) to copy (%s)' % (len(todo), 'home' if home else 'away from home'))
    skipped = []
    for sz, dest, (rid, fid, fname, _) in (todo if go else []):
        free = shutil.disk_usage(ROMS).free
        if free - sz < KEEP_FREE:
            skipped.append(os.path.basename(dest)); continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        url = base + '/roms/%d/content/%s?file_ids=%d' % (rid, urllib.parse.quote(fname), fid)
        req = urllib.request.Request(url, headers=dict(UA, Authorization='Bearer ' + open(TOKEN).read().strip()))
        part = dest + '.part'
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=120) as r, open(part, 'wb') as out:
            shutil.copyfileobj(r, out, 8 << 20)
        if sz and os.path.getsize(part) != sz:
            log('library: size mismatch on %s, will retry' % fname); os.remove(part); continue
        os.replace(part, dest)
        mine[dest] = rid
        st['library'] = mine; save_json(STATE, st)
        log('library: copied %s (%.1f GB, %.0f MB/s)' % (os.path.relpath(dest, ROMS), sz / 1e9,
                                                         sz / 1e6 / max(1, time.time() - t0)))
    if skipped:
        log('library: SD card full, not copied: %s' % ', '.join(skipped[:10]))
    st = load(STATE, {})
    st['library'] = mine
    idx = st.setdefault('index', {})
    idx.update({p: rid for p, rid in tops.items() if os.path.exists(p)})
    st['library_at'] = time.strftime('%F %T')
    save_json(STATE, st)


def status():
    st = load(STATE, {})
    print(json.dumps({k: (len(v) if isinstance(v, (dict, list)) else v) for k, v in st.items()}, indent=1))
    print('paired:', os.path.exists(TOKEN), '| emulation:', EMU)


def sd_ready():
    """The Emulation folder lives on the SD card: never touch it while another card (or none) is in."""
    mp = EMU
    while mp != '/' and not os.path.ismount(mp):
        mp = os.path.dirname(mp)
    return mp != '/' and os.path.isdir(ROMS)


if __name__ == '__main__':
    os.makedirs(D, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] in ('pre', 'post', 'sync', 'library', 'index', 'cards') and not sd_ready():
        log('%s: emulation SD card not inserted, skipping' % sys.argv[1]) if sys.argv[1] != 'pre' else None
        sys.exit(0)
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else 'status'), sys.argv[2:]
    try:
        {'pair': pair, 'index': index, 'sync': sync, 'status': status, 'library': library,
         'cards': lambda: [card_sync(c) for c in CARDS]}.get(cmd, lambda: None)() if cmd not in (
            'pre', 'post') else (pre if cmd == 'pre' else post)(rest)
    except Exception as ex:
        log('%s failed: %s' % (cmd, str(ex)[:300]))
        if cmd not in ('pre', 'post'):
            raise
