import { consentToExternalAI } from '../aiPrivacy.js';
const API_BASE = ""; // Relative path leveraging Vite proxy
let csrfToken = null;
let sessionMarker = null;
let sessionGeneration = 0;
export const SESSION_MARKER_KEY = 'sendybuddy-session-marker';

export function clearClientSession() {
  csrfToken = null;
  sessionMarker = null;
  sessionGeneration += 1;
}

async function apiFetch(url, options = {}) {
  const generation = sessionGeneration;
  const headers = new Headers(options.headers || {});
  if (csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(url, { ...options, headers, credentials: "same-origin", cache: "no-store" });
  if (generation !== sessionGeneration) {
    throw new Error("Session changed during the request.");
  }
  if (response.status === 429) {
    const seconds = Number(response.headers.get("Retry-After")) || 60;
    throw new Error("Request limit reached. Try again in " + seconds + " seconds.");
  }
  if (response.status === 401) {
    clearClientSession();
    window.dispatchEvent(new Event("sendybuddy:session-expired"));
  }
  return response;
}

export async function fetchEmails(folder = "inbox", refresh = false, cursor = null) {
  const refreshParam = (refresh ? "&refresh=true" : "") + (cursor ? "&cursor=" + encodeURIComponent(cursor) : "");
  const res = await apiFetch(`${API_BASE}/api/emails?folder=${folder}${refreshParam}`);
  if (!res.ok) throw new Error(`Failed to fetch emails: ${res.statusText}`);
  return res.json();
}

export async function fetchEmailDetail(emailId) {
  const res = await apiFetch(`${API_BASE}/api/emails/${encodeURIComponent(emailId)}`);
  if (!res.ok) throw new Error(`Failed to fetch full email details: ${res.statusText}`);
  return res.json();
}

export async function fetchFolderCounts() {
  const res = await apiFetch(`${API_BASE}/api/folder-counts`);
  if (!res.ok) throw new Error("Failed to fetch folder counts");
  return res.json();
}

async function requestAIConsent(purpose) {
  const generation = sessionGeneration;
  const response = await apiFetch('/auth/status');
  if (!response.ok) throw new Error('Could not check AI privacy settings.');
  const status = await response.json();
  if (generation !== sessionGeneration) throw new Error('Session changed during the request.');
  return consentToExternalAI(status, purpose, (message) => window.confirm(message));
}

export async function processEmail(emailData) {
  const external_ai_consent = await requestAIConsent('analysis');
  const res = await apiFetch(`${API_BASE}/api/process`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...(emailData.id ? { email_id: emailData.id } : { email_data: emailData }), external_ai_consent })
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || `Processing failed: ${res.statusText}`);
  }
  return res.json();
}

