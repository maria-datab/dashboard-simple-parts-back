## dxf_inspector

Standalone inspector for DXFs whose part metadata lives in **text labels and layers** rather than curve XData. Output is intended to feed `metadataOverrides` (handle → `{ nr, mat, anz }`) for the export pipeline in `main.py`.

> **Note:** This module is in active development. Every company will have its own subset of rules and injection method. Possibly, we shall have a dxf_inspector specific to each company profile. Given rules below have been laid out following examples "Lewog Geländer Maxplatten 02.06.26.dwg" & "Lieferabruf ÖBB Bludenz (1).dwg".

### Purpose

Python script that reads geometry and text from specific layers within a Rhino document, then stamps `UserText` metadata onto curves for use in a downstream CNC part nesting pipeline.

---

### Profiles and Layer Conventions

All layer names are configurable via parameters at the top of `main()`. Each parameter includes inline comments listing the known options.

| Source | Default Layer | Type |
|---|---|---|
| Exterior part boundaries | `ANSICHT Paneel` | Closed curves |
| Serial number labels | `ANSICHT Paneel Positionsnummer` | Text objects |
| Quantity labels | `ANSICHT Paneel Positionsnummer` | Text objects |
| Drill holes | `FERTIGUNG Bohrungen` | Closed curves |

Known alternate layer names: `MAX Exerior` (exterior), `0S-Konst1` (serial), `Stückzahl` (amount), `Bohrungen` (drill).

---

### How It Works

High-level pipeline: curve detection → nesting resolution → text collection → parsing → spatial assignment → metadata stamping.

#### 1. Collect and Sort Geometry

All closed curves on the exterior layer are collected and then split into two groups:

- **Outer boundaries** — curves whose center is not contained by any other curve on the same layer. These are the ones used for text matching.
- **Nested exteriors** — curves on the exterior layer that sit inside another exterior curve. These are excluded from matching and treated as inner curves for metadata propagation.

Inner curves are collected explicitly from two sources: nested exteriors (above) and the drill layer. No other layers are swept for inner geometry.

Outer boundary curves are sorted by descending maximum Y of their vertices, then ascending center X as a tiebreaker. For each curve, all Greville points are sampled and the highest Y value is taken — this represents the topmost vertex rather than a bounding box edge. Curves are ordered highest-first so the topmost row is processed before lower rows; within a row, leftmost comes first.

Serial text labels follow the same sort key (descending Y, then ascending X) so both lists read in the same top-left to bottom-right order before matching begins.

#### 2. Assign Serial Numbers to Exterior Curves

Two modes are available, selected via the `serial_position` parameter.

**`serial_position="above"`**

For each serial text label:

1. Extracts an integer from the string — first looks for an isolated integer surrounded by whitespace (`" 3 "`), then falls back to `Pos.` followed by an integer (`"Pos.3"`).
2. Sorts unassigned exterior curves by distance from the text point to each curve's **top-left vertex** (highest Y point, leftmost X among ties).
3. Assigns the nearest curve whose topmost vertex Y is at or below the text's Y position.

The Y-rule is a spatial heuristic — serial labels tend to sit above the part they reference. If no curve passes the Y check, that label is silently skipped.

**`serial_position="inside"` (default)**

Each serial text is matched to the first exterior curve that spatially contains its insertion point. No Y comparison is performed. In this mode the full text string is accepted as the serial value without integer filtering — so alphanumeric codes like `BS-125` are preserved as-is.

#### 3. Shared Layer Handling

When `serial_layer == amount_layer` and `serial_position="inside"`, the script reads the layer once and splits the texts into two lists by keyword:

- Texts containing `Stk.` or `Stück` → **amount list**
- All remaining texts → **serial list**

This split happens before any matching begins.

#### 4. Resolve Amount per Exterior Curve

1. **Primary:** finds an amount text whose insertion point falls *inside* the curve.
2. **Fallback:** if none found inside, uses the closest amount text by center-to-center distance, with no Y constraint.

Once a text is matched to a curve it is removed from the pool and cannot be assigned again.

#### 5. Stamp Metadata and Propagate Inward

Each outer boundary curve receives three `UserText` keys:

| Key | Source |
|---|---|
| `Serial Nr` | Matched from serial text layer |
| `Material` | Hardcoded as `"FunderMAX"` |
| `Amount` | Resolved from amount text layer |

Any inner curve (including nested exteriors and drill curves) whose center point falls inside an outer boundary curve inherits the same metadata.

---

### Key Design Decisions

- **Material is hardcoded** — `"FunderMAX"` is baked in, not read from the document.
- **Greedy assignment** — both serial and amount texts are consumed once matched and removed from their pools, so processing order matters.
- **Serial extraction differs by mode** — `"above"` mode filters for integers only; `"inside"` mode accepts the full text string, supporting alphanumeric codes.
- **Nested exterior detection** uses bounding-box center containment — a curve whose center lands very close to a boundary could be misclassified.
- **Inner curve propagation** also uses bounding-box center, not a full containment test — same edge-case caveat applies.
- **Y-rule for `"above"` mode** will silently skip a serial label if no unassigned curve has its top below the label's Y position.
 