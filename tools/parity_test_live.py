"""Read-only parity check: is the running gya-test level with running live?

Reads the objects the chart renders (Deployments, StatefulSets, ConfigMaps and
Services), BY NAME, from both sites with
`kubectl get <resource>/<name> -o json --show-managed-fields` (or from a
directory of saved objects with --from-dir), and compares them against the
committed list of declared differences,
charts/goat-yard-archive/test-differences.yaml.

The read list comes from the render of this commit, per site and namespace,
minus every object in which a credential sits in plain view. Two detectors
decide that, each reading something different (neither is a proof); an object
where either fires gets one UNREAD-BY-DESIGN row (name and letters only) and
is never read:
  A. reads the VALUES tree: each string or null leaf whose own key, or the key of
     any map or list above it, looks like a credential (LEAF_RE; maps by dotted
     path, lists by index path key[0].leaf; a list's key is carried into the
     fields of its map items, a map's key into everything beneath it) is set,
     one at a time, to a unique sentinel; an integer leaf (never a boolean, never
     a float) under such a name is set to two distinct numeric sentinels of one
     digit count, so only the "differs between two renders" test can see it. A
     key that --set cannot address (a `,`, `=`, `[`, `]` or a backslash in it) on the way to
     such a leaf is a gap, counted once per key (cold review of 0e77ac3, I-3).
     Any rendered object other than a
     Secret that carries a sentinel is unread. Each leaf is rendered twice,
     with two sentinels of one length; an object is also unread when it differs
     between the two renders (a value that reaches it through b64enc, sha256sum,
     trunc or replace), except a pod-template checksum/ annotation of 64 hex.
     It sees where a credential-named value flows, not what a value looks like.
     helm's --set replaces a whole list, so a list leaf whose sentinel lands in
     no rendered object is counted as a gap (exit 3), since A cannot say where
     it flows; a leaf that changes which objects render is a gap too;
  B. reads the RENDERED objects: an inline env value with a credential-shaped
     name (PASS, PWD, SECRET, TOKEN, KEY, CREDENTIAL, AUTH; a USER name beside
     one), a credential-shaped flag or short flag (-u user:pw, -phunter2) in
     container or initContainer args or command, a ConfigMap data key of that
     shape, and, for env values, args and ConfigMap data VALUES, a value shape:
     userinfo in a URL (with or without a user or a password, and without a
     scheme: u:pw@host), an Authorization, Bearer or Basic token, a password,
     key, token, auth, login, ... assignment, a known token shape (PEM private
     key, ghp_, AKIA, sk-, xox, glpat-). A ConfigMap binaryData key is a finding
     (it cannot be read). Values are tested and never printed or kept; a finding
     is a path only. B reads every string of every container, initContainer and
     ephemeralContainer (probes, lifecycle hooks, httpHeaders, workingDir, ...)
     and the value shapes in the rest of the pod spec (see b_findings);
  N. the tunnel, by name, whatever A and B say (live's tunnel Deployment is
     never read);
  R. the role does not name it. The read set is the render of this commit
     CAPPED BY THE ROLE: only a name in both the render and the role file
     (tools/parity-reader-rbac.yaml, parsed; --role to point elsewhere) is ever
     passed to kubectl. Live may run an older chart than this commit, where an
     object carries a plain credential the render no longer shows; the role
     stays the list that is safe on both, and widening it is Chris's decision.
A does not take a Secret REFERENCE for a credential: the fields that only name
a Secret (secretKeyRef, secretRef, volume secrets, imagePullSecrets) are
dropped before a rendered object is searched for a sentinel.
Nothing is listed: `list` cannot be limited by resourceNames and pod and
ReplicaSet names are generated, so the role (tools/parity-reader-rbac.yaml) is
`get` on named objects only.

  - Secrets are never read, in any mode. The one function that builds a
    kubectl argv refuses any resource off the allow-list and any argv with
    "secret" or "cloudflared" in it, in any case.
  - It never changes the kube config: every kubectl call names --context.
  - A value is printed only when its path is on an allow-list (see
    value_shown). Everything else prints as (hidden) with presence only.

Does NOT see:
  - objects on the cluster that the chart does not render (nothing is listed);
  - objects of a rendered kind that is not compared (Ingress, PersistentVolumeClaim,
    ...): each is a NOT-COMPARED-KIND row and a gap (cold review of 0e77ac3, I-4);
    a `differences` entry about one is reported as a NOTE "is not checked";
  - running image digests (no pod access, by design);
  - every object marked unread, by A, B, N or R (the list, with letters, is
    printed on each run). A credential is still read if it sits under a value
    name A does not match, reaches the object by a route B does not match, and
    is not in a Secret. Moving these values into Secret references in the chart
    (the P0-5 class) would make those objects readable again;
  - what B does not catch, in full (cold review of 0e77ac3, I-1, I-2): prose that
    names a credential with no credential word before a token (the word `password` with a
    token after it is a finding since e33a362, AG-1); a credential that is a bare value
    with no name, URL, flag or known shape around it (a random token in a data
    value, a base64 blob under a harmless name); a Basic token shorter than 8
    characters; a literal that starts with $ and capitals is read as a reference
    ($ECRETNAME is exempt, like $(NAME) and ${NAME}); a `-p` value that is all
    digits; os.environ/NAME (NAME in capitals, digits and _, then end, space, quote
    or comma) is a reference too; a token shape other than the six in
    TOKEN_SHAPE_RE; a secret split across two strings; a value under a name no word
    in PW_ASSIGN_RE or CRED_NAME_RE matches, in a form none of the shapes matches.
    B overmatches on purpose (monkey:, bypass:, oauth:, postgres://user@host,
    "basic configuration" and AUTH_TYPE=basic are findings): an object unread by
    mistake costs a row, one read by mistake costs a credential in memory;
  - the same-named object in two namespaces of one site (cold review of 0e77ac3,
    N-1): object keys are Kind/name with no namespace, so the pair collapses to
    the last one; the render-time duplicate check lives in charts/test_gyatest_parity.py;
  - Does NOT solve (cold review of e33a362, AG-1, AG-3, AG-4): a name with no credential
    word, as a substring or as a whole token (`set $upw "V"`, OTPSEED, PINCODE, PRIVATE); a
    value on the line after its name with no `:` or `=` between (except the Hadoop <name>/<value> pair);
    camelCase whole-token names in a RENDERED object (an env or data key authPin; a VALUES key is read by
    A since d7c7dfd, AK-1). Overmatch, by statement: any line with a credential word
    and a token after it is a finding (LINE_CRED_RE comment); `-a` is a credential only
    beside `redis-cli`; other positional credential flags are not read (`ldapsearch -w V`,
    `mc alias set NAME URL USER V`; cold review of c99ca99, AR-6).
  - Does NOT solve (cold review of d7c7dfd, AK-1 to AK-8; each is pinned in a test):
      * a values key that holds a whole-token word with no case change, `adminpin`, `webhookurl`,
        `ADMINPINCODE`, `WEBHOOKURL` (the boundary is a non-alphanumeric character or a case change);
      * a redis-cli, valkey-cli, keydb-cli or redis-benchmark `-a` split any way but backslash-newline
        (a here-document, a variable that holds `-a`);
      * a `${NAME<op>word}` where op is not a default (`#`, `%`, `/`, `!`): still a reference; and a
        default that is itself a reference, `${X:-$Y}`, is read as a literal (overmatch);
      * the KEYS of the pod spec's other free-form maps (anything but csi.volumeAttributes and
        flexVolume.options): their values get the shape test only;
      * the Hadoop pair: a <value> that comes after a </property> or another <name>; a value that comes
        BEFORE its name with a </property> between (the name is in another property); a credential name in
        an element other than <name> (read since c99ca99, AR-5: a <name> or <value> tag with whitespace or
        attributes, and a value before its name in the same property);
      * META_KEY_EXEMPT, on a pod template's annotations: it cannot tell a sha256 from a raw 64-hex key
        stored under checksum/secret or checksum/secrets (AK-8, owner decision).
  - Does NOT solve (cold review of c99ca99, AR-1 to AR-6; each is pinned in a test): AR-1 the 64-hex
    value rule of the checksum exemption is tested on the pod template; AR-2 SPIN, UPPIN and ADMINPIN are not
    leaves of A (the left guard of a capitals word; ADMINPIN is the glued limit); AR-3 a capitals word ends
    before a digit or a Capitalized word (PINCode, PW2) but a capitals word with a lower-case plural (PINs)
    is not a token; AR-4 `${1:-V}`, `${10:-V}`, `${@:-V}`, `${*:=V}` are defaults, as are named ones;
    AR-5 and AR-6 are named above.
  - Does NOT solve (F6b): a subchart's own default values are not swept by A; B is the
    backstop (on 6e1fac5 none reaches a non-Secret object).
  - Does NOT solve (ruling 20261222c): an exempt leaf of A_EXEMPT_LEAVES that someone
    later makes a credential is not seen by A, only by B; every run prints a NOTE for it.
  - Does NOT solve (cold review of 6e1fac5, F4a; owner decision round 8): a credential-named
    annotation key equal to "checksum/secret" or "checksum/secrets" whose value is 64
    lowercase hex is not seen by the key check (META_KEY_EXEMPT, exact equality; AG-6: a label,
    or any other value, is a finding); its value is still walked by B.
  - Secrets (so the `cluster` entries about Secret keys are UNCHECKABLE).

Does NOT prevent: the detectors judge the chart's render, but the role reads
the object as it is on the cluster. If someone hand-edits a credential into an
object on the read list, the role can read it. The value is held in memory
and printed only when value_shown allows its path. Credential-shaped names
are never on that list.

Exit: 0 every planned object was read and nothing differs; 1 an UNDECLARED
difference, a MISSING object, a DRIFT row or a STALE entry; 2 a read fault
(Forbidden or any kubectl error other than NotFound, a kubectl that times out,
or a crash) or a spec that fails to load; 3 no undeclared difference in what
was read, but gaps exist (UNREAD-BY-DESIGN objects, NOT-COMPARED-KIND objects,
UNCHECKABLE entries, sentinel leaves that were placed nowhere or changed what renders,
or keys --set cannot address), and the line
"LEVEL WITH GAPS: ..." is printed with each count. A site with nothing planned
to read is a fault, not a pass. A fault is
never a pass. An error is reported as its exit code and a fixed class
(Forbidden or other); kubectl's own text is never printed.

Stated, not fixed (cold review of 0e77ac3): N-2 the headline run exits 1, not 3, for
as long as the spec holds the STALE entry test-minio-memory-request; N-3 the fixtures
the tests serve are the render itself, so "level" on what is read is by construction,
and exit 0 is not reachable on this chart (something is always unread or not compared).

    python tools/parity_test_live.py --live-context CTX --test-context CTX
    python tools/parity_test_live.py --live-context x --test-context y --from-dir DIR

--from-dir layout: DIR/<site>/<namespace>/<resource>/<name>.json; a missing
file is NotFound, a file named <name>.forbidden is Forbidden.
"""
import argparse
import copy
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)
_CHART_TEST = os.path.join(_REPO, "charts", "test_gyatest_parity.py")
DEFAULT_SPEC = os.path.join(_REPO, "charts", "goat-yard-archive", "test-differences.yaml")
DEFAULT_ROLE = os.path.join(_HERE, "parity-reader-rbac.yaml")

