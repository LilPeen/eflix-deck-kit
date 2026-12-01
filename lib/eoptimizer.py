#!/usr/bin/env python3
"""E-Optimizer (E-Flix Deck Kit): best Steam Deck settings for every game you have installed.

  plan   look up each installed game (Steam running is fine) -> ~/.local/share/eflix/eoptimizer-plan.json
  apply  write Steam's per-game performance profiles (Steam must be closed; eoptimizer.sh handles it)
  report write the E-Optimizer report page (what was set + recommended in-game graphics settings)

Where the numbers come from, in order:
  1. E-Flix tested: a table of ~50 games tuned by hand on a Deck OLED.
  2. Community: the best-rated report for your Deck model on deckverified.games (same data as the Deck Settings plugin).
  3. Nothing found: the game keeps Steam's defaults.
Per-game profiles you made yourself are never overwritten (E-Optimizer only updates profiles it wrote).
Lossless Scaling frame-gen + GE-Proton are only used for tested games."""
import html, json, os, re, shutil, sys, time, urllib.request, urllib.parse
ST = os.path.expanduser('~/.local/share/Steam')
CFG = ST + '/config/config.vdf'
E = os.path.expanduser('~/.local/share/eflix')
PLAN_F = E + '/eoptimizer-plan.json'
STATE_F = E + '/eoptimizer-state.json'
REPORT_F = E + '/E-Optimizer report.html'
STAMP = time.strftime('%Y%m%d')
API = 'https://deckverified.games/deck-verified/api/v1/game_details?appid=%d&include_external=false'
UA = {'User-Agent': 'eflix-e-optimizer/1.0'}
SKIP_NAME = re.compile(r'Proton|Steam Linux Runtime|Steamworks|Redistributable|SteamVR|Lossless Scaling|Steam Audio|Wallpaper Engine', re.I)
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




