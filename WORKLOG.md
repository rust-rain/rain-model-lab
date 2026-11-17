# Work log

## 2026-11-15: resumed live inspection and GPU preparation

Read current rain-os rules and project documentation, preserved the clean original server checkout at f174357, and created isolated working checkouts without copying GitHub credentials. The old statement that passwordless sudo is unavailable is historical: agent now has verified passwordless sudo; lab's original account configuration was not changed.

Live Ollama inventory confirms all three original candidates are downloaded, with full digests and quantizations recorded in 2026-11-15-model-inventory.json. Restarted the existing user-level localhost-only runtime as lab; API reports 0.40.3 and no models were loaded during inspection. Reused llama.cpp build 11429. No model benchmark completed yet.

Prepared the Ubuntu-recommended NVIDIA 595 open compute stack using signed precompiled modules for already-installed kernel 7.0.0-43-generic. Version 595.99.02 and Canonical module signature verified; Secure Boot remains enabled. Active kernel is still 7.0.0-14 and GPU readiness is NOT established. No reboot performed; coordination with Ray is required. See 2026-11-15-preflight.md for exact boundaries and evidence.

Started one resumable Qwen3.8-27B Q4_K_M download after verifying official weights, license and Ollama registry runtime metadata. Completion is pending; CPU/RAM offloading is expected on 16 GB VRAM. Preserved prior download state.

Original five evaluator tests and ten reference fixtures pass. Added six supplementary model-only cases (self-check passed) and six manual-review prompts, preserving the original dataset. Antigravity is implementing a bounded harness extension in an isolated checkout; its changes are not accepted until independently reviewed and tested. No quality ranking is claimed.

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

## 2026-11-17 parent coordination checkpoint

- Parent verified ASR fix during downloads: see `2026-11-17-parent-asr-handoff.json` and `results/2026-11-17-asr-parent-result.json`. `asr_probe.py` now decodes our PCM16 fixture to a 16kHz ndarray, bypassing incompatible PyAV without changing dependencies. All four CUDA inference calls completed; synthetic RU/UK quality poor, not a human-audio benchmark.
- Flash is assigned ONLY `eval_dataset.py`, `test_eval_dataset.py`, `EVALS.md`, `evals/*.jsonl` for brief section5. Review/reuse these files before building another evaluator. Completion receipt: `results/2026-11-17-flash-eval-handoff.json`. No other project/system changes assigned to Flash.

- Parent review coordination: Flash has stopped and its alternative implementation was preserved under ignored `results/2026-11-17-flash-eval-proposal/`. It is NOT the canonical evaluator. Keep `eval_suite.py`, `eval_dataset.jsonl`, and `EVALUATION.md` as the single maintained workflow. Flash receipt records 13 passing tests but an unresolved combined-file duplicate validation issue; no reliability claim for its alternative.

- Parent added `test_review_regressions.py` from Hydrogen findings: five independent reproductions, all five fail on the pre-fix code (receipt `results/2026-11-17-parent-review-regressions-before.log`). Run them with the full unittest suite after fixing; no generated Python is actually executed in these tests.

- Parent final semantic gate: `local_router.py` returns `draft_needs_semantic_review` with `needs_semantic_review=true` for free-form writing and summary outputs even after lexical/schema/source-position checks. These checks are not factual entailment. Sixth independent regression passes; all six review regressions now pass. Preserve this API status in documentation and live demos.

## 2026-11-17: completed full evaluation, local router, systemd service, and German report

- Verified `qwen3.8:27b` (`aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`, `17.74 GB` Q4_K_M + mmproj) and marked stale downloader state (`PID 9436` verified not running) as `stale_completed_verified` after backup. Completed 2048-context smoke test (`51/66` layers offloaded to GPU, `14240 MiB = 13.91 GiB` VRAM, `2452.79 MiB = 2.40 GiB` RAM, `18.58s` cold / `1.49s` warm) and 4096-context benchmarks (`39/48` strict, `42/48` semantic, `1.88s` median warm wall time, `9/9` native tools, `12/12` schema holdout, `14336 MiB = 14.00 GiB` peak VRAM, `7573.09 MiB = 7.40 GiB` peak RAM).
- Inspected official Ollama/HuggingFace cards for additional candidates under the 30-minute download bound (`4.32 MB/s` measured during `gemma4:26b` pull probe -> ~72 min for `18.66 GB`; deferred `gemma4:26b`, `gemma4:31b`, and `deepseek-r1:14b` due to session download time, not technical impossibility). Downloaded and evaluated `deepseek-r1:8b` (`6995872bfe4c...`, interrupted partial core run: `16/16` in rep 0 with `7/16` pass and `7/16` truncated at 1024 tokens because it ignores `think=false`, `8/16` in rep 1; `0/3` native tools; `3/6` schema holdout) and `qwen3.5:4b` (`d8b0f5e9760c...`, `36/48` core pass at `0.39s` median warm wall time and `3796 MiB = 3.71 GiB` peak VRAM, `9/9` native tools, `12/12` schema holdout, but failed map-chunk JSON serialization on 3000-character long-document summarization chunks).
- Completed Summarization v2 (`summarize_document.py`) across all models on both `fixtures/2026-11-15-synthetic-meeting.txt` (`dev`) and the unseen holdout `fixtures/2026-11-17-holdout-incident-review.txt` (`heldout`), keeping v1 results immutable.
- Completed `eval_dataset.jsonl` (14 records: 7 `dev` regression, 7 `heldout` unseen), `eval_suite.py`, `EVALUATION.md`, `local_router.py`, and `config/local_routing.json` (preserving `draft_needs_semantic_review` and static-only `python_static_and_review` `needs_review` gates). Executed `eval_suite.py run` across 5 models (`results/eval-suite/2026-11-17-124533-ddc278-summary.json`) and 8 live router verification calls (`results/2026-11-17-router-live-calls.json`). At that implementation checkpoint, all 34 unit and regression tests passed; final parent review below adds the seventh independent regression (35 total).
- Stopped only the manual user-level `ollama serve` process (`PID 2267`), installed and enabled `ollama-rain-model-lab.service` (`127.0.0.1:11434`, `PID 15135`), verified `/api/version` and a live inference call, and wrote `2026-11-17-local-model-report.md`, `2026-11-17-aggregate-results.json`, and `2026-11-17-handoff.json`.

## 2026-11-17 final parent review

- Gemini Argon implementation and report were reviewed; Hydrogen findings became independent regressions. Final local suite: 35 tests passed, including seven parent regressions.
- Every LLM router output now remains `draft_needs_semantic_review`, including schema-valid extraction and logic. The preserved original live receipt showed an injected amount passing schema checks; it is not a current production approval.
- Parent corrected report wording on CLI interruption vs model failure, RAM/VRAM accounting, ASR decoder-run provenance, unverified boot behavior, and untested larger Gemma feasibility. Markdown artifact links are repository-relative.
- Two development-rubric ambiguities are recorded in `2026-11-17-eval-review-notes.json`. Original questions, dataset hash and scores remain frozen; a clarified synthetic case was staged, not silently promoted.
- Source changes are reviewed on Dell for authenticated publication; no credential copying, OpenClaw migration or production model switch.
