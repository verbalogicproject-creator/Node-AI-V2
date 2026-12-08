# Phase 1B.2A — interactive 2D graph explorer candidate

Phase 1B.2A replaces the first fixed SVG proof with a renderer-neutral, deterministic graph-view contract and an offline interactive 2D browser package. It is implemented, automatically qualified, and accepted in native Android Chrome Gate V1. The staged-index guard passed and source checkpoint `67715e2` was created; bounded 3D still requires fresh approval.

## Implemented boundaries

- `node_ai/graph_view.py` owns graph selection, aggregation, deterministic coordinates, facets, citations, counts, and proof limits.
- `node_ai/graph_visualization.py` writes `node-ai-graph-visualization-v2` HTML, a static no-JavaScript fallback, the responsive evidence shell, and a sibling local asset directory.
- `node_ai/assets/graph-explorer-v1.js` consumes only `node-ai-graph-view-v1` and supplies canvas rendering, search, combined filters, selection, evidence inspection, zoom, fit, resize, and touch interaction.
- `node_ai/assets/g6-5.1.1.min.js` is a pinned local AntV G6 runtime; its MIT license is included under `node_ai/assets/licenses/`.
- `node-ai codex visualize` exposes node/edge limits, overview/cluster/neighborhood scope, center, traversal depth, semantic/radial layout, output, and structured JSON receipts.

The renderer does not open SQLite, choose evidence, infer relationships, or change graph truth. The projector does not depend on G6 or browser APIs. This separation lets later Codex, Node AI, workflow, Mermaid, and bounded 3D adapters share the same evidence contract.

## Scale behavior

- `overview` ranks records by degree with deterministic tie breaks and renders only edges induced by selected records.
- `clusters` represents node types as aggregate nodes and ranks typed aggregate relationship groups.
- `neighborhood` resolves an exact ID, name, or alias and performs bounded breadth-first expansion to depth one through three.
- Nodes cap at 5,000 and edges at 20,000. Responses distinguish total, represented, included, eligible, and omitted data.
- Whole-database 3D stays refused. The owner-reported 43 MB artifact remains evidence that unrestricted payloads are not viable on the target phone.

## Automated evidence

A 250-node overview from `/tmp/codex-a.db` produced 209 induced edges. Its HTML was 225,722 bytes and the complete offline package was 1,619,717 bytes. Playwright Core 1.57.0 drove cached ARM64 Chromium revision 1243 at desktop 1440×900 and mobile/touch 390×844.

Both viewports rendered a canvas with no console, page, or failed-request errors and no document overflow. Search reduced an exact ID to one node; Enter focused it and opened the appropriate desktop panel/mobile bottom sheet. Combined filters, empty-state behavior, zoom, fit, close, responsive resize, 44×44 controls, evidence fields, and the JavaScript-disabled fallback were exercised. Automated screenshots were visually inspected. These checks do not replace native Android Chrome.

The focused Phase 1B database/visualization suite passes `5/5`. The complete suite result is recorded in the full testing report after canonical integration.

## Donor dispositions

- KG Factory: adopted G6 scale, labels-on-demand, resize/fit, selection, and mobile drawer concepts; rejected its project-specific API/state coupling.
- Hybrid Graph Memory: adopted degree sizing, type colors, neighborhood focus, and mobile details; rejected CDN fallback, random layout, unrestricted relations, and the quadratic force pass.
- Project Atlas: adopted canonical embedded data, proof limits, source visibility, static fallback, responsive containment, reduced motion, and explicit validation.
- Mermaid: retained for future small command-tree, schema, and workflow views; not selected for large topology.

## Manual Gate V1

Use the exact commands in `docs/codex-db/graph-explorer-gate-v1.md`. Acceptance requires usable pan, node drag, pinch zoom, controls, search, filters, evidence bottom sheet, portrait/landscape resize, offline local assets, and a Termux:API screenshot in real Android Chrome.

No database publication, 3D implementation, commit, push, release, or deployment is authorized by this candidate receipt.

## Native Android result

The owner accepted the canonical loopback-served artifact and supplied four hash-recorded screenshots. They show the unfiltered overview, node-type filters, node selection, the mobile evidence sheet, source provenance, and responsive containment. See `docs/codex-db/graph-explorer-gate-v1.md` for the exact receipt and proof limits.

The final Android feedback led to one bounded refinement: brighter full-opacity nodes, light outlines, larger degree-scaled sizes, and halos only at 500 nodes or fewer. The automated browser checks passed again, and the owner accepted the cache-busted canonical view.
