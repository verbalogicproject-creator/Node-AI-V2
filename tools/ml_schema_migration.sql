-- ML Schema Migration for Node AI REPL
-- Adds 6 tables for ML-powered features (Week 3-4)
--
-- Tables:
--   1. interaction_log      - User query sequences for learning
--   2. lsh_buckets          - LSH index for <50ms semantic search
--   3. node_transitions     - Markov chain for next-node prediction
--   4. association_rules    - Apriori pattern mining results
--   5. query_synonyms       - Learned query refinements
--   6. umap_coordinates     - 2D visualization coordinates
--
-- Design principle: Dimensional awareness (track source_kg where relevant)
-- Date: December 5, 2025

-- ============================================================
-- Table 1: interaction_log
-- Purpose: Track user queries and interactions for learning
-- ============================================================

CREATE TABLE IF NOT EXISTS interaction_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    timestamp REAL NOT NULL,  -- Unix timestamp for precise timing
    command_type TEXT NOT NULL,  -- 'query', 'traverse', 'compose', etc.
    query_text TEXT,  -- User's search term
    result_count INTEGER,  -- Number of results returned
    top_result_id TEXT,  -- ID of top result (if user clicked/selected)
    dimension_filter TEXT,  -- If user filtered by source_kg
    search_mode TEXT,  -- 'keyword', 'semantic', 'hybrid'
    latency_ms INTEGER,  -- Query execution time in milliseconds
    user_action TEXT,  -- 'clicked', 'refined', 'ignored', 'navigated'

    -- Learning features
    refinement_pattern TEXT,  -- How user refined query (if applicable)
    session_context TEXT,  -- Previous queries in session (JSON array)

    -- Dimensional tracking
    result_dimensions TEXT,  -- Which dimensions (source_kg) results came from (JSON)
    cross_dimensional BOOLEAN DEFAULT 0,  -- Did results span multiple dimensions?

    FOREIGN KEY (top_result_id) REFERENCES nodes(id)
);

CREATE INDEX IF NOT EXISTS idx_interaction_session ON interaction_log(session_id);
CREATE INDEX IF NOT EXISTS idx_interaction_timestamp ON interaction_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_interaction_command ON interaction_log(command_type);
CREATE INDEX IF NOT EXISTS idx_interaction_dimension ON interaction_log(dimension_filter);

-- ============================================================
-- Table 2: lsh_buckets
-- Purpose: LSH (Locality Sensitive Hashing) index for O(1) similarity search
-- ============================================================

CREATE TABLE IF NOT EXISTS lsh_buckets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL,
    hash_table_id INTEGER NOT NULL,  -- Multiple hash tables for accuracy (default: 5)
    bucket_id TEXT NOT NULL,  -- LSH hash bucket
    embedding_hash TEXT NOT NULL,  -- Quick embedding fingerprint

    -- Dimensional awareness
    source_kg TEXT,  -- Track which dimension this node belongs to
    node_type TEXT,  -- For type-aware hashing

    -- Metadata for search optimization
    created_at REAL NOT NULL,  -- When this LSH entry was created
    access_count INTEGER DEFAULT 0,  -- How often this bucket was queried
    last_accessed REAL,  -- Last query timestamp

    FOREIGN KEY (node_id) REFERENCES nodes(id),
    FOREIGN KEY (source_kg) REFERENCES nodes(source_kg)
);

CREATE INDEX IF NOT EXISTS idx_lsh_bucket ON lsh_buckets(hash_table_id, bucket_id);
CREATE INDEX IF NOT EXISTS idx_lsh_node ON lsh_buckets(node_id);
CREATE INDEX IF NOT EXISTS idx_lsh_dimension ON lsh_buckets(source_kg);
CREATE INDEX IF NOT EXISTS idx_lsh_type ON lsh_buckets(node_type);

-- ============================================================
-- Table 3: node_transitions
-- Purpose: Markov chain transition probabilities for next-node prediction
-- ============================================================

