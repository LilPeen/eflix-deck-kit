#!/bin/bash
# E-Flix: play the E-FLIX intro, then ES-DE (Steam launch options: esde-intro.sh %command%).
# The intro holds its last (black) frame until ES-DE's window is up, so Game Mode never sees "no window" and drops
# back to the Steam page. ES-DE is started while the intro plays, timed from its last start (decksync-data/intro.gap).
# Turn the intro off: touch ~/.local/share/eflix/no-intro
V="$HOME/.local/share/eflix/art/esde/intro.webm"
D="$HOME/.local/share/eflix/decksync-data"; LOG="$D/intro.log"; GAP="$D/intro.gap"
LEN=8.6                                   # intro length in seconds
esde_wins() { xdotool search --name "^ES-DE$" 2>/dev/null | sort; }
if [ ! -f "$V" ] || [ -e "$HOME/.local/share/eflix/no-intro" ] || ! command -v ffplay >/dev/null \
   || pgrep -x es-de >/dev/null; then      # ES-DE already open (e.g. pressed Play twice): no intro
  exec "$@"
fi
mkdir -p "$D"; : > "$LOG"
now() { date +%s.%N; }
before=$(esde_wins)
# no -autoexit: the last frame stays up until we close it once ES-DE's window exists (safety stop after 40 s)
SDL_VIDEODRIVER=x11 timeout 40 ffplay -hide_banner -loglevel error -fs -noborder -window_title "E-Flix intro" "$V" </dev/null >/dev/null 2>&1 &
p=$!; tv=$(now)
# Game Mode only shows a window it can tie to the game (process id / STEAM_GAME tag); ffplay's has neither.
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
g=$(cat "$GAP" 2>/dev/null); lead=$(awk -v g="${g:-8}" -v l=$LEN 'BEGIN{g=g+0; if(g<1)g=1; g=g-0.5; if(g>l-1)g=l-1; printf "%.2f", g}')
sleep "$(awk -v l=$LEN -v g="$lead" 'BEGIN{printf "%.2f", l-g}')"
t0=$(now)
"$@" &
e=$!
# wait for ES-DE's NEW window (not one left from an earlier start), then close the intro
( for i in $(seq 1 600); do
    new=$(comm -13 <(echo "$before") <(esde_wins) | head -1)
    if [ -n "$new" ]; then
      g=$(awk -v a="$t0" -v b="$(now)" 'BEGIN{printf "%.2f", b-a}')
      echo "$g" > "$GAP"
      # let the intro finish if ES-DE was faster than planned
      left=$(awk -v s="$tv" -v n="$(now)" -v l=$LEN 'BEGIN{x=l-(n-s); printf "%.2f", (x>0?x:0)}')
      sleep "$left"; kill $p 2>/dev/null
      echo "ES-DE window after ${g}s (started ${lead}s before the intro ended)" >> "$LOG"; break
    fi
    kill -0 $e 2>/dev/null || { kill $p 2>/dev/null; echo "ES-DE exited before showing a window" >> "$LOG"; break; }
    sleep 0.1
  done ) &
wait $e
kill $p 2>/dev/null
