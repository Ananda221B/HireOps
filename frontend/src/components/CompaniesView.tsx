import { useEffect, useState } from "react";
import { ArrowUpRight, Building2, CheckCircle2, FlaskConical, Loader2, Pause, Play, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import type { CompanyItem, CompanyTestResponse, DashboardCounts } from "../types";

interface Props {
  onCountsChange: (c: DashboardCounts) => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

export function CompaniesView({ onCountsChange, notify }: Props) {
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [name, setName] = useState("");
  const [careersUrl, setCareersUrl] = useState("");
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testResult, setTestResult] = useState<CompanyTestResponse | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.listCompanies();
      setCompanies(res.companies);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleTest = async () => {
    if (!name.trim() || !careersUrl.trim()) {
      notify("Enter both Company Name and Careers URL first.", "err");
      return;
    }
    setTesting(true);
    setTestResult(null);
    try {
      const res = await api.testCompany(name.trim(), careersUrl.trim());
      setTestResult(res);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setTesting(false);
    }
  };

  const handleAdd = async () => {
    if (!name.trim() || !careersUrl.trim()) {
      notify("Enter both Company Name and Careers URL.", "err");
      return;
    }
    setSaving(true);
    try {
      const res = await api.addCompany(name.trim(), careersUrl.trim(), testResult?.detected_strategy || "auto");
      setCompanies((prev) => [res.company, ...prev.filter((c) => c.id !== res.company.id)]);
      onCountsChange(res.counts);
      setName("");
      setCareersUrl("");
      setTestResult(null);
      notify(`Added ${res.company.name} to your watchlist`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (comp: CompanyItem) => {
    try {
      const res = await api.updateCompany(comp.id, { active: comp.active === 0 });
      setCompanies((prev) => prev.map((c) => (c.id === comp.id ? res.company : c)));
      onCountsChange(res.counts);
    } catch (e) {
      notify((e as Error).message, "err");
    }
  };

  const handleDelete = async (comp: CompanyItem) => {
    try {
      const res = await api.deleteCompany(comp.id);
      setCompanies((prev) => prev.filter((c) => c.id !== comp.id));
      onCountsChange(res.counts);
      notify(`Removed ${comp.name}`);
    } catch (e) {
      notify((e as Error).message, "err");
    }
  };

  return (
    <div className="space-y-6">
      {/* Unlimited Add Company Card */}
      <div className="glass-panel rounded-2xl p-6 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-zinc-100">Unlimited BD Tech Company Watchlist</h2>
          <p className="mt-1 text-xs text-zinc-400">
            Add as many company career pages as you want. Click <span className="text-emerald-300">Test URL</span> to
            auto-detect ATS JSON APIs (Greenhouse, Lever, Workable, Ashby) or HTML job extraction before saving.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Company Name (e.g. Brain Station 23, Cefalo, Enosis, bKash)"
            className="md:col-span-4 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3.5 py-2 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
          />
          <input
            value={careersUrl}
            onChange={(e) => setCareersUrl(e.target.value)}
            placeholder="https://company.com/careers or https://apply.workable.com/..."
            className="md:col-span-5 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
          />
          <div className="md:col-span-3 flex gap-2">
            <button
              disabled={testing}
              onClick={handleTest}
              className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] hover:bg-white/[0.08] px-3 py-2 text-xs font-medium text-zinc-200"
            >
              {testing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FlaskConical className="h-3.5 w-3.5" />}
              Test URL
            </button>
            <button
              disabled={saving}
              onClick={handleAdd}
              className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-3 py-2 text-xs font-semibold text-white"
            >
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              Add
            </button>
          </div>
        </div>

        {/* Live Test URL Preview */}
        {testResult && (
          <div
            className={`rounded-xl border p-4 space-y-2.5 text-xs ${
              testResult.ok
                ? "border-emerald-500/30 bg-emerald-500/[0.06]"
                : "border-amber-500/30 bg-amber-500/[0.07]"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-medium text-zinc-100">
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                {testResult.message}
              </span>
              <span className="rounded-md bg-white/[0.07] px-2 py-0.5 font-mono text-[10px] text-zinc-300">
                {testResult.detected_strategy}
              </span>
            </div>
            {testResult.sample_jobs.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-1">
                {testResult.sample_jobs.map((j, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between gap-2 rounded-lg bg-black/25 px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="truncate text-zinc-200">{j.title}</span>
                    <span className="shrink-0 font-mono text-[10px] text-zinc-500">{j.location}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Watched Companies List */}
      <div className="space-y-3">
        <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
          Watched Companies ({companies.length})
        </p>

        {loading ? (
          <div className="py-10 text-center text-xs text-zinc-500">Loading companies...</div>
        ) : companies.length === 0 ? (
          <div className="glass-panel rounded-2xl p-10 text-center">
            <Building2 className="mx-auto mb-2.5 h-7 w-7 text-zinc-600" />
            <p className="text-sm font-medium text-zinc-300">No companies added yet</p>
            <p className="mt-1 text-xs text-zinc-500">
              Add any Bangladesh or remote tech company career page above to include it in your scans.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {companies.map((c) => (
              <div
                key={c.id}
                className={`glass-card rounded-2xl p-4 flex items-start justify-between gap-3 ${
                  c.active === 0 ? "opacity-55" : ""
                }`}
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-sm text-zinc-100 truncate">{c.name}</span>
                    <span className="rounded-md bg-white/[0.05] px-2 py-0.5 font-mono text-[10px] text-zinc-400">
                      {c.fetch_strategy}
                    </span>
                  </div>
                  <a
                    href={c.careers_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-400/90 hover:underline truncate max-w-full"
                  >
                    {c.careers_url} <ArrowUpRight className="h-3 w-3 shrink-0" />
                  </a>
                  <p className="text-[11px] text-zinc-500">
                    Last scan: {c.last_job_count} jobs {c.last_error ? `· ${c.last_error}` : ""}
                  </p>
                </div>

                <div className="flex items-center gap-1 shrink-0">
                  <button
                    onClick={() => handleToggle(c)}
                    title={c.active ? "Pause company" : "Resume company"}
                    className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
                  >
                    {c.active ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5 text-emerald-400" />}
                  </button>
                  <button
                    onClick={() => handleDelete(c)}
                    title="Delete company"
                    className="rounded-lg p-1.5 text-zinc-500 hover:bg-red-500/10 hover:text-red-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
