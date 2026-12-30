# UDA Golden Document Corpus

This directory holds deterministic test documents and prompt-injection fixtures for:
- No-op round-trip fidelity checks (`S-13`)
- Post-edit preservation invariants (`S-12`)
- Prompt-injection resistance checks (`S-19`)

Run `python3.12 scripts/testing/seed_corpus.py` (or `python3`) to generate/refresh the binary `.docx` fixtures cleanly.
