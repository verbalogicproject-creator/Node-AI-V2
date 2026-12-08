# Batch Optimizer Quick Start Guide

## What It Does

`batch_optimizer.py` optimizes Anthropic's Batch API configuration for your workload:
- **Calculates optimal batch size** given deadlines and request volume
- **Estimates cost savings** (50% discount, up to 95% with caching)
- **Validates applicability** (checks async compatibility, latency tolerance)
- **Recommends polling strategies** (aggressive, moderate, conservative)
- **Generates JSONL examples** for batch API integration

---

## Installation

```bash
# No dependencies required - uses Python stdlib only
python3 batch_optimizer.py --help
```

---

## Common Use Cases

### 1. Quick Batch Analysis (1 minute)

**Question**: "Can I use batch for 5000 requests due tomorrow?"

```bash
python3 batch_optimizer.py \
  --total-requests 5000 \
  --deadline 24_hours \
  --async-compatible true
```

**Output**:
```json
{
  "batch_configuration": {
    "batch_size": 14,
    "parallel_batches": 358,
    "estimated_completion_time_hours": 1.2
  },
  "cost_analysis": {
    "baseline_cost_usd": 250.0,
    "batch_cost_usd": 125.0,
    "savings_usd": 125.0,
    "savings_percent": 50.0
  },
  "validation": {
    "batch_applicable": true
  }
}
```

**Answer**: ✅ Yes - You save $125 with 1.2-hour completion time

---

### 2. Compound Optimization (Batch + Caching)

**Question**: "I have 10K requests, 5K-token system prompt (cached), 10K total tokens. What's maximum savings?"

```bash
python3 batch_optimizer.py \
  --total-requests 10000 \
  --deadline 24_hours \
  --async-compatible true \
  --cached-tokens 5000 \
  --total-tokens 10000 \
  --compound-optimization true
```

**Key Output**: `compound_savings_percent: 75.0` (vs 50% batch alone)

**Why**: Batch (50%) × Cache (90%) = 95% combined, resulting in 75% savings when half your tokens are cached.

---

### 3. Real-Time Check (Detecting Impossible Scenarios)

**Question**: "Can I process 1000 requests in real-time?"

```bash
python3 batch_optimizer.py \
  --total-requests 1000 \
  --deadline asap \
  --latency-sensitive true
```

**Output**:
```json
{
  "validation": {
    "batch_applicable": false,
    "validation_message": "anti_002: Real-time incompatible with batch (1-24h latency)"
  },
  "anti_patterns_detected": [
    "dep_001: Async incompatibility",
    "anti_005: Latency mismatch"
  ]
}
```

**Answer**: ❌ No - Batch requires async (1-24 hour) latency. Use standard API for real-time.

---

### 4. Generate JSONL Format Examples

**Question**: "How do I format 500 requests for batch API?"

```bash
python3 batch_optimizer.py \
  --batch-size 500 \
  --generate-examples true \
  --output batch_requests.jsonl
```

**Output**: `batch_requests.jsonl` with 500 properly formatted requests

```jsonl
{"custom_id": "request-00001", "params": {"model": "claude-opus-4-1", "max_tokens": 1024, ...}}
{"custom_id": "request-00002", "params": {"model": "claude-opus-4-1", "max_tokens": 1024, ...}}
...
```

---

### 5. Save Comprehensive Analysis

```bash
python3 batch_optimizer.py \
  --total-requests 100000 \
  --deadline 48_hours \
  --async-compatible true \
  --current-cost 0.03 \
  --output analysis.json
```

**Output**: `analysis.json` with complete analysis (batch config, cost, throughput, polling strategy)

---

## Command Reference

### Core Parameters

```bash
--total-requests N          # Total number of requests (default: 10000)
--deadline D               # Deadline string (e.g., 24_hours, 12_hours, 1_day)
--async-compatible T/F     # Workload async-compatible (default: true)
--latency-sensitive T/F    # Real-time required (default: false)
--current-cost C           # Cost per request in USD (default: 0.05)
```

