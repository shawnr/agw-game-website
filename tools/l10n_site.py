#!/usr/bin/env python3
"""Translated copies of agw-game.com, built from the English pages.

The English HTML under src/ is the only source anyone edits. This script
pulls every piece of player-visible text out of it, looks each piece up in
l10n/<lang>.json, and writes src/<lang>/... with the same layout.

    python3 tools/l10n_site.py build     # refresh catalog, English managed blocks, src/uk/
    python3 tools/l10n_site.py check     # fails if anything is missing, stale or out of date
    python3 tools/l10n_site.py check --draft   # same, but untranslated text is only counted
    python3 tools/l10n_site.py status    # how much is translated

See README.md ("Translations") for the workflow. Python 3.8+, no packages.

How a page is cut into pieces
-----------------------------
* A piece is a run of text plus inline tags (a, strong, em, span, kbd, br,
  img, ...) inside one block element. Inline tags become numbered
  placeholders, so a link moves with its words: "See <1>Operations</1>."
* Translatable attributes are pieces of their own: alt, title, aria-label,
  aria-roledescription, aria-valuetext, placeholder, and the content of the
  description / og:title / og:description / twitter meta tags.
* <script>, <style>, <svg>, comments and anything with translate="no" are
  left alone. Text without a letter in it ("19", "--:--") is left alone.
* A piece is keyed by its English text, so the same sentence on two pages
  is translated once. Editing an English sentence makes a new key; the old
  translation then shows up as stale until it is removed.

Text set by the site's scripts lives in each page's
<template id="l10n-js"> as <p data-k="key">English text</p>; src/lang.js
reads it (window.agwT). Placeholders in braces ({name}) must survive
translation.

Managed blocks (written by `build`, never edit by hand):
  <!-- l10n:head -->   canonical + hreflang links + og:locale, in every page
  <!-- l10n:switch --> the language link; place the empty marker pair
                       where the link should appear
"""

import argparse
import hashlib
import html
import json
import os
import posixpath
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
L10N = os.path.join(ROOT, "l10n")
SITE = "https://agw-game.com"

LANGS = {
    # code: (og:locale, link text shown on the OTHER language's pages)
    "uk": {"locale": "uk_UA", "name": "Українська", "decimal": ","},
}
EN = {"locale": "en_US", "name": "English"}

INLINE = {
    "a", "abbr", "b", "bdi", "bdo", "br", "cite", "code", "data", "dfn", "em",
    "i", "img", "kbd", "mark", "q", "s", "samp", "small", "span", "strong",
    "sub", "sup", "time", "u", "var", "wbr",
}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr"}
TEXT_ATTRS = {"alt", "title", "aria-label", "aria-roledescription",
              "aria-valuetext", "placeholder"}
META_TEXT = {"description", "og:title", "og:description", "og:image:alt",
             "twitter:title", "twitter:description", "twitter:image:alt"}
URL_ATTRS = {"href", "src", "poster", "action", "data-src"}

TOKEN_RE = re.compile(
    r"(?P<managed><!-- l10n:(?P<mname>\w+) -->.*?<!-- /l10n:(?P=mname) -->)"
    r"|(?P<raw><!--.*?-->|<(?P<rawtag>script|style|svg)\b[^>]*>.*?</(?P=rawtag)\s*>|<[!?][^>]*>)"
    r"|(?P<close></(?P<cname>[a-zA-Z][\w-]*)\s*>)"
    r"|(?P<open><(?P<oname>[a-zA-Z][\w-]*)(?P<attrs>(?:\"[^\"]*\"|'[^']*'|[^'\">])*)>)"
    r"|(?P<text>[^<]+)",
    re.S | re.I,
)
ATTR_RE = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>"']+))?""")
LETTER_RE = re.compile(r"[^\W\d_]", re.U)
WS_RE = re.compile(r"[ \t\r\n\f]+")
PH_RE = re.compile(r"</?\d+/?>")
BRACE_RE = re.compile(r"\{[\w.]+\}")
MANAGED_RE = re.compile(r"<!-- l10n:(\w+) -->.*?<!-- /l10n:\1 -->", re.S)


# ---------------------------------------------------------------- helpers

PAGE_EXTRA = "@page."   # uk.json keys placed in the page, not in the script template


