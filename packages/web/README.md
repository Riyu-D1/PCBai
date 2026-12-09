# @pcbai/web

Local-first web app for PCBai: nine screens (Projects, Overview, Schematic,
Board, 3D, BOM & Parts, Order gate, Fab review, Journal) backed by the local
FastAPI server. No accounts, no cloud calls.

## Run

```sh
npm install
npm run dev        # http://localhost:5173, proxies /api to localhost:8000
npm test           # vitest unit tests
npm run test:e2e   # playwright smoke tests (needs: npx playwright install chromium)
```

## Viewer notes (honest status)

- **Schematic / Board** screens use [kicanvas](https://github.com/theaaronmartin/kicanvas),
  which is not published to npm. Drop the kicanvas browser build into
  `public/kicanvas/kicanvas.js` to enable rendering; until then the screens
  show a clearly-labelled unavailable state. Nothing is faked.
- **3D** uses three.js (installed) and renders only real data from the design
  graph: a board slab sized to actual placement extents plus one box per
  placed component. No footprints/geometry are invented — with no placements,
  the screen says so.
