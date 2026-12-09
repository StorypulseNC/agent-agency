"""Campaign Reviewer: decides scale / improve / terminate for every ad and post,
then asks the Campaign Reviewer agent for ranked "try this next" suggestions.

How it decides (all thresholds in config/settings.yaml under `review`):
1. Enough data first: no verdict before min_impressions and min_days.
2. Money test: cost per sale vs. a target from the product's price.
3. Find the break: where buyers drop off (hook, page/offer, checkout, promise).
Organic posts are compared with the product's own average.
"""

from __future__ import annotations

import csv
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .agent import RunContext
from .profile import ProductProfile
from .schemas import Suggestions
from .store import Store
from .tracking import kind_of

PAID = {"ad", "image", "video"}
ORGANIC = {"social"}

STAGE_ADVICE = {
    "hook": "People scroll past: test a new hook or image.",
    "page": "People click but don't buy: test the page, price or bonuses.",
    "checkout": "People add to cart but don't pay: simplify checkout or add a payment plan.",
    "promise": "People buy, then refund: make the promise match what the product delivers.",
    "cost": "Selling, but above target cost: tighten audience or creative.",
}


@dataclass
class Verdict:
    tracking_id: str
    kind: str
    verdict: str  # wait | scale | improve | terminate | winner | average | flop
    stage: str
    reason: str
    action: str
    numbers: dict


def _pct(a: float, b: float) -> float:
    return 100.0 * a / b if b else 0.0


def judge_paid(row: dict, price: float, rules: dict, attempts: int, ctr_floor: float) -> Verdict:
    tid = row["tracking_id"]
    net = price * (1 - rules.get("payment_fee_pct", 5) / 100)
    target_cpa = net / max(rules.get("target_return", 2), 0.1)
    spend, sales = row["spend"] or 0, row["purchases"] or 0
    cpa = spend / sales if sales else None
    nums = {
        "spend": round(spend, 2), "sales": sales, "cost_per_sale": round(cpa, 2) if cpa else None,
        "target_cost_per_sale": round(target_cpa, 2), "click_rate_pct": round(_pct(row["clicks"], row["impressions"]), 2),
        "conversion_pct": round(_pct(sales, row["clicks"]), 2), "refund_pct": round(_pct(row["refunds"], sales), 1),
    }

    if (row["impressions"] or 0) < rules.get("min_impressions", 1000) or (row["days"] or 0) < rules.get("min_days", 3):
        return Verdict(tid, kind_of(tid), "wait", "", "Not enough data yet; judging now would be guessing.", "keep running", nums)

    if not sales and spend >= rules.get("stop_multiple", 3) * target_cpa:
        return Verdict(tid, kind_of(tid), "terminate", _stage(row, rules, ctr_floor) or "cost",
                       f"${spend:.2f} spent with no sales (stop limit ${rules.get('stop_multiple', 3) * target_cpa:.2f}).",
                       "pause", nums)

    if cpa is not None and cpa <= target_cpa and nums["refund_pct"] <= rules.get("refund_ceiling_pct", 10):
        return Verdict(tid, kind_of(tid), "scale", "", f"Cost per sale ${cpa:.2f} is at or under the ${target_cpa:.2f} target.",
                       f"propose more budget (ad cap ${rules.get('ad_spend_monthly_cap_usd', 300)}/month)", nums)

    stage = _stage(row, rules, ctr_floor) or "cost"
    if attempts >= rules.get("max_fix_attempts", 3):
        return Verdict(tid, kind_of(tid), "terminate", stage, f"{attempts} improvement rounds without reaching target.", "pause", nums)
    return Verdict(tid, kind_of(tid), "improve", stage, STAGE_ADVICE[stage], "propose a fix and re-test", nums)


def _stage(row: dict, rules: dict, ctr_floor: float) -> str:
    if _pct(row["clicks"], row["impressions"]) < ctr_floor:
        return "hook"
    if row["add_to_cart"] and _pct(row["add_to_cart"] - row["purchases"], row["add_to_cart"]) > rules.get("cart_abandon_ceiling_pct", 70):
        return "checkout"
    if _pct(row["purchases"], row["clicks"]) < rules.get("conversion_floor_pct", 1.0):
        return "page"
    if row["purchases"] and _pct(row["refunds"], row["purchases"]) > rules.get("refund_ceiling_pct", 10):
        return "promise"
    return ""


def judge_organic(row: dict, average_rate: float, rules: dict) -> Verdict:
    tid = row["tracking_id"]
    rate = _pct(row["engagements"], row["impressions"])
    nums = {"engagement_pct": round(rate, 2), "average_pct": round(average_rate, 2), "link_clicks": row["clicks"],
            "signups": row["signups"], "sales": row["purchases"]}
    if (row["days"] or 0) < rules.get("organic_min_days", 2) or not row["impressions"]:
        return Verdict(tid, "social", "wait", "", "Give posts 2 to 3 days before judging.", "keep posting", nums)
    if row["purchases"] or (average_rate and rate >= 1.5 * average_rate):
        return Verdict(tid, "social", "winner", "", "Well above your average: turn it into a paid ad.", "propose as paid ad", nums)
    if average_rate and rate < 0.5 * average_rate:
        return Verdict(tid, "social", "flop", "hook", "Well below your average: don't repeat this angle as is.", "retire angle", nums)
    return Verdict(tid, "social", "average", "", "In line with your average.", "none", nums)


