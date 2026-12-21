#!/usr/bin/env python3
"""Validate the minimal versioned Hippocampus profile schema."""
import pathlib
import re
import sys
from urllib.parse import urlsplit

TOP_LEVEL_FIELDS = {
    "profile_version", "knowledge_root", "hot_file", "operation_log_file",
    "decision_log_file", "wiki_followup_destination", "artifact_followup_destination",
    "wiki_enabled",
    "meeting_transcript_source", "meeting_event_source", "meeting_note_path",
    "meeting_record_folder", "meeting_record_template",
    "rules", "auto_apply", "output_catalog_file", "memory_enabled",
    "research_vote_policy", "research_vote_claim_limit", "research_vote_verifier_count",
}

RULE_FIELDS = {"preset", "cross_tool_document", "development_document", "tools"}
OPTIONAL_RULE_FIELDS = {"development_root"}
RULE_TOOL_FIELDS = {"tool", "rules_target", "memory"}
RULE_TOOLS = {"claude-code", "codex"}
# The package's rules sources, used where the profile has no rules section.
DEFAULT_RULES_DOCUMENTS = {"cross_tool_document": "context/rules.md", "development_document": "context/development-rules.md"}


def fail(message):
    print(f"profile invalid: {message}", file=sys.stderr)
    raise SystemExit(1)


def research_vote_settings(values):
    """Resolve optional knowledge-profile vote settings without granting run authority."""
    policy = values.get("research_vote_policy", "on-request")
    if policy not in ("disabled", "on-request"):
        raise ValueError("research_vote_policy must be disabled or on-request")
    result = {"research_vote_policy": policy}
    for key, default in (("research_vote_claim_limit", 10), ("research_vote_verifier_count", 3)):
        value = values.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r"[0-9]+", str(value)) or int(value) < 1:
            raise ValueError(f"{key} must be a whole number of at least 1")
        result[key] = int(value)
    return result


def parse_mapping(line, label):
    if ":" not in line:
        fail(f"invalid {label} field")
    key, value = line.split(":", 1)
    return key.strip(), value.strip()


def parse_rules(lines, index):
    rules = {}
    tools = []
    current_tool = None
    while index < len(lines):
        line = lines[index]
        if line == "---" or (line and not line.startswith(" ")):
            break
        index += 1
        if not line or line.lstrip().startswith("#"):
            continue
        if line.startswith("  ") and not line.startswith("   "):
            key, value = parse_mapping(line[2:], "rules")
            if key == "tools":
                if value or key in rules:
                    fail("rules.tools must appear once without a value")
                rules[key] = tools
                current_tool = None
            elif key in (RULE_FIELDS | OPTIONAL_RULE_FIELDS) - {"tools"}:
                if key in rules or not value:
                    fail(f"rules.{key} must appear once with a value")
                rules[key] = value
                current_tool = None
            else:
                fail(f"unsupported rules field: {key}")
            continue
        if line.startswith("    - "):
            if "tools" not in rules:
                fail("rules tool rows must follow rules.tools")
            key, value = parse_mapping(line[6:], "rules tool")
            if key != "tool" or not value:
                fail("each rules tool row must start with tool")
            current_tool = {key: value}
            tools.append(current_tool)
            continue
        if line.startswith("      "):
            if current_tool is None:
                fail("rules tool fields must follow a tool row")
            key, value = parse_mapping(line[6:], "rules tool")
            if key not in RULE_TOOL_FIELDS - {"tool"} or key in current_tool or not value:
                fail(f"invalid rules tool field: {key}")
            current_tool[key] = value
            continue
        fail("invalid rules section indentation")
    return rules, index


def parse(path):
    lines = path.read_text().splitlines()
    if not lines or lines[0] != "---":
        fail("missing YAML frontmatter")
    values = {}
    index = 1
    while index < len(lines):
        line = lines[index]
        if line == "---":
            return values
        index += 1
        if not line:
            continue
        if line.startswith("#"):
            continue
        if line.startswith((" ", "\t")):  # The policy reader treats a tab as indentation too.
            fail("nested profile fields are not supported")
        key, value = parse_mapping(line, "profile")
        if key == "meeting_daily_note_path":
            fail("meeting_daily_note_path was renamed to meeting_note_path")
        if key not in TOP_LEVEL_FIELDS:
            fail(f"unsupported profile field: {key}")
        if key in values:
            fail(f"duplicate profile field: {key}")
        if key == "rules":
            if value:
                fail("rules must be a section")
            values[key], index = parse_rules(lines, index)
        else:
            values[key] = value
    fail("unterminated YAML frontmatter")


