"""Unit tests for Voice Tool Latency Masker."""
import unittest
from voice_tool_latency_masker.core import LatencyMasker, ToolCallSpec


class TestLatencyMasker(unittest.TestCase):
    def test_fast_tool_emits_no_cues(self):
        masker = LatencyMasker(ack_ms=450, progress_ms=1500, reassure_ms=3500, timeout_ms=7000)
        masker.start_call(ToolCallSpec("c1", "get_weather", category="lookup", started_at_ms=100))
        self.assertEqual(masker.poll(400), [])
        elapsed = masker.complete_call("c1", 450)
        self.assertEqual(elapsed, 350)
        self.assertEqual(masker.poll(2000), [])

    def test_slow_tool_emits_staged_non_repeating_cues(self):
        masker = LatencyMasker(ack_ms=400, progress_ms=1500, reassure_ms=3500, timeout_ms=7000, global_cooldown_ms=900)
        masker.start_call(ToolCallSpec("c1", "reserve_table", category="booking", started_at_ms=0))
        c1 = masker.poll(500)
        c2 = masker.poll(1600)
        c3 = masker.poll(3600)
        self.assertEqual(len(c1), 1)
        self.assertEqual(c1[0].stage, "ack")
        self.assertEqual(c2[0].stage, "progress")
        self.assertEqual(c3[0].stage, "reassure")
        self.assertEqual(len({c1[0].text, c2[0].text, c3[0].text}), 3)

    def test_concurrent_tools_respect_global_cooldown(self):
        masker = LatencyMasker(ack_ms=300, progress_ms=1500, reassure_ms=3000, timeout_ms=6000, global_cooldown_ms=1000)
        masker.start_call(ToolCallSpec("a", "tool_a", started_at_ms=0))
        masker.start_call(ToolCallSpec("b", "tool_b", started_at_ms=50))
        first = masker.poll(400)
        self.assertEqual(first[0].call_id, "a")
        blocked = masker.poll(700)
        self.assertEqual(blocked, [])
        second = masker.poll(1500)
        self.assertEqual(second[0].call_id, "b")

    def test_error_paths_and_abort(self):
        with self.assertRaises(ValueError):
            LatencyMasker(ack_ms=1000, progress_ms=500, reassure_ms=2000, timeout_ms=4000)
        masker = LatencyMasker()
        masker.start_call(ToolCallSpec("x", "calc", started_at_ms=0))
        with self.assertRaises(ValueError):
            masker.start_call(ToolCallSpec("x", "calc", started_at_ms=10))
        masker.abort_call("x")
        with self.assertRaises(KeyError):
            masker.complete_call("x", 100)
