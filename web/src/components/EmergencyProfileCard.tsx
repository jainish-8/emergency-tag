import { Check, ChevronDown, ChevronUp, Plus, X } from "lucide-react";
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
  const customValues = presets ? values.filter((v) => !presetIds.has(v)) : values;

  return (
    <div className="py-4">
      <div className="mb-3 flex items-center justify-between gap-4">
        <span className="text-sm font-medium text-[#ededef]">{label}</span>
        <PublicVisibilityToggle
          label={label}
          isPublic={isPublic}
          onToggle={onTogglePublic}
          disabled={toggleDisabled}
        />
      </div>

      {presets && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {presets.map((opt) => {
            const active = values.includes(opt.id);
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => togglePreset(opt.id)}
                className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs transition-colors duration-150 ${
                  active
                    ? "border-white/25 bg-[#23252a] font-medium text-[#ededef]"
                    : "border-white/[0.08] bg-transparent text-[#a1a1aa] hover:border-white/[0.16] hover:text-[#ededef]"
                }`}
              >
                {active && <Check className="h-3.5 w-3.5 text-[#4cc38a]" strokeWidth={1.75} />}
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {customValues.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {customValues.map((val) => (
            <span
              key={val}
              className="inline-flex h-7 items-center gap-1.5 rounded-md border border-white/20 bg-[#23252a] px-2.5 text-xs font-medium text-[#ededef]"
            >
              <span>{presets ? resolveOptionLabel(val, presets) : val}</span>
              <button
                type="button"
                onClick={() => onChange(values.filter((v) => v !== val))}
                className="text-[#71717a] transition-colors duration-150 hover:text-[#ededef]"
                aria-label={`Remove ${val}`}
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.5} />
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
          className="input-field h-9 w-full rounded-lg px-3 text-sm"
        />
        <button
          type="button"
          onClick={() => addItems(inputValue)}
          disabled={!inputValue.trim()}
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border border-white/[0.1] bg-[#1c1d21] px-3 text-xs font-medium text-[#ededef] transition-colors duration-150 hover:bg-[#23252a] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Plus className="h-4 w-4 text-[#a1a1aa]" strokeWidth={1.5} />
          <span>Add</span>
        </button>
      </div>
    </div>
  );
}

interface EmergencyProfileCardProps {
  isNew: boolean;
  draft: ProfilePreviewDraft & { alertMode: "instant" | "owner_first" };
  onChangeDraft: (
    updater: (
      prev: ProfilePreviewDraft & { alertMode: "instant" | "owner_first" }
    ) => ProfilePreviewDraft & { alertMode: "instant" | "owner_first" }
  ) => void;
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
    <form onSubmit={onSubmit} className="surface-card rounded-xl p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] pb-4">
        <div>
          <h2 className="text-base font-medium text-[#ededef]">Medical profile</h2>
          <p className="mt-0.5 text-xs text-[#a1a1aa]">
            Encrypted at rest. Toggle which fields appear when a tag is scanned
          </p>
        </div>

        <div className="flex items-center gap-3 text-xs">
          {visibilityStatus && <span className="text-[#4cc38a]">{visibilityStatus}</span>}
          {!isNew && (
            <span className={dirty ? "text-[#f59e0b]" : "text-[#71717a]"}>
              {dirty ? "Unsaved changes" : "Saved"}
            </span>
          )}
        </div>
      </div>

      <div className="divide-y divide-white/[0.06]">
        {/* Display Name & Blood Group */}
        <div className="grid gap-5 py-4 sm:grid-cols-2">
          <div>
            <div className="mb-2 flex items-center justify-between gap-2">
              <label
                htmlFor="profile-display-name"
                className="text-sm font-medium text-[#ededef]"
              >
                Display name
              </label>
              <PublicVisibilityToggle
                label="Display name"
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
              className="input-field h-9 w-full rounded-lg px-3 text-sm"
            />
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between gap-2">
              <label
                htmlFor="profile-blood-group"
                className="text-sm font-medium text-[#ededef]"
              >
                Blood group
              </label>
              <PublicVisibilityToggle
                label="Blood group"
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
              className="input-field h-9 w-full rounded-lg px-3 text-sm"
            >
              {BLOOD_GROUPS.map((bg) => (
                <option key={bg} value={bg} className="bg-[#16171a] text-[#ededef]">
                  {bg === "unknown" ? "Not set" : bg}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Allergies */}
        <TagChipInput
          label="Allergies"
          placeholder="Add allergy (e.g. Ibuprofen)"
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
          placeholder="Add medication (e.g. Metformin 500mg)"
          values={draft.medicines}
          onChange={(medicines) => onChangeDraft((prev) => ({ ...prev, medicines }))}
          isPublic={isPublic("medicines")}
          onTogglePublic={() => onTogglePublicField("medicines")}
          toggleDisabled={togglingField === "medicines"}
        />

        {/* Chronic Conditions */}
        <TagChipInput
          label="Chronic conditions"
          placeholder="Add condition (e.g. Arrhythmia)"
          values={draft.conditions}
          onChange={(conditions) => onChangeDraft((prev) => ({ ...prev, conditions }))}
          presets={CONDITION_OPTIONS}
          isPublic={isPublic("conditions")}
          onTogglePublic={() => onTogglePublicField("conditions")}
          toggleDisabled={togglingField === "conditions"}
        />

        {/* Emergency Notes */}
        <div className="py-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <label
              htmlFor="profile-emergency-notes"
              className="text-sm font-medium text-[#ededef]"
            >
              Emergency notes
            </label>
            <div className="flex items-center gap-3">
              <span className="font-mono text-xs text-[#71717a] tabular-nums">
                {draft.notes.length}/300
              </span>
              <PublicVisibilityToggle
                label="Emergency notes"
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
            placeholder="Carry spare EpiPen in backpack front pocket"
            className="input-field w-full resize-none rounded-lg px-3 py-2 text-sm"
          />
        </div>

        {/* Additional Details */}
        <div className="pt-4">
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="flex w-full items-center justify-between py-1 text-left text-xs font-medium text-[#a1a1aa] transition-colors duration-150 hover:text-[#ededef]"
          >
            <span>More details (age band, critical flags, preferred hospital, organ donor)</span>
            {showAdvanced ? (
              <ChevronUp className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
            ) : (
              <ChevronDown className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
            )}
          </button>

          {showAdvanced && (
            <div className="mt-4 space-y-4 border-t border-white/[0.06] pt-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#a1a1aa]">Age band</span>
                    <PublicVisibilityToggle
                      label="Age band"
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
                    className="input-field h-9 w-full rounded-lg px-3 text-sm"
                  >
                    {AGE_BANDS.map((band) => (
                      <option key={band} value={band} className="bg-[#16171a]">
                        {band}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#a1a1aa]">Preferred hospital</span>
                    <PublicVisibilityToggle
                      label="Preferred hospital"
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
                    className="input-field h-9 w-full rounded-lg px-3 text-sm"
                  />
                </div>
              </div>

              <div>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[#a1a1aa]">Critical flags</span>
                  <PublicVisibilityToggle
                    label="Critical flags"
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
                        className={`h-7 rounded-md border px-2.5 text-xs transition-colors duration-150 ${
                          selected
                            ? "border-[#e5484d]/50 bg-[#e5484d]/15 font-medium text-[#fca5a5]"
                            : "border-white/[0.08] bg-transparent text-[#a1a1aa] hover:border-white/[0.16] hover:text-[#ededef]"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-3">
                <div className="flex items-center justify-between rounded-lg border border-white/[0.08] bg-[#111214] px-3 py-2">
                  <label className="flex cursor-pointer items-center gap-2 text-xs text-[#ededef]">
                    <input
                      type="checkbox"
                      checked={draft.organDonor}
                      onChange={(e) =>
                        onChangeDraft((prev) => ({ ...prev, organDonor: e.target.checked }))
                      }
                      className="rounded border-white/20 bg-[#111214] accent-[#dc2626]"
                    />
                    Organ donor
                  </label>
                  <PublicVisibilityToggle
                    label="Organ donor"
                    isPublic={isPublic("organ_donor")}
                    onToggle={() => onTogglePublicField("organ_donor")}
                    disabled={togglingField === "organ_donor"}
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs text-[#a1a1aa]">Scan language</label>
                  <select
                    value={draft.language}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({
                        ...prev,
                        language: e.target.value as "en" | "hi",
                      }))
                    }
                    className="input-field h-9 w-full rounded-lg px-2.5 text-xs"
                  >
                    <option value="en" className="bg-[#16171a]">
                      English
                    </option>
                    <option value="hi" className="bg-[#16171a]">
                      Hindi
                    </option>
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs text-[#a1a1aa]">Alert mode</label>
                  <select
                    value={draft.alertMode}
                    onChange={(e) =>
                      onChangeDraft((prev) => ({
                        ...prev,
                        alertMode: e.target.value as "instant" | "owner_first",
                      }))
                    }
                    className="input-field h-9 w-full rounded-lg px-2.5 text-xs"
                  >
                    <option value="instant" className="bg-[#16171a]">
                      Instant family alert
                    </option>
                    <option value="owner_first" className="bg-[#16171a]">
                      Owner first
                    </option>
                  </select>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.08] pt-4">
        <button
          type="submit"
          disabled={saving}
          className="h-9 rounded-lg bg-[#ededef] px-4 text-sm font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {saving ? "Saving..." : isNew ? "Create profile" : "Save changes"}
        </button>

        {!isNew && onDeleteProfile && (
          <div className="flex items-center gap-2">
            {confirmDelete ? (
              <>
                <span className="text-xs text-[#fca5a5]">Delete profile and all tags?</span>
                <button
                  type="button"
                  onClick={onDeleteProfile}
                  className="h-8 rounded-lg border border-[#e5484d]/40 bg-[#e5484d]/15 px-3 text-xs font-medium text-[#fca5a5] transition-colors duration-150 hover:bg-[#e5484d]/25"
                >
                  Confirm
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmDelete(false)}
                  className="h-8 rounded-lg px-2.5 text-xs text-[#a1a1aa] hover:text-[#ededef]"
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="h-8 rounded-lg px-2.5 text-xs text-[#71717a] transition-colors duration-150 hover:text-[#fca5a5]"
              >
                Delete profile
              </button>
            )}
          </div>
        )}
      </div>
    </form>
  );
}
