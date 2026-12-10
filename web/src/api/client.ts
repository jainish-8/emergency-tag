import type { components } from "./schema";

export type UserResponse = components["schemas"]["UserResponse"];
export type ProfileResponse = components["schemas"]["ProfileResponse"];
export type ProfileCreate = components["schemas"]["ProfileCreate"];
export type ProfileUpdate = components["schemas"]["ProfileUpdate"];
export type MedicalDataPayload = components["schemas"]["MedicalDataPayload"];
export type ContactResponse = components["schemas"]["ContactResponse"];
export type ContactCreate = components["schemas"]["ContactCreate"];
export type ContactUpdate = components["schemas"]["ContactUpdate"];
export type AlertChannel = "sms" | "whatsapp" | "email";
export type TagResponse = components["schemas"]["TagResponse"];
export type TagCreate = components["schemas"]["TagCreate"];
export type TagUpdate = components["schemas"]["TagUpdate"];
export type ScanHistoryItem = components["schemas"]["ScanHistoryItem"];
export type TestAlertResponse = components["schemas"]["TestAlertResponse"];
export type ConsentCreate = components["schemas"]["ConsentCreate"];
export type ConsentResponse = components["schemas"]["ConsentResponse"];
export type AccountExportResponse = components["schemas"]["AccountExportResponse"];

export type ErrorCode = components["schemas"]["ErrorCode"];
export type ErrorResponse = components["schemas"]["ErrorResponse"];
export type ReadyResponse = components["schemas"]["ReadyResponse"];

export interface SessionResponse {
  id: string;
  device: string;
  rough_location: string | null;
  created_at: string;
  last_active_at: string;
  expires_at: string;
  is_current: boolean;
}

const DEFAULT_API_BASE_URL =
  typeof window !== "undefined" &&
  window.location.hostname === "localhost" &&
  window.location.port !== "8000"
    ? "http://localhost:8000"
    : "";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE_URL
).replace(/\/+$/, "");

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  errorCode?: ErrorCode | string;

  constructor(status: number, detail: string, errorCode?: ErrorCode | string) {
    super(detail);
    this.status = status;
    this.detail = detail;
    this.errorCode = errorCode;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(apiUrl(path), {
    ...init,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let errorCode: ErrorCode | string | undefined;
    try {
      const data = await res.json();
      if (typeof data?.error_code === "string") {
        errorCode = data.error_code;
      }
      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        detail = data.detail[0].msg;
      }
    } catch {
      // Ignore non-JSON error payloads
    }
    throw new ApiError(res.status, detail, errorCode);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  me: () => request<UserResponse>("/api/auth/me"),
  requestMagicLink: (email: string) =>
    request<{ message: string }>("/api/auth/magic-link", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  verifyOtp: (email: string, code: string) =>
    request<UserResponse>("/api/auth/verify", {
      method: "POST",
      body: JSON.stringify({ email, code }),
    }),
  logout: () =>
    request<{ message: string }>("/api/auth/logout", {
      method: "POST",
    }),
  listSessions: () => request<SessionResponse[]>("/api/auth/sessions"),
  revokeSession: (sessionId: string) =>
    request<{ message: string }>(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),
  revokeAllSessions: () =>
    request<{ message: string; revoked_count: number }>("/api/auth/sessions/revoke-all", {
      method: "POST",
    }),

  listProfiles: () => request<ProfileResponse[]>("/api/profiles"),
  getProfile: (id: string) => request<ProfileResponse>(`/api/profiles/${id}`),
  createProfile: (payload: ProfileCreate) =>
    request<ProfileResponse>("/api/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProfile: (id: string, payload: ProfileUpdate) =>
    request<ProfileResponse>(`/api/profiles/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  verifyProfile: (id: string) =>
    request<ProfileResponse>(`/api/profiles/${id}/verify`, {
      method: "POST",
    }),
  deleteProfile: (id: string) =>
    request<void>(`/api/profiles/${id}`, { method: "DELETE" }),

  listContacts: (profileId: string) =>
    request<ContactResponse[]>(`/api/profiles/${profileId}/contacts`),
  createContact: (profileId: string, payload: ContactCreate) =>
    request<ContactResponse>(`/api/profiles/${profileId}/contacts`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateContact: (contactId: string, payload: ContactUpdate) =>
    request<ContactResponse>(`/api/contacts/${contactId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteContact: (contactId: string) =>
    request<void>(`/api/contacts/${contactId}`, { method: "DELETE" }),
  resendContactVerification: (contactId: string) =>
    request<{ message: string }>(`/api/contacts/${contactId}/resend-verification`, {
      method: "POST",
    }),

  listTags: (profileId?: string) =>
    request<TagResponse[]>(
      profileId ? `/api/tags?profile_id=${encodeURIComponent(profileId)}` : "/api/tags"
    ),
  createTag: (payload: TagCreate) =>
    request<TagResponse>("/api/tags", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTag: (tagId: string, payload: TagUpdate) =>
    request<TagResponse>(`/api/tags/${tagId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  pauseTag: (tagId: string) =>
    request<TagResponse>(`/api/tags/${tagId}/pause`, { method: "POST" }),
  resumeTag: (tagId: string) =>
    request<TagResponse>(`/api/tags/${tagId}/resume`, { method: "POST" }),
  revokeTag: (tagId: string) =>
    request<TagResponse>(`/api/tags/${tagId}/revoke`, { method: "POST" }),
  regenerateTag: (tagId: string) =>
    request<TagResponse>(`/api/tags/${tagId}/regenerate`, { method: "POST" }),

  listScans: (profileId?: string) =>
    request<ScanHistoryItem[]>(
      profileId ? `/api/scans?profile_id=${encodeURIComponent(profileId)}` : "/api/scans"
    ),
  sendTestAlert: (profileId: string) =>
    request<TestAlertResponse>("/api/alerts/test", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId }),
    }),

  recordConsent: (payload: ConsentCreate) =>
    request<ConsentResponse>("/api/consents", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  exportAccount: () => request<AccountExportResponse>("/api/account/export"),
  deleteAccount: () =>
    request<{ status: string; message: string }>("/api/account", {
      method: "DELETE",
    }),
};
