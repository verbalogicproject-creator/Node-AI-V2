# Phase 1B.2B bounded 3D native-device gate — 2026-09-13

Status: **PASSED**

## Accepted scope

Node AI generates an offline Three.js 0.170.0 package only for an exact `node-ai-graph-view-v1` neighborhood. The service refuses 3D overview and cluster scopes, more than 160 nodes, more than 320 edges, or depth above two. HTML is capped at 350,000 bytes and the complete package at 1,100,000 bytes. Larger or aggregate work stays in 2D.

The accepted native artifact represented 120 nodes and 119 edges at depth two around `command:codex exec`. Its HTML was 139,448 bytes and its complete package 855,026 bytes. Renderer SHA-256 was `c58c0aac29ca693272c690f0ffd8d23a998d5b8ae95f2f30e5e69a68db8f126b`.

## Android correction and acceptance

The first Android run proved layout, orbit, zoom, touch controls, filtering, counts, and evidence behavior, but Lambert per-instance node colors rendered black. An unlit material plus explicit sRGB output still rendered the instance-color attribute black. The accepted implementation removes that device-sensitive path: it creates one fixed `MeshBasicMaterial` instance batch per node type and separate fixed-color selection and neighbor overlays. This keeps semantic colors visible while retaining bounded draw calls and deterministic geometry.

The owner reopened the new asset path through the loopback server in native Android Chrome and accepted the corrected graph as “good job” on 2026-09-13. This is the manual visual and interaction gate.

## Automated evidence

```sh
.venv/bin/node-ai --db /root/reasoning-graph/kgs/codex.db codex visualize "codex exec" \
  --mode 3d --scope neighborhood --depth 2 \
  --visual-limit 120 --edge-limit 240 \
  --output /tmp/codex-exec-3d.html --json

NODE_AI_PLAYWRIGHT_CORE=/root/.cache/ms-playwright-go/1.57.0/package \
NODE_AI_CHROMIUM=/root/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux-arm64/chrome-headless-shell \
node tools/graph_visualization_3d_browser_check.js \
  http://127.0.0.1:8765/codex-exec-3d.html /tmp/node-ai-3d-browser-check
```

ARM64 headless Chromium could not sustain WebGL and therefore does not prove GPU rendering. It did prove explicit desktop/mobile WebGL fallback, all 120 fallback records, reduced-motion state, context-loss behavior where available, and the no-JavaScript alternative. Native Android Chrome is the rendering authority. Focused tests also prove deterministic output, local-only assets, package ceilings, exact scope, and refusal errors.

Final automated results: `140 passed, 2 skipped, and 52 subtests passed in 108.61 seconds; final 3D fallback/accessibility and 2D desktop/mobile/no-JavaScript browser contracts passed; the 1,143,240-byte wheel contains every pinned 3D asset and license (SHA-256 5c47e0e9ec3a338a414d503401f91b957743ba8c7368ed50bd61f360aa8dc87e)`.

## Proof limits

The coordinates are deterministic spherical hop shells for display. They do not encode semantic distance or truth. This gate does not qualify whole-graph 3D, sustained thermal performance, other databases, or larger limits. Any renderer dependency, spatial contract, color transport, or limit change reopens this gate.