def load(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def save(p, o):
    t = p + '.tmp'
    json.dump(o, open(t, 'w'), indent=1)
    os.replace(t, p)


def is_lcd():
    try:
        return open('/sys/class/dmi/id/product_name').read().strip() == 'Jupiter'
    except OSError:
        return False


def installed():
    libs = [ST + '/steamapps']
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', open(ST + '/steamapps/libraryfolders.vdf').read()):
            libs.append(m.group(1) + '/steamapps')
    except OSError:
        pass
    out = {}
    for l in set(libs):
        try:
            names = os.listdir(l)
        except OSError:
            continue
        for f in names:
            m = re.match(r'appmanifest_(\d+)\.acf$', f)
            if not m:
                continue
            try:
                nm = re.search(r'"name"\s+"([^"]*)"', open(os.path.join(l, f), errors='ignore').read()).group(1)
            except Exception:
                nm = m.group(1)
            if not SKIP_NAME.search(nm):
                out[int(m.group(1))] = nm
    return out


def hz_for(fps, lcd):
    lo, hi = (40, 60) if lcd else (45, 90)
    if not fps:
        return None
    for k in (1, 2, 3):
        if lo <= fps * k <= hi:
            return fps * k
    return hi


def community(appid, lcd):
    try:
        r = urllib.request.urlopen(urllib.request.Request(API % appid, headers=UA), timeout=20)
        if r.status != 200:
            return None
        d = json.load(r)
    except Exception:
        return None
    best = None
    for rep in d.get('reports') or []:
        x = rep.get('data') or {}
        dev = (x.get('device') or '').upper()
        if 'STEAM DECK' not in dev:
            continue
        fl = x.get('frame_limit') if str(x.get('disable_frame_limit') or 'Off').lower() == 'off' else None
        tdp = x.get('tdp_limit')
        if not fl and not tdp:
            continue
        rx = rep.get('reactions') or {}
        score = (1 if ('LCD' in dev) == lcd else 0,
                 (rx.get('reactions_thumbs_up') or 0) - (rx.get('reactions_thumbs_down') or 0),
                 rep.get('updated_at') or '')
        if best is None or score > best[0]:
            best = (score, rep, x, fl, tdp)
    if not best:
        return None
    _, rep, x, fl, tdp = best
    try:
        fl = int(fl) if fl else None
    except (TypeError, ValueError):
        fl = None
    try:
        tdp = int(tdp) if tdp and 3 <= int(tdp) <= 15 else None
    except (TypeError, ValueError):
        tdp = None
    if fl and not (20 <= fl <= 90):
        fl = None
    if fl and lcd:
        fl = min(fl, 60)
    if not fl and not tdp:
        return None
    return {'fps': fl, 'hz': hz_for(fl, lcd), 'tdp': tdp, 'url': rep.get('html_url'), 'device': x.get('device'),
            'summary': x.get('summary') or '', 'graphics': x.get('game_graphics_settings') or '',
            'display': x.get('game_display_settings') or '', 'poster': (d.get('metadata') or {}).get('poster')}


def plan():
    lcd = is_lcd()
    games = installed()
    out = []
    for i, (appid, name) in enumerate(sorted(games.items(), key=lambda t: t[1].lower())):
        print('  [%d/%d] %s' % (i + 1, len(games), name), flush=True)
        e = {'appid': appid, 'name': name}
        c = community(appid, lcd)
        if appid in PLAN:
            fps, hz, tdp, launch, proton = PLAN[appid]
            if lcd and hz:
                hz = min(hz, 60)
                if isinstance(fps, int):
                    fps = min(fps, 60)
                    hz = fps if 40 <= fps <= 60 else 60
            e.update(source='tested', fps=fps, hz=hz, tdp=tdp, launch=launch, proton=proton)
            if c:
                e.update(url=c['url'], graphics=c['graphics'], display=c['display'], summary=c['summary'], poster=c['poster'])
        elif c:
            e.update(source='community', **c)
        else:
            e['source'] = 'none'
        out.append(e)
    save(PLAN_F, {'lcd': lcd, 'made': time.strftime('%F %T'), 'games': out})
    n = {k: sum(1 for g in out if g['source'] == k) for k in ('tested', 'community', 'none')}
    print('Found settings for %d of %d games (%d E-Flix tested, %d community).' % (
        n['tested'] + n['community'], len(out), n['tested'], n['community']))


def newest_ge():
    try:
        tools = [t for t in os.listdir(ST + '/compatibilitytools.d') if t.startswith('GE-Proton') and 'aarch64' not in t]
    except OSError:
        return None
    return sorted(tools, key=lambda t: [int(x) for x in re.findall(r'\d+', t)])[-1] if tools else None


def apply():
    P = load(PLAN_F, None)
    if not P:
        print('No plan yet.')
        return
    st = load(STATE_F, {})
    users = [u for u in os.listdir(ST + '/userdata') if u.isdigit() and u != '0'] if os.path.isdir(ST + '/userdata') else []
    for p in [CFG] + [ST + '/userdata/%s/config/localconfig.vdf' % u for u in users]:
        if os.path.exists(p) and not os.path.exists(p + '.bak-eflix-' + STAMP):
            shutil.copy(p, p + '.bak-eflix-' + STAMP)
    cfg = parse(open(CFG).read())
    steam = path(cfg, 'InstallConfigStore', 'Software', 'Valve', 'Steam')
    apps = path(steam, 'Perf', 'GameProfiles', 'App')
    ctm = path(steam, 'CompatToolMapping')
    ge = newest_ge()
    lsfg_ok = os.path.exists(os.path.expanduser('~/lsfg')) and os.path.exists(ST + '/steamapps/common/Lossless Scaling/Lossless.dll')
    for g in P['games']:
        a = str(g['appid'])
        if g['source'] == 'none':
            g['result'] = 'defaults'
            continue
        slot = path(apps, a, '0')
        cur = slot.get('0', '')
        f = pb_decode(cur)
        f[14] = ('v', 1)
        fps = g.get('fps')
        if fps == 'off':
            f[10] = ('v', 0)
        elif fps:
            f[2] = ('v', fps)
            f[10] = ('v', 1)
        if g.get('hz'):
            f[13] = ('v', g['hz'])
        if g.get('tdp'):
            f[5] = ('v', g['tdp'])
            f[11] = ('v', 1)
        new = pb_encode(f)
        if cur and cur != st.get(a) and new != cur:
            g['result'] = 'kept yours'   # someone set this game by hand: leave it
            continue
        slot['0'] = new
        st[a] = new
        g['result'] = 'set'
        if g.get('proton') == GE and ge:
            curt = ctm.get(a, {}).get('name', '') if isinstance(ctm.get(a), dict) else ''
            if not curt.startswith('GE-Proton') or not os.path.isdir(ST + '/compatibilitytools.d/' + curt):
                ctm[a] = {'name': ge, 'config': '', 'priority': '250'}
                g['proton_set'] = ge
    open(CFG, 'w').write(dump(cfg))
    parse(open(CFG).read())
    for u in users:
        lp = ST + '/userdata/%s/config/localconfig.vdf' % u
        if not os.path.exists(lp):
            continue
        lc = parse(open(lp).read())
        lapps = path(lc, 'UserLocalConfigStore', 'Software', 'Valve', 'Steam', 'apps')
        for g in P['games']:
            launch = g.get('launch') if g['source'] == 'tested' else None
            if not launch or (launch == LSFG and not lsfg_ok):
                continue
            a = path(lapps, str(g['appid']))
            cur = a.get('LaunchOptions', '')
            if '~/lsfg' in cur or '-eac-nop-loaded' in cur:
                g['launch_set'] = True
                continue
            if not cur:
                a['LaunchOptions'] = launch
            elif '%command%' in cur and launch == LSFG:
                a['LaunchOptions'] = cur.replace('%command%', LSFG, 1)
            elif '%command%' not in cur:
                a['LaunchOptions'] = launch + ' ' + cur
            else:
                continue
            g['launch_set'] = True
        open(lp, 'w').write(dump(lc))
        parse(open(lp).read())
    c = os.path.expanduser('~/.config/lsfg-vk/conf.toml')
    if lsfg_ok and os.path.exists(c):
        s = open(c).read()
        s2 = re.sub(r'(?m)^multiplier = 1$', 'multiplier = 2', s)
        s2 = re.sub(r'(?m)^performance_mode = false$', 'performance_mode = true', s2)
        if s2 != s:
            open(c, 'w').write(s2)
    save(STATE_F, st)
    P['lsfg_ok'] = lsfg_ok
    save(PLAN_F, P)
    n = sum(1 for g in P['games'] if g.get('result') == 'set')
    kept = sum(1 for g in P['games'] if g.get('result') == 'kept yours')
    print('Applied settings to %d game(s)%s.' % (n, ', kept your own on %d' % kept if kept else ''))


def md(s):
    items = [re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', html.escape(l.lstrip('-* ').strip())) for l in s.splitlines() if l.strip()]
    return '<ul>' + ''.join('<li>%s</li>' % i for i in items) + '</ul>' if items else ''


CSS = """body{margin:0;background:#1a1045;color:#f4f1ff;font:15px/1.45 system-ui,sans-serif}
.w{max-width:880px;margin:0 auto;padding:22px 16px}h1{margin:0;font-size:28px}h1 span{color:#ff3ea5}
.sub{color:#b9b2d9;margin:6px 0 20px}.g{display:flex;gap:14px;background:#241a5c;border-radius:12px;padding:12px;margin:10px 0}
.g img,.ph{width:72px;height:108px;object-fit:cover;border-radius:6px;flex:none;background:#33296e}.t{flex:1;min-width:0}
.n{font-weight:700;font-size:16px}.b{font-size:11px;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;vertical-align:2px}
.s{color:#ffd1ea;margin:4px 0}.m{color:#b9b2d9;font-size:13px}a{color:#c4b5fd}details{margin-top:6px}summary{cursor:pointer;color:#c4b5fd}
ul{margin:6px 0;padding-left:20px;color:#e2ddff;font-size:13px}"""


def report():
    P = load(PLAN_F, None)
    if not P:
        return
    e = html.escape
    rows = []
    order = {'tested': 0, 'community': 1, 'none': 2}
    badges = {'tested': ('E-Flix tested', '#ff3ea5'), 'community': ('Community report', '#8b5cf6'), 'none': ('Steam defaults', '#4b4580')}
    for g in sorted(P['games'], key=lambda g: (order[g['source']], g['name'].lower())):
        bits = []
        if g.get('fps') == 'off':
            bits.append('no frame cap')
        elif g.get('fps'):
            bits.append('%s fps cap' % g['fps'])
        if g.get('hz'):
            bits.append('%s Hz' % g['hz'])
        if g.get('tdp'):
            bits.append('%s W power limit' % g['tdp'])
        if g.get('launch_set'):
            bits.append('Lossless Scaling frame-gen' if '~/lsfg' in (g.get('launch') or '') else 'launch fix')
        if g.get('proton_set'):
            bits.append(g['proton_set'])
        if g.get('result') == 'kept yours':
            bits = ['you already had your own settings, left alone']
        b = badges[g['source']]
        poster = '<img src="%s" alt="">' % e(g['poster']) if g.get('poster') else '<div class="ph"></div>'
        more = ''
        if g.get('graphics') or g.get('display'):
            more = '<details><summary>Recommended in-game settings</summary>%s%s</details>' % (md(g.get('display', '')), md(g.get('graphics', '')))
        link = ' <a href="%s">full report</a>' % e(g['url']) if g.get('url') else ''
        rows.append('<div class="g">%s<div class="t"><div class="n">%s <span class="b" style="background:%s">%s</span></div>'
                    '<div class="s">%s</div><div class="m">%s%s</div>%s</div></div>' % (
                        poster, e(g['name']), b[1], b[0], e(' · '.join(bits) or 'nothing changed'),
                        e((g.get('summary') or '')[:300]), link, more))
    model = 'Steam Deck LCD' if P.get('lcd') else 'Steam Deck OLED'
    page = ('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>E-Optimizer report</title><style>' + CSS + '</style></head><body><div class="w">'
            '<h1><span>E</span>-Optimizer</h1><div class="sub">' + model + ' · ' + e(P.get('made', '')) +
            ' · Frame cap, refresh rate and power limit are set for you. In-game graphics settings are up to you '
            '(open "Recommended in-game settings"). Press E-Optimizer again after installing new games.</div>' +
            '\n'.join(rows) +
            '<p class="sub">Community data: deckverified.games (thanks to everyone who posts reports).</p></div></body></html>')
    open(REPORT_F, 'w').write(page)
    print('Report:', REPORT_F)


if __name__ == '__main__':
    os.makedirs(E, exist_ok=True)
    {'plan': plan, 'apply': apply, 'report': report}.get(sys.argv[1] if len(sys.argv) > 1 else '', lambda: print(__doc__))()
