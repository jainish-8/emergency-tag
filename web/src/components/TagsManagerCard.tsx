import {
  Download,
  ExternalLink,
  Pause,
  Play,
  Plus,
  QrCode,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import { api, ApiError, apiUrl, type TagResponse } from "../api/client";
import { TAG_TYPES } from "../constants/medical";

interface TagsManagerCardProps {
  profileId: string;
  tags: TagResponse[];
  selectedTagId?: string | null;
  onSelectTag?: (tag: TagResponse) => void;
  onTagsChange: (updater: (prev: TagResponse[]) => TagResponse[]) => void;
  onError: (msg: string | null) => void;
  onNotice: (msg: string | null) => void;
}

function formatCooldown(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  if (seconds % 60 === 0) return `${seconds / 60}m`;
  return `${seconds}s`;
}

export function TagsManagerCard({
  profileId,
  tags,
  selectedTagId,
  onSelectTag,
  onTagsChange,
  onError,
  onNotice,
}: TagsManagerCardProps) {
  const [label, setLabel] = useState("");
  const [tagType, setTagType] = useState<"helmet" | "phone" | "wallet" | "bag">("helmet");
  const [newCooldown, setNewCooldown] = useState(600);
  const [newDailyCap, setNewDailyCap] = useState(10);
  const [showCreateLimits, setShowCreateLimits] = useState(false);
  const [creating, setCreating] = useState(false);

  const [editingLimitsId, setEditingLimitsId] = useState<string | null>(null);
  const [draftLabel, setDraftLabel] = useState("");
  const [draftCooldown, setDraftCooldown] = useState(600);
  const [draftDailyCap, setDraftDailyCap] = useState(10);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handleCreateTag(e: FormEvent) {
    e.preventDefault();
    onError(null);
    onNotice(null);
    setCreating(true);
    try {
      const created = await api.createTag({
        profile_id: profileId,
        label: label.trim(),
        tag_type: tagType,
        cooldown_seconds: newCooldown,
        daily_alert_cap: newDailyCap,
      });
      onTagsChange((prev) => [created, ...prev]);
      onSelectTag?.(created);
      setLabel("");
      setNoticeSafe("QR tag created! Preview & export stickers in the Sticker Studio.");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not create QR tag.");
    } finally {
      setCreating(false);
    }
  }

  function setNoticeSafe(msg: string) {
    onNotice(msg);
  }

  function openLimitsEditor(tag: TagResponse) {
    if (editingLimitsId === tag.id) {
      setEditingLimitsId(null);
      return;
    }
    setEditingLimitsId(tag.id);
    setDraftLabel(tag.label);
    setDraftCooldown(tag.cooldown_seconds);
    setDraftDailyCap(tag.daily_alert_cap);
  }

  async function handleSaveLimits(e: FormEvent, tagId: string) {
    e.preventDefault();
    onError(null);
    onNotice(null);
    setBusyId(tagId);
    try {
      const updated = await api.updateTag(tagId, {
        label: draftLabel.trim(),
        cooldown_seconds: draftCooldown,
        daily_alert_cap: draftDailyCap,
      });
      onTagsChange((prev) => prev.map((t) => (t.id === tagId ? updated : t)));
      if (selectedTagId === tagId) {
        onSelectTag?.(updated);
      }
      setEditingLimitsId(null);
      setNoticeSafe("Tag label & rate-limit settings updated.");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not update tag settings.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleTagAction(
    tagId: string,
    action: "pause" | "resume" | "revoke" | "regenerate"
  ) {
    onError(null);
    onNotice(null);
    setBusyId(tagId);
    try {
      const fn = {
        pause: api.pauseTag,
        resume: api.resumeTag,
        revoke: api.revokeTag,
        regenerate: api.regenerateTag,
      }[action];
      const updated = await fn(tagId);
      onTagsChange((prev) => prev.map((t) => (t.id === tagId ? updated : t)));
      if (selectedTagId === tagId) {
        onSelectTag?.(updated);
      }
      if (action === "regenerate") {
        setNoticeSafe("Tag regenerated — older printed QR stickers are now disabled.");
      } else if (action === "pause") {
        setNoticeSafe("Tag paused. Scans will show inactive until resumed.");
      } else if (action === "resume") {
        setNoticeSafe("Tag resumed and active.");
      } else if (action === "revoke") {
        setNoticeSafe("Tag permanently revoked.");
      }
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Tag update failed.");
    } finally {
      setBusyId(null);
    }
  }

  const activeCount = tags.filter((t) => t.status === "active").length;

  return (
    <section className="bento-card rounded-2xl p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-slate-200">
            <QrCode className="h-4 w-4 text-emerald-400" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-white">QR Tags &amp; Lifecycle</h2>
            <p className="text-xs text-slate-400">
              Create tags, tune cooldown/daily caps, and pause or revoke lost gear in one tap.
            </p>
          </div>
        </div>
        <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-semibold text-emerald-300 tabular-nums">
          {activeCount} Active
        </span>
      </div>

      {/* Create Tag Form */}
      <form
        onSubmit={handleCreateTag}
        className="mb-4 space-y-3 rounded-xl border border-white/[0.07] bg-[#0B0F17]/60 p-3.5"
      >
        <div className="flex flex-wrap items-end gap-2.5">
          <div className="min-w-[180px] flex-1">
            <label className="mb-1 block text-[11px] font-medium text-slate-400">
              Tag label
            </label>
            <input
              type="text"
              required
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Helmet Sticker / Wallet Card"
              className="w-full rounded-lg border border-white/10 bg-[#090D15] px-3 py-1.5 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-400">
              Preset type
            </label>
            <select
              value={tagType}
              onChange={(e) =>
                setTagType(e.target.value as "helmet" | "phone" | "wallet" | "bag")
              }
              className="rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white"
            >
              {TAG_TYPES.map((t) => (
                <option key={t.id} value={t.id} className="bg-[#0B0F17]">
                  {t.label}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            onClick={() => setShowCreateLimits((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-1.5 text-xs text-slate-300 hover:bg-white/[0.08]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Limits
          </button>
          <button
            type="submit"
            disabled={creating}
            className="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-red-500 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            {creating ? "Creating..." : "Create Tag"}
          </button>
        </div>

        {showCreateLimits && (
          <div className="grid gap-3 border-t border-white/[0.06] pt-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">
                Alert cooldown (seconds, 30–86400)
              </label>
              <input
                type="number"
                min={30}
                max={86400}
                value={newCooldown}
                onChange={(e) => setNewCooldown(Number(e.target.value) || 600)}
                className="w-full rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white tabular-nums"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">
                Daily alert cap (1–100 alerts / 24h)
              </label>
              <input
                type="number"
                min={1}
                max={100}
                value={newDailyCap}
                onChange={(e) => setNewDailyCap(Number(e.target.value) || 10)}
                className="w-full rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white tabular-nums"
              />
            </div>
          </div>
        )}
      </form>

      {/* Tag List */}
      <div className="space-y-3">
        {tags.length === 0 ? (
          <p className="rounded-xl border border-dashed border-white/12 bg-[#0B0F17]/40 p-5 text-center text-xs text-slate-400">
            No QR tags yet. Create a Helmet Sticker or Wallet Card above.
          </p>
        ) : (
          tags.map((tag) => {
            const tokenPath = tag.public_url ? new URL(tag.public_url).pathname : null;
            const isSelected = selectedTagId === tag.id;
            const isEditing = editingLimitsId === tag.id;
            const isBusy = busyId === tag.id;

            return (
              <div
                key={tag.id}
                className={`rounded-xl border p-4 transition ${
                  isSelected
                    ? "border-red-500/45 bg-[#12192A]"
                    : "border-white/[0.08] bg-[#0B0F17]/75 hover:border-white/[0.15]"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-white">{tag.label}</span>
                      <span className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[11px] text-slate-300">
                        {tag.tag_type} · v{tag.token_version}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                          tag.status === "active"
                            ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-300"
                            : tag.status === "paused"
                              ? "border-amber-500/35 bg-amber-500/15 text-amber-300"
                              : "border-red-500/35 bg-red-500/15 text-red-300"
                        }`}
                      >
                        {tag.status}
                      </span>
                    </div>

                    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      <span className="font-mono">
                        Cooldown: {formatCooldown(tag.cooldown_seconds)}
                      </span>
                      <span>·</span>
                      <span className="font-mono">Daily cap: {tag.daily_alert_cap}/day</span>
                    </div>

                    {tag.public_url && (
                      <p className="mt-1 font-mono text-[11px] text-slate-500">{tag.public_url}</p>
                    )}
                  </div>

                  {/* Action Buttons */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    {onSelectTag && (
                      <button
                        type="button"
                        onClick={() => onSelectTag(tag)}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                          isSelected
                            ? "border-red-500/40 bg-red-600/20 text-red-200"
                            : "border-white/12 bg-white/[0.05] text-slate-200 hover:bg-white/[0.1]"
                        }`}
                      >
                        <Sparkles className="h-3 w-3" />
                        {isSelected ? "In Studio" : "Sticker Studio"}
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => openLimitsEditor(tag)}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/[0.09]"
                    >
                      <SlidersHorizontal className="h-3 w-3" />
                      Settings
                    </button>

                    {tokenPath && (
                      <a
                        href={tokenPath}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/[0.09]"
                      >
                        <ExternalLink className="h-3 w-3" />
                        Scan URL
                      </a>
                    )}

                    {tag.status !== "revoked" && (
                      <a
                        href={apiUrl(`/api/tags/${tag.id}/sticker.pdf`)}
                        className="inline-flex items-center gap-1 rounded-lg border border-white/12 bg-white/[0.06] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-white/[0.12]"
                      >
                        <Download className="h-3 w-3" />
                        4-Up PDF
                      </a>
                    )}

                    {tag.status === "active" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "pause")}
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-500/35 bg-amber-500/12 px-2.5 py-1 text-[11px] font-semibold text-amber-300 hover:bg-amber-500/22 disabled:opacity-50"
                      >
                        <Pause className="h-3 w-3" />
                        Pause
                      </button>
                    )}

                    {tag.status === "paused" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "resume")}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/12 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/22 disabled:opacity-50"
                      >
                        <Play className="h-3 w-3" />
                        Resume
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleTagAction(tag.id, "regenerate")}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/[0.09] disabled:opacity-50"
                    >
                      <RefreshCw className="h-3 w-3" />
                      Regenerate
                    </button>

                    {tag.status !== "revoked" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "revoke")}
                        className="inline-flex items-center gap-1 rounded-lg border border-red-500/35 bg-red-500/12 px-2.5 py-1 text-[11px] font-semibold text-red-300 hover:bg-red-500/22 disabled:opacity-50"
                      >
                        <XCircle className="h-3 w-3" />
                        Revoke
                      </button>
                    )}
                  </div>
                </div>

                {/* Inline Cooldown & Daily Cap Editor (PATCH /api/tags/{id}) */}
                {isEditing && (
                  <form
                    onSubmit={(e) => handleSaveLimits(e, tag.id)}
                    className="mt-3 grid gap-3 border-t border-white/[0.07] pt-3 sm:grid-cols-4"
                  >
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-[11px] text-slate-400">Label</label>
                      <input
                        type="text"
                        required
                        value={draftLabel}
                        onChange={(e) => setDraftLabel(e.target.value)}
                        className="w-full rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        Cooldown (sec)
                      </label>
                      <input
                        type="number"
                        min={30}
                        max={86400}
                        value={draftCooldown}
                        onChange={(e) => setDraftCooldown(Number(e.target.value) || 600)}
                        className="w-full rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        Daily cap
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={100}
                        value={draftDailyCap}
                        onChange={(e) => setDraftDailyCap(Number(e.target.value) || 10)}
                        className="w-full rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-white tabular-nums"
                      />
                    </div>
                    <div className="flex items-center gap-2 sm:col-span-4">
                      <button
                        type="submit"
                        disabled={isBusy}
                        className="rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-slate-200 disabled:opacity-50"
                      >
                        Save Settings
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingLimitsId(null)}
                        className="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-slate-400 hover:text-white"
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
