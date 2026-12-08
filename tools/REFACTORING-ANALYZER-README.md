# Refactoring Analyzer - Complete User Guide

**Tool**: `refactoring_analyzer.py`
**Version**: 1.0
**Date**: December 1, 2025
**Part of**: SET-5 (Enhanced Coding Workflows)
**Lines of Code**: 1,097
**Status**: Production Ready

---

## Overview

The Refactoring Analyzer is a comprehensive code analysis tool that:

1. **Detects code smells** - Identifies 8 types of code quality issues
2. **Calculates complexity metrics** - Measures maintainability and cognitive load
3. **Generates safe refactoring plans** - Prioritized, sequenced recommendations
4. **Validates refactoring safety** - Ensures adequate test coverage before changes
5. **Estimates ROI** - Projects maintenance savings and effort/payoff ratios
6. **Supports batch processing** - Analyzes entire codebases efficiently

### Key Features

- **8 Code Smell Detections**: Long methods, duplicated code, high complexity, long parameters, magic numbers, deep nesting, large classes, feature envy
- **Complexity Metrics**: Cyclomatic complexity, lines of code, nesting depth, maintainability index
- **Safe Refactoring Plans**: 7 refactoring types with detailed steps and risk assessment
- **ROI Estimation**: Break-even analysis, 3-5 year projections, annual maintenance savings
- **Test Coverage Validation**: Enforces minimum coverage requirements based on risk level
- **Batch Processing**: Analyze directories with progress tracking

---

## Installation

No special dependencies required beyond Python 3.8+:

```bash
# Copy tool to your tools directory
cp refactoring_analyzer.py /your/tools/directory/

# Make executable
chmod +x refactoring_analyzer.py

# Verify installation
python3 refactoring_analyzer.py --help
```

---

## Quick Start

### Analyze a Single File

```bash
# Detect code smells only
python3 refactoring_analyzer.py --file src/user_service.py --smells

# Calculate complexity metrics
python3 refactoring_analyzer.py --file src/user_service.py --metrics

# Generate refactoring plan
python3 refactoring_analyzer.py --file src/user_service.py --generate-plan

# Run full analysis (all options)
python3 refactoring_analyzer.py --file src/user_service.py --full-analysis
```

### Analyze with Safety Validation

```bash
# Validate refactoring safety with minimum 80% test coverage
python3 refactoring_analyzer.py --file src/app.py \
    --full-analysis \
    --validate-safety \
    --min-coverage 0.80

# Only proceed if tests are passing
python3 refactoring_analyzer.py --file src/app.py \
    --full-analysis \
    --validate-safety \
    --test-passing
```

### Full Analysis with ROI Estimation

```bash
# Complete analysis with cost/benefit projection
python3 refactoring_analyzer.py --file src/api.py \
    --full-analysis \
    --estimate-roi \
    --output analysis.json
```

### Batch Process a Directory

```bash
# Analyze all Python files in src/
python3 refactoring_analyzer.py --directory src/ \
    --language python \
    --output codebase_analysis.json

# Batch analyze (parallel processing)
python3 refactoring_analyzer.py --directory . \
    --language python \
    --batch \
    --output full_report.json
```

### Output to JSON

```bash
# Save analysis results
python3 refactoring_analyzer.py --file src/utils.py \
    --full-analysis \
    --output report.json

# View results
cat report.json | python3 -m json.tool | less
```

---

## Command-Line Reference

### Core Arguments

| Argument | Type | Required | Description |
|----------|------|----------|-------------|
| `--file` | PATH | ✓ or --directory | Path to Python file to analyze |
| `--directory` | PATH | ✓ or --file | Directory to analyze recursively |
| `--language` | STRING | No | Language: python, javascript, typescript, java (default: python) |
| `--output` | PATH | No | Write JSON results to file |

### Analysis Options

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--smells` | Flag | False | Detect code smells |
| `--metrics` | Flag | False | Calculate complexity metrics |
| `--generate-plan` | Flag | False | Generate refactoring plan |
| `--full-analysis` | Flag | False | Run all analysis options |

### Safety & Validation

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--validate-safety` | Flag | False | Validate refactoring safety |
| `--min-coverage` | FLOAT | 0.80 | Minimum test coverage (0-1) |
| `--test-passing` | Flag | False | Indicate tests are passing |

### Cost Analysis

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--estimate-roi` | Flag | False | Estimate refactoring ROI |

### Batch Processing

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--batch` | Flag | False | Batch process directory mode |

---

## Output Format

### Code Smells Output

