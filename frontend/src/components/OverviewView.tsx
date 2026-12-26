import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Flame, Gauge, Layers, Loader2, Sparkles, Trophy, Zap } from "lucide-react";
import { api } from "../api";
import type { AnalyticsData, DailyActivityPoint, HealthResponse } from "../types";

interface Props {
  health: HealthResponse | null;
  refreshSignal: number;
  onJumpToTier: (tier: "high" | "mid" | "low") => void;
  onJumpToNav: (nav: "feed" | "intake" | "review" | "tracker") => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

const GOAL_STORAGE_KEY = "hireops_daily_goal";

function heatLevelClass(count: number): string {
  if (count <= 0) return "bg-[#111822] border-white/[0.04]";
  if (count === 1) return "bg-emerald-950 border-emerald-800/50";
  if (count === 2) return "bg-emerald-700/80 border-emerald-500/40";
  if (count <= 4) return "bg-emerald-500 border-emerald-300/50";
  return "bg-emerald-300 border-emerald-200 shadow-[0_0_8px_rgba(52,211,153,0.45)]";
}

function formatReadableDate(iso: string): string {
  const parts = iso.split("-");
  if (parts.length !== 3) return iso;
  const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export function OverviewView({ health, refreshSignal, onJumpToTier, onJumpToNav, notify }: Props) {
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [dailyGoal, setDailyGoal] = useState<number>(() => {
    const saved = Number(localStorage.getItem(GOAL_STORAGE_KEY));
    return Number.isFinite(saved) && saved >= 1 && saved <= 15 ? saved : 5;
  });
  const [hoveredDay, setHoveredDay] = useState<DailyActivityPoint | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const data = await api.analytics();
        setAnalytics(data);
      } catch (e) {
        notify((e as Error).message, "err");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, [refreshSignal]);

  const handleGoalChange = (val: number) => {
    setDailyGoal(val);
    localStorage.setItem(GOAL_STORAGE_KEY, String(val));
  };

  // Group last 26 weeks (182 days) into calendar week columns (Sun..Sat) like GitHub's contribution graph
  const heatmapGrid = useMemo(() => {
    const points = analytics?.daily_activity || [];
    if (points.length === 0) return { weeks: [] as Array<Array<DailyActivityPoint | null>>, months: [] as Array<{ label: string; col: number }> };

    const firstParts = points[0].date.split("-");
    const firstDate = new Date(Number(firstParts[0]), Number(firstParts[1]) - 1, Number(firstParts[2]));
    const leadPad = firstDate.getDay(); // 0=Sun..6=Sat

    const cells: Array<DailyActivityPoint | null> = [...Array(leadPad).fill(null), ...points];
    while (cells.length % 7 !== 0) cells.push(null);

    const weeks: Array<Array<DailyActivityPoint | null>> = [];
    const months: Array<{ label: string; col: number }> = [];
    let lastMonth = -1;

    for (let c = 0; c < cells.length / 7; c++) {
      const col = cells.slice(c * 7, c * 7 + 7);
      weeks.push(col);
      const firstReal = col.find((x) => x !== null);
      if (firstReal) {
        const p = firstReal.date.split("-");
        const mIdx = Number(p[1]) - 1;
        if (mIdx !== lastMonth) {
          const dt = new Date(Number(p[0]), mIdx, 1);
          months.push({ label: dt.toLocaleDateString("en-US", { month: "short" }), col: c });
          lastMonth = mIdx;
        }
      }
    }
    return { weeks, months };
  }, [analytics]);

  if (loading || !analytics) {
    return (
      <div className="flex items-center justify-center py-24 text-zinc-500">
        <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" />
        <span className="text-xs font-mono uppercase tracking-wider">Loading Telemetry...</span>
      </div>
    );
  }

  const velocityPct = Math.min(100, Math.round((analytics.applied_today / Math.max(1, dailyGoal)) * 100));
  const readinessScore =
    analytics.avg_ats_coverage > 0 ? analytics.avg_ats_coverage : analytics.avg_queue_match_score;
  const readinessLabel = analytics.avg_ats_coverage > 0 ? "Avg ATS Coverage" : "Avg Queue Match";

  const cachePct =
    analytics.total_applications > 0
      ? Math.round((analytics.cache_hits / analytics.total_applications) * 100)
      : 100;

  const totalActiveQueue =
    analytics.tier_distribution.high + analytics.tier_distribution.mid + analytics.tier_distribution.low;

  const sourceLabels: Record<string, string> = {
    bdjobs: "BDJobs",
    linkedin_public: "LinkedIn Public",
    linkedin_extension: "LinkedIn Ext",
    linkedin_alert: "LinkedIn Alerts",
    company_page: "Watched Companies",
    manual_image: "Circular Image",
    manual_url: "Manual URL",
    manual_pdf: "Manual PDF",
    manual_text: "Manual Text",
  };

  const sourceEntries = Object.entries(analytics.by_source).sort((a, b) => b[1] - a[1]);
  const maxSourceVal = sourceEntries.length > 0 ? sourceEntries[0][1] : 1;

  return (
    <div className="space-y-6">
      {/* Row 1 — Futuristic Minimal Telemetry Gauges + Daily Goal Slider */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Card 1: Daily Velocity Speedometer + Interactive Minimal Slider */}
        <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-zinc-400">
              <Gauge className="h-3.5 w-3.5 text-emerald-400" /> Daily Velocity
            </span>
            <span className="rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300">
              {velocityPct}% OF GOAL
            </span>
          </div>

          <div className="my-2 flex justify-center">
            <SpeedometerGauge
              value={analytics.applied_today}
              max={dailyGoal}
              subtitle={`${analytics.applied_today} / ${dailyGoal} today`}
            />
          </div>

          {/* Minimal Daily Target Slider */}
          <div className="space-y-1.5 pt-2 border-t border-white/[0.06]">
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-zinc-500">Daily Target</span>
              <span className="font-mono text-zinc-200">{dailyGoal} jobs / day</span>
            </div>
            <input
              type="range"
              min={1}
              max={15}
              value={dailyGoal}
              onChange={(e) => handleGoalChange(Number(e.target.value))}
              className="w-full h-1.5 rounded-full appearance-none bg-white/[0.08] accent-emerald-500 cursor-pointer"
            />
          </div>
        </div>

        {/* Card 2: ATS Readiness / Match Quality Radial Ring */}
        <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-zinc-400">
              <Sparkles className="h-3.5 w-3.5 text-sky-400" /> {readinessLabel}
            </span>
            <span className="font-mono text-[10px] text-zinc-500">ATS GUARD</span>
          </div>

          <div className="my-2 flex justify-center">
            <RadialRing
              percent={Math.round(readinessScore)}
              strokeClass="stroke-sky-400"
              glowColor="rgba(56,189,248,0.35)"
              label={analytics.avg_ats_coverage > 0 ? "ATS Match" : "Queue Score"}
            />
          </div>

          <div className="grid grid-cols-2 gap-2 pt-2 border-t border-white/[0.06] text-[11px]">
            <div className="flex items-center justify-between">
              <span className="text-zinc-500">Active Queue</span>
              <span className="font-mono text-zinc-200">{totalActiveQueue}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-zinc-500">Stage 2 Ready</span>
              <span className="font-mono text-amber-300">{analytics.funnel.PREPARED}</span>
            </div>
          </div>
        </div>

        {/* Card 3: CV Cache Efficiency & API Cap Telemetry */}
        <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-zinc-400">
              <Zap className="h-3.5 w-3.5 text-emerald-400" /> CV Cache Efficiency
            </span>
            <span className="font-mono text-[10px] text-emerald-300">
              {analytics.cache_hits} FREE REUSES
            </span>
          </div>

          <div className="my-2 flex justify-center">
            <RadialRing
              percent={cachePct}
              strokeClass="stroke-emerald-400"
              glowColor="rgba(16,185,129,0.4)"
              label="$0 Cache Rate"
            />
          </div>

          <div className="space-y-1.5 pt-2 border-t border-white/[0.06] text-[11px]">
            <div className="flex items-center justify-between">
              <span className="text-zinc-500">Gemini Pro Daily Cap</span>
              <span className="font-mono text-zinc-200">
                {health?.usage.flagship_used ?? 0} / {health?.usage.flagship_cap ?? 30}
              </span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-white/[0.06] overflow-hidden">
              <div
                className="h-full rounded-full bg-emerald-500 transition-all duration-300"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round(
                      ((health?.usage.flagship_used ?? 0) / Math.max(1, health?.usage.flagship_cap ?? 30)) * 100
                    )
                  )}%`,
                }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Row 2 — GitHub-Style Square Emerald Daily Application Heatmap */}
      <div className="glass-panel rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">Daily Applications Activity</h2>
            <p className="mt-0.5 font-mono text-[11px] text-zinc-400">
              {hoveredDay
                ? `${hoveredDay.applied} applied${hoveredDay.prepared > 0 ? ` · ${hoveredDay.prepared} prepared` : ""} on ${formatReadableDate(hoveredDay.date)}`
                : `${analytics.total_applied} total applications across the last 26 weeks · Hover any square for details`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3 py-1.5">
              <Flame className="h-3.5 w-3.5 text-emerald-400" />
              <span className="text-zinc-400">Streak</span>
              <span className="font-mono font-semibold text-zinc-100">{analytics.current_streak}d</span>
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3 py-1.5">
              <Trophy className="h-3.5 w-3.5 text-amber-300" />
              <span className="text-zinc-400">Best Day</span>
              <span className="font-mono font-semibold text-zinc-100">{analytics.best_day_count}</span>
            </div>
          </div>
        </div>

        {/* 26-Week Square Emerald Grid */}
        <div className="overflow-x-auto pb-1">
          <div className="inline-block min-w-full">
            {/* Month Labels */}
            <div className="flex items-center pl-8 mb-1.5 text-[10px] font-mono text-zinc-500">
              {heatmapGrid.weeks.map((_, colIdx) => {
                const m = heatmapGrid.months.find((x) => x.col === colIdx);
                return (
                  <div key={colIdx} className="w-[15px] mr-[4px] shrink-0 overflow-visible whitespace-nowrap">
                    {m ? m.label : ""}
                  </div>
                );
              })}
            </div>

            <div className="flex">
              {/* Weekday Labels */}
              <div className="flex flex-col justify-between pr-2 py-0.5 text-[10px] font-mono text-zinc-500 w-8 shrink-0">
                <span></span>
                <span>Mon</span>
                <span></span>
                <span>Wed</span>
                <span></span>
                <span>Fri</span>
                <span></span>
              </div>

              {/* Columns of 7 Squares */}
              <div className="flex gap-[4px]">
                {heatmapGrid.weeks.map((week, wIdx) => (
                  <div key={wIdx} className="flex flex-col gap-[4px]">
                    {week.map((cell, dIdx) =>
                      cell ? (
                        <div
                          key={cell.date}
                          onMouseEnter={() => setHoveredDay(cell)}
                          onMouseLeave={() => setHoveredDay(null)}
                          className={`h-[15px] w-[15px] rounded-[3px] border transition-transform duration-100 hover:scale-125 cursor-pointer ${heatLevelClass(
                            cell.applied
                          )}`}
                          title={`${cell.applied} applied on ${cell.date}`}
                        />
                      ) : (
                        <div key={`empty-${wIdx}-${dIdx}`} className="h-[15px] w-[15px]" />
                      )
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Minimal Legend */}
        <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500 pt-1">
          <span>Every square tracks applications marked Applied / Interview / Offer / Rejected</span>
          <div className="flex items-center gap-1.5">
            <span>Less</span>
            {[0, 1, 2, 3, 5].map((lvl) => (
              <span key={lvl} className={`h-3 w-3 rounded-[3px] border ${heatLevelClass(lvl)}`} />
            ))}
            <span>More</span>
          </div>
        </div>
      </div>

      {/* Row 3 — Clickable 3-Tier Queue Distribution + Source & Funnel Telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* 3-Tier Active Queue Jump Panel */}
        <div className="lg:col-span-7 glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-zinc-400">
              <Layers className="h-3.5 w-3.5 text-emerald-400" /> Active Priority Queue
            </span>
            <button
              onClick={() => onJumpToNav("feed")}
              className="inline-flex items-center gap-1 text-xs text-emerald-400 hover:text-emerald-300"
            >
              Open Full Feed <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {(
              [
                {
                  key: "high",
                  label: "Tier 1 · High",
                  count: analytics.tier_distribution.high,
                  ring: "border-emerald-500/30 hover:border-emerald-400/60",
                  num: "text-emerald-300",
                },
                {
                  key: "mid",
                  label: "Tier 2 · Mid",
                  count: analytics.tier_distribution.mid,
                  ring: "border-sky-500/25 hover:border-sky-400/60",
                  num: "text-sky-300",
                },
                {
                  key: "low",
                  label: "Tier 3 · Low",
                  count: analytics.tier_distribution.low,
                  ring: "border-white/[0.08] hover:border-white/25",
                  num: "text-zinc-200",
                },
              ] as const
            ).map((t) => (
              <button
                key={t.key}
                onClick={() => onJumpToTier(t.key)}
                className={`rounded-2xl border bg-white/[0.02] p-4 text-left transition-all hover:bg-white/[0.04] ${t.ring}`}
              >
                <p className="text-[11px] text-zinc-400">{t.label}</p>
                <p className={`mt-2 font-mono text-3xl font-semibold ${t.num}`}>{t.count}</p>
                <p className="mt-1 text-[10px] font-mono text-zinc-500">Click to triage →</p>
              </button>
            ))}
          </div>

          {/* Pipeline Funnel Strip */}
          <div className="grid grid-cols-4 gap-2 pt-2 border-t border-white/[0.06] text-center">
            {(
              [
                { label: "Prepared", val: analytics.funnel.PREPARED, col: "text-amber-300", nav: "review" },
                { label: "Applied", val: analytics.funnel.APPLIED, col: "text-emerald-300", nav: "tracker" },
                { label: "Interview", val: analytics.funnel.INTERVIEW, col: "text-sky-300", nav: "tracker" },
                { label: "Offer", val: analytics.funnel.OFFER, col: "text-violet-300", nav: "tracker" },
              ] as const
            ).map((f) => (
              <button
                key={f.label}
                onClick={() => onJumpToNav(f.nav)}
                className="rounded-xl bg-white/[0.02] hover:bg-white/[0.05] py-2.5 transition-colors"
              >
                <p className={`font-mono text-lg font-semibold ${f.col}`}>{f.val}</p>
                <p className="text-[10px] uppercase tracking-wider text-zinc-500">{f.label}</p>
              </button>
            ))}
          </div>
        </div>

        {/* Source Mix Panel */}
        <div className="lg:col-span-5 glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-mono uppercase tracking-wider text-zinc-400">Discovery Sources</span>
            <button
              onClick={() => onJumpToNav("intake")}
              className="text-xs text-emerald-400 hover:text-emerald-300"
            >
              + Quick Add
            </button>
          </div>

          {sourceEntries.length === 0 ? (
            <div className="py-10 text-center text-xs text-zinc-500">
              No jobs collected yet. Click <span className="text-emerald-400">Scan Jobs</span> or capture from LinkedIn
              with the Chrome Extension.
            </div>
          ) : (
            <div className="space-y-3">
              {sourceEntries.slice(0, 6).map(([src, cnt]) => {
                const pct = Math.max(6, Math.round((cnt / maxSourceVal) * 100));
                return (
                  <div key={src} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-zinc-300">{sourceLabels[src] || src}</span>
                      <span className="font-mono text-zinc-400">{cnt}</span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-white/[0.05] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-emerald-700 to-emerald-400"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Minimalist futuristic 180-degree SVG speedometer arc with live needle. */
function SpeedometerGauge({ value, max, subtitle }: { value: number; max: number; subtitle: string }) {
  const ratio = Math.max(0, Math.min(1, value / Math.max(1, max)));
  const radius = 72;
  const cx = 96;
  const cy = 90;
  const halfCircumference = Math.PI * radius;
  const dashOffset = halfCircumference * (1 - ratio);

  // Needle angle: -180deg (left) to 0deg (right)
  const angleRad = Math.PI * (1 - ratio);
  const needleLen = 54;
  const nx = cx + needleLen * Math.cos(angleRad);
  const ny = cy - needleLen * Math.sin(angleRad);

  return (
    <svg width="192" height="112" viewBox="0 0 192 112" className="overflow-visible">
      <defs>
        <linearGradient id="speedGrad" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#047857" />
          <stop offset="65%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#34d399" />
        </linearGradient>
      </defs>

      {/* Background Track */}
      <path
        d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
        fill="none"
        stroke="rgba(255,255,255,0.07)"
        strokeWidth="10"
        strokeLinecap="round"
      />

      {/* Active Glowing Progress Arc */}
      <path
        d={`M ${cx - radius} ${cy} A ${radius} ${radius} 0 0 1 ${cx + radius} ${cy}`}
        fill="none"
        stroke="url(#speedGrad)"
        strokeWidth="10"
        strokeLinecap="round"
        strokeDasharray={halfCircumference}
        strokeDashoffset={dashOffset}
        style={{
          transition: "stroke-dashoffset 450ms cubic-bezier(0.22, 1, 0.36, 1)",
          filter: "drop-shadow(0 0 6px rgba(16,185,129,0.45))",
        }}
      />

      {/* Minimal Speedometer Needle */}
      <line
        x1={cx}
        y1={cy}
        x2={nx}
        y2={ny}
        stroke="#e4e4e7"
        strokeWidth="2"
        strokeLinecap="round"
        style={{ transition: "all 450ms cubic-bezier(0.22, 1, 0.36, 1)" }}
      />
      <circle cx={cx} cy={cy} r="4.5" fill="#10b981" stroke="#070a0f" strokeWidth="2" />

      <text x={cx} y={cy + 20} textAnchor="middle" className="fill-zinc-300 font-mono text-[11px]">
        {subtitle}
      </text>
    </svg>
  );
}

/** Minimalist 270-degree futuristic radial gauge. */
function RadialRing({
  percent,
  strokeClass,
  glowColor,
  label,
}: {
  percent: number;
  strokeClass: string;
  glowColor: string;
  label: string;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  const r = 46;
  const c = 2 * Math.PI * r;
  const arcLen = c * 0.75; // 270 deg
  const dashOffset = arcLen * (1 - clamped / 100);

  return (
    <div className="relative flex items-center justify-center h-[112px] w-[124px]">
      <svg width="116" height="116" viewBox="0 0 116 116" className="rotate-[135deg]">
        <circle
          cx="58"
          cy="58"
          r={r}
          fill="none"
          stroke="rgba(255,255,255,0.07)"
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={`${arcLen} ${c}`}
        />
        <circle
          cx="58"
          cy="58"
          r={r}
          fill="none"
          strokeWidth="8"
          strokeLinecap="round"
          className={strokeClass}
          strokeDasharray={`${arcLen} ${c}`}
          strokeDashoffset={dashOffset}
          style={{
            transition: "stroke-dashoffset 450ms cubic-bezier(0.22, 1, 0.36, 1)",
            filter: `drop-shadow(0 0 6px ${glowColor})`,
          }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-mono text-xl font-semibold text-zinc-100">{clamped}%</span>
        <span className="text-[10px] text-zinc-500">{label}</span>
      </div>
    </div>
  );
}
