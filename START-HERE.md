# Start Here

Darkstack turns a folder of your own ebooks into a personal study
system — courses, quizzes, review, exams, search, audio, and study
guides. This page is the plain-language path from "I have some EPUBs"
to "I'm studying." The detailed runbook is
[`pipeline/PIPELINE.md`](pipeline/PIPELINE.md); read this first.

## The one rule

**Only books you own go in.** Darkstack ships empty on purpose — no
book text, no ready-made lessons, nothing from anyone else's library.
You bring EPUBs you legally own, and the system builds a study LMS out
of them, for you.

## What you need

1. **Your EPUBs.** DRM-free ebook files you own, in a folder you can
   point a script at. If your books are locked inside a store app and
   you can't get EPUB files out, this pipeline can't use them.
2. **A computer to run the pipeline.** Any machine with Python 3.
   Most stages use only the standard library. The embedding stage
   needs two extra packages (`fastembed`, `numpy`) — a small virtual
   environment is the tidy way.
3. **An AI agent for two of the stages.** Writing a good lesson
   summary means actually reading the chapter. Darkstack's design
   gives that job to AI reader agents working under a strict checking
   procedure (Stage 3), and the app-load step (Stage 5) is also
   agent-driven. Everything else is plain scripts.
4. **A place to host the app and the audio.** The study app is a small
   web app with its data bundled in; the audio is a folder of mp3s on
   any static host that supports seekable playback (HTTP Range).
5. **Optional: Kavita.** If you run a Kavita ebook server, the same
   EPUBs live there for reading, and lessons can link straight to the
   book. Darkstack works without it.

## The seven stages, in order

Run them in order. Stages 1, 2, and 4 are scripts; the orchestrator
(`pipeline/ingest.py`) runs those three for you and then stops and
tells you what remains.

1. **Extract.** The script pulls each book apart into chapters,
   following the book's own table of contents, and lays out a tidy
   *corpus*: one folder per book, a manifest, and a chunked index
   (chunks of roughly 700–900 words).
2. **Classify.** Not every "chapter" in an ebook is a lesson. Part
   dividers, copyright pages, indexes, and about-the-author pages get
   tiered out, so they never become lessons or inflate your progress.
   Real chapters, appendices, and forewords/prefaces/glossaries stay.
   The script flags any suspiciously short "chapter" — promo inserts
   hide there — and a human or agent eyeballs each flag before moving
   on.
3. **Full-read lessons.** The heart of it. Reader agents read every
   kept chapter completely, in order — no skimming, no sampling — and
   write a lesson for each: a summary, the key points, and a
   three-question quiz with explanations. A coordinator checks every
   lesson against the classification (right book, right chapter,
   right counts) before it joins the seed set. *This stage is a
   documented procedure, not a script* — it is reading comprehension,
   and pretending a script does it would be a lie.
4. **Embeddings.** A script turns the real-content chunks into
   vectors with a small, free, local model (bge-small). This is what
   powers search later. It ends with a self-test: a few paraphrased
   questions must retrieve the right chapters, or something is wrong
   and you stop.
5. **App seed.** The verified lessons and the fresh embeddings are
   loaded into the app. One honest catch: the app's seed routine only
   fills an *empty* database. Adding a new book to an app you're
   already using means the load step inserts it directly — the
   runbook says exactly this, because it's the easiest step to get
   silently wrong.
6. **Study guides.** You decide which *guided paths* (cross-book
   study routes) the new book belongs in — that placement is a human
   decision, never a guess. Then a generator builds one PDF per path:
   the lessons in order, a self-test, a printed mastery exam,
   capstone scenarios, and the answer keys. A verifier checks the
   guides against the seed data.
7. **Audio.** Each lesson is narrated (book title, chapter title,
   summary, key points) into an mp3 named by book and chapter,
   re-encoded small for hosting, and put where the app can stream it.
   Rendering a whole library takes a while and is resumable — it
   picks up where it left off. Any text-to-speech voice you have the
   right to use works.

After that, adding another book is the same seven steps, and the
runbook ends with a checklist for exactly that.

## Honest limits

- **Stage 3 is agent-driven, on purpose.** Lesson quality comes from
  full reads plus coordinator verification. Budget real time and real
  checking for it; on a big library, expect some reader batches to
  fail on rate limits and need re-dispatching. That's normal.
- **The app seed only seeds an empty database.** New books on a live
  app go in through the Stage 5 load, not the seed routine.
- **Text extraction is text only.** Figures, tables, and code
  formatting don't survive EPUB extraction. The lessons are faithful
  to the words; for diagrams, your reader (Kavita or any other) is
  still the source.
- **Guide and audio generators aren't shipped as scripts.** The
  runbook describes them to their exact output specs — file naming,
  narration format, guide section order — so you can reproduce them,
  but you'll write those two small tools yourself.
- **Search quality is bounded by the model.** bge-small is small and
  free and runs in the browser; it is very good at "which chapter
  talks about X" and not a research engine. The word-match fallback
  exists and is labeled when it happens.

## Where to go next

- [`pipeline/PIPELINE.md`](pipeline/PIPELINE.md) — the full runbook,
  stage by stage, with QA gates and failure modes.
- [`docs/architecture.md`](docs/architecture.md) — how the corpus,
  embeddings, app, guides, and audio fit together.
- [`README.md`](README.md) — the feature list and the licensing
  principle.
