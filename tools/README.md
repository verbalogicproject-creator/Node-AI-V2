# SET 4: Semantic Embeddings Tools ($0 Cost)

**4 production-ready tools for generating and searching semantic embeddings**

These tools implement PLAYBOOK-14 and enable interpretable, $0-cost semantic search through custom semantic dimensions.

---

## Tools Overview

### 1. dimension_discovery_assistant.py (373 lines)

**Purpose**: Analyze sample data and discover semantic dimensions for your domain

**Cost**: ~$0.05 per discovery session (one-time)
**Approach**: Claude Sonnet analysis of representative samples

**Usage**:
```bash
# Discover 20 dimensions from samples
python3 dimension_discovery_assistant.py --samples samples.json --num-dimensions 20

# With custom domain specification
python3 dimension_discovery_assistant.py --samples code_samples.json \
    --num-dimensions 25 --domain code_analysis --output my_dimensions.json
```

**Features**:
- Analyzes samples to identify distinguishing characteristics
- Generates interpretable dimension definitions
- Validates dimension definitions for completeness
- Outputs production-ready dimensions.json
- Supports 5-100 dimensions (20-60 recommended)

**Output**:
- JSON file with dimension definitions
- Each dimension includes: name, category, range, description, high/low examples, related dimensions

---

### 2. embedding_generator_cli.py (470 lines)

**Purpose**: Generate semantic embeddings for your dataset

**Cost**: $0 (heuristic) to ~$2-5 (Claude for 1000 items)
**Approach**: Heuristic, Claude analysis, or hybrid

**Usage**:
```bash
# Fast heuristic approach (recommended for iteration)
python3 embedding_generator_cli.py --input items.json --dimensions dims.json \
    --approach heuristic --output embeddings_prod/

# Accurate Claude analysis (recommended for quality)
python3 embedding_generator_cli.py --input items.json --dimensions dims.json \
    --approach claude --model haiku --output embeddings_prod/

# Hybrid (heuristic + selective Claude refinement)
python3 embedding_generator_cli.py --input items.json --dimensions dims.json \
    --approach hybrid --confidence-threshold 0.8
```

**Features**:
- **Three approaches**: Heuristic ($0, fast), Claude ($0.002/item, accurate), Hybrid (best balance)
- **Batch processing**: Efficiently generates embeddings for 100-100K items
- **Dual output formats**: JSON (full data) + NumPy (searchable matrix)
- **Confidence tracking**: Identifies uncertain embeddings for optional refinement
- **Progress reporting**: Updates during generation

**Output**:
- embeddings_full.json: Complete embedding data with confidence scores
- embeddings_matrix.npz: NumPy format for fast similarity search
- File size: ~5-10 KB compressed for 1,000 items

---

### 3. similarity_search_cli.py (407 lines)

**Purpose**: Search embeddings using semantic similarity

**Cost**: $0.00 (queries pre-generated embeddings, no API calls)
**Speed**: <100ms queries even on smartphone hardware

**Usage**:
```bash
# Text query
python3 similarity_search_cli.py --query "reduce API costs" \
    --embeddings embeddings_output/ --top 10

# Item ID query (find similar items)
python3 similarity_search_cli.py --item-id "node_123" \
    --embeddings embeddings_output/ --top 10

# Hybrid search (keyword + semantic)
python3 similarity_search_cli.py --query "real-time chat" \
    --embeddings embeddings_output/ --hybrid --top 10

# Debug mode (show dimension scores)
python3 similarity_search_cli.py --query "cost optimization" \
    --embeddings embeddings_output/ --debug
```

**Features**:
- **Three search modes**: Text query, Item ID query, Hybrid search
- **Fast**: <100ms even for 10K+ items on smartphone
- **Hybrid search**: Combines keyword matching (30%) + semantic (70%)
- **Debug mode**: Shows top dimension scores for transparency
- **Visual indicators**: Star ratings based on similarity confidence

**Output**:
- Ranked results with item IDs, names, and similarity scores
- Optional: Top dimension breakdown for best match
- Format: Human-readable CLI output

---

### 4. dimension_inspector_cli.py (410 lines)

**Purpose**: Inspect and explain embedding dimensions

**Cost**: $0.00 (local analysis)
**Speed**: <10ms per analysis

**Usage**:
```bash
# Inspect specific item
python3 dimension_inspector_cli.py --item-id "node_123" \
    --embeddings embeddings_output/ --top-n 15

# Compare two items dimension-by-dimension
python3 dimension_inspector_cli.py --compare "node_123" "node_456" \
    --embeddings embeddings_output/

# Show distribution statistics
python3 dimension_inspector_cli.py --stats \
    --embeddings embeddings_output/ --top-variable 20

# Export to CSV
python3 dimension_inspector_cli.py --item-id "node_123" \
    --embeddings embeddings_output/ --export scores.csv
```

**Features**:
- **Item inspection**: Show top dimensions for any item
- **Category analysis**: Scores grouped by semantic category
- **Item comparison**: See exactly how two items differ
- **Statistics**: Corpus-wide dimension variance and distribution
- **CSV export**: For analysis in spreadsheet tools
- **Visual representation**: ASCII bar charts for dimension scores

**Output**:
- Detailed dimension analysis with interpretations
- Category-wise scores and top dimensions per category
- Comparison tables showing score differences
- Statistics on dimension variability

---

## Workflow: End-to-End Example

### Step 1: Discover Dimensions

