#!/usr/bin/env python3
"""litlle llm bench - a small Python + Bash benchmark for local LLMs.

Talks to any OpenAI-compatible /v1/chat/completions endpoint, grades Python
tasks by actually executing the model's code against hidden unit tests, and
grades Bash tasks by normalised string match.

Usage
-----
    python run_bench.py --model my-model --stream
    python run_bench.py --model my-model --only python --limit 5
    python run_bench.py --model my-model --only qtest
    python run_bench.py --model my-model --id t05-perf-dedup
    python run_bench.py --config config.json --model my-model
    python run_bench.py --list

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import datetime as dt
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from tasks.python_tasks import TASKS as PY_TASKS  # noqa: E402
from tasks.bash_tasks import TASKS as SH_TASKS, ANSWER_INSTRUCTIONS  # noqa: E402
from tasks.qtest_tasks import TASKS as QT_TASKS  # noqa: E402

HIDDEN_MARKER = "# ---- HIDDEN TESTS ----"

PY_SYSTEM = (
    "You are a precise Python programmer. Reply with exactly one Python code "
    "block and nothing else - no prose, no explanation, no example usage, no "
    "tests. The code must be complete and runnable on Python 3 using only the "
    "standard library, and must define exactly what the task asks for."
)

SH_SYSTEM = (
    "You are a precise UNIX shell expert. " + ANSWER_INSTRUCTIONS
)


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------
DEFAULTS = {
        "base_url": "http://localhost:8000/v1",
        "api_key": "not-needed",
        "model": "local-model",
        "temperature": 0.0,
        "max_tokens": 1024,
        "request_timeout": 300,
        "exec_timeout": 15,
        "concurrency": 1,
        "retries": 2,
        "stream": False,
        "extra_body": {},
}


def load_config(path: Path | None) -> dict:
    cfg = {**DEFAULTS, "api_key": os.environ.get("OPENAI_API_KEY") or "not-needed"}
    if path is not None:
        supplied = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(supplied, dict):
            raise ValueError("config must be a JSON object")
        unknown = supplied.keys() - DEFAULTS.keys()
        if unknown:
            raise ValueError("unknown config keys: " + ", ".join(sorted(unknown)))
        cfg.update(supplied)
    return cfg


def validate_config(cfg: dict) -> None:
    for key in ("base_url", "api_key", "model"):
        if not isinstance(cfg[key], str) or not cfg[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    url = urllib.parse.urlsplit(cfg["base_url"])
    if url.scheme not in ("http", "https") or not url.hostname or url.query or url.fragment:
        raise ValueError("base_url must be an HTTP(S) API base URL without query or fragment")
    if url.username or url.password:
        raise ValueError("use api_key for authentication, not credentials in base_url")
    for key in ("max_tokens", "concurrency"):
        if type(cfg[key]) is not int or cfg[key] <= 0:
            raise ValueError(f"{key} must be a positive integer")
    if type(cfg["retries"]) is not int or cfg["retries"] < 0:
        raise ValueError("retries must be a non-negative integer")
    for key in ("temperature", "request_timeout", "exec_timeout"):
        value = cfg[key]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{key} must be a finite number")
        if value < 0 or (key != "temperature" and value == 0):
            raise ValueError(f"{key} must be {'non-negative' if key == 'temperature' else 'positive'}")
    if type(cfg["stream"]) is not bool:
        raise ValueError("stream must be true or false")
    if not isinstance(cfg["extra_body"], dict):
        raise ValueError("extra_body must be a JSON object")
    reserved = cfg["extra_body"].keys() & {"model", "messages", "temperature", "max_tokens", "stream"}
    if reserved:
        raise ValueError("extra_body cannot override core request fields: " + ", ".join(sorted(reserved)))


# --------------------------------------------------------------------------
# endpoint
# --------------------------------------------------------------------------
def _chat_stream(cfg: dict, system: str, user: str) -> tuple[str, dict]:
    """Same as chat(), but prints tokens to the terminal as they arrive."""
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
        "stream": True,
    }
    payload.update(cfg.get("extra_body") or {})
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "lolllmbench/1.0",
            "Authorization": "Bearer " + str(cfg.get("api_key", "not-needed")),
        },
        method="POST",
    )
    t0 = time.time()
    text_parts: list[str] = []
    reason_parts: list[str] = []
    finish = None
    usage: dict = {}
    mode = None
    try:
        with urllib.request.urlopen(req, timeout=cfg["request_timeout"]) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if chunk.get("usage"):
                    usage = chunk["usage"]
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                ch = choices[0]
                finish = ch.get("finish_reason") or finish
                delta = ch.get("delta") or {}
                r = delta.get("reasoning_content") or delta.get("reasoning")
                c = delta.get("content")
                if r:
                    if mode != "r":
                        sys.stdout.write("\n------ thinking ------\n")
                        mode = "r"
                    reason_parts.append(r)
                    sys.stdout.write(r)
                    sys.stdout.flush()
                if c:
                    if mode != "c":
                        sys.stdout.write("\n------ answer ------\n")
                        mode = "c"
                    text_parts.append(c)
                    sys.stdout.write(c)
                    sys.stdout.flush()
    except urllib.error.HTTPError as exc:
        return "".join(text_parts), {
            "error": f"HTTP {exc.code}: {exc.reason}",
            "status": exc.code,
            "retry_after": _retry_after(exc),
            "latency": round(time.time() - t0, 2),
        }
    except Exception as exc:  # noqa: BLE001
        return "".join(text_parts), {
            "error": f"{type(exc).__name__}: {exc}",
            "status": None,
            "latency": round(time.time() - t0, 2),
        }

    sys.stdout.write("\n")
    sys.stdout.flush()
    text = "".join(text_parts)
    reasoning = "".join(reason_parts)
    meta = {
        "latency": round(time.time() - t0, 2),
        "completion_tokens": usage.get("completion_tokens"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "finish_reason": finish,
        "reasoning_chars": len(reasoning),
        "reasoning": reasoning,
    }
    if not text.strip() and (reasoning or finish == "length"):
        meta["truncated_thinking"] = True
    return text, meta


def _retry_after(exc) -> float | None:
    """Seconds the server asked us to wait, if it said so."""
    try:
        raw = exc.headers.get("Retry-After")
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None                      # HTTP-date form; fall back to backoff


# transient: the request never reached a model, or the server asked us to wait.
# 4xx other than 408/429 are our fault and are not retried.
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 522, 524}


def _is_transient(meta: dict) -> bool:
    status = meta.get("status")
    if status is not None:
        return status in RETRY_STATUS
    err = meta.get("error") or ""
    return any(k in err for k in ("timed out", "timeout", "URLError", "RemoteDisconnected",
                                  "ConnectionReset", "IncompleteRead", "BadStatusLine"))


def _is_empty_reply(text: str, meta: dict) -> bool:
    """A 200 that carried nothing: no content, no reasoning, no length cap.

    Busy free endpoints do this instead of a 429. It is not a wrong answer and
    should not be scored as one - but a model that genuinely ran out of tokens
    mid-thought (truncated_thinking) has answered, so leave that alone.
    """
    return (not meta.get("error")
            and not text.strip()
            and not meta.get("truncated_thinking")
            and not meta.get("reasoning_chars")
            and meta.get("finish_reason") != "length")


def chat(cfg: dict, system: str, user: str) -> tuple[str, dict]:
    """_chat_once with backoff on transient failures (free API tiers 429 a lot)."""
    attempts = max(0, int(cfg.get("retries", 0))) + 1
    waited = 0.0
    for attempt in range(1, attempts + 1):
        text, meta = _chat_once(cfg, system, user)
        empty = _is_empty_reply(text, meta)
        if empty:
            meta["error"] = "empty completion from server"
        if (not meta.get("error")) or attempt == attempts or not (empty or _is_transient(meta)):
            if attempt > 1:
                meta["attempts"] = attempt
                meta["retry_wait"] = round(waited, 1)
            if empty and attempt == attempts:
                meta["error"] = "empty completion from server after %d attempts" % attempts
            return text, meta
        delay = meta.get("retry_after")
        if delay is None:
            delay = min(30.0, 2.0 * (2 ** (attempt - 1)))
        delay += random.uniform(0, 0.5)          # spread out parallel workers
        print(f"    {meta['error'][:60]} - retry {attempt}/{attempts - 1} in {delay:.1f}s",
              file=sys.stderr)
        time.sleep(delay)
        waited += delay
    return text, meta                            # unreachable, keeps linters happy


def _chat_once(cfg: dict, system: str, user: str) -> tuple[str, dict]:
    """POST to /chat/completions. Returns (text, meta)."""
    if cfg.get("stream"):
        return _chat_stream(cfg, system, user)
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
        "stream": False,
    }
    # server-specific knobs, e.g. {"chat_template_kwargs": {"enable_thinking": false}}
    payload.update(cfg.get("extra_body") or {})
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "lolllmbench/1.0",
            "Authorization": "Bearer " + str(cfg.get("api_key", "not-needed")),
        },
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=cfg["request_timeout"]) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return "", {"error": f"HTTP {exc.code}: {exc.read()[:400]!r}",
                    "status": exc.code, "retry_after": _retry_after(exc),
                    "latency": round(time.time() - t0, 2)}
    except Exception as exc:  # noqa: BLE001
        return "", {"error": f"{type(exc).__name__}: {exc}", "status": None,
                    "latency": round(time.time() - t0, 2)}

    try:
        msg = body["choices"][0]["message"]
        text = msg.get("content") or ""
    except Exception:  # noqa: BLE001
        return "", {"error": "unexpected response shape", "raw": body, "latency": time.time() - t0}

    # reasoning models put chain-of-thought in a sibling field, not in content
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    usage = body.get("usage") or {}
    meta = {
        "latency": round(time.time() - t0, 2),
        "completion_tokens": usage.get("completion_tokens"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "finish_reason": body["choices"][0].get("finish_reason"),
        "reasoning_chars": len(reasoning),
        "reasoning": reasoning,
    }
    if not text.strip() and (reasoning or meta["finish_reason"] == "length"):
        meta["truncated_thinking"] = True
    return text, meta


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------
FENCE_RE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)
# a reply cut off by the token cap opens a fence and never closes it
OPEN_FENCE_RE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*)\Z", re.DOTALL)
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def strip_thinking(text: str) -> str:
    text = THINK_RE.sub("", text)
    # unterminated <think> block: keep only what follows the last </think>
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1]
    return text


def extract_python(text: str) -> str:
    """Pull the model's code out of its reply."""
    text = strip_thinking(text)
    blocks = FENCE_RE.findall(text)
    # a truncated reply can leave a final fence open; take its body too, so the
    # failure reads as incomplete code rather than as a stray ``` line
    tail = FENCE_RE.sub("", text)
    open_block = OPEN_FENCE_RE.search(tail)
    if open_block:
        blocks = blocks + [open_block.groups()]
    if blocks:
        py = [b for lang, b in blocks if lang.lower() in ("python", "py", "python3")]
        chosen = py if py else [b for _, b in blocks]
        # concatenate all code blocks: some models split imports from the body
        return "\n\n".join(b.rstrip() for b in chosen)
    return text.strip()


