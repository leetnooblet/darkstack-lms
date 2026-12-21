#!/usr/bin/env python3
"""Stage 2 — Classify: tier every chapter of a corpus.

Applies the classification rules described in PIPELINE.md (Stage 2)
deterministically. The rules began as title and length heuristics applied
chapter by chapter during a manual ingestion audit; the title patterns
(the NON_LESSON / DIVIDER regexes below) codify that pass:

  non-lesson : contents, copyright, index, about the author, acknowledgments,
               dedication, cover/title page, credits, etc. (title match)
  divider    : "Part ..." / "Book N ..." part-divider pages (title match)
  appendix   : title starts with "Appendix"
  reference  : Foreword / Preface / Glossary
  core       : everything else

Only core + appendix + reference become lessons. sampling_risk:
high >12,000 words, medium 8,000-12,000, low otherwise. The flag only
marks where Stage 3 readers must be most careful — Stage 3 reads 100%
of every kept chapter regardless.

Chapters under 100 words that still land in a kept tier are flagged
review=true: in practice this is where junk hides — a 63-word publisher
promo insert once tiered as core and had to be dropped by a human/agent
eyeball at seed time, and heading-only fragments need the same look.
This script flags them; it does not silently drop them.

Outputs:
  <out>/chapter-classification.json  [{book, slug, chapter_index,
                                       chapter_title, words, tier,
                                       sampling_risk, review?}]
  <out>/chapter-classification.csv
  <out>/classification-report.md     tier counts + review list

Usage:
  python3 classify.py --corpus DIR --out DIR [--slug SLUG]
"""
import argparse
import csv
import json
import os
import re
import sys

NON_LESSON = re.compile(
    r"^(table of contents|contents|copyright|cover|title page|index|"
    r"about the author|about the authors|about the technical editor|"
    r"acknowledg|dedication|connect with|list of|illustrations|"
    r"credits|back cover|also by|about the publisher|eula|colophon|"
    r"praise for|other books by|advertisement)", re.I)
DIVIDER = re.compile(r"^(part\s|book\s+\d+[:\s])", re.I)
APPENDIX = re.compile(r"^appendix\b", re.I)
REFERENCE = re.compile(r"^(foreword|preface|glossary)\b", re.I)
KEPT = {"core", "appendix", "reference"}


def tier_of(title, words):
    t = title.strip()
    if NON_LESSON.match(t):
        return "non-lesson"
    if DIVIDER.match(t):
        return "divider"
    if APPENDIX.match(t):
        return "appendix"
    if REFERENCE.match(t):
        return "reference"
    return "core"


def risk(words):
    if words > 12000:
        return "high"
    if words > 8000:
        return "medium"
    return "low"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--slug", help="only classify this book")
    a = ap.parse_args()

    manifest = json.load(open(os.path.join(a.corpus, "manifest.json")))
    rows = []
    for book in manifest:
        if a.slug and book["slug"] != a.slug:
            continue
        chs = json.load(open(os.path.join(
            a.corpus, "books", book["slug"], "chapters.json")))
        for i, c in enumerate(chs):
            words = len(c.get("text", "").split())
            tier = tier_of(c.get("chapter_title", ""), words)
            row = {"book": book["title"], "slug": book["slug"],
                   "chapter_index": i,
                   "chapter_title": c.get("chapter_title", ""),
                   "words": words, "tier": tier,
                   "sampling_risk": risk(words)}
            if tier in KEPT and words < 100:
                row["review"] = True
            rows.append(row)

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "chapter-classification.json"), "w") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
    with open(os.path.join(a.out, "chapter-classification.csv"), "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=["book", "slug", "chapter_index",
                                          "chapter_title", "words", "tier",
                                          "sampling_risk", "review"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "review": r.get("review", "")})

    from collections import Counter
    counts = Counter(r["tier"] for r in rows)
    kept = [r for r in rows if r["tier"] in KEPT]
    review = [r for r in rows if r.get("review")]
    lines = ["# Classification report", "",
             f"Chapters classified: {len(rows)}", "",
             "| Tier | Count | Words |", "|---|---:|---:|"]
    for tier in ("core", "appendix", "reference", "divider", "non-lesson"):
        sel = [r for r in rows if r["tier"] == tier]
        lines.append(f"| {tier} | {len(sel)} | "
                     f"{sum(r['words'] for r in sel)} |")
    lines += ["", f"**Lessons kept (core+appendix+reference): {len(kept)}**",
              "", "## Needs agent review before Stage 3", ""]
    if review:
        lines.append("Kept-tier chapters under 100 words — promo inserts "
                     "and heading fragments hide here (a short publisher "
                     "promo page has tiered as core before now). Confirm "
                     "each is a real lesson or drop it at seed time:")
        lines += [f"- {r['slug']} ch{r['chapter_index']} "
                  f"\"{r['chapter_title']}\" ({r['words']} words, {r['tier']})"
                  for r in review]
    else:
        lines.append("None.")
    lines += ["", "## Sampling-risk chapters (>8,000 words)", ""]
    sr = [r for r in rows if r["sampling_risk"] != "low"]
    if sr:
        lines += [f"- {r['sampling_risk']}: {r['slug']} "
                  f"ch{r['chapter_index']} \"{r['chapter_title']}\" "
                  f"({r['words']} words)" for r in sr]
    else:
        lines.append("None.")
    with open(os.path.join(a.out, "classification-report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")

    print(f"classified {len(rows)} chapters: "
          + ", ".join(f"{t}={counts[t]}" for t in sorted(counts)))
    print(f"kept lessons: {len(kept)}; flagged for review: {len(review)}")
    print(f"wrote {a.out}/chapter-classification.json (+ .csv, report)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
