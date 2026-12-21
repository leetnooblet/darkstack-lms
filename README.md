# Darkstack

A self-hosted study LMS that turns **your own** EPUB library into
courses.

You feed it books you legally own. It reads every chapter in full and
builds a study console around them: lesson summaries, quizzes, spaced
review, guided cross-book paths, mastery exams, scenario capstones,
semantic search that runs in your browser, narrated audio lessons, and
printable PDF study guides. One reader, your books, your server.

## The licensing principle, plainly

**Bring your own books. The platform ships empty.**

Darkstack contains no book content: no texts, no lesson summaries, no
quiz questions, no embeddings, no seed data from anyone's library. The
pipeline in this repository turns EPUBs *you own* into an LMS for *your*
use. What you build from your own library is yours to study with; this
project gives you the machine, never the library. If you don't own a
book, it doesn't go in.

## How it works

```
EPUBs you own
  → extract      chapters follow each book's own table of contents
  → classify     real chapters vs. dividers & front/back matter
  → full-read    an agent reads every kept chapter, 100%, in order,
    lessons      and writes a summary, key points, and a 3-question quiz
  → embeddings   bge-small vectors over the real-content chunks
  → app          courses, progress, review queue, search, exams
  → guides       one PDF study guide per guided path
  → audio        one narrated mp3 per lesson
```

The pipeline is seven stages. Three are scripts (extract, classify,
embed). Two are agent-driven by design — writing a faithful lesson
summary is reading comprehension, not string processing — and are
documented as procedures with strict QA gates. The full runbook is
[`pipeline/PIPELINE.md`](pipeline/PIPELINE.md); a plain-language walk
through setup is [`START-HERE.md`](START-HERE.md); how the pieces fit
together is [`docs/architecture.md`](docs/architecture.md). Field
notes on hosting the narrated audio — and troubleshooting it when a
listener can't hear it — are in
[`docs/audio-hosting-and-troubleshooting.md`](docs/audio-hosting-and-troubleshooting.md).

## Features

- **Courses from your books** — one course per book; a lesson per real
  chapter (150–220-word summary, 4–6 key points, exactly 3 quiz
  questions with explanations).
- **Full reads, not samples** — lessons are written from 100% of each
  chapter, read sequentially. Sampling slices of long chapters is the
  failure mode this design replaced.
- **Spaced review queue** — missed questions return until you get them
  right; correct answers resurface on a 3 / 7 / 14 / 30-day ladder.
- **Guided paths** — cross-book study paths that sequence lessons from
  several books into one curriculum.
- **Mastery exams** — per path: a fresh random 30-question sample from
  the path's quiz pool, no feedback until the end, 80% to pass. Misses
  feed the review queue.
- **Scenario capstones** — per path: application questions grounded in
  specific lessons, with instant feedback and jump links back to the
  lessons they came from.
- **Semantic search in the browser** — questions are embedded on-device
  with the same bge-small model that embedded the library, and ranked
  against the stored vectors by cosine similarity. No server-side
  search calls; an honestly labeled word-match fallback if the model
  can't load.
- **Ask the Library** — an evidence-pack view: the passages themselves,
  in the books' own words, rather than a generated answer.
- **Listen mode** — pre-rendered narrated audio per lesson (book +
  chapter + summary + key points) with seek and playback speed;
  device speech synthesis as a labeled fallback.
- **PDF study guides** — one per path: lessons in path order, a
  self-test, a printed mastery exam, capstone scenarios, and answer
  keys. Downloadable inside the app.
- **Weak-spots stats** — per-book accuracy, most-missed questions with
  jump-to-lesson links, computed only from your real answer history.
- **Bookmarks and per-lesson notes**, a home widget (progress, reviews
  due, next lesson, lessons this week), and optional **Read in Kavita**
  links that open the same book in your Kavita reader.
- **A design that stays out of the reading's way** — a dark console
  theme: near-black surfaces, terminal cyan for "go", green only for
  passed/correct, red only for missed, monospace for headings and
  numerals, a clean sans for prose at a comfortable reading size, and
  no animation over text. Phone-first, fully usable on desktop.

## What you need

- EPUBs you own (DRM-free files you can read on your own machine).
- A machine to run the pipeline (Python 3; the scripted stages are
  standard-library-only except embeddings, which use fastembed).
- An AI agent you trust for the two agent-driven stages (full-read
  lessons and the app load) — see the honesty notes in the runbook.
- Somewhere to host the app and the audio files.
- Optional: a Kavita server for reading the books themselves.

## Status and honesty

This is a personal project shared as a platform and a method, not a
turnkey product. The shipped pipeline scripts cover stages 1, 2, and 4
plus the orchestrator. Stages 3 and 5 are documented procedures. The
study-guide generator and audio renderer from the reference build are
described to their output specs in the runbook rather than shipped.
Expect to adapt the app-load stage to your own app stack.

## License

See [`LICENSE`](LICENSE) — a limited-use license: personal,
educational, and internal use is permitted; commercial exploitation
and redistribution of the Work itself are not.
