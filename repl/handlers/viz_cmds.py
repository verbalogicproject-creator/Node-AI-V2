"""2D Textual TUI and 3D Three.js graph visualization commands."""
from pathlib import Path

from rich.markdown import Markdown


class VisualizationCommandsMixin:
    """2D Textual TUI and 3D Three.js graph visualization commands."""

    def _build_active_graph_view(self, center: str = None, max_nodes: int = 300, max_edges: int = 1200) -> dict:
        """Build a renderer-neutral node-ai-graph-view-v1 payload from the active read-only KG."""
        from repl.utils.graph_view_builder import build_active_graph_view
        return build_active_graph_view(
            self.db_conn, self.config.db_path, center=center, max_nodes=max_nodes, max_edges=max_edges
        )

    def _render_ascii_viz(self, focus: str = None, depth: int = 2):
        """Render terminal ASCII graph diagram using stdlib tools/ascii_graph_viz.py."""
        from repl.utils.graph_view_builder import render_ascii_graph

        root_id, tree_text = render_ascii_graph(
            self.db_conn, self.config.db_path, self.last_query_results, focus=focus, depth=depth
        )
        if not root_id:
            self.console.print("[yellow]No nodes available to visualize.[/yellow]")
            return
        self.console.print(f"\n[bold cyan]ASCII Graph View[/bold cyan] [dim](root: {root_id}, depth: {depth})[/dim]\n")
        self.console.print(tree_text)

    def do_visualize(self, args):
        """Visualize KG results (Textual TUI, zero-dep --ascii tree, or offline AntV G6 --2d HTML)."""
        parts = args.strip().split() if args else []
        if "--2d" in parts:
            from datetime import datetime
            from node_ai.graph_visualization import export_graph_html
            from repl.state_safety import assert_safe_state_target

            max_nodes, center, i = 300, None, 0
            while i < len(parts):
                if parts[i] == "--max" and i + 1 < len(parts):
                    try:
                        max_nodes = max(10, min(int(parts[i + 1]), 2000))
                    except ValueError:
                        pass
                    i += 2
                elif parts[i] != "--2d" and not parts[i].startswith("--"):
                    center, i = parts[i], i + 1
                else:
                    i += 1
            try:
                view = self._build_active_graph_view(center=center, max_nodes=max_nodes)
                out_file = Path(self.config.state_dir) / f"graph_2d_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
                assert_safe_state_target(out_file, [self.config.db_path, self._default_db_path])
                receipt = export_graph_html(view, out_file)
                self.console.print(
                    f"[green]✓[/green] Offline AntV G6 2D explorer: {receipt['path']} "
                    f"({receipt['nodes']} nodes, {receipt['edges']} edges)"
                )
            except Exception as e:
                self.console.print(f"[red]Error generating offline 2D visualization: {e}[/red]")
            return

        if "--ascii" in parts:
            depth, focus, i = 2, None, 0
            while i < len(parts):
                if parts[i] == "--depth" and i + 1 < len(parts):
                    try:
                        depth = int(parts[i + 1])
                    except ValueError:
                        pass
                    i += 2
                elif parts[i] != "--ascii" and not parts[i].startswith("--"):
                    focus, i = parts[i], i + 1
                else:
                    i += 1
            try:
                self._render_ascii_viz(focus=focus, depth=depth)
            except Exception as e:
                self.console.print(f"[red]Error rendering ASCII graph: {e}[/red]")
            return

        if not self.last_query_results:
            self.console.print("[yellow]No query results to visualize (tip: run 'query <term>', 'visualize --ascii', or 'visualize --2d')[/yellow]")
            return

        try:
            from tools.textual_viewer import run_viewer

            viewer_results = []
            for result in self.last_query_results:
                if 'id' in result:
                    result_copy = result.copy()
                    result_copy['node_id'] = result_copy.get('id', result_copy.get('node_id', ''))
                    viewer_results.append(result_copy)
                else:
                    viewer_results.append(result)

            self.console.print(f"[cyan]Launching Textual visualization for: {self.last_query_text}[/cyan]")
            self.console.print(f"[dim]Results: {len(viewer_results)} nodes | Controls: ↑/↓ navigate, Enter select, Q quit[/dim]\n")
            run_viewer(viewer_results, self.last_query_text, Path(self.config.db_path))
            self.console.print("\n[green]✓[/green] Returned to REPL")

        except ImportError:
            self.console.print("[dim]Textual TUI not installed — falling back to built-in terminal ASCII visualizer (use 'visualize --2d' for AntV G6 HTML).[/dim]")
            try:
                self._render_ascii_viz(depth=2)
            except Exception as e:
                self.console.print(f"[red]Error rendering ASCII fallback: {e}[/red]")
        except Exception as e:
            self.console.print(f"[red]Error launching visualizer: {e}[/red]")

    def do_visualize_3d(self, args):
        """
        Launch three.js 3D graph visualization in browser.

        Usage:
            visualize_3d [node_name] [--all] [--max N]

        Examples:
            visualize_3d                    # Visualize top 500 nodes
            visualize_3d caching            # Visualize neighborhood around 'caching'
            visualize_3d --all              # Visualize entire graph (may be slow)
            visualize_3d --max 1000         # Visualize top 1000 nodes

        Features:
            - Force-directed 3D layout
            - Orbit controls (rotate, zoom, pan)
            - Click nodes to highlight neighbors
            - Color-coded by node type
            - Real-time FPS display
            - Works completely offline

        Day 2 Achievement: P=NP visualization foundation
        """
        from repl.threejs_graph_renderer import ThreeJSGraphRenderer

        # Parse arguments
        args_list = args.split() if args else []
        focus_node = None
        max_nodes = 500
        max_edges = 3000

        for i, arg in enumerate(args_list):
            if arg == '--all':
                max_nodes = 99999
                max_edges = None
            elif arg == '--max' and i + 1 < len(args_list):
                try:
                    max_nodes = int(args_list[i + 1])
                except ValueError:
                    pass
            elif arg == '--max-edges' and i + 1 < len(args_list):
                try:
                    max_edges = int(args_list[i + 1])
                except ValueError:
                    pass
            elif not arg.startswith('--') and not (i > 0 and args_list[i - 1] in ('--max', '--max-edges')):
                focus_node = arg

        # Generate visualization
        self.console.print("[cyan]Generating 3D graph visualization...[/cyan]")

        try:
            renderer = ThreeJSGraphRenderer(self.config.db_path)

            # Load graph
            if focus_node:
                self.console.print(f"[dim]Loading neighborhood around '{focus_node}'...[/dim]")
                renderer.load_graph_subset(focus_node=focus_node, max_nodes=max_nodes, max_edges=max_edges)
            else:
                self.console.print(f"[dim]Loading top {max_nodes} nodes...[/dim]")
                renderer.load_graph_subset(max_nodes=max_nodes, max_edges=max_edges)

            # Report stats
            node_count = len(renderer.nodes)
            edge_count = len(renderer.edges)
            cap_note = (
                f" (capped from {renderer.total_edges_available:,} for smooth WebGL; use --max-edges N)"
                if getattr(renderer, "total_edges_available", 0) > edge_count
                else ""
            )
            self.console.print(f"[green]✓[/green] Loaded {node_count} nodes, {edge_count} edges{cap_note}")

            if node_count == 0:
                self.console.print("[yellow]No nodes found. Check your database or focus node name.[/yellow]")
                renderer.close()
                return

            # Generate HTML with unique filename
            from datetime import datetime
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            if focus_node:
                # Sanitize focus_node for filename (remove special chars)
                safe_name = ''.join(c if c.isalnum() or c in '-_' else '_' for c in focus_node)
                filename = f"graph_3d_{safe_name}_{timestamp}.html"
            else:
                filename = f"graph_3d_{timestamp}.html"
            output_path = str(Path(self.config.state_dir) / filename)
            title = f"Knowledge Graph 3D: {focus_node}" if focus_node else "Knowledge Graph 3D"
            from repl.state_safety import assert_safe_state_target
            assert_safe_state_target(output_path, [self.config.db_path, self._default_db_path])
            html_file = renderer.generate_html(output_path, title=title)

            self.console.print(f"[green]✓[/green] 3D visualization generated: {html_file}")
            self.console.print(f"[cyan bold]Open in browser:[/cyan bold] file://{html_file}")
            self.console.print("[dim]Controls: Left drag rotate | Right drag pan | Scroll zoom | Click select[/dim]")
            self.console.print("[dim]Tip: For 100% zero-CDN offline viewing, try `viz_gen --mode dashboard` or `viz_gen --mode 3d`.[/dim]")
            renderer.close()

        except Exception as e:
            self.console.print(f"[red]Error generating 3D visualization: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_viz3d(self, args):
        """
        Generate a Three.js 3D visualization of KG clusters.

        Usage:
            viz3d <query>           Generate visualization for query
            viz3d cost patterns     Visualize cost-related patterns
            viz3d reasoning         Visualize reasoning patterns
            viz3d --all             Visualize entire current KG (limited)

        Creates an HTML file with interactive 3D graph visualization.
        """
        if not args.strip():
            self.console.print("[yellow]Usage: viz3d <query> or viz3d --all[/yellow]")
            return

        query = args.strip()
        max_nodes = 100 if query == "--all" else 50

        self.console.print(f"[cyan]🎨 Generating 3D visualization for: {query}[/cyan]")

        try:
            # Gather nodes and edges
            caps = getattr(self, '_current_caps', None)
            if not caps:
                caps = self._detect_schema(Path(self.config.db_path))

            nodes_table = caps.get("nodes_table", "nodes")
            edges_table = caps.get("edges_table", "edges")

            nodes_data = []
            edges_data = []

            if query == "--all":
                # Get sample of nodes
                if caps["schema"] == "unified":
                    self.db_cursor.execute(f"""
                        SELECT node_id, domain, node_type, name
                        FROM {nodes_table}
                        LIMIT ?
                    """, (max_nodes,))
                else:
                    self.db_cursor.execute(f"""
                        SELECT id, 'default', type, name
                        FROM {nodes_table}
                        LIMIT ?
                    """, (max_nodes,))
            else:
                # Search for query
                search_pattern = f"%{query}%"
                if caps["schema"] == "unified":
                    self.db_cursor.execute(f"""
                        SELECT node_id, domain, node_type, name
                        FROM {nodes_table}
                        WHERE name LIKE ? OR description LIKE ?
                        LIMIT ?
                    """, (search_pattern, search_pattern, max_nodes))
                else:
                    self.db_cursor.execute(f"""
                        SELECT id, 'default', type, name
                        FROM {nodes_table}
                        WHERE name LIKE ? OR description LIKE ?
                        LIMIT ?
                    """, (search_pattern, search_pattern, max_nodes))

            rows = self.db_cursor.fetchall()
            if not rows:
                self.console.print("[yellow]No nodes found for query[/yellow]")
                return

            # Build node data with positions (simple layout)
            import math
            import random
            node_ids = set()

            for i, row in enumerate(rows):
                node_id, domain, node_type, name = row
                node_ids.add(node_id)

                # Color by domain
                colors = {
                    "claude": "#4A90D9",
                    "gemini": "#34A853",
                    "bridge": "#EA4335",
                    "default": "#9E9E9E"
                }
                color = colors.get(domain, colors["default"])

                # Position in a sphere
                phi = math.acos(1 - 2 * (i + 1) / (len(rows) + 1))
                theta = math.pi * (1 + 5**0.5) * i
                r = 50 + random.uniform(-5, 5)

                nodes_data.append({
                    "id": node_id,
                    "label": name[:30] if name else node_id[:30],
                    "color": color,
                    "size": 2,
                    "x": r * math.sin(phi) * math.cos(theta),
                    "y": r * math.sin(phi) * math.sin(theta),
                    "z": r * math.cos(phi)
                })

            # Get edges between these nodes
            node_list = list(node_ids)
            if len(node_list) > 1:
                placeholders = ",".join(["?" for _ in node_list])
                if caps["schema"] == "unified":
                    self.db_cursor.execute(f"""
                        SELECT source_node_id, target_node_id
                        FROM {edges_table}
                        WHERE source_node_id IN ({placeholders})
                          AND target_node_id IN ({placeholders})
                        LIMIT 500
                    """, node_list + node_list)
                else:
                    self.db_cursor.execute(f"""
                        SELECT from_node, to_node
                        FROM {edges_table}
                        WHERE from_node IN ({placeholders})
                          AND to_node IN ({placeholders})
                        LIMIT 500
                    """, node_list + node_list)

                for edge in self.db_cursor.fetchall():
                    edges_data.append({
                        "source": edge[0],
                        "target": edge[1]
                    })

            # Generate HTML
            html_content = self._generate_threejs_html(nodes_data, edges_data, query)

            # Save file
            from datetime import datetime
            safe_query = "".join(c if c.isalnum() else "_" for c in query)[:30]
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"kg_viz_{safe_query}_{timestamp}.html"
            filepath = Path(self.config.state_dir) / filename
            from repl.state_safety import assert_safe_state_target
            assert_safe_state_target(filepath, [self.config.db_path, self._default_db_path])

            with open(filepath, "w", encoding="utf-8") as f:
                f.write(html_content)

            self.console.print(f"[green]✓[/green] Visualization saved: [bold]{filepath}[/bold]")
            self.console.print(f"  Nodes: {len(nodes_data)}")
            self.console.print(f"  Edges: {len(edges_data)}")
            self.console.print("[dim]Open in browser to view interactive 3D graph[/dim]")

            # Ask active LLM (default: GPT-6-Luna) to explain
            llm = self._active_llm()
            label = self._llm_label(llm)
            if llm._ensure_initialized():
                self.console.print(f"\n[dim]🤖 Asking {label} to explain the visualization...[/dim]")
                explanation = llm.chat(
                    f"I just generated a 3D visualization of '{query}' from the knowledge graph. "
                    f"It contains {len(nodes_data)} nodes and {len(edges_data)} edges. "
                    f"Briefly explain what patterns or insights users might discover from this visualization.",
                    "",
                    mode="visualize"
                )
                self.console.print(f"\n[bold green]{label} Analysis:[/bold green]")
                self.console.print(Markdown(explanation))

        except Exception as e:
            self.console.print(f"[red]Error generating visualization: {e}[/red]")
            import traceback
            traceback.print_exc()

    def _generate_threejs_html(self, nodes: list, edges: list, title: str) -> str:
        """Generate standalone Three.js HTML for visualization."""
        import json

        nodes_json = json.dumps(nodes)
        edges_json = json.dumps(edges)
        safe_title = title.replace('"', '\\"')

        return f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>KG Visualization: {safe_title}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #1a1a2e;
            color: #fff;
            overflow: hidden;
        }}
        #container {{ width: 100vw; height: 100vh; }}
        #info {{
            position: absolute;
            top: 10px;
            left: 10px;
            background: rgba(0,0,0,0.8);
            padding: 15px;
            border-radius: 8px;
            font-size: 13px;
            z-index: 100;
        }}
        #info h3 {{ margin-bottom: 8px; color: #4A90D9; }}
        #tooltip {{
            position: absolute;
            background: rgba(0,0,0,0.9);
            padding: 8px 12px;
            border-radius: 4px;
            font-size: 12px;
            pointer-events: none;
            display: none;
            z-index: 1000;
        }}
        #legend {{
            position: absolute;
            bottom: 10px;
            left: 10px;
            background: rgba(0,0,0,0.8);
            padding: 10px;
            border-radius: 8px;
            font-size: 11px;
        }}
        .legend-item {{ display: flex; align-items: center; margin: 4px 0; }}
        .legend-color {{ width: 12px; height: 12px; border-radius: 50%; margin-right: 8px; }}
    </style>
