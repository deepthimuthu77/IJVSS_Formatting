"""Native Word review annotations."""
from xml.dom import minidom
from pathlib import Path
import zipfile
from ..formatting.check import W

NS = W[1:-1]
AUTHOR = 'IJVSS Checker'
DOC = 'word/document.xml'
COMMENTS = 'word/comments.xml'
RELS = 'word/_rels/document.xml.rels'
TYPES = '[Content_Types].xml'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments'


def explain(msg, text, start, end):
    if msg.startswith(('DOI must use', 'No DOI found')):
        return msg
    if msg.startswith('Reference count'):
        return msg + '. Check for omitted or extra references against the manuscript.'
    if msg.startswith('Review missing journal'):
        return 'Check this reference against the source and supply the journal name if missing.'
    if msg == 'Check journal italics':
        return 'This text may be part of the journal name. Confirm the full name and italicise only the journal, leaving the article title and volume upright.'
    if msg == 'Review italics in article title':
        return 'The article title contains italics. Remove them unless the term requires special formatting.'
    if msg == 'Review missing separator before link':
        return 'The link follows the citation without a separator. Insert a comma or full stop after the marked character, following the journal style.'
    if msg == 'Review missing punctuation after title':
        return 'The title runs into the journal name. Insert a comma or full stop after the marked character.'
    char = text[start:end]
    if msg.endswith('before year') and text[:end].endswith('.,'):
        return 'There is already a full stop before the year. Delete only the extra comma if using the full-stop style.'
    if msg.startswith('Expected'):
        symbol = ',' if 'comma' in msg else '.'
        if char in ',;:' or (char == '.' and msg.endswith('after title')):
            return f'{msg}. Replace “{char}” with “{symbol}”.'
        return f'{msg}. Insert “{symbol}” immediately after the marked character.'
    if 'source type' in msg:
        return 'The highlight identifies the entry. Confirm the source type and year, then check the title formatting against the relevant reference style.'
    return 'The highlight identifies the entry. Confirm where the journal name starts and ends, italicise it and check the comma before the volume.'


def element(doc, tag, **attrs):
    n = doc.createElementNS(NS,'w:'+tag)
    for k,v in attrs.items():
        n.setAttributeNS(NS,'w:'+k,str(v))
    return n


def add_part(root, tag, **attrs):
    prefix = root.prefix+':' if root.prefix else ''
    item = root.ownerDocument.createElementNS(root.namespaceURI,prefix+tag)
    for k,v in attrs.items():
        item.setAttribute(k,v)
    root.appendChild(item)


class Notes:
    def __init__(self, src, doc):
        self.parts = {DOC:doc}
        if COMMENTS in src.namelist():
            self.notes = minidom.parseString(src.read(COMMENTS))
        else:
            self.notes = minidom.parseString(f'<w:comments xmlns:w="{NS}"/>')
            rels = self.parts[RELS] = minidom.parseString(src.read(RELS))
            types = self.parts[TYPES] = minidom.parseString(src.read(TYPES))
            ids = {r.getAttribute('Id') for r in rels.getElementsByTagNameNS('*','Relationship')}
            rid = 'rIdIJVSS'
            while rid in ids:
                rid += 'X'
            add_part(rels.documentElement,'Relationship',Id=rid,Type=REL,Target='comments.xml')
            add_part(types.documentElement,'Override',PartName='/'+COMMENTS,
                     ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml')
        self.parts[COMMENTS] = self.notes
        self.next_id = 1+max((int(c.getAttributeNS(NS,'id')) for c in
                             self.notes.getElementsByTagNameNS(NS,'comment')),default=-1)

    def attach(self, first, last, message):
        i = self.next_id
        self.next_id += 1
        n = self.notes
        note = element(n,'comment',id=i,author=AUTHOR,initials='IJ')
        self.notes.documentElement.appendChild(note)
        p = note.appendChild(element(n,'p'))
        r = p.appendChild(element(n,'r'))
        r.appendChild(element(n,'t')).appendChild(n.createTextNode(message))
        d = first.ownerDocument
        first.parentNode.insertBefore(element(d,'commentRangeStart',id=i),first)
        parent = last.parentNode
        after = last.nextSibling
        parent.insertBefore(element(d,'commentRangeEnd',id=i),after)
        ref = element(d,'r')
        ref.appendChild(element(d,'rPr')).appendChild(element(d,'rStyle',val='CommentReference'))
        ref.appendChild(element(d,'commentReference',id=i))
        parent.insertBefore(ref,after)


def save(src, out, parts):
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED) as dst:
        for name in dict.fromkeys([*src.namelist(),*parts]):
            dst.writestr(name,parts[name].toxml(encoding='UTF-8',standalone=True)
                         if name in parts else src.read(name))


def clean(path, out):
    with zipfile.ZipFile(path) as src:
        if COMMENTS not in src.namelist():
            save(src,out,{})
            return
        doc, notes = (minidom.parseString(src.read(k)) for k in (DOC,COMMENTS))
        ids = set()
        for note in list(notes.getElementsByTagNameNS(NS,'comment')):
            if note.getAttributeNS(NS,'author') == AUTHOR:
                ids.add(note.getAttributeNS(NS,'id'))
                note.parentNode.removeChild(note)
        if not ids:
            save(src,out,{})
            return
        active = set()
        for node in list(doc.getElementsByTagNameNS(NS,'*')):
            i = node.getAttributeNS(NS,'id')
            tag = node.localName
            if active and tag == 'highlight' and node.getAttributeNS(NS,'val') in ('yellow','cyan'):
                node.parentNode.removeChild(node)
            if i in ids and tag in ('commentRangeStart','commentRangeEnd','commentReference'):
                if tag == 'commentRangeStart':
                    active.add(i)
                elif tag == 'commentRangeEnd':
                    active.discard(i)
                node.parentNode.removeChild(node)
        save(src,out,{DOC:doc,COMMENTS:notes})
