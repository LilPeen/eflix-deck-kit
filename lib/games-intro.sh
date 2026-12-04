#!/bin/bash
# E-Flix: play the E-FLIX intro, then the E-Flix Games site (Steam launch options: games-intro.sh %command% <chrome args>).
# Same idea as esde-intro.sh: Chrome starts while the intro plays (timed from its last start, decksync-data/games-intro.gap)
# and the intro's last frame stays up until Chrome's window exists, so Game Mode never drops back to the Steam page.
# Turn the intro off: touch ~/.local/share/eflix/no-intro
V="$HOME/.local/share/eflix/art/esde/intro.webm"
D="$HOME/.local/share/eflix/decksync-data"; LOG="$D/games-intro.log"; GAP="$D/games-intro.gap"
LEN=8.6
wins() { xdotool search --onlyvisible --class "Google-chrome" 2>/dev/null | sort; }
if [ ! -f "$V" ] || [ -e "$HOME/.local/share/eflix/no-intro" ] || ! command -v ffplay >/dev/null || ! command -v xdotool >/dev/null \
   || pgrep -f "[/]app/extra/chrome .*eflix-gamemode" >/dev/null; then    # already open: no intro (match Chrome itself, not this script)
  exec "$@"
fi
mkdir -p "$D"; : > "$LOG"
now() { date +%s.%N; }
before=$(wins)
SDL_VIDEODRIVER=x11 timeout 40 ffplay -hide_banner -loglevel error -fs -noborder -window_title "E-Flix intro" "$V" </dev/null >/dev/null 2>&1 &
p=$!; tv=$(now)
app=$(( (${SteamGameId:-0} >> 32) & 0xFFFFFFFF )); [ "$app" = 0 ] && app=${SteamAppId:-0}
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
