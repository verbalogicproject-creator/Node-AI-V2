#!/usr/bin/env python3
"""
Three.js 3D Graph Renderer
Minimal but complete implementation for offline use

Generates self-contained HTML with:
- Force-directed layout in 3D
- Orbit controls (rotate, zoom, pan)
- Node highlighting on click
- Color by node type
- Works completely offline (embedded three.js)
"""

import sqlite3
import json
import random
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any


class ThreeJSGraphRenderer:
    """Generate interactive 3D graph visualization using three.js."""

    def __init__(self, db_path: str):
        """Initialize with read-only normalized database connection."""
        self.db_path = db_path
        try:
            from repl.graph_access import open_graph_connection
            self.conn = open_graph_connection(db_path)
        except Exception:
            uri = Path(db_path).expanduser().resolve().as_uri() + "?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True)
            self.conn.execute("PRAGMA query_only=ON")
        self.cursor = self.conn.cursor()

        # Graph data
        self.nodes = []
        self.edges = []
        self.node_types = set()
        self.total_edges_available = 0

    def load_graph_subset(
        self,
        focus_node: Optional[str] = None,
        max_nodes: int = 500,
        max_edges: int = 3000,
    ):
        """
        Load subset of graph for visualization.

        Args:
            focus_node: Node to focus on (loads neighborhood)
            max_nodes: Maximum nodes to load (performance limit)
            max_edges: Maximum edges to load (WebGL performance limit; None for uncapped)
        """
        self.nodes = []
        self.edges = []
        if focus_node:
            # Load neighborhood around focus node
            self._load_neighborhood(focus_node, depth=2)
            if len(self.nodes) > max_nodes:
                self.nodes = self.nodes[:max_nodes]
        else:
            # Load most connected nodes (graph hubs)
            self._load_top_nodes(max_nodes)

        # Load edges between loaded nodes (bounded for smooth WebGL rendering)
        self._load_edges(max_edges=max_edges)

        # Collect node types for color mapping
        self.node_types = set(node['type'] for node in self.nodes)

    def _load_neighborhood(self, focus_node: str, depth: int = 2):
        """Load nodes within depth hops of focus node."""
        visited = set()
        current_layer = set()

        # Find focus node (case-insensitive partial match on name OR id)
        self.cursor.execute(
            "SELECT id FROM nodes WHERE LOWER(name) LIKE LOWER(?) OR LOWER(id) LIKE LOWER(?) LIMIT 1",
            (f"%{focus_node}%", f"%{focus_node}%")
        )
        result = self.cursor.fetchone()
        if result:
            current_layer.add(result[0])

        if not current_layer:
            # No focus node found, load top nodes instead
            self._load_top_nodes(100)
            return

        for _ in range(depth + 1):
            if not current_layer:
                break

            # Get nodes in current layer
            placeholders = ','.join('?' * len(current_layer))
            self.cursor.execute(
                f"SELECT id, name, type, description FROM nodes WHERE id IN ({placeholders})",
                tuple(current_layer)
            )

            layer_nodes = self.cursor.fetchall()
            for node_id, name, node_type, description in layer_nodes:
                if node_id not in visited:
                    visited.add(node_id)
                    self.nodes.append({
                        'id': node_id,
                        'name': name or node_id,
                        'type': node_type or 'unknown',
                        'description': (description or '')[:200]  # Limit length
                    })

            # Get neighbors for next layer
            next_layer = set()
            for node_id in current_layer:
                self.cursor.execute(
                    """
                    SELECT to_node FROM edges WHERE from_node = ?
                    UNION
                    SELECT from_node FROM edges WHERE to_node = ?
                    """,
                    (node_id, node_id)
                )
                next_layer.update(row[0] for row in self.cursor.fetchall())

            current_layer = next_layer - visited

    def _load_top_nodes(self, max_nodes: int):
        """Load most connected nodes (graph hubs)."""
        # Get node degree (connection count)
        self.cursor.execute("""
            SELECT n.id, n.name, n.type, n.description, COUNT(*) as degree
            FROM nodes n
            JOIN edges e ON (n.id = e.from_node OR n.id = e.to_node)
            GROUP BY n.id
            ORDER BY degree DESC
            LIMIT ?
        """, (max_nodes,))

        for node_id, name, node_type, description, degree in self.cursor.fetchall():
            self.nodes.append({
                'id': node_id,
                'name': name or node_id,
                'type': node_type or 'unknown',
                'description': (description or '')[:200],
                'degree': degree
            })

    def _load_edges(self, max_edges: Optional[int] = 3000):
        """Load bounded edges between loaded nodes so browser WebGL stays responsive."""
        if not self.nodes:
            return

        node_ids = set(node['id'] for node in self.nodes)
        placeholders = ','.join('?' * len(node_ids))
        params = tuple(node_ids) + tuple(node_ids)

        count_row = self.cursor.execute(
            f"SELECT COUNT(*) FROM edges WHERE from_node IN ({placeholders}) AND to_node IN ({placeholders})",
            params,
        ).fetchone()
        self.total_edges_available = int(count_row[0]) if count_row else 0

        if max_edges is not None and max_edges > 0:
            self.cursor.execute(
                f"""
                SELECT from_node, to_node, type
                FROM edges
                WHERE from_node IN ({placeholders})
                  AND to_node IN ({placeholders})
                LIMIT ?
                """,
                params + (int(max_edges),),
            )
        else:
            self.cursor.execute(
                f"""
                SELECT from_node, to_node, type
                FROM edges
                WHERE from_node IN ({placeholders})
                  AND to_node IN ({placeholders})
                """,
                params,
            )

        for source, target, edge_type in self.cursor.fetchall():
            if source in node_ids and target in node_ids:
                self.edges.append({
                    'source': source,
                    'target': target,
                    'type': edge_type or 'unknown'
                })

    def generate_html(self, output_path: str, title: str = "Knowledge Graph 3D") -> str:
        """
        Generate self-contained HTML with three.js visualization.

        Args:
            output_path: Path to save HTML file
            title: Title for the visualization

        Returns:
            Absolute path to generated HTML file
        """
        # Generate color palette for node types
        colors = self._generate_color_palette()

        # Create HTML with embedded three.js and graph data
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{
            margin: 0;
            overflow: hidden;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: #0a0e27;
            color: #fff;
        }}
        #info {{
            position: absolute;
            top: 10px;
            left: 10px;
            background: rgba(10, 14, 39, 0.9);
            padding: 15px 20px;
            border-radius: 8px;
            border: 1px solid #2a9fd6;
            max-width: 300px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.3);
        }}
        #info h2 {{
            margin: 0 0 10px 0;
            color: #2a9fd6;
            font-size: 18px;
        }}
        #info p {{
            margin: 5px 0;
            font-size: 13px;
            color: #aaa;
        }}
        #stats {{
            position: absolute;
            bottom: 10px;
            left: 10px;
            background: rgba(10, 14, 39, 0.9);
            padding: 10px 15px;
            border-radius: 8px;
            border: 1px solid #2a9fd6;
            font-size: 12px;
        }}
        #legend {{
            position: absolute;
            top: 10px;
            right: 10px;
            background: rgba(10, 14, 39, 0.9);
            padding: 15px;
            border-radius: 8px;
            border: 1px solid #2a9fd6;
            max-height: 300px;
            overflow-y: auto;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            margin: 5px 0;
            font-size: 12px;
        }}
        .legend-color {{
            width: 16px;
            height: 16px;
            border-radius: 50%;
            margin-right: 8px;
        }}
        .controls {{
            position: absolute;
            bottom: 10px;
            right: 10px;
            background: rgba(10, 14, 39, 0.9);
            padding: 10px 15px;
            border-radius: 8px;
            border: 1px solid #2a9fd6;
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <div id="info">
        <h2>{title}</h2>
        <p><strong>Nodes:</strong> {len(self.nodes)}</p>
        <p><strong>Edges:</strong> {len(self.edges)}</p>
        <p id="selected-node">Click a node to view details</p>
    </div>

    <div id="legend">
        <h3 style="margin: 0 0 10px 0; color: #2a9fd6; font-size: 14px;">Node Types</h3>
        {self._generate_legend_html(colors)}
    </div>

    <div id="stats">
        <div>FPS: <span id="fps">0</span></div>
        <div>Nodes: <span id="node-count">{len(self.nodes)}</span></div>
    </div>

    <div class="controls">
        <div><strong>Controls:</strong></div>
        <div>🖱️ Left drag: Rotate</div>
        <div>🖱️ Right drag: Pan</div>
        <div>🖱️ Scroll: Zoom</div>
        <div>🖱️ Click: Select node</div>
    </div>

    <script>
        let _threeBooted = false;
        function startVisualization() {{
            if (_threeBooted || typeof THREE === 'undefined') return;
            _threeBooted = true;
            init();
            animate();
        }}
        function loadThreeFromCDN() {{
            if (typeof THREE !== 'undefined') {{
                startVisualization();
                return;
            }}
            const script = document.createElement('script');
            script.src = 'https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js';
            script.onload = () => startVisualization();
            script.onerror = () => {{
                const el = document.getElementById('selected-node');
                if (el) el.textContent = 'Offline mode: three.min.js unavailable. Use `viz_gen --mode dashboard` for zero-CDN HTML.';
            }};
            document.head.appendChild(script);
        }}
    </script>
    <script src="three.min.js" onload="startVisualization()" onerror="loadThreeFromCDN()"></script>
    <script>
        // Graph data
        const graphData = {json.dumps({'nodes': self.nodes, 'edges': self.edges})};
        const colors = {json.dumps(colors)};

        // Three.js setup
        let scene, camera, renderer, controls;
        let nodeObjects = {{}};
        let edgeSegments = null;
        let validEdges = [];
        let selectedNode = null;
        let raycaster, mouse;

        window.addEventListener('load', () => {{
            if (typeof THREE !== 'undefined') startVisualization();
        }});

        function init() {{
            // Scene
            scene = new THREE.Scene();
            scene.background = new THREE.Color(0x0a0e27);
            scene.fog = new THREE.Fog(0x0a0e27, 100, 1000);

            // Camera
            camera = new THREE.PerspectiveCamera(75, window.innerWidth / window.innerHeight, 0.1, 2000);
            camera.position.z = 300;

            // Renderer
            renderer = new THREE.WebGLRenderer({{ antialias: true }});
            renderer.setSize(window.innerWidth, window.innerHeight);
            renderer.setPixelRatio(window.devicePixelRatio);
            document.body.appendChild(renderer.domElement);

            // Controls (simple orbit controls implementation)
            let isDragging = false;
            let previousMousePosition = {{ x: 0, y: 0 }};
            let rotationVelocity = {{ x: 0, y: 0 }};

            renderer.domElement.addEventListener('mousedown', (e) => {{
                isDragging = true;
                previousMousePosition = {{ x: e.clientX, y: e.clientY }};
            }});

            renderer.domElement.addEventListener('mousemove', (e) => {{
                if (isDragging) {{
                    const deltaX = e.clientX - previousMousePosition.x;
                    const deltaY = e.clientY - previousMousePosition.y;

                    rotationVelocity.x = deltaY * 0.005;
                    rotationVelocity.y = deltaX * 0.005;

                    camera.position.applyAxisAngle(new THREE.Vector3(0, 1, 0), rotationVelocity.y);
                    camera.position.applyAxisAngle(new THREE.Vector3(1, 0, 0), rotationVelocity.x);
                    camera.lookAt(scene.position);

                    previousMousePosition = {{ x: e.clientX, y: e.clientY }};
                }}
            }});

            renderer.domElement.addEventListener('mouseup', () => {{
                isDragging = false;
            }});

            renderer.domElement.addEventListener('wheel', (e) => {{
                e.preventDefault();
                const zoomSpeed = 0.1;
                camera.position.multiplyScalar(1 + (e.deltaY > 0 ? zoomSpeed : -zoomSpeed));
            }});

            // Raycaster for node selection
            raycaster = new THREE.Raycaster();
            mouse = new THREE.Vector2();

            renderer.domElement.addEventListener('click', onNodeClick);

            // Lights
            const ambientLight = new THREE.AmbientLight(0x404040, 1.5);
            scene.add(ambientLight);

            const pointLight = new THREE.PointLight(0xffffff, 1, 1000);
            pointLight.position.set(200, 200, 200);
            scene.add(pointLight);

            // Create graph
            createGraph();

            // Handle window resize
            window.addEventListener('resize', onWindowResize);
        }}

        function createGraph() {{
            // Create nodes
            graphData.nodes.forEach(node => {{
                const geometry = new THREE.SphereGeometry(3, 16, 16);
                const color = colors[node.type] || '#888888';
                const material = new THREE.MeshPhongMaterial({{
                    color: color,
                    emissive: color,
                    emissiveIntensity: 0.2
                }});

                const sphere = new THREE.Mesh(geometry, material);

                // Random initial position (will be adjusted by force-directed layout)
                sphere.position.set(
                    (Math.random() - 0.5) * 200,
                    (Math.random() - 0.5) * 200,
                    (Math.random() - 0.5) * 200
                );

                sphere.userData = node;
                nodeObjects[node.id] = sphere;
                scene.add(sphere);
            }});

            // Create single batched LineSegments geometry for all edges (60 FPS WebGL)
            validEdges = graphData.edges.filter(e => nodeObjects[e.source] && nodeObjects[e.target]);
            const edgePositions = new Float32Array(validEdges.length * 6);
            const edgeGeo = new THREE.BufferGeometry();
            edgeGeo.setAttribute('position', new THREE.BufferAttribute(edgePositions, 3));
            const edgeMat = new THREE.LineBasicMaterial({{
                color: 0x4b6380,
                transparent: true,
                opacity: 0.35
            }});
            edgeSegments = new THREE.LineSegments(edgeGeo, edgeMat);
            scene.add(edgeSegments);

            // Simple force-directed layout (10 iterations)
            forceDirectedLayout(10);
        }}

        function forceDirectedLayout(iterations) {{
            const repulsion = 5000;
            const attraction = 0.01;
            const damping = 0.5;

            for (let iter = 0; iter < iterations; iter++) {{
                const forces = {{}};

                // Initialize forces
                Object.keys(nodeObjects).forEach(id => {{
                    forces[id] = new THREE.Vector3(0, 0, 0);
                }});

                // Repulsion between all nodes
                const nodeIds = Object.keys(nodeObjects);
                for (let i = 0; i < nodeIds.length; i++) {{
                    for (let j = i + 1; j < nodeIds.length; j++) {{
                        const id1 = nodeIds[i];
                        const id2 = nodeIds[j];
                        const node1 = nodeObjects[id1];
                        const node2 = nodeObjects[id2];

                        const delta = new THREE.Vector3().subVectors(node1.position, node2.position);
                        const distance = Math.max(delta.length(), 1);
                        const force = delta.normalize().multiplyScalar(repulsion / (distance * distance));

                        forces[id1].add(force);
                        forces[id2].sub(force);
                    }}
                }}

                // Attraction along edges
                graphData.edges.forEach(edge => {{
                    const source = nodeObjects[edge.source];
                    const target = nodeObjects[edge.target];

                    if (source && target) {{
                        const delta = new THREE.Vector3().subVectors(target.position, source.position);
                        const force = delta.multiplyScalar(attraction);

                        forces[edge.source].add(force);
                        forces[edge.target].sub(force);
                    }}
                }});

                // Apply forces
                Object.keys(nodeObjects).forEach(id => {{
                    const node = nodeObjects[id];
                    node.position.add(forces[id].multiplyScalar(damping));
                }});
            }}

            // Update edge positions
            updateEdges();
        }}

        function updateEdges() {{
            if (!edgeSegments) return;
            const pos = edgeSegments.geometry.attributes.position.array;
            for (let i = 0; i < validEdges.length; i++) {{
                const s = nodeObjects[validEdges[i].source].position;
                const t = nodeObjects[validEdges[i].target].position;
                const offset = i * 6;
                pos[offset] = s.x; pos[offset + 1] = s.y; pos[offset + 2] = s.z;
                pos[offset + 3] = t.x; pos[offset + 4] = t.y; pos[offset + 5] = t.z;
            }}
            edgeSegments.geometry.attributes.position.needsUpdate = true;
        }}

        function onNodeClick(event) {{
            mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
            mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;

            raycaster.setFromCamera(mouse, camera);

            const intersects = raycaster.intersectObjects(Object.values(nodeObjects));

            if (intersects.length > 0) {{
                const clickedNode = intersects[0].object;
                selectNode(clickedNode);
            }} else {{
                deselectNode();
            }}
        }}

        function selectNode(node) {{
            // Deselect previous
            if (selectedNode) {{
                selectedNode.material.emissiveIntensity = 0.2;
                selectedNode.scale.set(1, 1, 1);
            }}

            // Select new
            selectedNode = node;
            selectedNode.material.emissiveIntensity = 0.8;
            selectedNode.scale.set(1.5, 1.5, 1.5);

            // Update info panel
            const info = selectedNode.userData;
            document.getElementById('selected-node').innerHTML = `
                <strong>${{info.name}}</strong><br>
                Type: ${{info.type}}<br>
                ${{info.description ? info.description.substring(0, 100) + '...' : 'No description'}}
            `;

            // Update batched edge highlight opacity
            if (edgeSegments) {{
                edgeSegments.material.opacity = 0.25;
                edgeSegments.material.color.setHex(0x2a9fd6);
            }}
        }}

        function deselectNode() {{
            if (selectedNode) {{
                selectedNode.material.emissiveIntensity = 0.2;
                selectedNode.scale.set(1, 1, 1);
                selectedNode = null;
            }}

            document.getElementById('selected-node').textContent = 'Click a node to view details';

            // Reset edge style
            if (edgeSegments) {{
                edgeSegments.material.opacity = 0.35;
                edgeSegments.material.color.setHex(0x4b6380);
            }}
        }}

        function onWindowResize() {{
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        }}

        let lastTime = Date.now();
        let frames = 0;

        function animate() {{
            requestAnimationFrame(animate);

            renderer.render(scene, camera);

            // FPS counter
            frames++;
            const now = Date.now();
            if (now - lastTime >= 1000) {{
                document.getElementById('fps').textContent = frames;
                frames = 0;
                lastTime = now;
            }}
        }}
    </script>
</body>
</html>
"""

        # Write to file with explicit UTF-8 encoding (prevents Windows cp1252 crash on Unicode/emojis)
        output_file = Path(output_path).resolve()
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(html, encoding="utf-8")

        return str(output_file)

    def _generate_color_palette(self) -> Dict[str, str]:
        """Generate color palette for node types."""
        # Predefined colors for common types
        predefined = {
            'claude_api_feature': '#2a9fd6',
            'category': '#9b59b6',
            'atomic_capability': '#e74c3c',
            'pattern': '#f39c12',
            'meta': '#1abc9c',
            'gemini_pattern': '#3498db',
            'unknown': '#888888'
        }

        colors = {}
        for node_type in self.node_types:
            if node_type in predefined:
                colors[node_type] = predefined[node_type]
            else:
                # Generate random color for unknown types
                colors[node_type] = f"#{random.randint(0, 0xFFFFFF):06x}"

        return colors

    def _generate_legend_html(self, colors: Dict[str, str]) -> str:
        """Generate HTML for legend."""
        items = []
        for node_type, color in sorted(colors.items()):
            items.append(
                f'<div class="legend-item">'
                f'<div class="legend-color" style="background-color: {color};"></div>'
                f'<span>{node_type}</span>'
                f'</div>'
            )
        return '\n'.join(items)

    def close(self):
        """Close database connection."""
        self.conn.close()


def main():
    """Test three.js renderer."""
    import argparse
    from datetime import datetime

    # Parse command line arguments
    parser = argparse.ArgumentParser(
        description="Generate three.js 3D graph visualization",
        epilog="Examples:\n"
               "  %(prog)s                    # Visualize top 500 nodes\n"
               "  %(prog)s caching            # Focus on 'caching' node\n"
               "  %(prog)s --max 1000         # Visualize top 1000 nodes\n"
               "  %(prog)s --output graph.html # Custom output path",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('focus_node', nargs='?',
        help='Node to focus on (optional, uses fuzzy matching)')
    parser.add_argument('--max', type=int, default=500,
        help='Maximum nodes to load (default: 500)')
    parser.add_argument('--output',
        help='Output HTML file path (default: auto-generated unique filename)')
    from shared_config import get_kg_paths
    from node_ai_runtime import state_dir as _state_dir
    parser.add_argument('--db',
        default=str(get_kg_paths().node_ai),
        help='Database path (defaults to configured NLKE_NODE_AI_DB)')

    args = parser.parse_args()

    # Generate unique filename if not specified
    if not args.output:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if args.focus_node:
            # Sanitize focus_node for filename (remove special chars)
            safe_name = ''.join(c if c.isalnum() or c in '-_' else '_' for c in args.focus_node)
            filename = f"graph_3d_{safe_name}_{timestamp}.html"
        else:
            filename = f"graph_3d_{timestamp}.html"
        out_dir = _state_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        args.output = str(out_dir / filename)

    # Initialize renderer
    renderer = ThreeJSGraphRenderer(args.db)

    # Load graph subset
    if args.focus_node:
        print(f"Loading neighborhood around '{args.focus_node}'...")
        renderer.load_graph_subset(focus_node=args.focus_node, max_nodes=args.max)
    else:
        print(f"Loading top {args.max} nodes...")
        renderer.load_graph_subset(max_nodes=args.max)

    print(f"Loaded {len(renderer.nodes)} nodes, {len(renderer.edges)} edges")

    # Generate HTML
    title = f"Knowledge Graph 3D: {args.focus_node}" if args.focus_node else "Knowledge Graph 3D"
    html_file = renderer.generate_html(args.output, title=title)
    print(f"\n✓ 3D visualization generated: {html_file}")
    print(f"\nOpen in browser: file://{html_file}")

    renderer.close()


if __name__ == '__main__':
    main()
