# Cost Analyzer Tool - Complete Usage Guide

**Tool**: cost_analyzer.py
**Version**: 1.0
**Status**: Production Ready
**Date**: November 30, 2025

---

## Quick Start

### Basic Usage

```bash
# Analyze a built-in example
python3 cost_analyzer.py --example large-document-qa

# Analyze from JSON file
python3 cost_analyzer.py --workload my_workload.json

# Pipe JSON via stdin
cat workload.json | python3 cost_analyzer.py

# Pretty-printed JSON output
python3 cost_analyzer.py --example batch-evaluation --pretty

# Summary format (human-readable)
python3 cost_analyzer.py --example large-document-qa --summary
```

### Help and Examples

```bash
python3 cost_analyzer.py --help

# Shows available examples
python3 cost_analyzer.py --example low-volume --summary
```

---

## Input Format

### Workload JSON Schema

```json
{
  "requests_per_day": 1000,
  "avg_input_tokens": 5000,
  "avg_output_tokens": 500,
  "repeated_content": {
    "system_prompt": 2000,
    "tool_definitions": 1500,
    "conversation_history": 3000
  },
  "latency_sensitive": false,
  "async_compatible": true,
  "task_complexity": "medium",
  "thinking_budget": 8000,
  "cost_sensitive": false
}
```

### Field Descriptions

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `requests_per_day` | integer | Yes | Number of API requests per day |
| `avg_input_tokens` | integer | Yes | Average input tokens per request |
| `avg_output_tokens` | integer | Yes | Average output tokens per request |
| `repeated_content` | object | No | Mapping of content types to token counts |
| `latency_sensitive` | boolean | No | Whether real-time response required (default: false) |
| `async_compatible` | boolean | No | Whether workload supports async/batch (default: false) |
| `task_complexity` | string | No | Task type: low, medium, high, complex |
| `thinking_budget` | integer | No | Extended thinking tokens (if using) |
| `cost_sensitive` | boolean | No | Whether cost is primary concern (default: false) |

### Repeated Content Structure

The `repeated_content` object maps content categories to token counts:

```json
{
  "repeated_content": {
    "system_prompt": 2000,
    "tool_definitions": 1500,
    "examples": 3000,
    "conversation_history": 5000,
    "framework": 2500
  }
}
```

**Categories** (suggested):
- `system_prompt`: Instructions given once
- `tool_definitions`: API specifications
- `examples`: Few-shot samples
- `conversation_history`: Multi-turn context
- `framework`: Evaluation or test framework
- `document`: Long-form static content

---

## Output Format

### JSON Output (Default)

```json
{
  "recommendations": [
    {
      "technique": "compound_optimization",
      "applicable": true,
      "reason": "Both caching and batch applicable - synergistic optimization",
      "estimated_savings": "94% combined (Batch 50% + Cache 90% on repeated)",
      "monthly_savings_usd": 306.41,
      "implementation_complexity": "medium",
      "rules_applied": [
        "dep_003_compound_requires_both_features",
        "compat_003_batch_caching_synergy",
        "anti_007_compound_single_request"
      ]
    }
  ],
  "anti_patterns_detected": [],
  "meta_insight": "Workload ideal for compound optimization (batch + caching combined)",
  "analysis_metadata": {
    "workload_summary": {
      "requests_per_day": 100,
      "avg_input_tokens": 52000,
      "repeated_content_tokens": 50500,
      "latency_sensitive": false,
      "async_compatible": true
    },
    "potential_monthly_savings_usd": 306.41,
    "anti_patterns_count": 0,
    "anti_patterns": []
  }
}
```

### Summary Output (--summary flag)

```
================================================================================
COST OPTIMIZATION ANALYSIS SUMMARY
================================================================================

WORKLOAD PROFILE:
  Requests/day:        100
  Avg input tokens:    52,000
  Avg output tokens:   500
  Repeated content:    50,500 tokens
  Latency sensitive:   No
  Async compatible:    Yes

RECOMMENDATIONS:
  1. COMPOUND OPTIMIZATION
     Applicable:  True
     Savings:     94% combined (Batch 50% + Cache 90% on repeated)
     Monthly $:   $306.41
     Complexity:  medium

INSIGHT:
  Workload ideal for compound optimization (batch + caching combined)

TOTAL POTENTIAL SAVINGS: $306.41/month
================================================================================
```

### Output Fields

