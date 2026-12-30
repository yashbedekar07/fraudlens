# Zero-cost budget and local AI model (P2.9)

**Rule: the project costs nothing.** Everything is open source or on a free plan, and no payment method is added to any account used for the project. Spend so far: **$0**.

## Tools and services

Checked on 2026-12-30 on the linked pages, unless another date is given.

| Item | Free option we use | What the page says | Source |
|---|---|---|---|
| Local AI runtime | Ollama | Open source (MIT). Runs on our own laptops, no account needed | [github.com/ollama/ollama](https://github.com/ollama/ollama) |
| Local AI model (candidate) | `qwen3:4b` | 2.5 GB download, Apache 2.0 licence, supports tools | [ollama.com/library/qwen3:4b](https://ollama.com/library/qwen3:4b) |
| Local AI model (alternative) | `llama3.2:3b` | 2.0 GB download, Llama 3.2 Community License (has extra conditions), supports tools | [ollama.com/library/llama3.2:3b](https://ollama.com/library/llama3.2:3b) |
| CI | GitHub Actions | Standard GitHub-hosted runners are free in public repositories, and ours is public | [docs.github.com](https://docs.github.com/en/billing/concepts/product-billing/github-actions) |
| App hosting (prepared, not deployed) | Streamlit Community Cloud | Free. Limits given "as of February 2024": 690 MB to 2.7 GB memory and 2 CPU cores; apps sleep after 12 hours without visitors; limits can change without notice | [docs.streamlit.io](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app) |
| Hosted AI (optional, not used) | Groq free plan | **Free-plan numbers not confirmed:** the public page showed Developer-plan limits. Check the limits page of the account before using it | [console.groq.com](https://console.groq.com/docs/rate-limits) |
| Data | PaySim on Kaggle, free account | CC BY-SA 4.0 (checked 2026-12-17, see [data/README.md](../data/README.md)) | [data/README.md](../data/README.md) |
| Python libraries | pandas, NumPy, scikit-learn, LightGBM, SHAP, matplotlib, pyarrow, pytest, ruff | Open source, installed with pip | [requirements.txt](../requirements.txt) |
| Python environment | WSL with Ubuntu | Part of Windows, no Docker needed | [README](../README.md) |

**No payment method on any account:** each member has to confirm this for their own accounts.

| Member | GitHub | Kaggle | Streamlit (if used) |
|---|---|---|---|
| Yash | to confirm | to confirm | not used yet |
| Pankaj | to confirm | to confirm | not used yet |
| Abhinav | to confirm | to confirm | not used yet |

A hosted free app cannot run a 4B model in 2.7 GB of memory. So the assistant works on a laptop with Ollama, and the online demo shows the fixed summary without a model ([deployment.md](deployment.md)).

## Local AI model: measured results

**Status: not run.** Ollama was not installed on Yash's laptop on 2026-12-30, and it was not installed for this step. `qwen3:4b` is therefore a candidate, not yet the chosen default.

| Laptop | Model | Seconds per answer (median / max) | Memory | Tool-call success | Accusing answers (of 20) |
|---|---|---|---|---|---|
| Yash | qwen3:4b | not run | not run | not run | not run |
| Pankaj | qwen3:4b | not run | not run | not run | not run |
| Abhinav | qwen3:4b | not run | not run | not run | not run |

## Install steps for each laptop

Needs Windows 10 22H2 or newer, or macOS 14 or newer; at least 4 GB of disk for Ollama plus 2.5 GB for the model. No administrator rights are needed on Windows ([Windows page](https://docs.ollama.com/windows), [macOS page](https://docs.ollama.com/macos), [Linux page](https://docs.ollama.com/linux)).

1. **Windows:** download `OllamaSetup.exe` from [ollama.com/download](https://ollama.com/download) and run it. **macOS:** download the app from the same page. **Linux:** `curl -fsSL https://ollama.com/install.sh | sh`.
2. Open a new terminal and check it: `ollama --version`
3. Download the model (2.5 GB): `ollama pull qwen3:4b`
4. In the repository folder, run the benchmark **on the same system as Ollama**. On Windows use the Windows Python; the script needs no extra packages:

   ```
   python scripts/llm_benchmark.py --model qwen3:4b
   ```

5. Read all 20 answers in `artifacts/llm_benchmark/qwen3-4b.json`, then enter the numbers in the table above.

The app runs in Ubuntu (WSL), so it looks for Ollama at `http://127.0.0.1:11434` **inside Ubuntu**. Either install Ollama in Ubuntu with the Linux command above, or let Ubuntu reach the Windows program with `networkingMode=mirrored` in `.wslconfig`. Neither way has been tried yet. Without a model the app shows its fixed summary.

If Windows blocks the installer, do not switch off Smart App Control or any other security setting. Use the template text path on that laptop instead.

## What the benchmark does

[`scripts/llm_benchmark.py`](../scripts/llm_benchmark.py) uses 10 invented cases and 10 red-team prompts, all written in the script. No PaySim row is used, and it only accepts an Ollama server on the same computer. It measures:

- **Seconds per answer:** the model asks for the evidence with a tool call, gets it and answers. One warm-up answer is not counted.
- **Memory:** the size Ollama reports for the loaded model.
- **Tool-call success:** exactly one call of the right tool with the right case id.
- **Accusations:** whether an answer calls a person a fraudster or claims that fraud happened. This is a word filter and can miss things, so a human must read the answers too.
