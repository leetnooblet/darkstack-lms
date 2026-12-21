# Audio hosting & troubleshooting

Field notes from the reference build, December 2026: what it took to
take Listen mode from "the device reads it aloud" to real hosted
recordings, and how the failures along the way were diagnosed. Written
generically so it applies to any build of this shape — an app on one
origin, a large set of static audio files on another.

## What changed

Listen mode originally used the device's built-in speech synthesis.
It works everywhere and sounds like a robot. The upgrade:

1. **Render every lesson** with a real text-to-speech voice —
   narration is book title + chapter title + summary + key points,
   one MP3 per lesson, rendered in resumable parallel shards that
   skip files already done.
2. **Re-encode for the web.** The render bitrate is overkill for
   speech. Re-encoding to 48 kbps mono took the full set from
   ~1.0 GB to ~373 MB with no audible loss for narration, and the
   smaller files start faster on mobile connections.
3. **Host the files statically.** A plain static file server (nginx
   in the reference build) serves a flat directory of files named
   `<book-slug>-<chapter-index:02d>.mp3`, published on its own
   hostname (e.g. `audio.example.com`) through the same tunnel /
   reverse proxy that already served the book server. Requirements
   are modest: correct `audio/mpeg` content type and **Range
   support**, so players can seek.
4. **Wire the app to the files.** One `AUDIO_BASE` constant; the
   lesson view builds `{AUDIO_BASE}/{slug}-{idx:02d}.mp3` from the
   same slug/index the lesson already carries. A single reusable
   `<audio>` element with play/pause state, a seek slider, and
   playback-rate control. Device speech synthesis remains **only**
   as a fallback when a file fails to load, labeled on screen:
   *"Using the device voice — the recorded audio isn't available."*
5. **Verify the mapping before shipping.** Every lesson in the
   catalog was cross-checked against the hosted filenames — 1:1,
   no gaps, no extras — before the app edit went live.

## Troubleshooting

### The fallback note appears — where do you look?

The note means the `<audio>` element reported an error for that
lesson. It does not tell you why. Work the layers in order:

1. **Fetch the exact URL the app builds** — not a similar file from
   another book — from the public side. Check status, content type,
   and a `Range: bytes=0-99` request (expect `206` and exactly the
   bytes you asked for). A surprising number of "the host is broken"
   reports are one file, one slug, one index being wrong.
2. **List the host's directory** and compare against the app's
   naming scheme. Long unhyphenated slugs are where mismatches hide.
3. **Then check the listener's network** (see the DNS section) —
   especially if the file fetches fine from everywhere except the
   one machine that matters.

### CORS is probably not your problem

A plain `<audio>` element with no `crossOrigin` attribute does
**not** need CORS permission to play cross-origin media, and
playback sends no preflight. If you find yourself adding
`Access-Control-Allow-Origin` headers to cure a playback failure,
stop and check the layers above first. (The reference build's host
sends the headers anyway now — harmless, and useful if loading ever
moves to `fetch()` — but they were not the fix.)

### New subdomain works everywhere except one network: DNS negative caching

The most expensive failure in this rollout cost an afternoon and
was not in the app, the host, or the tunnel at all.

Symptoms: a brand-new hostname resolves and serves correctly from
the public internet and from other networks, but one machine —
typically the owner's own PC — reports the name does not exist
(`ERR_NAME_NOT_RESOLVED`), while older hostnames on the same domain
work fine on that same machine.

Cause: some resolver on that machine's path looked the name up
**before the DNS record existed** and cached the "does not exist"
answer. Negative answers are cacheable for the zone's SOA minimum
TTL — commonly 1800 seconds, sometimes longer in practice.

Diagnose layer by layer instead of flushing things at random.
Query each resolver explicitly (`nslookup <name> <resolver>`):

- the machine's **default resolver** (often the home router),
- your **local DNS filter** if you run one (e.g. AdGuard Home),
- a **public resolver** (e.g. 8.8.8.8).

In the reference incident, the public resolver and the local filter
answered correctly while the home **router** — the PC's actual
default resolver — kept serving the cached negative answer.
Restarting the filter and flushing the OS cache changed nothing,
because neither was the layer holding the bad answer.

Fixes, in increasing order of disruption:

- **Wait** for the negative TTL to expire.
- **Flush or restart the layer that is actually caching it** once
  you've identified it.
- **Point the affected machine at a resolver that answers
  correctly** (here: the local filter directly instead of the
  router). Immediate, reversible, and scoped to one machine.

Prevention: **create the DNS record before you wire anything to
the new name.** The negative-cache window only opens when something
looks the name up before it exists — and during a rollout,
everything looks it up early.

### Static host returns 403 on files that are definitely there

Check permissions before config. Files extracted from an archive
can land with restrictive modes (e.g. `660`) that the web server's
user cannot read. Audio files served publicly should be
world-readable (`644`).

### Tunnel routes and DNS are separate operations

With a remotely managed tunnel, adding a public hostname is a
tunnel-configuration change; the DNS record is a separate step, and
your API token may have DNS edit permission while lacking tunnel
permission (the reference build's token did — DNS via API, tunnel
routes via the provider dashboard). Mirror the shape of an existing
working record/route rather than inventing one, and verify the
finished route list in the dashboard afterward.

### Verify where the listening will happen

A `200` from a datacenter, a sandbox, or your phone on mobile data
proves the public path works. It says nothing about the owner's
home network, their router's cache, or their app window. The final
check for an audio feature is: **the actual file, on the actual
machine, in the actual app.** Budget the last troubleshooting round
for that machine, not for your own.
