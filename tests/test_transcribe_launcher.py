"""The transcribe launcher resolves relative paths against the caller's directory."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parents[1] / "skills/transcribe/tools/apple-speech/run-transcribe.sh"

# Stands in for the built CLI: copies its input to --output, both resolved
# against its own working directory, as URL(fileURLWithPath:) does.
STUB_TRANSCRIBE = """#!/bin/bash
set -euo pipefail
input="$1"; shift
output=""
while [ $# -gt 0 ]; do
  if [ "$1" = "--output" ]; then output="$2"; shift; fi
  shift
done
[ -f "$input" ] || { echo "not found: $input" >&2; exit 1; }
cp "$input" "$output"
"""

# Stands in for the Swift toolchain: `swift build` writes the stub CLI into
# the --package-path directory, or the working directory without one.
STUB_SWIFT = """#!/bin/bash
set -euo pipefail
[ "$1" = "build" ] || exit 2
dir="$PWD"
while [ $# -gt 0 ]; do
  if [ "$1" = "--package-path" ]; then dir="$2"; shift; fi
  shift
done
mkdir -p "$dir/.build/release"
cp "$STUB_TRANSCRIBE" "$dir/.build/release/transcribe"
chmod +x "$dir/.build/release/transcribe"
"""


def _executable(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.fixture
def setup(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    launcher = package / "run-transcribe.sh"
    shutil.copy(LAUNCHER, launcher)
    launcher.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _executable(bin_dir / "swift", STUB_SWIFT)
    stub = _executable(tmp_path / "stub-transcribe", STUB_TRANSCRIBE)
    caller = tmp_path / "caller"
    caller.mkdir()
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", STUB_TRANSCRIBE=str(stub))

    def run(*args):
        return subprocess.run([str(launcher), *args], cwd=caller, env=env, capture_output=True, text=True)

    return package, caller, run


def _package_files(package: Path) -> set:
    return {p.relative_to(package) for p in package.rglob("*") if p.is_file() and ".build" not in p.relative_to(package).parts}


def test_relative_input_and_output_resolve_against_caller(setup):
    package, caller, run = setup
    (caller / "clip.m4a").write_text("audio bytes")
    before = _package_files(package)

    result = run("./clip.m4a", "--output", "./out.md")

    assert result.returncode == 0, result.stderr
    assert (caller / "out.md").read_text() == "audio bytes"
    assert _package_files(package) == before


def test_missing_relative_input_fails_without_output(setup):
    package, caller, run = setup

    result = run("./absent.m4a", "--output", "./out.md")

    assert result.returncode != 0
    assert "not found: ./absent.m4a" in result.stderr
    assert not (caller / "out.md").exists()
    assert not (package / "out.md").exists()
