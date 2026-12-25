"""Independent, read-only reference parser. Input is one printed string.
Rank title boundaries separately from the literal numeric suffix.
Offsets are half-open Unicode code point offsets into the unaltered text.
"""

import re

from ..formatting.check import JOURNAL_TERM_ABBREVIATIONS


LETTER = r"[^\W\d_]"
YEAR = re.compile(r"(?<!\d)(?:1\s*[89]|2\s*0)\s*\d\s*\d(?!\d)")
DOI = re.compile(r"(?<!\d)1\s*0\s*\.\s*\d(?:\s*\d){3,8}\s*/\s*\S", re.I)
LINK = re.compile(
    r"(?:h\s*t\s*t\s*p\s*s?\s*:\s*/\s*/\s*)?(?:(?:dx\s*\.\s*)?d\s*o\s*i\s*\.\s*o\s*r\s*g\s*/|doi\s*:)\s*$",
    re.I,
)
DASH = r"[-\u2010-\u2015\u2212]"
NUM = r"\d(?:[ \t]?\d){0,9}"
RANGE = rf"[A-Za-z]?{NUM}\s*{DASH}\s*[A-Za-z]?{NUM}"
ISSUE = r"\s*(?:,?\s*\(\s*(?P<issue>[^(),;]{1,12})\s*\))?"
VOL = r"(?P<volume>(?:[A-Z]{1,3})?\d(?:[ \t]?\d){0,4})"
PAGES = rf"(?P<pages>{RANGE}|[A-Za-z]?{NUM})"
# Prefer the most constrained suffix. Later patterns only apply if earlier ones fail.
TAILS = [
    re.compile(
        r"(?:[,;]\s*|\s+vol(?:ume)?\.?\s*)"
        + r"(?:vol(?:ume)?\.?\s*)?"
        + VOL
        + ISSUE
        + r"\s*[,;:.]\s*(?:(?:pp?|art(?:icle)?\.?\s*no)\.?\s*)?"
        + PAGES
        + r"$",
        re.I,
    ),
    re.compile(r"(?:,\s*|\s+)" + VOL + ISSUE + r"\s+(?P<pages>" + RANGE + r")$"),
    re.compile(r"(?:[,;]\s*|\s+)" + VOL + ISSUE + r"\s*,\s*(?P<pages>" + RANGE + r")$"),
    re.compile(r"(?:[,;]\s*|\s+)(?:pp?\.\s*)?(?P<pages>" + RANGE + r")$", re.I),
    re.compile(r",\s*" + VOL + ISSUE + r"$"),
]
EVENT = re.compile(
    r"\b(?:p\s*r\s*o\s*c(?:eedings)?\.?\s|conference\b|symposium\b|congress\b|workshop\b|meeting\b|conf\.|symp\.)",
    re.I,
)
PUBLISHER = re.compile(
    r"\b(?:publisher[s]?|press|publishing|books|verlag|pub\.\s*house|springer|wiley|elsevier|mcgraw[- ]hill|prentice[- ]hall)\b",
    re.I,
)
SCHOLARLY = re.compile(
    r"\b(?:journal|j\.|trans\.|transactions|sci\.|engg?\.|res\.|rev\.|proc\.|int\.|adv\.|ieee\b|asme\b|appl\.|technol\.|letters|engineering|research|dynamics|materials|science|studies|energy|systems?|"
    + "|".join(map(re.escape, sorted(set(JOURNAL_TERM_ABBREVIATIONS.values()))))
    + ")",
    re.I,
)
KIND = [
    ("thesis", r"\b(?:thesis|dissertation)\b"),
    ("patent", r"\bpatent\b"),
    ("standard", r"\b(?:iso|astm|iec|din)\s*[-:\d]"),
    (
        "report",
        r"\b(?:tech(?:nical)?\.?\s+report|report\s+(?:no|number|[A-Z]+[-/])|SAE\s+(?:technical\s+)?paper)\b",
    ),
]


def digits(s):
    return re.sub(DASH, "-", re.sub(r"\s+", "", s))


def parse_authors(s):
    p = re.split(
        r"\s*(?:,\s*(?:a\s*n\s*d\s+)?|;|\s+a\s*n\s*d\s+|\s*&\s*)",
        s.strip(" .,;"),
        flags=re.I,
    )
    names = []
    for item in p:
        match = re.fullmatch(
            r"(?:"
            + LETTER
            + r"\s*\.\s*-?\s*)+("
            + LETTER
            + r"[\w\u0300-\u036f ’'\-\.]*)",
            item.strip(),
            re.U,
        )
        if not match or re.search(r"\d|\bet\s+al\b", item, re.I):
            return None
        name = match[1].strip(" .")
        if (
            not name
            or re.fullmatch(r"(?:" + LETTER + r"\.?\s*){1,2}", name)
            and "." in name
        ):
            return None
        names.append(name)
    return names


