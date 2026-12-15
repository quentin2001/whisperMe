import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { findActiveSegmentIndex, formatDuration, formatTime, parseTimestampToSeconds } from "../../utils/format.js";
import { isTaskActive, validatePodcastUrl } from "../../utils/validation.js";

describe("format & validation properties", () => {
  it("formatTime produces valid MM:SS or HH:MM:SS for non-negative numbers", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 360000 }), (sec) => {
        const out = formatTime(sec);
        expect(out).toMatch(/^(\d{2,}:)?\d{2}:\d{2}$/);
        expect(parseTimestampToSeconds(out)).toBe(sec);
      })
    );
  });

  it("findActiveSegmentIndex matches O(P) oracle on sorted non-overlapping segments", () => {
    fc.assert(
      fc.property(
        fc.array(fc.integer({ min: 1, max: 60 }), { minLength: 1, maxLength: 40 }),
        fc.integer({ min: 0, max: 3000 }),
        (durations, t) => {
          let cursor = 0;
          const items = durations.map((d, idx) => {
            const seg = { id: `p${idx}`, start_time: cursor, end_time: cursor + d };
            cursor += d + 1;
            return seg;
          });
          let oracle = -1;
          for (let i = items.length - 1; i >= 0; i--) {
            if (items[i].start_time <= t) {
              oracle = t <= items[i].end_time + 0.35 ? i : -1;
              break;
            }
          }
          expect(findActiveSegmentIndex(items, t)).toBe(oracle);
        }
      )
    );
  });

  it("validatePodcastUrl rejects private/loopback hosts and non-http protocols", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("localhost", "127.0.0.1", "10.0.0.5", "192.168.1.10", "172.16.0.1"),
        (host) => {
          expect(validatePodcastUrl(`http://${host}/feed`).valid).toBe(false);
        }
      )
    );
    expect(validatePodcastUrl("file:///etc/passwd").valid).toBe(false);
    expect(validatePodcastUrl("https://www.xiaoyuzhoufm.com/episode/abc").valid).toBe(true);
  });

  it("isTaskActive matches the 5 active pipeline statuses and formatDuration handles numbers", () => {
    fc.assert(
      fc.property(fc.constantFrom("pending", "downloading", "transcribing", "diarizing", "summarizing"), (s) => {
        expect(isTaskActive(s)).toBe(true);
      })
    );
    expect(isTaskActive("completed")).toBe(false);
    expect(isTaskActive("failed")).toBe(false);
    expect(formatDuration(65)).toBe("01:05");
  });
});
