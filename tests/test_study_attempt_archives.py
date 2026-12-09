"""Replay committed study results across attempts without changing old archives."""
import copy
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'femm'))
import study_archive as archive
import publish_force_study as force
import publish_segmented_return_study as segmented
import cooling_sensitivity_study as cooling
import publish_distributed_thermal as distributed

REPO = 'trashchenkov/ipb-studio'
PUBLISHERS = (
    ('shell-connections', 'shell_connection', 'IPB finite end resistance study'),
    ('shell-length', 'shell_length', 'IPB physical length and end resistance study'),
    ('shell-unequal', 'shell_unequal', 'IPB unequal end-link resistance study'),
    ('shell-intermediate', 'shell_intermediate', 'IPB intermediate floating bonding study'),
    ('metallic-return', 'metallic_return', 'IPB explicit metallic return study'),
    ('segmented-return', 'segmented_return', 'IPB segmented metallic return study'),
)


def read(path):
    return json.loads(path.read_text())


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}


def historical_index(directory):
    index = read(directory / 'index.json')
    record = next(r for r in index.get('runs', [index])
                  if 'run_attempt' not in r and 'workflow_run_attempt' not in r
                  and r['path'] == f"run-{r['run_id']}.json")
    return {**record, 'schema': index['schema']}


def metadata(run_id, sha, name, attempt=1):
    return dict(id=run_id, head_sha=sha, name=name, run_attempt=attempt,
                status='completed', conclusion='success', head_branch='main',
                head_repository={'full_name': REPO}, created_at='2026-12-09T03:04:05Z')