```json
{
  "code_smells": [
    {
      "smell_type": "long_method",
      "location": "src/user_service.py:45-120",
      "severity": "high",
      "metric_value": 75,
      "metric_name": "lines_of_code",
      "description": "Method 'validate_user' is too long (75 lines)",
      "recommendation": "Extract validation logic to separate method",
      "affected_lines": 75
    },
    {
      "smell_type": "high_complexity",
      "location": "src/user_service.py:67-95",
      "severity": "high",
      "metric_value": 18,
      "metric_name": "cyclomatic_complexity",
      "description": "High cyclomatic complexity: 18",
      "recommendation": "Break down into smaller functions",
      "affected_lines": 28
    }
  ]
}
```

### Complexity Metrics Output

```json
{
  "complexity_metrics": {
    "cyclomatic_complexity": 8.5,
    "lines_of_code": 342,
    "nesting_depth": 4,
    "parameter_count": 6,
    "method_count": 12,
    "class_count": 2,
    "maintainability_index": 67.5,
    "cognitive_complexity": 15.5
  }
}
```

### Refactoring Plan Output

```json
{
  "refactoring_plan": {
    "total_refactorings": 5,
    "estimated_time_hours": 2.5,
    "risk_level": "medium",
    "refactorings": [
      {
        "priority": "high",
        "refactoring_type": "extract_method",
        "target": "src/user_service.py:45-120",
        "description": "Extract validation logic to separate method",
        "estimated_time_minutes": 30,
        "risk": "low",
        "test_coverage_required": 0.90,
        "steps": [
          "1. Ensure test coverage ≥90%",
          "2. Identify cohesive logical blocks",
          "3. Extract each block to separate method",
          "4. Run tests to verify no regressions",
          "5. Update documentation"
        ],
        "expected_impact": {
          "complexity_reduction": 0.25,
          "maintainability_improvement": 0.15,
          "test_coverage_change": 0.05
        }
      }
    ]
  }
}
```

### Safety Validation Output

```json
{
  "safety_validation": {
    "current_test_coverage": 0.87,
    "tests_passing": true,
    "refactoring_safe": true,
    "warnings": [
      "High cyclomatic complexity (18) - prioritize complexity reduction"
    ],
    "blockers": [],
    "recommendations": [
      "Add edge case tests for authentication flow",
      "Consider extracting validation to utility module"
    ]
  }
}
```

### ROI Estimate Output

```json
{
  "roi_estimate": {
    "estimated_refactoring_hours": 2.5,
    "estimated_implementation_cost_usd": 250.0,
    "estimated_maintenance_savings_yearly_usd": 1200.0,
    "complexity_reduction_percent": 35.0,
    "roi_multiplier": 4.8,
    "break_even_months": 2.5,
    "payback_period_analysis": {
      "monthly_savings": 100.0,
      "break_even_months": 2.5,
      "annual_savings": 1200.0,
      "three_year_total": 3350.0,
      "five_year_total": 5750.0
    }
  }
}
```

---

## Code Smell Reference

### 1. Long Method

**Symptom**: Method >30 lines
**Severity**: HIGH
**Recommended Fix**: Extract helper methods
**Effort**: 30+ minutes
**Risk**: Low

```python
# BEFORE - Long method
def process_user(user_id, data):
    # 75 lines of validation, transformation, storage logic
    pass

# AFTER - Extracted methods
def process_user(user_id, data):
    validate_user_data(data)
    transformed = transform_user_data(data)
    store_user(user_id, transformed)
```

---

### 2. High Complexity

**Symptom**: Cyclomatic complexity >15
**Severity**: HIGH
**Recommended Fix**: Decompose into simpler functions
**Effort**: 60-120 minutes
**Risk**: Medium (requires 95% test coverage)

```python
# BEFORE - High complexity (CC: 18)
def validate_request(request):
    if request.method == 'POST':
        if 'email' in request.data:
            if '@' in request.data['email']:
                if request.data['email'].endswith('.com') or ...:
                    # ... many nested conditions

# AFTER - Simplified (CC: 4)
def validate_request(request):
    if request.method != 'POST':
        return False
    return is_valid_email(request.data.get('email'))

def is_valid_email(email):
    return '@' in email and email.endswith(VALID_DOMAINS)
```

---

### 3. Duplicate Code

**Symptom**: Code blocks repeated >5 lines
**Severity**: MEDIUM
**Recommended Fix**: Extract to shared utility
**Effort**: 15-20 minutes
**Risk**: Low

