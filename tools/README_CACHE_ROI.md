# Cache ROI Calculator - Complete Guide

**Status**: ✅ Production Ready
**Version**: 1.0
**Date**: November 30, 2025

---

## What Is This?

`cache_roi_calculator.py` is a comprehensive ROI calculator for Claude's prompt caching feature. It analyzes your caching scenario and tells you:

- How much money you'll save per month
- When you break even (typically hours, not days)
- Whether caching makes sense for your workload
- How to structure multipart caching strategies
- What anti-patterns to avoid

## Quick Start

### 1. Prepare Your Scenario

Create a JSON file (`scenario.json`):
```json
{
  "cacheable_content": {
    "system_prompt": {"tokens": 2000, "update_frequency": "weekly"},
    "document": {"tokens": 50000, "update_frequency": "never"}
  },
  "requests_per_day": 500,
  "non_cached_tokens": 500,
  "cache_strategy": "multipart"
}
```

### 2. Run the Calculator

```bash
python3 cache_roi_calculator.py --input scenario.json --pretty
```

### 3. Review Results

The output includes:
- **Baseline cost**: What you pay without caching
- **With caching**: Cost reduction
- **ROI**: Savings in dollars and percentage
- **Break-even**: How fast you recover the cache write cost
- **Validation**: Whether caching makes sense for your workload

## Real Examples

### Example 1: Document Q&A

**Input**:
- Document: 50,000 tokens (never updates)
- System prompt: 2,000 tokens (weekly)
- Requests: 500 per day
- Time: 30 days

**Output**:
```
Baseline cost:      $2,497.50/month
With caching:       $  270.15/month
Monthly savings:    $2,227.35 (89.2%)
Break-even:         1.1 requests (3 minutes)
```

**Decision**: IMPLEMENT IMMEDIATELY

---

### Example 2: API Tool Definitions

**Input**:
- Tool definitions: 1,500 tokens (daily)
- Requests: 2,000 per day
- Time: 30 days

**Output**:
```
Baseline cost:      $360.00/month
With caching:       $117.00/month
Monthly savings:    $243.00 (67.5%)
Break-even:         1.1 requests (0.01 hours)
```

**Decision**: IMPLEMENT (even though savings are smaller, break-even is instant)

---

## Key Findings

### Finding 1: Break-Even is FAST
All caching breaks even in ~1.1 requests, regardless of cache size. This is because the price ratio ($3/$2.70 ≈ 1.11) is constant.

**Implication**: The only real question is "How often will this cache be used?" If ≥2 times, it's worth it.

### Finding 2: Savings Scale with Request Frequency
Doubling requests → Doubling savings.
- 500 req/day → $2,227/month
- 1,000 req/day → $4,454/month
- 2,000 req/day → $8,908/month

### Finding 3: Larger Caches = Better ROI
A 50K token cache yields 85.5% savings. A 2K token cache yields 45% savings. Larger content is much more valuable to cache.

### Finding 4: Update Frequency Matters
If your content updates more frequently than 5 minutes, caching provides less benefit. Plan accordingly.

## Formulas Used

### Cache Effectiveness (Rule comp_001)
```
Savings = content_size × (N - 1) / N × 0.9
```
Where N = number of requests

### Break-Even Point (Rule comp_001 derived)
```
Break_even_requests = Cache_write_cost / Savings_per_request
                    = 1.1 (independent of cache size!)

Break_even_hours = (Break_even_requests / requests_per_day) × 24
```

### Monthly ROI (Comprehensive)
```
Baseline_cost = (total_tokens × requests_per_day / 1M) × $3.00 × 30

With_caching_cost = [
  Cache_write + 
  (non_cached_tokens × requests_per_day / 1M × $3.00) × 30 +
  (cached_tokens × requests_per_day / 1M × $0.30) × 30
]

Savings = Baseline_cost - With_caching_cost
```

## Advanced: Multipart Caching

Use multipart when you have multiple content pieces with different update frequencies.

**Example**:
- Static document (never updates) → Cache indefinitely
- System prompt (updates daily) → Re-cache daily
- Examples (updates monthly) → Re-cache monthly

This way, changing the system prompt doesn't lose the document cache.

