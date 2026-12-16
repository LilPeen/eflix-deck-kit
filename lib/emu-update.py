#!/usr/bin/env python3
"""E-FLIX emulator updates for the Steam Deck (kit, 2026-12-05).

Emulators and ES-DE update themselves on a schedule while the Deck sits idle, never when you start a game:
  * the in-app "new version available" pop-ups are switched off (`quiet`), so updates only come from here;
  * a timer looks every 30 min; it only works when the Deck has been awake 30+ min, is on the charger, and no game,
    emulator, ES-DE, Moonlight or E-Flix Games window has been open for 45 min; each emulator is checked once a week
    (RPCS3 once a month: every update rebuilds its PS3 caches);
  * the version it replaces is kept (one back), so a rollback is one command;
  * after an update it boots one of your games (or the bare emulator when no game is on the Deck) out of sight
    (headless gamescope, muted) for ~30 s; your saves are copied first and put back after, the emulator is killed
    (never closed normally, so it can't write resume states or settings);
  * a failed test rolls back by itself, that version is skipped from then on, and (if set) one alert is sent.

  emu-update.py status            what is installed, pinned, kept, last results
  emu-update.py run [names]       update now (skips the idle checks; still never while a game is open)
  emu-update.py rollback <name>   put the kept previous version back (and pin it, so it stays)
  emu-update.py pin|unpin <name>  keep an emulator at its current version / let it update again
  emu-update.py test <name>       run the boot test only
  emu-update.py quiet             switch the in-app update pop-ups off again (also done before every run)

Settings: ~/.config/eflix/emu-update.conf (KEY=value): ALERT_URL= (optional, POST JSON report), PIN="a b",
UNPIN="a b" (lift a kit default pin), DAYS=7, NEED_AC=1. Log + state: ~/.local/share/eflix/emu-update/.
"""
import hashlib, json, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HOME = Path.home()
APPS = HOME / 'Applications'
SD = None
for c in [Path('/run/media/deck/sdcard')] + (sorted(Path('/run/media/deck').glob('*')) if Path('/run/media/deck').exists() else []):
    if (c / 'Emulation').is_dir():
        SD = c; break
EMU = (SD / 'Emulation') if SD else (HOME / 'Emulation')
D = HOME / '.local/share/eflix/emu-update'
STATE = D / 'state.json'
LOG = D / 'emu-update.log'
PREV = D / 'prev'
CONF = HOME / '.config/eflix/emu-update.conf'
UA = {'User-Agent': 'eflix-emu-update', 'Accept': 'application/vnd.github+json'}

# Kit default pins (reason shown in `status`). Lift one with UNPIN="name" in the conf.
PINS = {
    'eden': 'Switch: stays on the same build as the E-FLIX stream nodes (saves, keys/firmware and full packs are tested on it); move all together by hand',
    'shadps4': 'its launcher manages its own emulator builds (autoUpdate off); experimental, update by hand',
    'emudeck': 'the EmuDeck app re-applies its own settings over the E-Flix ones; open it yourself when you want a new EmuDeck',
    'citra': 'project ended, nothing to update',
    'dolphin': 'GameCube/Wii: same Dolphin release (2609b) on the Deck, Android and the stream nodes so saves and save states stay compatible; move all together by hand',
    'melonds': 'DS: same melonDS release (1.1) as the desktop/stream copies so saves and save states stay compatible; move together by hand',
}

# AppImages: name -> (file in ~/Applications, source, asset pattern, channel, test)
#   channel 'latest' = newest stable release; 'newest' = newest release incl. nightlies (PCSX2 only ships those)
APPIMAGES = {
    'duckstation': ('DuckStation.AppImage', 'gh:stenzek/duckstation', r'^DuckStation-x64\.AppImage$', 'latest', 'psx'),
    'pcsx2': ('pcsx2-Qt.AppImage', 'gh:PCSX2/pcsx2', r'linux-appimage-x64-Qt\.AppImage$', 'newest', 'ps2'),
    'cemu': ('Cemu.AppImage', 'gh:cemu-project/Cemu', r'^Cemu-.*-x86_64\.AppImage$', 'latest', 'wiiu'),
    'rpcs3': ('rpcs3.AppImage', 'gh:RPCS3/rpcs3-binaries-linux', r'_linux64\.AppImage$', 'latest', 'ps3'),
    'azahar': ('azahar.AppImage', 'gh:azahar-emu/azahar', r'^azahar\.AppImage$', 'latest', 'n3ds'),
    'vita3k': ('Vita3K/Vita3K', 'gh:Vita3K/Vita3K', r'^Vita3K-x86_64\.AppImage$', 'latest', 'psvita'),
    'esde': ('ES-DE.AppImage', 'esde', 'LinuxSteamDeckAppImage', 'latest', None),
    'eden': ('Eden.AppImage', None, None, None, 'switch'),
    'shadps4': ('Shadps4-qt.AppImage', None, None, None, None),
}
SLOW = {'rpcs3': 28}
# log lines that prove the game itself was loaded (Dolphin runs slowly without a real screen, so CPU alone undersells it)
MARKERS = {'dolphin': 'Active title:', 'primehack': 'Active title:', 'ppsspp': 'Booted '}       # days between checks (default DAYS)

