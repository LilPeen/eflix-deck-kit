#!/usr/bin/env python3
"""E-Flix download screen for ES-DE / Deck Play (2026-12-04). Replaces the plain zenity progress box.

  eflix-screen.py progress     reads JSON lines on stdin:
                               {"title": "Einhänder", "system": "PlayStation", "cover": "/path.png",
                                "pct": 33, "done": 120e6, "total": 1.4e9, "speed": 33e6, "note": "..."}
                               stdin closed = download finished -> exit 0
  eflix-screen.py error MSG [TITLE]   one message with an OK button

Exit 1 = the player cancelled (controller B, Esc, or tapping Cancel). Stock SteamOS only: system Python + GTK 3
(PyGObject + cairo), all art from the kit folder (works offline). Reads the controller straight from /dev/input
like padkeys.py, because Game Mode sends the pad to the game, not to this window.
"""
import glob, json, math, os, select, struct, sys, threading, time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import GLib, Gdk, GdkPixbuf, Gtk, Pango, PangoCairo  # noqa: E402

E = os.path.expanduser('~/.local/share/eflix/')
W, H = 1280, 800
RED, CYAN, WHITE, DIM = (1, .18, .33), (.13, .89, 1), (1, 1, 1), (.72, .68, .82)
BTN_SOUTH, BTN_EAST, BTN_START = 304, 305, 315
FMT = 'llHHi'; SZ = struct.calcsize(FMT)


def human(n):
    n = float(n or 0)
    if n >= 1e9:
        return '%.1f GB' % (n / 1e9)
    return '%.0f MB' % (n / 1e6)


