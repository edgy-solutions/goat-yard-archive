"""What this tool gives up (accepted, ruling 20261222e):
1. A changed value outside the field list is not seen. Only a field that was added or removed is seen.
   Structure keeps every field path except .metadata other than labels and annotations, and .status;
   annotation keys are read as names only, like labels.
2. kubectl, the process, receives each whole object in memory on this machine. Only the template's fields
   leave it, and nothing else is printed or written.
Also: a list item's merge key (an env name, a container name, a port/protocol, a mount path) is shown;
a list item keyed by anything else, and a set member, is named by a per-run digest.
The field list is tools/PARITY_FIELD_LIST.md.

Read-only parity check: is the running gya-test level with running live?

It reads the objects the chart renders (Deployments, StatefulSets, ConfigMaps and Services), BY NAME, from both
sites, and compares them against the committed list of declared differences,
charts/goat-yard-archive/test-differences.yaml. The read list is the render of this commit capped by the role
(tools/parity-reader-rbac.yaml, parsed; --role to point elsewhere): only a name in both is ever passed to kubectl.
Secrets are never read, in any mode, and the tunnel (cloudflared) is never read.

What is read is the fixed field list tools/PARITY_FIELD_LIST.md, each field with a rule for what its value may be
(the table is in this file, and a test checks it says what the page says). Per object, two kubectl calls:
  values     get R/NAME -o go-template=<one fixed template per kind>  (only the listed fields, every token %q-quoted)
  structure  get R/NAME --show-managed-fields, output jsonpath={.metadata.managedFields}  (which fields exist, no values)
A value or name that breaks its rule is never printed: the cell reads "(withheld: breaks RULE)", the path reads
"<path withheld>", and the run counts it as a gap. Objects the role does not name, and the tunnel, are
UNREAD-BY-DESIGN rows. Objects of a rendered kind that is not compared are NOT-COMPARED-KIND rows and gaps.

Exit: 0 every planned object was read and nothing differs; 1 an UNDECLARED difference, a MISSING object, a DRIFT row
or a STALE entry; 2 a read fault (Forbidden or any kubectl error other than NotFound, a kubectl that times out,
a template output that does not parse, or a crash) or a spec that fails to load; 3 no undeclared difference in what
was read, but gaps exist (unread or not-compared objects, UNCHECKABLE entries, withheld values or names); the line
"LEVEL WITH GAPS: ..." is printed with each count. A site with nothing planned to read is a fault, not a pass.
kubectl's own text is never printed.

    python tools/parity_test_live.py --live-context CTX --test-context CTX
    python tools/parity_test_live.py --live-context x --test-context y --from-dir DIR

--from-dir layout: DIR/<site>/<namespace>/<resource>/<name>.json (a saved object); a missing file is NotFound, a file
named <name>.forbidden is Forbidden. The same two templates run over the file with
`kubectl annotate --local -f FILE parity-probe=x -o ...` (KUBECONFIG=/dev/null), so an offline run uses kubectl's own
template engine and contacts no server.
"""
import argparse
import datetime
import importlib.util
import json
import hashlib
import hmac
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

UNREAD_REASON = "not read, by design. N: the tunnel; R: the role does not name it"

# Structure rule: every field path is kept (key names only, never values), except
# (a) a path under .metadata that is not under one of these two prefixes,
# (b) a path under .status, and (c) DROP_PATHS.
# Annotation keys are read as structure only, exactly like labels.
META_KEPT = (".metadata.labels", ".metadata.annotations")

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

# Per-run salt for the digest that names a list member or an unlisted merge key. Made once at
# import; never printed, written or logged.
RUN_SALT = os.urandom(32)

KUBECTL_TIMEOUT = 60  # seconds; a hung kubectl is a fault (exit 2), not a pass

_PATHLIKE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\[\]-]*$")


class ReadFault(Exception):
    """A run-level fault. The message never carries a payload."""


# --------------------------------------------------------------------------
# the rules (tools/PARITY_FIELD_LIST.md, "The rules"): one small function each

