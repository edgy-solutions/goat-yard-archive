# Approval: the sanctioned hosted route to `api.anthropic.com`

**Subject.** The hosted route in `pipeline/common/endpoint_guard.py` to the host
`api.anthropic.com` -- hosted endpoint id `ANTHROPIC`, base URL
`https://api.anthropic.com/v1` -- for approved crops sent to the Claude API by Lane A2 and
Lane B.

**Date.** 2026-11-30.

**Transcribed by.** Lane A1 / session 2102d9d0, from Chris's instruction of 2026-11-30,
quoted verbatim below. **Chris did not type this file.** A1 wrote it from his message, and
that is stated here because an approval record whose provenance is unclear is worth nothing:
a reader must be able to see whose yes this is and how it got here. If the transcription is
wrong, this is the one file to correct. The route refuses the moment the host's name leaves
this text, so correcting it downward closes the route rather than leaving a stale permission
behind.

**Why this record exists separately from the openrouter one.** Lane A2 asked A1 twice to add
this host, relaying Chris's approval of the Claude arms. A1 declined both times: a peer's
relay of an author is not the author, and two relays of one author are still one source. This
record is written from Chris's own message to A1, which is the sentence quoted below.

## The approval, verbatim

> Lane A1 / 2102d9d0. From Chris, in my own words, 30 Nov:
>
> 1. I approve adding api.anthropic.com to the sanctioned hosted route in
>    pipeline/common/endpoint_guard.py, named explicitly beside openrouter.ai, under the same
>    conditions: an approval record named by the caller, a key file outside every repo, the
>    key never logged. Lane A2 and Lane B may send approved crops to the Claude API through
>    it. Write the approval record from this message and cite it.
> 2. Key-file refusals: adopt your fix. Name the basename and the parent directory's depth,
>    not the full path.
> 3. Paths: no mechanism. The record says in prose that it covers /v1/messages and
>    /v1/messages/count_tokens. Do not build count-first enforcement; spend is bounded by
>    each lane's locked ceiling and by the limit on the key.
> 4. Push to main and give Lane A2 and Lane B the new head.

## What this record sanctions

1. Requests from this repository's pipeline code to **`api.anthropic.com`**, through
   `hosted_route()`, with the key read at call time from a file that has no git working tree
   anywhere above it.
2. **Approved crops** sent to the Claude API by **Lane A2 and Lane B**. "Approved" is the
   operative word and is not something this route can check: which crops are approved is
   settled in each lane's own records, by Chris, by looking. This record sanctions the
   destination, not the payload.
3. **Both paths under that host: `/v1/messages` and `/v1/messages/count_tokens`.** This
   sentence is the whole of the path permission -- see the next section for why there is no
   code behind it.

## Paths are prose here, not a mechanism

Chris ruled on 2026-11-30: *"Paths: no mechanism... Do not build count-first enforcement;
spend is bounded by each lane's locked ceiling and by the limit on the key."*

So: the guard authorizes a **host**. It does not inspect, restrict or order the paths a
caller requests under that host, and **no count-first enforcement exists in the code**. A
reviewer checking whether a lane stayed inside this permission reads the lane's run records,
not an assertion in `endpoint_guard.py`.

The reason this costs nothing in data terms is worth stating, because the opposite is easy to
assume: **token counting is not a dry run.** `/v1/messages/count_tokens` takes the same
message body, pictures included, so the crops leave this machine on the counting call exactly
as they do on the paid one. A path restriction would therefore have bounded **spend**, not
egress -- and spend is bounded elsewhere, by each lane's locked ceiling and by the limit set
on the key itself. Anyone reaching for a path mechanism later should know they would be
building a cost control, and should say so rather than describing it as a safety one.

## What it does not sanction

- **Any other provider.** The route is an allow-list. `api.anthropic.com` and
  `openrouter.ai` are the two sanctioned hosts as of this date, each named explicitly, each
  with its own record. A subdomain of a sanctioned host is not sanctioned: a table of hosts
  is not a table of suffixes.
- **E and F.** 192.168.1.179 and 192.168.1.188 remain refused on every door, including this
  one. The hosted route also requires a public address, so a hosted name that resolved onto
  either is refused even if the closed table were emptied.
- **192.168.1.52**, the production corpus, refused whole-host and not a model endpoint.
- **A key inside any checkout.** The key file must be outside every repository. This repo is
  public; a key under a checkout is one `git add .` from being published.
- **Any amount of spend.** This record says a route may be opened. It is not a budget, and it
  does not raise either lane's locked ceiling. Spend is bounded by that ceiling and by the
  limit on the key, which are the two controls Chris named.

  Both of those live outside this module and the guard can see **neither**. A ceiling is a
  registered parameter in a lane's own records, and a registered parameter can move: Lane B
  reports (2026-11-30) that an approval of its own naming "attempt 1, ceiling $0.72" is now
  being read against a registered ceiling of $1.13. That does not make the ruling wrong -- it
  is how spend is bounded here -- but the bound is exactly as strong as each lane's locking
  of its own ceiling, and nothing in `endpoint_guard.py` would notice if that lock slipped.
  Anyone citing this bullet as the reason spend is safe is citing a control in another file,
  which is the file to go and read.
- **Any particular crop.** See item 2 above. An unapproved crop sent through a sanctioned
  host is still an unapproved send, and this file is not a defence for one.
- **A claim that the provider works.** The guard asserts nothing about reachability, models,
  billing, or what the key is good for. Nothing has been called through this route.

## How the guard uses this file

`pipeline/common/endpoint_guard.py` records this path against `api.anthropic.com` in
`HOSTED_ENDPOINTS`. `hosted_route()` refuses unless the caller names **this exact path** and
this file exists, is non-empty, and contains the string `api.anthropic.com`. The caller's
argument is therefore a statement of which sanction it is acting under; the authority is the
table, which is reviewable in one place.

What that check cannot do is tell who wrote this file: anything in the working tree is
writable by whatever is running. The guard against a self-written approval is review of a
committed file in this directory, which is why the provenance line above exists and why this
sentence is in the record rather than only in the code.

## The key's path is not written down

By Chris's ruling of 2026-11-30, the key file's path goes in no file. The guard's refusals
name the file's **basename and its depth** and never its directory, and
`HostedRoute.__repr__` renders it the same way, so a log that captures a failing hosted call
records which file was wrong without recording where keys live. The caller passes the path at
call time; this record does not hold it, and neither does any run header.

## Who changes this

Chris. A1 transcribes; A2 and Lane B consume. Either lane proposing a change to the subject,
the provider, the paths or the key-file rule says so in a report and waits.
