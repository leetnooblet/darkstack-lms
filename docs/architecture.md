# Darkstack architecture

How the pieces fit: a pipeline that turns owned EPUBs into a corpus,
a corpus that becomes lessons and vectors, and an app that serves
study on top of both.

```
            ┌────────────────────── pipeline ──────────────────────┐
 EPUBs ───► │ 1 extract ─► 2 classify ─► 3 full-read lessons       │
 (yours)    │                              (agent-driven)            │
            │ 4 embed (bge-small)          5 app load (agent-driven) │
            │ 6 guides (per path)          7 audio (TTS render)      │
            └──────┬──────────────┬──────────────┬───────────────────┘
                   ▼              ▼              ▼
                corpus         seed set       app data
             (text+chunks)   (course JSON)  (bundled in app)
```

## The corpus

Extraction is deliberately boring, standard-library-only Python, so
the foundation never depends on an ebook library's quirks:

- Chapters follow the book's own table of contents (NCX or EPUB3
  nav): a chapter starts at each spine document the TOC points at;
  unlisted spine documents append to the current chapter. Title and
  author come from the EPUB's own metadata.
- A book's identity is its **slug** — the title lowercased, reduced to
  `[a-z0-9]`. Slugs key everything downstream: corpus folders, course
  files, audio filenames, path references.
- Layout: a `manifest.json` (one entry per book), `books/<slug>/`
  with `meta.json` and `chapters.json` (`[{chapter_title, text}]`),
  and an `index.jsonl` of chunks.
- **Chunking:** chapters split on paragraph boundaries into chunks of
  at most ~850 words (roughly 700–900 in practice); a single oversized
  paragraph is hard-split by words. Chunk indexes are per chapter.
  Extraction is lossless by construction and verified by a word-count
  gate: chunk words must sum exactly to chapter words.

## Classification

Every chapter gets a tier from title heuristics:

| Tier | Becomes a lesson? | Examples |
|---|---|---|
| core | yes | real chapters |
| appendix | yes | appendices |
| reference | yes | foreword, preface, glossary |
| divider | no | "Part II", "Book 3:" pages |
| non-lesson | no | contents, copyright, index, acknowledgments |

Dividers and non-lessons stay in the corpus as searchable context but
never become lessons and never enter the progress denominator — in a
typical library about 30% of raw chapter entries are filler, and an
LMS that counts them lies about progress. Two safety valves: chapters
over ~8,000 words carry a sampling-risk flag (a warning to Stage 3
readers, not a license to sample), and kept-tier chapters under 100
words are flagged for human/agent review, because promo inserts and
heading fragments hide there.

## Lessons and the seed set

Stage 3 output is one JSON file per book:

```json
{"slug": ..., "title": ..., "author": ..., "overview": ...,
 "chapters": [{"title": ...,
               "summary": ...,          // 150–220 words
               "key_points": [...],     // 4–6
               "quiz": [{"q": ..., "choices": [4],
                          "answer": 0, "why": ...} x3]}]}
```

The invariants are the quality bar: full sequential reads only,
exactly 3 quiz questions per lesson, every summary in the word band,
and a coordinator pass that matches lesson titles and counts back to
the classification before a file is promoted from raw output into the
**seed set**. Raw output is kept untouched; only verified files are
promoted.

## Embeddings and in-browser semantic search

- Stage 4 embeds only real-tier chunks (core/appendix/reference) with
  **BAAI/bge-small-en-v1.5** via fastembed: 384-dim, L2-normalized,
  **no instruction prefix** — because the query side uses the same
  model with no prefix, and a one-sided prefix skews every ranking.
- Outputs are a float32 matrix (`chunk_embeddings.npy`), the chunk
  rows in vector order (`chunks_meta.jsonl`), and a small info file.
  A built-in paraphrase self-test gates the stage: questions phrased
  to share few words with the source must retrieve the topically
  right chapters.
