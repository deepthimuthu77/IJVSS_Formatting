"""Local GROBID citation extraction. Metadata consolidation belongs to RefLint."""
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from urllib.request import urlopen

PORTS = {'crf': 18070, 'deep': 18071}


def parse_tei(raw):
    root = ET.fromstring(raw)
    for node in root.iter():
        node.tag = node.tag.split('}')[-1]
    title = root.findtext('.//analytic/title')
    container = root.findtext('.//monogr/title')
    date = root.find('.//date')
    pages = root.find('.//biblScope[@unit="page"]')
    page = None
    if pages is not None:
        page = pages.text or '-'.join(filter(None, (pages.get('from'), pages.get('to'))))
    return {
        'title': title or container,
        'venue': container if title else None,
        'authors': [node.text or '' for node in root.findall('.//author//surname')],
        'year': (date.get('when') or date.text or '')[:4] if date is not None else None,
        'volume': root.findtext('.//biblScope[@unit="volume"]'),
        'issue': root.findtext('.//biblScope[@unit="issue"]'),
        'pages': page,
        'doi': root.findtext('.//idno[@type="DOI"]'),
    }


def extract(text, engine):
    if engine not in PORTS:
        raise ValueError('Select crf or deep.')
    data = urlencode({'citations': text, 'consolidateCitations': '0'}).encode()
    url = f'http://127.0.0.1:{PORTS[engine]}/api/processCitation'
    with urlopen(url, data, timeout=60) as response:
        return parse_tei(response.read())
