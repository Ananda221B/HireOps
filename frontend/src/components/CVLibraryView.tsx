import { useEffect, useState } from "react";
import { CheckCircle2, FileText, Loader2, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { CachedRoleCVItem } from "../types";

export function CVLibraryView({ notify }: { notify: (msg: string, tone?: "ok" | "err") => void }) {
  const [roles, setRoles] = useState<CachedRoleCVItem[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.listCVLibrary();
      setRoles(res.roles);
      if (res.roles.length > 0 && !selected) {
        setSelected(res.roles[0].role_slug);
      }
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-zinc-500">
        <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" /> Loading Role CV Library...
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 min-h-[75vh]">
      <div className="xl:col-span-4 space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-zinc-100">Role CV Library</h2>
            <p className="text-xs text-zinc-400">Reused automatically on matching roles ($0 API cost).</p>
          </div>
          <button
            onClick={load}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
            title="Refresh"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>

        {roles.length === 0 ? (
          <div className="glass-panel rounded-2xl p-8 text-center text-xs text-zinc-500">
            No cached role CVs yet. Greenlight a job to generate and cache its role template.
          </div>
        ) : (
          <div className="space-y-2.5">
            {roles.map((r) => {
              const active = selected === r.role_slug;
              return (
                <button
                  key={r.role_slug}
                  onClick={() => setSelected(r.role_slug)}
                  className={`w-full text-left rounded-2xl p-4 transition-all border ${
                    active
                      ? "bg-emerald-500/12 border-emerald-500/35"
                      : "glass-card border-white/[0.07] hover:border-white/[0.15]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-zinc-100">{r.role_slug}</span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[10px] ${
                        r.is_fresh
                          ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/25"
                          : "bg-amber-500/15 text-amber-300 border border-amber-500/25"
                      }`}
                    >
                      <CheckCircle2 className="h-2.5 w-2.5" />
                      {r.is_fresh ? "Fresh SHA" : "Stale"}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400 truncate">
                    {r.source_job_title || "Role Template"} · {r.page_count} page(s)
                  </p>
                  {r.source_company && (
                    <p className="mt-0.5 font-mono text-[10px] text-zinc-500 truncate">Seeded from {r.source_company}</p>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="xl:col-span-8 glass-panel rounded-2xl overflow-hidden flex flex-col min-h-[70vh]">
        <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-2.5">
          <span className="inline-flex items-center gap-2 font-mono text-xs text-zinc-300">
            <FileText className="h-3.5 w-3.5 text-emerald-400" />
            {selected ? `${selected} · cv.pdf` : "Select a cached role"}
          </span>
        </div>
        {selected ? (
          <iframe
            key={selected}
            src={`/api/cv-library/${encodeURIComponent(selected)}/pdf#view=FitH`}
            title="Cached Role CV"
            className="w-full flex-1 bg-zinc-950"
          />
        ) : (
          <div className="flex-1 flex items-center justify-center text-xs text-zinc-500">Select a cached role CV to preview</div>
        )}
      </div>
    </div>
  );
}