### Optimization Parameters

```bash
--batch-size N             # Override batch size (auto-optimizes if not set)
--cached-tokens N          # Tokens cached for compound analysis
--total-tokens N           # Total tokens per request (default: 1000)
--compound-optimization T  # Enable batch+cache analysis
```

### Output Parameters

```bash
--generate-examples T      # Generate JSONL examples
--output FILE             # Output to JSON/JSONL file
--verbose T/F             # Verbose logging (default: false)
--interactive T           # Interactive mode (future)
```

---

## Understanding the Output

### Batch Configuration
```json
{
  "batch_size": 139,                              // Requests per batch
  "parallel_batches": 720,                       // Number of parallel batches
  "estimated_completion_time_hours": 4.6         // Expected completion time
}
```

### Cost Analysis
```json
{
  "baseline_cost_usd": 5000.0,                   // Standard API cost
  "batch_cost_usd": 2500.0,                      // Batch API cost (50% off)
  "savings_usd": 2500.0,                         // Dollar savings
  "savings_percent": 50.0                        // Percentage savings
}
```

### With Compound Optimization
```json
{
  "compound_cost_usd": 1250.0,                   // Batch + cache cost
  "compound_savings_usd": 3750.0,                // Additional savings
  "compound_savings_percent": 75.0               // 75% total savings
}
```

### Polling Strategy
```json
{
  "strategy": "moderate",                        // aggressive/moderate/conservative
  "check_interval_seconds": 60,                  // Poll every 60 seconds
  "estimated_poll_count": 120                    // ~120 checks for completion
}
```

### Validation
```json
{
  "async_compatible": true,                      // Meets dep_001 requirement
  "latency_acceptable": true,                    // Meets cons_003 constraint
  "batch_applicable": true,                      // Can use batch API
  "validation_message": "Batch API applicable..." // Detailed message
}
```

---

## Formulas & Rules

### Key Formulas

**1. Batch Size Optimization** (comp_002)
```
batch_size = ceil(requests / (deadline_hours × throughput_rate))
  where throughput_rate ≈ 30 requests/hour
```

**2. Cost Savings** (compat_002)
```
batch_cost = baseline_cost × 0.50
savings_percent = 50%
```

**3. Compound Optimization** (compat_003)
```
compound_discount = 0.50 × (1 - 0.90) = 0.05
compound_savings_percent = 95%
```

### Rules Applied

| Rule | Category | Meaning |
|------|----------|---------|
| **dep_001** | Dependency | Batch REQUIRES async-compatible workload |
| **cons_003** | Constraint | Batch REQUIRES 1-24 hour latency window |
| **comp_002** | Composition | Batch size affects completion time/throughput |
| **compat_002** | Compatibility | Batch + async workload = 50% savings |
| **compat_003** | Compatibility | Batch + caching = 95% combined savings |
| **anti_002** | Anti-Pattern | Real-time incompatible with batch |
| **anti_005** | Anti-Pattern | Latency < 1 hour incompatible with batch |

---

## Decision Tree: Should I Use Batch?

```
START: Do you need responses in <1 hour?
  ├─ YES → STOP, use standard API (no batch)
  └─ NO → Continue...

Do you have 1000+ requests to process?
  ├─ NO  → Batch savings minimal, use standard API
  └─ YES → Continue...

Is deadline ≥ 24 hours?
  ├─ NO  → Batch still possible if deadline ≥ 1 hour
  └─ YES → Continue...

Do you have repeated/cacheable content?
  ├─ YES → Use BATCH + CACHE (95% savings)
  └─ NO  → Use BATCH only (50% savings)

✅ BATCH APPLICABLE
```

---

## Examples

### Example 1: Daily Report Generation
```bash
# Process 50,000 test cases overnight
python3 batch_optimizer.py \
  --total-requests 50000 \
  --deadline 24_hours \
  --async-compatible true \
  --current-cost 0.04
```

**Result**: $2000 baseline → $1000 with batch (50% savings)

