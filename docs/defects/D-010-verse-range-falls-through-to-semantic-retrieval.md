# D-010 — a verse range falls through to semantic retrieval and comes back as a refusal about other books

**Reported**: 2026-11-29 by Chris — *"a verse range fails to look up. `num 6:4` and `num 6:5`
each work; `num 6:4-5` does not."*

**Reported as `D-008`. It is registered here as `D-010`, and the renumbering is the
first thing this file has to say.** `D-008` was already taken, by
[the viewer opening on the page before the citation](D-008-viewer-opens-on-the-page-before-the-citation.md),
which is fixed by `be5d916` and **ships in this same 0.3.4**. Two defects under one number
in one release is not a filing inconvenience: `docs/releases/RELEASE_0.3.4.md`'s acceptance
table would have carried two `D-008` rows for an operator to tell apart, and
`backend/printed_pages.py:76` already uses `D-008` in the viewer sense inside the same
`backend/` tree the new code lives in. `D-010` is the next free number.
**If Chris wants the number he used, the alias is here and the rename is one `sed`.**

**Fixed**: `release-0.3.4`, commit `e6e5878` (committed under the reported number; renamed
to `D-010` immediately after, in the commit that adds this file).

---

## What a reader saw

Measured on gya-test on 2026-11-29 **before a line was changed**, against the backend
digest 0.3.3 pins and prod runs (`sha256:2fce1e34…`):

| query | chunks | from Numbers | `refused` |
|---|---|---|---|
| `num 6:4` | 1 — `NUMBERS 6:4`, verified, `[Vol 1, p. 818]` | 1 | false |
| `num 6:4-5` | **12** | **0** | **true** |
| `num 6` | 12 | 0 | true |
| `num 6:27-7:3` | 12 | 0 | true |

The twelve for `num 6:4-5` were Exodus 23:5, Exodus 38:24, Genesis 18:28, Genesis 25:13,
Leviticus 15:1, Luke 9:50, Mark 10 and Matthew 18:4.

So the failure is a **wrong result** — not an error, and not an empty one. And because it
returns `refused: true` with the stock regret sentence, the reader is told something false:
that the extracts do not support an answer about Numbers 6:4-5. Gill comments on both
verses. The commentary was in the corpus the whole time.

**This is the failure mode the project's own rule exists to prevent**: an empty result from
a claimed region is an error, and a refusal is a claim about Gill, not about the parser.

## Where it was

`backend/gill_search.py:219`, one expression:

```python
ref_match = re.fullmatch(
    r'\s*((?:\d\s*)?[A-Za-z]+)\.?\s+(\d+(?:[:.]\d+)?)\s*', ref_source)
```

The verse group admits `6` or `6:4` and has **no range alternative**. `num 6:4-5` therefore
fails the `fullmatch` outright, and the function falls through to hybrid semantic retrieval
**over the literal string** `"num 6:4-5"` — which answers a question nobody asked, using a
reference as if it were prose.

## The second defect, in the same region, not in the report

`num 6` **did** satisfy that regex. It became `canonical_ref = "NUMBERS 6"` and was handed
to an **equality** filter on `verse_ref`. Every chunk carries a verse — `"NUMBERS 6:4"` —
so the filter matched nothing, and the code fell back to hybrid under this comment:

> the user still gets relevant content instead of an empty response

Measured, that "relevant content" was eight other books and a refusal. The fallback was
never a safety net; it was **an unverified claim in a comment**, and comments do not get
measured. It is removed. A reference query that finds nothing is an **absence** and is
reported as one.

## The fix

- **`backend/verse_ref_query.py`** (new) — the parse, pure, no Weaviate import, so it is
  testable without a cluster. **Three outcomes instead of two**: not a reference (`None`) /
  a reference (`VerseQuery`) / a reference we will not serve (`VerseQueryRefused`, carrying
  a `kind` and a reader-facing message). Hyphen, en dash, em dash, minus, figure and
  non-breaking hyphens, with or without spaces.
- **`backend/gill_search.py`** — `Filter.any_of` over **exact equals**, never
  `contains_any`: `verse_ref` is a text property, so `contains_any` token-matches and
  `"NUMBERS 6:4"` would also pull 6:40 through 6:49. `direct_limit = max(limit,
  len(ref_order))`, so a range is never truncated by the default page size.
- **Order** — applied in `gill_search` as well as in `main.py`. Measured: the patched
  lookup returned `NUMBERS 6:5` **before** `6:4`, because `fetch_objects` returns its own
  order. `main.py` sorted, so the API was already right, but this function's contract is
  *"each verse in order"* and any other caller would have got Weaviate's order. One rule
  (`verse_sort_key`) at both layers; it is stable, so the second sort re-affirms the first
  instead of competing with it.
- **`backend/main.py`** — two **declared** response fields, so consumers branch on a
  deterministic signal and never on answer text: `unsupported_query` (the refusal kind) and
  `range_verses_without_commentary`.

### Scope, stated

**Served**: a single verse (unchanged), and an in-chapter range up to
`RANGE_MAX_VERSES = 12` — named after and checked against `main.py`'s `limit=12` in the
same run, so the cap cannot drift from the caller.

**Refused by name**, with a reader-facing message and `unsupported_query` set:

| query | `unsupported_query` |
|---|---|
| a whole chapter, `num 6` | `chapter` |
| crossing chapters, `num 6:27-7:3` | `cross_chapter` |
| descending, `num 6:5-4` | `descending` |
| over the cap | `too_long` |

None of them is silent, which is the half of Chris's report that was not about the range:
*"if those are out of scope, they fail with a clear message, not silently."*

## How it is held

- `backend/test_verse_ref_query.py` — 40 checks, 7 mutation arms, `EXPECTED_CHECKS` pinned.
- `evals/accept_0_3_3.py` **item 5b** — serves both queries against the cluster and FAILs
  on wrong or reordered refs, `refused` on a served range, a declared `unsupported_query`
  on a served range, a duplicated `chunk_id`, a missing citation, a chapter that does not
  name its kind, any evidence on a refused query, the stock regret sentence, or any D-006
  signature. A 429 or probe fault is a **run-level abort**, never spliced into a pass.
- `evals/test_accept_0_3_3.py` — 56 checks, including **the defect as measured** as a
  fixture (the twelve wrong-book chunks plus the stock sentence, which must FAIL the gate)
  and a `MUT-ORDER` arm that neutralises the order comparison and requires the reversed
  range to then pass.
- Integration probe through the real `search_gill` entry point against gya-test
  (`.54`/`.53`) — 18 checks, 0 failures.

## What this does NOT solve

- A cross-chapter range and a whole chapter still return no commentary. They now refuse
  **by name**, which is a different thing from being supported.
- `RANGE_MAX_VERSES = 12` is the caller's page size, not a judgement about how long a range
  a reader might want. A 13-verse range refuses as `too_long`.
- `range_verses_without_commentary` is declared and populated, but **no frontend reads it
  yet** — so a range with a gap in the corpus is honest in the API and invisible in the UI.
- The cap and the refusal kinds are asserted against `main.py` and `verse_ref_query.py` in
  the same run. They are **not** asserted against the frontend, which has no copy of either.
- Item 5b has run against fixtures, including the defect as measured. **Its first run
  against a live cluster is Chris's gya-test acceptance.**
- Nothing here was deployed. Build `46226059982` predates the fix and must not be rolled
  out.
