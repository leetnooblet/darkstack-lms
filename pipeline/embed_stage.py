#!/usr/bin/env python3
"""Stage 4 — Embeddings.

Embeds the real-content chunks of a corpus so the app can run semantic
search over them. Run it with a Python that has fastembed and numpy
installed:

  python3 embed_stage.py \
      --corpus DIR --classification chapter-classification.json --out DIR

Keeps only chunks whose (book_slug, chapter_title) is a core/appendix/
reference chapter per the classification. Model: BAAI/bge-small-en-v1.5
(384-dim, L2-normalized) — the same model the app embeds queries with
in-browser (Xenova build), so vectors are comparable. No instruction
prefix on either side.

Outputs: chunk_embeddings.npy, chunks_meta.jsonl, embedding_info.json.
"""
import argparse
import json
import os
import sys

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
REAL_TIERS = {"core", "appendix", "reference"}
SELF_TEST_QUERIES = [
    "how do I stop an AI agent from being tricked by malicious instructions hidden in data",
    "what should a company check before letting employees use a workplace AI assistant",
    "how do you keep multiple AI agents from stepping on each other when they work together",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--classification", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    with open(a.classification) as f:
        classif = json.load(f)
    real = {(c["slug"], c["chapter_title"]) for c in classif
            if c["tier"] in REAL_TIERS}
    print(f"real chapters: {len(real)}", flush=True)

    chunks = []
    with open(os.path.join(a.corpus, "index.jsonl")) as f:
        for line in f:
            row = json.loads(line)
            if (row["book_slug"], row["chapter_title"]) in real:
                chunks.append(row)
    print(f"real-content chunks to embed: {len(chunks)}", flush=True)
    if not chunks:
        print("no chunks matched — check classification slugs/titles",
              file=sys.stderr)
        return 1

    from fastembed import TextEmbedding
    model = TextEmbedding(MODEL)
    texts = [c["text"] for c in chunks]
    vecs = np.array(list(model.embed(texts, batch_size=64)),
                    dtype=np.float32)
    norms = np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-12)
    vecs = vecs / norms

    os.makedirs(a.out, exist_ok=True)
    np.save(os.path.join(a.out, "chunk_embeddings.npy"), vecs)
    with open(os.path.join(a.out, "chunks_meta.jsonl"), "w") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(os.path.join(a.out, "embedding_info.json"), "w") as f:
        json.dump({"model": MODEL, "dims": int(vecs.shape[1]),
                   "chunks": int(vecs.shape[0]), "normalized": True},
                  f, indent=1)
    print(f"saved: {vecs.shape[0]} vectors x {vecs.shape[1]} dims",
          flush=True)

    # Self-test: paraphrase queries that share few words with the source.
    # QA gate: top-3 hits should be topically right chapters (a healthy
    # run scores roughly 0.7+ on its best hits). Eyeball the output;
    # nonsense rankings mean the wrong chunks or model got embedded.
    qvecs = np.array(list(model.embed(SELF_TEST_QUERIES)), dtype=np.float32)
    qvecs = qvecs / np.maximum(
        np.linalg.norm(qvecs, axis=1, keepdims=True), 1e-12)
    sims = qvecs @ vecs.T
    for qi, q in enumerate(SELF_TEST_QUERIES):
        top = np.argsort(-sims[qi])[:3]
        print(f"\nQ: {q}")
        for t in top:
            c = chunks[int(t)]
            print(f"  {sims[qi][t]:.3f}  {c['book_slug']} / "
                  f"{c['chapter_title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
