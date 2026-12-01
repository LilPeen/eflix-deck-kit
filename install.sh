#!/bin/bash
# E-Flix Deck Kit bootstrap. In Desktop Mode, open Konsole and paste:
#   bash <(curl -fsSL https://raw.githubusercontent.com/LilPeen/eflix-deck-kit/main/install.sh)
set -e
K="$HOME/.local/share/eflix-kit"
tmp=$(mktemp -d)
echo "Downloading the E-Flix Deck Kit..."
curl -fsSL https://github.com/LilPeen/eflix-deck-kit/archive/refs/heads/main.tar.gz | tar -xz -C "$tmp"
rm -rf "$K"; mkdir -p "$(dirname "$K")"; mv "$tmp/eflix-deck-kit-main" "$K"; rm -rf "$tmp"
exec bash "$K/kit.sh"
