# Work log

## 2026-10-11: start and preparation

Rustam requested two or three local model tools, strong models fitting his 16 GB GPU, and a personal speed/quality benchmark with durable progress in Git. Initial terminal execution failed, so preparation was checkpointed in rain-os/projects/local-model-lab before research. Elevated host execution later succeeded.

A targeted sample of accessible tasks supported transcription, car comparisons, email triage, document extraction, multilingual writing and coding as benchmark categories. Only synthetic examples and category descriptions are committed, never raw private chat documents.

Primary-source research selected Ollama and llama.cpp first, vLLM conditionally. Model candidates are Qwen3.5 9B, Gemma 4 12B and gpt-oss 20B. Larger newer 27B candidates are excluded from the initial full-GPU group because model size alone is not runtime memory.

Live Windows SSH to ai-home-server succeeded. GPU PCI ID is 10de:2805 (RTX 4060 Ti 16 GB), Nouveau loaded; nvidia-smi missing. Server Ubuntu 26.04 / kernel 7.0.0-14-generic; about 30 GiB RAM and 418 GiB disk free. sudo -n true failed because authentication is required. Secure Boot enabled. ubuntu-drivers recommends nvidia-driver-595-open.

Rustam was asked for local driver installation, with no password shared and no reboot yet. No firewall, SSH or Tailscale configuration was modified.

The native Windows gh did not see the WSL login. A temporary Linux GitHub CLI v2.102.0 successfully reused /home/dev/.config/gh authentication, without copying its token to the server or repository.

Runtime release metadata resolved:
- Ollama v0.40.3, official Linux amd64 tar.zst plus sha256sum.txt.
- llama.cpp official v0.6.0 release points to nightly b11429; select the CUDA 12.8 x64 binaries and matching runtime bundle for broad driver compatibility.
- uv 0.13.0, official Linux x86_64 tarball and SHA256.
These are selected download versions, not installed-state claims.

No model inference, GPU timing or end-to-end benchmark has run yet.
