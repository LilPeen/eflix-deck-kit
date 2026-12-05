#!/usr/bin/env python3
"""E-Flix controller hotkeys for any emulator started from ES-DE (stdlib only).
   padkeys.py <owner pid> <emulator name>
   Hold BOTH stick clicks (L3 + R3) for 1 second -> quit the game (every emulator, back to ES-DE)
   (holding View + Menu also works, but the game sees those buttons)
   DS / 3DS: tap R3 (right stick click) -> swap screens, tap L3 -> next screen layout (3DS)
Runs until the owner process ends. Reads the controller from /dev/input (no extra packages)."""
import glob, os, select, signal, struct, subprocess, sys, time

OWNER, EMU = int(sys.argv[1]), (sys.argv[2] if len(sys.argv) > 2 else '').lower()
EV_KEY, BTN_SELECT, BTN_START, BTN_THUMBL, BTN_THUMBR = 1, 314, 315, 317, 318
FMT = 'llHHi'; SZ = struct.calcsize(FMT)
KEYS = {  # per emulator: (swap screens, next layout) as xdotool key names
    'melonds': ('Tab', None),
    'azahar': ('ctrl+Tab', 'Tab'), 'citra': ('ctrl+Tab', 'Tab'), 'lime3ds': ('ctrl+Tab', 'Tab'),
}
for k in list(KEYS):
    if k in EMU:
        KEYS[EMU] = KEYS[k]
HOLD = 1.0


def alive(pid):
    try:
        os.kill(pid, 0); return True
    except OSError:
        return False


def children():
    kids = {}
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                ppid = int(open('/proc/%s/stat' % p).read().rsplit(')', 1)[1].split()[1])
                kids.setdefault(ppid, []).append(int(p))
            except (OSError, IndexError, ValueError):
                pass
    out, todo = [], [OWNER]
    while todo:
        for c in kids.get(todo.pop(), []):
            if c != os.getpid():
                out.append(c); todo.append(c)
    return out


def quit_game():
    """Ask the emulator itself to close (it saves its 'where you left off' state), give it time, then the rest.
    Signalling every process at once sent DuckStation SIGTERM twice (AppImage runtime + the app): two 'save state?'
    prompts, and the SIGKILL 6 s later cut it off before it could save (owner 2026-12-04)."""
    procs = [p for p in children() if p != OWNER]
    parents = set()
    for p in procs:
        try:
            parents.add(int(open('/proc/%d/stat' % p).read().rsplit(')', 1)[1].split()[1]))
        except (OSError, IndexError, ValueError):
            pass
    leaves = [p for p in procs if p not in parents]       # the emulator (and helpers like dbus proxies)
    first = 2 if 'ppsspp' in EMU else 12           # PPSSPP ignores SIGTERM: don't hold a black screen for it
    for group, sig, wait in ((leaves, signal.SIGTERM, first), (procs, signal.SIGTERM, 3), (procs, signal.SIGKILL, 0)):
        group = [p for p in group if alive(p)]
        for p in reversed(group):
            try:
                os.kill(p, sig)
            except OSError:
                pass
        end = time.time() + wait
        while time.time() < end and any(alive(p) for p in group):
            time.sleep(0.2)
        if not any(alive(p) for p in procs):
            return


def key(k):
    # press, hold briefly, release: some emulators poll hotkeys once a frame and miss an instant tap
    if k:
        subprocess.run(['xdotool', 'keydown', '--clearmodifiers', k, 'sleep', '0.12', 'keyup', k],
                       capture_output=True, timeout=5)


def pads():
    out = {}
    for ev in glob.glob('/sys/class/input/event*'):
        try:
            name = open(ev + '/device/name').read().strip()
            caps = open(ev + '/device/capabilities/key').read().split()
        except OSError:
            continue
        # BTN_START (315) lives in the 5th 64-bit word from the right of the key bitmap
        bits = int(''.join(w.zfill(16) for w in caps), 16)
        if not (bits >> BTN_START) & 1:
            continue
        try:
            out['/dev/input/' + os.path.basename(ev)] = os.open('/dev/input/' + os.path.basename(ev),
                                                                os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            pass
    return out


def main():
    fds, state, combo_at, rescan, both = {}, {}, None, 0, set()
    while alive(OWNER):
        if time.time() > rescan:            # Steam's virtual pad appears when the game starts; re-check
            for path, fd in pads().items():
                if path in fds:
                    os.close(fd)
                else:
                    fds[path] = fd
            rescan = time.time() + 3
        r = select.select(list(fds.values()), [], [], 0.25)[0] if fds else (time.sleep(0.25) or [])
        for fd in r:
            try:
                data = os.read(fd, SZ * 64)
            except OSError:
                for p, f in list(fds.items()):
                    if f == fd:
                        os.close(f); del fds[p]
                continue
            for i in range(0, len(data) - SZ + 1, SZ):
                _, _, typ, code, val = struct.unpack(FMT, data[i:i + SZ])
                if typ != EV_KEY:
                    continue
                st = state.setdefault(fd, set())
                if val and {BTN_THUMBL, BTN_THUMBR} <= (st | {code}):
                    both.add(fd)                   # both sticks went down together: a quit, not a tap
                (st.add if val else st.discard)(code)
                if val == 0 and code in (BTN_THUMBR, BTN_THUMBL):
                    if fd in both:
                        if not st & {BTN_THUMBL, BTN_THUMBR}:
                            both.discard(fd)
                    elif EMU in KEYS:             # a single stick tap (on release)
                        key(KEYS[EMU][0] if code == BTN_THUMBR else KEYS[EMU][1])
        held = any({BTN_SELECT, BTN_START} <= s or {BTN_THUMBL, BTN_THUMBR} <= s for s in state.values())
        if held:
            combo_at = combo_at or time.time()
            if time.time() - combo_at >= HOLD:
                quit_game(); return
        else:
            combo_at = None


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
