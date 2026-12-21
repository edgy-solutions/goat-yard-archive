// Tests for the gathering block's date rule (frontend/src/content/gathering.ts).  No packages needed:
//   node --test worker/gathering.test.mjs   (Node 22.18 or later loads the .ts file by stripping its types)
import { test } from "node:test";
import assert from "node:assert/strict";
import { GATHERING, nextGathering, formatGathering } from "../frontend/src/content/gathering.ts";

const NOW = new Date("2027-01-10T12:00:00-06:00");

test("as shipped there is no date, so the block is hidden", () => {
  assert.deepEqual(GATHERING.dates, []);
  assert.equal(nextGathering(NOW), null);
});

test("the earliest gathering that has not ended is shown, whatever the order listed", () => {
  const dates = ["2027-03-14T19:00:00-05:00", "2027-02-14T19:00:00-06:00", "2026-12-13T19:00:00-06:00"];
  assert.equal(nextGathering(NOW, dates, 60).toISOString(), "2027-02-15T01:00:00.000Z");
});

test("a gathering in progress is still shown until it ends", () => {
  const dates = ["2027-01-10T11:30:00-06:00", "2027-02-14T19:00:00-06:00"];
  assert.equal(nextGathering(NOW, dates, 60).toISOString(), "2027-01-10T17:30:00.000Z");
  assert.equal(nextGathering(NOW, dates, 30).toISOString(), "2027-02-15T01:00:00.000Z"); // ended at 12:00
});

test("only past dates: hidden", () => {
  assert.equal(nextGathering(NOW, ["2026-12-13T19:00:00-06:00"], 60), null);
});

test("a date without a UTC offset, or one that does not parse, is ignored", () => {
  const bad = ["2027-02-14T19:00:00", "2027-02-14", "next Sunday", "2027-02-30T19:00:00-06:00x", 42, null];
  assert.equal(nextGathering(NOW, bad, 60), null);
  assert.equal(nextGathering(NOW, [...bad, "2027-02-14T19:00Z"], 60).toISOString(), "2027-02-14T19:00:00.000Z");
});

test("the date is written in the gathering's own time zone, with its label", () => {
  const s = formatGathering(new Date("2027-02-15T01:00:00Z"), "America/Chicago", "Central Time");
  for (const part of ["Sunday", "February 14, 2027", "7:00", "PM", "Central Time"]) assert.ok(s.includes(part), `${part} in ${s}`);
  // A second zone for the same instant: the machine's own zone can equal at most one of the two, so a formatter
  // that ignores the zone fails here wherever the test runs (in Central Time the first case alone cannot see it).
  const t = formatGathering(new Date("2027-02-15T01:00:00Z"), "Asia/Tokyo", "Japan Time");
  for (const part of ["Monday", "February 15, 2027", "10:00", "AM", "Japan Time"]) assert.ok(t.includes(part), `${part} in ${t}`);
});
