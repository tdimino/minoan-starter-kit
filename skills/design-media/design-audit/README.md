# design-audit

Run systematic technical quality checks across accessibility, performance, responsive design, theming, and anti-patterns. Generates a scored `/20` report with P0–P3 severity ratings. Report-only—documents code-level defects for other skills to fix without modifying source files.

This is a code-level audit, not a UX critique. It evaluates what is measurable and verifiable in the implementation.

## Usage

```
/design-audit                             # Audit the active page or feature
/design-audit src/pages/pricing.tsx       # Audit a specific file or route
/design-audit checkout modal              # Audit a named component or flow
```

Natural-language triggers: `audit the design`, `check accessibility`, `technical review`, `performance audit`, `a11y check`.

### Inputs & Ignore List

Before scanning, the skill reads:

- `~/.claude/skills/minoan-frontend-design/SKILL.md` for anti-pattern and rejection guidance
- `.design-context.md` in the project root (if present) for intended audience, visual direction, and intentional tradeoffs
- `.design-critique/ignore.md` (if present)—a user-maintained ignore list shared with `/design-critique`. Any finding matching a non-empty, non-comment line (case-insensitive substring) is silently dropped so acknowledged tradeoffs are not re-raised

## The 5 Dimensions

Each dimension is scored `0–4` using criteria from `minoan-frontend-design/references/heuristics-scoring.md`, for a maximum total of **20**.

| # | Dimension | What It Checks | Scale (`0 → 4`) |
|---|-----------|----------------|-----------------|
| 1 | **Accessibility** | Contrast ratios (`< 4.5:1`, or `7:1` AAA), missing ARIA roles/labels/states, focus indicators, tab order, keyboard traps, semantic HTML (headings, landmarks, divs-as-buttons), form labels and error messaging | `0` Inaccessible → `4` WCAG AA fully met |
| 2 | **Performance** | Layout thrashing in loops, expensive animations (casual layout-property animation, unbounded blur/filter/shadow effects, dropped frames), missing lazy loading or asset optimization, `will-change` misuse, bundle bloat, unnecessary re-renders | `0` Severe issues → `4` Fast and lean |
| 3 | **Responsive Design** | Fixed widths breaking on narrow viewports, touch targets `< 44×44px`, horizontal overflow, missing breakpoints or mobile variants | `0` Desktop-only → `4` Fluid across all viewports |
| 4 | **Theming** | Hard-coded colors bypassing design tokens, broken or missing dark mode variants, mixed token systems, pure black (`#000`) or untinted pure gray where the palette calls for tinted neutrals | `0` No theming → `4` Full token system |
| 5 | **Anti-Patterns** | AI slop tells checked against `minoan-frontend-design/references/anti-patterns.md`—side-tab borders, gradient text, generic fonts, hero metric templates, glassmorphism, and related tells | `0` 5+ tells → `4` Distinctive and intentional |

### Rating Bands

| Score | Rating |
|-------|--------|
| `18–20` | Excellent |
| `14–17` | Good |
| `10–13` | Acceptable |
| `6–9` | Poor |
| `0–5` | Critical |

### Severity Ratings (`P0–P3`)

| Priority | Level | Meaning | Action |
|----------|-------|---------|--------|
| **P0** | Blocking | Prevents task completion | Fix immediately |
| **P1** | Major | Significant difficulty or WCAG AA violation | Fix before release |
| **P2** | Minor | Annoyance with a workaround | Fix in next pass |
| **P3** | Polish | Nice-to-fix, minimal user impact | Fix if time permits |

## Report Output

Every run produces six structured sections:

1. **Audit Health Score**—5-row scorecard with per-dimension scores, key finding per dimension, total `/20`, and rating band
2. **Anti-Patterns Verdict**—pass/fail assessment of whether the interface reads as AI-generated, citing specific tells
3. **Findings by Severity**—every issue tagged `P0–P3` with component/file/line location, category, user impact, and concrete fix recommendation
4. **Systemic Issues**—recurring defects pointing to architectural or token-system gaps rather than one-off mistakes
5. **Positive Findings**—sound implementation practices worth preserving
6. **Recommended Actions**—prioritized command sequence (`P0` first), ending with `/design-polish` when fixes are needed and pointing to `/design-critique` for UX-level review

Re-run `/design-audit` after applying fixes to measure score improvement.

## Where It Fits in the Pipeline

`design-audit` is the first gate of the 3-step QA stage in the frontend design pipeline:

```
Plan → /shape (.design-context.md) → /design-md (DESIGN.md) → /minoan-frontend-design
     → /design-audit → /design-critique → /design-polish
```

| Skill | Focus | Score | Edits Code | Persists Snapshots |
|-------|-------|-------|------------|--------------------|
| **`design-audit`** | Code-level technical quality (a11y, perf, responsive, theming, anti-patterns) | `/20` | No (report-only) | No |
| [`design-critique`](../design-critique/README.md) | UX & design direction (Nielsen heuristics, cognitive load, personas, emotional journey) | `/40` | No (report-only) | Yes (`.design-critique/`) |
| [`design-polish`](../design-polish/README.md) | Design-system alignment, interaction states, motion, micro-details, cleanup | 23-item gate | Yes | Reads `.design-critique/` |

## Structure & Dependencies

```
design-audit/
├── SKILL.md     # Diagnostic rubric, scoring criteria, and report format
└── README.md    # This file
```

**Peer dependency**: [`minoan-frontend-design`](../minoan-frontend-design/README.md) installed at `~/.claude/skills/minoan-frontend-design/`. `design-audit` loads three shared references from it:

- `SKILL.md`—core aesthetic and rejection rules
- `references/heuristics-scoring.md`—0–4 technical dimension rubric and P0–P3 severity definitions
- `references/anti-patterns.md`—full anti-pattern and technical standards checklist

## Installation

```bash
# Copy (alongside minoan-frontend-design if not already installed)
cp -r skills/design-media/minoan-frontend-design ~/.claude/skills/
cp -r skills/design-media/design-audit ~/.claude/skills/

# Or symlink from this repo
ln -s "$(pwd)/skills/design-media/design-audit" ~/.claude/skills/design-audit
```

## Credits

- **[Impeccable](https://github.com/pbakaus/impeccable)** by [Paul Bakaus](https://github.com/pbakaus)—decomposed design QA command architecture and anti-pattern checklist (selectively adapted through v4.1.2).
