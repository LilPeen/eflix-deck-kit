#!/usr/bin/env python3
"""E-Flix Deck Kit: best-known Steam Deck settings for games you have installed.
Sets Steam's per-game performance profile (frame cap, refresh rate, power limit), adds Lossless Scaling frame
generation to a few heavy games (only if lsfg-vk is set up), and points known-picky games at GE-Proton.
Steam must be closed (kit.sh handles that). Backups: config.vdf / localconfig.vdf .bak-eflix-<date> (first run of the day).
Safe to re-run any time (the 'E-Flix Game Settings' button does exactly that)."""
import os, re, shutil, sys, time
ST = os.path.expanduser('~/.local/share/Steam')
CFG = ST + '/config/config.vdf'
STAMP = time.strftime('%Y%m%d')
# ---- text VDF (KeyValues) ----
def tok(s):
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in ' \t\r\n': i += 1
        elif s.startswith('//', i): i = s.index('\n', i) if '\n' in s[i:] else n
        elif c in '{}': yield c; i += 1
        elif c == '"':
            j = i + 1; out = []
            while s[j] != '"':
                if s[j] == '\\' and j + 1 < n: out.append(s[j:j + 2]); j += 2
                else: out.append(s[j]); j += 1
            yield ('s', ''.join(out)); i = j + 1
        else:
            j = i
            while j < n and s[j] not in ' \t\r\n{}"': j += 1
            yield ('s', s[i:j]); i = j
def parse(s):
    it = tok(s)
    def obj():
        d = {}
        for t in it:
            if t == '}': return d
            k = t[1]; v = next(it)
            d[k] = obj() if v == '{' else v[1]
        return d
    return obj()
def dump(d, ind=0):
    out = []
    for k, v in d.items():
        if isinstance(v, dict):
            out.append('\t' * ind + '"%s"\n' % k + '\t' * ind + '{\n' + dump(v, ind + 1) + '\t' * ind + '}\n')
        else:
            out.append('\t' * ind + '"%s"\t\t"%s"\n' % (k, v))
    return ''.join(out)
def path(d, *ks):
    for k in ks: d = d.setdefault(k, {})
    return d
