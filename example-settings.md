# Example settings

How to point the bench at different LLM back ends. Every back end is the same
thing to the runner: an OpenAI-compatible **Chat Completions** base URL, a model
ID, and a Bearer key. Nothing else changes.

Precedence: **built-in defaults < `OPENAI_API_KEY` < config file < explicit flags**.

The runner supports Windows, macOS and Linux with Python 3.10+. The `sh`
examples below use `python3`; on Windows use `py -3` or your Python 3 command.
The configuration files use the same JSON format on every platform. The local
[config examples](configs/examples/README.md) include copy and launcher commands
for both PowerShell and Unix shells.

```sh
python3 run_bench.py --config configs/examples/lmstudio-oss20b.json --stream
```

The example above is included in the repository; personal files under
`configs/local/` and `configs/cloud/` are ignored. Copy an example before editing.

```powershell
.\run_bench.bat --config .\configs\examples\lmstudio-oss20b.json --stream
```

## 1. LM Studio (same machine)

This example assumes LM Studio serves on `127.0.0.1:1234` without authentication.
Match the port, authentication and model ID to your server settings.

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
  "api_key": "YOUR_GEMINI_API_KEY",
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

Save the JSON to your own ignored file such as
`configs/cloud/gemini/gemini2.5.json`, creating its parent directories first.
Replace `YOUR_GEMINI_API_KEY` in that private copy with your key. The directory
is not included in a fresh clone, and these examples do not require environment
variables for authentication.

```sh
# macOS / Linux
python3 run_bench.py --config configs/cloud/gemini/gemini2.5.json --stream
```

```powershell
# Windows PowerShell
.\run_bench.bat --config .\configs\cloud\gemini\gemini2.5.json --stream
```

Swap `model` for whichever Gemini model you want (`gemini-3.5-flash-lite`, etc.);
everything else stays the same.

Keep real keys in your private copies. `.gitignore` covers `/config.json`,
`/config.local.json`, `/configs/local/` and `/configs/cloud/`. Only the three
reviewed JSON files and README under `configs/examples/` are allowed through
the config ignore rules. Ignore rules do not protect files already tracked or
added with `git add -f`; review staged changes before committing.

## 4. No file at all

Every config key has a matching flag (`request_timeout` → `--request-timeout`),
so a one-off run needs nothing on disk:

```sh
python3 run_bench.py --base-url http://localhost:8000/v1 --model your-model --max-tokens 8192
```

## Smoke test a new endpoint

```sh
python3 run_bench.py --config path/to/your-config.json --only bash --limit 1 --stream
```

```powershell
.\run_bench.bat --config .\path\to\your-config.json --only bash --limit 1 --stream
```

One bash task, one request, live tokens — enough to prove the URL, key and model
ID are right before committing to a full run.
