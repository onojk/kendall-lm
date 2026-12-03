#!/usr/bin/env python3
"""Convert raw book files into clean UTF-8 plain text, one .txt per book.

    python tools/extract.py                 # data/raw/own -> data/clean/own
    python tools/extract.py --show-stripped # print every block removed as front matter
    python tools/extract.py --no-strip      # keep everything
    python tools/extract.py --dedup big_book_primes
                                            # drop that book's paragraphs that repeat other books

Supported: .epub .docx .md .markdown .txt .pdf
External tools: pandoc (epub/docx/md), pdftotext from poppler-utils (pdf).
"""
import argparse
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PANDOC_FORMATS = {".epub": "epub", ".docx": "docx", ".md": "markdown", ".markdown": "markdown"}
SUPPORTED = set(PANDOC_FORMATS) | {".txt", ".pdf"}


# --------------------------------------------------------------------------- readers

def run(cmd):
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {res.stderr.decode('utf-8', 'replace').strip()}")
    return res.stdout.decode("utf-8", "replace")


def read_pandoc(path, fmt):
    if not shutil.which("pandoc"):
        sys.exit("pandoc not found: sudo apt install pandoc")
    # --wrap=none keeps each paragraph on a single line.
    return run(["pandoc", "-f", fmt, "-t", "plain", "--wrap=none", str(path)])


def read_pdf(path):
    if not shutil.which("pdftotext"):
        sys.exit("pdftotext not found: sudo apt install poppler-utils")
    text = run(["pdftotext", "-enc", "UTF-8", str(path), "-"])
    return reflow_pdf(text)


def read_txt(path):
    data = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def reflow_pdf(text):
    """pdftotext hard-wraps lines. Drop page furniture and re-join paragraphs."""
    out_blocks = []
    lengths = sorted(len(l.strip()) for l in text.split("\n") if len(l.strip()) > 20)
    full = lengths[int(len(lengths) * 0.9)] if lengths else 80   # typical full line width
    for page in text.split("\f"):
        lines = [l.rstrip() for l in page.split("\n")]
        # bare page numbers ("12", "- 12 -", "xiv")
        lines = [l for l in lines if not re.fullmatch(r"\s*[-–]?\s*(\d{1,4}|[ivxlcdm]{1,7})\s*[-–]?\s*", l, re.I)]
        block = []
        for l in lines + [""]:
            if l.strip():
                block.append(l.strip())
                # a line well short of full width ends its paragraph (headings, last lines)
                if len(l.strip()) >= 0.75 * full:
                    continue
            if block:
                para = ""
                for piece in block:
                    if para.endswith("-") and piece[:1].islower():
                        para = para[:-1] + piece          # de-hyphenate "exam-\nple"
                    else:
                        para = (para + " " + piece) if para else piece
                out_blocks.append(para)
                block = []
    return "\n\n".join(out_blocks)


def read_any(path):
    ext = path.suffix.lower()
    if ext in PANDOC_FORMATS:
        return read_pandoc(path, PANDOC_FORMATS[ext])
    if ext == ".pdf":
        return read_pdf(path)
    return read_txt(path)


# --------------------------------------------------------------------------- cleaning

def normalize(text):
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(" ", " ").replace("­", "")          # nbsp, soft hyphen
    text = re.sub(r"[​‌‍﻿]", "", text)            # zero-width chars
    text = re.sub(r"[^\S\n\t]+", " ", text)                           # collapse spaces
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    text = "\n".join(l.rstrip() for l in text.split("\n"))
    text = re.sub(r"(?m)^\s*\[\]\s*$", "", text)                    # pandoc's empty image/link stubs
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


COPYRIGHT_RE = re.compile(
    r"all rights reserved|copyright\s*(©|\(c\)|\d{4})|©\s*\d{4}|\bisbn\b|"
    r"library of congress|printed in the united states|first (published|edition|printing)|"
    r"no part of this (book|publication)|cataloging[- ]in[- ]publication|"
    r"this is a work of fiction|names, characters, places|cover (design|art|image) by",
    re.I,
)
TOC_HEAD_RE = re.compile(r"^\s*(table of )?contents\s*$", re.I)
TOC_ENTRY_RE = re.compile(r"^(chapter|part|book|section|prologue|epilogue|introduction|preface|"
                          r"foreword|afterword|acknowledg|appendix|about the author|\d+[.)]?\s|[ivxlc]+[.)]\s)", re.I)


LANDMARK_RE = re.compile(r"^\d+\.\s+(title page|cover|table of contents|contents|begin reading|start|"
                         r"copyright|dedication|epigraph|about the author|landmarks|start of content|guide)\s*$", re.I)
