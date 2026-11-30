@echo off
rem Tarti koprusu: bu bilgisayarin Bluetooth u tartiyi okur, olcumleri sunucuya gonderir.
rem Ayarlar: .env icinde GATEWAY_SERVER_URL ve GATEWAY_TOKEN
cd /d %~dp0
.venv\Scripts\python.exe -m akilli_tarti.gateway
pause
