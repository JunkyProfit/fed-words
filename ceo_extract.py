"""Generic extraction of a CEO's own words from company-published documents (used by fetch_ceo.py).

transcript_section(text, ceo):  the CEO's prepared section of an earnings-call transcript: from the CEO's
    first speaker label up to the next speaker label (another executive, the operator) or the Q&A heading.
letter_body(text, signer):      a signed shareholder letter: from the salutation ("Dear ...") to the
    signature/closing, without tables, page headers/footers, page numbers and headings.
"""
import re
from collections import Counter

NAME = r"[A-Z][A-Za-z.'\u2019\-]+(?: [A-Z][A-Za-z.'\u2019\-]+){1,3}"
ROLE = r"(?:CEO|CFO|COO|Chief|President|Officer|Chair|Chairman|Vice|VP|EVP|SVP|Head|Director|Treasurer|Investor|Relations|Analyst|Finance|Founder|Executive|Manager|Strategy|Partner|Inc\.?|Corp\.?|Company|Group|Securities|Capital|Research|Bank|LLC|Ltd)"
QA = re.compile(r"^(?:QUESTION[- ]AND[- ]ANSWER|QUESTIONS? AND ANSWERS?|Q&A|QUESTION AND ANSWER SESSION|Question-and-Answer Session|Questions and Answers)\b", re.I)
NOT_NAME = re.compile(r"(?i)\b(transcript|corrected|earnings|call|quarter|conference|results|fiscal|inc|corp|company|presentation|webcast|management|discussion|participants|page|copyright|q[1-4]|fy\d*|20\d\d)\b")
def _namepart(s): return re.split(r"\s+[-\u2013\u2014]+\s+|:|,", s, 1)[0][:60]
END_SECTIONS = re.compile(r"^(?:Disclaimer|DISCLAIMER|Forward-Looking Statements|Safe Harbor)\s*$")

def _clean_lines(text):
    lines = [l.rstrip() for l in text.replace("\f", "\n\f\n").split("\n")]
    norm = lambda l: re.sub(r"\d+", "#", l.strip())
    rep = Counter(norm(l) for l in lines if l.strip())
    out = []
    for l in lines:
        s = l.strip()
        if s == "\f": out.append(""); continue
        if (rep[norm(l)] >= 3 and len(s) < 140 and not re.fullmatch(r"[A-Z][a-z]+(?: [A-Z][a-z]+)?\s*:", s) and (NOT_NAME.search(_namepart(s)) or not re.match(r"^(" + NAME + r")\s*([-\u2013\u2014,:]|$)", s))) \
                or re.fullmatch(r"\.{5,}|[-_=]{5,}|[QA]|\d{1,3}|Page \d+( of \d+)?|\d+ of \d+", s) \
                or re.search(r"(?i)copyright ©|©\s*20\d\d|all rights reserved|www\.callstreet\.com|factset|refinitiv|lseg streetevents", s):
            continue
        out.append(s)
    return out

def _label(s, ceo_re, known):
    """Return (name, rest) if line s is a speaker label, else None."""
    if NOT_NAME.search(_namepart(s)) and not ceo_re.search(_namepart(s)): return None
    m = re.match(r"^((?:" + NAME + r")|[A-Z][A-Z.'\u2019\- ]{2,40}|OPERATOR|Operator)\s*:\s*(.*)$", s)
    if m and (m.group(1).isupper() or m.group(1) in known or ceo_re.search(m.group(1)) or m.group(1).lower() == "operator"):
        return m.group(1), m.group(2)
    if re.fullmatch(r"(?i)operator", s): return "Operator", ""
    m = re.fullmatch(r"([A-Z][a-z]+(?: [A-Z][a-z]+)?)\s*:", s)          # first-name-only label on its own line ("Robin:")
    if m and not NOT_NAME.search(m.group(1)): return m.group(1), ""
    if len(s) < 140:
        m = re.match(r"^(" + NAME + r")\s+[-\u2013\u2014]+\s+(.+)$", s)
        if m and re.search(ROLE, m.group(2)): return m.group(1), ""
        m = re.match(r"^(" + NAME + r"),\s+(.+)$", s)
        if m and re.search(ROLE, m.group(2)) and not re.search(r"[.!?]$", s) and len(s.split()) <= 14: return m.group(1), ""
        m = re.fullmatch(NAME, s)
        if m and (s in known or ceo_re.search(s)): return s, ""
    return None

