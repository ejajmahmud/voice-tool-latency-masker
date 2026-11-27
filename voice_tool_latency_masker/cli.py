"""CLI for Voice Tool Latency Masker."""
import argparse
import json
from .core import LatencyMasker, ToolCallSpec


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate latency-masked voice tool cues")
    parser.add_argument("--duration-ms", type=int, default=4500)
    args = parser.parse_args()

    masker = LatencyMasker()
    masker.start_call(ToolCallSpec("call-1", "search_hotels", category="booking", started_at_ms=0))
    timeline = []
    for t in range(0, args.duration_ms + 1, 250):
        cues = masker.poll(t)
        for c in cues:
            timeline.append({"t_ms": t, "stage": c.stage, "text": c.text})
    print(json.dumps(timeline, indent=2))


if __name__ == "__main__":
    main()
