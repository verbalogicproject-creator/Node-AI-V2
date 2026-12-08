import * as THREE from "./three-0.170.0.module.min.js";

const boot = () => {
const dataElement = document.getElementById("node-ai-graph-data");
const contractElement = document.getElementById("node-ai-spatial-contract");
const root = document.getElementById("graph");
const fallback = document.getElementById("fallback");
const count = document.getElementById("match-count");
const empty = document.getElementById("empty");

const showFallback = (reason, message) => {
  document.body.classList.remove("renderer-ready", "list-mode");
  fallback.dataset.reason = reason;
  count.textContent = message;
};

if (!dataElement || !contractElement || !root || !fallback || !count || !empty) {
  throw new Error("bounded 3D graph shell is incomplete");
}

const view = JSON.parse(dataElement.textContent || "{}");
const spatial = JSON.parse(contractElement.textContent || "{}");
const limits = spatial.projection || {};
if (view.schema_version !== "node-ai-graph-view-v1" || view.scope?.kind !== "neighborhood") {
  showFallback("invalid-projection", "3D requires a valid bounded neighborhood; use the record list.");
  return;
}
if (view.nodes.length > limits.max_nodes || view.edges.length > limits.max_edges || view.scope.depth > limits.max_depth) {
  showFallback("limit-exceeded", "Projection exceeds the 3D device budget; generate a smaller neighborhood or use 2D.");
  return;
}

const fixedColors = {
  command: "#63d5b0", option: "#92c7ed", argument: "#f3c979",
  feature: "#c3a6ff", source: "#f29a92", chunk: "#7fb7a7",
  section: "#82aaff", workflow: "#ffb86c", capability: "#50fa7b",
  cluster: "#63d5b0",
};
const colorFor = (value) => {
  if (fixedColors[value]) return fixedColors[value];
  let hash = 2166136261;
  for (const char of String(value)) {
    hash ^= char.charCodeAt(0);
    hash = Math.imul(hash, 16777619);
  }
  return `hsl(${Math.abs(hash) % 360} 58% 62%)`;
};
const nodeById = new Map(view.nodes.map((node, index) => [node.id, { node, index }]));
const incident = new Map(view.nodes.map((node) => [node.id, []]));
for (const edge of view.edges) {
  if (incident.has(edge.source)) incident.get(edge.source).push(edge);
  if (incident.has(edge.target)) incident.get(edge.target).push(edge);
}

const metrics = {
  schema_version: "node-ai-graph-3d-runtime-v1",
  engine: `three.js ${spatial.renderer?.version || "unknown"}`,
  rendering: "on-demand",
  renders: 0,
  last_render_ms: null,
  quality: "full",
  pixel_ratio: null,
  visible_nodes: view.nodes.length,
  visible_edges: view.edges.length,
  context_lost: false,
  reduced_motion: matchMedia("(prefers-reduced-motion: reduce)").matches,
};
globalThis.__NODE_AI_3D_METRICS__ = metrics;
document.body.dataset.motion = metrics.reduced_motion ? "reduce" : "full";

let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
} catch (error) {
  showFallback("webgl-unavailable", "WebGL is unavailable; the complete bounded record list is shown.");
  return;
}
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.domElement.dataset.engine = "three";
renderer.domElement.setAttribute("aria-hidden", "true");
root.append(renderer.domElement);

const colors = spatial.colors || {};
const scene = new THREE.Scene();
scene.background = new THREE.Color(colors.background || "#071016");
const cameraConfig = spatial.camera;
const camera = new THREE.PerspectiveCamera(cameraConfig.fov, 1, cameraConfig.near, cameraConfig.far);
const ambient = new THREE.AmbientLight(0xffffff, spatial.lighting.ambient_intensity);
const key = new THREE.DirectionalLight(0xffffff, spatial.lighting.key_intensity);
key.position.fromArray(spatial.lighting.key_position);
scene.add(ambient, key);

const degrees = view.nodes.map((node) => Number(node.metrics?.degree || 0));
const maxDegree = Math.max(1, ...degrees);
const radiusFor = (node) => {
  const low = spatial.scale.node_radius_min;
  const high = spatial.scale.node_radius_max;
  return low + (high - low) * Math.log1p(Number(node.metrics?.degree || 0)) / Math.log1p(maxDegree);
};
const positions = view.nodes.map((node) => new THREE.Vector3(
  Number(node.position?.x || 0), Number(node.position?.y || 0), Number(node.position?.z || 0),
));
const visibleIds = new Set(view.nodes.map((node) => node.id));
let selectedId = null;

