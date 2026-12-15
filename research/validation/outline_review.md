# Blind Visual Audit of Lighthouse Tower Outlines (`outline-02`, N = 512)

> **Reviewer Disclosure (Mandatory):** This visual audit was performed **exclusively by an AI review agent (not a human annotator)**. All 512 verdicts in [`research/validation/outline_review.csv`](outline_review.csv) were assigned by direct visual inspection of rendered photograph–mask sheets and high-resolution zoomed pairs without any automated scoring heuristic, threshold, or classifier. Because this is an AI-agent visual audit rather than human expert annotation, it must be treated as an AI-audited validation benchmark (not a human gold standard).

---

## 1. Summary Counts (N = 512)

Every row in [`research/validation/outline_sample.csv`](outline_sample.csv) (512 unique SHA-1 keys) had both its thumbnail (`data/raw/commons/thumbs/<sha1>.img`) and its precomputed binary mask (`data/processed/profiles/outline-02/<sha1>.bin`) present, readable, and consistent with the EXIF-oriented image dimensions. **No images or masks were missing or unreadable (0/512).**

| Verdict | Count | Share (%) | Zoom-Verified (1 px crop) | Primary Interpretation |
|---|---:|---:|---:|---|
| `complete` | **198** | **38.67 %** | 198 / 198 (100.0 %) | Full tower silhouette from visible base to top without neighboring buildings, roofs, extraneous pedestals, terrain, or significant occlusions (minor railing/antenna/branch/window gaps tolerated). |
| `partial` | **249** | **48.63 %** | 115 / 249 (46.2 %) | Mask stays on the lighthouse tower without major non-tower contamination, but misses part of the tower: integrated tower whose base is hidden by a roof, foreground occlusion (walls, fences, trees/bushes, hills, boulders, sheds, vehicles, people, birds), frame cropping, or truncated segmentation. |
| `wrong` | **64** | **12.50 %** | 46 / 64 (71.9 %) | Mask adds neighboring buildings, keeper dwellings, attached roofs/vestibules, extraneous pedestals/piers/terraces/stairs/railings, or terrain/rock shelves; segments the wrong object (e.g., radio mast, chimney, auxiliary pole); leaks into foliage/adjacent walls; or segments a non-photograph graphic (postage stamp). |
| `uncertain` | **1** | **0.20 %** | 1 / 1 (100.0 %) | Distant tower too tiny/blurry even under high-resolution zoom (~10 × 14 px) to verify whether the base is unoccluded or cleanly separated from breakwater rock (`#303`, `126ddd1a77`). |
| `missing` | **0** | **0.00 %** | — | No missing `.bin` masks or unreadable `.img` thumbnails among the 512 sampled SHA-1 keys. |
| **Total** | **512** | **100.00 %** | **360 / 512 (70.3 %)** | Exact order preserved from `research/validation/outline_sample.csv`. |

---

## 2. Blind Inspection Protocol

1. **Strict Blinding & Scope Isolation:**
   - Only `research/validation/outline_sample.csv`, the 512 corresponding `data/raw/commons/thumbs/<sha1>.img` thumbnails, and the 512 corresponding `data/processed/profiles/outline-02/<sha1>.bin` binary masks were read.
   - No pipeline scripts, projection code, confidence scores, model predictions, or prior validation controls were opened or inspected.
   - All temporary visual sheets, zoom crops, and working ledgers were kept strictly inside `_local/outline_blind/`.
   - No subagents, network calls, Modal jobs, git commits, or `web/` edits were performed.

2. **Exact Image Orientation & Mask Decoding:**
   - Each thumbnail was opened with Pillow and oriented via `ImageOps.exif_transpose(im).convert("RGB")`, yielding `(w, h)` (observed widths 225–500 px, median 500 px; heights 177–1174 px, median 383 px).
   - Each `.bin` file was decoded strictly via `np.unpackbits(np.frombuffer(blob, dtype="u1"), count=w * h).reshape(h, w)`.
   - Zero automated heuristics (no area, aspect-ratio, edge-touch, connected-component, or IoU rules) were used to assign or filter any verdict.

