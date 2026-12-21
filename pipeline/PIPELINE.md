# Darkstack — Ingest Pipeline Runbook

How a new EPUB becomes lessons, quizzes, semantic search, study guides,
and audio in Darkstack. This is the same chain used to build the
reference library the app was developed against, written down and partly
scripted.

**Run it:**

```bash
cd pipeline
python3 ingest.py --check                 # validate scripts/paths/tools
python3 ingest.py <epub-or-folder>        # stages 1, 2, 4 into a staging
                                          # work dir, then prints the rest
```

The orchestrator runs only the deterministic stages and **stops** before
the ones that need agent judgment (Stage 3 lesson writing, Stage 5 app
seeding, Stage 6 path placement). It never writes to your live corpus,
your seed set, or the app.

**Honesty note — what is scripted and what isn't.** The original build
was agent-driven: several stages ran as delegated agent work with ad-hoc
inline code, and not all of it was saved. Where that happened, this
runbook says so, and `pipeline/` now contains a script that codifies the
stage to its observed inputs/outputs (Stages 1, 2, 4). Stages 3 and 5
are still agent-driven by nature — lesson writing is reading
comprehension, and app seeding goes through the app's own build/load
step — and are documented as procedures, not scripts. Anyone claiming a
single button does all seven stages is overselling it.

---

## Stage 0 — Get the EPUBs here

- Bring EPUBs **you own** onto the machine that will run the pipeline,
  by whatever route you trust (local copy, your own cloud drive, a
  network share). The pipeline only needs plain files on disk.
- The same EPUBs can also live in your reader library (for example a
  Kavita library) so the reader and the LMS stay in sync; that is an
  independent step — the pipeline does not talk to the reader.

## Stage 1 — Extract: EPUB → corpus

- **Mode:** script — `pipeline/extract_epub.py` (Python standard library
  only, no ebooklib dependency).
- **Input:** one or more `.epub` files, or a folder of them.
- **Outputs** (the corpus layout):
  - `manifest.json` — `[{slug, title, author, chapters, words,
    source_file}]`; slug = title lowercased, `[a-z0-9]` only.
  - `books/<slug>/meta.json` (same fields) and
    `books/<slug>/chapters.json` — `[{chapter_title, text}]`.
  - `index.jsonl` — `{book_slug, chapter_title, chunk_idx, text}`;
    `chunk_idx` is **per chapter** (resets to 0); chunks are ≤850 words
    split on paragraph boundaries.
- **How:** chapters follow the book's own table of contents — a new
  chapter starts at each spine document the TOC (NCX or EPUB3 nav)
  points at; unlisted spine documents append to the current chapter.
  Title/author come from the EPUB's own metadata. Re-running is safe:
  slugs already in the manifest are skipped, new books append.
- **QA gates:**
  - Chunk word total == chapter word total (verified exactly in the
    reference build — nothing dropped between extraction and chunking).
  - Spot-check 2–3 chapter boundaries per book against the book's TOC
    in your reader. Text-only extraction loses figures, tables, and
    code formatting by design; the reader remains the source for those.
- **Command:**
  `python3 pipeline/extract_epub.py <epubs> --corpus <corpus-dir>`

## Stage 2 — Classify: tier every chapter

- **Mode:** script + agent review — `pipeline/classify.py`.
- **Input:** a corpus from Stage 1.
- **Output:** `chapter-classification.json` / `.csv` —
  `{book, slug, chapter_index, chapter_title, words, tier,
  sampling_risk}` — plus `classification-report.md`.
- **Tiers:** `core` (real chapters) · `appendix` · `reference` —
  Foreword/Preface/Glossary · `divider` — "Part …" / "Book N …" pages ·
  `non-lesson` — contents, copyright, index, about-the-author,
  acknowledgments, dedication, etc.
  **Only core + appendix + reference become lessons**; dividers and
  non-lessons stay in the corpus (searchable context) but never become
  lessons or progress denominator. In the reference library, roughly
  30% of raw chapter entries were dividers and front/back matter —
  skipping this stage inflates your progress denominator with filler.
- **sampling_risk:** high >12,000 words, medium 8,000–12,000, low
  otherwise. The flag only marks where Stage 3 readers must be most
  careful — Stage 3 reads 100% regardless.
