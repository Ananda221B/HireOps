import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FolderOpen,
  Loader2,
  Mail,
  RefreshCw,
  Sparkles,
  Zap,
} from "lucide-react";
import { api } from "../api";
import type { ApplicationItem, DashboardCounts, FormPrefillReport } from "../types";
import { ApplyMethodPill } from "./JobFeedView";

interface Props {
  initialAppId: number | null;
  onCountsChange: (c: DashboardCounts) => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

export function ReviewStudioView({ initialAppId, onCountsChange, notify }: Props) {
  const [apps, setApps] = useState<ApplicationItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(initialAppId);
  const [loading, setLoading] = useState(true);
  const [pdfNonce, setPdfNonce] = useState(0);

  // Stage 2 Regenerate controls
  const [showRegen, setShowRegen] = useState(false);
  const [hint, setHint] = useState("");
  const [saveDefault, setSaveDefault] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string>("");
  const [draftBusy, setDraftBusy] = useState(false);
  const [formBusy, setFormBusy] = useState(false);
  const [formReport, setFormReport] = useState<FormPrefillReport | null>(null);

  const loadApps = async () => {
    setLoading(true);
    try {
      const res = await api.listApplications("all");
      setApps(res.applications);
      if (initialAppId && res.applications.some((a) => a.id === initialAppId)) {
        setSelectedId(initialAppId);
      } else if (!selectedId && res.applications.length > 0) {
        setSelectedId(res.applications[0].id);
      }
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadApps();
  }, [initialAppId]);

  const active = apps.find((a) => a.id === selectedId) || apps[0] || null;

  const copyText = (key: string, value: string) => {
    void navigator.clipboard.writeText(value);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(""), 1600);
  };

  const handleRegenerate = async () => {
    if (!active) return;
    setRegenerating(true);
    try {
      const res = await api.regenerateApplication(active.id, hint, saveDefault);
      setApps((prev) => prev.map((a) => (a.id === active.id ? res.application : a)));
      setPdfNonce((n) => n + 1);
      setShowRegen(false);
      setHint("");
      notify("Regenerated fresh job-specific ATS CV!");
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setRegenerating(false);
    }
  };

  const handleMarkStatus = async (status: string) => {
    if (!active) return;
    try {
      const res = await api.updateApplicationStatus(active.id, status);
      setApps((prev) => prev.map((a) => (a.id === active.id ? res.application : a)));
      onCountsChange(res.counts);
      notify(`Marked ${active.company} as ${status}`);
    } catch (e) {
      notify((e as Error).message, "err");
    }
  };

  const handleCreateGmailDraft = async () => {
    if (!active) return;
    setDraftBusy(true);
    try {
      const res = await api.createGmailDraft(active.id);
      setApps((prev) => prev.map((a) => (a.id === active.id ? res.application : a)));
      notify(
        res.draft.updated_existing
          ? `Updated Gmail Draft for ${res.draft.to_email} with verified PDF!`
          : `Created Gmail Draft for ${res.draft.to_email} — open Gmail Drafts to review & send.`
      );
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setDraftBusy(false);
    }
  };

  const handleLaunchGoogleForm = async () => {
    if (!active) return;
    setFormBusy(true);
    setFormReport(null);
    try {
      const res = await api.launchGoogleForm(active.id);
      setFormReport(res.report);
      notify(res.report.message || "Opened visible browser with pre-filled Google Form.");
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setFormBusy(false);
    }
  };

  const handleOpenFolder = async () => {
    if (!active) return;
    try {
      await api.openArchiveFolder(active.id);
      notify("Opened Ready Pack folder in Windows Explorer");
    } catch (e) {
      notify((e as Error).message, "err");
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-zinc-500">
        <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" /> Loading Stage 2 Review Studio...
      </div>
    );
  }

  if (apps.length === 0) {
    return (
      <div className="glass-panel rounded-2xl p-12 text-center">
        <FileCheck2 className="mx-auto mb-3 h-8 w-8 text-emerald-400/70" />
        <p className="text-sm font-medium text-zinc-200">No applications awaiting final confirmation</p>
        <p className="mt-1 text-xs text-zinc-500">
          Greenlight any job from the Job Feed or Quick Add Circular to review its PDF, keyword gap, and ready pack here.
        </p>
      </div>
    );
  }

