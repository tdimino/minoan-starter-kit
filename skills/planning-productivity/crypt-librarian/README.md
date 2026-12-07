# Crypt Librarian Skill

The Crypt Librarian is a film-research and curation skill backed by the
`crypt-librarian` repository. It combines a calibrated personal archive with
web research, institutional programming, content validation, and provenance.

## What It Does

- Searches `films.json` first so prior ratings and commentary guide discovery.
- Finds films by mood, theme, director, era, literary texture, or connection.
- Searches current and older indexed Criterion, Film at Lincoln Center, and
  Philadelphia Lightbox programming.
- Uses Keenable, Exa, Firecrawl, and Perplexity for complementary research.
- Separates unfiltered discovery from taste/content validation.
- Produces recommendations with official source provenance, warnings,
  availability, trailers, and posters when requested.

## Invocation

```text
/crypt-librarian find an atmospheric pre-1990 occult mystery
/crypt-librarian show the latest Criterion and Lightbox picks
/crypt-librarian find restorations programmed by Film at Lincoln Center
/crypt-librarian search historical repertory programs for revisionist noir
/crypt-librarian ignore the usual filters and find recent Korean thrillers
/crypt-librarian use the essay-documentary theme for films like Adam Curtis and Sherman's March
```

The default persona favors pre-2016 literary, gothic, occult, noir, and
historical cinema. Explicit requests outside that profile use flexible discovery;
the user's current request takes precedence.

## Repository Runtime

The skill manifest lives at:

```text
~/.claude/skills/crypt-librarian/SKILL.md
```

Codex accesses the same installation through the local
`~/.codex/skills/crypt-librarian` link. Runtime scripts, taste state, database,
and the VELVET CATALOGUE app live at:

```text
~/Desktop/Programming/crypt-librarian
```

The personal skill and repository are complementary: the skill encodes the
workflow; the repository supplies deterministic tools and persistent state.

## Institutional Program Search

```bash
cd ~/Desktop/Programming/crypt-librarian

# Current configured landing pages
python3 scripts/cinema_search.py latest

# Ranked current + historical indexed search
python3 scripts/cinema_search.py search "gothic vampire restoration"
python3 scripts/cinema_search.py history "1970s political paranoia" --json

# Reusable theme presets, including open documentary searches
python3 scripts/cinema_search.py themes
python3 scripts/cinema_search.py search "roads and national identity" \
  --theme essay-documentary --source filmlinc,lightbox

# Provider and coverage diagnostics
python3 scripts/cinema_search.py coverage
```

`latest` uses Firecrawl. `search` and `history` (aliases) fan out across
available Keenable, Exa, and Firecrawl providers. Results are official program
pages—not necessarily individual movies—and may include events, series, lineups,
collections, Top 10 lists, festival pages, and program guides. The skill opens
promising pages, extracts candidate films, then applies the request's filters.

Historical search can find older indexed pages missing from live navigation,
but it is a ranked top-k search, not an exhaustive institutional export. It
cannot recover deleted, never-indexed, blocked, or physical-only archive records.

See the repository's `agent_docs/cinema-program-search.md` for exact source
surfaces, backend setup, output fields, and coverage boundaries.

## Search Themes

Themes make departures from the default taste profile explicit. They contribute
retrieval terms, anchors, source types, and policies for taste, year, region,
and form while preserving the user's own query. Themes can be combined by
repeating `--theme`; content warnings remain a separate validation layer.

The `essay-documentary` preset joins Adam Curtis-style archival systems analysis
with the first-person, digressive journey of Ross McElwee's *Sherman's March*.
Other presets cover observational documentary, archival memory, political
systems, outsider artists, queer underground/camp, formal experimentation,
global repertory, contemporary festivals, and comedy wildcards.

The source catalog is `agent/search_themes.json` in the repository. See
`references/search-themes.md` for invocation patterns and preset selection.

## Provider Setup

| Provider | Requirement | Main role |
|---|---|---|
| Keenable | `KEENABLE_API_KEY` and installed `keenable` skill/script | Site-restricted and point-in-time indexed search |
| Exa | `EXA_API_KEY`, `requests`, and bundled/installed Exa script | Semantic discovery of older official pages |
| Firecrawl | Authenticated `firecrawl` CLI, normally `FIRECRAWL_API_KEY` | Live landing pages and link maps |
| Perplexity | Configured MCP integration | Critical discourse and content validation |

Run `python3 scripts/cinema_search.py coverage` to confirm local readiness.

## Persistent State

- `films.json` — source of truth for watched/to-watch films and calibrated taste
- `crypt-librarian.db` — candidates, declined films, and discovery provenance
- `candidates.json` — review queue generated by the autonomous curation flow
- `agent_docs/` — detailed repository workflows and architecture

Discovery does not automatically add films. Confirm metadata, deduplicate against
the archive and declined list, validate content, and preserve source URLs before
archiving a candidate.
