export function formatTime(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds)) || Number(seconds) < 0) return "00:00";
  const total = Math.floor(Number(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export function parseTimestampToSeconds(str) {
  const parts = String(str || "").split(":").map(Number);
  if (parts.some(Number.isNaN)) return 0;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return parts[0] || 0;
}

export function formatDuration(val) {
  if (val == null || val === "") return "00:00";
  if (typeof val === "number") return formatTime(val);
  const str = String(val).trim();
  if (/^\d+(\.\d+)?$/.test(str)) return formatTime(Number(str));
  return str;
}

export function formatRelativeDate(dateStr) {
  if (!dateStr) return "";
  return String(dateStr).slice(0, 10);
}

export function findActiveSegmentIndex(items, currentTime) {
  if (!Array.isArray(items) || items.length === 0) return -1;
  let lo = 0;
  let hi = items.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const start = items[mid].start_time ?? items[mid].start ?? 0;
    if (start <= currentTime) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  if (ans < 0) return -1;
  const seg = items[ans];
  const end = seg.end_time ?? seg.end ?? Infinity;
  return currentTime <= end + 0.35 ? ans : -1;
}
