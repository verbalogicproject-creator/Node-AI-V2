# Miner and project-graph command reference

This is the operator reference for the Node AI miner, embedding, retrieval, and
evaluation tools. It records every shipped entry point in this suite, its input,
its persisted output, optional dependencies, and its limits. The dated
Production Studio reports remain benchmark evidence; this file describes the
current reusable Node AI surface.

## Storage and safety contract

All miners read source graphs through `UniversalGraphAdapter`, which opens
SQLite source files in read-only mode. They write only to the results database
selected by `--results-db`. Always pass an explicit project-owned results path;
the historical default is the shared `extra/kgs/miner_results.db`.

Each run creates a unique `miner_runs.run_id` and writes its detail rows under
that ID. Re-running a miner appends a new run. It does not replace the source
graph or silently activate the new state for external consumers.

The tools are offline except for two explicitly enabled retrieval stages:
`miner_retriever.py` can call the configured localhost reranker, and its
`--generate` path can call a configured local generation endpoint. The
individual miners do not make provider or internet requests.

Use a disposable or backed-up results database while evaluating a new graph.
A successful SQLite write proves storage integrity; it does not prove retrieval
quality, freshness, complete node coverage, or suitability for activation.

## Common command forms

Most single-graph miners use:

```sh
python tools/TOOL.py --kg /absolute/path/source.db \
  --results-db /absolute/path/project-miner-results.db
```

The general miners also expose `--all`, which scans the configured shared KG
directory. Inspect each tool's current parser before automation:

```sh
python tools/TOOL.py --help
```

`cross_kg_bridge_miner.py` takes `--kgs-dir` instead of `--kg`. The source
directory should contain only the graph files intended for that federation run.

## Complete miner and embedder inventory

| Entry point | Capability | Input requirement | Results tables | Extra dependency / explicit unavailable state |
|---|---|---|---|---|
| `anomaly_miner.py` | Orphans, self-loops, duplicate names, broken edges, null names, singleton components, health score | Any adapter-supported graph | `anomalies_summary`, `anomaly_entries` | NetworkX |
| `code_structure_miner.py` | Type histograms, type-to-type edges, symbol hubs, optional document coverage | Graph with useful node types | `code_type_histogram`, `code_type_edges`, `code_hub_symbols`, `code_doc_coverage` | Returns empty optional sections when document joins are absent |
| `community_miner.py` | Seeded Louvain partitions, modularity, representatives, community bridges | Non-empty adapter-supported graph | `community_partitions`, `community_bridges`, `community_node_membership` | NetworkX |
| `cross_kg_bridge_miner.py` | Same-name concepts across two or more graphs and per-graph bridge coverage | Directory of adapter-supported `.db` files | `cross_kg_bridges`, `cross_kg_run_index` | Skips unreadable/unsupported files; review name normalization before treating a bridge as identity |
| `design_token_embed_16d.py` | Stable 16-D design-token vectors for shingle, role, theme, and color signals | Nodes typed `design_token` | `design_token_embed_16d` | Standard library; zero matching nodes is valid |
| `embedding_cluster_miner.py` | Cosine clusters, near-duplicates, outliers, centroids | Source graph containing a supported embedding table | `embedding_clusters`, `embedding_near_duplicates`, `embedding_outliers` | NumPy; reports `no embeddings table found` when unsupported |
| `fts_topic_miner.py` | FTS vocabulary, IDF terms, co-occurrence, topic components | SQLite graph with an FTS5 table and readable base text | `fts_vocabulary`, `fts_term_cooccurrence`, `fts_topics` | NetworkX; reports `no FTS5 table detected` when absent |
| `graph_motif_miner.py` | Triangles, wedges, hubs, approximate four-cycles, bounded cliques | Any adapter-supported graph | `motif_summary`, `motif_participants` | NetworkX; cost grows with graph density |
| `named_attribute_70d.py` | Rule-based 70-D interpretable vectors spanning structural, role, concept, trust, design, benchmark, and external signals | Adapter-supported nodes; intended schema is documented in `PRODUCTION_STUDIO_EMBEDDING_DIMENSIONS.md` | `named_attribute_70d` | Standard library; vectors are normalized, while only the strongest raw dimensions are separately retained |
| `node2vec_embedding_miner.py` | Seeded 128-D DeepWalk-style neighborhood vectors | Non-empty connected or partially connected graph | `node2vec_embed_128d` | NumPy; CPU and memory cost scale with walks and graph size |
| `semantic_dimension_miner.py` | Deterministic named heuristic dimensions for cost, capability, quality, workflow, and project signals | Any adapter-supported graph | `semantic_node_dims` | Standard library; heuristic scores are features, not learned truth |
| `session_entity_miner.py` | Session sizes, entity co-occurrence, lifecycle span, dominant entities | A recognized session-to-entity join schema | `session_entity_pairs`, `session_summaries`, `entity_lifecycles` | Reports `no session→entity join detected` when unsupported |
| `structural_embedding_miner.py` | Seeded 50-D random-projection vectors from node text, type, group, and neighbor features | Any adapter-supported graph | `structural_embed_50d` | Standard library; query projection must use the same vocabulary and seed |
| `tool_signature_embed_24d.py` | 24-D tool-field cardinality/type and declared side-effect vectors | `tool` nodes linked to `tool_field` nodes by `has_field` | `tool_signature_embed_24d` | Standard library; the side-effect map is curated and incomplete for unknown tool names |
| `topology_miner.py` | Centrality, HITS, clustering, degree, gravity, tension, provenance defaults, bridge weight | Any adapter-supported graph | `topology_node_metrics` | NetworkX; centrality work can be expensive on large graphs |
| `usage_pattern_miner.py` | Frequent items, keyword pairs, sequences, and mode distribution across known log schemas | A recognized session/log database | `usage_frequent_items`, `usage_sequences`, `usage_pair_cooccurrence` | Reports `no log-store tables detected` when unsupported |

