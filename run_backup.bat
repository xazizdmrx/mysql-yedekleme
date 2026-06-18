@echo off
setlocal

set "PROJECT_DIR=%~dp0"
set "LOG_DIR=%PROJECT_DIR%logs"
set "RESULT_FILE=%LOG_DIR%\last_result.json"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
if exist "%RESULT_FILE%" del "%RESULT_FILE%"

cd /d "%PROJECT_DIR%"

>> "%LOG_DIR%\backup.log" echo [%date% %time%] Yedek kontrolu basladi.
powershell -NoProfile -ExecutionPolicy Bypass -Command "& py -3 '%PROJECT_DIR%mysql_backup.py' --config '%PROJECT_DIR%config.json' --console-progress --result-file '%RESULT_FILE%' 2>&1 | Tee-Object -FilePath '%LOG_DIR%\backup.log' -Append; exit $LASTEXITCODE"
set "EXIT_CODE=%ERRORLEVEL%"
>> "%LOG_DIR%\backup.log" echo [%date% %time%] Yedek kontrolu bitti. Kod: %EXIT_CODE%
>> "%LOG_DIR%\backup.log" echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%notify_backup.ps1" -ResultFile "%RESULT_FILE%" -ExitCode %EXIT_CODE%

exit /b %EXIT_CODE%
