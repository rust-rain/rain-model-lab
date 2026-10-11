# Resume and operate the lab

Read TODO.md and the last WORKLOG.md entry first. Check live state before repeating work. Installation and model downloads are not completed benchmarks.

## Locations and access

- MateBook WSL checkout: /home/dev/code/rain-model-lab
- Server checkout: /home/lab/code/rain-model-lab
- SSH from this WSL environment: /mnt/c/Windows/System32/OpenSSH/ssh.exe ai-home-server
- User binaries: /home/lab/.local/bin
- Workflow Python: /home/lab/.local/opt/rain-model-workflows/bin/python
- Model files: /home/lab/models/ollama, never committed
- Logs/download state: /home/lab/.cache/rain-model-lab

The server checkout was transferred by Git bundle. No GitHub token was copied there. Use a fresh bundle from the MateBook to fast-forward it while server GitHub access remains unconfigured; inspect both Git statuses first.

## GPU blocker

Nouveau was loaded and nvidia-smi absent at the initial check. Ubuntu recommends nvidia-driver-595-open. Rustam must authenticate in his own SSH terminal for:

    sudo ubuntu-drivers install nvidia:595-open

Secure Boot is enabled. Review any key-enrollment requirement and coordinate reboot with Rustam; do not reboot or bypass Secure Boot silently. Verify nvidia-smi and torch.cuda.is_available() afterward. Do not run GPU comparisons while either fails.

## Ollama

start_ollama.py starts a detached user process bound only to 127.0.0.1:11434. It refuses to replace an occupied port. It is not a boot service; process survival across logout/reboot is not guaranteed. Inspect ~/.cache/rain-model-lab/ollama.log and ollama.pid. Do not expose this unauthenticated API on the network.

    curl -fsS http://127.0.0.1:11434/api/version
    curl -fsS http://127.0.0.1:11434/api/tags

pull_models.py stages Qwen3.5 9B, Gemma 4 12B and gpt-oss 20B sequentially without inference. Downloads require substantial bandwidth and roughly 30 GB of weights. Progress is saved to ~/.cache/rain-model-lab/model-downloads.json. If interrupted, verify the process and API, then rerun: Ollama reuses downloaded blobs. Never start duplicate queues. Downloaded is not the same as verified full-GPU deployment.

## Verification and benchmarks

    python3 -m unittest -v test_runner.py
    python3 runner.py --self-check
    python3 workflow_check.py images
    /home/lab/.local/opt/rain-model-workflows/bin/python workflow_check.py pdf --device cpu

The PDF CPU command is an explicitly labelled installation check. It may download Docling model weights on first use. Use --device cuda only after driver verification; it refuses silent CPU fallback. Review exported Markdown as well as the basic required-string check.

For actual LLM runs, read the benchmark specification. Pin /api/tags digests and /api/show settings, save GPU telemetry, unload other models, and verify /api/ps GPU memory. A runtime can silently offload layers to system RAM. gpt-oss 20B is particularly tight on 16 GB VRAM. Never call such a run fully GPU-resident without evidence.

faster-whisper requires CUDA 12 cuBLAS and cuDNN 9. The isolated environment supplies them; set its library paths before starting Python if the loader cannot find them. Do not substitute arbitrary system CUDA packages. yt-dlp prefers existing permitted captions; use speech recognition only for a permitted audio fallback. No live website bypass, login, email sending or untrusted code execution belongs to these initial fixtures.

Results and logs are ignored by Git by default. Commit reviewed, non-sensitive summaries and reproducibility metadata explicitly. Model weights, passwords, access tokens and raw private conversations stay out of Git.
