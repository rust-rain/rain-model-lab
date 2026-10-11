# rain-model-lab

Private experiments and personal workflow benchmarks for Rustam Rainchuk's ai-home-server.

Start with TODO.md and WORKLOG.md when resuming. Research and benchmark specifications explain the choices; never infer deployed state from a plan.

## Hardware

Live SSH inspection on 2026-10-11 confirmed:
- ai-home-server; lab@<tailnet-ip>, reached through the Windows ai-home-server SSH alias.
- Ubuntu 26.04 LTS, kernel 7.0.0-14-generic.
- NVIDIA RTX 4060 Ti 16 GB; Nouveau currently loaded; nvidia-smi not installed.
- Approximately 30 GiB RAM; 418 GiB disk free.
- Passwordless sudo unavailable. Secure Boot enabled.
- Ubuntu recommends nvidia-driver-595-open.

## Goal

Install Ollama and CUDA llama.cpp, consider vLLM only if parallel tests justify it, then deploy a small model shortlist and measure speed, quality and memory. Add local transcription and PDF helpers for the real workflows.

Candidates: Qwen3.5 9B, Gemma 4 12B, gpt-oss 20B. These are not measured winners. Models run one at a time.

## Contents

- TODO.md: current task list, blocker and next action.
- WORKLOG.md: verified observations, decisions and checkpoints.
- 2026-10-11-research.md: primary sources and shortlist.
- 2026-10-11-benchmark-spec.md: workflow test design and scoring.
- cases.json: ten synthetic model-only smoke cases.
- runner.py: local Ollama smoke benchmark, not an end-to-end agent evaluator.
- OPERATIONS.md: safe resume commands, GPU prerequisites and process limitations.
- install_user_tools.py, install_libgomp.py, install_workflow_tools.sh: user-local installs.
- make_fixtures.py and fixtures/: synthetic PDF/HTML/PNG inputs with reference hashes.
- workflow_check.py: image retrieval and PDF conversion installation checks.
- start_ollama.py and pull_models.py: loopback process and resumable weight downloads.
- test_runner.py: evaluator unit tests.

Repository location: https://github.com/rust-rain/rain-model-lab
MateBook WSL checkout: /home/dev/code/rain-model-lab
Server checkout: /home/lab/code/rain-model-lab

## Boundaries

Keep weights, credentials, private documents and raw personal outputs outside Git. Synthetic fixtures are safe to track. Review and publish aggregate benchmark results deliberately.

Follow rain-os PRINCIPLES.md for shared instructions. No OpenClaw onboarding, Adam migration, firewall/SSH/Tailscale changes or cloud inference is part of this project.
