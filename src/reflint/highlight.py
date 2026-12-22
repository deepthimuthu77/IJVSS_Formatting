"""Create a separate Word review copy without changing reference text."""
from .formatting.autofix import fix
from .formatting.findings import RULES, validate_reference
from .rules import title_separator
from .documents.word_notes import Notes, clean, explain, save
import re
import sys
import sqlite3
from tempfile import TemporaryDirectory
from shutil import copyfileobj
from xml.dom import minidom
from itertools import groupby
from .formatting.check import W, entries, check, Path, argparse, zipfile
from .parsing.reference_parser import parse_reference
from .verification.crossref_verify import verify as crossref_verify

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
                    if re.search(r'\b(?:proc\.?|proceedings)\b', s, re.I):
                        anchor = re.search(r'\b(?:proc\.?|proceedings)\b[^,.;]*', s, re.I)
                    elif issue.startswith('Review journal and volume'):
                        anchor = re.search(r'\b(?:vol(?:ume)?\.?\s*)?\d+(?:\(\d+\))?(?:\s*,\s*(?:no\.?\s*)?\d+)?', s, re.I)
                    elif 'title' in issue.lower():
                        year = re.search(r'\b(?:19|20)\d{2}\b', s)
                        anchor = re.search(r'(?<=\. ).+?(?=,\s+[A-Z])', s[year.end()+1:] if year else s)
                    else:
                        anchor = re.search(r'\b(?:19|20)\d{2}\b',s)
                    a,b = anchor.span() if anchor else (0,len(s.split()[0]))
                    if anchor and 'title' in issue.lower() and year:
                        a += year.end()+1; b += year.end()+1
                    merged.append((a,b,'yellow',issue))
            for finding in validate_reference(s, flags, title):
                if finding.rule_id.startswith('DOI_') or finding.rule_id in {
                        'AUTHOR_SERIAL_COMMA', 'VOLUME_ISSUE_FORMAT', 'ARTICLE_NUMBER_FORMAT'}:
                    if finding.start is None:
                        # Keep missing-DOI comments non-invasive: anchor them to the
                        # first author token without highlighting the publication year.
                        a,b = 0, min(len(s), max(1, len(s.split()[0])))
                    else:
                        a,b = finding.start,finding.end
                        # A DOI is often stored as a multi-run Word hyperlink. Paint
                        # the complete visible URL rather than only its DOI suffix.
                        if finding.rule_id == 'DOI_HTTPS':
                            base = max(0, a-20)
                            link = re.search(r'https?://[^\s]+', s[base:])
                            if link:
                                a = base + link.start()
                                b = base + link.end()
                    message = finding.message
                    if finding.suggestion:
                        message += ' Suggested format: ' + finding.suggestion
                    color = 'yellow' if finding.start is not None else None
                    merged.append((a,b,color,message))
            paint(doc,paragraphs[index],s,merged,notes)
        save(src,out,notes.parts)
    assert list(entries(out)) == [row[1:] for row in rows]
    if out.parent.parent.name == "reviews":
        print(out, len(rows),'references')


def location(path):
    root = path.absolute().parent
    if root.parent.name == 'reviews':
        root = root.parent.parent
    elif root.name in ('cleaned','needs_review'):
        root = root.parent
    elif root.name == 'originals' and root.parent.name == 'manuscripts':
        root = root.parent.parent / 'outputs'
    stem = re.sub(r'-(?:clean|pending)(?:-\d+)?$', '', path.stem)
    return root, stem


def current(review):
    root, stem = location(review)
    candidates = [review]
    for directory, tag in [('needs_review','pending'), ('cleaned','clean')]:
        folder = root / directory
        if folder.exists():
            pattern = re.compile(re.escape(stem)+'-'+tag+r'(?:-\d+)?\.docx')
            candidates.extend(p for p in folder.iterdir() if pattern.fullmatch(p.name))
    return max(candidates,key=lambda p:p.stat().st_mtime_ns)


def validate(path, title, draft=None, crossref=False):
    root, stem = location(path)
    original = root / (re.sub(r'-review(?:-\d+)?$', '', stem)+'.docx')
    rows = list(entries(draft or path))
    if not rows:
        raise ValueError('No references found')
    errors = warnings = 0
    connection = sqlite3.connect(Path('data/crossref_cache.sqlite3')) if crossref else None
    count_issue = None
    if original.is_file() and original != path.absolute():
        expected = len(list(entries(original)))
        if expected != len(rows):
            count_issue = f'Reference count changed from {expected} to {len(rows)}'
            print(count_issue)
            errors += 1
    for number,(s,flags) in enumerate(rows,1):
        for finding in validate_reference(s,flags,title):
            msg = finding.message
            warning = finding.severity == 'warning'
            errors += int(not warning)
            warnings += int(warning)
            print(f'  [{number}] {"Warning" if warning else "Error"} — {msg}')
        if connection:
            result = crossref_verify(parse_reference(s, flags), connection)
            if result['status'] != 'verified':
                warnings += 1
                reason = '; '.join(result.get('reasons', [])) or 'Crossref verification required'
                print(f'  [{number}] Warning — Crossref: {reason}')
    if connection:
        connection.close()
    status = 'NEEDS REVIEW' if errors else 'WARNINGS ONLY' if warnings else 'PASSED'
    print(f'{path.name} — {status} ({len(rows)} references, {errors} errors, {warnings} warnings)')
    return errors, count_issue


