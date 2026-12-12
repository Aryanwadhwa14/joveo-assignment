import type { RunEnvelope } from "./types";

const BASE = "/api/backend";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function parseError(res: Response): Promise<never> {
  let detail = `Request failed (${res.status})`;
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) {
      detail = body.detail;
    }
  } catch {
    // Keep default message if body is not JSON.
  }
  throw new ApiError(res.status, detail);
}

export async function startRun(params: {
  rawRequest: string;
  structuredOverrides?: Record<string, unknown>;
  idempotencyKey?: string;
  requirePlanApproval?: boolean;
}): Promise<RunEnvelope> {
  const res = await fetch(`${BASE}/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      raw_request: params.rawRequest,
      structured_overrides: params.structuredOverrides,
      idempotency_key: params.idempotencyKey,
      require_plan_approval: Boolean(params.requirePlanApproval),
    }),
  });
  if (!res.ok) return parseError(res);
  return (await res.json()) as RunEnvelope;
}

export async function resumeRun(params: {
  threadId: string;
  answers?: Record<string, string>;
  planDecision?: Record<string, unknown>;
  interruptId: string | null;
  revision: number;
  cancelled?: boolean;
}): Promise<RunEnvelope> {
  const res = await fetch(`${BASE}/runs/${encodeURIComponent(params.threadId)}/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      answers: params.answers ?? {},
      plan_decision: params.planDecision,
      interrupt_id: params.interruptId,
      revision: params.revision,
      cancelled: Boolean(params.cancelled),
    }),
  });
  if (!res.ok) return parseError(res);
  return (await res.json()) as RunEnvelope;
}

export async function getRun(threadId: string): Promise<RunEnvelope> {
  const res = await fetch(`${BASE}/runs/${encodeURIComponent(threadId)}`, {
    cache: "no-store",
  });
  if (!res.ok) return parseError(res);
  return (await res.json()) as RunEnvelope;
}

export function exportUrl(threadId: string, format: "json" | "markdown"): string {
  return `${BASE}/runs/${encodeURIComponent(threadId)}/export?format=${format}`;
}

