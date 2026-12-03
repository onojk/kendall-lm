#!/usr/bin/env python3
"""Per-book and total counts of characters, words and (once a tokenizer exists) tokens.

    python tools/stats.py
    python tools/stats.py --tokenizer tokenizer/bpe_4096.json
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TOK = ROOT / "tokenizer/bpe_4096.json"


def load_tokenizer(path):
    if not path or not Path(path).exists():
        return None
    sys.path.insert(0, str(ROOT))
    try:
        from tokenizer.bpe import BPETokenizer
    except ImportError:
        return None
    return BPETokenizer.load(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=ROOT / "data/clean/own")
    ap.add_argument("--tokenizer", type=Path, default=DEFAULT_TOK)
    args = ap.parse_args()

    books = sorted(args.dir.glob("*.txt"))
    if not books:
        print(f"No .txt files in {args.dir}. Run tools/extract.py first.")
        return
    tok = load_tokenizer(args.tokenizer)

    rows = []
    for p in books:
        text = p.read_text(encoding="utf-8")
        ntok = len(tok.encode(text)) if tok else None
        rows.append((p.stem, len(text), len(text.split()), ntok))

    w = max(16, max(len(r[0]) for r in rows))
    fmt = lambda n: "-" if n is None else f"{n:,}"
    head = f"{'book':<{w}}  {'chars':>12}  {'words':>10}  {'tokens':>10}"
    print(head)
    print("-" * len(head))
    for name, c, wd, t in rows:
        print(f"{name:<{w}}  {c:>12,}  {wd:>10,}  {fmt(t):>10}")
    print("-" * len(head))
    tc = sum(r[1] for r in rows); tw = sum(r[2] for r in rows)
    tt = sum(r[3] for r in rows) if tok else None
    print(f"{'TOTAL (' + str(len(rows)) + ' books)':<{w}}  {tc:>12,}  {tw:>10,}  {fmt(tt):>10}")
    if tok:
        print(f"\nchars/token: {tc / tt:.2f}   tokenizer: {args.tokenizer.relative_to(ROOT)}")
    else:
        print("\n(tokens appear once a tokenizer is trained in Stage 2)")


if __name__ == "__main__":
    main()