NAME_RE = re.compile(r"[A-Za-z0-9._/-]{1,128}")
WORD_RE = re.compile(r"[A-Za-z0-9._:-]{1,64}")
_DNS_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
_IN_CLUSTER = (r"(?:" + _DNS_LABEL + r"|(?:" + _DNS_LABEL + r"\.)+svc(?:\.cluster\.local)?"
               r"|192\.168\." + _OCTET + r"\." + _OCTET + r")")
_IMG_PART = r"[a-z0-9]+(?:[._-][a-z0-9]+)*"
_IMG_HUB_PART = r"(?!localhost(?:/|:|@|$))[a-z0-9]+(?:[_-][a-z0-9]+)*"  # no dot: a dotted first part is a registry
_IMG_TAIL = r"(?::[A-Za-z0-9_][A-Za-z0-9._-]{0,127})?(?:@sha256:[0-9a-f]{64})?"
_IMAGE_RES = (re.compile(r"(?:ghcr\.io|quay\.io|docker\.io)/" + _IMG_PART + r"(?:/" + _IMG_PART + r")*" + _IMG_TAIL),
              re.compile(_IMG_PART + _IMG_TAIL),
              re.compile(_IMG_HUB_PART + r"(?:/" + _IMG_PART + r")+" + _IMG_TAIL))
_INADDR_RE = re.compile(r"https?://" + _IN_CLUSTER + r"(?::([0-9]{1,5}))?(?:/[A-Za-z0-9/._-]*)?")


def _int_rule(lo, hi):
    return lambda v: re.fullmatch(r"[0-9]{1,9}", v) is not None and lo <= int(v) <= hi


def _inaddr(v):
    m = _INADDR_RE.fullmatch(v)
    return m is not None and (m.group(1) is None or 1 <= int(m.group(1)) <= 65535)


RULE_FUNCS = {
    "QTY": lambda v: len(v) <= 16 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:m|k|M|G|T|P|E|Ki|Mi|Gi|Ti|Pi|Ei)?", v) is not None,
    "IMAGE": lambda v: any(rx.fullmatch(v) for rx in _IMAGE_RES),
    "PROTO": lambda v: v in ("TCP", "UDP", "SCTP"),
    "SVCTYPE": lambda v: v in ("ClusterIP", "NodePort", "LoadBalancer"),
    "PORTNAME": lambda v: re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,13}[a-z0-9])?", v) is not None,
    "LABEL": lambda v: re.fullmatch(r"(?:[A-Za-z0-9](?:[A-Za-z0-9._-]{0,61}[A-Za-z0-9])?)?", v) is not None,
    "FLAG": lambda v: re.fullmatch(r"|0|1|true|false|yes|no|on|off", v, re.I) is not None,
    "ENVNAME": lambda v: v in ("production", "development", "staging", "test"),
    "INADDR": _inaddr,
    "INHOST": lambda v: re.fullmatch(_IN_CLUSTER, v) is not None,
    "SECONDS": lambda v: re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,3})?", v) is not None,
}
RULE_NAMES = ("INT(lo,hi)",) + tuple(RULE_FUNCS)


def rule_ok(rule, value):
    """True when value obeys rule: a rule name, INT(lo,hi), or two joined by " or "."""
    for one in rule.split(" or "):
        m = re.fullmatch(r"INT\(([0-9]+),([0-9]+)\)", one)
        fn = _int_rule(int(m.group(1)), int(m.group(2))) if m else RULE_FUNCS[one]
        if fn(value):
            return True
    return False


# --------------------------------------------------------------------------
# the field table (the page's tables, as data; a test checks the two say the same)

