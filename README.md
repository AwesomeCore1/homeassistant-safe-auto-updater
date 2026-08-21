# Safe Auto Updater for Home Assistant

Safe Auto Updater is a Home Assistant app/add-on that performs scheduled updates in a conservative order, with a full backup first and persistent recovery around Home Assistant OS reboots.

Default schedule: **04:00 Europe/Amsterdam**.

## What it updates

- Installed Store-managed Home Assistant apps/add-ons
- Home Assistant Core
- Home Assistant OS

The Supervisor itself is deliberately left to Home Assistant. HACS integrations and arbitrary `update.*` entities are deliberately excluded so device firmware is never installed accidentally.

## Safety order

1. Refresh update information.
2. Create one full backup if selected updates exist.
3. Update Store-managed apps/add-ons sequentially.
4. Update Home Assistant Core and verify it comes back healthy.
5. Update Home Assistant OS last.
6. Persist the expected OS version.
7. Reboot the host when configured.
8. Verify HAOS and Core after boot before marking the run successful.

If an app/add-on or Core update fails, the run stops before HAOS is touched.

## Install from Home Assistant

1. In Home Assistant open **Settings → Apps → App Store**.
2. Open the **⋮** menu and choose **Repositories**.
3. Add `https://github.com/AwesomeCore1/homeassistant-safe-auto-updater`.
4. Open **Safe Auto Updater** and click **Install**.
5. Start the app. The default configuration already runs daily at 04:00 Europe/Amsterdam.

See [`safe_auto_updater/DOCS.md`](safe_auto_updater/DOCS.md) for all options and safety details.

## Local development

The app can also be installed locally by copying `safe_auto_updater/` into `/addons/safe_auto_updater/` on a Home Assistant OS/Supervised installation.
