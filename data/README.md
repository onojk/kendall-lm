# data/

Everything in this folder except this README is gitignored. Book text is never committed.

```
data/
  raw/own/      original book files dropped here by hand (EPUB, DOCX, MD, TXT, PDF)
  clean/own/    one UTF-8 .txt per book, written by tools/extract.py
```

Later stages will add:

```
  raw/pd/       public-domain / permissively licensed text for broad pretraining (stage 2 of the plan)
  clean/pd/
  tokens/       encoded token arrays cached for training
```

Commands:

```
python tools/extract.py --dedup big_book_primes   # raw/own -> clean/own
python tools/extract.py --dedup big_book_primes --show-stripped   # audit what was removed
python tools/stats.py            # chars / words / tokens table
```

## v1 corpus decisions

- 22 books (23 files; The Free Machine is two volumes). Raw files are copies of the
  final EPUBs; originals elsewhere in ~ are untouched.
- `big_book_primes` weaves together The Real Gatekeeper, Light Through the Holes,
  The Wall at Two and Preservation and Horizons. `--dedup big_book_primes` keeps the
  separate books whole and drops each Big Book paragraph whose 8-word shingles are
  >= 50% found in another book (~91K words dropped, ~74K unique words kept).
- Held-out validation book: `rooms_that_hold_us` (0.1% overlap with any other book),
  recorded in ../splits.json.
- Excluded: This Book Has Two Authors (co-written with Claude), The Toll draft,
  Flatland (not Jonathan's).
