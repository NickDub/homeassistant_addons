#!/usr/bin/with-contenv bashio

bashio::log.info "Starting NASPi Control..."
exec python3 -u /app/main.py