3. **Two-Stage Visual Inspection:**
   - **Pass 1 (All 512 pairs on 64 numbered contact sheets):** Rendered 64 blind contact sheets (`8` items per sheet, `sheet_01`–`sheet_64`) in exact `outline_sample.csv` order. Each item displayed three side-by-side panels: (a) untouched EXIF-oriented original photo, (b) dimmed-background overlay with a subtle 20 % interior tint and crisp 2 px vivid magenta outer contour (`dilate(mask) & ~mask`) so tower edges were never obscured, and (c) pure white-on-dark binary silhouette with explicit frame bounds.
   - **Pass 2 (High-resolution 1 px zoom audit on 360/512 pairs = 70.3 %):**
     - First, **297/512** items flagged with any potential doubt (small towers, low walls, base fences/railings, bushes, rock contacts, adjacent sheds/wings, caisson houses, lanterns/finials, or suspected leaks) were rendered onto 75 zoomed 4-panel sheets (`[Full Original | Zoomed Tight Crop Original | Zoomed 1 px Magenta Overlay | Zoomed Binary Mask]`) and re-evaluated visually.
     - Because Pass 2 caught subtle base walls, boulders, railings, and small side leaks (55 verdict changes across the 297 flagged items: `complete → partial`: 24, `complete → wrong`: 10, `partial → wrong`: 10, `partial → complete`: 9, `wrong → complete`: 2), an additional conservative verification pass zoomed all **63** remaining non-zoomed `complete` items (16 extra zoom sheets, 0 further changes). Thus **100 % (198/198) of final `complete` labels were verified at 1 px zoomed resolution**.

---

## 3. Conservative Labeling Criteria & Observed Failure Modes

### `complete` (198 / 512)
- Full lighthouse tower from its visible structural base ("arranque visible" resting cleanly on ground, grass, sand, bare rock, flat pier/breakwater deck, or sea waterline) up to its top (lantern cupola, cap, or flat beacon top).
- Zero neighboring buildings, keeper dwellings, attached roofs, extraneous pedestals/retaining walls, or terrain/rock shelves included in the mask.
- Small tolerated imperfections explicitly allowed by the protocol: thin transparent railings/fences crossing only a few pixels without obscuring the base (e.g., `#071`, `#126`, `#136`, `#320`, `#382`, `#479`, `#503`), antennas/lightning rods/cupola finials (e.g., `#078`, `#269`), bare twigs or tiny ground weeds (e.g., `#085`, `#107`), tiny open doorway/lantern glass holes (e.g., `#154`, `#297`), or flush monolithic entry doorways integral to the tower shaft (e.g., `#037`, `#262`, `#427`, `#443`).
- Skeletal/open-frame and stilt towers whose silhouette cleanly spans ground/pier footings to lantern without extraneous buildings or significant occlusions (e.g., `#002`, `#036`, `#223`, `#245`, `#280`, `#291`, `#310`, `#315`, `#325`, `#330`, `#338`, `#435`, `#469`).

### `partial` (249 / 512)
- **Integrated towers with base hidden by roof/base building** (mask stops cleanly at roofline without adding the building): e.g., `#023`, `#033`, `#050`, `#052`, `#094`, `#124`, `#143`, `#168`, `#182`, `#185`, `#186`, `#193`, `#196`, `#200`, `#207`, `#212`, `#253`, `#258`, `#264`, `#277`, `#298`, `#300`, `#304`, `#308`, `#335`, `#337`, `#346`, `#357`, `#370`, `#383`, `#388`, `#395`, `#422`, `#428`, `#431`, `#434`, `#437`, `#454`, `#458`, `#459`, `#484`, `#485`, `#488`, `#496`, `#505`, `#506`, `#511`.
- **Foreground occlusions** hiding the base or substantial shaft sections: stone/courtyard/harbor parapet walls (`#008`, `#029`, `#031`, `#040`, `#082`, `#090`, `#110`, `#115`, `#130`, `#213`, `#302`, `#345`, `#426`), adjacent keeper houses/sheds/wings overlapping one or both sides of the base (`#014`, `#058`, `#101`, `#112`, `#147`, `#195`, `#232`, `#309`, `#371`, `#475`, `#512`), dense trees/bushes/palm fronds (`#021`, `#025`, `#066`, `#089`, `#133`, `#162`, `#179`, `#220`, `#252`, `#296`, `#327`, `#376`, `#416`, `#490`, `#491`), rocky hills/dunes/tetrapods/boulders (`#027`, `#087`, `#114`, `#144`, `#175`, `#203`, `#349`, `#411`, `#439`, `#510`), signs/arches/fences/vehicles/pedestrians/seagulls (`#009`, `#015`, `#084`, `#116`, `#205`, `#218`, `#272`, `#326`, `#336`, `#473`).
- **Frame cropping** cutting off the bottom base or top (`#011`, `#080`, `#140`, `#149`, `#158`, `#161`, `#229`, `#278`, `#360`, `#368`, `#400`, `#402`, `#409`).
- **Truncated / split masks** missing major structural parts of the tower itself (`#062`, `#074`, `#165`, `#221`, `#451`).

