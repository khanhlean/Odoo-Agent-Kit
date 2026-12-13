@echo off
setlocal

set "MODULE="
set "DB=-d vt_0404"
set "DEV_MODE="
set "ODOO_ROOT=C:\Users\caogi\Documents\Viettire"
set "ODOO_VENV=%ODOO_ROOT%\.venv\Scripts\activate.bat"
set "ODOO_CONF=%ODOO_ROOT%\odoo.conf"
set "LOG_MONITOR=%~dp0odoo_log_monitor.py"
set "ODOO_BIN=%ODOO_ROOT%\core\odoo-bin"
set "ODOO_TITLE=VT"

REM ======= Kill Odoo và Log Monitor chạy nền (nếu có) =======
powershell -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*odoo-bin*' -or $_.CommandLine -like '*odoo_log_monitor.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

REM ======= Chuyển đến thư mục Odoo gốc =======
cd /d "%ODOO_ROOT%"

REM ======= Khởi tạo tham số chạy =======
set "ODOO_CMD=python %ODOO_BIN% -c %ODOO_CONF% %MODULE% %DB% %DEV_MODE%"

echo ====================================================
echo 🚀 Khởi chạy hệ thống Monitor Wrapper...
echo ====================================================

REM ======= Bật cửa sổ mới và tự động đóng cửa sổ mồi =======
start "%ODOO_TITLE%" cmd /c "%ODOO_VENV% && python %LOG_MONITOR% odoo.log --cmd %ODOO_CMD%"

endlocal
