# design-critique

Evaluate a feature, page, or component from a UX and design-director perspective. Combines holistic design review, Nielsen's 10 usability heuristics (`/40`), cognitive load analysis, emotional journey mapping, persona-based walkthroughs, and systematic anti-pattern detection. Report-only—documents issues without editing source files, and persists timestamped snapshots so `/design-polish` can fold findings into execution and trends can be tracked across runs.

## Usage

```
/design-critique                          # Critique the active page or feature
/design-critique src/pages/index.tsx      # Critique a concrete file
/design-critique the settings modal       # Critique a named UI area (resolved to a file path)
```

Natural-language triggers: `critique`, `UX review`, `design feedback`, `how does this look`, `evaluate the design`, `component review`.

## How It Works

### Preparation

1. **Context check**—reads `~/.claude/skills/minoan-frontend-design/SKILL.md` and `.design-context.md` in the project root. If no `.design-context.md` exists, asks about audience and intended feel before scoring—context determines whether a design choice is right or wrong.
2. **Target resolution**—maps conversational references ("the homepage", "the settings modal") to a concrete file path (`src/pages/index.tsx`, `src/components/Settings.tsx`). File paths stay stable across runs; dev-server ports drift.
3. **Ignore list**—reads `.design-critique/ignore.md` if present. Each non-empty, non-comment line is matched as a case-insensitive substring; matching findings are silently dropped so acknowledged tradeoffs or intentional deviations are not re-raised.

### Step 1: LLM Design Review

Reads the relevant HTML/CSS/JS/TS files and visually inspects via browser automation when available (always opening a **new tab** so existing page state cannot contaminate the review). Evaluates five lenses as a design director:

