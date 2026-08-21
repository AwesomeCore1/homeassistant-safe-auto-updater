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


def test_self_detection():
    assert mod.is_self_addon({"slug": "local_safe_auto_updater", "name": "x"})
    assert mod.is_self_addon({"slug": "anything", "name": "Safe Auto Updater"})
    assert not mod.is_self_addon({"slug": "terminal", "name": "Terminal"})