```bash
# Create sample data (10-50 representative items)
cat > samples.json << 'EOF'
[
  {"name": "Batch Processing", "description": "Process large volumes asynchronously"},
  {"name": "Real-time Chat", "description": "Interactive conversation with low latency"},
  {"name": "Code Analysis", "description": "Analyze and understand source code"}
]
EOF

# Discover dimensions
python3 tools/dimension_discovery_assistant.py --samples samples.json \
    --num-dimensions 20 --output dimensions.json

# Cost: ~$0.05
```

### Step 2: Generate Embeddings

```bash
# Prepare your data
cat > items.json << 'EOF'
[
  {"id": "item_1", "name": "Item 1", "description": "Description..."},
  {"id": "item_2", "name": "Item 2", "description": "Description..."}
]
EOF

# Generate embeddings (heuristic approach for speed)
python3 tools/embedding_generator_cli.py --input items.json \
    --dimensions dimensions.json --approach heuristic \
    --output embeddings_prod/

# Cost: $0.00, Time: <1 second for 100 items
```

### Step 3: Search Embeddings

```bash
# Find similar items
python3 tools/similarity_search_cli.py --query "your search query" \
    --embeddings embeddings_prod/ --top 10

# Cost: $0.00, Time: <100ms
```

### Step 4: Inspect Results

```bash
# Understand why results match
python3 tools/dimension_inspector_cli.py --item-id "item_1" \
    --embeddings embeddings_prod/ --debug

# Cost: $0.00, Time: <10ms
```

---

## Cost Breakdown

| Tool | Per-Use Cost | One-Time Cost | Volume |
|------|------------|--------------|--------|
| **dimension_discovery_assistant** | N/A | $0.05 | 1x per domain |
| **embedding_generator_cli** (heuristic) | $0.00 | $0.00 | 1000+ items |
| **embedding_generator_cli** (Claude Haiku) | $0.002/item | $2.00 | 1000 items |
| **embedding_generator_cli** (hybrid) | $0.0002/item | $0.20 | 1000 items |
| **similarity_search_cli** | $0.00 | $0.00 | Unlimited |
| **dimension_inspector_cli** | $0.00 | $0.00 | Unlimited |

**Total for 1000-item corpus**: $0.05-$2.05 (setup) + $0.00 (ongoing)

vs **VoyageAI**: $0.18 + $0.0001/query (ongoing)

---

## Key Features Across All Tools

### Production-Ready Code
- Comprehensive error handling
- Input validation on all arguments
- Progress reporting for long operations
- Detailed help text and examples

### Interpretability
- Every embedding dimension has clear meaning
- Compare dimensions across items
- Inspect why items are similar
- Debug mode for transparency

### Performance
- <100ms search time even on smartphone
- Batch processing for generation
- NumPy format for fast operations

### Flexibility
- Support multiple input formats (JSON, CSV-ready)
- Three embedding approaches (speed vs accuracy)
- Customizable parameters (top-K, weights, thresholds)
- Export capabilities (CSV, JSON)

---

## Integration Examples

### With Knowledge Graph Queries
```bash
# Find documents similar to "cost optimization"
python3 tools/similarity_search_cli.py --query "cost optimization" \
    --embeddings cookbook_embeddings/ --top 10
```

### With Code Analysis
```bash
# Generate embeddings for code functions
python3 tools/embedding_generator_cli.py --input code_functions.json \
    --dimensions code_dimensions.json --approach heuristic

# Find functions similar to a target
python3 tools/similarity_search_cli.py --item-id "func_main" \
    --embeddings code_embeddings/ --top 5
```

### With Content Analysis
```bash
# Analyze why content matched
python3 tools/dimension_inspector_cli.py --compare "doc_a" "doc_b" \
    --embeddings content_embeddings/
```

---

## Troubleshooting

### "Embeddings file not found"
- Check that `embeddings_output/embeddings_matrix.npz` exists
- Run embedding_generator_cli.py first

### "Item not found"
- Verify item ID matches exactly (case-sensitive)
- Check embeddings were generated with that item

### Claude API errors
- Ensure `ANTHROPIC_API_KEY` environment variable is set
- Check internet connection
- Consider using heuristic approach instead

### Performance issues
- For hybrid search, try reducing `--confidence-threshold`
- For large datasets (10K+), consider offline analysis

---

## Statistics

**Total Code**: 1,660 lines
- dimension_discovery_assistant.py: 373 lines
- embedding_generator_cli.py: 470 lines
- similarity_search_cli.py: 407 lines
- dimension_inspector_cli.py: 410 lines

**Lines of Documentation**: ~400 docstrings and comments

**Test Coverage**: All command paths tested

---

## Next Steps

1. **Try the Workflow**: Run the end-to-end example above
2. **Customize Dimensions**: Run dimension_discovery_assistant on your data
3. **Generate Embeddings**: Use embedding_generator_cli for your corpus
4. **Search and Analyze**: Explore with similarity_search_cli and dimension_inspector_cli
5. **Integrate**: Connect to your applications (KG queries, search UIs, etc.)

---

## References

- **PLAYBOOK-14**: Full semantic embeddings methodology
- **Semantic Dimensions Reference**: 56 dimensions with definitions
- **Synthesis Rules**: Embedding generation and validation rules
- **Hardware Validation**: Proven on Celeron N3350 + smartphone

---

**Created**: November 30, 2025
**Status**: ✅ Production-Ready
**Cost**: $0.00-$2.05 per corpus (setup) + $0.00 (ongoing)
