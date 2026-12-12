"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, getRun, resumeRun, startRun } from "@/lib/api";
import type { RunEnvelope } from "@/lib/types";
import { ArrowRightIcon } from "./Icons";
import { ReportCanvas } from "./ReportCanvas";
import styles from "./ScoutWorkspace.module.css";

const THREAD_STORAGE_KEY = "talentscout_active_thread_id";

export function ScoutWorkspace() {
  const [rawRequest, setRawRequest] = useState("");
  const [cityOverride, setCityOverride] = useState("");
  const [workMode, setWorkMode] = useState("unspecified");
  const [currencyOverride, setCurrencyOverride] = useState("");
  const [envelope, setEnvelope] = useState<RunEnvelope | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const firstQuestionRef = useRef<HTMLInputElement | null>(null);

  // Restore existing thread on refresh without restarting automatically.
  useEffect(() => {
    const savedId = window.sessionStorage.getItem(THREAD_STORAGE_KEY);
    if (!savedId) return;
    let active = true;
    getRun(savedId)
      .then((env) => {
        if (active) setEnvelope(env);
      })
      .catch((err: unknown) => {
        if (!active) return;
        window.sessionStorage.removeItem(THREAD_STORAGE_KEY);
        if (err instanceof ApiError && err.status === 404) {
          setErrorMsg(
            "Previous session expired (in-memory checkpoints reset when the API restarts). You can start a new research run."
          );
        }
      });
    return () => {
      active = false;
    };
  }, []);

  // Move keyboard focus to the first clarification input when an interrupt arrives.
  useEffect(() => {
    if (envelope?.status === "awaiting_input" && envelope.questions.length > 0) {
      firstQuestionRef.current?.focus();
    }
  }, [envelope?.interrupt_id, envelope?.status, envelope?.questions.length]);

  async function handleStart(e: FormEvent) {
    e.preventDefault();
    if (isSubmitting) return;
    const trimmed = rawRequest.trim();
    if (trimmed.length < 2) {
      setErrorMsg("Enter a role and location (for example: Data Analyst, Bangalore).");
      return;
    }

    setErrorMsg(null);
    setFieldErrors({});
    setIsSubmitting(true);

    const overrides: Record<string, unknown> = {};
    if (cityOverride.trim()) overrides.city = cityOverride.trim();
    if (workMode !== "unspecified") overrides.work_mode = workMode;
    if (currencyOverride.trim()) overrides.currency = currencyOverride.trim().toUpperCase();

    try {
      const env = await startRun({
        rawRequest: trimmed,
        structuredOverrides: Object.keys(overrides).length > 0 ? overrides : undefined,
        idempotencyKey: `${Date.now()}-${trimmed.slice(0, 24)}`,
      });
      window.sessionStorage.setItem(THREAD_STORAGE_KEY, env.thread_id);
      setEnvelope(env);
      setAnswers({});
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start research run.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleResume(e: FormEvent) {
    e.preventDefault();
    if (!envelope || isSubmitting) return;

    const missing: Record<string, string> = {};
    for (const q of envelope.questions) {
      if (q.required && !(answers[q.id] ?? "").trim()) {
        missing[q.id] = "Please provide an answer before continuing.";
      }
    }
    if (Object.keys(missing).length > 0) {
      setFieldErrors(missing);
      return;
    }

    setErrorMsg(null);
    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const updated = await resumeRun({
        threadId: envelope.thread_id,
        answers,
        interruptId: envelope.interrupt_id,
        revision: envelope.revision,
      });
      setEnvelope(updated);
      setAnswers({});
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 409) {
        setErrorMsg("This clarification step was already submitted or is stale. Refreshing state.");
        getRun(envelope.thread_id).then(setEnvelope).catch(() => {});
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Failed to resume run.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleCancel() {
    if (!envelope || isSubmitting) return;
    setIsSubmitting(true);
    setErrorMsg(null);
    try {
      const updated = await resumeRun({
        threadId: envelope.thread_id,
        answers: {},
        interruptId: envelope.interrupt_id,
        revision: envelope.revision,
        cancelled: true,
      });
      setEnvelope(updated);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to cancel run.");
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleReset() {
    window.sessionStorage.removeItem(THREAD_STORAGE_KEY);
    setEnvelope(null);
    setAnswers({});
    setFieldErrors({});
    setErrorMsg(null);
  }

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar} aria-label="Research controls">
        <div>
          <h1 className={styles.panelTitle}>Talent Market Scout</h1>
          <p className={styles.panelDesc}>
            Enter a hiring request. Ambiguous requests pause for clarification on the same
            LangGraph thread.
          </p>
        </div>

        <form onSubmit={handleStart} className={styles.form}>
          <div>
            <label htmlFor="raw-request" className={styles.label}>
              Hiring request
            </label>
            <textarea
              id="raw-request"
              className={styles.textarea}
              placeholder="e.g., Data Analyst, Bangalore or Engineer, Texas"
              value={rawRequest}
              onChange={(e) => setRawRequest(e.target.value)}
              disabled={isSubmitting || envelope?.status === "awaiting_input"}
            />
          </div>

          <div className={styles.prefillRow} aria-label="Example prompts">
            <button
              type="button"
              className={styles.prefillBtn}
              disabled={isSubmitting || envelope?.status === "awaiting_input"}
              onClick={() => setRawRequest("Data Analyst, Bangalore")}
            >
              Data Analyst, Bangalore
            </button>
            <button
              type="button"
              className={styles.prefillBtn}
              disabled={isSubmitting || envelope?.status === "awaiting_input"}
              onClick={() => setRawRequest("Engineer, Texas")}
            >
              Engineer, Texas (ambiguous)
            </button>
          </div>

          <details className={styles.details}>
            <summary className={styles.detailsSummary}>Optional scope constraints</summary>
            <div className={styles.detailsGrid}>
              <div>
                <label htmlFor="city-override" className={styles.label}>
                  City
                </label>
                <input
                  id="city-override"
                  className={styles.input}
                  value={cityOverride}
                  onChange={(e) => setCityOverride(e.target.value)}
                  placeholder="Optional"
                  disabled={isSubmitting}
                />
              </div>
              <div>
                <label htmlFor="work-mode" className={styles.label}>
                  Work mode
                </label>
                <select
                  id="work-mode"
                  className={styles.select}
                  value={workMode}
                  onChange={(e) => setWorkMode(e.target.value)}
                  disabled={isSubmitting}
                >
                  <option value="unspecified">Unspecified</option>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="onsite">Onsite</option>
                </select>
              </div>
              <div>
                <label htmlFor="currency-override" className={styles.label}>
                  Currency
                </label>
                <input
                  id="currency-override"
                  className={styles.input}
                  value={currencyOverride}
                  onChange={(e) => setCurrencyOverride(e.target.value)}
                  placeholder="e.g., INR, USD"
                  maxLength={4}
                  disabled={isSubmitting}
                />
              </div>
            </div>
          </details>

          <div className={styles.btnRow}>
            <button
              type="submit"
              className={styles.primaryBtn}
              disabled={isSubmitting || envelope?.status === "awaiting_input"}
            >
              <span>{isSubmitting ? "Running..." : "Start research"}</span>
              <ArrowRightIcon />
            </button>
            {envelope && (
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={handleReset}
                disabled={isSubmitting}
              >
                New run
              </button>
            )}
          </div>
        </form>

        {envelope?.status === "awaiting_input" && envelope.questions.length > 0 && (
          <form onSubmit={handleResume} className={styles.clarifyBox} aria-label="Clarification">
            <h2 className={styles.clarifyTitle}>Clarification required</h2>
            {envelope.questions.map((q, idx) => (
              <div key={q.id}>
                <label htmlFor={`q-${q.id}`} className={styles.label}>
                  {idx + 1}. {q.prompt}
                </label>
                <input
                  id={`q-${q.id}`}
                  ref={idx === 0 ? firstQuestionRef : undefined}
                  className={styles.input}
                  value={answers[q.id] ?? ""}
                  onChange={(e) => {
                    const val = e.target.value;
                    setAnswers((prev) => ({ ...prev, [q.id]: val }));
                    setFieldErrors((prev) => ({ ...prev, [q.id]: "" }));
                  }}
                  disabled={isSubmitting}
                />
                {q.choices.length > 0 && (
                  <div className={styles.choiceChips}>
                    {q.choices.map((choice) => (
                      <button
                        key={choice}
                        type="button"
                        className={styles.choiceChip}
                        onClick={() => {
                          setAnswers((prev) => ({ ...prev, [q.id]: choice }));
                          setFieldErrors((prev) => ({ ...prev, [q.id]: "" }));
                        }}
                      >
                        {choice}
                      </button>
                    ))}
                  </div>
                )}
                {fieldErrors[q.id] && <p className={styles.fieldError}>{fieldErrors[q.id]}</p>}
              </div>
            ))}

            <div className={styles.btnRow}>
              <button type="submit" className={styles.primaryBtn} disabled={isSubmitting}>
                <span>{isSubmitting ? "Resuming..." : "Continue research"}</span>
                <ArrowRightIcon />
              </button>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={handleCancel}
                disabled={isSubmitting}
              >
                Cancel run
              </button>
            </div>
          </form>
        )}

        {errorMsg && (
          <div className={styles.errorBox} role="alert">
            {errorMsg}
          </div>
        )}

        {envelope && (
          <div className={styles.threadMeta}>
            Thread: {envelope.thread_id} · rev {envelope.revision} · status {envelope.status}
          </div>
        )}
      </aside>

      <main aria-live="polite">
        {isSubmitting && (
          <div className={styles.statusCard}>
            <h2 className={styles.statusHeading}>Running LangGraph scout pipeline</h2>
            <p>
              Assessing request scope, querying Adzuna postings, filtering relevance, and
              extracting grounded evidence. This usually takes 15–45 seconds.
            </p>
          </div>
        )}

        {!isSubmitting && !envelope && (
          <div className={styles.statusCard}>
            <h2 className={styles.statusHeading}>Ready to research</h2>
            <p>
              Submit a hiring request on the left (or select an example prompt and click Start
              research). No metrics are shown until real postings are collected and validated.
            </p>
          </div>
        )}

        {!isSubmitting && envelope?.status === "awaiting_input" && (
          <div className={styles.statusCard}>
            <h2 className={styles.statusHeading}>Paused at LangGraph interrupt</h2>
            <p>
              Answer the {envelope.questions.length} clarification question(s) in the left panel
              to resume thread <code>{envelope.thread_id}</code> without restarting.
            </p>
          </div>
        )}

        {!isSubmitting &&
          envelope &&
          (envelope.status === "needs_input" ||
            envelope.status === "cancelled" ||
            envelope.status === "failed") &&
          !envelope.brief && (
            <div className={styles.statusCard}>
              <h2 className={styles.statusHeading}>
                {envelope.status === "cancelled"
                  ? "Run cancelled"
                  : envelope.status === "needs_input"
                    ? "Clarification budget reached"
                    : "Run failed"}
              </h2>
              <p>
                {envelope.warnings[0]?.message ??
                  "The run stopped safely without inventing constraints or fabricated metrics."}
              </p>
            </div>
          )}

        {!isSubmitting && envelope?.brief && envelope.metrics && (
          <ReportCanvas
            brief={envelope.brief}
            metrics={envelope.metrics}
            status={envelope.status}
            threadId={envelope.thread_id}
            warnings={envelope.warnings}
          />
        )}
      </main>
    </div>
  );
}

