# Individual qtest check scoring

Approved by the user: keep the 15 model-facing coding problems and number and score all 171 hidden unittest checks individually.

## Approach

Keep one completion and one grading subprocess per problem. Use structured unittest results, rather than parsing human-readable traceback summaries, and a checked-in catalogue collected from trusted reference workspaces. Each check has a stable global number, problem-prefixed ID and unittest ID. The catalogue includes the dynamically generated mutation tests.

The primary score and breakdowns count checks; completed problems remain a secondary summary. Reports, console output, `--list` and JSON expose each check. Non-qtest task scoring and prompt selection remain as before. Missing replies, import errors, skips and timeouts cannot remove expected checks from the denominator. Only successful checks count as passes. Partial results completed before a timeout are retained. Historical saved runs are not overwritten.

## Alternatives

Parsing verbose unittest text loses fixture errors and dynamic/subtest detail. Splitting model requests per check changes the benchmark the user explicitly wants to retain. Structured results with a validated catalogue preserve the benchmark and provide reliable individual scoring.

## Constraints and validation

Python 3.10+, standard library only, Windows-compatible. Preserve the existing uncommitted work on `feature/public-benchmark-cli`. Regression tests cover mixed outcomes, stable numbering, missing/import-failing submissions, timeouts, generated mutation checks, mixed task banks, console/report/JSON output and unchanged model request counts.
