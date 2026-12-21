// The outage banner carries the "tell me when it is back" box (Chris, 2026-12-20: "add the 'tell me when it is
// back' sign-up box in #13, using the back_online form ... The box must work when /api is down, so it may depend
// only on the Worker and Kit"), and shows only when sign-up is open (Chris, 2026-12-20: "The 'Want to know
// when it is back?' box is hidden unless sign-up is configured and the back_online form exists. No box may
// accept an address that goes nowhere.").
// Source assertions, with comments stripped first so a comment cannot satisfy them. Each pattern is first
// checked to be present where it must be, so a renamed anchor fails loudly and never passes on nothing.
// Run: node --test frontend/test/outageBanner.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const here = new URL(".", import.meta.url);
const read = (p) => readFileSync(new URL(p, here), "utf8");
const stripComments = (s) => s.replace(/\{\/\*[\s\S]*?\*\/\}/g, "").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

const app = stripComments(read("../src/App.tsx"));
const box = stripComments(read("../src/components/UpdatesBox.tsx"));
const updatesPage = stripComments(read("../src/pages/Updates.tsx"));
const HEADING = "Want to know when it is back?";

function bannerBlock() {
  const start = app.indexOf("errorKind === 'backend_unavailable' && (");
  assert.ok(start >= 0, "the outage banner's opening condition is not in App.tsx");
  const end = app.indexOf("{error && (errorKind", start);
  assert.ok(end > start, "the block after the outage banner is not found");
  return app.slice(start, end);
}

test("the outage banner holds the back_online sign-up box, with its heading inside the box", () => {
  const block = bannerBlock();
  const tag = block.match(/<UpdatesBox\b[^>]*\/>/);
  assert.ok(tag, "no <UpdatesBox .../> in the outage banner");
  assert.match(tag[0], /\blist="back_online"/);
  assert.match(tag[0], new RegExp(`\\bheading="${HEADING.replace(/[?]/g, "\\?")}"`));
  // The heading text appears in the banner only as the box's prop, so it hides with the box.
  assert.equal(block.split(HEADING).length - 1, 1, "the heading must not also be written outside the box");
  assert.match(app, /^import UpdatesBox from '\.\/components\/UpdatesBox';$/m);
});

test("the box appears nowhere else as back_online (one placement for Lane A1 to review)", () => {
  assert.equal((app.match(/<UpdatesBox\s+list="back_online"/g) || []).length, 1);
});

test("the box calls only the Worker's sign-up route: two fetches (ask, sign up), both to /api/updates/subscribe", () => {
  const fetches = box.match(/\bfetch\s*\(/g) || [];
  assert.equal(fetches.length, 2, "UpdatesBox makes exactly two requests: is it open, and sign up");
  const targets = box.match(/\bfetch\s*\(\s*[`'][^`']*[`']/g) || [];
  assert.equal(targets.length, 2, "each fetch names its address as a literal");
  for (const t of targets) assert.match(t, /fetch\s*\(\s*[`']\/api\/updates\/subscribe(\?list=\$\{encodeURIComponent\(list\)\})?[`']$/, t);
  // Nothing that needs the cluster or another service: no sign-in token, no analytics, no other address.
  for (const banned of [/getToken/, /useAuth/, /posthog/i, /https?:\/\//, /TUNNEL/]) {
    assert.doesNotMatch(box, banned, `UpdatesBox must not use ${banned}`);
  }
});

test("the box renders nothing until the Worker answers open, and the check fails closed", () => {
  assert.match(box, /useState<boolean \| null>\(null\)/, "the box must start as 'still asking', not open");
  const gate = box.indexOf("if (open !== true)");
  const form = box.indexOf("<form");
  assert.ok(gate >= 0 && form > gate, "the open check must come before the form is rendered");
  const gated = box.slice(gate, box.indexOf("return (", gate));
  assert.match(gated, /return open === false && closedNote \? <p[^>]*>\{closedNote\}<\/p> : null;/);
  assert.doesNotMatch(gated, /<form|<input|heading/, "nothing of the form or heading while not open");
  // Open only on 200 {"status":"open"}; anything else, including a thrown fetch, is closed.
  assert.match(box, /return res\.status === 200 && body\?\.status === 'open';/);
  const ask = box.slice(box.indexOf("export async function signUpOpen"), box.indexOf("export async function subscribe"));
  assert.match(ask, /catch \{\s*return false;\s*\}/);
  assert.equal((box.match(/setOpen\(/g) || []).length, 1, "only the Worker's answer sets open");
});

test("the Email Updates page shows a plain note, never a form, when sign-up is not open", () => {
  assert.match(updatesPage, /<UpdatesBox\s+list="updates"\s+closedNote="[^"]+"\s*\/>/);
});

test("the gathering block shows a plain note, never a form, when gathering sign-up is not open", () => {
  const gathering = stripComments(read("../src/components/GatheringBlock.tsx"));
  assert.match(gathering, /<UpdatesBox\s+list="gathering"\s+closedNote="[^"]+"\s*\/>/);
});
