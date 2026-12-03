#!/usr/bin/env python3
"""E-Flix: Switch mod pack for Eden (E-Flix Deck Kit).

Copies the kit's hand-picked, emulator-tested patches (switch-mods/, small .pchtxt text patches) into Eden's
mod folder. A patch only loads when it matches the game's exact version, so a patch for another version simply
does nothing. Mods marked off in catalog.txt are installed switched off; flip any of them in Eden:
right-click the game > Properties > Add-Ons. Your own choices are never changed after the first install.

  switchmods.py            install / update (skips while Eden is open; runs again next time)
  switchmods.py list       show what is installed and on/off
  switchmods.py json       status for the E-Flix Mods menu (Decky)
  switchmods.py set <title id> <mod> on|off
"""
import json, os, re, shutil, subprocess, sys

HOME = os.path.expanduser('~')
KIT = os.path.join(HOME, '.local/share/eflix-kit/switch-mods')
CFG = os.path.join(HOME, '.config/eden/qt-config.ini')
STATE = os.path.join(HOME, '.local/share/eflix/decksync-data/switchmods.json')


def eden_running():
    """True if Eden is open (it rewrites its config on exit). Looks at program names, not whole command lines."""
    for pid in os.listdir('/proc'):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            argv0 = open(f'/proc/{pid}/cmdline', 'rb').read().split(b'\0')[0].decode(errors='ignore')
            comm = open(f'/proc/{pid}/comm').read().strip()
        except OSError:
            continue
        b = os.path.basename(argv0).lower()
        if comm.lower() in ('eden', 'eden-cli') or b in ('eden', 'eden-cli') or (b.startswith('eden') and b.endswith('.appimage')):
            return True
    return False


def read_ini():
    with open(CFG, encoding='utf-8') as f:
        return f.read().split('\n')


def load_dir(lines):
    for l in lines:
        if l.startswith('load_directory='):
            v = l.split('=', 1)[1].strip()
            if v:
                return v
    return os.path.join(HOME, '.local/share/eden/load')


def same_tree(a, b):
    try:
        fa = sorted(os.path.relpath(os.path.join(r, f), a) for r, _, fs in os.walk(a) for f in fs)
        fb = sorted(os.path.relpath(os.path.join(r, f), b) for r, _, fs in os.walk(b) for f in fs)
        return fa == fb and all(open(os.path.join(a, x), 'rb').read() == open(os.path.join(b, x), 'rb').read() for x in fa)
    except OSError:
        return False


def catalog():
    out = []
    with open(os.path.join(KIT, 'catalog.txt'), encoding='utf-8') as f:
        for l in f:
            p = l.rstrip('\n').split('|')
            if len(p) >= 3 and re.fullmatch(r'[0-9A-F]{16}', p[0]):
                out.append((p[0], p[1], p[2] == '1'))
    return out


def _section(lines):
    try:
        s = lines.index('[DisabledAddOns]')
    except ValueError:
        lines = lines + ['', '[DisabledAddOns]', 'size=0']
        s = len(lines) - 2
    e = s + 1
    while e < len(lines) and not lines[e].startswith('['):
        e += 1
    return lines, s, e


def _parse(lines, s, e):
    """[DisabledAddOns] (QSettings array, 1-based) -> [[title_id, title_default, [names]], ...]"""
    kv = {}
    for l in lines[s + 1:e]:
        if '=' in l:
            k, v = l.split('=', 1)
            kv[k] = v
    out = []
    for i in range(1, int(kv.get('size', '0') or 0) + 1):
        n = int(kv.get(f'{i}\\disabled\\size', '0') or 0)
        out.append([kv.get(f'{i}\\title_id', '0'), kv.get(f'{i}\\title_id\\default', 'false'),
                    [kv.get(f'{i}\\disabled\\{j}\\d', '') for j in range(1, n + 1)]])
    return out


def _write(lines, s, e, entries):
    body = []
    for i, (tid, dflt, names) in enumerate(entries, 1):
        for j, nm in enumerate(names, 1):
            body += [f'{i}\\disabled\\{j}\\d={nm}', f'{i}\\disabled\\{j}\\d\\default=false']
        body += [f'{i}\\disabled\\size={len(names)}', f'{i}\\title_id={tid}', f'{i}\\title_id\\default={dflt}']
    body.append(f'size={len(entries)}')
    blank = [''] if e < len(lines) else []
    return lines[:s + 1] + body + blank + lines[e:]


def disabled_names(lines, tid_hex):
    lines, s, e = _section(lines)
    tid = str(int(tid_hex, 16))
    return next((n for t, _, n in _parse(lines, s, e) if t == tid), [])


