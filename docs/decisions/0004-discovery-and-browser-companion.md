# ADR-0004: Playlist discovery and the browser companion

- Status: **Accepted** — discovery adapters are Phase 2 work; the browser
  companion is deferred to a recovery role
- Date: 2026-07-16 (updated the same evening with the Phase 0B spike result)

## Context

The official API is cheap and stable for public/custom playlist metadata, but
private user data requires OAuth, and `Watch Later` items cannot be read through
the API at all. The official transcript endpoint does not solve general
third-party access either (see ADR-0002).

## Decision — discovery

1. A YouTube Data API adapter for public/custom playlist discovery.
2. `yt-dlp --flat-playlist` as a fallback that needs no API key.
3. A small browser companion, talking to a loopback service, for Watch
   Later/private/ad-hoc content.
4. Where possible, the companion also imports timestamped segments from the
   transcript panel.

Items 1 and 2 are Phase 2 work and stand as written.

## Decision — the companion is deferred

Item 3 was originally motivated by an expected subset of videos that the
unofficial adapters could not reach. **The Phase 0B spike produced no such
subset**: 60/60 jobs succeeded, both providers at 30/30. The companion therefore
has nothing to recover today.

It is **deferred, not rejected**. It remains the right mechanism for the two
cases the measurement did not cover and cannot cover:

- Watch Later and private playlists, which no unofficial adapter reaches because
  the limit is authorization, not rate.
- A future blocked subset, if one appears once the fixture broadens beyond 30
  videos.

It is not a Phase 1 dependency and no work goes into it until one of those cases
is real. If it is ever built, the security constraints below apply.

## Security constraints (unchanged, and binding if the companion is built)

- The companion sends only a video ID plus timestamped segments to localhost.
- It never exports cookies.
- The local service listens on `127.0.0.1` only, requires a pairing token,
  enforces an origin allowlist and a size limit, and accepts no raw cookies.

## Consequences

- The official API is not misused as a transcript source.
- No product promise depends on Watch Later.
- Personal use stays fluid.
- A headless browser is never the production path.
- The extension's separate security, versioning and UI maintenance surface is a
  cost we defer rather than pay speculatively.