- **QA gate — the review list.** Kept-tier chapters under 100 words are
  flagged `review: true` in the report. This is where junk hides: the
  reference build's one manual catch was a 63-word publisher promo
  insert, tiered core, dropped by an eyeball at seed time. Heading-only
  fragments land here too. An agent confirms or drops each flagged
  chapter **before** Stage 3; drops are recorded in the run notes,
  never silent.

## Stage 3 — Full-read lessons (AGENT-DRIVEN — no script)

- **Mode:** agent-driven, by design. This is the stage the whole design
  exists for: an earlier version of the curriculum had writers sample
  slices of long chapters (first/middle/end excerpts), and the lessons
  showed it. Full-read readers read every kept chapter 100%
  sequentially.
- **Input:** corpus chapters for the kept tiers, minus review-flag
  drops.
- **Procedure:**
  1. Slice each book's kept chapters into per-chapter text files —
     long chapters into sequential slice files — under a work dir,
     with manifests assigning chapter batches to reader workers.
  2. Dispatch reader agents in parallel batches. Each reads its
     chapters **in full, in order** and writes one course file per
     book.
  3. A coordinator verifies every file (below) and re-dispatches
     failures.
- **Output schema** (one course file per book, then the seed set):
  ```json
  {"slug": ..., "title": ..., "author": ..., "overview": ...,
   "chapters": [{"title": ...,
                 "summary": ...,        // 150–220 words
                 "key_points": [...],   // 4–6
                 "quiz": [{"q": ..., "choices": [4], "answer": 0-based,
                            "why": ...} x3]}]}
  ```
  Exactly 3 quiz questions per lesson, 4 choices each.
- **QA gates (coordinator, per book):** lesson count and titles match
  the classification's kept chapters exactly; every summary within
  150–220 words; 4–6 key points; quiz shape (3 × 4 choices, answer in
  range, non-empty `why`). The catches in practice show why this is a
  human-grade pass: a lesson initially written from the wrong book's
  chapter had to be rebuilt, and the Stage 2 promo insert was caught
  here. Only after a book passes does its file copy from the raw
  output folder (kept untouched) into the **seed set**.
- **Known failure mode:** transient rate limits (HTTP 429) can kill
  reader workers under parallel load. Expected, not alarming: the
  coordinator re-dispatches the failed batches until every book
  verifies. Budget for several re-dispatch rounds on a big library.

## Stage 4 — Embeddings

- **Mode:** script — `pipeline/embed_stage.py`. Run it with a Python
  that has fastembed and numpy installed.
- **Input:** corpus `index.jsonl` + the Stage 2 classification.
- **Method:** keep only chunks whose (slug, chapter_title) is a
  core/appendix/reference chapter; embed with **fastembed,
  BAAI/bge-small-en-v1.5**, 384-dim, L2-normalized, **no instruction
  prefix** (the app embeds queries in-browser with the Xenova build of
  the same model, plain embed on both sides — a prefix on one side
  only would skew every ranking).
- **Outputs** (`embeddings/`): `chunk_embeddings.npy` (float32),
  `chunks_meta.jsonl` (the kept chunk rows, in vector order),
  `embedding_info.json` (`{model, dims, chunks, normalized}`).
  Free and local — no API calls.
- **QA gate — paraphrase self-test** (built into the script): three
  questions phrased to share few words with the source. Top-3 hits must
  be the topically right chapters (a healthy run scores roughly 0.7+
  on its best hits). Nonsense rankings = wrong chunks or wrong model
  got embedded; stop and fix before Stage 5.

## Stage 5 — App seed (AGENT-DRIVEN — app load step)

- **Mode:** agent-driven, via your app build. There is no seed script;
  the app's data is bundled into the app by its builder.
