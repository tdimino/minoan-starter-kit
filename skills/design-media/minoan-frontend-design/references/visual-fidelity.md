# Visual Fidelity and Medium Selection

Adapted from Impeccable v4.1.2. Use this reference when translating an approved comp, reference image, material-heavy direction, or generated visual into production code. Fidelity includes composition, material, density, lettering character, and interaction; matching section order alone is insufficient.

## Inventory Before Implementation

Record the visible commitments that would materially change the result if omitted:

| Commitment | Record |
|---|---|
| Structure | Regions, reading order, overlaps, z-order, navigation, and first-viewport balance |
| Type | Role hierarchy, scale relationships, width/compression, weight, contrast, and silhouette |
| Material | Photograph, paper, fabric, metal, paint, glass, ink, raster illustration, vector geometry, shader |
| Color | Page ground, dominant fields, accents, text, and state colors |
| Density | Approximate quantity and coverage of repeated marks, data, glyphs, or texture |
| Signature element | The one treatment the concept cannot survive without |
| Primary action | Placement, wording, hierarchy, and any material treatment |

Anything absent from the inventory is likely to be silently flattened during implementation.

## Choose Medium by What the Design Shows

### Raster or sourced/generated imagery

Use raster when the region depends on:

- a human figure, product object, machinery, or scene;
- lighting, perspective, shading, or physical depth;
- genuine illustration or dense line-art drawing;
- woven cloth, paper grain, leather, brushed metal, paint, or another named physical texture;
- photographic cutouts or organic contours.

Style does not change the boundary. A line-art scene with figures, perspective, and shading is still illustration, not a diagram. Do not reduce it to a pile of SVG primitives because SVG feels convenient.

### SVG, canvas, CSS, or WebGL

Use vector or GPU media when the region depends on:

- exact geometry or countable diagram elements;
- icons, logos, controls, and crisp data graphics;
- responsive line systems or authored shape grammars;
- interaction, animation, particles, distortion, or shaders;
- typography and semantic interface structure.

SVG is first-class for geometry. It is not a substitute drawing practice for pictorial hero art.

### Honest omission

If the required medium cannot be produced within scope, name the omission. Do not quietly replace photography with a gradient, cloth with CSS noise, or illustration with generic shapes and claim fidelity.

## Preserve Material Character

Avoid imitating physicality with shallow UI effects:

- a CSS bevel is not machined metal;
- a radial gradient is not stage lighting;
- `feTurbulence` is not automatically paper grain;
- a circle mask is not a photographic alpha matte;
- a shadow and border do not recreate a sculpted panel.

When the visual world depends on physical material, produce or source the material. When it depends on precise geometry, keep it vector and interactive.

## Sample Rather Than Guess

When a comp is approved, extract actual values:

- sample a flat field from an interior pixel;
- average a small interior patch for grainy or textured fields;
- sample both ends of a gradient;
- avoid antialiased edges and shadows when measuring base colors.

Words such as cream, charcoal, navy, and parchment cover wide ranges. A numeric sample prevents the implementation from drifting toward the model's preferred warm cream or blue-black.

## Typography Is Part of Fidelity

Compare display lettering by character, not merely by serif/sans category:

- compression and width;
- weight and contrast;
- terminals and joins;
- italic versus roman posture;
- uppercase proportions;
- headline silhouette at the actual words.

Render a representative headline before committing. A visibly wider, lighter, or more generic face can break fidelity even when every box aligns.

## Density and Coverage

Record quantity commitments for repeated visual fields. “Character texture” is too vague; “roughly 800 glyphs covering the upper two-thirds and thinning toward the CTA” is implementable. Rebuilding a field at one-tenth of its density preserves the motif while losing the design.

## Responsive Translation

The comp is authoritative for world, topology, focal scale, material, and density. It is not a demand for inaccessible pixel imitation.

Allowed adaptations include:

- responsive reflow and cropping;
- semantic HTML and correct document order;
- readable type and contrast;
- touch targets and keyboard behavior;
- reduced-motion alternatives;
- content-driven changes required by real product truth.

Name the reason for each material deviation. An unexplained deviation is drift, not adaptation.

## Evidence-Based Review

Review the built surface from fresh captures at the supported viewports. Classify salient elements as:

- **match** — preserves the commitment;
- **adaptation** — changes for a named product, responsive, or accessibility reason;
- **missing** — omitted;
- **contradicted** — replaced by a materially different treatment;
- **added without authority** — invented content or chrome.

Always include three explicit checks:

1. **Type:** Does the lettering retain its character and hierarchy?
2. **Material:** Did raster, vector, texture, and physicality survive translation?
3. **Ground:** Does the page field retain the approved value and temperature?

If the focal material or topology is contradicted across the page, rebuild the affected region rather than accumulating cosmetic patches.

## Asset Integrity

- Keep generation prompts or source provenance beside produced and sourced assets.
- Never crop a low-resolution approved comp and ship the crop as the production asset.
- Remove abandoned generated assets from the implementation set.
- Do not invent testimonials, prices, benchmarks, or photographs presented as real.
- Treat generated imagery as a visual material, never as factual evidence.

