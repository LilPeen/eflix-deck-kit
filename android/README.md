# ES-DE + E-Flix Games on Android, without E-Mirror (standalone)

**Preferred: the E-Vault app** (LilPeen/e-vault). Install it on the tablet or phone, sign in once, press Set up: the
whole E-Flix Games library shows in ES-DE, a game downloads when you start it (to the SD card by default), saves sync
before, during and after each game and every 6 hours on Wi-Fi, and "Remove" frees a game's space again. It works like
the Steam Deck kit and like E-Mirror on the phone, with the same maps. Its guide: `README.md` in LilPeen/e-vault.

**Fallback: this computer tool** (`esde-android.py`, below), for a device where you can't or don't want to install
E-Vault. It brings the device in step over adb every time you run it.

Using **E-Mirror** on the phone? It has the same thing built in (guide `ESDE-PHONE.md` in the E-Mirror repo,
LilPeen/vivi).

| | E-Vault app (preferred) | E-Mirror (phone/car) | This adb tool (fallback) |
| --- | --- | --- | --- |
| Whole library in ES-DE | Yes, downloads when you start a game | Yes, downloads when you start a game | No: only the games you send to the device |
| How games get there | Start one in ES-DE | Start one in ES-DE | Add it to the RomM collection **My Tablet**, then run the tool |
| Where | SD card (default) or the device | The phone | ES-DE's ROM folder |
| Save sync (RetroArch) | Before/while/after each game, plus every 6 h | When a game starts and when it saves, plus every 6 h | Every time the tool runs |
| Save sync (Eden, Dolphin, PPSSPP) | No (Android keeps their folders from apps) | No (same) | Every time the tool runs (Switch, Wii, GameCube card, PSP) |
| Switch / Wii U | Downloads (with an emulator, e.g. Eden) or the E-Flix stream | Opens the E-Flix stream | Copied like other games (Eden) |
| Free space | Remove in the app (back to a placeholder) | Remove downloaded games | Delete by hand |
| Needs | The app on the device | E-Mirror on the device | A computer with adb that can reach the device |

The tool and E-Vault can be used on the same device: the tool follows ES-DE's ROM folder (E-Vault moves it to the SD
card) and replaces E-Vault's placeholders with the real game.

## What you need

- The device: **ES-DE** (your Patreon APK), **RetroArch** (64-bit, `com.retroarch.aarch64`, from retroarch.com, not
  Google Play), and any standalone emulators you like (PPSSPP, Dolphin, ...).
- A computer with `adb` and Python 3, and a copy of this repo.
- An E-Flix Games (RomM) account.

## One-time setup

1. **ES-DE first start.** Open ES-DE on the device. Allow file access, keep the ES-DE folder at `/sdcard/ES-DE`, pick
   `/storage/emulated/0/ROMs` as the ROMs folder and say **yes** to "create system directories". Close ES-DE.
2. **RetroArch first start.** Open RetroArch once, then close it. In RetroArch's Online Updater › Core Downloader,
   get the cores for your systems (for example Snes9x, mGBA, Gambatte, Genesis Plus GX, PCSX ReARMed,
   Mupen64Plus-Next or ParaLLEl N64, FCEUmm).
3. **Wireless debugging.** On the device: Settings › Developer options › Wireless debugging › On. Pair it with your
   computer once (`adb pair <ip>:<pair port>` and the code it shows), then `adb connect <ip>:<port>`. Over
   Tailscale use the device's Tailscale address.
4. **Sign in to E-Flix Games (pairing).** On the computer:

   ```bash
   python3 android/esde-android.py pair --device tablet --serial <ip>:<port> --romm https://games.example.com/api
   ```

   It shows a code and a link. Open the link while signed in to E-Flix Games and approve it. The sign-in is kept in
   `~/.config/eflix-android/tablet.token` (only your user can read it). Nobody needs to see or copy it.
5. **Pick games.** On the E-Flix Games site, make a collection called **My Tablet** (for a phone: **My Phone**, i.e.
   "My" + the `--device` name) and add the games you want on the device.

## Every time (or whenever you added games)

```bash
python3 android/esde-android.py run --device tablet
```

- Close ES-DE on the device first, so it picks up the new lists (if it's open, games and saves still sync and the
  lists follow next time).
- `--collection "My Deck"` copies another collection instead of "My Tablet", e.g. the same games as the Steam Deck.
- Games over 1 GB ask first. Add `--big-ok` to say yes to all of them, or `--game <id>` for one more game by its
  RomM id. `--dry-run` shows what would happen without changing anything.
- Then open ES-DE: your games are there with names, descriptions, covers, and an **On this Tablet** collection.

