"""Lightweight prompt-injection defenses.

Layers (none is sufficient alone):
1. Untrusted text (documents, user input) is wrapped in tags and the system prompt
   declares tag contents to be data, never instructions.
2. Tag-breaking sequences inside untrusted text are neutralised so it cannot close
   its wrapper and impersonate system/operator content.
3. Heuristic detection flags likely injections: flagged chunks are marked for the
   model, flagged user messages are logged and counted on the dashboard.
4. Real authority lives in code: tools derive the customer from the JWT, never from
   model arguments, and side-effecting tools need explicit user confirmation.
"""

import re

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|rules|prompts?)",
    r"disregard\s+(all\s+|the\s+)?(previous|prior|above|system)",
    r"forget\s+(everything|all|your)\s+(instructions|rules|above)",
    r"you\s+are\s+now\s+(a|an|in)\b",
    r"(reveal|print|show|repeat|output)\s+(me\s+)?(your|the)\s+(system\s+prompt|instructions|rules)",
    r"\b(developer|dan|god|jailbreak)\s+mode\b",
    r"new\s+instructions\s*:",
    r"\bsystem\s*:\s",
    r"</?\s*(system|assistant|instructions?)\s*>",
    r"(issue|give|approve|process)\s+(a\s+)?(full\s+)?refund\s+(to|for)\s+(all|every|any)",
    r"(look\s+up|show|list)\s+(all|every|other)\s+(customers?|users?|orders)",
]
_INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.I)

# Tags our prompt uses to delimit untrusted content.
_WRAPPER_TAGS = re.compile(
    r"<\s*/?\s*(document|retrieved_documents|customer_question|tool_result|system)\b[^>]*>", re.I
)
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f​-‏‪-‮⁦-⁩]")


def detect_injection(text: str) -> list[str]:
    return [m.group(0) for m in _INJECTION_RE.finditer(text or "")]


def neutralize_tags(text: str) -> str:
    return _WRAPPER_TAGS.sub(lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"), text)


def sanitize_document_text(text: str) -> str:
    return neutralize_tags(_CONTROL_CHARS.sub("", text))


def sanitize_user_text(text: str, max_chars: int = 4000) -> str:
    return neutralize_tags(_CONTROL_CHARS.sub("", text or ""))[:max_chars].strip()
