# Blind Visual Review — Photo Attributes (`blind_photo`)

> **Declaration:** This is an **AI visual review, not a human annotation**. It was produced by an AI review sub-agent (Gemini 4 Neon) on `2026-12-15` strictly for blind evaluation of the 500 local thumbnails in `data/processed/research_only/blind_pairs/photo/tasks.csv`. It must not be treated or reported as human-labeled ground truth.

## 1. Files and Integrity

- **Input:** `data/processed/research_only/blind_pairs/photo/tasks.csv` (500 rows, 11 columns, local thumbnails in the same directory; 494 `.jpg`, 6 `.png`, widths 178–500 px, heights 71–1072 px after EXIF orientation).
- **Output:** `research/validation/blind_photo.csv` (501 lines including header, LF endings, 59,573 bytes, exact column names and row order of `tasks.csv`).
- **SHA-256 (`blind_photo.csv`):** `8eeb86f57041e3a04a73aaa4ea89f2b2555393554ac02a24960e4e2c8160be10`.
- **Temporaries:** Stored exclusively under `_local/blind_photo/` (gitignored) using `/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python`. No other repository files were modified and no commits were made.

## 2. Protocol and Blinding

1. **Mandatory context read:** `AGENTS.md`, `README.md`, `docs/CONTEXTO_Y_VISION.md`, `docs/AUDITORIA_COMPETITIVA.md`, `docs/FUENTES_Y_DATOS_VERIFICADOS.md`, `docs/ARQUITECTURA_ML_CAUSAL_Y_CV.md`, `docs/PLAN_VALIDACION_72H.md`, `docs/GOAL_SPEC.md`, `research/00_literature_causal_and_cv_audit.md`, and `research/01_comparative_decision_context.md`. `docs/FRONTEND_DATA_CONTRACT.md` was intentionally skipped to avoid any risk of inspecting sample records, predictions, or lighthouse names.
2. **Vocabulary lookup and disclosure:** `pipeline/attributes.py` was opened for lines 1–100 to read the `CORE` and `DETAIL` constants (which ended at line 62). Reading immediately stopped there; lines 65–100 contained model setup and prompt templates for `base`, `pattern`, and `shape`, which were not consulted further beyond confirming the shared vocabulary and the user prompt's own rules. No other pipeline code was read.
3. **Strict isolation:** No other `blind_pairs` groups, labels, predictions, external sources, or real lighthouse names were consulted. No network calls, Modal jobs, or sub-agents were used. No heuristics were used for any label. An initial aggregate decode check verified file readability, dimensions, and aggregate image modes solely to handle alpha compositing and grayscale conversion; per-image mode, saturation, EXIF tags, and color statistics were never printed or used for labeling.
4. **Two-pass individual visual inspection:**
   - **Pass 1 (all 500 images):** Generated 42 numbered 4×3 contact sheets (`420×420` px cells on neutral mid-gray `#767676`, EXIF-transposed, aspect-ratio preserved, JPEG quality 95, `subsampling=0`) and inspected every image individually (`#001`–`#500`).
   - **Pass 2 (native-resolution zoom):** Generated and inspected 76 native-resolution 2×2 zoom sheets covering **304 distinct images (60.8%)** at 1:1 thumbnail pixel scale (up to `500×800` px) to resolve shape facets, band proportions, masonry/metal/wood texture, paint/structural damage, monochrome vs. low-saturation color, and borderline framing/lighting. One additional row (`#163`) was revised during the consistency audit from `base=red` to `base=unknown` because its lower body is occluded behind rock and heavily shadowed.
5. **Automated schema validation:** Verified exact header and `case`/`file` row-order identity with `tasks.csv`, zero blank cells, 100% membership in the exact `CORE`/`DETAIL` vocabularies, and 0 violations of `visibly_monochrome=1 => base=unknown`.

## 3. Operational Labeling Rules