# user flatpaks: name -> (app id, test system or None = start the bare emulator, 'version' = run with --version)
FLATPAKS = {
    'retroarch': ('org.libretro.RetroArch', 'snes'),
    'dolphin': ('org.DolphinEmu.dolphin-emu', 'gc'),
    'primehack': ('io.github.shiiion.primehack', None),
    'ppsspp': ('org.ppsspp.PPSSPP', 'psp'),
    'melonds': ('net.kuribo64.melonDS', 'nds'),
    'xemu': ('app.xemu.xemu', None),
    'supermodel': ('com.supermodel3.Supermodel', 'version'),
    'scummvm': ('org.scummvm.ScummVM', None),
    'rpcs3-flatpak': ('net.rpcs3.RPCS3', None),
    'citra': ('org.citra_emu.citra', None),
}

# boot test per system: rom folders, file types, saves to protect (EmuDeck layout), command
SYS = {
    'psx': (['psx'], ('.chd', '.cue', '.m3u', '.pbp'), ['duckstation']),
    'ps2': (['ps2'], ('.chd', '.iso'), ['pcsx2']),
    'wiiu': (['wiiu/roms', 'wiiu'], ('.wua', '.wux', '.rpx'), ['Cemu']),
    'ps3': (['ps3'], ('EBOOT.BIN', '.iso'), ['rpcs3']),
    'n3ds': (['n3ds', '3ds'], ('.3ds', '.cci', '.cxi'), ['azahar']),
    'psvita': (['psvita'], (), ['Vita3K']),
    'switch': (['switch'], ('.nsp', '.xci'), ['eden']),
    'snes': (['snes'], ('.sfc', '.smc', '.zip'), ['retroarch']),
    'gc': (['gc'], ('.rvz', '.iso', '.gcz'), ['dolphin']),
    'psp': (['psp'], ('.iso', '.cso', '.chd'), ['ppsspp']),
    'nds': (['nds'], ('.nds', '.zip'), ['melonds']),
}
BUSY = ['reaper', 'es-de', 'ES-DE', 'retroarch', 'duckstation', 'pcsx2', 'Cemu', 'rpcs3', 'azahar', 'eden', 'Vita3K',
        'dolphin-emu', 'primehack', 'PPSSPP', 'melonDS', 'xemu', 'supermodel', 'scummvm', 'shadps4', 'flycast',
        'moonlight', 'Moonlight', 'BigPEmu', 'mame', 'xenia']


def log(msg):
    D.mkdir(parents=True, exist_ok=True)
    line = time.strftime('%F %T ') + msg
    with open(LOG, 'a') as f:
        f.write(line + '\n')
    if sys.stdout.isatty() or os.environ.get('EMU_UPDATE_VERBOSE'):
        print(line)


def conf():
    c = {'DAYS': '7', 'NEED_AC': '1', 'ALERT_URL': '', 'PIN': '', 'UNPIN': ''}
    try:
        for l in CONF.read_text().splitlines():
            m = re.match(r'\s*([A-Z_]+)\s*=\s*"?([^"]*)"?\s*$', l)
            if m:
                c[m.group(1)] = m.group(2)
    except OSError:
        pass
    return c


def load():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {'items': {}}


def save(st):
    D.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


def pins(st):
    c = conf()
    p = dict(PINS)
    for n in c['UNPIN'].split():
        p.pop(n, None)
    for n in c['PIN'].split():
        p.setdefault(n, 'pinned in emu-update.conf')
    for n, it in st['items'].items():
        if it.get('pinned'):
            p[n] = it['pinned']
    return p


