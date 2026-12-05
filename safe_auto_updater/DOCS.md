# Safe Auto Updater

Safe Auto Updater performs Home Assistant updates in a conservative order:

1. Refresh update information.
2. Determine whether selected updates are available.
3. Create one full backup if updates will be installed.
4. Update installed apps/add-ons sequentially, excluding this updater itself.
5. Update Home Assistant Core and verify the installed version afterwards.
6. Update Home Assistant OS last.
7. Persist the expected HAOS version and reboot the host.
8. After reboot, start automatically and verify HAOS before marking the run successful.

## Defaults

- Schedule: `04:00`
- Time zone: `Europe/Amsterdam`
- Full backup: enabled
- Apps/add-ons: enabled
- Core: enabled
- HAOS: enabled
- Automatic reboot after HAOS: enabled
- Core monthly `.0` delay: 3 days from the first time this app sees that version
- Catch up a missed scheduled run later in the day: disabled

Patch releases such as `2026.8.1` are not delayed by the `.0` setting.

## Safety behaviour

- Only one update run can execute at a time.
- The updater never tries to update itself during its own run.
- System-managed apps are skipped.
- An app/add-on is checked for Store availability before updating.
- If an app/add-on update fails, the run stops before Core or HAOS.
- If Core fails to update or fails verification, HAOS is not updated.
- HAOS is always installed last.
- Reboot state is written to `/data/state.json` before requesting the host reboot.
- After a HAOS reboot, the expected OS version is verified before success is recorded.
- The Supervisor's own update is intentionally left to Home Assistant/Supervisor.

This app does not automatically restore a backup after a failed update. Automatic restore can be destructive when the failure cause is unknown; the backup is created so recovery remains available through Home Assistant.

## Installation

1. Open **Settings → Apps → App Store** in Home Assistant.
2. Open **⋮ → Repositories**.
3. Add `https://github.com/AwesomeCore1/homeassistant-safe-auto-updater`.
4. Install **Safe Auto Updater**.
5. Review the Configuration tab.
6. Start it and enable its sidebar entry if desired.

The default configuration already runs at 04:00 in `Europe/Amsterdam`.

## Backup retention

By default every auto backup is kept. To remove old ones automatically, set:

- `backup_retention_days`: delete this app's backups older than this many days (`0` = keep all).
- `backup_keep_minimum`: always keep this many of the newest auto backups, whatever their age (default `2`).

Example: `backup_retention_days: 14` with `backup_keep_minimum: 2` keeps two weeks of auto backups, and never drops below the two newest.

Cleanup runs during every scheduled or manual run, also when there are no updates. It only deletes full backups this app created: either a slug it recorded, or a name that exactly matches `<backup_name_prefix> YYYY-MM-DD HH:MM`. Manual backups, Home Assistant's own scheduled backups and add-on update backups are never removed. If you change `backup_name_prefix`, backups made before 0.1.5 under the old prefix are no longer recognised and stay until you delete them yourself.

## Excluding an app/add-on

Add its Supervisor slug to `exclude_addons`.

## Manual run

Open the Ingress page and press **Nu uitvoeren**. Manual runs do not change the daily schedule marker.

## HACS and other Home Assistant update entities

Version 0.1.0 intentionally installs only Supervisor-managed updates: apps/add-ons, Core and HAOS. HACS custom integrations and device firmware are not automatically included. These appear as Home Assistant `update.*` entities and are deliberately excluded to prevent a generic updater from unexpectedly flashing ESPHome or device firmware.
