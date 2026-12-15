export const ACTIVE_TASK_STATUSES = new Set([
  "pending",
  "downloading",
  "transcribing",
  "diarizing",
  "summarizing",
]);

export function isTaskActive(status) {
  return ACTIVE_TASK_STATUSES.has(status);
}

export function validatePodcastUrl(raw) {
  const clean = String(raw || "").trim();
  if (!clean) return { valid: false, reason: "empty" };
  let parsed;
  try {
    parsed = new URL(clean);
  } catch {
    return { valid: false, reason: "invalid_url" };
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return { valid: false, reason: "unsupported_protocol" };
  }
  const host = parsed.hostname.toLowerCase();
  if (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "0.0.0.0" ||
    host === "::1" ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    /^10\./.test(host) ||
    /^192\.168\./.test(host) ||
    /^172\.(1[6-9]|2\d|3[01])\./.test(host)
  ) {
    return { valid: false, reason: "private_host" };
  }
  return { valid: true, url: clean };
}