# Secrets are not on this list and never will be; neither are pods or
# replicasets (their names are generated, so a role cannot name them).
RESOURCES = ["deployments.apps", "statefulsets.apps", "configmaps", "services"]
KIND_OF = {"deployments.apps": "Deployment", "statefulsets.apps": "StatefulSet",
           "configmaps": "ConfigMap", "services": "Service"}
KIND_RES = {v: k for k, v in KIND_OF.items()}
COMPARED_KINDS = tuple(KIND_RES)

# Created in every namespace by the control plane, never by helm.
SERVER_CREATED = {"ConfigMap/kube-root-ca.crt"}

UNREAD_REASON = ("not read, by design. A: a credential-named value reaches the object; B: an inline "
                 "credential-shaped env, flag or key; N: the tunnel; R: the role does not name it")

KEEP_PREFIXES = (".spec", ".data", ".metadata.labels")

# Every entry is set or rewritten by the API server or a controller, not by
# the chart, so it differs between two healthy sites.
DROP_PATHS = (
    ".spec.clusterIP",                              # server-assigned Service address
    ".spec.clusterIPs",                             # the same, as a list
    ".spec.template.metadata.annotations",          # includes kubectl.kubernetes.io/restartedAt
                                                    # (a rollout restart; DRIFT reports it instead)
    ".spec.template.metadata.creationTimestamp",    # server-set
    ".spec.ipFamilies",                             # defaulted by the API server
    ".spec.ipFamilyPolicy",                         # defaulted by the API server
    ".spec.internalTrafficPolicy",                  # defaulted by the API server
    ".spec.sessionAffinity",                        # defaulted by the API server
)

# Values printed for these names only (checked against templates/configmap.yaml;
# RATE_LIMIT and RATE_LIMIT_AUTH are not used by the chart and are not here).
FLAG_KEYS = {"GILL_STRUCTURED_ANSWER", "GYA_DEBUG_STAGES", "APP_ENV",
             "LANGFUSE_TRACING_ENVIRONMENT"}

KUBECTL_TIMEOUT = 60  # seconds; a hung kubectl is a fault (exit 2), not a pass

_DATA_RE = re.compile(r"^\.data\.([^.\[\]]+)$")
_PATHLIKE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\[\]-]*$")


class ReadFault(Exception):
    """A run-level fault. The message never carries a payload."""


# --------------------------------------------------------------------------
# the one place a kubectl argv is built

def build_argv(context, namespace, resource, name):
    if resource not in RESOURCES:
        raise ValueError("refused: %r is not on the resource allow-list" % (resource,))
    if not name:
        raise ValueError("refused: reads are by name only")
    argv = ["kubectl", "--context", context, "-n", namespace, "get",
            "%s/%s" % (resource, name), "-o", "json", "--show-managed-fields"]
    low = " ".join(argv).lower()
    if "secret" in low:
        raise ValueError("refused: a kubectl argument names a secret")
    if "cloudflared" in low:
        raise ValueError("refused: a kubectl argument names cloudflared")
    return argv


# --------------------------------------------------------------------------
# the read list: from the render of this commit

# Two independent detectors decide which rendered objects carry a credential
# in plain view. An object either fires is UNREAD-BY-DESIGN: never read, and
# the role has no name for it.
# AUTH counts as any underscore-separated word of a name (BASIC_AUTH, AUTH_HEADER) or as AUTHORIZATION;
# EXCEPT a name that ENDS in AUTH_TYPE (a mode, not a credential: MINIO_PROMETHEUS_AUTH_TYPE); the
# exception is only on the AUTH word, so SECRET_AUTH_TYPE still fires by SECRET. AUTH_TYPE_X, AUTH_HEADER,
# X_AUTH_Y, BASIC_AUTH still fire (cold review of 6e1fac5, F4b; owner decision round 8).
# CRED / CREDS count as a word (DB_CREDS), not inside CREDIT.
# BEARER, LOGIN and HMAC count anywhere in a name. The WHOLE-TOKEN words (cold review of e33a362,
# AG-2 and AG-4: CRED, CREDS, AUTH, PIN, OTP, TOTP, PW, PSK, PAT, WEBHOOK) count only between two
# non-alphanumeric characters or the ends, whatever the separator (`_`, `-`, `.`, `/`: env names,
# header names, annotation and label keys, file-like data keys), so SPINDLE, PINNED, AUTHOR, CREDIT,
# PATH, PATTERN and UPWARD are clean. Limits (stated, pinned in a test): a name with the word glued
# to another (OTPSEED, PINCODE) or in camelCase (authPin); PRIVATE with no other word.
_WHOLE_WORDS = ("pw", "psk", "pat", "pin", "otp", "totp", "webhook")
_SEP_L, _SEP_R = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"
_WHOLE_ALT = _SEP_L + "(?:" + "|".join(_WHOLE_WORDS) + ")" + _SEP_R
CRED_NAME_RE = re.compile(r"(PASS|PWD|SECRET|TOKEN|KEY|CREDENTIAL|DSN|JWT|SALT|SIGNING|HMAC"
                          r"|COOKIE|AUTHORIZATION|BEARER|LOGIN"
                          r"|(^|[^A-Za-z0-9])(?:CREDS?|PIN|OTP|TOTP|PW|PSK|PAT|WEBHOOK)([^A-Za-z0-9]|$)"
                          r"|(^|[^A-Za-z0-9])AUTH(?![^A-Za-z0-9]TYPE\Z)([^A-Za-z0-9]|$))", re.I)
# cold review of 6e1fac5, F4a; owner decision round 8: annotation and label KEYS are always name-checked,
# except these two key strings, by exact equality (no prefix, no case-fold), and (cold review of e33a362,
# AG-6) only on an ANNOTATION, never a label, whose value is exactly 64 lowercase hex (META_VALUE_RE,
# fullmatch); any other value is a finding. Cold review of d7c7dfd, AK-8 (owner decision): only on a pod
# TEMPLATE's annotations (template.metadata.annotations of a Deployment or StatefulSet), not on an
# object's own metadata.annotations (a ConfigMap's, or a Deployment's own). Does NOT solve: the exemption
# cannot tell a sha256 from a raw 64-hex key stored under those two exact names, there.
_CHK_REASON = ("a declared checksum annotation: the key names the Secret it hashes; "
               "its value is a hash, still walked by B")
META_KEY_EXEMPT = {"checksum/secret": _CHK_REASON, "checksum/secrets": _CHK_REASON}
META_VALUE_RE = re.compile(r"[0-9a-f]{64}")
# ONE list of credential words (cold review of 6e1fac5, F1): the union of the words in LEAF_RE, _PW_WORDS
# and CRED_FLAG_RE. CRED_FLAG_RE, the bare-flag test and the line test (LINE_CRED_RE) are built
# from it; LEAF_RE and _PW_WORDS keep their own spelling (they are anchored differently).
# Drift guard (owner decision round 8): a test pins which words LEAF_RE and _PW_WORDS do NOT match:
#   LEAF_RE misses "basic": a values key like basicAuth is already caught by "auth"; "basic" alone would
#     overmatch every leaf named basic*.
#   _PW_WORDS misses "bearer" and "basic": those are Authorization header schemes read by AUTH_WORD_RE
#     as "bearer <tok>" / "basic <b64>", not a name=value assignment word.
#   _WHOLE_WORDS (pw, psk, pat, pin, otp, totp, webhook; cold review of e33a362, AG-4) are not in CRED_WORDS:
#     they match only as a whole token (CRED_NAME_RE, flags, LINE_CRED_RE), and LEAF_RE holds them as
#     whole tokens of a values KEY (cold review of d7c7dfd, AK-1: _LEAF_WHOLE; a token boundary is the
#     start or end of the key, a non-alphanumeric character, or a case change). _PW_WORDS does not
#     hold them (`pw: V` is not a PW_ASSIGN_RE assignment; LINE_CRED_RE reads it). hmac is a
#     substring word and is in both.
# A word added here must be placed (in LEAF_RE / _PW_WORDS, or in that test's stated misses).
CRED_WORDS = ("pass", "password", "passwd", "passphrase", "pwd", "secret", "token", "key", "api key",
              "credential", "cred", "creds", "dsn", "auth", "jwt", "salt", "bearer", "cookie", "signing",
              "basic", "hmac")
