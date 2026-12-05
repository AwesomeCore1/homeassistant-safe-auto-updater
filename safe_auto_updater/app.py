#!/usr/bin/env python3
"""Safe Auto Updater for Home Assistant OS/Supervised."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BASE = "http://supervisor"
TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
OPTIONS = Path("/data/options.json")
STATE = Path("/data/state.json")
LOG = Path("/data/update.log")
PORT = 8099
SELF = "safe_auto_updater"
DEFAULTS: dict[str, Any] = {
    "update_time": "04:00",
    "timezone": "Europe/Amsterdam",
    "backup_before_update": True,
    "backup_name_prefix": "Auto update",
    "backup_retention_days": 0,
    "backup_keep_minimum": 2,
    "update_addons": True,
    "update_core": True,
    "update_os": True,
    "reboot_after_os_update": True,
    "core_dot_zero_delay_days": 3,
    "catch_up_missed_run": False,
    "exclude_addons": [],
}


def read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text("utf-8"))
        return value if isinstance(value, dict) else dict(default)
    except (OSError, json.JSONDecodeError):
        return dict(default)


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)


def unwrap(value: Any) -> Any:
    if isinstance(value, dict) and "result" in value:
        if value.get("result") != "ok":
            raise RuntimeError(value.get("message") or "Supervisor API error")
        return value.get("data")
    return value


def api(method: str, path: str, data: dict[str, Any] | None = None, timeout: int = 600) -> Any:
    if not TOKEN:
        raise RuntimeError("SUPERVISOR_TOKEN ontbreekt")
    body = json.dumps(data if data is not None else {}).encode() if method != "GET" else None
    req = urllib.request.Request(
        BASE + path,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "safe-auto-updater/0.1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
            return unwrap(json.loads(raw.decode())) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            payload = json.loads(raw)
            raw = payload.get("message") or str(payload)
        except json.JSONDecodeError:
            pass
        raise RuntimeError(f"{method} {path}: HTTP {exc.code}: {raw}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"{method} {path}: {exc}") from exc


def is_dot_zero(version: str) -> bool:
    return bool(re.fullmatch(r"\d{4}\.\d{1,2}\.0", version or ""))


def is_self_addon(addon: dict[str, Any]) -> bool:
    return str(addon.get("slug", "")).lower().endswith(SELF) or str(addon.get("name", "")).lower() == "safe auto updater"


def parse_date(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def is_auto_backup(backup: dict[str, Any], prefix: str, tracked: set[str]) -> bool:
    """True only for full backups this app made: a slug it recorded, or its exact name pattern."""
    if backup.get("type") not in (None, "full"):
        return False
    if str(backup.get("slug", "")) in tracked:
        return True
    pattern = re.escape(prefix.strip()) + r" \d{4}-\d{2}-\d{2} \d{2}:\d{2}"
    return bool(prefix.strip()) and bool(re.fullmatch(pattern, str(backup.get("name", ""))))


def backups_to_prune(
    backups: list[dict[str, Any]],
    prefix: str,
    tracked: set[str],
    retention_days: int,
    keep_minimum: int,
    now: datetime,
) -> list[dict[str, Any]]:
    """Auto backups older than retention_days, always sparing the newest keep_minimum."""
    if retention_days <= 0:
        return []
    own = [(parse_date(b.get("date")), b) for b in backups if is_auto_backup(b, prefix, tracked)]
    own = [(d, b) for d, b in own if d is not None]
    own.sort(key=lambda item: item[0], reverse=True)
    cutoff = now - timedelta(days=retention_days)
    return [b for d, b in own[max(keep_minimum, 0):] if d < cutoff]


class Updater:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.manual = threading.Event()
        self.options = self.load_options()
        self.state = self.load_state()
        self.last_updates: list[dict[str, Any]] = []

    def load_options(self) -> dict[str, Any]:
        out = dict(DEFAULTS)
        out.update(read_json(OPTIONS, {}))
        if not isinstance(out.get("exclude_addons"), list):
            out["exclude_addons"] = []
        return out

    def load_state(self) -> dict[str, Any]:
        out = read_json(STATE, {})
        out.setdefault("phase", "idle")
        out.setdefault("last_result", None)
        out.setdefault("last_error", None)
        out.setdefault("last_run", None)
        out.setdefault("last_scheduled_date", None)
        out.setdefault("core_first_seen", {})
        out.setdefault("pending_reboot", None)
        out.setdefault("history", [])
        out.setdefault("auto_backup_slugs", [])
        out.setdefault("last_backup_cleanup", None)
        return out

    def save(self) -> None:
        self.state["history"] = list(self.state.get("history", []))[-30:]
        write_json(STATE, self.state)

    def log(self, message: str, level: str = "INFO") -> None:
        line = f"{datetime.now().astimezone().isoformat(timespec='seconds')} [{level}] {message}"
        print(line, flush=True)
        try:
            if LOG.exists() and LOG.stat().st_size > 1_000_000:
                LOG.replace(LOG.with_suffix(".log.1"))
            with LOG.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    def set_phase(self, phase: str, **extra: Any) -> None:
        self.state["phase"] = phase
        self.state.update(extra)
        self.save()

    def timezone(self) -> ZoneInfo:
        try:
            return ZoneInfo(str(self.options.get("timezone", "Europe/Amsterdam")))
        except ZoneInfoNotFoundError:
            return ZoneInfo("Europe/Amsterdam")

    def clock(self) -> tuple[int, int]:
        match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(self.options.get("update_time", "04:00")))
        return (int(match.group(1)), int(match.group(2))) if match else (4, 0)

    def next_run(self) -> str:
        tz = self.timezone()
        now = datetime.now(tz)
        hour, minute = self.clock()
        run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if run <= now or self.state.get("last_scheduled_date") == now.date().isoformat():
            run += timedelta(days=1)
        return run.isoformat(timespec="minutes")

    def schedule_due(self) -> bool:
        now = datetime.now(self.timezone())
        if self.state.get("last_scheduled_date") == now.date().isoformat():
            return False
        hour, minute = self.clock()
        planned = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return (now.hour == hour and now.minute == minute) or (bool(self.options.get("catch_up_missed_run")) and now > planned)

    def refresh(self) -> None:
        api("POST", "/reload_updates", timeout=120)
        api("POST", "/store/reload", timeout=180)

    def updates(self) -> list[dict[str, Any]]:
        data = api("GET", "/available_updates", timeout=60) or {}
        updates = data.get("available_updates", []) if isinstance(data, dict) else []
        self.last_updates = updates if isinstance(updates, list) else []
        return self.last_updates

    def installed_addons(self) -> list[dict[str, Any]]:
        data = api("GET", "/addons", timeout=60) or {}
        addons = data.get("addons", []) if isinstance(data, dict) else []
        return addons if isinstance(addons, list) else []

    def core_allowed(self, version: str) -> tuple[bool, str | None]:
        delay = int(self.options.get("core_dot_zero_delay_days", 0) or 0)
        if delay <= 0 or not is_dot_zero(version):
            return True, None
        seen = self.state.setdefault("core_first_seen", {})
        first = seen.get(version)
        if not first:
            first = datetime.now(timezone.utc).isoformat()
            seen[version] = first
            self.save()
        age = datetime.now(timezone.utc) - datetime.fromisoformat(first)
        if age < timedelta(days=delay):
            return False, f"Core {version} is een .0-release en wordt {delay} dagen uitgesteld"
        return True, None

    def build_plan(self) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None, str | None]:
        available = self.updates()
        core = next((x for x in available if x.get("update_type") == "core"), None) if self.options.get("update_core") else None
        os_update = next((x for x in available if x.get("update_type") == "os"), None) if self.options.get("update_os") else None
        deferred = None
        if core:
            allowed, deferred = self.core_allowed(str(core.get("version_latest", "")))
            if not allowed:
                core = None

        addons: list[dict[str, Any]] = []
        if self.options.get("update_addons"):
            excluded = {str(x) for x in self.options.get("exclude_addons", [])}
            for addon in self.installed_addons():
                if not addon.get("update_available") or addon.get("system_managed"):
                    continue
                if is_self_addon(addon) or str(addon.get("slug")) in excluded:
                    continue
                addons.append(addon)
        return addons, core, os_update, deferred

    def prune_backups(self) -> None:
        """Delete this app's own backups past the retention period. Never fails the run."""
        days = int(self.options.get("backup_retention_days", 0) or 0)
        if days <= 0:
            return
        keep = int(self.options.get("backup_keep_minimum", 2) or 0)
        try:
            data = api("GET", "/backups", timeout=60) or {}
            backups = data.get("backups", []) if isinstance(data, dict) else []
            tracked = {str(x) for x in self.state.get("auto_backup_slugs", [])}
            prefix = str(self.options.get("backup_name_prefix", "Auto update"))
            doomed = backups_to_prune(backups, prefix, tracked, days, keep, datetime.now(timezone.utc))
            deleted: list[str] = []
            for backup in doomed:
                slug = str(backup.get("slug", ""))
                api("DELETE", f"/backups/{urllib.parse.quote(slug, safe='')}", timeout=120)
                deleted.append(str(backup.get("name") or slug))
                tracked.discard(slug)
                self.log(f"Oude backup verwijderd: {backup.get('name')} ({backup.get('date')})")
            self.state["auto_backup_slugs"] = [s for s in self.state.get("auto_backup_slugs", []) if s in tracked]
            self.state["last_backup_cleanup"] = {
                "time": datetime.now(timezone.utc).isoformat(),
                "deleted": deleted,
                "retention_days": days,
            }
            self.save()
            if not deleted:
                self.log(f"Backup-opschoning: niets ouder dan {days} dagen")
        except Exception as exc:
            self.log(f"Backup-opschoning mislukt: {exc}", "WARNING")

    def verify_core(self, target: str, timeout: int = 600) -> None:
        end = time.time() + timeout
        last = "unknown"
        while time.time() < end:
            try:
                info = api("GET", "/core/info", timeout=30) or {}
                last = str(info.get("version", "unknown"))
                if last == target:
                    return
            except Exception:
                pass
            time.sleep(10)
        raise RuntimeError(f"Core-verificatie mislukt: verwacht {target}, gevonden {last}")

    def verify_reboot(self) -> bool:
        pending = self.state.get("pending_reboot")
        if not isinstance(pending, dict):
            return False
        target = str(pending.get("target_os", ""))
        try:
            host = api("GET", "/host/info", timeout=30) or {}
            if pending.get("boot_timestamp") == host.get("boot_timestamp"):
                self.set_phase("reboot_required", last_result="waiting_reboot")
                return False
            info = api("GET", "/info", timeout=60) or {}
            if str(info.get("hassos")) != target:
                raise RuntimeError(f"HAOS-verificatie mislukt: verwacht {target}, gevonden {info.get('hassos')}")
            self.state["pending_reboot"] = None
            self.state["last_result"] = "success"
            self.state["last_error"] = None
            self.set_phase("idle")
            self.log(f"HAOS {target} succesvol geverifieerd na reboot")
            return True
        except Exception as exc:
            self.state["last_result"] = "failed"
            self.state["last_error"] = str(exc)
            self.set_phase("failed")
            self.log(str(exc), "ERROR")
            return False

    def run(self, scheduled: bool = False) -> None:
        if not self.lock.acquire(blocking=False):
            return
        try:
            self.options = self.load_options()
            self.state = self.load_state()
            if self.state.get("pending_reboot"):
                self.verify_reboot()
                if self.state.get("pending_reboot"):
                    return

            self.state.update({"last_result": "running", "last_error": None, "last_run": datetime.now(timezone.utc).isoformat()})
            if scheduled:
                self.state["last_scheduled_date"] = datetime.now(self.timezone()).date().isoformat()
            self.set_phase("checking")
            self.log("Updatecontrole gestart")
            self.refresh()
            addons, core, os_update, deferred = self.build_plan()
            if deferred:
                self.log(deferred, "WARNING")
            if not addons and not core and not os_update:
                self.prune_backups()
                self.state["last_result"] = "success"
                self.set_phase("idle")
                self.log("Geen installabele updates gevonden")
                return

            if self.options.get("backup_before_update"):
                self.set_phase("backup")
                name = f"{self.options.get('backup_name_prefix', 'Auto update')} {datetime.now(self.timezone()).strftime('%Y-%m-%d %H:%M')}"
                result = api("POST", "/backups/new/full", {"name": name}, timeout=1800) or {}
                slug = result.get("slug") if isinstance(result, dict) else None
                if slug:
                    self.state["auto_backup_slugs"] = (list(self.state.get("auto_backup_slugs", [])) + [str(slug)])[-200:]
                    self.save()
                self.log(f"Backup gemaakt: {slug or name}")

            self.prune_backups()

            for addon in addons:
                slug = urllib.parse.quote(str(addon.get("slug", "")), safe="")
                self.set_phase("addons")
                self.log(f"App bijwerken: {addon.get('name')} ({addon.get('version')} → {addon.get('version_latest')})")
                api("GET", f"/store/addons/{slug}/availability", timeout=60)
                api("POST", f"/store/addons/{slug}/update", {"backup": False, "background": False}, timeout=1800)

            if core:
                target = str(core.get("version_latest", ""))
                self.set_phase("core")
                self.log(f"Home Assistant Core bijwerken naar {target}")
                api("POST", "/core/update", {"version": target, "backup": False}, timeout=1800)
                self.verify_core(target)
                self.log(f"Core {target} geverifieerd")

            if os_update:
                target = str(os_update.get("version_latest", ""))
                host = api("GET", "/host/info", timeout=60) or {}
                self.set_phase("haos")
                self.log(f"Home Assistant OS bijwerken naar {target}")
                api("POST", "/os/update", {"version": target}, timeout=1800)
                self.state["pending_reboot"] = {"target_os": target, "boot_timestamp": host.get("boot_timestamp")}
                self.state["last_result"] = "waiting_reboot"
                self.set_phase("reboot_required")
                if self.options.get("reboot_after_os_update"):
                    self.log("HAOS-update klaar; host wordt herstart")
                    api("POST", "/host/reboot", {}, timeout=30)
                else:
                    self.log("HAOS-update klaar; handmatige reboot vereist", "WARNING")
                return

            self.state["last_result"] = "success"
            self.set_phase("idle")
            self.log("Update-run succesvol afgerond")
        except Exception as exc:
            self.state["last_result"] = "failed"
            self.state["last_error"] = str(exc)
            self.set_phase("failed")
            self.log(f"Update-run gestopt: {exc}", "ERROR")
        finally:
            self.lock.release()

    def scheduler(self) -> None:
        while True:
            try:
                if self.manual.is_set():
                    self.manual.clear()
                    threading.Thread(target=self.run, daemon=True).start()
                if self.schedule_due():
                    threading.Thread(target=self.run, kwargs={"scheduled": True}, daemon=True).start()
                time.sleep(10)
            except Exception as exc:
                self.log(f"Schedulerfout: {exc}", "ERROR")
                time.sleep(15)

    def status(self) -> dict[str, Any]:
        self.options = self.load_options()
        self.state = self.load_state()
        try:
            updates = self.updates()
            ok, error = True, None
        except Exception as exc:
            updates, ok, error = self.last_updates, False, str(exc)
        return {"state": self.state, "next_run": self.next_run(), "updates": updates, "supervisor_ok": ok, "supervisor_error": error, "running": self.lock.locked(), "backup_retention_days": int(self.options.get("backup_retention_days", 0) or 0)}

    def request(self) -> tuple[bool, str]:
        if self.lock.locked():
            return False, "Er draait al een update-run."
        self.manual.set()
        return True, "Update-run aangevraagd."

    def logs(self, count: int = 150) -> list[str]:
        try:
            return LOG.read_text("utf-8", errors="replace").splitlines()[-count:]
        except OSError:
            return []


