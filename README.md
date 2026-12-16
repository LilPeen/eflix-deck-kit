<p align="center"><img src="eflix-192.png" width="96" alt="E-Flix"></p>

# E-Flix Deck Kit

One run sets up a Steam Deck the way we run ours: Decky with a good plugin set, the best settings for your games, Epic games in your library, and (if you want) emulators, save sync with E-Flix Games, and remote help.

## Install (about 5 minutes)

1. Press the **Steam** button → **Power** → **Switch to Desktop**.
2. Open **Konsole** (Start menu → System → Konsole).
3. Paste this line and press Enter. (In Konsole, paste is **Ctrl+Shift+V**.)

   ```bash
   bash <(curl -fsSL https://raw.githubusercontent.com/LilPeen/eflix-deck-kit/main/install.sh)
   ```

4. Enter your Deck's admin password. If you never made one, the kit walks you through it.
5. Tick what you want and press OK. When it says **Done**, double-click **Return to Gaming Mode**.

You can run it again any time. Every step checks what is already there and only adds what's missing.

**Updates are automatic.** Once a week (and a few minutes after the Deck starts) the kit checks GitHub for a newer version and quietly replaces its own scripts. It never asks anything, never adds things you didn't pick and never touches your settings or saves. It writes one line to `~/eflix-kit.log` when it updates. To update right now: `bash ~/.local/share/eflix/kit-update.sh`.

## What you can pick

