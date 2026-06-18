@echo off
setlocal

set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

py -3 "%PROJECT_DIR%mysql_backup_gui.py"
