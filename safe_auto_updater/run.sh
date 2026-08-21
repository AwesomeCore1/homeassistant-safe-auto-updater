#!/usr/bin/with-contenv bashio

bashio::log.info "Starting Safe Auto Updater"

# Supervisor v1 compatibility: the manager role may call /refresh_updates,
# while /reload_updates is reserved for v2/admin. Patch the bundled 0.1.x
# source at container start until the updater is migrated fully to v2.
sed -i \
  -e 's#/reload_updates#/refresh_updates#g' \
  -e 's#safe-auto-updater/0\.1\.0#safe-auto-updater/0.1.2#g' \
  -e 's#Safe Auto Updater 0\.1\.0 gestart#Safe Auto Updater 0.1.2 gestart#g' \
  /app.py

exec python3 -u /app.py
