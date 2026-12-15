import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { usePlayerStore } from "../../store/playerStore.js";
import { useTaskStore } from "../../store/taskStore.js";
import { useUIStore } from "../../store/uiStore.js";

describe("Zustand store invariants", () => {
  it("playerStore playbackRate and currentTime remain finite and consistent", () => {
    fc.assert(
      fc.property(
        fc.float({ min: Math.fround(0), max: Math.fround(7200), noNaN: true }),
        fc.constantFrom(0.75, 1, 1.25, 1.5, 2),
        (t, rate) => {
          usePlayerStore.getState().setCurrentTime(t);
          usePlayerStore.getState().setPlaybackRate(rate);
          expect(usePlayerStore.getState().currentTime).toBe(t);
          expect(usePlayerStore.getState().playbackRate).toBe(rate);
        }
      )
    );
  });

  it("taskStore and uiStore maintain tab/task state", () => {
    fc.assert(
      fc.property(fc.constantFrom("dashboard", "workstation", "detail", "config"), fc.string({ maxLength: 20 }), (tab, id) => {
        useUIStore.getState().setActiveTab(tab);
        useTaskStore.getState().setActiveTaskId(id);
        expect(useUIStore.getState().activeTab).toBe(tab);
        expect(useTaskStore.getState().activeTaskId).toBe(id);
      })
    );
  });
});
