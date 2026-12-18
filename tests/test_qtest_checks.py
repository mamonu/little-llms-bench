"""Individual qtest scoring, including unsuccessful and interrupted suites."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import run_bench
from tasks.qtest_tasks import TASKS


class IndividualChecks(unittest.TestCase):
    def task(self, source):
        return {
            'id': 'sample', 'workspace': {}, 'reference': {},
            'verify': {'_verify_sample.py': source}, 'exec_timeout': 0,
            'checks': [
                {'number': 10, 'id': 'sample.001', 'name': '_verify_sample.Checks.test_a'},
                {'number': 11, 'id': 'sample.002', 'name': '_verify_sample.Checks.test_b'},
            ],
        }

    def test_partial_pass_has_separately_identified_results(self):
        task = self.task('import unittest\nclass Checks(unittest.TestCase):\n'
                         ' def test_a(self): self.fail("first failed")\n'
                         ' def test_b(self): pass\n')
        result = run_bench.grade_qtest(task, {}, 5)
        self.assertEqual(result['cases_total'], 2)
        self.assertEqual(result['cases_passed'], 1)
        self.assertIn('checks', result)
        self.assertEqual([(c['number'], c['id'], c['passed']) for c in result['checks']],
                         [(10, 'sample.001', False), (11, 'sample.002', True)])
        self.assertIn('first failed', result['checks'][0]['detail'])

    def test_import_failure_keeps_all_expected_checks(self):
        result = run_bench.grade_qtest(self.task('raise ImportError("broken import")\n'), {}, 5)
        self.assertEqual((result['cases_passed'], result['cases_total']), (0, 2))
        self.assertEqual([c['status'] for c in result['checks']], ['not_run', 'not_run'])

    def test_fixture_error_keeps_all_expected_checks(self):
        task = self.task('import unittest\nclass Checks(unittest.TestCase):\n'
                         ' @classmethod\n def setUpClass(cls): raise RuntimeError("fixture")\n'
                         ' def test_a(self): pass\n def test_b(self): pass\n')
        result = run_bench.grade_qtest(task, {}, 5)
        self.assertEqual((result['cases_passed'], result['cases_total']), (0, 2))

    def test_skipped_and_failed_subtest_are_not_passes(self):
        task = self.task('import unittest\nclass Checks(unittest.TestCase):\n'
                         ' @unittest.skip("skip me")\n def test_a(self): pass\n'
                         ' def test_b(self):\n'
                         '  with self.subTest(value=1): self.assertEqual(1, 2)\n')
        result = run_bench.grade_qtest(task, {}, 5)
        self.assertEqual((result['cases_passed'], result['cases_total']), (0, 2))
        self.assertEqual([c['status'] for c in result['checks']], ['skipped', 'fail'])

    def test_timeout_retains_completed_checks_without_reducing_denominator(self):
        task = self.task('import unittest, time\nclass Checks(unittest.TestCase):\n'
                         ' def test_a(self): pass\n def test_b(self): time.sleep(10)\n')
        result = run_bench.grade_qtest(task, {}, 1)
        self.assertEqual((result['cases_passed'], result['cases_total']), (1, 2))
        self.assertEqual([c['status'] for c in result['checks']], ['pass', 'not_run'])
        self.assertFalse(result['passed'])

    def test_catalogue_includes_dynamic_checks_and_stable_numbers(self):
        checks = [c for t in TASKS for c in t.get('checks', [])]
        self.assertEqual(len(checks), 171)
        self.assertEqual([c['number'] for c in checks], list(range(1, 172)))
        self.assertEqual(len({c['id'] for c in checks}), 171)
        self.assertEqual(len(TASKS[8]['checks']), 9)
        self.assertEqual(sum('test_catches_' in c['name'] for c in TASKS[8]['checks']), 7)

    def test_missing_reply_and_api_error_keep_full_denominator(self):
        task = TASKS[1]
        for reply, meta in [('', {}), ('', {'error': 'offline'})]:
            with self.subTest(meta=meta), mock.patch.object(run_bench, 'chat', return_value=(reply, meta)):
                result = run_bench.run_one(dict(run_bench.DEFAULTS), task, 'qtest')
                self.assertEqual((result['cases_passed'], result['cases_total']), (0, 8))
                self.assertEqual(len(result['checks']), 8)
                self.assertFalse(any(c['passed'] for c in result['checks']))


class CheckPresentation(unittest.TestCase):
    def records(self):
        return [{'id': 'sample', 'kind': 'qtest', 'difficulty': 'easy', 'category': 'parser',
                 'passed': False, 'latency': 5, 'cases_passed': 1, 'cases_total': 2,
                 'checks': [
                     {'number': 10, 'id': 'sample.001', 'name': 'Checks.test_a',
                      'passed': True, 'status': 'pass', 'detail': ''},
                     {'number': 11, 'id': 'sample.002', 'name': 'Checks.test_b',
                      'passed': False, 'status': 'fail', 'detail': 'wrong result'},
                 ]}]

    def test_headline_and_breakdowns_score_individual_checks(self):
        summary = run_bench.summarise(self.records())
        self.assertEqual((summary['passed'], summary['total'], summary['score_pct']), (1, 2, 50.0))
        self.assertEqual(summary['by_kind']['qtest'], {'n': 2, 'pass': 1, 'pct': 50.0})
        self.assertEqual((summary['problems_passed'], summary['problems_total']), (0, 1))

    def test_mixed_banks_count_each_original_task_once(self):
        records = self.records() + [{'id': 'py01', 'kind': 'python', 'difficulty': 'easy',
                                     'category': 'strings', 'passed': True}]
        summary = run_bench.summarise(records)
        self.assertEqual((summary['passed'], summary['total']), (2, 3))

    def test_report_shows_primary_check_score_and_numbered_rows(self):
        records = self.records()
        with tempfile.TemporaryDirectory() as tmp:
            report = run_bench.write_report(Path(tmp), dict(run_bench.DEFAULTS), records,
                                            run_bench.summarise(records)).read_text(encoding='utf-8')
        self.assertIn('Score: **1/2', report)
        self.assertIn('| 010 | sample.001 |', report)
        self.assertIn('| 011 | sample.002 |', report)
        self.assertIn('wrong result', report)

    def test_list_exposes_171_numbered_checks_under_15_problems(self):
        result = subprocess.run([sys.executable, str(ROOT / 'run_bench.py'), '--only', 'qtest', '--list'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('171 checks', result.stdout)
        self.assertIn('001 ', result.stdout)
        self.assertIn('171 ', result.stdout)

    def test_filtered_problem_keeps_catalogue_numbers(self):
        result = subprocess.run([sys.executable, str(ROOT / 'run_bench.py'), '--only', 'qtest',
                                 '--id', 'qt02_lru_cache', '--list'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('011 qt02_lru_cache.001', result.stdout)
        self.assertIn('018 qt02_lru_cache.008', result.stdout)
        self.assertNotIn('001 qt01_', result.stdout)


if __name__ == '__main__':
    unittest.main()