- **Procedure:** load the new seed course file(s) into the app's
  bundled course data, and re-bundle the refreshed embeddings from
  Stage 4 (the app serves vectors itself — new vectors that aren't
  bundled don't exist as far as search is concerned).
- **The seed caveat:** the app's seed routine seeds the database from
  the bundled data **only if the database is empty** (safe to call
  repeatedly, a no-op otherwise). It builds a fresh database; it will
  **not** add a new book to a live app. The load itself must insert
  the new course into existing data — say so explicitly in the load
  request.
- **QA gates:** after the load, verify via the app: catalog totals grow
  by exactly the new lessons, the new book's lessons return real
  content, quiz completion on one new lesson persists, and semantic
  search returns the new book's chapters for a question only it
  answers.

## Stage 6 — Study guides

- **Mode:** generator script + **one decision point**. (The guide
  generator used in the reference build is a small script over the
  seed set and the paths file; reproduce it from the output spec
  below — it is not one of the shipped pipeline scripts.)
- **DECISION POINT — path placement.** Guides are per guided path, not
  per book (a paths file lists paths; lessons are referenced as
  `{slug, chapter_index}` into the seed set). A new book joins paths
  only when a human decides where it belongs — the pipeline flags this
  and does not guess. Edit the paths file, then regenerate and verify:
  each guide = lessons in path order, a self-test with no answers
  marked, a fixed 30-question mastery exam sampled deterministically
  (seed = path id), capstone scenarios where the path has them, and
  both answer keys. The verifier re-checks counts, key correctness,
  and section order against the seed data.
- **Follow-on:** the app serves the guide PDFs from bytes bundled into
  it — regenerated PDFs need a follow-up app edit to re-bundle,
  verified byte-identical (size + MD5).
- A book placed in **no** path simply has no guide presence until it
  is placed; its lessons, search, and audio are unaffected.

## Stage 7 — Audio

- **Mode:** render script + re-encode + a hosting step. (The render
  script used in the reference build wraps a TTS engine; any TTS voice
  you have rights to use works — the contract is the file naming and
  the narration format below.)
- **Render:** one mp3 per lesson, resumable (skip files that already
  exist at a sane size), a few attempts per lesson with backoff.
  Narration per lesson = book title + chapter title + summary +
  numbered key points, written to
  `audio/<slug>-<chapter-index:02d>.mp3`. Rendering is slow and
  embarrassingly parallel — shard the seed set across workers if your
  TTS allows it, and babysit a big batch with a watchdog that
  relaunches dead shards.
- **Re-encode** for hosting: mono, 48 kbps, via ffmpeg — roughly 63%
  smaller than a typical 128 kbps render, duration-exact, resumable,
  and it skips files still being written.
- **Hosting + app wiring:** serve the re-encoded folder from any
  static host that supports HTTP Range requests (seeking needs it),
  and point the app's single audio-base constant at it. The file
  naming above is the contract. Keep a device-voice fallback in the
  player for lessons whose audio hasn't rendered yet, and label it
  on screen when it's active.

---

## End-to-end checklist for a new book

1. EPUB obtained (Stage 0); optionally also added to your reader
   library.
2. `python3 pipeline/ingest.py <epub>` — stages 1, 2, 4 staged and
   green; classification report read, review flags adjudicated.
3. Stage 3 agent run; every book verified against the classification;
   verified files copied from raw output into the seed set.
4. Corpus merged into the live corpus (re-run Stage 1 with
   `--corpus <live-corpus-dir>` — existing slugs skip), then Stage 2 +
   Stage 4 re-run against the live corpus so the index and vectors
   cover all books, self-test eyeballed.
5. Stage 5 app load; catalog totals and one new lesson verified in
   the live app.
6. Path placement decided; paths file updated; guides rebuilt and
   verified; PDFs re-bundled into the app.
7. Stage 7 render + re-encode for the new lessons; files copied to
   the audio host; Listen spot-checked on one new lesson.

## Failure modes worth remembering

- **Large file transfers get blocked by some tooling.** If your file
  route refuses book archives, move the EPUBs by a dumber route
  (direct copy, your own drive share) instead of looping for approvals.
- **Rate limits during Stage 3** — re-dispatch failed reader batches;
  the coordinator pattern absorbs them.
- **The seed routine no-ops on a non-empty DB** — new books go in via
  the Stage 5 load itself, not the seed action.
- **Sampling is the original sin** — any shortcut that reads slices
  instead of full chapters recreates the quality problem this pipeline
  replaced. Read 100%, or don't call it a full-read lesson.