CREATE TABLE IF NOT EXISTS node_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_node_id TEXT NOT NULL,
    to_node_id TEXT NOT NULL,

    -- Transition probability
    transition_count INTEGER DEFAULT 1,  -- How many times this transition occurred
    transition_probability REAL,  -- P(to_node | from_node)

    -- Dimensional tracking
    from_dimension TEXT,  -- source_kg of from_node
    to_dimension TEXT,  -- source_kg of to_node
    cross_dimensional BOOLEAN AS (from_dimension != to_dimension) STORED,

    -- Contextual transitions
    via_edge_type TEXT,  -- Which edge type was traversed (if applicable)
    context_query TEXT,  -- What query led to this transition

    -- Learning metadata
    last_updated REAL NOT NULL,  -- When probability was last recalculated
    confidence REAL,  -- Confidence in this transition (0-1)

    FOREIGN KEY (from_node_id) REFERENCES nodes(id),
    FOREIGN KEY (to_node_id) REFERENCES nodes(id),
    UNIQUE(from_node_id, to_node_id, via_edge_type)
);

CREATE INDEX IF NOT EXISTS idx_transition_from ON node_transitions(from_node_id);
CREATE INDEX IF NOT EXISTS idx_transition_to ON node_transitions(to_node_id);
CREATE INDEX IF NOT EXISTS idx_transition_cross ON node_transitions(cross_dimensional);
CREATE INDEX IF NOT EXISTS idx_transition_prob ON node_transitions(transition_probability DESC);

-- ============================================================
-- Table 4: association_rules
-- Purpose: Apriori algorithm results - patterns in node co-occurrence
-- ============================================================

CREATE TABLE IF NOT EXISTS association_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT UNIQUE NOT NULL,  -- Hash of antecedent + consequent

    -- Association rule: {antecedent} → {consequent}
    antecedent TEXT NOT NULL,  -- JSON array of node IDs (e.g., ["node1", "node2"])
    consequent TEXT NOT NULL,  -- JSON array of node IDs (e.g., ["node3"])

    -- Apriori metrics
    support REAL NOT NULL,  -- P(antecedent ∪ consequent)
    confidence REAL NOT NULL,  -- P(consequent | antecedent)
    lift REAL NOT NULL,  -- confidence / P(consequent) - measures correlation

    -- Dimensional pattern analysis
    antecedent_dimensions TEXT,  -- Which dimensions antecedent nodes come from (JSON)
    consequent_dimensions TEXT,  -- Which dimensions consequent nodes come from (JSON)
    cross_dimensional BOOLEAN DEFAULT 0,  -- Does pattern span dimensions?

    -- Pattern metadata
    transaction_count INTEGER NOT NULL,  -- How many query sessions exhibited this pattern
    first_observed REAL NOT NULL,  -- When this pattern was first discovered
    last_observed REAL NOT NULL,  -- When this pattern was last seen

    -- Filtering
    min_support REAL,  -- Minimum support threshold used
    min_confidence REAL,  -- Minimum confidence threshold used

    -- Human-readable description (generated)
    description TEXT,  -- "Users who query X also query Y"
    pattern_type TEXT  -- 'within_dimension', 'cross_dimension', 'abstraction_jump'
);

CREATE INDEX IF NOT EXISTS idx_association_confidence ON association_rules(confidence DESC);
CREATE INDEX IF NOT EXISTS idx_association_lift ON association_rules(lift DESC);
CREATE INDEX IF NOT EXISTS idx_association_cross ON association_rules(cross_dimensional);
CREATE INDEX IF NOT EXISTS idx_association_type ON association_rules(pattern_type);

-- ============================================================
-- Table 5: query_synonyms
-- Purpose: Learn query refinements and synonyms from user behavior
-- ============================================================