def adaptive_ctr_floor(totals: list[dict], rules: dict) -> float:
    """Starting rule until there is history; then 70% of this product's median click rate."""
    base = rules.get("ctr_floor_pct", 0.8)
    rates = [_pct(r["clicks"], r["impressions"]) for r in totals
             if kind_of(r["tracking_id"]) in PAID and (r["impressions"] or 0) >= rules.get("min_impressions", 1000)]
    if len(rates) >= 5:
        return max(base * 0.5, statistics.median(rates) * 0.7)
    return base


def review_campaigns(store: Store, profile: ProductProfile, rules: dict) -> list[Verdict]:
    totals = store.campaign_totals(profile.slug)
    price = profile.price or 0
    floor = adaptive_ctr_floor(totals, rules)
    organic = [r for r in totals if kind_of(r["tracking_id"]) in ORGANIC and r["impressions"]]
    avg = statistics.mean(_pct(r["engagements"], r["impressions"]) for r in organic) if organic else 0.0
    verdicts = []
    for row in totals:
        kind = kind_of(row["tracking_id"])
        if kind in ORGANIC:
            v = judge_organic(row, avg, rules)
        elif kind in PAID:
            if not price:
                v = Verdict(row["tracking_id"], kind, "wait", "", "Set the product price so cost per sale can be judged.", "add price", {})
            else:
                attempts = sum(1 for h in store.verdict_history(profile.slug, row["tracking_id"]) if h["verdict"] == "improve")
                v = judge_paid(row, price, rules, attempts, floor)
        else:
            continue
        if v.verdict == "terminate" and not rules.get("auto_pause_losers", True):
            v.action = "ask owner to pause"
        verdicts.append(v)
        store.add_verdict(profile.slug, v.tracking_id, v.verdict, v.stage, v.reason, v.action)
    return verdicts


async def suggest(ctx: RunContext, verdicts: list[Verdict]) -> Suggestions:
    from .team import CAMPAIGN_REVIEWER

    return await CAMPAIGN_REVIEWER.run(
        ctx,
        "Suggest what to try next based on these campaign verdicts.",
        {"verdicts": [asdict(v) for v in verdicts]},
    )


def render_review(profile: ProductProfile, verdicts: list[Verdict], sug: Suggestions) -> str:
    out = [f"# Campaign review: {profile.name}", f"{datetime.now(timezone.utc):%Y-%m-%d}", ""]
    if not verdicts:
        out.append("No results imported yet. Import a results file with `agency metrics import`.")
    else:
        out += ["| Tracking ID | Verdict | Where it breaks | Why | Action |", "| --- | --- | --- | --- | --- |"]
        for v in verdicts:
            out.append(f"| {v.tracking_id} | **{v.verdict}** | {v.stage or '-'} | {v.reason} | {v.action} |")
    out += ["", "## Try this next", ""] + [f"{i}. {t}" for i, t in enumerate(sug.try_this_next, 1)]
    out += ["", "## Only you can do these", ""] + [f"- {t}" for t in sug.for_owner]
    paused = [v for v in verdicts if v.action == "pause"]
    if paused:
        out += ["", "## Paused", "", "These were paused to stop spending. Until an ad platform is connected, pause them "
                "in the platform too: " + ", ".join(v.tracking_id for v in paused)]
    return "\n".join(out) + "\n"


# ---- importing results -------------------------------------------------------------
COLUMN_ALIASES = {
    "utm_content": "tracking_id", "ad_name": "tracking_id", "id": "tracking_id",
    "reach": "impressions", "views": "impressions", "link_clicks": "clicks",
    "adds_to_cart": "add_to_cart", "sales": "purchases", "orders": "purchases",
    "amount_spent": "spend", "cost": "spend", "likes_comments_shares": "engagements",
}


def read_metrics_csv(path: Path) -> list[dict]:
    """Reads a results CSV. Required: date, tracking_id (or utm_content). Other
    columns optional: impressions, clicks, add_to_cart, purchases, revenue, spend,
    refunds, signups, engagements, platform."""
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f):
            row = {}
            for key, value in raw.items():
                k = (key or "").strip().lower().replace(" ", "_")
                k = COLUMN_ALIASES.get(k, k)
                row[k] = (value or "").strip()
            if not row.get("tracking_id") or not row.get("date"):
                continue
            for f_ in Store.METRIC_FIELDS:
                try:
                    row[f_] = float(str(row.get(f_, 0) or 0).replace("$", "").replace(",", ""))
                except ValueError:
                    row[f_] = 0
                if f_ not in ("revenue", "spend"):
                    row[f_] = int(row[f_])
            rows.append(row)
    return rows
