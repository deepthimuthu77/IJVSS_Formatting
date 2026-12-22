"""Build a reproducible IJVSS corpus from public Crossref metadata."""
import argparse
from itertools import cycle
import json
import random
import re
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..verification.crossref_verify import API, normal, work_year
from ..formatting.check import JOURNAL_ABBREVIATIONS
from .evaluate_manuscripts import MDPI_PAGINATION_POLICY, mdpi_number_confirmed


QUOTAS = {'journal': 300, 'article': 250, 'conference': 150,
          'book': 100, 'chapter': 150, 'thesis': 50}
TYPES = {'journal': 'journal-article', 'article': 'journal-article',
         'conference': 'proceedings-article', 'book': 'book',
         'chapter': 'book-chapter', 'thesis': 'dissertation'}
PAGE = re.compile(r'[0-9]+(?:\s*[-–]\s*[0-9]+)?')
ARTICLE_VENUES = ('2045-2322', '2041-1723', '0003-6951', '2470-0010',
                  '2296-8016', '0925-4005', '1545-1151', '0168-9002')
ARTICLE_PREFIXES = ('10.1063', '10.1103', '10.3389', '10.1016', '10.1002',
                    '10.1098', '10.1088', '10.1061', '10.1177', '10.1115',
                    '10.1093', '10.1017', '10.1155', '10.1126', '10.1117')


def first(work, field):
    return next((v.strip() for v in (work.get(field) or []) if isinstance(v, str) and v.strip()), '')


def names(work):
    authors = []
    for author in work.get('author') or []:
        given, family = author.get('given', '').strip(), author.get('family', '').strip()
        initials = '-'.join(''.join(f'{part[0]}.' for part in re.findall(r'[^\W\d_]+', section))
                            for section in given.split('-'))
        if not initials or not family:
            return []
        authors.append(f'{initials} {family}')
    return authors


def accept(work):
    """Accept only metadata that supports every required field of its example."""
    kind = next((k for k, v in TYPES.items() if v == work.get('type')), None)
    title, authors, year = first(work, 'title'), names(work), work_year(work)
    year_field = 'publication'
    if year is None and kind == 'thesis':
        approved = (work.get('approved') or {}).get('date-parts') or [[]]
        year = approved[0][0] if approved[0] else None
        year_field = 'institutional approval'
    doi = (work.get('DOI') or '').strip().lower()
    if not (kind and len(title) >= 8 and '<' not in title and authors and isinstance(year, int)
            and 1900 <= year <= 2099 and re.fullmatch(r'10\.\d{4,9}/\S+', doi)):
        return None
    container = first(work, 'container-title')
    volume, issue = str(work.get('volume', '')), str(work.get('issue', ''))
    pages, article = (work.get('page') or '').strip(), str(work.get('article-number') or '').strip()
    isbn = first(work, 'ISBN')
    institution = next((item.get('name', '') for item in (work.get('institution') or [])
                        if item.get('name')), '')
    event = work.get('event') or {}
    location = [part.strip() for part in (event.get('location') or '').split(',') if part.strip()]
    if kind == 'journal':
        if not container or not volume.isdecimal() or (issue and not issue.isdecimal()):
            return None
        if article and article.isdecimal() and pages in ('', article):
            kind, pages = 'article', ''
        elif not article and mdpi_number_confirmed(work):
            kind, article, pages = 'article', pages, ''
        elif article or not PAGE.fullmatch(pages) or pages.isdecimal():
            return None
    if kind == 'conference' and (not event.get('name') or len(location) != 3):
        return None
    if kind == 'chapter' and not container:
        return None
    if kind == 'thesis' and not institution:
        return None
    if kind in ('book', 'chapter') and not (PAGE.fullmatch(pages) or isbn):
        return None
    return dict(work_id=doi, reference_type=kind, title=title.rstrip('.'), authors=authors,
                year=year, container=container, volume=volume, issue=issue,
                pages=pages if PAGE.fullmatch(pages) else '', article_number=article,
                isbn=isbn, institution=institution, conference=event.get('name', ''),
                location=location, source_url=f'{API}/{doi}', retrieved_on=date.today().isoformat(),
                evidence='Crossref member deposit', year_field=year_field, source_type=work['type'],
                locator_source=MDPI_PAGINATION_POLICY if kind == 'article' and not work.get('article-number') else None,
                publisher=work.get('publisher', ''), issns=work.get('ISSN', []))


