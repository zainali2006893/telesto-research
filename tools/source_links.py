"""Sources as links on the words themselves. No AI, no trading.

Before: "Revenue was $1,034m [src: names/FAKECO/raw/2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]" with the file path
printed in the text. After: "Revenue was $1,034m", where "$1,034m" is a quiet dotted link. Click it and the source
file opens in the app, scrolled to the line where it was said, with that line highlighted (tools/source_view.py).

    linkify(html)  ->  the same page with every source tag turned into a link on the words before it

What becomes the link, in this order:
  1. a quote just before the tag: "...the quoted words..." [src: f]  -> the quoted words
  2. a sentence in brackets: (reported: the sentence.) [f]           -> the sentence
  3. a number just before the tag: $5.0 billion [src: f]            -> $5.0 billion
  4. a bold or italic phrase just before the tag                     -> that phrase
  5. otherwise the last few words of the clause before the tag      -> those words
  6. nothing before it (a second source for the same words)          -> a small raised "source" link
The tag text itself disappears; hovering the link shows a short label ("10-Q 2026Q3"). The words sent to the
source viewer to find the line are the whole clause (data-near), not only the linked words.

What counts as a source tag: [src: ...], the app's compact chips, and a bare bracketed raw path like
[names/ANT/raw/2026-12-06/ANT_SEC_424B_....htm]. Other tags ([calc], [mine], [macro: ...]) are left alone.
Text inside <textarea>, <pre>, <code>, <script> and <style> is never touched, so Zain's files in the editor keep
their tags exactly as written.
"""
from __future__ import annotations

import html
import re

e = html.escape

PROTECT = re.compile(r"(?is)<(textarea|pre|code|script|style|svg)\b.*?</\1\s*>")
# compact chip made by dashboard._tag_html(..., True)
CHIP = re.compile(r'<span class="tag tag-src srclink"[^>]*?data-ref="([^"]*)"[^>]*>\[[^\]]*\]</span>')
SRCNUM = re.compile(r'<span class="srcnum srclink" data-ref="[^"]*">([^<]*)</span>')
PLAIN_CHIP = re.compile(r'<span class="tag">(\[src:[^\]<]*\])</span>', re.I)
RAWPATH = re.compile(r"\[((?:names/[A-Z0-9.\-]+/)?raw/[^\]<>]+?\.[A-Za-z0-9]{2,5})\]")
TAG = re.compile(r"\s*\[src:\s*([^\]<>]*)\]", re.I)
NUM_END = re.compile(r"([-+(]?[$€£]?\d[\d,]*(?:\.\d+)?%?\)?(?:\s?(?:bn|m|k|x|pp|bps|billion|million|trillion|thousand|"
                     r"shares|percent|points))?)(\s*)$", re.I)
QUOTE_END = re.compile(r"(&quot;|&#x27;|“|‘|\")((?:(?!&quot;|”|\").){3,}?)(&quot;|&#x27;|”|’|\")([\s.,;:)]*)$")
PAREN_END = re.compile(r"\(([^()]{12,})\)([\s.,;:]*)$")
INLINE_EL_END = re.compile(r"(<(b|strong|em|i)>([^<]{1,200})</\2>)(\s*)$")
CLAUSE_SPLIT = re.compile(r".*(?:[.;!?]\s|:\s|\(|—|—|\n)", re.S)
LINK_WORDS = 6
HTML_KEYS = {"left", "right"}   # draft review: both sides are HTML
PREV_LINK = re.compile(r'(?:class="srclink[^"]*"[^>]*>(?:(?!</?span).)*</span>|srcmore[^>]*>[^<]*</sup>)[\s,;]*$', re.S)


def _label(ref: str) -> str:
    try:
        import dashboard
        return dashboard._compact_src_label(ref)
    except Exception:  # dashboard imports a lot; a plain label is fine
        return ref.rsplit("/", 1)[-1][:40]


