#!/bin/bash
# E-Flix: play the E-FLIX intro, then start ES-DE (Steam launch options: esde-intro.sh %command%).
# Turn the intro off: touch ~/.local/share/eflix/no-intro
V="$HOME/.local/share/eflix/art/esde/intro.webm"
if [ -f "$V" ] && [ ! -e "$HOME/.local/share/eflix/no-intro" ] && command -v ffplay >/dev/null; then
  timeout 15 ffplay -hide_banner -loglevel error -fs -autoexit -noborder -window_title "E-Flix" "$V" </dev/null >/dev/null 2>&1
fi
exec "$@"