_WORD_ALT = "|".join(re.escape(w).replace(r"\ ", "[_ -]?") for w in CRED_WORDS)
# every credential word of a name: the substring words, or a whole-token word (flags, lines, bare flags)
_ANY_ALT = _WORD_ALT + "|" + _WHOLE_ALT
CRED_WORD_RE = re.compile(_ANY_ALT, re.I)
USER_NAME_RE = re.compile(r"USER", re.I)  # a credential only when paired with a password-shaped name
# A's leaf names: the words of CRED_NAME_RE plus pwd, dsn, creds, auth, jwt, salt, bearer, cookie,
# signing, passphrase, anywhere in the key, any case (overmatch: author, authType); and the seven
# whole-token words (_WHOLE_WORDS; cold review of d7c7dfd, AK-1) as whole tokens of a values KEY. Values
# keys are camelCase, so a token boundary is: the start or end of the key, a non-alphanumeric character,
# or a case change. A word written in capitals (PIN, WEBHOOK) is a token between non-capitals and before
# a non-alphanumeric, a digit, a Capitalized word or the end (PINCode, OTPCode, WEBHOOKUrl, PW2, PIN1;
# cold review of c99ca99, AR-3); a word written lower-case or Capitalized (pin, Pin) starts at a
# non-alphanumeric or the start (lower-case) or after a lower-case letter, digit or non-alphanumeric
# (Capitalized: slackWebhook, adminPin) and ends before a capital, a digit, a non-alphanumeric or the
# end (webhookURL, pinCode). spindle, pinned, spinDown, path, pattern, patch, upward, output, topology
# are not selected. A plural with one s is the word too (webhooks, slackWebhooks, PINS; Lane A1, round
# 10: a `webhooks:` map is a usual values shape). Limit (stated, pinned in a test): a glued name with no
# case change (adminpin,
# webhookurl, ADMINPINCODE, WEBHOOKURL, ADMINPIN) is not a token; the left guard (?<![A-Z]) of a capitals
# word keeps SPIN and UPPIN out (cold review of c99ca99, AR-2), and ADMINPIN is the glued, no-case-change
# limit. A capitals word with a lower-case plural (PINs) is not a token either: the `s` is a lower-case
# letter, the plural of a capitals word is PINS (stated limit, pinned in a test; AR-3).
_LEAF_WHOLE = ("(?-i:(?<![A-Z])(?:" + "|".join(w.upper() for w in _WHOLE_WORDS) + ")S?(?![a-z]|[A-Z](?![a-z]))"
               + "|(?<![A-Za-z0-9])(?:" + "|".join("[%s%s]%s" % (w[0], w[0].upper(), w[1:]) for w in _WHOLE_WORDS)
               + ")s?(?![a-z])"
               + "|(?<=[a-z0-9])(?:" + "|".join(w.capitalize() for w in _WHOLE_WORDS) + ")s?(?![a-z]))")
LEAF_RE = re.compile(r"(pass(word|wd|phrase)?|pwd|secret|token|key|credential|creds?|dsn|auth|jwt|salt"
                     r"|bearer|cookie|signing|hmac)|" + _LEAF_WHOLE, re.I)
# `(?=[\w.-]*?(alt))` finds the word once, `[\w.-]*+` then takes the whole token: linear, and the
# same strings as `[\w.-]*(alt)[\w.-]*` followed by (=|\s|$). `.` is a name character (cold review of
# e33a362, AG-3: --spring.datasource.password, --tls.key); the words are CRED_WORDS and _WHOLE_WORDS.
# EQUIVALENT MUTANT (cold review of d7c7dfd, AK-4): removing the `.` from the name class here changes
# no result: a dotted flag is still found by LINE_CRED_RE (its name class has the `.`) and by the dotted
# rule _FLAG_NAME_RE / _cred_next_item (pinned in a test), so the `.` here is redundant, not a hole.
CRED_FLAG_RE = re.compile(r"(^|\s)--?(?=[\w.-]*?(?:" + _ANY_ALT + r"))"  # cold review of 6e1fac5, F1
                          r"[\w.-]*+(=|\s|$)", re.I)
_FLAG_NAME_RE = re.compile(r"--?[\w.-]++")
# short flags that carry the credential in the same item: -u user:pw, -phunter2,
# --user=user:pw, "--user user:pw"
CRED_SHORT_RE = re.compile(r"(^|\s)(-u\s*\S*:\S+|--user[=\s]\s*\S*:\S+|-p(?!\d+(\s|$))\S+)")
# value shapes (a value is tested, never printed or kept)
# a reference is not a literal: $(NAME) or $(command), ${NAME}, or $NAME with NAME in capitals.
# Anything else that starts with $ (a lower-case $word, $!x) is tested as a literal.
# A reference with a DEFAULT carries a literal (cold review of d7c7dfd, AK-3): `${NAME}`, `${NAME:-}`,
# `${NAME-}`, `${NAME:=}`, `${NAME=}` (an empty default) and the error forms `${NAME:?msg}`, `${NAME?msg}`
# are references; `${NAME:-word}`, `${NAME-word}`, `${NAME:=word}`, `${NAME=word}`, `${NAME:+word}`,
# `${NAME+word}` with a non-empty word are tested as a literal. Overmatch accepted: `${X:-$Y}` is a literal.
# Not defaults, still references: `${#X}`, `${!X}`, `${X%w}`, `${X#w}`, `${X/a/b}`.
# A positional or special parameter has a default too (cold review of c99ca99, AR-4): `${1:-w}`, `${10:-w}`,
# `${@:-w}`, `${*:=w}` are literals; `${1}`, `${1:-}`, `${@}`, `${@:1}`, `${#}` stay references.
# Limit (stated, pinned in a test; Lane A1, round 11): the other special parameters, `${?:-w}`, `${$:-w}`,
# `${!:-w}`, `${-:-w}`, are read as references, not as defaults.
# LiteLLM's reference form os.environ/NAME (NAME in capitals, digits, _) is a reference too, but
# only when NAME is followed by the end, a space, a quote or a comma (cold review of 0e77ac3, N-4).
# Limit (I-2): a literal that starts with $ and capitals is read as a reference.
# (?-i:...): capitals mean capitals even inside a regex compiled with re.I.
# Linear: the name run and the operator are possessive; the lookahead looks at one position.
_REF = (r"(?!(?-i:\$\(|\$\{(?![A-Za-z_][A-Za-z0-9_]*+:?[-=+][^}]|[0-9]++:?[-=+][^}]|[@*]:?[-=+][^}])|\$[A-Z_][A-Z0-9_]*(?![A-Za-z0-9_])"
        r"|os\.environ/[A-Z0-9_]+(?=$|[\s\"',])))")
_NOT_REF_RE = re.compile(_REF)
# userinfo in a URL: `scheme://user:pw@`, `scheme://:pw@` (empty user), and `scheme://tok@` (a user,
# no password). A reference as the password, or as the whole user, is not a literal. The scheme
# starts at a boundary (lookbehind) and is possessive, so a long unbroken run is scanned once.
# Overmatch accepted: postgres://user@host.
_SCHEME = r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]*+://"
URL_USERINFO_RE = re.compile(
    _SCHEME + r"(?:[^/\s:@]*+:" + _REF + r"[^/\s@]++|" + _REF + r"[^/\s:@]++)@")
AUTH_WORD_RE = re.compile(r"\bauthorization\b|\bbearer\s+\S|\bbasic\s+[A-Za-z0-9+/=]{8}", re.I)
# Known token shapes, anywhere in a value (fixed lengths: `{20}` finds every `{20,}`)
TOKEN_SHAPE_RE = re.compile(
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|A[KS]IA[A-Z0-9]{16}"
    r"|sk-[A-Za-z0-9_-]{20}|xox[abprs]-|glpat-")
# A credential word anywhere inside a name (DB_PASSWORD, client_secret, AWS_SECRET_ACCESS_KEY,
# dbPassword, master_key, accessKey, a bare key, pass, auth, creds, dsn, jwt, salt, cookie,
# signing), an optional closing quote (JSON), then : or =, then a value that is not a reference
# and not empty. Any name ENDING in key counts, any case. Overmatch accepted (monkey:, bypass:,
# oauth:). A `login` name is a finding when its value holds user:password.
# Linear: the token (a maximal run of name characters) is the only place a search can start
# (lookbehind); the lookahead finds a word in it once (atomic); the run is then taken possessively.
# No leading [\w.-]* in the match and no backtracking into the run: either is quadratic on a
# long unbroken value.
_PW_WORDS = (r"password|passwd|passphrase|pwd|secret|api[_-]?key|token|credential|pass|key|auth|creds?"
             r"|dsn|jwt|salt|cookie|signing|hmac")
# cold review of 6e1fac5, F5: a quote may be backslash-escaped (JSON inside a string: {\"password\": \"V\"})
_NAME_END = r"[\w.-]++(?:\\?[\"'])?\s*[:=]\s*(?:\\?[\"'])?+"  # possessive: a skipped \" must not let the \ be the value
PW_ASSIGN_RE = re.compile(
    r"(?<![\w.-])(?:(?=[\w.-]*?(?:" + _PW_WORDS + r"))" + _NAME_END + _REF + r"[^\s\"']"
    r"|(?=[\w.-]*?login)" + _NAME_END + r"[^\s\"':]++:[^\s\"'])", re.I)
