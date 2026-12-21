@echo off
rem Puts a "Battlecast" shortcut on your desktop. Double-click it to play.
rem Run this again if you move this folder.
set "BC_TARGET=%~dp0Play Battlecast.bat"
set "BC_FOLDER=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Battlecast.lnk';" ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk);" ^
  "$s.TargetPath = $env:BC_TARGET; $s.WorkingDirectory = $env:BC_FOLDER; $s.WindowStyle = 7;" ^
  "$s.Description = 'Start Skylanders Battlecast';" ^
  "$icon = Join-Path $env:ProgramFiles 'BlueStacks_nxt\HD-Player.exe'; if (Test-Path $icon) { $s.IconLocation = $icon + ',0' };" ^
  "$s.Save(); Write-Host ('Made ' + $lnk)"
pause
