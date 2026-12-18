import { describe, expect, it } from "vitest";
import type { Hearing } from "./types";
import { groupByDate, nextUp, sortByTime, timeMinutes, withScheduled } from "./hearings";

const h = (over: Partial<Hearing>): Hearing => ({
  id: 1,
  chamber: "Senate",
  committee: "Banking",
  chair: null,
  time: "10:00 AM ET",
  building: null,
  room: null,
  topic: null,
  details: null,
  witnesses: [],
  cancelled: false,
  changes: [],
  link: null,
  ...over,
});

describe("timeMinutes / sortByTime", () => {
  it("sorts by clock time, not text", () => {
    const list = [h({ id: 1, time: "2:30 PM ET" }), h({ id: 2, time: "9:30 AM ET" }), h({ id: 3, time: "TBD" }), h({ id: 4, time: "12:00 PM ET" })];
    expect(sortByTime(list).map((x) => x.id)).toEqual([2, 4, 1, 3]);
  });
  it("handles noon and midnight", () => {
    expect(timeMinutes("12:00 PM ET")).toBe(720);
    expect(timeMinutes("12:15 AM")).toBe(15);
    expect(timeMinutes("10:00 a.m.")).toBe(600);
  });
});

describe("nextUp", () => {
  const day = sortByTime([h({ id: 1, time: "9:30 AM ET" }), h({ id: 2, time: "2:30 PM ET" })]);
  it("shows a hearing that started recently as happening now", () => {
    const r = nextUp(day, 10 * 60);
    expect(r.hearing?.id).toBe(1);
    expect("live" in r && r.live).toBe(true);
  });
  it("moves on once a hearing is long past", () => {
    expect(nextUp(day, 13 * 60).hearing?.id).toBe(2);
  });
  it("says the day is done in the evening", () => {
    const r = nextUp(day, 20 * 60);
    expect(r.hearing).toBeNull();
    expect("allDone" in r && r.allDone).toBe(true);
  });
  it("skips cancelled hearings", () => {
    expect(nextUp([h({ id: 1, time: "9:30 AM ET", cancelled: true }), h({ id: 2, time: "11:00 AM ET" })], 8 * 60).hearing?.id).toBe(2);
  });
});

describe("withScheduled", () => {
  it("fills future days only, and only when nothing is recorded for them", () => {
    const recorded = [h({ id: 1, date: "2026-12-18" }), h({ id: 2, date: "2026-12-21" })];
    const scheduled = [h({ id: 1, date: "2026-12-17" }), h({ id: 5, date: "2026-12-21" }), h({ id: 6, date: "2026-12-22" })];
    const out = withScheduled(recorded, scheduled, "2026-12-18");
    expect(out.map((x) => `${x.date}:${x.id}:${x.scheduled ? "s" : "r"}`)).toEqual([
      "2026-12-18:1:r",
      "2026-12-21:2:r",
      "2026-12-22:6:s",
    ]);
  });
  it("groups by date sorted by time", () => {
    const g = groupByDate([h({ id: 1, date: "2026-12-22", time: "2:00 PM" }), h({ id: 2, date: "2026-12-22", time: "9:00 AM" })]);
    expect(g.get("2026-12-22")!.map((x) => x.id)).toEqual([2, 1]);
  });
});
