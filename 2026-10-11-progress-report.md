# Local model lab checkpoint

## Completed

- Created this private repository before installation, with durable TODO and WORKLOG. Checkouts exist on the MateBook and AI server.
- Researched Ollama, llama.cpp, vLLM and LM Studio headless against the 16 GB GPU. Installed the first two; defer vLLM until parallel-request tests justify its extra complexity.
- Verified live hardware and SSH. Official binary checksums passed. Installed versions and dependency repairs are recorded in WORKLOG.md.
- Installed and import-checked Docling, faster-whisper and yt-dlp in an isolated CUDA 12.8 Python environment. Exact package versions are tracked separately.
- Implemented ten synthetic LLM smoke cases, a streaming evaluator, five passing evaluator unit tests, and a specification for the larger personal workflow benchmark. No private conversations or personal documents are in Git.
- Generated synthetic PDF/HTML/PNG fixtures. Gallery selection, deduplication, file copying and hashes pass on both machines; image decoding passes on the server.
- Actual CPU PDF conversion preserved required invoice values/date/names. Manual review found flattened headings and table. This is an incomplete structure result, not a complete benchmark pass.

## Still pending

NVIDIA GPU compute is unavailable: Nouveau is loaded, nvidia-smi is absent, and PyTorch reports no CUDA device. Driver installation needs Rustam's local sudo authentication. Secure Boot is enabled, so coordinate any enrollment and reboot. No SSH, firewall or Tailscale settings were changed.

Weights for Qwen3.5 9B, Gemma 4 12B and gpt-oss 20B are queued sequentially outside Git. Check the live progress file and PID before assuming completion. The queue stages weights only; it does not start CPU inference or automatically run unverified GPU benchmarks.

No model has been ranked yet. No local LLM tokens/second, GPU latency, VRAM measurement, ASR accuracy, live YouTube retrieval, live Kleinanzeigen search or autonomous coding score exists. Candidate selection is based on current primary-source research, not measured winners on this hardware.

## Next steps, in order

1. Authenticate locally to install the recommended NVIDIA driver; coordinate reboot and Secure Boot if required.
2. Verify nvidia-smi, CUDA availability and runtime GPU detection. Restart the loopback Ollama process if needed.
3. Verify completed downloads and pin model digests, licenses, quantization and context settings.
4. Load one model at a time; verify actual GPU residency and log memory/use during runs. Label any CPU offload separately.
5. Measure the smoke suite, then expand to licensed multilingual audio, permitted video captions, robust PDF layouts, listing fixtures and sandboxed coding tasks. Score retrieval/tool failures separately from model reasoning.
6. Publish per-task quality, correct-result wall time, generation speed and memory. Choose a default and a fast fallback from these results.

OPERATIONS.md contains paths, commands and safety boundaries. Processes are user-owned, not reboot-persistent services. Download logs/progress live under /home/lab/.cache/rain-model-lab; weights are under /home/lab/models/ollama.
