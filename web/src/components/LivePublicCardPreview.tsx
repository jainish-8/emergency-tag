import { ExternalLink, Eye, EyeOff, Lock, Phone, Smartphone } from "lucide-react";

import type { ContactResponse, TagResponse } from "../api/client";
import {
  ALLERGY_OPTIONS,
  CONDITION_OPTIONS,
  CRITICAL_FLAG_OPTIONS,
  resolveOptionLabel,
} from "../constants/medical";

export interface ProfilePreviewDraft {
  displayFirstName: string;
  ageBand: string;
  bloodGroup: string;
  language: "en" | "hi";
  criticalFlags: string[];
  allergies: string[];
  conditions: string[];
  medicines: string[];
  organDonor: boolean;
  preferredHospital: string;
  notes: string;
  publicFields: string[];
  lastVerifiedAt?: string | null;
}

interface LivePublicCardPreviewProps {
  draft: ProfilePreviewDraft;
  contacts: ContactResponse[];
  activeTag?: TagResponse | null;
}

export function LivePublicCardPreview({
  draft,
  contacts,
  activeTag,
}: LivePublicCardPreviewProps) {
  const allowed = new Set(draft.publicFields);

  const showName = allowed.has("display_name");
  const showAge = allowed.has("age_band") && Boolean(draft.ageBand);
  const showBlood =
    allowed.has("blood_group") &&
    Boolean(draft.bloodGroup) &&
    draft.bloodGroup.toLowerCase() !== "unknown";
  const showCriticalFlags = allowed.has("critical_flags") && draft.criticalFlags.length > 0;
  const showAllergies = allowed.has("allergies") && draft.allergies.length > 0;
  const showConditions = allowed.has("conditions") && draft.conditions.length > 0;
  const showMedicines = allowed.has("medicines") && draft.medicines.length > 0;
  const showOrganDonor = allowed.has("organ_donor");
  const showHospital = allowed.has("preferred_hospital") && Boolean(draft.preferredHospital.trim());
  const showNotes = allowed.has("notes") && Boolean(draft.notes.trim());

  const publicContacts = contacts.filter(
    (c) => c.show_number_on_page && !c.opted_out && Boolean(c.phone)
  );
  const hiddenContactsCount = contacts.length - publicContacts.length;

  const hiddenReasons: string[] = [];
  if (!showName && draft.displayFirstName.trim()) hiddenReasons.push("Display name");
  if (!allowed.has("blood_group") && draft.bloodGroup !== "unknown") hiddenReasons.push("Blood group");
  if (!allowed.has("allergies") && draft.allergies.length > 0) hiddenReasons.push("Allergies");
  if (!allowed.has("medicines") && draft.medicines.length > 0) hiddenReasons.push("Medications");
  if (!allowed.has("conditions") && draft.conditions.length > 0) hiddenReasons.push("Chronic conditions");
  if (!allowed.has("notes") && draft.notes.trim()) hiddenReasons.push("Emergency notes");
  if (!allowed.has("age_band")) hiddenReasons.push("Age band");
  if (!allowed.has("critical_flags") && draft.criticalFlags.length > 0) hiddenReasons.push("Critical flags");
  if (!allowed.has("preferred_hospital") && draft.preferredHospital.trim()) hiddenReasons.push("Preferred hospital");
  if (!allowed.has("organ_donor")) hiddenReasons.push("Organ donor");
  if (hiddenContactsCount > 0) {
    hiddenReasons.push(
      `${hiddenContactsCount} contact number${hiddenContactsCount > 1 ? "s" : ""}`
    );
  }

  const verifiedText = draft.lastVerifiedAt
    ? new Date(draft.lastVerifiedAt).toLocaleDateString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "Today (live draft)";

  const tagPath = activeTag?.public_url ? new URL(activeTag.public_url).pathname : null;

  return (
    <section className="bento-card rounded-2xl p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-slate-200">
            <Smartphone className="h-4 w-4 text-red-400" />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-white">Live Public Card Preview</h2>
            <p className="text-xs text-slate-400">Exact bystander emergency screen</p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
            <Eye className="h-3 w-3" />
            {draft.publicFields.length} visible
          </span>
          {tagPath && (
            <a
              href={tagPath}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:border-white/20 hover:bg-white/[0.08]"
            >
              <ExternalLink className="h-3 w-3" />
              Live URL
            </a>
          )}
        </div>
      </div>

      {/* Mobile Phone Frame */}
      <div className="mx-auto max-w-[336px] rounded-[2rem] border border-white/15 bg-[#06080D] p-2.5 shadow-[0_20px_70px_rgba(0,0,0,0.6)]">
        <div className="mb-2 flex items-center justify-between px-4 pt-1 text-[10px] font-medium text-slate-400">
          <span className="tabular-nums">9:41</span>
          <span className="h-1.5 w-14 rounded-full bg-white/15" aria-hidden="true" />
          <span className="font-mono text-[10px] text-red-400">112</span>
        </div>

        <div className="max-h-[540px] overflow-y-auto rounded-[1.4rem] bg-white text-[#111] shadow-inner">
          <div className="bg-[#c0392b] px-3 py-2.5 text-center text-xs font-bold tracking-wider text-white">
            EMERGENCY INFORMATION
          </div>

          <div className="space-y-3 p-4 text-sm leading-snug">
            <div>
              <h3 className="text-2xl font-bold tracking-tight text-[#111]">
                {showName
                  ? draft.displayFirstName.trim() || "Your Name"
                  : "Emergency Tag Holder"}
              </h3>
              {showAge && (
                <p className="mt-0.5 text-sm text-[#444]">Age: {draft.ageBand}</p>
              )}
            </div>

            {showBlood && (
              <div className="flex items-center justify-between rounded-xl border-2 border-[#c0392b] bg-[#fdecea] px-3.5 py-2.5">
                <span className="text-sm font-medium text-[#111]">Blood group</span>
                <strong className="text-2xl font-extrabold text-[#c0392b] tabular-nums">
                  {draft.bloodGroup}
                </strong>
              </div>
            )}

            {showCriticalFlags && (
              <div>
                <p className="mb-1.5 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Critical conditions
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {draft.criticalFlags.map((flag) => (
                    <span
                      key={flag}
                      className="rounded-full bg-[#111] px-2.5 py-1 text-xs font-semibold text-white"
                    >
                      {resolveOptionLabel(flag, CRITICAL_FLAG_OPTIONS)}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {showAllergies && (
              <div>
                <p className="mb-1 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Allergies
                </p>
                <ul className="list-disc space-y-0.5 pl-5 text-sm text-[#111]">
                  {draft.allergies.map((allergy) => (
                    <li key={allergy}>{resolveOptionLabel(allergy, ALLERGY_OPTIONS)}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="space-y-2 pt-1">
              <div className="flex items-center justify-center gap-1.5 rounded-xl bg-[#c0392b] px-3 py-2.5 text-center text-xs font-bold text-white">
                <Phone className="h-3.5 w-3.5" />
                Call 112 (emergency services)
              </div>
              <div className="flex items-center justify-center gap-1.5 rounded-xl bg-[#c0392b] px-3 py-2.5 text-center text-xs font-bold text-white">
                <Phone className="h-3.5 w-3.5" />
                Call 108 (ambulance, where available)
              </div>
              {publicContacts.map((contact) => (
                <div
                  key={contact.id}
                  className="flex items-center justify-center gap-1.5 rounded-xl bg-[#111] px-3 py-2.5 text-center text-xs font-bold text-white"
                >
                  <Phone className="h-3.5 w-3.5" />
                  Call {contact.name}
                  {contact.relation ? ` (${contact.relation})` : ""}
                </div>
              ))}
            </div>

            {showConditions && (
              <div>
                <p className="mb-1 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Medical conditions
                </p>
                <ul className="list-disc space-y-0.5 pl-5 text-sm text-[#111]">
                  {draft.conditions.map((cond) => (
                    <li key={cond}>{resolveOptionLabel(cond, CONDITION_OPTIONS)}</li>
                  ))}
                </ul>
              </div>
            )}

            {showMedicines && (
              <div>
                <p className="mb-1 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Medicines
                </p>
                <ul className="list-disc space-y-0.5 pl-5 text-sm text-[#111]">
                  {draft.medicines.map((med) => (
                    <li key={med}>{med}</li>
                  ))}
                </ul>
              </div>
            )}

            {showOrganDonor && (
              <div>
                <p className="mb-0.5 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Organ donor
                </p>
                <p className="text-sm text-[#111]">{draft.organDonor ? "Yes" : "No"}</p>
              </div>
            )}

            {showHospital && (
              <div>
                <p className="mb-0.5 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Preferred hospital
                </p>
                <p className="text-sm text-[#111]">{draft.preferredHospital}</p>
              </div>
            )}

            {showNotes && (
              <div>
                <p className="mb-0.5 text-xs font-bold uppercase tracking-wide text-[#333]">
                  Emergency notes
                </p>
                <p className="whitespace-pre-wrap text-sm text-[#111]">{draft.notes}</p>
              </div>
            )}

            <div className="border-t border-[#ddd] pt-2.5 text-[11px] leading-relaxed text-[#555]">
              <div>Information last verified: {verifiedText}</div>
              <div>
                Information entered by the owner. Not medical advice. In an emergency always call
                112.
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Private / Hidden Summary */}
      <div className="mt-4 rounded-xl border border-white/[0.07] bg-[#0B0F17]/75 p-3">
        <div className="mb-2 flex items-center justify-between text-xs">
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-300">
            <Lock className="h-3.5 w-3.5 text-slate-400" />
            Hidden from bystanders
          </span>
          <span className="text-[11px] text-slate-500">
            {hiddenReasons.length === 0 ? "All filled fields public" : `${hiddenReasons.length} kept private`}
          </span>
        </div>

        {hiddenReasons.length === 0 ? (
          <p className="text-xs text-slate-500">
            Toggle any field to Private to omit it from the public scan page.
          </p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {hiddenReasons.map((item) => (
              <span
                key={item}
                className="inline-flex items-center gap-1 rounded-md border border-white/[0.07] bg-white/[0.03] px-2 py-0.5 text-[11px] text-slate-400"
              >
                <EyeOff className="h-2.5 w-2.5 text-slate-500" />
                {item}
              </span>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
