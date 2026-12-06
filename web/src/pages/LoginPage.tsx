import {
  ArrowLeft,
  Bell,
  CheckCircle2,
  Lock,
  Mail,
  PhoneCall,
  QrCode,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, ApiError, apiUrl } from "../api/client";
import { useAuth } from "../context/AuthContext";

interface RedirectState {
  from?: { pathname?: string };
}

function GoogleGlyph() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#EA4335"
        d="M12 10.2v3.9h5.4c-.24 1.25-.96 2.31-2.04 3.02l3.3 2.56c1.92-1.77 3.03-4.38 3.03-7.48 0-.72-.06-1.41-.19-2.07H12Z"
      />
      <path
        fill="#34A853"
        d="M12 22c2.7 0 4.96-.9 6.61-2.42l-3.3-2.56c-.91.61-2.08.98-3.31.98-2.54 0-4.7-1.72-5.47-4.03H3.12v2.64A9.99 9.99 0 0 0 12 22Z"
      />
      <path
        fill="#4A90E2"
        d="M6.53 13.97A5.99 5.99 0 0 1 6.22 12c0-.68.12-1.35.31-1.97V7.39H3.12A9.99 9.99 0 0 0 2 12c0 1.61.39 3.14 1.12 4.61l3.41-2.64Z"
      />
      <path
        fill="#FBBC05"
        d="M12 6c1.47 0 2.79.51 3.83 1.5l2.87-2.87C16.95 2.99 14.7 2 12 2a9.99 9.99 0 0 0-8.88 5.39l3.41 2.64C7.3 7.72 9.46 6 12 6Z"
      />
    </svg>
  );
}

