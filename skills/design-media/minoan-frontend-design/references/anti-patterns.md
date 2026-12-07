# Anti-Patterns & Technical Standards

Condensed and adapted from Impeccable (pbakaus/impeccable v4.1.2). Updated 2026-08-30. Use this as a checklist after building. Treat the brief's explicit visual commitments as authority; distinguish absolute refusals from contextual defaults and advisory generated-design tells.

## AI Slop Tells

These patterns signal AI-generated design. Reject them when they are reflexive defaults. Some entries—gradient text, heading kickers, nested cards, thick side accents, and invented claims—are absolute refusals; contextual entries such as cream, centered composition, italic serif, grids, and marquees may be earned by an explicit brief or functional need.
- **Fonts**: Skip system defaults (Inter, Roboto, Arial, Open Sans, Lato, Montserrat). Aspire beyond second-reflex typefaces too—Fraunces, Newsreader, Lora, Crimson Pro, Playfair Display, Cormorant, Syne, IBM Plex, Space Mono, Space Grotesk, DM Sans, DM Serif, Outfit, Plus Jakarta Sans, Instrument Sans are genuinely good faces, but they appear so frequently in generated output that they no longer give a project its own voice. Browse Pangram Pangram, Velvetyne, ABC Dinamo, Future Fonts, Klim Type Foundry
- **Color**: Purple gradients on white, cyan/neon on dark, gradient text on headings/metrics, colored glow halos, decorative radial spotlights, generic glassmorphism, cream/beige chosen as the automatic "tasteful" surface
- **Layout**: Three equal feature cards, hero metric template (big number + subtitle + icon), reflexively centered heroes, cards wrapping everything, cards nested inside cards, modals for everything, rounded rectangles with generic drop shadows, tiny numbered section markers, first-viewport columns with grossly mismatched height
- **Typography**: Kicker or eyebrow labels immediately above headings, oversized italic-serif startup heroes by reflex, long sentences inflated into viewport-dominating H1s, tracking tighter than `-0.04em`, more than three font families, system display faces standing in for a brand voice
- **Motion**: Bounce/elastic easing, identical fade-and-rise entrances on every section, decorative blinking terminal cursors, image scale/rotation on hover, auto-scrolling substantive content
- **Content**: "Elevate your workflow," John Doe, 99.99%, emoji avatars, SVG-egg placeholders, generic SaaS buzzwords, repeated "Not X. Y." aphorisms, theater-framing copy, repeating the same information
- **Decoration**: Large icons with rounded corners above every heading, thick one-sided accent borders, decorative sparklines, monospace as shorthand for "technical," hairline borders under wide diffuse shadows, repeating stripes, two-axis grid fields without a canvas/map/blueprint reason
- **Imagery**: Hero-sized scenes assembled from generic SVG primitives, geometric masks pretending to cut out organic photographic subjects, pictorial "sketch" SVGs where real illustration or photography is required, Unicode glyphs or emoji standing in for an icon system
- **Hierarchy**: Making every button primary — use ghost buttons, text links, secondary styles; hierarchy matters
- **Portfolio sites**:
  - Three-column card grid for portfolio items — use timeline lists or logo grids
  - Gradient CTA buttons on personal sites — use text-only CTAs
  - Stock hero image behind name — let typography be the hero
  - "Skills" section with progress bars
  - Animated statistics counters

## Typography

- **Body text viewport edge**: Body text must never run to the absolute viewport edge without padding. At minimum, apply `1rem` inline padding on mobile. Flush text against the viewport edge reads as broken, not intentional.
- **Heading rhythm**: A heading belongs to the content below it. Render more space above than below; otherwise it reads as a caption for the previous block.
- **Display limits**: Keep long headlines below the scale where they consume the whole first viewport. One or two words may earn extreme scale; a sentence usually does not. Balance headings with `text-wrap: balance`.
- **Tracking floor**: Do not pull display tracking tighter than `-0.04em`; `-0.02em` to `-0.03em` is usually the useful range.
- **Vertical rhythm**: Line-height is the base unit for ALL vertical spacing. If body is `line-height: 1.5` on 16px (=24px), spacing should be multiples of 24px
- **Modular scale**: Use 5 sizes with clear contrast, not 14/15/16/18 muddy steps. Ratios: 1.25 (major third), 1.333 (perfect fourth), 1.5 (perfect fifth)
- **Measure**: `max-width: 65ch` for body text. Increase line-height (+0.05-0.1) for light-on-dark
- **Font loading**: Use `font-display: swap` + size-adjust fallback metrics to prevent layout shift
- **OpenType**: `tabular-nums` for data tables, `diagonal-fractions` for recipes, `all-small-caps` for abbreviations
- **Accessibility**: Never `user-scalable=no`. Use rem/em not px for body. Minimum 16px body. 44px+ tap targets on text links
- **Functional text floor**: Interactive labels, navigation, table cells, metadata, and timecodes below 11px are illegible even if a token scale permits them. Reserve 10px only for non-interactive legal small print.

