@echo off
setlocal
set "DEST=%LOCALAPPDATA%\Programs\GestureRemote"
echo Installing Gesture Remote to "%DEST%" ...
rem Close a running copy so its files can be replaced.
taskkill /IM GestureRemote.exe /F >nul 2>&1
ping -n 2 127.0.0.1 >nul
robocopy "%~dp0." "%DEST%" /E /NFL /NDL /NJH /NJS /NP /XF Install.cmd >nul
if %ERRORLEVEL% GEQ 8 (
  echo Copy failed.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Gesture Remote.lnk');" ^
  "$s.TargetPath='%DEST%\GestureRemote.exe'; $s.WorkingDirectory='%DEST%';" ^
  "$s.IconLocation='%DEST%\GestureRemote.exe,0'; $s.Description='Control VLC with hand gestures'; $s.Save()"
rem Start with Windows in watch mode, and start it now.
"%DEST%\GestureRemote.exe" --autostart on
start "" "%DEST%\GestureRemote.exe" --auto
echo.
echo Done.
echo  - Gesture Remote now runs in the system tray (hand icon near the clock) and starts with Windows.
echo  - The camera turns on by itself while a video is open in VLC, and off when VLC closes.
echo  - The "Gesture Remote" desktop shortcut shows the camera window.
echo First launch: if VLC is open, close it once so Gesture Remote can switch on VLC's Web interface.
echo To uninstall, run Uninstall.cmd in "%DEST%".
pause