def sh(cmd, timeout=600, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- what is new
def latest(name):
    """-> dict(id, label, url, sha256|md5) of the newest build, or None"""
    _, src, pat, chan, _ = APPIMAGES[name]
    if src == 'esde':
        d = json.loads(get('https://gitlab.com/es-de/emulationstation-de/-/raw/master/latest_release.json'))['stable']
        p = next(x for x in d['packages'] if x['name'] == pat)
        return {'id': 'md5:' + p['md5'], 'label': d['version'], 'url': p['url'], 'md5': p['md5'],
                'published': time.mktime(time.strptime(d['date'], '%Y-%m-%d'))}
    repo = src[3:]
    if chan == 'latest':
        rels = [json.loads(get(f'https://api.github.com/repos/{repo}/releases/latest'))]
    else:
        rels = json.loads(get(f'https://api.github.com/repos/{repo}/releases?per_page=5'))
    for rel in rels:
        for a in rel.get('assets', []):
            if re.search(pat, a['name']):
                dg = (a.get('digest') or '')
                tag = rel['tag_name']
                if tag in ('latest', 'continuous', 'preview'):
                    label = tag + ' ' + a['updated_at'][:10]
                elif tag.startswith('build-'):                     # RPCS3: version from the file name
                    m = re.search(r'(v[0-9.]+-[0-9]+)', a['name']); label = m.group(1) if m else tag[:14]
                else:
                    label = tag
                pub = time.mktime(time.strptime(a['updated_at'][:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
                return {'id': dg if dg.startswith('sha256:') else 'asset:%s' % a['id'], 'label': label, 'published': pub,
                        'url': a['browser_download_url'], 'sha256': dg[7:] if dg.startswith('sha256:') else ''}
    return None


def installed_id(name, f, info):
    if 'md5' in info:
        return 'md5:' + md5(f)
    if info['id'].startswith('sha256:'):
        return 'sha256:' + sha256(f)
    return None


# ---------------------------------------------------------------- boot test
def test_game(system):
    """smallest real game file for a system (placeholders/unfinished downloads skipped)"""
    if system not in SYS:
        return None
    dirs, exts, _ = SYS[system]
    best = None
    for d in dirs:
        root = EMU / 'roms' / d
        if not root.is_dir():
            continue
        for dp, dn, fn in os.walk(root, followlinks=True):
            dn[:] = [x for x in dn if not x.startswith('.') and x not in ('mlc01', 'media')]
            if dp.count(os.sep) - str(root).count(os.sep) > 3:
                dn[:] = []
            for n in fn:
                if not exts or not (n.endswith(exts) or n in exts):
                    continue
                p = Path(dp) / n
                try:
                    s = p.stat().st_size
                except OSError:
                    continue
                if s < 2 << 20 and not n.lower().endswith(('.cue', '.m3u', '.sfc', '.smc', '.zip', '.nds', '.rpx')):
                    continue
                if s < 4096:
                    try:
                        if b'EFLIX-ROMM-PLACEHOLDER' in p.read_bytes():
                            continue
                    except OSError:
                        continue
                if n.lower().endswith('.m3u'):
                    try:
                        if 'EFLIX-ROMM-PLACEHOLDER' in p.read_text(errors='ignore'):
                            continue
                    except OSError:
                        continue
                if best is None or s < best[0]:
                    best = (s, p)
    return best[1] if best else None


def save_dirs(system):
    out = []
    for n in (SYS.get(system, ([], (), []))[2]):
        base = EMU / 'saves' / n
        if base.is_dir():
            for c in base.iterdir():
                r = c.resolve()
                if r.is_dir():
                    out.append(r)
    return out


def snap(dirs, into):
    """copy the save folders aside -> list of (real dir, copy)"""
    pairs = []
    for i, d in enumerate(dirs):
        dst = into / str(i)
        shutil.copytree(d, dst, symlinks=True)
        pairs.append((d, dst))
    return pairs


def restore(pairs, leftovers):
    """put every changed/removed save back; files the test added go to leftovers (never deleted)"""
    changed = []
    for real, copy in pairs:
        for dp, dn, fn in os.walk(copy):
            for n in fn:
                c = Path(dp) / n
                r = real / c.relative_to(copy)
                try:
                    if (not r.exists()) or r.stat().st_size != c.stat().st_size or r.stat().st_mtime_ns != c.stat().st_mtime_ns:
                        r.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(c, r)
                        changed.append(str(r))
                except OSError:
                    pass
        for dp, dn, fn in os.walk(real):
            for n in fn:
                r = Path(dp) / n
                if not (copy / r.relative_to(real)).exists():
                    dst = leftovers / r.relative_to(r.anchor)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(r), dst)
                    changed.append(str(r) + ' (added by the test, moved aside)')
    return changed


def tree_cpu(pid):
    """CPU seconds used by pid and every descendant"""
    kids, cpu = {}, 0.0
    tck = os.sysconf('SC_CLK_TCK')
    stats = {}
    for p in Path('/proc').iterdir():
        if p.name.isdigit():
            try:
                s = (p / 'stat').read_text()
                f = s[s.rindex(')') + 2:].split()
                stats[int(p.name)] = (int(f[1]), (int(f[11]) + int(f[12])) / tck)
            except (OSError, ValueError, IndexError):
                pass
    for q, (pp, _) in stats.items():
        kids.setdefault(pp, []).append(q)
    todo, seen = [pid], set()
    while todo:
        q = todo.pop()
        if q in seen:
            continue
        seen.add(q)
        cpu += stats.get(q, (0, 0.0))[1]
        todo += kids.get(q, [])
    return cpu, len(seen)


def cmd_for(name, game):
    if name in APPIMAGES:
        f = APPIMAGES[name][0]
        exe = str(APPS / f)
        g = [str(game)] if game else []
        if name == 'duckstation':
            return [exe, '-batch', '-fullscreen', '--'] + g if g else [exe]
        if name == 'pcsx2':
            return [exe, '-batch', '-nogui', '-fullscreen', '--'] + g if g else [exe]
        if name == 'cemu':
            return [exe, '-f', '-g'] + g if g else [exe]
        if name == 'rpcs3':
            return [exe, '--no-gui'] + g if g else [exe]
        return [exe] + g
    app, _ = FLATPAKS[name]
    base = ['flatpak', 'run', '--env=PULSE_SINK=eflix_emutest', app]
    if not game:
        return base
    if name == 'retroarch':
        core = HOME / '.var/app/org.libretro.RetroArch/config/retroarch/cores/snes9x_libretro.so'
        return base + ['-L', str(core), str(game)] if core.exists() else base
    if name in ('dolphin',):     # the headless window never has focus: don't let Dolphin pause for it (-C is not saved)
        return base + ['-C', 'Dolphin.Interface.PauseOnFocusLost=False', '-b', '-e', str(game)]
    if name == 'ppsspp':         # its Vulkan swapchain stalls on the headless test screen; OpenGL boots the same core
        return base + ['--graphics=opengl', str(game)]
    return base + [str(game)]


def boot_test(name, system):
    """-> (ok, detail); a failure is tried once more (a slow first start after an update is not a broken build)"""
    ok, detail = _boot_test(name, system)
    if not ok and 'could not run' not in detail:
        log(f'test {name}: failed once ({detail[:120]}), trying again')
        ok, detail = _boot_test(name, system)
    return ok, detail


def _boot_test(name, system):
    if system == 'version':
        r = sh(['flatpak', 'run', FLATPAKS[name][0], '--version'], timeout=60)
        out = (r.stdout + r.stderr).strip()
        ok = r.returncode == 0 or bool(re.search(r'version', out, re.I))     # Supermodel prints its banner and exits 1
        return (ok, 'runs, says: ' + out.splitlines()[0][:80] if ok else 'version check rc=%d %s' % (r.returncode, out[:120]))
    game = test_game(system) if system else None
    wait = 60 if name == 'rpcs3' else 30
    need_cpu = 5.0 if game else 0.0
    D.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='eflix-emutest-', dir=str(D)))
    pairs = []
    sink = None
    timers = []
    try:
        if game:
            pairs = snap(save_dirs(system), tmp / 'saves')
        for t in ('decksync.timer', 'decksync-library.timer', 'esde-romm-mydeck.timer'):    # nothing syncs mid-test
            if sh(['systemctl', '--user', 'is-active', t]).stdout.strip() == 'active':
                sh(['systemctl', '--user', 'stop', t]); timers.append(t)
        r = sh(['pactl', 'load-module', 'module-null-sink', 'sink_name=eflix_emutest'], timeout=20)
        sink = r.stdout.strip() if r.returncode == 0 else None
        env = dict(os.environ, PULSE_SINK='eflix_emutest', SDL_AUDIODRIVER='pulseaudio')
        env.pop('DISPLAY', None); env.pop('WAYLAND_DISPLAY', None)
        cmd = ['gamescope', '--backend', 'headless', '-W', '1280', '-H', '800', '-r', '60', '--'] + cmd_for(name, game)
        log(f'test {name}: ' + (f'booting {game.name}' if game else 'starting the emulator (no game of this system on the Deck)'))
        p = subprocess.Popen(cmd, stdout=open(tmp / 'out.log', 'w'), stderr=subprocess.STDOUT, env=env, start_new_session=True)
        t0 = time.time()
        while time.time() - t0 < wait and p.poll() is None:
            time.sleep(1)
        alive = p.poll() is None
        cpu, nproc = tree_cpu(p.pid) if alive else (0.0, 0)
        try:
            os.killpg(p.pid, signal.SIGKILL)       # never a normal close: no resume state / settings written
        except ProcessLookupError:
            pass
        p.wait(timeout=20)
        if name in FLATPAKS:      # flatpak apps run in their own systemd scope, outside our process group: killpg misses them
            sh(['flatpak', 'kill', FLATPAKS[name][0]], timeout=20)
        out = ''
        try:
            out = (tmp / 'out.log').read_text(errors='ignore')
        except OSError:
            pass
        tail = ' | '.join(out.strip().splitlines()[-3:])[-300:]
        if not alive:
            return False, f'{name} quit after {int(time.time() - t0)} s (exit {p.returncode}): {tail}'
        mark = MARKERS.get(name)
        if game and mark and mark in out:
            return True, f'booted {game.name} ("{mark}" in its log), alive {wait} s, {cpu:.0f} s CPU'
        if cpu < need_cpu:
            return False, f'{name} hung: alive but only {cpu:.1f} s CPU in {wait} s (stuck on a dialog or black screen?): {tail}'
        return True, (f'booted {game.name}' if game else 'emulator started') + f', alive {wait} s, {cpu:.0f} s CPU'
    except Exception as e:
        return False, f'test could not run: {e}'
    finally:
        if pairs:
            ch = restore(pairs, D / 'test-leftovers' / time.strftime('%Y%m%d-%H%M%S'))
            if ch:
                log(f'test {name}: put back {len(ch)} save file(s) the test touched: ' + '; '.join(ch[:5]))
        if sink:
            sh(['pactl', 'unload-module', sink], timeout=20)
        for t in timers:
            sh(['systemctl', '--user', 'start', t])
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- update steps
def busy():
    try:
        ps = sh(['ps', '-eo', 'comm=,args='], timeout=20).stdout
    except Exception:
        return 'ps failed'
    for l in ps.splitlines():
        comm = l.split(None, 1)[0] if l.strip() else ''
        args = l[len(comm):].strip()
        if 'emu-update' in args or 'eflix-emutest' in args:
            continue
        for b in BUSY:
            if comm.startswith(b[:15]) or ('/' + b) in args.split(' ', 1)[0]:
                return b
        if 'eflix-gamemode' in args and 'chrome' in args:
            return 'E-Flix Games (Chrome)'
    try:
        if json.loads((HOME / '.local/share/eflix/deckplay-next.json.running').read_text() or '{}'):
            return 'deckplay game'
    except (OSError, ValueError):
        pass
    return None


def update_appimage(name, st, force=False):
    f, src, pat, chan, system = APPIMAGES[name]
    it = st['items'].setdefault(name, {})
    path = APPS / f
    if not src or not path.exists():
        return None
    info = latest(name)
    it['last_check'] = int(time.time())
    if not info:
        return None
    cur = installed_id(name, path, info)
    if cur == info['id'] or (cur is None and it.get('installed') == info['id']):
        it['installed'] = info['id']; it['label'] = info['label']
        return None
    if info['id'] in it.get('bad', []) and not force:
        return None
    if not it.get('installed') and path.stat().st_mtime > info.get('published', 0) + 86400 and not force:
        # never seen by this updater and the file on the Deck is newer than the release (e.g. a preview build the
        # emulator's own updater put there): no downgrade. Once we install something ourselves this no longer applies.
        it['label'] = 'local build ' + time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))
        return None
    old_label = it.get('label', 'unknown (%s)' % time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime)))
    log(f'{name}: {old_label} -> {info["label"]}')
    new = path.with_name('.' + path.name + '.new')
    with urllib.request.urlopen(urllib.request.Request(info['url'], headers={'User-Agent': UA['User-Agent']}), timeout=60) as r, open(new, 'wb') as o:
        shutil.copyfileobj(r, o, 1 << 20)
    if info.get('sha256') and sha256(new) != info['sha256'] or info.get('md5') and md5(new) != info['md5']:
        new.unlink()
        return {'name': name, 'from': old_label, 'to': info['label'], 'status': 'error', 'detail': 'download checksum mismatch, nothing changed'}
    with open(new, 'rb') as fh:
        head = fh.read(12)
    if head[:4] != b'\x7fELF':
        new.unlink()
        return {'name': name, 'from': old_label, 'to': info['label'], 'status': 'error', 'detail': 'download is not a Linux program, nothing changed'}
    new.chmod(0o755)
    keep = PREV / name
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, keep / (path.name + '.prev'))
    (keep / 'label').write_text(old_label)
    os.replace(new, path)                                # atomic: a game started now gets one whole file
    it.update(installed=info['id'], label=info['label'], prev_label=old_label, last_update=int(time.time()))
    ok, detail = boot_test(name, system)
    if ok:
        log(f'{name}: OK ({detail})')
        return {'name': name, 'from': old_label, 'to': info['label'], 'status': 'updated', 'detail': detail}
    log(f'{name}: TEST FAILED ({detail}), rolling back')
    rb = rollback(name, st, pin=False)
    it.setdefault('bad', []).append(info['id'])
    return {'name': name, 'from': old_label, 'to': info['label'], 'status': 'rolled_back' if rb else 'failed', 'detail': detail}


