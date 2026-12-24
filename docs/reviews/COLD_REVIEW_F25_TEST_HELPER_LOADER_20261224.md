# Cold review: the F25 test's helper loader (2026-12-24)

Lane A1 / session 7370ee3e-3254-41ce-beea-77c8cd6edf54

Change: pipeline/scripts/test_ingest_footnotes_f25.py only. ingest.py is untouched.

Why: the test cannot import ingest.py offline. It parses the file with ast and runs only the functions and methods it names.
When F24 (#109) is merged with F25, ingest.py gains helpers that those functions call: close_line_end_hyphens and its
_LINE_END_HYPHEN_RE. On the 0.4.0 trial tree the test then raised NameError and gave 11 failures, though the code was correct.

The loader now also loads each top-level function and `NAME = re.compile(...)` constant that the loaded code refers to by
name. It repeats until nothing new is found. A name is not loaded when:
- the code binds it itself (a parameter or a local variable);
- it is already a stub.

A helper defined twice, a helper whose loading would run code beyond defining it, and a helper that raises while loading
are each a FAIL line. None of them is loaded.

## Review (1 cold review + 1 check of the fixes, per 23o)

Cold reviewer GB, given the code and the intent. Result: no blocker, 2 should-fix, 2 nits. GB ran 13 mutants of the merged
ingest.py, passed as argv[1].

Should-fix, both applied:
1. Code ran at load. Decorators, default arguments and re.compile arguments were run when a helper loaded. GB's mutants
   printed text and read a local file during load, and the run still passed. Now:
   - a helper with a decorator is a FAIL and is not loaded;
   - so is a helper with a call, lambda or `:=` in a default or an annotation;
   - so is a constant whose re.compile has any argument other than literals, re flags, or `|`/`+` of those.
2. Matching was by name only. A top-level def that shared a name with a local variable of the loaded code was loaded. If
   that def was defined twice, it gave a misleading FAIL. Names the loaded code binds itself (parameters, assignment, loop,
   with and except targets, imports, nested defs) are now skipped.

Nits:
- A helper that raised while loading ended the run with a traceback. It is now a FAIL line. Applied.
- These are not loaded: aliases, module dicts and strings, annotated constants, and helpers defined under `if`/`try`. Each
  fails loudly, with NameError in the checks that need it. Accepted and named below.

Check of the fixes (Lane A1): I reran all 13 of GB's mutants.
- m1 to m4 (default, decorator, file read in re.compile, constant built from another) are now each one FAIL line. Nothing
  runs at load and there is no traceback.
- m13 (a local name shared with a twice-defined def) now passes, as it should.
- m5 to m12 give the same results as in GB's report.
No fault was found, so there is no further review (23o).

## Runs (offline: unshare -rn with loopback up, uv venv python)

- The F25 tree's own ingest.py: checks 46, failures 0.
- The merged 0.4.0 trial tree's ingest.py (F24 + F25): checks 46, failures 0. Before this change, 11 failures (NameError).
- Born run, ingest.py before F25 (f27327e): checks 46, failures 32.

## Does NOT solve

- A helper reached only through an alias, a module dict or string, an annotated constant, or a def under `if`/`try` is not
  loaded. The checks that need it fail with NameError: loudly, but for a reason unrelated to footnotes.
- Name-binding is collected over the whole function, nested scopes included. A name that is local only in a nested function
  but global in the outer one is skipped. That shows as NameError, not as a pass.
- The test still runs a copy of ingest.py's functions outside the class and module. It does not prove that the ingest
  entry point calls them.
