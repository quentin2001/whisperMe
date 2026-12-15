import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";

describe("mockData.json demo contract", () => {
  it("contains valid MOCK_TASKS array with required summary/metadata fields", () => {
    const jsonPath = path.resolve(process.cwd(), "public/mockData.json");
    const raw = JSON.parse(fs.readFileSync(jsonPath, "utf-8"));
    expect(Array.isArray(raw.MOCK_TASKS)).toBe(true);
    expect(raw.MOCK_TASKS.length).toBeGreaterThan(0);
    for (const task of raw.MOCK_TASKS) {
      expect(typeof task.id).toBe("string");
      expect(typeof task.title).toBe("string");
      expect(typeof task.status).toBe("string");
    }
  });
});
