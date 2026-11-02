"""Prevent sample-size gates from certifying a non-standard INP statistic."""
import unittest

from analyze_inp import analyse, upstream_v5_estimate


class StatisticsTests(unittest.TestCase):
    def test_large_custom_sample_is_not_standard_inp(self):
        events = [
            {"interactionId": i + 1, "startTime": i * 6000,
             "duration": 16 + i * 8, "name": "click"}
            for i in range(80)
        ]
        verdict = analyse({"observer": {"events": events}})["verdict"]
        self.assertEqual(verdict["n_windows"], 80)
        self.assertTrue(verdict["custom_sampling_gate_met"])
        self.assertFalse(verdict["constitutes_inp"])

    def test_empty_sample_is_not_standard_inp(self):
        verdict = analyse({})["verdict"]
        self.assertFalse(verdict["custom_sampling_gate_met"])
        self.assertFalse(verdict["constitutes_inp"])

    def test_observed_id_estimate_excludes_one_per_fifty(self):
        for n, expected_index in ((49, 0), (50, 1), (100, 2), (150, 3)):
            with self.subTest(n=n):
                result = upstream_v5_estimate([
                    {"maxDuration": i + 1} for i in range(n)
                ])
                self.assertEqual(result["index_used"], expected_index)
                self.assertEqual(result["value"], n - expected_index)


if __name__ == "__main__":
    unittest.main()
