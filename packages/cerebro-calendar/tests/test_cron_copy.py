"""Calendar expands the schedules with the same code hooks runs them by."""

from pathlib import Path

from cerebro_calendar import cron


def test_cron_is_the_copy_hooks_runs():
    hooks = Path(__file__).resolve().parents[2] / "cerebro-hooks" / "src" / "cerebro_hooks" / "cron.py"
    assert Path(cron.__file__).read_text(encoding="utf-8") == hooks.read_text(encoding="utf-8")
