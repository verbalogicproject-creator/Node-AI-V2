# Dimension Discovery Assistant

**Component**: Semantic Embedding Tool
**Type**: Tool
**Status**: ✅ Production Ready
**Version**: 1.0
**Created**: November 30, 2025
**Lines of Code**: 373
**Cost**: ~$0.05 per discovery session (one-time)

---

## Overview

The **Dimension Discovery Assistant** analyzes representative sample data and uses Claude Sonnet to discover semantic dimensions tailored to your domain. It generates production-ready dimension definitions that capture meaningful distinctions in your data, enabling interpretable and $0-cost semantic search.

**Key Achievement**: Transform sample datasets into custom semantic dimensions (20-60 dimensions recommended) with interpretable definitions, high/low examples, and correlation mappings—all from a single ~$0.05 analysis pass.

**Problem It Solves**: Generic embedding models lack domain-specific understanding. This tool discovers dimensions that matter for your use case, producing embeddings that are both accurate and human-interpretable.

---

## What It Does

### Core Capabilities

1. **Sample Analysis** - Loads and formats representative samples from JSON files
2. **Dimension Discovery** - Uses Claude Sonnet to identify 5-100 semantic dimensions that distinguish samples
3. **Structured Definitions** - Generates complete dimension metadata including descriptions, ranges, and examples
4. **Validation** - Validates dimension definitions for completeness and consistency
5. **Category Organization** - Automatically groups dimensions into meaningful categories (Performance, Complexity, Domain-Specific, etc.)
6. **Relationship Mapping** - Identifies related dimensions and correlation hints
7. **Production Export** - Outputs validated JSON ready for `embedding_generator_cli.py`

---

## Installation & Usage

### Requirements

- Python 3.12+
- `anthropic` package (for Claude API calls)
- Sample data in JSON format (array or `{samples: [...]}`)

### Installation

```bash
# Install Anthropic SDK if not already installed
pip install anthropic

# Verify installation
python3 dimension_discovery_assistant.py --help
```

### Basic Usage

```bash
# Discover 20 dimensions from samples
python3 dimension_discovery_assistant.py \
    --samples samples.json \
    --num-dimensions 20

# Specify domain for better results
python3 dimension_discovery_assistant.py \
    --samples code_samples.json \
    --num-dimensions 25 \
    --domain code_analysis

# Custom output location
python3 dimension_discovery_assistant.py \
    --samples samples.json \
    --num-dimensions 30 \
    --output /path/to/my_dimensions.json
```

### Command-Line Arguments

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--samples` | string | **required** | JSON file with sample data (array or `{samples: [...]}`) |
| `--num-dimensions` | int | 20 | Target number of dimensions (5-100 range, 20-60 recommended) |
| `--output` | string | `dimensions_discovered.json` | Output file for dimension definitions |
| `--domain` | string | optional | Domain specification (e.g., "code", "documents", "products") for better analysis |

---

## Examples

### Example 1: Discover Dimensions for Code Samples

**Input file** (`code_samples.json`):
```json
[
  {
    "name": "cache_with_batch.py",
    "type": "pattern",
    "description": "Combines prompt caching with batch processing",
    "cost_savings": "95%",
    "complexity": "high"
  },
  {
    "name": "simple_chat.py",
    "type": "basic",
    "description": "Single-turn conversation",
    "cost_savings": "0%",
    "complexity": "low"
  },
  {
    "name": "agent_loop.py",
    "type": "agent",
    "description": "Multi-turn agent with tool use",
    "cost_savings": "35%",
    "complexity": "high"
  }
]
```

**Command**:
```bash
python3 dimension_discovery_assistant.py \
    --samples code_samples.json \
    --num-dimensions 20 \
    --domain code_analysis \
    --output code_dimensions.json
```

---

## Related Documentation

### Playbooks (Implementation Guides)

- **[PLAYBOOK-4: Knowledge Extraction](../playbooks/PLAYBOOK-4-KNOWLEDGE-EXTRACTION.md)** - Dimension discovery in knowledge extraction workflows

### Related Tools (Semantic Embeddings Ecosystem)

- **[embedding_generator_cli.py](./embedding_generator_cli.py)** - Generate embeddings using discovered dimensions (next step in workflow)
- **[similarity_search_cli.py](./similarity_search_cli.py)** - Query embeddings with semantic similarity search
- **[dimension_inspector_cli.py](./dimension_inspector_cli.py)** - Analyze dimension scores for individual items

### System Documentation

- **[CLAUDE.md](../CLAUDE.md)** - System overview, architecture, and common commands
- **[tools/README.md](./README.md)** - All tools in SET 4: Semantic Embeddings ($0 Cost)
- **[TABLE-OF-CONTENTS.md](../TABLE-OF-CONTENTS.md)** - Full documentation index

---

## Status

- ✅ **Production Ready** - 373 lines, fully functional
- ✅ **Well-Tested** - Handles edge cases and validation
- ✅ **Cost-Effective** - ~$0.05 per discovery (vs ongoing API costs)
- ✅ **Domain-Agnostic** - Works with any sample data
- ✅ **Integration-Ready** - Output feeds directly to `embedding_generator_cli.py`

---

**Last Updated**: December 4, 2025
**Part of**: SET 4 - Semantic Embeddings Tools
**Maintained by**: Synthesis Rules System
