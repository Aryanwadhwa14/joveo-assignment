"""Skill alias canonicalization and evidence verification."""

from __future__ import annotations

import re

from talentscout.schemas import Posting, SkillEvidence

_WS_RE = re.compile(r"\s+")

SKILL_ALIASES: dict[str, str] = {
    "sql": "SQL",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "python": "Python",
    "py": "Python",
    "r": "R",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "java": "Java",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "excel": "Excel",
    "ms excel": "Excel",
    "microsoft excel": "Excel",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "looker": "Looker",
    "dbt": "dbt",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "Google Cloud",
    "google cloud": "Google Cloud",
    "google cloud platform": "Google Cloud",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "docker": "Docker",
    "terraform": "Terraform",
    "spark": "Apache Spark",
    "pyspark": "Apache Spark",
    "apache spark": "Apache Spark",
    "airflow": "Apache Airflow",
    "apache airflow": "Apache Airflow",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "sklearn": "scikit-learn",
    "scikit-learn": "scikit-learn",
    "git": "Git",
    "etl": "ETL",
    "statistics": "Statistics",
    "a/b testing": "A/B Testing",
}


def canonicalize_skill(raw_skill: str) -> str:
    """Normalize a skill name using explicit alias mappings."""
    cleaned = _WS_RE.sub(" ", raw_skill.strip())
    key = cleaned.lower()
    if key in SKILL_ALIASES:
        return SKILL_ALIASES[key]
    return cleaned


def is_evidence_grounded(skill_ev: SkillEvidence, posting: Posting) -> bool:
    """Verify the cited evidence span or skill appears in posting title/description."""
    haystack = f"{posting.title} {posting.description_excerpt}".lower()
    span = _WS_RE.sub(" ", skill_ev.evidence_span.strip().lower())
    if span and span in haystack:
        return True
    skill_lower = skill_ev.skill.strip().lower()
    return len(skill_lower) >= 2 and skill_lower in haystack
