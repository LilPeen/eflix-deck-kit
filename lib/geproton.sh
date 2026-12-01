#!/bin/bash
# E-Flix Deck Kit: install the newest GE-Proton (checksum verified) if this Deck has no GE-Proton yet.
C="$HOME/.local/share/Steam/compatibilitytools.d"; mkdir -p "$C"
ls "$C" 2>/dev/null | grep -q '^GE-Proton' && { echo "GE-Proton already installed"; exit 0; }
J=$(curl -fsSL https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest) || { echo "GE-Proton: GitHub not reachable"; exit 1; }
url=$(echo "$J" | python3 -c "import json,sys;print([a['browser_download_url'] for a in json.load(sys.stdin)['assets'] if a['name'].endswith('.tar.gz') and 'aarch64' not in a['name']][0])")
sum=$(echo "$J" | python3 -c "import json,sys;print([a['browser_download_url'] for a in json.load(sys.stdin)['assets'] if a['name'].endswith('.sha512sum') and 'aarch64' not in a['name']][0])")
d=$(mktemp -d); f="$d/$(basename "$url")"
echo "downloading $(basename "$url")"
curl -fsSL -o "$f" "$url" && curl -fsSL -o "$f.sha512sum" "$sum" || { rm -rf "$d"; echo "GE-Proton: download failed"; exit 1; }
(cd "$d" && sha512sum -c --status "$(basename "$f").sha512sum") || { rm -rf "$d"; echo "GE-Proton: checksum mismatch, not installed"; exit 1; }
tar -xzf "$f" -C "$C" && echo "installed $(basename "$url" .tar.gz)"; rm -rf "$d"
