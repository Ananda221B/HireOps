import { useEffect, useState } from "react";
import { Award, CheckCircle2, FileText, Loader2, Save, TrendingUp, Zap } from "lucide-react";
import { api } from "../api";
import type { AnalyticsData, ApplicationItem, DashboardCounts } from "../types";

interface Props {
  onCountsChange: (c: DashboardCounts) => void;
  onOpenReview: (appId: number) => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

const STAGES = ["ALL", "PREPARED", "APPLIED", "INTERVIEW", "OFFER", "REJECTED"] as const;

export function TrackerView({ onCountsChange, onOpenReview, notify }: Props) {
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [apps, setApps] = useState<ApplicationItem[]>([]);
  const [stageFilter, setStageFilter] = useState<string>("ALL");
  const [notesDraft, setNotesDraft] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<number | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [an, ap] = await Promise.all([api.analytics(), api.listApplications("all")]);
      setAnalytics(an);
      setApps(ap.applications);
      const map: Record<number, string> = {};
      for (const a of ap.applications) map[a.id] = a.notes || "";
      setNotesDraft(map);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const updateStage = async (app: ApplicationItem, newStatus: string, notesValue?: string) => {
    setSavingId(app.id);
    try {
      const notes = notesValue !== undefined ? notesValue : notesDraft[app.id] ?? app.notes ?? "";
      const res = await api.updateApplicationStatus(app.id, newStatus, notes);
      setApps((prev) => prev.map((a) => (a.id === app.id ? res.application : a)));
      onCountsChange(res.counts);
      const freshAn = await api.analytics();
      setAnalytics(freshAn);
      notify(`Updated ${app.company} → ${newStatus}`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setSavingId(null);
    }
  };

  if (loading || !analytics) {
    return (
      <div className="flex items-center justify-center py-20 text-zinc-500">
        <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" /> Loading Tracker...
      </div>
    );
  }

  const visibleApps =
    stageFilter === "ALL" ? apps : apps.filter((a) => (a.status || "").toUpperCase() === stageFilter);

  const kpis = [
    { label: "Prepared", value: analytics.funnel.PREPARED, accent: "text-amber-300", icon: FileText },
    { label: "Applied", value: analytics.funnel.APPLIED, accent: "text-emerald-300", icon: CheckCircle2 },
    { label: "Interviews", value: analytics.funnel.INTERVIEW, accent: "text-sky-300", icon: TrendingUp },
    { label: "Offers", value: analytics.funnel.OFFER, accent: "text-violet-300", icon: Award },
    { label: "Cache Hits ($0)", value: analytics.cache_hits, accent: "text-emerald-400", icon: Zap },
  ];

  return (
    <div className="space-y-6">
      {/* Compact Futuristic KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {kpis.map((k) => {
          const Icon = k.icon;
          return (
            <div key={k.label} className="glass-panel rounded-2xl p-4 space-y-2">
              <div className="flex items-center justify-between text-zinc-500">
                <span className="text-[11px] font-medium uppercase tracking-wider">{k.label}</span>
                <Icon className={`h-3.5 w-3.5 ${k.accent}`} />
              </div>
              <p className={`font-mono text-2xl font-semibold ${k.accent}`}>{k.value}</p>
            </div>
          );
        })}
      </div>

      {/* Stage Filter Switcher */}
      <div className="inline-flex flex-wrap items-center gap-1 rounded-xl bg-white/[0.03] p-1 border border-white/[0.06]">
        {STAGES.map((st) => {
          const active = stageFilter === st;
          return (
            <button
              key={st}
              onClick={() => setStageFilter(st)}
              className={`rounded-lg px-3 py-1.5 font-mono text-[11px] transition-all ${
                active
                  ? "bg-white/[0.09] text-zinc-100"
                  : "text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.03]"
              }`}
            >
              {st}
            </button>
          );
        })}
      </div>

      {/* Application Pipeline List */}
      {visibleApps.length === 0 ? (
        <div className="glass-panel rounded-2xl p-12 text-center text-xs text-zinc-500">
          No applications in stage <span className="font-mono text-zinc-300">{stageFilter}</span> yet.
        </div>
      ) : (
        <div className="space-y-3">
          {visibleApps.map((app) => (
            <div key={app.id} className="glass-card rounded-2xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] uppercase tracking-wider text-emerald-400">
                      {app.company}
                    </span>
                    <span className="rounded bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
                      {app.role_slug}
                    </span>
                    <span className="font-mono text-[10px] text-zinc-500">
                      {app.cv_source === "cached_role" ? "$0 cached" : "fresh tailor"}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold text-zinc-100 mt-0.5">{app.title}</h3>
                </div>

                <div className="flex items-center gap-2">
                  <select
                    disabled={savingId === app.id}
                    value={(app.status || "PREPARED").toUpperCase()}
                    onChange={(e) => updateStage(app, e.target.value)}
                    className="rounded-xl bg-[#0b1017] border border-white/[0.1] px-3 py-1.5 font-mono text-xs text-zinc-100 focus:border-emerald-500/50 focus:outline-none"
                  >
                    <option value="PREPARED">PREPARED</option>
                    <option value="APPLIED">APPLIED</option>
                    <option value="INTERVIEW">INTERVIEW</option>
                    <option value="OFFER">OFFER</option>
                    <option value="REJECTED">REJECTED</option>
                  </select>

                  <button
                    onClick={() => onOpenReview(app.id)}
                    className="rounded-xl border border-white/[0.1] px-3 py-1.5 text-xs text-zinc-300 hover:bg-white/[0.06]"
                  >
                    Open Review
                  </button>
                </div>
              </div>

              {/* Quick Interview / Follow-up Notes */}
              <div className="flex gap-2">
                <input
                  value={notesDraft[app.id] ?? ""}
                  onChange={(e) => setNotesDraft({ ...notesDraft, [app.id]: e.target.value })}
                  placeholder="Add interview dates, recruiter contact, or follow-up notes..."
                  className="flex-1 rounded-xl bg-white/[0.02] border border-white/[0.07] px-3 py-1.5 text-xs text-zinc-200 placeholder:text-zinc-600 focus:border-emerald-500/50 focus:outline-none"
                />
                <button
                  disabled={savingId === app.id}
                  onClick={() => updateStage(app, (app.status || "PREPARED").toUpperCase(), notesDraft[app.id] ?? "")}
                  className="inline-flex items-center gap-1 rounded-xl border border-white/[0.1] bg-white/[0.04] hover:bg-white/[0.08] px-3 py-1.5 text-xs text-zinc-200"
                >
                  <Save className="h-3.5 w-3.5" /> Save Note
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
