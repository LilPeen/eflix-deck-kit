#!/usr/bin/env python3
"""E-Flix: battery care + "stay awake on the charger", through Steam's OWN settings (Steam > Settings > Power).
   power.py setup   turn on Steam's battery charge limit (80 %) and, if wanted, plugged-in sleep = Never (once, at install)
   power.py check   keep the charge limit in effect: if Steam's limit is on but the battery controller says "no limit"
                    (Steam not started yet, after a resume or an update), put Steam's value back through steamos-manager.
                    It never turns a setting on or off by itself: what you pick in Steam's settings wins.
   power.py status  show what is set
Choices: ~/.config/eflix/power.conf  (CHARGE_LIMIT=80, 0 = leave alone; PLUGGED_SLEEP=never|keep). stdlib only.
"""
import base64, os, re, subprocess, sys, time

HOME = os.path.expanduser('~')
CONF = os.path.join(HOME, '.config/eflix/power.conf')
VDF = os.path.join(HOME, '.steam/root/config/config.vdf')
LOG = os.path.join(HOME, '.local/share/eflix/power.log')
SVC = ['com.steampowered.SteamOSManager1', '/com/steampowered/SteamOSManager1',
       'com.steampowered.SteamOSManager1.BatteryChargeLimit1', 'MaxChargeLevel']
# CMsgClientSettings field numbers (Steam client, 2026): what the Settings > Power page writes
F_CHARGE_ON, F_CHARGE_PCT, F_SLEEP_AC = 22011, 22012, 24004


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + msg + '\n')
    except OSError:
        pass


def conf():
    c = {'CHARGE_LIMIT': '80', 'PLUGGED_SLEEP': 'never'}
    try:
        for line in open(CONF):
            m = re.match(r'\s*([A-Z_]+)\s*=\s*(\S*)', line)
            if m:
                c[m.group(1)] = m.group(2)
    except OSError:
        pass
    try:
        lim = int(c['CHARGE_LIMIT'])
    except ValueError:
        lim = 80
    return (lim if lim == 0 or 50 <= lim <= 100 else 80), c['PLUGGED_SLEEP'].lower()


def varint(n):
    out = b''
    while True:
        b, n = n & 0x7f, n >> 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def setting(field, value):   # one-field CMsgClientSettings, base64: what SteamClient.Settings.SetSetting takes
    return base64.b64encode(varint(field << 3) + varint(value)).decode()


def steam():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import steamjs
        steamjs.target()
        return steamjs
    except BaseException:   # Steam UI not running / CEF port closed: SystemExit or socket errors
        return None


def steam_values(sj):
    try:
        return sj.run('const c=(window.settingsStore||{}).clientSettings; if(!c) return null;'
                      'return {on:c.steamos_charge_limit_enabled, pct:c.steamos_charge_limit, ac:c.system_idle_suspend_ac_sec};')
    except BaseException as e:
        log('reading Steam settings failed: %s' % type(e).__name__)
        return None


def vdf_values():   # Steam closed: what it saved last time
    try:
        t = open(VDF, errors='replace').read()
    except OSError:
        return None
    on = re.search(r'"ChargeLimitEnabled"\s+"(\d+)"', t)
    pct = re.search(r'"ChargeLimit"\s+"(\d+)"', t)
    ac = re.search(r'"IdleSuspendACSeconds"\s+"(\d+)"', t)
    return {'on': bool(on and on.group(1) == '1'), 'pct': int(pct.group(1)) if pct else None,
            'ac': int(ac.group(1)) if ac else None}


def hw_get():
    try:
        out = subprocess.run(['busctl', '--user', 'get-property'] + SVC, capture_output=True, text=True, timeout=10).stdout
        return int(out.split()[1])
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None


def hw_set(pct):
    try:
        r = subprocess.run(['busctl', '--user', 'set-property'] + SVC + ['i', str(pct)], capture_output=True, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def setup():
    lim, sleep = conf()
    sj = steam()
    if not sj:
        print('Steam is not running: start Game Mode and run again (python3 %s setup)' % __file__)
        return 2
    v = steam_values(sj) or {}
    try:
        if lim and (not v.get('on') or v.get('pct') != lim):
            sj.run('await SteamClient.Settings.SetSetting("%s"); await SteamClient.Settings.SetSetting("%s"); return 1;'
                   % (setting(F_CHARGE_PCT, lim), setting(F_CHARGE_ON, 1)))
            log('Steam battery charge limit on, %d %%' % lim)
        if sleep == 'never' and v.get('ac') not in (0,):
            sj.run('await SteamClient.Settings.SetSetting("%s"); return 1;' % setting(F_SLEEP_AC, 0))
            log('Steam plugged-in sleep = Never (was %s s)' % v.get('ac'))
    except BaseException as e:
        print('Steam did not take the setting (%s)' % type(e).__name__)
        return 1
    time.sleep(2)
    return check(quiet=False)


def check(quiet=True):
    lim, _ = conf()
    sj = steam()
    v = (steam_values(sj) if sj else None) or vdf_values() or {}
    want = (v.get('pct') or lim or 80) if v.get('on') else None
    hw = hw_get()
    if want and hw is not None and hw != want:
        ok = hw_set(want)
        log('charge limit was %s, Steam says %d %%: %s' % (hw, want, 'put back' if ok else 'could not set'))
        hw = hw_get()
    if not quiet:
        print('Steam charge limit: %s | battery controller: %s | plugged-in sleep: %s'
              % ('%s %%' % want if want else 'off', 'no limit' if hw in (None, -1, 0, 100) else '%s %%' % hw,
                 'Never' if v.get('ac') == 0 else ('%s s' % v.get('ac') if v.get('ac') else '?')))
    return 0


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    sys.exit(setup() if cmd == 'setup' else check(quiet=(cmd == 'check')))
