import { ArrowRight, CheckCircle2, Plus, QrCode } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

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
        setNotice("Profile created");
        if (forceNew) {
          navigate(`/profiles/${created.id}`, { replace: true });
        }
      } else {
        const updated = await api.updateProfile(selectedId, payload);
        setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        setDraft(profileToDraft(updated));
        setDirty(false);
        setNotice("Profile saved");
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
      setNotice("Profile verified");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not verify profile.");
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
        setNotice("Profile deleted");
      } else {
        startCreateProfile();
        setNotice("Profile deleted");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete profile.");
    }
  }

  if (loading) {
    return (
      <div className="surface-card rounded-xl p-10 text-center text-sm text-[#71717a]">
        Loading profile...
      </div>
    );
  }

  const activeTags = tags.filter((t) => t.status === "active");
  const primaryActiveTag = activeTags[0] ?? tags[0] ?? null;
  const verifiedLabel = draft.lastVerifiedAt
    ? new Date(draft.lastVerifiedAt).toLocaleDateString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : null;

  return (
    <div className="space-y-6">
      {/* Quiet Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-[#ededef]">
            {creatingNew
              ? "New emergency profile"
              : draft.displayFirstName || "Emergency profile"}
          </h1>
          {!creatingNew && verifiedLabel && (
            <p className="mt-1 flex items-center gap-2 text-xs text-[#a1a1aa]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#4cc38a]" aria-hidden="true" />
              <span>Verified {verifiedLabel}</span>
              <span className="text-[#71717a]">·</span>
              <span className="font-mono tabular-nums">
                {activeTags.length} active tag{activeTags.length === 1 ? "" : "s"}
              </span>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {profiles.length > 1 && (
            <div className="flex items-center gap-1 rounded-lg border border-white/[0.08] bg-[#16171a] p-1">
              {profiles.map((p) => {
                const isSelected = !creatingNew && p.id === selectedId;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => selectProfile(p)}
                    className={`h-7 rounded-md px-3 text-xs font-medium transition-colors duration-150 ${
                      isSelected
                        ? "bg-[#23252a] text-[#ededef]"
                        : "text-[#a1a1aa] hover:text-[#ededef]"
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
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#16171a] px-3 text-xs font-medium text-[#ededef] transition-colors duration-150 hover:border-white/[0.16] hover:bg-[#1c1d21] disabled:opacity-50"
            >
              <CheckCircle2 className="h-4 w-4 text-[#4cc38a]" strokeWidth={1.5} />
              <span>{verifying ? "Confirming..." : "Confirm current"}</span>
            </button>
          )}

          <button
            type="button"
            onClick={startCreateProfile}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#16171a] px-3 text-xs font-medium text-[#ededef] transition-colors duration-150 hover:border-white/[0.16] hover:bg-[#1c1d21]"
          >
            <Plus className="h-4 w-4 text-[#a1a1aa]" strokeWidth={1.5} />
            <span>New profile</span>
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-[#e5484d]/35 bg-[#e5484d]/10 px-4 py-3 text-sm text-[#fca5a5]"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-lg border border-[#4cc38a]/35 bg-[#4cc38a]/10 px-4 py-3 text-sm text-[#86efac]">
          {notice}
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-7">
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
              <div className="surface-card rounded-xl p-6 text-center text-xs text-[#71717a]">
                Loading contacts...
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

                <Link
                  to="/tags"
                  className="surface-card flex items-center justify-between gap-4 rounded-xl px-5 py-4 transition-colors duration-150 hover:border-white/[0.16]"
                >
                  <div className="flex items-center gap-3">
                    <QrCode className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
                    <div>
                      <p className="text-sm font-medium text-[#ededef]">QR tags &amp; stickers</p>
                      <p className="text-xs text-[#71717a]">
                        <span className="font-mono tabular-nums">{activeTags.length}</span> active
                        · Manage helmet stickers and wallet cards
                      </p>
                    </div>
                  </div>
                  <ArrowRight className="h-4 w-4 text-[#71717a]" strokeWidth={1.5} />
                </Link>
              </>
            )
          ) : (
            <p className="surface-card rounded-xl p-5 text-xs text-[#a1a1aa]">
              Save this profile first to add emergency contacts and create QR stickers.
            </p>
          )}
        </div>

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
