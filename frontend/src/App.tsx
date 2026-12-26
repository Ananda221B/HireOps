import { useEffect, useState } from "react";
import {
  Briefcase,
  Building2,
  Cpu,
  FileCheck2,
  FolderKanban,
  LayoutDashboard,
  Loader2,
  PlusCircle,
  Power,
  Radar,
  SlidersHorizontal,
  TrendingUp,
} from "lucide-react";
import { api } from "./api";
import { CompaniesView } from "./components/CompaniesView";
import { CVLibraryView } from "./components/CVLibraryView";
import { JobFeedView } from "./components/JobFeedView";
import { OverviewView } from "./components/OverviewView";
import { PrioritiesView } from "./components/PrioritiesView";
import { QuickAddView } from "./components/QuickAddView";
import { ReviewStudioView } from "./components/ReviewStudioView";
import { TrackerView } from "./components/TrackerView";
import type { DashboardCounts, HealthResponse } from "./types";

type NavKey = "overview" | "feed" | "intake" | "review" | "tracker" | "library" | "companies" | "priorities";

const EMPTY_COUNTS: DashboardCounts = {
  high: 0,
  mid: 0,
  low: 0,
  filtered: 0,
  unclassified: 0,
  prepared_review: 0,
  applied: 0,
  skipped: 0,
  active_companies: 0,
};