def flatpak_updates():
    r = sh(['flatpak', 'remote-ls', '--user', '--updates', '--columns=application,commit'], timeout=180)
    out = {}
    for l in r.stdout.splitlines():
        p = l.split()
        if len(p) >= 2:
            out[p[0]] = p[1]
    return out


def flatpak_commit(app):
    r = sh(['flatpak', 'info', '--user', '--show-commit', app], timeout=60)
    return r.stdout.strip() if r.returncode == 0 else None


def flatpak_version(app):
    r = sh(['flatpak', 'info', '--user', app], timeout=60)
    m = re.search(r'Version:\s*(\S+)', r.stdout)
    return m.group(1) if m else ''


def sync_masks(p, st):
    """Pinned flatpaks also get `flatpak mask --user`, so nothing else (EmuDeck, Discover, a plain `flatpak update`)
    moves them either; masks the kit set are lifted again when the pin goes. Masks you set yourself are left alone."""
    try:
        r = sh(['flatpak', 'mask', '--user'], timeout=60)
        if r.returncode != 0:
            return
        have = set(r.stdout.split())
        for name, (app, _s) in FLATPAKS.items():
            it = st['items'].get(name, {})
            if name in p:
                if app not in have and flatpak_commit(app):
                    if sh(['flatpak', 'mask', '--user', app], timeout=60).returncode == 0:
                        st['items'].setdefault(name, {})['kit_mask'] = True
                        log(f'{name}: pinned, flatpak masked')
            elif it.get('kit_mask'):
                if app not in have or sh(['flatpak', 'mask', '--user', '--remove', app], timeout=60).returncode == 0:
                    it.pop('kit_mask', None)
                    log(f'{name}: unpinned, flatpak mask removed')
    except Exception as e:
        log(f'sync_masks: {e}')


