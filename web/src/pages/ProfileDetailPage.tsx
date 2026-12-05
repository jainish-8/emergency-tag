import {
  ArrowLeft,
  Download,
  ExternalLink,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Send,
  Shield,
  Trash2,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  api,
  ApiError,
  type ContactResponse,
  type ProfileResponse,
  type TagResponse,
} from "../api/client";
import {
  AGE_BANDS,
  ALLERGY_OPTIONS,
  BLOOD_GROUPS,
  CONDITION_OPTIONS,
  CRITICAL_FLAG_OPTIONS,
  PUBLIC_FIELD_TOGGLES,
  TAG_TYPES,
} from "../constants/medical";

type TabKey = "medical" | "contacts" | "tags";

export function ProfileDetailPage() {
  const { id } = useParams<{ id: string }>();
  const isNew = !id || id === "new";
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState<TabKey>("medical");
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Profile state
  const [displayFirstName, setDisplayFirstName] = useState("");
  const [ageBand, setAgeBand] = useState<ProfileResponse["age_band"]>("18-30");
  const [bloodGroup, setBloodGroup] = useState<ProfileResponse["blood_group"]>("unknown");
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const [alertMode, setAlertMode] = useState<"instant" | "owner_first">("instant");
  const [criticalFlags, setCriticalFlags] = useState<string[]>([]);
  const [allergies, setAllergies] = useState<string[]>([]);
  const [conditions, setConditions] = useState<string[]>([]);
  const [medicinesText, setMedicinesText] = useState("");
  const [organDonor, setOrganDonor] = useState(false);
  const [preferredHospital, setPreferredHospital] = useState("");
  const [publicFields, setPublicFields] = useState<string[]>([
    "age_band",
    "blood_group",
    "critical_flags",
    "allergies",
  ]);

  // Contacts & Tags state
  const [contacts, setContacts] = useState<ContactResponse[]>([]);
  const [tags, setTags] = useState<TagResponse[]>([]);

  // New contact form
  const [cName, setCName] = useState("");
  const [cRelation, setCRelation] = useState("");
  const [cPhone, setCPhone] = useState("");
  const [cEmail, setCEmail] = useState("");
  const [cPriority, setCPriority] = useState(1);
  const [cShowNumber, setCShowNumber] = useState(false);

  // New tag form
  const [tLabel, setTLabel] = useState("");
  const [tType, setTType] = useState<"helmet" | "phone" | "wallet" | "bag">("helmet");

  const loadAll = useCallback(async () => {
    if (isNew || !id) {
      setLoading(false);
      return;
    }
    setError(null);
    try {
      const [p, c, t] = await Promise.all([
        api.getProfile(id),
        api.listContacts(id),
        api.listTags(id),
      ]);
      setDisplayFirstName(p.display_first_name);
      setAgeBand(p.age_band);
      setBloodGroup(p.blood_group);
      setLanguage(p.language === "hi" ? "hi" : "en");
      setAlertMode(p.alert_mode === "owner_first" ? "owner_first" : "instant");
      setCriticalFlags(p.medical_data.critical_flags ?? []);
      setAllergies(p.medical_data.allergies ?? []);
      setConditions(p.medical_data.conditions ?? []);
      setMedicinesText((p.medical_data.medicines ?? []).join(", "));
      setOrganDonor(Boolean(p.medical_data.organ_donor));
      setPreferredHospital(p.medical_data.preferred_hospital ?? "");
      setPublicFields(p.public_fields ?? []);
      setContacts(c);
      setTags(t);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not load profile.");
    } finally {
      setLoading(false);
    }
  }, [id, isNew]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function toggleListItem(list: string[], setList: (next: string[]) => void, value: string) {
    setList(list.includes(value) ? list.filter((x) => x !== value) : [...list, value]);
  }

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    const medicines = medicinesText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const payload = {
      display_first_name: displayFirstName.trim(),
      age_band: ageBand as (typeof AGE_BANDS)[number],
      blood_group: bloodGroup as (typeof BLOOD_GROUPS)[number],
      language,
      alert_mode: alertMode,
      medical_data: {
        critical_flags: criticalFlags,
        allergies,
        conditions,
        medicines,
        organ_donor: organDonor,
        preferred_hospital: preferredHospital.trim() || null,
      },
      public_fields: publicFields,
    };

    try {
      if (isNew) {
        const created = await api.createProfile(payload);
        setNotice("Profile created! Now add emergency contacts and create a QR tag.");
        navigate(`/profiles/${created.id}`, { replace: true });
        setActiveTab("contacts");
      } else if (id) {
        await api.updateProfile(id, payload);
        setNotice("Profile saved & marked verified.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleAddContact(e: FormEvent) {
    e.preventDefault();
    if (!id || isNew) return;
    setError(null);
    setNotice(null);
    try {
      const created = await api.createContact(id, {
        name: cName.trim(),
        relation: cRelation.trim(),
        phone: cPhone.trim() || null,
        email: cEmail.trim() || null,
        priority: cPriority,
        show_number_on_page: cShowNumber,
      });
      setContacts((prev) => [...prev, created].sort((a, b) => a.priority - b.priority));
      setCName("");
      setCRelation("");
      setCPhone("");
      setCEmail("");
      setCPriority(Math.min(3, contacts.length + 2));
      setCShowNumber(false);
      setNotice("Contact added and verification notice sent.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not add contact.");
    }
  }

  async function handleToggleShowNumber(contact: ContactResponse) {
    setError(null);
    try {
      const updated = await api.updateContact(contact.id, {
        show_number_on_page: !contact.show_number_on_page,
      });
      setContacts((prev) => prev.map((c) => (c.id === contact.id ? updated : c)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not update contact visibility.");
    }
  }

  async function handleDeleteContact(contactId: string) {
    setError(null);
    try {
      await api.deleteContact(contactId);
      setContacts((prev) => prev.filter((c) => c.id !== contactId));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not delete contact.");
    }
  }

  async function handleResendVerify(contactId: string) {
    setError(null);
    try {
      await api.resendContactVerification(contactId);
      setNotice("Verification notice re-sent.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not resend verification.");
    }
  }

  async function handleCreateTag(e: FormEvent) {
    e.preventDefault();
    if (!id || isNew) return;
    setError(null);
    setNotice(null);
    try {
      const created = await api.createTag({
        profile_id: id,
        label: tLabel.trim(),
        tag_type: tType,
      });
      setTags((prev) => [created, ...prev]);
      setTLabel("");
      setNotice("QR tag created! You can preview it or download the print-ready PDF.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create tag.");
    }
  }

  async function handleTagAction(
    tagId: string,
    action: "pause" | "resume" | "revoke" | "regenerate"
  ) {
    setError(null);
    setNotice(null);
    try {
      const fn = {
        pause: api.pauseTag,
        resume: api.resumeTag,
        revoke: api.revokeTag,
        regenerate: api.regenerateTag,
      }[action];
      const updated = await fn(tagId);
      setTags((prev) => prev.map((t) => (t.id === tagId ? updated : t)));
      if (action === "regenerate") {
        setNotice("Tag regenerated—old QR stickers are now disabled.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Tag update failed.");
    }
  }

  if (loading) {
    return <p className="py-12 text-center text-sm text-slate-500">Loading profile...</p>;
  }

  const tabClass = (key: TabKey) =>
    `rounded-lg px-4 py-2 text-sm font-medium transition ${
      activeTab === key
        ? "bg-slate-900 text-white"
        : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-50"
    }`;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to="/dashboard"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back
          </Link>
          <h1 className="text-2xl font-bold text-slate-900">
            {isNew ? "Create Emergency Profile" : displayFirstName}
          </h1>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {!isNew && (
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setActiveTab("medical")} className={tabClass("medical")}>
            1. Medical & Privacy
          </button>
          <button type="button" onClick={() => setActiveTab("contacts")} className={tabClass("contacts")}>
            2. Emergency Contacts ({contacts.length}/3)
          </button>
          <button type="button" onClick={() => setActiveTab("tags")} className={tabClass("tags")}>
            3. QR Tags & Stickers ({tags.length})
          </button>
        </div>
      )}

      {activeTab === "medical" && (
        <form onSubmit={handleSaveProfile} className="space-y-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
            <h2 className="text-base font-bold text-slate-900">Basic Details</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  First name (shown on card)
                </label>
                <input
                  type="text"
                  required
                  value={displayFirstName}
                  onChange={(e) => setDisplayFirstName(e.target.value)}
                  placeholder="Rohan"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Age band</label>
                <select
                  value={ageBand}
                  onChange={(e) => setAgeBand(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {AGE_BANDS.map((band) => (
                    <option key={band} value={band}>
                      {band}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Blood group</label>
                <select
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {BLOOD_GROUPS.map((bg) => (
                    <option key={bg} value={bg}>
                      {bg}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Default scan page language
                </label>
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as "en" | "hi")}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="en">English</option>
                  <option value="hi">Hindi (हिन्दी)</option>
                </select>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 space-y-5">
            <h2 className="text-base font-bold text-slate-900">
              Medical Details (Encrypted at rest)
            </h2>

            <div>
              <p className="mb-2 text-xs font-medium text-slate-700">Critical flags</p>
              <div className="flex flex-wrap gap-2">
                {CRITICAL_FLAG_OPTIONS.map((opt) => {
                  const selected = criticalFlags.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => toggleListItem(criticalFlags, setCriticalFlags, opt.id)}
                      className={`rounded-full px-3 py-1.5 text-xs font-medium border transition ${
                        selected
                          ? "border-red-600 bg-red-600 text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <p className="mb-2 text-xs font-medium text-slate-700">Allergies</p>
              <div className="flex flex-wrap gap-2">
                {ALLERGY_OPTIONS.map((opt) => {
                  const selected = allergies.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => toggleListItem(allergies, setAllergies, opt.id)}
                      className={`rounded-full px-3 py-1.5 text-xs font-medium border transition ${
                        selected
                          ? "border-slate-900 bg-slate-900 text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <p className="mb-2 text-xs font-medium text-slate-700">Conditions</p>
              <div className="flex flex-wrap gap-2">
                {CONDITION_OPTIONS.map((opt) => {
                  const selected = conditions.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => toggleListItem(conditions, setConditions, opt.id)}
                      className={`rounded-full px-3 py-1.5 text-xs font-medium border transition ${
                        selected
                          ? "border-slate-900 bg-slate-900 text-white"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Medicines (comma-separated)
                </label>
                <input
                  type="text"
                  value={medicinesText}
                  onChange={(e) => setMedicinesText(e.target.value)}
                  placeholder="Metformin 500mg, Aspirin"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Preferred hospital
                </label>
                <input
                  type="text"
                  value={preferredHospital}
                  onChange={(e) => setPreferredHospital(e.target.value)}
                  placeholder="AIIMS / City Hospital"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={organDonor}
                onChange={(e) => setOrganDonor(e.target.checked)}
                className="rounded border-slate-300 text-red-600"
              />
              Registered organ donor
            </label>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 space-y-3">
            <div className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-emerald-600" />
              <h2 className="text-base font-bold text-slate-900">
                Privacy Controls (What Strangers See on Scan)
              </h2>
            </div>
            <p className="text-xs text-slate-500">
              Unchecked fields stay hidden from public QR scans (and never appear in SMS alerts).
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {PUBLIC_FIELD_TOGGLES.map((item) => (
                <label
                  key={item.key}
                  className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-sm"
                >
                  <span>{item.label}</span>
                  <input
                    type="checkbox"
                    checked={publicFields.includes(item.key)}
                    onChange={() => toggleListItem(publicFields, setPublicFields, item.key)}
                    className="rounded border-slate-300 text-red-600"
                  />
                </label>
              ))}
            </div>
          </div>

          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-red-600 px-6 py-2.5 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60"
          >
            {saving ? "Saving..." : isNew ? "Create Profile" : "Save Changes"}
          </button>
        </form>
      )}

      {activeTab === "contacts" && !isNew && (
        <div className="space-y-6">
          <div className="space-y-3">
            {contacts.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
                No emergency contacts yet. Add up to 3 family members or trusted friends below.
              </p>
            ) : (
              contacts.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-slate-900">
                        #{c.priority} {c.name}
                      </span>
                      <span className="text-xs text-slate-500">({c.relation})</span>
                      {c.opted_out ? (
                        <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-700">
                          Opted Out
                        </span>
                      ) : c.verified_at ? (
                        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-700">
                          Verified
                        </span>
                      ) : (
                        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
                          Pending Verification
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-slate-600">
                      {c.phone || "No phone"} · {c.email || "No email"}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleToggleShowNumber(c)}
                      className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                        c.show_number_on_page
                          ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                          : "border-slate-200 bg-white text-slate-600"
                      }`}
                    >
                      {c.show_number_on_page ? "Number Public" : "Number Hidden"}
                    </button>
                    {!c.opted_out && !c.verified_at && (
                      <button
                        type="button"
                        onClick={() => handleResendVerify(c.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Send className="h-3 w-3" />
                        Resend
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleDeleteContact(c.id)}
                      className="rounded-lg border border-red-200 p-1.5 text-red-600 hover:bg-red-50"
                      aria-label="Delete contact"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          {contacts.length < 3 && (
            <form
              onSubmit={handleAddContact}
              className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4"
            >
              <h3 className="text-base font-bold text-slate-900">Add Emergency Contact</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                <input
                  type="text"
                  required
                  value={cName}
                  onChange={(e) => setCName(e.target.value)}
                  placeholder="Name (e.g., Mom)"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <input
                  type="text"
                  required
                  value={cRelation}
                  onChange={(e) => setCRelation(e.target.value)}
                  placeholder="Relation (e.g., Mother)"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <input
                  type="tel"
                  value={cPhone}
                  onChange={(e) => setCPhone(e.target.value)}
                  placeholder="Phone (e.g., 9876543210 or +91...)"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <input
                  type="email"
                  value={cEmail}
                  onChange={(e) => setCEmail(e.target.value)}
                  placeholder="Email (optional if phone set)"
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <select
                  value={cPriority}
                  onChange={(e) => setCPriority(Number(e.target.value))}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value={1}>Priority 1 (Primary)</option>
                  <option value={2}>Priority 2</option>
                  <option value={3}>Priority 3</option>
                </select>
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={cShowNumber}
                    onChange={(e) => setCShowNumber(e.target.checked)}
                    className="rounded border-slate-300 text-red-600"
                  />
                  Show phone number directly on public scan page
                </label>
              </div>
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800"
              >
                <Plus className="h-4 w-4" />
                Add Contact
              </button>
            </form>
          )}
        </div>
      )}

      {activeTab === "tags" && !isNew && (
        <div className="space-y-6">
          <form
            onSubmit={handleCreateTag}
            className="flex flex-wrap items-end gap-3 rounded-2xl border border-slate-200 bg-white p-5"
          >
            <div className="flex-1 min-w-[200px]">
              <label className="mb-1 block text-xs font-medium text-slate-700">Tag label</label>
              <input
                type="text"
                required
                value={tLabel}
                onChange={(e) => setTLabel(e.target.value)}
                placeholder="Blue Helmet / Phone Case"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Item type</label>
              <select
                value={tType}
                onChange={(e) =>
                  setTType(e.target.value as "helmet" | "phone" | "wallet" | "bag")
                }
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {TAG_TYPES.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700"
            >
              <Plus className="h-4 w-4" />
              Create QR Tag
            </button>
          </form>

          <div className="space-y-3">
            {tags.map((tag) => {
              const tokenPath = tag.public_url
                ? new URL(tag.public_url).pathname
                : null;
              return (
                <div
                  key={tag.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-slate-900">{tag.label}</span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                          {tag.tag_type} · v{tag.token_version}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                            tag.status === "active"
                              ? "bg-emerald-100 text-emerald-700"
                              : tag.status === "paused"
                                ? "bg-amber-100 text-amber-800"
                                : "bg-red-100 text-red-700"
                          }`}
                        >
                          {tag.status}
                        </span>
                      </div>
                      {tag.public_url && (
                        <p className="mt-1 font-mono text-xs text-slate-500">{tag.public_url}</p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {tokenPath && (
                        <a
                          href={tokenPath}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                          Preview Scan Page
                        </a>
                      )}
                      {tag.status !== "revoked" && (
                        <>
                          <a
                            href={`/api/tags/${tag.id}/qr.svg`}
                            download={`tag-${tag.id}.svg`}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Download className="h-3.5 w-3.5" />
                            QR SVG
                          </a>
                          <a
                            href={`/api/tags/${tag.id}/sticker.pdf`}
                            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                          >
                            <Download className="h-3.5 w-3.5" />
                            Sticker PDF
                          </a>
                        </>
                      )}
                      {tag.status === "active" && (
                        <button
                          type="button"
                          onClick={() => handleTagAction(tag.id, "pause")}
                          className="inline-flex items-center gap-1 rounded-lg border border-amber-200 px-2.5 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-50"
                        >
                          <Pause className="h-3.5 w-3.5" />
                          Pause
                        </button>
                      )}
                      {tag.status === "paused" && (
                        <button
                          type="button"
                          onClick={() => handleTagAction(tag.id, "resume")}
                          className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-50"
                        >
                          <Play className="h-3.5 w-3.5" />
                          Resume
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleTagAction(tag.id, "regenerate")}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Regenerate
                      </button>
                      {tag.status !== "revoked" && (
                        <button
                          type="button"
                          onClick={() => handleTagAction(tag.id, "revoke")}
                          className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Revoke
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
