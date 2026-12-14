#!/bin/sh
# E-Flix: GLaDOS EmuDeck saves <-> RomM (decksync with paths.json), every 15 min from cron (2026-12-14).
# Games first: does nothing while any emulator runs on Windows, or when Windows can't be asked.
L=$HOME/.local/share/eflix/decksync-data/glados-sync.lock
exec 9>"$L"; flock -n 9 || exit 0
T=$(/mnt/c/WINDOWS/system32/tasklist.exe /FO CSV /NH 2>/dev/null) || exit 0
[ -n "$T" ] || exit 0
echo "$T" | grep -qiE '^"(retroarch|dolphin|pcsx2[^"]*|duckstation[^"]*|ppsspp[^"]*|azahar[^"]*|cemu|eden|melonds|ryujinx|rpcs3|xemu|xenia[^"]*|shadps4[^"]*|vita3k|supermodel|scummvm)\.exe"' && exit 0
exec nice -n 15 python3 "$HOME/eflix-decksync/decksync.py" "${1:-sync}"
