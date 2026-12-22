"""Checks that staff work role sync is scheduled only after work extraction."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _active_crontab_lines():
    lines = (ROOT / "cron" / "crontab").read_text().splitlines()
    return [line for line in lines if line.strip() and not line.lstrip().startswith("#")]


def test_staff_sync_is_not_scheduled_on_its_own():
    assert not [line for line in _active_crontab_lines() if "run_staff_work_role_sync.sh" in line]


def test_work_extract_and_staff_sync_runs_hourly():
    lines = [line for line in _active_crontab_lines() if "run_work_extract_and_staff_sync.sh" in line]
    assert len(lines) == 1
    minute, hour, day, month, weekday = lines[0].split()[:5]
    assert (hour, day, month, weekday) == ("*", "*", "*", "*")
    assert minute.isdigit()


def test_wrapper_runs_extract_before_staff_sync_and_stops_on_failure():
    script = (ROOT / "run_work_extract_and_staff_sync.sh").read_text()
    extract_pos = script.index("invoke_jobs.py EXTRACT_WORK")
    sync_pos = script.index("invoke_jobs.py SYNC_STAFF_WORK_ROLE")
    assert extract_pos < sync_pos
    extract_line = next(line for line in script.splitlines() if line.startswith("python3 invoke_jobs.py EXTRACT_WORK"))
    assert extract_line.endswith("|| exit 1")