def available(folder,stem):
    folder.mkdir(parents=True,exist_ok=True)
    path = folder / (stem+'.docx')
    n = 1
    while path.exists():
        n += 1
        path = folder / f'{stem}-{n}.docx'
    return path


def process(path,title,autofix=False,crossref=False):
    root,stem = location(path)
    with TemporaryDirectory() as tmp:
        draft = Path(tmp)/'draft.docx'
        clean(path,draft)
        if list(entries(draft)) != list(entries(path)):
            raise ValueError('Cleanup changed reference text or italics')
        if autofix:
            fixed = Path(tmp)/'fixed.docx'
            fix(draft,fixed,title)
            draft = fixed
        errors, count_issue = validate(path,title,draft,crossref)
        pending = errors or (autofix and any(check(s,f,title) for s,f in entries(draft)))
        if pending:
            result = Path(tmp)/'annotated.docx'
            if result == draft:
                result = Path(tmp)/'new.docx'
            annotate(draft,result,title,count_issue)
            out = available(root/'needs_review',stem+'-pending')
        else:
            result = draft
            out = available(root/'cleaned',stem+'-clean')
        with result.open('rb') as source, out.open('xb') as target:
            copyfileobj(source,target)
        print('Saved',out)
        if path.parent.name in ('cleaned','needs_review') and (path.parent != out.parent or pending):
            archive = available(path.parent/'history',path.stem)
            path.rename(archive)
        return pending


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path, nargs='?', default=Path.cwd(),
                     help='Word file or folder (default: current directory)')
    cli.add_argument('--title', choices=['either','comma','period'], default=title_separator())
    cli.add_argument('--findings-json', action='store_true', help='Print structured findings for a Word file')
    cli.add_argument('--crossref', action='store_true', help='Verify DOI and bibliographic metadata through Crossref')
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--clean', action='store_true', help='Validate and route reviews to cleaned/ or needs_review/')
    mode.add_argument('--autofix', action='store_true', help='Fix punctuation and italicise confidently identified journals')
    mode.add_argument('--verify', action='store_true', help='Read-only validation of current documents')
    args = cli.parse_args()
    if args.findings_json:
        import json
        if not args.source.is_file():
            cli.error('--findings-json requires a Word file')
        print(json.dumps([
            {'reference': number, 'text': s,
             'findings': [f.to_dict() for f in validate_reference(s, flags, args.title)]}
            for number, (s, flags) in enumerate(entries(args.source), 1)
        ], ensure_ascii=False, indent=2))
        return 0
    validating = args.clean or args.verify or args.autofix
    if args.autofix and args.source.is_dir() and args.source.name not in ('reviews','cleaned','needs_review'):
        reviews = {p.parent.name: current(p) for p in latest_reviews(args.source)}
        for source in sorted(args.source.iterdir()):
            if (source.is_file() and source.suffix.lower()=='.docx'
                    and not source.name.startswith(('~$', '.'))
                    and not re.search(r'-review(?:-\d+)?$',source.stem,re.I)):
                reviews.setdefault(source.stem,source)
        papers = list(reviews.values())
    elif validating and args.source.is_dir() and args.source.name in ('cleaned','needs_review'):
        papers = sorted(p for p in args.source.glob('*.docx') if not p.name.startswith(('~$','.')))
    elif validating and args.source.is_dir() and ((args.source/'reviews').is_dir() or args.source.name=='reviews'):
        papers = [current(p) for p in latest_reviews(args.source)]
    elif args.clean and args.source.is_dir():
        cli.error('No reviews folder found')
    elif args.source.is_dir():
        papers = sorted(p for p in args.source.iterdir()
                        if p.is_file() and p.suffix.lower() == '.docx'
                        and not p.name.startswith(('~$', '.'))
                        and not re.search(r'-review(?:-\d+)?(?:-clean(?:-\d+)?)?$', p.stem, re.I))
        if not papers:
            cli.error(f'No Word manuscripts found in {args.source}')
    else:
        papers = [args.source]

    if not papers:
        cli.error('No matching documents found')
    pending = 0
    failed = 0
    for paper in papers:
        try:
            if args.clean or args.autofix:
                if (args.autofix and paper.parent.name not in ('cleaned','needs_review')
                        and paper.parent.parent.name != 'reviews'):
                    paper = create(paper,args.title)
                pending += bool(process(paper,args.title,args.autofix,args.crossref))
            elif args.verify:
                pending += bool(validate(paper,args.title,crossref=args.crossref)[0])
            else:
                create(paper, args.title)
        except Exception as exc:
            failed += 1
            print(f'{paper}: {type(exc).__name__}: {exc}', file=sys.stderr)
    print(f'{len(papers)-failed} of {len(papers)} papers processed, {failed} failed')
    if validating:
        print(f'{pending} need review')
    return 1 if failed else 2 if args.verify and pending else 0


if __name__ == '__main__':
    sys.exit(main())
