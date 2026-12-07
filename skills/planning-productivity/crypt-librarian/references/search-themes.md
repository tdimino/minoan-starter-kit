# Search Themes

Read this reference when a request names a theme, asks for documentaries, or
deliberately departs from the Crypt Librarian's default taste profile.

## How themes work

A theme is a retrieval preset with four parts:

- Query vocabulary for the mode.
- Reference films and filmmakers that improve semantic retrieval.
- Source types likely to contain useful programs.
- A policy for taste, release year, region, and cinematic form.

Themes do not replace the user's words and do not automatically waive content
validation. Combine themes only when both materially describe the request.

```bash
cd ~/Desktop/Programming/crypt-librarian
python3 scripts/cinema_search.py themes
python3 scripts/cinema_search.py themes essay-documentary --json
python3 scripts/cinema_search.py search "suburban America" \
  --theme essay-documentary --source filmlinc,lightbox
python3 scripts/cinema_search.py history "lost cities" \
  --theme archival-memory --theme global-repertory
python3 scripts/flexible_discovery.py "family journeys" --theme essay-documentary
```

## Built-in presets

| ID | Use for |
|---|---|
| `essay-documentary` | Adam Curtis, *Sherman's March*, archival collage, systems analysis, first-person quests, digressive travel, and hybrid nonfiction |
| `observational-documentary` | Frederick Wiseman-style institutions, communities, labor, process, and direct cinema |
| `archival-memory` | Found footage, home movies, cultural memory, lost places, and media archaeology |
| `political-systems` | Propaganda, surveillance, bureaucracy, conspiracy, state violence, and manufactured reality |
| `outsider-artists` | Eccentric artists, private cosmologies, creative obsession, and difficult production histories |
| `queer-underground-camp` | Camp melodrama, drag, transgressive independent work, theatrical artifice, and midnight cinema |
| `formal-experiment` | Structural, durational, text-based, expanded, experimental, and hybrid cinema |
| `global-repertory` | Region-open restorations, rediscoveries, archives, and under-circulated film histories |
| `contemporary-festival` | Post-2016 festival discoveries, new directors, and recent independent film |
| `comedy-wildcard` | Screwball, deadpan, absurdist, regional, and ensemble comedy |
| `crypt-default` | The established literary, gothic, occult, noir, and historical profile |

## Essay-documentary routing

Choose `essay-documentary` when the request resembles either or both of these
poles:

1. Adam Curtis: archival montage, voice-over argument, political systems,
   technology, ideology, media, and unintended historical consequences.
2. *Sherman's March*: autobiographical travelogue, comic failure, regional
   observation, romantic digression, and the filmmaker's presence as part of
   the investigation.

Search documentary, essay film, personal nonfiction, hybrid film, public-media
archives, museum programs, and documentary festivals. Permit any year or region.
Rank resonance with the requested pole above conformity with the default gothic
profile. Report difficult real-world material with concise content notes rather
than silently discarding nonfiction solely for being outside the house taste.

## Customization

The repository catalog at `agent/search_themes.json` is the source of truth.
Edit it to add a durable preset, or point `CRYPT_LIBRARIAN_THEME_FILE` at another
catalog for local experiments. Keep IDs lowercase and hyphenated, use concise
retrieval terms, and distinguish relaxed taste policy from content validation.
