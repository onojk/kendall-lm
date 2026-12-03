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
python tools/extract.py          # raw/own -> clean/own
python tools/extract.py --show-stripped   # audit what front matter was removed
python tools/stats.py            # chars / words / tokens table
```
