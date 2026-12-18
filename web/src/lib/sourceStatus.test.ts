import { describe, expect, it } from "vitest";
import { staleSources } from "./sourceStatus";

const now = new Date("2026-12-18T18:00:00Z");

describe("staleSources", () => {
  it("is quiet while every source checked in recently", () => {
    expect(staleSources({ house: { lastOk: "2026-12-18T16:00:00Z" }, senate: { lastOk: "2026-12-18T13:00:00Z" } }, now)).toEqual([]);
  });
  it("flags a source that hasn't succeeded in over 6 hours", () => {
    expect(staleSources({ senate: { lastOk: "2026-12-18T10:00:00Z", error: "timeout" } }, now)).toEqual([
      { source: "senate", since: "2026-12-18T10:00:00Z" },
    ]);
  });
  it("flags a source that never succeeded, and ignores a missing file", () => {
    expect(staleSources({ senate: { error: "x" } }, now)).toEqual([{ source: "senate", since: null }]);
    expect(staleSources(null, now)).toEqual([]);
  });
});
