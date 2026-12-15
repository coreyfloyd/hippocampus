"""Project instruction composition preserves committed rule blocks."""
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/compose_project_instructions.py'


def test_project_body_and_committed_tail_are_preserved(tmp_path):
    (tmp_path / 'CLAUDE.md').write_text('@AGENTS.md\n\nProject contract.\n@another-source.md\n')
    tail = '<!-- hippocampus-rules:block:start abc -->\nRules.\n<!-- hippocampus-rules:block:end abc -->\nTail.\n'
    (tmp_path / 'AGENTS.md').write_text('Old project.\n' + tail)
    result = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    generated = (tmp_path / 'AGENTS.md').read_text()
    assert 'Project contract.\n@another-source.md\n' in generated
    assert '@AGENTS.md' not in generated
    assert generated.endswith(tail)
    assert subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), '--check']).returncode == 0


def test_incomplete_block_refuses_drift_without_rewriting(tmp_path):
    (tmp_path / 'CLAUDE.md').write_text('New project.\n')
    original = '<!-- hippocampus-rules:block:start abc -->\nUnfinished.\n'
    (tmp_path / 'AGENTS.md').write_text(original)
    result = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), '--check'], capture_output=True, text=True)
    assert result.returncode == 1
    assert (tmp_path / 'AGENTS.md').read_text() == original
