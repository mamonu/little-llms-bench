# qtest task bank

These 15 tasks come from https://github.com/hellimedic-smoke/qwen-tester
(commit 061cd8490f0ab85708de06ad75d98805423dae14). Each task directory keeps
the upstream layout so it can be diffed against the source:

    <task>/PROMPT.md          what the model is asked to do
    <task>/workspace/         starting files, all shown to the model
    <task>/tests/_verify_*.py hidden unittest oracle, never shown
    <task>/solution/          upstream reference overlay (from solutions/<task>/)

Upstream runs an agent (opencode) that edits the workspace over many turns.
Here it is a single chat request: the model sees the prompt plus every
workspace file and replies with the full new contents of each file it changes.
The harness overlays those files on a fresh copy of the workspace, adds the
hidden tests, and runs `python -I -m unittest discover -p "_verify_*.py"`.
Pass = every case passes; the report also shows the N/M case count.
