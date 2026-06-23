# Simple Parts — Backend

Flask API and Python DXF export pipeline. Reads client DXF files with embedded curve metadata (**Nr**, **Mat**, **Anz**), applies user corrections from the frontend chat, optionally normalizes material text via Claude, and writes per-quantity CNC DXFs plus CSV reports.

A separate **`dxf_inspector`** module infers part metadata from label geometry in client DXFs that do not ship with XData (e.g. JAF layouts). See [dxf_inspector](#dxf_inspector) below.

## Running locally

**Requirements:** Python 3.14 (Pipenv), `ANTHROPIC_API_KEY` in `.env`

```bash
pipenv install
pipenv run serve          # Flask API on port 5000
pipenv run export         # CLI export via main.py (standalone, no API)
```

Create `.env` in this folder:

```
ANTHROPIC_API_KEY=sk-ant-...
```

## Architecture

```
app.py (Flask)
  ├── POST /api/chat     → llm.parse_chat_intent()
  ├── POST /api/process  → save job → llm.parse_material() (optional) → main.run()
  ├── GET  /api/jobs/<id>/files/<name>  → single output file
  └── GET  /api/jobs/<id>/download      → ZIP of all outputs

main.py
  ├── read_dxf()        → ezdxf: closed boundaries + XData metadata
  └── run()             → filter by material, export × quantity, write CSVs

dxf_writer.py           → custom AC1015 DXF writer (no Rhino)
```

**Per-job storage:** `tmp/jobs/<uuid>/input.dxf` and `tmp/jobs/<uuid>/output/` (DXFs + CSVs). This folder is gitignored.

## API

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/chat` | JSON body: `message`, `chatStep`, `parts`, `knownMaterials` → intent JSON (`process_yes`, `process_no`, `modify`, `other`) |
| `POST` | `/api/process` | Multipart form: `file` (DXF), `exportMaterial`, `metadataOverrides` (JSON map handle → `{nr, mat}`), optional `materialText` |
| `GET` | `/api/jobs/<jobId>/files/<filename>` | Download one exported file |
| `GET` | `/api/jobs/<jobId>/download` | Download `export.zip` (all outputs) |

**`POST /api/process` response:**

```json
{
  "jobId": "uuid",
  "exportMaterial": "3-Schicht",
  "dxfFiles": ["4286_1.dxf", "4286_2.dxf"],
  "csvFiles": ["exported_dxf_files.csv", "parts_overview.csv", "assignment_warnings.csv"]
}
```

## File reference

### Root — application code

| File | Role |
|------|------|
| `app.py` | **Flask HTTP layer.** `POST /api/chat` classifies chat messages via `parse_chat_intent()`. `POST /api/process` creates a UUID job folder, saves the uploaded DXF, parses form fields, optionally calls `parse_material()` when the user typed a material answer, runs `main.run()`, returns file lists and `jobId`. |
| `main.py` | **Core export pipeline.** Reads closed curves from a DXF with `ezdxf`, extracts Nr/Mat/Anz from XData, merges chat overrides, filters by export material, writes one DXF per unit (`{Nr}_{1}.dxf`, `{Nr}_{2}.dxf`, …) on CNC layers `OUTSIDE_MASS_T201_Z10` and `OUTSIDE_MASS_FINAL_T202_ZM02`, and emits three semicolon-delimited CSV reports. Can also run standalone via `pipenv run export` using `INPUT_DXF` / `OUTPUT_DIR` at the top of the file. |
| `dxf_writer.py` | **Low-level DXF writer** (AC1015, ASCII). Builds HEADER, TABLES, BLOCKS, ENTITIES from primitive tuples (`LINE`, `CIRCLE`, `ARC`, `LWPOLYLINE`, `POLYLINE3D`). Used by `main.export_two_layer_dxf()` to duplicate geometry on rough + final layers. No dependency on Rhino or ezdxf for writing. |
| `llm.py` | **Anthropic Claude integration.** Loads prompt templates from `prompts/*.md`. `parse_material()` and `parse_chat_intent()` are used by the Simple Parts upload flow. |
| `dxf_inspector.py` | **DXF metadata inspector.** Detects closed part boundaries and assigns Nr / Mat / Anz from nearby or contained label text. Standalone tooling — not wired into the Flask API yet. See [dxf_inspector](#dxf_inspector). |
| `config.py` | Loads `.env` via `python-dotenv`; exposes `ANTHROPIC_API_KEY`. |

### Root — configuration & dependencies

| File | Role |
|------|------|
| `Pipfile` | Pipenv manifest: `ezdxf`, `flask`, `anthropic`, `python-dotenv`. Scripts: `serve` → `app.py`, `export` → `main.py`. |
| `Pipfile.lock` | Locked dependency versions. |
| `.env` | Local secrets (`ANTHROPIC_API_KEY`). **Not committed** — see `.gitignore`. |
| `.gitignore` | Ignores `tmp/`, `.venv/`, `*.env`, and generated DXFs under `output/`. |

### `prompts/`

| File | Role |
|------|------|
| `prompts/material-parse-prompt.md` | **`MATERIAL_PARSE_PROMPT`** — used by `llm.parse_material()` to turn user text (e.g. “3 schicht”) into canonical material JSON `{ "material": "3-Schicht" }`. |
| `prompts/chat-intent-prompt.md` | **`CHAT_INTENT_PROMPT`** — used by `llm.parse_chat_intent()` to classify chat messages (process yes/no, part metadata edits). |

### `-aux/` (Rhino & legacy tooling)

Scripts in this folder are **not** invoked by the Flask API. They run inside Rhino or as standalone experiments for authoring or debugging metadata assignment.

| File | Role |
|------|------|
| `-aux/rhino-metadata-encoding.py` | **2D Rhino script.** Finds `NR:` / `ANZ:` / `MAT:` text labels, assigns them to closed curves (proximity / containment logic), stamps UserText on curves. UserText becomes XData when exported to DXF. |
| `-aux/rhino-metadata-encoding-3d.py` | **3D Rhino script.** Same label logic for closed solids (Breps); stamps UserText on each solid. |
| `-aux/clientInputTransform_ref.py` | **Rhino script (reference).** Full pipeline: label assignment, two-layer DXF export, CSV reports — all inside Rhino. Historical reference implementation. |
| `-aux/clientInputTransform_proximity.py` | **Standalone Python (legacy).** Similar to `main.py` but assigns metadata from nearby text labels in the DXF instead of reading pre-stamped XData. Useful for testing label-matching logic without Rhino. |

### `input/`

Sample client DXF files for manual testing and CLI export. Not used automatically by the API.

| File | Purpose |
|------|---------|
| `ClientInputExample-w-metadata.dxf` | Parts with complete Nr/Mat/Anz metadata |
| `ClientInputExample-w-partial-metadata.dxf` | Some fields missing |
| `ClientInputExample-no-mat.dxf` | No material on parts |
| `ClientInputExample-no-serial-nr.dxf` | Missing serial numbers |
| `ClientInputExample-multiple-mat.dxf` | Multiple materials in one file |
| `ClientInputExample-3d.dxf` | 3D geometry (viewed on frontend; export flattens to 2D outlines) |
| `old/ClientInputExample.dxf` | Older example file |

### `input/JAF/`

Sample JAF client DXFs for exercising `dxf_inspector.py`. Not used automatically by the API.

| File | Purpose |
|------|---------|
| `Lewog Geländer Maxplatten 02.dxf` | *(add notes)* |
| `Lieferabruf ÖBB Bludenz (1).dxf` | *(add notes)* |

### `output/`

Default destination for **CLI** runs (`pipenv run export`). Contains example exported DXFs from past runs. Gitignored for `*.dxf` files. API jobs write to `tmp/jobs/<uuid>/output/` instead.

### `tmp/`

Runtime job storage created by `app.py`. Each job gets `input.dxf` and an `output/` folder. Entire directory is gitignored.

## How `main.run()` works

For each **closed boundary** in model space (circle, closed LWPOLYLINE/POLYLINE, ellipse, or flattened 3D mesh outline):

1. **Read metadata** from XData (`read_curve_metadata`): keys `Nr`, `Mat`, `Anz` as adjacent tag pairs.
2. **Merge overrides** from the frontend chat (`metadata_overrides` keyed by DXF handle). Overrides win for `nr` and `mat`; `anz` always comes from the file.
3. **Apply default material** if the user typed one and a part still has no Mat.
4. **Parse quantity** from Anz (first integer; default 1).
5. **Record warnings** for missing Nr, Anz, or Mat in `assignment_warnings.csv`.
6. **Skip** curves whose material does not match `export_material` (whitespace-insensitive comparison).
7. **Export** matching curves: one DXF per unit, same geometry on rough + final CNC layers.
8. **Write CSVs:**
   - `exported_dxf_files.csv` — one row per generated DXF
   - `parts_overview.csv` — one row per source curve
   - `assignment_warnings.csv` — metadata problems

## DXF metadata format

Stored as **XData** on each closed curve entity. Keys and values appear as adjacent tags:

| Key | Meaning | Example |
|-----|---------|---------|
| **Nr** | Part serial / name | `4286` |
| **Mat** | Material | `3-Schicht` |
| **Anz** | Quantity | `2` |

The backend reads these in `read_curve_metadata()`; the frontend reads the same keys from `entity.extendedData.customStrings`.

## Supported geometry (export)

| Type | Exported as |
|------|-------------|
| Circle, ellipse | Native primitives |
| Closed LWPOLYLINE / POLYLINE | 2D polyline or 3D line segments |
| Closed polyface mesh | Outline flattened to 2D via `ezdxf.path` |
| Open curves, arcs alone, splines (open) | Skipped (not closed boundaries) |

Export always produces **2D CNC outlines** regardless of whether the source file is 3D.

## LLM usage

The LLM is called **only during export**, and only when the frontend sends `materialText` (user typed a material in chat):

- **Function:** `parse_material()` in `llm.py`
- **Model:** Claude Sonnet (`claude-sonnet-4-5`)
- **Input:** user's free-text answer + known materials from overrides
- **Output:** canonical material string applied to `exportMaterial` and parts missing Mat

The DXF file itself is never sent to the LLM.

## dxf_inspector

Standalone inspector for DXFs whose part metadata lives in **text labels and layers** rather than curve XData. Output is intended to feed `metadataOverrides` (handle → `{ nr, mat, anz }`) for the export pipeline in `main.py`.

> **Note:** This module is in active development. Every company will have its own subset of rules and injection method. Possibly, we shall have a dxf_inspector specific to each company profile. Given rules below have been laid out following examples "Lewog Geländer Maxplatten 02.06.26.dwg" & "Lieferabruf ÖBB Bludenz (1).dwg".

### Purpose

<!-- Python script that reads geometry and text from specific layers within a DXF, then stamps XData onto curves for later simple parts nesting pipeline -->

### Profiles and layer conventions

| Source | Layer | Type |
|---|---|---|
| Exterior part boundaries | `MAX Exerior` | Closed curves |
| Inner cutouts / nested geometry | All other layers | Closed curves |
| Quantity labels | `Stückzahl` | Text objects |
| Serial number labels | `0S-Konst1` | Text objects |

### How it works
High-level pipeline: curve detection → text collection → parsing → spatial assignment.

#### 1. Collect Geometry by Layer & Sort
Collecting: 
As per reference table above.

Sorting: 
Exterior curves are sorted by descending maximum Y of their vertices, then by ascending center X as a tiebreaker. Concretely, for each curve all Greville points are sampled and the highest Y value among them is taken — this represents the topmost vertex of the shape rather than a bounding box edge. Curves are then ordered highest-first, so the topmost row is processed before lower rows. 

Within curves that share a similar Y (same row), the one furthest to the left comes first. Serial text labels follow the same sort key — descending Y of the text insertion point, then ascending X — so both lists read in the same top-left to bottom-right order before any matching begins.

#### 2. Assign Serial Numbers to Exterior Curves
 
For each serial text label (look like:
 "PositionFeld_5 1.OG
31
"):
 
1. Extracts an integer from the string using regex
2. Finds the nearest **unassigned** exterior curve whose bounding box top Y coordinate is *at or below* the text's Y position [assigned = next(c for c in candidates if t_pt.Y >= curve_max_y(c))]
3. Assigns that curve the serial number
> The **Y-rule** is a spatial heuristic — text tends to sit above the part it labels. If a label is below all remaining curves, it is dropped with a `[WARN]` log.

#### 3. Resolve Quantity (`Stückzahl`) per Exterior Curve
 
1. **Primary:** finds a quantity text *inside* the curve using `curve.Contains()`
2. **Fallback:** if none found inside, uses the closest quantity text to the curve's bounding-box center, logging `[INFO]`

#### 4. Stamp Metadata and Propagate Inward
 
Each exterior curve receives three `UserText` keys:
 
| Key | Source |
|---|---|
| `Serial Nr` | Matched from `0S-Konst1` text |
| `Material` | Hardcoded as `"FunderMAX"` |
| `Amount` | Resolved from `Stückzahl` text |

Any **inner curve** whose center point falls inside an exterior curve **inherits the same metadata**.

### Key Design Decisions Worth Noting
 
- **Material is hardcoded** — `"FunderMAX"` is baked in, not read from the document
- **Greedy serial assignment** — once a curve is matched it's removed from candidates, so the order of text processing matters
- **Y-rule for serial matching** can silently drop serials if a label is below all remaining curves (warns but doesn't fallback)
- **Inner curve propagation** uses bounding-box center, not a full containment test — a curve center near a boundary could be misassigned
 

## Dependencies

| Package | Use |
|---------|-----|
| `ezdxf` | Read and parse input DXF files |
| `flask` | HTTP API |
| `anthropic` | Material normalization via Claude |
| `python-dotenv` | Load `.env` configuration |