- **AI Slop Detection**—applies the "would someone immediately believe AI made this?" test against the rejection guidelines (AI palettes, gradient text, glassmorphism, hero metric templates, identical card grids, generic and second-tier default fonts like Fraunces/Instrument Sans/Outfit, side-tab borders).
- **Holistic Design Review**—visual hierarchy (eye flow, primary action clarity), composition (balance, whitespace, rhythm), typography, color cohesion, and states/edge cases (empty, loading, error, success).
- **Cognitive Load**—runs the 8-item checklist from `references/cognitive-load.md` (`0–1` low, `2–3` moderate, `4+` critical), flags decision points exceeding **4 visible options** (Cowan's working-memory limit), and verifies progressive disclosure.
- **Emotional Journey**—evaluates intended vs. evoked emotion, the **peak-end rule** (positive peak and clean resolution), and **emotional valleys** at high-stakes actions (payment, delete, commit) for anxiety interventions (progress indicators, reassurance copy, undo).
- **Nielsen's 10 Heuristics**—scores every heuristic `0–4`.

### Step 2: Systematic Anti-Pattern Check

Walks `minoan-frontend-design/references/anti-patterns.md` item by item against the code, scoped to design-quality anti-patterns (deferring technical dimension scoring to `/design-audit`).

### Step 3: Combined Report

Synthesizes both passes, noting where the holistic review and systematic checklist agree and where one caught issues the other missed.

## Design Health Score (`/40`)

Each of Nielsen's 10 Usability Heuristics is scored `0–4` (`0` = absent/broken, `4` = genuinely excellent—most real interfaces score `20–32`).

| # | Heuristic | What `4/4` Looks Like |
|---|-----------|----------------------|
| 1 | Visibility of System Status | Every action gives timely, legible feedback |
| 2 | Match Between System and Real World | Fluent domain language and natural ordering throughout |
| 3 | User Control and Freedom | Full undo, cancel, and escape paths everywhere |
| 4 | Consistency and Standards | Fully cohesive patterns, terminology, and conventions |
| 5 | Error Prevention | Guardrails and smart defaults make errors nearly impossible |
| 6 | Recognition Rather Than Recall | Options and context stay visible and discoverable |
| 7 | Flexibility and Efficiency of Use | Accelerators and shortcuts serve experts without slowing novices |
| 8 | Aesthetic and Minimalist Design | Every element earns its pixel; clear visual hierarchy |
| 9 | Help Users Recognize, Diagnose, and Recover from Errors | Plain-language diagnosis with constructive inline recovery |
| 10 | Help and Documentation | Concise, searchable, task-focused contextual guidance |

### Rating Bands

| Score | Rating | Meaning |
|-------|--------|---------|
| `36–40` | Excellent | Minor polish—ship it |
| `28–35` | Good | Solid foundation; address weak spots |
| `20–27` | Acceptable | Significant improvements needed |
| `12–19` | Poor | Major UX overhaul required |
| `0–11` | Critical | Redesign needed |

## Persona-Based Testing

Selects 2–3 relevant archetypes from `references/personas.md` and walks each through the primary user action, citing exact elements and interactions that fail them:

| Persona | Archetype | Primary Stress Test |
|---------|-----------|---------------------|
| **Alex** | Impatient Power User | Keyboard shortcuts, batch workflows, skippable motion, low click count |
| **Jordan** | Confused First-Timer | Labeled navigation, plain language, visible help, clear next steps |
| **Sam** | Accessibility-Dependent User | Linear tab order, ARIA/headings, focus rings, non-color indicators, 200% zoom |
| **Riley** | Deliberate Stress Tester | Empty/error states, long strings, back/refresh persistence, edge-case inputs |
| **Casey** | Distracted Mobile User | One-handed thumb reach, 44px tap targets, state survival across interruptions |

When `.design-context.md` or `DESIGN.md` defines a specific target audience, `design-critique` derives 1–2 additional project-specific personas from that context.

## Report Output

1. **Design Health Score**—10-heuristic table with scores, key issues, and `/40` total
2. **Anti-Patterns Verdict**—whether the design reads as AI-generated and which tells triggered
3. **What's Working**—2–3 specific strengths and why they succeed
4. **Priority Issues**—top 3–5 problems tagged `P0–P3` (blocking, major/WCAG, minor, polish) with user impact, concrete fix, and suggested follow-up command
5. **Persona Red Flags**—element-level failures per selected persona
6. **Recommended Actions**—prioritized command order ending with `/design-polish`, plus `/design-audit` for technical checks

## Critique Persistence & Trends

Every run saves a snapshot (fire-and-forget—write failures never block the report) to:

```
.design-critique/<YYYYMMDD-HHmmss>__<slug>.md
```

where `<slug>` is a kebab-case identifier derived from the resolved file path (for example, `src-pages-index` from `src/pages/index.tsx`). Each snapshot carries structured YAML frontmatter:

```yaml
---
target: "the homepage"
resolved: "src/pages/index.tsx"
total_score: 29
p0_count: 0
p1_count: 2
date: "2026-09-12T14:30:00Z"
---
```

- **Trend line**: After writing, `design-critique` reads prior snapshots for the same slug and appends the trajectory (`Trend for src-pages-index (last 5 runs): 24 → 28 → 32 → 29 → 32`).
- **Polish handoff**: `/design-polish` automatically reads the latest snapshot for the target and folds its `P0`/`P1` items into the polish pass.
- **Ignore list**: `.design-critique/ignore.md` is strictly user-maintained and never auto-generated.

## Where It Fits in the Pipeline

`design-critique` is the second gate of the 3-step QA stage in the frontend design pipeline:

```
Plan → /shape (.design-context.md) → /design-md (DESIGN.md) → /minoan-frontend-design
     → /design-audit → /design-critique → /design-polish
```

| Skill | Focus | Score | Edits Code | Persists Snapshots |
|-------|-------|-------|------------|--------------------|
| [`design-audit`](../design-audit/README.md) | Code-level technical quality (a11y, perf, responsive, theming, anti-patterns) | `/20` | No (report-only) | No |
| **`design-critique`** | UX & design direction (Nielsen heuristics, cognitive load, personas, emotional journey) | `/40` | No (report-only) | Yes (`.design-critique/`) |
| [`design-polish`](../design-polish/README.md) | Design-system alignment, interaction states, motion, micro-details, cleanup | 23-item gate | Yes | Reads `.design-critique/` |

## Structure & Dependencies

```
design-critique/
├── SKILL.md     # 3-step critique protocol, scoring table, and persistence spec
└── README.md    # This file
```

**Peer dependency**: [`minoan-frontend-design`](../minoan-frontend-design/README.md) installed at `~/.claude/skills/minoan-frontend-design/`. `design-critique` loads five shared references from it:

- `SKILL.md`—aesthetic principles and rejection guidelines
- `references/heuristics-scoring.md`—Nielsen's 10 heuristics rubric and P0–P3 severity definitions
- `references/cognitive-load.md`—8-item checklist and working-memory rules
- `references/personas.md`—5 user archetypes and project-specific persona template
- `references/anti-patterns.md`—design-quality anti-pattern catalog

## Installation

```bash
# Copy (alongside minoan-frontend-design if not already installed)
cp -r skills/design-media/minoan-frontend-design ~/.claude/skills/
cp -r skills/design-media/design-critique ~/.claude/skills/

# Or symlink from this repo
ln -s "$(pwd)/skills/design-media/design-critique" ~/.claude/skills/design-critique
```

## Credits

- **Jakob Nielsen**—10 Usability Heuristics for User Interface Design
- **Nelson Cowan (2001)**—working-memory capacity limit (4 chunks) underlying the cognitive load rubric
- **[Impeccable](https://github.com/pbakaus/impeccable)** by [Paul Bakaus](https://github.com/pbakaus)—critique workflow architecture, snapshot persistence, and anti-pattern checklist (selectively adapted through v4.1.2)
