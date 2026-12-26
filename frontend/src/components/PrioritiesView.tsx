import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Mail, Plus, Save, ShieldCheck, Sparkles, X } from "lucide-react";
import { api } from "../api";
import type { GmailStatus, PrioritiesData, ProfileData, SkillsData } from "../types";

export function PrioritiesView({ notify }: { notify: (msg: string, tone?: "ok" | "err") => void }) {
  const [priorities, setPriorities] = useState<PrioritiesData | null>(null);
  const [skills, setSkills] = useState<SkillsData | null>(null);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [gmail, setGmail] = useState<GmailStatus | null>(null);
  const [connectingGmail, setConnectingGmail] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [newSeedTitle, setNewSeedTitle] = useState<Record<"high" | "mid" | "low", string>>({
    high: "",
    mid: "",
    low: "",
  });
  const [expandingTier, setExpandingTier] = useState<string>("");
  const [newSkill, setNewSkill] = useState("");
  const [newBlocked, setNewBlocked] = useState("");

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const [p, s, prof, gm] = await Promise.all([
          api.getPriorities(),
          api.getSkills(),
          api.getProfile(),
          api.gmailStatus(),
        ]);
        setPriorities(p);
        setSkills(s);
        setProfile(prof);
        setGmail(gm);
      } catch (e) {
        notify((e as Error).message, "err");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  const handleExpandAndAdd = async (tierKey: "high" | "mid" | "low") => {
    if (!priorities) return;
    const title = newSeedTitle[tierKey].trim();
    if (!title) return;
    setExpandingTier(tierKey);
    try {
      const expanded = await api.expandRole(title);
      const updated: PrioritiesData = {
        ...priorities,
        tiers: {
          ...priorities.tiers,
          [tierKey]: {
            ...priorities.tiers[tierKey],
            roles: [...priorities.tiers[tierKey].roles, expanded],
          },
        },
      };
      setPriorities(updated);
      setNewSeedTitle({ ...newSeedTitle, [tierKey]: "" });
      await api.savePriorities(updated);
      notify(`Auto-expanded "${title}" into ${expanded.expanded_aliases.length} related titles & saved!`);
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setExpandingTier("");
    }
  };

  const removeRole = (tierKey: "high" | "mid" | "low", idx: number) => {
    if (!priorities) return;
    const roles = priorities.tiers[tierKey].roles.filter((_, i) => i !== idx);
    setPriorities({
      ...priorities,
      tiers: { ...priorities.tiers, [tierKey]: { ...priorities.tiers[tierKey], roles } },
    });
  };

  const removeAlias = (tierKey: "high" | "mid" | "low", roleIdx: number, alias: string) => {
    if (!priorities) return;
    const roles = priorities.tiers[tierKey].roles.map((r, i) =>
      i === roleIdx ? { ...r, expanded_aliases: r.expanded_aliases.filter((a) => a !== alias) } : r
    );
    setPriorities({
      ...priorities,
      tiers: { ...priorities.tiers, [tierKey]: { ...priorities.tiers[tierKey], roles } },
    });
  };

  const saveAll = async () => {
    if (!priorities || !skills) return;
    setSaving(true);
    try {
      const jobs: Array<Promise<unknown>> = [api.savePriorities(priorities), api.saveSkills(skills)];
      if (profile) jobs.push(api.saveProfile(profile));
      await Promise.all(jobs);
      notify("Saved Priorities, Deal-Breakers, Skill Whitelist, and Form Profile");
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setSaving(false);
    }
  };

  const handleConnectGmail = async () => {
    setConnectingGmail(true);
    try {
      const status = await api.connectGmail();
      setGmail(status);
      notify(status.connected ? `Connected Gmail (${status.account_email})!` : "Gmail authorization incomplete.");
    } catch (e) {
      notify((e as Error).message, "err");
    } finally {
      setConnectingGmail(false);
    }
  };

  if (loading || !priorities || !skills) {
    return (
      <div className="flex items-center justify-center py-20 text-zinc-500">
        <Loader2 className="h-5 w-5 animate-spin mr-2 text-emerald-400" /> Loading Settings...
      </div>
    );
  }

  const tierMeta: Array<{ key: "high" | "mid" | "low"; accent: string }> = [
    { key: "high", accent: "text-emerald-300 border-emerald-500/25" },
    { key: "mid", accent: "text-sky-300 border-sky-500/25" },
    { key: "low", accent: "text-zinc-300 border-white/15" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-zinc-100">3-Tier Priorities, Auto-Expansion & Guardrails</h2>
          <p className="text-xs text-zinc-400">
            Add any seed job title to a tier — the agent automatically broadens it to related titles and excludes
            Bangladesh non-tech false positives.
          </p>
        </div>
        <button
          disabled={saving}
          onClick={saveAll}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white"
        >
          {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
          Save All Changes
        </button>
      </div>

      {/* 3 Tiers */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {tierMeta.map(({ key, accent }) => {
          const tier = priorities.tiers[key];
          return (
            <div key={key} className="glass-panel rounded-2xl p-5 space-y-4">
              <div className={`border-b pb-3 ${accent}`}>
                <h3 className="text-sm font-semibold">{tier.label}</h3>
              </div>

              <div className="space-y-3">
                {tier.roles.map((role, rIdx) => (
                  <div key={`${role.slug}-${rIdx}`} className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-xs font-semibold text-zinc-100">{role.seed_title}</p>
                        <p className="font-mono text-[10px] text-zinc-500">cache: {role.slug}</p>
                      </div>
                      <button
                        onClick={() => removeRole(key, rIdx)}
                        className="text-zinc-500 hover:text-red-400 p-0.5"
                        title="Remove role"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {role.expanded_aliases.map((alias) => (
                        <span
                          key={alias}
                          className="inline-flex items-center gap-1 rounded-md bg-white/[0.05] px-2 py-0.5 text-[10px] text-zinc-300"
                        >
                          {alias}
                          <button
                            onClick={() => removeAlias(key, rIdx, alias)}
                            className="text-zinc-500 hover:text-zinc-100"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                    {role.exclude_keywords.length > 0 && (
                      <p className="text-[10px] text-amber-300/75 font-mono">
                        Excludes: {role.exclude_keywords.join(", ")}
                      </p>
                    )}
                  </div>
                ))}
              </div>

              {/* Add + Auto-Expand Input */}
              <div className="flex gap-1.5 pt-1">
                <input
                  value={newSeedTitle[key]}
                  onChange={(e) => setNewSeedTitle({ ...newSeedTitle, [key]: e.target.value })}
                  onKeyDown={(e) => e.key === "Enter" && handleExpandAndAdd(key)}
                  placeholder="Add seed job title..."
                  className="flex-1 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
                />
                <button
                  disabled={expandingTier === key}
                  onClick={() => handleExpandAndAdd(key)}
                  className="inline-flex items-center gap-1 rounded-xl border border-emerald-500/30 bg-emerald-500/10 hover:bg-emerald-500/20 px-2.5 py-1.5 text-[11px] font-medium text-emerald-300"
                >
                  {expandingTier === key ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                  Expand
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {/* Deal-Breakers + Approved Skill Whitelist */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <h3 className="text-sm font-semibold text-zinc-100">Deal-Breaker Guardrails</h3>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="space-y-1">
              <label className="text-zinc-400">Max Required Experience (Years)</label>
              <input
                type="number"
                min={0}
                max={15}
                value={priorities.deal_breakers.max_experience_years}
                onChange={(e) =>
                  setPriorities({
                    ...priorities,
                    deal_breakers: { ...priorities.deal_breakers, max_experience_years: Number(e.target.value) || 0 },
                  })
                }
                className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 font-mono text-zinc-100"
              />
            </div>
            <label className="flex items-center gap-2 pt-5 text-zinc-300 cursor-pointer">
              <input
                type="checkbox"
                checked={priorities.deal_breakers.exclude_unpaid}
                onChange={(e) =>
                  setPriorities({
                    ...priorities,
                    deal_breakers: { ...priorities.deal_breakers, exclude_unpaid: e.target.checked },
                  })
                }
                className="accent-emerald-500"
              />
              Flag unpaid internships/roles
            </label>
          </div>

          <div className="space-y-2">
            <label className="text-xs text-zinc-400">Company Blocklist</label>
            <div className="flex gap-2">
              <input
                value={newBlocked}
                onChange={(e) => setNewBlocked(e.target.value)}
                placeholder="Company name to exclude..."
                className="flex-1 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-xs text-zinc-100"
              />
              <button
                onClick={() => {
                  if (!newBlocked.trim()) return;
                  setPriorities({
                    ...priorities,
                    deal_breakers: {
                      ...priorities.deal_breakers,
                      company_blocklist: [...priorities.deal_breakers.company_blocklist, newBlocked.trim()],
                    },
                  });
                  setNewBlocked("");
                }}
                className="rounded-xl border border-white/10 px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.06]"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {priorities.deal_breakers.company_blocklist.map((c) => (
                <span
                  key={c}
                  className="inline-flex items-center gap-1 rounded-md border border-red-500/25 bg-red-500/10 px-2 py-0.5 text-[11px] text-red-300"
                >
                  {c}
                  <button
                    onClick={() =>
                      setPriorities({
                        ...priorities,
                        deal_breakers: {
                          ...priorities.deal_breakers,
                          company_blocklist: priorities.deal_breakers.company_blocklist.filter((x) => x !== c),
                        },
                      })
                    }
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-zinc-100">Approved Skill Whitelist (Anti-Hallucination)</h3>
            <p className="text-[11px] text-zinc-400">
              AI tailoring is strictly limited to skills listed below. Any invented skill is rejected in code.
            </p>
          </div>
          <div className="flex gap-2">
            <input
              value={newSkill}
              onChange={(e) => setNewSkill(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && newSkill.trim()) {
                  setSkills({ ...skills, approved_skills: [...skills.approved_skills, newSkill.trim()] });
                  setNewSkill("");
                }
              }}
              placeholder="Add verified skill (e.g. Docker, Cypress)..."
              className="flex-1 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-xs text-zinc-100"
            />
            <button
              onClick={() => {
                if (!newSkill.trim()) return;
                setSkills({ ...skills, approved_skills: [...skills.approved_skills, newSkill.trim()] });
                setNewSkill("");
              }}
              className="rounded-xl border border-white/10 px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/[0.06]"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto pt-1">
            {skills.approved_skills.map((sk) => (
              <span
                key={sk}
                className="inline-flex items-center gap-1 rounded-md border border-white/[0.08] bg-white/[0.03] px-2 py-0.5 font-mono text-[11px] text-zinc-200"
              >
                {sk}
                <button
                  onClick={() =>
                    setSkills({ ...skills, approved_skills: skills.approved_skills.filter((x) => x !== sk) })
                  }
                  className="text-zinc-500 hover:text-red-300"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        </div>
      </div>
      {/* Gmail OAuth (Draft-Only) + Google Form Auto-Fill Profile */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100 inline-flex items-center gap-2">
              <Mail className="h-4 w-4 text-emerald-400" /> Official Gmail API (Draft-Only)
            </h3>
            {gmail?.connected ? (
              <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] text-emerald-300">
                <CheckCircle2 className="h-3 w-3" /> {gmail.account_email || "Connected"}
              </span>
            ) : (
              <span className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono text-[10px] text-amber-300">
                Not Connected
              </span>
            )}
          </div>
          <p className="text-xs text-zinc-400">
            Requests <span className="font-mono text-zinc-200">gmail.compose</span> &amp;{" "}
            <span className="font-mono text-zinc-200">gmail.readonly</span> only —{" "}
            <span className="text-emerald-300">never gmail.send</span>. Place your Google Cloud Desktop OAuth{" "}
            <span className="font-mono text-zinc-200">credentials.json</span> in{" "}
            <span className="font-mono text-zinc-300">the project root folder</span>, then click Connect.
          </p>
          <div className="flex items-center justify-between pt-1">
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-zinc-400">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              credentials.json: {gmail?.credentials_file_present ? "Found" : "Missing"}
            </span>
            <button
              disabled={connectingGmail}
              onClick={handleConnectGmail}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/35 bg-emerald-500/15 hover:bg-emerald-500/25 px-3.5 py-1.5 text-xs font-medium text-emerald-200"
            >
              {connectingGmail ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Mail className="h-3.5 w-3.5" />}
              {gmail?.connected ? "Reconnect Gmail" : "Connect Gmail"}
            </button>
          </div>
        </div>

        {profile && (
          <div className="glass-panel rounded-2xl p-5 space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-zinc-100">Google Form Auto-Fill Answers</h3>
              <p className="text-[11px] text-zinc-400">
                Saved to <span className="font-mono">config/profile.yaml</span>. Blank fields are flagged instead of
                guessed.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="space-y-1">
                <label className="text-zinc-400">Notice Period</label>
                <input
                  value={profile.current_status.notice_period || ""}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      current_status: { ...profile.current_status, notice_period: e.target.value },
                    })
                  }
                  placeholder="e.g. Immediate / 30 days"
                  className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-zinc-100"
                />
              </div>
              <div className="space-y-1">
                <label className="text-zinc-400">Expected Salary (BDT)</label>
                <input
                  value={profile.current_status.expected_salary_bdt || ""}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      current_status: { ...profile.current_status, expected_salary_bdt: e.target.value },
                    })
                  }
                  placeholder="e.g. 50,000 - 65,000 BDT"
                  className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-zinc-100"
                />
              </div>
              <div className="space-y-1">
                <label className="text-zinc-400">Current Salary (BDT)</label>
                <input
                  value={profile.current_status.current_salary_bdt || ""}
                  onChange={(e) =>
                    setProfile({
                      ...profile,
                      current_status: { ...profile.current_status, current_salary_bdt: e.target.value },
                    })
                  }
                  placeholder="Optional"
                  className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 text-zinc-100"
                />
              </div>
              <div className="space-y-1">
                <label className="text-zinc-400">Portfolio URL</label>
                <input
                  value={profile.links.portfolio || ""}
                  onChange={(e) =>
                    setProfile({ ...profile, links: { ...profile.links, portfolio: e.target.value } })
                  }
                  placeholder="https://..."
                  className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-1.5 font-mono text-zinc-100"
                />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