def extract_answer(text: str, lines: int = 1) -> str:
    """Pull a short literal answer out of a reply."""
    text = strip_thinking(text)
    blocks = FENCE_RE.findall(text)
    if blocks:
        text = blocks[-1][1]
    kept = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not kept:
        return ""
    return "\n".join(kept[-lines:])


def normalise(s: str) -> str:
    out = []
    for ln in s.splitlines():
        ln = ln.strip().strip("`").strip()
        ln = re.sub(r"\s+", " ", ln)
        ln = ln.strip("'\"")
        out.append(ln.lower())
    return "\n".join(x for x in out if x)


# --------------------------------------------------------------------------
# grading
# --------------------------------------------------------------------------
def grade_python(task: dict, code: str, exec_timeout: int) -> dict:
    if not code.strip():
        return {"passed": False, "detail": "empty completion"}
    program = code + "\n\n" + HIDDEN_MARKER + "\n" + task["tests"] + "\nprint('__OK__')\n"
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "candidate.py"
        f.write_text(program, encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env.pop("PYTHONPATH", None)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(f)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=exec_timeout,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"passed": False, "detail": f"timeout after {exec_timeout}s"}
    ok = proc.returncode == 0 and "__OK__" in (proc.stdout or "")
    detail = ""
    if not ok:
        err = (proc.stderr or "").strip().splitlines()
        detail = err[-1] if err else f"exit {proc.returncode}"
    return {"passed": ok, "detail": detail, "returncode": proc.returncode}