| Option | What you get |
| --- | --- |
| **Decky + plugins** (on by default) | [Decky Loader](https://decky.xyz) plus ProtonDB Badges, HowLongToBeat, SteamGridDB (artwork), TabMaster, CSS Loader and Audio Loader (themes), Game Theme Music, Storage Cleaner, Wine Cellar (Proton versions), AutoFlatpaks, Deck Settings, Lossless Scaling frame-gen (LSFG-VK), Decky-Framegen, Controller Tools and Bluetooth. Plugins come from the official Decky store and their checksums are verified. |
| **E-Optimizer** (on) | Scans every game you have installed and sets Steam's per-game performance profile: frame cap, refresh rate and power limit. About 50 games use settings we tuned by hand; the rest use the best community report for your Deck model (LCD or OLED) from deckverified.games. It never overwrites a per-game profile you made yourself. Then it opens a report with what it set and the recommended in-game graphics settings for each game. Tuned games also get Lossless Scaling frame-gen (if you own it) and GE-Proton where needed; the newest GE-Proton is installed if you have none. Press the **E-Optimizer** desktop button again after installing new games. It closes Steam for a few seconds. |
| **Epic Games** (on) | Junk-Store (your Epic library inside Steam) plus an **Epic Login** desktop button. Use it once in Desktop Mode, then open ⋯ → Decky → Junk-Store → Epic in Game Mode. **Epic cloud saves** work too: before a game starts the Deck takes the cloud save if it's newer, and after you quit it uploads yours, so the Epic launcher on your PC continues where the Deck left off (and the other way round). If both changed, the newer one wins and the other is kept in `~/.local/share/eflix/decksync-data/epic-bak`. Games without Epic cloud saves are skipped. |
| **EmuDeck** | Opens EmuDeck's own installer at the end. Pick Easy Mode. |
| **ES-DE makeover** | Needs EmuDeck (and ES-DE opened once). Sets the [Canvas](https://github.com/Siddy212/canvas-es-de) theme (Art Book Next and Epic Noir Next are installed too: ES-DE menu → UI Settings → Theme), hides the folders that hold apps instead of games, makes save sync work for games started from ES-DE, and adds controller shortcuts (below). Adds an **E-Flix Retro Vault** tile (ES-DE, opens with a short E-FLIX intro; turn it off with `touch ~/.local/share/eflix/no-intro`) and a **Game Over** tile: it lists your downloaded games with size and when you last played, ticks the ones you haven't touched in 30 days, and removes what you pick (saves stay; a removed game turns back into a download-on-start entry, Switch games kept in a folder with their updates and DLC included; Wii U and PS3 game folders just disappear from the list). In Steam you get an **Emulation** collection and a first-place **Emulation** library tab (TabMaster) with ES-DE art. Inside ES-DE, the **On this Deck** entry lists only the games actually on your Deck, and its tile is built from the covers of what you played last. Each game you've played shows its save status at the top of its description, e.g. *💾 Save backed up to E-Flix Games · Dec 2, 4:28 PM* (refreshed every 15 minutes while ES-DE is closed). |
| **E-Flix Games** | An **E-Flix Games** tile in Steam with its own neon art (cover, banner, logo, icon) that plays the E-FLIX intro and then opens the site full screen (Chrome, installed if missing; `touch ~/.local/share/eflix/no-intro` turns the intro off). Sign in once from Game Mode and it remembers you; it uses its own Chrome profile, so a Chrome window left open in Desktop Mode can't get in the way. Taps work as real touch inside it. **Play on the Deck:** in this tile, Play or Stream starts a game right on your Deck (same emulator as ES-DE, downloads first if needed, saves sync) whenever the Deck has it in its library; anything else streams as usual. Its **E-Flix Play** tile, and a **Moonlight** tile if you added Moonlight to Steam, get full library art too (cover, wide, hero, logo, icon; `python3 ~/.local/share/eflix/tileart.py --force` puts it back). The Moonlight art uses Moonlight's own logo (moonlight-stream, GPLv3); `tools/make-tile-art.py` re-renders both sets. Quitting the game returns you to Steam; switch back to E-Flix Games from there. Re-run the kit if you had save sync before this tile existed. Plus **save sync:** your emulator saves (RetroArch incl. Dreamcast, Dolphin, PCSX2, PPSSPP, DuckStation, melonDS, Azahar (3DS), Cemu, RPCS3, Eden) sync with your E-Flix Games account when you start and quit a game, and every 15 minutes. That's the same save on your Deck, the TV and in the browser. You need an E-Flix Games account and its address (if you don't know it, this one isn't for you). The kit shows a code, and you approve it on the E-Flix Games site. With the ES-DE makeover too, ES-DE shows every game in E-Flix Games and downloads one the first time you start it (it never copies games on its own). |
| **2XKO** | Riot's free fighting game, set up the unofficial way described in [LilPeen/2xko-steamdeck](https://github.com/LilPeen/2xko-steamdeck). The kit opens the 2XKO site so you can download the installer, then walks you through the Riot sign-in. Riot doesn't support Linux; play at your own risk. |
| **RustDesk** | Remote-help app (Desktop Mode). The Deck won't go to sleep while someone is connected. Set a permanent password in RustDesk → Settings → Security if you want that. |
| **Tidy up** (on) | Retires CryoUtilities (moves its files to a folder in your home folder; its swap and memory tweaks stay as they are) and moves old desktop shortcut icons (`.desktop` files only; your own files and folders stay) into `~/eflix-kit-old-<date>`. Nothing is deleted. |

**Controller shortcuts in any emulator started from ES-DE:** hold **both stick clicks (L3 + R3)** for 1 second to quit back to the list (View + Menu also works, but the game sees it). DS and 3DS: tap **R3** to swap the screens, tap **L3** to change the 3DS screen layout.

**More from the ES-DE makeover:**
- **Switch games download when you start them**, like every other system: each one is in ES-DE (and Play on the Deck in the E-Flix Games tile) and comes down the first time you start it, with a progress bar and Cancel. Games kept as a folder (base game plus its updates and DLC) come down as the whole folder, so Eden picks up the updates and DLC. Put the ones you want offline in **My Deck**.
- **Send games to your Deck:** on the E-Flix Games site, add games to your **My Deck** collection (the kit creates it for you) from your phone or PC. The Deck downloads them in the background, one at a time (checks every 20 minutes while it's awake and online, keeps 20 GB free). Movies and TV come first: big downloads run at night (1 to 7 AM), or in the day only while E-Flix Games says nobody is streaming; a download that gets interrupted picks up where it stopped. A game you remove with **Game Over** isn't downloaded again unless you start it yourself.
- **Pick up where you left off:** RetroArch systems (NES up to N64, Dreamcast, Saturn, arcade…) save the exact moment when you quit (also with L3 + R3) and continue from there next time. PS1 (DuckStation) already does this. Turn it off in RetroArch's menu if you don't want it; the kit won't turn it back on.
- **Battery presets per system:** on battery, older consoles get a lower power limit (6 W for NES-to-GBA, DS and arcade; 10 W for PS1, N64, Saturn, Dreamcast, PSP and 3DS) and the screen runs at 60 Hz for every console game. Same speed, much longer battery, smoother on the OLED's 90 Hz screen. PS2, GameCube/Wii and Switch keep full power. On the charger the power limit is left alone. Your own numbers go in `~/.config/eflix/perf.conf` (`psx=8`, `OFF=1`, `HZ=0`).
- **Switch mod pack (Eden):** hand-picked patches known to work on emulators. They're on by default: Link's Awakening stable 60 FPS and blur removal, Smash Ultimate boot straight to the menu, Mario Wonder steady frame rate, Mario Tennis Aces 60 FPS map screen. They're installed but off: 60 FPS for Kirby, Luigi's Mansion 3, Paper Mario, Xenoblade and Metroid Dread, plus dynamic-resolution and detail options, because they're heavier on the Deck. To switch one on or off, close the game, press the **…** button (Quick Access), open **E-Flix Mods** and flip the switch next to the game. Each mod says in plain words what it does. (Without Decky: in Eden, right-click the game → **Properties** → **Add-Ons**.) A patch only loads on the game version it was made for; other versions ignore it. Credits: theboy181 and the yuzu community mod list.
- **RetroAchievements:** sign in once with the **RetroAchievements** desktop icon and achievements work in RetroArch, PS1, PS2, GameCube/Wii and PSP. Only the login token is stored, never your password.
- **What you played:** `python3 ~/.local/share/eflix/perfpreset.py report` lists the last 30 days of play on your Deck. It stays on your Deck; nothing is posted anywhere.


## Good to know

- **BIOS video memory (do this once, it helps every game):** power the Deck off. Hold **Volume Up** and press **Power**, then let go when it chimes. Open **Setup Utility** → **Advanced** → **UMA Frame buffer Size** and set it to **4G**. Save and exit. The kit can't do this for you.
- **Swap:** Tidy up sets the swap file to 4 GB (SteamOS ships 1 GB, CryoUtilities uses 16 GB). Together with zram, that works well for everything we tested.

- **Lossless Scaling frame-gen:** buy [Lossless Scaling](https://store.steampowered.com/app/993090/) on Steam, install it, then open ⋯ → Decky → LSFG-VK and press **Install**. Press **E-Optimizer** once more and the 6 heavy games get frame-gen.
- **Decky-Framegen:** on a game with DLSS or FSR, open ⋯ → Decky → Framegen → **Patch**, then turn on frame generation in the game's graphics menu.
- **PS2 saves:** PCSX2 must use a *folder* memory card (Settings → Memory Cards → Create → Folder) for save sync to pick it up.
- **Switch (Eden):** EmuDeck no longer installs a Switch emulator, so the kit adds **Eden** when you pick EmuDeck. Eden needs **your own** `prod.keys` and firmware, dumped from your own Switch (search "dump Switch keys"). The kit does not include them and nobody here will send them. In Eden: File → Open Eden Folder → put `prod.keys` in `keys/`, then Tools → Install Firmware. Switch saves sync with Eden.
- **Emulator updates (automatic):** if you have EmuDeck, the emulators and ES-DE update themselves, never when you start a game. A timer looks every 30 minutes, but only does anything once the Deck has been awake 30+ minutes, is on the charger, and nothing (game, emulator, ES-DE, Moonlight, E-Flix Games) has been open for 45 minutes. Each emulator is checked once a week (RPCS3 once a month, because every update rebuilds its PS3 caches). Their own "new version available" pop-ups are switched off, so you never get asked. After an update it boots one of your games out of sight (muted) for 30 seconds, with your saves copied aside first and put back after. If the game doesn't start, the old version goes straight back and that version is skipped. The previous version is always kept, so going back is one command: `python3 ~/.local/share/eflix/emu-update.py rollback duckstation` (and `pin`/`unpin <name>` to hold one or let it move again, `status` to see everything). **Eden stays put** (Switch keys, firmware and mods are tested on the kit's Eden build), and so do **Dolphin (2609b) and melonDS (1.1)**, so your GameCube/Wii/DS saves and save states match the E-FLIX stream nodes and Android (their flatpaks are also `flatpak mask`ed, so nothing else moves them; `UNPIN="dolphin"` in `~/.config/eflix/emu-update.conf` lifts it), shadPS4 and the EmuDeck app itself update only when you do it. EmuDeck's launchers no longer pull EmuDeck's scripts at every game start (that slowed launches and hung without internet); the updater moves them forward weekly instead. Log: `~/.local/share/eflix/emu-update/emu-update.log`.
- **Battery care + stay awake on the charger (ticked by default):** turns on Steam's own **battery charge limit** at **80 %** (a battery that sits at 100 % on the charger wears out faster) and sets the **plugged in** sleep time to **Never** (a sleeping Deck can't sync saves, update emulators or be reached for remote help; the battery sleep time stays as it is and the screen still dims). Both are normal Steam settings, so you see and change them in **Steam → Settings → Power**; the kit never flips them back. A small check (`eflix-power.timer`, after boot and every 15 minutes) only makes sure the battery controller really uses the limit Steam shows, since a reboot or update can reset it until Steam starts. Your own numbers go in `~/.config/eflix/power.conf` (`CHARGE_LIMIT=85`, `0` = leave alone; `PLUGGED_SLEEP=keep`), then run `python3 ~/.local/share/eflix/power.py setup` in Game Mode. `power.py status` shows what is set; log `~/.local/share/eflix/power.log`. One press of the power button wakes a sleeping Deck.
- **Logs:** `~/eflix-kit.log`. Save sync logs to `~/.local/share/eflix/decksync-data/decksync.log`.

## Extras

- **2XKO** (free-to-play fighter): a separate guide and one-run setup at [LilPeen/2xko-steamdeck](https://github.com/LilPeen/2xko-steamdeck).
- **Android tablet or phone (ES-DE without E-Mirror):** the same RomM games, BIOS names and save sync for ES-DE on Android, run from a computer over adb: [android/README.md](android/README.md).

## Undo

```bash
bash ~/.local/share/eflix-kit/uninstall.sh
```

This removes the kit's own buttons, timers and save-sync hooks. Remove the **E-Flix Retro Vault** and **Game Over** tiles in Steam yourself (Manage → Remove non-Steam game). Decky and its plugins, EmuDeck, RustDesk and your game settings stay; remove those from Decky's settings or the Discover store. Your saves are never deleted.

## What it changes, exactly

Everything is plain bash and Python in this repo:

- `kit.sh`: the installer
- `lib/plugins.py`: Decky store installs
- `lib/eoptimizer.py`: E-Optimizer (tuned table + community lookup)
- `lib/decksync.py`: save sync
- `lib/emu-update.py`: emulator updates (idle-only, boot test, rollback)

The kit writes only to your home folder, apart from the official Decky installer, `systemctl` for Decky's own service and (Tidy up) resizing `/home/swapfile` with sudo. Steam's config files are backed up as `*.bak-eflix-<date>` before E-Optimizer writes them.

Questions? Ask whoever sent you this link.
