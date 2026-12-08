# Cache ROI Calculator - Formulas Quick Reference

## Core Formulas

### 1. Cache Effectiveness (Rule comp_001)
```
Savings_tokens = content_size × (N - 1) / N × 0.9

Where:
  N = number of requests
  0.9 = 90% savings multiplier (cache cost is 10% of standard)
```

**Quick Reference**:
- N=1: 0% (no benefit for single request)
- N=2: 45% (one repeated request)
- N=10: 81% (nine repeated requests)
- N=20: 85.5% (nineteen repeated requests)
- N→∞: 90% (asymptotic limit)

---

### 2. Break-Even Calculation
```
Cache_write_cost = (cached_tokens / 1,000,000) × $3.00

Savings_per_request = (cached_tokens / 1,000,000) × $2.70

Break_even_requests = Cache_write_cost / Savings_per_request
                    = $3.00 / $2.70
                    ≈ 1.1 (essentially instant)

Break_even_hours = (Break_even_requests / requests_per_day) × 24
```

**Result**: Break-even is independent of cache size! All caches break even in ~1.1 requests.

---

### 3. Monthly ROI (Comprehensive)
```
Baseline_cost = (total_tokens_per_request × requests_per_day / 1M) × $3.00 × 30

Cached_cost = [
  Cache_write +
  (non_cached_tokens × requests_per_day / 1M × $3.00) × 30 +
  (cached_tokens × requests_per_day / 1M × $0.30) × 30
]

Monthly_savings = Baseline_cost - Cached_cost

Savings_percent = (Monthly_savings / Baseline_cost) × 100
```

**Simplified for Large N**:
```
Savings_percent ≈ (cached_tokens × 0.9) / (cached_tokens + non_cached_tokens) × 100

For heavily cached workload:
  Savings_percent → 90% (maximum cache benefit)
```

---

### 4. Cache Hit Rate
```
Hit_rate = (N - 1) / N

For N = 15,000 requests:
  Hit_rate = 14,999 / 15,000 = 99.99%
```

---

### 5. Multipart Strategy (Rule comp_004)

**Strategy Selection**:
```
IF all_components_static:
    strategy = STATIC

ELIF dynamic_components ≤ 1:
    strategy = MULTIPART

ELIF max(update_intervals) > 300 seconds:
    strategy = MULTIPART

ELSE:
    strategy = GROWING
```

**Static Percentage**:
```
Static_percent = static_tokens / total_tokens × 100
```

---

### 6. Anti-Pattern Detection (Rule anti_001)

**Pattern 1: Write Cost Exceeds Benefit**
```
IF Cache_write_cost > Savings_per_request:
    ANTI_PATTERN = true
    FIX: Increase requests/day or cache size
```

**Pattern 2: Small Cache**
```
IF cached_tokens < 100:
    WARNING = "Overhead may exceed benefit"
```

**Pattern 3: Incompatible Update Frequency**
```
IF update_frequency < 300 seconds:
    WARNING = "Cache invalidates within TTL"
```

---

## Pricing Model Constants

```
Standard Input Cost:     $3.00 / million tokens
Cached Input Cost:       $0.30 / million tokens (10% of standard)
Output Cost:            $15.00 / million tokens
Cache Write Cost:        $3.00 / million tokens (same as input)
Cache Read Cost:         $0.30 / million tokens (10% of input)
Cache Cost Multiplier:   0.1 (10% of standard cost)
Savings Multiplier:      0.9 (90% savings on cached tokens)

Cache TTL:              5 minutes (300 seconds)
Typical Query:          500 tokens (non-cached)
```

---

## Real-World Calculations

### Example 1: Document Q&A
```
Cached content:    50,000 tokens (document)
Non-cached:            500 tokens (query + response)
Requests/day:          500
Horizon:               30 days
Total requests:        15,000

Baseline monthly:      $2,497.50
With caching:          $  270.15
Savings:               $2,227.35 (89.2%)
Break-even:            1.1 requests (3 minutes)
Hit rate:              99.99%
```

### Example 2: Tool Definitions
```
Cached content:     1,500 tokens (tool definitions)
Non-cached:           500 tokens (query)
Requests/day:        2,000
Horizon:              30 days
Total requests:      60,000

Baseline monthly:      $360.00
With caching:          $117.00
Savings:               $243.00 (67.5%)
Break-even:            1.1 requests (0.01 hours)
Hit rate:              99.99%
```

