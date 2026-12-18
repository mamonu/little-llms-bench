"""qtest task bank for litlle llm bench (kind: qtest).

Ported from https://github.com/hellimedic-smoke/qwen-tester. The task files
live in tasks/qtest/<source_id>/ in the upstream layout (see SOURCE.md there);
this module only adds metadata and loads them into the usual task dicts.

Extra keys compared with tasks/python_tasks.py:

    source_id     upstream directory name, e.g. "t05-perf-dedup" (--id accepts it)
    workspace     {relative_path: text} starting files, all shown to the model
    verify        {relative_path: text} hidden unittest files (_verify_*.py)
    reference     {relative_path: text} upstream solution overlay
    target        file a lone unlabelled code block is written to (or None)
    new_files     files the prompt asks the model to create
    exec_timeout  grading floor in seconds; --exec-timeout can only raise it

Unlike the python bank these are multi-file, whole-workspace tasks graded by
the hidden unittest suite, so the result also carries passed/total cases.
"""

import json
from pathlib import Path

QTEST_DIR = Path(__file__).resolve().parent / "qtest"
CHECKS = json.loads((QTEST_DIR.parent / 'qtest_checks.json').read_text(encoding='utf-8'))

# upstream grades with a 120 s budget; several suites spawn subprocesses
# (t05, t08, t09, t12) or wait on deadlock timers (t11)
EXEC_TIMEOUT = 120

# (number, source_id, category, difficulty, target, new_files)
_META = [
    (1,  "t01-duration-parse",     "fix-parser",      "easy",   "duration.py",   []),
    (2,  "t02-lru-cache",          "implement-spec",  "easy",   "lru.py",        []),
    (3,  "t03-csv-quoting",        "fix-parser",      "medium", "csvparse.py",   []),
    (4,  "t04-extract-validation", "refactor",        "medium", None,            ["app/validators.py"]),
    (5,  "t05-perf-dedup",         "optimize",        "easy",   "dedup.py",      []),
    (6,  "t06-pagination",         "fix-bugs",        "easy",   "pagination.py", []),
    (7,  "t07-retry-backoff",      "implement-spec",  "easy",   "retry.py",      []),
    (8,  "t08-cli-feature",        "add-feature",     "medium", "todo.py",       []),
    (9,  "t09-write-tests",        "write-tests",     "medium", "test_shipping.py", ["test_shipping.py"]),
    (10, "t10-state-machine",      "implement-spec",  "medium", "order.py",      []),
    (11, "t11-lock-deadlock",      "concurrency",     "hard",   "metrics.py",    []),
    (12, "t12-minimal-diff",       "algorithm",       "hard",   "textdiff.py",   []),
    (13, "t13-di-migration",       "refactor",        "hard",   None,            ["store/store.py"]),
    (14, "t14-aliasing-bug",       "debug",           "hard",   "inventory.py",  []),
    (15, "t15-match-convention",   "add-feature",     "hard",   "api/orders.py", []),
]


def _read_tree(root: Path) -> dict:
    files = {}
    if not root.is_dir():
        return files
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            files[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8")
    return files


def _load() -> list:
    tasks = []
    for num, src, category, difficulty, target, new_files in _META:
        d = QTEST_DIR / src
        task_id = "qt%02d_%s" % (num, src.split("-", 1)[1].replace("-", "_"))
        tasks.append({
            "id": task_id,
            "checks": CHECKS[task_id],
            "source_id": src,
            "category": category,
            "difficulty": difficulty,
            "prompt": (d / "PROMPT.md").read_text(encoding="utf-8").strip(),
            "workspace": _read_tree(d / "workspace"),
            "verify": _read_tree(d / "tests"),
            "reference": _read_tree(d / "solution"),
            "target": target,
            "new_files": list(new_files),
            "exec_timeout": EXEC_TIMEOUT,
        })
    return tasks


TASKS = _load()
