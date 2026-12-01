#!/bin/bash
# E-Flix Save Sync: link this Deck to your E-Flix Games account (device code you approve in a browser).
E="$HOME/.local/share/eflix"; ICON="$E/eflix-192.png"; OUT=$(mktemp)
echo "== E-Flix Games save sync: pairing =="
"$E/decksync" pair > "$OUT" 2>&1 & P=$!
for i in $(seq 1 30); do grep -q '^CODE' "$OUT" && break; sleep 1; done
line=$(grep -m1 '^CODE' "$OUT")
if [ -z "$line" ]; then
  cat "$OUT"; echo "Couldn't reach E-Flix Games. Check the internet and try again."; kill $P 2>/dev/null
  [ "$1" = "--kit" ] || read -rp "Press Enter to close..."; exit 1
fi
code=$(echo "$line" | awk '{print $2}'); url=$(echo "$line" | grep -o 'https://[^ ]*')
echo "Code: $code"; echo "Approve at: $url"
zenity --info --width=460 --window-icon="$ICON" --title="E-Flix Save Sync" --text="On your phone or PC, open:\n\n<b>$url</b>\n\nSign in to E-Flix Games and approve the code <b>$code</b>.\n\nThis window can stay open; the Deck finishes by itself once you approve (15 min limit)." 2>/dev/null &
wait $P
cat "$OUT" | grep -v '^CODE'
if grep -q '^PAIRED' "$OUT"; then
  echo "Paired! Saves now sync when you start and quit a game, and every 15 minutes."
  "$E/decksync" index >/dev/null 2>&1; rc=0
else
  echo "Not paired (code expired or was not approved). Press the 'E-Flix Save Sync (pair)' app to try again."; rc=1
fi
rm -f "$OUT"
[ "$1" = "--kit" ] || read -rp "Press Enter to close..."
exit $rc
