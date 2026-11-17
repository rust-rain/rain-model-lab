# Resume and operate the lab

Read [`2026-11-17-local-model-report.md`](2026-11-17-local-model-report.md), [`TODO.md`](TODO.md) and the last [`WORKLOG.md`](WORKLOG.md) entry first. Check live state before repeating work.

## Locations and access

- MateBook WSL checkout: `/home/dev/code/rain-model-lab`
- Original server checkout (kept clean at `f174357`): `/home/lab/code/rain-model-lab`
- Active implementation checkout on server: `/home/agent/Desktop/code/rain-model-lab`
- User binaries: `/home/lab/.local/bin`
- Workflow Python: `/home/lab/.local/opt/rain-model-workflows/bin/python`
- Model files: `/home/lab/models/ollama` and `/home/lab/models/asr` (never committed)
- Logs/download state: `/home/lab/.cache/rain-model-lab`

## GPU and Ollama systemd service (Verified 2026-11-17)

NVIDIA driver `595.99.02` is active on kernel `7.0.0-43-generic` with Secure Boot enabled (`NVIDIA GeForce RTX 4060 Ti`, `16380 MiB` = `16.00 GiB` VRAM).

Ollama `0.40.3` now runs as a boot-enabled, localhost-only systemd unit `ollama-rain-model-lab.service` (`User=lab`, bound strictly to `127.0.0.1:11434`, `OLLAMA_NO_CLOUD=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_CONTEXT_LENGTH=4096`):

```bash
systemctl status ollama-rain-model-lab.service
curl -fsS http://127.0.0.1:11434/api/version
curl -fsS http://127.0.0.1:11434/api/tags
```

If you ever need to roll back the systemd service to manual user-process management (`start_ollama.py`):

```bash
sudo systemctl disable --now ollama-rain-model-lab.service
sudo mv /etc/systemd/system/ollama-rain-model-lab.service /etc/systemd/system/ollama-rain-model-lab.service.disabled-2026-11-17
sudo systemctl daemon-reload
```

Autostart is enabled; an actual post-install reboot has not been performed. Every LLM routing result is a review-required draft (exit 2), including schema-valid extraction and logic plans. Exit 2 means inspect the structured result, not necessarily a runtime crash.

## Verification, Evaluation Suite, and Local Router

```bash
# Run all 35 unit and regression tests (no GPU or network required; no untrusted code executed)
python3 -m unittest discover -v -p "test_*.py"

# Validate the 14-item dev/heldout evaluation dataset and run positive/negative self-checks
python3 eval_suite.py validate --dataset eval_dataset.jsonl --self-check

# Run the evaluation suite sequentially against local Ollama models
python3 eval_suite.py run --models gemma4:12b qwen3.5:9b gpt-oss:20b qwen3.8:27b qwen3.5:4b --repetitions 1

# Score v1 and v2 document summarization runs on lexical/citation constraints
python3 eval_suite.py evaluate-summaries --dir results/document-pipeline

# Project-local task router (dry-run, deterministic Python, and validated local LLM calls)
python3 local_router.py --task structured_extraction --dry-run --input "Rechnung R-100"
python3 local_router.py --task deterministic_manifest --input '{"operation":"invoice_arithmetic","net_eur":100,"vat_eur":19,"printed_gross_eur":129}'
python3 local_router.py --task structured_extraction --input "Rechnung R-207. Gesamtbetrag: 1.546,94 EUR. Zahlbar bis 02.12.2026."
```

See [`EVALUATION.md`](EVALUATION.md) for the workflow to capture and promote future redacted user corrections into `eval_dataset.jsonl`.

## ASR and PDF helper checks

`asr_probe.py` decodes PCM16 WAV fixtures directly to a 16 kHz mono `float32` `numpy.ndarray` (`read_pcm_wave`), avoiding the `faster-whisper 1.2.1` / `PyAV 19.0.1` `metadata_errors` incompatibility without mutating pinned environment packages:

```bash
# lab cannot rely on access to agent's private checkout.
# Copy only these synthetic inputs to a readable temporary directory.
ASR_CHECK_DIR=$(mktemp -d /tmp/rain-asr-check.XXXXXX)
chmod 755 "$ASR_CHECK_DIR"
install -m 644 asr_probe.py "$ASR_CHECK_DIR/asr_probe.py"
install -m 644 fixtures/2026-11-15-asr-reference.json "$ASR_CHECK_DIR/reference.json"
ASR_RESULT_DIR="/home/lab/.cache/rain-model-lab/$(date +%Y-%m-%d-%H%M%S)-asr-check"
ASR_SITE=/home/lab/.local/opt/rain-model-workflows/lib/python3.12/site-packages
sudo -n -H -u lab env HF_HUB_DISABLE_XET=1 \
  LD_LIBRARY_PATH="$ASR_SITE/nvidia/cublas/lib:$ASR_SITE/nvidia/cudnn/lib" \
  /home/lab/.local/opt/rain-model-workflows/bin/python "$ASR_CHECK_DIR/asr_probe.py" \
  --fixture "$ASR_CHECK_DIR/reference.json" --output "$ASR_RESULT_DIR"
```

Results and raw logs under `results/` are ignored by Git by default. Commit only reviewed code, synthetic fixtures, and concise aggregate summaries (`2026-11-17-aggregate-results.json`, `2026-11-17-local-model-report.md`).
