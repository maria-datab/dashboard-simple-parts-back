# Manual vs Automatic DXF interpretation

**Status:** Planned  
**Goal:** Split interpret flow into Manual (layer wizard + metadata) and Automatic (boundaries + block inserts). Minimal diff — no shared helper modules.

## Principle

No new shared modules, no extra helper files. Touch only what the split needs.

## Flow

```mermaid
flowchart TD
  askInterpret[Interpret DXF yes] --> askMode[Manual or Automatic]
  askMode -->|manual| layerWizard[Layer wizard]
  layerWizard --> manualAPI["inspectMode=manual"]
  manualAPI --> manualMod[dxf_manual_inspector]
  askMode -->|automatic| autoAPI["inspectMode=automatic"]
  autoAPI --> autoMod[dxf_automatic_inspector]
  manualMod --> metaOut[metadataOverrides blockInserts]
  autoMod --> geoOut[boundaries blockInserts]
```

## Backend

### `dxf_manual_inspector.py`

- Rename `dxf_manual_inspector copy.py` → `dxf_manual_inspector.py`
- Leave contents unchanged
- Fix imports in `app.py` and tests (`dxf_inspector` is missing)

### `dxf_automatic_inspector.py`

Single `inspect(path, tolerance=0.01)`:

- Copy `_load_dxf` from manual (inline duplication OK)
- `find_boundaries(doc, tolerance)` — no layer filter
- `find_block_inserts(doc)`
- Build `boundaries` inline (camelCase keys matching frontend `findBoundaries`)
- Return `{ inspectMode, boundaries, blockInserts }`

WIP (docstring only): text metadata, drills, nested propagation.

### `app.py`

Branch on `inspectMode` form field (`manual` default | `automatic`).

## Frontend (`App.vue` only)

1. After Interpret DXF **Yes** → `askInspectMode` (`manual` / `automatic`)
2. Manual → layer wizard → `runInspect('manual')`
3. Automatic → `runInspect('automatic')`

One `runInspect(mode)` function; branch response handling for metadata vs boundaries.

## `dxf_inspector_README.md`

Update to document the split (keep filename):

- Two modules: `dxf_manual_inspector.py` (layer wizard pipeline) and `dxf_automatic_inspector.py` (geometry-only, WIP metadata)
- API: `inspectMode` form field; response shapes per mode
- Manual section: reuse existing layer/text rules with corrected module names
- Automatic section: boundaries + block inserts only; metadata/drills marked WIP
- Drop stale `dxf_inspector.py` / Rhino-centric wording

## Tests

- Fix imports → `dxf_manual_inspector`
- One automatic inspect smoke test

## Tasks

- [ ] Rename manual inspector file; fix imports
- [ ] Replace automatic inspector body (~40 lines)
- [ ] `app.py` branch on `inspectMode`
- [ ] `App.vue` mode prompt + response branch
- [ ] Automatic inspect smoke test
- [ ] Update `dxf_inspector_README.md`
