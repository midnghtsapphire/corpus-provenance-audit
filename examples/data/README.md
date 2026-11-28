# Example data

Every file here is **synthetic**. The records are invented for tests and demos.
They are not from any real corpus.

- `EXAMPLE_synthetic_corpus_copyA.csv` has planted problems: a missing hash, volume-only records,
  records with no source link, a train/test leak, a near duplicate, an id written two ways,
  mixed digit forms and units.
- `EXAMPLE_synthetic_corpus_copyB.csv` is a second copy with two records dropped, one changed
  hash, one changed page and one id written differently.

Lines that start with `#` are comments. The loader skips them.
