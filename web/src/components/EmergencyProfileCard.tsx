import {
  Check,
  ChevronDown,
  ChevronUp,
  Lock,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import {
  ALLERGY_OPTIONS,
  AGE_BANDS,
  BLOOD_GROUPS,
  CONDITION_OPTIONS,
  CRITICAL_FLAG_OPTIONS,
  resolveOptionLabel,
} from "../constants/medical";
import type { ProfilePreviewDraft } from "./LivePublicCardPreview";
import { PublicVisibilityToggle } from "./PublicVisibilityToggle";

interface TagChipInputProps {
  label: string;
  placeholder: string;
  values: string[];
  onChange: (next: string[]) => void;
  presets?: readonly { id: string; label: string }[];
  isPublic: boolean;
  onTogglePublic: () => void;
  toggleDisabled?: boolean;
}

function TagChipInput({
  label,
  placeholder,
  values,
  onChange,
  presets,
  isPublic,
  onTogglePublic,
  toggleDisabled,
}: TagChipInputProps) {
  const [inputValue, setInputValue] = useState("");

  function addItems(raw: string) {
    const candidates = raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (candidates.length === 0) return;

    const existingLower = new Set(values.map((v) => v.toLowerCase()));
    const next = [...values];
    for (const item of candidates) {
      if (!existingLower.has(item.toLowerCase())) {
        next.push(item);
        existingLower.add(item.toLowerCase());
      }
    }
    onChange(next);
    setInputValue("");
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addItems(inputValue);
    }
  }

  function togglePreset(presetId: string) {
    if (values.includes(presetId)) {
      onChange(values.filter((v) => v !== presetId));
    } else {
      onChange([...values, presetId]);
    }
  }

  const presetIds = new Set(presets?.map((p) => p.id) ?? []);
  const customOrActiveValues = presets
    ? values.filter((v) => !presetIds.has(v))
    : values;

  return (
    <div className="rounded-xl border border-white/[0.07] bg-[#0B0F17]/65 p-4">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wide text-slate-300">
          {label}
        </span>
        <PublicVisibilityToggle
          label={label}
          isPublic={isPublic}
          onToggle={onTogglePublic}
          disabled={toggleDisabled}
        />
      </div>

      {presets && (
        <div className="mb-2.5 flex flex-wrap gap-1.5">
          {presets.map((opt) => {
            const active = values.includes(opt.id);
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => togglePreset(opt.id)}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? "border-red-500/40 bg-red-500/15 text-red-200"
                    : "border-white/[0.08] bg-white/[0.03] text-slate-400 hover:border-white/20 hover:text-slate-200"
                }`}
              >
                {active && <Check className="h-3 w-3 text-red-400" />}
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {customOrActiveValues.length > 0 && (
        <div className="mb-2.5 flex flex-wrap gap-1.5">
          {customOrActiveValues.map((val) => (
            <span
              key={val}
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-xs font-medium text-sky-200"
            >
              <span>{presets ? resolveOptionLabel(val, presets) : val}</span>
              <button
                type="button"
                onClick={() => onChange(values.filter((v) => v !== val))}
                className="text-sky-300/70 transition hover:text-white"
                aria-label={`Remove ${val}`}
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

      <div className="flex gap-2">
        <input
          type="text"
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className="w-full rounded-lg border border-white/10 bg-[#090D15] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
        />
        <button
          type="button"
          onClick={() => addItems(inputValue)}
          disabled={!inputValue.trim()}
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-white/10 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-white/[0.1] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Plus className="h-3.5 w-3.5" />
          Add
        </button>
      </div>
    </div>
  );
}

interface EmergencyProfileCardProps {
  isNew: boolean;
  draft: ProfilePreviewDraft & { alertMode: "instant" | "owner_first" };
  onChangeDraft: (updater: (prev: ProfilePreviewDraft & { alertMode: "instant" | "owner_first" }) => ProfilePreviewDraft & { alertMode: "instant" | "owner_first" }) => void;
  onTogglePublicField: (fieldKey: string) => void;
  onSubmit: (e: FormEvent) => void;
  onDeleteProfile?: () => void;
  saving: boolean;
  togglingField: string | null;
  dirty: boolean;
  visibilityStatus: string | null;
}

export function EmergencyProfileCard({
  isNew,
  draft,
  onChangeDraft,
  onTogglePublicField,
  onSubmit,
  onDeleteProfile,
  saving,
  togglingField,
  dirty,
  visibilityStatus,
}: EmergencyProfileCardProps) {
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const isPublic = (key: string) => draft.publicFields.includes(key);

  function toggleCriticalFlag(flagId: string) {
    onChangeDraft((prev) => ({
      ...prev,
      criticalFlags: prev.criticalFlags.includes(flagId)
        ? prev.criticalFlags.filter((f) => f !== flagId)
        : [...prev.criticalFlags, flagId],
    }));
  }

  return (
    <form onSubmit={onSubmit} className="bento-card rounded-2xl p-5 sm:p-6">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-white">Emergency Medical Profile</h2>
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
              <Lock className="h-3 w-3" />
              AES-128 Encrypted
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Edit medical details and toggle what bystanders can read on scan.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {visibilityStatus && (
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300">
              <ShieldCheck className="h-3 w-3" />
              {visibilityStatus}
            </span>
          )}
          {!isNew && (
            <span
              className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                dirty
                  ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                  : "border-white/10 bg-white/[0.04] text-slate-400"
              }`}
            >
              {dirty ? "Unsaved edits" : "Synced"}
            </span>
          )}
        </div>
      </div>

      <div className="space-y-3.5">
        {/* Display Name + Blood Group */}
        <div className="grid gap-3.5 sm:grid-cols-2">
          <div className="rounded-xl border border-white/[0.07] bg-[#0B0F17]/65 p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <label
                htmlFor="profile-display-name"
                className="text-xs font-semibold uppercase tracking-wide text-slate-300"
              >
                Display Name
              </label>
              <PublicVisibilityToggle
                label="Display Name"
                isPublic={isPublic("display_name")}
                onToggle={() => onTogglePublicField("display_name")}
                disabled={togglingField === "display_name"}
              />
            </div>
            <input
              id="profile-display-name"
              type="text"
              required
              maxLength={80}
              value={draft.displayFirstName}
              onChange={(e) =>
                onChangeDraft((prev) => ({ ...prev, displayFirstName: e.target.value }))
              }
              placeholder="Rohan"
              className="w-full rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
          </div>

          <div className="rounded-xl border border-white/[0.07] bg-[#0B0F17]/65 p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <label
                htmlFor="profile-blood-group"
                className="text-xs font-semibold uppercase tracking-wide text-slate-300"
              >
                Blood Group
              </label>
              <PublicVisibilityToggle
                label="Blood Group"
                isPublic={isPublic("blood_group")}
                onToggle={() => onTogglePublicField("blood_group")}
                disabled={togglingField === "blood_group"}
              />
            </div>
            <select
              id="profile-blood-group"
              value={draft.bloodGroup}
              onChange={(e) =>
                onChangeDraft((prev) => ({ ...prev, bloodGroup: e.target.value }))
              }
              className="w-full rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-sm font-medium text-white focus:border-red-500/60 focus:outline-none"
            >
              {BLOOD_GROUPS.map((bg) => (
                <option key={bg} value={bg} className="bg-[#0B0F17] text-white">
                  {bg === "unknown" ? "Unknown / Not set" : bg}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Allergies */}
        <TagChipInput
          label="Allergies"
          placeholder="Add custom allergy (e.g., Ibuprofen) and press Enter"
          values={draft.allergies}
          onChange={(allergies) => onChangeDraft((prev) => ({ ...prev, allergies }))}
          presets={ALLERGY_OPTIONS}
          isPublic={isPublic("allergies")}
          onTogglePublic={() => onTogglePublicField("allergies")}
          toggleDisabled={togglingField === "allergies"}
        />

        {/* Medications */}
        <TagChipInput
          label="Medications"
          placeholder="Add medication (e.g., Metformin 500mg, Aspirin) and press Enter"
          values={draft.medicines}
          onChange={(medicines) => onChangeDraft((prev) => ({ ...prev, medicines }))}
          isPublic={isPublic("medicines")}
          onTogglePublic={() => onTogglePublicField("medicines")}
          toggleDisabled={togglingField === "medicines"}
        />

        {/* Chronic Conditions */}
        <TagChipInput
          label="Chronic Conditions"
          placeholder="Add condition (e.g., Arrhythmia) and press Enter"
          values={draft.conditions}
          onChange={(conditions) => onChangeDraft((prev) => ({ ...prev, conditions }))}
          presets={CONDITION_OPTIONS}
          isPublic={isPublic("conditions")}
          onTogglePublic={() => onTogglePublicField("conditions")}
          toggleDisabled={togglingField === "conditions"}
        />

        {/* Emergency Notes */}
        <div className="rounded-xl border border-white/[0.07] bg-[#0B0F17]/65 p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <label
              htmlFor="profile-emergency-notes"
              className="text-xs font-semibold uppercase tracking-wide text-slate-300"
            >
              Emergency Notes
            </label>
            <div className="flex items-center gap-2.5">
              <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                {draft.notes.length}/300
              </span>
              <PublicVisibilityToggle
                label="Emergency Notes"
                isPublic={isPublic("notes")}
                onToggle={() => onTogglePublicField("notes")}
                disabled={togglingField === "notes"}
              />
            </div>
          </div>
          <textarea
            id="profile-emergency-notes"
            rows={2}
            maxLength={300}
            value={draft.notes}
            onChange={(e) => onChangeDraft((prev) => ({ ...prev, notes: e.target.value }))}
            placeholder="Carry EpiPen in backpack front zip. Speaks English & Hindi."
            className="w-full resize-none rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
          />
        </div>

        {/* Collapsible Additional Profile & Safety Options */}
        <div className="rounded-xl border border-white/[0.07] bg-[#0B0F17]/40">
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-medium text-slate-300 transition hover:text-white"
          >
            <span>
              Additional Fields &amp; Scan Settings (Age band, Critical flags, Hospital, Organ
              donor)
            </span>
            {showAdvanced ? (
              <ChevronUp className="h-4 w-4 text-slate-400" />
            ) : (
              <ChevronDown className="h-4 w-4 text-slate-400" />
            )}
          </button>

          {showAdvanced && (
            <div className="space-y-3.5 border-t border-white/[0.06] p-4">
              <div className="grid gap-3.5 sm:grid-cols-2">
                <div className="rounded-lg border border-white/[0.06] bg-[#090D15]/80 p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-slate-300">Age Band</span>
                    <PublicVisibilityToggle
                      label="Age Band"
                      isPublic={isPublic("age_band")}
                      onToggle={() => onTogglePublicField("age_band")}
                      disabled={togglingField === "age_band"}
                    />
                  </div>
                  <select
                    value={draft.ageBand}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({ ...prev, ageBand: e.target.value }))
                    }
                    className="w-full rounded-lg border border-white/10 bg-[#0B0F17] px-2.5 py-1.5 text-xs text-white focus:border-red-500/60 focus:outline-none"
                  >
                    {AGE_BANDS.map((band) => (
                      <option key={band} value={band} className="bg-[#0B0F17]">
                        {band}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="rounded-lg border border-white/[0.06] bg-[#090D15]/80 p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-slate-300">Preferred Hospital</span>
                    <PublicVisibilityToggle
                      label="Preferred Hospital"
                      isPublic={isPublic("preferred_hospital")}
                      onToggle={() => onTogglePublicField("preferred_hospital")}
                      disabled={togglingField === "preferred_hospital"}
                    />
                  </div>
                  <input
                    type="text"
                    maxLength={160}
                    value={draft.preferredHospital}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({ ...prev, preferredHospital: e.target.value }))
                    }
                    placeholder="AIIMS / Apollo"
                    className="w-full rounded-lg border border-white/10 bg-[#0B0F17] px-2.5 py-1.5 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
                  />
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.06] bg-[#090D15]/80 p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-300">Critical Flags</span>
                  <PublicVisibilityToggle
                    label="Critical Flags"
                    isPublic={isPublic("critical_flags")}
                    onToggle={() => onTogglePublicField("critical_flags")}
                    disabled={togglingField === "critical_flags"}
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {CRITICAL_FLAG_OPTIONS.map((opt) => {
                    const selected = draft.criticalFlags.includes(opt.id);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => toggleCriticalFlag(opt.id)}
                        className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                          selected
                            ? "border-red-500/50 bg-red-600/20 text-red-200"
                            : "border-white/[0.08] bg-white/[0.03] text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div className="flex items-center justify-between rounded-lg border border-white/[0.06] bg-[#090D15]/80 px-3 py-2.5">
                  <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
                    <input
                      type="checkbox"
                      checked={draft.organDonor}
                      onChange={(e) =>
                        onChangeDraft((prev) => ({ ...prev, organDonor: e.target.checked }))
                      }
                      className="rounded border-white/20 bg-[#0B0F17] accent-red-600"
                    />
                    Organ donor
                  </label>
                  <PublicVisibilityToggle
                    label="Organ Donor"
                    isPublic={isPublic("organ_donor")}
                    onToggle={() => onTogglePublicField("organ_donor")}
                    disabled={togglingField === "organ_donor"}
                  />
                </div>

                <div className="rounded-lg border border-white/[0.06] bg-[#090D15]/80 px-3 py-2">
                  <label className="mb-1 block text-[11px] text-slate-400">Scan Language</label>
                  <select
                    value={draft.language}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({
                        ...prev,
                        language: e.target.value as "en" | "hi",
                      }))
                    }
                    className="w-full rounded border border-white/10 bg-[#0B0F17] px-2 py-1 text-xs text-white"
                  >
                    <option value="en">English</option>
                    <option value="hi">Hindi (हिन्दी)</option>
                  </select>
                </div>

                <div className="rounded-lg border border-white/[0.06] bg-[#090D15]/80 px-3 py-2">
                  <label className="mb-1 block text-[11px] text-slate-400">Alert Mode</label>
                  <select
                    value={draft.alertMode}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({
                        ...prev,
                        alertMode: e.target.value as "instant" | "owner_first",
                      }))
                    }
                    className="w-full rounded border border-white/10 bg-[#0B0F17] px-2 py-1 text-xs text-white"
                  >
                    <option value="instant">Instant Family Alert</option>
                    <option value="owner_first">Owner First</option>
                  </select>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] pt-4">
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm shadow-red-950/50 transition hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Save className="h-4 w-4" />
          <span>{saving ? "Saving..." : isNew ? "Create Emergency Profile" : "Save Profile"}</span>
        </button>

        {!isNew && onDeleteProfile && (
          <div className="flex items-center gap-2">
            {confirmDelete ? (
              <>
                <span className="text-xs text-red-300">Delete this profile &amp; its tags?</span>
                <button
                  type="button"
                  onClick={onDeleteProfile}
                  className="rounded-lg border border-red-500/40 bg-red-600/20 px-3 py-1.5 text-xs font-semibold text-red-200 hover:bg-red-600/35"
                >
                  Confirm Delete
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmDelete(false)}
                  className="rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-slate-400 hover:text-white"
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 py-1.5 text-xs text-slate-400 transition hover:border-red-500/30 hover:text-red-300"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Delete Profile
              </button>
            )}
          </div>
        )}
      </div>
    </form>
  );
}
