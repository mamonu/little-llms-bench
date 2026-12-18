# Individual Qtest Check Scoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Score and number 171 checks while retaining 15 coding problems.

**Architecture:** A trusted check catalogue supplies expected IDs and global numbers. A small unittest runner persists structured results; the benchmark expands qtest records into scored check rows while retaining problem records.

**Tech Stack:** Python 3.10+ standard library, unittest, JSON.

**Spec:** `docs/superpowers/specs/2026-12-18-qtest-check-scoring-design.md`

## Global Constraints

- Python 3.10+, standard library only, Windows-compatible.
- Preserve the existing uncommitted work on `feature/public-benchmark-cli`.
- One model completion per selected problem; original task banks retain their scores.
- Do not overwrite historical runs or commit unrelated existing changes.

## Review Focus

- Missing replies/import failures retain all expected checks (Task 1).
- Timeout retains completed results and fails unrun checks (Task 1).
- Dynamic mutation tests and inherited fixtures match catalogue (Task 1).
- Mixed-bank summaries count each check once without duplicating latency (Task 2).
- Subset runs retain stable numbers and produce one request per problem (Task 2).

## Task 1: Structured grading and expected checks

Files: `qtest_runner.py`, `tasks/qtest_checks.json`, `tasks/qtest_tasks.py`, `run_bench.py`, `tests/test_qtest_checks.py`, `verify_tasks.py`.

Interfaces: task `checks` metadata; grading `checks` result rows with number/id/name/status/passed/detail; `grade_qtest(task, files, exec_timeout)` preserves existing aggregate fields.

- [x] Write regression tests for partial grading, stable catalogue IDs, fixture failure, skips/subtests, no reply and interrupted grading; run and observe failure.
- [x] Add trusted catalogue collection and incremental structured grading. Attach the expected checks even when no grading can run.
- [x] Run targeted tests, then validate all 171 reference checks and catalogue IDs.

## Task 2: Individual scores and presentation

Files: `run_bench.py`, `tests/test_qtest.py`, `tests/test_qtest_checks.py`, `README.md`.

Interfaces: `scored_checks(records)` expands qtest checks for summaries and saved JSON; problem records preserve latency/raw completions. `summary.total/passed` count scoring units; `problems_total/passed` provide secondary grouping.

- [x] Add failing tests for main check score, mixed banks, list/report/console/JSON numbered rows and unchanged request counts.
- [x] Implement shared scored rows and presentation; document 15 prompts/171 scoring checks and selection semantics.
- [x] Run `python -m unittest discover -s tests -v` and `python verify_tasks.py`; inspect representative reports and perform final review.

## Execution ledger

User explicitly approved the design and asked to implement; proceed inline without another approval round. Existing branch contains the in-progress benchmark additions, so work in that checkout. Leave changes uncommitted for review.

Task 1 complete: regression failures observed (11 failures and 1 error before implementation), then structured grading tests passed. `verify_tasks.py` exited 0 with 171/171 reference checks, catalogue discovery matches and 0 problems across all banks.

Task 2 implemented: full regression suite passed, 27 tests in 11.012s. The fake-server test verifies two responses for two problems, 18 numbered checks, a 9/18 primary score, report rows and saved JSON. Filtered runs retain catalogue numbering.

Offline validation: regraded the two saved Qwen4 qtest runs without API calls, preserving 162/171 (FreeToken) and 158/171 (Strata); original run files untouched. Separate reports under `runs/check-scoring-validation`.

Final independent review approved with no substantive findings. Reviewer independently reran all 27 tests and confirmed catalogue discovery/numbering. Full task-bank verification completed with 171/171 reference checks and 0 problems. Sample reports inspected; `git diff --check` passed. Changes remain uncommitted on the existing branch as intended.
