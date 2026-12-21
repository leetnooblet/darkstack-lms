#!/usr/bin/env python3
"""Stage 1 — Extract: EPUB(s) -> Darkstack corpus.

Produces the corpus format the rest of the pipeline consumes:

  <corpus>/manifest.json            [{slug, title, author, chapters, words, source_file}]
  <corpus>/index.jsonl              {book_slug, chapter_title, chunk_idx, text}
                                    chunk_idx is PER CHAPTER (resets to 0);
                                    chunks are <=850 words, split on paragraph
                                    boundaries, lossless (chunk words sum to
                                    chapter words).
  <corpus>/books/<slug>/meta.json   same fields as the manifest entry
  <corpus>/books/<slug>/chapters.json  [{chapter_title, text}]

Chapters follow the book's own table of contents: a new chapter starts at
each spine document the TOC points at; spine documents with no TOC entry
append to the current chapter. Slug = book title lowercased, [a-z0-9] only.

Stdlib only (no ebooklib dependency). Merging: books whose slug already
exists in the corpus manifest are skipped with a warning, so re-running is
safe and new books append.

Usage:
  python3 extract_epub.py <epub-or-folder> [<epub-or-folder> ...] --corpus DIR
"""
import argparse
import json
import os
import re
import sys
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

CHUNK_MAX_WORDS = 850
BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br",
              "tr", "blockquote", "section", "article", "pre"}


def local(tag):
    return tag.rsplit("}", 1)[-1]


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [ln.strip() for ln in raw.split("\n")]
        out, blank = [], False
        for ln in lines:
            if ln:
                out.append(ln)
                blank = False
            elif not blank and out:
                out.append("")
                blank = True
        return "\n".join(out).strip()


def slugify(title, fallback):
    slug = re.sub(r"[^a-z0-9]", "", (title or "").lower())
    return slug or re.sub(r"[^a-z0-9]", "", fallback.lower())


def read_epub(path):
    """Return (title, author, [(chapter_title, text), ...])."""
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    container = ET.fromstring(z.read("META-INF/container.xml"))
    opf_path = None
    for el in container.iter():
        if local(el.tag) == "rootfile":
            opf_path = el.get("full-path")
            break
    opf_dir = os.path.dirname(opf_path)
    opf = ET.fromstring(z.read(opf_path))

    title = author = ""
    manifest = {}   # id -> (href, media_type)
    spine = []      # idrefs in order
    toc_id = None
    for el in opf.iter():
        lt = local(el.tag)
        if lt == "title" and not title:
            title = (el.text or "").strip()
        elif lt == "creator" and not author:
            author = (el.text or "").strip()
        elif lt == "item":
            manifest[el.get("id")] = (el.get("href"), el.get("media-type"))
        elif lt == "itemref":
            spine.append(el.get("idref"))
        elif lt == "spine":
            toc_id = el.get("toc")

    def full(href):
        return os.path.normpath(os.path.join(opf_dir, href)) if opf_dir else href

    # TOC labels: href (fragment stripped) -> label, first entry wins.
    toc_labels = {}
    ncx_href = None
    if toc_id and toc_id in manifest:
        ncx_href = manifest[toc_id][0]
    else:
        for href, mt in manifest.values():
            if href and href.endswith(".ncx"):
                ncx_href = href
                break
    if ncx_href and full(ncx_href) in names:
        ncx = ET.fromstring(z.read(full(ncx_href)))
        ncx_dir = os.path.dirname(full(ncx_href))
        for np_ in ncx.iter():
            if local(np_.tag) != "navPoint":
                continue
            label, src = None, None
            for child in np_.iter():
                if local(child.tag) == "text" and label is None:
                    label = (child.text or "").strip()
                elif local(child.tag) == "content":
                    src = child.get("src")
            if label and src:
                href = os.path.normpath(
                    os.path.join(ncx_dir, src.split("#")[0]))
                toc_labels.setdefault(href, label)
    else:
        # EPUB3 nav document fallback.
        for href, mt in manifest.values():
            if mt == "application/xhtml+xml" and href and (
                    href.endswith("nav.xhtml") or href.endswith("toc.xhtml")):
                try:
                    nav = ET.fromstring(z.read(full(href)))
                except ET.ParseError:
                    continue
                for a in nav.iter():
                    if local(a.tag) == "a" and a.get("href"):
                        label = "".join(a.itertext()).strip()
                        target = os.path.normpath(os.path.join(
                            opf_dir, a.get("href").split("#")[0]))
                        if label:
                            toc_labels.setdefault(target, label)
                break

    chapters = []   # [title, [text parts]]
    current = None
    for idref in spine:
        if idref not in manifest:
            continue
        href, mt = manifest[idref]
        if mt != "application/xhtml+xml" or not href:
            continue
        fpath = full(href)
        if fpath not in names:
            continue
        parser = TextExtractor()
        parser.feed(z.read(fpath).decode("utf-8", "replace"))
        text = parser.text()
        if not text:
            continue
        label = toc_labels.get(fpath)
        if label and (current is None or current[0] != label):
            current = [label, []]
            chapters.append(current)
        elif current is None:
            stem = os.path.splitext(os.path.basename(href))[0]
            current = [stem, []]
            chapters.append(current)
        current[1].append(text)

    out = [(t, "\n\n".join(parts).strip()) for t, parts in chapters]
    return title, author, [(t, txt) for t, txt in out if txt]


