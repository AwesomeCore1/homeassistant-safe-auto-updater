#!/usr/bin/with-contenv bashio

bashio::log.info "Starting Safe Auto Updater"
exec python3 -u /app.py
