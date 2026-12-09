"""Renders a run's results as one readable Markdown launch kit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .profile import ProductProfile

if TYPE_CHECKING:
    from .pipeline import RunResult


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) if items else "- (none)"


def _src(url: str) -> str:
    return f" ([source]({url}))" if url else ""


def render_report(p: ProductProfile, r: "RunResult") -> str:
    a, c, l, s, k, pm = r.audience, r.competitors, r.leads, r.strategy, r.copy, r.pm
    out: list[str] = []
    w = out.append

    w(f"# Launch kit: {p.name}\n")
    w(f"Run `{r.run_id}` · cost ${r.cost:.4f}" + (" · **MOCK RUN: example data, no real research**" if r.mock else ""))
    w("\n## Summary\n")
    w(pm.summary + "\n")
    w("**Highlights**\n\n" + _bullets(pm.highlights) + "\n")
    w("**Risks**\n\n" + _bullets(pm.risks) + "\n")
    w("**Next steps**\n\n" + _bullets(pm.next_steps) + "\n")
    w("**Try this next**\n\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(pm.try_this_next, 1)) + "\n")
    w(f"**Waiting for your approval:** {len(r.approval_ids)} drafts. Run `agency queue list` to review.\n")

    w("\n## Audience\n")
    w(f"{a.summary} (confidence: {a.confidence})\n")
    w("**Segments**\n\n" + "\n".join(f"- **{x.name}**: {x.description}" for x in a.segments) + "\n")
    w("**Pains**\n\n" + "\n".join(f"- {x.text}{_src(x.source_url)}" for x in a.pains) + "\n")
    w("**Desires**\n\n" + "\n".join(f"- {x.text}{_src(x.source_url)}" for x in a.desires) + "\n")
    w("**Objections**\n\n" + "\n".join(f"- {x.text}{_src(x.source_url)}" for x in a.objections) + "\n")
    w("**Words buyers use**\n\n" + _bullets([f'"{x}"' for x in a.buyer_phrases]) + "\n")
    w("**Where they gather**\n\n" + _bullets(a.where_they_gather) + "\n")

    w("\n## Competitors\n")
    w(f"{c.summary} (confidence: {c.confidence})\n")
    if c.competitors:
        w("| Competitor | Offer | Price | Weaknesses |\n| --- | --- | --- | --- |")
        for x in c.competitors:
            name = f"[{x.name}]({x.url})" if x.url else x.name
            w(f"| {name} | {x.offer} | {x.price} | {'; '.join(x.weaknesses)} |")
        w("")
    w("**Gaps to own**\n\n" + _bullets(c.gaps) + "\n")
    if c.pricing_notes:
        w(f"**Pricing:** {c.pricing_notes}\n")

    w("\n## Leads\n")
    w(l.summary + "\n")
    if l.leads:
        w("| Lead | Type | Priority | Why |\n| --- | --- | --- | --- |")
        for x in l.leads:
            name = f"[{x.name}]({x.website})" if x.website else x.name
            w(f"| {name} | {x.kind} | {x.priority} | {x.why_fit} |")
        w("")

    w("\n## Strategy\n")
    w(f"**Positioning:** {s.positioning}\n")
    w(f"**Target:** {s.target_segment}\n")
    w(f"**Big promise:** {s.big_promise}\n")
    w(f"**Offer:** {s.offer.price}; bonuses: {', '.join(s.offer.bonuses) or 'none'}; guarantee: {s.offer.guarantee or 'none'}\n")
    w("**Angles**\n\n" + "\n".join(f"- **{x.name}**: \"{x.hook}\" ({x.why_it_works})" for x in s.angles) + "\n")
    w("**Launch plan**\n\n" + "\n".join(f"- **{x.when}**: {x.action}" for x in s.launch_plan) + "\n")
    w("**What we'll measure**\n\n" + _bullets(s.kpis) + "\n")

    w("\n## Drafts (waiting for approval)\n")
    for ad in k.ads:
        w(f"### {ad.platform} ad · {ad.angle}\n\n**Headline:** {ad.headline}\n\n{ad.primary_text}\n\n**Button:** {ad.cta}\n")
    if k.video_hooks:
        w("### Video hooks\n\n" + _bullets(k.video_hooks) + "\n")
    for e in k.emails:
        w(f"### Email · {e.subject}\n\n*{e.preview}*\n\n{e.body}\n")
    if k.sales_page:
        sp = k.sales_page
        w(f"### Sales page outline\n\n**{sp.headline}**\n\n{sp.subheadline}\n\n" + _bullets(sp.sections) + f"\n\n**Button:** {sp.cta}\n")
    if k.claims_to_verify:
        w("### Claims you must confirm are true before publishing\n\n" + _bullets(k.claims_to_verify) + "\n")

    cr = getattr(r, "compliance", None)
    if cr is not None:
        w("\n## Compliance check\n")
        must = [i for i in cr.issues if i.severity == "block"]
        w(f"{len(cr.issues)} issues found, **{len(must)} must be fixed** before publishing.\n" if cr.issues else "No issues found.\n")
        for i in cr.issues:
            w(f"- **{'MUST FIX' if i.severity == 'block' else 'check'}** · {i.item}: {i.issue}. Fix: {i.fix}")
        w("")

    if getattr(r, "landing", None) is not None:
        w("\n## Studio\n")
        w(f"- **Landing page:** `{r.run_dir.name}/landing.html` (open it in your browser)")
        w(f"- **Image concepts:** {len(r.creative.images)} (generate after approval: `agency images {r.run_id}`)")
        w(f"- **Video scripts:** {len(r.videos.videos)} (render: `agency video {r.run_id}`)")
        w(f"- **Emails planned:** {len(r.emails.emails)} across sequences: {', '.join(sorted({e.sequence for e in r.emails.emails}))}")
        w(f"- **Social posts:** {len(r.social.posts)} over 14 days")
        w(f"- **Outreach drafts:** {len(r.outreach.messages)} for hot and warm leads\n")
        if r.emails.lead_magnet_idea:
            w(f"**Lead magnet idea:** {r.emails.lead_magnet_idea}\n")
        if r.social.posts:
            w("| Day | Platform | Format | Caption |\n| --- | --- | --- | --- |")
            for p_ in sorted(r.social.posts, key=lambda x: x.day):
                w(f"| {p_.day} | {p_.platform} | {p_.format} | {p_.caption[:90]} |")
            w("")
    return "\n".join(out)
