@echo off
rem E-Flix save sync (2026-12-14): GLaDOS EmuDeck saves <-> RomM via decksync in WSL. Remove this file to stop.
wsl.exe -d Ubuntu -e python3 /home/emiro/eflix-decksync/decksync.py post %1 >nul 2>&1
