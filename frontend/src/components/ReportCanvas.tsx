"use client";

import { useState } from "react";
import { exportUrl } from "@/lib/api";
import type { MarketBrief, MarketMetrics, RunStatus, RunWarning } from "@/lib/types";
import { DownloadIcon, ExternalLinkIcon } from "./Icons";
import { SalaryPlot } from "./SalaryPlot";
import styles from "./ReportCanvas.module.css";

export type ReportTab = "all" | "overview" | "compensation" | "skills" | "evidence";

interface ReportCanvasProps {
  brief: MarketBrief;
  metrics: MarketMetrics;
  status: RunStatus;
  threadId?: string | null;
  warnings?: RunWarning[];
  activeTab?: ReportTab;
  isExample?: boolean;
}

function isSafeHttpUrl(raw: string | null): raw is string {
  if (!raw) return false;
  return raw.startsWith("https://") || raw.startsWith("http://");
}

export function ReportCanvas({
  brief,
  metrics,
  status,
  threadId,
  warnings = [],
  activeTab = "all",
  isExample = false,
}: ReportCanvasProps) {
  const [showAllEvidence, setShowAllEvidence] = useState(false);

  const showOverview = activeTab === "all" || activeTab === "overview";
  const showComp = activeTab === "all" || activeTab === "compensation";
  const showSkills = activeTab === "all" || activeTab === "skills";
  const showEvidence = activeTab === "all" || activeTab === "evidence";

  const visibleSources = showAllEvidence
    ? brief.source_index
    : brief.source_index.slice(0, 8);

  return (
    <article className={styles.canvas} aria-label="Talent market brief">
      <header className={styles.header}>
        <div>
          <h2 className={styles.scopeTitle}>{brief.scope}</h2>
          <div className={styles.metaRow}>
            {isExample ? (
              <span className={`${styles.badge} ${styles.badgeExample}`}>
                Example interface
              </span>
            ) : (
              <span
                className={`${styles.badge} ${
                  status === "complete" ? styles.badgeComplete : styles.badgePartial
                }`}
              >
                {status === "complete" ? "Complete" : status}
              </span>
            )}
            <span className="tabular">
              Relevant sample: {metrics.relevant_count} · Analyzed: {metrics.analyzed_count}
            </span>
            <span>{brief.attribution}</span>
          </div>
        </div>

        {threadId && !isExample ? (
          <div className={styles.actions}>
            <a
              href={exportUrl(threadId, "json")}
              download={`talentscout-${threadId}.json`}
              className={styles.exportBtn}
            >
              <DownloadIcon />
              <span>Export JSON</span>
            </a>
            <a
              href={exportUrl(threadId, "markdown")}
              download={`talentscout-${threadId}.md`}
              className={styles.exportBtn}
            >
              <DownloadIcon />
              <span>Export Markdown</span>
            </a>
          </div>
        ) : null}
      </header>

      {(status === "partial" || brief.is_degraded || warnings.length > 0) && (
        <div className={styles.warningBanner} role="status">
          <strong>Partial or constrained run:</strong>{" "}
          {warnings[0]?.message ??
            "Some batches or provider calls were incomplete; available verified metrics are shown below."}
        </div>
      )}

      {showOverview && (
        <>
          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>Executive Summary &amp; Hiring Outlook</h3>
            <p className={styles.summaryText}>{brief.summary}</p>
            <div className={styles.outlookRow}>
              <span className={styles.outlookLabel}>
                {brief.outlook.label} ({brief.outlook.confidence} confidence)
              </span>
              <span className={styles.outlookReason}>{brief.outlook.reason}</span>
            </div>
          </section>

          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>Observed Demand &amp; Sample Coverage</h3>
            <div className={styles.metricsStrip}>
              <div className={styles.metricItem}>
                <span className={styles.metricLabel}>Relevant unique ads</span>
                <span className={`${styles.metricValue} tabular`}>{metrics.relevant_count}</span>
              </div>
              <div className={styles.metricItem}>
                <span className={styles.metricLabel}>Distinct employers</span>
                <span className={`${styles.metricValue} tabular`}>
                  {metrics.distinct_employers_count}
                </span>
              </div>
              <div className={styles.metricItem}>
                <span className={styles.metricLabel}>Posted &le;14 days</span>
                <span className={`${styles.metricValue} tabular`}>
                  {metrics.recent_14d_count}/{metrics.known_dates_count}
                </span>
              </div>
              <div className={styles.metricItem}>
                <span className={styles.metricLabel}>Demand confidence</span>
                <span className={styles.metricValue}>{metrics.demand_confidence}</span>
              </div>
            </div>
          </section>
        </>
      )}

      {showComp && (
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>Employer-Disclosed Annual Compensation</h3>
          <SalaryPlot
            compensation={metrics.compensation}
            relevantCount={metrics.relevant_count}
          />
        </section>
      )}

      {showSkills && (
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>
            Top Requested Skills (Denominator: {metrics.analyzed_count} analyzed /{" "}
            {metrics.relevant_count} relevant)
          </h3>
          {metrics.skills.length === 0 ? (
            <p className={styles.outlookReason}>No grounded skills extracted in this sample.</p>
          ) : (
            <div className={styles.skillList}>
              {metrics.skills.slice(0, 10).map((sk) => {
                const pct = Math.round(sk.share_of_analyzed * 100);
                return (
                  <div key={sk.skill} className={styles.skillRow}>
                    <span className={styles.skillName}>{sk.skill}</span>
                    <div className={styles.barTrack} aria-hidden="true">
                      <div className={styles.barFill} style={{ width: `${Math.max(pct, 3)}%` }} />
                    </div>
                    <span className={`${styles.skillCount} tabular`}>
                      {sk.count}/{sk.analyzed_denominator} ({pct}% · {sk.confidence})
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {showOverview && (
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>Hiring Recommendations</h3>
          <div className={styles.recGrid}>
            <div className={styles.recBox}>
              <span className={styles.recLabel}>Recommended Title</span>
              <span className={styles.recVal}>{brief.recommendations.title}</span>
            </div>
            <div className={styles.recBox}>
              <span className={styles.recLabel}>Core Skills</span>
              <span className={styles.recVal}>
                {brief.recommendations.top_skills.length > 0
                  ? brief.recommendations.top_skills.join(", ")
                  : "Insufficient data"}
              </span>
            </div>
          </div>
          <p className={styles.outlookReason} style={{ marginTop: "0.75rem" }}>
            {brief.recommendations.rationale}
          </p>
        </section>
      )}

      {showEvidence && (
        <section className={styles.section}>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.75rem",
              marginBottom: "0.75rem",
            }}
          >
            <h3 className={styles.sectionTitle} style={{ marginBottom: 0 }}>
              Source Evidence ({brief.source_index.length} postings)
            </h3>
            {brief.source_index.length > 8 && (
              <button
                type="button"
                className={styles.detailsBtn}
                onClick={() => setShowAllEvidence((v) => !v)}
              >
                {showAllEvidence
                  ? "Show fewer"
                  : `Show all ${brief.source_index.length}`}
              </button>
            )}
          </div>

          {visibleSources.length === 0 ? (
            <p className={styles.outlookReason}>No source postings available.</p>
          ) : (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Title</th>
                    <th>Employer</th>
                    <th>Location</th>
                    <th>Link</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleSources.map((src) => (
                    <tr key={src.canonical_id}>
                      <td className="tabular">{src.canonical_id}</td>
                      <td>{src.title}</td>
                      <td>{src.employer ?? "—"}</td>
                      <td>{src.location ?? "—"}</td>
                      <td>
                        {isSafeHttpUrl(src.source_url) ? (
                          <a
                            href={src.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className={styles.sourceLink}
                          >
                            <span>View</span>
                            <ExternalLinkIcon />
                          </a>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {brief.run_notes.limitations.length > 0 && (
            <ul className={styles.notesList}>
              {brief.run_notes.limitations.map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          )}
        </section>
      )}
    </article>
  );
}

