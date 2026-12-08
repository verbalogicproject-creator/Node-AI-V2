# Codex graph explorer Gate V1

Status: passed — automated candidate and native Android Chrome accepted 2026-09-12.

## Candidate identity

- Database at Gate V1: `/tmp/codex-a.db` (historical manual-test candidate; later durable publication and Phase 1B.3B replacement are recorded in the user manual and phase handoffs)
- Contract: `node-ai-graph-view-v1`
- HTML contract: `node-ai-graph-visualization-v2`
- Renderer: locally bundled AntV G6 5.1.1, MIT
- Automated artifact: `/tmp/node-ai-graph-test/codex-overview.html`
- Reproducible checker: `tools/graph_visualization_browser_check.js`
- Automated payload: 250 nodes, 209 induced edges
- HTML bytes: 225,722
- Complete package bytes: 1,619,717
- Network dependency: none

## Automated Chromium receipt

Playwright Core 1.57.0 used the cached ARM64 Chromium headless shell revision 1243.

| View | Result |
|---|---|
| Desktop 1440×900 | Rendered; no page, console, or failed-request errors; 1440×900 body; canvas present. |
| Mobile 390×844 with touch | Rendered; no page, console, or failed-request errors; 390×844 body; canvas present. |
| Controls | Zoom in, zoom out, fit, and close measured 44×44 CSS pixels. |
| Search | Exact projected ID reduced 250 nodes to one and opened the correct record. |
| Empty state | An unmatched query displayed the explicit empty state. |
| Inspector | Desktop side panel and mobile bottom sheet opened with type, ID, description, degree, source, lines, and visible relationship count. |
| Static fallback | JavaScript-disabled context exposed the bounded record list. |
| Responsive containment | No horizontal or vertical document overflow in either viewport. |

Screenshots were captured for both automated viewports. They qualify the headless browser path only.

Re-run the automated browser check while the returned loopback server is active:

```sh
NODE_AI_PLAYWRIGHT_CORE=/root/.cache/ms-playwright-go/1.57.0/package \
NODE_AI_CHROMIUM=/root/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux-arm64/chrome-headless-shell \
node tools/graph_visualization_browser_check.js \
  http://127.0.0.1:8765/codex-overview.html \
  /tmp/node-ai-graph-browser-check
```

The paths identify the locally discovered cache used for this receipt; discover current cached paths after tool updates rather than downloading a browser during routine qualification.

## Native Android Chrome gate

Generate a candidate from canonical Node AI. Start the returned loopback command in the Ubuntu PRoot shell that owns the artifact, then open its URL in Android Chrome from native Termux:

```sh
termux-open-url http://127.0.0.1:8765/codex-overview.html
termux-screenshot -f /storage/emulated/0/Download/node-ai-codex-graph-v1.png
```

Run the screenshot command only after arranging an accepted graph state. If the native command name differs in the installed Termux:API version, use its local `--help`; the browser observation, screenshot path, and command result belong in the gate receipt.

Accept only if:

1. the overview appears without an external network connection;
2. one-finger canvas pan, node drag, and pinch zoom are usable;
3. zoom and fit buttons respond;
4. node tap opens the bottom sheet and highlights its visible neighborhood;
5. search and both filters remain reachable with the keyboard open;
6. the bottom sheet scrolls and closes without trapping the canvas;
7. portrait and landscape resize without clipping or stale canvas dimensions;
8. text, controls, and safe-area spacing are readable;
9. a Termux:API screenshot records the accepted state.

Gate V1 does not qualify bounded 3D, every Android browser, every graph density, or semantic meaning of layout distance.

## Owner acceptance receipt

The owner accepted Gate V1 after testing the loopback-served canonical artifact in Android Chrome and supplied four screenshots under `/storage/emulated/0/Download/screenshots/node-ai/visualize/`:

| Screenshot | SHA-256 | Observed evidence |
|---|---|---|
| `Screenshot_20260912_230748.jpg` | `3e8654bf437206179bad9049e4c026ecb5666cc922972c8089bb3d54ae8065c7` | Documentation-section filter, selected evidence sheet, readable description, and bounded footer. |
| `Screenshot_20260912_230811.jpg` | `ad7941719b95ef35f81b3e7359b2ae41ac5bd8664244d9c223c2b792606e4a47` | A second documentation record with updated visible count and scrollable evidence. |
| `Screenshot_20260912_230854.jpg` | `12cb0584b4a79ddaeedcb976b9b7114bbadd2c8917eedc579bfa1bc39b4d9f44` | Command filter, selected `codex queue`, provenance, source lines, degree, and visible-edge count. |
| `Screenshot_20260912_230914.jpg` | `580a30e21897244f904f0b7b8af6a17bc28f14cae5d46fe8bdbbf436595c017f` | Unfiltered 250-node/209-edge mobile overview within the viewport. |

The screenshots establish real Android Chrome rendering, filtering, selection, evidence presentation, responsive containment, and usable controls. They do not measure sustained frame rate, qualify landscape independently, authorize database publication, or qualify bounded 3D.

## Brightness refinement

The first accepted interaction run exposed one visual issue: nodes looked faded after fitting 250 records to the phone viewport. The final renderer increases the degree-scaled size range, uses full-opacity fills and a light outline, and adds a five-pixel type-colored halo only when a projection contains at most 500 nodes. The halo cutoff preserves the larger-view performance boundary. Focused tests and the complete automated desktop/mobile/no-JavaScript browser check passed again. The owner opened the cache-busted canonical artifact in Android Chrome and confirmed the revised brightness as “perfect.”

Source checkpoint: `67715e2 feat(node-ai): add interactive Codex graph explorer`.
