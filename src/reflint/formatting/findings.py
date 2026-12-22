"""Structured results for the existing reference checker."""
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
import re
from .check import check, journal_span
from ..verification.crossref_verify import normal
from ..parsing.doi import find_doi
from ..rules import RULES, title_separator


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    start: int | None
    end: int | None
    message: str
    suggestion: str | None
    color: str

    def to_dict(self):
        return asdict(self)


def validate_reference(text, italics, separator=None, *, doi_titles=None):
    """Offsets index the stripped reference text. Unknown locations are null."""
    marks = []
    messages = check(text, italics, separator or title_separator(), marks)
    results = []
    covered = set()
    for start, end, color, message in marks:
        if message in ('Check journal italics', 'Review italics in article title'):
            rule = 'JOURNAL_ITALICS' if message == 'Check journal italics' else 'TITLE_ITALICS'
            suggestion = 'Italicise journal name' if rule == 'JOURNAL_ITALICS' else None
        elif 'before year' in message or 'after year' in message:
            rule, suggestion = 'YEAR_PUNCTUATION', 'Use a full stop'
        elif 'title' in message:
            rule, suggestion = 'TITLE_SEPARATOR', 'Use a comma after the title'
        elif 'volume' in message:
            rule, suggestion = 'VOLUME_SEPARATOR', 'Check the comma separator'
        elif 'final full stop' in message:
            rule, suggestion = 'FINAL_STOP', 'Add a full stop'
        else:
            rule, suggestion = 'REFERENCE_REVIEW', None
        results.append(Finding(rule, 'warning' if message.startswith('Review') else 'error',
                               start, end, message, suggestion, color))
        covered.add(message)
    for message in messages:
        base = message.split(' [', 1)[0]
        if base not in covered:
            results.append(Finding('REFERENCE_REVIEW', 'warning', None, None,
                                   message, None, 'yellow'))
    doi = find_doi(text)
    if doi:
        prefix = RULES['doi_prefix']
        if doi.malformed:
            suggestion = prefix + doi.identifier if doi.identifier else 'Verify the DOI against the publisher'
            results.append(Finding('DOI_MALFORMED', 'error', doi.start, doi.end,
                                   'Malformed DOI. Check for hidden characters or an incomplete identifier.',
                                   suggestion, 'yellow'))
        elif doi.prefix != prefix:
            results.append(Finding('DOI_HTTPS', 'error', doi.identifier_start, doi.end,
                                   'DOI must use the HTTPS doi.org prefix',
                                   prefix + doi.identifier, 'yellow'))
        published_title = (doi_titles or {}).get((doi.identifier or '').casefold())
        if published_title and doi_title_mismatch(text[:doi.start], published_title):
            results.append(Finding('DOI_TITLE_MISMATCH', 'error', doi.start, doi.end,
                                   f'Review DOI mismatch. Crossref lists the title “{published_title}”.',
                                   'Verify the intended work before replacing the DOI', 'yellow'))
    else:
        results.append(Finding('DOI_LOOKUP', 'warning', None, None,
                               'No DOI found. Verify through Crossref before adding one.',
                               None, 'yellow'))
    # IJVSS author policy: do not insert a serial comma before the final "and".
    year = re.search(r'\b(?:19|20)\d{2}\b', text)
    author_end = year.start() if year else min(len(text), 220)
    author_text = text[:author_end]
    serial = re.search(r',\s+and\s+', author_text, re.I)
    if serial:
        results.append(Finding('AUTHOR_SERIAL_COMMA', 'error', serial.start(), serial.end(),
                               'Comma present before and in author list',
                               'Remove the comma before and', 'yellow'))
    # Volume/issue and article-number tokens have a strict abbreviated form.
    core_end = doi.start if doi else len(text)
    core = text[:core_end]
    locator_label = re.search(r'\b(?:vol(?:ume)?\.?\s*\d+|(?<!Art\. )(?<!Art )\bno\.?\s*\d+)', core, re.I)
    if locator_label and not re.search(r'\b(?:Art(?:icle)?\.?\s*)$', core[:locator_label.start()], re.I):
        results.append(Finding('VOLUME_ISSUE_FORMAT', 'error', *locator_label.span(),
                               'Incorrect volume and issue format',
                               'Use numeric format: volume(issue), volume, or volume(issue), article', 'yellow'))
    article_label = re.search(r'\bArt(?:icle)?\.?\s*no\.?\s*\d+', core, re.I)
    if article_label:
        results.append(Finding('ARTICLE_NUMBER_FORMAT', 'error', *article_label.span(),
                               'Incorrect article number format',
                               'Use the article number as digits only', 'yellow'))
    return results


