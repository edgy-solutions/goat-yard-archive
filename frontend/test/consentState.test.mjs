// Tests for frontend/src/consentState.ts: who is asked to accept the terms (Chris, 2026-12-27).
//   node --test frontend/test/consentState.test.mjs
// Node 22 strips the types from the .ts module. No network.
import { test } from "node:test";
import assert from "node:assert/strict";
import { consentState } from "../src/consentState.ts";

const V = "2026-12-27";
const LOADED = 1_000_000;
const before = LOADED - 5000;
const after = LOADED + 5000;

test("the current version is valid", () => {
  assert.equal(consentState({ unsafeMetadata: { legalTermsVersion: V }, createdAt: before }, LOADED, V), "valid");
});
test("an older version is asked", () => {
  assert.equal(consentState({ unsafeMetadata: { legalTermsVersion: "2026-01-01" }, createdAt: before }, LOADED, V), "ask");
});
test("legalConsentDate alone is asked", () => {
  assert.equal(consentState({ unsafeMetadata: { legalConsentDate: "2026-12-01" }, createdAt: before }, LOADED, V), "ask");
});
test("legalAcceptedAt from an older sign-up is asked", () => {
  assert.equal(consentState({ legalAcceptedAt: before, createdAt: before, unsafeMetadata: {} }, LOADED, V), "ask");
});
test("created in this page load with legalAcceptedAt: record, no box", () => {
  assert.equal(consentState({ legalAcceptedAt: after, createdAt: new Date(after), unsafeMetadata: {} }, LOADED, V), "record");
});
test("created in this page load without legalAcceptedAt is asked", () => {
  assert.equal(consentState({ createdAt: after, unsafeMetadata: null }, LOADED, V), "ask");
});
test("missing createdAt and metadata is asked", () => {
  assert.equal(consentState({ legalAcceptedAt: after }, LOADED, V), "ask");
});