class StudyAttemptArchiveTests(unittest.TestCase):
    def test_system_temp_alias_is_allowed_but_archive_symlinks_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); physical = root / 'private'; physical.mkdir()
            alias = root / 'var'; alias.symlink_to(physical, target_is_directory=True)
            out = alias / 'study';target = out / 'run-42/attempt-1'
            payload = {'result.json': b'{"verified":true}\n'}
            archive.write_immutable(target, payload, archive_root=out)
            archive.write_immutable(target, payload, archive_root=out)
            self.assertEqual((physical / 'study/run-42/attempt-1/result.json').read_bytes(), payload['result.json'])
            outside = root / 'outside';outside.mkdir()
            for linked in (out / 'run-43', out / 'run-42/attempt-2'):
                linked.symlink_to(outside, target_is_directory=True)
                with self.assertRaisesRegex(AssertionError, 'Symlink'):
                    archive.write_immutable(linked / 'case', payload, archive_root=out)
            linked_root = alias / 'linked-study';linked_root.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(AssertionError, 'Symlink'):
                archive.write_immutable(linked_root / 'run-42/attempt-1', payload, archive_root=linked_root)
            self.assertEqual(list(outside.iterdir()), [])

    def test_real_study_publishers_preserve_legacy_and_every_attempt(self):
        for folder, module, workflow in PUBLISHERS:
            with self.subTest(publisher=module), tempfile.TemporaryDirectory() as temporary:
                original = ROOT / 'studies' / folder
                legacy = historical_index(original)
                source_file = original / legacy['path']
                data = read(source_file)
                run = metadata(legacy['run_id'], legacy['source_commit_sha'], workflow)
                root = Path(temporary); source = root / 'source'; out = root / 'published'
                source.mkdir(); out.mkdir()
                (source / 'study.json').write_bytes(source_file.read_bytes())
                report = original / f"run-{run['id']}.md"
                (source / 'REPORT.md').write_bytes(report.read_bytes())
                (out / legacy['path']).write_bytes(source_file.read_bytes())
                (out / report.name).write_bytes(report.read_bytes())
                archive.atomic_json(out / 'index.json', legacy)
                historical = {legacy['path']: source_file.read_bytes(), report.name: report.read_bytes()}
                publisher = importlib.import_module('publish_' + module + '_study')
                publisher.publish(run, source, out, REPO)
                first = snapshot(out)
                publisher.publish(run, source, out, REPO)
                self.assertEqual(snapshot(out), first)
                second = {**run, 'run_attempt': 2}
                publisher.publish(second, source, out, REPO)
                after_second = snapshot(out)
                publisher.publish(run, source, out, REPO)
                self.assertEqual(snapshot(out), after_second, 'a late attempt must not roll back latest')
                index = read(out / 'index.json')
                self.assertEqual(index['run_attempt'], 2)
                self.assertEqual(len(index['runs']), 3)
                self.assertNotIn('run_attempt', index['runs'][-1], 'unknown legacy attempt must remain unknown')
                for attempt in (1, 2):
                    path = out / f"run-{run['id']}/attempt-{attempt}/result.json"
                    p = read(path)['provenance']
                    self.assertEqual(p['workflow_run_attempt'], attempt)
                    self.assertEqual(p['created_at'], run['created_at'])
                    self.assertEqual(p['source_provenance_version'], 2)
                    self.assertEqual(p['run_url'], f"https://github.com/{REPO}/actions/runs/{run['id']}/attempts/{attempt}")
                    self.assertEqual({k:v for k,v in read(path).items() if k != 'provenance'},
                                     {k:v for k,v in data.items() if k != 'provenance'})
                for name, content in historical.items():
                    self.assertEqual((out / name).read_bytes(), content)
                (source / 'REPORT.md').write_text('Changed evidence after publishing the same attempt\n')
                with self.assertRaisesRegex(AssertionError, 'different published evidence'):
                    publisher.publish(second, source, out, REPO)
                self.assertEqual(snapshot(out), after_second)

    def test_missing_attempt_or_timestamp_and_conflicting_attempts_fail_before_writes(self):
        good = metadata(42, 'a' * 40, 'fixture')
        for changes in ({'run_attempt': None}, {'created_at': None}, {'workflow_run_attempt': 2}):
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as temporary:
                out = Path(temporary) / 'out'
                with self.assertRaises((AssertionError, ValueError)):
                    archive.publish_summary({**good, **changes}, {'checked': True}, 'report', out, REPO, 'test-index', 'verified')
                self.assertFalse(out.exists())

    def test_real_force_assets_and_kind_history_survive_republication(self):
        original = ROOT / 'studies/forces'
        ix = read(original / 'index.json')
        legacy = next(r for r in ix['runs'] if r['kind'] == 'nominal' and 'run_attempt' not in r and 'workflow_run_attempt' not in r)
        run = metadata(legacy['run_id'], legacy['source_commit_sha'], 'IPB element-wise Lorentz force pilot')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); source = root / 'source'; out = root / 'out'; source.mkdir()
            for case in legacy['cases']:
                shutil.copytree(original / f"run-{run['id']}" / case, source / ('force-report-' + case))
            archive.atomic_json(out / 'index.json', {'schema': 'ipb-force-index-v2', 'runs': [legacy]})
            force.publish(run, source, out, REPO)
            force.publish({**run, 'run_attempt': 2}, source, out, REPO)
            before = snapshot(out)
            force.publish(run, source, out, REPO)
            self.assertEqual(snapshot(out), before)

            self.assertEqual([e.get('run_attempt') for e in read(out / 'index.json')['runs']], [2, 1, None])
            png = source / ('force-report-' + legacy['cases'][-1]) / 'mean.png'
            png.write_bytes(png.read_bytes() + b'tampering')
            with self.assertRaisesRegex(AssertionError, 'different published evidence'):
                force.publish({**run, 'run_attempt': 2}, source, out, REPO)
            self.assertEqual(snapshot(out), before)

    def test_segmented_study_binds_its_real_embedded_source_to_the_upstream_attempt(self):
        base = read(ROOT / 'studies/metallic-return/run-47341099866.json')
        upstream = metadata(987654, base['provenance']['source_commit_sha'], 'IPB explicit metallic return study', 3)
        p = {**archive.provenance(upstream, REPO), 'repository': REPO}
        base['provenance'] = p
        directory = ROOT / 'studies/segmented-return'
        ix = historical_index(directory)
        data = read(directory / ix['path'])
        data.update(source_run_id=upstream['id'], source_run_attempt=3, source_commit_sha=upstream['head_sha'],
                    source_provenance=p, source_study=base)
        for case in data['cases']:
            for section in case['direct_sections']:
                section['job']['shell_connection'].update(source_run_id=upstream['id'], source_run_attempt=3)
        run = metadata(987655, ix['source_commit_sha'], 'IPB segmented metallic return study', 2)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); source = root / 'source'; out = root / 'out'; source.mkdir()
            archive.atomic_json(source / 'study.json', data)
            (source / 'REPORT.md').write_text('Source is embedded and bound to an exact upstream attempt.\n')
            segmented.publish(run, source, out, REPO)
            before = snapshot(out)
            data['source_study']['provenance']['workflow_run_attempt'] = 2
            archive.atomic_json(source / 'study.json', data)
            with self.assertRaises(AssertionError):
                segmented.publish(run, source, out, REPO)
            self.assertEqual(snapshot(out), before)

    def test_cooling_accepts_a_later_source_with_verified_embedded_temperatures(self):
        row = read(ROOT / 'studies/coupled-thermal-field/run-47354845145.json')
        comparison = read(ROOT / 'studies/thermal-comparison/comparison.json')
        upstream = metadata(987650, row['provenance']['source_commit_sha'], 'IPB coupled distributed thermal field', 4)
        p = {**archive.provenance(upstream, REPO), 'repository': REPO}
        for original in comparison['cooling']['cases']:
            data = copy.deepcopy(original)
            source = next(c for c in row['cases'] if c['case'] == data['base_case'])
            data.update(source_run_id=upstream['id'], source_run_attempt=4, source_commit_sha=upstream['head_sha'],
                        source_provenance=p, source_result=source)
            self.assertIs(cooling.verify(data), data)
            data['source_run_attempt'] = 3
            with self.assertRaises(AssertionError):
                cooling.verify(data)

    def test_distributed_batch_refuses_changed_evidence_before_writing_any_case(self):
        base = ROOT / 'studies/distributed-thermal'
        old = read(base / 'index.json')['entries'][0]
        result = read(base / old['path'])['result']
        run = metadata(987700, old['source_commit_sha'], distributed.NAME)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); out = root / 'out'
            cases = [('a', result['requested_job'], root / 'a', root / 'raw'),
                     ('b', result['requested_job'], root / 'b', root / 'raw')]
            for _, _, final, _ in cases:
                final.mkdir()
                (final / 'thermal-field.npz').write_bytes(b'field fixture: physics replay mocked below')
            def render(*args):
                for name in ('temperature.png', 'metal-detail.png'):
                    shutil.copyfile(base / old['id'] / name, args[-1] / name)
            with patch.object(distributed.tf, 'render', side_effect=render), \
                 patch.object(distributed, 'verify_fields', return_value=(result, (None,) * 5, 0.0)) as replay:
                distributed.publish_cases(run, cases, out, REPO)
                before = snapshot(out)
                changed = copy.deepcopy(result);changed['limitations'].append('Changed after publication')
                replay.side_effect = [(result, (None,) * 5, 0.0), (changed, (None,) * 5, 0.0)]
                with self.assertRaisesRegex(AssertionError, 'different published evidence'):
                    distributed.publish_cases(run, cases, out, REPO)
                self.assertEqual(snapshot(out), before)
                replay.side_effect = None
                distributed.publish_cases({**run, 'run_attempt': 2}, cases, out, REPO)
                entries = read(out / 'index.json')['entries']
                self.assertEqual(len(entries), 4)
                self.assertEqual({e['run_attempt'] for e in entries}, {1, 2})



if __name__ == '__main__':
    unittest.main()