const nodeGeometry = new THREE.SphereGeometry(1, 12, 8);
const indicesByType = new Map();
for (let index = 0; index < view.nodes.length; index += 1) {
  const type = view.nodes[index].type;
  if (!indicesByType.has(type)) indicesByType.set(type, []);
  indicesByType.get(type).push(index);
}
const nodeMaterials = [];
const nodeMeshes = [];
for (const [type, nodeIndices] of indicesByType) {
  const material = new THREE.MeshBasicMaterial({ color: colorFor(type), toneMapped: false });
  const mesh = new THREE.InstancedMesh(nodeGeometry, material, nodeIndices.length);
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  mesh.name = `bounded-graph-nodes-${type}`;
  mesh.userData.nodeIndices = nodeIndices;
  nodeMaterials.push(material);
  nodeMeshes.push(mesh);
  scene.add(mesh);
}
metrics.node_color_transport = "fixed-material-batches";
metrics.node_draw_batches = nodeMeshes.length + 2;
const selectedMaterial = new THREE.MeshBasicMaterial({ color: "#ffffff", toneMapped: false });
const neighborMaterial = new THREE.MeshBasicMaterial({ color: "#f3c979", toneMapped: false });
const selectedMesh = new THREE.InstancedMesh(nodeGeometry, selectedMaterial, 1);
const neighborMesh = new THREE.InstancedMesh(nodeGeometry, neighborMaterial, view.nodes.length);
selectedMesh.name = "bounded-graph-selected-node";
neighborMesh.name = "bounded-graph-neighbor-nodes";
selectedMesh.count = 0;
neighborMesh.count = 0;
scene.add(selectedMesh, neighborMesh);

const matrix = new THREE.Matrix4();
const rotation = new THREE.Quaternion();
const scale = new THREE.Vector3();
const updateNodeMatrices = () => {
  for (const mesh of nodeMeshes) {
    for (let localIndex = 0; localIndex < mesh.userData.nodeIndices.length; localIndex += 1) {
      const index = mesh.userData.nodeIndices[localIndex];
      const node = view.nodes[index];
      scale.setScalar(visibleIds.has(node.id) ? radiusFor(node) : 0);
      matrix.compose(positions[index], rotation, scale);
      mesh.setMatrixAt(localIndex, matrix);
    }
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }
};
const updateSelectionOverlays = () => {
  const neighbors = new Set();
  if (selectedId) {
    for (const edge of incident.get(selectedId) || []) {
      neighbors.add(edge.source === selectedId ? edge.target : edge.source);
    }
  }
  selectedMesh.count = 0;
  if (selectedId && visibleIds.has(selectedId)) {
    const selected = nodeById.get(selectedId);
    scale.setScalar(radiusFor(selected.node) * 1.28);
    matrix.compose(positions[selected.index], rotation, scale);
    selectedMesh.setMatrixAt(0, matrix);
    selectedMesh.count = 1;
  }
  let neighborCount = 0;
  for (const id of neighbors) {
    if (!visibleIds.has(id)) continue;
    const neighbor = nodeById.get(id);
    if (!neighbor) continue;
    scale.setScalar(radiusFor(neighbor.node) * 1.16);
    matrix.compose(positions[neighbor.index], rotation, scale);
    neighborMesh.setMatrixAt(neighborCount, matrix);
    neighborCount += 1;
  }
  neighborMesh.count = neighborCount;
  selectedMesh.instanceMatrix.needsUpdate = true;
  neighborMesh.instanceMatrix.needsUpdate = true;
  if (selectedMesh.count) selectedMesh.computeBoundingSphere();
  if (neighborMesh.count) neighborMesh.computeBoundingSphere();
};
updateNodeMatrices();
updateSelectionOverlays();

let edgeLines = null;
const edgeMaterial = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.72 });
const rebuildEdges = () => {
  if (edgeLines) {
    scene.remove(edgeLines);
    edgeLines.geometry.dispose();
  }
  const points = [];
  const lineColors = [];
  let visibleEdgeCount = 0;
  for (const edge of view.edges) {
    if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) continue;
    const source = nodeById.get(edge.source);
    const target = nodeById.get(edge.target);
    if (!source || !target) continue;
    points.push(...positions[source.index].toArray(), ...positions[target.index].toArray());
    const active = !selectedId || edge.source === selectedId || edge.target === selectedId;
    const edgeColor = new THREE.Color(active && selectedId ? "#63d5b0" : "#5d7480").multiplyScalar(active ? 1 : 0.18);
    lineColors.push(...edgeColor.toArray(), ...edgeColor.toArray());
    visibleEdgeCount += 1;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(lineColors, 3));
  edgeLines = new THREE.LineSegments(geometry, edgeMaterial);
  edgeLines.name = "bounded-graph-edges";
  scene.add(edgeLines);
  metrics.visible_edges = visibleEdgeCount;
};
rebuildEdges();

