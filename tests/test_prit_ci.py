"""Exercise the merge path with local Git and JSON-shaped fake REST responses."""
import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/prit-04-merge.sh'
FAKE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
d = Path(os.environ['FAKE_GH_DIR'])
args = sys.argv[1:]
with (d / 'calls').open('a') as f: f.write(json.dumps(args) + '\\n')
path = args[1]
jq = args[args.index('--jq') + 1] if '--jq' in args else ''
if (d / 'fail').exists() and (d / 'fail').read_text() in path: sys.exit(1)
if path == 'repos/{owner}/{repo}' and jq: print('main')
elif '-X' in args and args[args.index('-X') + 1] == 'PUT':
    (d / 'merged').write_text('true')
    print('merged')
elif '/pulls?head=' in path: print('7')
elif '/check-runs?' in path: print((d / 'checks').read_text())
elif path.endswith('/status'): print((d / 'status').read_text())
elif path.endswith('/pulls/7') and jq:
    if jq == '.head.sha': print(json.loads((d / 'pr.json').read_text())['head']['sha'])
    elif 'mergeable_state' in jq: print((d / 'mergeable').read_text())
    elif jq == '.merged': print('true' if (d / 'merged').exists() else 'false')
    else: sys.exit(2)
else:
    if path == 'repos/{owner}/{repo}': key = 'repo'
    elif '/branches/' in path: key = 'base'
    elif path.endswith('/pulls/7'): key = 'pr'
    elif '/actions/workflows/context.yml/runs?' in path: key = 'runs'
    elif '/actions/runs/' in path and '/jobs?' in path:
        attempt = path.split('/attempts/')[1].split('/')[0]
        key = 'jobs-' + attempt
    else: sys.exit(2)
    if key == 'base' and (d / 'base-later.json').exists():
        if (d / 'base-seen').exists(): key = 'base-later'
        else: (d / 'base-seen').touch()
    if key == 'runs' and (d / 'runs-later.json').exists():
        if (d / 'runs-seen').exists(): key = 'runs-later'
        else: (d / 'runs-seen').touch()
    try: print((d / (key + '.json')).read_text())
    except OSError: sys.exit(1)
