"""qtest bank: reply parsing and an end-to-end run against a fake server."""
import contextlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import run_bench
from tasks.qtest_tasks import TASKS

BY_SRC = {t["source_id"]: t for t in TASKS}


class ExtractFiles(unittest.TestCase):
    def test_header_comment_is_path_and_is_stripped(self):
        t = BY_SRC["t04-extract-validation"]
        reply = "<think>plan</think>\n```python\n# file: app/validators.py\nX = 1\n```\n"
        files, _ = run_bench.extract_files(reply, t)
        self.assertEqual(files, {"app/validators.py": "X = 1\n"})

    def test_path_in_info_string_or_heading(self):
        t = BY_SRC["t13-di-migration"]
        reply = ("```python store/store.py\nA = 1\n```\n"
                 "**`store/orders.py`**\n```python\nB = 2\n```\n")
        files, _ = run_bench.extract_files(reply, t)
        self.assertEqual(files, {"store/store.py": "A = 1\n", "store/orders.py": "B = 2\n"})

    def test_prefixed_and_bare_names_resolve_to_project_paths(self):
        t = BY_SRC["t15-match-convention"]
        reply = "```python\n# workspace/api/orders.py\nA = 1\n```\n"
        self.assertEqual(list(run_bench.extract_files(reply, t)[0]), ["api/orders.py"])
        reply = "```python\n# orders.py\nA = 1\n```\n"
        self.assertEqual(list(run_bench.extract_files(reply, t)[0]), ["api/orders.py"])

    def test_unlabelled_block_goes_to_target_only_for_single_file_tasks(self):
        files, notes = run_bench.extract_files("```python\nX = 1\n```", BY_SRC["t02-lru-cache"])
        self.assertEqual(files, {"lru.py": "X = 1\n"})
        files, notes = run_bench.extract_files("```python\nX = 1\n```", BY_SRC["t04-extract-validation"])
        self.assertEqual(files, {})
        self.assertTrue(notes)

    def test_reply_without_opening_fence(self):
        t = BY_SRC["t14-aliasing-bug"]
        reply = "# file: inventory.py\nimport copy\n\nX = 1\n```"
        files, _ = run_bench.extract_files(reply, t)
        self.assertEqual(files, {"inventory.py": "import copy\n\nX = 1\n"})
        files, _ = run_bench.extract_files("Sure.\n# file: app/validators.py\nX = 1\n",
                                           BY_SRC["t04-extract-validation"])
        self.assertEqual(files, {"app/validators.py": "X = 1\n"})

    def test_unsafe_and_hidden_test_paths_are_ignored(self):
        t = BY_SRC["t02-lru-cache"]
        for path in ("../evil.py", "/etc/x.py", "_verify_lru.py", "C:/x.py"):
            with self.subTest(path=path):
                files, notes = run_bench.extract_files(f"```python\n# file: {path}\nX=1\n```", t)
                self.assertTrue(set(files) <= {"lru.py"}, files)   # never outside the project

    def test_truncated_reply_keeps_open_block(self):
        files, _ = run_bench.extract_files("```python\n# file: lru.py\nclass LRUCache:\n", BY_SRC["t02-lru-cache"])
        self.assertEqual(files, {"lru.py": "class LRUCache:\n"})

    def test_grader_never_lets_model_replace_hidden_tests(self):
        t = BY_SRC["t02-lru-cache"]
        r = run_bench.grade_qtest(t, {"_verify_lru.py": "", "lru.py": "pass\n"}, 60)
        self.assertFalse(r["passed"])


class EndToEnd(unittest.TestCase):
    def test_run_against_fake_server_grades_reference_and_broken_replies(self):
        prompts = []
        ref = BY_SRC["t02-lru-cache"]["reference"]["lru.py"]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                user = body["messages"][1]["content"]
                prompts.append(user)
                if "LRUCache" in user:
                    content = "```python\n# file: lru.py\n" + ref + "```"
                else:
                    content = "```python\n# file: duration.py\ndef parse_duration(s):\n    return 0\n```"
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'choices': [{'message': {'content': content},
                                                          'finish_reason': 'stop'}]}).encode())

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp, \
                http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, \
                contextlib.ExitStack() as cleanup:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            cleanup.callback(worker.join)
            cleanup.callback(server.shutdown)
            result = subprocess.run(
                [sys.executable, str(ROOT / 'run_bench.py'), '--base-url',
                 f'http://127.0.0.1:{server.server_port}/v1', '--only', 'qtest',
                 '--id', 't01-duration-parse', '--id', 'qt02_lru_cache', '--outdir', tmp],
                capture_output=True, text=True, env={**os.environ, 'OPENAI_API_KEY': ''})
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads(next(Path(tmp).glob('*/results.json')).read_text())
            recs = {r["id"]: r for r in saved["records"]}
            self.assertTrue(recs["qt02_lru_cache"]["passed"])
            self.assertEqual(recs["qt02_lru_cache"]["cases_passed"], 8)
            self.assertFalse(recs["qt01_duration_parse"]["passed"])
            self.assertEqual(saved["summary"]["qtest_cases_total"], 18)
            self.assertEqual((saved['summary']['passed'], saved['summary']['total']), (9, 18))
            self.assertEqual(len(saved['records']), 2)
            self.assertEqual(len(prompts), 2)  # Still one model response per coding problem.
            self.assertEqual(len(saved['checks']), 18)
            self.assertEqual([c['number'] for c in saved['checks']], list(range(1, 19)))
            self.assertIn('[001]', result.stdout)
            self.assertIn('[018]', result.stdout)
            self.assertIn('SCORE 9/18', result.stdout)
            self.assertIn("### File: duration.py", "\n".join(prompts))
            self.assertNotIn("_verify_", "\n".join(prompts))


if __name__ == '__main__':
    unittest.main()