def transcript_section(text, ceo):
    """ceo: regex matching the CEO's name as printed in labels, e.g. r"Huang"."""
    ceo_re = re.compile(ceo, re.I)
    lines = _clean_lines(text)
    head = " ".join(lines[:120])
    known = {n for n in re.findall(NAME, head) if not NOT_NAME.search(n)}
    paras, on, cur, skip_title = [], False, [], False
    def speech_follows(i):
        """True if real speech follows the label at line i (not a participants list)."""
        seen = 0
        for s in lines[i + 1:i + 8]:
            if not s: continue
            if _label(s, ceo_re, known): return False
            if len(s) < 140 and re.search(r"\s[-\u2013\u2014]+\s", s) and re.search(ROLE, s) and not re.search(r"[.!?]$", s): return False   # participants list
            if s.isupper() and len(s.split()) <= 5: return False          # e.g. CORPORATE PARTICIPANTS
            if len(s.split()) >= 8: return True
            seen += 1
            if seen > 2: return False
        return False
    for i, s in enumerate(lines):
        if not s:
            if on and cur: paras.append(" ".join(cur)); cur = []
            continue
        if on and (QA.match(s) or END_SECTIONS.match(s)): break
        lab = _label(s, ceo_re, known)
        if lab:
            name, rest = lab
            if ceo_re.search(name):
                if on: continue                    # repeated label (page break) inside the section
                if not rest and not speech_follows(i): continue     # participants list, not a turn
                on, skip_title = True, True
                if rest: cur.append(rest); skip_title = False
                continue
            if on: break                           # next speaker -> end of the CEO's prepared section
            continue
        if not on: continue
        if skip_title:                             # FactSet style: title line under the name
            skip_title = False
            if re.search(ROLE, s) and not re.search(r"[.!?\u201d\"]$", s) and len(s.split()) <= 16: continue
        if cur and cur[-1].endswith("-") and s[:1].islower(): cur[-1] = cur[-1][:-1] + s
        else: cur.append(s)
    if cur: paras.append(" ".join(cur))
    # merge paragraph fragments split by page breaks (previous does not end a sentence)
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p).strip()
        if not p: continue
        if out and not re.search(r"[.!?:;\u201d\"')]$", out[-1]): out[-1] += " " + p
        else: out.append(p)
    return out

def letter_body(text, signer, start=r"^Dear\b"):
    lines = _clean_lines(text)
    st = next((i for i, s in enumerate(lines) if re.match(start, s)), None)
    if st is None: raise ValueError("salutation not found")
    sig = re.compile(r"^(Sincerely|Respectfully|With (gratitude|appreciation)|Best regards|Warm regards|Thank you,?$)|^" + signer + r"\s*$", re.I)
    paras, cur = [], []
    for s in lines[st + 1:]:
        if sig.match(s): break
        if not s:
            if cur: paras.append(" ".join(cur)); cur = []
            continue
        if re.search(r"\S {3,}\S", s): continue                 # table rows
        if cur and cur[-1].endswith("-") and s[:1].islower(): cur[-1] = cur[-1][:-1] + s
        else: cur.append(s)
    if cur: paras.append(" ".join(cur))
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p).strip()
        w = p.split()
        if not re.search(r"[A-Za-z]{2}", p) or (len(w) <= 8 and not re.search(r"[.!?:;,\u201d\"')]$", p)): continue   # headings, numbers
        if out and not re.search(r"[.!?:;\u201d\"')]$", out[-1]) and p[:1].islower(): out[-1] += " " + p
        else: out.append(p)
    return out

