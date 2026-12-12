"""Deterministic posting deduplication preserving provenance."""

from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

from talentscout.schemas import Posting

_NORM_RE = re.compile(r"[^a-z0-9]+")


def _norm_text(value: str | None) -> str:
    if not value:
        return ""
    return _NORM_RE.sub(" ", value.lower()).strip()


def _canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    if not parsed.netloc:
        return None
    return urlunparse(
        (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", "", "")
    )


def _fallback_fingerprint(posting: Posting) -> str | None:
    title = _norm_text(posting.title)
    employer = _norm_text(posting.employer)
    location = _norm_text(posting.location)
    if not (title and employer and location):
        return None
    desc_head = _norm_text(posting.description_excerpt)[:120]
    seed = f"{title}|{employer}|{location}|{desc_head}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]


def dedupe_postings(
    existing: dict[str, dict[str, Any]],
    incoming: list[Posting],
    *,
    max_candidates: int = 300,
) -> tuple[dict[str, dict[str, Any]], list[str], int]:
    """Merge incoming postings into existing map, returning (updated, new_ids, dup_count)."""
    updated = {k: dict(v) for k, v in existing.items()}

    by_provider_id: dict[str, str] = {}
    by_url: dict[str, str] = {}
    by_fp: dict[str, str] = {}

    for cid, raw in updated.items():
        pid = raw.get("provider_id")
        if pid:
            by_provider_id[str(pid)] = cid
        curl = _canonical_url(raw.get("source_url"))
        if curl:
            by_url[curl] = cid
        p = Posting.model_validate(raw)
        fp = _fallback_fingerprint(p)
        if fp:
            by_fp[fp] = cid

    new_ids: list[str] = []
    dup_count = 0

    for posting in incoming:
        matched_cid: str | None = None
        if posting.provider_id and posting.provider_id in by_provider_id:
            matched_cid = by_provider_id[posting.provider_id]
        else:
            curl = _canonical_url(posting.source_url)
            if curl and curl in by_url:
                matched_cid = by_url[curl]
            elif not posting.provider_id:
                fp = _fallback_fingerprint(posting)
                if fp and fp in by_fp:
                    matched_cid = by_fp[fp]

        if matched_cid is not None:
            dup_count += 1
            prev_prov = list(updated[matched_cid].get("query_provenance", []))
            for q in posting.query_provenance:
                if q not in prev_prov:
                    prev_prov.append(q)
            updated[matched_cid]["query_provenance"] = prev_prov
            continue

        if len(updated) >= max_candidates:
            continue

        cid = posting.canonical_id
        if cid in updated:
            cid = f"{cid}:{len(updated)}"
            posting = posting.model_copy(update={"canonical_id": cid})

        updated[cid] = posting.model_dump(mode="json")
        new_ids.append(cid)

        if posting.provider_id:
            by_provider_id[posting.provider_id] = cid
        curl = _canonical_url(posting.source_url)
        if curl:
            by_url[curl] = cid
        fp = _fallback_fingerprint(posting)
        if fp:
            by_fp[fp] = cid

    return updated, new_ids, dup_count
