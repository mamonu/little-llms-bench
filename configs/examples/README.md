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

## Make a private copy

Run these commands from the repository root in PowerShell. Choose a new
destination name so you keep any configs you already use:

```powershell
New-Item -ItemType Directory -Force .\configs\local\my-models | Out-Null
Copy-Item .\configs\examples\strata-qwen4.json .\configs\local\my-models\strata-qwen4.json
```

Customize the private copy. If your server requires a key, put it in that copy's
`api_key` field. Keep real keys, passwords and authorization headers out of the
example files.

## Run benchmarks

Run the original 20 Python and 10 Bash problems:

```powershell
.\run_bench.bat --config .\configs\local\my-models\strata-qwen4.json --limit 30 --outdir .\runs\strata
```

Run all 15 qtest coding problems, scored as 171 individual checks, with more
room for multi-file answers:

```powershell
.\run_bench.bat --config .\configs\local\my-models\strata-qwen4.json --only qtest --max-tokens 16384 --outdir .\runs\strata\qtest
```

Use the corresponding private copy and a different output folder for FreeToken
or LM Studio. For Python installations without `py` or `python` on PATH, set
the launcher's `PYTHON` variable to your Python executable path.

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