_PORT_C = "containers[<name>].ports[<containerPort>/<protocol>]"
_PORT_S = ".spec.ports[<port>/<protocol>]"
_RES_SHAPE = "containers[<name>].resources.{requests,limits}.{cpu,memory,ephemeral-storage}"
FIELD_TABLE = {
    "workload": {
        ".spec.replicas": "INT(0,100)",
        ".metadata.labels.<key>": "LABEL",
        ".spec.selector.matchLabels.<key>": "LABEL",
        ".spec.template.metadata.labels.<key>": "LABEL",
        "containers[<name>].image": "IMAGE",
        "initContainers[<name>].image": "IMAGE",
        _RES_SHAPE: "QTY",
        _PORT_C + ".containerPort": "INT(1,65535)",
        _PORT_C + ".protocol": "PROTO",
        _PORT_C + ".name": "PORTNAME",
        "containers[<name>].env[<NAME>].value": "that key's rule",
        ".spec.volumeClaimTemplates[<name>].spec.resources.requests.storage": "QTY",
    },
    "configmap": {
        "APP_ENV": "ENVNAME", "LANGFUSE_TRACING_ENVIRONMENT": "ENVNAME",
        "GYA_DEBUG_STAGES": "FLAG", "GILL_STRUCTURED_ANSWER": "FLAG",
        "WEAVIATE_URL": "INADDR", "MINIO_HTTP_ENDPOINT": "INADDR", "LITELLM_PROXY_URL": "INADDR",
        "WEAVIATE_GRPC_HOST": "INHOST",
        "WEAVIATE_PORT": "INT(1,65535)", "WEAVIATE_GRPC_PORT": "INT(1,65535)",
        "LITELLM_EMBED_CONNECT_TIMEOUT_S": "SECONDS", "LITELLM_EMBED_READ_TIMEOUT_S": "SECONDS",
        ".metadata.labels.<key>": "LABEL",
    },
    "service": {
        ".spec.type": "SVCTYPE",
        ".metadata.labels.<key>": "LABEL",
        ".spec.selector.<key>": "LABEL",
        _PORT_S + ".port": "INT(1,65535)",
        _PORT_S + ".targetPort": "INT(1,65535) or PORTNAME",
        _PORT_S + ".protocol": "PROTO",
        _PORT_S + ".name": "PORTNAME",
    },
}
# read for presence only (the structure call), their values never
PRESENCE_ONLY_KEYS = ("LANGFUSE_BASE_URL", "LANGFUSE_PUBLIC_KEY", "CLERK_ISSUER", "VITE_CLERK_PUBLISHABLE_KEY")
CONFIG_KEYS = {k: r for k, r in FIELD_TABLE["configmap"].items() if not k.startswith(".")}
GROUP_OF = {"Deployment": "workload", "StatefulSet": "workload", "ConfigMap": "configmap", "Service": "service"}


# --------------------------------------------------------------------------
# the fixed templates: one per kind, printing only the listed fields

def _tok(expr):
    return '{{printf "%q" (printf "%v" ' + expr + ")}}"


def _has(expr):
    return '{{if ne (printf "%T" ' + expr + ') "<nil>"}}'


def _line(tag, *toks):
    return tag + "".join(" " + t for t in toks) + "\n"


_QC, _QN, _QP = '{{printf "%q" $c}}', '{{printf "%q" $n}}', '{{printf "%q" $pt}}'
_QPR, _QK, _QV = '{{printf "%q" $pr}}', '{{printf "%q" $k}}', '{{printf "%q" $v}}'
_NAMES = " ".join('"' + k + '"' for k in CONFIG_KEYS)


def _map(tag, rng):
    """One line per entry of a map (labels, a selector): its key and its value."""
    return "{{range $k, $v := " + rng + "}}" + _line(tag, _QK, _QV) + "{{end}}"


def _ports(fields, lead, value_of):
    t = '{{range .ports}}{{$pt := printf "%v" .' + value_of + '}}{{$pr := ""}}{{with .protocol}}{{$pr = printf "%v" .}}{{end}}'
    for fld in fields:
        t += _has("." + fld) + _line("P", *lead, _QP, _QPR, '"' + fld + '"', _tok("." + fld)) + "{{end}}"
    return t + "{{end}}"