def update_flatpak(name, st, ups, force=False):
    app, system = FLATPAKS[name]
    it = st['items'].setdefault(name, {})
    it['last_check'] = int(time.time())
    if app not in ups or (ups[app] in it.get('bad', []) and not force):
        return None
    old, oldv = flatpak_commit(app), flatpak_version(app)
    if not old:
        return None
    r = sh(['flatpak', 'update', '--user', '-y', '--noninteractive', app], timeout=1800)
    newc, newv = flatpak_commit(app), flatpak_version(app)
    if r.returncode != 0 or newc == old:
        return {'name': name, 'from': oldv, 'to': newv, 'status': 'error', 'detail': 'flatpak update failed: ' + (r.stderr or r.stdout).strip()[-200:]}
    it.update(prev_commit=old, prev_label=oldv or old[:10], label=newv or newc[:10], installed=newc, last_update=int(time.time()))
    log(f'{name}: {oldv or old[:10]} -> {newv or newc[:10]}')
    ok, detail = boot_test(name, system)
    if ok:
        log(f'{name}: OK ({detail})')
        return {'name': name, 'from': oldv, 'to': newv or newc[:10], 'status': 'updated', 'detail': detail}
    log(f'{name}: TEST FAILED ({detail}), rolling back')
    rb = rollback(name, st, pin=False)
    it.setdefault('bad', []).append(newc)
    return {'name': name, 'from': oldv, 'to': newv or newc[:10], 'status': 'rolled_back' if rb else 'failed', 'detail': detail}


