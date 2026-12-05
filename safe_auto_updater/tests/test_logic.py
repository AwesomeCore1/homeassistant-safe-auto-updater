import importlib.util
import sys
from pathlib import Path

APP = Path(__file__).parents[1] / "app.py"
spec = importlib.util.spec_from_file_location("safe_auto_updater", APP)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def test_dot_zero_detection():
    assert mod.is_dot_zero("2026.8.0")
    assert not mod.is_dot_zero("2026.8.1")
    assert not mod.is_dot_zero("2026.8.0b1")


from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 12, 5, 4, 0, tzinfo=timezone.utc)


def backup(slug, name, days_old, type_="full"):
    return {"slug": slug, "name": name, "type": type_, "date": (NOW - timedelta(days=days_old)).isoformat()}


def prune(backups, days=7, keep=2, tracked=()):
    return [b["slug"] for b in mod.backups_to_prune(backups, "Auto update", set(tracked), days, keep, NOW)]


def test_retention_disabled_keeps_everything():
    assert prune([backup("a", "Auto update 2026-01-01 04:00", 300)], days=0) == []


def test_retention_deletes_only_old_auto_backups():
    backups = [
        backup("new1", "Auto update 2026-12-05 04:00", 0),
        backup("new2", "Auto update 2026-12-04 04:00", 1),
        backup("old1", "Auto update 2026-11-20 04:00", 15),
        backup("old2", "Auto update 2026-11-10 04:00", 25),
        backup("manual", "Voor verbouwing", 40),
        backup("haos", "Automatic backup 2026.11.0", 40),
        backup("lookalike", "Auto update before tweaking", 40),
        backup("partial", "Auto update 2026-10-01 04:00", 60, type_="partial"),
    ]
    assert sorted(prune(backups)) == ["old1", "old2"]


def test_retention_keeps_minimum_even_if_old():
    backups = [
        backup("a", "Auto update 2026-10-01 04:00", 60),
        backup("b", "Auto update 2026-09-01 04:00", 90),
        backup("c", "Auto update 2026-08-01 04:00", 120),
    ]
    assert prune(backups, keep=2) == ["c"]
    assert prune(backups, keep=0) == ["a", "b", "c"]


def test_retention_uses_tracked_slugs_after_prefix_change():
    backups = [backup("t", "Old prefix 2026-10-01 04:00", 60), backup("n", "Auto update 2026-12-05 04:00", 0)]
    assert prune(backups, keep=1, tracked={"t"}) == ["t"]
    assert prune(backups, keep=1) == []


def test_retention_skips_unparseable_dates():
    assert prune([{"slug": "x", "name": "Auto update 2026-01-01 04:00", "type": "full", "date": "nope"}], keep=0) == []


def test_self_detection():
    assert mod.is_self_addon({"slug": "local_safe_auto_updater", "name": "x"})
    assert mod.is_self_addon({"slug": "anything", "name": "Safe Auto Updater"})
    assert not mod.is_self_addon({"slug": "terminal", "name": "Terminal"})
