# Review — 17.11.2026: Inferenz-Erklärung

## Neue Dateien
- `2026-11-17-local-inference-explained.html`: deutsche, mobil lesbare Erklärung mit eingebettetem SVG, aufklappbaren Details, gemessenen Lade-/Generierungszeiten, Qwen27B/gpt-oss-Vergleich, Kontextgrenzen und Parallelitäts-Abwägung. Keine externen Assets, keine Scripts, keine neuen Benchmarks oder Produktionsänderungen.
- `2026-11-17-inference-metadata.json`: direkt gelesene Kontext-Metadaten und abgegrenzter Token-Verbrauchssnapshot; keine vollständige Projektabrechnung.
- `2026-11-17-inference-explainer-spec.md`: Scope und Abnahmechecks.
- Lernkarte `ai-local-inference-latency.yaml`: Frage nach Ladezeit, Prefill, Decode und gefühlter Antwortgeschwindigkeit; genau question/answer. Ein neuer CSV-Eintrag, Confidence 0, keine bestehende Karte geändert.

## Korrektur im bestehenden Report — nur geänderte Zeile
```diff
- Qwen3.5 4B: Kaltstart Wall 1,40 s
+ Qwen3.5 4B: Kaltstart Wall 6,66 s
```
Quelle: Kernlauf `results/campaign-2026-11-17-qwen3.5-4b/0-core/session-2026-11-17-12-42-52-431062/session.json`: Warmup wall_s=6.663169424, load_duration_ns=3089293808. Der Unterschied zwischen Runtime-Ladezeit und gesamtem kalten Request ist explizit erklärt. Am Ende des Hauptreports wurde ein Absatz mit diesem Hinweis und Links zu HTML/Metadaten ergänzt. Keine Rohresultate verändert.

## Lernkarte — hinzugefügt
```yaml
question: "Warum kann ein Modell mit mehr Tokens pro Sekunde trotzdem später antworten, und wie unterscheiden sich Modellladen, Prefill und Decode?"
answer: "Die gesamte Wartezeit enthält Queue, gegebenenfalls Modellladen, Prompt-Aufbau und Prefill, Generierung sowie Prüfung. Laden stellt Gewichte und Rechenpuffer in GPU/CPU-Speicher bereit und entfällt weitgehend, solange das richtige Modell resident bleibt. Prefill verarbeitet den neuen Eingabetext und baut KV-Caches beziehungsweise andere Modellzustände auf; daraus kann das erste Token gewählt werden. Decode erzeugt anschließend autoregressiv weitere Tokens mit wiederverwendeten Zuständen. Tokens/s beschreibt meist nur diese Generierung, teils inklusive Denk-Tokens. Langer Kontext, Modellwechsel oder internes Denken können die sichtbare Antwort trotzdem verzögern. Mehrere residente Modelle und gleichzeitig rechnende Modelle sind unterschiedliche Dinge; beides braucht Speicher, parallele Inferenz zusätzlich geteilte Rechenleistung."
```

## Prüfung
HTML-Verschachtelung und SVG-XML geparst, keine Script-/Remote-Asset-Tags; Geschwindigkeiten, Ladezeiten und Kontextwerte gegen die Quellen geprüft. Keine neue LLM-Benchmarkkampagne. Ein visueller Browsercheck war in dieser Umgebung mangels Browser nicht verfügbar; das Rendering ist daher nicht visuell verifiziert.
