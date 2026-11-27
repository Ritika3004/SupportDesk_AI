"""Sentiment heuristics and escalation policy."""

import re
from dataclasses import dataclass

NEGATIVE = {
    "angry": 0.6,
    "furious": 0.9,
    "ridiculous": 0.6,
    "terrible": 0.6,
    "horrible": 0.6,
    "worst": 0.7,
    "scam": 0.8,
    "useless": 0.6,
    "unacceptable": 0.8,
    "hate": 0.6,
    "disgusting": 0.7,
    "awful": 0.6,
    "pathetic": 0.7,
    "fraud": 0.8,
    "lawyer": 0.8,
    "sue": 0.8,
    "lawsuit": 0.9,
    "outraged": 0.9,
    "fed up": 0.7,
    "sick of": 0.7,
    "never again": 0.7,
    "joke": 0.4,
    "incompetent": 0.8,
    "waste": 0.4,
    "stupid": 0.6,
    "frustrated": 0.5,
    "frustrating": 0.5,
    "annoyed": 0.4,
    "disappointed": 0.4,
    "still waiting": 0.4,
    "chargeback": 0.7,
    "complaint": 0.4,
}
POSITIVE = {"thanks": 0.3, "thank you": 0.3, "great": 0.3, "perfect": 0.3, "awesome": 0.3}
HUMAN_RE = re.compile(
    r"\b(speak|talk|chat|connect|transfer)\b.{0,25}\b(human|agent|person|representative|manager|someone real)\b",
    re.I,
)
NEGATIVE_SENTIMENT_THRESHOLD = -0.5


def sentiment_score(text: str) -> float:
    """Return a score in [-1, 1]; negative means upset."""
    lower = text.lower()
    score = 0.0
    for phrase, w in NEGATIVE.items():
        if re.search(rf"\b{re.escape(phrase)}\b", lower):
            score -= w
    for phrase, w in POSITIVE.items():
        if re.search(rf"\b{re.escape(phrase)}\b", lower):
            score += w
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        score -= 0.4  # SHOUTING
    if "!!" in text:
        score -= 0.2
    return max(-1.0, min(1.0, score))


def wants_human(text: str) -> bool:
    return bool(HUMAN_RE.search(text))


@dataclass
class EscalationDecision:
    escalate: bool
    reason: str | None = None
    failure: bool = False


def decide(
    *,
    sentiment: float,
    asked_for_human: bool,
    answered: bool,
    used_tools: bool,
    top_similarity: float,
    prior_failures: int,
    min_similarity: float,
    failure_threshold: int,
) -> EscalationDecision:
    if asked_for_human:
        return EscalationDecision(True, "customer_requested_human")
    if sentiment <= NEGATIVE_SENTIMENT_THRESHOLD:
        return EscalationDecision(True, "negative_sentiment")
    failure = not answered
    if failure and not used_tools and top_similarity < min_similarity:
        return EscalationDecision(True, "low_retrieval_confidence", failure=True)
    if failure and prior_failures + 1 >= failure_threshold:
        return EscalationDecision(True, "repeated_failure", failure=True)
    return EscalationDecision(False, None, failure=failure)