def grade_bash(task: dict, reply: str) -> dict:
    want = task["answer"]
    nlines = len(want.splitlines()) if task.get("multiline") else 1
    got = extract_answer(reply, lines=nlines)
    candidates = [normalise(c) for c in [want] + list(task.get("accept", []))]

    # what the model actually offered, in a few readings
    forms = [normalise(got)]
    if not task.get("multiline"):
        # a single-line answer written one item per line still counts:
        # "1\n2\n3\n4\n5" is the right knowledge, wrong rendering
        for k in range(2, 8):
            block = extract_answer(reply, lines=k)
            forms.append(normalise(block.replace("\n", " ")))

    ok = any(f in candidates for f in forms)
    return {"passed": ok, "detail": "" if ok else f"got {got!r}, want {want!r}", "answer": got}


# --------------------------------------------------------------------------
# qtest: multi-file workspace tasks graded by a hidden unittest suite
# --------------------------------------------------------------------------
QT_SYSTEM = (
    "You are a careful Python engineer working on a small existing project. "
    "You cannot run commands; you are shown every file in the project. Reply with "
    "the complete new contents of each file you create or change, one fenced code "
    "block per file, and make the first line of each block a comment naming the "
    "file's path relative to the project root, like `# file: app/util.py`. Each "
    "block replaces the whole file, so never abbreviate or elide code. Leave out "
    "files you do not change. Use only the Python 3 standard library."
)

