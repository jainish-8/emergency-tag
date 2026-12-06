import { CheckCircle2, Plus, QrCode, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import {
  api,
  ApiError,
  type ContactResponse,
  type ProfileResponse,
  type TagResponse,
} from "../api/client";
import {
  AGE_BANDS,
  BLOOD_GROUPS,
  DEFAULT_PUBLIC_FIELDS,
} from "../constants/medical";
import { ContactsManagerCard } from "./ContactsManagerCard";
import { EmergencyProfileCard } from "./EmergencyProfileCard";
import {
  LivePublicCardPreview,
  type ProfilePreviewDraft,
} from "./LivePublicCardPreview";
import { QrStickerGenerator } from "./QrStickerGenerator";
import { TagsManagerCard } from "./TagsManagerCard";

export type ProfileDraftState = ProfilePreviewDraft & {
  alertMode: "instant" | "owner_first";
};

function makeEmptyDraft(): ProfileDraftState {
  return {
    displayFirstName: "",
    ageBand: "18-30",
    bloodGroup: "unknown",
    language: "en",
    alertMode: "instant",
    criticalFlags: [],
    allergies: [],
    conditions: [],
    medicines: [],
    organDonor: false,
    preferredHospital: "",
    notes: "",
    publicFields: [...DEFAULT_PUBLIC_FIELDS],
    lastVerifiedAt: null,
  };
}

function profileToDraft(p: ProfileResponse): ProfileDraftState {
  return {
    displayFirstName: p.display_first_name,
    ageBand: p.age_band,
    bloodGroup: p.blood_group,
    language: p.language === "hi" ? "hi" : "en",
    alertMode: p.alert_mode === "owner_first" ? "owner_first" : "instant",
    criticalFlags: p.medical_data.critical_flags ?? [],
    allergies: p.medical_data.allergies ?? [],
    conditions: p.medical_data.conditions ?? [],
    medicines: p.medical_data.medicines ?? [],
    organDonor: Boolean(p.medical_data.organ_donor),
    preferredHospital: p.medical_data.preferred_hospital ?? "",
    notes: p.medical_data.notes ?? "",
    publicFields: p.public_fields ?? [...DEFAULT_PUBLIC_FIELDS],
    lastVerifiedAt: p.last_verified_at,
  };
}

interface ProfileControlCenterProps {
  initialProfileId?: string;
  forceNew?: boolean;
}

export function ProfileControlCenter({
  initialProfileId,
  forceNew = false,
}: ProfileControlCenterProps) {
  const navigate = useNavigate();

  const [profiles, setProfiles] = useState<ProfileResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(
    forceNew ? null : (initialProfileId ?? null)
  );
  const [creatingNew, setCreatingNew] = useState(forceNew);

  const [draft, setDraft] = useState<ProfileDraftState>(makeEmptyDraft);
  const [dirty, setDirty] = useState(false);

  const [contacts, setContacts] = useState<ContactResponse[]>([]);
  const [tags, setTags] = useState<TagResponse[]>([]);
  const [selectedTagId, setSelectedTagId] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadingRelated, setLoadingRelated] = useState(false);
  const [saving, setSaving] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [togglingField, setTogglingField] = useState<string | null>(null);
  const [visibilityStatus, setVisibilityStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadProfiles = useCallback(async () => {
    setError(null);
    try {
      const list = await api.listProfiles();
      setProfiles(list);
      if (forceNew) {
        setCreatingNew(true);
        setSelectedId(null);
        setDraft(makeEmptyDraft());
      } else if (initialProfileId) {
        const match = list.find((p) => p.id === initialProfileId);
        if (match) {
          setSelectedId(match.id);
          setDraft(profileToDraft(match));
          setCreatingNew(false);
        } else {
          setError("Profile not found.");
        }
      } else if (list.length > 0) {
        setSelectedId((prev) => {
          const stillExists = prev && list.some((p) => p.id === prev);
          const target = stillExists ? list.find((p) => p.id === prev)! : list[0];
          setDraft(profileToDraft(target));
          return target.id;
        });
        setCreatingNew(false);
      } else {
        setCreatingNew(true);
        setSelectedId(null);
        setDraft(makeEmptyDraft());
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load profiles.");
    } finally {
      setLoading(false);
    }
  }, [forceNew, initialProfileId]);

  useEffect(() => {
    void loadProfiles();
  }, [loadProfiles]);

  const loadRelated = useCallback(async (profileId: string) => {
    setLoadingRelated(true);
    try {
      const [c, t] = await Promise.all([
        api.listContacts(profileId),
        api.listTags(profileId),
      ]);
      setContacts(c);
      setTags(t);
      setSelectedTagId((prev) => {
        if (prev && t.some((item) => item.id === prev)) return prev;
        return t.find((item) => item.status !== "revoked")?.id ?? t[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load contacts and tags.");
    } finally {
      setLoadingRelated(false);
    }
  }, []);

  useEffect(() => {
    if (selectedId && !creatingNew) {
      void loadRelated(selectedId);
    } else {
      setContacts([]);
      setTags([]);
    }
  }, [selectedId, creatingNew, loadRelated]);

  function selectProfile(profile: ProfileResponse) {
    setError(null);
    setNotice(null);
    setVisibilityStatus(null);
    setCreatingNew(false);
    setSelectedId(profile.id);
    setDraft(profileToDraft(profile));
    setDirty(false);
  }

  function startCreateProfile() {
    setError(null);
    setNotice(null);
    setVisibilityStatus(null);
    setCreatingNew(true);
    setSelectedId(null);
    setDraft(makeEmptyDraft());
    setDirty(false);
  }

  function handleDraftChange(updater: (prev: ProfileDraftState) => ProfileDraftState) {
    setDraft((prev) => updater(prev));
    setDirty(true);
  }

  async function handleTogglePublicField(fieldKey: string) {
    setError(null);
    const prevFields = draft.publicFields;
    const nextFields = prevFields.includes(fieldKey)
      ? prevFields.filter((k) => k !== fieldKey)
      : [...prevFields, fieldKey];

    // Instant live preview update
    setDraft((prev) => ({ ...prev, publicFields: nextFields }));

    if (creatingNew || !selectedId) {
      return;
    }

    setTogglingField(fieldKey);
    setVisibilityStatus(null);
    try {
      const updated = await api.updateProfile(selectedId, {
        public_fields: nextFields,
      });
      setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setDraft((prev) => ({
        ...prev,
        publicFields: updated.public_fields,
        lastVerifiedAt: updated.last_verified_at,
      }));
      setVisibilityStatus("Visibility saved");
    } catch (err) {
      // Revert optimistic toggle if backend save fails
      setDraft((prev) => ({ ...prev, publicFields: prevFields }));
      setError(err instanceof ApiError ? err.detail : "Could not update visibility.");
    } finally {
      setTogglingField(null);
    }
  }

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setVisibilityStatus(null);

    if (!draft.displayFirstName.trim()) {
      setError("Display name is required.");
      return;
    }

    setSaving(true);
    const payload = {
      display_first_name: draft.displayFirstName.trim(),
      age_band: draft.ageBand as (typeof AGE_BANDS)[number],
      blood_group: draft.bloodGroup as (typeof BLOOD_GROUPS)[number],
      language: draft.language,
      alert_mode: draft.alertMode,
      medical_data: {
        critical_flags: draft.criticalFlags,
        allergies: draft.allergies,
        conditions: draft.conditions,
        medicines: draft.medicines,
        organ_donor: draft.organDonor,
        preferred_hospital: draft.preferredHospital.trim() || null,
        notes: draft.notes.trim() || null,
      },
      public_fields: draft.publicFields,
    };

    try {
      if (creatingNew || !selectedId) {
        const created = await api.createProfile(payload);
        setProfiles((prev) => [...prev, created]);
        setSelectedId(created.id);
        setCreatingNew(false);
        setDraft(profileToDraft(created));
        setDirty(false);
        setNotice("Emergency profile created! Add emergency contacts and generate a QR sticker.");
        if (forceNew) {
          navigate(`/profiles/${created.id}`, { replace: true });
        }
      } else {
        const updated = await api.updateProfile(selectedId, payload);
        setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        setDraft(profileToDraft(updated));
        setDirty(false);
        setNotice("Medical profile saved and marked current.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirmCurrent() {
    if (!selectedId || creatingNew) return;
    setError(null);
    setNotice(null);
    setVerifying(true);
    try {
      const updated = await api.verifyProfile(selectedId);
      setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setDraft((prev) => ({ ...prev, lastVerifiedAt: updated.last_verified_at }));
      setNotice("Profile marked verified as of today.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not confirm profile.");
    } finally {
      setVerifying(false);
    }
  }

  async function handleDeleteProfile() {
    if (!selectedId || creatingNew) return;
    setError(null);
    setNotice(null);
    try {
      await api.deleteProfile(selectedId);
      const remaining = profiles.filter((p) => p.id !== selectedId);
      setProfiles(remaining);
      if (remaining.length > 0) {
        selectProfile(remaining[0]);
        setNotice("Profile deleted.");
      } else {
        startCreateProfile();
        setNotice("Profile deleted. Create a new profile whenever ready.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete profile.");
    }
  }

  if (loading) {
    return (
      <div className="bento-card rounded-2xl p-10 text-center text-sm text-slate-400">
        Loading Control Center...
      </div>
    );
  }

  const activeTags = tags.filter((t) => t.status === "active");
  const primaryActiveTag = activeTags[0] ?? tags[0] ?? null;
  const studioTag = tags.find((t) => t.id === selectedTagId) ?? primaryActiveTag;
  const verifiedLabel = draft.lastVerifiedAt
    ? new Date(draft.lastVerifiedAt).toLocaleDateString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : null;

  return (
    <div className="space-y-5">
      {/* Bento Header Bar */}
      <div className="bento-card flex flex-wrap items-center justify-between gap-4 rounded-2xl p-4 sm:px-6">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-lg font-semibold tracking-tight text-white sm:text-xl">
              {creatingNew
                ? "Create Emergency Profile"
                : draft.displayFirstName || "Emergency Profile"}
            </h1>
            {!creatingNew && verifiedLabel && (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/12 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                <ShieldCheck className="h-3 w-3" />
                Verified {verifiedLabel}
              </span>
            )}
            {!creatingNew && (
              <span className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-0.5 text-[11px] font-medium text-slate-300 tabular-nums">
                <QrCode className="h-3 w-3 text-slate-400" />
                {activeTags.length} active tag{activeTags.length === 1 ? "" : "s"}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400">
            Configure emergency medical fields, control bystander visibility live, and manage alert
            contacts.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {profiles.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-white/[0.08] bg-[#0B0F17]/70 p-1">
              {profiles.map((p) => {
                const isSelected = !creatingNew && p.id === selectedId;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => selectProfile(p)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      isSelected
                        ? "bg-white text-slate-950 shadow-sm"
                        : "text-slate-400 hover:bg-white/[0.05] hover:text-white"
                    }`}
                  >
                    {p.display_first_name}
                  </button>
                );
              })}
            </div>
          )}

          {!creatingNew && selectedId && (
            <button
              type="button"
              disabled={verifying}
              onClick={handleConfirmCurrent}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/20 disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {verifying ? "Confirming..." : "Confirm Current"}
            </button>
          )}

          <button
            type="button"
            onClick={startCreateProfile}
            className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              creatingNew
                ? "border border-red-500/40 bg-red-600/20 text-red-200"
                : "bg-red-600 text-white hover:bg-red-500"
            }`}
          >
            <Plus className="h-3.5 w-3.5" />
            New Profile
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-500/35 bg-red-950/50 px-4 py-3 text-sm text-red-200"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/45 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      )}

      {/* Main Bento Grid */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* Left Column: Medical Card + Contacts + Tags */}
        <div className="space-y-5 lg:col-span-7">
          <EmergencyProfileCard
            isNew={creatingNew}
            draft={draft}
            onChangeDraft={handleDraftChange}
            onTogglePublicField={handleTogglePublicField}
            onSubmit={handleSaveProfile}
            onDeleteProfile={selectedId ? handleDeleteProfile : undefined}
            saving={saving}
            togglingField={togglingField}
            dirty={dirty}
            visibilityStatus={visibilityStatus}
          />

          {!creatingNew && selectedId ? (
            loadingRelated ? (
              <div className="bento-card rounded-2xl p-6 text-center text-xs text-slate-400">
                Loading emergency contacts &amp; QR tags...
              </div>
            ) : (
              <>
                <ContactsManagerCard
                  profileId={selectedId}
                  contacts={contacts}
                  onContactsChange={setContacts}
                  onError={setError}
                  onNotice={setNotice}
                />
                <TagsManagerCard
                  profileId={selectedId}
                  tags={tags}
                  selectedTagId={studioTag?.id ?? null}
                  onSelectTag={(tag) => setSelectedTagId(tag.id)}
                  onTagsChange={setTags}
                  onError={setError}
                  onNotice={setNotice}
                />
                {studioTag && (
                  <QrStickerGenerator
                    tag={studioTag}
                    holderName={
                      draft.publicFields.includes("display_name")
                        ? draft.displayFirstName
                        : undefined
                    }
                    bloodGroup={
                      draft.publicFields.includes("blood_group") &&
                      draft.bloodGroup !== "unknown"
                        ? draft.bloodGroup
                        : undefined
                    }
                  />
                )}
              </>
            )
          ) : (
            <div className="bento-card rounded-2xl border-dashed p-5 text-xs text-slate-400">
              Save this emergency profile first to add up to 3 emergency contacts (SMS, WhatsApp,
              Email) and generate printable QR stickers.
            </div>
          )}
        </div>

        {/* Right Column: Side-by-Side Live Public Card Preview */}
        <div className="lg:sticky lg:top-20 lg:col-span-5">
          <LivePublicCardPreview
            draft={draft}
            contacts={contacts}
            activeTag={primaryActiveTag}
          />
        </div>
      </div>
    </div>
  );
}