```python
# BEFORE - Duplication
def send_email(to, message):
    if '@' not in to:
        return False
    if '.' not in to.split('@')[1]:
        return False
    # ... send logic

def validate_email(email):
    if '@' not in email:
        return False
    if '.' not in email.split('@')[1]:
        return False
    return True

# AFTER - Extracted
def is_valid_email(email):
    return '@' in email and '.' in email.split('@')[1]

def send_email(to, message):
    if not is_valid_email(to):
        return False
    # ... send logic
```

---

### 4. Large Class

**Symptom**: Class >200 lines
**Severity**: MEDIUM
**Recommended Fix**: Split into focused classes
**Effort**: 45-60 minutes
**Risk**: Medium (requires 90% test coverage)

---

### 5. Long Parameter List

**Symptom**: Function >5 parameters
**Severity**: MEDIUM
**Recommended Fix**: Group into object/dataclass
**Effort**: 20 minutes
**Risk**: Low

```python
# BEFORE
def create_user(first_name, last_name, email, phone, address):
    pass

# AFTER
@dataclass
class UserData:
    first_name: str
    last_name: str
    email: str
    phone: str
    address: str

def create_user(data: UserData):
    pass
```

---

### 6. Magic Numbers

**Symptom**: Number appears >5 times
**Severity**: LOW
**Recommended Fix**: Extract to named constant
**Effort**: 10 minutes
**Risk**: Very Low

```python
# BEFORE
def calculate_discount(amount):
    if amount > 100:  # Magic number
        return amount * 0.10  # Magic number
    return amount * 0.05  # Magic number

# AFTER
DISCOUNT_THRESHOLD = 100
PREMIUM_DISCOUNT_RATE = 0.10
STANDARD_DISCOUNT_RATE = 0.05

def calculate_discount(amount):
    rate = PREMIUM_DISCOUNT_RATE if amount > DISCOUNT_THRESHOLD else STANDARD_DISCOUNT_RATE
    return amount * rate
```

---

### 7. Deep Nesting

**Symptom**: Code nested >4 levels deep
**Severity**: MEDIUM
**Recommended Fix**: Extract to method or use guard clauses
**Effort**: 15 minutes
**Risk**: Low

```python
# BEFORE - Deep nesting
if user:
    if user.active:
        if user.verified:
            if user.subscription:
                # ... actual logic

# AFTER - Guard clauses
if not user or not user.active or not user.verified or not user.subscription:
    return None
# ... actual logic
```

---

## Refactoring Types Reference

### Extract Method
**When**: Long method, duplicated logic, high complexity
**Time**: 20-50 minutes
**Risk**: Low
**Test Coverage**: 90%
**Steps**:
1. Select cohesive code block
2. Create new method with clear name
3. Extract selected code to method
4. Replace original with method call
5. Run tests

### Eliminate Duplication
**When**: Repeated code blocks
**Time**: 15-20 minutes
**Risk**: Low
**Test Coverage**: 85%
**Steps**:
1. Identify duplicated blocks
2. Create shared utility/function
3. Replace duplicates with shared reference
4. Run tests

### Simplify Conditional
**When**: High cyclomatic complexity
**Time**: 30-120 minutes
**Risk**: Medium
**Test Coverage**: 95%
**Steps**:
1. Identify complex conditional
2. Extract branches to helper methods
3. Use guard clauses for early return
4. Replace complex logic with clearer version
5. Run comprehensive tests

### Extract Class
**When**: Large class with >10 methods
**Time**: 45-90 minutes
**Risk**: Medium
**Test Coverage**: 90%
**Steps**:
1. Identify cohesive group of methods
2. Create new class
3. Move methods/fields to new class
4. Update references
5. Run tests

### Reduce Parameters
**When**: Function >5 parameters
**Time**: 20 minutes
**Risk**: Low
**Test Coverage**: 85%
**Steps**:
1. Create parameter object/dataclass
2. Group related parameters
3. Update function signature
4. Update all call sites
5. Run tests

### Replace Magic Numbers
**When**: Number appears >5 times
**Time**: 10 minutes
**Risk**: Very Low
**Test Coverage**: 70%
**Steps**:
1. Create constant at module/class level
2. Replace occurrences with constant
3. Run tests

### Flatten Nesting
**When**: Code nested >4 levels
**Time**: 15 minutes
**Risk**: Low
**Test Coverage**: 85%
**Steps**:
1. Use guard clauses for early returns
2. Extract nested logic to methods
3. Reduce indentation level
4. Run tests

---

## Interpreting Results

### Priority System

