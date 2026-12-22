#!/usr/bin/env python3
"""Absorb's closing step: the optional close_source binding confirms each source."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / 'skills/absorb/scripts/distribution.py'
sys.path.insert(0, str(REPO / 'scripts/lib'))
import checklist  # noqa: E402

BINDING = '''import json, pathlib, sys
log, plan = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
request = json.load(sys.stdin)
with log.open('a') as stream:
    stream.write(json.dumps(request) + '\\n')
script = json.loads(plan.read_text()) if plan.exists() else {}
queue = script.get(request['source']['id'], [])
mode = queue.pop(0) if queue else 'closed'
plan.write_text(json.dumps(script))
if mode == 'closed':
    print(json.dumps({'status': 'closed', 'receipt': {'identity': request['idempotency_key'], 'task': 'done'}}))
elif mode == 'failed':
    print(json.dumps({'status': 'failed', 'error': 'owner refused'}))
else:
    print('not json')
'''


class AbsorbClosure(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for folder in ('raw/inbox', 'raw/research', 'output', 'docs', 'config'):
            (self.root / folder).mkdir(parents=True)
        for name in ('log.md', 'DECISIONS.md'):
            (self.root / 'docs' / name).touch()
        self.profile = self.root / 'profile.md'
        self.profile.write_text(f'---\nprofile_version: 4\nknowledge_root: {self.root}\nwiki_enabled: false\noperation_log_file: docs/log.md\ndecision_log_file: docs/DECISIONS.md\nartifact_followup_destination: Test workflow\n---\n')
        (self.root / 'raw/inbox/a.md').write_text('Source A.\n')
        (self.root / 'raw/inbox/b.md').write_text('Source B.\n')
        spec = importlib.util.spec_from_file_location('distribution', HELPER)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.log = self.root / 'calls.jsonl'
        self.plan = self.root / 'binding-plan.json'
        adapter = self.root / 'close-binding.py'
        adapter.write_text(BINDING)
        self.binding = {'command': [sys.executable, str(adapter), str(self.log), str(self.plan)]}

    def record(self, row_state='complete'):
        record = self.mod.capture(self.profile, 'meeting-1', '2026-12-21', 'Closure review', [
            dict(id='src-a', path='raw/inbox/a.md', primary=True, coverage='complete'),
            dict(id='src-b', path='raw/inbox/b.md', primary=True, coverage='complete')])
        row = dict(id='A1', decision='D1', kind='action', evidence=['src-a', 'src-b'], target='Test workflow',
                   change='Follow up', owner='requester', authorization='approved', preconditions=[])
        self.mod.set_plan(record, ['D1'], [row])
        if row_state == 'complete':
            self.mod.execute(self.profile, record, {'action': lambda request: dict(
                confirmed=True, receipt='task-1', target='Test workflow')})
            self.mod.finalize(self.root, record, [])
        return record

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def script(self, **queues):
        self.plan.write_text(json.dumps(queues))

    def key(self, source):
        return self.mod.digest(['meeting-1', source])

    def run_cli(self, record, *extra, profile=None):
        env = {k: v for k, v in os.environ.items() if k not in {'CHECKLIST_USER_PROFILE', 'PYTHONPATH'}}
        env['XDG_CONFIG_HOME'] = str(self.root / 'config')
        if profile is not None:
            env['CHECKLIST_USER_PROFILE'] = str(profile)
        return subprocess.run([sys.executable, str(HELPER), '--profile', str(self.profile), 'close', str(record), *extra],
                              capture_output=True, text=True, env=env)

    def test_unconfigured_binding_skips_and_keeps_record_bytes(self):
        record = self.record()
        before = record.read_bytes()
        result = self.run_cli(record)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'skipped')
        self.assertIn('close_source', json.loads(result.stdout)['reason'])
        self.assertEqual(record.read_bytes(), before)
        self.assertEqual(self.mod.read_record(record)['status'], 'absorbed')

    def test_every_source_confirmed_closes_the_record(self):
        record = self.record()
        report = self.mod.close(self.profile, record, self.binding)
        self.assertEqual(report['status'], 'closed')
        self.assertEqual([c['source']['id'] for c in self.calls()], ['src-a', 'src-b'])
        self.assertEqual([c['idempotency_key'] for c in self.calls()], [self.key('src-a'), self.key('src-b')])
        state = self.mod.read_record(record)
        self.assertEqual(state['status'], 'closed')
        for source in state['sources']:
            self.assertEqual(source['closure']['identity'], self.key(source['id']))
            self.assertIsNone(source.get('closure_inflight'))

    def test_cli_with_user_binding_reports_closed(self):
        record = self.record()
        user = self.root / 'config/checklist-profile.json'
        user.write_text(json.dumps({'name': 'user', 'close_source': self.binding}))
        result = self.run_cli(record, profile=user)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'closed')

    def test_partial_failure_then_retry_calls_only_unconfirmed_sources(self):
        record = self.record()
        self.script(**{'src-b': ['failed']})
        first = self.mod.close(self.profile, record, self.binding)
        self.assertEqual(first['status'], 'pending')
        self.assertEqual([p['id'] for p in first['pending']], ['src-b'])
        self.assertNotEqual(self.mod.read_record(record)['status'], 'closed')
        second = self.mod.close(self.profile, record, self.binding)
        self.assertEqual(second['status'], 'closed')
        ids = [c['source']['id'] for c in self.calls()]
        self.assertEqual(ids.count('src-a'), 1)
        self.assertEqual(ids.count('src-b'), 2)
        self.assertEqual(self.mod.read_record(record)['status'], 'closed')

    def test_cli_pending_exits_nonzero_and_names_the_source(self):
        record = self.record()
        self.script(**{'src-b': ['failed']})
        user = self.root / 'config/checklist-profile.json'
        user.write_text(json.dumps({'name': 'user', 'close_source': self.binding}))
        result = self.run_cli(record, profile=user)
        self.assertEqual(result.returncode, 1)
        self.assertEqual([p['id'] for p in json.loads(result.stdout)['pending']], ['src-b'])

    def test_uncertain_result_blocks_a_blind_retry_until_reconciled(self):
        record = self.record()
        self.script(**{'src-b': ['malformed']})
        self.mod.close(self.profile, record, self.binding)
        state = self.mod.read_record(record)
        source_b = next(s for s in state['sources'] if s['id'] == 'src-b')
        self.assertEqual(source_b['closure_inflight'], self.key('src-b'))
        second = self.mod.close(self.profile, record, self.binding)
        self.assertEqual([c['source']['id'] for c in self.calls()].count('src-b'), 1)
        self.assertIn('reconcile first', second['pending'][0]['reason'])
        with self.assertRaises(ValueError):
            self.mod.reconcile_closure(record, 'src-b', {'absent': True})
        self.mod.reconcile_closure(record, 'src-b', {'absent': True, 'checked': 'task search read-back'})
        third = self.mod.close(self.profile, record, self.binding)
        self.assertEqual(third['status'], 'closed')
        self.assertEqual([c['source']['id'] for c in self.calls()].count('src-b'), 2)

    def test_reconciled_receipt_completes_without_another_call(self):
        record = self.record()
        self.script(**{'src-b': ['malformed']})
        self.mod.close(self.profile, record, self.binding)
        with self.assertRaises(ValueError):
            self.mod.reconcile_closure(record, 'src-b', {'status': 'closed', 'receipt': {'identity': 'other'}})
        self.mod.reconcile_closure(record, 'src-b', {'status': 'closed', 'receipt': {'identity': self.key('src-b')}})
        self.assertEqual(self.mod.close(self.profile, record, self.binding)['status'], 'closed')
        self.assertEqual([c['source']['id'] for c in self.calls()].count('src-b'), 1)

    def test_identity_survives_source_retention(self):
        record = self.record()
        self.mod.file_source(self.root, record, self.root / 'raw/inbox/a.md', 'raw/archive', [])
        self.mod.close(self.profile, record, self.binding)
        request = next(c for c in self.calls() if c['source']['id'] == 'src-a')
        self.assertEqual(request['source']['path'], 'raw/archive/a.md')
        self.assertEqual(request['idempotency_key'], self.key('src-a'))
        self.assertEqual(request['record_id'], 'meeting-1')

    def test_close_before_terminal_is_refused_without_calls(self):
        record = self.record(row_state='pending')
        with self.assertRaises(ValueError):
            self.mod.close(self.profile, record, self.binding)
        self.assertEqual(self.calls(), [])

    def test_research_close_marks_frontmatter_done(self):
        research = self.root / 'output/research.md'
        research.write_text('# Research\n')
        self.mod.initialize_research(research, [dict(id='src-a', path='raw/inbox/a.md', primary=True, coverage='complete')])
        self.mod.set_plan(research, [], [])
        archived = self.mod.finalize(self.root, research, [])
        self.assertEqual(self.mod.close(self.profile, archived, self.binding)['status'], 'closed')
        self.assertIn('\nstatus: closed\n', archived.read_text())
        self.assertEqual(self.mod.read_record(archived)['status'], 'closed')


class CloseSourceProfile(unittest.TestCase):
    def test_user_binding_validation(self):
        checklist.compose([{'name': 'user', 'close_source': {'command': ['closer', 'run']}}])
        checklist.compose([{'name': 'user', 'close_source': {'command': 'closer run'}}])
        for bad in ({}, {'command': ''}, {'command': []}, {'command': 'x', 'extra': 1}, 'closer'):
            with self.assertRaisesRegex(ValueError, 'close_source'):
                checklist.compose([{'name': 'user', 'close_source': bad}])

    def test_repository_profile_cannot_bind_close_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary) / 'repository.json'
            repository.write_text(json.dumps({'name': 'repo', 'close_source': {'command': 'closer'}}))
            with self.assertRaisesRegex(ValueError, 'close_source'):
                checklist.load_profiles(None, [repository])


if __name__ == '__main__':
    unittest.main()