def update_backend(st):
    """EmuDeck's scripts: moved forward here (weekly) instead of by a `git pull` in every launcher at game start"""
    b = HOME / '.config/EmuDeck/backend'
    if not (b / '.git').is_dir():
        return None
    it = st['items'].setdefault('emudeck-backend', {})
    it['last_check'] = int(time.time())
    br = sh(['git', '-C', str(b), 'rev-parse', '--abbrev-ref', 'HEAD']).stdout.strip()
    old = sh(['git', '-C', str(b), 'rev-parse', 'HEAD']).stdout.strip()
    if sh(['git', '-C', str(b), 'fetch', '-q', 'origin', br], timeout=180).returncode != 0:
        return None
    new = sh(['git', '-C', str(b), 'rev-parse', 'FETCH_HEAD']).stdout.strip()
    if not new or new == old or new in it.get('bad', []):
        return None
    if sh(['git', '-C', str(b), 'merge', '-q', '--ff-only', 'FETCH_HEAD']).returncode != 0:
        return {'name': 'emudeck-backend', 'from': old[:8], 'to': new[:8], 'status': 'error', 'detail': 'not a fast-forward (local changes?), left as it was'}
    bad = [str(f.name) for f in (b / 'functions').rglob('*.sh') if sh(['bash', '-n', str(f)]).returncode != 0]
    if bad:
        sh(['git', '-C', str(b), 'reset', '-q', '--hard', old])
        it.setdefault('bad', []).append(new)
        return {'name': 'emudeck-backend', 'from': old[:8], 'to': new[:8], 'status': 'rolled_back', 'detail': 'script check failed: ' + ', '.join(bad[:5])}
    it.update(prev=old, label=new[:8], prev_label=old[:8], last_update=int(time.time()))
    h = HOME / '.local/share/eflix/decksync-hooks.sh'
    if h.exists():
        sh([str(h)], timeout=120)
    log(f'emudeck-backend: {old[:8]} -> {new[:8]}')
    return {'name': 'emudeck-backend', 'from': old[:8], 'to': new[:8], 'status': 'updated', 'detail': 'scripts check OK'}


def no_launch_pull():
    """EmuDeck's launchers run `git pull` on its scripts at every game start (slow, and offline it hangs). Point the
    branch at itself, so that pull is an instant no-op; update_backend() fetches from origin explicitly instead."""
    b = HOME / '.config/EmuDeck/backend'
    if not (b / '.git').is_dir():
        return
    br = sh(['git', '-C', str(b), 'rev-parse', '--abbrev-ref', 'HEAD']).stdout.strip()
    if br and br != 'HEAD' and sh(['git', '-C', str(b), 'config', f'branch.{br}.remote']).stdout.strip() != '.':
        sh(['git', '-C', str(b), 'config', f'branch.{br}.remote', '.'])
        sh(['git', '-C', str(b), 'config', f'branch.{br}.merge', f'refs/heads/{br}'])
        log('EmuDeck launchers: game-start `git pull` is now a no-op (scripts update here, weekly)')


def rollback(name, st, pin=True):
    it = st['items'].setdefault(name, {})
    ok = False
    if name in APPIMAGES:
        path = APPS / APPIMAGES[name][0]
        prev = PREV / name / (path.name + '.prev')
        if prev.exists():
            tmp = path.with_name('.' + path.name + '.rb')
            shutil.copy2(prev, tmp)
            os.replace(tmp, path)
            it['installed'] = None
            it['label'] = it.get('prev_label', 'previous')
            ok = True
    elif name in FLATPAKS and it.get('prev_commit'):
        r = sh(['flatpak', 'update', '--user', '-y', '--noninteractive', '--commit=' + it['prev_commit'], FLATPAKS[name][0]], timeout=1800)
        ok = r.returncode == 0
        if ok:
            it['label'] = it.get('prev_label', 'previous'); it['installed'] = it['prev_commit']
    elif name == 'emudeck-backend' and it.get('prev'):
        ok = sh(['git', '-C', str(HOME / '.config/EmuDeck/backend'), 'reset', '-q', '--hard', it['prev']]).returncode == 0
    log(f'{name}: rollback ' + ('done' if ok else 'NOT possible (nothing kept)'))
    if ok and pin:
        it['pinned'] = 'rolled back by hand on ' + time.strftime('%F') + ' (unpin to let it update again)'
    return ok


# ---------------------------------------------------------------- update pop-ups off
def _ini_set(path, section, key, val):
    """set key=val in [section] of an ini, keeping everything else; True if changed"""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return False
    out, sec, done, found_sec = [], None, False, False
    sep = ' = ' if any(re.match(r'^[^=\[]+ = ', l) for l in lines[:50]) else '='
    for l in lines:
        m = re.match(r'^\[(.+)\]\s*$', l)
        if m:
            if sec == section and not done:
                out.append(f'{key}{sep}{val}'); done = True
            sec = m.group(1)
            found_sec = found_sec or sec == section
        elif sec == section and re.match(r'^\s*' + re.escape(key) + r'\s*=', l):
            if l.split('=', 1)[1].strip() == val:
                return False
            l = f'{key}{sep}{val}'; done = True
        out.append(l)
    if not done:
        if sec == section:
            out.append(f'{key}{sep}{val}')
        elif not found_sec:
            out += ['', f'[{section}]', f'{key}{sep}{val}']
        else:
            return False
    _bak(path)
    path.write_text('\n'.join(out) + '\n')
    return True