CREATE TABLE IF NOT EXISTS query_synonyms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_query TEXT NOT NULL,
    refined_query TEXT NOT NULL,

    -- Learning metrics
    refinement_count INTEGER DEFAULT 1,  -- How many times this refinement occurred
    success_rate REAL,  -- % of times refined query had better results
    avg_latency_improvement_ms INTEGER,  -- Average speed improvement

    -- Dimensional context
    dimension_context TEXT,  -- Which dimension(s) this synonym applies to (JSON)
    works_cross_dimensional BOOLEAN DEFAULT 1,  -- Does this synonym work across all dimensions?

    -- Semantic relationship
    relationship_type TEXT,  -- 'synonym', 'expansion', 'narrowing', 'correction'
    semantic_distance REAL,  -- How similar are the queries (0-1, requires embeddings)

    -- Metadata
    first_learned REAL NOT NULL,
    last_used REAL,
    user_accepted BOOLEAN DEFAULT 0,  -- Did user click on suggestion?
    auto_suggest BOOLEAN DEFAULT 1,  -- Should we auto-suggest this refinement?

    UNIQUE(original_query, refined_query)
);

CREATE INDEX IF NOT EXISTS idx_synonym_original ON query_synonyms(original_query);
CREATE INDEX IF NOT EXISTS idx_synonym_refined ON query_synonyms(refined_query);
CREATE INDEX IF NOT EXISTS idx_synonym_success ON query_synonyms(success_rate DESC);
CREATE INDEX IF NOT EXISTS idx_synonym_auto ON query_synonyms(auto_suggest);

-- ============================================================
-- Table 6: umap_coordinates
-- Purpose: Store 2D UMAP projections for visualization
-- ============================================================

CREATE TABLE IF NOT EXISTS umap_coordinates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT UNIQUE NOT NULL,

    -- 2D coordinates (reduced from 63D embeddings)
    x REAL NOT NULL,
    y REAL NOT NULL,

    -- Clustering metadata
    cluster_id INTEGER,  -- DBSCAN or K-means cluster assignment
    cluster_label TEXT,  -- Human-readable cluster name

    -- Dimensional coloring
    source_kg TEXT,  -- For color-coding by dimension
    node_type TEXT,  -- For color-coding by type

    -- Visualization hints
    is_central BOOLEAN DEFAULT 0,  -- Is this a cluster centroid?
    is_outlier BOOLEAN DEFAULT 0,  -- Is this an outlier node?
    density REAL,  -- Local density (for size scaling in viz)

    -- Metadata
    embedding_version INTEGER DEFAULT 1,  -- Which Node2Vec version generated this
    computed_at REAL NOT NULL,

    FOREIGN KEY (node_id) REFERENCES nodes(id)
);

CREATE INDEX IF NOT EXISTS idx_umap_node ON umap_coordinates(node_id);
CREATE INDEX IF NOT EXISTS idx_umap_cluster ON umap_coordinates(cluster_id);
CREATE INDEX IF NOT EXISTS idx_umap_dimension ON umap_coordinates(source_kg);
CREATE INDEX IF NOT EXISTS idx_umap_spatial ON umap_coordinates(x, y);  -- Spatial queries

-- ============================================================
-- Migration metadata
-- ============================================================

CREATE TABLE IF NOT EXISTS schema_migrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    migration_name TEXT UNIQUE NOT NULL,
    applied_at REAL NOT NULL,
    version TEXT NOT NULL
);

INSERT OR IGNORE INTO schema_migrations (migration_name, applied_at, version)
VALUES ('ml_schema_migration', strftime('%s', 'now'), '1.0.0');

-- ============================================================
-- Verification queries
-- ============================================================

-- Count tables created
SELECT COUNT(*) as ml_tables_created FROM sqlite_master
WHERE type='table' AND name IN (
    'interaction_log',
    'lsh_buckets',
    'node_transitions',
    'association_rules',
    'query_synonyms',
    'umap_coordinates'
);

-- List all indexes created
SELECT name, tbl_name FROM sqlite_master
WHERE type='index' AND name LIKE 'idx_%'
ORDER BY tbl_name, name;