def _workload():
    t = _has(".spec.replicas") + _line("R", _tok(".spec.replicas")) + "{{end}}"
    t += "{{with .metadata}}" + _map("L", ".labels") + "{{end}}"
    t += "{{with .spec}}{{with .selector}}" + _map("M", ".matchLabels") + "{{end}}{{end}}"
    t += "{{with .spec}}{{with .template}}{{with .metadata}}" + _map("T", ".labels") + "{{end}}{{end}}{{end}}"
    t += "{{with .spec}}{{with .template}}{{with .spec}}"
    for kind in ("containers", "initContainers"):
        q = '"' + kind + '"'
        t += "{{range ." + kind + '}}{{$c := printf "%v" .name}}'
        t += _has(".image") + _line("I", q, _QC, _tok(".image")) + "{{end}}"
        t += "{{with .resources}}"
        for sect in ("requests", "limits"):
            t += "{{with ." + sect + "}}"
            for res in ("cpu", "memory", "ephemeral-storage"):
                x = '(index . "' + res + '")'
                t += _has(x) + _line("Q", q, _QC, '"' + sect + '"', '"' + res + '"', _tok(x)) + "{{end}}"
            t += "{{end}}"
        t += "{{end}}"
        if kind == "containers":
            t += _ports(("containerPort", "protocol", "name"), (q, _QC), "containerPort")
            t += ('{{range .env}}{{$n := printf "%v" .name}}{{if eq $n ' + _NAMES + "}}"
                  + _has(".value") + _line("E", q, _QC, _QN, _tok(".value")) + "{{end}}{{end}}{{end}}")
        t += "{{end}}"
    t += "{{end}}{{end}}{{end}}"
    t += ('{{with .spec}}{{range .volumeClaimTemplates}}{{$v := printf "%v" .metadata.name}}{{with .spec}}{{with .resources}}'
          "{{with .requests}}" + _has(".storage") + _line("V", _QV, _tok(".storage")) + "{{end}}" * 6)
    return t


def _configmap():
    return ("{{with .metadata}}" + _map("L", ".labels") + "{{end}}"
            + "{{range $k, $v := .data}}{{if eq $k " + _NAMES + "}}" + _line("D", _QK, _QV) + "{{end}}{{end}}")


def _service():
    t = "{{with .metadata}}" + _map("L", ".labels") + "{{end}}{{with .spec}}"
    t += _has(".type") + _line("Y", _tok(".type")) + "{{end}}" + _map("S", ".selector")
    return t + _ports(("port", "targetPort", "protocol", "name"), (), "port") + "{{end}}"


TEMPLATE_WORKLOAD = _workload()
TEMPLATE_CONFIGMAP = _configmap()
TEMPLATE_SERVICE = _service()
TEMPLATE_OF = {"deployments.apps": TEMPLATE_WORKLOAD, "statefulsets.apps": TEMPLATE_WORKLOAD,
               "configmaps": TEMPLATE_CONFIGMAP, "services": TEMPLATE_SERVICE}
STRUCTURE_OUTPUT = "jsonpath={.metadata.managedFields}"


# --------------------------------------------------------------------------
# the one place a kubectl argv is built

def build_argv(context, namespace, resource, name, form="values"):
    """form "values": the kind's fixed go-template. form "structure": the managedFields as JSON.
    No other output format exists."""
    if resource not in RESOURCES:
        raise ValueError("refused: %r is not on the resource allow-list" % (resource,))
    if not name:
        raise ValueError("refused: reads are by name only")
    if form == "values":
        tail = ["-o", "go-template=" + TEMPLATE_OF[resource]]
    elif form == "structure":
        tail = ["-o", STRUCTURE_OUTPUT, "--show-managed-fields"]
    else:
        raise ValueError("refused: %r is not a form of read" % (form,))
    argv = ["kubectl", "--context", context, "-n", namespace, "get", "%s/%s" % (resource, name)] + tail
    low = " ".join(argv).lower()
    if "secret" in low:
        raise ValueError("refused: a kubectl argument names a secret")
    if "cloudflared" in low:
        raise ValueError("refused: a kubectl argument names cloudflared")
    return argv