NUMBER_ONLY_RE = re.compile(r"^(\s*[+\-\u2212]?\d+)\.(\d+%?\s*)$")


def local_number(text, lang):
    """A text node that is only a decimal number (table cells: "1.5", "+12.5%")
    gets the language's decimal mark. Text with words goes through uk.json."""
    mark = LANGS.get(lang, {}).get("decimal")
    if mark:
        return NUMBER_ONLY_RE.sub(lambda m: m.group(1) + mark + m.group(2), text)
    return text


def has_letter(s):
    return bool(LETTER_RE.search(s))


def norm(s):
    return WS_RE.sub(" ", s).strip()


def key_id(key):
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def esc_text(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def esc_attr(s):
    return esc_text(s).replace('"', "&quot;")


def english_pages():
    out = []
    for dirpath, dirnames, filenames in os.walk(SRC):
        rel = os.path.relpath(dirpath, SRC)
        top = rel.split(os.sep)[0]
        if top in LANGS:
            dirnames[:] = []
            continue
        for fn in filenames:
            if fn.endswith(".html"):
                out.append(os.path.normpath(os.path.join(rel, fn)).replace(os.sep, "/"))
    return sorted(out)


def page_url(rel):
    """'field-manual/index.html' -> '/field-manual/'"""
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def rel_link(from_rel, to_rel):
    """Relative href from page from_rel to page to_rel (both paths under src)."""
    start = posixpath.dirname(from_rel) or "."
    target = posixpath.relpath(to_rel, start)
    if target == "index.html":
        return "./"
    if target.endswith("/index.html"):
        return target[: -len("index.html")]
    return target


def is_page_target(path):
    """Does a relative URL (already resolved under src) name a page, not an asset?"""
    if path in ("", ".") or path.endswith("/") or path.endswith(".html"):
        return True
    return os.path.isdir(os.path.join(SRC, path))


def rebase_url(value, page_rel, lang):
    """Pages are mirrored under src/<lang>/, assets are not: point assets one level up."""
    v = value.strip()
    if not v or v.startswith(("#", "/", "data:", "mailto:", "tel:", "sms:", "javascript:")) \
            or re.match(r"^[a-z][a-z0-9+.-]*:", v, re.I):
        return value
    path = v.split("#")[0].split("?")[0]
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(page_rel), path)) if path else ""
    if not path or is_page_target(resolved):
        return value
    rest = v[len(path):]   # ?query / #fragment
    # A language's own copy of an asset sits in a <lang>/ folder beside it
    # (assets/images/field-manual/uk/fm-map.webp): use it when it exists.
    own = posixpath.join(posixpath.dirname(resolved), lang, posixpath.basename(resolved))
    if os.path.isfile(os.path.join(SRC, own)):
        resolved = own
    return posixpath.relpath(resolved, posixpath.dirname(lang + "/" + page_rel)) + rest


FIG_SHOT_RE = re.compile(
    r'<div class="fm-shot" style="max-width:\d+px">(<img src="[^"]*/(?P<name>[^/"]+)\.webp") '
    r'width="\d+" height="\d+"(?P<rest>[^>]*>)(?:<svg class="fm-shot-callouts".*?</svg>)?</div>', re.S)


def localize_figures(text, lang):
    """Field Manual screenshots: a language with its own captures
    (l10n/figures.<lang>.json, written by fm-shots/figures.py) gets their size
    and callout overlay; the image itself comes through rebase_url."""
    path = os.path.join(L10N, "figures.%s.json" % lang)
    if not os.path.isfile(path):
        return text
    with open(path, encoding="utf-8") as f:
        figs = json.load(f)

    def sub(m):
        fig = figs.get(m.group("name"))
        if not fig:
            return m.group(0)
        return ('<div class="fm-shot" style="max-width:%dpx">%s width="%d" height="%d"%s%s</div>'
                % (fig["w"], m.group(1), fig["w"], fig["h"], m.group("rest"), fig["svg"]))
    return FIG_SHOT_RE.sub(sub, text)


# ---------------------------------------------------------------- tokens

class Tok:
    __slots__ = ("kind", "src", "name", "attrs", "void", "mname")

    def __init__(self, kind, src, name=None, attrs=None, void=False, mname=None):
        self.kind, self.src, self.name, self.attrs = kind, src, name, attrs
        self.void, self.mname = void, mname


