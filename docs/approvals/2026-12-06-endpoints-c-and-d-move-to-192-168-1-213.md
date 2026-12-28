# Ruling: endpoints C and D move to `192.168.1.213`; `192.168.1.169` is refused

**Subject.** Where the shared Ollama server is, after the power cut of 2026-12-06; how each
lane adopts that fact; and what a run record must store about the address it used. Enforced
in code by `pipeline/common/endpoint_guard.py` on `main` at commit `a817c76`.

**Date.** 2026-12-06. Chris gave this in two messages, both quoted below in full.

**Transcribed by.** Lane A1 / session 2102d9d0, from Chris's messages of 2026-12-06.
**Chris did not type this file.** A1 wrote it from his words, and that is stated here because
an approval record whose provenance is unclear is worth nothing: a reader must be able to see
whose ruling this is and how it got here. If the transcription is wrong, this is the one file
to correct.

**Why it is recorded at all.** The first message ends "Record this message word for word as
the ruling." It is recorded word for word, and the second message is recorded the same way
beside it, because the two are one regime: the first says where the machine is and how to
adopt it, the second says which files must be made to agree with it.

**A note on provenance that applies to every record in this directory.** Every commit in this
repository is authored `Chris Nogradi <cnogradi@gmail.com>`, because that is the machine's git
identity, and that includes commits written by an agent. `a817c76` is one of those: A1 wrote
it. The `Co-Authored-By: Claude …` trailer is what distinguishes an agent-written commit here,
and it is present on `a817c76`. So the repository can establish *that* an agent wrote a
commit; it cannot establish *whose words* that commit reports. That is this file's job, and it
is why the quotations below are verbatim rather than summarised.

---

## Ruling 1, verbatim

> From Chris, directly, 6 Dec:
>
> After a power cut the shared Ollama server (endpoint C, and D on port 11435) is at
> 192.168.1.213. I reserved it there in OPNsense and confirmed it answers as Ollama 0.40.21.
> 192.168.1.169 now belongs to a network switch and another device. Nothing is ever to be sent
> to .169 again; this replaces any earlier rule of mine that named .169. Lane A1's commit
> a817c76 on main carries this in the shared guard and is correct.
>
> How to adopt it: do not merge and do not edit the guard. Load A1's guard file from a clean
> checkout of main at a817c76, and check its exact bytes against a fixed sha256 written in your
> lock before importing it, as Lane A2 does. Your own older copy of the guard is retired from
> use. If your branch's copy allows .169, it must not be the one your runs load.
>
> From now on every run record stores the real address it sent to, as well as the endpoint
> letter. Never rebuild a past run's address from the letter.
>
> Record this message word for word as the ruling. Then proceed with your queue.

`RULING_1_SHA256` in the sidecar beside this file is taken over the text above with its
leading `> ` removed. Read that hash for what it is: see the note under the two rulings.

## Ruling 2, verbatim

> Lane A1 / 2102d9d0. From Chris:
>
> 1. Section 9d: do not touch the guard file. Fix the register instead. Update gpu-servers.md
>    on main to record that endpoints C and D moved from 192.168.1.169 to 192.168.1.213 on 6
>    Dec after a power cut, reserved in OPNsense, and that .169 now belongs to a switch and is
>    refused. That makes the guard's citation true again without changing a byte of the guard,
>    so no lane's pin breaks. Lane B is waiting for exactly this.
> 2. The seven pipeline/reextract scripts that fall back to .169 when OLLAMA_HOST is unset:
>    they are yours, on main. Remove the default so an unset address fails loudly, and route
>    them through the guard. Born-test: unset address refuses; .169 refuses. This does not
>    touch the guard file either.
> 3. Your census missed tables under other names. Search main once more for any
>    address-to-endpoint mapping by any name, and list what you find.
> 4. I have confirmed the address to Lanes A2, A3 and B myself. Agreed on the principle: a
>    ruling that changes where data is sent reaches each lane from me directly, and my git
>    identity stays as it is.

---

## What a lane needs from this file in order to act

**The address.** C is `http://192.168.1.213:11434`, D is `http://192.168.1.213:11435`. Two
ports on one host; the ids survived the move and the address did not.

