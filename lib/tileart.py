#!/usr/bin/env python3
"""E-Flix: Steam library art (cover, wide, hero, logo, icon) for the 'E-Flix Play' and 'Moonlight' tiles. Idempotent.
   tileart.py            Steam running: apply through the Steam client (shows at once, no restart); applied once per tile
                         Steam not running: write the grid files + set the icon in shortcuts.vdf (backup first)
   tileart.py --force    apply again even if already done
Art from ~/.local/share/eflix/art/{play,moonlight} (made by the kit's tools/make-tile-art.py). stdlib only."""
import base64, glob, json, os, shutil, struct, subprocess, sys, time

E = os.path.expanduser('~/.local/share/eflix/')
sys.path.insert(0, E)
ART_VERSION = '1'          # bump when the art changes, so the next run re-applies it
FILES = {0: '_p.png', 3: '_w.png', 1: '_hero.png', 2: '_logo.png'}      # Steam asset types: capsule, wide, hero, logo
GRID = {0: 'p.png', 3: '.png', 1: '_hero.png', 2: '_logo.png'}


def which(name):
    """Art folder for a shortcut name, or None (only these two tiles are touched)."""
    n = (name or '').strip().lower()
    if n == 'e-flix play':
        return 'play'
    if n == 'moonlight' or n.startswith('moonlight ') or n == 'moonlight game streaming':
        return 'moonlight'
    return None


def steam_running():
    try:
        return subprocess.run(['pgrep', '-x', 'steam'], capture_output=True).returncode == 0
    except Exception:
        return False


# ---------------- online: through the Steam client ----------------
def online(force):
    from steamjs import run
    apps = run('return collectionStore.allAppsCollection.allApps.filter(a=>a.app_type==1073741824)'
               '.map(a=>[a.appid,a.display_name]);')
    done = []
    for appid, name in apps:
        kind = which(name)
        if not kind:
            continue
        A = E + 'art/%s/' % kind
        mark = A + '.applied-%d' % appid
        if not force and os.path.exists(mark) and open(mark).read().strip() == ART_VERSION:
            continue
        for t, suf in FILES.items():
            f = A + kind + suf
            if os.path.exists(f):
                b = base64.b64encode(open(f, 'rb').read()).decode()
                run('await SteamClient.Apps.SetCustomArtworkForApp(%d, "%s", "png", %d); return 1;' % (appid, b, t))
        icon = A + kind + '_icon.png'
        if os.path.exists(icon):
            run('SteamClient.Apps.SetShortcutIcon(%d, %s); return 1;' % (appid, json.dumps(icon)))
        open(mark, 'w').write(ART_VERSION)
        done.append(name)
    return done


# ---------------- offline: files + binary shortcuts.vdf ----------------
def vdf_load(b, i=0):
    """Binary VDF map -> list of [key, type, value] (order kept); returns (items, next index)."""
    items = []
    while True:
        t = b[i]; i += 1
        if t == 0x08:
            return items, i
        j = b.index(b'\0', i); key = b[i:j].decode('utf-8', 'replace'); i = j + 1
        if t == 0x00:
            v, i = vdf_load(b, i)
        elif t == 0x01:
            j = b.index(b'\0', i); v = b[i:j]; i = j + 1
        elif t == 0x02:
            v = struct.unpack_from('<i', b, i)[0]; i += 4
        elif t == 0x07:
            v = struct.unpack_from('<Q', b, i)[0]; i += 8
        else:
            raise ValueError('vdf type %d' % t)
        items.append([key, t, v])


def vdf_dump(items):
    out = bytearray()
    for key, t, v in items:
        out += bytes([t]) + key.encode() + b'\0'
        if t == 0x00:
            out += vdf_dump(v)
        elif t == 0x01:
            out += v + b'\0'
        elif t == 0x02:
            out += struct.pack('<i', v)
        elif t == 0x07:
            out += struct.pack('<Q', v)
    return bytes(out + b'\x08')


def get(items, key):
    for k, t, v in items:
        if k.lower() == key.lower():
            return v
    return None


def offline(force):
    done = []
    for path in glob.glob(os.path.expanduser('~/.local/share/Steam/userdata/*/config/shortcuts.vdf')):
        raw = open(path, 'rb').read()
        root, end = vdf_load(raw, 0)
        if vdf_dump(root) != raw[:end]:               # unknown layout: don't touch it
            print('shortcuts.vdf: round trip differs, left alone', file=sys.stderr)
            continue
        changed = False
        grid = os.path.join(os.path.dirname(path), 'grid')
        for _, _, sc in (get(root, 'shortcuts') or []):
            an = get(sc, 'AppName') or get(sc, 'appname')
            name = an.decode('utf-8', 'replace') if isinstance(an, bytes) else ''
            kind = which(name)
            appid = get(sc, 'appid')
            if not kind or appid is None:
                continue
            appid &= 0xffffffff
            A = E + 'art/%s/' % kind
            os.makedirs(grid, exist_ok=True)
            for t, suf in FILES.items():
                if os.path.exists(A + kind + suf):
                    shutil.copyfile(A + kind + suf, os.path.join(grid, '%d%s' % (appid, GRID[t])))
            icon = A + kind + '_icon.png'
            for it in sc:
                if it[0].lower() == 'icon' and it[1] == 0x01 and os.path.exists(icon) and it[2] != icon.encode():
                    it[2] = icon.encode(); changed = True
            done.append(name)
        if changed and not steam_running():           # Steam rewrites the file on exit: only while it's closed
            bak = path + '.bak-tileart-' + time.strftime('%Y%m%d-%H%M%S')
            shutil.copy2(path, bak)
            tmp = path + '.tmp-tileart'
            open(tmp, 'wb').write(vdf_dump(root) + raw[end:])
            os.replace(tmp, path)
    return done


if __name__ == '__main__':
    force = '--force' in sys.argv
    if steam_running() and '--offline' not in sys.argv:
        try:
            res = online(force)
        except (Exception, SystemExit) as e:          # Steam UI not up yet (boot, Desktop Mode): grid files only
            print('steam client not reachable (%s): files only' % type(e).__name__, file=sys.stderr)
        else:
            print(json.dumps({'mode': 'steam', 'applied': res}))
            sys.exit(0)
    print(json.dumps({'mode': 'files', 'applied': offline(force)}))
