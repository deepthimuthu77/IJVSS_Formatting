"""Guide a first scan or produce a read-only reference report."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import addin_api
from .documents.document import MAX_FILE, process
from .pipeline import review
from .startup import platform_name


DEMO = [
    'A. Rao. 2024, Road safety, IEEE Access, 12, 10-20.',
    'B. Ali. 2022. Wheel dynamics, Vehicle Studies, 7, 25-31. https://doi.org/10.5555/demo',
    'C. Lee (2023) Steering systems.',
]


def start():
    system = platform_name()
    print(f'Welcome to RefLint for {system} | IJVSS reference review')
    print('Use a path like ' + {'Windows': r'C:\Users\Ada\Documents\paper.docx',
          'macOS': '/Users/ada/Documents/paper.docx'}.get(system, '/home/ada/paper.docx'))
    print('1  Try three examples offline\n2  Check a TXT or DOCX offline\n3  Open the web workspace')
    print('Press Ctrl+C to exit. Scans never rewrite your file.')
    while True:
        choice = input('Choose 1, 2 or 3 [1] > ').strip()
        if choice in ('', '1'):
            return ['demo']
        if choice == '3':
            return ['web']
        if choice == '2':
            path = input('File path > ').strip().strip('"')
            print('Local works immediately. CRF and deep need a running GROBID service.')
            engine = input('Engine (local, crf, deep) [local] > ').strip().lower()
            return ['check', '--engine', engine or 'local', '--', path]


def references(path):
    if path is None:
        return [{'text': text} for text in DEMO]
    suffix = path.suffix.lower()
    if suffix not in ('.txt', '.docx'):
        raise ValueError('Choose a UTF-8 .txt or a .docx file.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError('Choose a file up to 20 MiB.')
    if suffix == '.docx':
        return process(raw, addin_api.scan)['references']
    lines = [line.strip() for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
    if lines and lines[0].casefold().rstrip(':.') == 'references':
        lines.pop(0)
    return [{'text': line} for line in lines]


def check(args):
    refs = references(args.file)
    if not refs or len(refs) > 1000 or any(len(r['text']) > 10000 for r in refs):
        raise ValueError('Supply 1 to 1000 references, each up to 10000 characters.')
    cache = Path(os.environ.get('REFLINT_DOI_CACHE', addin_api.DEFAULT_DOI_CACHE))
    rows = review([r['text'] for r in refs], args.engine, cache, args.online, args.search_titles,
                  italics=[r.get('italics') for r in refs], links=[r.get('links') for r in refs],
                  doi_titles=addin_api.load_doi_titles(cache) if args.file else {})
    results = []
    for index, (ref, row) in enumerate(zip(refs, rows), 1):
        box = row['glassbox']
        protected = bool(ref.get('protected') or ref.get('barriers'))
        route = 'editorial' if protected else box['review_route']
        results.append(dict(number=index, route=route, protected=protected,
                            text=ref['text'], extraction=row))
    editorial = sum(r['route'] == 'editorial' for r in results)
    verify = sum(r['route'] == 'verify-only' for r in results)
    if args.json:
        print(json.dumps(dict(engine=args.engine, online=args.online, search_titles=args.search_titles,
                              editorial=editorial, verify_only=verify, references=results)))
        return
    print(f'RefLint | {args.engine} | {"Crossref enabled" if args.online else "offline"} | read-only')
    for item in results:
        row = item['extraction']
        box = row['glassbox']
        label = {'editorial': 'Editorial', 'verify-only': 'Verify only', None: 'No mandatory review'}
        print(f"\n{item['number']}. {label[item['route']]}")
        if item['protected']:
            print('   Inspect protected ranges in Word.')
        for reason in box['editorial_reasons'] + box['verification_uncertainty']:
            print('   ' + reason)
        if row['plan']['changes']:
            print(f"   Proposed changes: {row['plan']['changes']}")
        if args.file is None:
            print('   Original  ' + item['text'])
            if row['plan']['text'] != item['text']:
                print('   Preview   ' + row['plan']['text'])
    print(f'\n{len(refs)} references | Editorial {editorial} | Verify only {verify}')
    print('Decide corrections first, then check missing evidence. Both queues remain pending.')
    print('Next, run python -m reflint web to compare and approve edits.')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m reflint', description=__doc__)
    commands = parser.add_subparsers(dest='command')
    commands.add_parser('demo', help='try three synthetic references offline')
    commands.add_parser('guide', help='open the guided terminal menu')
    web = commands.add_parser('web', help='serve the local browser workspace')
    web.add_argument('--port', type=int, help='local port (tries 8767 by default, 0 for a free port)')
    web.add_argument('--no-browser', action='store_true', help='print the address without opening a tab')
    web.add_argument('--no-ml', action='store_true', help='skip the optional type classifier')
    scan = commands.add_parser('check', help='review a file without writing changes')
    scan.add_argument('file', type=Path, help='TXT with one reference per line or DOCX with References')
    scan.add_argument('--engine', choices=('local', 'crf', 'deep'), default='local')
    scan.add_argument('--online', action='store_true', help='send printed DOIs to Crossref')
    scan.add_argument('--search-titles', action='store_true', help='also send eligible titles to Crossref')
    scan.add_argument('--json', action='store_true', help='print the full report including reference text')
    parser.set_defaults(file=None, engine='local', online=False, search_titles=False, json=False)
    try:
        if argv is None:
            argv = sys.argv[1:]
        if not argv:
            if not sys.stdin.isatty():
                parser.print_help()
                return 0
            argv = ['web']
        if list(argv) == ['guide']:
            argv = start()
        args = parser.parse_args(argv)
        if args.command == 'web':
            print(f'RefLint for {platform_name()} | Keep this window open. Press Ctrl+C to stop.', flush=True)
            options = ['--web', '--port', str(8767 if args.port is None else args.port)]
            if args.no_ml:
                options.append('--no-ml')
            addin_api.main(options, launch=not args.no_browser, fallback_port=args.port is None)
        else:
            if args.search_titles and not args.online:
                parser.error('--search-titles also requires --online')
            check(args)
    except (KeyboardInterrupt, EOFError):
        return 130
    except UnicodeDecodeError:
        parser.error('Save the text file as UTF-8 and try again.')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == '__main__':
    sys.exit(main())
