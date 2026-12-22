# Approval: the sanctioned hosted route to `openrouter.ai`

**Subject.** The hosted route in `pipeline/common/endpoint_guard.py` to the host
`openrouter.ai` -- hosted endpoint id `OPENROUTER`, base URL
`https://openrouter.ai/api/v1` -- for Lane A2's hosted arms.

**Date.** 2026-11-30.

**Transcribed by.** Lane A1 / session 2102d9d0, from Chris's instruction of 2026-11-30,
quoted verbatim below. **Chris did not type this file.** A1 wrote it from his message, and
that is stated here because an approval record whose provenance is unclear is worth nothing:
a reader must be able to see whose yes this is and how it got here. If the transcription is
wrong, this is the one file to correct. The route refuses the moment the host's name leaves
this text, so correcting it downward closes the route rather than leaving a stale permission
behind.

## The approval, verbatim

> Lane A1 / 2102d9d0 - Lane A2's hosted arms are blocked: the shared guard refuses
> openrouter.ai, and main is still 44e4959. Add a sanctioned hosted route to
> pipeline/common/endpoint_guard.py on main: refused by default; allowed only when the
> caller names an approval record and a key-file path outside every repo; the key is read at
> call time and never logged. E and F stay closed. Born-test it, push, and tell Lane A2 the
> head.

## What this record sanctions

1. Requests from this repository's pipeline code to **`openrouter.ai`**, through
   `hosted_route()`, with the key read at call time from a file that has no git working tree
   anywhere above it.
2. Lane A2's hosted arms as the named purpose. The guard does not enforce which lane calls
   it -- a caller's `purpose` string is a label, not a credential -- so this sentence is the
   record of intent and not a mechanism.

## What it does not sanction

- **Any other provider.** The route is an allow-list: a provider that is not in
  `HOSTED_ENDPOINTS` is refused, and adding one is an edit to that table plus its own
  approval record.
- **E and F.** "E and F stay closed" is in the instruction above. 192.168.1.179 and
  192.168.1.188 remain refused on every door, including this one, and the hosted route adds
  a public-address requirement so a hosted name that resolved onto either is refused even if
  the closed table were emptied.
- **192.168.1.52**, the production corpus, which is refused whole-host and is not a model
  endpoint at all.
- **A key inside any checkout.** The key file must be outside every repository. This repo is
  public; a key under a checkout is one `git add .` from being published.
- **Spend.** This is not a budget. It says a route may be opened, not how many tokens may go
  through it. A ceiling is priced by a registered parameter elsewhere, not here.
- **A claim that the provider works.** The guard asserts nothing about reachability, models,
  billing or what the key is good for.

## How the guard uses this file

`pipeline/common/endpoint_guard.py` records this path against `openrouter.ai` in
`HOSTED_ENDPOINTS`. `hosted_route()` refuses unless the caller names **this exact path** and
this file exists, is non-empty, and contains the string `openrouter.ai`. The caller's
argument is therefore a statement of which sanction it is acting under; the authority is the
table, which is reviewable in one place.

What that check cannot do is tell who wrote this file: anything in the working tree is
writable by whatever is running. The guard against a self-written approval is review of a
committed file in this directory, which is why the provenance line above exists and why this
sentence is in the record rather than only in the code.

## Who changes this

Chris. A1 transcribes; A2 consumes. Either lane proposing a change to the subject, the
provider or the key-file rule says so in a report and waits.
