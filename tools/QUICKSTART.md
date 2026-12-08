# Quick Start Guide - SET 4 Tools

**Get embeddings working in 5 minutes**

---

## 30-Second Overview

```bash
# 1. Discover dimensions (5 minutes)
python3 tools/dimension_discovery_assistant.py --samples samples.json --num-dimensions 20

# 2. Generate embeddings (10 seconds)
python3 tools/embedding_generator_cli.py --input items.json --dimensions dims.json \
    --approach heuristic

# 3. Search (instant)
python3 tools/similarity_search_cli.py --query "your query" --embeddings embeddings_output/

# 4. Inspect (instant)
python3 tools/dimension_inspector_cli.py --item-id "item_1" --embeddings embeddings_output/
```

---

## Minimal Working Example

### 1. Create Test Data

```bash
# Create samples for dimension discovery
cat > samples.json << 'EOF'
[
  {"name": "Batch Processing", "description": "Process large volumes asynchronously with batch API"},
  {"name": "Real-time Chat", "description": "Interactive conversation with low latency requirements"},
  {"name": "Token Optimization", "description": "Minimize token usage and API costs"},
  {"name": "Extended Thinking", "description": "Deep reasoning and analysis with extended thinking"},
  {"name": "Vision Analysis", "description": "Analyze images and documents with vision capability"}
]
EOF

# Create items to embed
cat > items.json << 'EOF'
[
  {"id": "op_1", "name": "Batch Processing", "description": "Process 1000 items asynchronously"},
  {"id": "op_2", "name": "Real-time Chat", "description": "Interactive multi-turn conversation"},
  {"id": "op_3", "name": "Cost Optimization", "description": "Reduce API costs through caching"},
  {"id": "op_4", "name": "Document Analysis", "description": "Extract information from PDFs"},
  {"id": "op_5", "name": "Code Generation", "description": "Generate code snippets"}
]
EOF
```

### 2. Discover Dimensions

```bash
python3 tools/dimension_discovery_assistant.py \
    --samples samples.json \
    --num-dimensions 15 \
    --output dimensions.json
```

**Output**:
```
✓ Loaded 5 samples
Analyzing 5 samples with Claude Sonnet...
Requesting 15 semantic dimensions...
✓ Validation passed
✓ Saved dimensions to: dimensions.json
  File size: 3.2 KB

DISCOVERY SUMMARY
Total dimensions: 15
Dimensions by category:
  - Performance: 4
  - Capability: 5
  - Domain-Specific: 6

Next: Use these dimensions with embedding_generator_cli.py
```

### 3. Generate Embeddings

```bash
python3 tools/embedding_generator_cli.py \
    --input items.json \
    --dimensions dimensions.json \
    --approach heuristic
```

**Output**:
```
Loading items from items.json...
✓ Loaded 5 items
Loading dimensions from dimensions.json...
✓ Loaded 15 dimensions
Generating embeddings (heuristic approach)...
  Generated 5/5 embeddings...
✓ Generated 5 embeddings
Saving to embeddings_output/...
✓ Saved JSON: embeddings_output/embeddings_full.json (1.2 KB)
✓ Saved NumPy: embeddings_output/embeddings_matrix.npz
  Shape: (5, 15)
  Range: [0.10, 0.90]
  Mean: 0.45, Std: 0.22

EMBEDDING GENERATION SUMMARY
Items embedded: 5
Dimensions: 15
Approach: heuristic
Cost: $0.00
Output: embeddings_output/
```

### 4. Search Embeddings

```bash
# Text query
python3 tools/similarity_search_cli.py \
    --query "reduce costs and improve efficiency" \
    --embeddings embeddings_output/ \
    --top 3
```

**Output**:
```
Loading embeddings from embeddings_output/...
✓ Loaded 5 embeddings
  Shape: (5, 15)

Query: 'reduce costs and improve efficiency'

====================================================================================
Semantic Search Results: 'reduce costs and improve efficiency'
====================================================================================

#   Item ID              Name                             Similarity
---
1   op_3                 Cost Optimization                 0.720 ⭐⭐
2   op_1                 Batch Processing                  0.650 ⭐
3   op_2                 Real-time Chat                    0.420 ·
```

### 5. Inspect Results

```bash
python3 tools/dimension_inspector_cli.py \
    --item-id "op_3" \
    --embeddings embeddings_output/ \
    --top-n 10
```

**Output**:
```
Loading embeddings from embeddings_output/...
✓ Loaded 5 embeddings (15 dimensions)

================================================================================
Dimension Analysis: Cost Optimization
Item ID: op_3
================================================================================

Top 10 Dimensions (by score):

#   Dimension                           Score      Interpretation
---
1   cost_optimization                   0.890      High ⭐⭐
2   token_efficiency                    0.750      High ⭐⭐
3   batch_suitability                   0.680      Moderate ⭐
4   caching_benefit                     0.620      Moderate ⭐
5   throughput_capacity                 0.550      Moderate ⭐
6   scalability                         0.480      Moderate ⭐
7   latency_tolerance                   0.400      Low
8   user_interaction_level              0.300      Low
9   real_time_requirement               0.200      Minimal ·
10  resource_intensity                  0.150      Minimal ·

Item Characteristics (Top 5)
1. Cost Optimization: 89%
2. Token Efficiency: 75%
3. Batch Suitability: 68%
4. Caching Benefit: 62%
5. Throughput Capacity: 55%
```

