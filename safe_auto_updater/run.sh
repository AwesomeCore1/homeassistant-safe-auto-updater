#!/usr/bin/with-contenv bashio

bashio::log.info "Starting Safe Auto Updater ${ADDON_VERSION:-unknown}"

version="${ADDON_VERSION:-unknown}"

# Supervisor v1 compatibility: the manager role may call /refresh_updates,
# while /reload_updates is reserved for v2/admin.
sed -i \
  -e 's#/reload_updates#/refresh_updates#g' \
  -e "s#safe-auto-updater/0\.1\.0#safe-auto-updater/${version}#g" \
  -e "s#Safe Auto Updater 0\.1\.0 gestart#Safe Auto Updater ${version} gestart#g" \
  /app.py

exec python3 -u /app.py