def contained(root, candidate, label, planned=frozenset()):
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        fail(f"{label} escapes knowledge_root")
    if not resolved.is_dir() and resolved not in planned:
        fail(f"{label} is not an existing directory")
    return resolved


def contained_file(root, value, label, planned=frozenset()):
    if not value:
        fail(f"missing {label}")
    candidate = pathlib.Path(value)
    if candidate.is_absolute():
        fail(f"{label} must be relative to knowledge_root")
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        fail(f"{label} escapes knowledge_root")
    if not resolved.is_file() and resolved not in planned:
        fail(f"{label} is not an existing file")
    return resolved


def meeting_settings(root, values, template_override=None):
    folder_value = values.get("meeting_record_folder", "meetings")
    folder = pathlib.Path(folder_value)
    if not folder_value or folder.is_absolute():
        raise ValueError("meeting_record_folder must be a nonempty relative path")
    folder = (root / folder).resolve()
    try:
        folder.relative_to(root)
    except ValueError:
        raise ValueError("meeting_record_folder escapes knowledge_root") from None
    if folder == root or (folder.exists() and not folder.is_dir()):
        raise ValueError("meeting_record_folder must name a record directory")
    selected = template_override if template_override is not None else values.get("meeting_record_template")
    if selected is None:
        template = pathlib.Path(__file__).resolve().parents[1] / "skills/meeting-capture/assets/meeting.md"
    else:
        if not selected:
            raise ValueError("meeting_record_template must name a Markdown file")
        template = pathlib.Path(selected).expanduser()
        if not template.is_absolute():
            template = (root / template).resolve()
            try:
                template.relative_to(root)
            except ValueError:
                raise ValueError("meeting_record_template escapes knowledge_root") from None
    try:
        content = template.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"meeting_record_template is not readable: {exc}") from exc
    if template.suffix.lower() != ".md" or not content.strip() or "```hippocampus" in content:
        raise ValueError("meeting_record_template must be nonempty Markdown without a distribution block")
    allowed = {"title", "date", "record_id", "sources", "coverage", "event_url"}
    if any(token not in allowed for token in re.findall(r"{{(.*?)}}", content)):
        raise ValueError("meeting_record_template contains an unknown placeholder")
    return folder, template, content


def validate_rules(root, rules):
    missing = RULE_FIELDS - rules.keys()
    if missing:
        fail(f"rules missing field: {sorted(missing)[0]}")
    if rules["preset"] not in {"standard", "thin"}:
        fail("rules.preset must be standard or thin")
    for key in ("cross_tool_document", "development_document"):
        value = rules[key]
        path = pathlib.Path(value)
        if path.is_absolute():
            fail(f"rules.{key} must be relative to knowledge_root")
        try:
            (root / path).resolve().relative_to(root)
        except ValueError:
            fail(f"rules.{key} escapes knowledge_root")
    if "development_root" in rules and not pathlib.Path(rules["development_root"]).is_absolute():
        fail("rules.development_root must be an absolute path")
    seen_tools = set()
    for row in rules["tools"]:
        missing = RULE_TOOL_FIELDS - row.keys()
        if missing:
            fail(f"rules tool row missing field: {sorted(missing)[0]}")
        if row["tool"] not in RULE_TOOLS:
            fail(f"unknown rules tool: {row['tool']}")
        if row["tool"] in seen_tools:
            fail(f"duplicate rules tool: {row['tool']}")
        seen_tools.add(row["tool"])
        if not row["rules_target"]:
            fail("rules_target must name a file or none")
        if row["memory"] not in {"native", "off"}:
            fail("rules memory must be native or off")