def tokenize(text):
    toks = []
    pos = 0
    for m in TOKEN_RE.finditer(text):
        if m.start() != pos:
            raise ValueError("tokenizer gap at %d" % pos)
        pos = m.end()
        if m.group("managed"):
            toks.append(Tok("managed", m.group(0), mname=m.group("mname")))
        elif m.group("raw"):
            toks.append(Tok("raw", m.group(0)))
        elif m.group("close"):
            toks.append(Tok("close", m.group(0), name=m.group("cname").lower()))
        elif m.group("open"):
            name = m.group("oname").lower()
            attrs = {}
            for a in ATTR_RE.finditer(m.group("attrs")):
                val = a.group(2)
                if val and val[0] in "\"'":
                    val = val[1:-1]
                attrs[a.group(1).lower()] = html.unescape(val) if val is not None else None
            void = name in VOID or m.group(0).rstrip(">").rstrip().endswith("/")
            toks.append(Tok("open", m.group(0), name=name, attrs=attrs, void=void))
        else:
            toks.append(Tok("text", m.group(0)))
    if pos != len(text):
        raise ValueError("tokenizer stopped at %d" % pos)
    return toks


def tag_text_attrs(tok):
    """(attr_name, english_value) pairs on this tag that are translatable."""
    out = []
    for k, v in (tok.attrs or {}).items():
        if v is None:
            continue
        if k in TEXT_ATTRS or (k == "content" and tok.name == "meta" and
                               ((tok.attrs.get("name") or tok.attrs.get("property") or "").lower() in META_TEXT)):
            if has_letter(v):
                out.append((k, norm(v)))
    return out


def rewrite_tag(tok, fn):
    """Rewrite attribute values of an open tag. fn(name, value) -> new value or None (keep)."""
    src = tok.src
    m = re.match(r"(<[a-zA-Z][\w-]*)(.*?)(/?>)$", src, re.S)
    head, body, tail = m.group(1), m.group(2), m.group(3)

    def sub(a):
        name, raw = a.group(1), a.group(2)
        if raw is None:
            return a.group(0)
        val = raw[1:-1] if raw[0] in "\"'" else raw
        new = fn(name.lower(), html.unescape(val))
        if new is None:
            return a.group(0)
        return '%s="%s"' % (name, esc_attr(new))

    return head + ATTR_RE.sub(sub, body) + tail


# ---------------------------------------------------------------- segments

