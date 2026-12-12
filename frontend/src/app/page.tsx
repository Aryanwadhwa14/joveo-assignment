import Link from "next/link";
import { ArrowRightIcon } from "@/components/Icons";
import { LandingPreview } from "@/components/LandingPreview";
import { TopNav } from "@/components/TopNav";
import styles from "@/components/LandingPage.module.css";

export default function HomePage() {
  return (
    <>
      <TopNav activePath="/" />

      <main className={styles.page}>
        <section className={styles.hero}>
          <h1 className={styles.h1}>Know the market before you hire.</h1>
          <p className={styles.lead}>
            Research hiring demand, salary ranges and the skills employers ask for, using real
            job postings.
          </p>
          <div className={styles.ctaRow}>
            <Link href="/scout" className={styles.primaryCta}>
              <span>Start research</span>
              <ArrowRightIcon />
            </Link>
            <Link href="/#how-it-works" className={styles.secondaryLink}>
              See how it works
            </Link>
          </div>
        </section>

        <LandingPreview />

        <section id="how-it-works" className={styles.splitSection}>
          <div>
            <h2 className={styles.h2}>From a hiring request to a market brief.</h2>
            <p className={styles.sectionBody}>
              A typed LangGraph workflow clarifies ambiguous requests via native{" "}
              <code>interrupt()</code> and <code>Command(resume=...)</code>, dispatches bounded
              Adzuna searches through a validated <code>@tool</code>, and computes metrics
              deterministically in Python.
            </p>
          </div>

          <div className={styles.pipelineCard}>
            <svg
              viewBox="0 0 560 120"
              style={{ width: "100%", height: "auto", display: "block" }}
              role="img"
              aria-label="TalentScout pipeline: Intake, Clarify, Gather, Analyze, Brief"
            >
              {[
                { x: 12, label: "Intake" },
                { x: 120, label: "Clarify" },
                { x: 228, label: "Gather" },
                { x: 336, label: "Analyze" },
                { x: 444, label: "Brief" },
              ].map((step, i) => (
                <g key={step.label}>
                  <rect
                    x={step.x}
                    y="32"
                    width="96"
                    height="52"
                    rx="10"
                    fill={i === 1 ? "#f0f0fc" : "#fafaf9"}
                    stroke={i === 1 ? "#7456fc" : "#d5d5cf"}
                    strokeWidth="1.5"
                  />
                  <text
                    x={step.x + 48}
                    y="63"
                    textAnchor="middle"
                    fontSize="13"
                    fontWeight="600"
                    fill="#070706"
                  >
                    {step.label}
                  </text>
                  {i < 4 && (
                    <path
                      d={`M${step.x + 98} 58h18`}
                      stroke="#909087"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                    />
                  )}
                </g>
              ))}
            </svg>
          </div>
        </section>

        <section id="methodology" className={styles.splitSection}>
          <div>
            <h2 className={styles.h2}>Every finding has evidence.</h2>
            <p className={styles.sectionBody}>
              Counts, quantiles, confidence labels, and source links trace directly to deduplicated
              postings—never invented by the model.
            </p>
            <ul className={styles.methodList}>
              <li>Bounded broadening (at most 2 rounds) without changing city or seniority.</li>
              <li>Predicted salaries and ambiguous pay units excluded from primary Q1–Q3 stats.</li>
              <li>Skills canonicalized via explicit aliases and counted once per posting.</li>
            </ul>
          </div>

          <div className={styles.pipelineCard}>
            <h3 style={{ fontSize: "1rem", fontWeight: 700, marginBottom: "0.5rem" }}>
              Confidence &amp; Outlook Guardrails
            </h3>
            <p style={{ fontSize: "0.875rem", lineHeight: 1.55 }}>
              High confidence requires &ge;50 usable postings and &ge;70% field coverage; Medium
              requires &ge;15 and &ge;30%. Job advertisements alone cannot measure candidate supply,
              so TalentScout never fabricates time-to-hire claims.
            </p>
          </div>
        </section>
      </main>

      <footer className={styles.footer}>
        <span>TalentScout AI · LangGraph + Next.js</span>
        <span>Job listings sourced via Adzuna API · <Link href="/scout">Open workspace</Link></span>
      </footer>
    </>
  );
}

