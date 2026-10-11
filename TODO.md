# To-do

Last checkpoint: 2026-10-11. Status: both runtimes and workflow helpers installed and checked; NVIDIA driver needs local sudo authentication. No GPU benchmarks yet.

## Done

- [x] Read rain-os inventory, principles and decisions.
- [x] Save a first GitHub checkpoint before research.
- [x] Inspect a targeted sample of accessible ChatGPT task history.
- [x] Research runtime options, model cards, licenses and memory feasibility.
- [x] Create synthetic smoke cases and draft workflow specification.
- [x] Restore host command execution using sandbox escalation.
- [x] Confirm SSH authentication and inspect live GPU, RAM, disk, OS, driver and sudo.
- [x] Create dedicated private rain-model-lab repository.

## Next actions

- [x] Save and push this initial repository checkpoint before installation.
- [x] Verify runner syntax, five evaluator tests and fixture self-check locally; fixture self-check also passes on server.
- [x] Install user-local Ollama and llama.cpp with pinned versions and checksums.
- [x] Install isolated Python helper environment; verify Docling, faster-whisper and yt-dlp imports/versions.
- [x] Repair PyTorch/torchvision CUDA-wheel mismatch; actual CPU PDF conversion check passes.
- [x] Start Ollama 0.40.3 on 127.0.0.1:11434 and verify /api/version. No model inference yet.
- [ ] Download Qwen3.5 9B and Gemma 4 12B; pin digests.
- [ ] Download gpt-oss 20B only after memory and disk checks.
- [ ] Complete NVIDIA driver installation after Rustam authenticates locally.
- [ ] Coordinate any required reboot/Secure Boot enrollment; verify nvidia-smi afterward.
- [ ] Verify true GPU residency; stop/unload competing models before measurements.
- [ ] Run smoke cases and measured latency tests on each shortlisted model.
- [ ] Generate/source synthetic or permitted PDF, HTML, image and audio fixtures with reference answers and hashes.
- [x] Generate PDF, HTML and PNG mechanics fixtures with reference hashes; local image workflow passes.
- [ ] Improve PDF fixture column/grid layout and evaluate structure; first Docling output preserves values but flattens headings/table.
- [ ] Implement and run actual transcription, PDF, listing, image, email, multilingual and coding workflow tests.
- [ ] Compare matching model artifacts across Ollama and llama.cpp.
- [ ] Consider isolated vLLM installation if parallel request tests add useful evidence.
- [ ] Save reviewed results and recommendations with limitations.
- [x] Update and push rain-os inventory with verified installed tools, GPU blocker and project link; preserve existing Custom Instructions edits.

## Blockers and resume order

The local sandbox process launcher is broken, but elevated host execution works; use that route for the relevant commands. Server SSH works through /mnt/c/Windows/System32/OpenSSH/ssh.exe.

GPU compute is blocked by a missing NVIDIA driver and password-required sudo. Rustam has been asked to run sudo ubuntu-drivers install nvidia:595-open in his own SSH terminal, and to report any Secure Boot key enrollment prompt before rebooting. Do not request or store his password.

Continue user-local installation and repository work while waiting. Record command outcomes and downloaded revisions in WORKLOG.md. Do not call CPU-only timings GPU results. Do not repeat installation steps already marked done; verify first.

Runtime setup no longer needs repeating. Inspect ~/.cache/rain-model-lab/model-downloads.json and the recorded PID to distinguish a live queue from an interrupted one. The queue is resumed after the dependency/PDF checks. Keep the server running; download/process persistence across reboot is not configured. Next human-dependent step is the NVIDIA driver; after that coordinate reboot, restart Ollama if necessary, verify CUDA and GPU residency, then measure models one at a time.
