#!/usr/bin/env python3
"""Check the configured wiki's structure read-only and print a JSON report.

Reports links (missing, stale path, ambiguous, outside the knowledge root), names
(duplicate basenames, alias collisions, names differing only by Unicode form), orphan
articles, index completeness, the session cache against its cap, and missing or
unparseable frontmatter. It writes nothing. A run that finds no wiki article exits 1.
wiki-audit judges each finding against the wiki's own policy.
"""
import difflib
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import sys
import unicodedata
from collections import defaultdict
from urllib.parse import unquote

HERE = pathlib.Path(__file__).resolve().parent
CACHE_CAP = 500
# Per-folder index and agent-instruction files share a name by convention.
CONVENTIONAL = {"_index.md", "_master-index.md", "agents.md", "claude.md"}
WIKILINK = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
MDLINK = re.compile(r"\[[^\]\n]*\]\((<[^>\n]+>|[^)\s]+)\)")
FENCE = re.compile(r"^\s*(\x60{3,}|~{3,})")
CODE_SPAN = re.compile(r"(\x60+).*?\1")
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
KEY = re.compile(r"^[^\s:#-][^:]*:(\s|$)")


def norm(text):
    return unicodedata.normalize("NFC", text).casefold()


def stem(rel):
    return rel[:-3] if rel.lower().endswith(".md") else rel


def normalization_collisions(paths):
    """Groups of paths that are the same name in another Unicode normalization form."""
    groups = defaultdict(set)
    for path in paths:
        groups[unicodedata.normalize("NFC", path)].add(path)
    return sorted(sorted(group) for group in groups.values() if len(group) > 1)