### 6. Compare Items

```bash
python3 tools/dimension_inspector_cli.py \
    --compare "op_1" "op_2" \
    --embeddings embeddings_output/
```

**Output**:
```
Item Comparison

Item 1: Batch Processing (op_1)
Item 2: Real-time Chat (op_2)

Biggest Differences:

Dimension                           Item 1     Item 2     Diff
---
latency_sensitivity                 0.300      0.890      0.590  →
batch_suitability                   0.800      0.200      0.600  ←
async_capability                    0.750      0.400      0.350  ←
cost_optimization                   0.650      0.400      0.250  ←
user_interaction_level              0.300      0.850      0.550  →

Overall Similarity: 0.652 (Similar)
```

---

## Common Use Cases

### Use Case 1: Find Related Documents

```bash
# Search for documents about "performance optimization"
python3 tools/similarity_search_cli.py \
    --query "performance optimization" \
    --embeddings embeddings_output/ \
    --top 5 \
    --debug
```

### Use Case 2: Understand Why Items Match

```bash
# See dimensions that make item_1 and item_2 similar
python3 tools/dimension_inspector_cli.py \
    --compare "item_1" "item_2" \
    --embeddings embeddings_output/
```

### Use Case 3: Find Items Similar to Specific Item

```bash
# Find items similar to op_3
python3 tools/similarity_search_cli.py \
    --item-id "op_3" \
    --embeddings embeddings_output/ \
    --top 5
```

### Use Case 4: Analyze Corpus Distribution

```bash
# See which dimensions vary most across corpus
python3 tools/dimension_inspector_cli.py \
    --stats \
    --embeddings embeddings_output/ \
    --top-variable 10
```

### Use Case 5: Export for Analysis

```bash
# Export item's dimensions to CSV for spreadsheet analysis
python3 tools/dimension_inspector_cli.py \
    --item-id "op_1" \
    --embeddings embeddings_output/ \
    --export op_1_dimensions.csv

# Now open op_1_dimensions.csv in Excel/Sheets
```

---

## Parameter Quick Reference

### dimension_discovery_assistant.py
```
--samples FILE              Required: JSON with sample items
--num-dimensions N          Target dimensions (5-100, recommend 20-60)
--domain TEXT              Optional: specify domain (code, documents, etc.)
--output FILE              Output file (default: dimensions_discovered.json)
```

### embedding_generator_cli.py
```
--input FILE               Required: Items to embed (JSON)
--dimensions FILE          Required: Dimension definitions (JSON)
--approach {heuristic|claude|hybrid}   Default: heuristic
--model {haiku|sonnet}     For Claude approach (default: haiku)
--output DIR               Output directory (default: embeddings_output)
--confidence-threshold N    For hybrid (default: 0.8)
```

### similarity_search_cli.py
```
--embeddings DIR          Required: embeddings_output/ directory
--query TEXT              Text to search for
--item-id ID              Item ID to find similar items to
--top N                   Results to return (default: 10)
--hybrid                  Use hybrid (keyword + semantic) search
--keyword-weight N        Weight for keywords in hybrid (default: 0.3)
--debug                   Show dimension scores for results
```

### dimension_inspector_cli.py
```
--embeddings DIR          Required: embeddings_output/ directory
--item-id ID              Inspect specific item
--compare ID1 ID2         Compare two items
--stats                   Show corpus statistics
--top-variable N          Most variable dimensions to show (default: 20)
--top-n N                 Top dimensions to show (default: 15)
--export FILE             Export to CSV file
```

---

## Interpreting Results

### Similarity Scores
- **0.90+**: Extremely similar (⭐⭐⭐)
- **0.75-0.90**: Very similar (⭐⭐)
- **0.60-0.75**: Similar (⭐)
- **0.40-0.60**: Moderately related
- **<0.40**: Weakly related

### Dimension Scores
- **0.80-1.00**: Critical/Extreme characteristic
- **0.60-0.80**: High
- **0.40-0.60**: Moderate
- **0.20-0.40**: Low
- **0.00-0.20**: Minimal

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Embeddings file not found" | Run embedding_generator_cli.py first |
| "Item not found" | Check item ID is exactly correct (case-sensitive) |
| "No results found" | Try broader query, check embeddings generated correctly |
| API errors | Set ANTHROPIC_API_KEY environment variable |
| Slow performance | Use heuristic approach instead of Claude |

---

## Next Steps

1. **Run the example above** - copy-paste all commands
2. **Try with your data** - prepare samples.json and items.json
3. **Customize dimensions** - run discovery for your domain
4. **Integrate into applications** - use search/inspector in your code
5. **Fine-tune** - adjust confidence thresholds, search weights

---

**Total Time to Working System**: 5-10 minutes
**Cost**: $0.05 (discovery) + $0.00 (embedding + search)