`base_miner.py` is the shared implementation substrate. It is importable
library code rather than an operational miner command.

## Retrieval, migration, and evaluation

`miner_retriever.py` is the internal hybrid engine. Its available legs are
FTS5 BM25, structural-vector cosine search, topology scoring and neighbor
expansion, BM25-seeded node2vec expansion, weighted reciprocal-rank fusion, and
optional local BGE reranking. FAISS accelerates structural search and is
required for node2vec retrieval; when absent, diagnostics report the fallback
and disabled leg. Use `--results-db` to select the derived-state store and
`--no-dense`, `--no-graph`, `--no-n2v`, `--no-graph-expand`, or
`--no-rerank` to disable stages. The four fusion weights are separately
configurable. `--json` emits evidence-bearing hits. `--generate` adds the
optional local answer stage; inspect `--task`, `--model`, `--endpoint`,
`--no-stream`, and `--max-tokens` before use.

External projects use `project_graph_query.py` and its versioned stdin/stdout
contract documented in `PRODUCTION_STUDIO_BOUNDARY.md`. The adapter hashes the
graph and results database, bounds requests, exposes per-stage diagnostics, and
fails closed on derived state unless generation lineage is explicitly verified.

`migrate_project_embedding_state.py` separates the five embedding-table
families and their runs from a combined results database into a derived-state
database and a run ledger. It requires distinct source, destination, and ledger
paths; opens the source read-only; and marks migrated snapshots
`migration-unverified`. Migration is data organization, not index
qualification.

`evaluate_project_graph.py` runs a versioned labeled fixture over the fixed
Production Studio domain filenames and the `bm25`, `structural`, `graph`,
`node2vec`, and `full` configurations. It reports recall, reciprocal rank,
citation correctness, required-path completion, unsupported confident hits,
latency, failures, and observed evidence sources. Use `--project-root`,
`--kg-dir`, `--results-db`, `--fixture`, `--configs`, `--json`, and
`--markdown` to make every input and output explicit.

## Reproducibility and update checklist

Structural projection uses a fixed seed; node2vec walk generation and NumPy
training use fixed seeds; design-token shingle buckets use SHA-256 rather than
Python's process-randomized hash. Reproducibility still requires the exact
source graph bytes, tool revision, dependency versions, parameters, and result
schema.

When changing this suite:

1. Preserve the previous graph, results database, fixture, and raw report by
   digest before comparing behavior.
2. Update this inventory and the affected tool's `--help` output.
3. Keep source graphs read-only and write new derived state under a new run ID.
4. Record generation-time graph identity and complete expected node coverage
   before marking lineage `verified`.
5. Run the focused boundary tests, every affected miner on a disposable graph,
   the full offline Node AI suite, and `git diff --check`.
6. Compare the versioned evaluation report with the stored baseline, including
   regressions and unsupported-query behavior.
7. Pause for manual approval before activating derived state, running live
   provider comparisons, publishing, committing, or releasing when the active
   plan defines that gate.
