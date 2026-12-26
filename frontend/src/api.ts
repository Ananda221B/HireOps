import type {
  AnalyticsData,
  ApplicationItem,
  CachedRoleCVItem,
  CompanyItem,
  CompanyTestResponse,
  DashboardCounts,
  FormPrefillReport,
  GmailStatus,
  HealthResponse,
  JobItem,
  ParsedCircular,
  PrioritiesData,
  ProfileData,
  RoleConfigItem,
  SkillsData,
} from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<HealthResponse>("/api/health"),

  listJobs: (tier: string, status: string, q = "") => {
    const params = new URLSearchParams({ tier, status });
    if (q.trim()) params.set("q", q.trim());
    return req<{ jobs: JobItem[]; counts: DashboardCounts }>(`/api/jobs?${params.toString()}`);
  },

  runScan: (sources: string[] = ["bdjobs", "linkedin", "companies"]) =>
    req<{
      fetched_total: number;
      inserted_new: number;
      skipped_duplicates: number;
      per_source: Record<string, number>;
      warnings: string[];
      counts: DashboardCounts;
    }>("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sources, use_semantic_llm: true }),
    }),

  skipJob: (jobId: number) =>
    req<{ ok: boolean; counts: DashboardCounts }>(`/api/jobs/${jobId}/skip`, { method: "POST" }),

  restoreJob: (jobId: number) =>
    req<{ ok: boolean; counts: DashboardCounts }>(`/api/jobs/${jobId}/restore`, { method: "POST" }),

  greenlightJob: (jobId: number) =>
    req<{
      application: ApplicationItem;
      llm_cost_saved: boolean;
      recent_company_warnings: Array<Record<string, unknown>>;
      counts: DashboardCounts;
    }>(`/api/jobs/${jobId}/greenlight`, { method: "POST" }),

  parseCircular: (formData: FormData) =>
    req<{ parsed: ParsedCircular }>("/api/intake/parse", { method: "POST", body: formData }),

  commitCircular: (payload: ParsedCircular & { greenlight_now: boolean }) =>
    req<{
      job_id: number;
      created: boolean;
      job: JobItem;
      prepared: { application: ApplicationItem; llm_cost_saved: boolean } | null;
      counts: DashboardCounts;
    }>("/api/intake/commit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listApplications: (status = "all") =>
    req<{ applications: ApplicationItem[] }>(`/api/applications?status=${encodeURIComponent(status)}`),

  regenerateApplication: (appId: number, userHint: string, saveAsRoleDefault: boolean) =>
    req<{ application: ApplicationItem; llm_cost_saved: boolean }>(`/api/applications/${appId}/regenerate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_hint: userHint, save_as_role_default: saveAsRoleDefault }),
    }),

  updateApplicationStatus: (appId: number, status: string, notes = "") =>
    req<{ application: ApplicationItem; counts: DashboardCounts }>(`/api/applications/${appId}/status`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, notes }),
    }),

  listCVLibrary: () => req<{ roles: CachedRoleCVItem[] }>("/api/cv-library"),

  listCompanies: () => req<{ companies: CompanyItem[] }>("/api/companies"),

  testCompany: (name: string, careersUrl: string) =>
    req<CompanyTestResponse>("/api/companies/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, careers_url: careersUrl }),
    }),

  addCompany: (name: string, careersUrl: string, fetchStrategy = "auto") =>
    req<{ company: CompanyItem; counts: DashboardCounts }>("/api/companies", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, careers_url: careersUrl, fetch_strategy: fetchStrategy }),
    }),

  updateCompany: (id: number, patch: { active?: boolean; name?: string; careers_url?: string }) =>
    req<{ company: CompanyItem; counts: DashboardCounts }>(`/api/companies/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  deleteCompany: (id: number) =>
    req<{ ok: boolean; counts: DashboardCounts }>(`/api/companies/${id}`, { method: "DELETE" }),

  getPriorities: () => req<PrioritiesData>("/api/config/priorities"),

  savePriorities: (data: PrioritiesData) =>
    req<PrioritiesData>("/api/config/priorities", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  expandRole: (seedTitle: string) =>
    req<RoleConfigItem>("/api/config/priorities/expand-role", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seed_title: seedTitle }),
    }),

  getSkills: () => req<SkillsData>("/api/config/skills"),

  saveSkills: (data: SkillsData) =>
    req<SkillsData>("/api/config/skills", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  getProfile: () => req<ProfileData>("/api/config/profile"),

  saveProfile: (data: ProfileData) =>
    req<ProfileData>("/api/config/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  gmailStatus: () => req<GmailStatus>("/api/gmail/status"),

  connectGmail: () => req<GmailStatus>("/api/gmail/connect", { method: "POST" }),

  createGmailDraft: (appId: number, payload?: { to_email?: string; subject?: string; body_text?: string }) =>
    req<{
      application: ApplicationItem;
      draft: {
        draft_id: string;
        to_email: string;
        subject: string;
        pdf_filename: string;
        draft_url: string;
        updated_existing: boolean;
      };
    }>(`/api/applications/${appId}/gmail-draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),

  launchGoogleForm: (appId: number, formUrl?: string) =>
    req<{ report: FormPrefillReport }>(`/api/applications/${appId}/google-form`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formUrl ? { form_url: formUrl } : {}),
    }),

  openArchiveFolder: (appId: number) =>
    req<{ ok: boolean; path: string }>(`/api/applications/${appId}/open-folder`, { method: "POST" }),

  analytics: () => req<AnalyticsData>("/api/analytics"),

  shutdownServer: () => req<{ ok: boolean; message: string }>("/api/system/shutdown", { method: "POST" }),
};