class Page:
    def __init__(self, rel, text=None):
        self.rel = rel
        if text is None:
            with open(os.path.join(SRC, rel), encoding="utf-8") as f:
                text = f.read()
        self.text = text
        self.toks = tokenize(self.text)
        self.skip = self._skip_mask()
        self.segments = self._segments()   # list of (start, end, key, elems)

    def _skip_mask(self):
        """True for tokens inside an element marked translate="no" (inclusive)."""
        mask = [False] * len(self.toks)
        depth = 0
        stack = []
        for i, t in enumerate(self.toks):
            if t.kind == "open" and not t.void:
                no = depth > 0 or (t.attrs.get("translate") or "").lower() == "no"
                stack.append(no)
                if no:
                    depth += 1
                mask[i] = no
            elif t.kind == "close":
                no = stack.pop() if stack else False
                mask[i] = no
                if no:
                    depth -= 1
            else:
                mask[i] = depth > 0 or (t.kind == "open" and
                                        (t.attrs.get("translate") or "").lower() == "no")
        return mask

    def _segments(self):
        segs = []
        run = []

        def flush():
            if run:
                for piece in self._split_unbalanced(run):
                    s = self._trim(piece)
                    if s:
                        segs.append(s)
            run.clear()

        depth = 0
        for i, t in enumerate(self.toks):
            if self.skip[i]:
                flush()
                depth = 0
                continue
            if t.kind == "text" and depth <= 0 and "\n" in t.src and not t.src.strip():
                # a line break between sibling inline elements (links in a
                # top bar, spans on their own lines): separate pieces
                flush()
                depth = 0
                continue
            if t.kind == "text" or (t.kind in ("open", "close") and t.name in INLINE):
                run.append(i)
                if t.kind == "open" and not t.void:
                    depth += 1
                elif t.kind == "close":
                    depth -= 1
            else:
                flush()
                depth = 0
        flush()
        return segs

    def _split_unbalanced(self, run):
        """Cut a run at inline tags whose partner is outside it."""
        stack = []
        matched = set()
        for i in run:
            t = self.toks[i]
            if t.kind == "open" and not t.void:
                stack.append(i)
            elif t.kind == "close":
                for j in range(len(stack) - 1, -1, -1):
                    if self.toks[stack[j]].name == t.name:
                        matched.add(stack[j])
                        matched.add(i)
                        del stack[j:]
                        break
        pieces, cur = [], []
        for i in run:
            t = self.toks[i]
            if t.kind == "close" or (t.kind == "open" and not t.void):
                if i not in matched:
                    if cur:
                        pieces.append(cur)
                    cur = []
                    continue
            cur.append(i)
        if cur:
            pieces.append(cur)
        return pieces

    def _partner(self, idxs, pos):
        """Index (in idxs) of the close matching the open at idxs[pos]."""
        name = self.toks[idxs[pos]].name
        depth = 0
        for p in range(pos, len(idxs)):
            t = self.toks[idxs[p]]
            if t.name != name:
                continue
            if t.kind == "open" and not t.void:
                depth += 1
            elif t.kind == "close":
                depth -= 1
                if depth == 0:
                    return p
        return None

    def _letters_in(self, idxs):
        return any(self.toks[i].kind == "text" and has_letter(html.unescape(self.toks[i].src))
                   for i in idxs)

    def _trim(self, idxs):
        idxs = list(idxs)
        changed = True
        while changed and idxs:
            changed = False
            # whitespace text at either end
            for end in (0, -1):
                while idxs and self.toks[idxs[end]].kind == "text" and not self.toks[idxs[end]].src.strip():
                    idxs.pop(end)
                    changed = True
            if not idxs:
                break
            first = self.toks[idxs[0]]
            # leading void tag, or a leading element with no letters in it
            if first.kind == "open" and first.void:
                idxs.pop(0)
                changed = True
                continue
            if first.kind == "open":
                p = self._partner(idxs, 0)
                if p == len(idxs) - 1:          # one element wraps everything: unwrap
                    idxs = idxs[1:-1]
                    changed = True
                    continue
                if p is not None and not self._letters_in(idxs[:p + 1]):
                    idxs = idxs[p + 1:]
                    changed = True
                    continue
            last = self.toks[idxs[-1]]
            if last.kind == "open" and last.void:
                idxs.pop()
                changed = True
                continue
            if last.kind == "close":
                # find its open
                for q in range(len(idxs) - 1, -1, -1):
                    if self.toks[idxs[q]].kind == "open" and self._partner(idxs, q) == len(idxs) - 1:
                        if not self._letters_in(idxs[q:]):
                            idxs = idxs[:q]
                            changed = True
                        break
        if not idxs or not self._letters_in(idxs):
            return None
        # placeholders, numbered in order of appearance
        num = {}
        elems = {}
        parts = []
        stack = []
        for i in idxs:
            t = self.toks[i]
            if t.kind == "text":
                parts.append(html.unescape(t.src).replace("<", "&lt;"))
            elif t.kind == "open":
                n = len(num) + 1
                num[i] = n
                elems[n] = i
                if t.void:
                    parts.append("<%d/>" % n)
                else:
                    stack.append(n)
                    parts.append("<%d>" % n)
            else:
                n = stack.pop()
                parts.append("</%d>" % n)
        key = norm("".join(parts))
        return (idxs[0], idxs[-1], key, elems)

    # ---------------------------------------------------------- catalog

    def entries(self):
        """(key, kind) for every translatable piece on this page."""
        out = []
        for _s, _e, key, _el in self.segments:
            out.append((key, "text"))
        for i, t in enumerate(self.toks):
            if t.kind == "open" and not self.skip[i]:
                for a, v in tag_text_attrs(t):
                    out.append((v, "attr:" + a))
        return out

    # ---------------------------------------------------------- render

    def render(self, lang, tr, managed):
        """Write this page in `lang` (tr: english -> translation, falls back to English)."""
        def lookup(key):
            return tr.get(key) or key

        def tag(t, i):
            if t.kind != "open":
                return t.src

            def fn(name, value):
                if not self.skip[i]:
                    if name in TEXT_ATTRS or name == "content":
                        for a, v in tag_text_attrs(t):
                            if a == name:
                                return lookup(v)
                if name == "lang" and t.name == "html":
                    return lang
                if name in URL_ATTRS:
                    new = rebase_url(value, self.rel, lang)
                    return new if new != value else None
                if name == "content" and t.name == "meta":
                    prop = (t.attrs.get("property") or "").lower()
                    if prop == "og:url":
                        return SITE + "/" + lang + page_url(self.rel)
                    if prop == "og:image" and not re.match(r"^https?:", value):
                        return SITE + "/" + posixpath.normpath(
                            posixpath.join(posixpath.dirname(self.rel), value))
                return None
            src = rewrite_tag(t, fn)
            # Text only some languages show: the English source carries it
            # `hidden` with data-l10n-only="uk"; that language drops the flag.
            if (t.attrs or {}).get("data-l10n-only") == lang:
                src = re.sub(r'\s+hidden(?:="[^"]*")?(?=[\s/>])', "", src, count=1)
            return src

        seg_at = {s[0]: s for s in self.segments}
        out = []
        i = 0
        n = len(self.toks)
        while i < n:
            if i in seg_at:
                start, end, key, elems = seg_at[i]
                out.append(self._render_segment(lookup(key), elems, tag))
                i = end + 1
                continue
            t = self.toks[i]
            if t.kind == "managed":
                out.append(managed(t.mname))
            elif t.kind == "text":
                out.append(local_number(t.src, lang))
            elif t.kind == "raw" and t.src[:7].lower() == "<script":
                out.append(re.sub(r'^(<script\b[^>]*?\bsrc=")([^"]*)(")',
                                  lambda m: m.group(1) + rebase_url(m.group(2), self.rel, lang) + m.group(3),
                                  t.src, count=1, flags=re.I))
            else:
                out.append(tag(t, i))
            i += 1
        text = localize_figures("".join(out), lang)
        extras = "".join('<p data-k="%s">%s</p>' % (k[1:], esc_text(v))
                         for k, v in sorted(tr.items())
                         if k.startswith("@") and v and not k.startswith(PAGE_EXTRA))
        # "@page.review_note": a one-line note at the top of every page in
        # this language (the draft is published before the reviewer's pass).
        note = tr.get(PAGE_EXTRA + "review_note")
        if note:
            text = re.sub(r'(<body\b[^>]*>)',
                          lambda m: m.group(1) + '\n  <p class="l10n-review-note" role="note">%s</p>' % esc_text(note),
                          text, count=1, flags=re.I)
        if extras:
            text = re.sub(r'(<template id="l10n-js">.*?)(\s*</template>)',
                          lambda m: m.group(1) + extras + m.group(2), text, count=1, flags=re.S)
        return text

    def _render_segment(self, text, elems, tag):
        out = []
        pos = 0
        for m in PH_RE.finditer(text):
            out.append(esc_text(text[pos:m.start()].replace("&lt;", "<")))
            ph = m.group(0)
            n = int(re.sub(r"\D", "", ph))
            i = elems[n]
            if ph.startswith("</"):
                out.append("</%s>" % self.toks[i].name)
            else:
                out.append(tag(self.toks[i], i))
            pos = m.end()
        out.append(esc_text(text[pos:].replace("&lt;", "<")))
        return "".join(out)


