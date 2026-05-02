@echo off
REM First run creates the container; subsequent runs just start it.
REM Data persists in the uptime-kuma-data Docker volume.
REM After running, open: http://localhost:3001

docker ps -a --format "{{.Names}}" | findstr /x "uptime-kuma" >nul 2>&1
if %errorlevel% == 0 (
    docker start uptime-kuma
) else (
    docker run -d ^
        --name uptime-kuma ^
        --restart no ^
        -p 3001:3001 ^
        -v uptime-kuma-data:/app/data ^
        louislam/uptime-kuma:1
)

echo Uptime Kuma running at http://localhost:3001
