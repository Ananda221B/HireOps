export type PriorityTier = "high" | "mid" | "low" | "filtered" | "unclassified";

export interface DashboardCounts {
  high: number;
  mid: number;
  low: number;
  filtered: number;
  unclassified: number;
  prepared_review: number;
  applied: number;
  skipped: number;
  active_companies: number;
}

export interface HealthResponse {
  status: string;
  llm_provider: string;
  llm_ready: boolean;
  fast_model: string;
  flagship_model: string;
  pdflatex_ready: boolean;
  pdflatex_path: string;
  gmail_connected: boolean;
  gmail_account: string;
  usage: {
    fast_used: number;
    fast_cap: number;
    flagship_used: number;
    flagship_cap: number;
  };
  counts: DashboardCounts;
  cached_roles_count: number;
}

export interface JobItem {
  id: number;
  fingerprint: string;
  source: string;
  source_url: string;
  company: string;
  title: string;
  location: string;
  deadline: string | null;
  description: string;
  apply_method: "email" | "google_form" | "portal" | string;
  hr_email: string;
  required_subject: string;
  google_form_url: string;
  apply_url: string;
  matched_tier: PriorityTier;
  matched_role_slug: string;
  matched_seed_title: string;
  match_score: number;
  match_reason: string;
  deal_breaker_flags: string[];
  key_requirements: string[];
  status: string;
  created_at: string;
  updated_at: string;
}

export interface KeywordCoverage {
  matched_keywords?: string[];
  missing_keywords?: string[];
  coverage_ratio?: number;
  summary_badge?: string;
}

export interface ApplicationItem {
  id: number;
  job_id: number;
  role_slug: string;
  cv_source: "cached_role" | "fresh_role_cache" | "regenerated_job_specific" | string;
  cv_tex_path: string;
  cv_pdf_path: string;
  archive_dir: string;
  keyword_coverage: KeywordCoverage;
  cover_letter: string;
  email_subject: string;
  gmail_draft_id: string;
  status: string;
  notes: string;
  company: string;
  title: string;
  location: string;
  deadline: string | null;
  apply_method: string;
  hr_email: string;
  required_subject: string;
  google_form_url: string;
  apply_url: string;
  source: string;
  source_url: string;
  matched_tier: PriorityTier;
  matched_seed_title: string;
  key_requirements: string[];
  description: string;
  created_at: string;
  updated_at: string;
}

export interface ParsedCircular {
  source: string;
  source_url: string;
  company: string;
  title: string;
  location: string;
  deadline: string | null;
  apply_method: "email" | "google_form" | "portal";
  hr_email: string;
  required_subject: string;
  google_form_url: string;
  apply_url: string;
  description: string;
  key_requirements: string[];
  confidence_warnings: string[];
  matched_tier: "high" | "mid" | "low";
  matched_role_slug: string;
  matched_seed_title: string;
  match_score: number;
  match_reason: string;
  deal_breaker_flags: string[];
}

export interface CachedRoleCVItem {
  role_slug: string;
  is_fresh: boolean;
  page_count: number;
  source_job_title: string;
  source_company: string;
  updated_at: string;
  payload: Record<string, unknown>;
}

export interface CompanyItem {
  id: number;
  name: string;
  careers_url: string;
  fetch_strategy: string;
  active: number;
  last_checked_at: string | null;
  last_job_count: number;
  last_error: string | null;
  created_at: string;
}

export interface CompanyTestResponse {
  ok: boolean;
  detected_strategy: string;
  job_count: number;
  sample_jobs: Array<{
    title: string;
    location: string;
    apply_method: string;
    url: string;
  }>;
  message: string;
}

export interface RoleConfigItem {
  slug: string;
  seed_title: string;
  expanded_aliases: string[];
  exclude_keywords: string[];
}

export interface PrioritiesData {
  tiers: Record<"high" | "mid" | "low", { label: string; roles: RoleConfigItem[] }>;
  deal_breakers: {
    max_experience_years: number;
    preferred_locations: string[];
    exclude_unpaid: boolean;
    company_blocklist: string[];
  };
}

export interface SkillsData {
  approved_skills: string[];
  aliases: Record<string, string>;
}

export interface GmailStatus {
  credentials_file_present: boolean;
  credentials_path: string;
  token_present: boolean;
  connected: boolean;
  account_email: string;
  scopes: string[];
  error: string;
}

export interface FormPrefillReport {
  form_url: string;
  pdf_path: string;
  filled_fields: Array<{ question: string; value: string }>;
  flagged_unknown_fields: string[];
  manual_action_required: string[];
  login_required: boolean;
  browser_left_open: boolean;
  message: string;
}

export interface ProfileData {
  identity: Record<string, string>;
  links: Record<string, string>;
  education: Record<string, string>;
  current_status: Record<string, string>;
  verified_background_facts?: string[];
}

export interface DailyActivityPoint {
  date: string;
  applied: number;
  prepared: number;
}

export interface AnalyticsData {
  funnel: Record<"PREPARED" | "APPLIED" | "INTERVIEW" | "OFFER" | "REJECTED", number>;
  total_applications: number;
  total_applied: number;
  applied_today: number;
  current_streak: number;
  longest_streak: number;
  best_day_count: number;
  cache_hits: number;
  fresh_tailors: number;
  avg_ats_coverage: number;
  avg_queue_match_score: number;
  tier_distribution: Record<"high" | "mid" | "low", number>;
  daily_activity: DailyActivityPoint[];
  by_source: Record<string, number>;
  recent_scans: Array<{
    created_at: string;
    fetched_total: number;
    inserted_new: number;
    skipped_duplicates: number;
  }>;
}
