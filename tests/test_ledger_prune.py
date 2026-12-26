"""`ledger-prune` removes old repository snapshots and nothing else."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "scripts/lib/handoff.py"
OLD = time.time() - 30 * 86400


def load(name, path=MODULE):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


handoff = load("prune_handoff")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name, folder in (("HANDOFF_LEDGER_DIR", "ledger"), ("HANDOFF_STATE_DIR", "handoffs"),
                         ("HOME", "home"), ("CODEX_HOME", "codex")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.delenv("HANDOFF_PATH", raising=False)


def stamp(days, second=0):
    when = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=days) + timedelta(seconds=second)
    return when.isoformat().replace("+00:00", "Z")


def line(row):
    return (json.dumps(row, separators=(",", ":")) + "\n").encode()


def snapshot(root, head, days=30, second=1, **extra):
    return line({"repo_root": root, "head": head, "remote_heads": ["r" * 40], "ts": stamp(days, second), **extra})


def write_ledger(session, lines, mtime=OLD):
    path = Path(handoff.ledger_path(session))
    path.write_bytes(b"".join(lines))
    os.utime(path, (mtime, mtime))
    return path


def fixture_lines():
    """(line, removed) for every kind of row a ledger holds."""
    kept = [line(row) for row in (
        {"kind": "file", "path": "/repo/a", "checkout": "/repo", "session_id": "old", "ts": stamp(30, 2)},
        {"kind": "artifact", "location": "https://example.invalid/a", "status": "pending", "ts": stamp(30, 2)},
        {"kind": "touched_ticket", "ticket": "https://example.invalid/issues/1"},
        {"kind": "history_entry", "entry": {"text": "Did it."}},
        {"kind": "close_outcome", "outcome": {"title": "Milestone"}},
        {"kind": "session_item", "identity": ["old"], "items": [{"context": "carried"}]},
        {"kind": "lesson_outcome", "outcome": {"identity": ["old"], "status": "dropped"}},
    )]
    unreadable = [b"{torn\n", b"\xff\xfe\n", b"[1]\n", b"\n",
                  line({"repo_root": "/repo", "head": "h", "remote_heads": [], "ts": "yesterday"})]
    return ([(line({"kind": "repository", "checkout": "/repo", "ts": stamp(30)}), False),
             (snapshot("/repo", "h1"), True),
             (snapshot("/repo", "h2", commit="h2"), False)]
            + [(row, False) for row in kept + unreadable]
            + [(snapshot("/repo", "h3"), True),
               (snapshot("/other", "o1"), False),
               (snapshot("/repo", "h4", days=1), False),
               (snapshot("/repo", "h5"), False)])


def test_dry_run_writes_nothing_and_apply_removes_only_old_snapshots(tmp_path):
    rows = fixture_lines()
    path = write_ledger("old", [row for row, _ in rows])
    os.chmod(path, 0o640)
    before = path.read_bytes()
    recent = write_ledger("recent", [row for row, _ in rows], mtime=time.time())
    expected = {"ledgers_read": 2, "ledgers_to_change": 1, "rows": 2,
                "bytes": sum(len(row) for row, removed in rows if removed), "errors": []}

    dry = handoff.prune_ledgers()
    assert dry == {"applied": False, "days": 7, **expected}
    assert path.read_bytes() == before

    assert handoff.prune_ledgers(apply=True) == {"applied": True, "days": 7, **expected}
    assert path.read_bytes() == b"".join(row for row, removed in rows if not removed)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert abs(path.stat().st_mtime - OLD) < 0.001
    assert recent.read_bytes() == before

    inode = path.stat().st_ino
    again = handoff.prune_ledgers(apply=True)
    assert (again["ledgers_to_change"], again["rows"], again["bytes"]) == (0, 0, 0)
    assert path.stat().st_ino == inode


def test_window_is_the_given_number_of_days():
    path = write_ledger("old", [snapshot("/repo", "h1", days=10), snapshot("/repo", "h2", days=10, second=2),
                                line({"kind": "touched_project", "project": "p", "ts": stamp(40)})])
    assert handoff.prune_ledgers(days=20)["rows"] == 0
    assert handoff.prune_ledgers(days=7, apply=True)["rows"] == 1
    assert b'"h1"' not in path.read_bytes()
    with pytest.raises(ValueError):
        handoff.prune_ledgers(days=0)


def test_a_snapshot_that_alone_holds_the_earliest_time_stays():
    first, middle, last = (snapshot("/repo", head, second=second)
                           for second, head in enumerate(("h1", "h2", "h3")))
    path = write_ledger("old", [first, middle, last])
    assert handoff.prune_ledgers(apply=True)["rows"] == 1
    assert path.read_bytes() == first + last


def test_a_row_appended_while_the_ledger_is_replaced_is_kept(monkeypatch):
    path = write_ledger("old", [snapshot("/repo", "h1"), snapshot("/repo", "h2", second=2),
                                line({"kind": "repository", "checkout": "/repo", "ts": stamp(31)})])
    replace, writer = os.replace, threading.Thread(
        target=handoff.append_ledger, args=("old", {"kind": "touched_ticket", "ticket": "resumed"}))

    def replace_while_the_session_resumes(source, target):
        writer.start()
        writer.join(0.3)  # The writer has opened the old file and waits for its lock.
        replace(source, target)

    monkeypatch.setattr(handoff.os, "replace", replace_while_the_session_resumes)
    assert handoff.prune_ledgers(apply=True)["rows"] == 1
    writer.join(5)
    assert not writer.is_alive()
    rows = handoff._ledger_records(str(path))
    assert [row.get("head") or row.get("ticket") or row["kind"] for row in rows] == ["h2", "repository", "resumed"]


def test_an_interrupted_run_leaves_the_ledger_as_before(monkeypatch):
    path = write_ledger("old", [row for row, _ in fixture_lines()])
    before = path.read_bytes()

    def interrupt(source, target):
        raise KeyboardInterrupt

    monkeypatch.setattr(handoff.os, "replace", interrupt)
    with pytest.raises(KeyboardInterrupt):
        handoff.prune_ledgers(apply=True)
    assert path.read_bytes() == before
    assert os.listdir(path.parent) == [path.name]


@pytest.mark.parametrize("apply", [[], ["--apply"]])
def test_a_ledger_that_cannot_be_read_is_named_and_the_others_are_handled(apply):
    broken = Path(handoff.ledger_path("broken"))
    broken.mkdir()
    path = write_ledger("old", [row for row, _ in fixture_lines()])
    before = path.read_bytes()
    result = subprocess.run([sys.executable, str(MODULE), "ledger-prune", *apply], capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert result.returncode == 1, result.stderr
    assert [error["path"] for error in report["errors"]] == [os.path.realpath(broken)]
    assert (report["ledgers_read"], report["rows"]) == (1, 2)
    assert (path.read_bytes() != before) == bool(apply)


def test_readers_give_the_same_result_after_pruning(tmp_path):
    subject = tmp_path / "subject"
    subject.mkdir()
    lesson = {"type": "lesson", "context": "Keep this lesson", "disposition": "file it",
              "session_id": "old", "produced_at": stamp(30)}
    written = handoff.checkpoint(
        {"resume": {"headline": "Old work", "session_summary": "Did the old work.", "next_action": "Continue",
                    "open_loops": []},
         "session_items": [lesson], "spawned_processes": []},
        str(subject), "old", "checkpoint")
    assert written.exit_code == 0, written.errors
    ledger = Path(handoff.ledger_path("old"))
    snapshots = [snapshot("/repo", "h1", second=1), snapshot("/repo", "h2", second=2)]
    write_ledger("old", [snapshot("/repo", "h0", second=0), *snapshots, ledger.read_bytes()])
    data = handoff.read_json(written.path)
    sweep = load("prune_sweep", ROOT / "scripts/lib/sweep.py")
    now = datetime.now(timezone.utc)

    def read(successor):
        rows = handoff._ledger_records(str(ledger))
        handoff.record_pickup(written.path, data, successor)
        copied = handoff._ledger_records(handoff.ledger_path(successor))
        for row in copied:
            for record in (row.get("record"), *row.get("data", {}).get("resume", {}).get("resumed_chain", [])):
                if record:
                    record.pop("resumed_at", None)
        return {"first": min(row["ts"] for row in rows if "ts" in row),
                "carried": handoff.carried_items(data, "old"),
                "retained": handoff.retained_session_items("old"),
                "sweep": sweep.discover("all", {"idle_days": 1}, now),
                "pickup": copied}

    before = read("successor-before")
    assert before["retained"] and before["sweep"]["candidates"] and before["pickup"]
    assert handoff.prune_ledgers(apply=True)["rows"] == 1  # h0 holds the earliest time; h2 is the latest.
    assert read("successor-after") == before
