# design-polish

Final quality pass fixing alignment, spacing, design-system drift, interaction states, motion, contrast, and micro-details before shipping. Unlike `/design-audit` and `/design-critique`—which are report-only—`design-polish` **executes changes** directly in the codebase.

Polish is the last step, not the first. Run it only on functionally complete work. Automated detectors and QA scripts supply defect evidence only; a clean script run never proves a design is strong—real browser inspection and interaction walkthroughs remain required.

## Usage

```
/design-polish                            # Polish the active feature or page
/design-polish src/components/Card.tsx    # Polish a specific component
/design-polish checkout flow              # Polish a named user flow before launch
```

Natural-language triggers: `polish`, `finishing touches`, `final pass`, `something looks off`, `pre-launch`, `good to great`.

## Workflow

### 1. Preparation & Triage

- Reads `~/.claude/skills/minoan-frontend-design/SKILL.md` and `.design-context.md` (if present)
- Verifies the feature is functionally complete—if not, stops and recommends finishing functionality first
- **Prior critique handoff**: if `.design-critique/` contains snapshots for the target from `/design-critique`, folds its `P0`/`P1` findings into the polish list as one input alongside its own inspection
- **Functional vs. cosmetic triage**: classifies every issue as **functional** (breaks, blocks, or confuses—ships first) or **cosmetic** (looks off—follow-up if time is tight), maintaining even quality across the whole surface rather than over-polishing one corner

### 2. Design System Discovery

Alignment to the design system is mandatory—polish without alignment is decoration on top of drift. Before editing, the skill locates token definitions, component libraries, style guides, and comparable flows, then classifies every deviation by root cause:

| Root Cause | What It Means | Fix Strategy |
|------------|---------------|--------------|
| **Missing token** | Value belongs in the token scale but does not exist yet | Add or promote a semantic token |
| **One-off implementation** | Shared component exists but was reimplemented locally | Swap to the shared component |
| **Conceptual misalignment** | Flow, hierarchy, or IA clashes with neighboring features | Align flow shape and mental model first |

When no formal design system exists, `design-polish` aligns against the conventions already established in the codebase.

### 3. Systematic Polish (12 Dimensions)

| Dimension | What Gets Fixed |
|-----------|-----------------|
| **Visual Alignment & Spacing** | Grid alignment on the spacing scale (no stray `13px` gaps), optical alignment (`-0.05em` left margin on display text, nudged play icons), concentric border radii (`outerRadius = innerRadius + padding`), breakpoint consistency |
| **Information Architecture & Flow** | Progressive disclosure depth, flow parity with neighboring actions (modal vs. full-page, inline vs. route), visual weight matching conceptual weight, consistent nouns/verbs |
| **Typography** | Uniform scale/weights, `45–75ch` measure, `text-wrap: balance` (headings) and `text-wrap: pretty` (body), `font-display: swap` + size-adjust fallbacks, root `antialiased`, `tabular-nums` for dynamic numbers |
| **Color & Contrast** | WCAG AA (`4.5:1` body, `3:1` large), zero hard-coded colors outside tokens, tinted neutrals (`0.01` chroma of brand hue), darker background shades instead of gray text on color, high-contrast focus rings |
| **Interaction States** | All **8 states** on every interactive control (default, hover, focus, active, disabled, loading, error, success), tactile `scale(0.96)` on `:active`, `40–44px` non-overlapping hit areas |
| **Transitions & Motion** | `150–300ms` state transitions, `cubic-bezier(0.25, 1, 0.5, 1)` (no bounce/elastic), `transform`/`opacity` only (`grid-template-rows: 0fr → 1fr` for height), `prefers-reduced-motion`, interruptible CSS transitions over keyframes, zero `transition: all`, staggered entrances (~100ms) with shorter exits, no entrance animation on already-default elements |
| **Content & Copy** | Consistent terminology, uniform Title/Sentence case, typo and punctuation cleanup (no periods on labels) |
| **Surfaces & Depth** | Layered transparent `box-shadow` over flat borders on cards/buttons, `1px` inset image outlines (`outline-black/10` light, `outline-white/10` dark), CSS-only icon cross-fade |
| **Edge Cases** | Async loading feedback, actionable empty states, clear error recovery paths, graceful long-string wrapping/truncation |
| **Responsiveness** | `44×44px` mobile touch targets, `>= 14px` mobile text floor, zero horizontal scroll, logical content adaptation |
| **Performance** | Zero CLS (explicit media dimensions), below-fold lazy loading, zero console errors/warnings, selective GPU-only `will-change` |
| **Code Quality** | Strip `console.log`, dead code, and unused imports; eliminate TypeScript `any` and ignored errors; verify semantic HTML and ARIA |

