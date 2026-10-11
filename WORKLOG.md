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

## 2026-10-11: installed tools and verified workflow checkpoint

Both runtime installers completed successfully. llama-server reports 0.6.0-dev, build 11429, commit d81235049. SHA256 of its binary archive: b13c64b9224d3c89d9993945d70cc21177ad00178c21b8d34237e3bc139834f1; CUDA 12.8 runtime archive: f4ab593e31507320b121f2cb21791f4c72420a2483d3df8bf2ca1a97d04e6845. The separate CUDA bundle needed local links beside the binaries. ldd now resolves bundled CUDA libraries and reports only libcuda.so.1 missing, which must come from the NVIDIA system driver.

The server also lacked libgomp.so.1. Downloaded official Ubuntu libgomp1 16-20260322-1ubuntu1 using SHA256 from the server's apt metadata, extracted it under ~/.local/opt and linked it only into the lab's llama.cpp folder. Package SHA256: add19738c63794d2aa9ac529d3b8aebe2e88980faecb6c1c59f07aefd6c3c314. No system package, sudo setting or loader configuration was changed.

Isolated tools: Python 3.12.15, PyTorch 2.11.0+cu128, torchvision 0.26.0+cu128, Docling 2.137.0, faster-whisper 1.2.1, CTranslate2 4.8.2, yt-dlp 2026.08.19. Initial imports passed but the real PDF test exposed a mismatched generic torchvision wheel (operator torchvision::nms does not exist). Installing the matching official CUDA 12.8 torchvision wheel fixed AutoImageProcessor import. The installer now pins both CUDA wheels, not just torch. Full environment versions are saved in 2026-10-11-workflow-requirements.txt.

Docling then converted the synthetic PDF to Markdown on CPU and preserved all seven checked invoice/date/name strings. Cold elapsed time including initialization and potential downloads: 55.44 seconds. This is NOT GPU inference speed or a full table/layout quality score. Exported Markdown was saved for inspection as 2026-10-11-synthetic-pdf-output.md. Manual review found the table and headings flattened, with an image placeholder: content check passes but structural preservation does not. Before a full PDF quality comparison, improve the synthetic PDF's true column/grid layout and test pipeline settings, rather than treating this string check as a complete score. All four synthetic PNG files also passed Pillow verification on the server. Image-selection/hash checks passed on both machines; five evaluator unit tests and ten fixture self-checks remain passed. No YouTube retrieval, ASR inference, live Kleinanzeigen search, LLM quality test or GPU benchmark has run.

Started sequential model downloads, then paused our own queue PID 7099 to let runtime dependencies finish; cached blobs were retained. Qwen's first 921,704,832-byte component completed and part of its 5,629,109,120-byte main component was downloaded. The queue is resumed after this checkpoint. Inspect model-downloads.json and its PID; do not assume weights or GPU deployment are complete. The script now prevents concurrent duplicate queues with a file lock. Driver authentication and coordinated reboot remain the next human-dependent steps.
