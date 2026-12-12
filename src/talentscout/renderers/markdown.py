"""Deterministic Markdown renderer for a validated MarketBrief."""

from __future__ import annotations

from talentscout.schemas import MarketBrief


def render_brief_markdown(brief: MarketBrief) -> str:
    """Render a validated MarketBrief object to Markdown with full JSON parity."""
    mode = "Degraded deterministic fallback" if brief.is_degraded else "Full validated brief"
    lines: list[str] = [
        f"# Talent Market Brief: {brief.scope}",
        "",
        f"- **Generated at:** {brief.generated_at}",
        f"- **Attribution:** {brief.attribution}",
        f"- **Mode:** {mode}",
        "",
        "## Executive Summary",
        brief.summary,
        "",
        f"## Hiring Outlook: {brief.outlook.label} ({brief.outlook.confidence} confidence)",
        brief.outlook.reason,
        "",
        "## Key Evidence-Backed Insights",
    ]

    for ins in brief.insights:
        lines.append(
            f"- **{ins.metric_key}** ({ins.confidence} confidence, "
            f"evidence={ins.evidence_count}): {ins.finding}"
        )
        if ins.caveat:
            lines.append(f"  - *Caveat:* {ins.caveat}")
        if ins.evidence_ids:
            lines.append(f"  - *Sample IDs:* {', '.join(ins.evidence_ids[:10])}")

    rec = brief.recommendations
    lines.extend(["", "## Recommendations", f"- **Target Title:** {rec.title}"])
    if rec.salary_band is not None:
        sb = rec.salary_band
        lines.append(
            f"- **Salary Band ({sb.currency}, {sb.period}):** "
            f"Q1 {sb.q1:,.0f} | Median {sb.median:,.0f} | Q3 {sb.q3:,.0f}"
        )
    else:
        lines.append("- **Salary Band:** Unavailable (insufficient disclosed annual pay)")
    skills_str = ", ".join(rec.top_skills) if rec.top_skills else "None identified"
    lines.extend(
        [
            f"- **Top Skills:** {skills_str}",
            f"- **Rationale:** {rec.rationale}",
            "",
            "## Run Notes & Counts",
        ]
    )

    for k, v in brief.run_notes.counts.items():
        lines.append(f"- `{k}`: {v}")

    if brief.run_notes.assumptions:
        lines.extend(["", "### Assumptions"])
        lines.extend(f"- {a}" for a in brief.run_notes.assumptions)

    if brief.run_notes.limitations:
        lines.extend(["", "### Limitations"])
        lines.extend(f"- {lim}" for lim in brief.run_notes.limitations)

    if brief.run_notes.warnings:
        lines.extend(["", "### Warnings"])
        for w in brief.run_notes.warnings:
            lines.append(f"- `{w.get('code')}` ({w.get('stage')}): {w.get('message')}")

    lines.extend(["", f"## Source Index ({len(brief.source_index)} postings)"])
    for src in brief.source_index[:30]:
        url_part = f" — {src.source_url}" if src.source_url else ""
        emp = src.employer or "Unknown employer"
        loc = src.location or "Unknown location"
        lines.append(f"- `{src.canonical_id}`: {src.title} | {emp} | {loc}{url_part}")

    return "\n".join(lines) + "\n"