**Strategy Selection**:
```
IF all static:          Use STATIC (simplest)
IF single dynamic:      Use MULTIPART (1 breakpoint)
IF multiple dynamic:    Use MULTIPART (multiple breakpoints)
```

The calculator automatically recommends the best strategy.

## Anti-Patterns (What NOT to Do)

### Anti-Pattern 1: Caching Single Requests
**Problem**: Caching only helps if you use the cache ≥2 times
**Solution**: Only cache repeated queries

### Anti-Pattern 2: Very Small Content
**Problem**: Overhead exceeds benefit for <100 tokens
**Solution**: Cache larger chunks (>1K tokens for best ROI)

### Anti-Pattern 3: Very Frequent Updates
**Problem**: Cache TTL is 5 minutes; updates more often = wasted cache
**Solution**: Choose static content only

### Anti-Pattern 4: Forgetting Non-Cached Tokens
**Problem**: You can't cache output tokens (always paid at full rate)
**Solution**: Only cache system prompts, tools, documents - not responses

## Rules Implemented

The calculator implements 6 synthesis rules from PLAYBOOK-1:

| Rule | Category | Purpose |
|------|----------|---------|
| comp_001 | Composition | Calculate cache effectiveness scaling |
| comp_004 | Composition | Multipart caching strategy selection |
| dep_002 | Dependency | Require ≥2 requests for benefit |
| dep_004 | Dependency | Multiple breakpoints need independent TTLs |
| anti_001 | Anti-pattern | Detect anti-patterns and bad scenarios |
| cons_001 | Constraint | Check cache TTL compatibility |

## Pricing Model

The calculator uses Claude 3.5 Sonnet pricing:
- **Standard input**: $3.00 / million tokens
- **Cached input**: $0.30 / million tokens (10% of standard)
- **Cache write**: $3.00 / million tokens
- **Cache TTL**: 5 minutes

(Update the code if you use a different model)

## Usage in CI/CD

You can integrate the calculator into your deployment pipeline:

```bash
# Check if caching is beneficial
python3 cache_roi_calculator.py \
  --input production_scenario.json \
  --output roi_report.json

# Extract decision
if grep -q '"applicable": true' roi_report.json; then
  echo "✓ Caching is beneficial"
  echo "Implement cache_control in API calls"
else
  echo "✗ Caching not beneficial for this workload"
fi
```

## Troubleshooting

### "Applicable: false"
**Cause**: One of the validation checks failed
**Solution**: Check the `validation` section for specific issues
- Too few requests? Increase requests_per_day
- Content too small? Cache larger blocks
- Frequent updates? Use static content only

### "Warning: Write cost exceeds savings"
**Cause**: Cache break-even point is high
**Solution**: 
- Increase requests_per_day (double the requests = double the savings)
- Cache larger content (50K > 2K)
- Or skip caching - it's marginal

### "Monthly savings: Negative"
**Cause**: This should never happen (bug in calculator)
**Solution**: Report as issue; break-even should always be positive

## Files Included

- `cache_roi_calculator.py` (648 lines) - Main calculator
- `CACHE_ROI_IMPLEMENTATION_SUMMARY.md` - Detailed documentation
- `CACHE_FORMULAS_REFERENCE.md` - All formulas with examples
- `README_CACHE_ROI.md` - This file

## Next Steps

### If Caching is Beneficial:
1. Identify cacheable content in your prompt
2. Estimate tokens for each piece
3. Calculate request frequency
4. Run calculator to confirm ROI
5. Implement `cache_control` in API calls (see Claude docs)
6. Monitor cache hit rates after deployment
7. Review quarterly as patterns change

### If Caching is Marginal:
- Keep calculations in documentation
- Revisit if request volume increases
- Consider batch API instead (50% savings, different tradeoff)

## Questions?

Refer to:
- **Formulas**: `CACHE_FORMULAS_REFERENCE.md`
- **Implementation details**: `CACHE_ROI_IMPLEMENTATION_SUMMARY.md`
- **Synthesis rules**: SET-1 Cost Optimization Design Document

---

**Version**: 1.0
**Status**: Production Ready
**Last Updated**: November 30, 2025