| Field | Meaning |
|-------|---------|
| `technique` | Optimization technique: prompt_caching, batch_api, compound_optimization |
| `applicable` | Whether technique is suitable for this workload |
| `reason` | Explanation of why applicable/not applicable |
| `estimated_savings` | Percentage or absolute savings estimate |
| `monthly_savings_usd` | Estimated monthly cost reduction in USD |
| `implementation_complexity` | Effort to implement: low, medium, high |
| `rules_applied` | Synthesis rules used in analysis |
| `anti_patterns_detected` | List of detected optimization mistakes |
| `meta_insight` | High-level recommendation summary |

---

## Built-In Examples

### Example 1: Large Document Q&A

```bash
python3 cost_analyzer.py --example large-document-qa --summary
```

**Scenario**: 50K-token document with 20 follow-up questions per session, 100 sessions/day

**Profile**:
- Very high repeated content (96% of tokens)
- Multiple queries per document
- Not latency-sensitive
- Async-compatible

**Recommendation**: Compound optimization (batch + caching)
**Potential Savings**: $306.41/month (94% total)

---

### Example 2: Batch Evaluation

```bash
python3 cost_analyzer.py --example batch-evaluation --summary
```

**Scenario**: 10,000 test cases evaluated against shared framework

**Profile**:
- Very high volume
- Shared test framework (7K tokens)
- High complexity tasks
- Not latency-sensitive
- Async-compatible

**Recommendation**: Compound optimization (batch + caching)
**Potential Savings**: $4,826.25/month (89% total)

---

### Example 3: Real-Time Chatbot

```bash
python3 cost_analyzer.py --example realtime-chatbot --summary
```

**Scenario**: Customer-facing chat with strict real-time requirements

**Profile**:
- Real-time response critical (< 100ms)
- Medium volume (500/day)
- Repeated customer context
- NOT async-compatible

**Recommendation**: Caching only (batch not applicable)
**Potential Savings**: $67.46/month (75% on cached portion)

---

### Example 4: Low-Volume API

```bash
python3 cost_analyzer.py --example low-volume --summary
```

**Scenario**: Small team using API for occasional analysis

**Profile**:
- Low volume (5 requests/day)
- Cost-sensitive
- Some repeated content

**Recommendation**: No optimization recommended
**Reason**: Premature optimization anti-pattern (effort > benefit)

---

## Command-Line Options

```
usage: cost_analyzer.py [-h] [--workload WORKLOAD]
                        [--example {large-document-qa,batch-evaluation,realtime-chatbot,low-volume}]
                        [--pretty] [--detailed] [--summary]

options:
  -h, --help            Show help message and exit

  --workload WORKLOAD   Path to workload JSON file

  --example {large-document-qa,batch-evaluation,realtime-chatbot,low-volume}
                        Analyze a built-in example workload

  --pretty              Pretty-print JSON output (formatted)

  --detailed            Include detailed anti-pattern information

  --summary             Human-readable summary format
```

---

## Usage Patterns

### Pattern 1: Quick Analysis of Example

```bash
python3 cost_analyzer.py --example large-document-qa --summary
```

Use when you want to understand cost optimization without creating a workload file.

---

### Pattern 2: Detailed Analysis of Custom Workload

```bash
cat > my_workload.json << 'EOF'
{
  "requests_per_day": 1000,
  "avg_input_tokens": 5000,
  "avg_output_tokens": 500,
  "repeated_content": {
    "system_prompt": 2000
  },
  "latency_sensitive": false,
  "async_compatible": true
}
EOF

python3 cost_analyzer.py --workload my_workload.json --pretty --detailed
```

Use for comprehensive analysis with all available details.

---

### Pattern 3: Batch Processing

```bash
# Create multiple workload files
for workload in workload1.json workload2.json workload3.json; do
  echo "=== Analyzing $workload ==="
  python3 cost_analyzer.py --workload $workload --summary
done
```

Use when analyzing multiple workloads in sequence.

---

### Pattern 4: Integration with Scripts

```bash
#!/bin/bash

# Generate results CSV
echo "workload_name,requests_per_day,savings_usd,technique" > results.csv

for workload_file in *.json; do
  workload_name=${workload_file%.json}

  # Extract JSON and run analysis
  json_output=$(python3 cost_analyzer.py --workload "$workload_file" --pretty)

  # Parse and append to CSV
  savings=$(echo "$json_output" | python3 -c "import sys, json; print(json.load(sys.stdin)['analysis_metadata']['potential_monthly_savings_usd'])")
  technique=$(echo "$json_output" | python3 -c "import sys, json; rec = json.load(sys.stdin)['recommendations'][0]; print(rec['technique'])")
  requests=$(echo "$json_output" | python3 -c "import sys, json; print(json.load(sys.stdin)['analysis_metadata']['workload_summary']['requests_per_day'])")

  echo "$workload_name,$requests,$savings,$technique" >> results.csv
done
```

