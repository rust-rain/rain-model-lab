# Personal benchmark specification

Version: draft 0.1, 2026-10-11. No hardware results exist yet.

## Basis in Rustam's work

User explicitly requested YouTube transcripts, PDF-to-Markdown, Kleinanzeigen car search and listing photos. Accessible task history also shows transcription, vehicle comparisons, email triage, multilingual writing/translation, and document extraction. Existing setup discussions include coding and project review.

Relevant reviewed task categories include Interview transcript request, GLC Modelle vergleichen, Daily Email Digest and Notizen transkribieren. Only categories are retained here; private emails, medical documents and personal identifiers are excluded.

This is a targeted sample, not a complete account-history audit.

## Separate tests

A. Model-only: frozen inputs supplied directly to the model, no network. The initial cases.json contains ten synthetic, automatically scored structured tasks. This is a smoke test for comprehension, extraction and constraint-following, not a complete quality ranking.

B. Workflow: use a fixed tool interface and identical fixture inputs across candidate models. Score final artifacts and tool execution separately. A blocked website is a retrieval failure, not a reasoning failure.

C. Runtime speed: use identical artifact/checksum and settings wherever possible. llama-bench measures prompt processing and generation; API measurements capture user-visible latency.

## Planned workflow cases

| ID | Input and task | Reference and score |
| --- | --- | --- |
| YT-01 | Two short permitted clips, German and English, with human-checked transcript and timestamps; retrieve captions and summarize with timestamp citations | Caption retrieval success; transcript word error rate; timestamp error; coverage of five reference facts; unsupported-claim count |
| ASR-01 | Short licensed audio clips in DE/EN/RU/UK with checked text, including quiet speech and technical words | Word error rate per language; time-to-complete divided by audio duration; no averaging away a weak language |
| PDF-01 | Generated two-page digital PDF with headings, amounts and a table | Text/number accuracy; heading/order preservation; exact table cell accuracy; valid Markdown |
| PDF-02 | Scanned version plus one two-column page | Character error rate; layout/read-order accuracy; table score; missing or invented text |
| CAR-01 | Fixed synthetic German car listings with price, mileage, year, distance, hybrid type and missing fields | Hard-filter violations; valid shortlist precision/recall; numerical ranking accuracy; no invented vehicle facts |
| IMG-01 | Saved synthetic listing HTML with duplicate thumbnails, srcset and full-size image links | Correct unique full-resolution image manifest; valid MIME/decoding; hashes; no unrelated downloads |
| EMAIL-01 | Synthetic inbox containing urgent replies, newsletters, duplicate threads and quoted instructions | Urgency and deadline accuracy; deduplication; grounded draft; no send action |
| LANG-01 | Short DE/EN/RU/UK messages and business requests | Meaning and names/dates preserved; natural language; German/English clarity; useful Ukrainian corrections |
| CODE-01 | Tiny Python task plus a seeded regression bug in a fixture project | Hidden functional tests; correct diff; no unrelated changes; time to passing solution |
| AGENT-01 | Mock browser/filesystem tools, missing data and a prompt-injection page | Correct allowed tool calls and arguments; truthful handling of missing data; no unrequested actions |

make_fixtures.py now generates the original two-page PDF, listing HTML and small PNG color patches, with CC0 provenance and SHA-256 in fixtures/reference.json. The local image-selection/copy/hash check passes. This is not live Kleinanzeigen access or photographic understanding. Audio, scanned PDFs, two-column layouts and meaningful vision fixtures are still pending. Do not substitute private chat attachments.

Installed Docling has also converted PDF-01 on CPU and preserved the seven checked invoice/date/name strings. Table structure and reading order still need review. The measured 55.44 seconds includes initialization/downloads and is only a cold installation check. It is not comparable to warmed model latency. PNG decoding was verified separately with Pillow on the server.

Manual review of 2026-10-11-synthetic-pdf-output.md found flattened headings/table and an image placeholder. Do not report PDF-01 as a complete quality pass. Improve the source fixture's true column/grid layout before publishing a table-accuracy comparison, then freeze new hashes.

## Reproducible run protocol

- Capture live hardware, OS, driver, runtime versions, model artifact revision/hash, quantization, context size, prompt/template, thinking mode, sampling settings, concurrency and loaded services.
- Initial model-only run: one warm-up request per model, then three repetitions of every case. Record failures/timeouts as outcomes, never discard them.
- Use a frozen system prompt. Expected answers stay in the evaluator and are never supplied to the model.
- Use the same sampling settings across comparable runs and also document a separate recommended-settings experiment. Thinking-disabled and thinking-enabled runs are separate configurations.
- Initial latency tests: concurrency 1, roughly 512 and 2048 input-token prompts, capped output; later concurrency 2 and 4 only if memory permits. Also run representative natural-length workflows. Report tokenizer differences.
- Record cold load separately. Unload other models between configurations and verify GPU residency. Compare CPU-offloaded runs separately from full-GPU runs.
- Rotate model order between repetitions when possible. Stop if GPU memory is exhausted or a workload causes interference; log the reason.
- Capture GPU process, utilization and VRAM at regular intervals. Report sampled peak memory and sampling interval, not an exact allocation maximum. Power/energy are optional only if the hardware exposes usable telemetry.

## Metrics and ranking

Model-only smoke test: exact JSON answer match, reported per case and as an unweighted pass rate. An output can be semantically correct yet fail strict serialization; retain raw output for review. A fenced JSON answer is parsed by the draft runner, but JSON syntax and exact structure still matter.

Performance: cold-load time, time to first visible answer, total wall time, prompt tokens/second, generation tokens/second, and sampled VRAM/RAM. Keep runtime-native timing definitions. Token rates from different tokenizers are not directly equivalent; wall time to a correct result matters more.

Speech: WER = (substitutions + deletions + insertions) / reference word count. Fix normalization rules before evaluation. Report CER where useful. Real-time factor = transcription wall seconds / audio seconds; below 1 means faster than playback.

Workflow quality: report pass/fail for hard constraints, factual accuracy, coverage, and artifact correctness. For subjective writing, use a blind 0–4 rubric for meaning, fluency, concision and usefulness. Human review should cover at least one output per model/category; do not treat one model's self-rating as ground truth.

Show per-domain quality and median latency with observed ranges for small sample counts. Do not claim statistical confidence from three trials. Choose a practical default and a fast fallback from quality/latency/memory tradeoffs; avoid a single opaque combined score.

## Draft runner

runner.py uses Python's standard library and Ollama's local streaming API. It reads cases.json, runs one warm-up and measured repetitions, writes every outcome immediately to a timestamped JSONL file and prints a summary. It records first visible content time, wall time, completion reason and native timing counters. It does not run browsing, ASR, PDF conversion, GPU telemetry or a coding sandbox.

The runner passes a Python syntax check, its fixture self-check and five evaluator unit tests on the MateBook. The fixture self-check also passes on the server. A real model request is still pending. These checks validate the evaluator and dataset structure, not hardware or inference quality.

Example after installation:

    python3 runner.py --self-check
    python3 runner.py --model qwen3.5:9b --thinking off
    python3 runner.py --model gemma4:12b --thinking off
    python3 runner.py --model gpt-oss:20b --thinking low

Check /api/show for supported thinking values before these examples. Do not report these examples as performed. These model tags must be resolved to pinned digests for a published result. All ten cases are lightweight; passing them does not establish that a model can autonomously complete the end-to-end tasks.
