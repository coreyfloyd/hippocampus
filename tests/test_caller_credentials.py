"""Caller credentials must not reach sandbox environments."""
import os
import shutil
import subprocess
import sys


def test_sandbox_excludes_caller_credentials(tmp_path):
    test_file = tmp_path / "test_sandbox.py"
    test_file.write_text('''import os
import pytest

@pytest.fixture
def sandbox():
    return dict(os.environ)

def test_environment(sandbox):
    for name in ("GH_TOKEN", "EXAMPLE_KEY", "EXAMPLE_SECRET", "EXAMPLE_PASSWORD"):
        assert name not in sandbox
    assert sandbox["SAFE_VARIABLE"] == "kept"
    os.environ["GH_TOKEN"] = "test-owned"
    assert dict(os.environ)["GH_TOKEN"] == "test-owned"
''')
    # Load the shared setup in a fresh pytest process with controlled caller values.
    from pathlib import Path
    shared_setup = Path(__file__).with_name("conftest.py")
    shutil.copy(shared_setup, tmp_path / "conftest.py")
    shutil.copytree(shared_setup.parent / "state_guard", tmp_path / "state_guard")
    env = dict(os.environ, GH_TOKEN="fake", EXAMPLE_KEY="fake", EXAMPLE_SECRET="fake",
               EXAMPLE_PASSWORD="fake", SAFE_VARIABLE="kept")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         str(test_file)],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
