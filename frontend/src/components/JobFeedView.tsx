import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Calendar,
  CheckCircle2,
  FileSpreadsheet,
  Globe,
  Loader2,
  Mail,
  MapPin,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "../api";
import type { DashboardCounts, JobItem } from "../types";

interface Props {
  counts: DashboardCounts;
  refreshSignal: number;
  initialTier?: "high" | "mid" | "low";
  onCountsChange: (c: DashboardCounts) => void;
  onGreenlit: (appId: number, costSaved: boolean) => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

type TabKey = "high" | "mid" | "low" | "all" | "skipped";

export function JobFeedView({ counts, refreshSignal, initialTier = "high", onCountsChange, onGreenlit, notify }: Props) {
  const [activeTab, setActiveTab] = useState<TabKey>(initialTier);

  useEffect(() => {
    setActiveTab(initialTier);
  }, [initialTier]);
  const [methodFilter, setMethodFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<JobItem | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const loadJobs = async () => {
    setLoading(true);
    try {
      const tier = activeTab === "skipped" || activeTab === "all" ? "all" : activeTab;
      const status = activeTab === "skipped" ? "SKIPPED" : "NEW";
      const data = await api.listJobs(tier, status, query);
      setJobs(data.jobs);
      onCountsChange(data.counts);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadJobs();
  }, [activeTab, refreshSignal]);

  const filteredJobs = jobs.filter((j) => {
    if (methodFilter !== "all" && j.apply_method !== methodFilter) return false;
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      return (
        j.title.toLowerCase().includes(q) ||
        j.company.toLowerCase().includes(q) ||
        (j.matched_seed_title || "").toLowerCase().includes(q)
      );
    }
    return true;
  });

  const handleGreenlight = async (job: JobItem) => {
    setBusyId(job.id);
    try {
      const res = await api.greenlightJob(job.id);
      onCountsChange(res.counts);
      setJobs((prev) => prev.filter((item) => item.id !== job.id));
      if (selected?.id === job.id) setSelected(null);
      onGreenlit(res.application.id, res.llm_cost_saved);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setBusyId(null);
    }
  };

  const handleSkip = async (job: JobItem) => {
    setBusyId(job.id);
    try {
      const res = await api.skipJob(job.id);
      onCountsChange(res.counts);
      setJobs((prev) => prev.filter((item) => item.id !== job.id));
      if (selected?.id === job.id) setSelected(null);
      notify(`Skipped ${job.title}`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setBusyId(null);
    }
  };

  const handleRestore = async (job: JobItem) => {
    setBusyId(job.id);
    try {
      const res = await api.restoreJob(job.id);
      onCountsChange(res.counts);
      setJobs((prev) => prev.filter((item) => item.id !== job.id));
      notify(`Restored ${job.title} to queue`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setBusyId(null);
    }
  };

  const tabs: Array<{ key: TabKey; label: string; count: number; dot: string }> = [
    { key: "high", label: "Tier 1 · High", count: counts.high, dot: "bg-emerald-400" },
    { key: "mid", label: "Tier 2 · Mid", count: counts.mid, dot: "bg-sky-400" },
    { key: "low", label: "Tier 3 · Low", count: counts.low, dot: "bg-zinc-400" },
    { key: "all", label: "All Active", count: counts.high + counts.mid + counts.low, dot: "bg-violet-400" },
    { key: "skipped", label: "Skipped", count: counts.skipped, dot: "bg-zinc-600" },
  ];

  return (
    <div className="space-y-5">
      {/* Segmented Priority Tier Switcher + Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex flex-wrap items-center gap-1 rounded-xl bg-white/[0.03] p-1 border border-white/[0.06]">
          {tabs.map((t) => {
            const active = activeTab === t.key;
            return (
              <button
                key={t.key}
                onClick={() => setActiveTab(t.key)}
                className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? "bg-white/[0.09] text-zinc-100 shadow-sm"
                    : "text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.03]"
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${t.dot}`} />
                <span>{t.label}</span>
                <span className="font-mono text-[11px] text-zinc-400">{t.count}</span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter company, role..."
              className="w-56 rounded-xl bg-white/[0.03] border border-white/[0.07] pl-8 pr-3 py-1.5 text-xs text-zinc-200 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
            />
          </div>
          <select
            value={methodFilter}
            onChange={(e) => setMethodFilter(e.target.value)}
            className="rounded-xl bg-[#0e131b] border border-white/[0.07] px-3 py-1.5 text-xs text-zinc-300 focus:border-emerald-500/50 focus:outline-none"
          >
            <option value="all">All Methods</option>
            <option value="email">Email</option>
            <option value="google_form">Google Form</option>
            <option value="portal">Portal / ATS</option>
          </select>
        </div>
      </div>

      {/* Job Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-20 text-zinc-500">
          <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" />
          <span className="text-sm">Loading ranked feed...</span>
        </div>
      ) : filteredJobs.length === 0 ? (
        <div className="glass-panel rounded-2xl p-12 text-center">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
            <Sparkles className="h-5 w-5" />
          </div>
          <p className="text-sm font-medium text-zinc-200">No jobs in this view yet</p>
          <p className="mt-1 text-xs text-zinc-500 max-w-md mx-auto">
            Click <span className="text-emerald-400 font-medium">Scan Jobs</span> in the top bar to pull fresh Bangladesh
            tech listings, or drop any job screenshot/URL into <span className="text-zinc-300">Quick Add</span>.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {filteredJobs.map((job) => (
            <div
              key={job.id}
              onClick={() => setSelected(job)}
              className="glass-card group cursor-pointer rounded-2xl p-4 transition-all duration-150"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] font-mono uppercase tracking-wider text-zinc-400">
                      {job.company}
                    </span>
                    <span className="text-zinc-700">·</span>
                    <ApplyMethodPill method={job.apply_method} />
                    <SourcePill source={job.source} />
                    {job.matched_seed_title && (
                      <span className="rounded-md bg-white/[0.04] px-2 py-0.5 text-[11px] text-zinc-400">
                        via {job.matched_seed_title}
                      </span>
                    )}
                  </div>

                  <h3 className="text-base font-semibold text-zinc-100 group-hover:text-emerald-300 transition-colors truncate">
                    {job.title}
                  </h3>

                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-zinc-400">
                    {job.location && (
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5 text-zinc-500" />
                        {job.location}
                      </span>
                    )}
                    {job.deadline && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-amber-300/90">
                        <Calendar className="h-3.5 w-3.5" />
                        Due {job.deadline}
                      </span>
                    )}
                    {job.hr_email && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-300/90">
                        <Mail className="h-3 w-3" />
                        {job.hr_email}
                      </span>
                    )}
                  </div>

                  {job.key_requirements.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {job.key_requirements.slice(0, 6).map((kw) => (
                        <span
                          key={kw}
                          className="rounded-md border border-white/[0.06] bg-white/[0.02] px-2 py-0.5 font-mono text-[11px] text-zinc-300"
                        >
                          {kw}
                        </span>
                      ))}
                    </div>
                  )}

                  {job.deal_breaker_flags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {job.deal_breaker_flags.map((flag) => (
                        <span
                          key={flag}
                          className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-300"
                        >
                          <AlertTriangle className="h-3 w-3" />
                          {flag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Right Score + Actions */}
                <div
                  className="flex flex-col items-end justify-between gap-3 shrink-0"
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="flex items-center gap-2">
                    <span className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1 font-mono text-xs font-medium text-emerald-300">
                      {Math.round(job.match_score)}%
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    {activeTab === "skipped" ? (
                      <button
                        disabled={busyId === job.id}
                        onClick={() => handleRestore(job)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.08] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-white/[0.08]"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        Restore
                      </button>
                    ) : (
                      <>
                        <button
                          disabled={busyId === job.id}
                          onClick={() => handleSkip(job)}
                          className="rounded-xl border border-white/[0.07] px-3 py-1.5 text-xs font-medium text-zinc-400 hover:border-white/[0.15] hover:text-zinc-200 transition-colors"
                        >
                          Skip
                        </button>
                        <button
                          disabled={busyId === job.id}
                          onClick={() => handleGreenlight(job)}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-white shadow-lg shadow-emerald-950/50 transition-all disabled:opacity-50"
                        >
                          {busyId === job.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Greenlight
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Slide-Over Detail Drawer */}
      {selected && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs"
          onClick={() => setSelected(null)}
        >
          <div
            className="h-full w-full max-w-xl overflow-y-auto border-l border-white/[0.08] bg-[#0B0F16] p-6 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-white/[0.07] pb-4">
              <div>
                <p className="font-mono text-xs uppercase tracking-wider text-emerald-400">{selected.company}</p>
                <h2 className="mt-1 text-lg font-semibold text-zinc-100">{selected.title}</h2>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <ApplyMethodPill method={selected.apply_method} />
                  {selected.location && <span className="text-xs text-zinc-400">{selected.location}</span>}
                  {selected.deadline && (
                    <span className="font-mono text-xs text-amber-300">Due {selected.deadline}</span>
                  )}
                </div>
              </div>
              <button
                onClick={() => setSelected(null)}
                className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-5 space-y-5">
              {selected.match_reason && (
                <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-3 text-xs text-emerald-200">
                  <span className="font-semibold">Why it matched:</span> {selected.match_reason}
                </div>
              )}

              {(selected.hr_email || selected.required_subject || selected.google_form_url || selected.apply_url) && (
                <div className="space-y-2 rounded-xl border border-white/[0.07] bg-white/[0.02] p-4 text-xs">
                  <p className="font-medium text-zinc-300">Extracted Application Details</p>
                  {selected.hr_email && (
                    <p className="font-mono text-zinc-300">
                      <span className="text-zinc-500">HR Email: </span>
                      {selected.hr_email}
                    </p>
                  )}
                  {selected.required_subject && (
                    <p className="font-mono text-zinc-300">
                      <span className="text-zinc-500">Subject Rule: </span>
                      {selected.required_subject}
                    </p>
                  )}
                  {(selected.google_form_url || selected.apply_url) && (
                    <a
                      href={selected.google_form_url || selected.apply_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-emerald-400 hover:underline"
                    >
                      Open Original Listing / Form <ArrowUpRight className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              )}

              <div>
                <p className="mb-2 text-xs font-medium uppercase tracking-wider text-zinc-500">Job Description</p>
                <div className="whitespace-pre-wrap rounded-xl border border-white/[0.06] bg-white/[0.02] p-4 text-xs leading-relaxed text-zinc-300 max-h-96 overflow-y-auto">
                  {selected.description || "No detailed description captured."}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-white/[0.07] pt-4">
                <button
                  onClick={() => handleSkip(selected)}
                  className="rounded-xl border border-white/[0.08] px-4 py-2 text-xs font-medium text-zinc-400 hover:text-zinc-100"
                >
                  Skip
                </button>
                <button
                  disabled={busyId === selected.id}
                  onClick={() => handleGreenlight(selected)}
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-5 py-2 text-xs font-semibold text-white"
                >
                  {busyId === selected.id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  )}
                  Greenlight & Prepare CV
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function ApplyMethodPill({ method }: { method: string }) {
  if (method === "email") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
        <Mail className="h-3 w-3" /> Email
      </span>
    );
  }
  if (method === "google_form") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-violet-500/25 bg-violet-500/10 px-2 py-0.5 text-[11px] font-medium text-violet-300">
        <FileSpreadsheet className="h-3 w-3" /> Google Form
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-sky-500/25 bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300">
      <Globe className="h-3 w-3" /> Portal
    </span>
  );
}

function SourcePill({ source }: { source: string }) {
  const labels: Record<string, string> = {
    bdjobs: "BDJobs",
    linkedin_public: "LinkedIn Public",
    linkedin_extension: "LinkedIn Ext",
    linkedin_alert: "LinkedIn Alert",
    company_page: "Career Page",
    manual_image: "Image Intake",
    manual_url: "URL Intake",
    manual_pdf: "PDF Intake",
    manual_text: "Manual",
  };
  return (
    <span className="rounded-md bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-zinc-400">
      {labels[source] || source}
    </span>
  );
}