def chunk_chapter(text):
    """Split chapter text into <=850-word chunks on paragraph boundaries."""
    paras = [p for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    chunks, cur, cur_words = [], [], 0
    for p in paras:
        w = len(p.split())
        if cur and cur_words + w > CHUNK_MAX_WORDS:
            chunks.append("\n".join(cur))
            cur, cur_words = [], 0
        # A single paragraph longer than the cap is hard-split by words.
        while w > CHUNK_MAX_WORDS:
            words = p.split()
            chunks.append(" ".join(words[:CHUNK_MAX_WORDS]))
            p = " ".join(words[CHUNK_MAX_WORDS:])
            w = len(p.split())
        if p.strip():
            cur.append(p)
            cur_words += w
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs", nargs="+", help="EPUB files or folders of EPUBs")
    ap.add_argument("--corpus", required=True, help="corpus output directory")
    a = ap.parse_args()

    files = []
    for inp in a.inputs:
        if os.path.isdir(inp):
            files += sorted(os.path.join(inp, f) for f in os.listdir(inp)
                            if f.lower().endswith(".epub"))
        elif inp.lower().endswith(".epub"):
            files.append(inp)
    if not files:
        print("no EPUB files found", file=sys.stderr)
        return 1

    os.makedirs(os.path.join(a.corpus, "books"), exist_ok=True)
    man_path = os.path.join(a.corpus, "manifest.json")
    manifest = []
    if os.path.exists(man_path):
        manifest = json.load(open(man_path))
    known = {b["slug"] for b in manifest}
    idx_path = os.path.join(a.corpus, "index.jsonl")
    idx = open(idx_path, "a", encoding="utf-8")

    added = 0
    for path in files:
        title, author, chapters = read_epub(path)
        slug = slugify(title, os.path.splitext(os.path.basename(path))[0])
        if slug in known:
            print(f"SKIP {slug}: already in corpus manifest")
            continue
        words = sum(len(t.split()) for _, t in chapters)
        entry = {"slug": slug, "title": title, "author": author,
                 "chapters": len(chapters), "words": words,
                 "source_file": os.path.basename(path)}
        bdir = os.path.join(a.corpus, "books", slug)
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "meta.json"), "w") as f:
            json.dump(entry, f, indent=1, ensure_ascii=False)
        with open(os.path.join(bdir, "chapters.json"), "w") as f:
            json.dump([{"chapter_title": t, "text": txt}
                       for t, txt in chapters], f, ensure_ascii=False)
        nchunks = 0
        for t, txt in chapters:
            for ci, chunk in enumerate(chunk_chapter(txt)):
                idx.write(json.dumps({"book_slug": slug, "chapter_title": t,
                                      "chunk_idx": ci, "text": chunk},
                                     ensure_ascii=False) + "\n")
                nchunks += 1
        manifest.append(entry)
        known.add(slug)
        added += 1
        print(f"OK {slug}: {len(chapters)} chapters, {words} words, "
              f"{nchunks} chunks  ({title})")
    idx.close()
    with open(man_path, "w") as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)
    print(f"corpus now holds {len(manifest)} books ({added} added)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