export function App() {
  const [nav, setNav] = useState<NavKey>("overview");
  const [feedInitialTier, setFeedInitialTier] = useState<"high" | "mid" | "low">("high");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [counts, setCounts] = useState<DashboardCounts>(EMPTY_COUNTS);
  const [scanning, setScanning] = useState(false);
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [focusAppId, setFocusAppId] = useState<number | null>(null);
  const [toast, setToast] = useState<{ msg: string; tone: "ok" | "err" } | null>(null);
  const [serverStopped, setServerStopped] = useState(false);

  const notify = (msg: string, tone: "ok" | "err" = "ok") => {
    setToast({ msg, tone });
    setTimeout(() => setToast((cur) => (cur?.msg === msg ? null : cur)), 4200);
  };

  const loadHealth = async () => {
    try {
      const h = await api.health();
      setHealth(h);
      setCounts(h.counts);
    } catch {
      notify("Could not reach local FastAPI backend on port 8000", "err");
    }
  };

  useEffect(() => {
    void loadHealth();
  }, []);

  const handleScan = async () => {
    setScanning(true);
    try {
      const res = await api.runScan(["bdjobs", "linkedin", "companies"]);
      setCounts(res.counts);
      setRefreshSignal((n) => n + 1);
      await loadHealth();
      notify(`Scan complete: +${res.inserted_new} new jobs (${res.skipped_duplicates} duplicates skipped)`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setScanning(false);
    }
  };

  const navItems: Array<{ key: NavKey; label: string; icon: typeof Briefcase; badge?: number }> = [
    { key: "overview", label: "Overview", icon: LayoutDashboard },
    { key: "feed", label: "Job Feed", icon: Briefcase, badge: counts.high + counts.mid + counts.low },
    { key: "intake", label: "Quick Add", icon: PlusCircle },
    { key: "review", label: "Review Studio", icon: FileCheck2, badge: counts.prepared_review },
    { key: "tracker", label: "Tracker", icon: TrendingUp, badge: counts.applied },
    { key: "library", label: "CV Library", icon: FolderKanban, badge: health?.cached_roles_count },
    { key: "companies", label: "Companies", icon: Building2, badge: counts.active_companies },
    { key: "priorities", label: "Priorities", icon: SlidersHorizontal },
  ];

  const handleShutdown = async () => {
    try {
      await api.shutdownServer();
      setServerStopped(true);
    } catch {
      setServerStopped(true);
    }
  };

  if (serverStopped) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#070A0F] text-zinc-200 p-6">
        <div className="glass-panel rounded-2xl p-8 max-w-sm text-center space-y-3">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-500/10 border border-emerald-500/25 text-emerald-400">
            <Power className="h-5 w-5" />
          </div>
          <h2 className="text-base font-semibold text-zinc-100">HireOps Stopped</h2>
          <p className="text-xs text-zinc-400">
            The local background server has shut down cleanly. You can close this window and double-click{" "}
            <span className="font-mono text-zinc-200">HireOps</span> on your desktop anytime to launch again.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex bg-[#070A0F] text-zinc-100">
      {/* Minimalist Futuristic Left Rail */}
      <aside className="w-60 shrink-0 border-r border-white/[0.06] bg-[#090D14]/90 backdrop-blur-xl flex flex-col justify-between p-4">
        <div className="space-y-6">
          {/* Brand */}
          <div className="flex items-center gap-2.5 px-2 pt-1">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-400">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-zinc-100">HireOps</p>
              <p className="font-mono text-[10px] text-zinc-500">LOCAL PERSONAL AGENT</p>
            </div>
          </div>

          {/* Primary Nav */}
          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = nav === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setNav(item.key)}
                  className={`w-full flex items-center justify-between rounded-xl px-3 py-2.5 text-xs font-medium transition-all ${
                    active
                      ? "bg-emerald-500/12 text-emerald-300 border border-emerald-500/25"
                      : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200 border border-transparent"
                  }`}
                >
                  <span className="inline-flex items-center gap-2.5">
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </span>
                  {typeof item.badge === "number" && item.badge > 0 && (
                    <span className="rounded-md bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Telemetry Status Footer */}
        <div className="space-y-2 rounded-2xl border border-white/[0.06] bg-white/[0.02] p-3 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">LLM Engine</span>
            <span className={`font-mono ${health?.llm_ready ? "text-emerald-400" : "text-amber-300"}`}>
              {health?.llm_ready ? health.llm_provider.toUpperCase() : "NO KEY"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">LaTeX Engine</span>
            <span className={`font-mono ${health?.pdflatex_ready ? "text-emerald-400" : "text-red-400"}`}>
              {health?.pdflatex_ready ? "MiKTeX OK" : "MISSING"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Gmail Drafts</span>
            <span className={`font-mono ${health?.gmail_connected ? "text-emerald-400" : "text-zinc-400"}`}>
              {health?.gmail_connected ? "READY" : "NOT SET"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Daily Pro Cap</span>
            <span className="font-mono text-zinc-300">
              {health?.usage.flagship_used ?? 0}/{health?.usage.flagship_cap ?? 30}
            </span>
          </div>
          <div className="flex items-center justify-between pt-1 border-t border-white/[0.05]">
            <span className="text-zinc-500">Applied</span>
            <span className="font-mono text-emerald-300">{counts.applied}</span>
          </div>
          <button
            onClick={handleShutdown}
            title="Stop local background server cleanly"
            className="mt-1 w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/[0.07] bg-white/[0.02] hover:border-red-500/30 hover:bg-red-500/10 hover:text-red-300 py-1.5 text-[11px] text-zinc-400 transition-colors"
          >
            <Power className="h-3 w-3" /> Quit App Server
          </button>
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Action Bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-white/[0.06] bg-[#070A0F]/80 backdrop-blur-xl px-7 py-3.5">
          <div>
            <h1 className="text-sm font-semibold text-zinc-100">
              {nav === "overview" && "Command Center · Analytics Overview"}
              {nav === "feed" && "Priority Job Feed"}
              {nav === "intake" && "Manual Circular Intake"}
              {nav === "review" && "Stage 2 · Review & Final Confirmation"}
              {nav === "tracker" && "Application Tracker & Funnel"}
              {nav === "library" && "Role-Based CV Cache"}
              {nav === "companies" && "Company Career Watchlist"}
              {nav === "priorities" && "Priorities & Guardrails"}
            </h1>
            <p className="text-[11px] text-zinc-500">
              Two-step human approval · Locked ATS LaTeX guardrails · 100% local privacy
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setNav("intake")}
              className="rounded-xl border border-white/[0.09] bg-white/[0.03] hover:bg-white/[0.07] px-3.5 py-2 text-xs font-medium text-zinc-200 transition-colors"
            >
              + Drop Circular
            </button>
            <button
              disabled={scanning}
              onClick={handleScan}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-emerald-950/50 transition-all disabled:opacity-60"
            >
              {scanning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Radar className="h-3.5 w-3.5" />}
              {scanning ? "Scanning BD Tech..." : "Scan Jobs"}
            </button>
          </div>
        </header>

        {/* Active View Content */}
        <main className="flex-1 p-7 max-w-[1480px] w-full mx-auto">
          {nav === "overview" && (
            <OverviewView
              health={health}
              refreshSignal={refreshSignal}
              onJumpToTier={(tier) => {
                setFeedInitialTier(tier);
                setNav("feed");
              }}
              onJumpToNav={(target) => setNav(target)}
              notify={notify}
            />
          )}

          {nav === "feed" && (
            <JobFeedView
              counts={counts}
              refreshSignal={refreshSignal}
              initialTier={feedInitialTier}
              onCountsChange={setCounts}
              onGreenlit={(appId, costSaved) => {
                setFocusAppId(appId);
                setNav("review");
                notify(
                  costSaved
                    ? "Greenlit! Reused cached role CV ($0 cost) — ready for final review."
                    : "Greenlit! Tailored & compiled fresh ATS CV — ready for final review."
                );
              }}
              notify={notify}
            />
          )}

          {nav === "intake" && (
            <QuickAddView
              onCommitted={(newCounts, appId, costSaved) => {
                setCounts(newCounts);
                if (appId) {
                  setFocusAppId(appId);
                  setNav("review");
                  notify(costSaved ? "Circular greenlit using cached role CV ($0 cost)!" : "Circular greenlit & CV prepared!");
                } else {
                  setNav("feed");
                  setRefreshSignal((n) => n + 1);
                  notify("Saved circular to your priority queue.");
                }
              }}
              notify={notify}
            />
          )}

          {nav === "review" && (
            <ReviewStudioView initialAppId={focusAppId} onCountsChange={setCounts} notify={notify} />
          )}

          {nav === "tracker" && (
            <TrackerView
              onCountsChange={setCounts}
              onOpenReview={(appId) => {
                setFocusAppId(appId);
                setNav("review");
              }}
              notify={notify}
            />
          )}

          {nav === "library" && <CVLibraryView notify={notify} />}

          {nav === "companies" && <CompaniesView onCountsChange={setCounts} notify={notify} />}

          {nav === "priorities" && <PrioritiesView notify={notify} />}
        </main>
      </div>

      {/* Minimalist Toast */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 rounded-xl border px-4 py-2.5 text-xs font-medium shadow-2xl backdrop-blur-xl ${
            toast.tone === "err"
              ? "border-red-500/35 bg-red-950/90 text-red-200"
              : "border-emerald-500/35 bg-[#0a1914]/95 text-emerald-200"
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
export default App;