# --------------------------------------------------------------------------
# the read list: from the render of this commit, capped by the role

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
    and kinds only. Each is a NOT-COMPARED-KIND row and a gap.
    Filled by read_plan, so a caller that replaces read_plan still gets it."""
    k = (site, role or DEFAULT_ROLE)
    read_plan(chart, site, role)
    if k not in _NOT_COMPARED:  # _PLAN was filled some other way: build both again
        _PLAN.pop(k, None)
        read_plan(chart, site, role)
    return list(_NOT_COMPARED[k])


def read_plan(chart, site, role=None):
    """(names, unread): {namespace: {resource: [name]}} and {Kind/name: letters}. The names are
    the render CAPPED BY THE ROLE: only a name in both is ever read. Letters:
      N  the tunnel, by name;
      R  the role file does not name it.
    Only names and letters leave this function: rendered objects are dropped
    before anything is kept."""
    role = role or DEFAULT_ROLE
    if (site, role) not in _PLAN:
        releases = chart.LIVE if site == "live" else chart.TEST
        allowed = load_role(chart, role)
        ns_of, other = {}, set()
        for release, ns, values in releases:
            for d in chart._render_one(release, ns, values):
                if d.get("kind") in COMPARED_KINDS:
                    ns_of["%s/%s" % (d["kind"], d["metadata"]["name"])] = ns
                elif d.get("kind") != "Secret":
                    other.add("%s/%s" % (d.get("kind"), (d.get("metadata") or {}).get("name")))
        unread = {}
        for key, ns in ns_of.items():
            kind, name = key.split("/", 1)
            letters = "N" if "cloudflared" in name.lower() else ""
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
        _PLAN[(site, role)] = (names, unread)
        _NOT_COMPARED[(site, role)] = sorted(other)
    return _PLAN[(site, role)]


# --------------------------------------------------------------------------
# reading: the values call

_LINE_RE = re.compile(r'[A-Z]( "(?:[^"\\]|\\.)*")+')
_TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_KINDS_C = ("containers", "initContainers")
_SECTIONS = ("requests", "limits")
_RESOURCES_C = ("cpu", "memory", "ephemeral-storage")


def _port_key(port, proto):
    return "/".join(x for x in (port, proto) if x)


def _w_resource(k, c, sect, res, v):
    if k not in _KINDS_C or sect not in _SECTIONS or res not in _RESOURCES_C:
        raise ValueError
    return (_RES_SHAPE, ".spec.template.spec.%s[%s].resources.%s.%s" % (k, c, sect, res), v, [c])


def _w_port(k, c, port, proto, fld, v):
    if k != "containers" or fld not in ("containerPort", "protocol", "name"):
        raise ValueError
    return (_PORT_C + "." + fld, ".spec.template.spec.containers[%s].ports[%s].%s" % (c, _port_key(port, proto), fld),
            v, [c, port, proto])


def _w_image(k, c, v):
    if k not in _KINDS_C:
        raise ValueError
    return ("%s[<name>].image" % k, ".spec.template.spec.%s[%s].image" % (k, c), v, [c])


def _w_env(k, c, n, v):
    if k != "containers" or n not in CONFIG_KEYS:
        raise ValueError
    return ("containers[<name>].env[<NAME>].value", ".spec.template.spec.containers[%s].env[%s].value" % (c, n),
            v, [c, n], CONFIG_KEYS[n])


def _lab(shape, root):
    return lambda k, v: (shape, root + k, v, [k])


def _s_port(port, proto, fld, v):
    if fld not in ("port", "targetPort", "protocol", "name"):
        raise ValueError
    return (_PORT_S + "." + fld, ".spec.ports[%s].%s" % (_port_key(port, proto), fld), v, [port, proto])


def _d_key(k, v):
    if k not in CONFIG_KEYS:
        raise ValueError
    return (k, ".data." + k, v, [k], CONFIG_KEYS[k])


# tag -> (token count, builder returning (table shape, path, value, names[, rule]))
LINE_SPECS = {
    "workload": {
        "R": (1, lambda v: (".spec.replicas", ".spec.replicas", v, [])),
        "L": (2, _lab(".metadata.labels.<key>", ".metadata.labels.")),
        "M": (2, _lab(".spec.selector.matchLabels.<key>", ".spec.selector.matchLabels.")),
        "T": (2, _lab(".spec.template.metadata.labels.<key>", ".spec.template.metadata.labels.")),
        "I": (3, _w_image), "Q": (5, _w_resource), "P": (6, _w_port), "E": (4, _w_env),
        "V": (2, lambda n, v: (".spec.volumeClaimTemplates[<name>].spec.resources.requests.storage",
                               ".spec.volumeClaimTemplates[%s].spec.resources.requests.storage" % n, v, [n])),
    },
    "configmap": {"L": (2, _lab(".metadata.labels.<key>", ".metadata.labels.")), "D": (2, _d_key)},
    "service": {
        "Y": (1, lambda v: (".spec.type", ".spec.type", v, [])),
        "L": (2, _lab(".metadata.labels.<key>", ".metadata.labels.")),
        "S": (2, _lab(".spec.selector.<key>", ".spec.selector.")),
        "P": (4, _s_port),
    },
}


def parse_values(group, text, where):
    """(vals, withheld) from a values call's stdout. vals {path: (raw, broken rule or None)};
    withheld [(path, "NAME" or the rule)]. A token is never decoded: a backslash breaks its rule.
    A line that is not a tag and %q tokens is a ReadFault."""
    bad = ReadFault("%s: template output malformed" % where)
    lines = text.split("\n")
    if lines[-1] != "":
        raise bad
    vals, withheld = {}, []
    for line in lines[:-1]:
        if not _LINE_RE.fullmatch(line):
            raise bad
        spec = LINE_SPECS[group].get(line[0])
        toks = _TOKEN_RE.findall(line[1:])
        if spec is None or len(toks) != spec[0]:
            raise bad
        try:
            got = spec[1](*toks)
        except ValueError:
            raise bad from None
        shape, path, value, names = got[:4]
        rule = got[4] if len(got) > 4 else FIELD_TABLE[group][shape]
        if path in vals:
            raise ReadFault("%s: the object repeats one listed field (a duplicate env name or port); "
                            "not compared" % where)
        if any(n and not NAME_RE.fullmatch(n) for n in names):
            broken = "NAME"  # the value is withheld too, and counted once
        else:
            broken = None if rule_ok(rule, value) else rule
        if broken:
            withheld.append((path, broken))
        vals[path] = (value, broken)
    return vals, withheld


# --------------------------------------------------------------------------
# reading: the structure call (managedFields -> field paths, no values)

def _digest(obj):
    """12 hex digits of HMAC-SHA256 over the object's canonical JSON, keyed with RUN_SALT."""
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(RUN_SALT, blob, hashlib.sha256).hexdigest()[:12]


