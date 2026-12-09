# Cairn evals

Scores how well Cairn's AI features do on small, hand-checked sets built from the demo workspace: `seed.json` plus a **scan of the three demo sources** (`demo/crm_prod.db`, `demo/edw.db`, `demo/csv`), so there are real harvested columns to work on. The demo databases are generated on first use.

- **Never run in CI.** The files are not named `test_*.py`, and `python3 -m unittest discover -s tests` never looks here. (One unit test does run `--baseline` offline, so the runners and data files can't rot.)
- A model run calls the real Anthropic API, so it costs money. `--max-usd` (default 2, shared by all sets in a run) is enforced by the same wrapper (`server/ai.py`) that Cairn uses, which also records each call.
- Results go to `evals/results/` (git-ignored). Do not commit them.
- Model runners use **production's own code**: `ai_features.build_requests` for the prompts, `ai.complete` for the call, and `ai_features.apply_output(..., sink=[...])` to read the answer, so the score is of exactly what production would store.

```
python3 evals/run.py --set pii --max-usd 1        # needs ANTHROPIC_API_KEY or an `ant auth login` profile
python3 evals/run.py --baseline                   # no model calls: scores the offline heuristics
python3 evals/run.py --batch --wait-min 90        # labels, descriptions and term links as one Message Batches job, at half price
```

`--batch` sends the same requests through `ai_jobs` as one batch and polls every 30 seconds for up to `--wait-min` minutes (default 90). Quality rules are always run one asset at a time, as in the product. Both modes are written to the result file, so the 50% price can be checked. Without a credential (or with `CAIRN_AI_OFFLINE` set) a normal run stops with exit code 2.

**Hold-outs**, so the model never sees the answer: for `pii` every asset's classifications are cleared; for `descriptions` each case asset's description is emptied; for `glossary` each case's `represents` link is removed.

| Set | File | Cases | Model score | Offline baseline (`--baseline`) |
|---|---|---|---|---|
| ask | `data/ask.jsonl` | 15 | intent, asset, risk, must-mention, grounding, model actually answered | the same checks on Cairn's own answers |
| pii | `data/pii_columns.jsonl` | 45 columns (15 PII or Sensitive, 30 neither) | F1 of PII-or-Sensitive, plus precision, recall, exact label accuracy, invalid-output rate, mean confidence of wrong answers | the name rule (`LOOKS_SENSITIVE`) or detected personal data |
| descriptions | `data/descriptions.jsonl` | 12 tables and columns | pass rate: a draft was made, mentions each `mustMention`, at most `maxWords`, grounded (every dotted name exists), no sample value echoed; also the `insufficient` rate | none (prints `no offline baseline`) |
| glossary | `data/glossary_links.jsonl` | 10 | top-1 hit, precision, empty-answer rate | lexical match among the case's `candidates` (a proposal only at 0.34 or more) |
| rules | `data/rules.jsonl` | 10 | expected-kind recall, valid-shape rate, forbidden-kind rate, `sql` never proposed | heuristic: unique and not null for 100% distinct, not null for 0% nulls, a pattern for email, freshness for a table with `loaded_at` |

Asset references are names; a name that doesn't resolve stops the run. The PII labels have been reviewed. The rule they follow: a column is PII if it identifies a person or links a row to one. That covers a customer's own ID, every customer_id or customer_key that points to a customer, and hashed emails. Flags and measures about a person (an opt-in flag, a lifetime value) are not PII by themselves. Reviewed borderline cases say so in `note`.

**Cost of a full run**, roughly: about $0.05 for `pii` on Haiku; about $0.40 for `descriptions`, `glossary` and `rules` together on Sonnet; about half of that with `--batch`.