def render(work, abbreviated=False):
    authors = work['authors']
    author_text = ', '.join(authors[:-1]) + ' and ' + authors[-1] if len(authors) > 1 else authors[0]
    opening = f"{author_text}. {work['year']}. "
    title, kind = work['title'], work['reference_type']
    doi = 'https://doi.org/' + work['work_id']
    locator = work['pages'] or work['isbn']
    if kind in ('journal', 'article'):
        container = work['container']
        if abbreviated:
            container = JOURNAL_ABBREVIATIONS.get(container, container)
        volume = work['volume'] + (f"({work['issue']})" if work['issue'] else '')
        before, italic, after = opening + title + ', ', container, f', {volume}, {work["pages"] or work["article_number"]}. {doi}'
    elif kind == 'conference':
        event = re.sub(r'^Proc\.\s*', '', work['conference'], flags=re.I)
        before, italic, after = opening + title + ', ', 'Proc. ' + event, ', ' + ', '.join(work['location'] + [doi])
    elif kind == 'chapter':
        before, italic, after = opening + title + ', in ', work['container'], f', {locator}. {doi}'
    else:
        suffix = [work['institution']] if kind == 'thesis' else []
        suffix += [locator] if locator else []
        before, italic = opening, title
        after = ', ' + ', '.join(suffix) + '. ' + doi if suffix else '. ' + doi
    return before + italic + after, [[len(before), len(before) + len(italic)]]


def examples(work):
    text, italics = render(work)
    yield dict(text=text, italics=italics, errors=[])
    alternative, alt_italics = render(work, abbreviated=True)
    if alternative != text:
        yield dict(text=alternative, italics=alt_italics, errors=[])
    start, end = italics[0]
    italic_rule = {'journal': 'JOURNAL_ITALICS', 'article': 'JOURNAL_ITALICS',
                   'conference': 'CONFERENCE_ITALICS'}.get(work['reference_type'], 'BOOK_TITLE_ITALICS')
    yield dict(text=text, italics=[], errors=[dict(rule_id=italic_rule, start=start, end=end,
                                                   action='italicise')])
    doi_start = text.rindex('https://doi.org/')
    cutoff = doi_start
    while cutoff and text[cutoff - 1] in ' ,':
        cutoff -= 1
    yield dict(text=text[:cutoff], italics=italics, errors=[dict(
        rule_id='DOI_LOOKUP', start=cutoff, end=cutoff, action='replace', replacement=text[cutoff:])])
    edits = [('DOI_HTTPS', doi_start, 'http://', 'https://'),
             ('YEAR_PUNCTUATION', text.index(f" {work['year']}. ") + 5, ',', '.')]
    if len(work['authors']) > 1:
        prefix = ', '.join(work['authors'][:-1])
        edits.append(('AUTHOR_SERIAL_COMMA', len(prefix), ',', ''))
    kind = work['reference_type']
    if kind in ('journal', 'article', 'conference', 'chapter'):
        year_marker = f" {work['year']}. "
        title_end = text.index(year_marker) + len(year_marker) + len(work['title'])
        edits.append(('TITLE_SEPARATOR', title_end, '.', ','))
    if kind in ('journal', 'article'):
        edits.append(('VOLUME_ISSUE_FORMAT', end + 2, 'vol. ', ''))
    if kind == 'article':
        edits.append(('ARTICLE_NUMBER_FORMAT', text.rindex(work['article_number'], end, doi_start),
                      'Art. no. ', ''))
    for rule, offset, wrong, original in edits:
        corrupted = text[:offset] + wrong + text[offset + len(original):]
        delta = len(wrong) - len(original)
        spans = [[a + (delta if offset < a else 0), b + (delta if offset < b else 0)] for a, b in italics]
        yield dict(text=corrupted, italics=spans, errors=[dict(rule_id=rule, start=offset,
                   end=offset + len(wrong), action='replace', replacement=original)])