def parse(text: str) -> dict:
    if len(text) > 8192:
        raise ValueError(
            "A reference exceeds 8,192 characters. Check paragraph breaks."
        )
    fields = {}
    spans = {}
    notes = []
    alternatives = []
    kind = "unknown"
    start = 0
    end = len(text)

    def put(k, a, b, val=None):
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            spans[k] = [a, b]
            fields[k] = text[a:b] if val is None else val

    def result():
        return dict(
            fields=fields,
            spans=spans,
            kind=kind,
            notes=notes,
            alternatives=alternatives[:3],
        )

    # Isolate identifiers before looking for years or numeric locators.
    m = list(DOI.finditer(text))
    if m:
        d = m[0]
        a = d.start()
        link = LINK.search(text[:a])
        end = link.start() if link else a
        if len(m) > 1:
            notes.append("multiple DOI tokens")
        elif re.fullmatch(r"[-+&\w_./:;()<>% \t\u200b]+", text[a:].strip()):
            right = len(text.rstrip(" .,\t"))
            candidate = re.sub(r"[\s\u200b]", "", text[a:right])
            if re.search(r"\s", text[a:right]):
                notes.append("fragmented DOI")
            if re.fullmatch(r"10\.\d{4,9}/\S+", candidate):
                put("doi", a, right, candidate)
        else:
            notes.append("unclear DOI ending")
    else:
        link = re.search(r"(?i)\bhttps?://|\bwww\.|\bdoi\s*:", text)
        if link:
            end = link.start()
            notes.append("link without recognized DOI")
    end = len(text[:end].rstrip(" .,;\t\n"))
    label = re.match(r"^\s*(?:\[\d+\]|\d+[.)])\s+", text)
    if label:
        start = label.end()
    years = list(YEAR.finditer(text, start, end))
    if not years:
        notes.append("no year anchor")
        return result()
    y = years[0]
    a = y.start()
    if a <= start or a - start > 500:
        notes.append("uncertain date position")
        return result()
    put("year", a, y.end(), digits(y.group()))
    if re.search(r"\s", y.group()):
        notes.append("fragmented year")
    if len(years) > 1:
        notes.append("additional year-like token")
    names = parse_authors(text[start:a].rstrip(" .(,"))
    if names:
        put("authors", start, a, names)
    else:
        notes.append("author structure unknown")
    start = y.end() + len(re.match(r"[\s\).,:;-]*", text[y.end() : end]).group())
    if start >= end:
        notes.append("missing title")
        return result()
    special = next((k for k, p in KIND if re.search(p, text[start:end], re.I)), None)
    tail = None
    if not special:
        for pattern in TAILS:
            tail = pattern.search(text, start, end)
            if tail:
                vals = tail.groupdict()
                if "pages" not in vals and not vals.get("issue"):
                    notes.append("untyped final number")
                    put("number", *tail.span("volume"), digits(vals["volume"]))
                else:
                    for k, v in vals.items():
                        if v:
                            put(k, *tail.span(k), digits(v))
                    if fields.get("pages", "").isdigit():
                        notes.append("single locator has unknown role")
                    if (
                        s := re.fullmatch(r"(\d+)-(\d+)", fields.get("pages", ""))
                    ) and int(s[1]) >= int(s[2]):
                        notes.append("non-increasing range")
                end = tail.start()
                break
    # Rank plausible boundaries without giving a lone period inside an abbreviation priority.
    for index, p in enumerate(re.finditer(r"[,;.]\s+", text[start:end])):
        if index >= 128:
            notes.append("too many possible boundaries")
            return result()
        left = text[start : start + p.start()].strip()
        right = text[start + p.end() : end].strip()
        if len(left) < 4 or len(right) < 2 or not re.search(LETTER, right):
            continue
        event = bool(EVENT.match(right))
        publisher = bool(PUBLISHER.search(right.split(",")[0]))
        marker = next(
            (k for k, pat in KIND if re.search(pat, right.split(",")[0], re.I)), None
        )
        if marker and special == marker:
            source_type = marker
        elif event:
            source_type = "conference"
        elif publisher:
            source_type = "book"
        elif tail and "volume" in fields:
            source_type = "journal"
        elif EVENT.search(right.split(",")[0]):
            source_type = "conference"
        elif tail:
            source_type = "source"
        else:
            source_type = "unknown"
        score = 2 if p[0][0] in ",;" else 0
        if p[0][0] == "." and re.search(r"\b\w{1,4}$", left):
            score -= 5
        if event:
            score += 7
        if marker:
            score += 5
        if publisher:
            score += 3
        if SCHOLARLY.match(right):
            score += 3
        if re.match(r"[A-Z\d]", right):
            score += 2
        if re.search(r"\b(?:proc|int|j|sci|engg|trans|adv|rev)\.?$", left, re.I):
            score -= 5
        if len(left.split()) >= 4:
            score += 1
        if len(right) > len(left) * 1.6:
            score -= 2
        if len(right.split()) > 20:
            score -= 2
        if not event and not publisher and not marker:
            score -= 2 * right.count(",")
        if re.search(r",\s*(?:proc\.|proceedings\b|j\.\s|int\.\s)", left, re.I):
            score -= 7
        alternatives.append(
            dict(
                cut=start + p.start(),
                source=start + p.end(),
                score=score,
                kind=source_type,
            )
        )
    alternatives.sort(key=lambda a: (-a["score"], a["cut"]))
    if not alternatives:
        notes.append("no reliable source boundary")
        kind = special or kind
        return result()
    top = alternatives[0]
    kind = special or top["kind"]
    if len(alternatives) > 1 and top["score"] - alternatives[1]["score"] < 2:
        notes.append("competing boundaries")
    if top["score"] < 3:
        notes.append("low boundary support")
    if top["score"] < 1:
        return result()
    put("title", start, top["cut"])
    b = top["source"]
    if kind in ("book", "thesis", "standard", "report", "patent"):
        put("source", b, end)
    elif kind == "conference":
        place = re.search(
            r",\s+([A-Z][a-z]+(?: [A-Z][a-z]+)?)(?:,\s+(?:[A-Z][a-z]+|[A-Z]{2,4}))?$",
            text[b:end],
        )
        put("venue", b, b + place.start() if place else end)
        if place:
            put("location", b + place.start() + 1, end)
    else:
        put("venue", b, end)
    return result()