export async function reviewAIAction(actionId, decision) {
  if (!['approve', 'dismiss'].includes(decision)) throw new Error('Invalid action decision.');
  const res = await apiFetch(`${API_BASE}/api/ai-actions/${encodeURIComponent(actionId)}/${decision}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: decision === 'approve' ? JSON.stringify({ confirmed: true }) : undefined
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw new Error(typeof error.detail === 'string' ? error.detail : 'Could not review the action.');
  }
  return res.json();
}

export async function fetchTasks(status = null, owner = null) {
  let url = `${API_BASE}/api/tasks`;
  const params = [];
  if (status) params.push(`status=${encodeURIComponent(status)}`);
  if (owner) params.push(`owner=${encodeURIComponent(owner)}`);
  if (params.length) url += `?${params.join("&")}`;

  const res = await apiFetch(url);
  if (!res.ok) throw new Error("Failed to fetch tasks");
  return res.json();
}

export async function updateTask(taskId, updates) {
  const res = await apiFetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates)
  });
  if (!res.ok) throw new Error("Failed to update task");
  return res.json();
}

export async function deleteTask(taskId) {
  const res = await apiFetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: "DELETE"
  });
  if (!res.ok) throw new Error("Failed to delete task");
  return res.json();
}

export async function fetchScheduledMeetings(days = 30) {
  const res = await apiFetch(`${API_BASE}/api/scheduled-meetings?days=${days}`);
  if (!res.ok) throw new Error("Failed to fetch scheduled meetings");
  return res.json();
}

export async function composeDraft(subject, recipient = "", notes = "", length = "medium") {
  const external_ai_consent = await requestAIConsent('compose');
  const res = await apiFetch(`${API_BASE}/api/compose`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject, recipient, notes, length, external_ai_consent })
  });
  if (!res.ok) throw new Error("Failed to generate draft");
  return res.json();
}

async function encodeAttachment(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const chunks = [];
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
  }
  return { name: file.name, content: btoa(chunks.join("")) };
}

export async function sendEmail(payload) {
  const files = payload.attachments || [];
  if (files.length > 10 || files.reduce((total, file) => total + file.size, 0) > 10 * 1024 * 1024) {
    throw new Error("Choose up to 10 files totaling at most 10 MiB.");
  }
  payload = { ...payload, attachments: await Promise.all(files.map(encodeAttachment)) };
  const content = new TextEncoder().encode(JSON.stringify(payload));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", content));
  const storageKey = "pending-send:" + Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
  const requestId = window.sessionStorage?.getItem(storageKey) || crypto.randomUUID();
  window.sessionStorage?.setItem(storageKey, requestId);
  let res = await apiFetch(`${API_BASE}/api/send`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, request_id: requestId })
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    const detail = errorData.detail;
    const notDispatched = detail?.status === 'failed';
    if (res.status === 409 && (notDispatched || (detail?.code === 'already_sent' && window.confirm(
      'An identical message was already confirmed as sent. Do you want to send another copy?')))) {
      const nextId = crypto.randomUUID();
      window.sessionStorage?.setItem(storageKey, nextId);
      res = await apiFetch(`${API_BASE}/api/send`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...payload, request_id: nextId, ...(notDispatched ? {} : { resend_of: detail.operation_id }) })
      });
      if (!res.ok) {
        const failure = await res.json().catch(() => ({}));
        throw new Error(failure.detail?.message || failure.detail || 'Send could not be confirmed. Check Delivery status.');
      }
    } else {
      throw new Error(detail?.message || detail || "Failed to send email");
    }
  }
  const result = await res.json();
  window.sessionStorage?.removeItem(storageKey);
  return result;
}

export async function getAuthStatus() {
  const res = await apiFetch(`${API_BASE}/auth/status`);
  if (!res.ok) throw new Error("Failed to get auth status");
  return res.json();
}

export async function fetchSendOperations() {
  const response = await apiFetch('/api/send-operations');
  if (!response.ok) throw new Error('Delivery status is unavailable.');
  return response.json();
}

export async function fetchActionHistory() {
  const response = await apiFetch('/api/ai-actions');
  if (!response.ok) throw new Error('Action history is unavailable.');
  return response.json();
}

export async function reconcileAction(actionId) {
  const response = await apiFetch(`/api/ai-actions/${encodeURIComponent(actionId)}/reconcile`, { method: 'POST' });
  if (!response.ok) throw new Error('Action outcome could not be verified. No action was repeated.');
  return response.json();
}

export async function reconcileSend(operationId) {
  const response = await apiFetch(`/api/send-operations/${encodeURIComponent(operationId)}/reconcile`, { method: 'POST' });
  if (!response.ok) throw new Error('Gmail outcome could not be verified. No message was resent.');
  return response.json();
}

export async function deleteLocalHistory() {
  const response = await apiFetch('/api/privacy/local-history', {
    method: 'DELETE', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirmed: true })
  });
  if (!response.ok) throw new Error('Local history deletion could not be confirmed. Please retry.');
  try {
    if (window.localStorage?.getItem(SESSION_MARKER_KEY) === sessionMarker) {
      window.localStorage.removeItem(SESSION_MARKER_KEY);
    }
  } catch { /* Backend session revocation still prevents access. */ }
  clearClientSession();
  return response.json();
}

export async function getAuthUrl() {
  const res = await apiFetch(`${API_BASE}/auth/url`, { method: "POST" });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Failed to get auth URL");
  }
  return res.json();
}

export async function getUserProfile() {
  const generation = sessionGeneration;
  const res = await apiFetch(`${API_BASE}/auth/profile`);
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Failed to fetch user profile");
  }
  const profile = await res.json();
  if (generation !== sessionGeneration || profile.authenticated !== true || !profile.csrf_token) {
    throw new Error("No authenticated session.");
  }
  csrfToken = profile.csrf_token;
  sessionMarker = profile.session_marker;
  try {
    if (sessionMarker) window.localStorage?.setItem(SESSION_MARKER_KEY, sessionMarker);
  } catch { /* Session security is still enforced by the backend. */ }
  return profile;
}

export async function recordActivity() {
  const response = await apiFetch('/auth/activity', { method: 'POST' });
  if (!response.ok) throw new Error('Session activity could not be verified.');
}

export async function logoutUser() {
  const res = await apiFetch(`${API_BASE}/auth/logout`, {
    method: "POST"
  });
  if (!res.ok) throw new Error("Failed to log out");
  const result = await res.json();
  try {
    if (sessionMarker && window.localStorage?.getItem(SESSION_MARKER_KEY) === sessionMarker) {
      window.localStorage.removeItem(SESSION_MARKER_KEY);
    }
  } catch { /* Other tabs will be rejected on their next API request. */ }
  clearClientSession();
  return result;
}

export async function moveToTrash(emailIds) {
  const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
  const res = await apiFetch(`${API_BASE}/api/emails/trash`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email_ids: ids })
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Failed to move email to trash");
  }
  return res.json();
}

export async function restoreEmail(emailIds) {
  const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
  const res = await apiFetch(`${API_BASE}/api/emails/restore`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email_ids: ids, target_folder: 'original' })
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Failed to restore email");
  }
  return res.json();
}

export async function deletePermanently(emailIds) {
  const ids = Array.isArray(emailIds) ? emailIds : [emailIds];
  const res = await apiFetch(`${API_BASE}/api/emails/delete-permanent`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email_ids: ids })
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Failed to delete email permanently");
  }
  return res.json();
}