def fetch_page(params, email, *, with_cursor=False):
    params = dict(params)
    if email:
        params['mailto'] = email
    request = Request(API + '?' + urlencode(params), headers={'User-Agent': 'RefLint/1.0'})
    for attempt in range(4):
        try:
            with urlopen(request, timeout=35) as response:
                message = json.load(response)['message']
                return message if with_cursor else message['items']
        except (HTTPError, URLError, TimeoutError) as exc:
            if attempt == 3 or (isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504)):
                raise
            retry = exc.headers.get('Retry-After', '') if isinstance(exc, HTTPError) else ''
            time.sleep(max(2 ** attempt, int(retry) if retry.isdecimal() else 0))


def work_identity(work):
    return normal(work['title']), work['year']


def publisher_family(name):
    name = normal(name)
    for aliases, family in (
        (('springer', 'nature portfolio', 'palgrave', 'biomed central'), 'springer nature'),
        (('nature publishing group',), 'springer nature'),
        (('elsevier', 'academic press', 'cell press'), 'elsevier'),
        (('ieee', 'electrical and electronics engineers'), 'ieee'),
        (('taylor francis', 'informa', 'routledge'), 'taylor and francis'),
        (('wiley', 'hindawi'), 'wiley'),
    ):
        if any(alias in name for alias in aliases):
            return family
    return name