export function LoginPage() {
  const { refreshUser } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "otp">("email");
  const [acceptedTerms, setAcceptedTerms] = useState(true);
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fromPath = (location.state as RedirectState | null)?.from?.pathname;
  const redirectTarget = fromPath && fromPath !== "/login" ? fromPath : "/dashboard";

  async function handleRequestCode(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setInfo(null);

    const normalizedEmail = email.trim();
    if (!normalizedEmail) {
      setError("Enter a valid email address.");
      return;
    }
    if (!acceptedTerms) {
      setError("Accept the privacy notice and medical disclaimer to continue.");
      return;
    }

    setBusy(true);
    try {
      const res = await api.requestMagicLink(normalizedEmail);
      setInfo(res.message);
      setStep("otp");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not send sign-in code.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResendCode() {
    setError(null);
    setInfo(null);
    setResending(true);
    try {
      const res = await api.requestMagicLink(email.trim());
      setCode("");
      setInfo(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not resend sign-in code.");
    } finally {
      setResending(false);
    }
  }

  async function handleVerifyCode(e: FormEvent) {
    e.preventDefault();
    setError(null);

    const normalizedCode = code.trim();
    if (normalizedCode.length !== 6) {
      setError("Enter the 6-digit verification code.");
      return;
    }

    setBusy(true);
    try {
      await api.verifyOtp(email.trim(), normalizedCode);
      if (acceptedTerms) {
        await Promise.allSettled([
          api.recordConsent({ consent_type: "privacy", version: "1.0" }),
          api.recordConsent({ consent_type: "medical_disclaimer", version: "1.0" }),
        ]);
      }
      await refreshUser();
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Invalid or expired verification code.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#0B0D10] text-zinc-100 selection:bg-red-600/30 selection:text-zinc-100">
      <div className="mx-auto flex min-h-screen max-w-6xl flex-col justify-between px-4 py-6 sm:px-6 lg:px-8">
        <header className="flex items-center justify-between py-2">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-red-600 text-white">
              <ShieldAlert className="h-5 w-5" strokeWidth={1.75} />
            </span>
            <span className="text-base font-medium tracking-tight text-zinc-100">
              Emergency QR Card
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
            <span>Encrypted medical profiles</span>
          </div>
        </header>

        <main className="my-auto grid items-center gap-10 py-8 lg:grid-cols-12 lg:gap-12">
          <section className="space-y-8 lg:col-span-7">
            <div className="space-y-4">
              <h1 className="max-w-xl text-3xl font-medium tracking-tight text-zinc-100 sm:text-4xl">
                Medical details and family alerts in one scan
              </h1>
              <p className="max-w-lg text-sm leading-6 text-zinc-400 sm:text-base">
                Create tamper-resistant QR stickers for helmets, wallets, and phones. First
                responders view only the fields you publish while verified family contacts receive
                immediate scan alerts.
              </p>
            </div>

            <div className="max-w-md overflow-hidden rounded-2xl border border-white/10 bg-[#12151B]">
              <div className="flex items-center justify-between border-b border-white/10 bg-red-600/10 px-5 py-3">
                <div className="flex items-center gap-2 text-xs font-medium text-red-400">
                  <ShieldAlert className="h-4 w-4" strokeWidth={1.75} />
                  <span>Responder scan preview</span>
                </div>
                <span className="font-mono text-xs text-zinc-400 tabular-nums">112 ready</span>
              </div>

              <div className="space-y-5 p-5">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-lg font-medium text-zinc-100">Rohan</p>
                    <p className="mt-0.5 text-xs text-zinc-400">Age band 18–30 · Verified profile</p>
                  </div>
                  <div className="rounded-xl border border-red-500/30 bg-red-950/40 px-3 py-2 text-right">
                    <p className="text-[11px] text-red-300">Blood group</p>
                    <p className="font-mono text-xl font-semibold text-red-400 tabular-nums">
                      O+
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <span className="rounded-lg border border-white/10 bg-[#0E1116] px-2.5 py-1 text-xs text-zinc-200">
                    Diabetic
                  </span>
                  <span className="rounded-lg border border-white/10 bg-[#0E1116] px-2.5 py-1 text-xs text-zinc-200">
                    Penicillin allergy
                  </span>
                  <span className="rounded-lg border border-white/10 bg-[#0E1116] px-2.5 py-1 text-xs text-zinc-400">
                    Helmet sticker v1
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-3 border-t border-white/10 pt-4 text-xs">
                  <div className="flex items-center gap-2 rounded-lg border border-white/10 bg-[#0E1116] px-3 py-2 text-zinc-200">
                    <PhoneCall className="h-4 w-4 text-red-400" strokeWidth={1.75} />
                    <span>Emergency 112</span>
                  </div>
                  <div className="flex items-center gap-2 rounded-lg border border-white/10 bg-[#0E1116] px-3 py-2 text-zinc-200">
                    <Bell className="h-4 w-4 text-emerald-400" strokeWidth={1.75} />
                    <span>Family alert sent</span>
                  </div>
                </div>
              </div>
            </div>

            <div className="grid max-w-lg gap-4 text-xs text-zinc-400 sm:grid-cols-3">
              <div className="flex items-center gap-2">
                <Lock className="h-4 w-4 shrink-0 text-zinc-400" strokeWidth={1.75} />
                <span>Encrypted at rest</span>
              </div>
              <div className="flex items-center gap-2">
                <QrCode className="h-4 w-4 shrink-0 text-zinc-400" strokeWidth={1.75} />
                <span>Print-ready stickers</span>
              </div>
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-zinc-400" strokeWidth={1.75} />
                <span>Field-level privacy</span>
              </div>
            </div>
          </section>

          <section className="lg:col-span-5">
            <div className="w-full rounded-2xl border border-white/10 bg-[#12151B] p-6 sm:p-8">
              <div className="mb-6 space-y-1.5">
                <h2 className="text-xl font-medium tracking-tight text-zinc-100">
                  {step === "email" ? "Owner sign-in" : "Enter 6-digit code"}
                </h2>
                <p className="text-sm text-zinc-400">
                  {step === "email"
                    ? "Sign in with an email magic link, 6-digit code, or Google"
                    : `We sent a sign-in link and 6-digit code to ${email.trim()}`}
                </p>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mb-5 rounded-lg border border-red-500/30 bg-red-950/40 px-3.5 py-2.5 text-sm text-red-300"
                >
                  {error}
                </div>
              )}

              {info && (
                <div className="mb-5 rounded-lg border border-emerald-500/30 bg-emerald-950/40 px-3.5 py-2.5 text-sm text-emerald-300">
                  {info}
                </div>
              )}

              {step === "email" ? (
                <form onSubmit={handleRequestCode} className="space-y-4">
                  <div>
                    <label
                      htmlFor="email"
                      className="mb-1.5 block text-sm font-medium text-zinc-300"
                    >
                      Email address
                    </label>
                    <input
                      id="email"
                      name="email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full rounded-lg border border-white/10 bg-[#0E1116] px-3.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-red-500 focus:outline-none"
                    />
                  </div>

                  <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-5 text-zinc-400">
                    <input
                      type="checkbox"
                      checked={acceptedTerms}
                      onChange={(e) => setAcceptedTerms(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-white/20 bg-[#0E1116] accent-red-600"
                    />
                    <span>
                      I understand this card shares only the medical details I choose to publish and
                      is not medical advice or a replacement for calling 112.
                    </span>
                  </label>

                  <button
                    type="submit"
                    disabled={busy}
                    className="flex w-full items-center justify-center gap-2 rounded-lg bg-red-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-red-500 focus:outline-none focus:ring-2 focus:ring-red-500/60 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <Mail className="h-4 w-4" strokeWidth={1.75} />
                    <span>{busy ? "Sending sign-in code..." : "Send magic link & code"}</span>
                  </button>
                </form>
              ) : (
                <form onSubmit={handleVerifyCode} className="space-y-4">
                  <div>
                    <label htmlFor="otp" className="mb-1.5 block text-sm font-medium text-zinc-300">
                      6-digit verification code
                    </label>
                    <input
                      id="otp"
                      name="otp"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9]{6}"
                      maxLength={6}
                      required
                      autoFocus
                      value={code}
                      onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                      placeholder="000000"
                      className="w-full rounded-lg border border-white/10 bg-[#0E1116] px-3.5 py-3 text-center font-mono text-xl tracking-[0.35em] text-zinc-100 tabular-nums placeholder:text-zinc-600 focus:border-red-500 focus:outline-none"
                    />
                    <p className="mt-2 text-xs text-zinc-500">
                      You can either enter the 6-digit code above or click the magic link in your
                      email. In local dev, codes are printed in the backend terminal.
                    </p>
                  </div>

                  <button
                    type="submit"
                    disabled={busy}
                    className="w-full rounded-lg bg-red-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-red-500 focus:outline-none focus:ring-2 focus:ring-red-500/60 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {busy ? "Verifying code..." : "Verify & sign in"}
                  </button>

                  <div className="flex items-center justify-between gap-3 pt-1 text-xs">
                    <button
                      type="button"
                      onClick={() => {
                        setStep("email");
                        setCode("");
                        setError(null);
                        setInfo(null);
                      }}
                      className="inline-flex items-center gap-1.5 text-zinc-400 transition-colors hover:text-zinc-200"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
                      <span>Use a different email</span>
                    </button>

                    <button
                      type="button"
                      disabled={resending}
                      onClick={handleResendCode}
                      className="inline-flex items-center gap-1.5 text-zinc-300 transition-colors hover:text-white disabled:opacity-50"
                    >
                      <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
                      <span>{resending ? "Resending..." : "Resend code"}</span>
                    </button>
                  </div>
                </form>
              )}

              <div className="my-5 flex items-center gap-3">
                <div className="h-px flex-1 bg-white/10" />
                <span className="text-xs text-zinc-500">or</span>
                <div className="h-px flex-1 bg-white/10" />
              </div>

              <a
                href={apiUrl("/api/auth/google/login")}
                className="flex w-full items-center justify-center gap-2.5 rounded-lg border border-white/10 bg-[#181C24] px-4 py-2.5 text-sm font-medium text-zinc-100 transition-colors hover:border-white/20 hover:bg-[#1F242E] focus:outline-none focus:ring-2 focus:ring-white/20"
              >
                <GoogleGlyph />
                <span>Continue with Google</span>
              </a>
            </div>
          </section>
        </main>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-4 text-xs text-zinc-500">
          <span>Emergency QR Card · Owner Portal</span>
          <span>Not a medical device or medical advice. In an emergency, call 112.</span>
        </footer>
      </div>
    </div>
  );
}