const target = new THREE.Vector3(...cameraConfig.target);
let yaw = 0;
let pitch = Math.atan2(cameraConfig.position[1], cameraConfig.position[2]);
let radius = new THREE.Vector3(...cameraConfig.position).distanceTo(target);
const clampRadius = (value) => Math.max(cameraConfig.min_radius, Math.min(cameraConfig.max_radius, value));
const clampPitch = (value) => Math.max(-1.35, Math.min(1.35, value));
const updateCamera = () => {
  const horizontal = Math.cos(pitch) * radius;
  camera.position.set(
    target.x + Math.sin(yaw) * horizontal,
    target.y + Math.sin(pitch) * radius,
    target.z + Math.cos(yaw) * horizontal,
  );
  camera.lookAt(target);
};

let pendingRender = false;
let slowFrames = 0;
let pixelRatio = Math.min(window.devicePixelRatio || 1, spatial.quality.dpr_max);
const resize = () => {
  const width = Math.max(1, root.clientWidth);
  const height = Math.max(1, root.clientHeight);
  renderer.setPixelRatio(pixelRatio);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  metrics.pixel_ratio = pixelRatio;
};
const renderNow = () => {
  pendingRender = false;
  if (document.hidden || document.body.classList.contains("list-mode")) return;
  const start = performance.now();
  renderer.render(scene, camera);
  const elapsed = performance.now() - start;
  metrics.renders += 1;
  metrics.last_render_ms = Math.round(elapsed * 1000) / 1000;
  if (elapsed > spatial.quality.slow_frame_ms) slowFrames += 1;
  else slowFrames = Math.max(0, slowFrames - 1);
  if (slowFrames >= spatial.quality.downgrade_after_slow_frames && pixelRatio > spatial.quality.dpr_min) {
    pixelRatio = Math.max(spatial.quality.dpr_min, pixelRatio * 0.75);
    metrics.quality = "reduced";
    slowFrames = 0;
    resize();
    requestRender();
  }
};
function requestRender() {
  if (!pendingRender) {
    pendingRender = true;
    requestAnimationFrame(renderNow);
  }
}
const resetView = () => {
  target.set(0, 0, 0);
  yaw = 0;
  pitch = Math.atan2(cameraConfig.position[1], cameraConfig.position[2]);
  const extent = Math.max(1, ...positions.map((position) => position.length()));
  radius = clampRadius(Math.max(new THREE.Vector3(...cameraConfig.position).length(), extent * 1.75 + 140));
  updateCamera();
  requestRender();
};
resize();
resetView();

const escapeText = (value) => String(value ?? "");
const sheet = document.getElementById("sheet");
const detailTitle = document.getElementById("detail-title");
const detailBody = document.getElementById("detail-body");
const field = (label, value) => {
  if (value === undefined || value === null || value === "") return null;
  const wrapper = document.createElement("div");
  wrapper.className = "field";
  const heading = document.createElement("b");
  heading.textContent = label;
  const body = document.createElement(label === "ID" || label === "Source" ? "code" : "p");
  body.textContent = escapeText(value);
  wrapper.append(heading, body);
  return wrapper;
};
const closeDetails = () => {
  sheet.classList.remove("open");
  sheet.setAttribute("aria-hidden", "true");
};
const clearSelection = () => {
  selectedId = null;
  updateSelectionOverlays();
  rebuildEdges();
  closeDetails();
  requestRender();
};
const selectNode = (nodeId) => {
  const entry = nodeById.get(nodeId);
  if (!entry || !visibleIds.has(nodeId)) return;
  selectedId = nodeId;
  updateSelectionOverlays();
  rebuildEdges();
  target.copy(positions[entry.index]);
  radius = clampRadius(Math.min(radius, 360));
  updateCamera();
  const node = entry.node;
  const citation = node.citation || {};
  const lineRange = citation.line_start ? `${citation.line_start}-${citation.line_end || citation.line_start}` : "";
  detailTitle.textContent = node.name;
  detailBody.replaceChildren(...[
    field("Type", node.type), field("ID", node.id), field("Description", node.description),
    field("Group", node.group), field("Degree", node.metrics?.degree), field("Distance", node.metrics?.distance),
    field("Source", citation.source_id), field("Source lines", lineRange),
    field("Visible relationships", (incident.get(node.id) || []).filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)).length),
  ].filter(Boolean));
  sheet.classList.add("open");
  sheet.setAttribute("aria-hidden", "false");
  document.getElementById("node-picker").value = nodeId;
  requestRender();
};