def json_rows(path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def collect_balanced(directory, targets, pages, email, seed, excluded_dois, excluded_titles,
                     publisher_caps, venue_caps):
    path = directory / 'collected.jsonl'
    if not path.exists() and (directory / 'works.jsonl').exists():
        (directory / 'works.jsonl').rename(path)
    works, identities, counts, publishers, venues = {}, set(), Counter(), Counter(), Counter()
    article_venues = dict.fromkeys(ARTICLE_VENUES, '')
    if seed:
        for work in json_rows(seed):
            if work['reference_type'] == 'article' and work['issns']:
                article_venues[work['issns'][0]] = publisher_family(work['publisher'])

    def add(work, output=None):
        doi, kind = work['work_id'], work['reference_type']
        identity = work_identity(work)
        family = publisher_family(work['publisher'])
        venue = normal(work['container'] if kind != 'conference' else work['conference'])
        if (doi in works or doi in excluded_dois or identity in identities
                or identity[0] in excluded_titles or not family or counts[kind] >= targets[kind]
                or publishers[kind, family] >= publisher_caps[kind]
                or (venue and venues[kind, venue] >= venue_caps[kind])):
            return
        works[doi] = work
        identities.add(identity)
        counts[kind] += 1
        publishers[kind, family] += 1
        venues[kind, venue] += 1
        if output:
            output.write(json.dumps(work, ensure_ascii=False) + '\n')

    if path.exists():
        for work in json_rows(path):
            add(work)
    with path.open('a', encoding='utf-8') as output:
        if seed:
            for work in json_rows(seed):
                add(work, output)
            output.flush()
        for kind, target in targets.items():
            source = TYPES[kind]
            today = date.today().year
            field = 'approved-date' if kind == 'thesis' else 'pub-date'
            cohorts = [[f'from-{field}:{year - 4}', f'until-{field}:{year}']
                       for year in range(today, 1999, -5)]
            if kind == 'article':
                prefixes = ['10.3390', *ARTICLE_PREFIXES]
                cohorts = ([[f'prefix:{prefix}', f'from-{field}:{today - 8}'] for prefix in prefixes]
                           + cohorts
                           + [[f'issn:{venue}', f'from-{field}:{today - 15}']
                              for venue, family in article_venues.items()
                              if publishers[kind, family] < publisher_caps[kind]])
            if kind == 'conference':
                prefixes = ('10.1145', '10.1115', '10.2514', '10.4271', '10.2118',
                            '10.1061', '10.3233', '10.1051', '10.1109', '10.1117')
                cohorts = [[f'prefix:{prefix}', f'from-{field}:2005']
                           for prefix in prefixes] + cohorts
                for cohort in cohorts:
                    cohort.append('has-event:true')
            cursors = dict.fromkeys(range(len(cohorts)), '*')
            stalled = 0
            for batch, cohort_index in zip(range(pages), cycle(range(len(cohorts)))):
                if counts[kind] >= target or not cursors:
                    break
                if cohort_index not in cursors:
                    continue
                filters = ','.join([f'type:{source}', *cohorts[cohort_index]])
                params = {'filter': filters, 'cursor': cursors[cohort_index], 'rows': 600}
                if kind != 'thesis':
                    # The API does not expose dissertation institutions through select.
                    params['select'] = ('DOI,type,title,author,published,published-print,published-online,'
                                        'issued,container-title,volume,issue,page,article-number,ISBN,'
                                        'event,publisher,ISSN')
                before = counts[kind]
                message = fetch_page(params, email, with_cursor=True)
                batch_publishers = {publisher_family(item.get('publisher', ''))
                                    for item in message['items']}
                for item in message['items']:
                    work = accept(item)
                    if work and work['reference_type'] == kind:
                        add(work, output)
                output.flush()
                capped = (len(batch_publishers) == 1 and
                          publishers[kind, next(iter(batch_publishers))] >= publisher_caps[kind])
                targeted = any(field.startswith(('issn:', 'prefix:')) for field in cohorts[cohort_index])
                if (len(message['items']) < params['rows'] or not message.get('next-cursor')
                        or (targeted and capped)):
                    del cursors[cohort_index]
                else:
                    cursors[cohort_index] = message['next-cursor']
                print(f'{kind} batch {batch + 1}: {counts[kind]}/{target} ({len(works)} total)',
                      flush=True)
                stalled = stalled + 1 if counts[kind] == before else 0
                if stalled >= max(12, min(30, len(cohorts))):
                    print(f'{kind}: advancing after {stalled} batches added no eligible records.', flush=True)
                    break
                time.sleep(.4)
    return list(works.values())


def collect(path, scale, pages, email):
    works, identities, counts = {}, set(), Counter()
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            work = json.loads(line)
            works[work['work_id']] = work
            identities.add(work_identity(work))
            counts[work['reference_type']] += 1
    targets = {kind: quota * scale for kind, quota in QUOTAS.items()}
    with path.open('a', encoding='utf-8') as output:
        for source in dict.fromkeys(TYPES.values()):
            kinds = [kind for kind in TYPES if TYPES[kind] == source]
            for attempt in range(pages):
                if all(counts[k] >= targets[k] for k in kinds):
                    break
                # Rotate date windows so one recent publication cohort does not dominate.
                year = date.today().year - 5 * (attempt % 6)
                filters = [f'type:{source}', f'from-pub-date:{year - 4}', f'until-pub-date:{year}']
                sample = 100
                if source == 'journal-article' and counts['journal'] >= targets['journal']:
                    venue = ARTICLE_VENUES[attempt % len(ARTICLE_VENUES)]
                    filters = [f'type:{source}', f'issn:{venue}',
                               f'from-pub-date:{date.today().year - 4 - attempt // len(ARTICLE_VENUES)}']
                    sample = 40
                if source == 'proceedings-article':
                    filters.append('has-event:true')
                elif source == 'dissertation':
                    filters = [f'type:{source}', f'from-approved-date:{year - 4}',
                               f'until-approved-date:{year}']
                items = fetch_page({'filter': ','.join(filters), 'sample': sample}, email)
                for item in items:
                    work = accept(item)
                    if not work or (work['work_id'] in works or work_identity(work) in identities):
                        continue
                    kind = work['reference_type']
                    if counts[kind] >= targets[kind]:
                        continue
                    works[work['work_id']] = work
                    identities.add(work_identity(work))
                    counts[kind] += 1
                    output.write(json.dumps(work, ensure_ascii=False) + '\n')
                output.flush()
                print(f'{source} batch {attempt + 1}: {dict(counts)}', flush=True)
                time.sleep(.5)
    return list(works.values()), targets


def export(works, targets, directory, publisher_caps=None, venue_caps=None):
    groups = defaultdict(list)
    for work in works:
        groups[work['reference_type']].append(work)
    splits, examples_count, rules = Counter(), Counter(), Counter()
    with (directory / 'citations.jsonl').open('w', encoding='utf-8') as output:
        for kind, rows in sorted(groups.items()):
            rows.sort(key=lambda work: work['work_id'])
            random.Random(42).shuffle(rows)
            held_out = len(rows) // 10
            for position, work in enumerate(rows):
                split = 'test' if position < held_out else 'validation' if position < 2 * held_out else 'train'
                splits[split] += 1
                canonical_text, canonical_italics = render(work)
                for example in examples(work):
                    if split != 'train' and example['errors']:
                        continue
                    pairs = example['errors']
                    for edit in pairs:
                        if edit['action'] == 'replace':
                            repaired = example['text'][:edit['start']] + edit['replacement'] + example['text'][edit['end']:]
                            if repaired != canonical_text:
                                raise ValueError(f"Invalid repair for {work['work_id']}")
                        rules[edit['rule_id']] += 1
                    examples_count[split] += 1
                    row = dict(work_id=work['work_id'], reference_type=kind, split=split, **example)
                    if pairs:
                        row.update(corrected_text=canonical_text, corrected_italics=canonical_italics)
                    output.write(json.dumps(row, ensure_ascii=False) + '\n')
    audit = dict(targets=targets, distinct_works=len(works), by_type={k: len(v) for k, v in groups.items()},
                 works_by_split=splits, citations_by_split=examples_count, generated_errors_by_rule=rules,
                 publishers_by_type={k: len({w['publisher'] for w in v if w['publisher']})
                                     for k, v in groups.items()},
                 publisher_families_by_type={k: len({publisher_family(w['publisher']) for w in v
                                                     if w['publisher']}) for k, v in groups.items()},
                 top_publisher_families_by_type={
                     k: Counter(publisher_family(w['publisher']) for w in v).most_common(3)
                     for k, v in groups.items()},
                 top_publishers_by_type={k: Counter(w['publisher'] for w in v).most_common(3)
                                         for k, v in groups.items()},
                 test_input='Rendered citations from held-out works; evaluate real manuscripts separately.')
    if publisher_caps:
        audit['publisher_family_caps'] = publisher_caps
        audit['venue_caps'] = venue_caps
    (directory / 'audit.json').write_text(json.dumps(audit, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(audit, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('data/corpus_v1'))
    parser.add_argument('--email')
    parser.add_argument('--pages-per-source', type=int, default=30)
    parser.add_argument('--scale', type=int, default=1)
    parser.add_argument('--balanced', action='store_true')
    parser.add_argument('--seed-works', type=Path)
    parser.add_argument('--exclude-manuscripts', type=Path)
    parser.add_argument('--target', action='append', default=[], metavar='TYPE=COUNT',
                        help='Override a reference-type quota in balanced mode')
    args = parser.parse_args()
    if args.scale < 1 or args.pages_per_source < 0:
        parser.error('Scale must be positive and pages per source must be nonnegative.')
    args.output.mkdir(parents=True, exist_ok=True)
    if args.balanced:
        from .evaluate_manuscripts import manuscript_identities
        excluded_dois, excluded_titles = manuscript_identities(args.exclude_manuscripts)
        baseline = {kind: quota * args.scale for kind, quota in QUOTAS.items()}
        targets = dict(baseline)
        for target in args.target:
            kind, _, count = target.partition('=')
            if kind not in targets or not count.isascii() or not count.isdecimal() or int(count) < 1:
                parser.error(f'Invalid target {target!r}. Expected a supported TYPE=COUNT.')
            targets[kind] = int(count)
        publisher_caps = {kind: max(1, max(target, baseline[kind]) * 8 // 100)
                          for kind, target in targets.items()}
        venue_caps = {kind: max(1, max(target, baseline[kind]) * 3 // 100)
                      for kind, target in targets.items()}
        works = collect_balanced(args.output, targets, args.pages_per_source, args.email,
                                 args.seed_works, excluded_dois, excluded_titles, publisher_caps, venue_caps)
        work_output = args.output / 'works.jsonl.tmp'
        with work_output.open('w', encoding='utf-8') as output:
            for work in works:
                output.write(json.dumps(work, ensure_ascii=False) + '\n')
        work_output.replace(args.output / 'works.jsonl')
    else:
        publisher_caps = None
        venue_caps = None
        works, targets = collect(args.output / 'works.jsonl', args.scale, args.pages_per_source, args.email)
    export(works, targets, args.output, publisher_caps, venue_caps)
    counts = Counter(work['reference_type'] for work in works)
    return int(any(counts[kind] < target for kind, target in targets.items()))


if __name__ == '__main__':
    raise SystemExit(main())