UPDATER = Updater()

DASHBOARD = r'''<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Safe Auto Updater</title><style>
:root{color-scheme:light dark;font-family:system-ui,sans-serif}body{margin:0;background:#111827;color:#f3f4f6}.w{max-width:1000px;margin:auto;padding:24px}.top{display:flex;justify-content:space-between;gap:16px;align-items:center;flex-wrap:wrap}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.c{background:#1f2937;border:1px solid #374151;border-radius:12px;padding:16px;margin-top:14px}.l{font-size:12px;color:#9ca3af;text-transform:uppercase}.v{font-size:18px;font-weight:700;margin-top:5px}button{background:#03a9f4;color:white;border:0;border-radius:8px;padding:11px 15px;font-weight:700}button:disabled{opacity:.5}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px;border-bottom:1px solid #374151}pre{white-space:pre-wrap;max-height:360px;overflow:auto}.bad{color:#f87171}.ok{color:#4ade80}@media(prefers-color-scheme:light){body{background:#f3f4f6;color:#111827}.c{background:#fff;border-color:#ddd}th,td{border-color:#eee}}
</style></head><body><div class="w"><div class="top"><div><h1>Safe Auto Updater</h1><p>Backup → apps → Core → HAOS → reboot → verificatie</p></div><button id="run" onclick="go()">Nu uitvoeren</button></div><div class="grid"><div class="c"><div class="l">Status</div><div class="v" id="phase">…</div></div><div class="c"><div class="l">Volgende run</div><div class="v" id="next">…</div></div><div class="c"><div class="l">Laatste resultaat</div><div class="v" id="result">…</div></div><div class="c"><div class="l">Supervisor</div><div class="v" id="api">…</div></div><div class="c"><div class="l">Backup-opschoning</div><div class="v" id="prune">…</div></div></div><div class="c"><div class="l">Beschikbare updates</div><div id="updates">…</div></div><div class="c"><div class="l">Laatste fout</div><div id="error">—</div></div><div class="c"><div class="l">Log</div><pre id="log">…</pre></div></div><script>
const e=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));async function load(){try{let d=await(await fetch('api/status',{cache:'no-store'})).json(),s=d.state||{};phase.textContent=s.phase||'idle';next.textContent=d.next_run?new Date(d.next_run).toLocaleString():'—';result.textContent=s.last_result||'nog niet uitgevoerd';result.className='v '+(s.last_result==='success'?'ok':s.last_result==='failed'?'bad':'');api.textContent=d.supervisor_ok?'verbonden':'fout';api.className='v '+(d.supervisor_ok?'ok':'bad');error.textContent=s.last_error||d.supervisor_error||'—';run.disabled=!!d.running;let r=d.backup_retention_days,c=s.last_backup_cleanup;prune.textContent=r>0?(r+' dagen bewaren'+(c?' · laatst '+((c.deleted||[]).length)+' verwijderd':'')):'uit (alles bewaren)';let u=d.updates||[];updates.innerHTML=u.length?'<table><tr><th>Type</th><th>Naam</th><th>Versie</th></tr>'+u.map(x=>'<tr><td>'+e(x.update_type)+'</td><td>'+e(x.name||'')+'</td><td>'+e(x.version_latest||'')+'</td></tr>').join('')+'</table>':'Geen updates gemeld.';let l=await(await fetch('api/logs',{cache:'no-store'})).json();log.textContent=(l.lines||[]).join('\n')||'Nog geen logregels.'}catch(x){error.textContent=x}}async function go(){run.disabled=true;await fetch('api/run',{method:'POST'});setTimeout(load,700)}load();setInterval(load,5000);
</script></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: Any) -> None:
        pass

    def json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path == "/":
            data = DASHBOARD.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/status":
            self.json(200, UPDATER.status())
        elif path == "/api/logs":
            self.json(200, {"lines": UPDATER.logs()})
        elif path == "/health":
            self.json(200, {"ok": True})
        else:
            self.json(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path == "/api/run":
            ok, message = UPDATER.request()
            self.json(202 if ok else 409, {"ok": ok, "message": message})
        else:
            self.json(404, {"error": "not found"})


def main() -> None:
    UPDATER.log("Safe Auto Updater 0.1.0 gestart")
    if UPDATER.state.get("pending_reboot"):
        threading.Thread(target=UPDATER.verify_reboot, daemon=True).start()
    threading.Thread(target=UPDATER.scheduler, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