'''


class MergeEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.state = self.root / 'state'
        self.state.mkdir()
        bindir = self.root / 'bin'
        bindir.mkdir()
        gh = bindir / 'gh'
        gh.write_text(FAKE)
        gh.chmod(0o755)
        self.env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ['PATH'],
                        FAKE_GH_DIR=str(self.state), PRIT_CHECK_WAIT='0', PRIT_MERGE_WAIT='0',
                        GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null',
                        GIT_AUTHOR_NAME='test', GIT_AUTHOR_EMAIL='test@example.invalid',
                        GIT_COMMITTER_NAME='test', GIT_COMMITTER_EMAIL='test@example.invalid')
        self.git('init', '-b', 'main')
        self.git('commit', '--allow-empty', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('checkout', '-b', 'feature/x')
        self.git('commit', '--allow-empty', '-m', 'head')
        self.sha = self.git('rev-parse', 'HEAD')
        repo = {'full_name': 'owner/repo', 'default_branch': 'main'}
        pr = {'number': 7, 'state': 'open', 'created_at': '2026-01-01T00:00:00Z',
              'head': {'sha': self.sha, 'ref': 'feature/x', 'repo': repo},
              'base': {'sha': self.base, 'ref': 'main', 'repo': repo}}
        run = {'id': 42, 'run_number': 3, 'run_attempt': 1, 'event': 'pull_request',
               'path': '.github/workflows/context.yml', 'head_sha': self.sha,
               'head_branch': 'feature/x', 'head_repository': repo, 'pull_requests': [],
               'created_at': '2026-01-02T00:00:00Z', 'status': 'completed', 'conclusion': 'success'}
        jobs = [{'name': name, 'run_id': 42, 'head_sha': self.sha, 'status': 'completed',
                 'conclusion': 'success'} for name in ('controls', 'check', 'runner-tests')]
        for name, value in [('repo', repo), ('pr', pr), ('base', {'commit': {'sha': self.base}}),
                            ('runs', [{'workflow_runs': [run]}]), ('jobs-1', [{'jobs': jobs}])]:
            self.write(name, value)
        for name, value in [('checks', 'pass'), ('status', 'success'), ('mergeable', 'clean')]:
            (self.state / name).write_text(value)

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.repo, env=self.env, check=True,
                              text=True, capture_output=True).stdout.strip()

    def read(self, name):
        return json.loads((self.state / (name + '.json')).read_text())

    def write(self, name, value):
        (self.state / (name + '.json')).write_text(json.dumps(value))

    def run_merge(self):
        return subprocess.run(['bash', str(SCRIPT)], cwd=self.repo, env=self.env,
                              text=True, capture_output=True)

    def calls(self):
        path = self.state / 'calls'
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def refused(self):
        result = self.run_merge()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(any('PUT' in call for call in self.calls()))

    def test_green_squash_uses_exact_head(self):
        result = self.run_merge()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls()
        merge = [call for call in calls if 'PUT' in call]
        self.assertEqual(len(merge), 1)
        self.assertIn('sha=' + self.sha, merge[0])
        self.assertIn('merge_method=squash', merge[0])
        self.assertTrue(any('/attempts/1/jobs?' in call[1] for call in calls))
        self.assertTrue(any('branch=feature%2Fx' in call[1] for call in calls))

    def test_rejects_bad_evidence(self):
        cases = [
            ('runs', lambda d: d[0]['workflow_runs'].clear()),
            ('runs', lambda d: d[0]['workflow_runs'][0].update(head_sha='0' * 40)),
            ('runs', lambda d: d[0]['workflow_runs'][0].update(path='.github/workflows/other.yml')),
            ('runs', lambda d: d[0]['workflow_runs'][0].update(head_branch='other')),
            ('runs', lambda d: d[0]['workflow_runs'][0].update(conclusion='failure')),
            ('runs', lambda d: d[0]['workflow_runs'][0].update(status='in_progress')),
            ('runs', lambda d: d[0]['workflow_runs'].append(dict(d[0]['workflow_runs'][0], run_number=4, head_sha='0' * 40))),
            ('pr', lambda d: d['base'].update(ref='other')),
            ('pr', lambda d: d['head']['repo'].update(full_name='other/repo')),
        ]
        for job in ('controls', 'check', 'runner-tests'):
            cases.append(('jobs-1', lambda d, job=job: d[0].update(jobs=[j for j in d[0]['jobs'] if j['name'] != job])))
            for conclusion in ('skipped', 'neutral', 'cancelled', 'failure'):
                cases.append(('jobs-1', lambda d, job=job, c=conclusion: next(j for j in d[0]['jobs'] if j['name'] == job).update(conclusion=c)))
        cases += [('jobs-1', lambda d: d[0]['jobs'][0].update(head_sha='0' * 40)),
                  ('jobs-1', lambda d: d[0]['jobs'][0].update(status='in_progress')),
                  ('jobs-1', lambda d: d[0]['jobs'].append(copy.deepcopy(d[0]['jobs'][0])))]
        for name, mutate in cases:
            with self.subTest(name=name, mutate=mutate):
                original = self.read(name)
                modified = copy.deepcopy(original)
                mutate(modified)
                self.write(name, modified)
                self.refused()
                self.write(name, original)

    def test_latest_attempt_cannot_use_old_jobs(self):
        runs = self.read('runs')
        runs[0]['workflow_runs'][0]['run_attempt'] = 2
        self.write('runs', runs)
        self.write('jobs-2', [{'jobs': []}])
        self.refused()
        self.assertTrue(any('/attempts/2/jobs?' in call[1] for call in self.calls()))

    def test_new_attempt_during_verification_blocks(self):
        runs = self.read('runs')
        runs[0]['workflow_runs'][0]['run_attempt'] = 2
        self.write('runs-later', runs)
        self.refused()

    def test_populated_association(self):
        pr = self.read('pr')
        runs = self.read('runs')
        runs[0]['workflow_runs'][0]['pull_requests'] = [{'number': 7, 'head': pr['head'], 'base': pr['base']}]
        self.write('runs', runs)
        result = self.run_merge()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_api_and_malformed_data_block(self):
        (self.state / 'fail').write_text('/actions/workflows/')
        self.refused()
        (self.state / 'fail').unlink()
        (self.state / 'runs.json').write_text('{')
        self.refused()

    def test_base_must_be_ancestor(self):
        self.git('checkout', 'main')
        self.git('commit', '--allow-empty', '-m', 'new base')
        base = self.git('rev-parse', 'HEAD')
        self.git('checkout', 'feature/x')
        pr = self.read('pr')
        pr['base']['sha'] = base
        self.write('pr', pr)
        self.write('base', {'commit': {'sha': base}})
        self.refused()

    def test_base_change_during_verification_blocks(self):
        self.write('base-later', {'commit': {'sha': '1' * 40}})
        self.refused()

    def test_wrong_populated_association_blocks(self):
        pr = self.read('pr')
        runs = self.read('runs')
        association = {'number': 7, 'head': copy.deepcopy(pr['head']), 'base': pr['base']}
        association['head']['ref'] = 'other'
        runs[0]['workflow_runs'][0]['pull_requests'] = [association]
        self.write('runs', runs)
        self.refused()

    def test_existing_checks_and_conflicts_block(self):
        for name, value in [('checks', 'fail'), ('checks', 'pending'), ('status', 'failure'), ('mergeable', 'dirty')]:
            with self.subTest(name=name, value=value):
                path = self.state / name
                original = path.read_text()
                path.write_text(value)
                self.refused()
                path.write_text(original)

    def test_no_commit_checks_block(self):
        (self.state / 'checks').write_text('none')
        (self.state / 'status').write_text('none')
        self.refused()


if __name__ == '__main__':
    unittest.main()
