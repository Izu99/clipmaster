"""Text transformations applied on paste.

Windows only offers "paste as plain text"; this is the same idea generalised.
"""

import base64
import json
import re
import urllib.parse


def _plain(s):
    return s


def _upper(s):
    return s.upper()


def _lower(s):
    return s.lower()


def _title(s):
    return s.title()


def _trim(s):
    return "\n".join(line.rstrip() for line in s.strip().splitlines())


def _single_line(s):
    return re.sub(r"\s+", " ", s).strip()


def _b64_encode(s):
    return base64.b64encode(s.encode()).decode()


def _b64_decode(s):
    try:
        return base64.b64decode(s.strip(), validate=True).decode("utf-8", "replace")
    except Exception:
        return s


def _url_encode(s):
    return urllib.parse.quote(s, safe="")


def _url_decode(s):
    return urllib.parse.unquote(s)


def _json_pretty(s):
    try:
        return json.dumps(json.loads(s), indent=2, ensure_ascii=False)
    except (json.JSONDecodeError, ValueError):
        return s


def _slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# (id, menu label, function)
TRANSFORMS = [
    ("plain",      "Paste as plain text", _plain),
    ("trim",       "Trim whitespace",     _trim),
    ("single",     "Collapse to one line", _single_line),
    ("upper",      "UPPERCASE",           _upper),
    ("lower",      "lowercase",           _lower),
    ("title",      "Title Case",          _title),
    ("slug",       "slugify",             _slugify),
    ("json",       "Pretty-print JSON",   _json_pretty),
    ("b64enc",     "Base64 encode",       _b64_encode),
    ("b64dec",     "Base64 decode",       _b64_decode),
    ("urlenc",     "URL encode",          _url_encode),
    ("urldec",     "URL decode",          _url_decode),
]

_BY_ID = {t[0]: t for t in TRANSFORMS}


def apply(transform_id, text):
    entry = _BY_ID.get(transform_id)
    return entry[2](text) if entry else text


# ---- content classification, used to tag rows and drive the filter chips ----

_URL_RE = re.compile(r"^\s*(https?|ftp|magnet|mailto):\S+\s*$", re.I)
_COLOR_RE = re.compile(r"^\s*(#[0-9a-f]{3,8}|rgba?\([^)]*\)|hsla?\([^)]*\))\s*$", re.I)


def classify(text):
    if not text:
        return "text"
    if _URL_RE.match(text):
        return "link"
    if _COLOR_RE.match(text):
        return "color"
    return "text"
