"""Convert structured bibliography records to plain review input, offline."""
import html
import json
import re

from .rules import RULES


def clean(value):
    if value is None:
        return ''
    if not isinstance(value, (str, int)):
        raise ValueError('Expected a text field.')
    value = ' '.join(html.unescape(str(value)).split())
    if len(value) > 5000 or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValueError('Invalid or oversized field.')
    return value


def author(name):
    if isinstance(name, dict):
        if name.get('literal'):
            return clean(name['literal'])
        family = ' '.join(filter(None, map(clean, (name.get('non-dropping-particle'), name.get('family')))))
        given, suffix = clean(name.get('given')), clean(name.get('suffix'))
    else:
        name = clean(name)
        if name.startswith('{') or ',' not in name:
            return name.strip('{}')
        parts = [s.strip() for s in name.split(',')]
        family, given, suffix = parts[0], parts[-1], ', '.join(parts[1:-1])
    initials = ' '.join(word[0] + '.' for word in re.findall(r'[^\W\d_]+', given))
    return ' '.join(filter(None, [initials, family, suffix]))


def convert(entry, kind):
    def field(*keys):
        for key in keys:
            if entry.get(key):
                return clean(entry[key])
        return ''

    names = entry.get('author') or entry.get('authors') or entry.get('first_authors') or []
    if isinstance(names, str):
        names = re.split(r'\s+and\s+', names, flags=re.I)
    if not isinstance(names, list):
        raise ValueError('Invalid author list.')
    names = list(filter(None, map(author, names)))
    byline = ', '.join(names[:-1]) + ' and ' + names[-1] if len(names) > 1 else ''.join(names)
    title = field('title', 'primary_title')
    venue = field('journal', 'container-title', 'journal_name', 'booktitle', 'secondary_title',
                  'alternate_title3', 'alternate_title2', 'publisher')
    if kind == 'bib':
        from bibtexparser.latexenc import latex_to_unicode
        byline, title, venue = map(latex_to_unicode, (byline, title, venue))
    issued = entry.get('issued') or {}
    date = field('year', 'publication_year', 'date')
    if not date and isinstance(issued, dict):
        date = clean(issued['date-parts'][0][0]) if issued.get('date-parts') else clean(issued.get('literal'))
    year = re.search(r'\b\d{4}[a-z]?\b', date)
    year = year.group() if year else ''
    volume, issue = field('volume'), field('issue', 'number')
    pages = field('pages', 'page', 'start_page', 'article-number').replace('--', '–')
    end = field('end_page')
    if pages and end and pages != end:
        pages += '–' + end
    doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', field('doi', 'DOI'), flags=re.I)
    if not title:
        raise ValueError('Missing title.')
    prefix = ' '.join(s.rstrip('.') + '.' for s in (byline, year) if s)
    locator = volume + ('(' + issue + ')' if issue else '')
    main = ', '.join(filter(None, [title, venue, locator, pages]))
    text = (prefix + ' ' + main).strip()
    if not text.endswith(('.', '!', '?')):
        text += '.'
    if doi:
        text += ' ' + RULES['doi_prefix'] + doi
    elif field('URL', 'url'):
        text += ' ' + field('URL', 'url')
    if len(text) > 10000:
        raise ValueError('Oversized reference.')
    return {'text': text, 'doi': doi, 'title': title, 'year': year, 'venue': venue,
            'authors': names, 'type': field('type', 'ENTRYTYPE', 'type_of_reference')}


def import_library(kind, content):
    if kind not in ('bib', 'ris', 'json') or not isinstance(content, str) or not 0 < len(content) <= 1000000:
        raise ValueError('Choose a BibTeX, RIS or CSL JSON library up to 1 MB.')
    content = content.lstrip('\ufeff').strip()
    try:
        if kind == 'bib':
            import bibtexparser
            from bibtexparser.bparser import BibTexParser
            if re.search(r'@\s*(?:string|preamble)\b', content, re.I):
                raise ValueError('Expand custom BibTeX macros before importing.')
            parser = BibTexParser(ignore_nonstandard_types=False, interpolate_strings=False)
            entries = bibtexparser.loads(content, parser=parser).entries
            if len(entries) != len(re.findall(r'@\s*(?!comment\b)[\w-]+\s*[{(]', content, re.I)):
                raise ValueError('Incomplete BibTeX record.')
        elif kind == 'ris':
            import rispy
            entries = rispy.loads(content + '\n')
            if len(entries) != len(re.findall(r'^TY  -', content, re.M)) or len(entries) != len(
                    re.findall(r'^ER  -', content, re.M)):
                raise ValueError('Incomplete RIS record.')
        else:
            entries = json.loads(content)
            if isinstance(entries, dict):
                entries = entries.get('items', [entries])
        if not isinstance(entries, list) or not 1 <= len(entries) <= 1000:
            raise ValueError('Expected 1 to 1000 records.')
    except (ImportError, AttributeError, ValueError, KeyError, IndexError, TypeError, RecursionError) as exc:
        raise ValueError('Check the library format, record boundaries and size. Use 1 to 1000 records.') from exc
    records = []
    for index, entry in enumerate(entries, 1):
        try:
            records.append(convert(entry, kind))
        except (ValueError, AttributeError, KeyError, IndexError, TypeError, RecursionError) as exc:
            raise ValueError(f'Check record {index}. A title and readable fields are required.') from exc
    return records