def _merge_key(obj):
    if not isinstance(obj, dict) or not obj:
        raise ValueError
    if "name" in obj:
        parts = [obj["name"]]
    elif "containerPort" in obj or "port" in obj:
        parts = [obj.get("containerPort", obj.get("port")), obj.get("protocol")]
    elif "mountPath" in obj:
        parts = [obj["mountPath"]]
    elif "devicePath" in obj:
        parts = [obj["devicePath"]]
    else:
        return "[(member %s)]" % _digest(obj)
    return "[%s]" % "/".join(str(p) for p in parts if p is not None)


def _step(key):
    if key == ".":
        return None
    kind, _, rest = key.partition(":")
    if kind == "f":
        return "." + rest
    if kind == "k":
        return _merge_key(json.loads(rest))
    if kind == "v":
        try:
            member = json.loads(rest)
        except ValueError:
            member = rest
        return "[(member %s)]" % _digest(member)  # never the member's text
    if kind == "i" and rest.isdigit():
        return "[%s]" % rest
    raise ValueError


def _walk(node, prefix, out):
    if not isinstance(node, dict):
        raise ValueError
    for key, child in node.items():
        step = _step(key)
        if step is None:
            continue
        out.add(prefix + step)
        _walk(child, prefix + step, out)


def _dropped(path):
    for d in DROP_PATHS:
        if path == d or path.startswith(d + ".") or path.startswith(d + "["):
            return True
    return False


def _under(path, prefix):
    return path == prefix or path.startswith((prefix + ".", prefix + "["))


def _kept(path):
    if _under(path, ".status") or _dropped(path):
        return False
    if _under(path, ".metadata") and not any(_under(path, k) for k in META_KEPT):
        return False
    return True


def struct_paths(mf):
    """Field paths of everything but the status subresource, minus .metadata other than labels and
    annotations, minus DROP_PATHS (see META_KEPT)."""
    out = set()
    for e in mf:
        if e.get("subresource") != "status":
            _walk(e.get("fieldsV1") or {}, "", out)
    return {p for p in out if _kept(p)}


def parse_structure(text, where):
    """The kept managedFields entries (manager, operation, time, subresource, fieldsV1), and the paths."""
    try:
        doc = json.loads(text) if text.strip() else []
        if not isinstance(doc, list) or not all(isinstance(e, dict) for e in doc):
            raise ValueError
        mf = [{k: e[k] for k in ("manager", "operation", "time", "subresource", "fieldsV1") if k in e} for e in doc]
        return mf, struct_paths(mf)
    except (ValueError, RecursionError):
        raise ReadFault("%s: managedFields output malformed" % where) from None