**The adoption procedure, as ruled: do not merge and do not edit the guard.** Load
`pipeline/common/endpoint_guard.py` from a clean checkout of `main` at `a817c76`, check its
bytes against a sha256 fixed in your own lock, and import it only if they match. An older
branch copy of the guard is retired from use, and if your branch's copy allows `.169` it must
not be the one your runs load.

**The bytes, for cross-checking a lock — not as a substitute for writing your own pin.**

| what | value |
|---|---|
| commit | `a817c76` on `main` |
| blob | `728e70513bcee532e505121b5e283ec7352e4f58` |
| sha256 of the file's bytes | `8316a81808c3b0f86d03ccdaeca355c083e771d41e3f40d69281abd9169724d1` |

Measured twice from different directions: Lane A2 computed the sha256 in its own clean
checkout and sent it to A1 with its addendum; A1 verified the same value against
`git cat-file` in a separate worktree. Two measurements of one artifact by two lanes, which is
corroboration only to the extent that the two checkouts are independent -- they are both of
`main` at the same commit, so what this pair rules out is a local edit in one tree, not a
wrong commit.

**The run-record rule.** Every run record stores the real address it sent to, as well as the
endpoint letter. Never rebuild a past run's address from the letter. A record written before
2026-12-06 that stores `.169` is correct for the run it describes; the letter is what moved.

**What `.169` is now.** Refused by name in `REFUSED_DESTINATIONS`, whole host and every port,
including the two ports C and D used to answer on. This supersedes any earlier rule of Chris's
that named `.169`, including the endpoint-D assignment given to the lanes. It is refused *by
name* rather than merely left out of the allow-list because the two refusals carry different
messages, and an operator arriving from a stale config needs to be told the address changed
hands.

---

## A1's record of action under this ruling

Listed so a lane can see what has and has not happened. This section is A1's log, **not part
of the ruling**, and the ruling above governs where the two differ.

| item | state | where |
|---|---|---|
| the guard itself | done before the ruling was given, and confirmed correct by it | `a817c76` on `main`, born-test 33/33 |
| Ruling 2 item 1 -- the register | done | `C:\Users\cnogr\git\gpu-servers.md`, edited in place, 42354 -> 44477 bytes. It is a loose file in no git repository, so "on main" could not be executed literally; A1 edited the register the guard cites and Lane B reads, and did **not** add it to `main`, because adding it is a separate proposal of A1's that Chris has not approved. |
| Ruling 2 item 2 -- the seven scripts | done | `4023b48` on `main`: `pipeline/reextract/ollama_endpoint.py` plus a 15-check born-test, all five mutations caught. `endpoint_guard.py` is byte-identical, blob still `728e7051`, so no lane's pin breaks. Six scripts in the same directory still default to `192.168.1.179` (endpoint E, closed); that remainder is outside item 2's scope and is pinned by name and count in the born-test rather than hidden. |
| Ruling 2 item 3 -- the census | done | On `main`, by structure, by name and by proximity, the guard is the only address-to-endpoint mapping. Each probe was proved to fire where the structure exists before being trusted to report zero. `ENDPOINT_IDS` in `run_header.py`, which Lane B found, is real but is not tracked on `main`. |
| Ruling 2 item 4 | nothing required of A1 | Chris confirmed the address to A2, A3 and B himself. |

## Known divergence, recorded rather than fixed

`endpoint_guard.py`'s docstring cites `gpu-servers.md` as the authority for the endpoint
assignments. Between the move and the register edit, the register did not support the rows the
guard cited. The register has now been corrected, which is what Ruling 2 item 1 is for: the
citation becomes true again without changing a byte of the guard, so A2's byte pin and A3's
addendum survive. **No lane should "fix" the guard's docstring.** Any commit touching that
file, a comment-only one included, breaks every pin written against it.

---

## The hashes, and what they are not

`RULING_1_SHA256` and `RULING_2_SHA256` are in
`docs/approvals/2026-12-06-endpoints-c-and-d-move.sha256`, each taken over its blockquote
with the leading `> ` removed, lines joined with LF, UTF-8.

**They detect a later alteration of this record. They do not show that the record is faithful
to what Chris sent.** This file wraps his numbered items to fit the page, so the bytes hashed
are the transcription's, not his keystrokes. A hash of a transcription cannot audit the
transcription -- only A1's statement at the top of this file does that, and the ruling itself
is what governs, not its hash. Anyone who finds a discrepancy between this record and Chris's
message should correct the record and recompute both values.
