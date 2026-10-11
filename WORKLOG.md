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

## 2026-10-11: repository and installation checkpoint

Created rust-rain/rain-model-lab with PRIVATE visibility and pushed initial commit 835ec25 before installation. Local checkout is /home/dev/code/rain-model-lab. Server checkout is /home/lab/code/rain-model-lab, transferred with a Git bundle; GitHub credentials were not copied to the server.

Benchmark evaluator verification: Python syntax check, fixture self-check and five unit tests pass locally; fixture self-check passes on the server. Tests cover malformed output, fenced JSON, incomplete streaming responses and cached prompt token accounting. No model-quality claims follow from these unit tests.

uv 0.13.0 installed at /home/lab/.local/opt/uv-0.13.0 and linked at ~/.local/bin/uv. Official asset SHA256 verified: 1468ebd5a5541121837c5a2817b9972ba6090fa6caa3d142620850a47fb75154.

Ollama/llama.cpp binary installation is in progress. Isolated Python 3.12 workflow environment installation is also in progress, selecting PyTorch from the CUDA 12.8 index before installing Docling, faster-whisper and yt-dlp. No successful installation is claimed until the version/import checks pass.

Ollama v0.40.3 subsequently installed successfully. Official Linux asset SHA256 verified: ce6f8b671a699bf1ebafb28d60dbbabf4f37b30b499145fa308a8ba72de021d6. Client version and local API /api/version both report 0.40.3. Started as a user process with loopback binding 127.0.0.1:11434, one parallel request and at most one loaded model. Models go to ~/models/ollama, outside Git. This is not a reboot-persistent service; user linger remains disabled. No inference yet.

Generated six original fixture files plus their reference/hash manifest. The image workflow selected exactly car-a.png and car-b.png, excluded duplicate/logo/thumbnail links, copied the files and verified hashes locally. It tests a synthetic local gallery, not live Kleinanzeigen access or actual car-image understanding. A Docling content-preservation check is implemented but not yet run. Its initialization/download time is deliberately labelled cold plumbing time, not a GPU speed result.
