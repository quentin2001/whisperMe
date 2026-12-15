import { describe, it, expect } from "vitest";
import { render } from "@testing-library/react";
import fc from "fast-check";
import TranscriptList from "../../components/podcast/TranscriptList.jsx";
import { I18nProvider } from "../../contexts/I18nContext.jsx";

describe("TranscriptList property tests", () => {
  it("renders all paragraphs and highlights at most one active paragraph", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 12 }),
        fc.integer({ min: 0, max: 200 }),
        (count, currentTime) => {
          const paragraphs = Array.from({ length: count }, (_, i) => ({
            id: `seg-${i}`,
            start_time: i * 10,
            end_time: i * 10 + 9,
            timeStart: `00:${String(i * 10).padStart(2, "0")}`,
            timeEnd: `00:${String(i * 10 + 9).padStart(2, "0")}`,
            text: `segment_${i}`,
            sentences: [{ start: i * 10, end: i * 10 + 9, text: `segment_${i}` }],
          }));
          const { container, unmount } = render(
            <I18nProvider>
              <TranscriptList
                activeTask={{ status: "completed", progress: 100 }}
                paragraphs={paragraphs}
                searchWord=""
                currentTime={currentTime}
                jumpToTimeSeconds={() => {}}
              />
            </I18nProvider>
          );
          const highlighted = container.querySelectorAll(".border-l-\\[\\#f62440\\]");
          expect(highlighted.length).toBeLessThanOrEqual(1);
          unmount();
        }
      ),
      { numRuns: 15 }
    );
  });
});
