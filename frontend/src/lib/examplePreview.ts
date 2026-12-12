import type { MarketBrief, MarketMetrics } from "./types";

/**
 * Static illustrative preview for the landing page ("Example interface" mode).
 * Clearly labeled in the UI and makes zero backend/provider calls.
 */
export const EXAMPLE_METRICS: MarketMetrics = {
  raw_fetched_count: 30,
  deduped_count: 24,
  relevant_count: 20,
  analyzed_count: 20,
  failed_analysis_count: 0,
  recent_14d_count: 14,
  known_dates_count: 20,
  distinct_employers_count: 16,
  top_employers: [
    { employer: "Example Tech", count: 3, evidence_ids: ["example:1", "example:2", "example:3"] },
    { employer: "Sample Analytics", count: 2, evidence_ids: ["example:4", "example:5"] },
  ],
  skills: [
    {
      skill: "SQL",
      count: 17,
      analyzed_denominator: 20,
      relevant_denominator: 20,
      share_of_analyzed: 0.85,
      confidence: "Medium",
      evidence_ids: ["example:1", "example:2"],
    },
    {
      skill: "Python",
      count: 13,
      analyzed_denominator: 20,
      relevant_denominator: 20,
      share_of_analyzed: 0.65,
      confidence: "Low",
      evidence_ids: ["example:1", "example:4"],
    },
    {
      skill: "Power BI",
      count: 10,
      analyzed_denominator: 20,
      relevant_denominator: 20,
      share_of_analyzed: 0.5,
      confidence: "Low",
      evidence_ids: ["example:3"],
    },
    {
      skill: "Tableau",
      count: 8,
      analyzed_denominator: 20,
      relevant_denominator: 20,
      share_of_analyzed: 0.4,
      confidence: "Low",
      evidence_ids: ["example:5"],
    },
  ],
  compensation: {
    currency: "INR",
    disclosed_count: 8,
    usable_count: 8,
    disclosure_coverage: 0.4,
    q1: 850000,
    median: 1150000,
    q3: 1450000,
    confidence: "Low",
    evidence_ids: ["example:1", "example:4"],
    assumptions: [],
    excluded_reasons: {},
  },
  demand_confidence: "Medium",
  outlook: {
    label: "Competitive",
    reason:
      "Example interface preview: 20 sampled postings across 16 employers. Job ads alone do not measure candidate supply.",
    confidence: "Medium",
  },
  evidence_ids: ["example:1", "example:2", "example:3", "example:4", "example:5"],
  scope: "Data Analyst, Bangalore (Example)",
  collection_status: "complete",
};

export const EXAMPLE_BRIEF: MarketBrief = {
  scope: "Data Analyst, Bangalore (Example)",
  generated_at: "2026-12-13T00:00:00Z",
  summary:
    "Example interface preview showing how TalentScout summarizes demand, disclosed pay quartiles, and grounded skills from sampled job postings. Launch the workspace to run live Adzuna research.",
  insights: [
    {
      metric_key: "demand",
      finding: "20 relevant unique postings across 16 distinct employers in sample.",
      confidence: "Medium",
      evidence_count: 20,
      evidence_ids: ["example:1", "example:2"],
      caveat: "Example interface data.",
    },
  ],
  recommendations: {
    title: "Data Analyst",
    salary_band: {
      q1: 850000,
      median: 1150000,
      q3: 1450000,
      currency: "INR",
      period: "annual",
    },
    currency: "INR",
    period: "annual",
    top_skills: ["SQL", "Python", "Power BI", "Tableau"],
    rationale: "Structured around observed skill frequencies and disclosed annual pay.",
  },
  outlook: EXAMPLE_METRICS.outlook,
  run_notes: {
    questions_answers: [],
    counts: { relevant: 20, analyzed: 20, usable_pay: 8 },
    dates: { known_dates: 20, recent_14d: 14 },
    searches: [],
    assumptions: ["Example interface preview only — open /scout for live runs."],
    warnings: [],
    limitations: [
      "Example interface preview; open /scout to execute live Adzuna + LangGraph research.",
    ],
  },
  source_index: [
    {
      canonical_id: "example:1",
      title: "Data Analyst",
      employer: "Example Tech",
      location: "Bangalore, Karnataka",
      source_url: null,
      created_at: "2026-12-10T00:00:00Z",
      fetched_at: "2026-12-13T00:00:00Z",
    },
    {
      canonical_id: "example:2",
      title: "Business & Data Analyst",
      employer: "Sample Analytics",
      location: "Bangalore, Karnataka",
      source_url: null,
      created_at: "2026-12-11T00:00:00Z",
      fetched_at: "2026-12-13T00:00:00Z",
    },
  ],
  is_degraded: false,
  attribution: "Job listings sourced via Adzuna API.",
};

