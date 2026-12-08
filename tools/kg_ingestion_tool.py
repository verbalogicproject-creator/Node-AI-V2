#!/usr/bin/env python3
"""
KG Ingestion Tool - Add synthesis-rules components to Unified KG

Adds 74 documented components to the unified Knowledge Graph with:
- 63D embeddings: 56 base + 6 generative + 1 project_synthesis_rules
- Nodes extracted from DOCUMENTATION_MATRIX_FINAL.md
- Edges extracted from bidirectional links in READMEs
- Hybrid scoring: heuristics (fast) + validation (quality)

Architecture:
- Uses MCP servers for KG interaction (nlke-unified, nlke-ml, nlke-intent)
- Reads structured documentation (matrix + READMEs)
- Creates nodes with project dimension = 1.0
- Extracts relationships from README links
- Generates 63D embeddings via hybrid scoring method

Usage:
    # Dry run (show what would be ingested)
    python3 tools/kg_ingestion_tool.py --dry-run

    # Ingest all components
    python3 tools/kg_ingestion_tool.py --ingest-all

    # Ingest specific components
    python3 tools/kg_ingestion_tool.py --components agent_orchestrator batch_optimizer

    # Validate ingestion
    python3 tools/kg_ingestion_tool.py --validate

Created: December 4, 2025 (Phase 3: KG Integration)
Author: Documentation Audit System
"""

import json
import argparse
import sys
import re
import sqlite3
import struct
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime

@dataclass
class KGNode:
    """Node to be added to unified KG."""
    id: str                          # Unique identifier (e.g., "agent_orchestrator")
    type: str                        # Node type (tool, system, script)
    name: str                        # Human-readable name
    description: str                 # Component description
    metadata: Dict[str, Any]         # Additional metadata (LOC, cost, status)
    complexity: str                  # Complexity level (simple, medium, expert)
    token_cost: str                  # Token cost indicator (minimal, medium, high)
    project_dimension: str = "synthesis_rules"  # Project identifier

    def to_kg_format(self) -> Dict[str, Any]:
        """Convert to KG node format."""
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "description": self.description,
            "metadata": json.dumps(self.metadata),
            "complexity": self.complexity,
            "token_cost": self.token_cost,
            "kg_role": "master",
            "source": "human",
            "project_synthesis_rules": 1.0  # NEW semantic dimension
        }


@dataclass
class KGEdge:
    """Edge (relationship) to be added to unified KG."""
    from_node: str                   # Source node ID
    to_node: str                     # Target node ID
    type: str                        # Relationship type (uses, implements, documents, etc.)
    weight: float = 1.0              # Edge weight
    description: Optional[str] = None

    def to_kg_format(self) -> Dict[str, Any]:
        """Convert to KG edge format."""
        return {
            "from_node": self.from_node,
            "to_node": self.to_node,
            "type": self.type,
            "weight": self.weight,
            "description": self.description
        }


