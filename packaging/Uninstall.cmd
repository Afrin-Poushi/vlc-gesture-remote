@echo off
setlocal
set "DEST=%LOCALAPPDATA%\Programs\GestureRemote"
echo Removing Gesture Remote...
taskkill /IM GestureRemote.exe /F >nul 2>&1
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Gesture Remote.lnk" >nul 2>&1
powershell -NoProfile -Command "Remove-Item -LiteralPath ([Environment]::GetFolderPath('Desktop')+'\Gesture Remote.lnk') -ErrorAction SilentlyContinue"
echo VLC's Web interface stays on. To turn it off: VLC ^> Tools ^> Preferences ^> All ^> Interface ^> Main interfaces ^> untick "Web".
echo Your settings are kept in "%APPDATA%\GestureRemote" (delete that folder to remove them).
cd /d "%TEMP%"
ping -n 2 127.0.0.1 >nul
rmdir /s /q "%DEST%"
echo Done.
pause