const typeFilter = document.getElementById("type-filter");
const groupFilter = document.getElementById("group-filter");
const nodePicker = document.getElementById("node-picker");
const search = document.getElementById("search");
const addFacetOptions = (select, values) => {
  for (const [value, amount] of Object.entries(values)) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = `${value} · ${amount}`;
    select.append(option);
  }
};
addFacetOptions(typeFilter, view.facets.node_types);
addFacetOptions(groupFilter, view.facets.groups);
for (const node of view.nodes) {
  const option = document.createElement("option");
  option.value = node.id;
  option.textContent = `${node.name} · ${node.type}`;
  nodePicker.append(option);
}
const legend = document.getElementById("legend");
for (const [type, amount] of Object.entries(view.facets.node_types)) {
  const item = document.createElement("div");
  const swatch = document.createElement("span");
  swatch.className = "swatch";
  swatch.style.background = colorFor(type);
  swatch.style.color = colorFor(type);
  const text = document.createElement("span");
  text.textContent = `${type} · ${amount}`;
  item.append(swatch, text);
  legend.append(item);
}

const applyFilters = () => {
  const query = search.value.trim().toLowerCase();
  const type = typeFilter.value;
  const group = groupFilter.value;
  visibleIds.clear();
  for (const node of view.nodes) {
    const haystack = `${node.name}\n${node.id}\n${node.description || ""}\n${node.group || ""}`.toLowerCase();
    if ((!query || haystack.includes(query)) && (!type || node.type === type) && (!group || node.group === group)) {
      visibleIds.add(node.id);
    }
  }
  metrics.visible_nodes = visibleIds.size;
  updateNodeMatrices();
  if (selectedId && !visibleIds.has(selectedId)) selectedId = null;
  updateSelectionOverlays();
  rebuildEdges();
  count.textContent = `${visibleIds.size} of ${view.nodes.length} projected nodes · ${metrics.visible_edges} visible edges · ${metrics.quality} quality`;
  empty.style.display = visibleIds.size ? "none" : "grid";
  requestRender();
};
let filterTimer;
search.addEventListener("input", () => {
  clearTimeout(filterTimer);
  filterTimer = setTimeout(applyFilters, 100);
});
search.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  const query = search.value.trim().toLowerCase();
  const first = view.nodes.find((node) => visibleIds.has(node.id) && `${node.name}\n${node.id}`.toLowerCase().includes(query));
  if (first) selectNode(first.id);
});
typeFilter.addEventListener("change", applyFilters);
groupFilter.addEventListener("change", applyFilters);
nodePicker.addEventListener("change", () => { if (nodePicker.value) selectNode(nodePicker.value); });

const raycaster = new THREE.Raycaster();
const pointerNdc = new THREE.Vector2();
const pick = (clientX, clientY) => {
  const rect = renderer.domElement.getBoundingClientRect();
  pointerNdc.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
  raycaster.setFromCamera(pointerNdc, camera);
  const hit = raycaster.intersectObjects(nodeMeshes, false).find((item) => item.instanceId !== undefined);
  const nodeIndex = hit ? hit.object.userData.nodeIndices[hit.instanceId] : undefined;
  if (nodeIndex !== undefined && visibleIds.has(view.nodes[nodeIndex].id)) selectNode(view.nodes[nodeIndex].id);
  else clearSelection();
};

