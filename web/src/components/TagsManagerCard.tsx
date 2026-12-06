import {
  Download,
  ExternalLink,
  Pause,
  Play,
  Plus,
  QrCode,
  RefreshCw,
  SlidersHorizontal,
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
      onNotice("QR tag created");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not create QR tag.");
    } finally {
      setCreating(false);
    }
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
      onNotice("Tag settings saved");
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
        onNotice("Tag regenerated. Older printed stickers are now inactive");
      } else if (action === "pause") {
        onNotice("Tag paused");
      } else if (action === "resume") {
        onNotice("Tag resumed");
      } else if (action === "revoke") {
        onNotice("Tag revoked");
      }
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Tag update failed.");
    } finally {
      setBusyId(null);
    }
  }

  const activeCount = tags.filter((t) => t.status === "active").length;

  return (
    <section className="surface-card rounded-xl p-5 sm:p-6">
      <div className="flex items-center justify-between gap-4 border-b border-white/[0.08] pb-4">
        <div>
          <h2 className="text-base font-medium text-[#ededef]">Tags</h2>
          <p className="mt-0.5 text-xs text-[#a1a1aa]">
            Create stickers, adjust cooldowns, and pause or revoke lost gear
          </p>
        </div>
        <span className="font-mono text-xs text-[#a1a1aa] tabular-nums">{activeCount} active</span>
      </div>

      {/* Create Tag Form */}
      <form onSubmit={handleCreateTag} className="space-y-3 border-b border-white/[0.08] py-4">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[160px] flex-1">
            <label className="mb-1.5 block text-xs text-[#a1a1aa]">Label</label>
            <input
              type="text"
              required
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Helmet sticker"
              className="input-field h-9 w-full rounded-lg px-3 text-sm"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-[#a1a1aa]">Type</label>
            <select
              value={tagType}
              onChange={(e) =>
                setTagType(e.target.value as "helmet" | "phone" | "wallet" | "bag")
              }
              className="input-field h-9 rounded-lg px-2.5 text-xs"
            >
              {TAG_TYPES.map((t) => (
                <option key={t.id} value={t.id} className="bg-[#16171a]">
                  {t.label}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            onClick={() => setShowCreateLimits((v) => !v)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#1c1d21] px-3 text-xs text-[#a1a1aa] transition-colors duration-150 hover:text-[#ededef]"
          >
            <SlidersHorizontal className="h-4 w-4" strokeWidth={1.5} />
            <span>Limits</span>
          </button>
          <button
            type="submit"
            disabled={creating}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#ededef] px-3.5 text-xs font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:opacity-50"
          >
            <Plus className="h-4 w-4" strokeWidth={1.5} />
            <span>{creating ? "Creating..." : "Create"}</span>
          </button>
        </div>

        {showCreateLimits && (
          <div className="grid gap-3 pt-1 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-[#a1a1aa]">
                Cooldown (seconds, 30–86400)
              </label>
              <input
                type="number"
                min={30}
                max={86400}
                value={newCooldown}
                onChange={(e) => setNewCooldown(Number(e.target.value) || 600)}
                className="input-field h-8 w-full rounded-lg px-2.5 font-mono text-xs tabular-nums"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-[#a1a1aa]">
                Daily alert cap (1–100)
              </label>
              <input
                type="number"
                min={1}
                max={100}
                value={newDailyCap}
                onChange={(e) => setNewDailyCap(Number(e.target.value) || 10)}
                className="input-field h-8 w-full rounded-lg px-2.5 font-mono text-xs tabular-nums"
              />
            </div>
          </div>
        )}
      </form>

      {/* Tag List */}
      <div className="divide-y divide-white/[0.06]">
        {tags.length === 0 ? (
          <p className="py-6 text-center text-xs text-[#71717a]">
            No tags created yet. Create one above to generate printable stickers
          </p>
        ) : (
          tags.map((tag) => {
            const tokenPath = tag.public_url ? new URL(tag.public_url).pathname : null;
            const isSelected = selectedTagId === tag.id;
            const isEditing = editingLimitsId === tag.id;
            const isBusy = busyId === tag.id;
            const dotColor =
              tag.status === "active"
                ? "bg-[#4cc38a]"
                : tag.status === "paused"
                  ? "bg-[#f59e0b]"
                  : "bg-[#e5484d]";

            return (
              <div
                key={tag.id}
                className={`-mx-2 rounded-lg px-2 py-4 transition-colors duration-150 ${
                  isSelected ? "bg-[#1c1d21]" : ""
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="text-sm font-medium text-[#ededef]">{tag.label}</span>
                      <span className="font-mono text-xs text-[#71717a]">
                        {tag.tag_type} · v{tag.token_version}
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-xs text-[#a1a1aa]">
                        <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} />
                        <span className="capitalize">{tag.status}</span>
                      </span>
                    </div>

                    <p className="mt-1 font-mono text-xs text-[#71717a] tabular-nums">
                      Cooldown {formatCooldown(tag.cooldown_seconds)} · Cap {tag.daily_alert_cap}
                      /day
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {onSelectTag && (
                      <button
                        type="button"
                        onClick={() => onSelectTag(tag)}
                        className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs transition-colors duration-150 ${
                          isSelected
                            ? "border-white/25 bg-[#23252a] font-medium text-[#ededef]"
                            : "border-white/[0.08] text-[#a1a1aa] hover:border-white/[0.16] hover:text-[#ededef]"
                        }`}
                      >
                        <QrCode className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>{isSelected ? "Selected" : "Sticker"}</span>
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => openLimitsEditor(tag)}
                      className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" strokeWidth={1.5} />
                      <span>Limits</span>
                    </button>

                    {tokenPath && (
                      <a
                        href={tokenPath}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
                      >
                        <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>Open</span>
                      </a>
                    )}

                    {tag.status !== "revoked" && (
                      <a
                        href={apiUrl(`/api/tags/${tag.id}/sticker.pdf`)}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef]"
                      >
                        <Download className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>PDF</span>
                      </a>
                    )}

                    {tag.status === "active" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "pause")}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#fcd34d] transition-colors duration-150 hover:border-[#f59e0b]/40 disabled:opacity-50"
                      >
                        <Pause className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>Pause</span>
                      </button>
                    )}

                    {tag.status === "paused" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "resume")}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#86efac] transition-colors duration-150 hover:border-[#4cc38a]/40 disabled:opacity-50"
                      >
                        <Play className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>Resume</span>
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleTagAction(tag.id, "regenerate")}
                      className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef] disabled:opacity-50"
                    >
                      <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.5} />
                      <span>Regenerate</span>
                    </button>

                    {tag.status !== "revoked" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleTagAction(tag.id, "revoke")}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#fca5a5] transition-colors duration-150 hover:border-[#e5484d]/40 disabled:opacity-50"
                      >
                        <XCircle className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>Revoke</span>
                      </button>
                    )}
                  </div>
                </div>

                {isEditing && (
                  <form
                    onSubmit={(e) => handleSaveLimits(e, tag.id)}
                    className="mt-3 grid gap-3 border-t border-white/[0.06] pt-3 sm:grid-cols-4"
                  >
                    <div className="sm:col-span-2">
                      <label className="mb-1 block text-xs text-[#a1a1aa]">Label</label>
                      <input
                        type="text"
                        required
                        value={draftLabel}
                        onChange={(e) => setDraftLabel(e.target.value)}
                        className="input-field h-8 w-full rounded-lg px-2.5 text-xs"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs text-[#a1a1aa]">Cooldown (sec)</label>
                      <input
                        type="number"
                        min={30}
                        max={86400}
                        value={draftCooldown}
                        onChange={(e) => setDraftCooldown(Number(e.target.value) || 600)}
                        className="input-field h-8 w-full rounded-lg px-2.5 font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs text-[#a1a1aa]">Daily cap</label>
                      <input
                        type="number"
                        min={1}
                        max={100}
                        value={draftDailyCap}
                        onChange={(e) => setDraftDailyCap(Number(e.target.value) || 10)}
                        className="input-field h-8 w-full rounded-lg px-2.5 font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div className="flex items-center gap-2 sm:col-span-4">
                      <button
                        type="submit"
                        disabled={isBusy}
                        className="h-8 rounded-lg bg-[#ededef] px-3 text-xs font-medium text-[#111214] hover:bg-white disabled:opacity-50"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingLimitsId(null)}
                        className="h-8 rounded-lg px-2.5 text-xs text-[#a1a1aa] hover:text-[#ededef]"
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
