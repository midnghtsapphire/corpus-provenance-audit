# corpus-provenance-audit

Check a corpus or dataset for records you cannot trace back to a source.

[![CI](https://github.com/midnghtsapphire/corpus-provenance-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/midnghtsapphire/corpus-provenance-audit/actions/workflows/ci.yml)

By Audrey Walter-Evans (ORCID [0009-0004-9108-3995](https://orcid.org/0009-0004-9108-3995)). MIT license.

## The problem

Many datasets tie a record to a whole volume, a website or a file, but not to a page, a label or a hash. Nobody can check such a record against the source. Copies drift apart. The same text lands in both the training and the test set. Numbers get written in different forms. Later work then treats the data as if it had been checked.

My paper on this, [*The GORILA Problem: Finding the Zombie in the Linear A Pipeline*](https://doi.org/10.5281/zenodo.24635351), documents one case. In a working digital corpus, records carried a volume tag but no printed page, no edition label and no page-image hash. Only a small share (0.4% in the first replay) had been compared with the printed page. The printed edition was not at fault. The digital pipeline was.

This tool looks for that pattern in any corpus. It is general. It holds no data from my own research.

## What it does

- Finds records with no source link, or a volume-only link.
- Finds missing page, label or hash fields, and reports coverage per field.
- Finds exact and near-duplicate records, and train/test leaks.
- Finds duplicate ids, ids written two ways, and odd id forms.
- Finds mixed digit forms (for example ASCII and Arabic-Indic), mixed number formats and mixed or misspelled units.
- Compares two copies of a corpus: record counts, counts per volume, records in one copy only, and field differences.
- Writes a markdown report and a CSV with a risk tier on every finding.
- Optional: screens public papers with an LLM through OpenRouter for the same kind of risk. Dry run by default.

It needs Python 3.11 or newer and has no other dependencies.

## Quickstart

```bash
git clone https://github.com/midnghtsapphire/corpus-provenance-audit
cd corpus-provenance-audit
python -m venv .venv && . .venv/bin/activate
pip install -e .

corpus-audit audit examples/data/EXAMPLE_synthetic_corpus_copyA.csv \
  --config examples/config.sample.toml --out reports
```

Open `reports/audit-report.md` and `reports/audit-findings.csv`.

The files in `examples/data/` are **synthetic example data**. Nothing in them is real.

### Your own data

1. Copy `examples/config.sample.toml`.
2. In `[fields]`, map each logical field to a column in your file. Leave out fields you do not have. Dotted names such as `source.page` reach into nested JSON.
3. Run it:

```bash
corpus-audit audit my_corpus.jsonl --config my_config.toml --out reports
```

Inputs can be CSV, TSV, JSON or JSONL. Lines that start with `#` in CSV and JSONL files are skipped.

### Other commands

```bash
# Two copies of one corpus
corpus-audit compare copyA.csv copyB.csv --config my_config.toml --out reports

# Train and test files
corpus-audit leak train.jsonl test.jsonl --config my_config.toml --out reports

# Use in CI: exit 1 if any high finding exists
corpus-audit audit my_corpus.csv --config my_config.toml --fail-on high

# Check a record count you expect
corpus-audit audit my_corpus.csv --expect-count 1719
```

### As a library

```python
from corpus_provenance_audit import load_config, load_records, run_audit, write_reports

cfg = load_config("my_config.toml")
result = run_audit(load_records("my_corpus.csv"), cfg)
print(result.counts(), result.top_tier())
write_reports(result, "reports")
```

## Risk tiers

| Tier | Meaning | Examples |
|---|---|---|
| high | Fix or explain before anyone relies on the data. | No source link. Volume-only link. Train/test leak. Copies disagree on a page, label or hash. Same id, different content. |
| medium | Likely to cause trouble. | Two of three provenance fields missing. Repeated records. Mixed digit forms, number formats or units. An id written two ways. |
| low | Worth a look. | One provenance field missing. An id that does not match the common form. |
| info | Context only. | A field you need is not mapped in the config. |

Set `critical_use = true` under `[context]` for corpora used in medical or other safety-critical work. Medium findings then count as high, and `scan_priority` is 0, which means: scan this corpus first.

## Screening public papers (optional)

`corpus-audit screen` sends public papers to an LLM through [OpenRouter](https://openrouter.ai) and asks for provenance-risk flags, such as a source cited by volume with no page.

It is built to be safe:

- **Dry run by default.** Without `--run` nothing is sent. You see the plan and the estimated cost.
- **Live runs need `--run --confirm-public`.** You confirm every input is public.
- **The key stays in your shell.** It is read from `OPENROUTER_API_KEY`. The tool never prints it, never writes it to a log or cache, and strips it from error messages.
- **Hard spend cap.** `--max-usd` defaults to 15. The tool checks before every call and stops. It never counts a call as cheaper than the dearest one it has seen so far.
- **No logging or training.** Each request asks OpenRouter to use only providers that do not store or train on prompts (`data_collection: deny`). Also check your own account privacy settings.
- **Private files refused.** Paths that look private, audio files, and file names that contain a credentialed clinical dataset name (for example `mimic`, `i2b2`, `physionet`) are refused. Use `--allow-name-marker` for a public paper about such a dataset.
- **Tiers.** Put files in folders named `tier0`, `tier1` and so on. They run in order, and `--tier-cap tier0=5` sets a sub-cap per tier. Use this to scan the highest-stakes material first.
- **Cache and meter.** Answers are cached by hash, so a rerun costs nothing. The meter log holds token counts and dollars. It holds no prompt text.

```bash
# See what would be sent and what it would cost
corpus-audit screen papers/ --config my_config.toml --brief examples/briefs/volume-only-citation-brief.txt

# Run it for real, with a $5 sub-cap on tier 0 and the default $15 total
export OPENROUTER_API_KEY=...   # set in your own shell
corpus-audit screen papers/ --run --confirm-public --tier-cap tier0=5
```

Model prices change. Set your own in `[screen]` and check the live price list. Flags from a model are leads. A person must review them.

Example briefs are in `examples/briefs/`.

## Limits

- It flags risk. It does not say a record or a paper is wrong.
- A missing field may be stored somewhere else. Check before you report.
- Duplicate checks use normalized text and character n-gram similarity. Very short records can match by chance. Lower `near_min_length` with care.
- It needs a text field to find duplicates and leaks. It does not read images, audio or PDFs.
- Hashing and page checks need the source. The tool can tell you a hash is missing or that two copies disagree. It cannot tell you which copy matches the source.
- Digit, number and unit checks use simple patterns. They do not know your units.
- LLM screening can miss things and can invent things. It only sees the text you give it.

## How to report findings responsibly

Short version: check by hand, keep the claim small, write to the owner first, never post private data. Full guide: [docs/REPORTING-FINDINGS.md](docs/REPORTING-FINDINGS.md).

## Tests

```bash
pip install -e ".[test]"
pytest
```

All test data is synthetic. CI runs on the free GitHub runner.

## Cite

If you use this tool, cite it (see `CITATION.cff`) and the paper that motivated it:

Walter-Evans, A. (2026). *The GORILA Problem: Finding the Zombie in the Linear A Pipeline.* Zenodo. https://doi.org/10.5281/zenodo.24635351

## More

- [LEDGER.md](LEDGER.md): what was built and when.
- [Library/](Library/): reference notes and background reading.

No tracking, no analytics, no ads.