QT_FENCE_RE = re.compile(r"^[ \t]*(`{3,})([^\n`]*)\r?\n(.*?)^[ \t]*\1[ \t]*$",
                         re.DOTALL | re.MULTILINE)
QT_OPEN_FENCE_RE = re.compile(r"^[ \t]*(`{3,})([^\n`]*)\r?\n(.*)\Z", re.DOTALL | re.MULTILINE)
_QT_PATH = r"[A-Za-z0-9_./\\-]+\.(?:py|json|md|txt|cfg|ini|toml)"
QT_HEADER_RE = re.compile(
    r"^\s*(?:#|//)\s*(?:(?:file(?:name)?|path)\s*[:=]?\s*)?[`*'\"]*(" + _QT_PATH + r")[`*'\"]*\s*:?\s*$",
    re.IGNORECASE)
QT_PATH_RE = re.compile(_QT_PATH)


def build_qtest_prompt(task: dict) -> str:
    parts = [task["prompt"], "", "---", "",
             "These are all the files in the project (paths relative to its root):", ""]
    for path, text in task["workspace"].items():
        parts.append(f"### File: {path}")
        if text.strip():
            parts.append("```python" if path.endswith(".py") else "```")
            parts.append(text.rstrip("\n"))
            parts.append("```")
        else:
            parts.append("(empty file)")
        parts.append("")
    parts += [
        "You cannot run anything (no shell, no tests); reason it through instead.",
        "Hidden tests will be run against the project after your files are applied.",
        "",
        "Reply with the complete new contents of every file you create or change, one "
        "fenced code block per file, whose first line names the file, for example:",
        "```python",
        "# file: " + (task.get("target") or (task.get("new_files") or ["module.py"])[0]),
        "...entire file...",
        "```",
    ]
    return "\n".join(parts)


def _qt_clean_path(raw: str) -> str:
    p = raw.strip().strip("`*'\"").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


def _qt_resolve(path: str, known: list[str]) -> str:
    """Map a path the model wrote onto a project path (tolerates extra prefixes)."""
    if path in known:
        return path
    hits = [k for k in known if path.endswith("/" + k)]       # workspace/app/x.py
    if len(hits) == 1:
        return hits[0]
    hits = [k for k in known if k.endswith("/" + path)]       # x.py for app/x.py
    if len(hits) == 1:
        return hits[0]
    return path


def _qt_safe(path: str) -> bool:
    parts = path.split("/")
    return (bool(path) and not path.startswith("/") and ":" not in path
            and ".." not in parts and not parts[-1].startswith("_verify_"))


