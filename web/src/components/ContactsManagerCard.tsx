import {
  CheckCircle2,
  Clock,
  Mail,
  MessageCircle,
  Phone,
  Plus,
  Send,
  ShieldOff,
  Trash2,
  Users,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import {
  api,
  ApiError,
  type AlertChannel,
  type ContactResponse,
} from "../api/client";
import { ALERT_CHANNEL_OPTIONS, MAX_CONTACTS_PER_PROFILE } from "../constants/medical";

interface ContactsManagerCardProps {
  profileId: string;
  contacts: ContactResponse[];
  onContactsChange: (updater: (prev: ContactResponse[]) => ContactResponse[]) => void;
  onError: (msg: string | null) => void;
  onNotice: (msg: string | null) => void;
}

function ChannelIcon({ channel }: { channel: AlertChannel }) {
  if (channel === "sms") return <Phone className="h-3 w-3" />;
  if (channel === "whatsapp") return <MessageCircle className="h-3 w-3" />;
  return <Mail className="h-3 w-3" />;
}

export function ContactsManagerCard({
  profileId,
  contacts,
  onContactsChange,
  onError,
  onNotice,
}: ContactsManagerCardProps) {
  const [name, setName] = useState("");
  const [relation, setRelation] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [priority, setPriority] = useState(Math.min(MAX_CONTACTS_PER_PROFILE, contacts.length + 1));
  const [channels, setChannels] = useState<AlertChannel[]>(["sms"]);
  const [showNumberOnPage, setShowNumberOnPage] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const atCap = contacts.length >= MAX_CONTACTS_PER_PROFILE;

  function isChannelReachable(
    channel: AlertChannel,
    phoneVal: string | null | undefined,
    emailVal: string | null | undefined
  ): boolean {
    if (channel === "email") return Boolean(emailVal?.trim());
    return Boolean(phoneVal?.trim());
  }

  function handleNewPhoneOrEmailChange(nextPhone: string, nextEmail: string) {
    setPhone(nextPhone);
    setEmail(nextEmail);
    setChannels((prev) => {
      const filtered = prev.filter((ch) => isChannelReachable(ch, nextPhone, nextEmail));
      if (filtered.length > 0) return filtered;
      if (nextPhone.trim()) return ["sms"];
      if (nextEmail.trim()) return ["email"];
      return [];
    });
  }

  function toggleNewChannel(channel: AlertChannel) {
    if (!isChannelReachable(channel, phone, email)) return;
    setChannels((prev) =>
      prev.includes(channel) ? prev.filter((c) => c !== channel) : [...prev, channel]
    );
  }

  async function handleAddContact(e: FormEvent) {
    e.preventDefault();
    onError(null);
    onNotice(null);

    const trimmedPhone = phone.trim();
    const trimmedEmail = email.trim();
    if (!trimmedPhone && !trimmedEmail) {
      onError("Provide at least a phone number or email address for the contact.");
      return;
    }

    const activeChannels = channels.filter((ch) =>
      isChannelReachable(ch, trimmedPhone, trimmedEmail)
    );
    if (activeChannels.length === 0) {
      onError("Select at least one reachable alert channel (SMS, WhatsApp, or Email).");
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.createContact(profileId, {
        name: name.trim(),
        relation: relation.trim(),
        phone: trimmedPhone || null,
        email: trimmedEmail || null,
        priority,
        alert_channels: activeChannels,
        show_number_on_page: showNumberOnPage,
      });
      onContactsChange((prev) => [...prev, created].sort((a, b) => a.priority - b.priority));
      setName("");
      setRelation("");
      setPhone("");
      setEmail("");
      setChannels(["sms"]);
      setPriority(Math.min(MAX_CONTACTS_PER_PROFILE, contacts.length + 2));
      setShowNumberOnPage(false);
      onNotice("Emergency contact added and verification notice sent.");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not add emergency contact.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleExistingChannel(contact: ContactResponse, channel: AlertChannel) {
    if (!isChannelReachable(channel, contact.phone, contact.email)) return;
    const current = (contact.alert_channels ?? []) as AlertChannel[];
    const next = current.includes(channel)
      ? current.filter((c) => c !== channel)
      : [...current, channel];

    if (next.length === 0) {
      onError("Each emergency contact must keep at least one active alert channel.");
      return;
    }

    onError(null);
    setBusyId(contact.id);
    try {
      const updated = await api.updateContact(contact.id, { alert_channels: next });
      onContactsChange((prev) => prev.map((c) => (c.id === contact.id ? updated : c)));
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not update alert channels.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggleShowNumber(contact: ContactResponse) {
    onError(null);
    setBusyId(contact.id);
    try {
      const updated = await api.updateContact(contact.id, {
        show_number_on_page: !contact.show_number_on_page,
      });
      onContactsChange((prev) => prev.map((c) => (c.id === contact.id ? updated : c)));
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not update contact visibility.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleResendVerify(contactId: string) {
    onError(null);
    onNotice(null);
    setBusyId(contactId);
    try {
      await api.resendContactVerification(contactId);
      onNotice("Verification link re-sent to emergency contact.");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not resend verification notice.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(contactId: string) {
    onError(null);
    setBusyId(contactId);
    try {
      await api.deleteContact(contactId);
      onContactsChange((prev) => prev.filter((c) => c.id !== contactId));
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not remove contact.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="bento-card rounded-2xl p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-slate-200">
            <Users className="h-4 w-4 text-sky-400" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-white">Emergency Contacts</h2>
            <p className="text-xs text-slate-400">
              Choose alert channels (SMS, WhatsApp, Email) and track opt-in status.
            </p>
          </div>
        </div>

        <span
          className={`rounded-full border px-2.5 py-1 font-mono text-xs font-semibold tabular-nums ${
            atCap
              ? "border-amber-500/35 bg-amber-500/12 text-amber-300"
              : "border-white/12 bg-white/[0.05] text-slate-200"
          }`}
        >
          {contacts.length}/{MAX_CONTACTS_PER_PROFILE} Cap
        </span>
      </div>

      {/* Contact List */}
      <div className="space-y-3">
        {contacts.length === 0 ? (
          <div className="rounded-xl border border-dashed border-white/12 bg-[#0B0F17]/50 p-6 text-center text-xs text-slate-400">
            No emergency contacts configured yet. Add up to {MAX_CONTACTS_PER_PROFILE} family
            members or trusted contacts below.
          </div>
        ) : (
          contacts.map((contact) => {
            const isBusy = busyId === contact.id;
            const activeChannels = (contact.alert_channels ?? []) as AlertChannel[];

            return (
              <div
                key={contact.id}
                className="rounded-xl border border-white/[0.08] bg-[#0B0F17]/75 p-4 transition hover:border-white/[0.14]"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md border border-white/10 bg-white/[0.05] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-300 tabular-nums">
                        #{contact.priority}
                      </span>
                      <span className="text-sm font-semibold text-white">{contact.name}</span>
                      <span className="text-xs text-slate-400">({contact.relation})</span>

                      {contact.opted_out ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-red-500/35 bg-red-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-red-300">
                          <ShieldOff className="h-3 w-3" />
                          Opted Out
                        </span>
                      ) : contact.verified_at ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" />
                          Verified
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/35 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-300">
                          <Clock className="h-3 w-3" />
                          Pending Verification
                        </span>
                      )}
                    </div>

                    <p className="text-xs text-slate-400">
                      {contact.phone || "No phone"} · {contact.email || "No email"}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {!contact.opted_out && contact.phone && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleToggleShowNumber(contact)}
                        className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                          contact.show_number_on_page
                            ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300"
                            : "border-white/10 bg-white/[0.03] text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {contact.show_number_on_page ? "Number Public" : "Number Hidden"}
                      </button>
                    )}

                    {!contact.opted_out && !contact.verified_at && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleResendVerify(contact.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-white/[0.09] disabled:opacity-50"
                      >
                        <Send className="h-3 w-3" />
                        Resend
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDelete(contact.id)}
                      className="rounded-lg border border-red-500/25 bg-red-500/10 p-1.5 text-red-300 transition hover:bg-red-500/20 disabled:opacity-50"
                      aria-label={`Remove ${contact.name}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {/* Alert Channel Picker */}
                <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-white/[0.06] pt-3">
                  <span className="text-[11px] font-medium text-slate-400">Alert channels:</span>
                  {ALERT_CHANNEL_OPTIONS.map((ch) => {
                    const reachable = isChannelReachable(ch.id, contact.phone, contact.email);
                    const enabled = activeChannels.includes(ch.id) && reachable;
                    return (
                      <button
                        key={ch.id}
                        type="button"
                        disabled={!reachable || isBusy || contact.opted_out}
                        title={
                          !reachable
                            ? `Add ${ch.requires} to enable ${ch.label}`
                            : `Toggle ${ch.label} alerts`
                        }
                        onClick={() => handleToggleExistingChannel(contact, ch.id)}
                        className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-35 ${
                          enabled
                            ? "border-sky-500/40 bg-sky-500/15 text-sky-200"
                            : "border-white/10 bg-white/[0.02] text-slate-400 hover:border-white/20 hover:text-slate-200"
                        }`}
                      >
                        <ChannelIcon channel={ch.id} />
                        <span>{ch.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Add Contact Form or Cap Banner */}
      {atCap ? (
        <div className="mt-4 rounded-xl border border-amber-500/25 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Contact cap reached ({MAX_CONTACTS_PER_PROFILE}/{MAX_CONTACTS_PER_PROFILE}). Remove an
          existing contact above to add a new one.
        </div>
      ) : (
        <form
          onSubmit={handleAddContact}
          className="mt-4 space-y-3 rounded-xl border border-white/[0.08] bg-[#0B0F17]/60 p-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-300">
              Add Emergency Contact
            </h3>
            <span className="text-[11px] text-slate-500">
              {MAX_CONTACTS_PER_PROFILE - contacts.length} slot
              {MAX_CONTACTS_PER_PROFILE - contacts.length === 1 ? "" : "s"} left
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Name (e.g., Mom)"
              className="rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
            <input
              type="text"
              required
              value={relation}
              onChange={(e) => setRelation(e.target.value)}
              placeholder="Relation (e.g., Mother)"
              className="rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
            <input
              type="tel"
              value={phone}
              onChange={(e) => handleNewPhoneOrEmailChange(e.target.value, email)}
              placeholder="Phone (e.g., 9876543210 or +91...)"
              className="rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
            <input
              type="email"
              value={email}
              onChange={(e) => handleNewPhoneOrEmailChange(phone, e.target.value)}
              placeholder="Email (optional if phone set)"
              className="rounded-lg border border-white/10 bg-[#090D15] px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-red-500/60 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium text-slate-400">Channels:</span>
              {ALERT_CHANNEL_OPTIONS.map((ch) => {
                const reachable = isChannelReachable(ch.id, phone, email);
                const selected = channels.includes(ch.id) && reachable;
                return (
                  <button
                    key={ch.id}
                    type="button"
                    disabled={!reachable}
                    onClick={() => toggleNewChannel(ch.id)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-35 ${
                      selected
                        ? "border-sky-500/40 bg-sky-500/15 text-sky-200"
                        : "border-white/10 bg-white/[0.02] text-slate-400 hover:border-white/20"
                    }`}
                  >
                    <ChannelIcon channel={ch.id} />
                    <span>{ch.label}</span>
                  </button>
                );
              })}
            </div>

            <select
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value))}
              className="rounded-lg border border-white/10 bg-[#090D15] px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value={1}>Priority 1 (Primary)</option>
              <option value={2}>Priority 2</option>
              <option value={3}>Priority 3</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={showNumberOnPage}
                onChange={(e) => setShowNumberOnPage(e.target.checked)}
                className="rounded border-white/20 bg-[#090D15] accent-red-600"
              />
              Show phone number on public bystander card
            </label>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-slate-200 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              {submitting ? "Adding..." : "Add Contact"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