## Color & Contrast

- **Use OKLCH, not HSL**. OKLCH is perceptually uniform—equal lightness steps look equal. Reduce chroma as you approach white/black (high chroma at extreme lightness looks garish). Note: when auditing existing codebases, OKLCH values resolved through CSS custom properties or Tailwind theme tokens may appear as raw numbers without the `oklch()` wrapper—verify the full resolution chain before flagging.
- **Tinted neutrals**: Tint neutrals when the brand hue creates real cohesion. Neutral gray is valid when it serves the visual world; warm or cool tinting by reflex merely substitutes a different default.
- **Pure black (#000)**: Avoid it for large backgrounds when it flattens depth. Use a rich off-black when the world calls for chromatic depth; retain true black when the visual system or medium deliberately requires it.
- **Gray text on color**: Always fails readability. Use a darker shade of the background color instead
- **Color dosage**: Let strong color own a deliberate region or semantic role instead of scattering tiny accents. Do not spend the primary-action color on decoration. Fixed 60-30-10 ratios are a heuristic, not a law.
- **Alpha transparency**: Heavy use = incomplete palette. Define explicit overlay colors instead
- **WCAG**: Body text 4.5:1, large text 3:1, UI components 3:1. Placeholders need 4.5:1 too
- **Dark mode**: Not inverted light mode. Use lighter surfaces for depth (no shadows), desaturate accents, reduce font weight, never pure black backgrounds (use oklch 12-18%)

## Spacing & Layout

- **4pt base, not 8pt**: 8pt is too coarse—you frequently need 12px. Scale: 4, 8, 12, 16, 24, 32, 48, 64, 96px
- **Semantic token names**: `--space-sm` not `--spacing-8`. Use `gap` over margins for sibling spacing
- **Self-adjusting grid**: `repeat(auto-fit, minmax(280px, 1fr))` for responsive grids without breakpoints
- **The squint test**: Blur your eyes—can you identify the #1 element, #2, and clear groupings? If everything looks same-weight, hierarchy problem
- **Cards are not required**: Spacing and alignment create grouping naturally. Use cards only for distinct actionable items or visual comparison grids. Never nest cards
- **Overflow and occlusion**: Text must not paint beneath opaque decoration, escape its container, or sit inside a clipping ancestor that traps tooltips and popovers.
- **First viewport balance**: In an opening multi-column composition, do not let one column extend far beyond the fold while its sibling floats in dead space. Rebalance, cap, or continue the long content below the opening row.
- **Responsive order**: Visual reordering must preserve logical DOM, keyboard, and assistive-technology order.
- **Container queries**: Use for components (`container-type: inline-size`), viewport queries for page layout
- **Optical alignment**: Text at `margin-left: 0` looks indented—use `-0.05em` negative margin. Play icons shift right
- **Z-index**: Semantic scale (dropdown < sticky < modal-backdrop < modal < toast < tooltip), not arbitrary numbers

## Motion

- **100/300/500 rule**: 100-150ms for instant feedback (button, toggle). 200-300ms for state changes (menu, tooltip). 300-500ms for layout (accordion, modal). 500-800ms for entrances (page load, hero). Exits = 75% of entrance duration
- **Easing**: Never use `ease` (it's a compromise). Use `ease-out` (entering), `ease-in` (leaving), `ease-in-out` (toggles). Recommended default: `cubic-bezier(0.25, 1, 0.5, 1)` (quart-out)
- **Bounce/elastic**: Avoid. Real objects decelerate smoothly. Overshoot draws attention to animation, not content
- **Animation properties**: Prefer transform and opacity for routine motion. Avoid casually animating width, height, top, left, margins, or padding; use FLIP, transforms, or grid techniques for layout. Bounded masks, filters, blur, shadow, color, canvas, and shaders are valid when meaningful and smooth.
- **Stagger cap**: `animation-delay: calc(var(--i) * 50ms)`. Cap total stagger at ~500ms
- **One authored moment**: Choose one focal sequence specific to the product and surface. Do not apply the same scroll reveal to every section or animate a static region merely because it exists.
- **Motion materials**: Transform and opacity are reliable foundations, not the only tools. Masks, clip paths, bounded blur, shadow, color, and shaders are valid when they express meaning and stay smooth; colored zero-offset halos remain a slop tell.
- **Reduced motion**: Not optional. `@media (prefers-reduced-motion: reduce)` — crossfade instead of spatial movement. Preserve functional animations (progress, spinners)
- **Perceived performance**: 80ms threshold feels instant. Optimistic UI for low-stakes actions. Ease-in toward completion compresses perceived time

## Interaction

- **Anchor inheritance**: Link text must not inherit its color from a styled parent and blend invisibly into body text. Links need their own distinct color or underline treatment—an anchor that looks identical to surrounding text is a discoverability failure.
- **Eight states**: Default, hover, focus, active, disabled, loading, error, success. Every interactive element needs all eight designed
- **Focus rings**: Never `outline: none` without replacement. Use `:focus-visible` for keyboard-only rings. 2-3px, offset, 3:1 contrast minimum
- **Placeholders are not labels**: They disappear on input. Always use visible `<label>` elements
- **Validate on blur**, not every keystroke (exception: password strength)
- **Errors below fields** with `aria-describedby` connecting them
- **Modals**: Use `<dialog>` element or `inert` attribute for focus trapping. `dialog.showModal()` handles Escape, backdrop, focus trap
- **Popovers**: Use native `popover` attribute for tooltips/dropdowns—light-dismiss, proper stacking, no z-index wars
- **Destructive actions**: Undo > confirmation dialogs (users click through confirmations mindlessly)
- **Roving tabindex**: For component groups (tabs, menus), one item tabbable, arrow keys move within
- **Browser surfaces**: Theme text selection, caret color, scrollbars where appropriate, focus rings, underline offset, and tabular numerals. Unstyled browser defaults are a common sign that only component rectangles received attention.
- **Icons**: Use an established icon library or authored SVG with consistent stroke and weight. Do not use Unicode glyphs or emoji as a substitute icon system.

## Responsive

- **Mobile-first**: Base styles for mobile, `min-width` queries to layer up. Desktop-first means mobile loads unnecessary styles
- **Content-driven breakpoints**: Don't chase device sizes. Stretch until design breaks, add breakpoint there. Three usually suffice (640, 768, 1024px)
- **Pointer/hover queries**: `@media (pointer: coarse)` for larger touch targets, `@media (hover: none)` to skip hover states. Screen size doesn't tell you input method
- **Safe areas**: `padding: env(safe-area-inset-*)` with `viewport-fit=cover` for notches and home indicators
- **Images**: `srcset` with width descriptors + `sizes` attribute. `<picture>` for art direction (different crops, not just resolution)
- **Test on real devices**: DevTools misses touch interactions, CPU constraints, font rendering, keyboard appearances
- **Stress intermediate widths**: Test narrow, intermediate, and wide layouts rather than only phone and desktop endpoints. Many failures occur between named breakpoints.
- **Stress content**: Verify zoom, localization expansion, long headings, empty states, dynamic data, and safe areas while keeping focus order aligned with visual order.

## UX Writing

- **Button labels**: Never "OK," "Submit," "Yes/No," "Click here." Use verb + object: "Save changes," "Create account," "Delete message"
- **Destructive buttons**: "Delete" not "Remove" (delete = permanent, remove = recoverable). Show count: "Delete 5 items"
- **Error formula**: What happened + why + how to fix. "Email needs an @ symbol" not "Invalid input"
- **Don't blame users**: "Please enter a date in MM/DD/YYYY format" not "You entered an invalid date"
- **Empty states**: Acknowledge briefly, explain value, provide action. "No projects yet. Create your first one to get started."
- **Terminology consistency**: Pick one and enforce it. Delete/Remove/Trash = just Delete. Settings/Preferences/Options = just Settings
- **Translation**: German +30%, French +20%, Finnish +30-40%. Keep numbers separate, use full sentences, avoid abbreviations
- **Link text**: Standalone meaning—"View pricing plans" not "Click here." Alt text describes information, not the image
- **Generated-copy tells**: Replace generic verbs such as streamline, empower, supercharge, world-class, next-generation, and cutting-edge with the literal action and object.
- **Cadence**: One short contrast line can be a voice choice; repeated "Not X. Y." or "X. No Y." constructions across sections are a generated-copy pattern.
- **Punctuation**: Em dashes are legitimate. Saturation is the tell; vary sentence structure instead of using an em dash as the default hinge.
- **Product truth**: Never invent testimonials, prices, dates, benchmarks, or configuration. Label illustrative values honestly.

## Brand Register Guards

### The Inverse Test

Describe your page the way a competitor would describe theirs. If that sentence fits the modal landing page in the category, restart. The interface should be so fitted to its context that the aesthetic can't be transplanted.

### Reflex-Reject Aesthetic Lanes

The editorial-typographic lane is now saturated: Klim-influenced, magazine-cover affectation, three rule-separated columns, italic Fraunces/Recoleta/Newsreader headline. If you find yourself reaching for this shape, you've fallen into the second-order reflex—avoiding the obvious defaults but landing on the same non-obvious default everyone else did.

### Cultural-Symbol Palette Guardrail

Reach past the obvious cultural color association. Green for sustainability, blue for finance, red for food—these are first-order reflexes. Let cultural reading come from typography and imagery, not color alone. The hue should be a brand decision, not a category reflex.

### Category-Reflex Check

Apply at two altitudes:
1. **First-order**: Given the category (fintech, health, e-commerce), guess the theme and palette. If your design matches that guess, restart.
2. **Second-order**: Given the category PLUS anti-references (avoid the obvious), guess the aesthetic family. If your design matches that refined guess, push further.