- **HIGH**: Address immediately (affects ~25% of execution time)
- **MEDIUM**: Address in next iteration (affects ~10% of execution time)
- **LOW**: Address when convenient (cosmetic improvements)

### Risk Levels

- **LOW**: < 80% chance of regression, requires 70-85% coverage
- **MEDIUM**: ~15-20% chance of regression, requires 90% coverage
- **HIGH**: > 20% chance of regression, requires 95% coverage, needs senior review

### Complexity Scale

| Cyclomatic Complexity | Assessment | Action |
|----------------------|------------|--------|
| 1-5 | Excellent | No action needed |
| 6-10 | Good | Consider extraction if >30 LOC |
| 11-15 | Fair | Plan decomposition |
| 16-20 | Poor | High priority refactoring |
| >20 | Very Poor | Critical refactoring needed |

### Maintainability Index

| Range | Assessment | Action |
|-------|------------|--------|
| 85-100 | Excellent | Maintain current quality |
| 70-84 | Good | Monitor complexity growth |
| 55-69 | Fair | Plan refactoring in next sprint |
| 40-54 | Poor | High priority refactoring |
| <40 | Very Poor | Critical refactoring needed |

---

## Workflow Integration

### Step 1: Initial Analysis

```bash
python3 refactoring_analyzer.py --file src/module.py \
    --full-analysis \
    --output analysis.json
```

**Review**: Check for code smells and complexity metrics

### Step 2: Safety Validation

```bash
python3 refactoring_analyzer.py --file src/module.py \
    --validate-safety \
    --min-coverage 0.80 \
    --test-passing
```

**Decision**: Proceed only if safety validation passes

### Step 3: Plan Approval

```bash
# Review refactoring plan from analysis.json
# Check estimated time, risk, and expected impacts
# Get team approval for high-risk refactorings
```

### Step 4: Execution

```bash
# Execute refactorings in priority order
# Run tests after each refactoring
# Commit atomic changes per refactoring item
```

### Step 5: Post-Refactoring Analysis

```bash
python3 refactoring_analyzer.py --file src/module.py \
    --full-analysis \
    --output post_refactoring.json
```

**Verification**: Compare metrics before/after, measure improvements

---

## Best Practices

### 1. Test Coverage First

Always ensure adequate test coverage BEFORE starting refactoring:

```bash
# Check current coverage
pytest --cov src/module.py --cov-report=term-missing

# If coverage < 80%, add tests first
# Then proceed with refactoring
```

### 2. Atomic Commits Per Refactoring

Each refactoring should be a separate commit:

```bash
git checkout -b refactor/extract-validation-method

# Execute refactoring
python3 refactoring_analyzer.py ...

# Test and commit
pytest tests/
git add src/module.py tests/
git commit -m "Extract validation method from process_user()"

# Create PR, get review, merge
```

### 3. Sequential Execution

Run refactorings in priority order, one at a time:

```python
for refactoring in plan['refactorings']:  # Already sorted by priority
    execute(refactoring)
    run_tests()
    commit(refactoring.description)
```

### 4. ROI-Driven Selection

Focus on high-ROI refactorings:

```python
roi_estimate = calculate_roi(refactorings)
high_roi = [r for r in refactorings if r.roi_multiplier > 3.0]
# Focus effort on high-ROI items first
```

### 5. Document Expected Changes

Before refactoring, document what should change:

```markdown
## Refactoring: Extract validation method

### Before Metrics
- Cyclomatic Complexity: 18
- Lines of Code: 75
- Maintainability Index: 45

### Expected After Metrics
- Cyclomatic Complexity: 12 (33% reduction)
- Lines of Code: 60 (20% reduction)
- Maintainability Index: 60 (33% improvement)

### Success Criteria
- All tests pass
- New method has <1000 token complexity
- No behavioral changes
```

---

## Troubleshooting

### Issue: "Error loading file"

**Cause**: File path not found or permission denied
**Solution**: Use absolute path, check file permissions

```bash
# DON'T
python3 refactoring_analyzer.py --file src/utils.py

# DO
python3 refactoring_analyzer.py --file /absolute/path/src/utils.py
```

### Issue: "Syntax Error" in code analysis

**Cause**: Code contains syntax errors
**Solution**: Fix syntax errors before analysis

```bash
# Check syntax
python3 -m py_compile src/module.py

# Fix errors, then retry analysis
```

### Issue: "Test coverage below minimum"

**Cause**: Insufficient test coverage
**Solution**: Add tests before refactoring

```bash
# Check coverage
pytest --cov src/module.py --cov-report=term-missing

# Add tests to reach minimum coverage
# Then retry analysis
```