</head>
<body>
    <div id="container"></div>
    <div id="info">
        <h3>KG: {safe_title}</h3>
        <div>Nodes: <span id="nodeCount">{len(nodes)}</span></div>
        <div>Edges: <span id="edgeCount">{len(edges)}</span></div>
        <div style="margin-top:8px;font-size:11px;color:#888;">
            Drag to rotate | Scroll to zoom | Click node for details
        </div>
    </div>
    <div id="tooltip"></div>
    <div id="legend">
        <div class="legend-item"><div class="legend-color" style="background:#4A90D9"></div>Claude</div>
        <div class="legend-item"><div class="legend-color" style="background:#34A853"></div>Gemini</div>
        <div class="legend-item"><div class="legend-color" style="background:#EA4335"></div>Bridge</div>
    </div>

    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
    <script>
        const nodesData = {nodes_json};
        const edgesData = {edges_json};

        let scene, camera, renderer, controls;
        let nodeMeshes = {{}};
        const tooltip = document.getElementById('tooltip');

        function init() {{
            scene = new THREE.Scene();
            scene.background = new THREE.Color(0x1a1a2e);

            camera = new THREE.PerspectiveCamera(75, window.innerWidth / window.innerHeight, 0.1, 1000);
            camera.position.z = 100;

            renderer = new THREE.WebGLRenderer({{ antialias: true }});
            renderer.setSize(window.innerWidth, window.innerHeight);
            document.getElementById('container').appendChild(renderer.domElement);

            controls = new THREE.OrbitControls(camera, renderer.domElement);
            controls.enableDamping = true;

            // Add nodes
            nodesData.forEach(node => {{
                const geometry = new THREE.SphereGeometry(node.size || 2, 16, 16);
                const material = new THREE.MeshBasicMaterial({{ color: node.color || 0x4A90D9 }});
                const mesh = new THREE.Mesh(geometry, material);
                mesh.position.set(node.x || 0, node.y || 0, node.z || 0);
                mesh.userData = node;
                scene.add(mesh);
                nodeMeshes[node.id] = mesh;
            }});

            // Add edges
            const lineMaterial = new THREE.LineBasicMaterial({{ color: 0x444444, transparent: true, opacity: 0.3 }});
            edgesData.forEach(edge => {{
                const sourceNode = nodeMeshes[edge.source];
                const targetNode = nodeMeshes[edge.target];
                if (sourceNode && targetNode) {{
                    const points = [sourceNode.position, targetNode.position];
                    const geometry = new THREE.BufferGeometry().setFromPoints(points);
                    const line = new THREE.Line(geometry, lineMaterial);
                    scene.add(line);
                }}
            }});

            // Ambient light
            scene.add(new THREE.AmbientLight(0xffffff, 0.5));

            // Mouse interaction
            const raycaster = new THREE.Raycaster();
            const mouse = new THREE.Vector2();

            renderer.domElement.addEventListener('mousemove', (event) => {{
                mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
                mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;
                raycaster.setFromCamera(mouse, camera);
                const intersects = raycaster.intersectObjects(Object.values(nodeMeshes));
                if (intersects.length > 0) {{
                    const node = intersects[0].object.userData;
                    tooltip.style.display = 'block';
                    tooltip.style.left = event.clientX + 10 + 'px';
                    tooltip.style.top = event.clientY + 10 + 'px';
                    tooltip.innerHTML = `<strong>${{node.label}}</strong>`;
                }} else {{
                    tooltip.style.display = 'none';
                }}
            }});

            window.addEventListener('resize', () => {{
                camera.aspect = window.innerWidth / window.innerHeight;
                camera.updateProjectionMatrix();
                renderer.setSize(window.innerWidth, window.innerHeight);
            }});

            animate();
        }}

        function animate() {{
            requestAnimationFrame(animate);
            controls.update();
            renderer.render(scene, camera);
        }}

        init();
    </script>
</body>
</html>'''