def bloomberg_turns(text, who):
    """All of one person's own turns in a Bloomberg-style transcript (some IR sites
    post these instead of a FactSet/CallStreet PDF). Speaker labels look like
    "Colette Kress {BIO 18297352 <GO>}" or "A - Colette Kress {BIO ...}".
    Page headers/footers (FINAL TRANSCRIPT, ticker line, Bloomberg copyright) are dropped.
    who: regex matching the name as printed, e.g. r"\bKress\b"."""
    who_re = re.compile(who)
    bio = re.compile(r"^(?:[QA]\s*-\s*)?(" + NAME + r")\s*\{BIO\s*\d+\s*<GO>\}\s*$")
    def junk(s):
        if re.search(r"(?i)bloomberg lp|copyright\s+20\d\d,\s*bloomberg|all rights reserved", s):
            return True
        if re.search(r"(?i)any reproduction, redistribution or retransmission", s):
            return True
        if re.match(r"(?i)^final transcript\b", s):
            return True
        if re.search(r"(?i)^printed on\b.*\bpage\b", s):
            return True
        if re.match(r"(?i)^page\s+\d+(?:\s+of\s+\d+)?$", s):
            return True
        if re.match(r"^[A-Z][A-Za-z0-9 .,&'/-]{1,60}\s*\([A-Z]{1,6}(?: US Equity)?\)\s*$", s):
            return True
        if re.fullmatch(r"20\d\d-\d\d-\d\d", s):
            return True
        return False
    def ends_sent(p):
        return bool(re.search(r"[.!?]$", p.rstrip("'\"\u201d\u201c)]")))
    lines = []
    for s in (l.strip() for l in text.replace("\f", "\n").split("\n")):
        if not s:
            lines.append("")
            continue
        if not junk(s):
            lines.append(s)
    paras, on, cur = [], False, []
    def flush():
        nonlocal cur
        if cur:
            p = re.sub(r"\s+", " ", " ".join(cur)).strip()
            if p and len(p.split()) >= 3:
                if paras and not ends_sent(paras[-1]):
                    paras[-1] += " " + p
                else:
                    paras.append(p)
        cur = []
    for s in lines + [""]:
        lab = bio.match(s)
        if lab or re.fullmatch(r"(?i)operator", s):
            flush()
            on = bool(lab and who_re.search(lab.group(1)))
            continue
        if not on:
            continue
        if not s:
            flush()
            continue
        if QA.match(s) or END_SECTIONS.match(s):
            flush(); on = False
            continue
        if cur and cur[-1].endswith("-") and not cur[-1].endswith(" -") and s[:1].islower():
            cur[-1] = cur[-1][:-1] + s
        else:
            cur.append(s)
    flush()
    return paras