def _bak(path):
    b = path.with_name(path.name + '.bak-eflix-noupdate')
    if not b.exists():
        shutil.copy2(path, b)


def _sub(path, pattern, repl):
    try:
        s = path.read_text()
    except OSError:
        return False
    n = re.sub(pattern, repl, s, flags=re.M)
    if n == s:
        return False
    _bak(path)
    path.write_text(n)
    return True


def quiet():
    """switch every in-app update check/pop-up off; each file only while its program is closed"""
    progs = []                                   # process names + program paths only (never whole command lines)
    for l in sh(['ps', '-eo', 'comm=,args='], timeout=20).stdout.splitlines():
        parts = l.split(None, 2)
        if parts:
            progs.append(parts[0].lower())
            if len(parts) > 1:
                progs.append(os.path.basename(parts[1]).lower())
    def closed(*names):
        return not any(n.lower() in pr for pr in progs for n in names)
    done = []
    C = HOME / '.config'
    if closed('DuckStation', 'duckstation'):
        for f in [HOME / '.local/share/duckstation/settings.ini']:
            if f.exists() and _ini_set(f, 'AutoUpdater', 'CheckAtStartup', 'false'): done.append('DuckStation')
    if closed('pcsx2'):
        f = C / 'PCSX2/inis/PCSX2.ini'
        if f.exists() and _ini_set(f, 'AutoUpdater', 'CheckAtStartup', 'false'): done.append('PCSX2')
    if closed('Cemu'):
        f = C / 'Cemu/settings.xml'
        if f.exists() and _sub(f, r'<check_update>true</check_update>', '<check_update>false</check_update>'): done.append('Cemu')
    if closed('rpcs3', 'RPCS3'):
        for f in [C / 'rpcs3/GuiConfigs/CurrentSettings.ini', HOME / '.var/app/net.rpcs3.RPCS3/config/rpcs3/GuiConfigs/CurrentSettings.ini']:
            if f.exists() and _ini_set(f, 'Meta', 'checkUpdateStart', 'false'): done.append('RPCS3')
    if closed('azahar'):
        f = C / 'azahar-emu/qt-config.ini'
        if f.exists():
            ch = _sub(f, r'^(Updater\\)?check_for_update_on_start=true$', lambda m: (m.group(1) or '') + 'check_for_update_on_start=false')
            ch |= _sub(f, r'^(Updater\\)?check_for_update_on_start\\default=true$', lambda m: (m.group(1) or '') + 'check_for_update_on_start\\default=false')
            if ch: done.append('Azahar')
    if closed('Eden', 'eden'):
        for f in [C / 'eden/qt-config.ini']:
            if f.exists():
                ch = _sub(f, r'^check_for_updates=true$', 'check_for_updates=false')
                ch |= _sub(f, r'^check_for_updates\\default=true$', lambda m: 'check_for_updates\\default=false')
                if ch: done.append('Eden')
    if closed('ES-DE', 'es-de'):
        f = HOME / 'ES-DE/settings/es_settings.xml'
        if f.exists():
            if 'ApplicationUpdaterFrequency' not in f.read_text():      # not set = ES-DE's default: check at every start
                _bak(f); f.write_text(f.read_text().rstrip('\n') + '\n<string name="ApplicationUpdaterFrequency" value="never" />\n'); done.append('ES-DE')
            elif _sub(f, r'<string name="ApplicationUpdaterFrequency" value="[^"]*" />', '<string name="ApplicationUpdaterFrequency" value="never" />'): done.append('ES-DE')
    if closed('PPSSPP'):
        for f in (HOME / '.var/app/org.ppsspp.PPSSPP').rglob('ppsspp.ini'):
            if _sub(f, r'^CheckForNewVersion = True$', 'CheckForNewVersion = False'): done.append('PPSSPP')
    if closed('Vita3K'):
        f = C / 'Vita3K/config.yml'            # Vita3K: check-for-updates-mode 0 = off (1 = prompt, the default)
        if f.exists():
            s = f.read_text(); n = s
            for k, v in (('check-for-updates', 'false'), ('check-for-updates-mode', '0')):
                if re.search(r'^' + k + r':', n, re.M):
                    n = re.sub(r'^' + k + r':.*$', k + ': ' + v, n, flags=re.M)
                else:
                    n = n.rstrip('\n') + '\n' + k + ': ' + v + '\n'
            if n != s:
                _bak(f); f.write_text(n); done.append('Vita3K')
    if closed('xemu'):
        for f in (HOME / '.var/app/app.xemu.xemu').rglob('xemu.toml'):
            s = f.read_text()
            if 'check = false' not in s:
                _bak(f)
                if re.search(r'^\[general\.updates\]', s, re.M):
                    s = re.sub(r'(^\[general\.updates\][^\[]*?)^check = true', r'\1check = false', s, flags=re.M | re.S)
                else:
                    s = s.rstrip('\n') + '\n\n[general.updates]\ncheck = false\n'
                f.write_text(s); done.append('xemu')
    no_launch_pull()
    if done:
        log('update pop-ups off: ' + ', '.join(sorted(set(done))))
    return done


