@echo off
chcp 65001 >nul
echo Installing dependencies for Freelancehunt Parser...
echo.
pip install curl_cffi beautifulsoup4 lxml pandas telethon
echo.
echo Installation complete!
pause