# --------------------------------------------------------------------------
# reading: the kubectl calls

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


def _run_kubectl(argv, where, env=None):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=KUBECTL_TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        raise ReadFault("%s: kubectl timed out after %ss" % (where, KUBECTL_TIMEOUT)) from None
    except OSError:
        raise ReadFault("%s: kubectl could not be run" % where) from None
    return p.returncode == 0, p.stdout, p.stderr, p.returncode


def _offline_argv(path, argv):
    """The same -o as the get argv, over a saved object, with no server: annotate --local."""
    return ["kubectl", "annotate", "--local", "-f", path, "parity-probe=x"] + argv[argv.index("-o"):]


def _call(site, context, namespace, resource, name, form, from_dir, where):
    """(ok, stdout, stderr, exit code) of one of the two calls."""
    argv = build_argv(context, namespace, resource, name, form)
    if not from_dir:
        return _run_kubectl(argv, where)
    base = os.path.join(from_dir, site, namespace, resource, name)
    if os.path.exists(base + ".forbidden"):
        return False, "", "Error from server (Forbidden): saved marker", 1
    if not os.path.exists(base + ".json"):
        return False, "", "Error from server (NotFound): not found", 1
    return _run_kubectl(_offline_argv(base + ".json", argv), where, env=dict(os.environ, KUBECONFIG="/dev/null"))


def fetch(site, context, namespace, resource, name, from_dir=None):
    """The object's record, or None when it is NotFound. Anything else wrong is a ReadFault.
    Record: vals {path: (raw, broken rule or None)}, paths (every field path), mf (kept managedFields),
    withheld [(path, why)]."""
    where = "%s/%s/%s/%s" % (site, namespace, resource, name)
    out = {}
    for form in ("values", "structure"):
        ok, raw, err, code = _call(site, context, namespace, resource, name, form, from_dir, where)
        if not ok:
            if form == "values" and _classify(err) == "missing":
                return None
            # exit code and a fixed class only: kubectl's own text may carry a value
            raise ReadFault("%s: kubectl failed (exit %s, %s)" % (where, code, _fault_class(err)))
        out[form] = raw
    vals, withheld = parse_values(GROUP_OF[KIND_OF[resource]], out["values"], where)
    mf, paths = parse_structure(out["structure"], where)
    return {"vals": vals, "paths": paths | set(vals), "mf": mf, "withheld": withheld}


def read_site(site, context, plan, from_dir):
    """({"Kind/name": record}, [Kind/name that is NotFound])."""
    out, missing = {}, []
    for ns in sorted(plan):
        for resource in RESOURCES:
            for name in plan[ns].get(resource, []):
                key = "%s/%s" % (KIND_OF[resource], name)
                if key in out or key in missing:
                    raise ReadFault("two objects of one site are both %s" % key)
                rec = fetch(site, context, ns, resource, name, from_dir)
                if rec is None:
                    missing.append(key)
                else:
                    out[key] = rec
    return out, missing


# --------------------------------------------------------------------------
# comparison

def _cell(rec, path):
    if path in rec["vals"]:
        raw, broken = rec["vals"][path]
        return "(withheld: breaks %s)" % broken if broken else raw
    return "(present)" if path in rec["paths"] else "(absent)"


def _top_most(paths):
    """Only the top-most of a subtree: drop a path whose ancestor is also in the set."""
    return [p for p in paths
            if not any(p != q and p.startswith(q) and p[len(q)] in ".[" for q in paths)]


def compare(live, test, spec, normalized, skip=()):
    """diffs (object, path, side, live_cell, test_cell), and {normalize id: count}. A field
    on one site only is a difference ("(present)" / "(absent)"); a listed value that differs is one too."""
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
        a, b = live[key], test[key]
        differing = []
        for path in sorted(a["paths"] | b["paths"]):
            if (path in a["paths"]) != (path in b["paths"]):
                differing.append(path)
                continue
            if path not in a["vals"] or path not in b["vals"]:
                continue
            av, bv = a["vals"][path][0], b["vals"][path][0]
            if av == bv:
                continue
            hit = None
            for r in rules:
                if normalized(r, path, av, bv):
                    hit = r["id"]
                    break
            if hit:
                fired[hit] += 1
            else:
                differing.append(path)
        for path in _top_most(differing):
            diffs.append((key, path, "both", _cell(a, path), _cell(b, path)))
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


