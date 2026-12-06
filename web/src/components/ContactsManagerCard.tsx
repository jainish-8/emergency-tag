import { Plus, Send, Trash2 } from "lucide-react";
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
      onError("Provide a phone number or email address.");
      return;
    }

    const activeChannels = channels.filter((ch) =>
      isChannelReachable(ch, trimmedPhone, trimmedEmail)
    );
    if (activeChannels.length === 0) {
      onError("Select at least one reachable alert channel.");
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
      onNotice("Contact added and verification notice sent");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not add contact.");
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
      onError("Keep at least one active alert channel.");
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
      onNotice("Verification link sent");
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : "Could not resend verification.");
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
    <section className="surface-card rounded-xl p-5 sm:p-6">
      <div className="flex items-center justify-between gap-4 border-b border-white/[0.08] pb-4">
        <div>
          <h2 className="text-base font-medium text-[#ededef]">Emergency contacts</h2>
          <p className="mt-0.5 text-xs text-[#a1a1aa]">
            Select alert channels and choose whether numbers appear on the public card
          </p>
        </div>

        <span className="font-mono text-xs text-[#a1a1aa] tabular-nums">
          {contacts.length}/{MAX_CONTACTS_PER_PROFILE}
        </span>
      </div>

      <div className="divide-y divide-white/[0.06]">
        {contacts.length === 0 ? (
          <p className="py-6 text-center text-xs text-[#71717a]">
            No emergency contacts added yet
          </p>
        ) : (
          contacts.map((contact) => {
            const isBusy = busyId === contact.id;
            const activeChannels = (contact.alert_channels ?? []) as AlertChannel[];
            const statusDotColor = contact.opted_out
              ? "bg-[#e5484d]"
              : contact.verified_at
                ? "bg-[#4cc38a]"
                : "bg-[#f59e0b]";
            const statusLabel = contact.opted_out
              ? "Opted out"
              : contact.verified_at
                ? "Verified"
                : "Pending";

            return (
              <div key={contact.id} className="space-y-3 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="font-mono text-xs text-[#71717a] tabular-nums">
                        #{contact.priority}
                      </span>
                      <span className="text-sm font-medium text-[#ededef]">{contact.name}</span>
                      <span className="text-xs text-[#a1a1aa]">{contact.relation}</span>
                      <span className="inline-flex items-center gap-1.5 text-xs text-[#a1a1aa]">
                        <span className={`h-1.5 w-1.5 rounded-full ${statusDotColor}`} />
                        <span>{statusLabel}</span>
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-xs text-[#71717a]">
                      {contact.phone || "No phone"} · {contact.email || "No email"}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {!contact.opted_out && contact.phone && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleToggleShowNumber(contact)}
                        className={`h-7 rounded-md border px-2.5 text-xs transition-colors duration-150 ${
                          contact.show_number_on_page
                            ? "border-white/25 bg-[#23252a] text-[#ededef]"
                            : "border-white/[0.08] bg-transparent text-[#71717a] hover:text-[#ededef]"
                        }`}
                      >
                        {contact.show_number_on_page ? "Number public" : "Number hidden"}
                      </button>
                    )}

                    {!contact.opted_out && !contact.verified_at && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleResendVerify(contact.id)}
                        className="inline-flex h-7 items-center gap-1.5 rounded-md border border-white/[0.08] px-2.5 text-xs text-[#a1a1aa] transition-colors duration-150 hover:border-white/[0.16] hover:text-[#ededef] disabled:opacity-50"
                      >
                        <Send className="h-3.5 w-3.5" strokeWidth={1.5} />
                        <span>Resend</span>
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDelete(contact.id)}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-white/[0.08] text-[#71717a] transition-colors duration-150 hover:border-[#e5484d]/40 hover:text-[#fca5a5] disabled:opacity-50"
                      aria-label={`Remove ${contact.name}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-[#71717a]">Channels:</span>
                  {ALERT_CHANNEL_OPTIONS.map((ch) => {
                    const reachable = isChannelReachable(ch.id, contact.phone, contact.email);
                    const enabled = activeChannels.includes(ch.id) && reachable;
                    return (
                      <button
                        key={ch.id}
                        type="button"
                        disabled={!reachable || isBusy || contact.opted_out}
                        title={!reachable ? `Add ${ch.requires} to enable ${ch.label}` : undefined}
                        onClick={() => handleToggleExistingChannel(contact, ch.id)}
                        className={`h-7 rounded-md border px-2.5 text-xs transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-35 ${
                          enabled
                            ? "border-white/25 bg-[#23252a] font-medium text-[#ededef]"
                            : "border-white/[0.08] bg-transparent text-[#71717a] hover:border-white/[0.16] hover:text-[#ededef]"
                        }`}
                      >
                        {ch.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })
        )}
      </div>

      {atCap ? (
        <p className="mt-4 border-t border-white/[0.08] pt-4 text-xs text-[#71717a]">
          Contact limit reached ({MAX_CONTACTS_PER_PROFILE}/{MAX_CONTACTS_PER_PROFILE}). Remove a
          contact to add another.
        </p>
      ) : (
        <form
          onSubmit={handleAddContact}
          className="mt-4 space-y-3 border-t border-white/[0.08] pt-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-[#ededef]">Add contact</h3>
            <span className="font-mono text-xs text-[#71717a] tabular-nums">
              {MAX_CONTACTS_PER_PROFILE - contacts.length} remaining
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Name"
              className="input-field h-9 rounded-lg px-3 text-sm"
            />
            <input
              type="text"
              required
              value={relation}
              onChange={(e) => setRelation(e.target.value)}
              placeholder="Relation (e.g. Mother)"
              className="input-field h-9 rounded-lg px-3 text-sm"
            />
            <input
              type="tel"
              value={phone}
              onChange={(e) => handleNewPhoneOrEmailChange(e.target.value, email)}
              placeholder="Phone (+91...)"
              className="input-field h-9 rounded-lg px-3 text-sm"
            />
            <input
              type="email"
              value={email}
              onChange={(e) => handleNewPhoneOrEmailChange(phone, e.target.value)}
              placeholder="Email"
              className="input-field h-9 rounded-lg px-3 text-sm"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-[#71717a]">Channels:</span>
              {ALERT_CHANNEL_OPTIONS.map((ch) => {
                const reachable = isChannelReachable(ch.id, phone, email);
                const selected = channels.includes(ch.id) && reachable;
                return (
                  <button
                    key={ch.id}
                    type="button"
                    disabled={!reachable}
                    onClick={() => toggleNewChannel(ch.id)}
                    className={`h-7 rounded-md border px-2.5 text-xs transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-35 ${
                      selected
                        ? "border-white/25 bg-[#23252a] font-medium text-[#ededef]"
                        : "border-white/[0.08] bg-transparent text-[#71717a] hover:border-white/[0.16]"
                    }`}
                  >
                    {ch.label}
                  </button>
                );
              })}
            </div>

            <select
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value))}
              className="input-field h-8 rounded-lg px-2.5 text-xs"
            >
              <option value={1} className="bg-[#16171a]">
                Priority 1
              </option>
              <option value={2} className="bg-[#16171a]">
                Priority 2
              </option>
              <option value={3} className="bg-[#16171a]">
                Priority 3
              </option>
            </select>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-[#a1a1aa]">
              <input
                type="checkbox"
                checked={showNumberOnPage}
                onChange={(e) => setShowNumberOnPage(e.target.checked)}
                className="rounded border-white/20 bg-[#111214] accent-[#dc2626]"
              />
              Show number on public card
            </label>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#ededef] px-4 text-xs font-medium text-[#111214] transition-colors duration-150 hover:bg-white active:scale-[0.98] disabled:opacity-50"
            >
              <Plus className="h-4 w-4" strokeWidth={1.5} />
              <span>{submitting ? "Adding..." : "Add contact"}</span>
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