# cold review of e33a362, AG-1 (replaces WS_ASSIGN_RE of 6e1fac5, F3, which was anchored at the first
# word of a line). On ONE line, anywhere in it: a name (a run of [\w.-]) that holds a credential word
# (any of CRED_WORDS, or a whole-token word of _WHOLE_WORDS), then a separator run made only of spaces,
# tabs and : = > " ' ( , then a token that is not a reference (_REF) and not empty. Catches
# `requirepass V`, `CREATE USER a WITH PASSWORD 'V';`, `echo requirepass V >> f`, `mysqladmin -u r password V`,
# `machine h login u password V`, `proxy_set_header X-Api-Key V;`, `<password>V</password>`, `set $pwd "V";`,
# and `sentinel auth-pass mymaster V` (the name is followed by the token `mymaster`: caught, whatever the
# token is; it is not read as a name and a value). A line whose first non-blank character is `#` is
# skipped, as WS_ASSIGN_RE did (`# requirepass V` is clean); PW_ASSIGN_RE still reads `name: V` on it.
# Empty stays clean: `password:`, `password: ""`, `password: ''` (the token may not follow a doubled
# quote), `<password></password>` (the token may not be a closing tag). The two lookbehinds
# (?<!"") and (?<!'') act when a token follows the doubled quote (`{"password": ""}`, `password = "";`,
# `password: '';`); the separator class holds ( and , (`password(V)`, `password,V`): each is pinned by
# a test (cold review of d7c7dfd, AK-4).
# OVERMATCH, the safe direction (cold review of e33a362, AG-8; the cost on this chart is measured in the
# round-9 report): any line with a credential word followed by a token is a finding, so `passwords are
# checked`, `the password is x`, `proxy_cache_key "$scheme$host$request_uri";`, `auth_basic off;`,
# `ssl_session_ticket_key /etc/x/ticket.key;`, `{"password": "", "user": "x"}` and `getPassword()` are
# unread (a gap, exit 3), never read. Does NOT catch: a name with no credential word as a word or a
# substring (`set $upw "V"`, OTPSEED, PINCODE, PRIVATE); a value on the NEXT line with no `:` or `=` after
# the name (`password` newline `V`; PW_ASSIGN_RE reads `password:` newline `V`; the Hadoop pair is below); a value that follows a separator other than the nine above (`password |`).
# Linear: the `^` anchor and the lazy `[^\n]*?` walk the line once; the name starts only after a
# non-name character (lookbehind); the lookahead finds the word once, the run is taken possessively
# and so is the separator run.
_NAME_WORD = r"(?=[\w.-]*?(?:" + _ANY_ALT + r"))[\w.-]*+"
LINE_CRED_RE = re.compile(
    r"^(?![ \t]*+#)[^\n]*?(?<![\w.-])" + _NAME_WORD + r"[ \t:=>\"'(,]++" + _REF
    + r"(?<!\"\")(?<!'')(?!</)\S", re.I | re.M)
# The Hadoop pair (cold review of d7c7dfd, AK-7): a <name> that holds a credential word, then the next
# <value> of the same <property> (anything may sit between: a <description>, a comment, blank lines), whose
# text is not empty and not a reference. A function that walks the text once: each credential <name>
# is found by one regex; the scan for the next token (</property>, <name> or <value>) starts at the end
# of that name and stops at the first of the three, so a long run with no value, or with no close, is
# read once. Cold review of c99ca99, AR-5: a <name> or <value> tag may carry whitespace or attributes
# (`<name >`, `<name a="b">`; the attribute part is possessive and stops at the next < or >, so a run of
# unclosed tags is scanned once), and the VALUE may come BEFORE the NAME in the same property: for each
# <value> tag whose text is a literal, one forward search from its end for the first of </property>,
# <name...>, <value...>; if that is a <name...> that _HNAME_RE matches at that position, it is a pair.
# Each direction is one forward search per tag. NOT read (stated): a value that comes after a </property>
# or another <name> (name first), a value before a </property> with its name in another property (value
# first), and a credential name in an element other than <name>. Overmatch (stated, pinned in a test; Lane A1,
# round 11): with no <property> wrapper, a literal value is paired with the credential <name> that follows it
# even when another <name> came before the value (`<name>a</name><value>L</value><name>CRED</name>`).
_TAGEND = r"(?:\s[^<>]*+)?>"
_HNAME_RE = re.compile(r"<name" + _TAGEND + r"[ \t]*+" + _NAME_WORD + r"[ \t]*+</name>", re.I)
_HTOK_RE = re.compile(r"</property>|(?P<n><name" + _TAGEND + r")|(?P<v><value" + _TAGEND + r")", re.I)
_HVALUE_OPEN_RE = re.compile(r"<value" + _TAGEND, re.I)
_HVALUE_RE = re.compile(r"\s*+" + _REF + r"(?!</value>)\S", re.I)


def _hadoop_pair(v):
    pos = 0
    while True:  # name first
        m = _HNAME_RE.search(v, pos)
        if not m:
            break
        t = _HTOK_RE.search(v, m.end())
        if t and t.lastgroup == "v" and _HVALUE_RE.match(v, t.end()):
            return True
        pos = m.end()
    for vm in _HVALUE_OPEN_RE.finditer(v):  # value first
        if _HVALUE_RE.match(v, vm.end()):
            t = _HTOK_RE.search(v, vm.end())
            if t and t.lastgroup == "n" and _HNAME_RE.match(v, t.start()):
                return True
    return False


# redis-cli takes its password after -a: in one line, `redis-cli` and later ` -a ` and a token that is not
# a reference (cold review of e33a362, AG-3). The command names are redis-cli, valkey-cli, keydb-cli
# and redis-benchmark, and a backslash-newline (or backslash, CR, newline) continuation joins two lines
# into one (cold review of d7c7dfd, AK-2). A function: one join, one find per line, one scan from there.
# Does NOT solve: a command split any other way (a here-document, a variable that holds `-a`).
_REDIS_A_RE = re.compile(r"(?<![^\s])-a[ \t]++[\"']?+" + _REF + r"\S")
_REDIS_CMD_RE = re.compile(r"redis-cli|valkey-cli|keydb-cli|redis-benchmark")
_CONTINUATION_RE = re.compile(r"\\\r?\n")
_REDIS_NAMES = ("redis-cli", "valkey-cli", "keydb-cli", "redis-benchmark")


def _redis_cli_a(v):
    for line in _CONTINUATION_RE.sub(" ", v).split("\n"):
        m = _REDIS_CMD_RE.search(line)
        if m and _REDIS_A_RE.search(line, m.start()):
            return True
    return False


# Schemeless userinfo: u:pw@host after the start or a space, =, /, , or ; (--db=u:pw@h,
# u:pw@h:5432/db). Not an image with a digest (repo/name:tag@sha256:...). A function and not
# one regex: the password may hold = , ; so a regex would rescan it from each delimiter.
_AT_SEG_RE = re.compile(r"(?<![^\s@/])([^\s@/]++)@(?!sha256:|sha512:)")


def _schemeless_userinfo(v):
    for m in _AT_SEG_RE.finditer(v):
        seg = m.group(1)
        qstart, seen = 0, False
        for i, ch in enumerate(seg):
            if ch in "=,;":
                qstart, seen = i + 1, False
            elif ch == ":" and not seen:
                seen = True
                if i > qstart and i + 1 < len(seg) and _NOT_REF_RE.match(seg, i + 1):
                    return True
    return False
# list-valued keys that hold Kubernetes scheduling, not credentials (a toleration has a `key`)
SCHEDULING_KEYS = {"tolerations", "affinity", "nodeSelector", "topologySpreadConstraints"}
SENTINEL_PREFIX = "PARITYSENTINEL"
SENTINEL_PREFIX_2 = "ALTSENTINELMRK"  # same length, shares no run with the first
# helm's --set on key[i].leaf replaces the whole list, so the item's other fields are absent
# in that render; a list leaf whose sentinel lands nowhere is a gap, never a pass
UNPLACED = " (list leaf; sentinel placed nowhere)"


def _pod_specs(doc):
    if doc.get("kind") in ("Deployment", "StatefulSet"):
        yield ((doc.get("spec") or {}).get("template") or {}).get("spec") or {}


def _value_shape(v):
    """True when a string has the shape of a credential: userinfo in a URL or without
    a scheme, an Authorization, Bearer or Basic token, a password or key assignment,
    a short credential flag, a known token shape. The string is tested and dropped;
    it is never reported."""
    v = str(v)
    return bool(URL_USERINFO_RE.search(v) or AUTH_WORD_RE.search(v) or PW_ASSIGN_RE.search(v)
                or CRED_SHORT_RE.search(v) or TOKEN_SHAPE_RE.search(v) or _schemeless_userinfo(v)
                or LINE_CRED_RE.search(v) or _hadoop_pair(v)  # cold review of e33a362, AG-1
                or _redis_cli_a(v))  # cold review of e33a362, AG-3


_CRED_USER_ITEMS = ("-u", "--user")


def _cred_next_item(item):
    """A bare item `-` or `--` plus a name that holds any word of CRED_WORDS (the rule CRED_FLAG_RE
    uses): its NEXT list item is the credential (cold review of 6e1fac5, F1). `-p` is handled in
    _paired_user (only when the next item is not a number and does not start with -, so `-p 5432`
    stays clean)."""
    return bool(_FLAG_NAME_RE.fullmatch(item) and CRED_WORD_RE.search(item))