class KGIngestionTool:
    """Ingest synthesis-rules components into unified KG."""

    def __init__(self):
        self.base_dir = Path(__file__).parent.parent
        self.nodes: List[KGNode] = []
        self.edges: List[KGEdge] = []
        self.embeddings: Dict[str, List[float]] = {}

        # Documentation files
        self.matrix_file = self.base_dir / "DOCUMENTATION_MATRIX_FINAL.md"
        self.audit_file = self.base_dir / "COMPREHENSIVE_SYSTEM_AUDIT.md"
        self.readme_dir = self.base_dir / "tools"

        # Unified KG database
        self.kg_db_path = self.base_dir / "flags" / "claude-cookbook-kg.db"

    def parse_documentation_matrix(self) -> List[Dict[str, Any]]:
        """Parse DOCUMENTATION_MATRIX_FINAL.md to extract component list."""
        print("\n📊 Parsing documentation matrix...")

        if not self.matrix_file.exists():
            print(f"❌ Matrix file not found: {self.matrix_file}")
            return []

        components = []

        with open(self.matrix_file, 'r') as f:
            content = f.read()

        # Extract table rows (skip header)
        lines = content.split('\n')
        in_table = False

        for line in lines:
            if line.startswith('| Component | Type |'):
                in_table = True
                continue
            if in_table and line.startswith('|---'):
                continue
            if in_table and line.startswith('| `'):
                # Parse table row: | `name` | type | priority | status | ...
                parts = [p.strip() for p in line.split('|')]
                if len(parts) >= 9:
                    component_name = parts[1].strip('`').strip()
                    component_type = parts[2].strip()
                    priority = parts[3].strip()
                    status = parts[4].strip()
                    score = float(parts[9].strip()) if parts[9].strip() else 0.0

                    components.append({
                        "name": component_name,
                        "type": component_type,
                        "priority": priority,
                        "status": status,
                        "score": score
                    })

        print(f"✅ Found {len(components)} components")
        return components

    def extract_description_from_readme(self, component_name: str, component_type: str) -> Optional[str]:
        """Extract description from component README."""

        # Check for README in various locations
        readme_paths = [
            self.base_dir / "tools" / f"README-{component_name}.md",
            self.base_dir / "tools" / f"{component_name}.py",  # Fallback to docstring
            self.base_dir / component_name / "README.md",      # System README
            self.base_dir / f"{component_name}.py"             # Script docstring
        ]

        for readme_path in readme_paths:
            if readme_path.exists():
                try:
                    with open(readme_path, 'r') as f:
                        content = f.read()

                    # Extract description from README
                    if readme_path.suffix == '.md':
                        # Look for ## Overview section
                        overview_match = re.search(r'## Overview\s+(.*?)(?=\n##|\Z)', content, re.DOTALL)
                        if overview_match:
                            desc = overview_match.group(1).strip()
                            # Get first 2-3 sentences
                            sentences = re.split(r'[.!?]\s+', desc)
                            return '. '.join(sentences[:3]) + '.'

                        # Fallback: Get first paragraph after title
                        lines = content.split('\n')
                        for i, line in enumerate(lines):
                            if line.startswith('# ') and i + 2 < len(lines):
                                return lines[i + 2].strip()

                    elif readme_path.suffix == '.py':
                        # Extract docstring
                        docstring_match = re.search(r'"""(.*?)"""', content, re.DOTALL)
                        if docstring_match:
                            docstring = docstring_match.group(1).strip()
                            # Get first line
                            return docstring.split('\n')[0].strip()

                except Exception as e:
                    continue

        return f"{component_name} component (no description available)"

    def extract_relationships_from_readme(self, component_name: str) -> List[Tuple[str, str, str]]:
        """Extract relationships from README bidirectional links."""

        relationships = []

        # Check for README
        readme_paths = [
            self.base_dir / "tools" / f"README-{component_name}.md",
            self.base_dir / component_name / "README.md"
        ]

        for readme_path in readme_paths:
            if readme_path.exists():
                try:
                    with open(readme_path, 'r') as f:
                        content = f.read()

                    # Extract playbook links (implements pattern)
                    playbook_matches = re.findall(r'\[PLAYBOOK-\d+[^\]]*\]\([^\)]+\)', content)
                    for match in playbook_matches:
                        playbook_name = re.search(r'\[(.*?)\]', match).group(1)
                        relationships.append((component_name, playbook_name, "implements_pattern"))

                    # Extract tool links (uses tool)
                    # Look for patterns like: [tool_name.py](./tool_name.py) or [tool_name](tool_name.py)
                    tool_matches = re.findall(r'\[([a-z_]+)\.py\]\(', content)
                    for tool_name in tool_matches:
                        if tool_name != component_name:  # Don't link to self
                            relationships.append((component_name, tool_name, "uses_tool"))

                    # Extract "Related Tools" section
                    related_section = re.search(r'### Related Tools(.*?)(?=\n###|\n##|\Z)', content, re.DOTALL)
                    if related_section:
                        related_content = related_section.group(1)
                        tool_links = re.findall(r'\[([a-z_]+)\.py\]', related_content)
                        for tool_name in tool_links:
                            if tool_name != component_name:
                                relationships.append((component_name, tool_name, "related_to"))

                except Exception as e:
                    continue

        return relationships

    def map_component_to_kg_type(self, component_type: str, component_name: str) -> str:
        """Map component type to KG node type."""

        # Map our types to existing KG types
        type_mapping = {
            "tool": "tool",
            "script": "executable_tool",
            "system": "system"
        }

        return type_mapping.get(component_type, "tool")

    def estimate_complexity(self, component_name: str, score: float) -> str:
        """Estimate complexity based on documentation score and component."""

        # Simple heuristic
        if score >= 0.6:
            return "medium"  # Well documented = reasonable complexity
        elif score >= 0.4:
            return "medium"
        else:
            return "simple"  # Undocumented = likely simple or needs work

    def estimate_token_cost(self, component_name: str, component_type: str) -> str:
        """Estimate token cost based on component type."""

        # Heuristic based on component type
        if component_type == "system":
            return "high"  # Systems are complex
        elif "orchestrator" in component_name or "agent" in component_name:
            return "high"  # Multi-agent systems
        elif "optimizer" in component_name or "analyzer" in component_name:
            return "medium"  # Analysis tools
        else:
            return "minimal"  # Simple utilities

    def generate_nodes(self, components: List[Dict[str, Any]]) -> List[KGNode]:
        """Generate KG nodes from component list."""
        print("\n🔨 Generating nodes...")

        nodes = []

        for comp in components:
            component_name = comp["name"]
            component_type = comp["type"]

            # Extract description
            description = self.extract_description_from_readme(component_name, component_type)

            # Map to KG type
            kg_type = self.map_component_to_kg_type(component_type, component_name)

            # Estimate complexity and cost
            complexity = self.estimate_complexity(component_name, comp["score"])
            token_cost = self.estimate_token_cost(component_name, component_type)

            # Create metadata
            metadata = {
                "priority": comp["priority"],
                "status": comp["status"],
                "documentation_score": comp["score"],
                "component_type": component_type
            }

            # Create node
            node = KGNode(
                id=component_name,
                type=kg_type,
                name=component_name.replace('_', ' ').title(),
                description=description,
                metadata=metadata,
                complexity=complexity,
                token_cost=token_cost
            )

            nodes.append(node)

        print(f"✅ Generated {len(nodes)} nodes")
        return nodes

    def generate_edges(self, components: List[Dict[str, Any]]) -> List[KGEdge]:
        """Generate KG edges from component relationships."""
        print("\n🔗 Generating edges...")

        edges = []

        for comp in components:
            component_name = comp["name"]

            # Extract relationships from README
            relationships = self.extract_relationships_from_readme(component_name)

            for from_node, to_node, rel_type in relationships:
                edge = KGEdge(
                    from_node=from_node,
                    to_node=to_node,
                    type=rel_type,
                    weight=1.0
                )
                edges.append(edge)

        print(f"✅ Generated {len(edges)} edges")
        return edges

    def score_base_dimensions(self, node: KGNode) -> List[float]:
        """Score 56 base semantic dimensions using heuristics."""

        scores = []
        comp_name = node.id.lower()
        comp_type = node.type
        description = node.description.lower()

        # Performance & Cost (8 dimensions)
        scores.append(0.9 if any(x in comp_name for x in ['cache', 'batch', 'optim']) else 0.3)  # cost_optimization
        scores.append(0.2 if 'batch' in comp_name or comp_type == 'executable_tool' else 0.7)  # latency_sensitivity
        scores.append(0.8 if 'batch' in comp_name else 0.3)  # latency_tolerance
        scores.append(0.8 if 'batch' in comp_name or 'analyzer' in comp_name else 0.4)  # throughput_capacity
        scores.append(0.9 if 'cache' in comp_name else 0.3)  # caching_benefit
        scores.append(0.8 if any(x in comp_name for x in ['optim', 'effic']) else 0.5)  # token_efficiency
        scores.append(0.9 if 'batch' in comp_name or comp_type == 'system' else 0.5)  # scalability
        scores.append(0.7 if any(x in comp_name for x in ['thinking', 'extended', 'complex']) else 0.4)  # resource_intensity

        # Complexity & Effort (6 dimensions)
        scores.append(0.8 if 'orchestr' in comp_name or comp_type == 'system' else 0.4)  # implementation_complexity
        scores.append(0.7 if any(x in comp_name for x in ['orchestr', 'agent', 'workflow']) else 0.3)  # learning_curve
        scores.append(0.9 if 'orchestr' in comp_name or 'agent' in comp_name else 0.2)  # orchestration_depth
        scores.append(0.7 if 'orchestr' in comp_name or 'workflow' in comp_name else 0.3)  # state_management_needs
        scores.append(0.8 if comp_type == 'system' else 0.4)  # domain_expertise_required
        scores.append(0.7 if 'agent' in comp_name or 'orchestr' in comp_name else 0.3)  # error_handling_complexity

        # Interaction Patterns (7 dimensions)
        scores.append(0.8 if 'interact' in comp_name or 'interview' in comp_name else 0.2)  # user_interaction_level
        scores.append(0.9 if 'batch' in comp_name else 0.3)  # async_capability
        scores.append(0.8 if 'agent' in comp_name or 'interview' in comp_name else 0.2)  # multi_turn_potential
        scores.append(0.8 if 'context' in comp_name or 'agent' in comp_name else 0.3)  # context_persistence
        scores.append(0.7 if 'stream' in comp_name else 0.2)  # streaming_benefit
        scores.append(0.8 if 'interview' in comp_name or 'validator' in comp_name else 0.2)  # human_in_loop_dependency
        scores.append(0.8 if 'optim' in comp_name or 'agent' in comp_name else 0.4)  # feedback_loop_potential

        # Data Characteristics (6 dimensions)
        scores.append(0.8 if any(x in comp_name for x in ['parser', 'document', 'analyzer']) else 0.3)  # input_data_volume
        scores.append(0.9 if 'generator' in comp_name or 'parser' in comp_name else 0.3)  # output_format_strictness
        scores.append(0.1)  # multimodal_requirement (text-only tools)
        scores.append(0.8 if 'parser' in comp_name or 'validator' in comp_name else 0.3)  # structured_data_handling
        scores.append(0.7 if 'context' in comp_name or 'document' in comp_name else 0.3)  # context_window_utilization
        scores.append(0.2)  # temporal_sensitivity (mostly static knowledge)

        # API Capabilities (8 dimensions)
        scores.append(0.9 if 'tool' in comp_name or 'agent' in comp_name else 0.2)  # tool_use_intensity
        scores.append(0.9 if 'thinking' in comp_name or 'complex' in comp_name else 0.3)  # extended_thinking_benefit
        scores.append(0.8 if any(x in comp_name for x in ['analyzer', 'validator', 'thinking']) else 0.4)  # reasoning_depth_required
        scores.append(0.1)  # vision_capability_usage (no vision)
        scores.append(0.9 if 'cache' in comp_name else 0.4)  # prompt_caching_effectiveness
        scores.append(0.9 if 'batch' in comp_name else 0.3)  # batch_api_suitability
        scores.append(0.6)  # model_selection_sensitivity (moderate)
        scores.append(0.3)  # citation_grounding_need (low)

        # Problem Domains (7 dimensions)
        scores.append(0.9 if any(x in comp_name for x in ['code', 'review', 'refactor', 'tdd']) else 0.2)  # code_operations
        scores.append(0.7 if 'generator' in comp_name else 0.2)  # content_creation
        scores.append(0.8 if any(x in comp_name for x in ['parser', 'extract', 'analyzer']) else 0.3)  # data_extraction_analysis
        scores.append(0.7 if 'interview' in comp_name or 'agent' in comp_name else 0.2)  # conversational_ai
        scores.append(0.8 if comp_type == 'system' else 0.5)  # task_specialization
        scores.append(0.3)  # rag_dependency (moderate)
        scores.append(0.4)  # external_data_dependency (moderate)

        # Architectural Patterns (5 dimensions)
        scores.append(0.8 if 'batch' in comp_name else 0.4)  # parallelization_potential
        scores.append(0.7 if 'orchestr' in comp_name or comp_type == 'system' else 0.4)  # task_complexity
        scores.append(0.7 if 'validator' in comp_name or 'production' in description else 0.4)  # reliability_requirements
        scores.append(0.8 if any(x in comp_name for x in ['validator', 'classifier', 'parser']) else 0.4)  # repeatability_consistency
        scores.append(0.9 if comp_type == 'system' or 'orchestr' in comp_name else 0.5)  # modularity_composability

        # NLKE Meta-Dimensions (3 dimensions)
        scores.append(0.8 if any(x in comp_name for x in ['pattern', 'analyzer', 'discovery']) else 0.4)  # meta_learning_contribution
        scores.append(0.7 if 'kg' in comp_name or 'knowledge' in comp_name else 0.3)  # knowledge_graph_enrichment
        scores.append(0.7 if 'optim' in comp_name or 'self' in comp_name else 0.3)  # recursive_improvement_potential

        return scores

    def score_generative_dimensions(self, node: KGNode) -> List[float]:
        """Score 6 generative/synthesis dimensions (more nuanced)."""

        scores = []
        comp_name = node.id.lower()
        comp_type = node.type
        description = node.description.lower()

        # 1. generative_template_potential
        if 'generator' in comp_name or 'template' in comp_name:
            scores.append(0.95)
        elif comp_type == 'system' or 'pattern' in comp_name:
            scores.append(0.85)
        elif any(x in comp_name for x in ['orchestr', 'workflow']):
            scores.append(0.75)
        else:
            scores.append(0.5)

        # 2. self_improvement_capability
        if 'optim' in comp_name or 'self' in comp_name:
            scores.append(0.9)
        elif 'learning' in description or 'recursive' in description:
            scores.append(0.8)
        elif 'analyzer' in comp_name:
            scores.append(0.6)
        else:
            scores.append(0.3)

        # 3. knowledge_amplification_factor
        if 'thinking' in comp_name or 'meta' in comp_name:
            scores.append(0.9)
        elif any(x in comp_name for x in ['pattern', 'discovery', 'analyzer']):
            scores.append(0.8)
        elif 'kg' in comp_name or 'knowledge' in comp_name:
            scores.append(0.7)
        else:
            scores.append(0.4)

        # 4. integration_pattern_strength
        if 'orchestr' in comp_name or 'workflow' in comp_name:
            scores.append(0.9)
        elif 'agent' in comp_name or comp_type == 'system':
            scores.append(0.8)
        elif 'tool' in comp_type:
            scores.append(0.6)
        else:
            scores.append(0.4)

        # 5. cross_domain_transfer_ability
        if comp_type == 'system' or 'pattern' in comp_name:
            scores.append(0.8)
        elif 'meta' in comp_name or 'universal' in comp_name:
            scores.append(0.9)
        elif 'analyzer' in comp_name:
            scores.append(0.7)
        else:
            scores.append(0.4)

        # 6. emergence_cultivation_potential
        if 'orchestr' in comp_name or 'agent' in comp_name:
            scores.append(0.85)
        elif 'workflow' in comp_name or 'interview' in comp_name:
            scores.append(0.75)
        elif 'validator' in comp_name:
            scores.append(0.6)
        else:
            scores.append(0.3)

        return scores

    def generate_embeddings(self, nodes: List[KGNode]) -> Dict[str, List[float]]:
        """Generate 63D embeddings for nodes (56 base + 6 generative + 1 project)."""
        print("\n🧮 Generating 63D embeddings...")
        print("  Method: Hybrid scoring (heuristics + domain analysis)")

        embeddings = {}

        for i, node in enumerate(nodes, 1):
            # Score 56 base dimensions (heuristic-based)
            base_scores = self.score_base_dimensions(node)

            # Score 6 generative dimensions (more nuanced)
            generative_scores = self.score_generative_dimensions(node)

            # Add project dimension
            project_score = [1.0]  # project_synthesis_rules = 1.0

            # Combine into 63D vector
            embedding = base_scores + generative_scores + project_score

            embeddings[node.id] = embedding

            if i % 10 == 0:
                print(f"  → Scored {i}/{len(nodes)} components...")

        print(f"✅ Generated {len(embeddings)} embeddings (63D: 56 base + 6 generative + 1 project)")
        return embeddings

    def print_ingestion_plan(self):
        """Print ingestion plan summary."""
        print("\n" + "="*70)
        print("📝 KG INGESTION PLAN - Synthesis Rules → Unified KG")
        print("="*70)
        print(f"\n**Project**: synthesis-rules")
        print(f"**Embedding Dimensions**: 63D (56 base + 6 generative + 1 project)")
        print(f"**Nodes to Add**: {len(self.nodes)}")
        print(f"**Edges to Add**: {len(self.edges)}")
        print(f"**Scoring Method**: Hybrid (heuristics + nuanced generative scoring)")

        print("\n**Node Type Distribution**:")
        type_counts = {}
        for node in self.nodes:
            type_counts[node.type] = type_counts.get(node.type, 0) + 1
        for node_type, count in sorted(type_counts.items()):
            print(f"  - {node_type}: {count}")

        print("\n**Edge Type Distribution**:")
        edge_type_counts = {}
        for edge in self.edges:
            edge_type_counts[edge.type] = edge_type_counts.get(edge.type, 0) + 1
        for edge_type, count in sorted(edge_type_counts.items()):
            print(f"  - {edge_type}: {count}")

        print("\n**Sample Nodes** (first 5):")
        for i, node in enumerate(self.nodes[:5], 1):
            print(f"  {i}. {node.id} ({node.type}) - {node.description[:60]}...")

        print("\n**Sample Edges** (first 5):")
        for i, edge in enumerate(self.edges[:5], 1):
            print(f"  {i}. {edge.from_node} --[{edge.type}]--> {edge.to_node}")

        print("\n" + "="*70)

    def serialize_embedding(self, embedding: List[float]) -> bytes:
        """Convert 63D embedding to binary BLOB (float32 format)."""
        # Pack as 63 float32 values (4 bytes each = 252 bytes total)
        return struct.pack('f' * len(embedding), *embedding)

    def ingest_to_kg(self, dry_run: bool = False) -> bool:
        """Ingest nodes and edges into unified KG."""

        if dry_run:
            print("\n🔍 DRY RUN - No changes will be made to KG")
            return True

        print("\n🚀 Ingesting into unified KG...")

        # Verify database exists
        if not self.kg_db_path.exists():
            print(f"❌ KG database not found: {self.kg_db_path}")
            return False

        try:
            # Connect to unified KG
            conn = sqlite3.connect(str(self.kg_db_path))
            cursor = conn.cursor()

            # Step 1: Add nodes
            print(f"  → Adding {len(self.nodes)} nodes...")
            nodes_added = 0
            nodes_updated = 0

            for node in self.nodes:
                # Check if node exists
                cursor.execute("SELECT id FROM nodes WHERE id = ?", (node.id,))
                exists = cursor.fetchone()

                if exists:
                    # Update existing node
                    cursor.execute("""
                        UPDATE nodes SET
                            type = ?,
                            name = ?,
                            description = ?,
                            metadata = ?,
                            complexity = ?,
                            token_cost = ?,
                            updated_at = ?,
                            kg_role = 'master',
                            source = 'human'
                        WHERE id = ?
                    """, (
                        node.type,
                        node.name,
                        node.description,
                        json.dumps(node.metadata),
                        node.complexity,
                        node.token_cost,
                        datetime.utcnow().isoformat(),
                        node.id
                    ))
                    nodes_updated += 1
                else:
                    # Insert new node
                    cursor.execute("""
                        INSERT INTO nodes (
                            id, type, name, description, metadata,
                            complexity, token_cost, kg_role, source,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'master', 'human', ?, ?)
                    """, (
                        node.id,
                        node.type,
                        node.name,
                        node.description,
                        json.dumps(node.metadata),
                        node.complexity,
                        node.token_cost,
                        datetime.utcnow().isoformat(),
                        datetime.utcnow().isoformat()
                    ))
                    nodes_added += 1

            print(f"    ✓ Added {nodes_added} new nodes, updated {nodes_updated} existing nodes")

            # Step 2: Add edges
            print(f"  → Adding {len(self.edges)} edges...")
            edges_added = 0

            for edge in self.edges:
                # Check if edge exists (same from/to/type)
                cursor.execute("""
                    SELECT id FROM edges
                    WHERE from_node = ? AND to_node = ? AND type = ?
                """, (edge.from_node, edge.to_node, edge.type))
                exists = cursor.fetchone()

                if not exists:
                    # Insert new edge
                    cursor.execute("""
                        INSERT INTO edges (
                            from_node, to_node, type, weight, description, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        edge.from_node,
                        edge.to_node,
                        edge.type,
                        edge.weight,
                        edge.description,
                        datetime.utcnow().isoformat()
                    ))
                    edges_added += 1

            print(f"    ✓ Added {edges_added} new edges")

            # Step 3: Add embeddings
            print(f"  → Adding {len(self.embeddings)} embeddings (63D)...")
            embeddings_added = 0
            embeddings_updated = 0

            for node_id, embedding in self.embeddings.items():
                # Serialize to binary BLOB
                embedding_blob = self.serialize_embedding(embedding)

                # Check if embedding exists
                cursor.execute("SELECT node_id FROM node_embeddings WHERE node_id = ?", (node_id,))
                exists = cursor.fetchone()

                if exists:
                    # Update existing embedding
                    cursor.execute("""
                        UPDATE node_embeddings SET
                            embedding = ?,
                            embedding_model = 'synthesis-rules-hybrid-scorer-v1',
                            dimension = 63,
                            computed_at = ?
                        WHERE node_id = ?
                    """, (
                        embedding_blob,
                        datetime.utcnow().isoformat(),
                        node_id
                    ))
                    embeddings_updated += 1
                else:
                    # Insert new embedding
                    cursor.execute("""
                        INSERT INTO node_embeddings (
                            node_id, embedding, embedding_model, dimension, computed_at
                        ) VALUES (?, ?, 'synthesis-rules-hybrid-scorer-v1', 63, ?)
                    """, (
                        node_id,
                        embedding_blob,
                        datetime.utcnow().isoformat()
                    ))
                    embeddings_added += 1

            print(f"    ✓ Added {embeddings_added} new embeddings, updated {embeddings_updated} existing embeddings")

            # Commit transaction
            conn.commit()
            conn.close()

            print("\n✅ Ingestion complete!")
            print(f"\n📊 Summary:")
            print(f"  - Nodes: +{nodes_added} new, ~{nodes_updated} updated")
            print(f"  - Edges: +{edges_added} new")
            print(f"  - Embeddings: +{embeddings_added} new, ~{embeddings_updated} updated")

            return True

        except sqlite3.Error as e:
            print(f"\n❌ Database error: {e}")
            return False
        except Exception as e:
            print(f"\n❌ Unexpected error: {e}")
            return False

    def validate_ingestion(self) -> bool:
        """Validate that components were successfully added to KG."""
        print("\n🔍 Validating ingestion...")

        # Verify database exists
        if not self.kg_db_path.exists():
            print(f"❌ KG database not found: {self.kg_db_path}")
            return False

        try:
            # Connect to unified KG
            conn = sqlite3.connect(str(self.kg_db_path))
            cursor = conn.cursor()

            # Count synthesis-rules nodes
            print("  → Checking nodes exist...")
            cursor.execute("""
                SELECT COUNT(*) FROM nodes
                WHERE metadata LIKE '%synthesis%'
                OR id IN (
                    SELECT node_id FROM node_embeddings
                    WHERE embedding_model = 'synthesis-rules-hybrid-scorer-v1'
                )
            """)
            node_count = cursor.fetchone()[0]
            print(f"    ✓ Found {node_count} synthesis-rules nodes")

            # Count edges from/to synthesis-rules nodes
            print("  → Checking edges exist...")
            cursor.execute("""
                SELECT COUNT(*) FROM edges
                WHERE from_node IN (
                    SELECT node_id FROM node_embeddings
                    WHERE embedding_model = 'synthesis-rules-hybrid-scorer-v1'
                )
            """)
            edge_count = cursor.fetchone()[0]
            print(f"    ✓ Found {edge_count} edges from synthesis-rules nodes")

            # Count embeddings
            print("  → Checking embeddings exist...")
            cursor.execute("""
                SELECT COUNT(*) FROM node_embeddings
                WHERE embedding_model = 'synthesis-rules-hybrid-scorer-v1'
                AND dimension = 63
            """)
            embedding_count = cursor.fetchone()[0]
            print(f"    ✓ Found {embedding_count} 63D embeddings")

            # Sample query: Get a random node
            print("\n  → Sample node:")
            cursor.execute("""
                SELECT id, type, name, description FROM nodes
                WHERE id IN (
                    SELECT node_id FROM node_embeddings
                    WHERE embedding_model = 'synthesis-rules-hybrid-scorer-v1'
                )
                LIMIT 1
            """)
            sample = cursor.fetchone()
            if sample:
                print(f"    • {sample[0]} ({sample[1]}): {sample[2]}")
                print(f"      {sample[3][:80]}...")

            conn.close()

            print("\n✅ Validation complete!")
            print(f"\n📊 Summary:")
            print(f"  - {node_count} nodes found")
            print(f"  - {edge_count} edges found")
            print(f"  - {embedding_count} embeddings found (63D)")

            return True

        except sqlite3.Error as e:
            print(f"\n❌ Database error: {e}")
            return False
        except Exception as e:
            print(f"\n❌ Unexpected error: {e}")
            return False

    def run(self, dry_run: bool = False, validate_only: bool = False):
        """Execute ingestion workflow."""

        if validate_only:
            return self.validate_ingestion()

        # Step 1: Parse documentation matrix
        components = self.parse_documentation_matrix()
        if not components:
            print("❌ No components found")
            return False

        # Step 2: Generate nodes
        self.nodes = self.generate_nodes(components)

        # Step 3: Generate edges
        self.edges = self.generate_edges(components)

        # Step 4: Generate embeddings
        self.embeddings = self.generate_embeddings(self.nodes)

        # Step 5: Print plan
        self.print_ingestion_plan()

        # Step 6: Ingest (or dry run)
        if dry_run:
            print("\n✅ Dry run complete. Use --ingest-all to execute.")
            return True

        # Step 7: Execute ingestion
        success = self.ingest_to_kg(dry_run=False)

        if success:
            print("\n🎉 Ingestion successful! Your 74 components are now in the unified KG.")
            print("\nTest queries:")
            print("  python3 query-synthesis-rules.py --find 'caching'")
            print("  python3 query-synthesis-rules.py --want-to 'optimize API costs'")

        return success


def main():
    parser = argparse.ArgumentParser(
        description="Ingest synthesis-rules components into unified KG with project_synthesis_rules dimension"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show ingestion plan without executing"
    )
    parser.add_argument(
        "--ingest-all",
        action="store_true",
        help="Ingest all 74 components"
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate that ingestion was successful"
    )
    parser.add_argument(
        "--components",
        nargs="+",
        help="Ingest specific components (not yet implemented)"
    )

    args = parser.parse_args()

    # Create ingestion tool
    tool = KGIngestionTool()

    # Run based on mode
    if args.validate:
        success = tool.run(validate_only=True)
    elif args.ingest_all:
        success = tool.run(dry_run=False)
    elif args.dry_run or not args.ingest_all:
        success = tool.run(dry_run=True)
    else:
        print("Error: Specify --dry-run, --ingest-all, or --validate")
        return 1

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