LONE_HEADING_RE = re.compile(r"^\s*(copyright( page)?|title page|landmarks|guide)\s*$", re.I)
BACK_HEAD_RE = re.compile(r"^\s*(about the author|about jonathan kendall|also by .{0,60}|"
                          r"other books by .{0,60}|books by .{0,60})\s*$", re.I)


SITE_RE = re.compile(r"\b[a-z0-9-]+\.(com|org|net|io)\b|\bgithub\.com/|^\s*rsacrack\s*·\s*onojk123\s*$", re.I)
TITLE_LINE_RE = re.compile(r"^\s*(cover art\b|also in the series\b|also by jonathan kendall\b|"
                           r"\[.{0,120}\bby jonathan kendall\]\s*$)", re.I)
ALSO_IN_HEAD_RE = re.compile(r"^\s*also in the number country\s*$", re.I)
SERIES_ENTRY_RE = re.compile(r"^\s*book [a-z]+\s*[—–-]\s*\S", re.I)


def strip_title_page(text, front_frac=0.15, max_blocks=60):
    """Remove title-page lines: site URLs, 'Also in The Number Country' lists, 'Cover art:'
    credits, cover-image alt text. Only short blocks near the start of the book.
    Returns (clean_text, removed_blocks)."""
    blocks = text.split("\n\n")
    window = min(max_blocks, max(10, int(len(blocks) * front_frac)))
    keep, removed = [], []
    in_also = False
    for i, b in enumerate(blocks):
        short = len(b) < 600
        if i < window and short and ALSO_IN_HEAD_RE.match(b):
            in_also = True; removed.append(b); continue
        if in_also and SERIES_ENTRY_RE.match(b) and len(b) < 120:
            removed.append(b); continue
        in_also = False
        if i < window and short and (TITLE_LINE_RE.match(b) or (SITE_RE.search(b) and len(b) < 300)):
            removed.append(b); continue
        keep.append(b)
    return "\n\n".join(keep).strip() + "\n", removed


def strip_back_matter(text, max_frac=0.05):
    """Cut 'About the Author' / 'Also by' sections at the end of the book.

    Only cuts when everything from that heading to the end is under max_frac of the
    book, so a chapter that merely mentions such a phrase is never truncated.
    Returns (clean_text, removed_blocks).
    """
    blocks = text.split("\n\n")
    total = len(text)
    tail, cut = 0, None
    for i in range(len(blocks) - 1, -1, -1):
        tail += len(blocks[i]) + 2
        if tail > max_frac * total:
            break
        if BACK_HEAD_RE.match(blocks[i]):
            cut = i            # keep going: cut at the earliest such heading in the tail
    if cut is None:
        return text, []
    return "\n\n".join(blocks[:cut]).strip() + "\n", blocks[cut:]


def norm_entry(line):
    """'Chapter 1: Beginnings' -> 'chapter 1 beginnings'"""
    return re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()


def entry_keys(line):
    """Keys a ToC line could match a later heading by: as-is, and without a trailing page number."""
    keys = {norm_entry(line)}
    keys.add(norm_entry(re.sub(r"[.\s·…]*\d+\s*$", "", line)))
    return keys - {""}


def strip_front_matter(text, front_frac=0.15, max_blocks=400):
    """Remove copyright boilerplate and a table of contents from the front of the book.

    Only looks at the first ~15% of blocks so a chapter that happens to mention
    "copyright" is never touched. Returns (clean_text, removed_blocks).
    """
    blocks = text.split("\n\n")
    window = min(max_blocks, max(20, int(len(blocks) * front_frac)))
    keep, removed = [], []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        lines = [l for l in b.split("\n") if l.strip()]
        numbered = lines and all(re.match(r"\d+\.\s", l) for l in lines)
        if i < window and (LONE_HEADING_RE.match(b) or (numbered and LANDMARK_RE.match(lines[0]))):
            removed.append(b); i += 1; continue
        if i < window and COPYRIGHT_RE.search(b) and len(b) < 1500:
            removed.append(b); i += 1; continue
        if i < window and TOC_HEAD_RE.match(b.split("\n")[0]):
            # The ToC heading plus following short entry-like blocks/lines.
            removed.append(b); i += 1
            seen = {k for l in b.split("\n")[1:] for k in entry_keys(l)}
            while i < len(blocks) and i < window + 50:
                lines = [l for l in blocks[i].split("\n") if l.strip()]
                if not lines or norm_entry(lines[0]) in seen:
                    break          # an entry repeats: we've reached the real chapter heading
                short = all(len(l) < 90 for l in lines)
                entryish = sum(bool(TOC_ENTRY_RE.match(l.strip()) or re.search(r"\s\d+$", l)) for l in lines)
                if short and (entryish * 2 >= len(lines) or len(lines) > 3):
                    seen.update(k for l in lines for k in entry_keys(l))
                    removed.append(blocks[i]); i += 1
                else:
                    break
            continue
        keep.append(b); i += 1
    return "\n\n".join(keep).strip() + "\n", removed