_NUMBER_RE = re.compile(r"\d+")
_CONTAINER_LISTS = ("containers", "initContainers", "ephemeralContainers")
_OLD_FIELDS = ("env", "args", "command")  # read by the older, named rules in b_findings


def _has_redis_cli(items):
    return any(isinstance(x, str) and x.rsplit("/", 1)[-1] in _REDIS_NAMES for x in items)


def _paired_user(items, i, redis=None):
    """A bare -u or --user followed by an item that holds user:password; a bare
    --password, --pass, --token, --basic or --auth followed by any item; a bare -p
    followed by an item that is not a number and does not start with -; a bare -a
    followed by an item that is not a reference, when some item of the list has the
    basename redis-cli (redis: _has_redis_cli(items), computed once per list by a
    caller that tests every item; None means compute it here)."""
    if not (isinstance(items[i], str) and i + 1 < len(items) and isinstance(items[i + 1], str)):
        return False
    nxt = items[i + 1]
    if items[i] in _CRED_USER_ITEMS:
        return ":" in nxt
    if _cred_next_item(items[i]):
        return True
    if items[i] == "-a":  # redis-cli -a PASSWORD (cold review of e33a362, AG-3); `-a` alone elsewhere is clean
        if redis is None:
            redis = _has_redis_cli(items)
        return redis and bool(_NOT_REF_RE.match(nxt))
    return items[i] == "-p" and not _NUMBER_RE.fullmatch(nxt) and not nxt.startswith("-")


def _walk(node, path, out, full):
    """Append the path of every string under node that has a credential's shape.
    full: a string also gets the flag test, a list the paired -u/--user rule and
    a dict with name and value keys the credential-name rule (an HTTP header or an
    env-shaped pair). Not full: the value-shape test only. Paths, never values."""
    if isinstance(node, str):
        if _value_shape(node) or (full and CRED_FLAG_RE.search(node)):
            out.append(path)
    elif isinstance(node, list):
        redis = _has_redis_cli(node) if full else False
        for i, v in enumerate(node):
            if full and _paired_user(node, i, redis):
                out.append("%s[%d]" % (path, i))
            _walk(v, "%s[%d]" % (path, i), out, full)
    elif isinstance(node, dict):
        if (full and "name" in node and "value" in node and "valueFrom" not in node
                and CRED_NAME_RE.search(str(node["name"]))):
            out.append("%s (name)" % path)
        for k, v in node.items():
            _walk(v, "%s.%s" % (path, k), out, full)


def b_findings(doc):
    """Paths (never values) at which a rendered object shows a credential in
    plain view. A ConfigMap: a data key of a credential's shape, or a data value
    with a credential's value shape. A Deployment or StatefulSet: in every
    container, initContainer and ephemeralContainer, EVERY field, however deep
    (probes, lifecycle hooks, httpHeaders, workingDir, ...):
      - an inline env value with a credential-shaped name, or a name USER beside
        a password-shaped name (env entries keep the older finding strings);
      - args and command: a credential-shaped flag, a value shape, or a bare -u
        or --user followed by an item with user:password (older finding strings);
      - any other string: a credential-shaped flag or a value shape; a list of
        strings: the bare -u or --user then user:password pair; a dict with name
        and value keys (an httpHeader): a credential-shaped name with a literal value;
      - the pod spec's other fields (volumes, hostAliases, ...): the value shape, and (cold review of
        d7c7dfd, AK-5) the KEYS under any volume's csi.volumeAttributes and flexVolume.options, name-checked
        like an env name (CRED_NAME_RE; a match is a finding, path only);
      - a StatefulSet's spec.volumeClaimTemplates[].metadata annotations and labels: the value shape and
        the same key check as the object's metadata, with no META_KEY_EXEMPT.
    Any object: the annotations and labels of the object, and of a pod template, get
    the value-shape test and the key check (META_KEY_EXEMPT holds only on a pod template's annotations,
    AK-8; it cannot tell a sha256 from a raw 64-hex key under those two exact names) (cold review of 6ebfe84, follow-up to I-1: an annotation can
    hold a URL with userinfo). A Secret reference (valueFrom) is not a literal and is
    skipped."""
    out = []
    metas = [("metadata", doc.get("metadata") or {})]
    if doc.get("kind") in ("Deployment", "StatefulSet"):
        metas.append(("template.metadata",
                      ((doc.get("spec") or {}).get("template") or {}).get("metadata") or {}))
    for where, md in metas:
        for part in ("annotations", "labels"):
            _walk(md.get(part) or {}, "%s.%s" % (where, part), out, False)
            # cold review of 6e1fac5, F4a; owner decision round 8: the KEY is name-checked like an env
            # name; only the two exact strings of META_KEY_EXEMPT are skipped
            for k, kv in (md.get(part) or {}).items():
                # AG-6: the exemption is for an annotation with a 64-hex value, never a label; AK-8: and
                # only on a pod TEMPLATE's annotations, never on an object's own metadata
                exempt = (where == "template.metadata" and part == "annotations" and k in META_KEY_EXEMPT
                          and isinstance(kv, str) and META_VALUE_RE.fullmatch(kv))
                if not exempt and CRED_NAME_RE.search(str(k)):
                    out.append("%s.%s.%s (key)" % (where, part, k))
    if doc.get("kind") == "ConfigMap":
        for k in doc.get("binaryData") or {}:  # bytes this tool cannot test: any key is a finding
            out.append("binaryData.%s (not readable)" % k)
        for k, v in (doc.get("data") or {}).items():
            if CRED_NAME_RE.search(str(k)):
                out.append("data.%s (key)" % k)
            elif isinstance(v, str) and _value_shape(v):
                out.append("data.%s (value shape)" % k)
    if doc.get("kind") == "StatefulSet":  # AK-5: the claim templates carry metadata of their own
        for i, vct in enumerate((doc.get("spec") or {}).get("volumeClaimTemplates") or []):
            md = (vct.get("metadata") or {}) if isinstance(vct, dict) else {}
            for part in ("annotations", "labels"):
                base = "volumeClaimTemplates[%d].metadata.%s" % (i, part)
                _walk(md.get(part) or {}, base, out, False)
                for k in md.get(part) or {}:
                    if CRED_NAME_RE.search(str(k)):
                        out.append("%s.%s (key)" % (base, k))
    for ps in _pod_specs(doc):
        for i, vol in enumerate(ps.get("volumes") or []):  # AK-5: the keys of two free-form maps
            for src, field in (("csi", "volumeAttributes"), ("flexVolume", "options")):
                m = ((vol.get(src) or {}).get(field) or {}) if isinstance(vol, dict) else {}
                for k in m if isinstance(m, dict) else ():
                    if CRED_NAME_RE.search(str(k)):
                        out.append("podSpec.volumes[%d].%s.%s.%s (key)" % (i, src, field, k))
        for cname in _CONTAINER_LISTS:
            for c in ps.get(cname) or []:
                where = "%s[%s]" % (cname, c.get("name"))
                envs = c.get("env") or []
                paired = any(CRED_NAME_RE.search(str(e.get("name"))) for e in envs)
                for e in envs:
                    n = str(e.get("name"))
                    for k, v in e.items():
                        if k not in ("name", "value"):  # valueFrom and any other field
                            _walk(v, "%s.env[%s].%s" % (where, n, k), out, True)
                    if "valueFrom" in e or "value" not in e:
                        continue
                    if CRED_NAME_RE.search(n) or (paired and USER_NAME_RE.search(n)):
                        out.append("%s.env[%s] (name)" % (where, n))
                    elif _value_shape(e.get("value")):
                        out.append("%s.env[%s] (value shape)" % (where, n))
                items = [str(i) for i in (c.get("args") or []) + (c.get("command") or [])]
                redis = _has_redis_cli(items)
                for i, item in enumerate(items):
                    if CRED_FLAG_RE.search(item) or _value_shape(item) or _paired_user(items, i, redis):
                        out.append("%s.args[%d]" % (where, i))
                for k, v in c.items():
                    if k not in _OLD_FIELDS:
                        _walk(v, "%s.%s" % (where, k), out, True)
        for k, v in ps.items():
            if k not in _CONTAINER_LISTS:
                _walk(v, "podSpec.%s" % k, out, False)
    return out


def detect_b(docs):
    """Detector B reads the rendered objects themselves (names, flags and
    value shapes; see b_findings). Returns {Kind/name} of objects with a finding."""
    hit = set()
    for d in docs:
        if b_findings(d):
            hit.add("%s/%s" % (d.get("kind"), (d.get("metadata") or {}).get("name")))
    return hit


def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _merge(a[k], v)
        else:
            a[k] = v
    return a


def merged_values(chart, value_files):
    out = {}
    for f in ["values.yaml"] + list(value_files):
        with open(os.path.join(chart._CHART, f), encoding="utf-8") as fh:
            _merge(out, chart.yaml.safe_load(fh) or {})
    return out


UNADDRESSABLE = " (key --set cannot address)"
# ruling 20261222c: detector A does not sentinel-render these two values paths, matched by EXACT string
# equality on the full dotted path (no prefix, suffix, case-folding, pattern or key name). Never silent:
# run() prints one NOTE line per release (exempt_leaf_notes). B still reads every object they reach.
# Does NOT solve: if someone later makes one of these a credential, A does not see it; only B can.
A_EXEMPT_LEAVES = {
    "postgres.auth.user": "a role name, not a credential; #7 builds DATABASE_URL from it with the "
                          "password as $(POSTGRES_PASSWORD)",
    "postgres.auth.database": "a database name, not a credential; same template line",
}
INT_SENTINELS = (9137000, 9248000)  # two numeric sentinels (+n) of one digit count