def validate(path, require_wiki=False, planned=()):
    """Validate a profile; ``planned`` names paths an approved set-up plan will create."""
    planned = frozenset(pathlib.Path(item).resolve() for item in planned)
    values = parse(pathlib.Path(path))
    try:
        research_vote_settings(values)
    except ValueError as exc:
        fail(str(exc))
    if values.get("profile_version") != "4":
        fail("profile_version must be 4")
    root_value = values.get("knowledge_root")
    if not root_value or not pathlib.Path(root_value).is_absolute():
        fail("knowledge_root must be an absolute path")
    root = pathlib.Path(root_value).resolve()
    if not root.is_dir() and root not in planned:
        fail("knowledge_root is not an existing directory")

    wiki_value = values.get("wiki_enabled")
    if wiki_value is not None and wiki_value not in ("true", "false"):
        fail("wiki_enabled must be true or false")
    wiki_enabled = wiki_value != "false"
    if values.get("auto_apply", "false") not in ("true", "false"):
        fail("auto_apply must be true or false")
    if values.get("memory_enabled", "false") not in ("true", "false"):
        fail("memory_enabled must be true or false")

    # Checks common to both wiki states run first, so a profile missing more
    # than one canonical directory or file may report a different offender
    # than a pre-#12 profile would have (message ordering only; a single
    # defect still fails with the same message either way).
    for key in ("raw", "output", "docs"):
        contained(root, root / key, key, planned)
    # A missing memory/ stops only memory_store.py, which reports it; other skills keep working.
    if values.get("memory_enabled") == "true" and (root / "memory").exists():
        contained(root, root / "memory", "memory", planned)
    for key in ("operation_log_file", "decision_log_file"):
        contained_file(root, values.get(key), key, planned)
    if not values.get("artifact_followup_destination"):
        fail("missing artifact_followup_destination")

    if "rules" in values:
        validate_rules(root, values["rules"])

    if "output_catalog_file" in values:  # Generated, so it need not exist yet.
        catalog = pathlib.Path(values["output_catalog_file"])
        if not values["output_catalog_file"] or catalog.is_absolute():
            fail("output_catalog_file must be a file path relative to knowledge_root")
        resolved = (root / catalog).resolve()
        if resolved == root or not resolved.is_relative_to(root):
            fail("output_catalog_file escapes knowledge_root")
        if catalog.suffix != ".md" or resolved == root / "wiki/_master-index.md":
            fail("output_catalog_file must be a Markdown file other than the master index")

    # Meeting adapters are optional, independent, runtime-neutral settings.
    for key in ("meeting_transcript_source", "meeting_event_source", "meeting_note_path"):
        if key in values and not values[key]:
            fail(f"{key} must name a source or be disabled")
    note = values.get("meeting_note_path", "disabled")
    if note != "disabled":
        if note.count("{date}") > 1 or "{" in note.replace("{date}", "") or "}" in note.replace("{date}", ""):
            fail("meeting_note_path accepts at most one {date} placeholder")
        if "://" in note:
            url = urlsplit(note)
            if url.scheme != "https" or url.netloc != "docs.google.com" or not re.fullmatch(r"/document/(?:u/[0-9]+/)?d/[A-Za-z0-9_-]+(?:/[^{}]*)?", url.path):
                fail("meeting_note_path URL must be an HTTPS Google Docs document link")
        else:
            candidate = pathlib.Path(note.replace("{date}", "2000-01-01")).expanduser()
            # Absolute paths explicitly select notes outside the knowledge root.
            # Relative defaults stay contained; existence is checked at capture time.
            if not candidate.is_absolute():
                try:
                    (root / candidate).resolve().relative_to(root)
                except ValueError:
                    fail("meeting_note_path escapes knowledge_root")

    try:
        meeting_settings(root, values)
    except ValueError as exc:
        fail(str(exc))

    if wiki_enabled:
        contained(root, root / "wiki", "wiki", planned)
        contained_file(root, values.get("hot_file"), "hot_file", planned)
        if not values.get("wiki_followup_destination"):
            fail("missing wiki_followup_destination")
    else:
        # Check presence, not truthiness: a wiki-only key whose value was
        # emptied (e.g. a bare `hot_file:` line left behind by an edit) is
        # still the key being present, and must still fail as a
        # contradiction rather than being silently treated as absent.
        for key in ("hot_file", "wiki_followup_destination"):
            if key in values:
                fail(f"{key} must be absent when wiki_enabled is false")
        if require_wiki:
            fail(
                "wiki is not configured; run hippocampus-set-up to enable it"
            )

    return root, values


def main():
    args = sys.argv[1:]
    require_wiki = "--require-wiki" in args
    args = [a for a in args if a != "--require-wiki"]
    if len(args) != 1:
        fail("usage: validate_profile.py PROFILE [--require-wiki]")
    root, _ = validate(args[0], require_wiki)
    print(root)


if __name__ == "__main__":
    main()
