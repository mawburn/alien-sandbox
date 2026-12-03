# Google Stitch prompt: Stone Pond dashboard

Paste the block below into Stitch (web, desktop 1440 wide). Afterwards, ask for a mobile (375) variant.

---

Design a dark, premium, single-page live dashboard called **"Stone Pond"**. It monitors an artificial-life simulation: soft-bodied creatures grow from genomes, eat, hunt and evolve in a pond-like 2D world. The mood is **bioluminescent deep water**: near-black teal background (#05090B), soft blurred aurora glows in cyan (#5CE0CF) and periwinkle (#8FB8FF), a faint film-grain texture, and frosted-glass cards (translucent, 18px radius, a hairline 1px border with a subtle cyan-to-transparent gradient edge). It should feel like a scientific instrument designed by an editorial studio: calm, precise, a little magical.

**Typography:** big editorial serif headings (Instrument Serif), with one italic word in each heading tinted cyan (e.g. "The world *over time*", "Who eats *what*"). Geist for UI text, Geist Mono for small uppercase labels, timestamps and axis ticks. Large numbers are light-weight and tightly tracked, with tabular figures.

**Layout, top to bottom:**
1. **Sticky glass top bar:** a round glowing logo with a ripple ring, "Stone *Pond*" wordmark, anchor links (Overview, World, Food web, Families), then on the right "TIME STEP 3,847,789" and "RUNNING FOR 02:26:03" in mono, and a green "● Live" pill with a pulsing dot.
2. **Intro:** a huge two-line serif headline, "A living *pond*, evolving in real time.", with a short muted paragraph on the right.
3. **Hero bento:**
   - Left (about 60%): the live world view, a dark square-ish image of glowing particles and drifting worm-like creatures. Frame it like a scope or camera viewfinder: cyan corner brackets, a faint grid overlay, scanlines, a vignette, and mono HUD text in the corners ("● LIVE VIEW / FULL WORLD · 6800 × 5280", "STEP 3,847,789 / 618 STEPS/S", "FRAME 04:06:05 PM", and a small circular countdown ring showing "next frame 12 s").
   - Right: one big "Living cells: 52,379" card with a "▼ 8.2% · 37 min" delta chip and a wide glowing cyan sparkline. Below it, three smaller tiles: Food particles 24,056, Lineages 767, Speed 618 steps/s, each with a delta chip and a sparkline.
4. **Ecosystem ratios strip:** one wide glass bar split into four cells, each with a mono uppercase label, a big serif number, a caption and a thin gradient meter: "PREDATOR PRESSURE 20.5 animals / 1k plants", "FOOD PER CELL 0.44 particles", "HUNTERS THAT SEE 71%", "DOMINANT FAMILY 42% of creatures".
5. **"The world *over time*":** a pill-shaped segmented time-range control (5m 15m 30m 1h | 6h 1d 1w All) and a 2×2 grid of smooth area charts with glowing lines and gradient fills (Cells, Food particles, Lineages, Speed), each showing its current value large at top right.
6. **"Who eats *what*" food web:** on the left, a node-link diagram. Glowing spheres sized by population: Food particles → Plants → Herbivores / Omnivores / Blind → Carnivores, joined by curved links with animated dotted "energy flow". On the right, a stacked list of diet rows (colored dot, name, note, big count, "% of animals"), above a thin segmented share bar. Below: two tall multi-line charts (Animals by diet, Share of animals) with direct labels at the line ends. Diet colors: herbivores blue #338CED, omnivores orange #E76624, carnivores teal #00A888, blind amber #D28E05, plants green #3FAE6A.
7. **"Kinds of *creatures*":** a filter pill (All / Animals / Plants) and a grid of family cards. Each card shows the family name and #id, a glowing kind badge (Plant / Omnivore…), and **a small illustration of the creature's body drawn as a wavy chain of glowing colored cells** (green digestor, red biter with a tiny spike, blue sensor with a dotted vision ring, amber muscle). Below that: a big population number with a sparkline and small meta chips (variants, cells, generation, mutant parts). Selected card: cyan glow border.
8. **Family detail panel**, expanded under the grid: large serif name, a large creature illustration, a row of five fact tiles (Alive now, Variants, Body size, Generation, Change since first seen), then two columns: body-plan cell chips, a "How it lives" list (Moves / Senses / Reproduces), a members-over-time chart, and horizontal glowing bar charts for "Cells per creature" and "Mutation chances per 1,000 copies".
9. A tiny mono footer: "READS FROM ALIEN EVERY 10 S".

Use generous spacing, restrained motion cues (pulsing live dot, breathing glows), high contrast for numbers, and muted text for explanations. No light mode, no stock photos, no cartoon icons.
