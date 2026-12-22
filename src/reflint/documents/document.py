"""Read and export an in-memory copy of an ordinary Word document."""
from copy import deepcopy
from io import BytesIO
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED
from zlib import error as CompressionError

from lxml import etree as xml

from ..formatting.check import W, read_paragraph
from ..pipeline import review
from .word_notes import DOC

MAX_FILE = 20 * 1024 * 1024
MAX_EXPANDED = 80 * 1024 * 1024
SPACE = '{http://www.w3.org/XML/1998/namespace}space'
PROTECTED = 'Contains links, fields, annotations or complex formatting. Edit this reference in Word.'


def ordinary(p):
    for child in p:
        if child.tag == W + 'pPr':
            continue
        if (child.tag != W + 'r' or any(n.tag not in (W+'rPr', W+'t') for n in child)
                or len(child.findall(W+'t')) != 1):
            return False
    return not any(p.iter(W+'rPrChange', W+'pPrChange', W+'vanish', W+'webHidden'))


def piece(run, text, italic=None):
    clone = deepcopy(run)
    node = clone.find(W+'t')
    node.text = text
    node.set(SPACE, 'preserve')
    if italic is not None:
        props = clone.find(W+'rPr')
        if props is None:
            props = xml.Element(W+'rPr')
            clone.insert(0, props)
        flag = props.find(W+'i')
        if flag is None:
            flag = xml.Element(W+'i')
            index = next((i for i, n in enumerate(props)
                          if n.tag not in (W+'rStyle', W+'rFonts', W+'b', W+'bCs')), len(props))
            props.insert(index, flag)
        flag.set(W+'val', '1' if italic else '0')
    return clone


def apply_changes(p, changes):
    """Offsets refer to stripped text. Work backwards so earlier offsets stay valid."""
    text, flags = read_paragraph(p)
    if not ordinary(p):
        raise ValueError(PROTECTED)
    raw = ''.join(n.text or '' for n in p.iter(W+'t'))
    leading = len(raw) - len(raw.lstrip())
    limit = len(text)
    for change in sorted(changes, key=lambda item: item['start'], reverse=True):
        lo, hi = change['start'], change['end']
        if not 0 <= lo < hi <= limit:
            raise ValueError('Changes overlap or fall outside the reference. Scan again.')
        limit = lo
        italic = change.get('italic')
        if italic is None:
            if hi != lo + 1:
                raise ValueError('Expected a single punctuation change.')
            replacement = change['replacement']
            text = text[:lo] + replacement + text[hi:]
            flags[lo:hi] = [flags[lo]] * len(replacement)
        else:
            flags[lo:hi] = [italic] * (hi-lo)
        offset = -leading
        for run in p.findall(W+'r'):
            value = run.findtext(W+'t') or ''
            a, b = max(0, lo-offset), min(len(value), hi-offset)
            offset += len(value)
            if a >= b:
                continue
            if italic is None:
                run.find(W+'t').text = value[:a] + replacement + value[b:]
                run.find(W+'t').set(SPACE, 'preserve')
            else:
                for part, style in ((value[:a], None), (value[a:b], italic), (value[b:], None)):
                    if part:
                        run.addprevious(piece(run, part, style))
                p.remove(run)
    if read_paragraph(p) != (text, flags):
        raise ValueError('The edited text or formatting could not be verified. No copy created.')


def process(raw, scan, selections=None):
    """Recompute eligible actions locally on export. Never accept replacement text from a client."""
    if not raw or len(raw) > MAX_FILE:
        raise ValueError('Choose a non-empty .docx file up to 20 MB.')
    try:
        with ZipFile(BytesIO(raw)) as src:
            names = src.namelist()
            if (len(names) > 3000 or len(set(names)) != len(names)
                    or DOC not in names or '[Content_Types].xml' not in names
                    or any('vbaproject' in n.lower() or '_xmlsignatures/' in n for n in names)
                    or any(i.flag_bits & 1 or i.compress_type not in (0, 8) for i in src.infolist())
                    or sum(i.file_size for i in src.infolist()) > MAX_EXPANDED
                    or src.getinfo(DOC).file_size > 12*1024*1024):
                raise ValueError('Choose a standard, unsigned .docx file without macros or encryption.')
            doc = xml.fromstring(src.read(DOC), xml.XMLParser(resolve_entities=False,
                                                             load_dtd=False, no_network=True))
            if doc.getroottree().docinfo.doctype or doc.find(W+'body') is None:
                raise ValueError('Unsupported Word document structure.')
            paragraphs = doc.find(W+'body').findall(W+'p')
            inputs = [dict(zip(('text', 'italics'), read_paragraph(p))) for p in paragraphs]
            report = scan(inputs)
            refs = report['references']
            if selections is None:
                for ref in refs:
                    idx = ref['paragraph_index']
                    ref['italics'] = inputs[idx]['italics']
                    if not ordinary(paragraphs[idx]):
                        ref['protected'] = PROTECTED
                return report
            if not isinstance(selections, list) or len(selections) > len(refs):
                raise ValueError('Invalid selection. Scan again.')
            if not selections:
                return raw
            pending = {ref['paragraph_index']: ref for ref in refs}
            for choice in selections:
                idx = choice['index']
                ref = pending.pop(idx, None)
                if not ref or ref['text'] != choice['text']:
                    raise ValueError('This document has changed. Scan it again.')
                row, = review([ref['text']], 'local', None, italics=[inputs[idx]['italics']])
                allowed = {(op['rule'], op['start'], op['end']): op['change']
                           for op in row['glassbox']['operations'] if 'change' in op}
                changes = []
                for item in choice['items']:
                    change = allowed.get((item['rule'], item['start'], item['end']))
                    if not change:
                        raise ValueError(f"Reference {ref['reference_number']} requires manual editing in Word.")
                    changes.append(change)
                apply_changes(paragraphs[idx], changes)
            out = BytesIO()
            with ZipFile(out, 'w', ZIP_DEFLATED) as dst:
                for name in names:
                    dst.writestr(name, xml.tostring(doc, encoding='UTF-8', xml_declaration=True)
                                 if name == DOC else src.read(name))
            return out.getvalue()
    except (BadZipFile, xml.XMLSyntaxError, CompressionError, RuntimeError, KeyError, EOFError, OSError) as exc:
        raise ValueError('Cannot read this file. Choose a valid, unencrypted .docx document.') from exc