def eta(s):
    if s < 60:
        return 'about %d s left' % max(1, int(math.ceil(s / 5.0) * 5))
    if s < 3600:
        return 'about %d min left' % int(round(s / 60.0))
    return 'about %d h %02d min left' % (s // 3600, (s % 3600) // 60)


def pix(paths, w=None, h=None):
    for p in paths:
        if p and os.path.isfile(p):
            try:
                if w and h:
                    return GdkPixbuf.Pixbuf.new_from_file_at_scale(p, w, h, True)
                return GdkPixbuf.Pixbuf.new_from_file(p)
            except Exception:
                pass
    return None


class Screen:
    def __init__(self, mode, msg='', title='', window=True):
        self.mode, self.result, self.t0 = mode, 0, time.time()
        self.d = {'title': title, 'pct': 0, 'note': msg}
        self.cover_path, self.cover = None, None
        self.closing = False
        self.logo = pix([E + 'art/esde/logo.png', E + 'art/games/games_logo.png'])
        self.hero = pix([E + 'art/esde/hero.jpg', E + 'art/games/games_hero.jpg'], 3840, 800)
        self.btn = (0, 0, 0, 0)
        if not window:
            return
        self.win = Gtk.Window(title='E-Flix Games')
        self.win.set_default_size(W, H)
        self.win.set_decorated(False)
        if os.environ.get('GAMESCOPE_WAYLAND_DISPLAY') or self.gamescope():  # Game Mode
            self.win.fullscreen()
        else:
            self.win.set_default_size(1000, 625)
            self.win.set_position(Gtk.WindowPosition.CENTER)
        self.area = Gtk.DrawingArea()
        self.area.connect('draw', self.draw)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.TOUCH_MASK)
        self.area.connect('button-press-event', self.click)
        self.area.connect('touch-event', self.click)
        self.win.add(self.area)
        self.win.connect('key-press-event', self.key)
        self.win.connect('delete-event', lambda *a: self.finish(1 if mode == 'progress' else 0) or True)
        self.win.show_all()
        self.btn = (0, 0, 0, 0)
        threading.Thread(target=self.pads, daemon=True).start()
        if mode == 'progress':
            threading.Thread(target=self.reader, daemon=True).start()
        GLib.timeout_add(50, self.tick)

    @staticmethod
    def gamescope():
        return bool(os.environ.get('SteamGamepadUI') or os.environ.get('EFLIX_FULLSCREEN'))

    # ---------- input ----------
    def finish(self, code):
        if self.closing:
            return
        self.closing, self.result = True, code
        self.area.queue_draw()
        GLib.timeout_add(250 if code else 0, Gtk.main_quit)

    def press(self):
        """B / Esc / tap on the button: cancel the download, or close a message."""
        if time.time() - self.t0 < 0.8:      # the A/B press that started the game must not cancel it
            return
        GLib.idle_add(self.finish, 1 if self.mode == 'progress' else 0)

    def key(self, _w, ev):
        name = Gdk.keyval_name(ev.keyval) or ''
        if name in ('Escape', 'BackSpace') or (self.mode == 'error' and name in ('Return', 'KP_Enter', 'space')):
            self.press()

    def click(self, _w, ev):
        if getattr(ev, 'type', None) not in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN):
            return
        x, y = self.to_design(ev.x, ev.y)
        bx, by, bw, bh = self.btn
        if bx - 20 <= x <= bx + bw + 20 and by - 20 <= y <= by + bh + 20:
            self.press()

    def pads(self):
        fds, rescan = {}, 0
        while not self.closing:
            if time.time() > rescan:
                for ev in glob.glob('/sys/class/input/event*'):
                    dev = '/dev/input/' + os.path.basename(ev)
                    if dev in fds:
                        continue
                    try:
                        caps = open(ev + '/device/capabilities/key').read().split()
                        bits = int(''.join(w.zfill(16) for w in caps), 16)
                        if (bits >> BTN_START) & 1 and (bits >> BTN_EAST) & 1:
                            fds[dev] = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
                    except (OSError, ValueError):
                        pass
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
                    if typ == 1 and val == 1 and (code == BTN_EAST or (self.mode == 'error' and code == BTN_SOUTH)):
                        self.press()

    def reader(self):
        for line in sys.stdin:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            GLib.idle_add(self.update, d)
        GLib.idle_add(self.finish, 0)

    def update(self, d):
        self.d.update(d)
        c = d.get('cover')
        if c and c != self.cover_path:
            self.cover_path, self.cover = c, pix([c], 360, 480)
        self.area.queue_draw()

    def tick(self):
        self.area.queue_draw()          # the bar shimmer
        return not self.closing

    # ---------- drawing (design units 1280 x 800, scaled to the window) ----------
    def to_design(self, x, y):
        a = self.area.get_allocation()
        s = min(a.width / W, a.height / H)
        return (x - (a.width - W * s) / 2) / s, (y - (a.height - H * s) / 2) / s

    def text(self, cr, x, y, s, size, rgb, weight='bold', width=None, spacing=0, alpha=1, lines=1, align=None):
        lay = PangoCairo.create_layout(cr)
        fd = Pango.FontDescription('Sans %s %d' % (weight, size))
        lay.set_font_description(fd)
        if spacing:
            al = Pango.AttrList(); al.insert(Pango.attr_letter_spacing_new(spacing * Pango.SCALE)); lay.set_attributes(al)
        if width:
            lay.set_width(int(width * Pango.SCALE))
            lay.set_wrap(Pango.WrapMode.WORD_CHAR)
            lay.set_ellipsize(Pango.EllipsizeMode.END)
            lay.set_height(-lines)
            if align == 'right':
                lay.set_alignment(Pango.Alignment.RIGHT)
        lay.set_text(s, -1)
        cr.move_to(x, y)
        cr.set_source_rgba(*rgb, alpha)
        PangoCairo.show_layout(cr, lay)
        return lay.get_pixel_size()

    @staticmethod
    def rrect(cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0); cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi); cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        cr.close_path()

    def glow(self, cr, x, y, w, h, r, rgb, width=2):
        for i, a in ((10, .05), (6, .09), (3, .16)):
            self.rrect(cr, x - i, y - i, w + 2 * i, h + 2 * i, r + i)
            cr.set_source_rgba(*rgb, a); cr.set_line_width(width + i); cr.stroke()
        self.rrect(cr, x, y, w, h, r)
        cr.set_source_rgba(*rgb, .95); cr.set_line_width(width); cr.stroke()

    def draw(self, _w, cr):
        a = self.area.get_allocation()
        return self.paint(cr, a.width, a.height)

    def paint(self, cr, aw, ah):
        cr.set_source_rgb(.03, .01, .06); cr.paint()
        s = min(aw / W, ah / H)
        cr.translate((aw - W * s) / 2, (ah - H * s) / 2); cr.scale(s, s)
        import cairo
        # background: the Retro Vault door on the right, fading into deep purple on the left
        if self.hero:
            hw = self.hero.get_width()
            cr.save(); Gdk.cairo_set_source_pixbuf(cr, self.hero, W - hw + 260, 0); cr.paint_with_alpha(.55); cr.restore()
        g = cairo.LinearGradient(0, 0, W, 0)
        g.add_color_stop_rgba(0, .05, .02, .10, 1); g.add_color_stop_rgba(.6, .06, .02, .12, .94)
        g.add_color_stop_rgba(.8, .06, .02, .12, .7)
        g.add_color_stop_rgba(1, .05, .01, .10, .35)
        cr.set_source(g); cr.rectangle(0, 0, W, H); cr.fill()
        g = cairo.RadialGradient(330, 380, 40, 330, 380, 520)
        g.add_color_stop_rgba(0, .35, .08, .55, .22); g.add_color_stop_rgba(1, .35, .08, .55, 0)
        cr.set_source(g); cr.rectangle(0, 0, W, H); cr.fill()
        # logo
        if self.logo:
            lw = 300.0; sc = lw / self.logo.get_width()
            cr.save(); cr.translate(64, 44); cr.scale(sc, sc)
            Gdk.cairo_set_source_pixbuf(cr, self.logo, 0, 0); cr.paint(); cr.restore()
        else:
            self.text(cr, 64, 48, 'E-FLIX', 34, RED, spacing=4)
        err = self.mode == 'error'
        # cover card
        cx, cy, cw, ch = 96, 212, 300, 400
        if self.cover:       # the card takes the cover's shape (square CD cases, wide boxes), centred in the slot
            pw, ph = self.cover.get_width(), self.cover.get_height()
            sc = min(cw / pw, ch / ph)
            ncw, nch = max(200, pw * sc), max(200, ph * sc)
            cx, cy, cw, ch = cx + (cw - ncw) / 2, cy + (ch - nch) / 2, ncw, nch
        self.rrect(cr, cx, cy, cw, ch, 16); cr.set_source_rgba(.09, .04, .16, .9); cr.fill()
        if self.cover:
            sc = min(cw / pw, ch / ph); dw, dh = pw * sc, ph * sc
            cr.save(); self.rrect(cr, cx, cy, cw, ch, 16); cr.clip()
            cr.translate(cx + (cw - dw) / 2, cy + (ch - dh) / 2); cr.scale(sc, sc)
            Gdk.cairo_set_source_pixbuf(cr, self.cover, 0, 0); cr.paint(); cr.restore()
        else:
            self.text(cr, cx + cw / 2 - 30, cy + 110, '!' if err else '?', 120, RED if err else CYAN, alpha=.8)
            self.text(cr, cx + 24, cy + ch - 70, self.d.get('system') or 'E-Flix Games', 18, DIM, width=cw - 48)
        self.glow(cr, cx, cy, cw, ch, 16, RED if err else CYAN)
        # right column
        x, wcol = 464, 740
        kicker = 'SOMETHING WENT WRONG' if err else ('CANCELLING...' if self.closing and self.result else
                                                     'DOWNLOADING TO YOUR DECK')
        self.text(cr, x, 214, kicker, 15, RED if err or self.closing else CYAN, spacing=4)
        tw, th = self.text(cr, x, 244, self.d.get('title') or 'E-Flix Games', 40, WHITE, width=wcol, lines=2)
        y = 244 + th + 14
        sysline = ' · '.join(v for v in (self.d.get('system'), human(self.d['total']) if self.d.get('total') else '')
                             if v)
        if sysline and not err:
            self.text(cr, x, y, sysline, 18, DIM, weight='normal'); y += 40
        if err:
            self.text(cr, x, y + 10, self.d.get('note') or '', 20, WHITE, weight='normal', width=wcol, lines=8, alpha=.9)
        else:
            y = max(y, 400)
            pct = max(0, min(100, float(self.d.get('pct') or 0)))
            bw, bh = wcol, 22
            self.rrect(cr, x, y, bw, bh, bh / 2); cr.set_source_rgba(.02, .01, .05, .85); cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, .14); cr.set_line_width(1.5); cr.stroke()
            fw = max(bh, bw * pct / 100.0)
            g = cairo.LinearGradient(x, 0, x + bw, 0)
            g.add_color_stop_rgb(0, *RED); g.add_color_stop_rgb(1, *CYAN)
            for i, al in ((8, .06), (4, .12)):
                self.rrect(cr, x - i, y - i, fw + 2 * i, bh + 2 * i, bh / 2 + i); cr.set_source_rgba(*CYAN, al); cr.fill()
            self.rrect(cr, x, y, fw, bh, bh / 2); cr.set_source(g); cr.fill()
            sx = x + ((time.time() * 260) % (fw + 120)) - 120         # moving shine = still alive
            cr.save(); self.rrect(cr, x, y, fw, bh, bh / 2); cr.clip()
            sg = cairo.LinearGradient(sx, 0, sx + 120, 0)
            sg.add_color_stop_rgba(0, 1, 1, 1, 0); sg.add_color_stop_rgba(.5, 1, 1, 1, .35); sg.add_color_stop_rgba(1, 1, 1, 1, 0)
            cr.set_source(sg); cr.rectangle(sx, y, 120, bh); cr.fill(); cr.restore()
            d = self.d
            if d.get('total'):
                parts = ['%s of %s' % (human(d.get('done')), human(d['total']))]
                sp = d.get('speed') or 0
                if sp > 0:
                    parts.append('%.0f MB/s' % (sp / 1e6))
                    left = (d['total'] - (d.get('done') or 0)) / sp
                    if left > 0:
                        parts.append(eta(left))
                line = '  ·  '.join(parts)
            else:
                line = d.get('note') or 'Getting ready...'
            self.text(cr, x, y + bh + 18, line, 20, WHITE, weight='normal', alpha=.92)
            self.text(cr, x, y + bh + 14, '%d%%' % pct, 26, CYAN, width=wcol, align='right')
            if d.get('note') and d.get('total'):
                self.text(cr, x, y + bh + 58, d['note'], 17, DIM, weight='normal', width=wcol)
            self.text(cr, x, 640, 'The game starts by itself when the download is done.', 17, DIM, weight='normal')
        # button (B = cancel / OK), touch works too
        label = 'OK' if err else 'Cancel'
        bw, bh = 200, 56
        bx, by = W - bw - 72, H - bh - 56
        self.btn = (bx, by, bw, bh)
        self.rrect(cr, bx, by, bw, bh, bh / 2); cr.set_source_rgba(*RED, .16); cr.fill()
        self.glow(cr, bx, by, bw, bh, bh / 2, RED)
        # the B badge, like the Deck's own button glyphs
        cr.arc(bx + 38, by + bh / 2, 17, 0, 2 * math.pi); cr.set_source_rgba(*RED, 1); cr.fill()
        self.text(cr, bx + 29, by + bh / 2 - 15, 'B', 19, (.06, .02, .1))
        self.text(cr, bx + 68, by + bh / 2 - 16, label, 21, WHITE)
        return False


def snapshot(out, state, mode='progress'):
    """Render one frame to a PNG without opening a window (design checks)."""
    import cairo
    d = json.loads(state)
    sc = Screen(mode, d.get('note', ''), d.get('title', ''), window=False)
    sc.update = None
    sc.d.update(d)
    if d.get('cover'):
        sc.cover = pix([d['cover']], 360, 480)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    sc.paint(cairo.Context(surf), W, H)
    surf.write_to_png(out)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'progress'
    if mode == 'png':                     # eflix-screen.py png OUT.png '{json}' [error]
        snapshot(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else 'progress')
        return
    if mode == 'error':
        sc = Screen('error', sys.argv[2] if len(sys.argv) > 2 else '', sys.argv[3] if len(sys.argv) > 3 else "Can't start this game")
    else:
        sc = Screen('progress')
    Gtk.main()
    sys.exit(sc.result)


if __name__ == '__main__':
    main()
