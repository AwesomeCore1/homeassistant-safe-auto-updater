# Changelog

## 0.1.5

- Added automatic cleanup of old auto-update backups with `backup_retention_days` (0 = keep everything, the previous behaviour).
- Added `backup_keep_minimum` (default 2): the newest auto backups are never deleted, even if no updates ran for a long time.
- Only backups made by this app are removed: slugs it recorded, or full backups named exactly `<prefix> YYYY-MM-DD HH:MM`. Manual and other backups are never touched.
- Cleanup also runs on days without updates, and a cleanup failure is logged as a warning without stopping the update run.
- Dashboard shows the retention setting and how many backups the last cleanup removed.

## 0.1.4

- Derive the runtime-reported app version from Home Assistant's `BUILD_VERSION` instead of hardcoding it in the startup wrapper.
- Keep the Supervisor v1 `/refresh_updates` compatibility fix without tying it to one specific release number.
- This is the first release intended to follow the immutable version/tag workflow end-to-end.

## 0.1.3

- Added automatic GitHub Release publishing with immutable `vX.Y.Z` tags.
- Added CI protection that rejects changes to an app version that has already been published.
- Backfilled GitHub Releases for 0.1.0, 0.1.1 and 0.1.2.

## 0.1.2

- Fixed `403 Forbidden` during update checks for manager-role apps using the Supervisor v1 API.
- Use the v1-compatible `/refresh_updates` endpoint instead of `/reload_updates`.
- Report the corrected app version in startup logs and API User-Agent at runtime.

## 0.1.1

- Fixed Supervisor API authentication when running from the Home Assistant base image.
- Start the updater through `with-contenv` so `SUPERVISOR_TOKEN` is available to the Python process.
- No additional Home Assistant permissions were added; `hassio_api: true` with the `manager` role remains in use.

## 0.1.0

- Initial release.
- Scheduled update run, default 04:00 Europe/Amsterdam.
- Full backup before updates.
- Sequential app/add-on, Core and HAOS updates.
- Persistent reboot recovery for HAOS updates.
- Ingress dashboard with status, logs and manual run button.
- Configurable delay for monthly Core `.0` releases.
