#!/usr/bin/env python3
"""E-Flix per-system performance presets for emulators started from ES-DE (stdlib only).
   perfpreset.py on <owner pid> <rom args...>   set power limit + 60 Hz for the game's system, remember the old values
   perfpreset.py off <owner pid>                put the old values back
Old consoles don't need the Deck's full 15 W, so they get a lower power limit: same speed, much longer battery.
Every console game runs at 60 fps, so the screen runs at 60 Hz too (smoother than 60 fps on a 90 Hz OLED).
On the charger the power limit is left alone. Your own numbers: ~/.config/eflix/perf.conf, e.g.
    psx=8        (watts for a system folder)      OFF=1   (presets off)      HZ=0   (leave the refresh rate alone)"""
import json, os, subprocess, sys, time

E = os.path.expanduser('~/.local/share/eflix')
STATE = os.path.join(E, 'decksync-data', 'perf-%s.json')
PLAYLOG = os.path.join(E, 'decksync-data', 'playlog.jsonl')   # every play session, kept on this Deck only
LIGHT = 6     # watts: 8/16/32-bit consoles, handhelds, arcade
MEDIUM = 10   # PS1, N64, Saturn, Dreamcast, PSP, 3DS
WATTS = {}
for f in ('nes famicom snes sfc gb gbc gba genesis megadrive mastersystem gamegear sega32x segacd pcengine pcenginecd '
          'supergrafx atari2600 atari5200 atari7800 atarilynx ngp ngpc gameandwatch colecovision intellivision vectrex '
          'c64 amiga zxspectrum msx arcade neogeo nds wonderswan wonderswancolor virtualboy').split():
    WATTS[f] = LIGHT
for f in 'psx n64 saturn dreamcast psp n3ds model2 naomi atomiswave'.split():
    WATTS[f] = MEDIUM
# ps2, gc, wii, switch, wiiu, ps3, xbox...: not listed = full power
BUS = ['busctl', '--user']
OBJ = ['com.steampowered.SteamOSManager1', '/com/steampowered/SteamOSManager1', 'com.steampowered.SteamOSManager1.TdpLimit1', 'TdpLimit']
X = ['xprop', '-display', ':0', '-root']
ATOMS = ('GAMESCOPE_DYNAMIC_REFRESH', 'GAMESCOPE_FPS_LIMIT')


def conf():
    out = {}
    try:
        for line in open(os.path.expanduser('~/.config/eflix/perf.conf')):
            if '=' in line and not line.strip().startswith('#'):
                k, v = line.split('=', 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()


def tdp():
    v = run(BUS + ['get-property'] + OBJ)          # "u 15"
    return int(v.split()[1]) if v.startswith('u ') else None


def on_ac():
    for p in ('/sys/class/power_supply/ADP1/online', '/sys/class/power_supply/AC/online', '/sys/class/power_supply/ACAD/online'):
        try:
            return open(p).read().strip() == '1'
        except OSError:
            pass
    return False


def atom(name):
    v = run(X + [name])                             # "NAME(CARDINAL) = 90"
    return int(v.split('=')[1]) if '=' in v else None


def set_atom(name, val):
    run(X + ['-f', name, '32c', '-set', name, str(val)])


def system(args):
    roms = None
    for a in args:
        if '/roms/' in a:
            roms = a.split('/roms/', 1)[1].split('/')[0]
            break
    return roms


def on(owner, args):
    c = conf()
    sysname = system(args)
    if not sysname:
        return
    game = next((os.path.splitext(os.path.basename(a))[0] for a in args if '/roms/' in a), '?')
    old = {'tdp': None, 'atoms': {}, 'start': time.time(), 'system': sysname, 'game': game}
    if c.get('OFF') == '1':
        json.dump(old, open(STATE % owner, 'w')); return
    old.update(tdp=tdp(), atoms={a: atom(a) for a in ATOMS})
    w = c.get(sysname)
    w = int(w) if w and w.isdigit() else WATTS.get(sysname)
    if w and old['tdp'] and not on_ac():
        run(BUS + ['set-property'] + OBJ + ['u', str(max(3, min(w, old['tdp'])))])
    if c.get('HZ', '1') != '0':
        for a in ATOMS:
            if old['atoms'].get(a):
                set_atom(a, 60)
    json.dump(old, open(STATE % owner, 'w'))


def off(owner):
    try:
        old = json.load(open(STATE % owner))
    except (OSError, ValueError):
        return
    if old.get('start'):
        mins = round((time.time() - old['start']) / 60, 1)
        if mins >= 0.5:
            with open(PLAYLOG, 'a') as f:
                f.write(json.dumps({'game': old.get('game'), 'system': old.get('system'), 'minutes': mins,
                                    'at': time.strftime('%Y-%m-%d %H:%M', time.localtime(old['start']))}) + '\n')
    if old.get('tdp'):
        run(BUS + ['set-property'] + OBJ + ['u', str(old['tdp'])])
    for a, v in (old.get('atoms') or {}).items():
        if v:
            set_atom(a, v)
    os.remove(STATE % owner)


def report(days=30):
    """What was played on this Deck (asked for by hand; nothing is ever posted anywhere)."""
    since = time.strftime('%Y-%m-%d', time.localtime(time.time() - days * 86400))
    per = {}
    try:
        for line in open(PLAYLOG):
            r = json.loads(line)
            if r.get('at', '') >= since:
                k = (r.get('game'), r.get('system'))
                t = per.setdefault(k, [0, 0, ''])
                t[0] += r.get('minutes', 0); t[1] += 1; t[2] = max(t[2], r.get('at', ''))
    except (OSError, ValueError):
        pass
    print('Last %d days on this Deck: %d game(s), %.1f h' % (days, len(per), sum(v[0] for v in per.values()) / 60))
    for (g, sy), (m, n, last) in sorted(per.items(), key=lambda x: -x[1][0]):
        print('  %6.1f h  %3d x  last %s  %s [%s]' % (m / 60, n, last, g, sy))


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'on':
            on(sys.argv[2], sys.argv[3:])
        elif sys.argv[1] == 'off':
            off(sys.argv[2])
        elif sys.argv[1] == 'report':
            report(int(sys.argv[2]) if len(sys.argv) > 2 else 30)
    except Exception:
        pass        # never get in the way of a game
