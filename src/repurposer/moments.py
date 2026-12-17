"""Pick the strongest moments in a long video.

Scoring is deliberately explainable: every selected clip carries the reasons
it was chosen, and the report prints them. A client can look at the numbers
and see why clip 2 beat clip 5.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from repurposer.arabic import normalize
from repurposer.audio import percentile
from repurposer.transcript import Segment

# Phrases that open a useful short in Egyptian and Gulf business Arabic.
HOOK_PHRASES = (
    "أهم", "أكبر", "أخطر", "أغلب", "غلط", "غلطة", "مشكلة", "حل", "سر", "طريقة",
    "خطوة", "خطوات", "أول", "تاني", "تالت", "مثال", "دلوقتي", "بص", "فكرة", "قاعدة",
    "الفرق", "تجربة", "نتيجة", "رقم", "ليه", "إزاي", "ازاي", "ليه", "مستحيل",
    "مهم", "أهم حاجة", "خد بالك", "عايز", "لازم", "خلاص", "تمام",
)

_WEIGHTS = {
    "loudness": 0.40,
    "speech": 0.20,
    "hooks": 0.26,
    "duration_fit": 0.14,
}


@dataclass
class Moment:
    index: int
    start: float
    end: float
    score: float
    reasons: list[str] = field(default_factory=list)
    text: str = ""

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Candidate:
    start: float
    score: float
    loudness: float
    speech_ratio: float
    hooks: int
    duration_fit: float
    reasons: list[str]


def _frames_between(curve: list[float], frame_ms: int, start: float, end: float) -> list[float]:
    first = max(0, int(start * 1000 / frame_ms))
    last = min(len(curve), int(end * 1000 / frame_ms))
    return curve[first:last]


_HOOK_TOKENS = tuple(tuple(normalize(phrase).split()) for phrase in HOOK_PHRASES)


def count_hooks(text: str) -> int:
    """Count hook phrases, whole words only.

    Matching runs on tokens rather than substrings: "حل" is a hook, "حلو" is not.
    """
    tokens = tuple(normalize(text).split())
    if not tokens:
        return 0
    hits = 0
    for phrase in _HOOK_TOKENS:
        if not phrase:
            continue
        span = len(phrase)
        if any(tokens[i:i + span] == phrase for i in range(len(tokens) - span + 1)):
            hits += 1
    if "؟" in text or "?" in text:
        hits += 1
    if any(char.isdigit() or char in "٠١٢٣٤٥٦٧٨٩" for char in text):
        hits += 1
    return hits


def score_windows(
    curve: list[float],
    segments: list[Segment],
    total_duration: float,
    target_duration: float,
    frame_ms: int = 200,
    step: float = 1.0,
) -> list[Candidate]:
    """Score every possible window start on a fixed grid."""
    if total_duration <= 0:
        return []
    window = min(target_duration, total_duration)
    noise_floor = percentile(curve, 0.25) * 1.35 if curve else 0.0
    candidates: list[Candidate] = []
    start = 0.0
    while start + window <= total_duration + 1e-6:
        frames = _frames_between(curve, frame_ms, start, start + window)
        loudness = sum(frames) / len(frames) if frames else 0.0
        speech_ratio = (sum(1 for f in frames if f > noise_floor) / len(frames)) if frames else 0.0
        text = " ".join(s.text for s in segments if s.end > start and s.start < start + window)
        hooks = count_hooks(text)
        fit = 1.0
        reasons: list[str] = []

        if loudness > 0.62:
            reasons.append("loud, high-energy stretch")
        if speech_ratio > 0.85:
            reasons.append("almost no dead air")
        if hooks >= 2:
            reasons.append(f"{hooks} hook phrases or numbers")

        # Intro and outro are rarely the moment people share.
        edge_penalty = 0.0
        if start < total_duration * 0.04:
            edge_penalty += 0.06
        if start + window > total_duration * 0.96:
            edge_penalty += 0.06

        score = (
            _WEIGHTS["loudness"] * loudness
            + _WEIGHTS["speech"] * speech_ratio
            + _WEIGHTS["hooks"] * min(1.0, hooks / 3.0)
            + _WEIGHTS["duration_fit"] * fit
            - edge_penalty
        )
        candidates.append(
            Candidate(
                start=round(start, 3),
                score=round(score, 4),
                loudness=round(loudness, 4),
                speech_ratio=round(speech_ratio, 4),
                hooks=hooks,
                duration_fit=fit,
                reasons=reasons,
            )
        )
        start += step
    return candidates


def _snap_to_segment(start: float, end: float, segments: list[Segment], total_duration: float) -> tuple[float, float]:
    """Nudge clip edges onto transcript boundaries so a sentence is not cut in half."""
    snapped_start = start
    snapped_end = end
    for segment in segments:
        if segment.start < start and start - segment.start <= 2.5:
            snapped_start = segment.start
            break
    for segment in segments:
        if segment.end > snapped_end and segment.end - snapped_end <= 2.5:
            snapped_end = segment.end
            break
    snapped_start = max(0.0, min(snapped_start, max(total_duration - 1.0, 0.0)))
    snapped_end = min(total_duration, max(snapped_end, snapped_start + 1.0))
    return round(snapped_start, 3), round(snapped_end, 3)


def select_moments(
    curve: list[float],
    segments: list[Segment],
    total_duration: float,
    target_duration: float = 20.0,
    count: int = 3,
    min_gap: float = 6.0,
    frame_ms: int = 200,
) -> list[Moment]:
    """Non-maximum suppression over the scored windows."""
    candidates = score_windows(curve, segments, total_duration, target_duration, frame_ms=frame_ms)
    if not candidates:
        return []
    candidates.sort(key=lambda c: (-c.score, c.start))
    chosen: list[Moment] = []
    taken: list[tuple[float, float]] = []
    for candidate in candidates:
        start, end = _snap_to_segment(candidate.start, candidate.start + target_duration, segments, total_duration)
        if any(not (end + min_gap <= other_start or start >= other_end + min_gap) for other_start, other_end in taken):
            continue
        chosen.append(
            Moment(
                index=len(chosen) + 1,
                start=start,
                end=end,
                score=candidate.score,
                reasons=list(candidate.reasons) or ["steady speech"],
                text=" ".join(s.text for s in segments if s.end > start and s.start < end),
            )
        )
        taken.append((start, end))
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda m: m.start)
    for position, moment in enumerate(chosen, start=1):
        moment.index = position
    return chosen
