# Live benchmark preparation — 2026-11-15

This is a preparation checkpoint, not a model-quality comparison. No candidate has yet completed a model smoke test or GPU benchmark in this run.

## Observed state
- Host: ai-home-server, Ubuntu 26.04.1 LTS; active kernel 7.0.0-14-generic.
- NVIDIA RTX 4060 Ti 16 GB present; initially Nouveau/Nova loaded, NVIDIA driver absent.
- Approximately 30 GiB RAM; approximately 357 GiB root disk available before preparation.
- Original `/home/lab/code/rain-model-lab` checkout clean at `f174357`, matching fetched GitHub main. Unchanged by this preparation.
- Separate working checkouts established on Dell and under `/home/agent/Desktop/code/rain-model-lab` on the server. Code transferred by Git bundle, not by copying GitHub credentials.
- Governing rain-os README, PRINCIPLES, INVENTORY and DECISIONS read from current private GitHub checkout. No unrelated private-life documents loaded or sent to the worker.
- Ollama client/API verified at 0.40.3; existing start_ollama.py reused as lab, bound only to 127.0.0.1:11434. No boot service or network exposure added. No model loaded during inventory.
- llama.cpp reports 0.6.0-dev, build 11429, commit d81235049.

## Existing downloaded artifacts, verified with live /api/tags and /api/show

| Model | Quantization | Artifact bytes | Full Ollama digest |
|---|---|---:|---|
| qwen3.5:9b | Q4_K_M | 6,550,825,550 | 56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90 |
| gemma4:12b | Q4_K_M | 8,021,618,941 | 6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b |
| gpt-oss:20b | MXFP4 | 13,793,441,566 | f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe |

All three expose Apache-2.0 license text locally; upstream model cards corroborate the license. These sizes are artifact sizes, not observed inference VRAM usage. API metadata is preserved in `2026-11-15-model-inventory.json`.

## GPU preparation performed
Ubuntu's current hardware recommendation is NVIDIA 595 open. Simulated package changes first, then installed only the headless compute stack and Ubuntu-prebuilt signed modules, with recommended desktop dependencies omitted:

`nvidia-headless-no-dkms-595-open nvidia-utils-595 linux-modules-nvidia-595-open-generic`

- Compute driver version: 595.99.02.
- Module package targets kernel 7.0.0-43-generic, which was already installed before this work.
- Module signer verified: `Canonical Ltd. Kernel Module Signing`.
- Secure Boot remains enabled. No MOK enrollment, DKMS build, Secure Boot disablement or reboot performed.
- No package removals or unrelated package upgrades in the simulated plan; eleven new packages installed. Service restarts deferred using NEEDRESTART_MODE=l.
- `nvidia-smi` is now installed but cannot communicate with a loaded NVIDIA driver while the old kernel/Nouveau remain active. This is not GPU readiness.
- Ray's authorization for a coordinated reboot is pending. No reboot may be inferred from elapsed time.

## 27B experiment
Official Qwen3.8-27B weights and Apache-2.0 model card are available. The Ollama library tag `qwen3.8:27b` resolves to Q4_K_M GGUF, architecture qwen35, with a runtime requirement of 0.32.12; installed Ollama 0.40.3 satisfies that version constraint. Actual inference compatibility is still unverified.

Registry model layer: 16,810,714,464 bytes; vision projector: 931,146,016 bytes. The model layer alone exceeds 16 GB VRAM, so CPU/RAM offloading is expected, not a full-GPU claim. Start with a conservative 2K–4K context after GPU setup. Official transformer weights are not downloaded.

One resumable download queue was started; it uses the existing project's downloader with an isolated dated status directory under lab's cache. Original download state and existing blobs are preserved. Completion is not yet claimed.

## Evaluation preparation
- Existing five runner unit tests passed; original ten-case reference self-check passed.
- Six supplementary synthetic coding-reasoning, mock-tool and multilingual/document-grounding cases added separately; their reference self-check passed.
- Six separate manual-review tasks cover DE/EN/RU/UK writing, grounded summary and Python function generation. They require actual raw-output review and are not automatically scored by exact match.
- Original dataset preserved unchanged. These are model-only tests, not ASR, PDF conversion or an end-to-end agent benchmark.
- Antigravity CLI is working and authenticated. A bounded harness-improvement job runs in the isolated server checkout with project file access and specific test commands; no sudo, commits, pushes or package changes delegated. Parent review is required before using its code.

## Resume conditions
Finish and review harness changes; coordinate reboot; restart the localhost runtime if needed; verify NVIDIA module, nvidia-smi and actual model GPU usage. Then run per-model smoke tests before full measurement. Preserve failures and partial runs. Do not recommend a winner before measurements and review.

## Primary sources checked
- https://documentation.ubuntu.com/server/how-to/graphics/install-nvidia-drivers/
- https://huggingface.co/Qwen/Qwen3.5-9B
- https://huggingface.co/google/gemma-4-12B
- https://developers.openai.com/api/docs/models/gpt-oss-20b
- https://huggingface.co/Qwen/Qwen3.8-27B
- https://ollama.com/library/qwen3.8:27b