- In the app, search runs **in the browser**: the client loads the
  Xenova build of the same model as a quantized ONNX model (about
  33 MB, downloaded once and cached), tokenizes and embeds the query
  on-device (single-threaded WASM), mean-pools, normalizes, and ranks
  the stored vectors by cosine similarity. No query ever leaves the
  device for a search API. If the model can't load, the app falls
  back to word matching and labels the results as such.
- "Ask the Library" reuses the same ranking to return an evidence
  pack: the passages themselves, in the books' own words, with book
  and chapter attribution — deliberately not a generated answer.

## The app's data model (high level)

The app is a small single-user web app whose content ships bundled
with it; there is no separate content server.

- **Catalog:** courses (one per book) and lessons (one per kept
  chapter), seeded from the seed set. The seed routine fills only an
  empty database; later books are inserted by the app-load step.
- **Progress:** per-lesson completion and per-question answer records
  are the single source for everything derived — stats, review, and
  path progress are computed from stored answers, never tracked
  separately.
- **Review queue:** per-question state. A missed question returns
  until answered correctly; a correct answer schedules resurfacing on
  a 3 / 7 / 14 / 30-day ladder. The due count surfaces on the home
  screen and the widget.
- **Paths:** a paths file sequences lessons across books as
  `{slug, chapter_index}` references. Paths drive the guided study
  order, the per-path study guides, the mastery exams, and the
  capstones.
- **Mastery exams:** per path, a fresh random 30-question sample from
  the path's full quiz pool, answered with no feedback until the end,
  80% to pass. Per-path records keep attempts, best score, and pass
  state; exam misses enter the same review queue as lesson misses.
- **Capstones:** per path, scenario questions each grounded in 2–3
  named lessons, with instant feedback — deliberately the opposite
  rhythm from the exam. Capstone answers live in their own tables and
  never touch the review queue.
- **Study guides:** PDFs are generated from the seed set + paths
  file, verified against the seed data, and bundled into the app as
  bytes; the app serves them itself (list + download actions), so a
  regenerated guide only exists once it's re-bundled.
- **Vectors:** the embedding matrix and chunk metadata are likewise
  bundled and served by the app in pages; search ranks them
  client-side.
- **Kavita links:** each course and lesson can carry a link into a
  Kavita library (series page on the course, reader on the lesson).
  Kavita stores an EPUB as a single volume/chapter, so links are
  book-level in practice — they open the book, not the chapter.

## Audio

Narration is rendered ahead of time, never synthesized live in the
player: per lesson, the TTS input is the book title, chapter title,
summary, and numbered key points. Files are named
`<slug>-<chapter-index:02d>.mp3` — that naming is the contract between
the renderer and the app, which builds each lesson's URL from a
single audio-base constant. Renders are re-encoded to mono 48 kbps
for hosting (~63% smaller, duration-exact) and served from a static
host with HTTP Range support so seeking works. The player offers seek
and playback-rate control, and falls back to device speech synthesis
— labeled on screen — for any lesson whose audio isn't there.

## Design

The app wears a dark operations-console theme, and the discipline is
semantic, not decorative:

- Near-black surfaces (`#05080b` page, `#0a0e13` panels), a static
  grid/scanline texture, sharp 4px corners, HUD corner brackets — and
  no animation over prose.
- Terminal cyan (`#22d3ee`) means *go*: links, progress, primary
  actions. Green (`#4ade80`) appears only for passed/correct/
  completed. Red (`#e5484d`) only for missed/incorrect and mastery
  emphasis. State color is information.
- Monospace (JetBrains Mono, self-hosted, system-mono fallback) for
  headings, labels, and numerals; a clean sans for lesson prose at
  18px/28px. Body text measures ~17:1 contrast; the theme was audited
  token by token, and its known rough edges (disabled-button
  treatment, small tap targets) were fixed at the token level rather
  than by redesign.
- Phone-first layout with a real desktop breakpoint: multi-column
  grids for courses, paths, and guides on wide screens; the reading
  column stays narrow on purpose.