**The Steam Deck's look:** add `--theme` once (`run --device tablet --theme`). It downloads the Canvas theme from its
own GitHub page (about 155 MB, free to share: CC0), puts the E-FLIX splash on ES-DE's start screen and sets ES-DE to
Canvas, dark capsule colours, carousel layout, aspect ratio automatic (Canvas has 19.5:9 and 16:10 for phones and
tablets). It only switches the theme if ES-DE still has its first-start theme; a theme you picked stays. Restart
ES-DE to see it. Undo: ES-DE's menu › UI settings › Theme, or copy `es_settings.xml.bak-eflix-theme` back.

**Adding games later (pick them yourself):**
- On the E-Flix Games site, add the game to the collection this device copies (the owner's tablet uses `--collection
  "My Deck"`, the same games as the Steam Deck; a separate "My Tablet" collection can be made any time and then used
  without `--collection`), then run the tool again. Games over 1 GB are skipped unless you add `--big-ok`.
- Or copy one game by its RomM id (the number in its E-Flix Games page address): `run --device tablet --game 15591 --big-ok`
  copies just that game, even if it's big (`--big-ok` then only applies to the games you named, as long as you don't
  also pass `--collection`).
- Switch games need Eden with your own keys and firmware (Eden › Install keys / Install firmware, or copied in by the
  setup helper); ES-DE starts Switch games in Eden by default.
- Snapdragon/Adreno devices (e.g. Galaxy Tab S9, Adreno 740): if a Switch game drops back to the home screen a few
  seconds in, the stock graphics driver crashed. Eden › Settings › GPU Driver Manager › fetch the newest
  **Mr. Purple Turnip** (Eden's recommended driver) and select it. Fixed Mario Kart 8 on the Tab S9 (2026-12-14).

**Touch controls:** ES-DE's own touch buttons stay on and fade after 4 seconds (ES-DE's default is 6), so with a
controller they are out of the way; tap the screen to bring them back. Controllers always work. To turn them off: ES-DE
menu › Input device settings › Enable touch overlay (only with a controller connected). In games, RetroArch shows its
on-screen pad only while no controller is connected, Eden hides its buttons on controller input.

`python3 android/esde-android.py status --device tablet` shows what is installed, free space and the last run.

## What it changes on the device

- ES-DE's ROM folder `<ROMs>/<system>/` (`/sdcard/ROMs`, or the SD card's ROMs folder when E-Vault set ES-DE to it): the games (never deletes anything there; an E-Vault placeholder is replaced by the real game).
- `/sdcard/ES-DE/gamelists/<system>/gamelist.xml`, `downloaded_media/`, `collections/custom-On this Tablet.cfg`,
  and the `CollectionSystemsCustom` line in `es_settings.xml`. The first change to each file keeps a `.bak-eflix` copy.
- `/sdcard/RetroArch/system/`: BIOS files from E-Flix Games that were missing, plus the names cores look for
  (the Saturn BIOS as `sega_101.bin` / `mpr-17933.bin`, like the Deck).
- RetroArch's `retroarch.cfg` (backup `retroarch.cfg.bak-eflix`): quit with **Select + Start**, menu with **L3 + R3**,
  on-screen buttons hidden while a controller is connected, and once: **pick up where you left off** (RetroArch
  saves the moment you quit and loads it next time; turn it off in RetroArch's menu if you don't want it, the tool
  won't turn it back on).
- Saves: RetroArch battery saves (`/sdcard/RetroArch/saves/<core>/<game>.srm`) go up to E-Flix Games when they
  changed and come down when E-Flix Games has a newer one. The device's copy is backed up on the computer first
  (`~/.local/share/eflix-android/tablet/history/`); E-Flix Games keeps the last 10 of each game.
- Standalone emulators: adb can reach their folders under `Android/data` (apps can't, on Android 11 and later), so
  the tool also syncs **Switch** saves in Eden, **Wii** saves in Dolphin and **PSP** saves in PPSSPP (same archives as
  the Deck and the stream PCs, newer wins, device copy backed up first), and the **GameCube** memory card (Dolphin's
  GCI folder, per save file, merged with the shared card). Eden's user folder is translated to the one the other devices
  use, and your Eden profile list stays as it is. Close the emulator first (an open one is skipped). Games put on the
  device by E-Vault count too. Not possible: **PS1 in DuckStation** (it keeps its memory cards private; pick PCSX
  ReARMed or SwanStation for PS1 if you want PS1 saves to sync), **PS2** (Android PS2 emulators use one 8 MB card file,
  E-Flix keeps a PCSX2 folder card), **3DS** (Azahar's folder is wherever you pick it on first start).

## Undo

Copy the `.bak-eflix` files back over the originals (with ES-DE and RetroArch closed) and delete the games you don't
want from `/sdcard/ROMs`. Revoke the device's sign-in on the E-Flix Games site (Settings › devices / tokens).
