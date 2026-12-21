"""Extract candidate bibliographic fields with original Word text offsets."""
import argparse
import json
import re
from pathlib import Path

from .check import YEAR, entries, journal_span


def parse_reference(text, italics):
    if len(text) != len(italics):
        raise ValueError('Text and italic flags must have the same length')
    fields = {}
    warnings = []

    def field(name, start, end):
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end-1].isspace():
            end -= 1
        if start < end:
            fields[name] = dict(text=text[start:end], start=start, end=end,
                                italics=italics[start:end], verified=False)

    year = YEAR.search(text)
    if not year:
        return dict(text=text, reference_type='unknown', fields={},
                    review_reasons=['Publication year could not be located'])
    field('year', *year.span())
    author_start = re.match(r'^(?:\[\d+\]|\d+[.)])?\s*', text).end()
    author_text = text[:year.start()].rstrip(' ,;')
    author_end = len(author_text)
    if author_text.endswith('.') and not author_text.endswith('et al.'):
        author_end -= 1
    field('authors', author_start, author_end)
    title_start = year.end()
    while title_start < len(text) and text[title_start] in ' .,;':
        title_start += 1
    doi = re.search(r'10\.\d{4,9}/\S+', text)
    end = len(text)
    if doi:
        field('doi', doi.start(), doi.start()+len(doi.group().rstrip('.,')))
        link = re.search(r'https?://|\bdoi\s*:', text[title_start:doi.start()], re.I)
        end = title_start+link.start() if link else doi.start()
        if any(c in fields['doi']['text'] for c in '\u200b\u200c\u200d\ufeff'):
            warnings.append('DOI contains invisible characters')
    core = text[title_start:end].rstrip(' .,')
    end = title_start+len(core)
    kind = 'unknown'
    boundary = None
    conference = re.search(r'\b(?:Proc\.|Proceedings|(?:\d+(?:st|nd|rd|th)\s+)?Int\. Conf\.)', core, re.I)
    book_chapter = re.search(r'\b(?:in\s+(?:the\s+)?(?:handbook|book)\b|handbook\s+of\b)', core, re.I)
    if re.search(r'\b(?:thesis|dissertation|Ph\.?D\.?)\b', core, re.I):
        kind = 'thesis'
    elif book_chapter or re.search(r'\b(?:Springer|ISBN|Eds?\.)', core, re.I):
        kind = 'book'
    elif conference:
        kind = 'conference'
        boundary = title_start+conference.start()
        location = re.search(r',\s*([^,]+),\s*([^,]+)$', text[boundary:end])
        if location:
            conference_end = boundary+location.start()
            field('conference', boundary, conference_end)
            field('location_candidate', conference_end+1, end)
        else:
            field('conference', boundary, end)
        warnings.append('Confirm conference and city/state/country boundaries')
    else:
        span = journal_span(text)
        if span:
            boundary = span[0]
            field('journal', *span)
        else:
            runs = list(re.finditer(r'1+', ''.join('1' if x else '0' for x in italics)))
            candidates = [r for r in runs if r.start() > title_start and r.end() <= end
                          and re.match(r'\s*,\s*(?:(?:vol(?:ume)?\.?|VL)\s*[-–]?\s*)?\d',
                                       text[r.end():], re.I)]
            if len(candidates) == 1:
                boundary = candidates[0].start()
                field('journal', *candidates[0].span())
                warnings.append('Journal boundary inferred from existing italics')
        if boundary is not None:
            kind = 'journal'
            tail_start = fields['journal']['end']
            tail = text[tail_start:end]
            volume = re.match(r'\s*,\s*(?:(?:vol(?:ume)?\.?|VL)\s*[-–]?\s*)?(\d+)(?:\(([^)]+)\))?', tail, re.I)
            if volume:
                field('volume', tail_start+volume.start(1), tail_start+volume.end(1))
                if volume.group(2):
                    field('issue', tail_start+volume.start(2), tail_start+volume.end(2))
                rest_start = tail_start+volume.end()
                rest = text[rest_start:end]
                pages = re.search(r'\b\d+\s*[-–]\s*\d+\b', rest)
                article = re.search(r'Art(?:icle)?\.?\s*(?:no\.?)?\s*(\d+)', rest, re.I)
                if pages:
                    field('pages', rest_start+pages.start(), rest_start+pages.end())
                elif article:
                    field('article_number', rest_start+article.start(1), rest_start+article.end(1))
                    kind = 'article'
                    warnings.append('Article number requires bibliographic verification')
                else:
                    locator = re.match(r'\s*,\s*(\d+)\s*[.,]?\s*$', rest)
                    if locator:
                        field('locator', rest_start+locator.start(1), rest_start+locator.end(1))
                        kind = 'unknown'
                        warnings.append('Single locator may be a page or article number')
    if boundary is not None:
        field('title', title_start, len(text[:boundary].rstrip(' .,;')))
    elif kind in ('book', 'thesis'):
        field('title_candidate', title_start, end)
        warnings.append('Title, publisher or institution boundaries need review')
    else:
        field('unparsed', title_start, end)
        warnings.append('Publication type and field boundaries need review')
    isbn = re.search(r'ISBN\s*:?\s*([\dXx][\dXx -]{8,})', text, re.I)
    if isbn:
        field('isbn', *isbn.span(1))
    return dict(text=text, reference_type=kind, type_status='candidate',
                fields=fields, review_reasons=warnings, metadata_status='unverified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, nargs='?', default=Path.cwd())
    args = parser.parse_args()
    paths = sorted(args.source.glob('*.docx')) if args.source.is_dir() else [args.source]
    records = []
    for path in paths:
        if path.name.startswith('~$') or '-review' in path.stem:
            continue
        for number, (text, italics) in enumerate(entries(path), 1):
            records.append(dict(document=path.name, reference=number,
                                **parse_reference(text, italics)))
    print(json.dumps(records, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