def extract_files(text: str, task: dict) -> tuple[dict, list[str]]:
    """Pull {path: content} out of a reply. Returns (files, notes)."""
    text = strip_thinking(text)
    known = list(task["workspace"]) + [p for p in task.get("new_files", []) if p not in task["workspace"]]
    blocks = []                                   # (info, body, text-before)
    pos = 0
    for m in QT_FENCE_RE.finditer(text):
        blocks.append((m.group(2), m.group(3), text[pos:m.start()]))
        pos = m.end()
    tail = QT_OPEN_FENCE_RE.search(text, pos)     # reply cut off mid-block
    if tail:
        blocks.append((tail.group(2), tail.group(3), text[pos:tail.start()]))
    if not blocks:
        # no opening fence at all. Some models (seen with gemini-3.5-flash-lite)
        # write the `# file:` line and the code bare, sometimes with a stray
        # closing ``` at the end. Treat the reply as one block, starting at the
        # header line if there is one, minus any lone fence lines.
        lines = text.splitlines()
        start = next((i for i, ln in enumerate(lines) if QT_HEADER_RE.match(ln)), 0)
        body = "\n".join(ln for ln in lines[start:] if not re.fullmatch(r"\s*`{3,}\w*\s*", ln))
        if body.strip():
            blocks.append(("", body, ""))

    files, notes, unnamed = {}, [], []
    for info, body, before in blocks:
        path = None
        lines = body.splitlines()
        first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
        if first is not None:
            hm = QT_HEADER_RE.match(lines[first])
            if hm:
                path = hm.group(1)
                body = "\n".join(lines[:first] + lines[first + 1:])
        if path is None:
            found = QT_PATH_RE.findall(info)
            if found:
                path = found[-1]
        if path is None:
            prev = [ln for ln in before.splitlines() if ln.strip()]
            if prev:
                found = QT_PATH_RE.findall(prev[-1])
                if found:
                    path = found[-1]
        if path is None:
            unnamed.append(body)
            continue
        path = _qt_resolve(_qt_clean_path(path), known)
        if not _qt_safe(path):
            notes.append(f"ignored unsafe path {path!r}")
            continue
        files[path] = body.rstrip() + "\n"        # a later block for the same file wins

    if unnamed:
        if not files and task.get("target"):
            files[task["target"]] = max(unnamed, key=len).rstrip() + "\n"
            notes.append(f"unlabelled block written to {task['target']}")
        else:
            notes.append(f"ignored {len(unnamed)} unlabelled code block(s)")
    return files, notes


def pending_checks(task: dict, detail: str = 'check did not run') -> list[dict]:
    return [{**c, 'status': 'not_run', 'passed': False, 'detail': detail}
            for c in task['checks']]


