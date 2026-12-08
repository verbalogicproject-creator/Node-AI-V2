#!/usr/bin/env python3
"""
Test suite for agent_pattern_analyzer.py

Run with:
    python3 test_agent_pattern_analyzer.py
"""

import json
import tempfile
import os
from agent_pattern_analyzer import (
    analyze_tool_usage_patterns,
    detect_anti_patterns_in_code,
    analyze_caching_efficiency,
    analyze_iteration_patterns,
    generate_optimization_plan,
    create_agent_summary
)


def test_pattern_detection():
    """Test positive pattern detection."""
    print("Testing pattern detection...")

    # Create sample logs with patterns
    logs = [
        {
            "agent_name": "test_agent",
            "iterations": 5,
            "tools_used": ["web_search", "document_reader", "summarizer"],
            "thinking_budget": 4000,
            "cache_hit": False,
            "cost_usd": 0.05,
            "success": True
        },
        {
            "agent_name": "test_agent",
            "iterations": 4,
            "tools_used": ["web_search", "document_reader", "summarizer"],
            "thinking_budget": 3500,
            "cache_hit": False,
            "cost_usd": 0.04,
            "success": True
        },
        {
            "agent_name": "test_agent",
            "iterations": 6,
            "tools_used": ["web_search", "document_reader", "summarizer"],
            "thinking_budget": 5500,
            "cache_hit": True,
            "cost_usd": 0.03,
            "success": True
        }
    ]

    result = analyze_tool_usage_patterns(logs)

    # Verify sequential pattern detected
    assert result["total_patterns"] >= 1, "Should detect at least one pattern"
    assert any(p["pattern_name"] == "sequential_tool_composition" for p in result["patterns_detected"]), \
        "Should detect sequential tool composition pattern"

    print(f"✓ Detected {result['total_patterns']} patterns")
    return True


def test_anti_pattern_detection():
    """Test anti-pattern detection in code."""
    print("Testing anti-pattern detection...")

    # Code with anti-patterns
    bad_code = """
def agent_execute(self, query):
    while True:
        try:
            result = self.tool.execute(query)
        except Exception:
            pass
    return result
"""

    result = detect_anti_patterns_in_code(bad_code)

    # Verify anti-patterns detected
    assert len(result) >= 2, "Should detect multiple anti-patterns"
    assert any(ap["anti_pattern"] == "infinite_loop_risk" for ap in result), \
        "Should detect infinite loop risk"
    assert any(ap["anti_pattern"] == "silent_tool_failures" for ap in result), \
        "Should detect silent failures"

    print(f"✓ Detected {len(result)} anti-patterns")
    return True


def test_caching_analysis():
    """Test caching efficiency analysis."""
    print("Testing caching analysis...")

    logs = [
        {
            "tools_used": ["web_search", "analyzer", "formatter"],
            "cache_hit": False,
        },
        {
            "tools_used": ["web_search", "analyzer", "formatter"],
            "cache_hit": False,
        },
        {
            "tools_used": ["web_search", "analyzer", "formatter"],
            "cache_hit": True,
        },
    ]

    result = analyze_caching_efficiency(logs)

    # Verify caching analysis
    assert "current_cache_hit_rate" in result, "Should calculate hit rate"
    assert "missed_opportunities" in result, "Should identify opportunities"
    assert len(result["missed_opportunities"]) > 0, "Should find at least one opportunity"

    print(f"✓ Current hit rate: {result['current_cache_hit_rate']:.2%}")
    print(f"✓ Found {len(result['missed_opportunities'])} optimization opportunities")
    return True


def test_iteration_analysis():
    """Test iteration pattern analysis."""
    print("Testing iteration analysis...")

    logs = [
        {"iterations": 4},
        {"iterations": 5},
        {"iterations": 3},
        {"iterations": 6},
        {"iterations": 5},
        {"iterations": 7},
        {"iterations": 4},
        {"iterations": 5},
        {"iterations": 6},
        {"iterations": 5},
    ]

    result = analyze_iteration_patterns(logs)

    # Verify iteration analysis
    assert "avg_iterations" in result, "Should calculate average"
    assert result["avg_iterations"] > 0, "Average should be positive"
    assert "optimal_max_iterations" in result, "Should recommend limit"

    print(f"✓ Average iterations: {result['avg_iterations']:.1f}")
    print(f"✓ Recommended max: {result['optimal_max_iterations']}")
    return True