def word_italics_findings(text, observed, parsed):
    """Use confirmed Word formatting and identifiable IJVSS field boundaries."""
    fields = parsed['fields']
    kind = parsed['reference_type']
    spans = []
    if journal := journal_span(text) or parsed.get('reader_journal'):
        spans.append((*journal, True, 'JOURNAL_ITALICS', 'journal name'))
        if title := fields.get('title'):
            spans.append((title['start'], title['end'], False, 'TITLE_ITALICS', 'article title'))
    elif kind == 'conference' and (venue := fields.get('conference')):
        # A comma ends the reliably identified venue segment before its location.
        if not venue['text'].lower().startswith('aiaa paper'):
            end = venue['start'] + len(venue['text'].split(',', 1)[0])
            spans.append((venue['start'], end, True, 'CONFERENCE_ITALICS', 'conference name'))
        if title := fields.get('title'):
            spans.append((title['start'], title['end'], False, 'TITLE_ITALICS', 'conference paper title'))
    elif (title := fields.get('title_candidate')) and kind in ('book', 'thesis'):
        delimiter = (r'[,.;]\s*(?:(?:Ph\.?\s*D\.?|M\.?\s*Sc\.?)\s+)?(?:thesis|dissertation)\b'
                     if kind == 'thesis' else
                     r'[,.;]\s*(?:ISBN\b|(?:\d+(?:st|nd|rd|th)|first|second|third)\s+(?:ed\.|edition\b))')
        match = re.search(delimiter, title['text'], re.I)
        chapter = re.search(r'\b(?:handbook\s+of|in\s+(?:the\s+)?book|eds?\.)', title['text'], re.I)
        if match and match.start() and (kind == 'thesis' or not chapter):
            spans.append((title['start'], title['start'] + match.start(), True,
                          'WORK_TITLE_ITALICS', f'{kind} title'))
    for start, end, wanted, rule, label in spans:
        affected = []
        unknown = []
        for word in re.finditer(r'[^\W_]+', text[start:end]):
            lo, hi = start + word.start(), start + word.end()
            actual = observed[lo:hi]
            if any(value is (not wanted) for value in actual):
                affected.append((lo, hi))
            elif any(value is None for value in actual):
                unknown.append((lo, hi))
        if affected:
            # Combine adjacent affected words so a plain venue is a single finding.
            groups = [affected[0]]
            for lo, hi in affected[1:]:
                previous_start, previous_end = groups[-1]
                if not re.search(r'\w', text[previous_end:lo]):
                    groups[-1] = previous_start, hi
                else:
                    groups.append((lo, hi))
            action = 'Italicise' if wanted else 'Remove italics from'
            for lo, hi in groups:
                yield Finding(rule, 'error', lo, hi, f'{action} the {label}', None, 'yellow')
        if unknown:
            lo, hi = unknown[0][0], unknown[-1][1]
            yield Finding('ITALICS_REVIEW', 'warning', lo, hi,
                          f'Check the {label} italics in Word. Some formatting could not be read.',
                          None, 'blue')


def doi_title_mismatch(citation, published_title):
    year = re.search(r'\b(?:19|20)\d{2}\b', citation)
    if not year:
        return False
    cited = normal(citation[year.end():])
    published = normal(published_title)
    if len(cited) < 20 or len(published) < 20 or f' {published} ' in f' {cited} ':
        return False
    # The title normally follows the year. Compare prefixes so that abbreviated
    # containers, subtitles, and other citation fields do not dominate the score.
    words = len(published.split())
    words_in_citation = cited.split()
    best = max(SequenceMatcher(None, published, ' '.join(words_in_citation[:count])).ratio()
               for count in range(max(1, words - 2), words + 3))
    return best < .72