### Example 2: Document Analysis with Repeated Framework
```bash
# Analyze 1000 documents with 4000-token framework (cached)
python3 batch_optimizer.py \
  --total-requests 1000 \
  --deadline 12_hours \
  --async-compatible true \
  --cached-tokens 4000 \
  --total-tokens 5000 \
  --compound-optimization true
```

**Result**: Batch (50%) + Cache (on framework) = ~75-80% savings

### Example 3: Infeasible Real-Time Case
```bash
# Customer support chatbot needs immediate responses
python3 batch_optimizer.py \
  --total-requests 100 \
  --deadline "asap" \
  --latency-sensitive true
```

**Result**: ❌ Batch NOT applicable. Use standard API. Consider caching for repeated questions.

---

## Troubleshooting

### "Batch not applicable to this workload"

**Cause**: One or more validation checks failed

**Check these**:
1. Is `async_compatible: true`? (dep_001 requirement)
2. Is deadline ≥ 1 hour? (cons_003 constraint)
3. Is it a real-time use case? (anti_002 pattern)

**Solution**: Either fix the workload or use standard API

### "Very small batch size (< 5)"

**Cause**: Short deadline relative to request count

**Analysis**:
- Small batches → fast completion (can be good)
- Many parallel batches (1000+) → high API load
- Consider extending deadline if possible

### "Very large batch size (> 1000)"

**Cause**: Long deadline for large request volume

**Analysis**:
- Large batches → can exceed API memory limits
- May need to split into multiple smaller batches
- Consider intermediate deadlines

---

## Integration Examples

### With Python Anthropic SDK
```python
import json
from batch_optimizer import BatchOptimizer

optimizer = BatchOptimizer()
analysis = optimizer.generate_full_analysis({
    "total_requests": 10000,
    "deadline": "24_hours",
    "async_compatible": True,
    "current_cost_per_request": 0.05
})

# Use analysis to configure batch API
batch_size = analysis["batch_configuration"]["batch_size"]
estimated_time = analysis["batch_configuration"]["estimated_completion_time_hours"]
estimated_savings = analysis["cost_analysis"]["savings_usd"]
```

### Piping to Other Tools
```bash
# Get JSONL examples from optimizer
python3 batch_optimizer.py --batch-size 500 --generate-examples true \
  | your_batch_api_tool --input -

# Save full analysis for cost tracking
python3 batch_optimizer.py --total-requests 10000 --deadline 24_hours \
  --output analysis.json

# Parse specific metric
python3 batch_optimizer.py ... | jq '.cost_analysis.savings_percent'
```

---

## FAQ

**Q: Can I use batch for <1000 requests?**
A: Yes, batch works for any number of requests ≥1. But savings are small; worth it mainly for 10000+.

**Q: What if I don't know if my workload is async-compatible?**
A: If responses need to reach users within 1 hour → NOT async-compatible. If processing can happen in background → async-compatible.

**Q: Can I use batch with prompt caching?**
A: Yes! This creates compound savings (95% combined). Tool can analyze this with `--compound-optimization true`.

**Q: How long does batch actually take?**
A: 1-24 hours depending on API load and batch size. Tool estimates based on throughput model. Actual may vary.

**Q: What happens if I exceed the 24-hour limit?**
A: Batch API will timeout. Design batches to complete within 24 hours.

**Q: Can I interrupt/cancel a batch?**
A: Not with Batch API. Ensure deadline buffer.

**Q: Should I use aggressive polling strategy?**
A: Only for <2 hour batches. Aggressive polling (10s intervals) for 24-hour batch = 8640 checks (wasteful).

---

## More Information

- **Full Implementation**: See `BATCH-OPTIMIZER-IMPLEMENTATION-SUMMARY.md`
- **SET-1 Cost Toolkit**: See `SET-1-COST-OPTIMIZATION-DESIGN.md`
- **PLAYBOOK-1**: Cost Optimization strategies (26 rules)

---

**Last Updated**: November 30, 2025
**Version**: 1.0 (Production Ready)

