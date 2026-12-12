"""Adzuna Jobs API client and bound LangChain @tool."""

from __future__ import annotations

import hashlib
import html
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
from langchain_core.tools import BaseTool, tool

from talentscout.schemas import Posting, RunWarning, SearchArgs, SearchAttempt, ToolResult

_ADZUNA_BASE = "https://api.adzuna.com/v1/api/jobs"
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MAX_EXCERPT_CHARS = 1200


def strip_markup(raw_text: str | None, max_chars: int = _MAX_EXCERPT_CHARS) -> str:
    """Strip HTML tags, unescape entities, collapse whitespace, and cap length."""
    if not raw_text:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", html.unescape(str(raw_text)))
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned[:max_chars]


def sanitize_source_url(raw_url: str | None) -> str | None:
    """Allow only HTTP(S) URLs and strip credential-bearing query params."""
    if not raw_url:
        return None
    parsed = urlparse(str(raw_url).strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    # Strip query/fragment if they contain credential-like keys.
    lower_q = parsed.query.lower()
    if any(k in lower_q for k in ("app_id=", "app_key=", "api_key=", "token=")):
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", parsed.query, ""))


def redact_secrets(text: str, secrets: tuple[str, ...]) -> str:
    """Redact any credential values from error messages or logs."""
    out = text
    for secret in secrets:
        if secret and secret in out:
            out = out.replace(secret, "***")
    return out


def _canonical_id_for(
    provider_id: str | None, url: str | None, title: str, employer: str | None
) -> str:
    if provider_id:
        return f"adzuna:{provider_id}"
    seed = f"{url or ''}|{title.lower()}|{(employer or '').lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    return f"adzuna:fp:{digest}"


def _normalize_posting(raw: dict[str, Any], query_label: str, fetched_at: str) -> Posting | None:
    title = strip_markup(raw.get("title"), max_chars=240)
    if not title:
        return None

    provider_id = str(raw["id"]).strip() if raw.get("id") is not None else None
    source_url = sanitize_source_url(raw.get("redirect_url"))
    company_obj = raw.get("company")
    employer = (
        strip_markup(company_obj.get("display_name"), max_chars=200)
        if isinstance(company_obj, dict) and company_obj.get("display_name")
        else None
    )
    loc_obj = raw.get("location")
    location = (
        strip_markup(loc_obj.get("display_name"), max_chars=200)
        if isinstance(loc_obj, dict) and loc_obj.get("display_name")
        else None
    )

    salary_min = (
        float(raw["salary_min"]) if isinstance(raw.get("salary_min"), (int, float)) else None
    )
    salary_max = (
        float(raw["salary_max"]) if isinstance(raw.get("salary_max"), (int, float)) else None
    )
    if salary_min is not None and salary_min < 0:
        salary_min = None
    if salary_max is not None and salary_max < 0:
        salary_max = None

    predicted_raw = raw.get("salary_is_predicted")
    is_predicted = str(predicted_raw).strip().lower() in ("1", "true", "yes")

    return Posting(
        canonical_id=_canonical_id_for(provider_id, source_url, title, employer),
        provider_id=provider_id,
        source="adzuna",
        source_url=source_url,
        title=title,
        employer=employer,
        location=location,
        created_at=str(raw["created"]).strip() if raw.get("created") else None,
        description_excerpt=strip_markup(raw.get("description")),
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=str(raw["salary_currency"]).strip().upper()
        if raw.get("salary_currency")
        else None,
        salary_period="annual" if (salary_min is not None or salary_max is not None) else None,
        salary_is_predicted=is_predicted,
        fetched_at=fetched_at,
        query_provenance=[query_label],
    )


class AdzunaClient:
    """Bounded, retry-aware Adzuna search client with secret redaction."""

    def __init__(
        self,
        *,
        app_id: str | None = None,
        app_key: str | None = None,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = 2,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._app_id = (app_id if app_id is not None else os.getenv("ADZUNA_APP_ID", "")).strip()
        self._app_key = (
            app_key if app_key is not None else os.getenv("ADZUNA_APP_KEY", "")
        ).strip()
        self._client = http_client
        self._sleep = sleep_fn
        self._max_retries = max_retries
        self._timeout = timeout_seconds

    def _get(self, url: str, params: dict[str, Any]) -> httpx.Response:
        if self._client is not None:
            return self._client.get(url, params=params, timeout=self._timeout)
        with httpx.Client(timeout=self._timeout) as client:
            return client.get(url, params=params)

    def search(self, args: SearchArgs, *, remaining_budget: int | None = None) -> ToolResult:
        """Execute a validated Adzuna search with bounded retries and safe error mapping."""
        now_iso = datetime.now(UTC).isoformat()
        secrets = (self._app_id, self._app_key)
        query_label = (
            f"{args.country_code}:{args.what}@{args.where}:p{args.page}:d{args.max_days_old}"
        )

        if remaining_budget is not None and remaining_budget <= 0:
            attempt = SearchAttempt(
                query=args.what,
                where=args.where,
                country_code=args.country_code,
                page=args.page,
                max_days_old=args.max_days_old,
                timestamp=now_iso,
                results_count=0,
                status="blocked_budget",
                http_attempts=0,
                error_detail="Physical API call budget exhausted before request.",
            )
            return ToolResult(
                attempt=attempt,
                warning=RunWarning(
                    code="adzuna_budget_exhausted",
                    message="Adzuna search skipped: physical API call budget exhausted.",
                    stage="execute_jobs_tool",
                ),
            )

        if not self._app_id or not self._app_key:
            attempt = SearchAttempt(
                query=args.what,
                where=args.where,
                country_code=args.country_code,
                page=args.page,
                max_days_old=args.max_days_old,
                timestamp=now_iso,
                results_count=0,
                status="auth_error",
                http_attempts=0,
                error_detail="Missing ADZUNA_APP_ID or ADZUNA_APP_KEY.",
            )
            return ToolResult(
                attempt=attempt,
                warning=RunWarning(
                    code="adzuna_missing_credentials",
                    message="Adzuna credentials are not configured.",
                    stage="execute_jobs_tool",
                ),
            )

        url = f"{_ADZUNA_BASE}/{args.country_code.lower()}/search/{args.page}"
        params: dict[str, Any] = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "what": args.what,
            "where": args.where,
            "results_per_page": args.results_per_page,
            "max_days_old": args.max_days_old,
        }

        max_attempts = 1 + self._max_retries
        if remaining_budget is not None:
            max_attempts = min(max_attempts, max(1, remaining_budget))

        attempts_used = 0
        last_status: str = "server_error"
        last_detail: str | None = None

        for attempt_idx in range(max_attempts):
            attempts_used += 1
            try:
                resp = self._get(url, params)
            except httpx.TimeoutException as exc:
                last_status = "timeout"
                last_detail = redact_secrets(f"Request timed out: {exc}", secrets)[:300]
                if attempt_idx + 1 < max_attempts:
                    self._sleep(min(2.0, 0.5 * (2**attempt_idx)))
                    continue
                break
            except httpx.HTTPError as exc:
                last_status = "server_error"
                last_detail = redact_secrets(f"HTTP transport error: {exc}", secrets)[:300]
                if attempt_idx + 1 < max_attempts:
                    self._sleep(min(2.0, 0.5 * (2**attempt_idx)))
                    continue
                break

            if resp.status_code in (401, 403):
                return ToolResult(
                    attempt=SearchAttempt(
                        query=args.what,
                        where=args.where,
                        country_code=args.country_code,
                        page=args.page,
                        max_days_old=args.max_days_old,
                        timestamp=now_iso,
                        results_count=0,
                        status="auth_error",
                        http_attempts=attempts_used,
                        error_detail=f"Adzuna authentication failed (HTTP {resp.status_code}).",
                    ),
                    warning=RunWarning(
                        code="adzuna_auth_error",
                        message=f"Adzuna rejected credentials (HTTP {resp.status_code}).",
                        stage="execute_jobs_tool",
                    ),
                )

            if resp.status_code == 429:
                last_status = "rate_limited"
                last_detail = "Adzuna rate limit exceeded (HTTP 429)."
                if attempt_idx + 1 < max_attempts:
                    retry_after = resp.headers.get("Retry-After", "")
                    try:
                        delay = min(5.0, max(0.25, float(retry_after)))
                    except ValueError:
                        delay = min(3.0, 0.75 * (2**attempt_idx))
                    self._sleep(delay)
                    continue
                break

            if resp.status_code >= 500:
                last_status = "server_error"
                last_detail = f"Adzuna server error (HTTP {resp.status_code})."
                if attempt_idx + 1 < max_attempts:
                    self._sleep(min(2.0, 0.5 * (2**attempt_idx)))
                    continue
                break

            if resp.status_code >= 400:
                return ToolResult(
                    attempt=SearchAttempt(
                        query=args.what,
                        where=args.where,
                        country_code=args.country_code,
                        page=args.page,
                        max_days_old=args.max_days_old,
                        timestamp=now_iso,
                        results_count=0,
                        status="server_error",
                        http_attempts=attempts_used,
                        error_detail=f"Adzuna client error (HTTP {resp.status_code}).",
                    ),
                    warning=RunWarning(
                        code="adzuna_client_error",
                        message=f"Adzuna returned HTTP {resp.status_code}.",
                        stage="execute_jobs_tool",
                    ),
                )

            try:
                payload = resp.json()
            except ValueError:
                return ToolResult(
                    attempt=SearchAttempt(
                        query=args.what,
                        where=args.where,
                        country_code=args.country_code,
                        page=args.page,
                        max_days_old=args.max_days_old,
                        timestamp=now_iso,
                        results_count=0,
                        status="invalid_json",
                        http_attempts=attempts_used,
                        error_detail="Adzuna returned malformed JSON.",
                    ),
                    warning=RunWarning(
                        code="adzuna_invalid_json",
                        message="Adzuna returned malformed JSON.",
                        stage="execute_jobs_tool",
                    ),
                )

            raw_results = payload.get("results")
            if not isinstance(raw_results, list):
                return ToolResult(
                    attempt=SearchAttempt(
                        query=args.what,
                        where=args.where,
                        country_code=args.country_code,
                        page=args.page,
                        max_days_old=args.max_days_old,
                        timestamp=now_iso,
                        results_count=0,
                        status="invalid_json",
                        http_attempts=attempts_used,
                        error_detail="Adzuna JSON missing 'results' list.",
                    ),
                    warning=RunWarning(
                        code="adzuna_invalid_payload",
                        message="Adzuna JSON response did not include a results list.",
                        stage="execute_jobs_tool",
                    ),
                )

            postings: list[Posting] = []
            for item in raw_results:
                if isinstance(item, dict):
                    normalized = _normalize_posting(item, query_label, now_iso)
                    if normalized is not None:
                        postings.append(normalized)

            provider_count = (
                int(payload["count"]) if isinstance(payload.get("count"), int) else None
            )
            status = "ok" if postings else "empty"
            return ToolResult(
                attempt=SearchAttempt(
                    query=args.what,
                    where=args.where,
                    country_code=args.country_code,
                    page=args.page,
                    max_days_old=args.max_days_old,
                    timestamp=now_iso,
                    results_count=len(postings),
                    provider_count=provider_count,
                    status=status,
                    http_attempts=attempts_used,
                ),
                postings=postings,
            )

        return ToolResult(
            attempt=SearchAttempt(
                query=args.what,
                where=args.where,
                country_code=args.country_code,
                page=args.page,
                max_days_old=args.max_days_old,
                timestamp=now_iso,
                results_count=0,
                status=last_status,  # type: ignore[arg-type]
                http_attempts=attempts_used,
                error_detail=last_detail,
            ),
            warning=RunWarning(
                code=f"adzuna_{last_status}",
                message=last_detail or f"Adzuna search failed with {last_status}.",
                stage="execute_jobs_tool",
            ),
        )


def make_search_jobs_tool(client: AdzunaClient) -> BaseTool:
    """Create a bound LangChain @tool for Adzuna job search."""

    @tool("search_jobs")
    def search_jobs(
        what: str,
        where: str,
        country_code: str,
        page: int = 1,
        results_per_page: int = 50,
        max_days_old: int = 30,
        remaining_budget: int | None = None,
    ) -> str:
        """Search real job postings via Adzuna for a planned role and geography."""
        args = SearchArgs(
            what=what,
            where=where,
            country_code=country_code,
            page=page,
            results_per_page=results_per_page,
            max_days_old=max_days_old,
        )
        result = client.search(args, remaining_budget=remaining_budget)
        return result.model_dump_json()

    return search_jobs
