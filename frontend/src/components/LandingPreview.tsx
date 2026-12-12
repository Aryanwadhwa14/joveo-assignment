"use client";

import { useState } from "react";
import { EXAMPLE_BRIEF, EXAMPLE_METRICS } from "@/lib/examplePreview";
import { ReportCanvas, type ReportTab } from "./ReportCanvas";
import styles from "./LandingPage.module.css";

const TABS: Array<{ id: ReportTab; label: string }> = [
  { id: "overview", label: "Market overview" },
  { id: "compensation", label: "Compensation" },
  { id: "skills", label: "Skills" },
  { id: "evidence", label: "Evidence" },
];

export function LandingPreview() {
  const [activeTab, setActiveTab] = useState<ReportTab>("overview");

  return (
    <section className={styles.showcase} aria-label="Product interface preview">
      <div className={styles.tabBar} role="tablist" aria-label="Report views">
        {TABS.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`${styles.tabBtn} ${active ? styles.tabBtnActive : ""}`}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className={styles.showcaseGrid}>
        <div className={styles.transcriptPane}>
          <span className={styles.transcriptLabel}>Human-in-the-loop example</span>
          <div className={styles.transcriptBubble}>
            <strong>Request:</strong> Engineer, Texas
          </div>
          <div className={styles.transcriptBubble}>
            <strong>LangGraph interrupt():</strong>
            <br />
            1. Which engineering specialization?
            <br />
            2. Which city in Texas?
          </div>
          <div className={styles.transcriptBubble}>
            <strong>Resumed:</strong> Software Engineer · Austin → same thread continues to
            Adzuna search &amp; brief.
          </div>
        </div>

        <ReportCanvas
          brief={EXAMPLE_BRIEF}
          metrics={EXAMPLE_METRICS}
          status="complete"
          activeTab={activeTab}
          isExample
        />
      </div>
    </section>
  );
}

