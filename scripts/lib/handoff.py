#!/usr/bin/env python3
"""Deterministic, stdlib-only handoff state contract.

Shell callers relay stdin/stdout and plain arguments to this module; structured
parsing and routing stay here. Paths come from arguments, the established
HANDOFF_* environment variables, or the configured values (``handoff_dir`` is
where handoffs are stored; ``config-get`` prints any other). They are read from
a JSON file at ``$HIPPOCAMPUS_CONFIG``, else
``${XDG_CONFIG_HOME:-~/.config}/hippocampus/config.json``, so Claude Code and
Codex resolve the same location.
"""
from __future__ import annotations

import argparse
import fcntl
import functools
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

# Load beside this file even when callers use a file spec or isolated Python.
_projection_spec = importlib.util.spec_from_file_location(
    "restore_projection", Path(__file__).with_name("restore_projection.py")
)
_projection = importlib.util.module_from_spec(_projection_spec)
_projection_spec.loader.exec_module(_projection)
POST_COMPACT_CONTEXT_BYTES = _projection.POST_COMPACT_CONTEXT_BYTES
_location_spec = importlib.util.spec_from_file_location(
    "config_location", Path(__file__).with_name("config_location.py")
)
_location = importlib.util.module_from_spec(_location_spec)
_location_spec.loader.exec_module(_location)
_lookup_spec = importlib.util.spec_from_file_location(
    "knowledge_lookup", Path(__file__).with_name("knowledge_lookup.py")
)
_lookup = importlib.util.module_from_spec(_lookup_spec)
_lookup_spec.loader.exec_module(_lookup)


DEFAULT_STATE_DIR = "~/.local/state/hippocampus/handoffs"
# Raw pre-compaction hook input is kept beside the handoffs, outside either tool's own data area.
COMPACT_STATE_DIR = "~/.local/state/hippocampus/compact-state"
HANDOFF_SH = str(Path(__file__).resolve().with_name("handoff.sh"))
ITEM_TYPES = {"progress", "commitment", "decision", "knowledge", "lesson", "artifact", "open_loop"}
HEADLESS_ENTRYPOINTS = {"sdk-cli", "sdk-py", "sdk-ts", "sdk", "mcp", "headless"}
BANNED = {
    "tickets": "the ticket list is queried live, never carried",
    "ticket_list": "the ticket list is queried live, never carried",
    "runtime_posture": "runtime posture -> the runtime's own state file",
    "governor": "runtime posture -> the runtime's own state file",
    "jobs": "runtime posture -> the runtime's own state file",
    "monitors": "monitor doctrine -> the charter (Layer 5a)",
    "near_term_status": "near-term status -> the project brief",
    "project_status": "near-term status -> the project brief",
}