def _leaves(tree, prefix, cred, bad, out, odd):
    """Walk tree. out gets (path, is_int) for each leaf under a credential name (cred:
    this key, or a key above it, matches LEAF_RE); odd gets the path of each key that
    --set cannot address (`,` `=` `[` `]` `\\` in it) with a leaf of that kind beneath it
    (bad: the path of the first such key above, or None). A list passes its key's
    cred down to its items, a map to everything beneath it."""
    if isinstance(tree, dict):
        items = [(str(k), v) for k, v in tree.items()]
    else:
        items = [(None, v) for v in tree]
    for i, (k, v) in enumerate(items):
        if k is not None:
            if k in SCHEDULING_KEYS:
                continue
            path = prefix + k.replace(".", "\\.")
            here = cred or bool(LEAF_RE.search(k))
            # cold review of 6e1fac5, F6a: a backslash in a key is unaddressable too
            there = bad or (path if any(ch in k for ch in ",[]=\\") else None)
        else:
            path = "%s[%d]" % (prefix, i)
            here, there = cred, bad
        if isinstance(v, (dict, list)):
            _leaves(v, path + ("." if isinstance(v, dict) else ""), here, there, out, odd)
        elif here and (v is None or isinstance(v, str)
                       or (isinstance(v, int) and not isinstance(v, bool))):
            if there:
                odd.add(there)
            else:
                out.append((path, isinstance(v, int)))


def credential_leaf_info(tree):
    """([(path, is_int)], sorted paths of keys --set cannot address) for a values tree."""
    out, odd = [], set()
    _leaves(tree, "", False, None, out, odd)
    return out, sorted(odd)


def credential_leaves(tree, prefix="", own=""):
    """Paths of string, null and integer leaves under a credential name, dotted for
    maps and indexed (key[0].leaf) for lists, so a list value is set like any other.
    The name is the leaf's own key or the key of any map or list above it. Booleans
    (and floats) are never set; an integer is, with a numeric sentinel (see detect_a).
    A key --set cannot address is not here: credential_leaf_info reports it."""
    return iter([p for p, _ in credential_leaf_info(tree)[0]])


def strip_secret_refs(doc):
    """A copy of doc without the fields that only NAME a Secret. A sentinel that
    lands there is a Secret's name or key, not a credential in plain view."""
    d = copy.deepcopy(doc)
    for ps in _pod_specs(d):
        for c in (ps.get("containers") or []) + (ps.get("initContainers") or []):
            for e in c.get("env") or []:
                if isinstance(e.get("valueFrom"), dict):
                    e["valueFrom"].pop("secretKeyRef", None)
            for ef in c.get("envFrom") or []:
                ef.pop("secretRef", None)
        for v in ps.get("volumes") or []:
            v.pop("secret", None)
            for src in (v.get("projected") or {}).get("sources") or []:
                src.pop("secret", None)
        ps.pop("imagePullSecrets", None)
    return d


_CHECKSUM_VALUE_RE = re.compile(r"^[0-9a-f]{64}$")


def _comparable(doc):
    """strip_secret_refs(doc) with one narrow exception removed: a pod-template
    annotation whose key starts with "checksum/" and whose value is 64 lowercase
    hex (the chart's checksum/config and checksum/secret are sha256sum over whole
    templates, so they move with every value; test-differences.yaml declares them).
    Any other annotation, or a checksum/ one of another shape, stays in."""
    d = strip_secret_refs(doc)
    tmpl = (d.get("spec") or {}).get("template") or {}
    ann = (tmpl.get("metadata") or {}).get("annotations")
    if isinstance(ann, dict):
        for k in [k for k, v in ann.items()
                  if isinstance(k, str) and k.startswith("checksum/")
                  and isinstance(v, str) and _CHECKSUM_VALUE_RE.match(v)]:
            del ann[k]
    return d


def _key(d):
    return "%s/%s" % (d["kind"], d["metadata"]["name"])


def exempt_leaf_notes(chart, releases):
    """One NOTE line per release and per A_EXEMPT_LEAVES path that is a credential leaf of that
    release's values (ruling 20261222c). Paths and committed reasons only."""
    lines = []
    for release, ns, values in releases:
        leaves = {p for p, _ in credential_leaf_info(merged_values(chart, values))[0]}
        for path in sorted(leaves & set(A_EXEMPT_LEAVES)):
            lines.append("NOTE: detector A exempts %s:%s by committed list (ruling 20261222c): %s"
                         % (release, path, A_EXEMPT_LEAVES[path]))
    return lines


def detect_a(chart, releases):
    """Sentinel render. Returns ({Kind/name: [leaf paths]}, [leaves whose render
    changed which objects render, or placed nowhere]). Each leaf is rendered twice,
    set to a unique sentinel and then to a second one of the same length. A
    rendered non-Secret object is unread when it carries the first sentinel, or
    when it DEPENDS on the value: its comparable JSON (Secret references dropped,
    see _comparable) differs between the two renders. So a value that reaches an
    object through b64enc, sha256sum, trunc or replace is seen, and a value used
    only in an `if` (the same for any non-empty value) is not. The one exception
    is _comparable's: a pod-template checksum/ annotation of 64 lowercase hex is
    not compared. Limits: a transform that gives both sentinels one output (a
    constant, or truncation to a length the two prefixes do not differ within)
    shows nothing; a leaf that changes only a Secret or only a checksum/ annotation
    is not unread (a Secret is never read and checksums are declared).
    Leaves come from the parent chart's values and site files only; a subchart's own
    defaults are not set; B is the backstop; checked on 6e1fac5: no subchart default
    reaches a non-Secret object (cold review of 6e1fac5, F6b). Does NOT solve: a
    subchart default that later reaches an object is seen by B only.
    A leaf whose full path is a key of A_EXEMPT_LEAVES is not set (ruling 20261222c)."""
    hit, changed, n = {}, [], 0
    for release, ns, values in releases:
        plain = {_key(d) for d in chart._render_one(release, ns, values)}
        leaves, odd = credential_leaf_info(merged_values(chart, values))
        for key_path in odd:  # a key --set cannot address: never set, so a gap, never a pass
            changed.append("%s:%s%s" % (release, key_path, UNADDRESSABLE))
        for leaf, is_int in leaves:
            if leaf in A_EXEMPT_LEAVES:  # ruling 20261222c: exact path only; run() prints the NOTE
                continue
            n += 1
            renders = []
            for j, prefix in enumerate((SENTINEL_PREFIX, SENTINEL_PREFIX_2)):
                # an integer leaf: two distinct numbers of one digit count (the "differs"
                # test finds it; `carries` may not fire for a number)
                sentinel = str(INT_SENTINELS[j] + n) if is_int else "%s%04d" % (prefix, n)
                try:
                    docs = chart._render_one(release, ns, values, ["%s=%s" % (leaf, sentinel)])
                except AssertionError:
                    raise ReadFault("the sentinel render of %s failed for one leaf; "
                                    "the detector cannot see past it" % release) from None
                renders.append((sentinel, docs))
            (sentinel, docs), (_, docs2) = renders
            keys = {_key(d) for d in docs}
            if keys != plain:
                changed.append("%s:%s" % (release, leaf))
            other = {_key(d): json.dumps(_comparable(d), sort_keys=True) for d in docs2}
            placed = False
            for d in docs:
                key = _key(d)
                carries = sentinel in json.dumps(d)
                differs = key in other and other[key] != json.dumps(_comparable(d), sort_keys=True)
                placed = placed or carries or differs  # a Secret counts as a place, never as unread
                if d["kind"] == "Secret":
                    continue
                gone = key not in other  # an object that renders for one of the two values only
                if gone or differs or sentinel in json.dumps(strip_secret_refs(d)):
                    hit.setdefault(key, []).append(leaf)
            if "[" in leaf and not placed:
                changed.append("%s:%s%s" % (release, leaf, UNPLACED))
    return hit, changed


_ROLE_GROUPS = {("apps", "deployments"): "deployments.apps", ("apps", "statefulsets"): "statefulsets.apps",
                ("", "configmaps"): "configmaps", ("", "services"): "services"}


def load_role(chart, path):
    """{namespace: {resource: set(names)}} from the role file; a fault if it cannot be read."""
    try:
        with open(path, encoding="utf-8") as f:
            docs = [d for d in chart.yaml.safe_load_all(f) if d]
        out = {}
        for d in docs:
            if d.get("kind") != "Role":
                continue
            for rule in d["rules"]:
                for g in rule["apiGroups"]:
                    for r in rule["resources"]:
                        out.setdefault(d["metadata"]["namespace"], {}).setdefault(
                            _ROLE_GROUPS[(g, r)], set()).update(rule["resourceNames"])
        return out
    except Exception:
        raise ReadFault("the role file %s does not load" % path) from None


_PLAN = {}
_NOT_COMPARED = {}


def not_compared(chart, site, role=None):
    """Sorted Kind/name of every object this site renders whose kind is neither
    compared (COMPARED_KINDS) nor a Secret (Ingress, PersistentVolumeClaim, ...). Names
    and kinds only. Each is a NOT-COMPARED-KIND row and a gap (cold review of 0e77ac3, I-4).
    Filled by read_plan, so a caller that replaces read_plan still gets it."""
    k = (site, role or DEFAULT_ROLE)
    read_plan(chart, site, role)
    if k not in _NOT_COMPARED:  # _PLAN was filled some other way: build both again
        _PLAN.pop(k, None)
        read_plan(chart, site, role)
    return list(_NOT_COMPARED[k])


