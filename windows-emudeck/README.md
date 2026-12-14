# EmuDeck for Windows (GLaDOS) save sync

Same saves as the Deck: `lib/decksync.py` runs in the PC's WSL (Ubuntu) with a per-machine `paths.json`
(`~/.local/share/eflix/decksync-data/paths.json`, example `paths.glados.json`). Same save names, core tags and rules as
the Deck: only one side changed -> copy it; both changed -> newest wins, the losing local copy goes to
`~/.local/share/eflix/decksync-data/history/`.

Install (WSL user, not root):
1. `~/eflix-decksync/decksync.py` (copy of lib/decksync.py) + `glados-sync.sh`; `~/.config/eflix/decksync.conf` with `ROMM_URL=` and `WEB_URL=`.
2. `paths.json` as above. `index_from_api` because `D:\Emulation\roms\<system>` are links to the RomM share that WSL can't follow.
3. `python3 ~/eflix-decksync/decksync.py pair` -> the RomM owner approves the code (decksync.conf DEVICE_NAME=GLaDOS EmuDeck, DEVICE_PLATFORM=Windows).
4. cron: `*/15 * * * * ~/eflix-decksync/glados-sync.sh` (does nothing while any emulator runs on Windows).
5. ES-DE: `CustomEventScripts` true in es_settings.xml; the two .bat files in `ES-DE\scripts\game-start` and `game-end`.
   ES-DE launches get the per-game hooks (needed for Wii / 3DS / PSP / Wii U archives); LaunchBox launches only get the
   15-minute catch-up (RetroArch .srm, melonDS, DuckStation cards, GameCube GCI and PS2 folder card).
6. PCSX2 slot 1 must be a FOLDER card (Mcd001.ps2 directory), like the Deck; a single-file card is skipped.

Switch (2026-12-14): Eden v0.2.1 (same as Deck/tablet/phone/stream) is GLaDOS's Switch emulator, portable in
`%APPDATA%\EmuDeck\Emulators\eden-windows-msvc` (EmuDeck's own path, so ES-DE's EmuDeck find rule finds it) with its data in
`user\` (paths.json `"eden"`). Its profile is RomM's (profiles.dat from a RomM Eden save), so save folders match the Deck's.
`"catchup": ["switch"]` re-checks every Switch game each 15-minute run (pulls newer RomM saves, pushes saves made from
LaunchBox/Steam, which have no hooks); save folders are also found from the title id in the file name.
`eden.ps1` = Steam ROM Manager launcher for the Eden parser (decksync pre -> Eden -> post). Ryujinx stays installed
as a per-game alternative (its saves are not synced).

Not synced on GLaDOS: Dreamcast (RetroArch Flycast VMU naming not set up like the Deck's), PS3 (RPCS3 dev_hdd0 not found
in EmuDeck's folder).