def speaker_turns(text, who):
    """All of one person's own turns in a FactSet/CallStreet-style call transcript (prepared remarks AND Q&A
    answers): blocks are separated by dotted rules; each block opens with the speaker's name and role line
    (then an optional Q/A marker). Operator, IR, analysts and other executives are discarded, as are the
    repeated page headers/footers. who: regex matching the name as printed, e.g. r"\\bHuang\\b"."""
    if re.search(r"{BIO\s*\d+\s*<GO>}", text) or re.search(r"(?i)bloomberg lp", text):
        return bloomberg_turns(text, who)

    who_re = re.compile(who)
    lines = [l.strip() for l in text.replace("\f", "\n").split("\n")]
    rep = Counter(re.sub(r"\d+", "#", l) for l in lines if l)
    def junk(s):   # page header/footer lines: company + ticker, "Q2 2027 Earnings Call", date, page number, vendor footer
        return (re.fullmatch(r"\d{1,3}", s) or re.search(r"(?i)callstreet|factset|copyright ©|^corrected transcript$|^total pages", s)
                or (rep[re.sub(r"\d+", "#", s)] >= 3 and (re.search(r"\([A-Z.]{1,6}\)$|Earnings Call$", s)
                                                         or re.fullmatch(r"\d{1,2}-[A-Z][a-z]{2}-20\d\d", s))))
    blocks, cur = [], []
    for s in lines:
        if re.fullmatch(r"\.{10,}", s): blocks.append(cur); cur = []; continue
        if s and not junk(s): cur.append(s)
        elif not s and cur and cur[-1] != "": cur.append("")
    blocks.append(cur)
    lens = sorted(len(l) for l in lines if len(l) > 40)
    width = lens[int(len(lens) * 0.9)] if lens else 110                      # typical full line width
    paras = []
    for b in blocks:
        b = [x for x in b]
        while b and not b[0]: b.pop(0)
        if len(b) < 3 or not who_re.search(b[0]) or len(b[0].split()) > 5: continue
        body, role = b[1:], False                 # header: role line and Q/A marker, in either order, blank lines between
        while body and (not body[0] or re.fullmatch(r"[QA]", body[0]) or (not role and len(body[0]) < 130
                        and re.search(r"(?i)officer|president|director|chair|vice|\bceo\b|\bcfo\b|founder|corp", body[0]) and (not re.search(r"[.!?]$", body[0]) or re.search(r"(?:Corp|Inc|Co|Ltd|LLC|N\.V|S\.A|plc)\.?$", body[0])))):
            if body[0] and not re.fullmatch(r"[QA]", body[0]): role = True
            body = body[1:]
        if not role: continue
        cur = []; paras.append(None)                          # turn boundary (never merged across turns)
        for s in body + [""]:
            if QA.match(s) or re.match(r"^(?:Operator|OPERATOR)\s*:", s) or END_SECTIONS.match(s): s = None   # Q&A heading / operator: turn is over
            if s is None or not s or re.fullmatch(r"[QA]", s):
                if cur:
                    if paras and paras[-1] is not None and not re.search(r"[.!?:\u201d\")\]]$", paras[-1]): paras[-1] += " " + " ".join(cur)   # page break mid-paragraph
                    else: paras.append(" ".join(cur))
                    cur = []
                if s is None: break
                continue
            if cur and cur[-1].endswith("-") and not cur[-1].endswith(" -"): cur[-1] = cur[-1] + s   # hyphenated line break
            else: cur.append(s)
            if re.search(r"[.!?\u201d\"]$", s) and len(s) < 0.75 * width:      # short line ending a sentence: end of paragraph
                paras.append(" ".join(cur)) if not (paras and paras[-1] is not None and not re.search(r"[.!?:\u201d\")\]]$", paras[-1])) else paras.__setitem__(-1, paras[-1] + " " + " ".join(cur)); cur = []
    # FactSet wraps lines within a paragraph; a paragraph ends where a line ends a sentence and is short
    return [re.sub(r"\s+", " ", p).strip() for p in paras if p and len(p.split()) >= 3]

def transcript_sections(text, ceo):
    """All of the CEO's prepared sections in a remarks document, skipping other executives,
    the operator, and any leading correction notice or IR introduction."""
    ceo_re = re.compile(ceo, re.I)
    lines = _clean_lines(text)
    skip_line = re.compile(r"(?i)^(everpure|pure storage)?\s*prepared remarks\s*\d*$|^correction to\b")
    head = " ".join(lines[:120])
    known = {n for n in re.findall(NAME, head) if not NOT_NAME.search(n)}
    paras, on, cur = [], False, []
    def flush():
        nonlocal cur
        if cur:
            paras.append(" ".join(cur)); cur = []
    for s in lines:
        if not s:
            if on: flush()
            continue
        if skip_line.match(s):
            continue
        if on and (QA.match(s) or END_SECTIONS.match(s)):
            flush(); on = False
            continue
        lab = _label(s, ceo_re, known)
        if lab:
            name, rest = lab
            flush()
            on = bool(ceo_re.search(name))
            if on and rest: cur.append(rest)
            continue
        if on:
            if cur and cur[-1].endswith("-") and s[:1].islower() and "-" not in s.split()[0]:
                cur[-1] = cur[-1][:-1] + s
            else:
                cur.append(s)
    flush()
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p).strip()
        if not p: continue
        if out and not re.search(r"[.!?:;\u201d\"')]$", out[-1]): out[-1] += " " + p
        else: out.append(p)
    return out

