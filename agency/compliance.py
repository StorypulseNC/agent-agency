"""Rule-based compliance scan: a free, instant first check that runs on every draft
before the Compliance Checker agent and before the owner sees anything.

It catches the most common ways ads get banned or break the law. It is a safety net,
not legal advice: the agent review and the owner's approval still apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# (pattern, severity, problem, fix)
RULES: list[tuple[str, str, str, str]] = [
    (r"\$\s?\d[\d,]*\s*(k\b|per|/|a)\s*(day|week|month|year|mo|wk)", "block",
     "Specific income claim", "Remove the money figure, or back it with documented typical results."),
    (r"\b(make|earn|making|earning)\s+(money|\$|income|a living)\b", "block",
     "Income promise", "Describe what the product teaches, not money the buyer will make."),
    (r"\b(get rich|financial freedom|passive income|quit your job)\b", "block",
     "Get-rich language", "Remove; platforms ban this and the FTC treats it as deceptive."),
    (r"\b(cure[sd]?|heal[s]?|treat[s]?|diagnos\w*|prevent[s]? (disease|illness))\b", "block",
     "Medical claim", "Remove health and medical claims."),
    (r"\blose \d+\s*(lbs?|pounds|kg|kilos)\b", "block",
     "Weight-loss result claim", "Remove specific weight-loss results."),
    (r"\b(only \d+ (left|spots?|seats?)|last chance|ends (tonight|today|soon)|act now)\b", "block",
     "Urgency or scarcity", "Use only if it is literally true, with the real deadline or number."),
    (r"\b(guaranteed|100% (success|results)|risk[- ]free results|works for everyone)\b", "block",
     "Guaranteed outcome", "Promise the process or a money-back guarantee with terms, not results."),
    (r"\bare you (depressed|overweight|fat|broke|in debt|single|lonely|anxious|sick)\b", "block",
     "Personal attribute targeting", "Ad policy: don't assert or imply the viewer's personal traits."),
    (r"\b(as seen on|featured (in|on)|award[- ]winning|doctor[- ]recommended)\b", "warn",
     "Credential or press claim", "Keep only if true and you can show it."),
    (r"\b(best|#1|number one|world'?s (best|leading)|top[- ]rated)\b", "warn",
     "Unproven superlative", "Soften, or keep only with proof."),
    (r"(\"|“)[^\"”]{10,}(\"|”)\s*[-–—]\s*[A-Z][a-z]+", "warn",
     "Looks like a testimonial", "Use real testimonials only, with permission."),
]

_COMPILED = [(re.compile(p, re.IGNORECASE), sev, prob, fix) for p, sev, prob, fix in RULES]


@dataclass
class RuleHit:
    item: str
    severity: str
    issue: str
    fix: str
    quote: str


def scan(item: str, text: str) -> list[RuleHit]:
    hits = []
    for rx, sev, problem, fix in _COMPILED:
        m = rx.search(text or "")
        if m:
            hits.append(RuleHit(item=item, severity=sev, issue=problem, fix=fix, quote=m.group(0)))
    return hits


def scan_all(drafts: dict[str, str]) -> list[RuleHit]:
    out: list[RuleHit] = []
    for item, text in drafts.items():
        out += scan(item, text)
    return out