# --------------------------------------------------------------------------- de-duplication

SHINGLE = 8


def shingles(text):
    w = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())
    return {" ".join(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def dedup_against(text, other_shingles, threshold):
    """Drop paragraphs whose 8-word shingles are >= threshold found in other books.

    Paragraphs shorter than 8 words (headings etc.) have no shingles and are kept.
    Returns (text, kept_words, dropped_paragraphs, dropped_words).
    """
    keep, dropped, dropped_words = [], 0, 0
    for para in text.split("\n\n"):
        sh = shingles(para)
        if sh and len(sh & other_shingles) / len(sh) >= threshold:
            dropped += 1
            dropped_words += len(para.split())
        else:
            keep.append(para)
    out = "\n\n".join(keep).strip() + "\n"
    return out, len(out.split()), dropped, dropped_words


# --------------------------------------------------------------------------- main

def slug(name):
    s = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()
    return s or "book"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=ROOT / "data/raw/own")
    ap.add_argument("--dst", type=Path, default=ROOT / "data/clean/own")
    ap.add_argument("--no-strip", action="store_true", help="do not remove front matter")
    ap.add_argument("--show-stripped", action="store_true", help="print removed blocks")
    ap.add_argument("--dedup", action="append", default=[], metavar="BOOK",
                    help="output name (e.g. big_book_primes) whose paragraphs that repeat "
                         "other books are dropped; other books stay whole. Repeatable.")
    ap.add_argument("--dedup-threshold", type=float, default=0.5,
                    help="fraction of a paragraph's 8-word shingles found elsewhere to drop it")
    args = ap.parse_args()

    files = sorted(p for p in args.src.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
    skipped = sorted(p for p in args.src.rglob("*") if p.is_file() and p.suffix.lower() not in SUPPORTED
                     and p.name != ".gitkeep")
    if not files:
        print(f"No supported files in {args.src} ({', '.join(sorted(SUPPORTED))}).")
        return
    args.dst.mkdir(parents=True, exist_ok=True)

    seen, texts = {}, {}
    for p in files:
        name = slug(p.stem)
        if name in seen:   # same title in two formats: keep the first, warn
            print(f"  ! {p.name}: same name as {seen[name].name}, skipping (remove one copy)")
            continue
        seen[name] = p
        try:
            text = normalize(read_any(p))
        except Exception as e:  # noqa: BLE001 - report and continue with other books
            print(f"  ! {p.name}: {e}")
            continue
        removed = []
        if not args.no_strip:
            text, removed = strip_front_matter(text)
            text, title = strip_title_page(text)
            removed += title
            text, back = strip_back_matter(text)
            removed += back
        texts[name] = text
        print(f"  {p.name:40.40s} -> {name + '.txt':32.32s} {len(text):>9,} chars  "
              f"({len(removed)} front-matter blocks removed)")
        if args.show_stripped:
            for b in removed:
                print("      - " + b.replace("\n", " | ")[:110])

    for target in args.dedup:
        if target not in texts:
            print(f"  ! --dedup {target}: no such book (choose from: {', '.join(texts)})")
            continue
        others = set().union(*(shingles(t) for n, t in texts.items() if n != target))
        before = len(texts[target].split())
        texts[target], kept, nd, dw = dedup_against(texts[target], others, args.dedup_threshold)
        print(f"  dedup {target}: dropped {nd:,} paragraphs / {dw:,} words that repeat other books; "
              f"kept {kept:,} of {before:,} words")

    for name, text in texts.items():
        (args.dst / f"{name}.txt").write_text(text, encoding="utf-8")
    # A book removed from --src must not linger in the training text.
    for stale in sorted(args.dst.glob("*.txt")):
        if stale.stem not in texts and stale.stem not in seen:
            stale.unlink()
            print(f"  - removed stale {stale.name} (no source file any more)")
    for p in skipped:
        print(f"  ? {p.name}: unsupported type, skipped")


if __name__ == "__main__":
    main()
