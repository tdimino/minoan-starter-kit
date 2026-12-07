# Marquee Component — Constrained Use

Infinite horizontal motion is a common generated-landing-page reflex and should not be a default component. Use it only for repetitive, low-information material such as partner marks or a deliberately kinetic art direction where seeing every item at once is unnecessary. Prefer a static logo list, horizontal scroller, or wrapped strip for announcements, offers, testimonials, navigation, and substantive content.

This reference extends the Kinetic Marquee entry in `creative-arsenal.md` for the narrow cases that earn continuous motion.

## Decision Gate

Use a marquee only when all are true:

- the content is nonessential or repeated elsewhere;
- no item must be read before it moves away;
- motion belongs to the committed visual world;
- a pause control and static reduced-motion fallback remain usable;
- the strip does not compete with the primary action.

Do not use it merely to fill horizontal space or make a landing page feel active.

---

## Anatomy

```
┌──────────────────────────────────────────────────┐
│ overflow: hidden                                 │
│ ┌────────────────────────────────────────────┐   │
│ │ flex, animate translateX(-50%)             │   │
│ │ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐       │   │
│ │ │ Item │ │ Item │ │ Item │ │ Item │ ...   │   │
│ │ └──────┘ └──────┘ └──────┘ └──────┘       │   │
│ │ ← duplicated set for seamless loop →      │   │
│ └────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────┘
```

**Outer container**: `overflow: hidden`, full viewport width, no horizontal scrollbar.
**Inner track**: `display: flex`, contains items twice (original + duplicate for seamless loop).
**Items**: Consistent height, variable or fixed width, separated by gap.

## Tailwind Implementation

```html
<div class="w-full overflow-hidden" aria-label="Our partners" role="list">
  <div class="flex animate-marquee">
    <!-- Original set -->
    <div class="flex shrink-0 items-center gap-12 px-6">
      <span role="listitem" class="text-lg font-medium text-zinc-400 whitespace-nowrap">Framer</span>
      <span role="listitem" class="text-lg font-medium text-zinc-400 whitespace-nowrap">Webflow</span>
      <!-- ... more items -->
    </div>
    <!-- Duplicate set (identical content for seamless loop) -->
    <div class="flex shrink-0 items-center gap-12 px-6" aria-hidden="true">
      <span class="text-lg font-medium text-zinc-400 whitespace-nowrap">Framer</span>
      <span class="text-lg font-medium text-zinc-400 whitespace-nowrap">Webflow</span>
      <!-- ... same items -->
    </div>
  </div>
</div>
```

## CSS Animation

```css
@keyframes marquee {
  from { transform: translateX(0); }
  to   { transform: translateX(-50%); }
}

.animate-marquee {
  animation: marquee var(--marquee-duration, 30s) linear infinite;
}
```

**Tailwind config extension**:
```js
extend: {
  animation: {
    marquee: 'marquee var(--marquee-duration, 30s) linear infinite',
  },
  keyframes: {
    marquee: {
      from: { transform: 'translateX(0)' },
      to:   { transform: 'translateX(-50%)' },
    },
  },
}
```

## Variants

| Variant | Modification |
|---------|-------------|
| Reverse direction | `animation-direction: reverse` or `translateX(50%)` → `translateX(0)` |
| Scroll-reactive reverse | Swap `animation-direction` on scroll event (see creative-arsenal.md Kinetic Marquee) |
| Pause on hover/focus | Pause while the component contains pointer hover or keyboard focus; still provide a visible pause control |
| Logo images | Replace `<span>` with `<img>` — set `h-8` or similar, `w-auto`, `object-contain` |
| Dual-row | Stack two marquee containers, second with `animation-direction: reverse` |
| Gradient fade edges | Overlay `pointer-events-none` pseudo-elements with `bg-gradient-to-r from-background via-transparent to-background` on the outer container |

## Speed & Responsiveness

| Content volume | Duration | Viewport feel |
|---------------|----------|---------------|
| 5–10 items | 15–20s | Brisk but readable |
| 15–25 items | 25–35s | Measured, editorial |
| 30+ items (Contra-scale) | 40–60s | Slow, cinematic |

For responsive speed, set the custom property via media queries:
```css
:root { --marquee-duration: 30s; }
@media (min-width: 768px)  { :root { --marquee-duration: 25s; } }
@media (min-width: 1280px) { :root { --marquee-duration: 20s; } }
```

## Accessibility

- Outer container: use `role="list"` plus a contextual `aria-label`; use `role="listitem"` on the original items
- Duplicate set: `aria-hidden="true"` (screen readers should only read items once)
- Provide a visible pause/resume control. Hover-only pause excludes keyboard, touch, and switch users.
- `prefers-reduced-motion: reduce` → stop animation entirely:
  ```css
  @media (prefers-reduced-motion: reduce) {
    .animate-marquee {
      animation: none;
    }
  }
  ```
- Content should remain visible without animation as a wrapping list or user-controlled horizontal scroller

## Edge Cases

- **Very few items** (< 5): items may not fill the viewport. Either duplicate more than once, or set `min-width: 200vw` on the track to ensure continuous loop.
- **Mixed-width items**: works naturally with flex. Gap handles spacing. No fixed widths needed.
- **SSR/no-JS**: animation is CSS-only, works without JavaScript. Content visible by default.
- **Mobile**: reduce gap (`gap-6` instead of `gap-12`), optionally reduce font size. Speed stays the same or slightly slower for readability.

## Review Questions

1. Would a static list communicate the same information more clearly?
2. Can a user pause the motion without hover?
3. Does reduced motion show all original items without relying on duplicated content?
4. Is any important claim, offer, or navigation item hidden in the moving strip?
5. Does the motion serve the chosen world, or is it compensating for an empty composition?
