# Color & Contrast

## Color Spaces: Use OKLCH

**Stop using HSL.** Use OKLCH (or LCH) instead. It's perceptually uniform, meaning equal steps in lightness *look* equal—unlike HSL where 50% lightness in yellow looks bright while 50% in blue looks dark.

```css
/* OKLCH: lightness (0-100%), chroma (0-0.4+), hue (0-360) */
--color-primary: oklch(60% 0.15 var(--brand-hue));      /* your brand hue */
--color-primary-light: oklch(85% 0.08 var(--brand-hue)); /* same hue, lighter */
--color-primary-dark: oklch(35% 0.12 var(--brand-hue));  /* same hue, darker */
```

**The hue you pick is a brand decision** and should not come from a default. Do not reach for blue (hue 250) or warm orange (hue 60) by reflex—those are the model's go-to hues, not yours.

**Key insight**: As you move toward white or black, reduce chroma (saturation). High chroma at extreme lightness looks garish. A light tint at 85% lightness needs ~0.08 chroma, not the 0.15 of your base color.

## Building Functional Palettes

### Neutral Strategy

Tint neutrals when the brand hue genuinely creates cohesion:

```css
/* Neutral grays */
--gray-100: oklch(95% 0 0);
--gray-900: oklch(15% 0 0);

/* Tinted grays — use YOUR brand hue */
--gray-100: oklch(95% 0.01 var(--brand-hue));  /* Hint of brand */
--gray-900: oklch(15% 0.01 var(--brand-hue));
```

The chroma is tiny (0.01) but perceptible. It can create cohesion between brand color and UI. Neutral gray remains valid when it serves the visual world. Avoid replacing one reflex with another by always tinting toward warm orange or cool blue.

### Palette Structure

A complete system needs:

| Role | Purpose | Example |
|------|---------|---------|
| **Primary** | Brand, CTAs, key actions | 1 color, 3-5 shades |
| **Neutral** | Text, backgrounds, borders | 9-11 shade scale |
| **Semantic** | Success, error, warning, info | 4 colors, 2-3 shades each |
| **Surface** | Cards, modals, overlays | 2-3 elevation levels |

**Skip secondary/tertiary unless you need them.** Most apps work fine with one accent color. Adding more creates decision fatigue and visual noise.

### Color Dosage

Treat 60-30-10 as a rough visual-weight heuristic, not a required ratio:

- **60%**: Neutral backgrounds, white space, base surfaces
- **30%**: Secondary colors—text, borders, inactive states
- **10%**: Accent—CTAs, highlights, focus states

The durable rule is simpler: let the strongest color own a deliberate region or semantic role, keep the primary action easy to find, and do not spend action color on decoration. Some worlds need a dominant field of strong color; others need a rare accent.

## Contrast & Accessibility

### WCAG Requirements

| Content Type | AA Minimum | AAA Target |
|--------------|------------|------------|
| Body text | 4.5:1 | 7:1 |
| Large text (18px+ or 14px bold) | 3:1 | 4.5:1 |
| UI components, icons | 3:1 | 4.5:1 |
| Non-essential decorations | None | None |

**The gotcha**: Placeholder text still needs 4.5:1. That light gray placeholder you see everywhere? Usually fails WCAG.

### Dangerous Color Combinations

These commonly fail contrast or cause readability issues:

- Light gray text on white (the #1 accessibility fail)
- **Gray text on any colored background**—gray looks washed out and dead on color. Use a darker shade of the background color, or transparency
- Red text on green background (or vice versa)—8% of men can't distinguish these
- Blue text on red background (vibrates visually)
- Yellow text on white (almost always fails)
- Thin light text on images (unpredictable contrast)

### Pure Gray and Pure Black

Pure gray and true black are deliberate tools, not automatic errors. Large black fields often flatten depth; a chromatic off-black at 12–18% lightness usually produces richer dark surfaces. Neutral gray or true black may still be correct for print-derived, monochrome, OLED, or established design systems.

### Generated-Palette Reflexes

- Reject warm cream or beige when it is merely the automatic "tasteful" background. Keep it when the brand, material world, or brief specifically earns it.
- Reject saturated radial halos, soft accent spotlights, and zero-offset colored shadow glows used as empty-background decoration.
- Keep gray text off colored surfaces. Derive secondary text from the foreground or surface hue.
- Choose hue from product meaning and visual direction, not category shorthand such as blue finance, green sustainability, or red food.

### Testing

Don't trust your eyes. Use tools:

- [WebAIM Contrast Checker](https://webaim.org/resources/contrastchecker/)
- Browser DevTools → Rendering → Emulate vision deficiencies
- [Polypane](https://polypane.app/) for real-time testing

## Theming: Light & Dark Mode

### Dark Mode Is Not Inverted Light Mode

You can't just swap colors. Dark mode requires different design decisions:

| Light Mode | Dark Mode |
|------------|-----------|
| Shadows for depth | Lighter surfaces for depth (no shadows) |
| Dark text on light | Light text on dark (reduce font weight) |
| Vibrant accents | Desaturate accents slightly |
| White backgrounds | Prefer a rich off-black (oklch 12-18%); retain true black when the established system deliberately requires it |

```css
/* Dark mode depth via surface color, not shadow */
:root[data-theme="dark"] {
  --surface-1: oklch(15% 0.01 var(--brand-hue));
  --surface-2: oklch(20% 0.01 var(--brand-hue));  /* "Higher" = lighter */
  --surface-3: oklch(25% 0.01 var(--brand-hue));

  /* Reduce text weight slightly */
  --body-weight: 350;  /* Instead of 400 */
}
```

Dark mode surfaces use a 3-step scale from base (15%) through elevated (25%). The brand hue tints each level so the surface feels like part of the product, not a generic dark UI. Reduce body font weight by one step (400→350) because light-on-dark text appears bolder than it is.

### Token Hierarchy

Use two layers: primitive tokens (`--blue-500`) and semantic tokens (`--color-primary: var(--blue-500)`). For dark mode, only redefine the semantic layer—primitives stay the same.

## Alpha Is A Design Smell

Heavy use of transparency (rgba, hsla) usually means an incomplete palette. Alpha creates unpredictable contrast, performance overhead, and inconsistency. Define explicit overlay colors for each context instead. Exception: focus rings and interactive states where see-through is needed.

---

**Avoid**: Relying on color alone to convey information. Creating palettes without stable roles. Spending primary-action color on decoration. Warm cream, blue-black, or tinted neutrals chosen by reflex. Decorative radial glows. Skipping color-vision testing.