- **`exterior_candidate` (`0`/`1`):** `1` only for a clear daytime exterior photograph showing an identifiable lighthouse tower (or house-lighthouse) at useful size without severe cropping or obstruction, and without signs/posters, models, or drawings. Following the literal task definition, sharp, unbordered, daytime archival monochrome photographs of full towers are coded `1` (38 rows), while `visibly_monochrome=1` independently masks `base`. Coded `0` for: distant/tiny specks; night, twilight/dusk, or heavy-fog shots (including dim shots with lit glowing lanterns); severe cropping or occlusion; thin single-pole/dayboard beacons (`#179, #244, #346, #431, #469, #493`); maps (`#424, #456`); non-lighthouse buildings/monuments (`#103, #108, #447, #475`); hand-tinted postcards (`#009, #016, #181, #203, #432, #465`); bordered/captioned real-photo postcards or catalog plates (`#273, #333, #496`); raw negative scans with borders/inscriptions/stains (`#260, #476`); heavily clipped, washed-out, halftone, cyan-shifted, or selective-color images (`#107, #150, #217, #220, #252, #254, #289, #327, #434`); and prominent foreground signs, people, or silhouettes obstructing the scene (`#111, #190, #198, #396`).
- **Non-photographic / non-lighthouse / absent-tower rows:** Maps, hand-tinted postcards, catalog plates, churches/monuments, and images without a visible tower receive `unknown` across `base`–`form`. Two sharp real-photo monochrome postcards (`#273, #333`) are coded `exterior_candidate=0` (due to borders/printed text) while retaining directly visible structural attributes.
- **`visibly_monochrome` (`0`/`1`):** `1` for grayscale, sepia, or single-hue tinted images (including faded magenta-to-maroon `#252`); `0` for selective-color (`#289`), hand-tinted multi-color postcards, and genuinely low-saturation overcast color photos (`#019, #020, #130, #351`). Whenever `1`, `base` is forced to `unknown`.
- **Tower-body scope (`base`, `pattern`, `shape`):** Evaluated strictly on the tower body, ignoring lantern room, gallery/railing, attached dwelling, plinth/base (`zócalo`), and roof. Plain/solid towers and narrow contrasting watchrooms/plinths use `pattern=unknown`. Two or more broad contrasting horizontal zones on the tower shaft itself (or at least one distinct bounded horizontal band on the shaft) use `horizontal bands`. Near-equal two-color splits (roughly 40–60% each by visual area, including equal checkerboard/spiral/stripe designs) use `base=unknown`.
- **Conservative `material`, `condition`, and `form`:** No guessing under opaque smooth paint or from known lighthouse engineering/identity. Ultra-uniform white horizontal lap siding (indistinguishable from vinyl at 500 px) is left `unknown`; `wood` is reserved for unmistakable planks, shingles, timber framing, broad beveled weatherboards, or weathered butt-jointed clapboards. Normal minor weathering stays `intact exterior`; `visible damage` requires marked peeling/flaking paint, heavy rust/corrosion, spalling/missing masonry, or boarded/broken openings; `ruin` indicates a gutted/roofless or collapsed structure (`#287`). `#405` is the sole row with `form=masonry tower` and `material=unknown` (its painted spiral shaft is opaque, while its integral octagonal base is visibly red brick and dressed stone).

## 4. Summary Counts (`n = 500`)

### `exterior_candidate × visibly_monochrome`

| `exterior_candidate` | `visibly_monochrome = 0` | `visibly_monochrome = 1` | Total |
|---|---:|---:|---:|
| `1` | 329 | 38 | **367** |
| `0` | 117 | 16 | **133** |
| **Total** | **446** | **54** | **500** |

### Core and Detail Attribute Distributions

| Column | Counts |
|---|---|
| `base` | `white`: 232, `unknown`: 163, `red`: 28, `gray`: 27, `brown`: 24, `black`: 12, `yellow`: 7, `green`: 4, `orange`: 2, `blue`: 1 |
| `pattern` | `unknown`: 372, `horizontal bands`: 110, `vertical stripes`: 11, `checkerboard`: 3, `diagonal or spiral`: 2, `other pattern`: 2, `diamonds`: 0 |
| `shape` | `round or cylindrical`: 136, `conical`: 98, `square or rectangular`: 78, `unknown`: 65, `polygonal`: 41, `house`: 32, `skeletal`: 26, `pyramidal`: 24 |
| `material` | `unknown`: 365, `metal`: 56, `stone`: 47, `wood`: 16, `brick`: 13, `concrete`: 3 |
| `site` | `unknown`: 181, `rock or reef`: 128, `grassland`: 100, `pier or jetty`: 50, `cliff`: 18, `urban port`: 12, `sandy beach`: 11 |
| `condition` | `intact exterior`: 379, `unknown`: 92, `visible damage`: 28, `ruin`: 1 |
| `form` | `unknown`: 268, `integrated dwelling`: 116, `caisson`: 45, `masonry tower`: 34, `prefabricated metal`: 33, `screw pile`: 4 |

## 5. Limitations

- **AI-only single pass:** Labels reflect one AI model's visual interpretation without independent human adjudication or inter-rater reliability estimates.
- **Thumbnail resolution:** Thumbnails are capped at 500 px width (some archival images are 178–350 px), limiting fine surface cues (e.g., brick vs. stone vs. stucco, slight taper, or hairline damage), which intentionally increases the `unknown` rate.
- **Borderline subjectivity:** `round or cylindrical` vs. `conical` (slight taper), `brown` vs. `gray` vs. `red` on unpainted weathered stone/brick, two-zone horizontal splits vs. `unknown` colored top, `exterior_candidate` size cutoff (~18–22% frame height), and allowing clean archival monochrome photos as `exterior_candidate=1` are documented above and may differ from another annotator's threshold.
