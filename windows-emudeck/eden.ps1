# E-Flix (2026-12-14): Steam ROM Manager launcher for Eden on GLaDOS (EmuDeck parser "Nintendo Switch - Eden").
# Saves: decksync pre (pull newer RomM save) -> Eden -> decksync post (push). Never blocks the game if WSL is down.
$exe = "$env:APPDATA\EmuDeck\Emulators\eden-windows-msvc\eden.exe"
$rom = ($args | Where-Object { $_ -notmatch '^-' } | Select-Object -Last 1)
$ds = '/home/emiro/eflix-decksync/decksync.py'
try { if ($rom) { & wsl.exe -d Ubuntu -e python3 $ds pre "$rom" *> $null } } catch {}
$argl = ($args | ForEach-Object { '"' + $_ + '"' }) -join ' '
Start-Process -FilePath $exe -ArgumentList $argl -Wait
try { if ($rom) { & wsl.exe -d Ubuntu -e python3 $ds post "$rom" *> $null } } catch {}
