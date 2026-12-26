import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, FileText, Image as ImageIcon, Link2, Loader2, Sparkles, Upload } from "lucide-react";
import { api } from "../api";
import type { DashboardCounts, ParsedCircular } from "../types";

interface Props {
  onCommitted: (counts: DashboardCounts, greenlitAppId?: number, costSaved?: boolean) => void;
  notify: (msg: string, tone?: "ok" | "err") => void;
}

export function QuickAddView({ onCommitted, notify }: Props) {
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [parsing, setParsing] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [draft, setDraft] = useState<ParsedCircular | null>(null);

  // Support Ctrl+V pasting of screenshots straight from Facebook/LinkedIn
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of items) {
        if (item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            setFile(blob);
            setPreviewUrl(URL.createObjectURL(blob));
            notify("Pasted circular screenshot from clipboard");
          }
          break;
        }
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, []);

  const handleFilePick = (picked: File | null) => {
    setFile(picked);
    if (picked && picked.type.startsWith("image/")) {
      setPreviewUrl(URL.createObjectURL(picked));
    } else {
      setPreviewUrl("");
    }
  };

  const handleExtract = async () => {
    if (!file && !url.trim() && !text.trim()) {
      notify("Drop an image/PDF, enter a URL, or paste circular text first.", "err");
      return;
    }
    setParsing(true);
    try {
      const fd = new FormData();
      if (url.trim()) fd.append("url", url.trim());
      if (text.trim()) fd.append("text", text.trim());
      if (file) fd.append("file", file);
      const res = await api.parseCircular(fd);
      setDraft(res.parsed);
      notify("Extracted circular — quick-verify the fields below.");
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setParsing(false);
    }
  };

  const handleCommit = async (greenlightNow: boolean) => {
    if (!draft) return;
    setCommitting(true);
    try {
      const res = await api.commitCircular({ ...draft, greenlight_now: greenlightNow });
      setDraft(null);
      setUrl("");
      setText("");
      setFile(null);
      setPreviewUrl("");
      onCommitted(res.counts, res.prepared?.application.id, res.prepared?.llm_cost_saved);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setCommitting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      {/* Left: Multimodal Intake Canvas */}
      <div className="glass-panel rounded-2xl p-6 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-zinc-100">Quick Add Job Circular</h2>
          <p className="mt-1 text-xs text-zinc-400">
            Drop or <span className="font-mono text-zinc-300">Ctrl+V</span> paste a circular screenshot, upload a PDF,
            paste a job URL, or paste raw text. Gemini extracts the details into a Quick-Verify card.
          </p>
        </div>

        {/* Dropzone */}
        <label className="group flex flex-col items-center justify-center rounded-2xl border border-dashed border-white/[0.14] bg-white/[0.02] p-6 text-center cursor-pointer hover:border-emerald-500/50 hover:bg-emerald-500/[0.03] transition-all">
          <input
            type="file"
            accept="image/*,.pdf"
            className="hidden"
            onChange={(e) => handleFilePick(e.target.files?.[0] || null)}
          />
          {previewUrl ? (
            <img src={previewUrl} alt="Circular preview" className="max-h-44 rounded-xl border border-white/10 object-contain" />
          ) : file ? (
            <div className="flex items-center gap-2 text-emerald-300 text-xs font-mono">
              <FileText className="h-4 w-4" /> {file.name}
            </div>
          ) : (
            <>
              <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-xl bg-white/[0.04] text-zinc-400 group-hover:text-emerald-400">
                <Upload className="h-5 w-5" />
              </div>
              <p className="text-xs font-medium text-zinc-200">Click to upload or Ctrl+V paste image / PDF</p>
              <p className="mt-0.5 text-[11px] text-zinc-500">PNG, JPG, WEBP screenshots or PDF circulars</p>
            </>
          )}
        </label>
        {file && (
          <button onClick={() => handleFilePick(null)} className="text-[11px] text-zinc-500 hover:text-zinc-300">
            Remove attached file
          </button>
        )}

        {/* Website URL */}
        <div className="space-y-1.5">
          <label className="flex items-center gap-1.5 text-xs font-medium text-zinc-300">
            <Link2 className="h-3.5 w-3.5 text-zinc-500" /> Job Circular URL
          </label>
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://jobs.bdjobs.com/... or company career page URL"
            className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3.5 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500/50 focus:outline-none"
          />
        </div>

        {/* Raw Circular Text */}
        <div className="space-y-1.5">
          <label className="flex items-center gap-1.5 text-xs font-medium text-zinc-300">
            <ImageIcon className="h-3.5 w-3.5 text-zinc-500" /> Or Paste Circular Text / Notes
          </label>
          <textarea
            rows={5}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Paste LinkedIn post, Facebook tech group circular, HR email instructions, or requirements..."
            className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3.5 py-2.5 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500/50 focus:outline-none"
          />
        </div>

        <button
          disabled={parsing}
          onClick={handleExtract}
          className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2.5 text-xs font-semibold text-white shadow-lg shadow-emerald-950/50 transition-all disabled:opacity-50"
        >
          {parsing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
          {parsing ? "Extracting Circular Details..." : "Extract & Quick-Verify"}
        </button>
      </div>

      {/* Right: Editable Quick-Verify Card */}
      <div className="glass-panel rounded-2xl p-6">
        {!draft ? (
          <div className="flex h-full flex-col items-center justify-center py-16 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white/[0.03] border border-white/[0.07] text-zinc-500">
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <p className="text-sm font-medium text-zinc-300">Quick-Verify Card</p>
            <p className="mt-1 max-w-xs text-xs text-zinc-500">
              Extracted Company, Role, HR Email, Subject Line, and Form Link will appear here so you can double-check
              OCR accuracy before greenlighting.
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-emerald-300">Quick-Verify Extracted Fields</h3>
              <span className="font-mono text-[11px] text-zinc-400">Match {Math.round(draft.match_score)}%</span>
            </div>

            {draft.confidence_warnings.length > 0 && (
              <div className="space-y-1 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                {draft.confidence_warnings.map((w, i) => (
                  <p key={i} className="flex items-start gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                    <span>{w}</span>
                  </p>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <FieldInput label="Company" value={draft.company} onChange={(v) => setDraft({ ...draft, company: v })} />
              <FieldInput label="Job Title" value={draft.title} onChange={(v) => setDraft({ ...draft, title: v })} />
              <FieldInput label="Location" value={draft.location} onChange={(v) => setDraft({ ...draft, location: v })} />
              <FieldInput
                label="Deadline (YYYY-MM-DD)"
                value={draft.deadline || ""}
                onChange={(v) => setDraft({ ...draft, deadline: v || null })}
              />

              <div className="space-y-1">
                <label className="text-[11px] text-zinc-400">Priority Tier</label>
                <select
                  value={draft.matched_tier}
                  onChange={(e) => setDraft({ ...draft, matched_tier: e.target.value as "high" | "mid" | "low" })}
                  className="w-full rounded-xl bg-[#0b1017] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100"
                >
                  <option value="high">Tier 1 — High</option>
                  <option value="mid">Tier 2 — Mid</option>
                  <option value="low">Tier 3 — Low</option>
                </select>
              </div>

              <div className="space-y-1">
                <label className="text-[11px] text-zinc-400">Apply Method</label>
                <select
                  value={draft.apply_method}
                  onChange={(e) =>
                    setDraft({ ...draft, apply_method: e.target.value as "email" | "google_form" | "portal" })
                  }
                  className="w-full rounded-xl bg-[#0b1017] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100"
                >
                  <option value="email">Email</option>
                  <option value="google_form">Google Form</option>
                  <option value="portal">Portal / ATS</option>
                </select>
              </div>

              <FieldInput
                label="HR Email (Verify Carefully!)"
                value={draft.hr_email}
                mono
                onChange={(v) => setDraft({ ...draft, hr_email: v })}
              />
              <FieldInput
                label="Required Subject Line"
                value={draft.required_subject}
                mono
                onChange={(v) => setDraft({ ...draft, required_subject: v })}
              />
            </div>

            <FieldInput
              label="Google Form / Apply URL"
              value={draft.google_form_url || draft.apply_url}
              mono
              onChange={(v) =>
                setDraft({
                  ...draft,
                  google_form_url: draft.apply_method === "google_form" ? v : draft.google_form_url,
                  apply_url: v,
                })
              }
            />

            <FieldInput
              label="Role CV Cache Slug (e.g. sqa_engineer, data_analyst)"
              value={draft.matched_role_slug}
              mono
              onChange={(v) => setDraft({ ...draft, matched_role_slug: v })}
            />

            <div className="flex flex-wrap items-center justify-end gap-2 pt-2 border-t border-white/[0.07]">
              <button
                disabled={committing}
                onClick={() => handleCommit(false)}
                className="rounded-xl border border-white/[0.1] px-4 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.05]"
              >
                Save to Queue
              </button>
              <button
                disabled={committing}
                onClick={() => handleCommit(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white"
              >
                {committing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                Greenlight & Prepare CV Now
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function FieldInput({
  label,
  value,
  onChange,
  mono = false,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  mono?: boolean;
}) {
  return (
    <div className="space-y-1">
      <label className="text-[11px] text-zinc-400">{label}</label>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100 focus:border-emerald-500/50 focus:outline-none ${
          mono ? "font-mono" : ""
        }`}
      />
    </div>
  );
}