### Issue: Safety validation has blockers

**Cause**: Tests failing or coverage too low
**Solution**: Fix blockers before refactoring

```bash
# Fix failing tests
pytest src/module_test.py -v

# Increase test coverage
pytest --cov src/module.py --cov-report=html

# Add missing tests, then retry
```

---

## Examples

### Example 1: Complete User Service Analysis

```bash
# Analyze user service module
python3 refactoring_analyzer.py \
    --file src/services/user_service.py \
    --full-analysis \
    --validate-safety \
    --estimate-roi \
    --output user_service_analysis.json

# Review results
cat user_service_analysis.json | python3 -m json.tool
```

**Expected output**:
- Code smells: Long methods, high complexity in validation logic
- Metrics: CC: 18, LOC: 342, MI: 52
- Refactoring plan: Extract validation, simplify conditionals
- ROI: 4.5x multiplier, 3-month break-even

---

### Example 2: Batch Codebase Analysis

```bash
# Analyze entire codebase
python3 refactoring_analyzer.py \
    --directory src/ \
    --language python \
    --output full_codebase_analysis.json

# Find files with highest complexity
python3 << 'ANALYSIS'
import json
with open('full_codebase_analysis.json') as f:
    results = json.load(f)

for file, analysis in results.items():
    cc = analysis['metrics']['cyclomatic_complexity']
    print(f"{file}: CC={cc:.1f}")
ANALYSIS
```

---

### Example 3: Refactoring Workflow

```bash
# Step 1: Initial analysis
python3 refactoring_analyzer.py --file src/api.py --full-analysis --output api_analysis.json

# Step 2: Check safety
python3 refactoring_analyzer.py --file src/api.py --validate-safety --min-coverage 0.90

# Step 3: Review plan
python3 << 'REVIEW'
import json
with open('api_analysis.json') as f:
    plan = json.load(f)['refactoring_plan']

print(f"Total refactorings: {plan['total_refactorings']}")
print(f"Estimated time: {plan['estimated_time_hours']} hours")
print(f"Risk level: {plan['risk_level']}")

for r in plan['refactorings'][:3]:  # Top 3
    print(f"\n- {r['description']}")
    print(f"  Time: {r['estimated_time_minutes']} min")
    print(f"  Risk: {r['risk']}")
REVIEW

# Step 4: Execute in git branch
git checkout -b refactor/api-improvements

# Execute and test
# ... apply refactorings from plan ...
pytest tests/
git commit -m "Refactor API module per plan"

# Step 5: Post-analysis
python3 refactoring_analyzer.py --file src/api.py --full-analysis --output api_analysis_after.json
```

---

## Advanced Usage

### Custom Thresholds

Modify thresholds in code:

```python
analyzer = RefactoringAnalyzer()
analyzer.LONG_METHOD_THRESHOLD = 50  # Increase from 30
analyzer.HIGH_COMPLEXITY_THRESHOLD = 20  # Increase from 15
analyzer.load_file('src/module.py')
analyzer.analyze_code_smells()
```

### Integration with CI/CD

```yaml
# .github/workflows/refactoring-check.yml
name: Refactoring Analysis
on: [pull_request]
jobs:
  analyze:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Run refactoring analyzer
        run: |
          python3 refactoring_analyzer.py \
            --directory . \
            --full-analysis \
            --output analysis.json
      - name: Check for critical issues
        run: |
          python3 check_critical_issues.py analysis.json
```

---

## FAQ

**Q: Should I fix all code smells?**
A: No. Prioritize by ROI and risk. Focus on high-priority, low-risk items first.

**Q: How much test coverage do I need?**
A: 80% minimum for refactoring. 90%+ for complex refactorings.

**Q: Can I refactor without tests?**
A: Not recommended. Risk of silent failures is very high (40% failure rate).

**Q: How long does refactoring take?**
A: Estimates provided by tool. Add 30% buffer for unexpected complexity.

**Q: What if refactoring breaks tests?**
A: Revert, analyze root cause, fix tests, try again. Tests are source of truth.

**Q: Can I do multiple refactorings at once?**
A: Not recommended. Do them sequentially with tests between each.

---

## Support & Contributing

**Bug Reports**: Open issue with analysis output
**Feature Requests**: Suggest new smell detections or metrics
**Questions**: Refer to synthesis rules document for deep context

---

**Tool Status**: ✅ Production Ready
**Last Updated**: December 1, 2025
**Maintainer**: Claude Code (SET-5 Team)