const controller = new AbortController();
const listen = (targetElement, type, handler, options = {}) => targetElement.addEventListener(type, handler, { ...options, signal: controller.signal });
const pointers = new Map();
let gestureMoved = false;
let pinchDistance = 0;
let pinchMidpoint = null;
const distanceBetween = (values) => Math.hypot(values[0].x - values[1].x, values[0].y - values[1].y);
const midpoint = (values) => ({ x: (values[0].x + values[1].x) / 2, y: (values[0].y + values[1].y) / 2 });
listen(renderer.domElement, "pointerdown", (event) => {
  renderer.domElement.setPointerCapture(event.pointerId);
  pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  gestureMoved = false;
  if (pointers.size === 2) {
    const values = [...pointers.values()];
    pinchDistance = distanceBetween(values);
    pinchMidpoint = midpoint(values);
  }
  root.focus({ preventScroll: true });
});
listen(renderer.domElement, "pointermove", (event) => {
  const previous = pointers.get(event.pointerId);
  if (!previous) return;
  pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  if (pointers.size === 1) {
    const dx = event.clientX - previous.x;
    const dy = event.clientY - previous.y;
    if (Math.abs(dx) + Math.abs(dy) > 1) gestureMoved = true;
    yaw -= dx * 0.007;
    pitch = clampPitch(pitch + dy * 0.007);
  } else if (pointers.size >= 2) {
    const values = [...pointers.values()].slice(0, 2);
    const nextDistance = distanceBetween(values);
    const nextMidpoint = midpoint(values);
    if (pinchDistance > 0) radius = clampRadius(radius * pinchDistance / Math.max(1, nextDistance));
    if (pinchMidpoint) {
      const panScale = radius / Math.max(480, root.clientHeight);
      const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
      const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
      target.addScaledVector(right, -(nextMidpoint.x - pinchMidpoint.x) * panScale);
      target.addScaledVector(up, (nextMidpoint.y - pinchMidpoint.y) * panScale);
    }
    pinchDistance = nextDistance;
    pinchMidpoint = nextMidpoint;
    gestureMoved = true;
  }
  updateCamera();
  requestRender();
});
const finishPointer = (event) => {
  const shouldPick = pointers.size === 1 && !gestureMoved;
  pointers.delete(event.pointerId);
  if (shouldPick) pick(event.clientX, event.clientY);
  if (pointers.size < 2) {
    pinchDistance = 0;
    pinchMidpoint = null;
  }
};
listen(renderer.domElement, "pointerup", finishPointer);
listen(renderer.domElement, "pointercancel", finishPointer);
listen(renderer.domElement, "wheel", (event) => {
  event.preventDefault();
  radius = clampRadius(radius * (event.deltaY > 0 ? 1.12 : 0.89));
  updateCamera();
  requestRender();
}, { passive: false });
listen(root, "keydown", (event) => {
  const keys = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "+", "=", "-", "_", "r", "R", "Escape"];
  if (!keys.includes(event.key)) return;
  event.preventDefault();
  if (event.key === "ArrowLeft") yaw += 0.12;
  if (event.key === "ArrowRight") yaw -= 0.12;
  if (event.key === "ArrowUp") pitch = clampPitch(pitch + 0.1);
  if (event.key === "ArrowDown") pitch = clampPitch(pitch - 0.1);
  if (event.key === "+" || event.key === "=") radius = clampRadius(radius * 0.82);
  if (event.key === "-" || event.key === "_") radius = clampRadius(radius * 1.22);
  if (event.key === "r" || event.key === "R") resetView();
  if (event.key === "Escape") clearSelection();
  updateCamera();
  requestRender();
});
listen(document.getElementById("zoom-in"), "click", () => { radius = clampRadius(radius * 0.82); updateCamera(); requestRender(); });
listen(document.getElementById("zoom-out"), "click", () => { radius = clampRadius(radius * 1.22); updateCamera(); requestRender(); });
listen(document.getElementById("fit"), "click", resetView);
listen(document.getElementById("close"), "click", clearSelection);
listen(document.getElementById("list"), "click", (event) => {
  const active = document.body.classList.toggle("list-mode");
  event.currentTarget.setAttribute("aria-pressed", String(active));
  fallback.dataset.reason = active ? "operator-list" : "renderer-ready";
  if (!active) requestRender();
});
listen(document, "visibilitychange", () => { if (!document.hidden) requestRender(); });
listen(renderer.domElement, "webglcontextlost", (event) => {
  event.preventDefault();
  metrics.context_lost = true;
  showFallback("webgl-context-lost", "WebGL context was lost; the complete bounded record list is shown.");
});

const resizeObserver = new ResizeObserver(() => { resize(); requestRender(); });
resizeObserver.observe(root);
const dispose = () => {
  controller.abort();
  resizeObserver.disconnect();
  if (edgeLines) edgeLines.geometry.dispose();
  edgeMaterial.dispose();
  nodeGeometry.dispose();
  for (const material of nodeMaterials) material.dispose();
  selectedMaterial.dispose();
  neighborMaterial.dispose();
  renderer.dispose();
};
listen(window, "pagehide", dispose, { once: true });

applyFilters();
document.body.classList.add("renderer-ready");
fallback.dataset.reason = "renderer-ready";
requestRender();

};

boot();
