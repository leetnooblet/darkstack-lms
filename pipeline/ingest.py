#!/usr/bin/env python3
"""Darkstack ingest orchestrator. See PIPELINE.md for the full runbook.

  python3 ingest.py --check
      Validate that the stage scripts and tools the pipeline needs are
      present; print the stage list. Read-only.

  python3 ingest.py <epub-or-folder> [--work DIR]
      Run the LOCAL DETERMINISTIC stages for new book(s) into a staging
      work dir (default pipeline/staging/<timestamp>/):
        Stage 1 extract  -> <work>/corpus/
        Stage 2 classify -> <work>/classification/
        Stage 4 embed    -> <work>/embeddings/
      then STOP and print the remaining stages that need agent judgment
      (full-read lesson writing, path placement, app seeding, guides,
      audio) with the exact step or command for each. Nothing is written
      to your live corpus, seed set, or app by this script.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KB = os.path.dirname(HERE)                       # the working corpus root
GUIDES_OUT = os.path.join(KB, "study-guides")
EMBED_PY = os.path.join(KB, ".embed-venv", "bin", "python")
PDF_PY = os.path.join(KB, ".pdf-venv", "bin", "python")

STAGES = [
    ("1 Extract", "script (pipeline/extract_epub.py)",
     "EPUB -> corpus: manifest.json, index.jsonl, books/<slug>/"),
    ("2 Classify", "script (pipeline/classify.py) + agent review of flags",
     "chapter tiers core/appendix/reference/divider/non-lesson"),
    ("3 Full-read lessons", "AGENT-DRIVEN — no script",
     "course JSONs in the seed schema, 100% sequential reads"),
    ("4 Embeddings", "script (pipeline/embed_stage.py)",
     "bge-small-en-v1.5 vectors over real-tier chunks"),
    ("5 App seed", "AGENT — load into your app build",
     "bundle seed + vectors into the app; the seed routine seeds only "
     "an empty DB"),
    ("6 Study guides", "generator script + DECISION: path placement",
     "one PDF per guided path; new books join paths only by decision"),
    ("7 Audio", "render script + hosting step",
     "per-lesson narrated mp3; see PIPELINE.md Stage 7"),
]

CHECKS = [
    # (label, path, required)
    ("stage 1 script: pipeline/extract_epub.py",
     os.path.join(HERE, "extract_epub.py"), True),
    ("stage 2 script: pipeline/classify.py",
     os.path.join(HERE, "classify.py"), True),
    ("stage 4 script: pipeline/embed_stage.py",
     os.path.join(HERE, "embed_stage.py"), True),
    ("corpus manifest (exists after your first Stage 1 run)",
     os.path.join(KB, "manifest.json"), False),
    ("corpus index (exists after your first Stage 1 run)",
     os.path.join(KB, "index.jsonl"), False),
    ("corpus books dir (exists after your first Stage 1 run)",
     os.path.join(KB, "books"), False),
    ("study guides output dir", GUIDES_OUT, False),
    ("embed venv python (fastembed)", EMBED_PY, False),
    ("pdf venv python (fpdf2)", PDF_PY, False),
    ("ffmpeg (stage 7 re-encode)", "/usr/bin/ffmpeg", False),
]


def do_check():
    print("Darkstack ingest pipeline — stage list\n")
    for name, mode, what in STAGES:
        print(f"  Stage {name:<22} [{mode}]\n      {what}")
    print("\nPath & tool checks:")
    missing = 0
    for label, path, required in CHECKS:
        ok = os.path.exists(path)
        mark = "OK  " if ok else ("MISS" if required else "warn")
        if required and not ok:
            missing += 1
        print(f"  [{mark}] {label}: {path}")
    # Import probes for the two venvs.
    for label, py, mod in (("embed venv imports fastembed", EMBED_PY,
                            "fastembed"),
                           ("pdf venv imports fpdf", PDF_PY, "fpdf")):
        if os.path.exists(py):
            r = subprocess.run([py, "-c", f"import {mod}"],
                               capture_output=True)
            ok = r.returncode == 0
            if not ok:
                missing += 1
            print(f"  [{'OK  ' if ok else 'MISS'}] {label}")
    print(f"\n{'ALL REQUIRED CHECKS PASSED' if not missing else str(missing) + ' REQUIRED CHECK(S) FAILED'}")
    return 1 if missing else 0


REMAINING = """
========================================================================
DETERMINISTIC STAGES DONE. The rest needs agent judgment — full detail
in PIPELINE.md. Remaining, in order:

Stage 3 — FULL-READ LESSONS (agent-driven, no script):
  For every kept chapter (core/appendix/reference, minus any review-flag
  drops), dispatch readers that read the chapter 100% sequentially —
  slice long chapters into sequential files under a work dir — and
  write course JSON in the seed schema:
    {{slug, title, author, overview, chapters: [{{title,
     summary 150-220 words, key_points 4-6,
     quiz exactly 3 x {{q, choices[4], answer (0-based), why}}}}]}}
  Verify every book's lesson titles/counts against the classification,
  then copy the verified files into the seed set:
    cp <work>/courses/<slug>.json  {KB}/seed/
  (Expect transient rate limits under parallel load — re-dispatch the
  failed workers until every book verifies.)

Stage 5 — APP SEED (agent — load into your app build):
  Bundle the new seed course(s) AND the refreshed embeddings
  (chunk_embeddings.npy + chunks_meta.jsonl) into the app.
  Caveat: the app's seed routine only seeds an EMPTY database —
  a new book on a live app must be inserted by the load itself.

Stage 6 — STUDY GUIDES (decision first, then scripts):
  DECISION POINT: which guided path(s) does the new book join?
  (A human decision — edit {KB}/paths.json.)
  Then regenerate the per-path PDF guides from the seed set + paths
  file and verify counts, answer keys, and section order against the
  seed data. Regenerated PDFs must be re-bundled into the app with a
  follow-up edit (the app serves the guide bytes itself).

Stage 7 — AUDIO (scripts + one hosting step):
  Render one mp3 per lesson (narration = book title + chapter title +
  summary + numbered key points) with the TTS engine of your choice,
  named audio/<slug>-<chapter-index:02d>.mp3, then re-encode for
  hosting (mono, 48 kbps, via ffmpeg) and copy the results to your
  audio host. See PIPELINE.md Stage 7.

MERGE INTO THE LIVE CORPUS (manual, after Stage 3 verification):
  This run staged its corpus under {work}/corpus/. To fold it into the
  live corpus instead of a fresh one, re-run Stage 1 pointed at it:
    python3 {HERE}/extract_epub.py <same EPUBs> --corpus {KB}
  (existing slugs are skipped), then re-run classify + embed against
  the live corpus paths so index and vectors cover all books.
========================================================================
"""


def run(cmd):
    print("+ " + " ".join(cmd), flush=True)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        print(f"FAILED (exit {r.returncode}): {' '.join(cmd)}",
              file=sys.stderr)
        sys.exit(r.returncode)


def do_run(inputs, work):
    work = work or os.path.join(
        HERE, "staging", time.strftime("%Y%m%d-%H%M%S"))
    corpus = os.path.join(work, "corpus")
    classif = os.path.join(work, "classification")
    emb = os.path.join(work, "embeddings")
    os.makedirs(work, exist_ok=True)
    print(f"work dir: {work}\n")
    run([sys.executable, os.path.join(HERE, "extract_epub.py"),
         *inputs, "--corpus", corpus])
    run([sys.executable, os.path.join(HERE, "classify.py"),
         "--corpus", corpus, "--out", classif])
    py = EMBED_PY if os.path.exists(EMBED_PY) else sys.executable
    run([py, os.path.join(HERE, "embed_stage.py"), "--corpus", corpus,
         "--classification",
         os.path.join(classif, "chapter-classification.json"),
         "--out", emb])
    print(REMAINING.format(KB=KB, PDF_PY=PDF_PY, HERE=HERE, work=work))
    return 0


def main():
    args = sys.argv[1:]
    if "--check" in args:
        return do_check()
    work = None
    if "--work" in args:
        i = args.index("--work")
        work = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not args:
        print(__doc__)
        return 2
    return do_run(args, work)


if __name__ == "__main__":
    sys.exit(main())