# ---- Nebius shareholder letters (two-column / three-column InDesign PDFs) ----
import subprocess, tempfile, os
from pathlib import Path as _Path

WORD_RE = re.compile(r'<word xMin="([^"]+)" yMin="([^"]+)" xMax="([^"]+)" yMax="([^"]+)">([^<]*)</word>')
PAGE_RE = re.compile(r'<page width="([^"]+)" height="([^"]+)">(.*?)</page>', re.S)

def bbox_pages(pdf_path):
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        tmp = f.name
    try:
        subprocess.run(["pdftotext", "-bbox", str(pdf_path), tmp], check=True, capture_output=True)
        html = _Path(tmp).read_text("utf-8", "replace")
    finally:
        os.unlink(tmp)
    pages = []
    for m in PAGE_RE.finditer(html):
        words = [(float(a), float(b), float(c), float(d), t)
                 for a, b, c, d, t in WORD_RE.findall(m.group(3))]
        pages.append((float(m.group(1)), float(m.group(2)), words))
    if not pages:
        raise ValueError("no pages in PDF text")
    return pages

def line_groups(words, tol):
    words = sorted(words, key=lambda w: (w[1], w[0]))
    out, cur, y0 = [], [], None
    for w in words:
        if y0 is None or abs(w[1] - y0) <= tol:
            cur.append(w)
            if y0 is None:
                y0 = w[1]
        else:
            out.append(sorted(cur, key=lambda x: x[0]))
            cur, y0 = [w], w[1]
    if cur:
        out.append(sorted(cur, key=lambda x: x[0]))
    return out

def join_hyphen(text):
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(\w)-\s+(\w)", r"\1\2", text)
    text = text.replace("New ersey", "New Jersey")
    return text

def gutter(width, words):
    xs = sorted(set(round(w[0], 1) for w in words))
    best, gap = width * 0.5, 0
    for a, b in zip(xs, xs[1:]):
        mid = (a + b) / 2
        if 0.35 * width < mid < 0.7 * width and b - a > gap:
            gap, best = b - a, mid
    return best, gap

def find_salute(pages):
    for pi, (W, H, words) in enumerate(pages):
        for w in words:
            if w[4] in ("Dear", "Fellow") and w[0] < W * 0.55:
                return pi, w, W
    raise ValueError("salutation not found")

def is_multi_column_body(width, words_below):
    """True when the letter itself is set in 2+ equal body columns (Q3 2026), not a left letter + right sidebar."""
    g, gap = gutter(width, words_below)
    if gap < 15:
        return True  # no sharp mid-page sidebar gutter
    right = [w for w in words_below if w[0] >= g]
    if not right:
        return False
    head = " ".join(w[4] for w in sorted(right, key=lambda w: (w[1], w[0]))[:20])
    if re.search(r"Arkady Volozh|Founder and CEO|[“\"]We ", head):
        return False  # classic sidebar
    # if a typical line spans most of the page when merged, it's multi-col body
    return True

def _is_sincerely(w):
    return re.fullmatch(r"Sincerely,?", w[4]) is not None

def _is_volozh_name(pages, pi, wi):
    """True if words[wi] starts the printed name Arkady Volozh (possibly letter-spaced)."""
    toks = pages[pi][2]
    w = toks[wi]
    if re.fullmatch(r"Volozh,?", w[4]):
        return True
    if w[4] != "Arkady":
        return False
    nxt = re.sub(r"\s+", "", " ".join(t[4] for t in toks[wi:wi+8]))
    return bool(re.search(r"ArkadyV(?:olozh|olozh,|olozh)", nxt) or re.search(r"ArkadyVolozh", nxt))

