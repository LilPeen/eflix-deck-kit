#!/usr/bin/env python3
"""E-Flix: RetroAchievements login for every emulator on this Deck at once (stdlib only).
Asks for your RetroAchievements username and password once, logs in at retroachievements.org and gives the login
token (never the password) to RetroArch, DuckStation (PS1), PCSX2 (PS2), Dolphin (GameCube/Wii) and PPSSPP (PSP).
Achievements pop up in-game; hardcore mode stays off. Run it again to switch accounts."""
import json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request

H = os.path.expanduser('~')
UA = {'User-Agent': 'eflix-deck/1.0'}


def z(*a):
    r = subprocess.run(['zenity', '--title=RetroAchievements', '--width=420'] + list(a), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def ini_set(path, section, values, sep=' = '):
    """Set keys in an INI section (adds the section/keys if missing). Backs the file up once."""
    if not os.path.exists(os.path.dirname(path)):
        return False
    s = open(path, encoding='utf-8', errors='replace').read() if os.path.exists(path) else ''
    if s and not os.path.exists(path + '.bak-eflix-ra'):
        shutil.copy2(path, path + '.bak-eflix-ra')
    m = re.search(r'(?m)^\[%s\]\s*$' % re.escape(section), s)
    if not m:
        s = s.rstrip('\n') + '\n\n[%s]\n' % section
        m = re.search(r'(?m)^\[%s\]\s*$' % re.escape(section), s)
    start = m.end()
    nxt = re.search(r'(?m)^\[', s[start:])
    end = start + nxt.start() if nxt else len(s)
    body = s[start:end]
    for k, v in values.items():
        line = '%s%s%s' % (k, sep, v)
        if re.search(r'(?m)^%s\s*=.*$' % re.escape(k), body):
            body = re.sub(r'(?m)^%s\s*=.*$' % re.escape(k), lambda _: line, body, count=1)
        else:
            body = body.rstrip('\n') + '\n' + line + '\n'
    s = s[:start] + body + ('' if body.endswith('\n') or not s[end:] else '\n') + s[end:]
    open(path + '.tmp', 'w', encoding='utf-8').write(s); os.replace(path + '.tmp', path)
    return True


def cfg_set(path, values):
    """RetroArch's key = "value" file."""
    if not os.path.exists(path):
        return False
    s = open(path, encoding='utf-8', errors='replace').read()
    if not os.path.exists(path + '.bak-eflix-ra'):
        shutil.copy2(path, path + '.bak-eflix-ra')
    for k, v in values.items():
        line = '%s = "%s"' % (k, v)
        s = re.sub(r'(?m)^%s = .*$' % re.escape(k), lambda _: line, s) if re.search(r'(?m)^%s = ' % re.escape(k), s) \
            else s.rstrip('\n') + '\n' + line + '\n'
    open(path + '.tmp', 'w', encoding='utf-8').write(s); os.replace(path + '.tmp', path)
    return True


def main():
    user = z('--entry', '--text=RetroAchievements username:\n(make a free account at retroachievements.org first)')
    if not user:
        return 1
    pw = z('--password', '--text=RetroAchievements password for %s:' % user)
    if not pw:
        return 1
    try:
        body = urllib.parse.urlencode({'r': 'login2', 'u': user, 'p': pw}).encode()
        r = json.load(urllib.request.urlopen(urllib.request.Request(
            'https://retroachievements.org/dorequest.php', data=body, headers=UA), timeout=20))
    except Exception as ex:
        z('--error', '--text=Could not reach retroachievements.org:\n%s' % str(ex)[:150]); return 1
    finally:
        pw = None
    if not r.get('Success') or not r.get('Token'):
        z('--error', '--text=Login failed: %s' % (r.get('Error') or 'wrong username or password')); return 1
    user, tok, now = r.get('User') or user, r['Token'], str(int(time.time()))
    done = []
    if cfg_set(H + '/.var/app/org.libretro.RetroArch/config/retroarch/retroarch.cfg',
               {'cheevos_enable': 'true', 'cheevos_username': user, 'cheevos_token': tok, 'cheevos_password': '',
                'cheevos_hardcore_mode_enable': 'false'}):
        done.append('RetroArch')
    for p in (H + '/.local/share/duckstation/settings.ini', H + '/.config/duckstation/settings.ini'):
        if os.path.exists(p) and ini_set(p, 'Cheevos', {'Enabled': 'true', 'Username': user, 'Token': tok,
                                                         'LoginTimestamp': now, 'ChallengeMode': 'false'}):
            done.append('DuckStation (PS1)'); break
    if os.path.exists(H + '/.config/PCSX2/inis/PCSX2.ini') and ini_set(
            H + '/.config/PCSX2/inis/PCSX2.ini', 'Achievements',
            {'Enabled': 'true', 'Username': user, 'Token': tok, 'LoginTimestamp': now, 'ChallengeMode': 'false'}):
        done.append('PCSX2 (PS2)')
    dol = H + '/.var/app/org.DolphinEmu.dolphin-emu/config/dolphin-emu'
    if os.path.isdir(dol) and ini_set(dol + '/RetroAchievements.ini', 'Achievements',
                                      {'Enabled': 'True', 'Username': user, 'ApiToken': tok, 'HardcoreEnabled': 'False'}):
        done.append('Dolphin (GameCube/Wii)')
    pp = H + '/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM'
    if os.path.isdir(pp) and ini_set(pp + '/ppsspp.ini', 'Achievements',
                                     {'AchievementsEnable': 'True', 'AchievementsUserName': user,
                                      'AchievementsChallengeMode': 'False'}):
        open(pp + '/ppsspp_retroachievements.dat', 'w').write(tok)
        done.append('PPSSPP (PSP)')
    z('--info', '--text=Signed in as <b>%s</b>.\n\nAchievements are on in:\n  • %s\n\nThey pop up while you play and also show '
      'on your E-Flix Games profile if you add your RetroAchievements name there.' % (user, '\n  • '.join(done) or 'nothing found'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