---

## Key Insights

### 1. Break-Even is Instant
**All caches break even in ~1.1 requests, regardless of size.**

This is because:
- Write cost = (tokens / 1M) × $3.00
- Savings per request = (tokens / 1M) × $2.70
- Ratio = $3.00 / $2.70 = 1.11 (constant)

### 2. ROI Scales Linearly with Request Frequency
**Double the requests → Double the savings.**

- 500 req/day → $2,227/month savings
- 1,000 req/day → $4,454/month savings
- 2,000 req/day → $8,908/month savings

### 3. Cache Effectiveness is Superlinear with Content Size
**Larger caches yield exponentially better ROI.**

Effective savings = (cached_tokens × 0.9 × (N-1)/N) / (total_tokens × N)

For fixed request rate:
- Doubling cache size → Roughly doubling savings percent
- 10K → 50K tokens: ~20% improvement in savings rate

### 4. Multipart Caching Requires Careful Planning
**Update frequency matters more than cost.**

- All static → Use STATIC strategy (simplest)
- Mixed static/dynamic → Use MULTIPART (independent TTLs)
- Frequent updates → Cache will invalidate often (reduced benefit)

---

## Decision Tree

```
START: Should I implement prompt caching?
│
├─ Do you have ≥2 requests on same content?
│  ├─ NO → Don't cache (rule dep_002 violation)
│  └─ YES → Continue
│
├─ Is cached content ≥100 tokens?
│  ├─ NO → Marginal benefit (low priority)
│  └─ YES → Continue
│
├─ Calculate break-even hours
│  ├─ < 1 hour? → IMPLEMENT IMMEDIATELY (high ROI)
│  ├─ 1-24 hours? → IMPLEMENT (good ROI)
│  └─ > 24 hours? → SKIP (low utilization)
│
└─ END: Cache implemented or deferred
```

---

## CLI Usage

### Command Syntax
```bash
python3 cache_roi_calculator.py --input SCENARIO.JSON [OPTIONS]

Options:
  --input FILE              Input JSON scenario file (required)
  --output FILE             Output JSON file (optional; default: stdout)
  --pretty                  Pretty-print JSON output
  --days N                  Time horizon in days (default: 30)
  --strategy-analysis       Include multipart analysis
  --help                    Show this help
```

### Input JSON Schema
```json
{
  "cacheable_content": {
    "component_name": {
      "tokens": <int>,
      "update_frequency": "<never|yearly|monthly|weekly|daily|hourly|frequent>"
    }
  },
  "requests_per_day": <int>,
  "non_cached_tokens": <int>,
  "cache_strategy": "<static|multipart|growing|hybrid>",
  "time_horizon_days": <int>
}
```

---

## Common Mistakes to Avoid

1. **Forgetting rule dep_002**: Caching requires ≥2 requests
   - Avoid single-request scenarios
   - Verify usage patterns before implementing

2. **Ignoring cache TTL**: 5-minute lifetime is critical
   - Plan cache updates around 300-second window
   - Use multipart strategy if components have different update frequencies

3. **Underestimating request frequency**: Small frequency variations → Large ROI changes
   - 100 req/day vs 500 req/day: 5x ROI difference
   - Always verify actual usage patterns

4. **Over-engineering multipart**: Simpler is often better
   - Use STATIC strategy if possible
   - Only use MULTIPART if update frequencies incompatible

5. **Forgetting output tokens**: Don't cache output, only input
   - Output always paid at full rate
   - Only cache system prompts, tools, documents, examples

---

## Implementation Checklist

- [ ] Identify cacheable content (static, rarely-changing)
- [ ] Calculate requests_per_day from actual usage
- [ ] Run cache_roi_calculator.py with scenario
- [ ] Review validation for anti-patterns
- [ ] Check break-even hours (should be < 24)
- [ ] Verify savings_percent > 50% for high-volume use
- [ ] Choose caching strategy (static vs multipart)
- [ ] Implement cache_control in Claude API calls
- [ ] Monitor cache hit rates after deployment
- [ ] Revisit quarterly as usage patterns change

---

## Further Reading

- SET-1: Cost Optimization Toolkit (Design Document)
- PLAYBOOK-1: Cost Optimization Patterns (26 rules)
- Anthropic Documentation: Prompt Caching API Reference
