# Example settings

How to point the bench at different LLM back ends. Every back end is the same
thing to the runner: an OpenAI-compatible **Chat Completions** base URL, a model
ID, and a Bearer key. Nothing else changes.

Precedence: **built-in defaults < `OPENAI_API_KEY` < config file < explicit flags**.

```sh
python run_bench.py --config configs/local/lmstudio/oss20/config.json --stream
```

## 1. LM Studio (same machine)

LM Studio serves on `127.0.0.1:1234` and ignores the key.

```json
{
  "base_url": "http://127.0.0.1:1234/v1",
  "api_key": "not-needed",
  "model": "gpt-oss-20b",
  "temperature": 0.0,
  "max_tokens": 4096,
  "request_timeout": 1800,
  "exec_timeout": 15,
  "concurrency": 1,
  "stream": true,
  "extra_body": {
    "stream_options": { "include_usage": true }
  }
}
```

`model` is the model ID as LM Studio lists it. The long `request_timeout` is
there because a big model on a busy GPU can think for minutes.

## 2. koboldcpp (another box on the LAN)

Same idea, but the host is the machine actually running the model, and the port
is koboldcpp's `5001`.

```json
{
  "base_url": "http://192.168.1.216:5001/v1",
  "api_key": "not-needed",
  "model": "koboldcpp/qwen2.5-coder-7b-instruct-q5_k_m",
  "temperature": 0.0,
  "max_tokens": 4096,
  "request_timeout": 1800,
  "exec_timeout": 15,
  "concurrency": 1,
  "stream": true,
  "extra_body": {
    "stream_options": { "include_usage": true }
  }
}
```

The server has to be listening on a reachable interface, not just loopback.
Use the LAN IP, not `localhost`.

## 3. Cloud: Google Gemini

Gemini exposes an OpenAI-compatible endpoint, so no adapter is needed — just a
different base URL and a real key.

```json
{
  "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
  "model": "gemini-2.5-flash",
  "temperature": 0.0,
  "max_tokens": 4096,
  "request_timeout": 300,
  "exec_timeout": 15,
  "concurrency": 1,
  "stream": true,
  "extra_body": {
    "stream_options": { "include_usage": true }
  }
}
```

Note there is **no `api_key` line**. That is deliberate: with the key omitted
from the file, the runner falls back to the environment.

```sh
# macOS / Linux
export OPENAI_API_KEY="your-gemini-api-key"
python run_bench.py --config configs/cloud/gemini/gemini2.5.json --stream
```

```bat
rem Windows (Command Prompt)
set OPENAI_API_KEY=your-gemini-api-key
python run_bench.py --config configs\cloud\gemini\gemini2.5.json --stream
```

Swap `model` for whichever Gemini model you want (`gemini-3.5-flash-lite`, etc.);
everything else stays the same.

> **Keep keys out of `configs/cloud/`.** `.gitignore` covers `/config.json`,
> `/config.local.json` and `/configs/local/`, but **not** `/configs/cloud/` — a
> key pasted into a file there is committable. Use `OPENAI_API_KEY`, or
> `--api-key`, or keep the keyed file under an ignored path.

## 4. No file at all

Every config key has a matching flag (`request_timeout` → `--request-timeout`),
so a one-off run needs nothing on disk:

```sh
python run_bench.py --base-url http://localhost:8000/v1 --model your-model --max-tokens 8192
```

## Smoke test a new endpoint

```sh
python run_bench.py --config <your-config.json> --only bash --limit 1 --stream
```

One bash task, one request, live tokens — enough to prove the URL, key and model
ID are right before committing to a full run.