### `wrong` (64 / 512)
- **Whole keeper houses, dwellings, wings, or caisson houses merged with the tower:** e.g., `#010`, `#012`, `#060`, `#083`, `#098`, `#129`, `#141`, `#172`, `#184`, `#198`, `#211`, `#248`, `#265`, `#270`, `#351`, `#361`, `#393`, `#394`, `#401`, `#413`, `#430`, `#432`, `#470`, `#472`.
- **Partial leakage onto adjacent buildings, roofs, side vestibules, sheds, or walls:** e.g., `#034`, `#046`, `#063`, `#118`, `#138`, `#159`, `#187`, `#199`, `#217`, `#231`, `#257`, `#355`, `#372`, `#441`, `#471`, `#474`, `#480`, `#483`, `#509`.
- **Extraneous piers, terraces, rock shelves, access stairs, railings, catwalks, solar racks, or posts merged into the mask:** e.g., `#053`, `#079`, `#122`, `#183`, `#263`, `#273`, `#288`, `#352`, `#378`, `#397`, `#447`, `#460`, `#465`.
- **Wrong object segmented (missed the lighthouse tower entirely):** `#028` (segmented tiny distant lattice beacon on left instead of main lighthouse), `#104` (steel lattice radio mast on left), `#132` (tiny pole left of lighthouse), `#295` (white chimney stack behind roof instead of lantern turret), `#348` (grey lattice cell/radio mast on right).
- **Foliage contamination or non-photographic source:** `#215` (leak into background palm/dome), `#502` (foreground palm canopy/trunk included in mask plus left wall leak), `#373` (Ukrainian postage stamp graphic illustration with bottom leakage).

### `uncertain` (1 / 512)
- `#303` (`126ddd1a77`): Distant lighthouse at the tip of a long rock breakwater spanning only ~10 × 14 px in the 500 × 375 thumbnail; even zoomed, the boundary between tower base, lantern, and breakwater rock cannot be reliably verified.

---

## 4. Limitations

1. **AI Agent, Not Human Ground Truth:** Visual judgments were made by a single multimodal AI agent. Although high-resolution 1 px zoom inspection resolved 55 subtle discrepancies, AI perception can still differ from a human architectural historian or computer-vision annotator on borderline edge cases, and no inter-rater agreement ($\kappa$) across multiple reviewers was measured.
2. **Thumbnail Resolution:** Review was conducted on the `data/raw/commons/thumbs/*.img` thumbnails (max width 500 px), matching the exact pixel grid of `outline-02/*.bin`. Very small or distant towers (e.g., `#303`, and smaller towers verified via zoom) have limited pixel fidelity at the base and lantern.
3. **Architectural Boundary Conventions:** Several real-world lighthouse typologies sit on gray zones between `complete`, `partial`, and `wrong`:
   - *Monolithic flush entry doorways vs. side vestibules:* Flush monolithic door hoods (`#037`, `#262`, `#427`, `#443`) were tolerated as `complete`, whereas protruding side porches/sheds with distinct roofs or windows (`#046`, `#063`) were labeled conservatively as `wrong`.
   - *Caisson/dwelling lighthouses:* Structures where a multi-story house or wide crib/caisson platform dominated the silhouette beneath a small rooftop lantern (`#010`, `#012`, `#248`, `#413`) were labeled conservatively as `wrong`, whereas pure vertical towers rising directly from the waterline or a small cylindrical caisson base (`#160`, `#177`, `#189`, `#194`, `#233`, `#339`, `#363`, `#457`) were labeled `complete`.
   - *Skeletal open-frame towers:* Filled exterior hulls of open steel lattice towers (`#002`, `#223`, `#245`, `#330`, `#338`, `#435`) were accepted as `complete` when clean from footings to top, while masks with broken/occluded lower legs or excluded concrete base bunkers (`#076`, `#124`, `#152`, `#317`) were labeled `partial`.
   - *Top-mounted fixtures:* A cupola-mounted flagpole/flag (`#078`) and central top antenna/radar masts (`#269`, `#476`) were tolerated as `complete`; if downstream silhouette normalization is sensitive to top-mounted flags or tall masts, those few cases can be filtered separately.
4. **Strict Single-Label Assignment:** Several `wrong` masks simultaneously suffer from occlusion or cropping (e.g., `#118`, `#138`, `#187`, `#231`, `#471`, `#480`, `#483`, `#502`). Under the conservative 1-label schema, contamination by neighboring buildings, roofs, foliage, or extraneous pedestals took precedence (`wrong`) over clean truncation/occlusion (`partial`).