def set_state(lines, tid_hex, name, on):
    """Switch one mod on/off for a title in Eden's disabled add-ons list. Returns new lines."""
    lines, s, e = _section(lines)
    tid = str(int(tid_hex, 16))
    entries = _parse(lines, s, e)
    ent = next((x for x in entries if x[0] == tid), None)
    if ent is None:
        if on:
            return lines
        ent = [tid, 'false', []]; entries.append(ent)
    if on and name in ent[2]:
        ent[2] = [n for n in ent[2] if n != name]
    elif not on and name not in ent[2]:
        ent[2].append(name)
    else:
        return lines
    return _write(lines, s, e, entries)


def disable(lines, tid_hex, name):
    return set_state(lines, tid_hex, name, False)


def save_cfg(lines):
    shutil.copy2(CFG, CFG + '.bak-eflix-mods')
    with open(CFG + '.eflix-new', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    os.replace(CFG + '.eflix-new', CFG)


def games():
    g = {}
    try:
        for l in open(os.path.join(KIT, 'games.txt'), encoding='utf-8'):
            p = l.strip().split('|')
            if len(p) == 2 and re.fullmatch(r'[0-9A-F]{16}', p[0]):
                g[p[0]] = p[1]
    except OSError:
        pass
    return g


HELP = [   # plain-words description by mod name (first match wins)
    ('Boot Straight', 'Skips the intro videos at start-up.'),
    ('Blur Removal', 'Removes the blurry edges around the picture.'),
    ('map screen', 'Smoother map screen.'),
    ('Stable 60', 'Steadier, smoother frame rate.'),
    ('Stabilize', 'Steadier frame rate.'),
    ('60 FPS', 'Smoother (60 FPS). Can slow down on heavy scenes.'),
    ('Dynamic Resolution', 'Sharper picture. Can make the game run slower.'),
    ('Level of Detail', 'More detail in the distance. Can make the game run slower.'),
]


def status():
    """Everything the E-Flix Mods menu shows, as JSON."""
    lines = read_ini() if os.path.isfile(CFG) else []
    L = load_dir(lines) if lines else ''
    names = games(); out = {}
    for tid, name, _ in catalog():
        if not (L and os.path.isdir(os.path.join(L, tid, name))):
            continue
        g = out.setdefault(tid, {'tid': tid, 'game': names.get(tid, tid), 'mods': []})
        desc = next((d for k, d in HELP if k.lower() in name.lower()), '')
        ver = re.search(r'\((v[\d.]+)\)', name)
        if ver:
            desc += f' Only for game version {ver.group(1)[1:]}.'
        g['mods'].append({'name': name, 'on': name not in disabled_names(lines, tid), 'desc': desc.strip()})
    return {'eden_open': eden_running(), 'games': sorted(out.values(), key=lambda x: x['game'].lower())}



def main():
    if not (os.path.isdir(KIT) and os.path.isfile(CFG)):
        return 0
    state = {}
    try:
        state = json.load(open(STATE))
    except Exception:
        pass
    mine = set(state.get('installed', []))
    if len(sys.argv) > 1 and sys.argv[1] == 'json':
        print(json.dumps(status())); return 0
    if len(sys.argv) > 4 and sys.argv[1] == 'set':      # set <TID> <mod folder> on|off
        if eden_running():
            print(json.dumps({'ok': False, 'why': 'eden_open'})); return 0
        lines = set_state(read_ini(), sys.argv[2], sys.argv[3], sys.argv[4] == 'on')
        if lines != read_ini():
            save_cfg(lines)
        print(json.dumps({'ok': True})); return 0
    if len(sys.argv) > 1 and sys.argv[1] == 'list':
        lines = read_ini()
        for tid, name, on in catalog():
            d = os.path.join(load_dir(lines), tid, name)
            print(f"{tid}  {'installed' if os.path.isdir(d) else 'missing  '}  {name}")
        return 0
    if eden_running():
        return 0
    lines = read_ini()
    L = load_dir(lines)
    changed_cfg = False; added = []
    for tid, name, on in catalog():
        src = os.path.join(KIT, tid, name)
        dst = os.path.join(L, tid, name)
        key = f'{tid}|{name}'
        if os.path.isdir(dst) and key not in mine and not same_tree(src, dst):
            continue                      # a mod of the same name that isn't ours: leave it alone
        first = key not in mine
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.eflix-new'
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp)
        shutil.rmtree(dst, ignore_errors=True)
        os.rename(tmp, dst)
        if first:
            mine.add(key); added.append(f"{name} ({'on' if on else 'off'})")
            if not on:
                lines = disable(lines, tid, name); changed_cfg = True
    if changed_cfg:
        if eden_running():                # Eden opened meanwhile: it would overwrite us, try next time
            return 0
        save_cfg(lines)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, 'w') as f:
        json.dump({'installed': sorted(mine)}, f, indent=1)
    if added:
        print('switch mods added: ' + ', '.join(added))
    return 0


if __name__ == '__main__':
    sys.exit(main())