def placeholders(s):
    return sorted(PH_RE.findall(s)) + sorted(BRACE_RE.findall(s))


# ---------------------------------------------------------------- managed blocks

def head_block(rel, lang):
    lines = ['<!-- l10n:head -->']
    url_en = SITE + page_url(rel)
    if lang == "en":
        lines.append('<link rel="canonical" href="%s">' % url_en)
    else:
        lines.append('<link rel="canonical" href="%s/%s%s">' % (SITE, lang, page_url(rel)))
    lines.append('<link rel="alternate" hreflang="en" href="%s">' % url_en)
    for code in LANGS:
        lines.append('<link rel="alternate" hreflang="%s" href="%s/%s%s">' % (code, SITE, code, page_url(rel)))
    lines.append('<link rel="alternate" hreflang="x-default" href="%s">' % url_en)
    if lang == "en":
        lines.append('<meta property="og:locale" content="%s">' % EN["locale"])
        for code, d in LANGS.items():
            lines.append('<meta property="og:locale:alternate" content="%s">' % d["locale"])
    else:
        lines.append('<meta property="og:locale" content="%s">' % LANGS[lang]["locale"])
        lines.append('<meta property="og:locale:alternate" content="%s">' % EN["locale"])
    lines.append('<!-- /l10n:head -->')
    return "\n  ".join(lines)