### 4. Verification Gate & Clean Up

Every pass concludes against a **23-item verification checklist** (alignment, tokens, typography, 8 states, 60fps transitions, copy, form validation, error/loading/empty states, 44px targets, WCAG AA, keyboard nav, focus rings, console cleanliness, CLS, reduced motion, clean code, concentric radii, explicit `transition-property`, `tabular-nums`, image outlines, `scale(0.96)` press) followed by post-polish cleanup:

- Replace custom reimplementations with shared design-system components
- Delete orphaned styles, components, and files made obsolete by polish
- Consolidate newly introduced values into design tokens

## Interface Craft Reference

`references/interface-craft-techniques.md` provides exact CSS and Tailwind patterns loaded on demand during execution:

| Category | Techniques |
|----------|------------|
| **Surfaces** | Concentric border radius (`outerRadius = innerRadius + padding`, capped at 24px padding), layered `--shadow-border` tokens (light + dark), `outline-black/10` & `outline-white/10` inset image outlines |
| **Typography** | `text-wrap: balance` / `pretty` matrix, root `-webkit-font-smoothing: antialiased`, `font-variant-numeric: tabular-nums` |
| **Animation** | Interruptible CSS transitions vs. keyframes, explicit `transition-property`, `active:scale-[0.96]` (with `static` escape hatch), staggered enter/exit (`opacity`, `translateY`, `blur`), CSS-only icon cross-fade, `<AnimatePresence initial={false}>` |
| **Performance** | GPU-compositable `will-change` table, `::after` `44×44px` hit-area expansion |
| **Text Animation QA** | 60fps property whitelist, zero reflow, `500ms` total stagger cap, `65–75%` exit duration, `prefers-reduced-motion` crossfade fallback, swap continuity, reduced mobile travel distance |

## Where It Fits in the Pipeline

`design-polish` is the final execution step of the 3-step QA stage in the frontend design pipeline:

```
Plan → /shape (.design-context.md) → /design-md (DESIGN.md) → /minoan-frontend-design
     → /design-audit → /design-critique → /design-polish
```

| Skill | Focus | Score | Edits Code | Persists Snapshots |
|-------|-------|-------|------------|--------------------|
| [`design-audit`](../design-audit/README.md) | Code-level technical quality (a11y, perf, responsive, theming, anti-patterns) | `/20` | No (report-only) | No |
| [`design-critique`](../design-critique/README.md) | UX & design direction (Nielsen heuristics, cognitive load, personas, emotional journey) | `/40` | No (report-only) | Yes (`.design-critique/`) |
| **`design-polish`** | Design-system alignment, interaction states, motion, micro-details, cleanup | 23-item gate | Yes | Reads `.design-critique/` |

## Structure & Dependencies

```
design-polish/
├── SKILL.md                              # Triage, design-system discovery, 12-dimension checklist, verification gate
├── README.md                             # This file
└── references/
    └── interface-craft-techniques.md     # Concrete CSS/Tailwind values and text-animation QA
```

**Peer dependency**: [`minoan-frontend-design`](../minoan-frontend-design/README.md) installed at `~/.claude/skills/minoan-frontend-design/` for shared aesthetic principles and anti-pattern rules.

## Installation

```bash
# Copy (alongside minoan-frontend-design if not already installed)
cp -r skills/design-media/minoan-frontend-design ~/.claude/skills/
cp -r skills/design-media/design-polish ~/.claude/skills/

# Or symlink from this repo
ln -s "$(pwd)/skills/design-media/design-polish" ~/.claude/skills/design-polish
```

## Credits

- **[pbakaus/impeccable](https://github.com/pbakaus/impeccable)** by [Paul Bakaus](https://github.com/pbakaus)—polish workflow, design-system discovery, and frontend quality standards across typography, color, motion, interaction, responsive, and spatial design (selectively adapted through v4.1.2).
- **[jakubkrehel/make-interfaces-feel-better](https://github.com/jakubkrehel/make-interfaces-feel-better)** by [Jakub Krehel](https://github.com/jakubkrehel)—based on *Details that make interfaces feel better*, integrated into `references/interface-craft-techniques.md` (concentric border radius, shadow-as-border patterns, image outlines, scale-on-press, text-wrap balance/pretty, font smoothing, transition specificity, staggered animations, icon cross-fade, and hit area expansion).
