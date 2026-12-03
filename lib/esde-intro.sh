#!/bin/bash
# E-Flix: play the E-FLIX intro, then ES-DE (Steam launch options: esde-intro.sh %command%).
# ES-DE takes a few seconds to show its loading screen, so it is started while the intro still plays; how early
# is learned from the last start (decksync-data/intro.gap). Turn the intro off: touch ~/.local/share/eflix/no-intro
V="$HOME/.local/share/eflix/art/esde/intro.webm"
D="$HOME/.local/share/eflix/decksync-data"; LOG="$D/intro.log"; GAP="$D/intro.gap"
LEN=8.6                                   # intro length in seconds
if [ ! -f "$V" ] || [ -e "$HOME/.local/share/eflix/no-intro" ] || ! command -v ffplay >/dev/null; then exec "$@"; fi
mkdir -p "$D"; : > "$LOG"
now() { date +%s.%N; }
SDL_VIDEODRIVER=x11 timeout 15 ffplay -hide_banner -loglevel error -fs -autoexit -noborder -window_title "E-Flix intro" "$V" </dev/null >/dev/null 2>&1 &
p=$!
# Game Mode only shows a window it can tie to the game (process id / STEAM_GAME tag); ffplay's window has neither,
# so Steam's loading spinner would stay on top. Tag it as soon as it appears.
app=$(( (${SteamGameId:-0} >> 32) & 0xFFFFFFFF )); [ "$app" = 0 ] && app=${SteamAppId:-0}   # shortcut id (top 32 bits)
( for i in $(seq 1 40); do
    w=$(xdotool search --name "^E-Flix intro$" 2>/dev/null | head -1)
    if [ -n "$w" ]; then
      xprop -id "$w" -f _NET_WM_PID 32c -set _NET_WM_PID "$p"
      [ "$app" != 0 ] && xprop -id "$w" -f STEAM_GAME 32c -set STEAM_GAME "$app"
      echo "intro window tagged after $i tries (app $app)" >> "$LOG"; break
    fi
    sleep 0.05
  done ) &
lead=$(cat "$GAP" 2>/dev/null); lead=$(awk -v g="${lead:-2}" -v l=$LEN 'BEGIN{g=g+0; if(g<0)g=0; if(g>l-1)g=l-1; printf "%.2f", g}')
sleep "$(awk -v l=$LEN -v g="$lead" 'BEGIN{printf "%.2f", l-g}')"
t0=$(now)
"$@" &
e=$!
# learn how long ES-DE took to show its window, for next time
( for i in $(seq 1 300); do
    if xdotool search --name "^ES-DE$" >/dev/null 2>&1; then
      g=$(awk -v a="$t0" -v b="$(now)" 'BEGIN{printf "%.2f", b-a}')
      echo "$g" > "$GAP"; echo "ES-DE window after ${g}s (started ${lead}s before the intro ended)" >> "$LOG"; break
    fi
    kill -0 $e 2>/dev/null || break; sleep 0.1
  done ) &
wait $e
