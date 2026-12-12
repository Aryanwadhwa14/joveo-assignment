"""Deterministic Markdown renderer for a validated MarketBrief."""

from __future__ import annotations

from talentscout.schemas import MarketBrief


def render_brief_markdown(brief: MarketBrief) -> str:
    """Render a validated MarketBrief object to Markdown with full JSON parity."""
    mode = "Degraded deterministic fallback" if brief.is_degraded else "Full validated brief"
    notes = brief.run_notes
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

    # Recency & Top Employers
    known_dates = notes.dates.get("known_dates", 0)
    recent_14d = notes.dates.get("recent_14d", 0)
    lines.extend(
        [
            "",
            "## Demand, Recency & Top Employers",
            f"- **Recent postings (<=14 days):** {recent_14d}/{known_dates} with known dates",
        ]
    )
    if notes.top_employers:
        for emp in notes.top_employers:
            lines.append(f"- {emp['employer']}: {emp['count']} posting(s)")
    else:
        lines.append("- No employer distribution recorded.")

    # Compensation & Disclosure Rate
    comp = notes.compensation_summary
    lines.extend(["", "## Compensation & Disclosure"])
    if comp:
        cov_pct = round(float(comp.get("disclosure_coverage", 0.0)) * 100, 1)
        lines.append(
            f"- **Disclosure coverage:** {comp.get('disclosed_count', 0)}/"
            f"{notes.counts.get('relevant', 0)} ({cov_pct}%), "
            f"usable annual observations: {comp.get('usable_count', 0)}"
        )

    rec = brief.recommendations
    if rec.salary_band is not None:
        sb = rec.salary_band
        lines.append(
            f"- **Salary Band ({sb.currency}, {sb.period}):** "
            f"Q1 {sb.q1:,.0f} | Median {sb.median:,.0f} | Q3 {sb.q3:,.0f}"
        )
    else:
        lines.append("- **Salary Band:** Unavailable (insufficient disclosed annual pay)")

    # Skill Frequencies
    lines.extend(["", "## Skill Frequencies"])
    if notes.skill_frequencies:
        for sk in notes.skill_frequencies[:15]:
            pct = round(float(sk.get("share_of_analyzed", 0.0)) * 100, 1)
            lines.append(
                f"- **{sk['skill']}:** {sk['count']}/{sk['analyzed_denominator']} "
                f"({pct}% of analyzed; {sk['confidence']} confidence)"
            )
    else:
        lines.append("- No grounded skill frequencies recorded.")

    skills_str = ", ".join(rec.top_skills) if rec.top_skills else "None identified"
    lines.extend(
        [
            "",
            "## Recommendations",
            f"- **Target Title:** {rec.title}",
            f"- **Top Skills:** {skills_str}",
            f"- **Rationale:** {rec.rationale}",
        ]
    )

    if notes.questions_answers:
        lines.extend(["", "## Clarification Transcript"])
        for turn in notes.questions_answers:
            lines.append(f"- **Round {turn.get('round')}:**")
            qs = turn.get("questions", [])
            ans = turn.get("answers", {})
            for q_text in qs:
                lines.append(f"  - Q: {q_text}")
            for k, v in ans.items():
                lines.append(f"  - A ({k}): {v}")

    lines.extend(["", "## Run Notes & Counts"])
    for k, v in notes.counts.items():
        lines.append(f"- `{k}`: {v}")

    if notes.assumptions:
        lines.extend(["", "### Assumptions"])
        lines.extend(f"- {a}" for a in notes.assumptions)

    if notes.limitations:
        lines.extend(["", "### Limitations"])
        lines.extend(f"- {lim}" for lim in notes.limitations)

    if notes.warnings:
        lines.extend(["", "### Warnings"])
        for w in notes.warnings:
            lines.append(f"- `{w.get('code')}` ({w.get('stage')}): {w.get('message')}")

    lines.extend(["", f"## Source Index ({len(brief.source_index)} postings)"])
    for src in brief.source_index[:30]:
        url_part = f" — {src.source_url}" if src.source_url else ""
        emp = src.employer or "Unknown employer"
        loc = src.location or "Unknown location"
        lines.append(f"- `{src.canonical_id}`: {src.title} | {emp} | {loc}{url_part}")

    return "\n".join(lines) + "\n"