class CheckpointResult:
    def __init__(self, path: str, exit_code: int, output: str, errors: list[str],
                 positions: list[tuple[int | None, Any]] | None = None, filing_data=None):
        self.path = path
        self.exit_code = exit_code
        self.output = output
        self.errors = errors
        # Each supplied loop position's written index (None if settled) and its loop.
        self.positions = positions
        self.filing_data = filing_data


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _run_git(cwd: str, *args: str) -> str | None:
    result = subprocess.run(["git", "-C", cwd, *args], text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else None


def repository_root(cwd: str) -> str | None:
    """Return parent of git-common-dir, including for a linked worktree."""
    if not cwd:
        return None
    common = _run_git(cwd, "rev-parse", "--git-common-dir")
    if not common:
        return None
    common_path = Path(common)
    if not common_path.is_absolute():
        common_path = Path(cwd) / common_path
    return str(common_path.resolve().parent)


def canonical_subject(cwd: str) -> str:
    return str(Path(cwd).resolve())


def config_path() -> str:
    return _location.config_path()


def read_config() -> dict:
    """Return the hippocampus configuration; a malformed file is an error, never a silent default."""
    path = config_path()
    try:
        data = read_json(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"hippocampus config {path} is unreadable: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"hippocampus config {path}: must be a JSON object")
    return data


CARRY_LIMIT_DEFAULT = 300


def carry_limit() -> int | None:
    """The configured carry limit: a positive integer, `false` for off; absent or null is the default."""
    value = read_config().get("carry_limit")
    if value is None:
        return CARRY_LIMIT_DEFAULT
    if value is False:
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(f"hippocampus config {config_path()}: carry_limit must be a positive integer or false")
    return value


def pickup_filing() -> bool:
    """Whether pickup reports inherited items to file (`pickup.filing`, default off)."""
    section = read_config().get("pickup")
    if section is None:
        return False
    value = section.get("filing", False) if isinstance(section, dict) and set(section) <= {"filing"} else None
    if type(value) is not bool:
        raise ValueError(f"hippocampus config {config_path()}: pickup.filing must be true or false")
    return value


def carry_limit_mode() -> str:
    value = read_config().get("carry_limit_mode", "report")
    if value not in ("report", "spill"):
        raise ValueError(f"hippocampus config {config_path()}: carry_limit_mode must be report or spill")
    return value


def spill_line(count: int, limit: int | None) -> str:
    return (f"Spilled {count} items at carry limit {limit}; kept unsettled in the session ledger. "
            "A durable checkpoint (checkpoint --durable) files them.\n") if count else ""


def carry_line(loops: Any, session_id: str, limit: int | None, spilled: int = 0) -> str:
    """One line when a handoff carries more open loops than the limit; settled items are already gone.

    The size it states counts spilled items too, the same number a durable pass judges.
    """
    if limit is None or not isinstance(loops, list) or len(loops) <= limit:
        return ""
    inherited = sum(1 for loop in loops if isinstance(loop, Mapping) and isinstance(loop.get("session_id"), str)
                    and loop["session_id"].strip() and loop["session_id"] != session_id)
    return (f"Carry size {len(loops) + spilled} is over the carry limit {limit}: {len(loops) - inherited} own, "
            f"{inherited} inherited{f', {spilled} spilled' if spilled else ''}. "
            "A durable checkpoint (checkpoint --durable) files them.\n")


def checkpoint_carry_line(path: str, session_id: str, *, spill_only: bool = False) -> str:
    """The carry line for a written handoff; a configuration error is reported, never raised."""
    if not path or not os.path.isfile(path):
        return ""
    try:
        data = read_json(path)
        resume = data.get("resume")
        mode = carry_limit_mode()
        limit = carry_limit()
        if spill_only and mode == "report":
            return ""
        spilled = data.get("spilled_count", 0)
        return (spill_line(spilled, limit)
                + carry_line(resume.get("open_loops") if isinstance(resume, dict) else None, session_id, limit,
                             spilled))
    except (OSError, ValueError, AttributeError) as error:
        return f"Carry limit not checked: {error}\n"


def timer_directory() -> Path:
    return Path(os.path.expanduser(os.environ.get("HANDOFF_TIMER_DIR")
                or os.path.join(os.path.dirname(state_dir().rstrip(os.sep)), "timed-checkpoints")))


def timer_file(session_id: str, suffix: str) -> Path:
    if not session_id.strip():
        raise ValueError("keep-warm: a session id is required")
    return timer_directory() / (urllib.parse.quote(session_id, safe="-_.") + suffix)


@contextmanager
def timer_lock(session_id: str):
    path = timer_file(session_id, ".schedule.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _cancel_timer(session_id: str) -> dict:
    # Called with schedule.lock: never unlink locks or kill a potentially recycled PID.
    pending = timer_file(session_id, ".pending.json")
    cancelled = pending.exists()
    pending.unlink(missing_ok=True)
    timer_file(session_id, ".keep-warm.json").unlink(missing_ok=True)
    timer_file(session_id, ".wake-result.json").unlink(missing_ok=True)
    native = timer_file(session_id, ".claude.json")
    result = {"cancelled": cancelled, "native_cancel_required": native.exists(), "at": utc_now()}
    if native.exists():
        result["native_record"] = hashlib.sha256(native.read_bytes()).hexdigest()
        try:
            job = read_json(str(native)).get("job_id")
        except (OSError, ValueError, AttributeError):
            job = None
        target = f"job {job}" if job else "all keep-warm / timed checkpoint jobs for this session (use CronList)"
        acknowledge = shlex.join([sys.executable, str(Path(__file__).resolve()), "keep-warm-job-deleted",
                                  "--session-id", session_id, "--record", result["native_record"]])
        result["instructions"] = (f"Execute native CronDelete {target}. If already absent, confirm with native CronList. "
                                  f"After native deletion/absence is confirmed, execute {acknowledge}. "
                                  "Retain the job record until then. Do this before creating any replacement job.")
    atomic_write(str(timer_file(session_id, ".receipt.json")), result)
    return result


def cancel_timer(session_id: str) -> dict:
    """Supported cancellation, including orphan/invalid old pending records."""
    with timer_lock(session_id):
        return _cancel_timer(session_id)


def remember_transcript(payload: Mapping[str, Any]) -> None:
    session_id = str(payload.get("session_id") or "")
    prompt = payload.get("prompt")
    if session_id and isinstance(prompt, str) and prompt:
        timer_file(session_id, ".wake-result.json").unlink(missing_ok=True)
    transcript = payload.get("transcript_path")
    if session_id and isinstance(transcript, str) and transcript:
        atomic_write(str(timer_file(session_id, ".context.json")), {
            "transcript_path": str(Path(transcript).resolve()),
            "harness": running_tool()})


def transcript_for_session(session_id: str, harness: str | None = None) -> tuple[str, bool]:
    codex = (harness or running_tool()) == "codex"
    try:
        context = read_json(str(timer_file(session_id, ".context.json")))
        path = context["transcript_path"]
        if not isinstance(path, str) or not path:
            return "", codex
        return path, context.get("harness") == "codex"
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return "", codex
    home = Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")) if codex else Path(
        os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    # Session ids are glob literals, never user-provided patterns.
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", session_id):
        return "", codex
    paths = sorted((home / ("sessions" if codex else "projects")).rglob("*" + session_id + ".jsonl"),
                   key=lambda path: path.stat().st_mtime, reverse=True)
    return (str(paths[0]) if paths else ""), codex


def incoming_text(row: Any, codex: bool) -> str | None:
    """A transcript row's incoming prompt text, or None for tools, usage and summaries."""
    if not isinstance(row, dict) or row.get("isCompactSummary"):
        return None
    if codex:
        event = row.get("payload", {})
        if row.get("type") == "event_msg" and event.get("type") == "user_message":
            text = event.get("message")
        elif row.get("type") == "response_item" and event.get("type") == "message" and event.get("role") == "user":
            # Codex 0.172+ writes prompts only as user response items.
            text = "\n".join(part.get("text", "") for part in event.get("content") or []
                             if isinstance(part, dict) and part.get("type") == "input_text")
        else:
            text = None
    else:
        content = row.get("message", {}).get("content") if row.get("type") == "user" else None
        text = content if isinstance(content, str) else "\n".join(
            part.get("text", "") for part in content or [] if isinstance(part, dict) and part.get("type") == "text")
    return text.strip() if isinstance(text, str) and text.strip() else None


def incoming_events(session_id: str, *, activity_only: bool = False) -> list[dict[str, str]] | None:
    """Read substantive incoming text, never count tools/usage as incoming work."""
    transcript, codex = transcript_for_session(session_id)
    if not transcript:
        return None
    messages = []
    in_pass = False
    try:
        with open(transcript, encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                text = incoming_text(row, codex)
                if activity_only and text and not text.startswith(INJECTED_PREFIXES):
                    if skill_continuation(row, codex, text, in_pass):
                        continue
                    in_pass = bool(PASS_PROMPT.match(text)) or maintenance_message(text)
                    if in_pass:
                        continue
                if text:
                    messages.append({"text": text.strip(), "identity": str(row.get("uuid") or row.get("timestamp") or "")})
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return messages


def incoming_messages(session_id: str) -> list[str] | None:
    events = incoming_events(session_id)
    return [event["text"] for event in events] if events is not None else None


def maintenance_message(text: str) -> bool:
    return text.startswith(("Keep-warm wake:", "Timed checkpoint:"))


# Text the tools inject as incoming messages; none of it is the user's prompt.
INJECTED_PREFIXES = ("<environment_context>", "# AGENTS.md instructions", "<permissions instructions>",
                     "<user_instructions>", "<turn_aborted>", "<subagent_notification>", "<hook_prompt", "<skill>")
# A scheduled durable pass's turns are never activity, but unlike timer turns
# they must still write the handoff, so they stay out of maintenance_message.
PASS_PROMPT = re.compile(r"(?:<pasted_content\b[^>]*>\s*)?(?:<hc\b[^>]*>\s*)?Scheduled durable checkpoint")


def skill_continuation(row: Mapping[str, Any], codex: bool, text: str, in_pass: bool) -> bool:
    """Recognize skill loads only while continuing a scheduled pass or timer turn."""
    # Claude marks skill loads; Codex supplies loader wording instead.
    return in_pass and (
        (not codex and row.get("isMeta") is True and bool(row.get("sourceToolUseID")))
        or (codex and text.startswith((
            "Base directory for this skill:",
            "Skill /hippocampus:checkpoint is already loaded above; instructions unchanged.",
            "Skill /hippocampus:checkpoint was loaded earlier (see the invoked-skills reminder above); "
            "this is a NEW invocation — follow those instructions now, including any setup steps."))))


def activity_key(session_id: str) -> str | None:
    events = incoming_events(session_id, activity_only=True)
    if events is None:
        return None
    events = [event for event in events if not maintenance_message(event["text"])
              and not event["text"].startswith(INJECTED_PREFIXES)
              and not re.fullmatch(r"(?:use\s+)?(?:/hippocampus:|\$)?keep-warm\s+(?:on|off)[.!]?", event["text"], re.I)
              and "<command-name>/hippocampus:keep-warm</command-name>" not in event["text"]]
    # Compaction may discard the prefix. Compare the last incoming event, not a
    # digest of the entire transcript that would change on prefix truncation.
    return hashlib.sha256(json.dumps(events[-1]).encode()).hexdigest() if events else None


def _aware_time(value: Any, name: str) -> datetime:
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        when = None
    if when is None or when.tzinfo is None:
        raise ValueError(f"{name} must be an ISO time with a timezone: {value!r}")
    return when


def _turn_output(row: Mapping[str, Any], codex: bool) -> bool:
    """A model reply, tool call or tool result: written inside a turn, never before its prompt."""
    if not codex:
        return row.get("type") in ("assistant", "user")
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    if row.get("type") == "response_item":
        return payload.get("role") not in ("user", "developer", "system")
    return row.get("type") == "event_msg" and payload.get("type") not in ("task_started", "user_message")


def last_activity(session_id: str, harness: str | None = None) -> datetime | None:
    """Newest transcript entry outside pass and timer turns; None when there is none.

    A turn runs from its prompt to the next substantive prompt, and also owns the rows
    written just before its prompt that are not turn output. Raises ValueError when the
    transcript cannot be found or read, so unknown activity is never 'quiet'.
    """
    transcript, codex = transcript_for_session(session_id, harness)
    if not transcript:
        raise ValueError(f"activity unknown: no transcript found for session {session_id}")
    latest, in_pass, pending = None, False, None
    newest = lambda *times: max((when for when in times if when is not None), default=None)
    try:
        with open(transcript, encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                try:
                    when = _aware_time(row.get("timestamp"), "timestamp")
                except ValueError:
                    when = None
                text = incoming_text(row, codex)
                if (text and not text.startswith(INJECTED_PREFIXES)
                        and not skill_continuation(row, codex, text, in_pass)):
                    # Rows written just before a prompt (turn start, injected
                    # context, a queued prompt) belong to that prompt's turn.
                    in_pass = bool(PASS_PROMPT.match(text)) or maintenance_message(text)
                    if not in_pass:
                        latest = newest(latest, pending, when)
                    pending = None
                elif _turn_output(row, codex):
                    if not in_pass:
                        latest = newest(latest, pending, when)
                    pending = None
                else:
                    pending = newest(pending, when)
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"activity unknown: {transcript}: {error}") from error
    if not in_pass:
        latest = newest(latest, pending)
    return latest


def session_activity(session_id: str, harness: str, last_pass: str | None = None) -> dict[str, Any]:
    """Read activity evidence without choosing timing, exclusions or actions."""
    boundary = _aware_time(last_pass, "--last-pass") if last_pass else None
    try:
        latest = last_activity(session_id, harness)
    except (ValueError, OSError) as error:
        return {"activity": "unknown", "changed": None, "last_activity_at": None,
                "error": str(error)}
    changed = latest is not None and (boundary is None or latest > boundary)
    return {"activity": "new" if changed else "unchanged", "changed": changed,
            "last_activity_at": latest.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            if latest else None, "error": None}


# Earlier Codex passes leave margin for scheduler ticks; cache hits still depend on retention and prefix matching.
IDLE_MINUTES = {"claude": 50, "codex": 20}


def durable_due(session_id: str, harness: str, enrolled: str, last_pass: str | None = None,
                idle_minutes: float | None = None, active_hours: float = 4) -> dict[str, Any]:
    """Whether a scheduled durable pass is due now: idle, active, or None.

    Due only with activity: any activity before the first pass, then only activity
    after the last pass. Idle once quiet for idle_minutes, active once active_hours
    have passed since the later of enrollment and the last pass while the
    session was active within idle_minutes, aiming to reuse cached context without guaranteeing a cache hit.
    """
    idle_minutes = IDLE_MINUTES[harness] if idle_minutes is None else idle_minutes
    since = max(_aware_time(value, name) for value, name in
                ((enrolled, "--enrolled"), (last_pass, "--last-pass")) if value)
    spec = importlib.util.spec_from_file_location("checklist", Path(__file__).with_name("checklist.py"))
    checklist = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checklist)
    if checklist.session_unattended(session_id):
        return {"due": None, "excluded": "unattended", "last_activity_at": None}
    latest = last_activity(session_id, harness)
    result = {"due": None, "excluded": None,
              "last_activity_at": latest and latest.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    if latest is None or (last_pass and latest <= since):
        return result
    now = datetime.now(timezone.utc)
    if now - latest >= timedelta(minutes=idle_minutes):
        result["due"] = "idle"
    elif now - since >= timedelta(hours=active_hours):
        result["due"] = "active"
    return result


def maintenance_only(session_id: str, payload: Mapping[str, Any] | None = None) -> bool:
    """Empty/unchecked timer turns cannot create a handoff via another guard."""
    latest = (payload or {}).get("prompt", "")
    if not isinstance(latest, str) or not latest:
        messages = incoming_messages(session_id) if session_id else None
        latest = messages[-1] if messages else ""
    if session_id and not latest and timer_file(session_id, ".wake-result.json").exists():
        return True
    if not maintenance_message(latest):
        return False
    try:
        result = read_json(str(timer_file(session_id, ".wake-result.json")))
        return not (result.get("checkpoint") is True and result.get("prompt") == latest)
    except (OSError, ValueError, AttributeError):
        return True


def keep_warm_prompt(session_id: str, activation: str, wake: int) -> str:
    command = shlex.join([sys.executable, str(Path(__file__).resolve()), "keep-warm-wake",
                          "--session-id", session_id, "--activation", activation, "--wake", str(wake)])
    return ("Keep-warm wake: run " + command + ". Follow its JSON. Only when checkpoint is true, "
            "checkpoint real work using the checkpoint skill. Otherwise write no handoff and do no maintenance. "
            "Execute any native CronDelete/CronCreate instructions returned. Never enable keep-warm from a timer turn.")


def valid_keep_warm(state: Any) -> bool:
    if not isinstance(state, dict):
        return False
    return (isinstance(state.get("activation"), str) and bool(state["activation"])
            and type(state.get("wakes")) is int and 0 <= state["wakes"] < 2
            and all(type(state.get(key)) in (int, float) and 0 <= state[key] < float("inf")
                    for key in ("activated_at", "due_at", "expires_at"))
            and state["expires_at"] == state["activated_at"] + 7200
            and state["due_at"] == state["activated_at"] + 3300 * (state["wakes"] + 1)
            and isinstance(state.get("activity"), str) and bool(state["activity"])
            and isinstance(state.get("cwd"), str) and bool(state["cwd"])
            and state.get("harness") in ("claude", "codex"))


def arm_keep_warm(session_id: str, state: dict) -> str:
    """Called under schedule.lock, only by explicit activation or a productive wake."""
    prompt = keep_warm_prompt(session_id, state["activation"], state["wakes"] + 1)
    if state["harness"] == "claude":
        due = datetime.fromtimestamp(state["due_at"], timezone.utc)
        rounded = due.replace(second=0, microsecond=0)
        if rounded < due:
            rounded += timedelta(minutes=1)
        local = rounded.astimezone()
        register = shlex.join([sys.executable, str(Path(__file__).resolve()), "keep-warm-job",
                              "--session-id", session_id, "--activation", state["activation"],
                              "--wake", str(state["wakes"] + 1), "--job-id", "<new-job-id>"])
        return (f"Use native CronCreate: session-only, recurring: false, pinned to {local.isoformat(timespec='minutes')}; "
                f"cron: {local.minute} {local.hour} {local.day} {local.month} *. Exact prompt:\n{prompt}\n"
                f"After creation, register the returned job id: {register}")
    codex = shutil.which("codex")
    if not codex:
        raise ValueError("keep-warm: codex executable is unavailable")
    path = timer_file(session_id, ".pending.json")
    atomic_write(str(path), {"session_id": session_id, "cwd": state["cwd"], "codex": codex,
        "activation": state["activation"], "wake": state["wakes"] + 1,
        "due_at": state["due_at"], "prompt": prompt})
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "keep-warm-wait", str(path)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, start_new_session=True)
    return "One keep-warm wake pending."


def keep_warm(mode: str, cwd: str, session_id: str) -> dict:
    with timer_lock(session_id):
        if mode == "off":
            return _cancel_timer(session_id) | {"enabled": False}
        messages = incoming_messages(session_id)
        if (messages and maintenance_message(messages[-1])) or not is_interactive({"session_id": session_id}):
            return {"enabled": False, "reason": "Explicit interactive enablement required."}
        try:
            existing = read_json(str(timer_file(session_id, ".keep-warm.json")))
        except (OSError, ValueError):
            existing = None
        if valid_keep_warm(existing) and time.time() <= existing["expires_at"]:
            return {"enabled": True, "reason": "Already enabled; original deadline and wake budget unchanged."}
        cancelled = _cancel_timer(session_id)
        if cancelled["native_cancel_required"]:
            return cancelled | {"enabled": False}
        activity = activity_key(session_id)
        if activity is None:
            return {"enabled": False, "reason": "Incoming activity is unknown; no timer armed."}
        now = time.time()
        state = {"activation": os.urandom(16).hex(), "activated_at": now, "expires_at": now + 7200,
                 "due_at": now + 3300, "wakes": 0, "activity": activity, "cwd": cwd,
                 "harness": running_tool()}
        atomic_write(str(timer_file(session_id, ".keep-warm.json")), state)
        try:
            instructions = arm_keep_warm(session_id, state)
        except (OSError, ValueError):
            _cancel_timer(session_id)
            raise
        return {"enabled": True, "instructions": instructions, "activation": state["activation"], "due_at": state["due_at"]}


def keep_warm_wake(session_id: str, activation: str, wake: int) -> dict:
    with timer_lock(session_id):
        try:
            state = read_json(str(timer_file(session_id, ".keep-warm.json")))
        except (OSError, ValueError):
            state = None
        if state is not None and valid_keep_warm(state) and (state["activation"] != activation
                or wake != state["wakes"] + 1 or time.time() < state["due_at"]):
            result = {"checkpoint": False, "enabled": True, "reason": "Stale, duplicate or early wake ignored.",
                      "prompt": keep_warm_prompt(session_id, activation, wake)}
            atomic_write(str(timer_file(session_id, ".wake-result.json")), result)
            return result
        prompt = keep_warm_prompt(session_id, activation, wake)
        activity = activity_key(session_id)
        productive = (valid_keep_warm(state) and time.time() <= state["expires_at"]
                      and activity is not None and activity != state["activity"])
        if not productive:
            result = _cancel_timer(session_id) | {"checkpoint": False, "enabled": False, "prompt": prompt}
        else:
            # Consuming the one-shot record and spending its budget are one locked operation.
            cancelled = _cancel_timer(session_id)
            state["wakes"] += 1
            state["activity"] = activity
            enabled = state["wakes"] < 2 and time.time() < state["activated_at"] + 6600
            result = cancelled | {"checkpoint": True, "enabled": enabled, "prompt": prompt}
            if enabled:
                state["due_at"] = state["activated_at"] + 6600
                atomic_write(str(timer_file(session_id, ".keep-warm.json")), state)
                try:
                    result["instructions"] = (cancelled.get("instructions", "") + "\n" + arm_keep_warm(session_id, state)).strip()
                except (OSError, ValueError) as error:
                    # Work already authorized preservation. A failed second wake
                    # must not strand an enabled subscription or revoke that work.
                    result = _cancel_timer(session_id) | {
                        "checkpoint": True, "enabled": False, "prompt": prompt,
                        "error": f"keep-warm rearm failed: {error}"}
                    atomic_write(str(timer_file(session_id, ".receipt.json")), result)
        atomic_write(str(timer_file(session_id, ".wake-result.json")), result)
        return result


def register_keep_warm_job(session_id: str, activation: str, wake: int, job_id: str) -> dict:
    with timer_lock(session_id):
        try:
            state = read_json(str(timer_file(session_id, ".keep-warm.json")))
        except (OSError, ValueError):
            state = None
        if (not valid_keep_warm(state) or state["activation"] != activation
                or state["wakes"] + 1 != wake or time.time() > state["due_at"]):
            return {"registered": False, "instructions": f"Execute native CronDelete job {job_id}; activation is no longer current."}
        path = timer_file(session_id, ".claude.json")
        if path.exists():
            try:
                previous = read_json(str(path))
            except (OSError, ValueError):
                previous = None
            if not isinstance(previous, dict) or previous.get("job_id") != job_id:
                return {"registered": False, "instructions": f"Execute native CronDelete job {job_id}; another job is already registered."}
        atomic_write(str(path), {"job_id": job_id, "activation": activation, "wake": wake})
        return {"registered": True}


def forget_cancelled_job(session_id: str, job_id: str = "", record: str = "") -> dict:
    with timer_lock(session_id):
        path = timer_file(session_id, ".claude.json")
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return {"forgotten": False}
        if record:
            matches = hashlib.sha256(raw).hexdigest() == record
        else:
            try:
                matches = bool(job_id) and json.loads(raw).get("job_id") == job_id
            except (ValueError, AttributeError):
                matches = False
        if not matches:
            return {"forgotten": False}
        path.unlink()
        atomic_write(str(timer_file(session_id, ".receipt.json")), {
            "native_deletion_acknowledged": True, "native_cancel_required": False, "at": utc_now()})
        return {"forgotten": True}


def wait_for_keep_warm(path: str) -> None:
    pending = Path(path)
    prefix = pending.name.removesuffix(".pending.json")
    session_id = urllib.parse.unquote(prefix)
    with pending.with_name(prefix + ".worker.lock").open("a") as worker:
        try:
            fcntl.flock(worker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            with timer_lock(session_id):
                if not pending.exists():
                    # Unlock before releasing schedule.lock: a replacement starts a worker.
                    fcntl.flock(worker, fcntl.LOCK_UN)
                    return
                try:
                    timer = read_json(str(pending))
                    state = read_json(str(timer_file(session_id, ".keep-warm.json")))
                    valid = (valid_keep_warm(state) and timer["activation"] == state["activation"]
                             and timer["wake"] == state["wakes"] + 1 and timer["due_at"] == state["due_at"]
                             and time.time() <= state["expires_at"])
                except (OSError, ValueError, TypeError, KeyError):
                    valid = False
                if not valid:
                    _cancel_timer(session_id)
                    fcntl.flock(worker, fcntl.LOCK_UN)
                    return
                remaining = state["due_at"] - time.time()
                if remaining <= 0:
                    try:
                        response = subprocess.run([timer["codex"], "queue", "--thread", session_id,
                            "--message", timer["prompt"]], cwd=state["cwd"], capture_output=True, text=True, timeout=15)
                        receipt = {"queued": response.returncode == 0, "exit_code": response.returncode,
                                   "stdout": response.stdout, "stderr": response.stderr, "fired_at": utc_now()}
                    except (OSError, subprocess.TimeoutExpired) as error:
                        receipt = {"queued": False, "error": str(error), "fired_at": utc_now()}
                    atomic_write(str(timer_file(session_id, ".receipt.json")), receipt)
                    pending.unlink()
                    if not receipt["queued"]:
                        timer_file(session_id, ".keep-warm.json").unlink(missing_ok=True)
                    fcntl.flock(worker, fcntl.LOCK_UN)
                    return
            time.sleep(min(remaining, 0.5))


def config_string(key: str) -> str | None:
    """Return one configured string, or None when the key is absent."""
    value = read_config().get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"hippocampus config {config_path()}: {key} must be a non-empty string")
    if key == "harness_enforcement_reference" and not (os.path.isabs(value) or value.startswith("~/")):
        raise ValueError(f"hippocampus config {config_path()}: {key} must be an absolute or ~/ path")
    return value


def config_string_list(key: str) -> list[str]:
    """Return one configured list of strings; absent means empty."""
    value = read_config().get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"hippocampus config {config_path()}: {key} must be a list of non-empty strings")
    return value


def configured_handoff_dir() -> str | None:
    """Return the configured ``handoff_dir``."""
    return config_string("handoff_dir")


def state_dir() -> str:
    """Where handoffs are stored: HANDOFF_STATE_DIR, else the configured value, else the default."""
    return os.path.expanduser(os.environ.get("HANDOFF_STATE_DIR")
                              or configured_handoff_dir() or DEFAULT_STATE_DIR)


@functools.lru_cache(maxsize=None)
def _nearest_tool_process() -> str:
    """The nearest claude or codex process above this one; "" when none is found or readable."""
    try:
        listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,comm="], capture_output=True,
                                 text=True, errors="replace", timeout=2, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    rows = (line.split(None, 2) for line in listing.splitlines())
    table = {row[0]: (row[1], row[2]) for row in rows if len(row) == 3}
    pid, seen = str(os.getppid()), set()
    while pid in table and pid not in seen:
        seen.add(pid)
        pid, command = table[pid]
        name = os.path.basename(command.strip())
        if name in ("claude", "codex"):
            return name
    return ""


def running_tool() -> str:
    """The one decision of which tool is running: "claude" or "codex".

    A tool started from the other inherits its variables, so when both are present only
    the nearest tool process tells them apart. The explicit marker outranks everything.
    """
    marker = os.environ.get("HIPPOCAMPUS_HARNESS")
    if marker in ("claude", "codex"):
        return marker
    if not os.environ.get("CODEX_THREAD_ID"):
        return "claude"
    # CLAUDE_PROJECT_DIR covers hooks; the others cover a tool's shell.
    if not any(os.environ.get(name) for name in
               ("CLAUDECODE", "CLAUDE_PROJECT_DIR", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID")):
        return "codex"
    # shortcut: a sandbox that forbids listing processes reads as Codex, whose sandbox does
    # that; add a platform process query if a sandboxed Claude session meets an inherited id.
    return _nearest_tool_process() or "codex"


def ambient_session_id() -> str:
    """The running tool's id, not one inherited from the other tool."""
    if running_tool() == "codex":
        return os.environ.get("CODEX_THREAD_ID", "")
    return os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID", "")


def resolve_path(cwd: str, session_id: str, use_override: bool = True) -> str:
    if use_override and os.environ.get("HANDOFF_PATH"):
        return os.environ["HANDOFF_PATH"]
    if not isinstance(session_id, str) or not session_id.strip():
        return ""
    if not cwd:
        return ""
    subject = canonical_subject(cwd)
    readable = re.sub(r"[^A-Za-z0-9]+", "-", subject.strip("/")).strip("-")[-120:] or "root"
    digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()[:12]
    encoded_session = urllib.parse.quote(session_id, safe="-_.")
    return os.path.join(state_dir(), f"{readable}-{digest}-{encoded_session}.json")


def resolve_subject_path(cwd: str, session_id: str) -> str:
    return resolve_path(cwd, session_id, use_override=False)


def atomic_write(path: str, data: Any, before_replace: Callable[[], None] | None = None,
                 *, replace: bool = True) -> None:
    """Publish complete JSON atomically; replace=False preserves any existing file."""
    if not path:
        raise ValueError("atomic_write: empty path")
    encoded = json.dumps(data, separators=(",", ":")) if not isinstance(data, str) else _validate_raw_json(data)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".operator-handoff.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(encoded)
        if before_replace is not None:
            before_replace()
        if replace:
            os.replace(temporary, path)
        else:
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
            finally:
                os.unlink(temporary)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _validate_raw_json(raw: str) -> str:
    json.loads(raw)
    return raw


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def real_history_text(text: Any) -> bool:
    return (isinstance(text, str) and bool(text.strip())
            and text.strip() != "Session checkpoint." and "\n" not in text and "\r" not in text)


def lint_data(data: Any) -> tuple[list[str], list[str]]:
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return ["handoff must be a JSON object"], warnings
    if not isinstance(data.get("written_at"), str) or not _valid_history_time(data["written_at"]):
        problems.append("written_at must be an ISO timestamp with timezone")
    version = data.get("schema_version")
    if version not in (1, 2):
        problems.append(f"schema_version is {version!r}, expected 1 or 2")
    if version == 2:
        subject = data.get("subject")
        if not isinstance(subject, dict):
            problems.append("schema_version 2 requires a subject block")
        else:
            if not isinstance(subject.get("working_directory"), str) or not subject["working_directory"]:
                problems.append("schema_version 2 requires subject.working_directory")
            if not isinstance(subject.get("session_id"), str) or not subject["session_id"].strip():
                problems.append("schema_version 2 requires subject.session_id to be a non-empty string")
        git = data.get("git")
        if not isinstance(git, dict):
            problems.append("schema_version 2 requires a git block")
        else:
            for key in ("repository_root", "branch"):
                if not isinstance(git.get(key), str):
                    problems.append(f"schema_version 2 requires git.{key}")
    for key, reason in BANNED.items():
        if key in data:
            problems.append(f"banned top-level key {key!r}: {reason}")
    resume = data.get("resume")
    if not isinstance(resume, dict):
        problems.append("missing/invalid resume block")
        resume = {}
    if not resume.get("headline"):
        warnings.append("resume.headline empty")
    loops = resume.get("open_loops", [])
    if not isinstance(loops, list):
        problems.append("resume.open_loops must be an array")
        loops = []
    try:
        validate_ticket_facts(resume)
        project_references(resume)
    except (ValueError, TypeError) as error:
        problems.append(str(error))
    chain = resume.get("resumed_chain", [])
    if not isinstance(chain, list):
        problems.append("resume.resumed_chain must be an array")
    else:
        for index, row in enumerate(chain):
            if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key].strip()
                                                for key in ("handoff", "session_id", "resumed_at")):
                problems.append(f"resumed_chain[{index}] requires handoff, session_id, and resumed_at")
            elif not _valid_history_time(row["resumed_at"]):
                problems.append(f"resumed_chain[{index}].resumed_at must be an ISO timestamp with timezone")
    summary = resume.get("session_summary")
    if summary is not None and (not isinstance(summary, str) or not summary.strip()):
        problems.append("resume.session_summary must be a non-empty string")
    history = resume.get("session_history", [])
    if not isinstance(history, list):
        problems.append("resume.session_history must be an array")
    else:
        for index, entry in enumerate(history):
            if not isinstance(entry, dict):
                problems.append(f"session_history[{index}] must be an object")
                continue
            for field in ("session_id", "produced_at", "summary"):
                if not isinstance(entry.get(field), str) or not entry[field].strip():
                    problems.append(f"session_history[{index}].{field} must be a non-empty string")
            try:
                stamp = datetime.fromisoformat(str(entry.get("produced_at", "")).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    raise ValueError("timezone required")
            except ValueError:
                problems.append(f"session_history[{index}].produced_at must be an ISO timestamp with timezone")
            if isinstance(entry.get("summary"), str) and entry["summary"].strip() == "Session checkpoint.":
                problems.append(f"session_history[{index}] must contain a real history entry")
            summary_text = entry.get("summary", "")
            if isinstance(summary_text, str) and ("\n" in summary_text or "\r" in summary_text):
                problems.append(f"session_history[{index}].summary must be one line")
    if data.get("skeleton") is True:
        if data.get("trigger") != "stop":
            problems.append("only an automatic stop handoff may be a skeleton")
    elif version == 2:
        session_id = data.get("subject", {}).get("session_id") if isinstance(data.get("subject"), dict) else None
        if not isinstance(history, list) or not any(
                isinstance(row, dict) and row.get("session_id") == session_id
                and row.get("produced_at") == data.get("written_at")
                and real_history_text(row.get("summary")) for row in history):
            problems.append("a real history entry for this handoff write is required")
    files = data.get("uncommitted_files", [])
    if not isinstance(files, list) or any(not isinstance(path, str) or not os.path.isabs(path) for path in files):
        problems.append("uncommitted_files must be an array of absolute paths")
    for index, loop in enumerate(loops):
        if not isinstance(loop, dict):
            problems.append(f"open_loops[{index}] not an object")
            continue
        if "type" in loop:
            prefix = f"open_loops[{index}]"
            if not isinstance(loop["type"], str) or loop["type"] not in ITEM_TYPES:
                problems.append(f"{prefix}.type is not a session-item type")
            for field in ("session_id", "produced_at", "disposition"):
                if not isinstance(loop.get(field), str) or not loop[field].strip():
                    problems.append(f"{prefix}.{field} must be a non-empty string")
            try:
                stamp = datetime.fromisoformat(str(loop.get("produced_at", "")).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    raise ValueError("timezone required")
            except ValueError:
                problems.append(f"{prefix}.produced_at must be an ISO timestamp with timezone")
            if loop["type"] == "artifact":
                if not isinstance(loop.get("location"), str) or not loop["location"].strip():
                    problems.append(f"{prefix}.location is required for an artifact")
                if loop.get("disposition") not in ("keep", "remove"):
                    problems.append(f"{prefix}.disposition must be keep or remove for an artifact")
        context = loop.get("context", "")
        if not isinstance(context, str) or not context.strip():
            problems.append(f"open_loops[{index}] has no context — put the loop's text in context")
        full_proposal = loop.get("type") in ("decision", "lesson") or bool(loop.get("choices"))
        if isinstance(context, str) and len(context) > 600 and not full_proposal:
            problems.append(f"open_loops[{index}].context is {len(context)} chars — that reads like durable progress; put it in the record and leave a pointer here")
        anchor = loop.get("anchor")
        anchored = isinstance(anchor, dict) and bool(any(anchor.get(key) for key in ("ticket", "project", "ask", "thread")))
        if loop.get("status") == "waiting" and not (isinstance(anchor, dict) and any(
                isinstance(anchor.get(key), str) and anchor[key].strip() for key in ("ask", "thread"))):
            problems.append(f"open_loops[{index}] waiting requires anchor.ask or anchor.thread")
        if not anchored and not loop.get("disposition"):
            problems.append(f"open_loops[{index}] has no anchor (ticket|project|ask|thread) and no disposition — an un-anchored loop MUST say where it will be filed")
    processes = data.get("spawned_processes", [])
    if not isinstance(processes, list):
        problems.append("spawned_processes must be an array")
        processes = []
    for index, process in enumerate(processes):
        if not isinstance(process, dict):
            problems.append(f"spawned_processes[{index}] not an object")
        elif process.get("pid") is None or not process.get("started_at"):
            problems.append(f"spawned_processes[{index}] missing pid+started_at — identity reconcile (F4) is impossible without both; kill -0 alone can hit a stranger")
    return problems, warnings


def lint_file(path: str) -> tuple[list[str], list[str]]:
    return lint_data(read_json(path))


def lint_output(path: str, limit: int | None = None, notes: Sequence[str] = ()) -> tuple[int, str]:
    try:
        data = read_json(path)
        problems, warnings = lint_data(data)
        warnings += list(notes)
        loops = data.get("resume", {}).get("open_loops") if isinstance(data, dict) and isinstance(data.get("resume"), dict) else None
        # Lint counts the loops as written; a write already left out settled items.
        if limit is not None and isinstance(loops, list) and len(loops) > limit:
            warnings.append(f"carry size {len(loops) + data.get('spilled_count', 0)} is over the carry limit {limit}; "
                            "a durable checkpoint (checkpoint --durable) files them")
    except FileNotFoundError:
        return 2, f"lint-handoff: no file at {path}\n"
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return 2, f"lint-handoff: not valid JSON: {exc}\n"
    lines = [f"WARN: {warning}" for warning in warnings] + [f"FAIL: {problem}" for problem in problems]
    if problems:
        lines.append(f"lint-handoff: {len(problems)} violation(s)")
        return 1, "\n".join(lines) + "\n"
    lines.append("lint-handoff: clean" + ("" if not warnings else f" (with {len(warnings)} warning(s))"))
    return 0, "\n".join(lines) + "\n"


def _valid_history_time(value: Any) -> bool:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def resumed_handoff(session_id: str) -> dict[str, Any] | None:
    """The selected handoff snapshot, held only in this session's ledger."""
    return next((row for row in reversed(_ledger_records(ledger_path(session_id)))
                 if row.get("kind") == "resumed_handoff"), None) if session_id else None


def resumed_chain(session_id: str) -> list[dict[str, Any]]:
    return [row["record"] for row in _ledger_records(ledger_path(session_id))
            if row.get("kind") == "resumed_chain"] if session_id else []


def record_pickup(path: str, data: Mapping[str, Any], session_id: str) -> int:
    """Copy the complete chain before pickup returns; retries add nothing twice.

    Returns how many carried items it closed on their own values (``terminal_disposition``).
    """
    if not session_id:
        return 0  # A standalone inspection has no successor to write to.
    problems, _ = lint_data(data)
    if problems:
        raise ValueError("pickup: invalid handoff: " + "; ".join(problems))
    selected = str(Path(path).resolve())
    previous = resumed_handoff(session_id)
    if previous:
        if previous["handoff"] != selected:
            raise ValueError(f"pickup: session already recorded resumed handoff {previous['handoff']}; got {selected}")
        return 0
    predecessor = data["subject"]["session_id"]
    ledger_copies, settled = _session_item_rows(predecessor)
    # The resumed session's unsettled items: its handoff's typed loops and its ledger.
    loops = data["resume"].get("open_loops", [])
    written = {session_item_identity(loop) for loop in loops}
    store = settled_identities() - {
        carry_identity(entry.get('item')) or receipt_key(loop_receipt_identity(entry.get('item'), data))
        for entry in data.get('filing', {}).get('items', [])
        if isinstance(entry, Mapping) and 'rule' not in entry and entry.get('status') == 'pending'}
    carried = [*loops, *(item for item in retained_session_items(predecessor, store)
                         if session_item_identity(item) not in written)]
    if data.get("spilled_count"):
        carried = [row["item"] for row in carried_items(data, predecessor, store=store)]
    carried = [with_carry_marks(item, ledger_copies) for item in carried]
    _, count_line = decision_diagnostics([item for item in carried if may_carry(item, store)])
    sys.stdout.write(count_line)
    # The filters above drop terminal copies, written or retained; each still needs its receipt.
    receipts, closed = closing_receipts([*loops, *carried, *unsupplied_retained(predecessor, loops)],
                                        session_id, store)
    store |= {receipt_key(receipt["identity"]) for receipt in receipts}
    links = ask_links(data["resume"], predecessor)
    if predecessor == session_id:
        for link in links:
            if link not in ask_links({}, session_id):
                append_ledger(session_id, {"kind": "ask_link", "link": link})
        retain_session_facts(data["resume"], session_id)
        retain_session_items(carried, session_id, foreign=True, store=store)
        if receipts:
            write_settlement_receipts(receipts)
        return closed  # Native continuation keeps its facts without creating a chain link.
    resume = data["resume"]
    chain = list(resume.get("resumed_chain", []))
    chain.append({"handoff": selected, "session_id": data["subject"]["session_id"],
                  "resumed_at": utc_now(), "skeleton": data.get("skeleton", False),
                  "written_at": data["written_at"]})
    rows = [{"kind": "history_entry", "entry": entry}
            for entry in resume.get("session_history", [])]
    rows += [{"kind": "close_outcome", "outcome": outcome}
             for outcome in resume.get("close_outcomes", [])]
    rows += [{"kind": "touched_ticket", "ticket": ticket}
             for ticket in resume.get("touched_tickets", [])]
    rows += [{"kind": "touched_project", "project": project}
             for project in resume.get("touched_projects", [])]
    items: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for item in carried:
        identity = session_item_identity(item)
        if identity and identity not in settled and item.get("recorded") is not True and may_carry(item, store, identity):
            items.setdefault(identity, []).append(dict(item))
    rows += [{"kind": "session_item", "identity": list(identity), "items": _distinct(copies)}
             for identity, copies in items.items()]
    rows += [{"kind": "ask_link", "link": link} for link in links]
    rows += [{"kind": "resumed_chain", "record": record} for record in chain]
    rows.append({"kind": "resumed_handoff", "handoff": selected, "data": data})
    existing = _ledger_records(ledger_path(session_id))
    rows = [row for row in rows if row not in existing]
    # Receipts first: a retry after a failed store write finds no resumed handoff and redoes both.
    if receipts:
        write_settlement_receipts(receipts)
    _append_rows(ledger_path(session_id), rows)
    return closed


# All writers use the same four ledger fact shapes. Omitted fields never erase facts.
SESSION_FACTS = (
    ("touched_tickets", "touched_ticket", "ticket"),
    ("touched_projects", "touched_project", "project"),
    ("close_outcomes", "close_outcome", "outcome"),
    ("session_history", "history_entry", "entry"),
)


def retain_session_facts(resume: Mapping[str, Any], session_id: str, *,
                         record: bool = True) -> dict[str, list]:
    """Record supplied facts, then restore all facts needed by wrap from the ledger."""
    facts = {field: resume.get(field, []) for field, _, _ in SESSION_FACTS}
    problems, _ = lint_data({"schema_version": 1, "written_at": utc_now(), "resume": facts})
    if problems:
        raise ValueError("; ".join(problems))
    existing = _ledger_records(ledger_path(session_id)) if session_id else []
    for field, kind, key in SESSION_FACTS:
        values = [row[key] for row in existing if row.get("kind") == kind]
        for value in facts[field]:
            # Only pickup can introduce another session's history.
            if field == "session_history" and value["session_id"] != session_id and value not in values:
                continue
            if value not in values:
                if session_id and record:
                    append_ledger(session_id, {"kind": kind, key: value})
                values.append(value)
        facts[field] = values
    return facts


# A retained session item is identified by its producer, time, type and text.
# Artifacts have their own ledger rows and status, so they are not retained here.
SESSION_ITEM_IDENTITY = ("session_id", "produced_at", "type", "context")


def session_item_identity(item: Any) -> tuple[str, ...] | None:
    """The identity of a well-formed retainable session item, else None."""
    if (not isinstance(item, Mapping) or not isinstance(item.get("type"), str)
            or item["type"] not in ITEM_TYPES or item["type"] == "artifact"):
        return None
    if any(not isinstance(item.get(field), str) or not item[field].strip() for field in SESSION_ITEM_IDENTITY):
        return None
    probe = {"schema_version": 1, "written_at": utc_now(),
             "resume": {"headline": "probe", "open_loops": [dict(item)]}}
    if lint_data(probe)[0]:
        return None
    return tuple(item[field] for field in SESSION_ITEM_IDENTITY)


# A keep record is a kept item's dated judgment: when a durable pass first kept it, its
# current due date and the reason. It travels on the item as this field.
KEEP_RECORD = "keep_record"
# A delivered ask is the destination of the ask a durable pass delivered for the item, or
# whose receipt it validated: the item is waiting on the user. It travels beside the record.
DELIVERED_ASK = "delivered_ask"
CARRY_MARKS = (KEEP_RECORD, DELIVERED_ASK)


def calendar_date(value: Any) -> date | None:
    """A ``YYYY-MM-DD`` calendar date, else None."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def keep_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def keep_record(item: Any) -> dict[str, Any] | None:
    """The item's well-formed keep record, else None."""
    record = item.get(KEEP_RECORD) if isinstance(item, Mapping) else None
    if (not isinstance(record, Mapping) or not _valid_history_time(record.get("first_kept"))
            or calendar_date(record.get("due")) is None):
        return None
    return dict(record)


def delivered_ask(item: Any) -> str | None:
    """The destination of the item's delivered ask, else None."""
    value = item.get(DELIVERED_ASK) if isinstance(item, Mapping) else None
    return value if isinstance(value, str) and value.strip() else None


def _merged_keep_record(newer: dict[str, Any], older: dict[str, Any] | None) -> dict[str, Any]:
    """``newer``'s due and reason with the earlier first-kept time: no later copy resets the clock."""
    if older is None:
        return newer
    return dict(newer, first_kept=min(newer["first_kept"], older["first_kept"], key=keep_time))


def with_carry_marks(item: Any, retained: Mapping[tuple[str, ...], list[dict[str, Any]]]) -> Any:
    """The item carrying its identity's retained keep record and delivered ask, whatever this copy says.

    Only the ledger gives a session item its delivered ask: an unretained one is dropped.
    """
    identity = session_item_identity(item)
    if identity is None:
        return item
    copies = retained.get(identity)
    marks: dict[str, Any] = {}
    record = keep_record(copies[0]) if copies else None
    if record is not None:
        marks[KEEP_RECORD] = _merged_keep_record(record, keep_record(item))
    ask = delivered_ask(copies[0]) if copies else None
    if ask is not None:
        marks[DELIVERED_ASK] = ask
    elif DELIVERED_ASK in item:
        item = {key: value for key, value in item.items() if key != DELIVERED_ASK}
    return dict(item, **marks) if marks else item


def with_written_asks(supplied: Any, path: str, session_id: str) -> Any:
    """Keep untyped items' supplied asks only when a saved handoff matches."""
    try:
        handoffs = [read_json(path)]
    except (OSError, ValueError, TypeError, KeyError):
        handoffs = []
    resumed = resumed_handoff(session_id)
    if resumed:
        handoffs.append(resumed.get("data", {}))
    written = []
    for handoff in handoffs:
        try:
            written.extend((delivered_ask(loop), without_carry_marks(loop))
                           for loop in handoff["resume"]["open_loops"])
        except (TypeError, KeyError):
            continue

    def judge(item: Any) -> Any:
        if (not isinstance(item, Mapping) or DELIVERED_ASK not in item or session_item_identity(item)
                or (delivered_ask(item), without_carry_marks(item)) in written):
            return item
        return {key: value for key, value in item.items() if key != DELIVERED_ASK}

    if not isinstance(supplied, Mapping):
        return supplied
    result = dict(supplied)
    resume = result.get("resume")
    if isinstance(resume, Mapping) and isinstance(resume.get("open_loops"), list):
        result["resume"] = dict(resume, open_loops=[judge(loop) for loop in resume["open_loops"]])
    if isinstance(result.get("session_items"), list):
        result["session_items"] = [judge(item) for item in result["session_items"]]
    return result


def without_carry_marks(item: Any) -> Any:
    """The item as filing judged it, for comparisons that must not see the marks."""
    if isinstance(item, Mapping) and any(mark in item for mark in CARRY_MARKS):
        return {key: value for key, value in item.items() if key not in CARRY_MARKS}
    return item


def wait_reference(item: Any) -> str | None:
    """The one ask or thread a wait on another person is anchored to, else None."""
    if not isinstance(item, Mapping) or item.get("status") != "waiting":
        return None
    anchor = item.get("anchor")
    if not isinstance(anchor, Mapping):
        return None
    refs = [(key, anchor[key]) for key in ("ask", "thread") if anchor.get(key)]
    if len(refs) != 1 or not isinstance(refs[0][1], str):
        return None
    kind, value = refs[0]
    if value.startswith(("ask:", "thread:")):
        return value if value.startswith(kind + ":") else None
    return f"{kind}:{value}"


def outside_keep_window(item: Any) -> bool:
    """A wait on another person, or on the user's answer to a delivered ask, is never overdue."""
    return wait_reference(item) is not None or delivered_ask(item) is not None


def _session_item_rows(session_id: str) -> tuple[dict[tuple[str, ...], list[dict[str, Any]]], set[tuple[str, ...]]]:
    """Latest retained copies per identity, in first-retained order, and settled identities.

    One identity can name several distinct items, such as two asks for the same lesson
    with different choices; the latest write that supplied the identity holds them all.
    """
    items: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    records: dict[tuple[str, ...], dict[str, Any]] = {}
    asks: dict[tuple[str, ...], str] = {}
    settled: set[tuple[str, ...]] = set()
    for row in _ledger_records(ledger_path(session_id)) if session_id else []:
        if row.get("kind") == "session_item" and isinstance(row.get("items"), list):
            copies = [dict(item) for item in row["items"] if session_item_identity(item)]
            identities = {session_item_identity(item) for item in copies}
            if len(identities) == 1:
                identity = identities.pop()
                items[identity] = copies
                for record in filter(None, map(keep_record, copies)):
                    records[identity] = _merged_keep_record(record, records.get(identity))
                for ask in filter(None, map(delivered_ask, copies)):
                    asks.setdefault(identity, ask)
        elif row.get("kind") == "session_item_settled" and isinstance(row.get("identity"), list):
            settled.add(tuple(row["identity"]))
    # A keep record and a delivered ask survive a later row that lacks them.
    for mark, values in ((KEEP_RECORD, records), (DELIVERED_ASK, asks)):
        for identity, value in values.items():
            items[identity] = [dict(item, **{mark: value}) for item in items[identity]]
    return items, settled


# The machine's settled-identity store: one settlement receipt per session-item or artifact
# identity, whichever session settled it, so no session on the machine carries that item again.
TERMINAL_DISPOSITIONS = ("captured", "dropped", "filed", "applied", "recorded", "done")
# A terminal ``status`` word and the disposition its receipt records; two are status words only.
STATUS_RECEIPT_WORDS = {**{word: word for word in TERMINAL_DISPOSITIONS}, "completed": "done", "closed": "done"}
RECEIPT_FIELDS = ("identity", "disposition", "reason", "destination", "settled_at", "settled_by")
RECEIPT_IDENTITY = ("session_id", "produced_at", "type", "text")


def settled_store_path(handoff_dir: str | None = None) -> str:
    return os.path.join(ledger_dir(handoff_dir), "settled-identities.jsonl")


def receipt_key(identity: Any) -> tuple[str, ...] | None:
    """A receipt identity as a carry identity (``carry_identity``): producer, time, type and text."""
    if not isinstance(identity, Mapping) or set(identity) != set(RECEIPT_IDENTITY):
        return None
    key = tuple(identity[field] for field in RECEIPT_IDENTITY)
    if any(not isinstance(value, str) or not value.strip() for value in key):
        return None
    return key if key[2] in ITEM_TYPES or key[2] in LOOP_RECEIPT_TYPES else None


# Reserved receipt types for the two kinds of carried open loop that are not session items:
# an untyped loop (context, but no session-item type) and an empty loop (no context).
# Untyped loops accept evidenced completion; empty slots require an explicit drop.
UNTYPED_LOOP = "untyped_loop"
EMPTY_LOOP = "empty_loop"
LOOP_RECEIPT_TYPES = (UNTYPED_LOOP, EMPTY_LOOP)


def loop_receipt_identity(item: Any, handoff: Any = None, position: int | None = None) -> dict[str, str] | None:
    """The receipt identity of an untyped or empty open loop, else None.

    Identity is content only, never a file name or modification time. An empty loop is named
    by its handoff's session (``subject.session_id``, else ``session_id``), ``written_at`` and
    its position in ``open_loops`` (text ``open_loops[N]``); an untyped loop by its own
    ``session_id`` and ``produced_at``, else its handoff's, and its context. Catch-up, the sweep
    and the carry step all key these loops here; without a handoff only an untyped loop that
    carries its own session and time has one. The session and time must be non-blank strings
    and the time an ISO time with timezone, as a valid receipt requires; an untyped or empty
    loop without them has no identity, and catch-up reports it as a loop error.
    """
    if not isinstance(item, Mapping) or is_typed(item):
        return None  # A typed item is filed by its own identity; without context it is a loop error.
    session, written_at = handoff_producer(handoff)
    context = item.get("context")
    if not isinstance(context, str) or not context.strip():
        if position is None:
            return None
        key = (session, written_at, EMPTY_LOOP, f"open_loops[{position}]")
    else:
        key = (item.get("session_id") or session, item.get("produced_at") or written_at, UNTYPED_LOOP, context)
    identity = dict(zip(RECEIPT_IDENTITY, key))
    return identity if receipt_key(identity) and _valid_history_time(key[1]) else None


def is_typed(item: Mapping[str, Any]) -> bool:
    return isinstance(item.get("type"), str) and item["type"] in ITEM_TYPES


def handoff_producer(handoff: Any) -> tuple[Any, Any]:
    """A handoff's own session (``subject.session_id``, else ``session_id``) and ``written_at``."""
    data = handoff if isinstance(handoff, Mapping) else {}
    subject = data.get("subject") if isinstance(data.get("subject"), Mapping) else {}
    return subject.get("session_id") or data.get("session_id"), data.get("written_at")


def carry_identity(item: Any) -> tuple[str, ...] | None:
    """The identity a settlement receipt settles: a session item's, or a well-formed artifact's.

    Artifacts are never retained as session items, but a catch-up drop settles one so no
    carry step restores it.
    """
    if isinstance(item, Mapping) and item.get("type") == "artifact":
        key = tuple(item.get(field) for field in SESSION_ITEM_IDENTITY)
        return key if all(isinstance(value, str) and value.strip() for value in key) else None
    return session_item_identity(item)


def settlement_key(row: Any) -> tuple[str, ...] | None:
    """The identity a store row settles: any object whose identity is a valid receipt key.

    An empty loop's identity is settled only by a ``dropped`` row.
    """
    key = receipt_key(row.get("identity")) if isinstance(row, Mapping) else None
    if key and key[2] == EMPTY_LOOP and row.get("disposition") != "dropped":
        return None
    if key and key[2] == UNTYPED_LOOP:
        if row.get('disposition') not in ('filed', 'done', 'dropped'):
            return None
        if row.get('disposition') != 'dropped' and not (
                isinstance(row.get('destination'), str) and row['destination'].strip()):
            return None
    return key


_STORE_CACHE: dict[str, tuple[tuple[int, int, int], dict]] = {}


def settled_dispositions(path: str | None = None) -> dict[tuple[str, ...], str]:
    """Each settled identity's receipt word, parsed once per process while the append-only store is unchanged."""
    path = path or settled_store_path()
    try:
        stat = os.stat(path)
        version = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return {}
    cached = _STORE_CACHE.get(path)
    if not cached or cached[0] != version:
        cached = (version, {key: row.get("disposition") for row in _ledger_records(path)
                            for key in [settlement_key(row)] if key})
        _STORE_CACHE[path] = cached
    return cached[1]


def settled_identities(path: str | None = None) -> set[tuple[str, ...]]:
    """The settled identities, as a set the caller may extend."""
    return set(settled_dispositions(path))


# Detail after a terminal word that denies completion or names open work keeps the item carried.
# Only letters and digits join a word, so the parts of a snake_case name (pending_review) count.
OPEN_WORK = re.compile(
    r"(?<![^\W_])(?:not|no|never|none|nothing|neither|nor|cannot|\w+n['’]t|pending|await(?:s|ed|ing)?"
    r"|wait(?:s|ed|ing)?|remain(?:s|ed|ing|der)?|todos?|to[\s_-]+do|until|unless|partial(?:ly)?"
    r"|incomplete|unfinished|except(?:s|ed|ing|ions?)?|still|yet|need(?:s|ed|ing)?"
    r"|block(?:s|ed|ing|ers?)?|fail(?:s|ed|ing|ures?)?)(?![^\W_])", re.IGNORECASE)


def terminal_disposition(item: Any) -> tuple[str, str, str] | None:
    """The field, receipt word and full value that settle the item by its own values, if any.

    A value is terminal when it is a terminal word, alone or followed by a colon and detail
    with no open-work word. A present status that is not terminal keeps the item open,
    whatever its disposition says.
    """
    if not isinstance(item, Mapping):
        return None
    status = item.get("status")
    status_word = _terminal_word(status, STATUS_RECEIPT_WORDS)
    if not status_word and status is not None and not (isinstance(status, str) and not status.strip()):
        return None
    disposition = item.get("disposition")
    word = _terminal_word(disposition, TERMINAL_DISPOSITIONS)
    if word:
        return "disposition", word, disposition.strip()
    if status_word:
        return "status", STATUS_RECEIPT_WORDS[status_word], status.strip()
    return None


def _terminal_word(value: Any, words: Sequence[str] | Mapping[str, str]) -> str | None:
    if not isinstance(value, str):
        return None
    word, colon, detail = value.strip().partition(":")
    if word.lower() in words and (not colon or detail.strip() and not OPEN_WORK.search(detail)):
        return word.lower()
    return None


_UNKNOWN: Any = object()


def may_carry(item: Any, store: set[tuple[str, ...]], identity: Any = _UNKNOWN) -> bool:
    """Whether a carry path may restore the item: no settlement receipt and not terminal.

    An artifact keeps its own ledger status, so only a receipt stops it. Items without a
    carry identity keep their own rules. A caller that already computed the item's
    session-item identity passes it.
    """
    if isinstance(item, Mapping) and item.get("type") == "artifact":
        return carry_identity(item) not in store
    if isinstance(item, Mapping) and not is_typed(item):
        loop = loop_receipt_identity(item)
        if loop and receipt_key(loop) in store:
            return False
    identity = session_item_identity(item) if identity is _UNKNOWN else identity
    return identity is None or (identity not in store and terminal_disposition(item) is None)


def settlement_receipt(item: Any, session_id: str, disposition: str, reason: str,
                       destination: str | None = None, *, handoff: Any = None) -> dict[str, Any] | None:
    identity = carry_identity(item) or receipt_key(loop_receipt_identity(item, handoff))
    if not identity or not session_id.strip():
        return None
    return {"identity": dict(zip(RECEIPT_IDENTITY, identity)), "disposition": disposition,
            "reason": " ".join(reason.split()), "destination": destination,
            "settled_at": utc_now(), "settled_by": session_id}


def closing_receipts(items: Sequence[Any], session_id: str,
                     store: set[tuple[str, ...]]) -> tuple[list[dict[str, Any]], int]:
    """Receipts for supplied items reported recorded or carried with a terminal value.

    An identity also supplied as an unsettled copy stays open, and one the store already
    settled needs no receipt. Returns the receipts and how many came from a terminal
    disposition or status rather than ``recorded``.
    """
    found: dict[tuple[str, ...], dict[str, Any]] = {}
    unsettled = set()
    for item in items:
        identity = session_item_identity(item)
        if not identity or identity in store:
            continue
        terminal = terminal_disposition(item)
        if item.get("recorded") is True:
            found.setdefault(identity, dict(settlement_receipt(item, session_id, "recorded",
                                                                "reported recorded at a checkpoint") or {}))
        elif terminal:
            field, word, value = terminal
            receipt = settlement_receipt(item, session_id, word, f"carried with {field} '{value}'; "
                                         "no filing step in this session settled it")
            found.setdefault(identity, dict(receipt or {}, terminal=True))
        else:
            unsettled.add(identity)
    receipts = [receipt for identity, receipt in found.items() if receipt and identity not in unsettled]
    closed = sum(1 for receipt in receipts if receipt.pop("terminal", False))
    return receipts, closed


def invalid_receipt(row: Any) -> str | None:
    if not isinstance(row, dict):
        return "a receipt must be an object"
    if set(row) != set(RECEIPT_FIELDS):
        return "a receipt has exactly the fields " + ", ".join(RECEIPT_FIELDS)
    if not receipt_key(row["identity"]):
        return ("identity requires non-empty session_id, produced_at, type (a session-item type, "
                + " or ".join(LOOP_RECEIPT_TYPES) + ") and text")
    if not _valid_history_time(row["identity"]["produced_at"]):
        return "identity.produced_at must be an ISO time with timezone"
    if row["disposition"] not in TERMINAL_DISPOSITIONS:
        return "disposition must be one of " + ", ".join(TERMINAL_DISPOSITIONS)
    if row["identity"]["type"] == EMPTY_LOOP and row["disposition"] != "dropped":
        return "an empty open loop requires disposition dropped"
    if row['identity']['type'] == UNTYPED_LOOP and row['disposition'] not in ('filed', 'done', 'dropped'):
        return 'an untyped loop requires filed, done or dropped evidence'
    if (row['identity']['type'] == UNTYPED_LOOP and row['disposition'] in ('filed', 'done')
            and not (isinstance(row['destination'], str) and row['destination'].strip())):
        return 'an untyped loop requires destination evidence for filed or done'
    if not isinstance(row["reason"], str) or not row["reason"].strip() or "\n" in row["reason"]:
        return "reason must be one non-empty line"
    if row["destination"] is not None and (not isinstance(row["destination"], str)
                                           or not row["destination"].strip()):
        return "destination must be a non-empty string or null"
    if not _valid_history_time(row["settled_at"]):
        return "settled_at must be an ISO time with timezone"
    if not isinstance(row["settled_by"], str) or not row["settled_by"].strip():
        return "settled_by must be a non-empty session id"
    return None


def write_settlement_receipts(receipts: Sequence[Mapping[str, Any]],
                              path: str | None = None) -> dict[str, int]:
    """Append receipts for identities not yet settled, once each, under an exclusive lock.

    ``path`` names a store other than this machine's default, as catch-up reads it.
    """
    path = Path(path or settled_store_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            settled = settled_identities(str(path))
            rows = []
            for receipt in receipts:
                key = settlement_key(receipt)
                if key and key not in settled:
                    settled.add(key)
                    rows.append(json.dumps({field: receipt[field] for field in RECEIPT_FIELDS},
                                           ensure_ascii=False, separators=(",", ":")) + "\n")
            if rows:
                handle.seek(0, os.SEEK_END)
                if handle.tell():
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        rows.insert(0, "\n")  # A torn last row never swallows the next one.
                # One write per call keeps concurrent writers from interleaving rows.
                handle.write("".join(rows).encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    written = sum(1 for row in rows if row != "\n")
    return {"written": written, "skipped": len(receipts) - written}


def settle_identity_file(path: str) -> tuple[int, dict[str, Any]]:
    """Validate every row of a receipts file, then record the valid ones once each."""
    valid, invalid = [], []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                invalid.append({"line": number, "error": f"invalid JSON: {error}"})
                continue
            problem = invalid_receipt(row)
            if problem:
                invalid.append({"line": number, "error": problem})
            else:
                valid.append(row)
    summary = {**write_settlement_receipts(valid), "invalid": invalid}
    return (1 if invalid else 0), summary


def retained_session_items(session_id: str, store: set[tuple[str, ...]] | None = None) -> list[dict[str, Any]]:
    """This session's retained session items that no session on the machine has settled."""
    items, settled = _session_item_rows(session_id)
    store = settled_identities() if store is None else store
    return [item for identity, copies in items.items() if identity not in settled
            for item in copies if may_carry(item, store, identity)]


def unsupplied_retained(session_id: str, supplied: Sequence[Any]) -> list[Any]:
    """Every copy of the retained identities a write was not supplied, terminal copies included.

    ``retained_session_items`` filters terminal copies out; ``closing_receipts`` needs them
    to close them with a receipt, and keeps an identity open while any copy is open.
    """
    items, settled = _session_item_rows(session_id)
    excluded = settled | {session_item_identity(item) for item in supplied}
    return [item for identity, copies in items.items() if identity not in excluded for item in copies]


def _distinct(items: Sequence[Any]) -> list[Any]:
    result: list[Any] = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def open_identities(items: Sequence[Any]) -> set[tuple[str, ...]]:
    """Identities with a copy that is neither recorded nor settled by its own values."""
    return {identity for item in items for identity in [session_item_identity(item)]
            if identity and item.get("recorded") is not True and not terminal_disposition(item)}


def retain_session_items(items: Sequence[Any], session_id: str, *, foreign: bool = False,
                         store: set[tuple[str, ...]] | None = None, judged: bool = False) -> None:
    """Retain unrecorded items; a recorded or terminal item settles its retained copies.

    Another session's item enters only through pickup (``foreign``) or when this
    session's ledger already retains it. An item with a settlement receipt is never retained.
    Only a durable pass sets ``judged``: its items' keep records replace the retained ones.
    """
    if not session_id.strip():
        return
    retained, settled = _session_item_rows(session_id)
    store = settled_identities() if store is None else store
    unsettled = open_identities(items)
    supplied: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for item in items:
        identity = session_item_identity(item)
        if not identity:
            continue
        if item.get("recorded") is True or terminal_disposition(item):
            if identity in retained and identity not in settled and identity not in unsettled:
                append_ledger(session_id, {"kind": "session_item_settled", "identity": list(identity)})
                settled.add(identity)
            continue
        if identity in store:
            continue
        if identity[0] != session_id and identity not in retained and not foreign:
            continue
        supplied.setdefault(identity, []).append(dict(item if judged else with_carry_marks(item, retained)))
    for identity, copies in supplied.items():
        copies = _distinct(copies)
        if identity in settled or retained.get(identity) == copies:
            continue
        append_ledger(session_id, {"kind": "session_item", "identity": list(identity), "items": copies})


def settle_session_items(items: Sequence[Any], session_id: str, *,
                         settlement: tuple | Callable[[Mapping[str, Any]], tuple] | None = None) -> None:
    """Mark filed or dropped items settled so no later write restores them.

    ``settlement`` is the receipt's disposition, reason and optional destination, or a
    function returning them for each item; each identity gets one receipt in the
    machine's store. ``None`` settles only this session's ledger, for a caller whose
    checkpoint writes the receipts once the handoff is saved.
    """
    if not session_id.strip():
        return
    _, settled = _session_item_rows(session_id)
    receipts = []
    for item in items:
        identity = session_item_identity(item)
        if not identity:
            continue
        if identity not in settled:
            append_ledger(session_id, {"kind": "session_item_settled", "identity": list(identity)})
            settled.add(identity)
        if settlement is not None:
            disposition, reason, *destination = settlement(item) if callable(settlement) else settlement
            receipts.append(settlement_receipt(item, session_id, disposition, reason,
                                               destination[0] if destination else None))
    receipts = [receipt for receipt in receipts if receipt]
    if receipts:
        write_settlement_receipts(receipts)


def merge_session_items(loops: list[Any], session_id: str, recorded: Sequence[Any] = (), *,
                        store: set[tuple[str, ...]] | None = None, drop_settled: bool = True) -> list[Any]:
    """Drop exact duplicates and settled items, then restore retained items not supplied or recorded."""
    excluded = {session_item_identity(item) for item in recorded} - {None}
    store = settled_identities() if store is None else store
    result: list[Any] = []
    supplied: set[tuple[str, ...]] = set()
    ledger_copies, _ = _session_item_rows(session_id)
    for loop in loops:
        loop = with_carry_marks(loop, ledger_copies)
        identity = session_item_identity(loop)
        if identity and loop in result:
            continue
        if drop_settled and not may_carry(loop, store, identity):
            continue  # A settled item never comes back, whichever session settled it.
        if identity:
            supplied.add(identity)
        result.append(loop)
    for item in retained_session_items(session_id, store):
        identity = session_item_identity(item)
        if identity not in supplied and identity not in excluded and item not in result:
            result.append(item)
    return result


def supplied_session_items(supplied: Mapping[str, Any]) -> list[Any]:
    """Typed items a writer received: the continuation's open loops and session items."""
    resume = supplied.get("resume") if isinstance(supplied, Mapping) else None
    loops = resume.get("open_loops", []) if isinstance(resume, Mapping) else []
    items = supplied.get("session_items", []) if isinstance(supplied, Mapping) else []
    return [*(loops if isinstance(loops, list) else []), *(items if isinstance(items, list) else [])]


def spill_handoff(data: Mapping[str, Any], session_id: str, *, store=None,
                  kept: set[tuple[str, ...]] = frozenset()) -> dict[str, Any]:
    """Bound only copies durably retained in this session; configuration never blocks a write."""
    data = dict(data)
    data.pop("spilled_count", None)
    try:
        mode, limit = carry_limit_mode(), carry_limit()
    except ValueError:
        return data
    resume = data.get("resume")
    loops = resume.get("open_loops") if isinstance(resume, Mapping) else None
    if mode != "spill" or limit is None or not isinstance(loops, list):
        return data
    # Save before omitting: a ledger failure leaves the previous handoff intact.
    retain_session_items(loops, session_id, store=store)
    retained = retained_session_items(session_id, store)
    # A kept item with an earlier receipt stays written: readers using the full store would hide it.
    eligible = [i for i, loop in enumerate(loops) if loop in retained
                and _valid_history_time(loop.get("produced_at")) and session_item_identity(loop) not in kept]
    fixed = len(loops) - len(eligible)
    eligible.sort(key=lambda i: (loops[i]["session_id"] == session_id,
                  datetime.fromisoformat(loops[i]["produced_at"].replace("Z", "+00:00"))), reverse=True)
    # Keep or spill an identity's copies together: a split copy is lost when its sibling is re-supplied.
    groups: dict[Any, list[int]] = {}
    for i in eligible:
        groups.setdefault(session_item_identity(loops[i]) or i, []).append(i)
    selected, room = [], limit - fixed
    for group in groups.values():
        if len(group) > room:
            break
        selected += group
        room -= len(group)
    data["resume"] = dict(data["resume"], open_loops=[loop for i, loop in enumerate(loops) if i not in eligible]
                          + [loops[i] for i in selected])
    data["spilled_count"] = len(eligible) - len(selected)
    return data


def carried_items(data: Mapping[str, Any], session_id: str, *, store=None) -> list[dict[str, Any]]:
    """List written and spilled copies with their stable identities, without settling anything."""
    ledger_copies, _ = _session_item_rows(session_id)
    written = [with_carry_marks(loop, ledger_copies) for loop in data.get("resume", {}).get("open_loops", [])]
    store = settled_identities() if store is None else store
    loops = [loop for loop in written if may_carry(loop, store)]
    loops += [item for item in retained_session_items(session_id, store) if item not in loops]
    result = []
    for index, loop in enumerate(loops):
        identity = carry_identity(loop) or receipt_key(loop_receipt_identity(loop, data, index))
        result.append({"identity": list(identity) if identity else None, "item": loop,
                       "spilled": loop not in written})
    return result


def hidden_copies(data: Mapping[str, Any], session_id: str, listed: Sequence[Any]) -> list[Any]:
    """The written and ledger copies ``carried_items`` left out of ``listed``, settling nothing.

    A copy the session ledger itself marks settled is not one: the ledger is finished with it.
    """
    ledger_copies, settled = _session_item_rows(session_id)
    written = [with_carry_marks(loop, ledger_copies) for loop in data.get("resume", {}).get("open_loops", [])]
    ledger = [item for identity, copies in ledger_copies.items() if identity not in settled for item in copies]
    return _distinct([item for item in [*written, *ledger] if item not in listed])


def missing_chain_facts(data: Mapping[str, Any]) -> list[str]:
    """Validate final coverage against the successor's own ledger, never a source file."""
    session_id = data.get("subject", {}).get("session_id", "")
    resume = data.get("resume", {})
    failures = []
    for row in _ledger_records(ledger_path(session_id)) if session_id else []:
        if row.get("kind") == "history_entry" and row["entry"] not in resume.get("session_history", []):
            failures.append("missing history entry: " + json.dumps(row["entry"], ensure_ascii=False))
        elif row.get("kind") == "close_outcome" and row["outcome"] not in resume.get("close_outcomes", []):
            failures.append("missing close outcome: " + json.dumps(row["outcome"], ensure_ascii=False))
    return failures


def ticket_facts(resume: Mapping[str, Any], session_id: str) -> dict[str, list]:
    """Merge carried ticket facts with this session's compaction-safe ledger."""
    validate_ticket_facts(resume)
    tickets = list(resume.get("touched_tickets", []))
    outcomes = list(resume.get("close_outcomes", []))
    for row in _ledger_records(ledger_path(session_id)) if session_id else []:
        if row.get("kind") == "touched_ticket" and row["ticket"] not in tickets:
            tickets.append(row["ticket"])
        elif row.get("kind") == "close_outcome" and row["outcome"] not in outcomes:
            outcomes.append(row["outcome"])
    validate_ticket_facts({"touched_tickets": tickets, "close_outcomes": outcomes})
    return {"touched_tickets": tickets, "close_outcomes": outcomes}


def project_references(resume: Mapping[str, Any]) -> list[str]:
    projects = resume.get("touched_projects", [])
    if not isinstance(projects, list) or any(not isinstance(p, str) or not p.strip() for p in projects):
        raise ValueError("touched_projects must be an array of non-empty project references")
    return list(projects)


def ask_links(resume: Mapping[str, Any], session_id: str) -> list[Any]:
    """Links to the asks filed for owed work: the supplied ones and this session ledger's, each once."""
    answered = {row.get('ask') for row in (_ledger_records(ledger_path(session_id)) if session_id else [])
                if row.get('kind') == 'ask_link_settled'}
    supplied = resume.get("ask_links")
    links: list[Any] = []
    for link in [*(supplied if isinstance(supplied, list) else []),
                 *(row["link"] for row in (_ledger_records(ledger_path(session_id)) if session_id else [])
                   if row.get("kind") == "ask_link")]:
        if link not in links and not (isinstance(link, Mapping) and link.get('ask') in answered):
            links.append(link)
    return links


def validate_ticket_facts(resume: Mapping[str, Any]) -> None:
    tickets = resume.get("touched_tickets", [])
    if not isinstance(tickets, list):
        raise ValueError("resume.touched_tickets must be an array")
    for index, ticket in enumerate(tickets):
        if not isinstance(ticket, str) or not ticket.strip():
            raise ValueError(f"resume.touched_tickets[{index}] must be a non-empty ticket reference")
    outcomes = resume.get("close_outcomes", [])
    if not isinstance(outcomes, list):
        raise ValueError("resume.close_outcomes must be an array")
    for index, outcome in enumerate(outcomes):
        field = f"resume.close_outcomes[{index}]"
        if not isinstance(outcome, dict):
            raise ValueError(f"{field} must be an object")
        for key, allowed in (("kind", ("milestone", "epic")), ("state", ("open", "closed"))):
            if outcome.get(key) not in allowed:
                raise ValueError(f"{field}.{key} must be one of {allowed}")
        for key in ("title", "triggering_ticket", "produced_at"):
            if not isinstance(outcome.get(key), str) or not outcome[key].strip():
                raise ValueError(f"{field}.{key} must be a non-empty string")
        for key in ("done", "total"):
            if type(outcome.get(key)) is not int or outcome[key] < 0:
                raise ValueError(f"{field}.{key} must be a non-negative integer")
        if outcome["done"] > outcome["total"]:
            raise ValueError(f"{field}.done must not exceed {field}.total")
        try:
            stamp = datetime.fromisoformat(outcome["produced_at"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field}.produced_at must be an ISO timestamp") from exc
        if stamp.tzinfo is None:
            raise ValueError(f"{field}.produced_at requires timezone")


def record_ticket(session_id: str, ticket: str) -> None:
    if not isinstance(ticket, str) or not ticket.strip():
        raise ValueError("a ticket reference is required")
    if ticket not in ticket_facts({}, session_id)["touched_tickets"]:
        append_ledger(session_id, {"kind": "touched_ticket", "ticket": ticket, "ts": utc_now()})


def record_ticket_states(session_id: str, states: list[dict[str, Any]],
                         resume: Mapping[str, Any]) -> dict[str, list]:
    facts = ticket_facts(resume, session_id)
    if not isinstance(states, list):
        raise ValueError("tickets response must be an array")
    for state in states:
        if not isinstance(state, dict) or state.get("state") not in ("open", "closed"):
            raise ValueError("ticket response requires open or closed state")
        ticket = state.get("ticket")
        record_ticket(session_id, ticket)
        if ticket not in facts["touched_tickets"]:
            facts["touched_tickets"].append(ticket)
        if state["state"] != "closed":
            continue
        rows = state.get("close_outcomes")
        if not isinstance(rows, list):
            raise ValueError("closed ticket requires close_outcomes (empty when none)")
        stamp = state.get("closed_at") or utc_now()
        outcomes = [{**row, "triggering_ticket": ticket, "produced_at": stamp}
                    for row in rows]
        validate_ticket_facts({"close_outcomes": outcomes})
        for outcome in outcomes:
            # Validate the complete response before deduplicating individual facts.
            # A repeated observation keeps its first recorded time.
            fields = ("kind", "title", "state", "done", "total", "triggering_ticket")
            if any(all(stored[key] == outcome[key] for key in fields)
                   for stored in facts["close_outcomes"]):
                continue
            append_ledger(session_id, {"kind": "close_outcome", "outcome": outcome})
            facts["close_outcomes"].append(outcome)
    return facts


def outcome_line(resume: Mapping[str, Any]) -> str:
    validate_ticket_facts(resume)
    outcomes = resume.get("close_outcomes", [])
    if not outcomes:
        return "No milestone or epic closed or moved this session."
    return "; ".join(" ".join(f"{o['kind'].capitalize()} {o['title']}: {o['state']}, {o['done']} of {o['total']} done".split())
                     for o in outcomes) + "."


def checkpoint_loops(supplied: Mapping[str, Any], session_id: str, *,
                     store: set[tuple[str, ...]] | None = None, drop_settled: bool = True) -> Any:
    """The open loops a checkpoint writes: supplied loops and items, then retained ones.

    ``drop_settled=False`` gives the positions the writer was supplied, settled items
    included, so a filing row can be matched to its item before settlement removes it.
    """
    resume = supplied.get("resume")
    loops = resume.get("open_loops", []) if isinstance(resume, Mapping) else None
    if loops is None and isinstance(resume, Mapping):
        loops = []  # A null list carries nothing; write the array every reader requires.
    items = supplied.get("session_items", [])
    if not isinstance(items, list):
        # Preserve a malformed input for post-write lint instead of losing it.
        return items
    if not isinstance(loops, list):
        return None
    # Restore source identity before any settlement filter sees inherited loops.
    loops = [dict(loop, session_id=identity["session_id"], produced_at=identity["produced_at"])
             if (identity := loop_receipt_identity(loop, supplied)) else loop
             for loop in loops]
    recorded = [item for item in items if isinstance(item, dict) and item.get("recorded") is True]
    for item in items:
        if isinstance(item, dict) and item.get("recorded") is True:
            continue
        loops.append(dict(item, type=item.get("type", "")) if isinstance(item, dict) else item)
    # Retained items survive checkpoints that do not re-supply them.
    store = settled_identities() if store is None else store
    loops = merge_session_items(loops, session_id, recorded, store=store, drop_settled=drop_settled)
    # A settled artifact stays settled, even while its ledger row is still pending.
    return [loop for loop in carry_artifacts(loops, session_id) if not drop_settled or may_carry(loop, store)]


def overlay_checkpoint(supplied: Mapping[str, Any], cwd: str, session_id: str, trigger: str,
                       repository_root: str | None = None, branch: str | None = None,
                       head: str | None = None, store: set[tuple[str, ...]] | None = None) -> dict[str, Any]:
    if not isinstance(supplied, Mapping):
        raise ValueError("checkpoint: JSON object required")
    subject = canonical_subject(cwd)
    root = repository_root if repository_root is not None else globals()["repository_root"](subject)
    branch = branch if branch is not None else (_run_git(subject, "branch", "--show-current") if root else "")
    head = head if head is not None else (_run_git(subject, "rev-parse", "HEAD") if root else "")
    handoff = dict(supplied)
    stamp = utc_now()
    handoff["skeleton"] = trigger == "stop"
    resume = supplied.get("resume")
    if isinstance(resume, Mapping):
        resume = dict(resume)
        try:
            resume.update(ticket_facts(resume, session_id))
        except (ValueError, TypeError):
            # Like other malformed input, preserve it for post-write lint.
            pass
        resume["resumed_chain"] = resumed_chain(session_id)
        links = ask_links(resume, session_id)
        if links or "ask_links" in resume:
            resume["ask_links"] = links
        try:
            projects = project_references(resume)
            for fact in _ledger_records(ledger_path(session_id)) if session_id else []:
                if fact.get("kind") == "touched_project" and fact["project"] not in projects:
                    projects.append(fact["project"])
            if projects:
                resume["touched_projects"] = projects
        except ValueError:
            pass  # Preserve malformed input for the post-write contract check.
        history = resume.get("session_history", [])
        if isinstance(history, list):
            retained = [row["entry"] for row in _ledger_records(ledger_path(session_id))
                        if row.get("kind") == "history_entry" and isinstance(row.get("entry"), dict)]
            # Foreign valid entries enter only through pickup. Preserve malformed
            # input for the existing post-write lint contract.
            history = retained + [row for row in history if row not in retained and (
                not isinstance(row, dict) or not isinstance(row.get("session_id"), str)
                or not row.get("session_id", "").strip()
                or row.get("session_id") == session_id
                or not real_history_text(row.get("summary"))
                or not _valid_history_time(row.get("produced_at")))]
            text = resume.pop("history_entry", resume.get("session_summary"))
            if trigger == "stop":
                resume.pop("session_summary", None)
            elif session_id.strip() and real_history_text(text):
                history.append({"session_id": session_id, "produced_at": stamp,
                                "summary": text})
            elif isinstance(text, str) and text.strip() == "Session checkpoint.":
                resume.pop("session_summary", None)
            resume["session_history"] = history
        loops = checkpoint_loops(supplied, session_id, store=store)
        if loops is not None:
            resume["open_loops"] = loops
        handoff["resume"] = resume
    handoff.pop("session_items", None)
    handoff.pop("settled_items", None)
    handoff.pop("waiting_status", None)
    handoff["uncommitted_files"] = uncommitted_files(session_id)
    handoff.update({
        "schema_version": 2,
        "written_at": stamp,
        "trigger": trigger,
        "subject": {"working_directory": subject, "session_id": session_id},
        "git": {"repository_root": root or "", "branch": branch or "", "head": head or ""},
    })
    return handoff


def fill_producers(supplied: Any, session_id: str) -> tuple[Any, list[str]]:
    """Fill or correct the producer of this write's new session items; one line per correction.

    A missing ``session_id`` or ``produced_at`` is filled with the calling session and the
    write time. A producer that is neither this session, a session in its resumed chain, nor
    any session with a ledger on this machine names no session, so it becomes the caller.
    An untyped open loop with the same text as a typed supplied item is that item; it is
    dropped so the handoff holds the loop once.
    """
    items = supplied.get("session_items") if isinstance(supplied, Mapping) else None
    if not session_id.strip() or not isinstance(items, list):
        return supplied, []
    known = {session_id, *(row.get("session_id") for row in resumed_chain(session_id))}
    stamp, fixed, lines = utc_now(), [], []
    for item in items:
        if isinstance(item, dict) and item.get("recorded") is not True:
            item, producer = dict(item), item.get("session_id")
            if not isinstance(producer, str) or not producer.strip():
                item["session_id"] = session_id
            elif producer not in known and not os.path.exists(ledger_path(producer)):
                item["session_id"] = session_id
                lines.append(f"Session item producer {producer!r} names no session; recorded as {session_id}: "
                             f"{str(item.get('context', ''))[:80]}")
            if not isinstance(item.get("produced_at"), str) or not item["produced_at"].strip():
                item["produced_at"] = stamp
        fixed.append(item)
    payload = dict(supplied, session_items=fixed)
    typed = {item.get("context") for item in fixed if isinstance(item, dict) and item.get("type")}
    resume = supplied.get("resume")
    if isinstance(resume, Mapping) and isinstance(resume.get("open_loops"), list):
        payload["resume"] = dict(resume, open_loops=[
            loop for loop in resume["open_loops"]
            if not (isinstance(loop, dict) and not loop.get("type") and loop.get("context") in typed)])
    return payload, lines


def decision_diagnostics(loops, supplied=()):
    # Loaded only on agent turns; hook writes keep their bounded path unchanged.
    spec = importlib.util.spec_from_file_location('record_write', Path(__file__).with_name('record_write.py'))
    writer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(writer)
    supplied = list(supplied)
    errors, inherited = [], 0
    for item in loops:
        if not isinstance(item, Mapping) or item.get('type') != 'decision':
            continue
        fields = writer.decision_fields(item)
        if not fields:
            continue
        if any(session_item_identity(item) == session_item_identity(other) for other in supplied):
            errors.append(f"Decision {item.get('context', '')}: missing or wrong-valued fields: {', '.join(fields)}")
        else:
            inherited += 1
    line = (f"{inherited} carried decisions cannot be filed: supply the decision again with its fields filled in, "
            "or settle it with evidence under R1.\n") if inherited else ''
    return errors, line


def waiting_receipts(items: Sequence[Any], response: Any, session_id: str, *, handoff: Any = None) -> list[dict[str, Any]]:
    """Settle only exact, unambiguous waits read through the configured binding."""
    if not isinstance(items, list):
        return []  # Preserve malformed collections for checkpoint's post-write lint.
    spec = importlib.util.spec_from_file_location('record_read', Path(__file__).with_name('record_read.py'))
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    if reader.verdict(json.dumps(response), 'waiting_status')[0]:
        return []
    answered = {row['reference']: row for row in response['rows']
                if row['state'] in ('answered', 'resolved')}
    receipts = []
    for item in items:
        reference = wait_reference(item)
        if reference is None or reference not in answered:
            continue
        anchor, row = item['anchor'], answered[reference]
        receipt = settlement_receipt(item, session_id, 'dropped',
                                     f"Wait {row['state']}: {reference}; resulting work is not finished",
                                     row['link'], handoff=handoff)
        if receipt and all(
                other.get('status') == 'waiting' and other.get('anchor') == anchor
                for other in items
                if (carry_identity(other) or receipt_key(loop_receipt_identity(other, handoff)))
                == receipt_key(receipt['identity'])):
            receipts.append(receipt)
    return receipts


def checkpoint(supplied: Mapping[str, Any], cwd: str, session_id: str, trigger: str, *,
               positions: bool = False, owed_asks: bool | None = None) -> CheckpointResult:
    """Write the session's handoff; ``positions`` also maps supplied loop positions for filing rows."""
    if maintenance_only(session_id):
        return CheckpointResult("", 0, "Empty keep-warm wake; no handoff written.\n", [])
    path = resolve_path(cwd, session_id)
    if not path:
        raise ValueError("checkpoint: a session id is required (--session-id or CLAUDE_SESSION_ID)")
    supplied, corrections = fill_producers(supplied, session_id)
    # A recorded ticket is not confirmation that its required ask was saved.
    import checklist
    supplied = dict(supplied)
    for field, parent in [('session_items', supplied), ('open_loops', supplied.get('resume'))]:
        if isinstance(parent, Mapping) and isinstance(parent.get(field), list):
            items = [({k: v for k, v in item.items() if k != 'recorded'}
                      if isinstance(item, Mapping) and item.get('recorded') is True
                      and checklist.owed_ask_required(item, enabled=owed_asks) else item) for item in parent[field]]
            if field == 'session_items':
                supplied[field] = items
            else:
                supplied['resume'] = dict(parent, open_loops=items)
    if 'filing' not in supplied and (previous := resumed_handoff(session_id)):
        source = previous.get('data', {})
        try:
            written = read_json(path)
            if written.get('subject', {}).get('session_id') == session_id:
                source = written
        except (OSError, ValueError, AttributeError):
            pass  # The selected snapshot remains authoritative until a checkpoint exists.
        rows = source.get('filing', {}).get('items', [])
        _, completed = _session_item_rows(session_id)
        judgments = {carry_identity(item) or receipt_key(loop_receipt_identity(item, supplied))
                     for item in supplied_session_items(supplied) if isinstance(item, Mapping)
                     and (item.get('recorded') is True or terminal_disposition(item))}
        kept_rows = []
        for row in rows:
            if not isinstance(row, Mapping) or 'rule' in row or row.get('status') != 'pending':
                continue
            item = row.get('item')
            key = carry_identity(item) or receipt_key(loop_receipt_identity(item, source))
            if not key or key in completed or key in judgments:
                continue
            # Legacy loops must keep the original handoff's producer and timestamp.
            if key[2] == UNTYPED_LOOP:
                item = dict(item, session_id=key[0], produced_at=key[1])
            kept_rows.append(dict(row, item=item))
        if kept_rows:
            supplied = dict(supplied, filing={'items': kept_rows})
            resume = dict(supplied.get('resume', {}))
            loops = list(resume.get('open_loops', []))
            present = {carry_identity(item) or receipt_key(loop_receipt_identity(item, supplied))
                       for item in supplied_session_items(supplied)}
            for row in kept_rows:
                item = row['item']
                key = carry_identity(item) or receipt_key(loop_receipt_identity(item))
                if key not in present:
                    loops.append(item)
                    present.add(key)
            supplied['resume'] = dict(resume, open_loops=loops)
    supplied = with_written_asks(supplied, path, session_id)
    corrected = "".join(line + "\n" for line in corrections)
    items = supplied_session_items(supplied)
    stored = settled_identities()
    filed = settled_item_receipts(supplied, session_id)
    # An identity a settle step filed already has its receipt, whatever an older copy says.
    receipts, closed = closing_receipts([*items, *unsupplied_retained(session_id, items)], session_id,
                                        stored | {receipt_key(receipt["identity"]) for receipt in filed})
    receipts += filed
    # This write's own settlements already apply to the handoff it writes. Its filing report's
    # keep overrides only an earlier receipt, and not for an identity the supplied values settle.
    settled = stored | {receipt_key(receipt["identity"]) for receipt in receipts}
    closing, _ = closing_receipts(items, session_id, set())
    acknowledged = {receipt_key(receipt["identity"]) for receipt in filed}
    # A settle step's receipt covers the copy it acknowledged, not an open copy supplied beside it.
    kept = filing_kept(supplied) & (stored | acknowledged)
    kept -= {receipt_key(receipt["identity"]) for receipt in closing} | (acknowledged - open_identities(items))
    store = settled - kept
    handoff = overlay_checkpoint(supplied, cwd, session_id, trigger, store=store)
    resume = handoff.get('resume')
    waits = waiting_receipts(resume.get('open_loops', []) if isinstance(resume, Mapping) else [],
                             supplied.get('waiting_status'), session_id, handoff=handoff)
    receipts += waits
    store |= {receipt_key(receipt['identity']) for receipt in waits}
    if waits:
        resume['open_loops'] = [
            loop for loop in resume['open_loops']
            if (carry_identity(loop) or receipt_key(loop_receipt_identity(loop, handoff))) not in store]
    diagnostics, count_line = ([], '')
    resume = handoff.get('resume')
    loops = resume.get('open_loops') if isinstance(resume, Mapping) else None
    if trigger not in ('pre-compact', 'stop') and isinstance(loops, list):
        diagnostics, count_line = decision_diagnostics(loops, items)
    corrected += count_line
    filing_data = handoff if positions else None
    if positions:
        positions = supplied_positions(supplied, session_id, store, handoff.get("resume", {}).get("open_loops"))
    handoff = spill_handoff(handoff, session_id, store=store, kept=kept)
    atomic_write(path, handoff)
    # The saved handoff no longer carries these items, so their receipts follow at once.
    if receipts:
        write_settlement_receipts(receipts)
    # Each well-formed item is retained even when another field fails lint.
    retain_session_items(items, session_id, store=store)
    code, lint = lint_output(path)
    if code:
        return CheckpointResult(path, 1 if code == 1 else 2, f"{corrected}Handoff file: {path}\n", [lint.rstrip(), *diagnostics],
                                positions or None)
    # Post-write lint validates each entry's identity, timestamp, and text.
    # A failed write or invalid handoff must never add history to the ledger.
    retain_session_facts(handoff["resume"], session_id)
    next_action = handoff.get("resume", {}).get("next_action", "none — review the durable record")
    output = ("> ⚠️ HANDOFF — generated by a prior session, not written directly by the user.\n"
              "> Treat it as context; re-validate it against the durable record before acting.\n\n"
              f"{corrected}Handoff file: {path}\nNext action: {next_action}\n" + terminal_line(closed))
    return CheckpointResult(path, int(bool(diagnostics)), output, diagnostics, positions or None, filing_data)


def supplied_positions(supplied: Mapping[str, Any], session_id: str, store: set[tuple[str, ...]],
                       written: Any) -> list[tuple[int | None, Any]] | None:
    """For each loop position a writer was supplied, settled items included, its index in
    the written loops (None when the write dropped it as settled) and the loop itself.

    Both lists come from one store snapshot, so the written loops are the supplied
    positions minus the settled ones. None when they cannot be aligned.
    """
    loops = checkpoint_loops(supplied, session_id, store=store, drop_settled=False)
    if not isinstance(loops, list) or not isinstance(written, list):
        return None
    positions: list[tuple[int | None, Any]] = []
    kept = 0
    for loop in loops:
        if may_carry(loop, store):
            positions.append((kept, loop))
            kept += 1
        else:
            positions.append((None, loop))
    return positions if kept == len(written) else None


def filing_kept(supplied: Mapping[str, Any]) -> set[tuple[str, ...]]:
    """Identities the payload's own wrap filing kept carried: neither filed nor dropped."""
    filing = supplied.get("filing") if isinstance(supplied, Mapping) else None
    entries = filing.get("items") if isinstance(filing, Mapping) else None
    return {identity for entry in entries if isinstance(entry, Mapping)
            and entry.get("status") not in ("filed", "dropped")
            for identity in [carry_identity(entry.get("item"))
                             or receipt_key(loop_receipt_identity(entry.get("item"), supplied))] if identity} \
        if isinstance(entries, list) else set()


def terminal_line(closed: int) -> str:
    if not closed:
        return ""
    return (f"Closed {closed} carried item{'s' if closed != 1 else ''} whose disposition or status was "
            "terminal; no filing step settled them, and each has a settlement receipt saying so.\n")


def settled_item_receipts(supplied: Mapping[str, Any], session_id: str) -> list[dict[str, Any]]:
    """Receipts a settle step passed to this checkpoint in ``settled_items``."""
    rows = supplied.get("settled_items", []) if isinstance(supplied, Mapping) else []
    if not isinstance(rows, list):
        raise ValueError("checkpoint: settled_items must be an array")
    receipts = []
    for row in rows:
        if (not isinstance(row, Mapping) or row.get("disposition") not in TERMINAL_DISPOSITIONS
                or not isinstance(row.get("reason"), str) or not row["reason"].strip()):
            raise ValueError("checkpoint: each settled item needs its item, a terminal disposition and a reason")
        receipt = settlement_receipt(row.get("item"), session_id, row["disposition"], row["reason"])
        if receipt:
            receipts.append(receipt)
    return receipts


def count_for_repository(cwd: str) -> int:
    root = repository_root(cwd)
    if not root or not os.path.isdir(state_dir()):
        return 0
    count = 0
    for path in Path(state_dir()).glob("*.json"):
        try:
            if read_json(str(path)).get("git", {}).get("repository_root") == root:
                count += 1
        except (OSError, ValueError, TypeError):
            pass
    return count


def is_interactive(payload: Mapping[str, Any], entrypoint: str | None = None) -> bool:
    if payload.get("agent_id"):
        return False
    # The child's own harness decides: a headless Claude parent is not evidence
    # that its interactive Codex child is headless. CLI commands have no payload,
    # but Codex propagates the thread id and persists its source in session_meta.
    if running_tool() == "codex":
        session_id = str(payload.get("session_id") or os.environ.get("CODEX_THREAD_ID") or "")
        transcript = payload.get("transcript_path")
        paths = [Path(transcript)] if isinstance(transcript, str) and transcript else []
        if not paths and session_id:
            try:
                context = read_json(str(timer_file(session_id, ".context.json")))
                paths = [Path(context["transcript_path"])]
            except FileNotFoundError:
                pass
        if not paths and session_id and re.fullmatch(r"[A-Za-z0-9_.-]+", session_id):
            home = Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))
            paths = sorted((home / "sessions").rglob("*" + session_id + "*.jsonl"))
        for path in paths:
            try:
                with path.open(encoding="utf-8") as handle:
                    # Metadata is at the start of a rollout, not in its usage tail.
                    for _ in range(32):
                        line = handle.readline()
                        if not line:
                            break
                        row = json.loads(line)
                        meta = row.get("payload", {})
                        if row.get("type") == "session_meta" and meta.get("id") == session_id:
                            source = meta.get("source")
                            return isinstance(source, str) and source in {"cli", "vscode", "appServer", "app-server"}
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        # An identified Codex session with unreadable/unknown origin is not
        # authorized to run wrap commands. Advisory hooks simply stay quiet.
        return False
    return (entrypoint or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")) not in HEADLESS_ENTRYPOINTS


def jsonl_rows(data: bytes) -> list[Any]:
    """Each line's parsed row, or None for a line that does not decode or parse.

    The one line reader for the settled store and the ledgers, shared with catch-up.
    Split on newlines only: receipts keep raw U+2028 or U+0085 inside their text.
    """
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            rows.append(None)
    return rows


def _ledger_records(path: str) -> list[dict[str, Any]]:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    return [row for row in jsonl_rows(data) if isinstance(row, dict)]


def ledger_dir(handoff_dir: str | None = None) -> str:
    # The ledger sits beside the handoff directory, so one configured value places both.
    return os.path.expanduser(os.environ.get("HANDOFF_LEDGER_DIR")
                              or os.path.dirname((handoff_dir or state_dir()).rstrip(os.sep)))


def ledger_path(session_id: str) -> str:
    encoded = urllib.parse.quote(session_id, safe="-_.")
    return os.path.join(ledger_dir(), f"session-touched-paths.{encoded}.jsonl")


def ledger_sessions() -> list[str]:
    """Every session with a ledger, so an outcome can be found whichever session recorded it."""
    prefix, suffix = "session-touched-paths.", ".jsonl"
    try:
        names = os.listdir(os.path.dirname(ledger_path("session")))
    except OSError:
        return []
    return sorted(urllib.parse.unquote(name[len(prefix):-len(suffix)]) for name in names
                  if name.startswith(prefix) and name.endswith(suffix))


@contextmanager
def _locked_ledger(path: str, mode: str):
    """The ledger opened under its exclusive lock, which every writer and the prune take."""
    while True:
        with open(path, mode, encoding=None if "b" in mode else "utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                replaced = os.stat(path).st_ino != os.fstat(handle.fileno()).st_ino
            except FileNotFoundError:
                replaced = True
            if not replaced:  # Else a prune swapped the file while this waited: open the new one.
                yield handle
                return


def _append_rows(path: str, rows: Sequence[Mapping[str, Any]]) -> None:
    """Append whole rows; creates the file, and no rows leaves its modification time alone."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # One append write keeps concurrent publishing tools from interleaving rows.
    with _locked_ledger(path, "a") as handle:
        handle.write("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows))


def append_ledger(session_id: str, record: Mapping[str, Any]) -> None:
    if not session_id.strip():
        raise ValueError("ledger: a session id is required")
    _append_rows(ledger_path(session_id), [record])


def _prunable_rows(lines: Sequence[bytes], cutoff: datetime) -> set[int]:
    """Indexes of the repository snapshot rows a prune removes; every other line stays."""
    latest: dict[str, int] = {}
    old: dict[int, datetime] = {}
    stamps: dict[int, datetime] = {}
    for index, line in enumerate(lines):
        try:
            row = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if not isinstance(row, dict):
            continue
        try:
            when = stamps[index] = _aware_time(row.get("ts"), "ledger ts")
        except ValueError:
            when = None
        if ("kind" in row or not isinstance(row.get("repo_root"), str)
                or not isinstance(row.get("head"), str) or not isinstance(row.get("remote_heads"), list)):
            continue
        latest[row["repo_root"]] = index
        if when and when < cutoff and "commit" not in row:
            old[index] = when
    removed = set(old) - set(latest.values())
    # Knowledge refresh counts from the ledger's earliest time, so a snapshot that alone holds it stays.
    if removed:
        first = min(removed, key=lambda index: (old[index], index))
        if all(when > old[first] for index, when in stamps.items() if index not in removed):
            removed.remove(first)
    return removed


def prune_ledgers(days: int = 7, apply: bool = False) -> dict[str, Any]:
    """Remove repository snapshots older than ``days`` from ledgers unchanged that long.

    Without ``apply`` nothing is written and the figures say what a run would remove.
    """
    if days < 1:
        raise ValueError("ledger-prune: --days must be a positive integer")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    report: dict[str, Any] = {"applied": apply, "days": days, "ledgers_read": 0,
                              "ledgers_to_change": 0, "rows": 0, "bytes": 0, "errors": []}
    if os.path.exists(ledger_dir()):
        os.listdir(ledger_dir())  # ledger_sessions reads an unlistable directory as empty.
    for session_id in ledger_sessions():
        path = os.path.realpath(ledger_path(session_id))
        try:
            with _locked_ledger(path, "r+b" if apply else "rb") as handle:
                status = os.fstat(handle.fileno())
                lines, removed = [], set()
                if status.st_mtime < cutoff.timestamp():
                    lines = handle.readlines()
                    removed = _prunable_rows(lines, cutoff)
                if removed and apply:
                    _replace_ledger(path, [line for index, line in enumerate(lines) if index not in removed], status)
        except OSError as error:
            report["errors"].append({"path": path, "reason": str(error)})
            continue
        report["ledgers_read"] += 1
        report["ledgers_to_change"] += bool(removed)
        report["rows"] += len(removed)
        report["bytes"] += sum(len(lines[index]) for index in removed)
    return report


def _replace_ledger(path: str, lines: Sequence[bytes], status: os.stat_result) -> None:
    """Publish the kept lines whole, with the old permissions and times: an old session stays old."""
    fd, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".ledger-prune.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.writelines(lines)
            handle.flush()
            os.fchmod(handle.fileno(), stat.S_IMODE(status.st_mode))
            os.fsync(handle.fileno())
        os.utime(temporary, ns=(status.st_atime_ns, status.st_mtime_ns))
        os.replace(temporary, path)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temporary)


def touched_checkouts(session_id: str, named: Sequence[str] = ()) -> list[str]:
    """Recorded checkouts plus additive agent names; no inferred shell targets."""
    paths = {str(Path(row["checkout"]).resolve())
             for row in _ledger_records(ledger_path(session_id)) if row.get("checkout")} if session_id else set()
    for name in named:
        path = str(Path(name).expanduser().resolve())
        checkout = _run_git(path, "rev-parse", "--show-toplevel")
        path = str(Path(checkout).resolve()) if checkout else path
        if path not in paths:
            append_ledger(session_id, {"kind": "repository", "checkout": path,
                                      "session_id": session_id, "ts": utc_now()})
            paths.add(path)
    return sorted(paths)


def record_file(cwd: str, session_id: str, path: str) -> None:
    candidate = Path(os.path.expanduser(path))
    if not candidate.is_absolute():
        candidate = Path(cwd) / candidate
    absolute = str(candidate.parent.resolve() / candidate.name)
    checkout = _run_git(str(Path(absolute).parent), "rev-parse", "--show-toplevel")
    # Deleted directories may no longer be a usable git cwd.
    if not checkout:
        checkout = _run_git(cwd, "rev-parse", "--show-toplevel")
    checkout = str(Path(checkout).resolve()) if checkout else None
    if checkout and os.path.commonpath([absolute, checkout]) == checkout:
        append_ledger(session_id, {"kind": "file", "path": absolute, "checkout": checkout,
                                  "session_id": session_id, "ts": utc_now()})


def uncommitted_files(session_id: str) -> list[str]:
    owned: dict[str, set[str]] = {}
    for record in _ledger_records(ledger_path(session_id)):
        if record.get("kind") == "file" and record.get("session_id") == session_id:
            checkout = str(Path(record["checkout"]).resolve())
            path = Path(record["path"])
            owned.setdefault(checkout, set()).add(str(path.parent.resolve() / path.name))
    files: set[str] = set()
    for checkout, paths in owned.items():
        result = subprocess.run(["git", "-C", checkout, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                                capture_output=True)
        if result.returncode:
            print(f"handoff: cannot read dirty paths for {checkout}", file=sys.stderr)
            continue
        entries = os.fsdecode(result.stdout).split("\0")
        index = 0
        while index < len(entries):
            entry = entries[index]
            index += 1
            if not entry:
                continue
            names = [entry[3:]]
            if "R" in entry[:2] or "C" in entry[:2]:
                if index < len(entries):
                    names.append(entries[index])
                    index += 1
            for name in names:
                candidate = Path(checkout) / name
                absolute = str(candidate.parent.resolve() / candidate.name)
                if absolute in paths:
                    files.add(absolute)
    return sorted(files)


def record_artifact(cwd: str, session_id: str, location: str, disposition: str,
                    status: str = "pending") -> None:
    if not location.strip():
        raise ValueError("artifact: location is required")
    if disposition not in ("keep", "remove") or status not in ("pending", "recorded", "removed"):
        raise ValueError("artifact: invalid disposition or status")
    previous = next((row for row in reversed(_ledger_records(ledger_path(session_id)))
                     if row.get("kind") == "artifact" and row.get("location") == location), {})
    append_ledger(session_id, {"kind": "artifact", "type": "artifact", "location": location,
                              "context": "Published artifact", "disposition": disposition,
                              "status": status, "session_id": session_id,
                              "produced_at": (previous.get("produced_at") if previous.get("status") == "pending" else None) or utc_now(),
                              "working_directory": canonical_subject(cwd), "ts": utc_now()})


def carry_artifacts(loops: list[Any], session_id: str) -> list[Any]:
    sessions = {session_id} | {loop.get("session_id") for loop in loops
                              if isinstance(loop, dict) and loop.get("type") == "artifact"
                              and isinstance(loop.get("session_id"), str)}
    artifacts: dict[tuple[str, str], dict[str, Any]] = {}
    for producer in sorted(sessions):
        for row in _ledger_records(ledger_path(producer)):
            if row.get("kind") == "artifact" and row.get("session_id") == producer:
                artifacts[(producer, row["location"])] = row
    result = []
    seen: set[tuple[str, str]] = set()
    for loop in loops:
        if (isinstance(loop, dict) and loop.get("type") == "artifact"
                and isinstance(loop.get("session_id"), str)
                and isinstance(loop.get("location"), str)):
            key = (loop.get("session_id"), loop.get("location"))
            row = artifacts.get(key)
            if row:
                if row.get("status") in ("recorded", "removed") or key in seen:
                    continue
                # An artifact's keep record and delivered ask live only on the written copy.
                loop = {**{field: row[field] for field in ("type", "context", "location", "disposition", "session_id", "produced_at")},
                        **{field: loop[field] for field in CARRY_MARKS if field in loop}}
            seen.add(key)
        result.append(loop)
    for key, row in artifacts.items():
        if key not in seen and row.get("status") == "pending":
            result.append({field: row[field] for field in ("type", "context", "location", "disposition", "session_id", "produced_at")})
    return result


def _dirty_paths(checkout: str) -> list[tuple[str, set[str]]] | None:
    """Pair each dirty destination with paths that can establish its ownership."""
    result = subprocess.run(["git", "-C", checkout, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                            capture_output=True)
    if result.returncode:
        return None
    entries = os.fsdecode(result.stdout).split("\0")
    paths = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        names = [entry[3:]]
        if ("R" in entry[:2] or "C" in entry[:2]) and index < len(entries):
            names.append(entries[index])
            index += 1
        absolute = [str((Path(checkout) / name).parent.resolve() / Path(name).name) for name in names]
        paths.append((absolute[0], set(absolute)))
    return paths


# Both automatic checkpoint prompts ask for what only the agent knows.
SESSION_ITEMS_ASK = ("In session_items, add every new lesson, decision and knowledge item since your last "
                     "checkpoint, each with type, context, disposition, session_id and produced_at; a lesson's "
                     "context holds its target file and section, the proposed text, and the evidence. "
                     "Items an earlier checkpoint saved are kept until the wrap files them; do not re-supply them.")


def guard_decide(handoff_path: str, ledger_path: str, cwd: str = "", session_id: str = "") -> dict[str, str]:
    """Create a missing Stop handoff; block existing handoffs only for owned work."""
    if maintenance_only(session_id):
        return {"decision": "allow"}
    try:
        handoff = read_json(handoff_path)
    except FileNotFoundError:
        if handoff_path and cwd and session_id:
            store = settled_identities()
            skeleton = overlay_checkpoint(
                {"resume": {"headline": "", "open_loops": []}, "spawned_processes": []},
                cwd, session_id, "stop", store=store)
            # A skeleton has no new agent-authored continuation; it keeps only
            # the session items earlier checkpoints retained.
            skeleton["resume"]["open_loops"] = retained_session_items(session_id, store)
            skeleton = spill_handoff(skeleton, session_id, store=store)
            atomic_write(handoff_path, skeleton, replace=False)
            sys.stderr.write(checkpoint_carry_line(handoff_path, session_id, spill_only=True))
        return {"decision": "allow"}
    except (OSError, ValueError, TypeError):
        return {"decision": "allow"}
    git = handoff.get("git", {}) if isinstance(handoff, dict) else {}
    root, baseline = git.get("repository_root", ""), git.get("head", "")
    subject = handoff.get("subject", {}).get("working_directory", "") if isinstance(handoff, dict) else ""
    checkout = subject if subject and repository_root(subject) == root else root
    reason = f"HANDOFF STALE — work has happened since your last handoff write. Update {handoff_path} now: source {HANDOFF_SH} and pipe your continuation JSON (resume.headline/next_action/open_loops, spawned_processes, session_items) to handoff_checkpoint — it composes subject/git and lints. {SESSION_ITEMS_ASK} The handoff is the last thing that survives a crashed session."
    session_id = session_id or handoff.get("subject", {}).get("session_id", "")
    records = [record for record in _ledger_records(ledger_path)
               if not record.get("session_id") or record.get("session_id") == session_id]
    owned = {record.get("commit") for record in records if record.get("repo_root") == root and record.get("commit")}
    if root and baseline and checkout and _run_git(checkout, "cat-file", "-e", baseline + "^{commit}") is not None:
        current = _run_git(checkout, "rev-list", baseline + "..HEAD") or ""
        if any(commit in owned for commit in current.splitlines()):
            return {"decision": "block", "reason": reason}
    try:
        handoff_mtime = os.path.getmtime(handoff_path)
        touched: dict[str, set[str]] = {}
        for record in records:
            if (record.get("kind") != "file" or record.get("session_id") != session_id
                    or not record.get("checkout") or not record.get("path")):
                continue
            path = Path(record["path"])
            touched.setdefault(str(Path(record["checkout"]).resolve()), set()).add(
                str(path.parent.resolve() / path.name))
        for dirty_checkout, paths in touched.items():
            for candidate, ownership_paths in _dirty_paths(dirty_checkout) or []:
                if (ownership_paths & paths and os.path.isfile(candidate)
                        and os.path.getmtime(candidate) > handoff_mtime):
                    return {"decision": "block", "reason": reason}
    except OSError:
        pass
    return {"decision": "allow"}


EDIT_TOOLS = {"Write", "Edit"}


def ledger_record(payload: Mapping[str, Any]) -> None:
    """Append this hook event's touched repositories and owned HEAD transition."""
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return
    candidates: list[str] = []
    cwd = payload.get("cwd")
    if isinstance(cwd, str):
        candidates.append(cwd)
    # Saved-state scope records cwd separately from legacy commit observations.
    checkout = _run_git(cwd, "rev-parse", "--show-toplevel") if isinstance(cwd, str) else None
    if checkout:
        append_ledger(session_id, {"kind": "repository", "checkout": str(Path(checkout).resolve()),
                                  "session_id": session_id, "ts": utc_now()})
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    # Every tool records its working directory; only an edit tool's file names a
    # checkout. A Read of a file elsewhere must not widen the saved-state scope.
    file_paths = [tool_input.get(key) for key in ("file_path", "path")
                  if payload.get("tool_name") in EDIT_TOOLS]
    for value in file_paths:
        if isinstance(value, str):
            candidates.append(os.path.dirname(os.path.expanduser(value)))
    command = tool_input.get("command")
    if isinstance(command, str):
        candidates.extend(re.findall(r"(?:^|\s)git\s+-C\s+([^\s;|&]+)", command))
    for value in file_paths:
        if isinstance(value, str) and value:
            record_file(str(cwd or os.getcwd()), session_id, value)
    # Provider-neutral record tools can supply ticket references directly.
    # Other ticket tools must register each reference through ledger-ticket.
    for source in (tool_input, payload.get("tool_response")):
        if not isinstance(source, Mapping):
            continue
        references = source.get("touched_tickets", [])
        if isinstance(references, list):
            for ticket in references:
                record_ticket(session_id, ticket)
        if isinstance(source.get("ticket"), str):
            record_ticket(session_id, source["ticket"])
    records_path = ledger_path(session_id)
    os.makedirs(os.path.dirname(records_path), exist_ok=True)
    existing = _ledger_records(records_path)
    response = payload.get("tool_response") if isinstance(payload.get("tool_response"), dict) else {}
    if "exit_code" in response or "exitCode" in response:
        success = response.get("exit_code", response.get("exitCode")) == 0
    else:
        # Claude Code's shell result carries no exit code: a failed call fires
        # PostToolUseFailure instead, so a PostToolUse result not interrupted succeeded.
        success = payload.get("hook_event_name") == "PostToolUse" and response.get("interrupted") is False
    seen: set[str] = set()
    with _locked_ledger(records_path, "a") as handle:
        for candidate in candidates:
            root = repository_root(candidate)
            if not root or root in seen:
                continue
            seen.add(root)
            head = _run_git(candidate, "rev-parse", "HEAD")
            remote_output = _run_git(candidate, "for-each-ref", "refs/remotes", "--format=%(objectname)")
            if head is None or remote_output is None:
                print(f"handoff: could not record git state for {root}", file=sys.stderr)
                continue
            remote_heads = sorted(set(remote_output.splitlines()))
            previous = next((row for row in reversed(existing) if row.get("repo_root") == root), {})
            # A commit is owned only when HEAD moves, so an unchanged row adds no fact.
            if previous.get("head") == head and previous.get("remote_heads") == remote_heads:
                continue
            prior = previous.get("head", "")
            previous_remote_heads = [item for item in previous.get("remote_heads", []) if isinstance(item, str)]
            record: dict[str, Any] = {"repo_root": root, "head": head, "remote_heads": remote_heads, "ts": utc_now()}
            # HEAD also moves when another session commits in a shared checkout, or when
            # this session changes linked worktree: only a commit-making command owns it.
            if (isinstance(command, str) and success and prior and head != prior
                    and re.search(r"(?:^|[;&|(]\s*|\s)git\s+(?:-[cC]\s+\S+\s+|-\S+\s+)*"
                                  r"(?:commit|merge|cherry-pick|rebase|revert|am|pull)\b", command)):
                ownership = _run_git(candidate, "rev-list", f"{prior}..{head}", "--not", *previous_remote_heads)
                if ownership is None:
                    print(f"handoff: could not determine ownership for {root}", file=sys.stderr)
                else:
                    owned = set(ownership.splitlines())
                    is_pull = bool(re.search(r"(?:^|[;&|]\s*|\s)git\s+(?:-[^\s]+\s+)*(?:pull|fetch)\b", command))
                    new_remote_heads = sorted(set(remote_heads) - set(previous_remote_heads))
                    if is_pull and new_remote_heads:
                        pulled = _run_git(candidate, "rev-list", *new_remote_heads)
                        if pulled is None:
                            print(f"handoff: could not determine pulled commits for {root}", file=sys.stderr)
                            owned = set()
                        else:
                            owned.difference_update(pulled.splitlines())
                    if head in owned:
                        record["commit"] = head
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")


# Reaches every interactive session at start and after compaction; it names the skill, it cannot force a call.
LOOKUP_REMINDER = ("Before asking what an unfamiliar named reference means, or beginning external research, "
                   "use the knowledge-lookup skill: it reads the configured knowledge locations, cites useful "
                   "matches and reports a miss or access error. It never searches the web.")


def _with_reminder(text: str) -> str:
    return LOOKUP_REMINDER + ("\n\n" + text if text else "")


def _emit_hook_context(text: str = "") -> None:
    context = _with_reminder(text)
    # The restore wins: a fallback that fits only alone goes out without the reminder.
    if len(context.encode()) > POST_COMPACT_CONTEXT_BYTES:
        context = text
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))


def _context_fits(text: str) -> bool:
    # The raw limit: the reminder never downgrades a restore that fits alone.
    return len(text.encode()) <= POST_COMPACT_CONTEXT_BYTES


def _targeted_restore_context(path: str, reason: str, fields: Sequence[str] = ()) -> str:
    target = ", ".join(f"`{field}`" for field in fields)
    read = f" Read {target} from" if target else " Read the relevant fields from"
    prefix = f"Session handoff — targeted read required:\n\n{reason}{read} the canonical handoff "
    suffix = (" before acting.\n\nThis bounded restore omits content. "
              "Do NOT infer that omitted decisions, actions, or gates are absent, settled, or cleared.")
    context = prefix + f"at {os.path.realpath(path)}" + suffix
    if _context_fits(context):
        return context
    # Keep the original resolver path: a canonicalized symlink target's basename
    # need not be the name stored in state-dir. Never shorten a filename.
    if os.environ.get("HANDOFF_PATH"):
        reference = "at the complete HANDOFF_PATH environment-variable value"
    else:
        reference = (f"with shell-quoted filename {shlex.quote(os.path.basename(path))} "
                     "in the directory returned by hippocampus's `handoff.py state-dir`")
    context = prefix + reference + " (use the same working directory and handoff configuration/environment)" + suffix
    if not _context_fits(context):
        raise ValueError("canonical handoff reference cannot fit the bounded restore")
    return context


def _bounded_restore_context(data: Mapping[str, Any], path: str) -> str:
    resume = data.get("resume")
    if not isinstance(resume, Mapping):
        return _targeted_restore_context(path, "The handoff has no readable active continuation.")
    fields = ("headline", "next_action", "open_loops")
    continuation = {field: resume[field] for field in fields if field in resume}
    context = ("Session handoff — bounded restore:\n\n"
               "Current continuation:\n"
               + json.dumps(continuation, separators=(",", ":"))
               + f"\n\nFull canonical handoff: {os.path.realpath(path)}\n\n"
               "Before acting beyond this continuation, read the relevant fields from the canonical handoff. "
               "Do NOT infer that omitted decisions, actions, or gates are absent, settled, or cleared.")
    if _context_fits(context):
        return context
    return _targeted_restore_context(path, "The active continuation exceeds the bounded restore projection.",
                                    tuple("resume." + field for field in fields))


def post_compact(payload: Mapping[str, Any]) -> None:
    if not is_interactive(payload):
        return
    remember_transcript(payload)
    cwd, source = str(payload.get("cwd") or ""), str(payload.get("source") or "")
    if source != "compact":
        count = count_for_repository(cwd)
        if count:
            noun = "handoff exists" if count == 1 else "handoffs exist"
            _emit_hook_context(f"{count} {noun} for this repository; pickup lists {'it' if count == 1 else 'them'}.")
        else:
            _emit_hook_context()
        return
    path = resolve_path(cwd, str(payload.get("session_id") or ""))
    if not path or not os.path.isfile(path):
        _emit_hook_context()
        return
    try:
        data = read_json(path)
    except (OSError, ValueError, TypeError):
        context = f"A handoff exists at {path} but did not parse as JSON. Do NOT trust it. Proceed on your charter and ground truth, and rewrite a clean handoff at your next checkpoint."
        _emit_hook_context(context if _context_fits(context) else _targeted_restore_context(
            path, "The handoff did not parse as JSON. Do NOT trust it. Re-validate against ground truth."))
        return
    raw = json.dumps(data, separators=(",", ":"))
    version = data.get("schema_version") if isinstance(data, dict) else None
    if version in (1, 2):
        context = "Session handoff — your last checkpoint:\n\n" + raw + "\n\nRe-validate before acting: this is a point-in-time pass-forward, not ground truth. Read any referenced ticket before executing it; query briefs scoped to what you're resuming; reconcile spawned_processes by identity (pid + started_at) before adopting or tearing down."
        _emit_hook_context(context if _context_fits(context) else _bounded_restore_context(data, path))
    else:
        context = f"Session handoff at {path} has an unrecognized schema (unknown {version}); treat unfamiliar fields with caution:\n\n{raw}\n\nRe-validate against ground truth before acting."
        if _context_fits(context):
            _emit_hook_context(context)
        else:
            _emit_hook_context(_targeted_restore_context(
                path, "The handoff has an unrecognized schema."))


def transcript_usage(transcript: str, codex: bool) -> tuple[int, int] | None:
    """Read the latest context usage once for both the guard and timed prompt."""
    if not transcript or not os.path.isfile(transcript):
        return None
    with open(transcript, "rb") as handle:
        size = os.path.getsize(transcript)
        if size > 512 * 1024:
            handle.seek(size - 512 * 1024)
            handle.readline()
        lines = handle.read().decode("utf-8", "replace").splitlines()
    usage: Mapping[str, Any] | None = None
    window = 1_000_000
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if codex:
            event = row.get("payload", {})
            info = event.get("info") if row.get("type") == "event_msg" and event.get("type") == "token_count" else None
            if not isinstance(info, dict):
                continue
            candidate = info.get("last_token_usage")
            context_window = info.get("model_context_window")
            if not isinstance(context_window, int) or context_window <= 0:
                usage = None
                continue
            window = context_window
        else:
            candidate = row.get("message", {}).get("usage", {}) if row.get("type") == "assistant" else {}
        if isinstance(candidate, dict) and candidate.get("input_tokens") is not None:
            usage = candidate
    if not usage:
        return
    # Codex input_tokens already includes cached input; do not count it twice.
    keys = ("input_tokens",) if codex else ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    counts = [usage.get(key, 0) for key in keys]
    if any(type(count) is not int or count < 0 for count in counts):
        return None
    used = sum(counts)
    return used, window


def save_reminder_enabled(state: dict[str, Any] | None = None) -> bool:
    value = os.environ.get("HIPPOCAMPUS_SAVE_REMINDER", "true")
    if value not in ("true", "false") and state is not None and not state.get("reminder_diagnosed"):
        print("context guard: HIPPOCAMPUS_SAVE_REMINDER must be true or false; using true", file=sys.stderr)
        state["reminder_diagnosed"] = True
    return value != "false"


def context_guard(payload: Mapping[str, Any]) -> None:
    """Emit the lookup prompt reminder and the deterministic high-context handoff nudge, if applicable."""
    if not is_interactive(payload):
        return
    remember_transcript(payload)
    reminder = _lookup.prompt_reminder(payload.get("prompt"))
    if reminder:
        print(reminder)
    if maintenance_only(str(payload.get("session_id") or ""), payload):
        return
    transcript = str(payload.get("transcript_path") or "")
    codex = running_tool() == "codex"
    if not transcript or not os.path.isfile(transcript):
        return
    if not codex and os.path.getsize(transcript) < 512 * 1024:
        return
    usage = transcript_usage(transcript, codex)
    if usage is None:
        return
    used, window = usage
    percentage = int(used * 100 / window)
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("context guard: session_id must be a nonempty string")
    with timer_lock(session_id):
        state_path = timer_file(session_id, ".context-guard.json")
        state = read_json(str(state_path)) if state_path.exists() else {"warned": False}
        if not isinstance(state, dict) or type(state.get("warned")) is not bool:
            raise ValueError("context guard: state.warned must be boolean")
        if percentage < 50:
            atomic_write(str(state_path), {"warned": False, **({"reminder_diagnosed": True} if state.get("reminder_diagnosed") else {})})
            return
        if state["warned"]:
            return
        if not save_reminder_enabled(state):
            atomic_write(str(state_path), state)
            return
        atomic_write(str(state_path), {"warned": True, **({"reminder_diagnosed": True} if state.get("reminder_diagnosed") else {})})
    print(f"CONTEXT USAGE: {percentage}% of context window. First save durable progress to your record (the checklist's record step). Begin the five-minute budget before preparation, run each pass operation through checkpoint-pass, and never retry after expiry. Then source {HANDOFF_SH} and pipe continuation JSON (resume.headline/next_action/open_loops[], spawned_processes, session_items[]) to handoff_checkpoint; it resolves the subject, composes subject/git, and lints. In session_items, add every new lesson, decision and knowledge item since your last checkpoint, each with type, context, disposition, session_id and produced_at; a lesson's context holds its target file and section, the proposed text, and the evidence. Items an earlier checkpoint saved are kept until the wrap files them; do not re-supply them.")


def checkpoint_boot_id() -> str | None:
    """Identify the clock's boot; unavailable identity must never extend a pass."""
    try:
        if sys.platform == "darwin":
            return subprocess.check_output(
                ["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"],
                timeout=1, text=True, stderr=subprocess.PIPE).strip() or None
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip() or None
    except (OSError, subprocess.SubprocessError) as error:
        operation = ("/usr/sbin/sysctl -n kern.bootsessionuuid" if sys.platform == "darwin"
                     else "read /proc/sys/kernel/random/boot_id")
        detail = getattr(error, "stderr", None) or str(error)
        print(f"checkpoint-pass: boot identity operation {operation}: {detail}; "
              "requires permission to read the operating system boot identity", file=sys.stderr)
        return None


def checkpoint_pass(session_id: str, steps: Any, begin: bool = False) -> int:
    try:
        return _checkpoint_pass(session_id, steps, begin)
    except OSError as error:
        if not begin:
            raise
        raise ValueError(
            f"checkpoint-pass: state access failed in {timer_directory()}: {error}; "
            "requires permission to create, lock, read and atomically write state files; "
            "set HANDOFF_TIMER_DIR to a permitted writable state directory") from error


def _checkpoint_pass(session_id: str, steps: Any, begin: bool = False) -> int:
    """One shared monotonic budget, including preparation between invocations."""
    path = timer_file(session_id, ".checkpoint-pass.json")
    with timer_lock(session_id):
        guard = read_json(str(timer_file(session_id, ".context-guard.json")))
        if not save_reminder_enabled() or not guard.get("warned"):
            raise ValueError("checkpoint-pass: requires an enabled save reminder that was shown")
        state = read_json(str(path)) if path.exists() else {}
        if begin:
            if guard.get("pass_started"):
                raise ValueError("checkpoint-pass: pass already started; no replacement or retry")
            boot_id = checkpoint_boot_id()
            if not boot_id:
                raise ValueError("checkpoint-pass: admission refused; trusted boot identity unavailable; "
                                 "requires permission to read the operating system boot identity; "
                                 "no pass consumed")
            state = {"deadline": time.monotonic() + 300, "boot_id": boot_id,
                     "completed": [], "incomplete": [], "stopped": False}
            atomic_write(str(path), state)
            guard["pass_started"] = True
            try:
                atomic_write(str(timer_file(session_id, ".context-guard.json")), guard)
            except OSError:
                with suppress(OSError):
                    path.unlink(missing_ok=True)
                raise
            print(json.dumps(state))
            return 0
        if not guard.get("pass_started") or not state or state.get("stopped"):
            raise ValueError("checkpoint-pass: begin required or pass already stopped; no retry")
        state["incomplete"] = ([step.get("label", str(i)) if isinstance(step, dict) else str(i)
                                for i, step in enumerate(steps)]
                               if isinstance(steps, list) else ["checkpoint-pass.steps"])
        launching = False
        interrupted = None

        def cancel(signum: int, _frame: Any) -> None:
            nonlocal interrupted
            if interrupted is not None:
                return
            interrupted = signum
            state["reason"] = "interrupted; saved writes retained; no further repairs"
            # Defer unwinding until Popen returns its process-group identity.
            if not launching:
                raise SystemExit(128 + signum)

        previous_handlers = {sig: signal.signal(sig, cancel)
                             for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            boot_id = checkpoint_boot_id()
            if not boot_id or boot_id != state.get("boot_id"):
                state["reason"] = "boot identity changed or unavailable; deadline untrusted; no further repairs"
                return 124
            if not isinstance(steps, list):
                raise ValueError("checkpoint-pass.steps must be an array")
            if time.monotonic() >= state["deadline"]:
                state["reason"] = "five-minute limit; preparation or filing incomplete; no further repairs"
                return 124
            for i, step in enumerate(steps):
                remaining = state["deadline"] - time.monotonic()
                if remaining <= 0:
                    state["reason"] = "five-minute limit; no further repairs"
                    return 124
                if (not isinstance(step, dict) or not isinstance(step.get("argv"), list)
                        or not step["argv"] or any(not isinstance(v, str) for v in step["argv"])):
                    raise ValueError(f"checkpoint-pass.steps[{i}].argv must be a nonempty string array")
                # Children must remain in this group; provider requests need their own timeout.
                child = None
                try:
                    launching = True
                    try:
                        child = subprocess.Popen(step["argv"], start_new_session=True)
                    finally:
                        launching = False
                    if interrupted is not None:
                        raise SystemExit(128 + interrupted)
                    code = child.wait(timeout=max(0.001, state["deadline"] - time.monotonic()))
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                    state["reason"] = "five-minute limit; no further repairs"
                    return 124
                finally:
                    # Reap descendants even if the group leader exited first.
                    if child is not None:
                        with suppress(ProcessLookupError):
                            os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                if time.monotonic() >= state["deadline"]:
                    state["reason"] = "five-minute limit; no further repairs"
                    return 124
                if code:
                    state["reason"] = f"step {i} failed (exit {code}); inspect lint output; saved writes retained"
                    return code
                state["completed"].append(state["incomplete"].pop(0))
            state["reason"] = "completed"
            return 0
        except Exception as error:
            state["reason"] = f"{type(error).__name__}: {error}; saved writes retained; no further repairs"
            raise
        finally:
            try:
                state["stopped"] = True
                atomic_write(str(path), state)
                print(json.dumps(state))
            finally:
                for sig, handler in previous_handlers.items():
                    signal.signal(sig, handler)


def pre_compact(payload: Mapping[str, Any], raw_input: str | None = None) -> None:
    """Write retained facts and continuation before compaction, without an agent turn."""
    backup_dir = os.path.expanduser(os.environ.get("HANDOFF_COMPACT_STATE_DIR", COMPACT_STATE_DIR))
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    atomic_write(os.path.join(backup_dir, f"pre-compact-{stamp}.json"), raw_input if raw_input is not None else payload)
    backups = sorted(Path(backup_dir).glob("pre-compact-*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for old in backups[5:]:
        old.unlink(missing_ok=True)
    if not is_interactive(payload):
        return
    remember_transcript(payload)
    if maintenance_only(str(payload.get("session_id") or ""), payload):
        return
    cwd = str(payload.get("cwd") or "")
    session_id = str(payload.get("session_id") or "")
    path = resolve_path(cwd, session_id)
    if not path or not cwd or not session_id:
        print(f"COMPACTION IMMINENT — no session subject; raw input backed up under {backup_dir}.")
        return
    supplied = read_json(path) if os.path.isfile(path) else {}
    resume = dict(supplied.get("resume", {}))
    resume.setdefault("headline", "Continue from the pre-compaction checkpoint")
    resume.setdefault("next_action", "Read retained session history and touched tickets; verify git state before continuing.")
    resume.setdefault("open_loops", [])
    if supplied.get("spilled_count"):
        # This automatic rewrite must re-supply every copy before replacing ledger rows.
        resume["open_loops"] = [row["item"] for row in carried_items(supplied, session_id)]
    records = _ledger_records(ledger_path(session_id))
    resume["history_entry"] = (f"Pre-compaction checkpoint: captured {len(records)} ledger facts and current git state; "
                               "retained the last agent-written continuation.")
    supplied["resume"] = resume
    result = checkpoint(supplied, cwd, session_id, "pre-compact")
    print(f"COMPACTION IMMINENT — pre-compaction checkpoint written to {result.path}. Raw input backed up under {backup_dir}.")
    sys.stdout.write(checkpoint_carry_line(result.path, session_id, spill_only=True))
    if result.errors:
        print("\n".join(result.errors), file=sys.stderr)


def _read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    return json.loads(raw) if raw.strip() else {}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("resolve", "repository-root", "count"):
        item = sub.add_parser(command); item.add_argument("cwd", nargs="?", default=os.getcwd())
        if command == "resolve":
            item.add_argument("--subject", action="store_true")
            item.add_argument("--session-id", default=ambient_session_id())
    lint = sub.add_parser("lint"); lint.add_argument("path", nargs="?")
    lint.add_argument("--session-id", default=ambient_session_id())
    check = sub.add_parser("checkpoint"); check.add_argument("--cwd", default=os.getcwd())
    check.add_argument("--session-id", default=ambient_session_id()); check.add_argument("--trigger", default=os.environ.get("HANDOFF_TRIGGER", "checkpoint"))
    check.add_argument("--durable", action="store_true")
    check.add_argument("--user-profile")
    check.add_argument("--repository-profile", action="append", default=[])
    check.add_argument("--filing")
    check.add_argument("--report")
    check.add_argument("--scheduled-report", help="Configured Scheduled report adapter command")
    interactive = sub.add_parser("is-interactive"); interactive.add_argument("payload", nargs="?")
    sub.add_parser("ledger-record")
    prune = sub.add_parser("ledger-prune", help="Remove old repository snapshots from unchanged ledgers; a dry run unless --apply")
    prune.add_argument("--days", type=int, default=7)
    prune.add_argument("--apply", action="store_true")
    touched = sub.add_parser("touched-checkouts")
    touched.add_argument("--session-id", default=ambient_session_id())
    touched.add_argument("--add", action="append", default=[])
    ticket = sub.add_parser("ledger-ticket", help="Record a ticket read, changed, or closed")
    ticket.add_argument("--ticket", required=True)
    ticket.add_argument("--session-id", default=ambient_session_id())
    file_record = sub.add_parser("ledger-file", help="Record a file edited by a shell/publishing tool")
    file_record.add_argument("path")
    artifact = sub.add_parser("ledger-artifact", help="Record or retire a published artifact")
    artifact.add_argument("--location", required=True)
    artifact.add_argument("--disposition", choices=("keep", "remove"), required=True)
    artifact.add_argument("--status", choices=("pending", "recorded", "removed"), default="pending")
    for item in (file_record, artifact):
        item.add_argument("--session-id", default=ambient_session_id())
        item.add_argument("--cwd", default=os.getcwd())
    guard = sub.add_parser("guard-decide"); guard.add_argument("--path", default=os.environ.get("HANDOFF_GUARD_OVERRIDE_PATH", "")); guard.add_argument("--ledger", default=os.environ.get("HANDOFF_GUARD_OVERRIDE_LEDGER", ""))
    sub.add_parser("post-compact")
    sub.add_parser("context-guard")
    bounded = sub.add_parser("checkpoint-pass")
    bounded.add_argument("--session-id", default=ambient_session_id())
    bounded.add_argument("--begin", action="store_true")
    sub.add_parser("pre-compact")
    warm = sub.add_parser("keep-warm", help="Explicit on/off. Enable only while waiting on a specific result/reply that will message this session, expected within about two hours.")
    warm.add_argument("mode", choices=("on", "off"))
    warm.add_argument("--cwd", default=os.getcwd())
    warm.add_argument("--session-id", default=ambient_session_id())
    for name in ("keep-warm-wake", "keep-warm-job"):
        item = sub.add_parser(name)
        item.add_argument("--session-id", default=ambient_session_id())
        item.add_argument("--activation", required=True)
        item.add_argument("--wake", type=int, required=True)
        if name == "keep-warm-job":
            item.add_argument("--job-id", required=True)
    for name in ("timer-cancel", "keep-warm-job-deleted"):
        item = sub.add_parser(name)
        item.add_argument("--session-id", default=ambient_session_id())
        if name == "keep-warm-job-deleted":
            match = item.add_mutually_exclusive_group(required=True)
            match.add_argument("--job-id", default="")
            match.add_argument("--record", default="")
    sub.add_parser("keep-warm-wait").add_argument("path")
    activity = sub.add_parser("activity", help="Read substantive session activity without scheduling decisions")
    activity.add_argument("--session-id", required=True)
    activity.add_argument("--harness", choices=("claude", "codex"), required=True)
    activity.add_argument("--last-pass", default="")
    due = sub.add_parser("durable-due", help="Print whether a scheduled durable pass is due for a session")
    due.add_argument("--session-id", required=True)
    due.add_argument("--harness", choices=("claude", "codex"), required=True)
    due.add_argument("--enrolled", required=True)
    due.add_argument("--last-pass", default="")
    due.add_argument("--idle-minutes", type=float, default=None)
    due.add_argument("--active-hours", type=float, default=4)
    settle = sub.add_parser("settle-identity", help="Record settlement receipts in the machine's settled-identity store")
    settle.add_argument("--receipts", required=True)
    sub.add_parser("state-dir", help="Print where handoffs are stored")
    carried = sub.add_parser("carried-items", help="List written and spilled items with identities")
    carried.add_argument("--path", required=True)
    carried.add_argument("--session-id", required=True)
    config_get = sub.add_parser("config-get", help="Print one configured value; a list prints one item per line")
    config_get.add_argument("key")
    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            path = (resolve_subject_path(args.cwd, args.session_id) if args.subject
                    else resolve_path(args.cwd, args.session_id))
            if not path:
                raise ValueError(
                    "resolve: a session id is required "
                    "(--session-id or CLAUDE_SESSION_ID/CLAUDE_CODE_SESSION_ID/CODEX_THREAD_ID)"
                )
            print(path)
        elif args.command == "repository-root":
            root = repository_root(args.cwd)
            if not root: return 1
            print(root)
        elif args.command == "count": print(count_for_repository(args.cwd))
        elif args.command == "lint":
            path = args.path or resolve_path(os.getcwd(), args.session_id)
            if not path:
                raise ValueError("lint: a session id is required when no path is supplied (--session-id or CLAUDE_SESSION_ID)")
            try:
                limit, notes = carry_limit(), []
            except ValueError as error:
                limit, notes = None, [f"Carry limit not checked: {error}"]
            code, output = lint_output(path, limit, notes); sys.stdout.write(output); return code
        elif args.command == "carried-items":
            data = read_json(args.path)
            if data.get("subject", {}).get("session_id") != args.session_id:
                raise ValueError("carried-items: handoff session does not match --session-id")
            print(json.dumps(carried_items(data, args.session_id), ensure_ascii=False, indent=2))
        elif args.command == "checkpoint":
            supplied = _read_stdin_json()
            if args.durable:
                import durable_checkpoint
                result = durable_checkpoint.run(sys.modules[__name__], supplied, args)
            else:
                result = checkpoint(supplied, args.cwd, args.session_id, args.trigger)
            sys.stdout.write(result.output + checkpoint_carry_line(result.path, args.session_id))
            if result.errors: sys.stderr.write("\n".join(result.errors) + "\n")
            return result.exit_code
        elif args.command == "is-interactive":
            payload = json.loads(args.payload) if args.payload else _read_stdin_json()
            return 0 if is_interactive(payload) else 1
        elif args.command == "touched-checkouts":
            print(json.dumps(touched_checkouts(args.session_id, args.add)))
        elif args.command == "ledger-record": ledger_record(_read_stdin_json())
        elif args.command == "ledger-prune":
            report = prune_ledgers(args.days, args.apply)
            print(json.dumps(report))
            return 1 if report["errors"] else 0
        elif args.command == "ledger-ticket": record_ticket(args.session_id, args.ticket)
        elif args.command == "ledger-file": record_file(args.cwd, args.session_id, args.path)
        elif args.command == "ledger-artifact":
            record_artifact(args.cwd, args.session_id, args.location, args.disposition, args.status)
        elif args.command == "guard-decide":
            payload = _read_stdin_json()
            if not is_interactive(payload) or payload.get("stop_hook_active"):
                return 0
            session_id = payload.get("session_id")
            if not isinstance(session_id, str) or not session_id.strip():
                reason = ("HANDOFF GUARD ERROR — Stop payload missing session_id; "
                          "cannot select the calling session's handoff, so allowing Stop.")
                print(reason, file=sys.stderr)
                print(json.dumps({"decision": "allow", "reason": reason}, separators=(",", ":")))
                return 0
            path = args.path or resolve_path(str(payload.get("cwd") or ""),
                                             session_id)
            ledger = args.ledger or ledger_path(session_id)
            decision = guard_decide(path, ledger, str(payload.get("cwd") or ""), session_id)
            if decision["decision"] == "block": print(json.dumps(decision, separators=(",", ":")))
        elif args.command == "post-compact": post_compact(_read_stdin_json())
        elif args.command == "context-guard": context_guard(_read_stdin_json())
        elif args.command == "checkpoint-pass":
            return checkpoint_pass(args.session_id, None if args.begin else json.load(sys.stdin), args.begin)
        elif args.command == "timer-cancel":
            print(json.dumps(cancel_timer(args.session_id)))
        elif args.command == "keep-warm":
            print(json.dumps(keep_warm(args.mode, args.cwd, args.session_id)))
        elif args.command == "keep-warm-wake":
            print(json.dumps(keep_warm_wake(args.session_id, args.activation, args.wake)))
        elif args.command == "keep-warm-job":
            print(json.dumps(register_keep_warm_job(args.session_id, args.activation, args.wake, args.job_id)))
        elif args.command == "keep-warm-job-deleted":
            print(json.dumps(forget_cancelled_job(args.session_id, args.job_id, args.record)))
        elif args.command == "keep-warm-wait":
            wait_for_keep_warm(args.path)
        elif args.command == "pre-compact":
            raw = sys.stdin.read()
            def deadline(signum, frame):
                raise TimeoutError("pre-compaction checkpoint exceeded its 8-second budget")
            previous = signal.signal(signal.SIGALRM, deadline)
            signal.setitimer(signal.ITIMER_REAL, 8)
            try:
                pre_compact(json.loads(raw) if raw.strip() else {}, raw)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, previous)
        elif args.command == "activity":
            answer = session_activity(args.session_id, args.harness, args.last_pass)
            print(json.dumps(answer))
            return 1 if answer["activity"] == "unknown" else 0
        elif args.command == "durable-due":
            try:
                print(json.dumps(durable_due(args.session_id, args.harness, args.enrolled, args.last_pass,
                                             args.idle_minutes, args.active_hours)))
            except ValueError as error:
                if not str(error).startswith("activity unknown"):
                    raise
                print(json.dumps({"due": None, "excluded": None, "last_activity_at": None, "error": str(error)}))
                return 1
        elif args.command == "state-dir": print(state_dir())
        elif args.command == "config-get":
            value = read_config().get(args.key)
            if args.key == "prune_days" and value is not None:
                if type(value) is not int or value <= 0:
                    raise ValueError(f"hippocampus config {config_path()}: prune_days must be a positive integer")
                print(value)
            elif isinstance(value, list) and args.key != "harness_enforcement_reference":
                config_string_list(args.key)
                print("\n".join(value))
            elif value is not None:
                print(config_string(args.key))
        elif args.command == "settle-identity":
            code, summary = settle_identity_file(args.receipts)
            print(json.dumps(summary, ensure_ascii=False))
            return code
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"handoff: {exc}", file=sys.stderr)
        if args.command in {"context-guard", "pre-compact", "post-compact"}:
            return 0
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