def test_optimization_planning():
    """Test optimization plan generation."""
    print("Testing optimization planning...")

    analysis = {
        "anti_patterns_detected": [
            {
                "anti_pattern": "no_caching_implementation",
                "frequency": 0.9
            }
        ],
        "missed_opportunities": [
            {
                "opportunity_type": "tool_definition_caching",
                "estimated_savings_usd": 0.50
            }
        ],
        "iteration_analysis": {
            "avg_iterations": 6.2,
            "exceeds_safety_limit": False
        }
    }

    result = generate_optimization_plan(analysis)

    # Verify optimization plan
    assert len(result) > 0, "Should generate recommendations"
    assert any(r["priority"] == "high" for r in result), "Should include high priority items"

    print(f"✓ Generated {len(result)} recommendations")
    for rec in result[:2]:
        print(f"  - {rec['priority']}: {rec['recommendation']}")
    return True


def test_agent_summary():
    """Test agent summary creation."""
    print("Testing agent summary creation...")

    logs = [
        {
            "agent_name": "research_agent",
            "iterations": 5,
            "cost_usd": 0.05,
            "success": True
        },
        {
            "agent_name": "research_agent",
            "iterations": 4,
            "cost_usd": 0.03,
            "success": True
        },
        {
            "agent_name": "research_agent",
            "iterations": 6,
            "cost_usd": 0.07,
            "success": False
        }
    ]

    result = create_agent_summary(logs)

    # Verify summary
    assert result["name"] == "research_agent", "Should capture agent name"
    assert result["total_executions"] == 3, "Should count executions"
    assert result["avg_iterations"] > 0, "Should calculate average iterations"
    assert result["avg_cost_usd"] > 0, "Should calculate average cost"
    assert 0 <= result["success_rate"] <= 1, "Success rate should be 0-1"

    print(f"✓ Agent: {result['name']}")
    print(f"✓ Executions: {result['total_executions']}")
    print(f"✓ Success rate: {result['success_rate']:.1%}")
    return True


def test_integration():
    """Test full integration with sample files."""
    print("\nTesting full integration...")

    # Create sample logs file
    sample_logs = [
        {
            "agent_name": "research_assistant",
            "iteration": i,
            "tools_used": ["web_search", "document_reader"] if i % 2 == 0 else ["web_search", "summarizer"],
            "iterations": 4 + (i % 3),
            "thinking_budget": 4000 + (i * 500),
            "cache_hit": i % 3 == 0,
            "cost_usd": 0.03 + (i * 0.002),
            "tokens_input": 2000 + (i * 100),
            "tokens_output": 400 + (i * 20),
            "latency_seconds": 5.0 + (i * 0.2),
            "success": i != 3,  # One failure
            "early_exit": i > 5,
            "turn_number": i % 5,
            "max_iterations_limit": 10
        }
        for i in range(1, 11)
    ]

    # Write to temp file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(sample_logs, f)
        temp_file = f.name

    try:
        # Run tool
        import subprocess
        result = subprocess.run([
            'python3',
            'agent_pattern_analyzer.py',
            '--logs', temp_file,
            '--pretty'
        ], capture_output=True, text=True, cwd='/storage/emulated/0/Download/full-original-system/synthesis-rules/tools')

        assert result.returncode == 0, f"Tool failed: {result.stderr}"

        # Parse output
        output = json.loads(result.stdout)
        assert "agent_summary" in output, "Output should have agent summary"
        assert "patterns_detected" in output, "Output should have patterns"
        assert "caching_analysis" in output, "Output should have caching analysis"
        assert "rules_applied" in output, "Output should list rules"

        print(f"✓ Full integration test passed")
        print(f"  Agent summary: {output['agent_summary']['name']} ({output['agent_summary']['total_executions']} executions)")
        print(f"  Patterns: {len(output['patterns_detected'])} detected")
        print(f"  Anti-patterns: {len(output.get('anti_patterns_detected', []))} detected")
        print(f"  Rules applied: {len(output['rules_applied'])}")

        return True

    finally:
        os.unlink(temp_file)


def main():
    """Run all tests."""
    print("=" * 60)
    print("Agent Pattern Analyzer - Test Suite")
    print("=" * 60)

    tests = [
        ("Pattern Detection", test_pattern_detection),
        ("Anti-Pattern Detection", test_anti_pattern_detection),
        ("Caching Analysis", test_caching_analysis),
        ("Iteration Analysis", test_iteration_analysis),
        ("Optimization Planning", test_optimization_planning),
        ("Agent Summary", test_agent_summary),
        ("Integration Test", test_integration),
    ]

    passed = 0
    failed = 0

    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
                print()
        except AssertionError as e:
            print(f"✗ FAILED: {e}\n")
            failed += 1
        except Exception as e:
            print(f"✗ ERROR: {e}\n")
            failed += 1

    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    import sys
    sys.exit(0 if main() else 1)
