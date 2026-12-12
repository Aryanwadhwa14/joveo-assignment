export type RunStatus =
  | "running"
  | "awaiting_input"
  | "needs_input"
  | "cancelled"
  | "complete"
  | "partial"
  | "failed";

export type ConfidenceLevel = "High" | "Medium" | "Low";
export type OutlookLabel = "Favourable" | "Competitive" | "Hard to fill";

export interface Question {
  id: string;
  prompt: string;
  field: string;
  required: boolean;
  choices: string[];
}

export interface RunWarning {
  code: string;
  message: string;
  stage: string;
}

export interface SearchAttempt {
  query: string;
  where: string;
  country_code: string;
  page: number;
  max_days_old: number;
  timestamp: string;
  results_count: number;
  provider_count: number | null;
  status: string;
  http_attempts: number;
  error_detail: string | null;
}

export interface SkillStat {
  skill: string;
  count: number;
  analyzed_denominator: number;
  relevant_denominator: number;
  share_of_analyzed: number;
  confidence: ConfidenceLevel;
  evidence_ids: string[];
}

export interface EmployerStat {
  employer: string;
  count: number;
  evidence_ids: string[];
}

export interface CompensationStats {
  currency: string | null;
  disclosed_count: number;
  usable_count: number;
  disclosure_coverage: number;
  q1: number | null;
  median: number | null;
  q3: number | null;
  confidence: ConfidenceLevel;
  evidence_ids: string[];
  assumptions: string[];
  excluded_reasons: Record<string, number>;
}

export interface OutlookSummary {
  label: OutlookLabel;
  reason: string;
  confidence: ConfidenceLevel;
}

export interface MarketMetrics {
  raw_fetched_count: number;
  deduped_count: number;
  relevant_count: number;
  analyzed_count: number;
  failed_analysis_count: number;
  recent_14d_count: number;
  known_dates_count: number;
  distinct_employers_count: number;
  top_employers: EmployerStat[];
  skills: SkillStat[];
  compensation: CompensationStats;
  demand_confidence: ConfidenceLevel;
  outlook: OutlookSummary;
  evidence_ids: string[];
  scope: string;
  collection_status: "complete" | "partial" | "empty" | "failed";
}

export interface BriefInsight {
  metric_key: string;
  finding: string;
  confidence: ConfidenceLevel;
  evidence_count: number;
  evidence_ids: string[];
  caveat: string | null;
}

export interface SalaryBand {
  q1: number;
  median: number;
  q3: number;
  currency: string;
  period: string;
}

export interface BriefRecommendations {
  title: string;
  salary_band: SalaryBand | null;
  currency: string | null;
  period: string;
  top_skills: string[];
  rationale: string;
}

export interface RunNotes {
  questions_answers: Array<{
    round: number;
    questions: string[];
    answers: Record<string, string>;
  }>;
  counts: Record<string, number>;
  dates: Record<string, unknown>;
  searches: SearchAttempt[];
  assumptions: string[];
  warnings: RunWarning[];
  limitations: string[];
}

export interface SourceRecord {
  canonical_id: string;
  title: string;
  employer: string | null;
  location: string | null;
  source_url: string | null;
  created_at: string | null;
  fetched_at: string;
}

export interface MarketBrief {
  scope: string;
  generated_at: string;
  summary: string;
  insights: BriefInsight[];
  recommendations: BriefRecommendations;
  outlook: OutlookSummary;
  run_notes: RunNotes;
  source_index: SourceRecord[];
  is_degraded: boolean;
  attribution: string;
}

export interface SearchPlan {
  variants: string[];
  location: string;
  country_code: string;
  date_window_days: number;
  target_sample: number;
  sufficiency_threshold: number;
  immutable_constraints: string[];
}

export interface RunEnvelope {
  thread_id: string;
  status: RunStatus;
  phase: string;
  interrupt_id: string | null;
  interrupt_type: "clarification" | "plan_approval" | null;
  revision: number;
  questions: Question[];
  search_plan: SearchPlan | null;
  warnings: RunWarning[];
  assumptions: string[];
  metrics: MarketMetrics | null;
  brief: MarketBrief | null;
  search_history: SearchAttempt[];
}

