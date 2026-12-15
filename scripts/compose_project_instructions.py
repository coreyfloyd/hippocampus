#!/usr/bin/env python3
"""Generate repository AGENTS.md from its CLAUDE.md (stdlib only).

The output is the generated-file header, CLAUDE.md without its `@AGENTS.md` import
line (and the one blank line after it), and then, byte for byte, everything from the
rules block's start marker to the end of the committed AGENTS.md, preceded by one
blank line. The rules block is delivered by the rules sync job's pull requests;
this generator keeps it and the text after it exactly as committed and never
composes one. Rules markers that are not one complete block (one start, then one
end with the same hash), or an output at Codex's per-file read limit, leave the file
untouched with a warning.

    compose_project_instructions.py DIR            write DIR/AGENTS.md when it differs
    compose_project_instructions.py DIR --check    exit 1 when DIR/AGENTS.md differs
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path

HEADER = (b'<!-- The project part is GENERATED from CLAUDE.md by install.sh: edit CLAUDE.md, '
          b'then run install.sh. The rules block is delivered by the rules sync\'s pull '
          b'requests: never edit it by hand. -->\n\n')
IMPORT_LINE = b'@AGENTS.md\n'
START = b'<!-- hippocampus-rules:block:start '
END = b'<!-- hippocampus-rules:block:end '
CODEX_READ_LIMIT = 32768  # Codex silently ignores an AGENTS.md past this byte.


def project_part(claude: bytes) -> bytes:
    """CLAUDE.md without the `@AGENTS.md` import line and the blank line after it."""
    lines = claude.splitlines(keepends=True)
    kept = []
    skip_blank = False
    for line in lines:
        if line == IMPORT_LINE:
            skip_blank = True
            continue
        if skip_blank and line == b'\n':
            skip_blank = False
            continue
        skip_blank = False
        kept.append(line)
    body = b''.join(kept)
    return body if body.endswith(b'\n') or not body else body + b'\n'


def block_tail(existing: bytes | None) -> tuple[str, bytes]:
    """Return ('none'|'complete'|'incomplete', bytes from the start marker to EOF).

    Complete means exactly one start marker, then exactly one end marker carrying
    the same hash; any other arrangement of markers is incomplete.
    """
    if not existing:
        return 'none', b''
    starts: list[tuple[int, bytes]] = []
    ends: list[tuple[int, bytes]] = []
    offset = 0
    for line in existing.splitlines(keepends=True):
        if line.startswith(START):
            starts.append((offset, line[len(START):].strip()))
        elif line.startswith(END):
            ends.append((offset, line[len(END):].strip()))
        offset += len(line)
    if not starts and not ends:
        return 'none', b''
    if len(starts) == 1 and len(ends) == 1:
        (start, start_hash), (end, end_hash) = starts[0], ends[0]
        if start < end and start_hash == end_hash:
            return 'complete', existing[start:]
    return 'incomplete', b''


def generate(claude: bytes, existing: bytes | None) -> bytes | None:
    """The new AGENTS.md bytes, or None when the committed block is incomplete."""
    state, tail = block_tail(existing)
    if state == 'incomplete':
        return None
    out = HEADER + project_part(claude)
    if state == 'complete':
        out += b'\n' + tail
    return out


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != '--check']
    check = '--check' in argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    root = Path(args[0])
    claude_path, target = root / 'CLAUDE.md', root / 'AGENTS.md'
    if not claude_path.is_file():
        return 0
    existing = target.read_bytes() if target.is_file() else None
    desired = generate(claude_path.read_bytes(), existing)
    if desired is None:
        print('  WARN  repo AGENTS.md has rules block markers but no complete block; left unchanged')
        return 1 if check else 0
    if len(desired) >= CODEX_READ_LIMIT:
        print(f'  WARN  repo AGENTS.md would be {len(desired)} bytes, at or past the '
              f'{CODEX_READ_LIMIT}-byte Codex read limit; left unchanged')
        return 1 if check else 0
    if existing == desired:
        if not check:
            print('  skip  repo AGENTS.md (up to date)')
        return 0
    if check:
        return 1
    handle, temporary = tempfile.mkstemp(dir=str(root), prefix='.AGENTS.md.')
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(desired)
        os.chmod(temporary, stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
    print('  gen   repo AGENTS.md (repo contracts only) — commit it')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
