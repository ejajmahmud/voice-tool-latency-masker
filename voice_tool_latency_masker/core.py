"""Latency-aware conversational filler and progressive status cue scheduler."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set


CATEGORY_PHRASES: Dict[str, Dict[str, List[str]]] = {
    "lookup": {
        "ack": ["Let me look that up for you.", "Checking those details now."],
        "progress": ["Still pulling up that record.", "Almost got that information for you."],
        "reassure": ["Thanks for holding on, it is taking a moment longer.", "Just finishing the lookup now."],
        "timeout": ["This lookup is taking longer than expected; still want me to wait?"],
    },
    "booking": {
        "ack": ["Checking availability for you now.", "Looking into that reservation."],
        "progress": ["Confirming the open slots right now.", "Still verifying the booking system."],
        "reassure": ["Thank you for your patience while the reservation updates.", "Almost locked in, just a moment."],
        "timeout": ["The booking system is slow to respond; should I keep trying?"],
    },
    "computation": {
        "ack": ["Running those numbers now.", "Calculating that for you."],
        "progress": ["Crunching the remaining figures.", "Still working through that calculation."],
        "reassure": ["Nearly finished with the numbers, thanks for waiting.", "Wrapping up the final step."],
        "timeout": ["This calculation is taking longer than usual; would you like to cancel or wait?"],
    },
    "default": {
        "ack": ["One moment while I check that.", "Working on that right now."],
        "progress": ["Still processing that request.", "Taking just a bit longer on that."],
        "reassure": ["Thanks for bearing with me, almost ready.", "Still waiting on the result."],
        "timeout": ["That tool is taking quite a while; let me know if you want to try something else."],
    },
}


@dataclass
class ToolCallSpec:
    call_id: str
    tool_name: str
    category: str = "default"
    started_at_ms: int = 0
    expected_ms: int = 1000

    def __post_init__(self) -> None:
        if not self.call_id or not self.tool_name:
            raise ValueError("call_id and tool_name are required")
        if self.started_at_ms < 0:
            raise ValueError("started_at_ms must be non-negative")


@dataclass
class FillerCue:
    call_id: str
    tool_name: str
    stage: str
    elapsed_ms: int
    text: str
    barge_in_yield: bool = True


@dataclass
class _ActiveCall:
    spec: ToolCallSpec
    emitted_stages: Set[str] = field(default_factory=set)
    aborted: bool = False


class LatencyMasker:
    """Emits staged, non-repeating filler cues across concurrent tool calls."""

    def __init__(
        self,
        ack_ms: int = 450,
        progress_ms: int = 1800,
        reassure_ms: int = 4000,
        timeout_ms: int = 8500,
        global_cooldown_ms: int = 1100,
    ) -> None:
        if not (0 < ack_ms < progress_ms < reassure_ms < timeout_ms):
            raise ValueError("Thresholds must strictly increase: 0 < ack < progress < reassure < timeout")
        if global_cooldown_ms < 0:
            raise ValueError("global_cooldown_ms must be >= 0")
        self.thresholds = [
            ("ack", ack_ms),
            ("progress", progress_ms),
            ("reassure", reassure_ms),
            ("timeout", timeout_ms),
        ]
        self.global_cooldown_ms = global_cooldown_ms
        self._active: Dict[str, _ActiveCall] = {}
        self._used_phrases: Set[str] = set()
        self._last_cue_at_ms: Optional[int] = None

    def start_call(self, spec: ToolCallSpec) -> None:
        if spec.call_id in self._active:
            raise ValueError(f"Tool call {spec.call_id} already active")
        self._active[spec.call_id] = _ActiveCall(spec=spec)

    def complete_call(self, call_id: str, completed_at_ms: int) -> int:
        if call_id not in self._active:
            raise KeyError(f"Unknown call_id: {call_id}")
        entry = self._active.pop(call_id)
        return max(0, completed_at_ms - entry.spec.started_at_ms)

    def abort_call(self, call_id: str) -> None:
        if call_id not in self._active:
            raise KeyError(f"Unknown call_id: {call_id}")
        self._active.pop(call_id)

    def _pick_phrase(self, category: str, stage: str) -> str:
        bank = CATEGORY_PHRASES.get(category, CATEGORY_PHRASES["default"])
        candidates = bank.get(stage, CATEGORY_PHRASES["default"][stage])
        for phrase in candidates:
            if phrase not in self._used_phrases:
                self._used_phrases.add(phrase)
                return phrase
        # Reset only if all phrases in this bank were exhausted
        for phrase in candidates:
            self._used_phrases.discard(phrase)
        chosen = candidates[0]
        self._used_phrases.add(chosen)
        return chosen

    def poll(self, now_ms: int) -> List[FillerCue]:
        if now_ms < 0:
            raise ValueError("now_ms must be non-negative")
        if self._last_cue_at_ms is not None and (now_ms - self._last_cue_at_ms) < self.global_cooldown_ms:
            return []

        # Prioritize tools with fewest emitted cues (so unacknowledged tools get acked), then oldest
        ordered = sorted(self._active.values(), key=lambda c: (len(c.emitted_stages), c.spec.started_at_ms))
        for entry in ordered:
            elapsed = now_ms - entry.spec.started_at_ms
            if elapsed < 0:
                continue
            due_stage: Optional[str] = None
            for stage, limit in self.thresholds:
                if elapsed >= limit and stage not in entry.emitted_stages:
                    due_stage = stage
            if due_stage is not None:
                # Mark all earlier skipped stages as satisfied so we don't emit stale acks later
                for stage, limit in self.thresholds:
                    if elapsed >= limit:
                        entry.emitted_stages.add(stage)
                text = self._pick_phrase(entry.spec.category, due_stage)
                self._last_cue_at_ms = now_ms
                return [
                    FillerCue(
                        call_id=entry.spec.call_id,
                        tool_name=entry.spec.tool_name,
                        stage=due_stage,
                        elapsed_ms=elapsed,
                        text=text,
                    )
                ]
        return []