def _plain(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def _attrs(ref: str, near: str) -> str:
    ref_u = html.unescape(ref).strip()
    near = re.sub(r"\s+", " ", _plain(near)).strip()[-400:]
    return (f'role="button" tabindex="0" data-ref="{e(ref_u)}" data-near="{e(near)}" '
            f'title="{e("Source: " + _label(ref_u) + ". Click to open it at this line.")}"')


def _link(text: str, ref: str, near: str) -> str:
    return f'<span class="srclink srctext" {_attrs(ref, near)}>{text}</span>'


def _anchor(before: str, ref: str) -> tuple[str, str]:
    """(text kept before the link, the link) for the text in front of a source tag."""
    if PREV_LINK.search(before[-700:]):   # a second source for words already linked
        return before, f'<sup class="srclink srcmore" {_attrs(ref, _plain(before)[-300:])}>source</sup>'
    m = INLINE_EL_END.search(before)
    if m:
        whole, inner = m.group(1), m.group(3)
        head = before[:m.start()]
        near = _plain(head.rsplit(">", 1)[-1])[-200:] + inner
        return head, _link(whole, ref, near) + m.group(4).rstrip()
    tail_start = before.rfind(">") + 1          # only the last run of plain text
    head, tail = before[:tail_start], before[tail_start:]
    for rx, grp in ((QUOTE_END, 2), (PAREN_END, 1)):
        m = rx.search(tail)
        if m:
            inner = m.group(grp)
            if rx is PAREN_END:
                inner_txt = re.sub(r"^\s*[a-z][a-z ]{0,20}:\s*", "", inner)   # "(reported: sentence)" -> sentence
                lead = inner[:len(inner) - len(inner_txt)]
                return (head + tail[:m.start()] + "(" + lead,
                        _link(inner_txt, ref, inner_txt) + ")" + m.group(2).rstrip())
            return (head + tail[:m.start()] + m.group(1), _link(inner, ref, inner) + m.group(3) + m.group(4).rstrip())
    m = NUM_END.search(tail)
    if m and re.search(r"\d", m.group(1)):
        clause = CLAUSE_SPLIT.sub("", tail[:m.start()])
        return head + tail[:m.start()], _link(m.group(1), ref, clause + m.group(1)) + m.group(2).rstrip()
    stripped = tail.rstrip()
    trail = re.search(r"[\s.,;:]*$", stripped).group(0)
    body = stripped[:len(stripped) - len(trail)] if trail else stripped
    clause = CLAUSE_SPLIT.sub("", body)
    if not clause.strip():
        return before, f'<sup class="srclink srcmore" {_attrs(ref, _plain(before)[-300:])}>source</sup>'
    words = list(re.finditer(r"\S+", clause))
    cut = words[-LINK_WORDS].start() if len(words) > LINK_WORDS else 0
    keep = body[:len(body) - len(clause)] + clause[:cut]
    return head + keep, _link(clause[cut:], ref, clause) + trail


def _link_segment(seg: str) -> str:
    seg = CHIP.sub(lambda m: f"[src: {html.unescape(m.group(1))}]", seg)
    seg = SRCNUM.sub(lambda m: m.group(1), seg)
    seg = PLAIN_CHIP.sub(lambda m: m.group(1), seg)
    seg = BARE_PATH.sub(_bare_path, seg)
    masked: list[str] = []      # tags whose attributes hold brackets (titles, data-) are set aside untouched

    def _mask(m: re.Match) -> str:
        masked.append(m.group(0))
        return f"<\x01{len(masked) - 1}>"
    seg = re.sub(r"<[^<>]*\[[^<>]*>", _mask, seg)
    seg = RAWPATH.sub(lambda m: f"[src: {m.group(1)}]", seg)
    chunks, pos = [], 0
    for m in TAG.finditer(seg):
        chunks.append(seg[pos:m.start()])
        pos = m.end()
        ref = m.group(1).strip()
        if not ref:
            continue
        window = ""   # only the text just before the tag matters; keep the rest untouched (fast on big pages)
        while chunks and len(window) < 800:
            window = chunks.pop() + window
        kept, link = _anchor(window, ref)
        chunks += [kept, link]
    chunks.append(seg[pos:])
    out = "".join(chunks)
    return re.sub(r"<\x01(\d+)>", lambda m: masked[int(m.group(1))], out) if masked else out


BARE_PATH = re.compile(r">(\s*)((?:names/[A-Z0-9.\-]+/)?(?:raw/)?\d{4}-\d{2}-\d{2}/[^<>\[\]]+?\."
                       r"(?:txt|htm|html|xml|pdf|csv|xlsx|json|md))(\s*)<")


def _bare_path(m: re.Match) -> str:
    """A table cell that is only a raw file path: show a short label instead, as the link. The viewer finds the
    line from the cells before it (the quote column)."""
    ref = html.unescape(m.group(2))
    return (f'>{m.group(1)}<span class="srclink srctext" role="button" tabindex="0" data-ref="{e(ref)}" '
            f'title="{e("Source: " + ref)}">{e(_label(ref))}</span>{m.group(3)}<')


def linkify(page: str) -> str:
    """Every source tag on an HTML page becomes a link on the words before it (see the module notes)."""
    if not page:
        return page
    parts, last = [], 0
    for m in PROTECT.finditer(page):
        parts.append(_link_segment(page[last:m.start()]))
        parts.append(m.group(0))
        last = m.end()
    parts.append(_link_segment(page[last:]))
    return "".join(parts)


def linkify_json(obj):
    """linkify every string under a key that holds HTML ('html', 'body_html', ...) in an API reply."""
    if isinstance(obj, dict):
        return {k: (linkify(v) if isinstance(v, str) and ("html" in k.lower() or k in HTML_KEYS) else linkify_json(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [linkify_json(x) for x in obj]
    return obj


CSS = """
.srctext{cursor:pointer;color:inherit;text-decoration:underline dotted;text-decoration-color:color-mix(in srgb,var(--accent) 55%,transparent);text-underline-offset:3px;text-decoration-thickness:1.5px}
.srctext:hover,.srctext:focus-visible{color:var(--accent);text-decoration-style:solid;text-decoration-color:var(--accent);outline:none}
sup.srcmore{cursor:pointer;font:500 9.5px/1 Inter,system-ui,sans-serif;color:var(--muted);margin-left:2px;letter-spacing:.02em}
sup.srcmore:hover{color:var(--accent)}
"""