Use for automated analysis pipelines and reporting.

---

## Key Concepts

### Prompt Caching (90% Savings)

**What it does**: Cache static content (system prompts, tool definitions) to be reused across multiple requests

**When it helps**:
- Multiple requests within 5-minute window
- Significant repeated content (> 1000 tokens)
- Content that doesn't change frequently

**Cost savings**: 90% discount on cached token reads (10% of standard price)

**Implementation complexity**: Low

**Example**: Document Q&A system caches the same 50K document across 20 questions

---

### Batch API (50% Savings)

**What it does**: Submit multiple requests together for processing (1-24 hour latency)

**When it helps**:
- Workload is async-compatible
- Volume is significant (> 10 requests/day)
- Latency of 1-24 hours is acceptable

**Cost savings**: Fixed 50% discount on all token costs

**Implementation complexity**: Medium (requires async handling)

**Example**: Overnight evaluation suite with 10,000 test cases

---

### Compound Optimization (95% Savings)

**What it does**: Combine both caching AND batch API for maximum savings

**When it helps**:
- Both caching and batch individually applicable
- High volume with repeated static content
- Async workload with batching support

**Cost savings**: Multiplicative of batch (50%) and cache (90% on portion)

**Implementation complexity**: Medium

**Example**: 10,000 documents evaluated against shared framework using batching

---

### Anti-Patterns (To Avoid)

**Cache without repetition**: Implementing caching for single-request scenarios
- **Impact**: Waste of implementation effort, zero cost savings
- **Prevention**: Check: "Will this request repeat within 5 minutes?"

**Batch for real-time**: Using batch API where real-time responses required
- **Impact**: Broken feature (1-24 hour delay unacceptable)
- **Prevention**: Ask: "Does user expect immediate response?"

**Unbounded thinking**: Extended thinking budgets > 20K tokens
- **Impact**: High cost for marginal benefit
- **Prevention**: Cap at 8-15K tokens for optimal ROI

**Premature optimization**: Optimizing low-volume workloads
- **Impact**: Implementation effort > cost savings
- **Prevention**: Volume must exceed 100+ requests/day for ROI

---

## Pricing Reference

### Token Costs (Per Million Tokens)

| Category | Price | Notes |
|----------|-------|-------|
| Input (standard) | $3.00 | Default pricing |
| Output (standard) | $15.00 | Default pricing |
| Cache read | $0.30 | 90% savings vs input |
| Cache write | $3.75 | 25% premium for writing |
| Batch discount | -50% | Applied to all costs |

### Monthly Cost Calculation

```
Baseline = (avg_input_tokens × requests_per_day × 20) / 1M × $3.00
         + (avg_output_tokens × requests_per_day × 20) / 1M × $15.00
```

---

## Threshold Defaults

These are the applicability thresholds used in analysis:

| Threshold | Value | Reason |
|-----------|-------|--------|
| Min requests for caching | 2 | Need repetition to benefit |
| Min cached tokens | 1000 | Below this, overhead > savings |
| Min requests for batch | 10 | Batch overhead justification |
| Min batch volume | 100 | Minimum meaningful volume |
| Cache lifetime | 5 minutes | API specification |
| Batch max time | 24 hours | API specification |
| Extended thinking budget | 8000-15000 | Recommended range |
| Extended thinking max | 20000 | Hard upper limit |

---

## Troubleshooting

### Issue: No recommendations (all applicable=false)

**Possible causes**:
1. Too few requests per day (< 2 for caching, < 10 for batch)
2. Real-time requirement prevents batch
3. No significant repeated content
4. Workload doesn't match any optimization pattern

**Solution**:
- Review anti-patterns detected
- Check if volume is sufficient for any optimization
- Consider accepting baseline cost if low-volume

---

### Issue: Recommended technique conflicts with requirements

**Example**: Recommends batch but real-time required

**Cause**: Workload characteristics don't align with optimization capabilities

**Solution**:
- Batch is incompatible with real-time - use caching instead
- Can't have both low cost AND low latency - choose priority
- Contact optimization team if requirements conflict

---

### Issue: Monthly savings seem too high

**Verification steps**:
1. Check workload volumes in output metadata
2. Verify repeated_content tokens are accurate
3. Confirm latency/async requirements match your workload
4. Review rules_applied for logic

