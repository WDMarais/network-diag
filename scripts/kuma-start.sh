#!/usr/bin/env bash
# First run: creates the container.
# Subsequent runs: starts it if stopped.
# Data persists in the 'uptime-kuma-data' Docker volume across restarts.
#
# After running, open: http://localhost:3001

if docker ps -a --format '{{.Names}}' | grep -q '^uptime-kuma$'; then
    docker start uptime-kuma
else
    docker run -d \
        --name uptime-kuma \
        --restart no \
        -p 3001:3001 \
        -v uptime-kuma-data:/app/data \
        louislam/uptime-kuma:1
fi

echo "Uptime Kuma running at http://localhost:3001"