_PATH_RE = re.compile(r"(?:\.[A-Za-z0-9._/-]{1,128}|\[[A-Za-z0-9._/-]{1,128}\]|\[\(member [0-9a-f]{12}\)\])+")


def _safe_path(p):
    """A diff path comes from the cluster object (an env name, a data key, a label key). It is
    printed only if every part obeys the name rule: an allow-list, nothing is looked for."""
    return p if isinstance(p, str) and _PATH_RE.fullmatch(p) else "<path withheld>"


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


def _safe_word(v):
    """A field manager or operation is free text that any client can set. It is printed only if it
    is made of name characters (the whole string: fullmatch, so a trailing newline is withheld)."""
    return v if isinstance(v, str) and WORD_RE.fullmatch(v) else "<manager name withheld>"


def drift_rows(site, objs):
    rows = []
    for key in sorted(objs):
        mf = objs[key]["mf"]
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
    lplan, lunread = read_plan(chart, "live", args.role)
    tplan, tunread = read_plan(chart, "test", args.role)
    for site, plan in (("live", lplan), ("test", tplan)):
        if not any(lst for per in plan.values() for lst in per.values()):
            raise ReadFault("nothing is planned to be read on the %s site (the render and the "
                            "role leave no object); nothing was checked" % site)
    live, lmiss = read_site("live", args.live_context, lplan, args.from_dir)
    test, tmiss = read_site("test", args.test_context, tplan, args.from_dir)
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

    held = [(site, key, path, why) for site, objs in (("live", live), ("test", test))
            for key, rec in sorted(objs.items()) for path, why in rec["withheld"]]
    print("\nWITHHELD (a value or name broke its rule; never printed)")
    for site, key, path, why in held:
        print("  site=%s object=%s path=%s breaks %s" % (site, key, _safe_path(path), why))
    if not held:
        print("  none")

    print("\nrunning image digests: not read (the role has no pod access, by design)")

    drift = drift_rows("live", live) + drift_rows("test", test)
    print("\nDRIFT (writes by a manager other than helm after helm's last write)")
    for r in drift:
        print("  site=%s object=%s manager=%s operation=%s time=%s" % r)
    if not drift:
        print("  none")

    # a declared difference about an object that is read on neither site is not checked at all;
    # not counted, the object is already a gap
    never = set(lunread) | set(tunread) | set(lnc) | set(tnc)
    for ei, d in enumerate(spec.get("differences") or []):
        obj = str(d.get("object"))
        if obj not in live and obj not in test and (obj in never or obj.startswith("Secret/")):
            print("NOTE: declared difference #%d (%s) is not checked: the object is not read"
                  % (ei, obj if NAME_RE.fullmatch(obj) else "<name withheld>"))

    statuses = [r[4] for r in rows]
    undeclared = sum(s == "UNDECLARED" for s in statuses)
    missing = sum(s.startswith("MISSING:") for s in statuses)
    stale = sum(s.startswith("STALE:") for s in statuses)
    uncheck = sum(s.startswith("UNCHECKABLE:") for s in statuses)
    declared = sum(s.startswith("declared:") for s in statuses)
    unread_n = len(lunread) + len(tunread)
    nc_n = len(lnc) + len(tnc)
    print("\nSUMMARY: declared=%d undeclared=%d missing=%d uncheckable=%d stale=%d drift=%d "
          "unread=%d not-compared=%d withheld=%d same-after-normalize=%d" % (
              declared, undeclared, missing, uncheck, stale, len(drift), unread_n, nc_n, len(held), same))
    code = exit_code(undeclared, missing, stale, drift, unread_n + nc_n + len(held), uncheck)
    if code == 3:
        print("LEVEL WITH GAPS: %d unread, %d uncheckable, %d objects of kinds not compared, "
              "%d values or names withheld (no undeclared difference in what was read)"
              % (unread_n, uncheck, nc_n, len(held)))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(usage=argparse.SUPPRESS, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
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
