# kendall-lm

A small GPT language model built from scratch in PyTorch (CPU only), trained first only on Jonathan Kendall's own books.
The full README arrives in Stage 6.

## Stage 1: corpus

Needs `pandoc` and `poppler-utils` (`sudo apt install pandoc poppler-utils`).

```
# drop EPUB / DOCX / MD / TXT / PDF files into data/raw/own/
python3 tools/extract.py                  # -> data/clean/own/<book>.txt
python3 tools/extract.py --show-stripped  # audit removed front matter
python3 tools/stats.py                    # chars / words / tokens per book
```

Book text is gitignored and never committed. See data/README.md.
