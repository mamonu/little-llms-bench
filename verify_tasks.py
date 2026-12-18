#!/usr/bin/env python3
"""Sanity-check the task bank without touching any model.

- Runs every Python task's reference solution against its hidden tests
  (all must pass) and, as a negative control, a deliberately empty solution
  (all must fail).
- Checks every Bash answer key round-trips through the harness grader.

Run this after editing tasks/*.py.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from tasks.python_tasks import TASKS as PY_TASKS  # noqa: E402
from tasks.bash_tasks import TASKS as SH_TASKS  # noqa: E402
from tasks.qtest_tasks import TASKS as QT_TASKS  # noqa: E402
from run_bench import grade_python, grade_bash, grade_qtest, extract_files  # noqa: E402

EXEC_TIMEOUT = 30

def main() -> int:
    bad = 0

    print("== python reference solutions ==")
    for t in PY_TASKS:
        r = grade_python(t, t["reference"], EXEC_TIMEOUT)
        status = "ok  " if r["passed"] else "FAIL"
        if not r["passed"]:
            bad += 1
        print(f"  {status} {t['id']:<26} {r['detail']}")

    print("\n== python negative control (empty solution must fail) ==")
    for t in PY_TASKS:
        r = grade_python(t, "pass\n", EXEC_TIMEOUT)
        if r["passed"]:
            bad += 1
            print(f"  FAIL {t['id']:<26} passed with an empty solution!")
    print("  (silent = every task correctly rejected an empty solution)")

    print("\n== bash answer keys ==")
    seen = set()
    for t in SH_TASKS:
        if t["id"] in seen:
            bad += 1
            print(f"  FAIL duplicate id {t['id']}")
        seen.add(t["id"])
        reply = "Some preamble the model might add.\n" + t["answer"]
        r = grade_bash(t, reply)
        status = "ok  " if r["passed"] else "FAIL"
        if not r["passed"]:
            bad += 1
        print(f"  {status} {t['id']:<26} {r['detail']}")
        wrong = grade_bash(t, "definitely not the answer")
        if wrong["passed"]:
            bad += 1
            print(f"  FAIL {t['id']:<26} accepted a wrong answer")

    print("\n== qtest (reference passes every case, untouched workspace fails, reply round-trips) ==")
    cases_ok = cases_all = 0
    for t in QT_TASKS:
        ref = grade_qtest(t, t["reference"], EXEC_TIMEOUT)
        base = grade_qtest(t, {}, EXEC_TIMEOUT)
        cases_ok += ref["cases_passed"]
        cases_all += ref["cases_total"]
        # the reference written the way a model is asked to reply, and the way
        # the prompt itself shows files; both must parse back to the same overlay
        reply_a = "Here you go.\n\n" + "\n".join(
            "```python\n# file: %s\n%s```\n" % (path, body) for path, body in t["reference"].items())
        reply_b = "\n".join(
            "### File: %s\n```python\n%s```\n" % (path, body) for path, body in t["reference"].items())
        problems = []
        expected_checks = [c['name'] for c in t['checks']]
        if ref.get('discovered_checks') != expected_checks:
            problems.append('check catalogue differs from discovered reference checks; regenerate tasks/qtest_checks.json')
        if not ref["passed"]:
            problems.append("reference: " + ref["detail"])
        if base["passed"]:
            problems.append("untouched workspace passed")
        for name, reply in (("file-comment", reply_a), ("heading", reply_b)):
            got, _ = extract_files(reply, t)
            if set(got) != set(t["reference"]):
                problems.append(f"{name} reply parsed as {sorted(got)}")
        # single-file tasks: a bare unlabelled block lands on the target
        if t["target"] and len(t["reference"]) == 1:
            got, _ = extract_files("```python\n" + next(iter(t["reference"].values())) + "```", t)
            if list(got) != [t["target"]]:
                problems.append(f"unlabelled block parsed as {sorted(got)}")
        # the solution overlay is only written to files the prompt names
        stray = set(t["reference"]) - set(t["workspace"]) - set(t["new_files"])
        if stray:
            problems.append(f"solution creates files the prompt never names: {sorted(stray)}")
        bad += bool(problems)
        status = "FAIL" if problems else "ok  "
        print(f"  {status} {t['id']:<26} ref {ref['cases_passed']}/{ref['cases_total']}, "
              f"untouched {base['cases_passed']}/{base['cases_total']}  {'; '.join(problems)}")
    print(f"  reference cases {cases_ok}/{cases_all}")

    py_ids = {t["id"] for t in PY_TASKS}
    if len(py_ids) != len(PY_TASKS):
        bad += 1
        print("\nFAIL duplicate python task ids")

    all_ids = [t["id"] for t in PY_TASKS + SH_TASKS + QT_TASKS]
    if len(set(all_ids)) != len(all_ids):
        bad += 1
        print("\nFAIL duplicate task ids across banks")

    print(f"\n{len(PY_TASKS)} python + {len(SH_TASKS)} bash "
          f"+ {len(QT_TASKS)} qtest tasks; {bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
