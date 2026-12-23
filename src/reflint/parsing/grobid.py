"""Local GROBID citation extraction. Metadata consolidation belongs to RefLint."""
import xml.etree.ElementTree as ET
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlencode
from urllib.request import urlopen

PORTS = {'crf': 18070, 'deep': 18071}


def available(engine):
    """Probe only a configured loopback service, without sending a citation."""
    if not isinstance(engine, str) or engine not in PORTS:
        raise ValueError('Choose crf or deep.')
    client = HTTPConnection('127.0.0.1', PORTS[engine], timeout=2)
    try:
        client.request('GET', '/api/isalive')
        with client.getresponse() as response:
            return response.status == 200 and response.read(32).strip() == b'true'
    except (OSError, HTTPException):
        return False
    finally:
        client.close()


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
