#!/bin/bash
# E-Flix: sign Junk-Store into Epic (E-Flix Deck Kit). Desktop Mode only.
L="flatpak run com.github.derrod.legendary"
U=~/.var/app/com.github.derrod.legendary/config/legendary/user.json
echo "== Epic sign-in for Junk-Store =="
if [ ! -s "$U" ]; then
  $L auth 2>&1 | grep -v -E "ld.so|Gamescope WSI"
fi
if [ ! -s "$U" ]; then
  echo; echo "The login window didn't hand the code back. Manual way:"
  echo "Sign in on the page that opens, copy the authorizationCode value (inside the quotes), paste it here."
  $L auth --disable-webview 2>&1 | grep -v -E "ld.so|Gamescope WSI"
fi
echo
if [ -s "$U" ]; then echo "Signed in. Go back to Game Mode and open Junk-Store > Epic."; else echo "Still not signed in. Run this again, or ask whoever shared this kit."; fi
"$HOME/homebrew/plugins/Junk-Store/scripts/junk-store.sh" Epic loginstatus --flush-cache >/dev/null 2>&1 || true
read -rp "Press Enter to close..."
