# Cairn evals

Scores how well Cairn's AI features do on small, hand-checked sets built from the demo workspace (`seed.json`).

- **Never run in CI.** The files are not named `test_*.py`, and `python3 -m unittest discover -s tests` never looks here.
- They call the real Anthropic API, so they cost money. `--max-usd` (default 2) is enforced by the same wrapper (`server/ai.py`) that Cairn uses, which also records each call.
- Results go to `evals/results/` (git-ignored). Do not commit them.

```
python3 evals/run.py --set ask --max-usd 1        # needs ANTHROPIC_API_KEY or an `ant auth login` profile
python3 evals/run.py --baseline                   # no model calls: scores the offline heuristics (PII name/detection rule)
```

Without a credential (or with `CAIRN_AI_OFFLINE` set) a normal run stops with exit code 2.

| Set | File | Cases | Status |
|---|---|---|---|
| ask | `data/ask.jsonl` | 15 | scored: intent, asset, risk, must-mention, grounding, model actually answered |
| pii | `data/pii_columns.jsonl` | 30 | baseline only; the model feature arrives in Phase 1 |
| descriptions | `data/descriptions.jsonl` | 12 | Phase 1 |
| glossary | `data/glossary_links.jsonl` | 10 | Phase 1 (the demo has only 10 `represents` links) |

Asset references are names from `seed.json`; a name that doesn't resolve stops the run. The PII labels were derived from the seed's classifications plus a few judgement calls (see `note`); review them before trusting a score.
