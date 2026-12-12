import type { CompensationStats } from "@/lib/types";
import styles from "./SalaryPlot.module.css";

interface SalaryPlotProps {
  compensation: CompensationStats;
  relevantCount: number;
}

function formatMoney(value: number, currency: string | null): string {
  const code = currency ?? "";
  return `${code ? `${code} ` : ""}${Math.round(value).toLocaleString("en-US")}`;
}

export function SalaryPlot({ compensation, relevantCount }: SalaryPlotProps) {
  const { q1, median, q3, currency, disclosed_count, usable_count, disclosure_coverage } =
    compensation;

  if (usable_count === 0 || q1 === null || median === null || q3 === null) {
    return (
      <div className={styles.unavailable}>
        <span className={styles.dash}>—</span>
        <span>
          Annual pay unavailable in this sample ({disclosed_count} disclosed,{" "}
          {usable_count} usable out of {relevantCount} relevant postings; predicted
          salaries and ambiguous units are excluded).
        </span>
      </div>
    );
  }

  const minBound = Math.max(0, q1 * 0.85);
  const maxBound = Math.max(q3 * 1.15, minBound + 1);
  const span = maxBound - minBound;
  const toX = (val: number) => 24 + ((val - minBound) / span) * 452;

  const xQ1 = toX(q1);
  const xMed = toX(median);
  const xQ3 = toX(q3);

  return (
    <div className={styles.wrap}>
      <svg
        viewBox="0 0 500 72"
        className={styles.svg}
        role="img"
        aria-label={`Annual compensation interquartile range: Q1 ${formatMoney(q1, currency)}, Median ${formatMoney(median, currency)}, Q3 ${formatMoney(q3, currency)}`}
      >
        <line x1="24" y1="36" x2="476" y2="36" stroke="#e5e5df" strokeWidth="4" strokeLinecap="round" />
        <line
          x1={xQ1}
          y1="36"
          x2={Math.max(xQ3, xQ1 + 4)}
          y2="36"
          stroke="#7456fc"
          strokeWidth="8"
          strokeLinecap="round"
        />
        <circle cx={xQ1} cy="36" r="5" fill="#ffffff" stroke="#5e3dd8" strokeWidth="2.5" />
        <circle cx={xMed} cy="36" r="6.5" fill="#5e3dd8" stroke="#ffffff" strokeWidth="2" />
        <circle cx={xQ3} cy="36" r="5" fill="#ffffff" stroke="#5e3dd8" strokeWidth="2.5" />
        <text x={xQ1} y="18" textAnchor="middle" fontSize="11" fill="#6f6f68">
          Q1
        </text>
        <text x={xMed} y="62" textAnchor="middle" fontSize="11" fontWeight="600" fill="#070706">
          Median
        </text>
        <text x={xQ3} y="18" textAnchor="middle" fontSize="11" fill="#6f6f68">
          Q3
        </text>
      </svg>

      <div className={styles.statsRow}>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>25th percentile (Q1)</span>
          <span className={`${styles.statValue} tabular`}>{formatMoney(q1, currency)}</span>
        </div>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>Median (annual)</span>
          <span className={`${styles.statValue} tabular`}>{formatMoney(median, currency)}</span>
        </div>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>75th percentile (Q3)</span>
          <span className={`${styles.statValue} tabular`}>{formatMoney(q3, currency)}</span>
        </div>
      </div>

      <p className={styles.meta}>
        Disclosure coverage: {disclosed_count}/{relevantCount} postings (
        {Math.round(disclosure_coverage * 100)}%); usable normalized annual observations:{" "}
        {usable_count}. Confidence: {compensation.confidence}.
      </p>
    </div>
  );
}

