"""Each test removes its temporary files as it finishes, and checkout copies hold only the clone's files (issue 596)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

PROBE = '''from pathlib import Path

ROOT = Path(SOURCE)
RECORD = Path(RECORD_PATH)


def build(tmp_path, checkout_copy):
    (tmp_path / 'blob').write_bytes(b'0' * 1_000_000)
    checkout_copy(tmp_path / 'checkout', source=ROOT)
    with RECORD.open('a') as record:
        record.write(str(tmp_path) + '\\n')


def test_1_passes(tmp_path, checkout_copy):
    build(tmp_path, checkout_copy)


def test_2_fails(tmp_path, checkout_copy):
    build(tmp_path, checkout_copy)
    assert False, 'deliberate failure'


def test_3_finds_neither_folder():
    recorded = RECORD.read_text().split()
    assert len(recorded) == 2
    assert [path for path in recorded if Path(path).exists()] == []
'''


def test_nested_run_removes_each_tests_files_pass_or_fail(tmp_path):
    probe = tmp_path / 'probe'
    probe.mkdir()
    (probe / 'conftest.py').write_text((ROOT / 'tests/conftest.py').read_text())
    shutil.copytree(ROOT / 'tests/state_guard', probe / 'state_guard', ignore=shutil.ignore_patterns('__pycache__'))
    record = tmp_path / 'record.txt'
    (probe / 'test_probe.py').write_text(
        PROBE.replace('SOURCE', repr(str(ROOT))).replace('RECORD_PATH', repr(str(record))))
    basetemp = tmp_path / 'nested-temp'
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:randomly', '-p', 'no:cacheprovider',
                             str(probe), '--basetemp', str(basetemp)],
                            env=dict(os.environ), capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    assert '1 failed, 2 passed' in output, output
    assert 'deliberate failure' in output, output
    assert list(basetemp.iterdir()) == [], output


def test_checkout_copy_skips_ignored_output_nested_repositories_and_an_inner_temporary_root(tmp_path, checkout_copy):
    source = tmp_path / 'repository'
    for name, text in (('a.txt', 'a'), ('scripts/x.py', 'x'), ('.gitignore', '.worktrees/\ndist/\n'),
                       ('.worktrees/w/big', 'big'), ('dist/out', 'out'), ('pt-temp/popen-gw1/leftover', 'old'),
                       ('scratch-clone/file', 'nested')):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_text(text)
    subprocess.run(['git', 'init', '-q', str(source)], check=True)
    subprocess.run(['git', 'init', '-q', str(source / 'scratch-clone')], check=True)
    subprocess.run(['git', '-C', str(source), 'add', 'a.txt', 'scripts/x.py', '.gitignore'], check=True)
    destination = source / 'pt-temp/popen-gw0/test1/copy'
    checkout_copy(destination, source=source, temporary_root=source / 'pt-temp/popen-gw0')
    copied = sorted(str(path.relative_to(destination)) for path in destination.rglob('*') if path.is_file())
    assert copied == ['.gitignore', 'a.txt', 'scripts/x.py']