def frontmatter(lines):
    """(fields, problem, first body line index); problem is 'missing', a reason, or None."""
    if not lines or lines[0].strip() != "---":
        return {}, "missing", 0
    end = next((i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")), None)
    if end is None:
        return {}, "no closing ---", 0
    fields, key = {}, None
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if KEY.match(line):
            key, value = (part.strip() for part in line.split(":", 1))
            fields[key] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()] \
                if value.startswith("[") and value.endswith("]") else value.strip("'\"")
        elif key and line[:1] in (" ", "\t", "-"):
            item = line.strip()
            if item.startswith("- "):
                fields[key] = (fields[key] if isinstance(fields[key], list) else []) + [item[2:].strip("'\"")]
        else:
            return fields, f"line {number} is not a key, list item or comment", end + 1
    return fields, None, end + 1


def links_in(lines):
    """(line number, target, kind, in code) for every wikilink and Markdown link."""
    fenced = False
    for number, line in enumerate(lines, start=1):
        if FENCE.match(line):
            fenced = not fenced
            yield from ((number, m[1], "wiki", True) for m in WIKILINK.finditer(line))
            continue
        spans = [m.span() for m in CODE_SPAN.finditer(line)]
        for kind, pattern in (("wiki", WIKILINK), ("markdown", MDLINK)):
            for m in pattern.finditer(line):
                target = m[1][1:-1] if kind == "markdown" and m[1][:1] == "<" else m[1]
                yield number, target, kind, fenced or any(a <= m.start() < b for a, b in spans)


class Wiki:
    def __init__(self, root):
        self.root = root
        self.files = []
        for folder, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            base = pathlib.Path(folder).relative_to(root).as_posix()
            self.files += [posixpath.join(base, n) if base != "." else n for n in sorted(names) if not n.startswith(".")]
        self.by_path, self.by_base = defaultdict(list), defaultdict(list)
        for rel in self.files:
            key = norm(stem(rel))
            self.by_path[key].append(rel)
            self.by_base[key.rsplit("/", 1)[-1]].append(rel)
        self.excluded = ["raw"] + ignored_folders(root)

    def prefer(self, candidates):
        """Drop retained sources and ignored folders, then prefer a single wiki candidate."""
        kept = [c for c in candidates if not any(c == p or c.startswith(p + "/") for p in self.excluded)] or candidates
        wiki = [c for c in kept if c.startswith("wiki/")]
        return wiki if len(kept) > 1 and len(wiki) == 1 else kept

    def resolve(self, source, target):
        """(category, candidates): resolved, stale_path, ambiguous, missing, outside_root or None (same page)."""
        target = re.split(r"[#^]", unquote(target), maxsplit=1)[0].strip()
        if not target:
            return None, []
        if target.endswith("/"):
            return "missing", []
        key = norm(stem(target)).strip("/")
        if "/" in key:
            if key in self.by_path:
                return "resolved", self.by_path[key]
            relative = posixpath.normpath(posixpath.join(posixpath.dirname(source), key))
            if relative.startswith("../") or relative == "..":
                return "outside_root", []
            if relative in self.by_path:
                return "resolved", self.by_path[relative]
            if key.startswith("../"):
                return "outside_root", []
            found = self.prefer([p for k, ps in self.by_path.items() if k.endswith("/" + key) for p in ps])
            if found:
                return ("resolved" if len(found) == 1 else "ambiguous"), found
            base = key.rsplit("/", 1)[-1]
            if base + ".md" not in CONVENTIONAL and base in self.by_base:
                return "stale_path", self.prefer(self.by_base[base])
            return "missing", []
        found = self.prefer(self.by_base.get(key, []))
        if not found:
            return "missing", []
        return ("resolved" if len(found) == 1 else "ambiguous"), found

    def near_miss(self, target):
        """Existing Markdown pages whose name is close to a missing target."""
        want = re.sub(r"[^\w]+", "-", norm(target.rsplit("/", 1)[-1].split("#")[0])).strip("-")
        pages = defaultdict(list)
        for k, ps in self.by_base.items():
            if k + ".md" not in CONVENTIONAL:
                pages[k] += [p for p in ps if p.startswith("wiki/") and p.endswith(".md")]
        pages = {k: ps for k, ps in pages.items() if ps}
        names = ([want] if want in pages else
                 [k for k in pages if len(want) >= 5 and (want in k or (k in want and len(k) >= 0.6 * len(want)))]
                 or difflib.get_close_matches(want, list(pages), n=3, cutoff=0.8))
        return sorted(p for k in names for p in pages[k])[:3]


def ignored_folders(root):
    """The editor's configured excluded folders (Obsidian app.json), when present."""
    try:
        filters = json.loads((root / ".obsidian/app.json").read_text(encoding="utf-8")).get("userIgnoreFilters", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [f.strip("/") for f in filters if isinstance(f, str) and f.strip("/") and not f.startswith("/")]


def check(root, cache_file):
    wiki = Wiki(root)
    markdown = [f for f in wiki.files if f.lower().endswith(".md")]
    wiki_md = [f for f in markdown if f.startswith("wiki/")]
    articles = [f for f in wiki_md if posixpath.basename(f).lower() not in CONVENTIONAL and f != cache_file]
    topics = sorted(p.name for p in (root / "wiki").iterdir()
                    if p.is_dir() and not p.name.startswith((".", "_"))) if (root / "wiki").is_dir() else []
    scanned = {"files": len(wiki.files), "markdown": len(markdown), "wiki_markdown": len(wiki_md),
               "articles": len(articles), "topics": len(topics), "wiki_links": 0, "links_in_code": 0}
    if not articles:
        return {"error": "scanned zero wiki articles", "knowledge_root": str(root), "scanned": scanned}

    found = {k: [] for k in ("missing", "stale_path", "ambiguous", "outside_root")}
    index_missing, targets, fields, problems = [], defaultdict(set), {}, {}
    for source in markdown:
        lines = (root / source).read_text(encoding="utf-8", errors="replace").splitlines()
        meta, problem, _ = frontmatter(lines)
        if source in articles:
            fields[source], problems[source] = meta, problem
        in_wiki = source.startswith("wiki/")
        for number, raw, kind, in_code in links_in(lines):
            if in_wiki:
                scanned["links_in_code" if in_code else "wiki_links"] += 1
            if in_code:
                continue
            target = raw.replace("\\|", "|").split("|", 1)[0].strip()
            if kind == "markdown":
                if SCHEME.match(target):
                    if in_wiki and target.lower().startswith("file:"):
                        found["outside_root"].append({"source": source, "line": number, "target": target})
                    continue
                if target.startswith("/"):
                    if in_wiki:
                        found["outside_root"].append({"source": source, "line": number, "target": target})
                    continue
                if not target.startswith("../") and "/" not in target.split("#")[0]:
                    target = posixpath.join(posixpath.dirname(source), target)
                target = target if "/" in target else "./" + target
            category, candidates = wiki.resolve(source, target)
            targets[source].update(c for c in candidates if c != source)
            if not in_wiki or category in (None, "resolved"):
                continue
            entry = {"source": source, "line": number, "target": target}
            if category == "missing":
                entry["near_miss"] = wiki.near_miss(target)
                is_index = posixpath.basename(source) in ("_index.md", "_master-index.md")
                (index_missing if is_index else found["missing"]).append(entry)
            elif category == "outside_root":
                found["outside_root"].append(entry)
            else:
                entry["resolves_to" if category == "stale_path" else "candidates"] = sorted(candidates)
                found[category].append(entry)

    inbound = {t for ts in targets.values() for t in ts}
    bases = defaultdict(list)
    for rel in wiki_md:
        if posixpath.basename(rel).lower() not in CONVENTIONAL:
            bases[norm(posixpath.basename(stem(rel)))].append(rel)
    aliases = defaultdict(set)
    for rel, meta in fields.items():
        value = meta.get("aliases", meta.get("alias", []))
        for alias in [value] if isinstance(value, str) else value:
            if alias:
                aliases[norm(alias)].add(rel)
    collisions = []
    for alias, owners in sorted(aliases.items()):
        others = sorted(f for f in wiki.by_base.get(alias, []) if f.lower().endswith(".md") and f not in owners)
        if len(owners) > 1 or others:
            collisions.append({"alias": alias, "pages": sorted(owners), "files": others})

    not_in_index = []
    for topic in topics:
        index = f"wiki/{topic}/_index.md"
        if index not in targets and not (root / index).is_file():
            continue
        listed = targets[index]
        for article in articles:
            if posixpath.dirname(article) == f"wiki/{topic}" and article not in listed:
                via = sorted(h for h in listed if h.endswith(".md") and article in targets[h])
                not_in_index.append({"article": article, "index": index, "reachable_via": via})
    master = targets["wiki/_master-index.md"]
    cache = root / cache_file
    words = len(cache.read_text(encoding="utf-8", errors="replace").split()) if cache.is_file() else 0
    for kind in found:
        found[kind].sort(key=lambda e: (e["source"], e["line"]))
    return {
        "knowledge_root": str(root),
        "scanned": scanned,
        "links": found,
        "names": {
            "duplicate_basenames": [{"name": k, "files": sorted(v)} for k, v in sorted(bases.items()) if len(v) > 1],
            "alias_collisions": collisions,
            "normalization_collisions": normalization_collisions(wiki.files),
        },
        "orphans": sorted(a for a in articles if a not in inbound),
        "index": {
            "topics_without_index": [t for t in topics if not (root / f"wiki/{t}/_index.md").is_file()],
            "topics_missing_from_master": [t for t in topics if (root / f"wiki/{t}/_index.md").is_file()
                                           and f"wiki/{t}/_index.md" not in master],
            "missing_entries": sorted(index_missing, key=lambda e: (e["source"], e["line"])),
            "not_in_index": not_in_index,
        },
        "session_cache": {"file": cache_file, "words": words, "cap": CACHE_CAP, "over_cap": words > CACHE_CAP},
        "frontmatter": {
            "missing": sorted(a for a, p in problems.items() if p == "missing"),
            "unparseable": [{"file": a, "reason": p} for a, p in sorted(problems.items()) if p and p != "missing"],
        },
    }


def main():
    spec = importlib.util.spec_from_file_location("validate_profile", HERE / "validate_profile.py")
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    root, values = validator.validate(pathlib.Path(base) / "hippocampus" / "profile.md", require_wiki=True)
    report = check(root, values.get("hot_file", "wiki/hot.md"))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if "error" in report else 0


if __name__ == "__main__":
    sys.exit(main())