def find_signature(pages, start_pi, salute, gutter_x, multi):
    """The last 'Arkady Volozh' / 'Sincerely' after the salutation (skip the opening byline)."""
    cands = []
    for pi in range(start_pi, len(pages)):
        toks = pages[pi][2]
        for wi, w in enumerate(toks):
            if w[1] < salute[1] and pi == start_pi:
                continue
            hit = _is_sincerely(w) or _is_volozh_name(pages, pi, wi)
            if not hit:
                continue
            if not multi and not _is_sincerely(w) and w[0] < gutter_x - 2:
                continue
            cands.append((pi, w))
    return cands[-1] if cands else None

def volozh_letter_from_pdf(pdf_path):
    pages = bbox_pages(pdf_path)
    sp, salute, W0 = find_salute(pages)
    below = [w for w in pages[sp][2] if w[1] >= salute[1] - 1]
    g, gap = gutter(W0, below)
    multi = is_multi_column_body(W0, below)
    sig = find_signature(pages, sp, salute, g, multi)
    lines_out = []
    last_pi = sig[0] if sig else sp
    for pi in range(sp, last_pi + 1):
        W, H, words = pages[pi]
        if not multi:
            words = [w for w in words if w[0] < g - 2]
        if pi == sp:
            words = [w for w in words if w[1] >= salute[1] - 1]
        if sig and pi == sig[0]:
            words = [w for w in words if w[1] < sig[1][1] - 1]
        tol = 5 if W < 800 else 12
        for line in line_groups(words, tol=tol):
            txt = join_hyphen(" ".join(w[4] for w in line))
            if not txt:
                continue
            if re.search(r"CEO.?s letter", txt, re.I) and re.search(r"Customers|Capacity|Financial", txt, re.I):
                continue
            if re.fullmatch(r"CEO.?s letter\s*", txt, re.I):
                continue
            if re.fullmatch(r"\d{1,3}", txt):
                continue
            if re.match(r"^\(\d+\)\s+Annualized run-rate", txt):
                continue
            if re.match(r"^(Dear|Fellow)\b", txt, re.I) or re.fullmatch(r"shareholders?,?", txt, re.I):
                continue
            if re.fullmatch(r"Arkady Volozh,?", txt) or re.fullmatch(r"Founder and CEO", txt):
                continue
            lines_out.append(txt)
    paras, cur = [], []
    for t in lines_out:
        # isolated single letter from a column glitch (e.g. "J" in New Jersey)
        if re.fullmatch(r"[A-Z]", t) and cur:
            cur[-1] = cur[-1].rstrip(",") + t + ("," if cur[-1].endswith(",") else "")
            # fix "New Jersey" if we created "New erseyJ" — handle below
            continue
        if t.startswith("•") or re.match(r"^[-–]\s", t):
            if cur:
                paras.append(" ".join(cur)); cur = []
            cur = [t]
            continue
        if cur and re.search(r"[.!?:]\s*$", cur[-1]) and len(cur[-1].split()) <= 16:
            paras.append(" ".join(cur)); cur = [t]
            continue
        if cur and cur[-1].endswith("-") and t[:1].islower():
            cur[-1] = cur[-1][:-1] + t
        else:
            cur.append(t)
    if cur:
        paras.append(" ".join(cur))
    out = []
    for p in paras:
        p = join_hyphen(p)
        p = re.sub(r"New JerseyJ|New erseyJ|New Jers ey", "New Jersey", p)
        if len(p.split()) <= 2 and not re.search(r"[.!?]$", p):
            continue
        out.append(p)
    while out and re.search(r"^(Arkady\b|Founder and CEO\b|V z\b)", out[-1]):
        out.pop()
    if out:
        out[-1] = re.sub(r"\s+V\s+z\s*,?\s*$", "", out[-1]).rstrip()
        out[-1] = re.sub(r"\s+Arkady(?:\s+V\s*olo\s*z\s*h)?\s*,?\s*$", "", out[-1]).rstrip()
    if len(" ".join(out).split()) < 300:
        raise ValueError(f"only {len(' '.join(out).split())} words extracted")
    return out

