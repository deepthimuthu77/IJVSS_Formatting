"""Conservative punctuation and journal italic changes in ordinary Word text runs."""
import re
import zipfile
from xml.dom import minidom

from .check import W, YEAR, LINK, check, entries, journal_span
from ..documents.word_notes import DOC, save

NS = W[1:-1]


def corrections(s, flags, title):
    marks = []
    check(s, flags, title, marks)
    year = YEAR.search(s)
    if not marks or not year:
        return {}
    authors = s[:year.start()].rstrip()
    # Require a plausible author prefix and a year separated from the title.
    if not re.match(r'^(?:\[\d+\]\s*|\d+[.)]\s*)?[A-ZÀ-Þ]\.', authors):
        return {}
    if not re.match(r'[.,;]?\s+\S', s[year.end():]):
        return {}
    edits = {}
    for a,b,_,msg in marks:
        char = s[a]
        if msg == 'Comma present before and in author list':
            edits[a] = ''
        elif msg == 'Expected full stop before year':
            if authors.endswith('et al.,'):
                edits[a] = ''
            elif char in ',;' and authors[-2:-1].isalpha():
                edits[a] = '.'
            elif char.isalpha():
                edits[a] = char+'.'
        elif msg == 'Expected full stop after year':
            if char in ',;':
                edits[a] = '.'
            elif char.isdigit():
                edits[a] = char+'.'
        elif msg == 'Expected final full stop':
            if not LINK.search(s) and re.search(r'\d+[-–]\d+$',s):
                edits[a] = char+'.'
        elif msg == 'Expected comma after volume or issue':
            if re.match(r'\s+(?:pp?\.|no\.|Art\.|\d+[-–]\d+)',s[b:]):
                edits[a] = char+','
        elif msg == 'Expected comma before volume':
            if flags[a] and (char.isalpha() or char=='.') and re.match(
                    r'\s+(?:vol(?:ume)?\.?\s*\d|\d+\(\d+\))',s[b:],re.I):
                edits[a] = char+','
    return edits


def italicise(doc, p, nodes, values, offset, span):
    """Preflight the whole field before splitting any runs."""
    start,end = span
    pieces = []
    for n,value in zip(nodes,values):
        lo,hi = max(0,start-offset), min(len(value),end-offset)
        offset += len(value)
        if lo >= hi:
            continue
        run = n.parentNode
        if (n.localName != 't' or run.parentNode != p or
                any(c.nodeType==1 and c!=n and c.localName!='rPr' for c in run.childNodes)):
            return False
        pieces.append((run,value,lo,hi))
    for run,value,lo,hi in pieces:
        for part,italic in [(value[:lo],False),(value[lo:hi],True),(value[hi:],False)]:
            if not part:
                continue
            clone = run.cloneNode(True)
            t = clone.getElementsByTagNameNS(NS,'t')[0]
            t.firstChild.data = part
            t.setAttribute('xml:space','preserve')
            if italic:
                props = clone.getElementsByTagNameNS(NS,'rPr')
                pr = props[0] if props else clone.insertBefore(doc.createElementNS(NS,'w:rPr'),t)
                for old in list(pr.getElementsByTagNameNS(NS,'i')):
                    pr.removeChild(old)
                before = next((c for c in pr.childNodes if c.nodeType==1 and
                               c.localName not in ('rStyle','rFonts','b','bCs')),None)
                pr.insertBefore(doc.createElementNS(NS,'w:i'),before)
            p.insertBefore(clone,run)
        p.removeChild(run)
    return True


def fix(path, out, title):
    with zipfile.ZipFile(path) as src:
        doc = minidom.parseString(src.read(DOC))
        body = doc.getElementsByTagNameNS(NS,'body')[0]
        paragraphs = [p for p in body.childNodes if p.localName=='p']
        expected = []
        total = journals = 0
        for index,s,flags in entries(path,indexed=True):
            p = paragraphs[index]
            edits = corrections(s,flags,title)
            span = journal_span(s)
            if span and all(flags[span[0]:span[1]]):
                span = None
            if (edits or span) and not any(p.getElementsByTagNameNS(NS,t) for t in
                                 ('fldChar','fldSimple','ins','del','moveTo','moveFrom')):
                nodes = [n for r in p.getElementsByTagNameNS(NS,'r') for n in r.childNodes
                         if n.namespaceURI==NS and n.localName in ('t','tab','br')]
                values = [n.firstChild.data if n.localName=='t' and n.firstChild else
                          ('' if n.localName=='t' else ' ') for n in nodes]
                raw = ''.join(values)
                if raw.strip()!=s:
                    raise ValueError('Cannot locate reference text safely')
                offset = len(raw.lstrip())-len(raw)
                for n,value in zip(nodes,values):
                    if n.localName=='t' and n.parentNode.parentNode==p:
                        new = ''.join(edits.get(offset+i,c) for i,c in enumerate(value))
                        if new!=value:
                            n.firstChild.data = new
                            n.setAttribute('xml:space','preserve')
                            for i in range(len(value)):
                                a = offset+i
                                if a in edits:
                                    total += 1
                    else:
                        for i in range(len(value)):
                            edits.pop(offset+i,None)
                    offset += len(value)
                if span:
                    start,end = span
                    shift = sum(len(v)-1 for k,v in edits.items() if k<start)
                    updated = [n.firstChild.data if n.localName=='t' and n.firstChild else
                               ('' if n.localName=='t' else ' ') for n in nodes]
                    if italicise(doc,p,nodes,updated,len(raw.lstrip())-len(raw),
                                 (start+shift,end+shift)):
                        flags[start:end] = [True]*(end-start)
                        journals += 1
                for a,new in sorted(edits.items(),reverse=True):
                    s = s[:a]+new+s[a+1:]
                    flags[a:a+1] = [flags[a]]*len(new)
            expected.append((s,flags))
        save(src,out,{DOC:doc})
    if list(entries(out)) != expected:
        raise ValueError('Unexpected text or formatting change after autofix')
    print(f'{total} punctuation corrections applied, {journals} journal names italicised')
