#!/usr/bin/env python3
"""The knowledge profile's Knowledge lookup section and the lookup prompt reminder.

Set-up writes the section with the user's approval; the prompt hook of both tools
reads it. The section holds the user's search additions, an optional search-tool
preference and the prompt reminder switch, which is off until set-up turns it on.
"""
from __future__ import annotations

import os
from pathlib import Path
import re

HEADING = "## Knowledge lookup"
SECTION = re.compile(r"^## Knowledge lookup[ \t]*\n.*?(?=^## |\Z)", re.M | re.S)
ENTRY = re.compile(r"^- `([^`\n]+)`(?: — (.+))?$", re.M)
TOOL = re.compile(r"^Search tool: (.+)$", re.M)
SWITCH = re.compile(r"^Prompt reminder: (on|off)[ \t]*$", re.M)
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---[ \t]*\n", re.S)
# Prompts that ask where something already is; other prompts get nothing.
LOOKUP_PROMPT = re.compile(
    r"\b(?:where(?:'s| is| are| did| do)|is there (?:already )?(?:a|an|any)|did we (?:already )?|"
    r"have we (?:already )?|do we (?:already )?have|what did we (?:decide|say|find)|"
    r"find (?:the|my|our|that) (?:note|file|reference|doc|document|report|page))\b",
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
    """Replace the one section, or append it; an empty section is removed."""
    new = section(lookup)
    if SECTION.search(text):
        return SECTION.sub(lambda _: new + ("\n" if new else ""), text, count=1).rstrip("\n") + "\n"
    return text.rstrip("\n") + "\n\n" + new if new else text


def profile_path():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "hippocampus/profile.md"


def prompt_reminder(prompt):
    """The reminder for a lookup-style prompt when set-up turned it on, else an empty string."""
    if not isinstance(prompt, str) or not LOOKUP_PROMPT.search(prompt):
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
            f"topic, that topic's indexes down to the pages (the output catalog for reports), and search only "
            f"as a fallback.")