  const matchedKws = active?.keyword_coverage?.matched_keywords || [];
  const missingKws = active?.keyword_coverage?.missing_keywords || [];

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 min-h-[76vh]">
      {/* Left Pane: Queue + Controls + Cover Letter + Regenerate */}
      <div className="xl:col-span-5 flex flex-col gap-4">
        {/* Compact Application Selector */}
        <div className="glass-panel rounded-2xl p-3 space-y-1.5 max-h-48 overflow-y-auto">
          {apps.map((item) => {
            const isSel = active?.id === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setSelectedId(item.id);
                  setShowRegen(false);
                  setFormReport(null);
                }}
                className={`w-full flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-left transition-all ${
                  isSel ? "bg-emerald-500/15 border border-emerald-500/30" : "hover:bg-white/[0.04] border border-transparent"
                }`}
              >
                <div className="min-w-0">
                  <p className="truncate text-xs font-semibold text-zinc-100">{item.title}</p>
                  <p className="truncate font-mono text-[11px] text-zinc-400">{item.company}</p>
                </div>
                <span
                  className={`shrink-0 rounded-md px-2 py-0.5 font-mono text-[10px] ${
                    item.status === "APPLIED"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : "bg-amber-500/15 text-amber-300"
                  }`}
                >
                  {item.status}
                </span>
              </button>
            );
          })}
        </div>

        {/* Active Stage 2 Confirmation Panel */}
        {active && (
          <div className="glass-panel rounded-2xl p-5 space-y-4 flex-1">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-mono text-[11px] uppercase tracking-wider text-emerald-400">{active.company}</p>
                <h2 className="text-base font-semibold text-zinc-100">{active.title}</h2>
              </div>
              <ApplyMethodPill method={active.apply_method} />
            </div>

            {/* CV Source Cache Badge */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3.5 py-2.5">
              <div className="flex items-center gap-2 text-xs">
                {active.cv_source === "cached_role" ? (
                  <>
                    <Zap className="h-4 w-4 text-emerald-400" />
                    <span className="text-emerald-300 font-medium">
                      Reused Cached CV · <span className="font-mono">{active.role_slug}</span> ($0 API cost)
                    </span>
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4 text-sky-400" />
                    <span className="text-sky-300 font-medium">
                      Freshly Tailored ATS CV · <span className="font-mono">{active.role_slug}</span>
                    </span>
                  </>
                )}
              </div>
              <button
                onClick={() => setShowRegen((v) => !v)}
                className="inline-flex items-center gap-1 rounded-lg border border-white/[0.1] bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-200 hover:border-emerald-500/40"
              >
                <RefreshCw className="h-3 w-3" />
                Regenerate CV
              </button>
            </div>

            {/* Optional Regenerate Drawer */}
            {showRegen && (
              <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.05] p-3.5 space-y-3">
                <p className="text-xs font-medium text-emerald-200">
                  Regenerate tailored CV for this circular (Step 4)
                </p>
                <input
                  value={hint}
                  onChange={(e) => setHint(e.target.value)}
                  placeholder="Optional hint (e.g. emphasize k6 load testing and Postman API suites)"
                  className="w-full rounded-lg bg-[#090d14] border border-white/[0.1] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
                />
                <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={saveDefault}
                    onChange={(e) => setSaveDefault(e.target.checked)}
                    className="rounded border-white/20 accent-emerald-500"
                  />
                  Also update my default cached CV for <span className="font-mono">{active.role_slug}</span>
                </label>
                <div className="flex justify-end gap-2">
                  <button onClick={() => setShowRegen(false)} className="text-xs text-zinc-400 px-3 py-1.5">
                    Cancel
                  </button>
                  <button
                    disabled={regenerating}
                    onClick={handleRegenerate}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-white"
                  >
                    {regenerating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                    {regenerating ? "Compiling..." : "Generate Fresh PDF"}
                  </button>
                </div>
              </div>
            )}

            {/* Free Keyword Coverage Gap */}
            {(matchedKws.length > 0 || missingKws.length > 0) && (
              <div className="space-y-2">
                <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  ATS Keyword Coverage · {active.keyword_coverage?.summary_badge}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {matchedKws.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300"
                    >
                      ✓ {kw}
                    </span>
                  ))}
                  {missingKws.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-300"
                    >
                      ! {kw}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Ready Pack: Email / Subject / Form URL / Cover Letter */}
            <div className="space-y-2.5 text-xs">
              {active.hr_email && (
                <CopyRow
                  label="HR Email"
                  value={active.hr_email}
                  copied={copiedKey === "email"}
                  onCopy={() => copyText("email", active.hr_email)}
                />
              )}
              <CopyRow
                label="Email Subject"
                value={active.email_subject}
                copied={copiedKey === "subject"}
                onCopy={() => copyText("subject", active.email_subject)}
              />
              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] text-zinc-400">Draft Email / Cover Letter</span>
                  <button
                    onClick={() => copyText("body", active.cover_letter)}
                    className="inline-flex items-center gap-1 text-[11px] text-emerald-400 hover:text-emerald-300"
                  >
                    {copiedKey === "body" ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                    {copiedKey === "body" ? "Copied" : "Copy"}
                  </button>
                </div>
                <pre className="whitespace-pre-wrap rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 font-sans text-xs text-zinc-300 max-h-40 overflow-y-auto">
                  {active.cover_letter}
                </pre>
              </div>
            </div>

            {/* Phase 3 Application Preparers (Zero Auto-Send / Zero Auto-Submit) */}
            <div className="space-y-2.5 border-t border-white/[0.07] pt-3">
              <p className="text-[10px] font-medium uppercase tracking-wider text-zinc-500">
                Stage 2 Preparers (Human Final Click Required)
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {active.hr_email && (
                  <button
                    disabled={draftBusy}
                    onClick={handleCreateGmailDraft}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 px-3 py-2 text-xs font-medium text-emerald-200 transition-colors"
                  >
                    {draftBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Mail className="h-3.5 w-3.5" />}
                    {active.gmail_draft_id ? "Refresh Gmail Draft" : "Create Gmail Draft"}
                  </button>
                )}

                {active.gmail_draft_id && (
                  <a
                    href="https://mail.google.com/mail/u/0/#drafts"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-xl border border-emerald-500/30 px-3 py-2 text-xs text-emerald-300 hover:bg-emerald-500/10"
                  >
                    Open Gmail Drafts <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                )}

                {(active.google_form_url || active.apply_method === "google_form") && (
                  <button
                    disabled={formBusy}
                    onClick={handleLaunchGoogleForm}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/35 px-3 py-2 text-xs font-medium text-violet-200 transition-colors"
                  >
                    {formBusy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <FileSpreadsheet className="h-3.5 w-3.5" />
                    )}
                    {formBusy ? "Opening Browser..." : "Pre-Fill Google Form"}
                  </button>
                )}

                <a
                  href={`/api/applications/${active.id}/ready-pack.zip`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] hover:bg-white/[0.08] px-3 py-2 text-xs text-zinc-200"
                >
                  <Download className="h-3.5 w-3.5" /> Ready Pack (.zip)
                </a>

                <button
                  onClick={handleOpenFolder}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] px-3 py-2 text-xs text-zinc-300 hover:bg-white/[0.06]"
                >
                  <FolderOpen className="h-3.5 w-3.5" /> Open Folder
                </button>
              </div>

              {/* Google Form Pre-Fill Report */}
              {formReport && (
                <div className="rounded-xl border border-violet-500/25 bg-violet-500/[0.06] p-3 space-y-2 text-xs">
                  <p className="font-medium text-violet-200">{formReport.message}</p>
                  {formReport.filled_fields.length > 0 && (
                    <p className="text-[11px] text-emerald-300">
                      Auto-filled: {formReport.filled_fields.map((f) => f.question).join(", ")}
                    </p>
                  )}
                  {formReport.flagged_unknown_fields.length > 0 && (
                    <div className="space-y-0.5 text-[11px] text-amber-200">
                      <p className="font-medium flex items-center gap-1">
                        <AlertTriangle className="h-3 w-3" /> Needs your input in the open browser:
                      </p>
                      <ul className="list-disc pl-4 space-y-0.5">
                        {formReport.flagged_unknown_fields.map((q, i) => (
                          <li key={i}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {formReport.manual_action_required.length > 0 && (
                    <div className="space-y-0.5 text-[11px] text-sky-200 font-mono">
                      {formReport.manual_action_required.map((m, i) => (
                        <p key={i}>• {m}</p>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Final Stage 2 Actions */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.07] pt-3">
              <div className="flex items-center gap-2">
                {(active.google_form_url || active.apply_url) && (
                  <a
                    href={active.google_form_url || active.apply_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.1] bg-white/[0.04] px-3 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.08]"
                  >
                    Open Apply Link <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                )}
                <a
                  href={`/api/applications/${active.id}/pdf?v=${pdfNonce}`}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-xl border border-white/[0.1] px-3 py-2 text-xs text-zinc-300 hover:bg-white/[0.05]"
                >
                  Open PDF Tab
                </a>
              </div>

              <button
                onClick={() => handleMarkStatus(active.status === "APPLIED" ? "PREPARED" : "APPLIED")}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {active.status === "APPLIED" ? "Applied ✓" : "Mark as Applied"}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Right Pane: Live Embedded ATS PDF Viewer */}
      <div className="xl:col-span-7 glass-panel rounded-2xl overflow-hidden flex flex-col min-h-[70vh]">
        <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-2.5">
          <span className="font-mono text-xs text-zinc-300">
            Live ATS PDF Preview · {active?.company}
          </span>
          <span className="font-mono text-[11px] text-emerald-400">1–2 Page ATS Verified</span>
        </div>
        {active ? (
          <iframe
            key={`${active.id}-${pdfNonce}`}
            src={`/api/applications/${active.id}/pdf?v=${pdfNonce}#view=FitH`}
            title="Tailored ATS CV PDF"
            className="w-full flex-1 bg-zinc-950"
          />
        ) : null}
      </div>
    </div>
  );
}

function CopyRow({
  label,
  value,
  copied,
  onCopy,
}: {
  label: string;
  value: string;
  copied: boolean;
  onCopy: () => void;
}) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.02] px-3 py-2">
      <div className="min-w-0">
        <span className="text-[10px] uppercase tracking-wider text-zinc-500 block">{label}</span>
        <span className="font-mono text-xs text-zinc-200 truncate block">{value}</span>
      </div>
      <button onClick={onCopy} className="shrink-0 rounded-lg p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-emerald-300">
        {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
      </button>
    </div>
  );
}
