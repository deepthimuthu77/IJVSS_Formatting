"""Read-only IJVSS journal reference checker for DOCX."""
import argparse
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from ..parsing.doi import find_doi

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
YEAR = re.compile(r'\b(?:19|20)\d{2}\b')
LINK = re.compile(r'https?://|\bdoi\s*:|\b10\.\d{4,9}/', re.I)
CONFERENCE = re.compile(
    r'(?:^|(?<=[,.;])\s+)(?P<venue>Proc\.(?!\s+IMechE\b)|Proceedings\b'
    r'|(?:\d+(?:st|nd|rd|th)\s+)?Int\.\s+Conf\.|AIAA\s+Paper\b)', re.I)
VOLUME = re.compile(r'\b(?:vol(?:ume)?\.?|vl)\s*[-–]?\s*(?=\d)|\b(?=\d+,\s*$)|\b(?=\d+\s*(?:\(\d+\)|[, ]+\s*\d+[-–]))', re.I)
END = re.compile(r'(?:appendi[xc]|acknowledg|author biographies|ijvss authors|ijvss authors checklist|points to check before submission|s\.\s*no\.?|supplement|declarations|funding|conflict of interest)', re.I)


def read_paragraph(p):
    text = ''
    flags = []
    for run in p.iter(W+'r'):
        value = ''.join(n.text or '' if n.tag == W+'t' else ' '
                        for n in run if n.tag in (W+'t', W+'tab', W+'br'))
        italic = run.find('./{*}rPr/{*}i')
        active = italic is not None and italic.get(W+'val', '1') not in ('false','off','0')
        flags.extend([active] * len(value))
        text += value
    start = len(text) - len(text.lstrip())
    return text.strip(), flags[start:start+len(text.strip())]


def entries(path, indexed=False):
    with zipfile.ZipFile(path) as doc:
        body = ET.fromstring(doc.read('word/document.xml')).find(W+'body')
    found = False
    for index,p in enumerate(body.findall(W+'p')):
        s, flags = read_paragraph(p)
        if not found:
            found = bool(re.fullmatch(r'(?:\d+[.)]?\s*)?references\s*[:.]?', s, re.I))
        elif s:
            style = p.find('./{*}pPr/{*}pStyle')
            if END.match(s) or (style is not None and style.get(W+'val','').lower().startswith('heading')):
                break
            yield (index,s,flags) if indexed else (s,flags)
    if not found:
        raise ValueError('No standalone References heading found')


# Match complete fields only, never a journal name inside the article title.
JOURNALS = {
    'IEEE Access', 'Chemical Engineering Journal', 'Materials & Design',
    'International Journal of Vehicle Structures and Systems',
    'Int. J. Vehicle Structures & Systems', 'Journal of Materials Science',
    'Materials Today Sustainability', 'Nano-Micro Letters', 'Nano Today',
    'Composites Part B: Engineering', 'Composites Part C: Open Access',
    'Progress in Materials Science', 'Progress in Energy and Combustion Science',
    'Materials Science and Engineering: R: Reports',
}

# Common abbreviated container names found in the IJVSS manuscripts. These are
# boundary aliases; the citation text is preserved and not silently expanded.
JOURNALS.update({
    'Chemical Engg. J.', 'Chemical Engg. Journal', 'Composites Part B: Engg.',
    'Materials Science and Engg.: R: Reports', 'J Materials Science',
    'ENGG. Mech. Engg.', 'Discover Mech. Engg.',
    'J. Materials Science: Materials in Energy', 'J. Vinyl and Additive Technology',
    'Int. J. Interact. Des. & Manuf.', 'Struct. Infrastruct. Engg.',
    'J Composite Materials', 'Indian J. Sci. &Tech.',
    'Int. Res. J. Multidiscip. Scope', 'Acta Mech. Sin.', 'JOM',
    'Microsystem Technologies', 'Biomedical Materials & Devices',
    'Nano-Micro Lett.', 'Nano Res.', 'SN Appl. Sci.', 'Crit. Rev. Biotechnol.',
    'J. Drug Target.', 'Micromachines', 'Polym. Compos.', 'J. Bio Tribo-Corros.',
    'Appl. Spectrosc. Rev.', 'Polym. Bull.', 'Innov. Infrastruct. Solut.',
    'Discover Nano', 'Adv. Compos. Mater.', 'Sci. China Technol. Sci.',
    'J. Thermal Sci. & Engg. Apps.', 'Int. J. Vehicle Structures & Systems'
})
JOURNALS.update({
    'Composites Part C: Open Access', 'Materials Today Sustainability',
    'Progress in Energy and Combustion Science', 'Progress in Materials Science',
    'Nano-Micro Letters', 'Materials & Design', 'Aerospace Sci. & Tech.', 'Sensors',
})