def switch_block(rel, lang):
    if lang == "en":
        links = ['<a class="lang-switch" href="%s" hreflang="%s" lang="%s">%s</a>'
                 % (rel_link(rel, code + "/" + rel), code, code, d["name"]) for code, d in LANGS.items()]
    else:
        links = ['<a class="lang-switch" href="%s" hreflang="en" lang="en">%s</a>'
                 % (rel_link(lang + "/" + rel, rel), EN["name"])]
    return "<!-- l10n:switch -->" + "".join(links) + "<!-- /l10n:switch -->"


def managed_for(rel, lang):
    def fn(name):
        if name == "head":
            return head_block(rel, lang)
        if name == "switch":
            return switch_block(rel, lang)
        raise ValueError("unknown managed block l10n:%s in %s" % (name, rel))
    return fn


def english_with_blocks(page):
    """The English source with managed blocks refreshed (head block added if missing)."""
    text = page.text
    if "<!-- l10n:head -->" not in text:
        text = text.replace("</head>", "  " + head_block(page.rel, "en") + "\n</head>", 1)
    fn = managed_for(page.rel, "en")
    return MANAGED_RE.sub(lambda m: fn(m.group(1)), text)


# ---------------------------------------------------------------- data

def load_tr(lang):
    path = os.path.join(L10N, lang + ".json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def catalog(pages):
    cat = {}
    for p in pages:
        for key, kind in p.entries():
            e = cat.setdefault(key, {"id": key_id(key), "kinds": [], "pages": []})
            if kind not in e["kinds"]:
                e["kinds"].append(kind)
            if p.rel not in e["pages"]:
                e["pages"].append(p.rel)
    return cat


def js_keys():
    """Keys each script asks window.agwT for: {script_rel: set(keys)}.

    Every script lists its keys in a comment, `/* l10n keys: a.b c.d */`, so
    keys built at run time ('wa.viz.' + mode) are named too. Each listed key
    must exist in the <template id="l10n-js"> of every page that loads the
    script. A plural base `x` is listed as x.one and x.other; extra forms a
    language needs (x.few, x.many) go in l10n/<lang>.json as "@x.few".
    """
    out = {}
    for dirpath, dirnames, filenames in os.walk(SRC):
        rel = os.path.relpath(dirpath, SRC)
        if rel.split(os.sep)[0] in LANGS:
            dirnames[:] = []
            continue
        for fn in filenames:
            if not fn.endswith(".js"):
                continue
            path = os.path.join(dirpath, fn)
            with open(path, encoding="utf-8") as f:
                js = f.read()
            keys = set()
            for m in re.finditer(r"l10n keys:([^*]*)\*/", js):
                keys.update(m.group(1).split())
            if keys:
                out[os.path.normpath(os.path.join(rel, fn)).replace(os.sep, "/")] = keys
    return out


def template_keys(page):
    m = re.search(r'<template id="l10n-js">(.*?)</template>', page.text, re.S)
    return set(re.findall(r'data-k="([\w.]+)"', m.group(1))) if m else set()


def page_scripts(page):
    out = []
    for t in page.toks:
        if t.kind == "raw" and t.src.lower().startswith("<script"):
            m = re.search(r'src="([^"]+)"', t.src)
            if m:
                out.append(posixpath.normpath(posixpath.join(posixpath.dirname(page.rel), m.group(1))))
    return out


# ---------------------------------------------------------------- commands

def plan_outputs():
    """English pages (managed blocks refreshed) and every file build would write."""
    outputs = {}       # path under src -> text
    fresh = []
    for rel in english_pages():
        pg = Page(rel)
        en = english_with_blocks(pg)
        if en != pg.text:
            outputs[rel] = en
            pg = Page(rel, text=en)
        fresh.append(pg)
    for lang in LANGS:
        tr = load_tr(lang)
        for pg in fresh:
            outputs[lang + "/" + pg.rel] = pg.render(lang, tr, managed_for(pg.rel, lang))
    return fresh, outputs


def cmd_build(args):
    pages, outputs = plan_outputs()
    save_json(os.path.join(L10N, "catalog.json"), catalog(pages))
    wrote = 0
    for rel, text in sorted(outputs.items()):
        path = os.path.join(SRC, rel)
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old != text:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            wrote += 1
            print("wrote src/" + rel)
    for lang in LANGS:
        expected = {r for r in outputs if r.startswith(lang + "/")}
        for dirpath, _d, filenames in os.walk(os.path.join(SRC, lang)):
            for fn in filenames:
                rel = os.path.relpath(os.path.join(dirpath, fn), SRC).replace(os.sep, "/")
                if fn.endswith(".html") and rel not in expected:
                    os.remove(os.path.join(SRC, rel))
                    print("removed src/" + rel + " (no English page)")
    print("build: %d file(s) changed" % wrote)
    return 0


def cmd_check(args):
    pages, outputs = plan_outputs()
    errors, notes = [], []
    cat = catalog(pages)

    with open(os.path.join(L10N, "catalog.json"), encoding="utf-8") as f:
        if json.load(f) != cat:
            errors.append("l10n/catalog.json is out of date (run build)")

    for rel, text in sorted(outputs.items()):
        path = os.path.join(SRC, rel)
        if not os.path.exists(path):
            errors.append("src/%s is missing (run build)" % rel)
            continue
        with open(path, encoding="utf-8") as f:
            if f.read() != text:
                errors.append("src/%s is out of date (run build)" % rel)

    for lang in LANGS:
        tr = load_tr(lang)
        missing = [k for k in cat if not tr.get(k)]
        stale = [k for k in tr if k not in cat and not k.startswith("@")]
        for k in stale:
            errors.append("%s: translation for text no page has any more: %s [%s]" % (lang, k[:70], key_id(k)))
        for k, v in tr.items():
            if k in cat and v and placeholders(k) != placeholders(v):
                errors.append("%s: placeholders differ [%s] %s" % (lang, key_id(k), k[:70]))
        msg = "%s: %d of %d pieces translated" % (lang, len(cat) - len(missing), len(cat))
        if missing and not args.draft:
            errors.append(msg + " (%d missing; `status --list` names them)" % len(missing))
        else:
            notes.append(msg)

    for rel, text in sorted(outputs.items()):
        for m in re.finditer(r'(?:src|href)="([^"]*)"', text):
            u = m.group(1)
            if not u or re.match(r"^([a-z][a-z0-9+.-]*:|#|/)", u, re.I):
                continue
            path = html.unescape(u).split("#")[0].split("?")[0]
            if not path:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), path))
            full = os.path.join(SRC, target)
            if os.path.isdir(full):
                full = os.path.join(full, "index.html")
            if not os.path.exists(full) and target not in outputs:
                errors.append("src/%s links to %s, which doesn't exist" % (rel, u))

    keys_by_script = js_keys()
    for pg in pages:
        have = template_keys(pg)
        for script in page_scripts(pg):
            need = keys_by_script.get(script, set())
            for k in sorted(need - have):
                errors.append("src/%s loads %s, which needs data-k=\"%s\" in <template id=\"l10n-js\">"
                              % (pg.rel, script, k))

    for n in notes:
        print(n)
    for e in errors:
        print("ERROR " + e)
    print("check: %s" % ("FAILED (%d)" % len(errors) if errors else "ok"))
    return 1 if errors else 0


def cmd_status(args):
    pages = [Page(rel) for rel in english_pages()]
    cat = catalog(pages)
    words = sum(len(re.findall(r"[^\W\d_][\w'’-]*", PH_RE.sub(" ", k))) for k in cat)
    print("%d pieces, %d unique English words (placeholders not counted)" % (len(cat), words))
    for lang in LANGS:
        tr = load_tr(lang)
        missing = [k for k in cat if not tr.get(k)]
        print("%s: %d translated, %d missing" % (lang, len(cat) - len(missing), len(missing)))
        if args.list:
            for k in missing:
                print("  [%s] %s  (%s)" % (key_id(k), k[:90], ", ".join(cat[k]["pages"])))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    c = sub.add_parser("check")
    c.add_argument("--draft", action="store_true", help="untranslated text is not an error")
    s = sub.add_parser("status")
    s.add_argument("--list", action="store_true", help="name every untranslated piece")
    args = ap.parse_args()
    return {"build": cmd_build, "check": cmd_check, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