**Adjustment**: If savings seem unrealistic, re-verify input data accuracy.

---

## Integration Examples

### Integration with Cost Management Dashboard

```python
import json
from cost_analyzer import analyze_cost_opportunities

# Load workload from database
workload = load_workload_from_db(workload_id)

# Analyze
result = analyze_cost_opportunities(workload)

# Update dashboard
dashboard.update_recommendations(
    workload_id=workload_id,
    recommendations=result.recommendations,
    potential_savings=result.analysis_metadata['potential_monthly_savings_usd']
)
```

---

### Integration with Automated Decision System

```python
from cost_analyzer import (
    analyze_cost_opportunities,
    detect_anti_patterns
)

def get_optimization_decision(workload):
    """Returns optimization technique or None."""
    result = analyze_cost_opportunities(workload)

    # Check for anti-patterns first
    if result.anti_patterns_detected:
        return None  # Skip optimization if anti-patterns found

    # Return first applicable technique
    for rec in result.recommendations:
        if rec['applicable']:
            return rec['technique']

    return None
```

---

### Integration with Monitoring

```python
from cost_analyzer import analyze_cost_opportunities

def monitor_cost_optimization():
    """Periodic check for cost optimization opportunities."""
    workload = get_current_workload_metrics()
    result = analyze_cost_opportunities(workload)

    # Alert if savings opportunity > $500/month
    if result.analysis_metadata['potential_monthly_savings_usd'] > 500:
        send_alert(
            title="Cost Optimization Opportunity",
            message=result.meta_insight,
            details=result.recommendations
        )
```

---

## Best Practices

### 1. Accurate Workload Characterization

**Do**: Collect real metrics from production logs
```python
requests_per_day = sum_daily_requests(production_logs)
avg_input_tokens = average_input_tokens(production_logs)
avg_output_tokens = average_output_tokens(production_logs)
```

**Don't**: Guess or use estimates
```python
requests_per_day = 1000  # "probably around this much"
```

---

### 2. Validate Anti-Pattern Recommendations

**Before implementing**, verify:
1. Real-time requirements aren't hidden in code
2. All repeated content is actually static
3. Request volume is sustainable (not temporary spike)

---

### 3. Start with Individual Techniques

**Don't jump to compound optimization** if either:
- Caching implementation is complex for your system
- Batch API integration is not supported
- Both techniques are marginal wins

**Do**: Implement individual technique first, then combine if beneficial

---

### 4. Monitor After Implementation

**Track metrics**:
- Actual cost vs projected savings
- Cache hit rate (if caching)
- Batch completion time (if batch)
- Any performance degradation

---

## Advanced Usage

### Creating Custom Workload Templates

```bash
# Create reusable templates for your organization
cat > templates/document_qa.json << 'EOF'
{
  "requests_per_day": 100,
  "avg_input_tokens": 50000,
  "avg_output_tokens": 500,
  "repeated_content": {
    "document": 45000,
    "system_prompt": 500
  },
  "latency_sensitive": false,
  "async_compatible": true
}
EOF

# Use template
python3 cost_analyzer.py --workload templates/document_qa.json --summary
```

---

### Comparing Multiple Optimization Scenarios

```bash
#!/bin/bash

echo "Cost Optimization Comparison"
echo "============================"
echo ""

for scenario in base caching batch compound; do
  echo "Scenario: $scenario"
  python3 cost_analyzer.py --workload "workloads/$scenario.json" --summary | grep "TOTAL"
  echo ""
done
```

---

## Performance Notes

- **Analysis time**: < 100ms for typical workload
- **Memory usage**: < 10MB
- **No external API calls**: All calculations local
- **Thread-safe**: Can be called from multiple threads

---

## Version History

### v1.0 (November 30, 2025)

Initial release with:
- All 4 analysis functions (caching, batch, compound, anti-patterns)
- 4 built-in examples
- CLI interface with summary/detailed/pretty options
- 18 synthesis rules discovered during implementation
- Comprehensive pricing model

---

## Support and Feedback

For issues, feature requests, or questions:
1. Check this documentation
2. Review COST_ANALYZER_SYNTHESIS_RULES.md for technical details
3. See SET-1-COST-OPTIMIZATION-DESIGN.md for design specifications
4. Check the source code comments in cost_analyzer.py

---

## License and Attribution

Based on PLAYBOOK-1 (Cost Optimization) with 26 synthesis rules
Enhanced with SET-6 validation patterns
Implements automatic rule extraction from design documentation

---
