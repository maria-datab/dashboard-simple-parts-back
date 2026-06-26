## DXF inspectors

Two inspect paths feed the frontend via `POST /api/inspect` (`inspectMode` form field: `manual` | `automatic`, default `manual`).

After upload, the chat prompts **Interpret DXF?** Part boundaries and the part-count message are returned only after a successful inspect call (`boundaries` from [`boundary_detection.py`](boundary_detection.py)). **Output** view stays disabled until then.

Shared geometry: [`boundary_detection.py`](boundary_detection.py), [`block_detection.py`](block_detection.py).

---

### Manual — `dxf_manual_inspector.py`

For DXFs whose part metadata lives in **text labels on named layers** rather than curve XData.

**CLI:**

```bash
pipenv run python dxf_manual_inspector.py path/to/file.dxf
```

**API response:** `metadataOverrides`, `blockInserts`, `boundaries`

**Layer parameters** (form fields or CLI flags):

| Role | Default layer |
|------|----------------|
| Exterior part boundaries | `ANSICHT Paneel` |
| Serial number labels | `ANSICHT Paneel Positionsnummer` |
| Quantity labels | `ANSICHT Paneel Positionsnummer` |
| Drill holes | `FERTIGUNG Bohrungen` |

Known alternates: `MAX Exerior`, `0S-Konst1`, `Stückzahl`, `Bohrungen`.

**Pipeline:** closed boundaries on exterior layer → nested exterior split → text on serial/amount layers → spatial assignment (`serialPosition`: `inside` | `above`) → `metadataOverrides` per boundary handle → block INSERT positions.

#### Serial assignment

- **`inside` (default):** text insertion point inside exterior boundary; full text string used as Nr.
- **`above`:** integer from label; nearest exterior whose top is at or below label Y.

When serial and amount share one layer with `inside`, texts containing `Stk.` / `Stück` are amounts; the rest are serials.

#### Amount assignment

Inside exterior first; else closest amount text by center distance. Each amount text used once.

#### Inner propagation

Nested exteriors and drill-layer boundaries inside an exterior inherit that part's metadata.

Material is hardcoded `FunderMAX` for matched parts.

---

### Automatic — `dxf_automatic_inspector.py`

Auto-detected closed boundaries (any layer) plus block INSERT positions. Text metadata from user-selected serial/amount layers — no exterior or drill layer wizard.

**CLI:**

```bash
pipenv run python dxf_automatic_inspector.py path/to/file.dxf
```

**API response:** `inspectMode: "automatic"`, `metadataOverrides`, `boundaries`, `blockInserts`

**Layer parameters** (form fields or CLI flags):

| Role | Default layer |
|------|----------------|
| Serial number labels | `ANSICHT Paneel Positionsnummer` |
| Quantity labels | `ANSICHT Paneel Positionsnummer` |

**Pipeline:** all closed boundaries from join detection → nested split (geometry) → sort top-to-bottom, left-to-right → text on serial/amount layers → same spatial assignment as manual (`serialPosition`: `inside` | `above`) → nested boundaries inside a part inherit its metadata.

---

### API

`POST /api/inspect` — multipart: `file`, `inspectMode`.

| Mode | Extra form fields | Response keys |
|------|-------------------|---------------|
| `manual` | `exteriorLayer`, `serialLayer`, `amountLayer`, `drillLayer`, `serialPosition` | `metadataOverrides`, `blockInserts`, `boundaries` |
| `automatic` | `serialLayer`, `amountLayer`, `serialPosition` | `inspectMode`, `metadataOverrides`, `boundaries`, `blockInserts` |
