# Local model config examples

These three reviewed examples contain no real API credentials. They use
`"api_key": "not-needed"` for local servers that do not require authentication.
No environment-variable setup is required.

| Example | Server | Model ID |
|---|---|---|
| `freetoken-qwen4.json` | FreeToken, port 1919 | `Qwen4-35B-A3B-NVFP4` |
| `strata-qwen4.json` | Strata, port 47831 | `qwen4-35b-a3b-ud-q4_k_xl` |
| `lmstudio-oss20b.json` | LM Studio, port 1234 | `gpt-oss-20b` |

Start the model in its inference app first. Check that `base_url` and `model`
match the app's API settings; Strata's port may differ between installations.
The runner appends `/chat/completions` to the base URL.

The benchmark client runs on Windows, macOS and Linux with Python 3.10+.
These examples describe API connections; use an inference app and model build
available for your operating system. For a server on another machine, replace
`127.0.0.1` with that machine's reachable address.

## Make a private copy

Run the commands for your shell from the repository root. Choose a new
destination name so you keep any configs you already use.

**Windows PowerShell:**

```powershell
New-Item -ItemType Directory -Force .\configs\local\my-models | Out-Null
Copy-Item .\configs\examples\strata-qwen4.json .\configs\local\my-models\strata-qwen4.json
```

**macOS / Linux (sh, Bash or zsh):**

```sh
mkdir -p configs/local/my-models
cp -n configs/examples/strata-qwen4.json configs/local/my-models/strata-qwen4.json
```

`cp -n` keeps an existing destination file; choose another filename if you
want a fresh copy.

Customize the private copy. If your server requires a key, put it in that copy's
`api_key` field. Keep real keys, passwords and authorization headers out of the
example files.

## Run benchmarks

Run the original 20 Python and 10 Bash problems:

**Windows PowerShell:**

```powershell
.\run_bench.bat --config .\configs\local\my-models\strata-qwen4.json --limit 30 --outdir .\runs\strata
```

**macOS / Linux:**

```sh
./run_bench.sh --config configs/local/my-models/strata-qwen4.json --limit 30 --outdir runs/strata
```

Run all 15 qtest coding problems, scored as 171 individual checks, with more
room for multi-file answers:

**Windows PowerShell:**

```powershell
.\run_bench.bat --config .\configs\local\my-models\strata-qwen4.json --only qtest --max-tokens 16384 --outdir .\runs\strata\qtest
```

**macOS / Linux:**

```sh
./run_bench.sh --config configs/local/my-models/strata-qwen4.json --only qtest --max-tokens 16384 --outdir runs/strata/qtest
```

Use the corresponding private copy and a different output folder for FreeToken
or LM Studio. The Windows launcher tries `py -3`, then `python`; the Unix shell
launcher uses `python3`. Both need Python 3.10 or newer.

If a downloaded archive lost the shell launcher's executable permission, run
`chmod +x run_bench.sh` once, or use `sh ./run_bench.sh` with the same arguments.
You can also invoke the runner directly with `python3 run_bench.py` on
macOS/Linux or `py -3 run_bench.py` on Windows, followed by the same flags.

For a Python installation outside PATH, optionally choose its executable:

**Windows PowerShell** (replace the example path):

```powershell
$env:PYTHON = "C:\path\to\python.exe"
.\run_bench.bat --config .\configs\local\my-models\strata-qwen4.json --list
```

**macOS / Linux** (replace the example path):

```sh
PYTHON="/path/to/python3" ./run_bench.sh --config configs/local/my-models/strata-qwen4.json --list
```

The Qwen examples disable thinking through `chat_template_kwargs`; providers
may handle this option differently. The OSS20B example retains its reasoning
behavior, so reasoning also needs room within the token budget. Engine startup
settings such as the MoE backend and KV cache format belong in the inference
app rather than these portable request examples.

## What Git includes

Only this README and the three named JSON examples are allowed through the
config ignore rules. `configs/local/`, `configs/cloud/` and other files under
`configs/` stay ignored, including new files added beside these examples.

Ignore rules do not protect a file that has already been tracked or is added
with `git add -f`. Review staged changes before committing.
