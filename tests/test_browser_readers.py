"""The bundled browser readers close their own tab when the page read fails.

A fake osascript stands in for the browser: it opens a tab, reports the URL the
browser shows (a normalised form of the requested one) and fails the text read
the way Chrome does when JavaScript from Apple Events is off.
"""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHOWN_URL = "https://example.com/"

FAKE_OSASCRIPT = r"""#!/usr/bin/env bash
script="$(cat)"
case "$script" in
  *"make new"*) echo 7 ;;
  *"close "*) printf '%s\n' "$3" >> "$CLOSED_LOG"; [ "$3" = "$SHOWN_URL" ] && echo CLOSED || echo UNCERTAIN ;;
  *) printf 'FAILED\n%s\nExecuting JavaScript through AppleScript is turned off. (12)\n' "$SHOWN_URL" ;;
esac
"""


def run_reader(tmp_path, reader, *args):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake = bin_dir / "osascript"
    fake.write_text(FAKE_OSASCRIPT)
    fake.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
               SHOWN_URL=SHOWN_URL, CLOSED_LOG=str(tmp_path / "closed.log"), TMPDIR=str(tmp_path))
    return subprocess.run(["bash", str(ROOT / "scripts" / "browser" / reader), *args],
                          capture_output=True, text=True, env=env, timeout=60)


@pytest.mark.parametrize("reader", ["read-chrome.sh", "read-safari.sh"])
def test_failed_read_closes_the_owned_tab_at_its_observed_url(tmp_path, reader):
    result = run_reader(tmp_path, reader, "https://example.com")
    assert result.returncode == 1
    assert result.stdout == ""
    assert "could not read the page" in result.stderr
    assert "uncertain" not in result.stderr
    assert (tmp_path / "closed.log").read_text() == SHOWN_URL + "\n"


def test_chrome_names_the_javascript_switch(tmp_path):
    result = run_reader(tmp_path, "read-chrome.sh", "https://example.com")
    assert "View > Developer > Allow JavaScript from Apple Events" in result.stderr


@pytest.mark.parametrize("reader", ["read-chrome.sh", "read-safari.sh"])
@pytest.mark.parametrize("url", ["file:///etc/passwd", "chrome://settings", ""])
def test_non_web_urls_are_refused_before_a_window_opens(tmp_path, reader, url):
    result = run_reader(tmp_path, reader, url)
    assert result.returncode == 2
    assert not (tmp_path / "closed.log").exists()