# ---------------------------------------------------------------- run
def report(results, st):
    url = conf()['ALERT_URL'].strip()
    week = time.time() - st.get('last_report', 0) > 6 * 86400
    if not url or not (results or week):
        return
    body = json.dumps({'host': 'Steam Deck ' + os.uname().nodename, 'results': results, 'ts': int(time.time())}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, body, {'Content-Type': 'application/json', 'User-Agent': UA['User-Agent']}), timeout=20).read()
        st['last_report'] = time.time()
    except Exception as e:
        log(f'alert not sent: {e}')


def gate(st, c):
    """True when the Deck is idle enough to update (auto runs only)"""
    now = time.time()
    if now - st.get('last_seen', 0) > 50 * 60:          # we were asleep/off: count awake time from now
        st['woke'] = now
    st['last_seen'] = now
    b = busy()
    if b:
        st['last_busy'] = now
        return f'busy ({b})'
    if now - st.get('woke', now) < 30 * 60:
        return 'just woke up'
    if now - st.get('last_busy', 0) < 45 * 60:
        return 'played in the last 45 min'
    if c['NEED_AC'] == '1':
        try:
            if Path('/sys/class/power_supply/ACAD/online').read_text().strip() != '1':
                return 'on battery'
        except OSError:
            pass
    return None


def main():
    a = sys.argv[1:] or ['status']
    st = load()
    c = conf()
    p = pins(st)
    if a[0] == 'quiet':
        print(', '.join(quiet()) or 'all quiet already'); return
    if a[0] in ('pin', 'unpin', 'rollback', 'test') and len(a) < 2:
        print('which one? names: ' + ' '.join(list(APPIMAGES) + list(FLATPAKS) + ['emudeck-backend'])); return
    if a[0] == 'pin':
        st['items'].setdefault(a[1], {})['pinned'] = 'pinned by hand on ' + time.strftime('%F'); sync_masks(pins(st), st); save(st); print('pinned', a[1]); return
    if a[0] == 'unpin':
        st['items'].setdefault(a[1], {}).pop('pinned', None); st['items'][a[1]].pop('bad', None); sync_masks(pins(st), st); save(st)
        if a[1] in PINS: print(f'{a[1]} is a kit default pin: add UNPIN="{a[1]}" to {CONF} to lift it')
        else: print('unpinned', a[1])
        return
    if a[0] == 'rollback':
        ok = rollback(a[1], st); save(st); print('rolled back' if ok else 'nothing kept to roll back to'); return
    if a[0] == 'test':
        n = a[1]
        sysname = APPIMAGES[n][4] if n in APPIMAGES else FLATPAKS[n][1]
        print(boot_test(n, sysname)); return
    if a[0] == 'status':
        for n in list(APPIMAGES) + list(FLATPAKS) + ['emudeck-backend']:
            it = st['items'].get(n, {})
            lc = time.strftime('%F', time.localtime(it['last_check'])) if it.get('last_check') else 'never'
            print(f"{n:15} {it.get('label', '?'):28} checked {lc:10} " + (f"PINNED: {p[n]}" if n in p else '') +
                  (f" kept: {it['prev_label']}" if it.get('prev_label') else '') + (f" skipped versions: {len(it['bad'])}" if it.get('bad') else ''))
        print('log:', LOG); return
    if a[0] not in ('auto', 'run'):
        print(__doc__); return
    import fcntl
    D.mkdir(parents=True, exist_ok=True)
    lock = open(D / '.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    names = a[1:]
    if a[0] == 'auto':
        try:
            quiet()                  # every tick: cheap, only touches closed programs, undoes an EmuDeck settings reset
        except Exception as e:
            log(f'quiet: {e}')
        sync_masks(p, st)            # pinned flatpaks stay masked (cheap: one `flatpak mask` call when nothing changes)
        why = gate(st, c)
        save(st)
        if why:
            return
    elif busy():
        print('a game/emulator is open (%s), not now' % busy()); return
    quiet()
    days = int(c['DAYS'] or 7)
    def due(n):
        if names:
            return n in names
        last = st['items'].get(n, {}).get('last_check', 0)
        return n not in p and time.time() - last > SLOW.get(n, days) * 86400 - 3600
    todo = [n for n in list(APPIMAGES) + list(FLATPAKS) + ['emudeck-backend'] if due(n)]
    if not todo:
        report([], st); save(st); return
    try:
        get('https://api.github.com/rate_limit', timeout=15)
    except Exception:
        log('offline, skipped'); save(st); return
    log('checking: ' + ' '.join(todo))
    results = []
    ups = flatpak_updates() if any(n in FLATPAKS for n in todo) else {}
    for n in todo:
        if a[0] == 'auto' and busy():
            log('someone started playing, stopping here'); break
        try:
            if n in APPIMAGES:
                r = update_appimage(n, st, force=bool(names))
            elif n in FLATPAKS:
                r = update_flatpak(n, st, ups, force=bool(names))
            else:
                r = update_backend(st)
        except Exception as e:
            st['items'].setdefault(n, {})['last_check'] = int(time.time())
            r = {'name': n, 'status': 'error', 'detail': str(e)[:300]}
            log(f'{n}: error {e}')
        if r:
            results.append(r)
        save(st)
    if not results:
        log('everything up to date')
    report(results, st)
    save(st)


if __name__ == '__main__':
    main()
