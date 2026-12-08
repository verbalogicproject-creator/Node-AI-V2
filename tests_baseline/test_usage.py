"""Do not silently use obsolete prices or imply provider billing."""
import os
import unittest
from unittest.mock import patch
from node_ai_repl import HaikuAssistant

class UsageTests(unittest.TestCase):
    def test_unconfigured_and_invalid_prices_are_unavailable(self):
        for env in ({}, {"NODE_AI_HAIKU_INPUT_USD_PER_MILLION":"nan",
                          "NODE_AI_HAIKU_OUTPUT_USD_PER_MILLION":"1"},
                    {"NODE_AI_HAIKU_INPUT_USD_PER_MILLION":"1",
                     "NODE_AI_HAIKU_OUTPUT_USD_PER_MILLION":"-1"}):
            with self.subTest(env=env), patch.dict(os.environ,env,clear=True):
                assistant = HaikuAssistant()
                self.assertIsNone(assistant.get_usage_stats()["estimated_cost_usd"])
                self.assertFalse(assistant.get_usage_stats()["live_verified"])

    def test_explicit_rates_produce_labeled_token_estimate(self):
        with patch.dict(os.environ, {"NODE_AI_HAIKU_INPUT_USD_PER_MILLION":"2",
                                      "NODE_AI_HAIKU_OUTPUT_USD_PER_MILLION":"3"},clear=True):
            assistant = HaikuAssistant()
            assistant.total_input_tokens = 1000
            assistant.total_output_tokens = 2000
            stats = assistant.get_usage_stats()
            self.assertAlmostEqual(stats["estimated_cost_usd"],0.008)
            self.assertIn("not a provider bill",stats["cost_basis"])
