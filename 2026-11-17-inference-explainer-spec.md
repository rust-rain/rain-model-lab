# Local inference explainer — 2026-11-17

```mermaid
flowchart LR
  A[Read recorded benchmark] --> B[Read runtime metadata without inference]
  B --> C[Separate measurements from estimates]
  C --> D[Create standalone German HTML]
  D --> E[Validate and deliver]
```

Scope: Explain Qwen3.8 27B versus gpt-oss20B, model loading, prompt prefill, autoregressive decoding, context/KV memory and concurrency on the existing 4060 Ti. Include measured generation/load timings for all complete core runs and a scoped, caveated OpenClaw token-accounting snapshot.
Interfaces: Static HTML with inline SVG/CSS and native details controls; no remote resources or scripts. Model metadata read through Ollama /api/show, without loading models or modifying the running service.
Failure handling: Unknown aggregate project usage remains unknown. Context maxima are artifact metadata, not demonstrated hardware capacity. Preserve existing benchmark outputs; report inconsistent loading figures transparently.
Acceptance: HTML parses, local SVG parses, measured figures agree with aggregate JSON; only the Qwen4B cold-request transcription error is corrected in the existing report. Attach HTML, corrected report and a compact review diff; create a minimal human-learning card per workspace policy. Do not change production routing.
