"""The paths setting, for public-repo code (LOCK PATHS: RULING_20261214a as amended by RULING_20261214c).

Written into a public-repo worktree as pipeline/common/paths_reader.py by the private repo's
body_shadow_vol1/body_shadow/fullrun_20261116/driver/paths_apply.py; its sha256 is in that
tool's report. Do not edit it by hand: change the source in the private repo and re-apply.

The one roots file is the private repo's
  body_shadow_vol1/body_shadow/fullrun_20261116/driver/paths_setting.json
read through the variable GYA_DV_WORKTREE (the lane's own private-repo worktree). Nothing is
imported from the private repo and no part of the table is copied here. Both variables,
GYA_DATA_ROOT and GYA_DV_WORKTREE, must name existing folders, or loading refuses.

A public file loads this by path from its own worktree and binds _R = for_file(__file__).
Tokens: @data = GYA_DATA_ROOT, @repo = GYA_DV_WORKTREE, @pub = the calling file's worktree,
@laptop-only:N = /LAPTOP-ONLY:N (a path that cannot exist), ~ = home. A laptop path under no
key raises LaptopPathError; nothing is guessed. Stdlib only.
"""
import hashlib
import json
import os
import re
from pathlib import Path

DATA_VAR, DV_VAR = 'GYA_DATA_ROOT', 'GYA_DV_WORKTREE'
SETTING_REL = 'body_shadow_vol1/body_shadow/fullrun_20261116/driver/paths_setting.json'
POISON = '/LAPTOP-ONLY:'


class PathsSettingError(RuntimeError):
    pass


class LaptopPathError(ValueError):
    pass


def _required(var):
    v = os.environ.get(var)
    if not v:
        raise PathsSettingError(f'{var} is not set (the paths setting needs {DATA_VAR} and {DV_VAR})')
    d = Path(v).expanduser()
    if not d.is_dir():
        raise PathsSettingError(f'{var} names a folder that does not exist: {v}')
    return d.resolve()


DATA = _required(DATA_VAR)
REPO = _required(DV_VAR)
SETTING = REPO / SETTING_REL
if not SETTING.is_file():
    raise PathsSettingError(f'{DV_VAR} names {REPO}, which holds no {SETTING_REL}')
SETTING_BYTES = SETTING.read_bytes()
_TABLE = json.loads(SETTING_BYTES.decode('utf-8'))


def _norm(p):
    s = str(p).replace('\\', '/')
    s = re.sub(r'/{2,}', '/', s)
    m = re.match(r'^/([a-zA-Z])/', s)
    if m:
        s = m.group(1).upper() + ':/' + s[3:]
    if re.match(r'^[a-zA-Z]:/', s):
        s = s[0].upper() + s[1:]
    return s


def _toplevel(p):
    p = Path(p).resolve()
    for d in [p] + list(p.parents):
        if (d / '.git').exists():
            return d
    return None


ROOTS = sorted(((_norm(k).rstrip('/'), v.rstrip('/')) for k, v in _TABLE['roots'].items()),
               key=lambda kv: -len(kv[0]))


def is_laptop_path(p):
    return bool(re.match(r'^([a-zA-Z]:[\\/]|/[a-zA-Z]/)', str(p)))


def _expand(v, pub, key):
    if v.startswith('@laptop-only:'):
        return POISON + v[len('@laptop-only:'):]
    for tok, val in (('@data', DATA), ('@repo', REPO), ('@pub', pub)):
        if v == tok or v.startswith(tok + '/'):
            if val is None:
                raise LaptopPathError(f'{key}: {tok} is undefined: the caller is not in a public-repo worktree')
            return str(val) + v[len(tok):]
    return str(Path(v).expanduser())


def for_file(caller_file):
    """A translate() for the calling file: laptop path (str) -> this machine's path (str)."""
    top = _toplevel(caller_file)
    pub = None if top is None or (top / SETTING_REL).is_file() else str(top)

    def translate(p):
        if not is_laptop_path(p):
            return p
        s = _norm(p)
        for key, value in ROOTS:
            if s == key or s.startswith(key + '/'):
                return _expand(value, pub, key) + s[len(key):]
        raise LaptopPathError(f'laptop path under no key of paths_setting.json: {s[:80]}')
    translate.repo, translate.pub = str(REPO), pub
    return translate


def realized(caller_file):
    """The values in force, for a lock or run header."""
    top = _toplevel(caller_file)
    return {'setting': str(SETTING), 'reader': str(Path(__file__).resolve()),
            'setting_sha256': hashlib.sha256(SETTING_BYTES).hexdigest(),
            'reader_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            DATA_VAR: str(DATA), DV_VAR: str(REPO), 'pub': None if top is None else str(top)}