def read_plan(chart, site, role=None):
    """(names, unread, changed): {namespace: {resource: [name]}}, {Kind/name: letters},
    and the leaves whose sentinel changed what renders. The names are the render
    CAPPED BY THE ROLE: only a name in both is ever read. Letters, in order:
      A  sentinel render found a credential in plain view;
      B  structural detector found one;
      N  the tunnel, by name, whatever the detectors say;
      R  nothing found, but the role file does not name it.
    Only names and letters leave this function: rendered objects are dropped
    before anything is kept."""
    role = role or DEFAULT_ROLE
    if (site, role) not in _PLAN:
        releases = chart.LIVE if site == "live" else chart.TEST
        allowed = load_role(chart, role)
        plain, ns_of, other = [], {}, set()
        for release, ns, values in releases:
            for d in chart._render_one(release, ns, values):
                if d.get("kind") in COMPARED_KINDS:
                    plain.append(d)
                    ns_of["%s/%s" % (d["kind"], d["metadata"]["name"])] = ns
                elif d.get("kind") != "Secret":
                    other.add("%s/%s" % (d.get("kind"), (d.get("metadata") or {}).get("name")))
        by_b = detect_b(plain)
        by_a, changed = detect_a(chart, releases)
        unread = {}
        for key, ns in ns_of.items():
            kind, name = key.split("/", 1)
            letters = (("A" if key in by_a else "") + ("B" if key in by_b else "")
                       + ("N" if "cloudflared" in name.lower() else ""))
            res = KIND_RES[kind]
            if site == "live":
                named = name in allowed.get(ns, {}).get(res, ())
            else:  # test is read with its own context: capped by name, any namespace
                named = any(name in per.get(res, ()) for per in allowed.values())
            if not letters and not named:
                letters = "R"
            if letters:
                unread[key] = letters
        names = {}
        for key, ns in ns_of.items():
            if key in SERVER_CREATED or key in unread:
                continue
            kind, name = key.split("/", 1)
            lst = names.setdefault(ns, {}).setdefault(KIND_RES[kind], [])
            if name in lst:
                raise ReadFault("the render of %s emits %s twice" % (site, key))
            lst.append(name)
        for per in names.values():
            for lst in per.values():
                lst.sort()
        _PLAN[(site, role)] = (names, unread, sorted(changed))
        _NOT_COMPARED[(site, role)] = sorted(other)
        del plain
    return _PLAN[(site, role)]


# --------------------------------------------------------------------------
# reading

def _classify(text):
    """A kubectl error text -> "missing" or "fault". "(Forbidden)" is a fault
    first, whatever else the text says (an object may be NAMED NotFoundCfg).
    "(NotFound)" is missing unless the text says namespaces "...": a namespace
    that is not found is a wrong or absent site, a fault. Anything else is a fault."""
    if "(Forbidden)" in text:
        return "fault"
    if "(NotFound)" in text and not re.search(r'namespaces\s+"', text):
        return "missing"
    return "fault"


def _fault_class(text):
    """The only part of a kubectl error that is ever printed: a fixed word."""
    return "Forbidden" if "Forbidden" in (text or "") else "other"


def fetch(site, context, namespace, resource, name, from_dir=None):
    """The object, or None when it is NotFound. Anything else wrong is a ReadFault."""
    where = "%s/%s/%s/%s" % (site, namespace, resource, name)
    if from_dir:
        base = os.path.join(from_dir, site, namespace, resource, name)
        code = 1
        if os.path.exists(base + ".forbidden"):
            ok, raw, err = False, "", "Error from server (Forbidden): saved marker"
        else:
            try:
                with open(base + ".json", encoding="utf-8") as f:
                    ok, raw, err = True, f.read(), ""
            except OSError:
                ok, raw, err = False, "", "Error from server (NotFound): not found"
    else:
        argv = build_argv(context, namespace, resource, name)
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=KUBECTL_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise ReadFault("%s: kubectl timed out after %ss" % (where, KUBECTL_TIMEOUT)) from None
        except OSError:
            raise ReadFault("%s: kubectl could not be run" % where) from None
        ok, raw, err, code = p.returncode == 0, p.stdout, p.stderr, p.returncode
    if not ok:
        if _classify(err) == "missing":
            return None
        # exit code and a fixed class only: kubectl's own text may carry a value
        raise ReadFault("%s: kubectl failed (exit %s, %s)" % (where, code, _fault_class(err)))
    try:
        doc = json.loads(raw)
    except ValueError:
        raise ReadFault("%s: output is not JSON" % where) from None
    if not isinstance(doc, dict) or not isinstance(doc.get("metadata"), dict):
        raise ReadFault("%s: output is not an object" % where)
    doc.setdefault("kind", KIND_OF[resource])
    doc["metadata"].setdefault("namespace", namespace)
    return doc


# --------------------------------------------------------------------------
# projection

def _dropped(path):
    for d in DROP_PATHS:
        if path == d or path.startswith(d + ".") or path.startswith(d + "["):
            return True
    return False


def project(doc, flat):
    out = {}
    for path, v in flat(doc):
        if not path.startswith(KEEP_PREFIXES) or _dropped(path):
            continue
        out[path] = v
    return out


def read_site(site, context, plan, from_dir, flat):
    """({"Kind/name": (doc, projection)}, [Kind/name that is NotFound])."""
    out, missing = {}, []
    for ns in sorted(plan):
        for resource in RESOURCES:
            for name in plan[ns].get(resource, []):
                key = "%s/%s" % (KIND_OF[resource], name)
                if key in out or key in missing:
                    raise ReadFault("two objects of one site are both %s" % key)
                doc = fetch(site, context, ns, resource, name, from_dir)
                if doc is None:
                    missing.append(key)
                else:
                    out[key] = (doc, project(doc, flat))
    return out, missing


# --------------------------------------------------------------------------
# what is printed

_POD = r"\.spec\.template\.spec\.(?:containers|initContainers)\[[^\[\]]+\]"
_SHOWN_RE = re.compile(
    r"^(?:"
    r"\.spec\.replicas"
    r"|\.spec\.type"
    r"|" + _POD + r"\.image"
    r"|" + _POD + r"\.resources\.(?:requests|limits)\.(?:cpu|memory|ephemeral-storage)"
    r"|" + _POD + r"\.ports\[[^\[\]]+\]\.(?:containerPort|protocol|name)"
    r"|\.spec\.ports\[[^\[\]]+\]\.(?:port|targetPort|protocol|nodePort|name)"
    r")$")
_ENV_RE = re.compile(r"^" + _POD + r"\.env\[([^\[\]]+)\]\.value$")


def value_shown(path):
    """True only for a path that matches one of these anchored shapes: image,
    replicas, a Service type, resource requests and limits, ports, and an env
    value or data key named in FLAG_KEYS. A label key or an env name that merely
    contains one of these words does not match."""
    if _SHOWN_RE.match(path):
        return True
    m = _ENV_RE.match(path)
    if m:
        return m.group(1) in FLAG_KEYS
    m = _DATA_RE.match(path)
    return bool(m and m.group(1) in FLAG_KEYS)


def show(path, present, value):
    if not present:
        return "(absent)"
    if value_shown(path):
        text = json.dumps(value) if not isinstance(value, str) else value
        if _value_shape(text):  # cold review of 6e1fac5, F7b: an allow-listed path can hold a credential (an image)
            return "(hidden: credential shape)"
        return text
    return "(hidden)"


# --------------------------------------------------------------------------
# comparison

def compare(live, test, spec, normalized, skip=()):
    """diffs (object, path, side, live_cell, test_cell), and {normalize id: count}."""
    rules = spec.get("normalize") or []
    fired = {r["id"]: 0 for r in rules}
    diffs = []
    for key in sorted((set(live) | set(test)) - set(skip)):
        if key not in test:
            diffs.append((key, None, "live", "(object)", "(absent)"))
            continue
        if key not in live:
            diffs.append((key, None, "test", "(absent)", "(object)"))
            continue
        a, b = live[key][1], test[key][1]
        for path in sorted(set(a) | set(b)):
            if path in a and path in b and a[path] == b[path]:
                continue
            hit = None
            for r in rules:
                if path in a and path in b and normalized(r, path, a[path], b[path]):
                    hit = r["id"]
                    break
            if hit:
                fired[hit] += 1
                continue
            diffs.append((key, path, "both",
                          show(path, path in a, a.get(path)),
                          show(path, path in b, b.get(path))))
    return diffs, fired


def _cluster_status(c, diffs):
    """(status, used diff indexes) for one `cluster` entry."""
    if c.get("key") and str(c["object"]).startswith("Secret/"):
        return "UNCHECKABLE:%s" % c["id"], set()
    suffix = ".data." + c["key"] if c.get("key") else "." + str(c.get("field"))
    hits = {i for i, d in enumerate(diffs)
            if d[0] == c["object"] and d[1] and d[1].endswith(suffix)}
    if hits:
        return "declared:%s" % c["id"], hits
    if c.get("key") or _PATHLIKE_RE.match(str(c.get("field") or "")):
        return "STALE:%s" % c["id"], set()
    return "UNCHECKABLE:%s" % c["id"], set()


_PATH_RE = re.compile(r"^[A-Za-z0-9._:/\[\]-]{1,200}$")


def _safe_path(p):
    """A diff path comes from the cluster object (an env name, a data key, a label
    key). It is printed only if it is made of name characters and does not itself
    have a credential's shape (cold review of 6e1fac5, F7a)."""
    ok = isinstance(p, str) and _PATH_RE.fullmatch(p) and not _value_shape(p) and not TOKEN_SHAPE_RE.search(p)
    return p if ok else "<path withheld>"