JOURNAL_TERM_ABBREVIATIONS = {
    'journal': 'J.', 'applications': 'Apps.', 'engineering': 'Engg.',
    'mechanical': 'Mech.', 'science': 'Sci.', 'sciences': 'Sci.',
    'technology': 'Technol.', 'international': 'Int.', 'advanced': 'Adv.',
    'materials': 'Mater.', 'composites': 'Compos.', 'manufacturing': 'Manuf.',
    'structural': 'Struct.', 'infrastructure': 'Infrastruct.', 'research': 'Res.',
    'electronics': 'Electron.', 'electrical': 'Electr.', 'computational': 'Comput.',
    'instrumentation': 'Instrum.', 'transportation': 'Transp.', 'aerospace': 'Aerosp.',
    'biotechnology': 'Biotechnol.', 'spectroscopy': 'Spectrosc.',
    'transactions': 'Trans.', 'proceedings': 'Proc.', 'review': 'Rev.',
    'reviews': 'Rev.', 'letters': 'Lett.', 'polymer': 'Polym.', 'polymers': 'Polym.',
    'chemistry': 'Chem.', 'chemical': 'Chem.', 'physics': 'Phys.', 'dynamics': 'Dyn.',
    'automation': 'Autom.', 'robotics': 'Robot.', 'control': 'Contr.', 'systems': 'Syst.',
    'communications': 'Commun.', 'reliability': 'Reliab.', 'environmental': 'Environ.',
    'sustainable': 'Sustain.', 'metallurgy': 'Metall.',
}

JOURNAL_ABBREVIATIONS = {
    'Chemical Engineering Journal': 'Chemical Engg. J.',
    'Journal of Materials Science': 'J. Materials Science',
    'International Journal of Vehicle Structures and Systems': 'Int. J. Vehicle Structures & Systems',
    'Nano-Micro Letters': 'Nano-Micro Lett.',
    'Materials Science and Engineering: R: Reports': 'Materials Science and Engg.: R: Reports',
    'Composites Part B: Engineering': 'Composites Part B: Engg.',
    'Journal of Vinyl and Additive Technology': 'J. Vinyl and Additive Technology',
    'Structural and Infrastructure Engineering': 'Struct. Infrastruct. Engg.',
    'Structure and Infrastructure Engineering': 'Struct. Infrastruct. Engg.',
    'International Journal on Interactive Design and Manufacturing (IJIDeM)': 'Int. J. Interact. Des. & Manuf.',
    'Journal of Composite Materials': 'J. Composite Materials',
    'Applied Spectroscopy Reviews': 'Appl. Spectrosc. Rev.',
    'Polymer Bulletin': 'Polym. Bull.',
    'Polymer Composites': 'Polym. Compos.',
    'Critical Reviews in Biotechnology': 'Crit. Rev. Biotechnol.',
    'Journal of Drug Targeting': 'J. Drug Target.',
    'Micromachines': 'Micromachines',
}
JOURNALS.update(JOURNAL_ABBREVIATIONS.values())


def journal_span(s):
    core = LINK.split(s, maxsplit=1)[0].rstrip().removesuffix(',').rstrip()
    year = YEAR.search(core)
    if not year or not core[:year.start()].strip() or re.search(
            r'\b(?:thesis|proceedings|conference|springer|chapter)\b|\beds?\.|[.,]\s+in\s+',core,re.I):
        return None
    vol = VOLUME.search(core,year.end())
    if not vol or not re.match(r'\d+(?:\(\d+\))?,\s*(?:(?:no\.\s*\d+,\s*)?(?:pp?\.\s*)?\d+\s*[-–]\s*\d+|Art\.\s*no\.\s*\d+|\d+[.,]?\s*$)',core[vol.end():],re.I):
        return None
    prefix = core[:vol.start()].rstrip()
    if not prefix.endswith(','):
        return None
    end = len(prefix[:-1].rstrip())
    matches = []
    for sep in re.finditer(r'[.,]\s+',core[year.end()+1:end]):
        start = year.end()+1+sep.end()
        name = core[start:end]
        if not core[year.end()+1:start-1].strip(' .,'):
            continue
        if ' '.join(name.split()) in JOURNALS or re.fullmatch(
                r'(?:International )?Journal of [A-Z][\w-]*(?: (?:[A-Z][\w-]*|of|and|the|&)){0,8}',name):
            matches.append((start,end))
    return matches[0] if len(matches)==1 else None


