(() => {
  "use strict";

  const dataElement = document.getElementById("node-ai-graph-data");
  const root = document.getElementById("graph");
  const empty = document.getElementById("empty");
  const count = document.getElementById("match-count");
  if (!dataElement || !root || !globalThis.G6) {
    if (count) count.textContent = "Renderer unavailable; use the static fallback or verify local assets.";
    return;
  }

  const view = JSON.parse(dataElement.textContent || "{}");
  const nodeById = new Map(view.nodes.map((node) => [node.id, node]));
  const incident = new Map(view.nodes.map((node) => [node.id, []]));
  for (const edge of view.edges) {
    if (incident.has(edge.source)) incident.get(edge.source).push(edge);
    if (incident.has(edge.target)) incident.get(edge.target).push(edge);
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
    const hue = Math.abs(hash) % 360;
    return `hsl(${hue} 58% 62%)`;
  };
  const escapeText = (value) => String(value ?? "");
  const degreeValues = view.nodes.map((node) => Number(node.metrics?.degree || 0));
  const maxDegree = Math.max(1, ...degreeValues);

  const graphNodes = view.nodes.map((node) => {
    const degree = Number(node.metrics?.degree || 0);
    const size = Math.round(18 + 20 * Math.log1p(degree) / Math.log1p(maxDegree));
    const color = colorFor(node.type);
    return {
      id: node.id,
      data: node,
      x: Number(node.position?.x || 0),
      y: Number(node.position?.y || 0),
      style: {
        x: Number(node.position?.x || 0),
        y: Number(node.position?.y || 0),
        size,
        fill: color,
        fillOpacity: 1,
        stroke: "#d8fff3",
        strokeOpacity: 0.96,
        lineWidth: 1.25,
        shadowColor: color,
        shadowBlur: view.nodes.length <= 500 ? 5 : 0,
        labelText: node.name,
        labelFill: "#eff8f5",
        labelFontSize: 11,
        labelPlacement: "bottom",
        labelBackground: true,
        labelBackgroundFill: "rgba(7,16,22,.88)",
        labelBackgroundRadius: 4,
        labelPadding: [2, 5],
        labelOpacity: view.nodes.length <= 80 ? 1 : 0,
        cursor: "pointer",
      },
    };
  });
  const graphEdges = view.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    data: edge,
    style: {
      stroke: "#5d7480",
      strokeOpacity: 0.28,
      lineWidth: Math.min(5, 0.6 + Math.log1p(Number(edge.count || 1)) * 0.55),
      cursor: "pointer",
    },
  }));

  const graph = new G6.Graph({
    container: root,
    width: Math.max(1, root.clientWidth),
    height: Math.max(1, root.clientHeight),
    autoFit: "view",
    zoomRange: [0.08, 8],
    data: { nodes: graphNodes, edges: graphEdges },
    node: {
      type: "circle",
      state: {
        selected: { stroke: "#ffffff", lineWidth: 3, labelOpacity: 1, shadowColor: "#63d5b0", shadowBlur: 16 },
        neighbor: { stroke: "#f3c979", lineWidth: 2, labelOpacity: 1 },
        dim: { opacity: 0.16, labelOpacity: 0 },
      },
    },
    edge: {
      type: "line",
      state: {
        selected: { stroke: "#63d5b0", strokeOpacity: 0.95, lineWidth: 2 },
        dim: { strokeOpacity: 0.05 },
      },
    },
    behaviors: [
      "drag-canvas",
      "zoom-canvas",
      "drag-element",
      "click-select",
      { type: "hover-activate", state: "neighbor" },
    ],
  });

  const sheet = document.getElementById("sheet");
  const detailTitle = document.getElementById("detail-title");
  const detailBody = document.getElementById("detail-body");
  let selectedId = null;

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
  const openDetails = (title, fields) => {
    detailTitle.textContent = title;
    detailBody.replaceChildren(...fields.filter(Boolean));
    sheet.classList.add("open");
    sheet.setAttribute("aria-hidden", "false");
  };
  const clearSelection = async () => {
    selectedId = null;
    const states = {};
    for (const node of view.nodes) states[node.id] = [];
    for (const edge of view.edges) states[edge.id] = [];
    await graph.setElementState(states, false);
    sheet.classList.remove("open");
    sheet.setAttribute("aria-hidden", "true");
  };
  const selectNode = async (nodeId) => {
    const node = nodeById.get(nodeId);
    if (!node) return;
    selectedId = nodeId;
    const related = incident.get(nodeId) || [];
    const neighbors = new Set();
    for (const edge of related) neighbors.add(edge.source === nodeId ? edge.target : edge.source);
    const states = {};
    for (const candidate of view.nodes) {
      states[candidate.id] = candidate.id === nodeId ? ["selected"] : neighbors.has(candidate.id) ? ["neighbor"] : ["dim"];
    }
    for (const edge of view.edges) states[edge.id] = related.includes(edge) ? ["selected"] : ["dim"];
    await graph.setElementState(states, false);
    const citation = node.citation || {};
    const lineRange = citation.line_start ? `${citation.line_start}-${citation.line_end || citation.line_start}` : "";
    openDetails(node.name, [
      field("Type", node.type), field("ID", node.id), field("Description", node.description),
      field("Group", node.group), field("Degree", node.metrics?.degree), field("Distance", node.metrics?.distance),
      field("Members", node.metrics?.members), field("Source", citation.source_id), field("Source lines", lineRange),
      field("Visible relationships", related.length),
    ]);
  };
  const selectEdge = (edgeId) => {
    const edge = view.edges.find((candidate) => candidate.id === edgeId);
    if (!edge) return;
    openDetails(edge.type, [
      field("ID", edge.id), field("From", edge.source), field("To", edge.target),
      field("Weight", edge.weight), field("Aggregated relationships", edge.count), field("Source", edge.source_id),
    ]);
  };

  graph.on("node:click", (event) => selectNode(String(event.target.id)));
  graph.on("edge:click", (event) => selectEdge(String(event.target.id)));
  graph.on("canvas:click", clearSelection);

  const typeFilter = document.getElementById("type-filter");
  const groupFilter = document.getElementById("group-filter");
  const search = document.getElementById("search");
  const addOptions = (select, values) => {
    for (const [value, amount] of Object.entries(values)) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = `${value} · ${amount}`;
      select.append(option);
    }
  };
  addOptions(typeFilter, view.facets.node_types);
  addOptions(groupFilter, view.facets.groups);

  let filterTimer;
  const applyFilters = async () => {
    const query = search.value.trim().toLowerCase();
    const type = typeFilter.value;
    const group = groupFilter.value;
    const visible = new Set();
    for (const node of view.nodes) {
      const haystack = `${node.name}\n${node.id}\n${node.description || ""}\n${node.group || ""}`.toLowerCase();
      if ((!query || haystack.includes(query)) && (!type || node.type === type) && (!group || node.group === group)) visible.add(node.id);
    }
    const visibility = {};
    for (const node of view.nodes) visibility[node.id] = visible.has(node.id) ? "visible" : "hidden";
    for (const edge of view.edges) visibility[edge.id] = visible.has(edge.source) && visible.has(edge.target) ? "visible" : "hidden";
    await graph.setElementVisibility(visibility, false);
    const visibleEdges = view.edges.reduce((amount, edge) => amount + Number(visible.has(edge.source) && visible.has(edge.target)), 0);
    count.textContent = `${visible.size} of ${view.nodes.length} projected nodes · ${visibleEdges} visible edges`;
    empty.style.display = visible.size ? "none" : "grid";
    if (selectedId && !visible.has(selectedId)) await clearSelection();
  };
  const scheduleFilter = () => {
    clearTimeout(filterTimer);
    filterTimer = setTimeout(applyFilters, 100);
  };
  search.addEventListener("input", scheduleFilter);
  search.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const query = search.value.trim().toLowerCase();
    const first = view.nodes.find((node) => `${node.name}\n${node.id}`.toLowerCase().includes(query));
    if (first) {
      graph.focusElement(first.id, { duration: 250 });
      selectNode(first.id);
    }
  });
  typeFilter.addEventListener("change", applyFilters);
  groupFilter.addEventListener("change", applyFilters);
  document.getElementById("zoom-in").addEventListener("click", () => graph.zoomBy(1.25, { duration: 120 }));
  document.getElementById("zoom-out").addEventListener("click", () => graph.zoomBy(0.8, { duration: 120 }));
  document.getElementById("fit").addEventListener("click", () => graph.fitView({ padding: 32 }, { duration: 220 }));
  document.getElementById("close").addEventListener("click", clearSelection);

  const legend = document.getElementById("legend");
  for (const [type, amount] of Object.entries(view.facets.node_types)) {
    const item = document.createElement("div");
    const swatch = document.createElement("span");
    swatch.className = "swatch";
    swatch.style.background = colorFor(type);
    const label = document.createElement("span");
    label.textContent = `${type} · ${amount}`;
    item.append(swatch, label);
    legend.append(item);
  }

  const resize = () => {
    const width = Math.max(1, root.clientWidth);
    const height = Math.max(1, root.clientHeight);
    graph.setSize(width, height);
  };
  new ResizeObserver(resize).observe(root);

  graph.render().then(() => {
    count.textContent = `${view.nodes.length} projected nodes · ${view.edges.length} projected edges`;
    graph.fitView({ padding: 36 }, false);
  }).catch((error) => {
    count.textContent = `Graph renderer failed: ${error instanceof Error ? error.message : String(error)}`;
  });
})();
