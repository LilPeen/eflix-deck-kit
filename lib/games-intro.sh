#!/bin/bash
# E-Flix: play the E-FLIX intro, then the E-Flix Games site (Steam launch options: games-intro.sh %command% <chrome args>).
# Same idea as esde-intro.sh: Chrome starts while the intro plays (timed from its last start, decksync-data/games-intro.gap)
# and the intro's last frame stays up until Chrome's window exists, so Game Mode never drops back to the Steam page.
# Turn the intro off: touch ~/.local/share/eflix/no-intro
V="$HOME/.local/share/eflix/art/esde/intro.webm"
D="$HOME/.local/share/eflix/decksync-data"; LOG="$D/games-intro.log"; GAP="$D/games-intro.gap"
LEN=8.6
wins() { xdotool search --onlyvisible --class "Google-chrome" 2>/dev/null | sort; }
# Optional direct route: GAMES_RESOLVE=<address> [<address>...] in ~/.config/eflix/decksync.conf sends the site's own
# host name straight to the first address that answers HTTPS for it with a valid certificate (e.g. a private VPN
# address of the server), skipping public DNS and any CDN in between; none answers = normal DNS, nothing breaks.
R=$(sed -n 's/^GAMES_RESOLVE=//p' "$HOME/.config/eflix/decksync.conf" 2>/dev/null | tail -1 | tr -d '"'"'")
if [ -n "$R" ]; then
  h=$(printf '%s\n' "$@" | sed -n 's#^https\?://\([^/:?]*\).*#\1#p' | tail -1)
  for a in $R; do
    [ -n "$h" ] || break
    c=$(curl -s -o /dev/null -m 2 -w '%{http_code}' --resolve "$h:443:$a" "https://$h/" 2>/dev/null)
    if [ -n "$c" ] && [ "$c" != 000 ]; then set -- "$@" "--host-resolver-rules=MAP $h $a"; break; fi
  done
fi
# Fresh site scripts on every start: Cloudflare lets browsers keep them for hours, which hid Deck fixes. Only the web
# cache goes (logins and settings stay); not while this tile's Chrome is still open.
pgrep -f "[/]app/extra/chrome .*eflix-gamemode" >/dev/null || rm -rf "$HOME/.var/app/com.google.Chrome/cache/eflix-gamemode/Default/Cache" 2>/dev/null
# Game Mode turns taps into mouse clicks for non-Steam tiles (first tap = hover). While this tile is in front, keep
# gamescope's touch mode on native touch (4, what Steam's own UI uses) so the site gets real touches.
app=$(( (${SteamGameId:-0} >> 32) & 0xFFFFFFFF )); [ "$app" = 0 ] && app=${SteamAppId:-0}
if [ "$app" != 0 ] && command -v xprop >/dev/null; then
  ( sleep 3; while pgrep -f "[/]app/extra/chrome .*eflix-gamemode" >/dev/null || [ $SECONDS -lt 60 ]; do
      f=$(xprop -display :0 -root GAMESCOPE_FOCUSED_APP 2>/dev/null | awk '{print $NF}')
      m=$(xprop -display :0 -root STEAM_TOUCH_CLICK_MODE 2>/dev/null | awk '{print $NF}')
      [ "$f" = "$app" ] && [ "$m" != 4 ] && xprop -display :0 -root -f STEAM_TOUCH_CLICK_MODE 32c -set STEAM_TOUCH_CLICK_MODE 4
      sleep 1
    done ) >/dev/null 2>&1 &
fi
if [ ! -f "$V" ] || [ -e "$HOME/.local/share/eflix/no-intro" ] || ! command -v ffplay >/dev/null || ! command -v xdotool >/dev/null \
   || pgrep -f "[/]app/extra/chrome .*eflix-gamemode" >/dev/null; then    # already open: no intro (match Chrome itself, not this script)
  exec "$@"
fi
mkdir -p "$D"; : > "$LOG"
now() { date +%s.%N; }
before=$(wins)
SDL_VIDEODRIVER=x11 timeout 40 ffplay -hide_banner -loglevel error -fs -noborder -window_title "E-Flix intro" "$V" </dev/null >/dev/null 2>&1 &
p=$!; tv=$(now)
( for i in $(seq 1 40); do
    w=$(xdotool search --name "^E-Flix intro$" 2>/dev/null | head -1)
    if [ -n "$w" ]; then
      xprop -id "$w" -f _NET_WM_PID 32c -set _NET_WM_PID "$p"
      [ "$app" != 0 ] && xprop -id "$w" -f STEAM_GAME 32c -set STEAM_GAME "$app"
      echo "intro window tagged after $i tries (app $app)" >> "$LOG"; break
    fi
    sleep 0.05
  done ) &
g=$(cat "$GAP" 2>/dev/null); lead=$(awk -v g="${g:-3}" -v l=$LEN 'BEGIN{g=g+0; if(g<1)g=1; g=g-0.5; if(g>l-1)g=l-1; printf "%.2f", g}')
sleep "$(awk -v l=$LEN -v g="$lead" 'BEGIN{printf "%.2f", l-g}')"
t0=$(now)
"$@" &
e=$!
( for i in $(seq 1 600); do
    new=$(comm -13 <(echo "$before") <(wins) | head -1)
    if [ -n "$new" ]; then
      g=$(awk -v a="$t0" -v b="$(now)" 'BEGIN{printf "%.2f", b-a}')
      echo "$g" > "$GAP"
      left=$(awk -v s="$tv" -v n="$(now)" -v l=$LEN 'BEGIN{x=l-(n-s); printf "%.2f", (x>0?x:0)}')
      sleep "$left"; kill $p 2>/dev/null
      echo "Chrome window after ${g}s (started ${lead}s before the intro ended)" >> "$LOG"; break
    fi
    kill -0 $e 2>/dev/null || { kill $p 2>/dev/null; echo "Chrome exited before showing a window" >> "$LOG"; break; }
    sleep 0.1
  done ) &
wait $e
kill $p 2>/dev/null