def grade_qtest(task: dict, files: dict, exec_timeout: float) -> dict:
    """Overlay `files` on the workspace, add the hidden tests, run unittest."""
    timeout = max(float(exec_timeout), float(task.get("exec_timeout", 0)))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ws"
        layers = [task["workspace"], {p: c for p, c in files.items() if _qt_safe(p)}, task["verify"]]
        for layer in layers:
            for rel, content in layer.items():
                dest = root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8", newline="\n")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env.pop("PYTHONPATH", None)
        # These trusted files are written after the model's overlay.
        runner = root / '__bench_qtest_runner__.py'
        runner.write_text((ROOT / 'qtest_runner.py').read_text(encoding='utf-8'), encoding='utf-8')
        result_path = root / '__bench_qtest_results__.json'
        result_path.write_text('{}', encoding='utf-8')
        timed_out = False
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(runner), str(result_path)],
                cwd=root, env=env, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace",
            )
            stdout, err, rc = proc.stdout or "", proc.stderr or "", proc.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out, rc = True, None
            stdout, err = (x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")
                           for x in (exc.stdout, exc.stderr))
        try:
            structured = json.loads(result_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            structured = {}
    out = stdout + err
    unavailable = (f'timeout after {timeout:g}s grading the suite' if timed_out else
                   'check did not run; suite failed to load or stopped early')
    checks = pending_checks(task, unavailable)
    outcomes = structured.get('outcomes', {})
    for check in checks:
        outcome = outcomes.get(check['name'])
        if outcome:
            check.update(status=outcome['status'], detail=outcome.get('detail', ''),
                         passed=outcome['status'] == 'pass')
    passed_cases = sum(c['passed'] for c in checks)
    failed_names = [c['name'].rsplit('.', 1)[-1] for c in checks if not c['passed']]
    detail = f"{passed_cases}/{len(checks)} checks"
    if failed_names:
        detail += '; failed: ' + ', '.join(failed_names[:4]) + (' ...' if len(failed_names) > 4 else '')
    if timed_out:
        detail += f'; timeout after {timeout:g}s grading the suite'
    return {'checks': checks, 'cases_passed': passed_cases, 'cases_total': len(checks),
            'discovered_checks': structured.get('discovered', []),
            'test_output': out[-4000:], 'passed': rc == 0 and passed_cases == len(checks),
            'detail': detail, 'returncode': rc}


def render_files(files: dict) -> str:
    return "\n".join(f"# ===== {p} =====\n{c}" for p, c in files.items())


# --------------------------------------------------------------------------
# running
# --------------------------------------------------------------------------
def build_prompt(task: dict, kind: str) -> str:
    text = task["prompt"]
    if kind == "qtest":
        return build_qtest_prompt(task)
    if kind == "python":
        return text + "\n\nReturn only the code."
    return text + "\n\n" + ANSWER_INSTRUCTIONS


def run_one(cfg: dict, task: dict, kind: str) -> dict:
    system = QT_SYSTEM if kind == "qtest" else PY_SYSTEM if kind == "python" else SH_SYSTEM
    reply, meta = chat(cfg, system, build_prompt(task, kind))
    rec = {
        "id": task["id"],
        "kind": kind,
        "category": task["category"],
        "difficulty": task["difficulty"],
        "raw": reply,
        **meta,
    }
    if kind == 'qtest':
        rec.update(checks=pending_checks(task), cases_passed=0, cases_total=len(task['checks']))
    if meta.get("error"):
        rec.update({"passed": False, "detail": meta["error"]})
        return rec
    if meta.get("truncated_thinking"):
        rec.update({
            "passed": False,
            "detail": (f"no answer: model emitted {meta.get('completion_tokens')} tokens of "
                       f"reasoning ({meta['reasoning_chars']} chars) and hit the token cap "
                       f"before writing content - raise --max-tokens or disable thinking"),
        })
        return rec
    if kind == "qtest":
        files, notes = extract_files(reply, task)
        rec["files"] = sorted(files)
        if notes:
            rec["extract_notes"] = notes
        rec["extracted"] = render_files(files)
        if not files:
            rec.update({"passed": False,
                        "detail": "no file blocks found in reply" + (" (" + "; ".join(notes) + ")" if notes else "")})
        else:
            rec.update(grade_qtest(task, files, cfg["exec_timeout"]))
    elif kind == "python":
        code = extract_python(reply)
        rec["extracted"] = code
        rec.update(grade_python(task, code, cfg["exec_timeout"]))
    else:
        rec.update(grade_bash(task, reply))
    return rec


def select_tasks(only: str, limit: int | None, ids: list[str] | None):
    picked = []
    if only in ("all", "python"):
        picked += [(t, "python") for t in PY_TASKS]
    if only in ("all", "bash"):
        picked += [(t, "bash") for t in SH_TASKS]
    if only in ("all", "qtest"):
        picked += [(t, "qtest") for t in QT_TASKS]
    if ids:
        wanted = set(ids)
        picked = [p for p in picked if p[0]["id"] in wanted or p[0].get("source_id") in wanted]
    if limit:
        picked = picked[:limit]
    return picked


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------
def scored_checks(records: list[dict]) -> list[dict]:
    """Expand qtest checks; retain other tasks as one scoring unit each."""
    rows = []
    for record in records:
        if record['kind'] == 'qtest' and 'checks' in record:
            for check in record['checks']:
                rows.append({k: record[k] for k in ('kind', 'difficulty', 'category')} |
                            {'problem_id': record['id']} | check)
        else:
            rows.append(record.copy())
    return rows


def summarise(records: list[dict]) -> dict:
    problems = records
    records = scored_checks(records)
    def rate(rows):
        return round(100.0 * sum(r["passed"] for r in rows) / len(rows), 1) if rows else 0.0

    by = lambda key: {  # noqa: E731
        v: {"n": len([r for r in records if r[key] == v]),
            "pass": sum(r["passed"] for r in records if r[key] == v),
            "pct": rate([r for r in records if r[key] == v])}
        for v in sorted({r[key] for r in records})
    }
    return {
        "total": len(records),
        "passed": sum(r["passed"] for r in records),
        "score_pct": rate(records),
        "problems_total": len(problems),
        "problems_passed": sum(r['passed'] for r in problems),
        "by_kind": by("kind"),
        "by_difficulty": by("difficulty"),
        "by_category": by("category"),
        "errors": [r["id"] for r in problems if r.get("error")],
        **_case_totals(problems),
    }


def _case_totals(records: list[dict]) -> dict:
    """Keep case totals alongside the primary individual-check score."""
    qt = [r for r in records if r["kind"] == "qtest"]
    if not qt:
        return {}
    return {"qtest_cases_passed": sum(r.get("cases_passed") or 0 for r in qt),
            "qtest_cases_total": sum(r.get("cases_total") or 0 for r in qt)}


def write_report(outdir: Path, cfg: dict, records: list[dict], summary: dict) -> Path:
    lines = []
    a = lines.append
    a(f"# litlle llm bench report - `{cfg['model']}`\n")
    a(f"- endpoint: `{cfg['base_url']}`")
    a(f"- run: {dt.datetime.now().isoformat(timespec='seconds')}")
    a(f"- temperature: {cfg['temperature']}")
    a('- prompts: as written\n')
    a(f"## Score: **{summary['passed']}/{summary['total']}  ({summary['score_pct']}%)**\n")
    if "qtest_cases_total" in summary:
        a(f"Problems fully passed: **{summary['problems_passed']}/{summary['problems_total']}**. "
          'Each qtest check is scored independently; skipped and unrun checks count as failures.\n')

    def table(title, block):
        a(f"### By {title}\n")
        a("| " + title + " | passed | total | % |")
        a("|---|---:|---:|---:|")
        for k, v in block.items():
            a(f"| {k} | {v['pass']} | {v['n']} | {v['pct']} |")
        a("")

    table("kind", summary["by_kind"])
    table("difficulty", summary["by_difficulty"])
    table("category", summary["by_category"])

    if any('checks' in r for r in records):
        a('## Individual checks\n')
        a('| number | id | problem | check | result | note |')
        a('|---:|---|---|---|---|---|')
        for check in scored_checks(records):
            if 'problem_id' not in check:
                continue
            note = (check.get('detail') or '').replace('|', '\\|').replace('\n', ' ')[:240]
            a(f"| {check['number']:03d} | {check['id']} | {check['problem_id']} | "
              f"{check['name']} | {'PASS' if check['passed'] else check['status'].upper()} | {note} |")
        a('')
    a("## Per problem\n")
    a("| id | kind | diff | result | latency | note |")
    a("|---|---|---|---|---:|---|")
    for r in records:
        note = (r.get("detail") or "").replace("|", "\\|")[:110]
        result = (f"{r['cases_passed']}/{r['cases_total']} checks" if 'checks' in r else
                  'PASS' if r['passed'] else 'FAIL')
        a(f"| {r['id']} | {r['kind']} | {r['difficulty']} | "
          f"{result} | {r.get('latency','')} | {note} |")
    a("")

    fails = [r for r in records if not r["passed"]]
    if fails:
        a("## Failures in detail\n")
        for r in fails:
            a(f"### {r['id']} ({r['difficulty']})\n")
            a(f"*{r.get('detail','')}*\n")
            a("```\n" + (r.get("extracted") or r.get("raw") or "")[:2000] + "\n```\n")
            if r.get("test_output"):
                a("hidden test output (tail):\n")
                a("```\n" + r["test_output"][-1500:] + "\n```\n")

    path = outdir / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
def parse_options(argv=None):
    ap = argparse.ArgumentParser(
        description=("litlle llm bench - benchmark Python + Bash through a local, LAN, or cloud API.\n"
                     "Start with --stream to see tokens and reasoning as the server emits them;\n"
                     "especially useful for debugging reasoning models."),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        epilog="""Precedence: built-in defaults < OPENAI_API_KEY < config file < explicit flags.
No config file is loaded unless -config/--config is supplied.
extra_body replaces the file's object; core request fields cannot be overridden there.
The server must provide Chat Completions; this does not start a model server.

Examples:
  python run_bench.py --config --stream
  python run_bench.py -config my-config.json --max-tokens 8192
  python run_bench.py --base-url http://localhost:8000/v1 --model local-model
  python run_bench.py --base-url http://192.168.1.10:8000/v1 --model local-model
  python run_bench.py --base-url https://api.example.com/v1 --model cloud-model
""")
    ap.add_argument("-config", "--config", nargs="?", const=str(ROOT / "config.json"),
                    metavar="PATH", help="load JSON file; omitted PATH means config.json beside this script")
    stream = ap.add_mutually_exclusive_group()
    stream.add_argument("--stream", action="store_true", default=None,
                        help="debug with live tokens and reasoning; forces concurrency 1 (default: off)")
    stream.add_argument("--no-stream", dest="stream", action="store_false",
                        help="disable streaming, including when enabled in the config file")
    descriptions = {
        "base_url": "API base URL including any /v1 prefix; /chat/completions is appended",
        "api_key": "Bearer API key; defaults to OPENAI_API_KEY or not-needed",
        "model": "model ID accepted by your server",
        "temperature": "non-negative sampling temperature",
        "max_tokens": "positive completion token cap (including reasoning on some servers)",
        "request_timeout": "positive HTTP socket timeout in seconds",
        "exec_timeout": "positive timeout in seconds for each Python grading subprocess",
        "concurrency": "positive number of simultaneous requests",
        "retries": "extra attempts after a transient API failure (429, 5xx, timeout)",
        "extra_body": 'JSON object of provider options, e.g. {"seed":42}; replaces file value',
    }
    for key, description in descriptions.items():
        converter = (int if key in ("max_tokens", "concurrency", "retries") else
                     float if key in ("temperature", "request_timeout", "exec_timeout") else
                     json.loads if key == "extra_body" else str)
        default_note = "" if key == "api_key" else f" (built-in: {json.dumps(DEFAULTS[key])})"
        ap.add_argument("--" + key.replace("_", "-"), type=converter, help=description + default_note)
    ap.add_argument("--only", choices=["all", "python", "bash", "qtest"], default="all",
                    help="task group to select (default: all)")
    ap.add_argument("--limit", type=int, help="run the first N selected tasks; positive integer (default: all)")
    ap.add_argument("--id", action="append",
                    help="run only these task ids (repeatable); qtest also accepts upstream names like t05-perf-dedup")
    ap.add_argument("--outdir", default=str(ROOT / "runs"),
                    help="parent directory for timestamped results (default: runs beside this script)")
    ap.add_argument("--list", action="store_true", help="list tasks and exit")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(Path(args.config) if args.config else None)
        for key in DEFAULTS:
            val = getattr(args, key, None)
            if val is not None:
                cfg[key] = val
        validate_config(cfg)
        if args.limit is not None and args.limit <= 0:
            raise ValueError("limit must be a positive integer")
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    if cfg["stream"]:
        cfg["concurrency"] = 1
    return args, cfg


def main() -> int:
    args, cfg = parse_options()

    tasks = select_tasks(args.only, args.limit, args.id)

    if args.list:
        for t, kind in tasks:
            print(f"{t['id']:<26} {kind:<7} {t['difficulty']:<7} {t['category']}")
            if kind == 'qtest':
                for check in t['checks']:
                    print(f"  {check['number']:03d} {check['id']} {check['name']}")
        count = sum(len(t['checks']) for t, kind in tasks if kind == 'qtest')
        print(f"\n{len(tasks)} tasks" + (f'; {count} checks (qtest)' if count else ''))
        return 0

    if not tasks:
        print("no tasks selected", file=sys.stderr)
        return 2

    print(f"model={cfg['model']}  endpoint={cfg['base_url']}  tasks={len(tasks)}")
    records: list[dict] = []
    workers = max(1, int(cfg.get("concurrency", 1)))

    def work(pair):
        t, kind = pair
        return run_one(cfg, t, kind)

    def show_progress(rec, index):
        if 'checks' in rec:
            print(f"[{index:>2}/{len(tasks)} problems] {rec['id']:<26} "
                  f"{rec['cases_passed']}/{rec['cases_total']} checks")
            for check in rec['checks']:
                status = 'PASS' if check['passed'] else check['status'].upper()
                print(f"  [{check['number']:03d}] {check['id']} {status} {check['name']}")
        else:
            print(f"[{index:>2}/{len(tasks)}] {rec['id']:<26} "
                  f"{'PASS' if rec['passed'] else 'FAIL'}  {rec.get('detail','')[:70]}")

    if workers == 1:
        for i, pair in enumerate(tasks, 1):
            rec = work(pair)
            records.append(rec)
            show_progress(rec, i)
    else:
        with futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for rec in pool.map(work, tasks):
                records.append(rec)
                show_progress(rec, len(records))

    order = {t["id"]: i for i, (t, _) in enumerate(tasks)}
    records.sort(key=lambda r: order[r["id"]])
    summary = summarise(records)

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_model = re.sub(r"[^A-Za-z0-9._-]+", "_", str(cfg["model"]))
    outdir = Path(args.outdir) / f"{stamp}_{safe_model}"
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "results.json").write_text(
        json.dumps({"config": {k: v for k, v in cfg.items() if k != "api_key"},
                    "summary": summary, "records": records, "checks": scored_checks(records)}, indent=2),
        encoding="utf-8",
    )
    report = write_report(outdir, cfg, records, summary)

    print("\n" + "=" * 60)
    print(f"SCORE {summary['passed']}/{summary['total']}  ({summary['score_pct']}%)")
    if "qtest_cases_total" in summary:
        print(f"  problems fully passed {summary['problems_passed']}/{summary['problems_total']}")
    for k, v in summary["by_difficulty"].items():
        print(f"  {k:<7} {v['pass']}/{v['n']}  ({v['pct']}%)")
    print(f"\nreport:  {report}")
    print(f"results: {outdir / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