def classify(diffs, spec):
    entries = spec.get("differences") or []
    rows = []
    claimed = {}  # diff index -> status
    for c in spec.get("cluster") or []:
        status, hits = _cluster_status(c, diffs)
        for i in hits:
            claimed.setdefault(i, status)
        if not hits:
            rows.append((c["object"], c.get("key") and ".data." + c["key"] or c.get("field"),
                         "-", "-", status))
    for i, (obj, path, side, lc, tc) in enumerate(diffs):
        status = None
        for ei, d in enumerate(entries):
            if d.get("object") == obj and (
                    (path is None and d.get("only_in") == side) or
                    (path is not None and d.get("path") == path)):
                status = "declared:%s#%d" % (d.get("kind"), ei)
                break
        status = status or claimed.get(i) or "UNDECLARED"
        rows.append((obj, _safe_path(path) if path else "(whole object, %s only)" % side,
                     lc, tc, status))
    return rows


# --------------------------------------------------------------------------
# drift

def _when(s):
    return datetime.datetime.strptime(s.replace("Z", "+0000")[:19] + "+0000",
                                      "%Y-%m-%dT%H:%M:%S%z")


_WORD_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def _safe_word(v):
    """A field manager or operation is free text that any client can set. It is
    printed only if it looks like a name (the whole string: fullmatch, so a trailing newline is
    withheld; cold review of d7c7dfd, AK-6).
    EQUIVALENT MUTANT (AK-4): the TOKEN_SHAPE_RE term below changes no result, because _value_shape
    already contains TOKEN_SHAPE_RE; it is kept as a second, visible guard."""
    ok = isinstance(v, str) and _WORD_RE.fullmatch(v) and not TOKEN_SHAPE_RE.search(v) and not _value_shape(v)
    return v if ok else "<manager name withheld>"  # cold review of e33a362, AG-5


def drift_rows(site, objs):
    rows = []
    for key in sorted(objs):
        mf = objs[key][0].get("metadata", {}).get("managedFields") or []
        helm = [_when(e["time"]) for e in mf if e.get("manager") == "helm" and e.get("time")]
        last = max(helm) if helm else None
        for e in mf:
            if e.get("manager") == "helm" or e.get("subresource") == "status":
                continue
            if not e.get("time"):
                continue
            t = _when(e["time"])
            if last is None or t > last:
                rows.append((site, key, _safe_word(e.get("manager")), _safe_word(e.get("operation")),
                             t.strftime("%Y-%m-%dT%H:%M:%SZ")))
    return rows


# --------------------------------------------------------------------------

def _load_chart_test():
    spec = importlib.util.spec_from_file_location("gyatest_parity", _CHART_TEST)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # defines only; its runner is under __main__
    return mod


def _table(rows):
    w = [max(len(str(r[i])) for r in rows) for i in range(5)]
    for r in rows:
        print("  ".join(str(c).ljust(w[i]) for i, c in enumerate(r)).rstrip())


def exit_code(undeclared, missing, stale, drift, unread, uncheckable):
    """1: a difference or a missing object (this outranks the gaps). 3: nothing
    differs in what was read, but some objects were unread or some entries
    cannot be checked. 0: every planned object was read and nothing differs."""
    if undeclared or missing or stale or drift:
        return 1
    if unread or uncheckable:
        return 3
    return 0


def run(args):
    chart = _load_chart_test()
    if chart.yaml is None:
        raise ReadFault("PyYAML is not importable")
    try:
        spec = chart.load_spec(args.spec)
        assert isinstance(spec, dict)
        for c in spec.get("cluster") or []:
            c["id"], c["object"]
    except Exception:
        raise ReadFault("the spec %s does not load" % args.spec) from None
    for line in exempt_leaf_notes(chart, chart.LIVE) + exempt_leaf_notes(chart, chart.TEST):
        print(line)  # ruling 20261222c: an exempt leaf is never silent; before the results
    lplan, lunread, lchanged = read_plan(chart, "live", args.role)
    tplan, tunread, tchanged = read_plan(chart, "test", args.role)
    for site, plan in (("live", lplan), ("test", tplan)):
        if not any(lst for per in plan.values() for lst in per.values()):
            raise ReadFault("nothing is planned to be read on the %s site (the render, the "
                            "detectors and the role leave no object); nothing was checked" % site)
    live, lmiss = read_site("live", args.live_context, lplan, args.from_dir, chart._flat)
    test, tmiss = read_site("test", args.test_context, tplan, args.from_dir, chart._flat)
    diffs, fired = compare(live, test, spec, chart._normalized,
                           skip=set(lmiss) | set(tmiss) | set(lunread) | set(tunread))
    rows = classify(diffs, spec)
    for site, miss in (("live", lmiss), ("test", tmiss)):
        for key in miss:
            rows.append((key, "(whole object)", "NotFound" if site == "live" else "-",
                         "NotFound" if site == "test" else "-", "MISSING:%s" % site))
    for site, unread in (("live", lunread), ("test", tunread)):
        for key, letters in sorted(unread.items()):
            rows.append((key, "(not read; letters %s; %s)" % (letters, site),
                         "-", "-", "UNREAD-BY-DESIGN"))
    lnc, tnc = not_compared(chart, "live", args.role), not_compared(chart, "test", args.role)
    for site, nc in (("live", lnc), ("test", tnc)):
        for key in nc:  # rendered, of a kind this tool does not compare: a gap, never a pass
            rows.append((key, "(kind not compared; %s)" % site, "-", "-", "NOT-COMPARED-KIND"))
    same = sum(fired.values())

    out = [("object", "path", "live", "test", "status")]
    for rid, n in sorted(fired.items()):
        out.append(("(all)", rid, "-", "-", "same-after-normalize:%d" % n))
    out += sorted(rows, key=lambda r: (str(r[0]), str(r[1])))
    print("DIFFERENCES")
    _table(out)
    if lunread or tunread:
        print("  UNREAD-BY-DESIGN: %s" % UNREAD_REASON)
    if lchanged or tchanged:
        print("  NOTE: a sentinel value changed which objects render, or landed nowhere, for "
              "%d leaf(s); each is counted as a gap" % (len(lchanged) + len(tchanged)))

    print("\nrunning image digests: not read (the role has no pod access, by design)")

    drift = drift_rows("live", live) + drift_rows("test", test)
    print("\nDRIFT (writes by a manager other than helm after helm's last write)")
    for r in drift:
        print("  site=%s object=%s manager=%s operation=%s time=%s" % r)
    if not drift:
        print("  none")

    # a declared difference about an object that is read on neither site is not checked at all
    # (cold review of 0e77ac3, I-4); not counted, the object is already a gap
    never = set(lunread) | set(tunread) | set(lnc) | set(tnc)
    for ei, d in enumerate(spec.get("differences") or []):
        obj = str(d.get("object"))
        if obj not in live and obj not in test and (obj in never or obj.startswith("Secret/")):
            print("NOTE: declared difference #%d (%s) is not checked: the object is not read"
                  % (ei, _safe_path(obj)))

    statuses = [r[4] for r in rows]
    undeclared = sum(s == "UNDECLARED" for s in statuses)
    missing = sum(s.startswith("MISSING:") for s in statuses)
    stale = sum(s.startswith("STALE:") for s in statuses)
    uncheck = sum(s.startswith("UNCHECKABLE:") for s in statuses)
    declared = sum(s.startswith("declared:") for s in statuses)
    unread_n = len(lunread) + len(tunread)
    nc_n = len(lnc) + len(tnc)
    print("\nSUMMARY: declared=%d undeclared=%d missing=%d uncheckable=%d stale=%d drift=%d "
          "unread=%d not-compared=%d same-after-normalize=%d" % (
              declared, undeclared, missing, uncheck, stale, len(drift), unread_n, nc_n, same))
    unplaced = [c for c in lchanged + tchanged if c.endswith(UNPLACED)]
    odd = [c for c in lchanged + tchanged if c.endswith(UNADDRESSABLE)]
    moved = len(lchanged) + len(tchanged) - len(unplaced) - len(odd)  # a leaf that changed which objects render
    code = exit_code(undeclared, missing, stale, drift,
                     unread_n + nc_n + len(unplaced) + moved + len(odd), uncheck)
    if code == 3:
        print("LEVEL WITH GAPS: %d unread, %d uncheckable, %d list leaves unplaced, "
              "%d leaves that change which objects render, %d keys --set cannot address, "
              "%d objects of kinds not compared "
              "(no undeclared difference in what was read)"
              % (unread_n, uncheck, len(unplaced), moved, len(odd), nc_n))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live-context", required=True)
    ap.add_argument("--test-context", required=True)
    ap.add_argument("--from-dir")
    ap.add_argument("--role", default=DEFAULT_ROLE,
                    help="the reader role file; only names it carries are ever read")
    ap.add_argument("--spec", default=DEFAULT_SPEC)
    args = ap.parse_args(argv)
    try:
        return run(args)
    except ReadFault as e:
        print("FAULT (nothing was checked): %s" % e, file=sys.stderr)
        return 2
    except Exception as e:
        # the exception type and line only: its message can hold a cluster value
        print(crash_line(type(e), e.__traceback__), file=sys.stderr)
        return 2


def crash_line(kind, tb):
    last = None
    while tb is not None:
        last, tb = tb, tb.tb_next
    return "CRASHED: %s at line %s; exit 2" % (kind.__name__, last.tb_lineno if last else "?")


def _crash(kind, value, tb):
    print(crash_line(kind, tb), file=sys.stderr)
    os._exit(2)


if __name__ == "__main__":
    sys.excepthook = _crash
    sys.exit(main())