# ---- protobuf (varint fields) ----
def rv(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1; r |= (x & 0x7f) << s; s += 7
        if x < 0x80: return r, i
def wv(v):
    o = b''
    while True:
        x = v & 0x7f; v >>= 7
        if v: o += bytes([x | 0x80])
        else: return o + bytes([x])
def pb_decode(h):
    b = bytes.fromhex(h) if h else b''; i = 0; f = {}
    while i < len(b):
        k, i = rv(b, i); fn, wt = k >> 3, k & 7
        if wt == 0: v, i = rv(b, i); f[fn] = ('v', v)
        elif wt == 2: l, i = rv(b, i); f[fn] = ('b', b[i:i + l]); i += l
        elif wt == 5: f[fn] = ('f', b[i:i + 4]); i += 4
        elif wt == 1: f[fn] = ('d', b[i:i + 8]); i += 8
    return f
def pb_encode(f):
    o = b''
    for fn in sorted(f):
        t, v = f[fn]
        if t == 'v': o += wv(fn << 3 | 0) + wv(v)
        elif t == 'b': o += wv(fn << 3 | 2) + wv(len(v)) + v
        elif t == 'f': o += wv(fn << 3 | 5) + v
        elif t == 'd': o += wv(fn << 3 | 1) + v
    return o.hex()
# ---- the plan: appid -> (fps cap or 'off', refresh Hz, TDP W or None, launch options, proton) ----
# Tuned on a Deck OLED (90 Hz). On an LCD Deck (60 Hz max) refresh is clamped and matched to the cap.
LSFG = '~/lsfg %command%'
GE = 'GE'   # newest GE-Proton installed
PLAN = {
 2072450: (40, 80, 10, LSFG, None), 1237320: (40, 80, 11, LSFG, None), 524220: (45, 90, None, LSFG, None),
 414340: (40, 80, None, LSFG, None), 1623730: (40, 80, None, LSFG, None), 294860: ('off', None, None, LSFG, None),
 1608070: (50, 50, 9, None, None), 2238900: (50, 50, 8, None, None), 745920: (50, 50, 8, None, None),
 424840: (45, 90, None, None, None), 553420: (60, 60, 8, None, None),
 1778820: (60, 60, None, None, None), 1364780: (60, 60, 9, None, None), 2492040: (60, 60, None, None, GE),
 1384160: (60, 60, None, None, None), 678950: (60, 60, None, '%command% -eac-nop-loaded', GE), 357190: (60, 60, None, None, None),
 2486820: (60, 60, None, None, None), 2131630: (60, 60, None, None, None), 3405340: (60, 60, None, None, None),
 1113000: (60, 60, None, None, GE), 2996040: (60, 60, None, None, None), 1313140: (60, 60, None, None, None),
 1337520: (60, 60, 6, None, None), 1150530: (60, 60, None, None, None)}
for a in (1140170, 1685750, 247080, 360740, 1304280, 1369630, 674520, 858710, 460950, 553310, 1798010, 1798020, 1173200,
          606150, 94400, 1634080, 261570, 400910, 464060, 245170, 105600, 1281930, 1132980, 1274600, 237930):
    PLAN.setdefault(a, (60, 60, None, None, None))


def installed_apps():
    libs = [ST + '/steamapps']
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', open(ST + '/steamapps/libraryfolders.vdf').read()):
            libs.append(m.group(1) + '/steamapps')
    except OSError:
        pass
    ids = set()
    for l in set(libs):
        try:
            for f in os.listdir(l):
                m = re.match(r'appmanifest_(\d+)\.acf$', f)
                if m: ids.add(int(m.group(1)))
        except OSError:
            pass
    return ids


def newest_ge():
    try:
        tools = [t for t in os.listdir(ST + '/compatibilitytools.d') if t.startswith('GE-Proton')]
    except OSError:
        return None
    key = lambda t: [int(x) for x in re.findall(r'\d+', t)]
    return sorted(tools, key=key)[-1] if tools else None


def main():
    lcd = open('/sys/class/dmi/id/product_name').read().strip() == 'Jupiter' if os.path.exists('/sys/class/dmi/id/product_name') else False
    have = installed_apps()
    todo = {a: p for a, p in PLAN.items() if a in have}
    lsfg_ok = os.path.exists(os.path.expanduser('~/lsfg')) and any(
        os.path.exists(l + '/common/Lossless Scaling/Lossless.dll') for l in [ST + '/steamapps'])
    ge = newest_ge()
    if not todo:
        print('No games from the E-Flix list are installed yet. Run the button again after installing games.'); return
    users = [u for u in os.listdir(ST + '/userdata') if u.isdigit() and u != '0'] if os.path.isdir(ST + '/userdata') else []
    for p in [CFG] + [ST + '/userdata/%s/config/localconfig.vdf' % u for u in users]:
        if os.path.exists(p) and not os.path.exists(p + '.bak-eflix-' + STAMP):
            shutil.copy(p, p + '.bak-eflix-' + STAMP)
    cfg = parse(open(CFG).read())
    steam = path(cfg, 'InstallConfigStore', 'Software', 'Valve', 'Steam')
    apps = path(steam, 'Perf', 'GameProfiles', 'App')
    for appid, (fps, hz, tdp, launch, proton) in todo.items():
        if lcd and hz:
            hz = min(hz, 60)
            if isinstance(fps, int): fps = min(fps, 60); hz = fps if 40 <= fps <= 60 else 60
        slot = path(apps, str(appid), '0')
        f = pb_decode(slot.get('0', ''))
        f[14] = ('v', 1)
        if fps == 'off': f[10] = ('v', 0)
        elif fps: f[2] = ('v', fps); f[10] = ('v', 1)
        if hz: f[13] = ('v', hz)
        if tdp: f[5] = ('v', tdp); f[11] = ('v', 1)
        slot['0'] = pb_encode(f)
    ctm = path(steam, 'CompatToolMapping')
    gefixed = []
    for appid, p in todo.items():
        if p[4] == GE and ge:
            cur = ctm.get(str(appid), {}).get('name', '') if isinstance(ctm.get(str(appid)), dict) else ''
            if not cur.startswith('GE-Proton') or not os.path.isdir(ST + '/compatibilitytools.d/' + cur):
                ctm[str(appid)] = {'name': ge, 'config': '', 'priority': '250'}; gefixed.append(appid)
    open(CFG, 'w').write(dump(cfg)); parse(open(CFG).read())
    lsfg_set = []
    for u in users:
        lp = ST + '/userdata/%s/config/localconfig.vdf' % u
        if not os.path.exists(lp): continue
        lc = parse(open(lp).read())
        lapps = path(lc, 'UserLocalConfigStore', 'Software', 'Valve', 'Steam', 'apps')
        for appid, (_, _, _, launch, _) in todo.items():
            if not launch or (launch == LSFG and not lsfg_ok): continue
            a = path(lapps, str(appid)); cur = a.get('LaunchOptions', '')
            if '~/lsfg' in cur or '-eac-nop-loaded' in cur: continue
            if not cur: a['LaunchOptions'] = launch
            elif '%command%' in cur and launch == LSFG: a['LaunchOptions'] = cur.replace('%command%', LSFG, 1)
            elif '%command%' not in cur: a['LaunchOptions'] = launch + ' ' + cur
            else: continue
            lsfg_set.append(appid)
        open(lp, 'w').write(dump(lc)); parse(open(lp).read())
    c = os.path.expanduser('~/.config/lsfg-vk/conf.toml')
    if lsfg_ok and os.path.exists(c):
        s = open(c).read()
        s2 = re.sub(r'(?m)^multiplier = 1$', 'multiplier = 2', s); s2 = re.sub(r'(?m)^performance_mode = false$', 'performance_mode = true', s2)
        if s2 != s: open(c, 'w').write(s2)
    print('Tuned %d installed game(s)%s. Launch options added: %d. GE-Proton set: %d.%s' % (
        len(todo), ' (LCD Deck, refresh capped at 60 Hz)' if lcd else '', len(set(lsfg_set)), len(gefixed),
        '' if lsfg_ok else ' (Lossless Scaling frame-gen skipped: own Lossless Scaling on Steam + press Install in the LSFG-VK plugin, then press this button again.)'))


if __name__ == '__main__':
    main()
