@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYC=python
where py >nul 2>nul && set PYC=py -3
%PYC% server.py
pause
