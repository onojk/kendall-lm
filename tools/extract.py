#!/usr/bin/env python3
"""Convert raw book files into clean UTF-8 plain text, one .txt per book.

    python tools/extract.py                 # data/raw/own -> data/clean/own
    python tools/extract.py --show-stripped # print every block removed as front matter
    python tools/extract.py --no-strip      # keep everything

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
    args = ap.parse_args()

    files = sorted(p for p in args.src.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
    skipped = sorted(p for p in args.src.rglob("*") if p.is_file() and p.suffix.lower() not in SUPPORTED
                     and p.name != ".gitkeep")
    if not files:
        print(f"No supported files in {args.src} ({', '.join(sorted(SUPPORTED))}).")
        return
    args.dst.mkdir(parents=True, exist_ok=True)

    seen = {}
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
        out = args.dst / f"{name}.txt"
        out.write_text(text, encoding="utf-8")
        print(f"  {p.name:40.40s} -> {out.name:32.32s} {len(text):>9,} chars  "
              f"({len(removed)} front-matter blocks removed)")
        if args.show_stripped:
            for b in removed:
                print("      - " + b.replace("\n", " | ")[:110])
    for p in skipped:
        print(f"  ? {p.name}: unsupported type, skipped")


if __name__ == "__main__":
    main()
