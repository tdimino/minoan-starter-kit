# Surface Intent and Visual Inheritance

Adapted from Impeccable v4.1.2. Use this reference before choosing an aesthetic direction or changing an established interface. The goal is to give each surface the right degree of expression without letting a local task accidentally become a product-wide redesign.

## Classify the Surface

Name what success looks like for the visitor on this surface. Classify the surface, not the company or product.

| Mode | Visitor success | Design priority | Typical surfaces |
|---|---|---|---|
| **Persuade** | Decide and act | Attention, belief, proof, action | Landing pages, pricing, campaigns |
| **Operate** | Complete a task | Scanability, consistency, speed, state clarity | Dashboards, editors, admin, settings |
| **Read** | Understand something | Structure, measure, comprehension, wayfinding | Documentation, articles, guides, help |
| **Experience** | Enter and explore the work | Artifact primacy, pacing, transition, atmosphere | Portfolios, galleries, showcases |

A developer tool landing page is Persuade; its application shell is Operate; its documentation is Read; its interactive showcase may be Experience. One project can contain all four.

## Find the Existing Visual Authority

Before inventing a direction, inspect:

- `.design-context.md` and `DESIGN.md`;
- theme and token files;
- representative components and layouts;
- shipped screenshots and existing assets;
- repeated typography, corner, border, elevation, and motion decisions.

Visual authority is evidence, not a filename. Missing `DESIGN.md` does not make a coherent interface greenfield.

Classify the starting point:

- **Established world:** inherit its visual language and document it if needed.
- **Incomplete brand:** preserve confirmed assets and recognizable traits, then extend only what the new surface requires.
- **No visual authority:** establish a new world with the user.
- **Redesign:** keep product truth, content, function, constraints, and explicit brand commitments while replacing the discarded visual world.

## Choose the Change Scope

### Local extension

A component, section, feature, or state inside an established surface inherits that surface. Resolve only:

- its purpose and content;
- hierarchy and states;
- interaction behavior;
- how it joins the surrounding composition.

Do not introduce a new palette, type family, radius language, or atmospheric effect merely to make the addition distinctive.

### New surface inside an established world

Keep identity fixed while exploring materially different structures. Vary reading order, density, grouping, interaction, and responsive composition rather than changing the product's visual character.

### Refinement

Preserve identity, behavior, factual copy, and everything outside scope. Improve clarity, hierarchy, rhythm, accessibility, and craft without quietly rebranding the product.

### Redesign

Treat the old appearance as evidence and anti-reference, not as a compromise target. Preserve product truth and usability constraints, then replace the visual world coherently. A redesign that merely polishes the old look has not fulfilled its scope.

## Ask Only Questions That Change the Work

Ask one compact round when important facts are unresolved:

- **Persuade:** Who must act? What should they believe? What real evidence earns that belief?
- **Operate:** What task dominates? How often? Which states and constraints matter most?
- **Read:** What question brings the reader here? What source material and wayfinding do they need?
- **Experience:** What artifact leads? How should exploration unfold? Which interaction matters?

Across modes, establish success, what must remain untouched, and what would make a polished result feel wrong. Avoid asking the user to choose CSS values or generic aesthetic lanes.

## Mode-Specific Craft

### Persuade

- Let the first viewport make one argument.
- Use real proof and imagery rather than decorative credibility theater.
- Allow expressive composition when it strengthens belief and action.
- Keep the primary action visually scarce and unmistakable.

### Operate

- Prioritize stable location, scan paths, and complete states.
- Let brand character live in precise details rather than novelty that slows repeated work.
- Optimize information density for frequency and decision complexity.
- Prefer predictable type and layout roles over marketing-page spectacle.

### Read

- Protect measure, hierarchy, navigation, citation, and progress.
- Make long sessions comfortable across zoom, themes, and localization.
- Use visual distinction to support comprehension rather than interrupt it.

### Experience

- Put the work in the first viewport; let interface chrome recede.
- Use transitions to shape exploration, not to decorate every section.
- Preserve orientation even when composition becomes cinematic or unconventional.

## Verification

Before shipping, answer:

1. Does the mode describe the visitor's success on this surface?
2. Did the change inherit every established decision outside its authorized scope?
3. If this was a redesign, did it replace rather than compromise with the discarded look?
4. Does expression serve the surface mode rather than the product category stereotype?
5. Can a future surface reuse the durable decisions without copying this surface's composition?

