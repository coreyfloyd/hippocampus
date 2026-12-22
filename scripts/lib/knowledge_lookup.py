#!/usr/bin/env python3
"""The knowledge profile's Knowledge lookup section and the lookup prompt reminder.

Set-up writes the section with the user's approval; the prompt hook of both tools
reads it. The section holds the user's search additions, an optional search-tool
preference and the prompt reminder switch, which is off until set-up turns it on.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re

HEADING = "## Knowledge lookup"
SECTION = re.compile(r"^## Knowledge lookup[ \t]*\n.*?(?=^## |\Z)", re.M | re.S)
ENTRY = re.compile(r"^- `([^`\n]+)`(?: — (.+))?$", re.M)
TOOL = re.compile(r"^Search tool: (.+)$", re.M)
SWITCH = re.compile(r"^Prompt reminder: (on|off)[ \t]*$", re.M)
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---[ \t]*\n", re.S)
# A lookup prompt asks where something is and names recorded knowledge (or says "already");
# "where is the bug" or "find the file that defines Foo" get nothing.
LOOKUP_ASK = re.compile(
    r"\b(?:where(?:'s| is| are| did| do)|is there|did we|have we|do we have|what did we|find (?:the|my|our|that))\b",
    re.I)
LOOKUP_SUBJECT = re.compile(
    r"\b(?:already|notes?|references?|docs?|documents?|documentation|reports?|research|decisions?|decided|"
    r"write-?ups?|wiki|articles?|summar(?:y|ies)|sources?|records?|knowledge)\b",
    re.I)


def current(text):
    """The section's additions, tool preference and prompt reminder switch."""
    sections = SECTION.findall(text or "")
    if len(sections) > 1:
        raise ValueError(f"the knowledge profile has more than one {HEADING!r} section; merge them first")
    body = sections[0] if sections else ""
    tool, switch = TOOL.search(body), SWITCH.search(body)
    return {"additions": [{"path": path, "note": note.strip() if note else None}
                          for path, note in ENTRY.findall(body)],
            "tool": tool[1].strip() if tool else None,
            "prompt_reminder": bool(switch and switch[1] == "on")}


def section(lookup):
    if not lookup["additions"] and not lookup["tool"] and not lookup["prompt_reminder"]:
        return ""
    lines = [HEADING, ""]
    if lookup["additions"]:
        lines += ["Searched after the built-in locations, in this order:", ""]
        lines += [f"- `{row['path']}`" + (f" — {row['note']}" if row["note"] else "") for row in lookup["additions"]]
        lines.append("")
    if lookup["tool"]:
        lines.append(f"Search tool: {lookup['tool']}")
    if lookup["prompt_reminder"]:
        lines.append("Prompt reminder: on")
    return "\n".join(lines).rstrip("\n") + "\n"


def replaced(text, lookup):
    return replace_section(text, SECTION, section(lookup))


def replace_section(text, pattern, new):
    """Replace the one body section ``pattern`` matches with ``new``, or append it.

    An empty ``new`` removes the section with its blank line.
    """
    match = pattern.search(text)
    if not match:
        return text.rstrip("\n") + "\n\n" + new if new else text
    before, after = text[:match.start()], text[match.end():]
    if new:
        return before + new + ("\n" + after if after else "")
    return before.rstrip("\n") + ("\n\n" + after if after else "\n")


def profile_path():
    """The knowledge profile, located by the one rule the knowledge engine uses."""
    spec = importlib.util.spec_from_file_location("knowledge", Path(__file__).with_name("knowledge.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.profile_path(None)


def prompt_reminder(prompt):
    """The reminder for a lookup-style prompt when set-up turned it on, else an empty string."""
    if not isinstance(prompt, str) or not (LOOKUP_ASK.search(prompt) and LOOKUP_SUBJECT.search(prompt)):
        return ""
    try:
        text = profile_path().read_text(encoding="utf-8")
        if not current(text)["prompt_reminder"]:
            return ""
    except (OSError, UnicodeDecodeError, ValueError):
        return ""
    head = FRONTMATTER.match(text)
    fields = dict(re.findall(r"^([a-z_]+):[ \t]*(.*?)[ \t]*$", head[1], re.M)) if head else {}
    root = fields.get("knowledge_root", "").strip("\"'")
    if not root:
        return ""
    cache = Path(root) / (fields.get("hot_file", "").strip("\"'") or "wiki/hot.md")
    return (f"This prompt looks for something already recorded. Before asking the user or searching the web, "
            f"use the knowledge-lookup skill: read the session cache at {cache}, then the master index to pick a "
            f"domain, that domain's _index.md down to the pages (the output catalog for reports), and search "
            f"only as a fallback.")