def check(s, flags, separator='either', marks=None):
    def mark(a,b,msg,color='yellow'):
        if b > a >= 0 and marks is not None:
            marks.append((a,b,color,msg))
        if msg not in issues:
            issues.append(msg)
    def point(end,msg):
        mark(end-1,end,msg)

    link = LINK.search(s)
    doi = find_doi(s)
    link_start = min(link.start() if link else len(s), doi.start if doi else len(s))
    core = s[:link_start].rstrip()
    year = YEAR.search(core)
    conference = year and CONFERENCE.search(core[year.end():])
    issues = []
    # A chapter citation such as "Title. in Handbook of ..." is a book
    # reference, not an unknown journal citation.
    if year and re.search(r'\b(?:in\s+(?:the\s+)?(?:handbook|book)\b|handbook\s+of\b)', core, re.I):
        if link_start < len(s) and not core.endswith(('.', ',')):
            point(len(core), 'Review missing separator before link')
        return issues
    if not year or (not conference and ('springer' in core.lower() or re.search(
            r'\b(?:thesis|proceedings)\b|\beds?\.|[.,]\s+in\s+[A-Z]', core, re.I))):
        return ['Review source type or year']
    if not core[:year.start()].rstrip().endswith('.'):
        point(len(core[:year.start()].rstrip()),'Expected full stop before year')
    if core[year.end():year.end()+1] != '.':
        point(year.end()+int(core[year.end():year.end()+1] in (',',';',':')),'Expected full stop after year')
    if link_start == len(s) and not core.endswith('.'):
        point(len(core),'Expected final full stop')
    if link_start < len(s) and not core.endswith(('.',',')):
        point(len(core),'Review missing separator before link')
    if conference:
        return issues
    vol = VOLUME.search(core, year.end())
    if not vol:
        return issues + ['Review journal and volume manually']
    prefix = core[:vol.start()].rstrip()
    if not prefix.endswith(','):
        point(len(prefix),'Expected comma before volume')
    end = len(prefix.rstrip(', '))
    start = end
    while start > year.end() and flags[start-1]:
        start -= 1
    # Prefer a formatted span, then try a title boundary for unformatted journals.
    confident = journal_span(s)
    if confident:
        start,end = confident
    elif start < end and not prefix[:start].rstrip().endswith(('.', ',')):
        issues.append('Review title separator or partial journal italics')
    if start == end or not core[year.end():start].strip(' .,'):
        bounds = list(re.finditer(r'(?<!\b[A-Z])[.,]\s+(?=[A-Z])', core[year.end()+1:end]))
        if not bounds:
            return issues + ['Review title boundary and journal italics']
        start = year.end()+1+bounds[-1].end()
    journal = core[start:end].strip()
    if not journal:
        return issues + ['Review missing journal']
    title = core[year.end()+1:start].rstrip()
    if not title.endswith(('.',',')):
        point(year.end()+1+len(title),'Review missing punctuation after title')
    elif separator != 'either' and not title.endswith({'comma':',','period':'.'}[separator]):
        point(year.end()+1+len(title),'Expected '+separator+' after title')
    for lo,hi,want,msg in [(year.end()+1,start,False,'Review italics in article title'),
                           (start,end,True,'Check journal italics')]:
        for match in re.finditer(r'[^\W_]+',core[lo:hi]):
            for i in range(lo+match.start(),lo+match.end()):
                if flags[i] != want:
                    if marks and marks[-1][1]==i and marks[-1][3]==msg:
                        marks[-1]=(marks[-1][0],i+1,'cyan',msg)
                    else:
                        mark(i,i+1,msg,'cyan')
    tail = core[vol.end():].rstrip('., ')
    if re.match(r'\d+(?:\(\d+\))?[. ]+\s*(?:pp?\.|art\.|no\.|\d+[-–])',tail,re.I):
        point(vol.end()+re.match(r'\d+(?:\(\d+\))?',tail).end(),'Expected comma after volume or issue')
    return [f'{msg} [{journal}]' for msg in issues]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--title', choices=['either','comma','period'], default='either')
    args = parser.parse_args()
    try:
        rows = list(entries(args.file))
        if not rows:
            raise ValueError('No reference paragraphs found')
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        sys.exit(str(exc))
    flagged = 0
    for i,(s, flags) in enumerate(rows,1):
        issues = check(s, flags, args.title)
        if issues:
            flagged += 1
            print(f'[{i}] {s[:55]}…')
            for msg in issues:
                print('  -',msg)
    print(f'{len(rows)} entries scanned, {flagged} flagged for review (title rule: {args.title})')


if __name__ == '__main__':
    main()
