"""Create a separate Word review copy without changing reference text."""
from word_notes import Notes, clean, explain, save
import re
import sys
from tempfile import TemporaryDirectory
from shutil import copyfileobj
from xml.dom import minidom
from itertools import groupby
from check import W, entries, check, Path, argparse, zipfile

NS = W[1:-1]


def paint(doc, p, s, marks, notes):
    nodes = [n for r in p.getElementsByTagNameNS(NS,'r') for n in r.childNodes
             if n.namespaceURI == NS and n.localName in ('t','tab','br')]
    values = [''.join(c.data for c in n.childNodes) if n.localName=='t' else ' ' for n in nodes]
    raw = ''.join(values)
    assert raw.strip() == s
    colors = [()] * len(raw)
    spans = {}
    offset = len(raw)-len(raw.lstrip())
    for j,(a,b,color,msg) in enumerate(marks):
        assert 0 <= a < b <= len(s)
        for k in range(offset+a,offset+b):
            colors[k] += (j,)
    pos = 0
    for node,value in zip(nodes,values):
        section = colors[pos:pos+len(value)]
        pos += len(value)
        if not any(section):
            continue
        run = node.parentNode
        if node.localName != 't' or any(c.localName!='rPr' and c!=node for c in run.childNodes if c.nodeType==1):
            raise ValueError('Complex Word run at '+s[:40])
        for keys, group in groupby(zip(section,value),key=lambda pair:pair[0]):
            clone = run.cloneNode(True)
            t = clone.getElementsByTagNameNS(NS,'t')[0]
            t.firstChild.data = ''.join(char for _,char in group)
            t.setAttribute('xml:space','preserve')
            for key in keys:
                spans.setdefault(key, [clone,clone])[1] = clone
            color = next((marks[k][2] for k in keys if marks[k][2]),None)
            if color:
                props = clone.getElementsByTagNameNS(NS,'rPr')
                if props:
                    pr = props[0]
                else:
                    pr = doc.createElementNS(NS,'w:rPr')
                    clone.insertBefore(pr,t)
                for old in list(pr.getElementsByTagNameNS(NS,'highlight')):
                    pr.removeChild(old)
                h = doc.createElementNS(NS,'w:highlight')
                h.setAttributeNS(NS,'w:val',color)
                after = 'u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath rPrChange'.split()
                pr.insertBefore(h,next((c for c in pr.childNodes if c.localName in after),None))
            run.parentNode.insertBefore(clone,run)
        run.parentNode.removeChild(run)
    for j,(a,b,color,msg) in enumerate(marks):
        notes.attach(*spans[j],explain(msg,s,a,b))


def review_versions(folder):
    pattern = re.compile(re.escape(folder.name) + r'-review(?:-(\d+))?\.docx', re.I)
    versions = {}
    for path in folder.iterdir():
        match = pattern.fullmatch(path.name)
        if match and path.is_file():
            versions[int(match[1] or 1)] = path
    return versions


def latest_reviews(source):
    root = source / 'reviews'
    if not root.is_dir():
        root = source
    for folder in sorted(root.iterdir()):
        if folder.is_dir():
            versions = review_versions(folder)
            if versions:
                yield versions[max(versions)]


def create(path, title='either'):
    folder = path.parent / 'reviews' / path.stem
    folder.mkdir(parents=True, exist_ok=True)
    version = max(review_versions(folder), default=0) + 1
    suffix = '' if version == 1 else f'-{version}'
    out = folder / f'{path.stem}-review{suffix}.docx'
    annotate(path, out, title)
    return out


def annotate(path, out, title, count_issue=None):
    rows = list(entries(path, indexed=True))
    if not rows:
        raise ValueError('No references')
    with zipfile.ZipFile(path) as src:
        doc = minidom.parseString(src.read('word/document.xml'))
        notes = Notes(src,doc)
        body = doc.getElementsByTagNameNS(NS,'body')[0]
        paragraphs = [p for p in body.childNodes if p.localName=='p']
        for index,s,flags in rows:
            marks = []
            issues = check(s,flags,title,marks)
            if count_issue and index == rows[0][0]:
                issues.append(count_issue)
            merged = []
            for a,b,color,msg in marks:
                if (merged and color=='cyan' and merged[-1][3]==msg
                        and not s[merged[-1][1]:a].strip(' -')):
                    a = merged.pop()[0]
                merged.append((a,b,color,msg))
            for issue in issues:
                if not any(issue.startswith(m[3]) for m in marks):
                    anchor = re.search(r'\b(?:19|20)\d{2}\b',s)
                    a,b = anchor.span() if anchor else (0,len(s.split()[0]))
                    merged.append((a,b,'yellow',issue))
            paint(doc,paragraphs[index],s,merged,notes)
        save(src,out,notes.parts)
    assert list(entries(out)) == [row[1:] for row in rows]
    if out.parent.parent.name == "reviews":
        print(out, len(rows),'references')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path,nargs='?',default=Path.cwd())
    args = cli.parse_args()
    papers = args.source.glob('*.docx') if args.source.is_dir() else [args.source]
    for p in papers:
        if not p.name.startswith('~$'):
            create(p)


if __name__ == '__main__':
    main()
