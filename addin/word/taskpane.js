async function jumpToReference(ref, snippet, ticket) {
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const paragraph = verifiedParagraph(paragraphs.items, ref);
    if (!paragraph) {
      throw new Error('The document changed since the scan. Scan again before navigating.');
    }
    let target = paragraph;
    if (snippet && snippet.length <= 250 && !snippet.includes('^')) {
      const matches = paragraph.getRange('Content').search?.(snippet, {matchCase: true, matchWildcards: false});
      if (matches) {
        matches.load('items/text');
        await context.sync();
        if (matches.items.length === 1 && matches.items[0].text === snippet && matches.items[0].select) {
          target = matches.items[0];
        }
      }
    }
    if (ticket != null && (ticket !== navigation || working)) return;
    target.select();
    await context.sync();
  });
}

function updateActions() {
  if (working) statusLine.classList.remove('success');
  document.getElementById('auto-minor').disabled = working;
  document.getElementById('review-tools').inert = working;
  document.getElementById('check-body').disabled = working;
  button.disabled = working;
  engine.disabled = online.disabled = searchTitles.disabled = working;
  const marked = canMarkup && hasMarkup();
  const hasFindings = lastScan?.references.some(ref => ref.findings.length);
  markupTools.hidden = !canMarkup || (!marked && !hasFindings);
  clearButton.disabled = working || !marked;
  applyButton.textContent = marked ? 'Refresh highlights' : 'Apply markup';
  applyButton.disabled = working || !canMarkup || !hasFindings;
  applyButton.title = working ? 'An operation is in progress' : !canMarkup ? 'Word markup tools are unavailable' : !hasFindings ? 'Scan references to find issues' : '';
  corrections.hidden = !lastScan;
  lookupButton.disabled = working || !lastScan;
}

function safeWordContent(xml, singleRun) {
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const body = doc.getElementsByTagNameNS(ns, 'body')[0];
  const paragraphs = body?.getElementsByTagNameNS(ns, 'p');
  if (!body || paragraphs.length !== 1 || doc.getElementsByTagName('parsererror').length) return false;
  const runs = paragraphs[0].getElementsByTagNameNS(ns, 'r');
  if (!runs.length || (singleRun && runs.length !== 1)) return false;
  if (['rPrChange', 'pPrChange', 'vanish', 'webHidden'].some(name =>
    paragraphs[0].getElementsByTagNameNS(ns, name).length)) return false;
  return Array.from(paragraphs[0].children).every(n => ['r', 'pPr'].includes(n.localName) ||
    (!singleRun && n.localName === 'hyperlink' && Array.from(n.children).every(r => r.localName === 'r'))) &&
    Array.from(runs).every(run => Array.from(run.children).every(n => ['t', 'rPr'].includes(n.localName)));
}

// Match the backend's read-only spans using Word's live paragraph XML.
function wordBarriers(xml, expected) {
  if (safeWordContent(xml, false)) return [];
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const body = doc.getElementsByTagNameNS(ns, 'body')[0];
  const list = body?.getElementsByTagNameNS(ns, 'p');
  if (list?.length !== 1 || doc.getElementsByTagName('parsererror').length) return null;
  const p = list[0], spans = [], fields = [], opened = new Map();
  if (['vanish', 'webHidden', 'pPrChange', 'rPrChange', 'ins', 'del', 'moveFrom', 'moveTo']
    .some(n => p.getElementsByTagNameNS(ns, n).length)) return null;
  let text = '', pos = 0;
  for (const node of p.children) {
    const tag = node.localName;
    if (node.namespaceURI !== ns) return null;
    if (['pPr', 'proofErr'].includes(tag)) continue;
    const marker = /^(bookmark|commentRange)(Start|End)$/.exec(tag);
    if (marker) {
      const id = node.getAttributeNS(ns, 'id');
      const key = marker[1] + id;
      if (id == null || (marker[2] === 'Start') === opened.has(key)) return null;
      if (marker[2] === 'Start') opened.set(key, pos);
      else { spans.push([opened.get(key), pos]); opened.delete(key); }
      continue;
    }
    if (tag === 'r') {
      const parts = Array.from(node.children).filter(v => v.localName !== 'rPr');
      if (parts.length !== 1) return null;
      const part = parts[0];
      if (part.localName === 'fldChar') {
        const kind = part.getAttributeNS(ns, 'fldCharType');
        if (kind === 'begin') fields.push(pos);
        else if (kind === 'end' && fields.length) spans.push([fields.pop(), pos]);
        else if (kind !== 'separate' || !fields.length) return null;
        continue;
      }
      if (part.localName === 'instrText' && fields.length) continue;
      if (part.localName === 'commentReference') { spans.push([pos, pos]); continue; }
      if (part.localName !== 't') return null;
    } else if (!['hyperlink', 'fldSimple'].includes(tag) ||
      !Array.from(node.children).every(r => r.localName === 'r' &&
        Array.from(r.children).every(v => ['rPr', 't'].includes(v.localName)))) return null;
    const value = Array.from(node.getElementsByTagNameNS(ns, 't'), n => n.textContent).join('');
    const end = pos + Array.from(value).length;
    if (tag === 'fldSimple') spans.push([pos, end]);
    pos = end;
    text += value;
  }
  if (opened.size || fields.length || text.trim() !== expected.trim()) return null;
  const leading = Array.from(text).length - Array.from(text.trimStart()).length;
  return spans.map(([a, b]) => [a - leading, b - leading]);
}

function intersectsWordSpan(spans, proposal) {
  const anchor = proposal.before || '';
  const text = proposal.reference_text;
  const offset = anchor ? text.indexOf(anchor) : text.length;
  if (offset < 0) return true;
  const start = Array.from(text.slice(0, offset)).length;
  return overlapsBarrier(spans, start, start + Array.from(anchor).length);
}

function wordLinks(xml) {
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const links = Array.from(doc.getElementsByTagNameNS('*', 'hyperlink'));
  const rels = Array.from(doc.getElementsByTagNameNS('*', 'Relationship'));
  return links.map(link => {
    const id = link.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'id');
    return rels.find(r => r.getAttribute('Id') === id)?.getAttribute('Target') || '';
  });
}

function wordTarget(paragraphs, proposal) {
  const paragraph = paragraphs.items[proposal.paragraph_index];
  if (!paragraph || paragraph.text.trim() !== proposal.reference_text) {
    throw new Error('This reference changed. Scan again before applying the correction.');
  }
  return paragraph;
}

function prepareWordEdit(paragraphs, proposal) {
  const paragraph = wordTarget(paragraphs, proposal);
  if (typeof proposal.after !== 'string' && typeof proposal.italic !== 'boolean') {
    throw new Error('This operation needs a manual check.');
  }
  if (proposal.url && (!/^https:\/\/doi\.org\/10\.\d{4,9}\/[^\s<>?#\\]+$/i.test(proposal.url) ||
      !proposal.after?.endsWith(proposal.url))) throw new Error('Check the DOI link manually.');
  const range = paragraph.getRange('Content');
  const entry = {paragraph, proposal, whole: range.getOoxml()};
  if (proposal.before) {
    if (proposal.before.length > 250 || proposal.before.includes('^')) {
      throw new Error('This selection cannot be searched reliably in Word. Edit it manually.');
    }
    entry.matches = range.search(proposal.before, {matchCase: true, matchWildcards: false});
    entry.matches.load('items/text');
  } else if (!proposal.url) throw new Error('Cannot locate this edit in Word.');
  return entry;
}

function locateWordEdit(entry) {
  const {proposal, whole, matches} = entry;
  const spans = wordBarriers(whole.value, proposal.reference_text);
  if (!spans || intersectsWordSpan(spans, proposal)) {
    throw new Error('This reference contains protected or complex Word content. Edit it manually.');
  }
  const links = wordLinks(whole.value);
  if ((proposal.links && JSON.stringify(links) !== JSON.stringify(proposal.links)) ||
      (proposal.url && (proposal.previous_url ? links.length !== 1 || links[0] !== proposal.previous_url : links.length))) {
    throw new Error('The Word link changed. Check the destination and rescan.');
  }
  if (!matches) return;
  if (matches.items.length !== 1 || matches.items[0].text !== proposal.before) {
    throw new Error('Word could not locate the text uniquely. Review this correction manually.');
  }
  entry.target = matches.items[0];
  entry.fragment = entry.target.getOoxml();
}

function checkWordFragment({proposal, whole, fragment}) {
  if (!fragment) return;
  const links = wordLinks(fragment.value);
  if (proposal.previous_url) {
    const doc = new DOMParser().parseFromString(whole.value, 'application/xml');
    const link = doc.getElementsByTagNameNS('*', 'hyperlink')[0];
    if (!safeWordContent(fragment.value, false) || links.length !== 1 ||
        links[0] !== proposal.previous_url || link.textContent !== proposal.before ||
        link.children.length !== 1 || link.getElementsByTagNameNS('*', 't').length !== 1) {
      throw new Error('This DOI link has complex formatting. Check it in Word.');
    }
  } else if (!safeWordContent(fragment.value, proposal.after != null) || links.length) {
    throw new Error('The selection includes a link or mixed Word formatting. Apply it manually.');
  }
}

function insertWordEdit({proposal, target, paragraph}) {
  if (target) {
    const edited = proposal.after == null ? target :
      target.insertText(proposal.after, Word.InsertLocation.replace);
    if (typeof proposal.italic === 'boolean') edited.font.italic = proposal.italic;
    if (proposal.url) {
      edited.font.italic = false;
      edited.hyperlink = proposal.url;
    }
  } else {
    const prefix = proposal.after.slice(0, -proposal.url.length);
    let anchor = paragraph.getRange('Content');
    if (prefix) anchor = anchor.insertText(prefix, Word.InsertLocation.end);
    const inserted = anchor.insertText(proposal.url, Word.InsertLocation.end);
    inserted.font.italic = false;
    inserted.hyperlink = proposal.url;
  }
}

// Queue reads in groups. No replacement is sent until every selected range passes.
async function writeWordEdits(proposals, onWrite) {
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const ready = [];
    for (let i = 0; i < proposals.length; i += 20) {
      const group = proposals.slice(i, i + 20);
      if (onWrite) statusLine.textContent = 'Checking edits ' + (i + 1) + '–' + (i + group.length) + ' of ' + proposals.length + '…';
      const entries = group.map(p => prepareWordEdit(paragraphs, p));
      await context.sync();
      for (const entry of entries) locateWordEdit(entry);
      await context.sync();
      for (const entry of entries) {
        checkWordFragment(entry);
        ready.push({proposal: entry.proposal, target: entry.target, paragraph: entry.paragraph});
      }
    }
    paragraphs.load('items/text');
    await context.sync();
    for (const p of proposals) wordTarget(paragraphs, p);
    onWrite?.();
    for (const entry of ready) insertWordEdit(entry);
    await context.sync();
  });
}

function applyCorrection(proposal) {
  return writeWordEdits([proposal]);
}

function wordProposal(ref, op) {
  return {paragraph_index: ref.paragraph_index, reference_text: ref.text, links: ref.links,
    before: op.edit?.before ?? op.original, after: op.edit?.after ?? op.change.replacement,
    url: op.change.url, previous_url: op.change.previous_url, italic: op.change.italic};
}

function wordBatchPlan({ref, ops}) {
  if (!lastScan.references.includes(ref) || ops.some(op => !available(ref).includes(op))) {
    throw new Error('Selection changed. Review your choices again.');
  }
  const proposals = ops.map(op => wordProposal(ref, op));
  // Word searches sometimes use an expanded anchor around a punctuation change.
  const start = p => p.before ? ref.text.indexOf(p.before) : ref.text.length;
  proposals.sort((a, b) => start(b) - start(a));
  let limit = Infinity;
  for (const p of proposals) {
    const index = start(p);
    if (index < 0 || index >= limit || index + (p.before?.length || 0) > limit) {
      throw new Error('Reference ' + ref.reference_number + ' has overlapping Word ranges. Apply those edits individually.');
    }
    limit = index;
  }
  const expected = {...ref, extraction: {glassbox: {operations: ops.map(op => ({...op, selected: true}))}}};
  const parts = transformed(expected);
  return {ref, proposals, parts};
}

function checkWordResult({ref, proposals, parts}) {
  const actual = lastScan.references[ref.reference_number - 1];
  if (!actual || actual.paragraph_index !== ref.paragraph_index ||
      actual.text !== parts.map(part => part.text).join('').trim()) return false;
  const links = [...(ref.links || [])];
  for (const proposal of proposals) {
    if (proposal.previous_url) links[links.indexOf(proposal.previous_url)] = proposal.url;
    else if (proposal.url) links.push(proposal.url);
  }
  if (JSON.stringify(links) !== JSON.stringify(actual.links || [])) return false;
  let i = 0;
  for (const part of parts) {
    for (const char of part.text) {
      if (!/\s/u.test(char) && typeof part.italic === 'boolean' && actual.italics?.[i] !== part.italic) return false;
      i++;
    }
  }
  return true;
}

async function applyWordBatch(batch, advance) {
  if (working || !lastScan || !batch.length) return;
  const table = inTable();
  const first = batch[0].ref;
  const resume = (advance && nextPending(first)) || first;
  working = true;
  updateActions();
  let writing = false, error, plans;
  try {
    plans = batch.map(wordBatchPlan);
    if (canMarkup && hasMarkup()) await clearReviewMarkup();
    await writeWordEdits(plans.flatMap(item => item.proposals), () => {
      writing = true;
      statusLine.textContent = 'Applying ' + counts(batch) + '…';
    });
  } catch (e) {
    error = e;
  } finally {
    working = false;
    updateActions();
  }
  if (!writing) {
    feedback('No edits applied. ' + error.message);
    byId('review-feedback').scrollIntoView({block: 'nearest'});
    return;
  }
  await rescanEditedReferences(batch.map(item => item.ref.reference_number), resume.reference_number);
  if (!lastScan) {
    statusLine.textContent += ' Check the edits in Word and use Undo if needed.';
    return;
  }
  if (table) changeView(true);
  const failed = plans.find(plan => !checkWordResult(plan));
  if (error || failed) {
    feedback('Check ' + (failed ? 'reference ' + failed.ref.reference_number : 'the changes') +
      ' in Word. Some edits may have applied. Use Word Undo if needed.');
  } else {
    feedback('Applied and checked ' + counts(batch) + '.');
  }
  if (failed || !table) openReference((failed?.ref || resume).reference_number - 1);
  else byId('review-feedback').scrollIntoView({block: 'nearest'});
}

async function applyWordOperation(ref, op) {
  if (working || !op.change || !lastScan?.references.includes(ref)) return;
  working = true;
  updateActions();
  try {
    if (canMarkup && hasMarkup()) await clearReviewMarkup();
    await applyCorrection(wordProposal(ref, op));
  } catch (error) {
    statusLine.textContent = error.message;
    statusLine.tabIndex = -1;
    statusLine.focus();
    return;
  } finally {
    working = false;
    updateActions();
  }
  await rescanEditedReferences([ref.reference_number], ref.reference_number);
}

function renderProposals(items) {
  proposalList.replaceChildren();
  const offered = items.filter(item => item.status === 'proposed');
  const unresolved = items.filter(item => item.status === 'unresolved');
  lookupStatus.textContent = `${offered.length} verified DOI corrections · ${unresolved.length} unresolved`;
  for (const proposal of items.filter(item => item.status !== 'already_correct')) {
    const card = document.createElement('div');
    card.className = 'proposal';
    const heading = document.createElement('strong');
    heading.textContent = `Reference ${proposal.reference_number} · ${proposal.status === 'proposed' ? 'Verified by Crossref' : 'Needs review'}`;
    const reason = document.createElement('p');
    reason.textContent = proposal.reason;
    card.append(heading, reason);
    if (proposal.status === 'proposed') {
      const before = document.createElement('p'); before.className = 'before';
      before.textContent = proposal.before || 'Missing DOI';
      const after = document.createElement('p'); after.className = 'after'; after.textContent = proposal.after;
      const apply = document.createElement('button'); apply.textContent = 'Apply DOI correction';
      apply.addEventListener('click', async () => {
        if (working) return;
        working = true; updateActions();
        let applied = false;
        try {
          if (canMarkup && hasMarkup()) await clearReviewMarkup();
          await applyCorrection(proposal);
          lookupStatus.textContent = `Applied DOI correction to reference ${proposal.reference_number}. Verifying…`;
          card.remove();
          applied = true;
        } catch (error) { lookupStatus.textContent = error.message; }
        finally {
          working = false;
          updateActions();
          if (applied) await rescanEditedReferences([proposal.reference_number], proposal.reference_number);
        }
      });
      card.append(before, after, apply);
    }
    proposalList.append(card);
  }
}

lookupButton?.addEventListener('click', async () => {
  if (!lastScan || working) return;
  working = true; updateActions();
  lookupStatus.textContent = `Checking DOI metadata for ${lastScan.references.length} references…`;
  try {
    const proposals = [];
    proposalList.replaceChildren();
    for (let offset = 0; offset < lastScan.references.length; offset += 20) {
      const batch = lastScan.references.slice(offset, offset + 20);
      lookupStatus.textContent = 'Checking DOIs ' + (offset + 1) + '–' + (offset + batch.length) +
        ' of ' + lastScan.references.length + '…';
      const response = await fetch((window.REFLINT_API_BASE || '') + '/proposals', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({references: batch.map(ref => ({
          text: ref.text, links: ref.links, paragraph_index: ref.paragraph_index, reference_number: ref.reference_number,
          extraction: {doi_status: ref.extraction?.doi_status, review: ref.extraction?.review}
        }))}), signal: AbortSignal.timeout(180000)
      });
      const data = await readReply(response);
      if (data.proposals?.length !== batch.length) throw new Error('Incomplete DOI lookup. Retry verification.');
      proposals.push(...data.proposals);
    }
    renderProposals(proposals);
  } catch (error) { lookupStatus.textContent = error.message; }
  finally { working = false; updateActions(); }
});

if (!isBrowser) {
const startupTimer = setTimeout(() => {
  statusLine.textContent = 'RefLint couldn’t connect to Word. Close and reopen the pane.';
}, 10000);

if (!window.Office) {
  clearTimeout(startupTimer);
  statusLine.textContent = 'Word’s add-in tools couldn’t load. Close and reopen the pane.';
} else Office.onReady(info => {
  clearTimeout(startupTimer);
  if (info.host !== Office.HostType.Word) {
    statusLine.textContent = 'Open this add-in inside Microsoft Word.';
    return;
  }
  if (typeof hasMarkup !== 'function') {
    statusLine.textContent = 'RefLint’s review tools couldn’t load. Restart the RefLint server and reopen the pane.';
    return;
  }
  canMarkup = Boolean(Office.context.document?.settings) &&
    Office.context.requirements.isSetSupported('WordApi', '1.4');
  statusLine.textContent = '';
  updateActions();
}).catch(() => {
  clearTimeout(startupTimer);
  canMarkup = false;
  markupTools.hidden = true;
  statusLine.textContent = button.disabled
    ? 'RefLint couldn’t start. Close and reopen the pane.'
    : 'Scanning is available. Word could not open the markup controls.';
});

}

async function locateCitation(issue) {
  try {
    await Word.run(async context => {
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load('items/text');
      await context.sync();
      const item = paragraphs.items[issue.paragraph];
      if (!item || item.text !== lastScan.body?.[issue.paragraph]) throw new Error();
      item.select();
      await context.sync();
    });
  } catch { feedback('Word could not locate this citation. Rescan the document.'); }
}

async function readReferences(context) {
  const collection = context.document.body.paragraphs;
  collection.load('items/text,items/styleBuiltIn');
  await context.sync();

  // Keep the same heading and end markers as the scan endpoint.
  const heading = collection.items.findIndex(({text}) => {
    const normalized = text.replace(/[\u00a0\t\r\n]+/gu, ' ').trim()
      .replace(/^(?:\d+[.)]?|[IVXLC]+[.)]?)\s*/i, '');
    return /^references(?:\s*[:.]?\s*(?:\(\s*\d+\s*\)|\d+)?)?$/i.test(normalized);
  });
  if (heading < 0) return [];

  // Blank entries preserve the original Word paragraph indexes for Go to reference and markup.
  const paragraphs = Array(heading).fill('');
  if (document.getElementById('check-body').checked) paragraphs.body = collection.items.slice(0, heading).map(p => p.text);
  paragraphs.push(collection.items[heading].text);
  const ranges = [];
  for (let index = heading + 1; index < collection.items.length; index++) {
    const paragraph = collection.items[index];
    if (/^Heading\s*[1-9]$/i.test(paragraph.styleBuiltIn || '')) break;
    const text = paragraph.text;
    if (/^(?:appendi(?:x|ces)|acknowledg(?:e)?ments?|author biographies|ijvss authors checklist|points to check before submission|s\.\s*no\.?|supplement|declarations|funding|conflict of interest)\b/i.test(text.trim())) break;
    paragraphs.push(text);
    if (!text.trim()) continue;
    ranges.push({index, paragraph});
  }
  if (!ranges.length) return paragraphs;
  const batchSize = 20;
  for (let batchStart = 0; batchStart < ranges.length; batchStart += batchSize) {
    const batch = ranges.slice(batchStart, batchStart + batchSize);
    statusLine.textContent = `Reading formatting: ${batchStart} of ${ranges.length} reference paragraphs…`;
    for (const entry of batch) {
      const range = entry.paragraph.getRange('Content');
      entry.words = range.getTextRanges([' '], false);
      entry.xml = range.getOoxml?.();
      entry.words.load({text: true, font: {italic: true}});
    }
    await context.sync();

    for (const {index, words, xml} of batch) {
      const text = paragraphs[index];
      const italics = new Array(text.length).fill(null);
      let offset = 0;
      for (const word of words.items) {
        const wordText = word.text || '';
        if (!wordText) continue;
        const position = text.indexOf(wordText, offset);
        if (position < 0) continue;
        const value = typeof word.font.italic === 'boolean' ? word.font.italic : null;
        if (/^\s*$/u.test(text.slice(offset, position))) italics.fill(value, position, position + wordText.length);
        offset = position + wordText.length;
      }
      let codeUnit = 0;
      const barriers = xml && !(canMarkup && hasMarkup()) ? wordBarriers(xml.value, text) : [];
      paragraphs[index] = {text, barriers, links: xml ? wordLinks(xml.value) : null, italics: Array.from(text, char => {
        const italic = italics[codeUnit];
        codeUnit += char.length;
        return italic;
      })};
    }
  }
  return paragraphs;
}

if (!isBrowser) {
  button.addEventListener('click', () => scanWord());
}

async function scanParagraphs(paragraphs) {
  // readReferences has already restricted the input to the References section.
  if (!paragraphs.length) throw new Error('Add a standalone References heading in Word and scan again.');
  const positions = [];
  paragraphs.forEach((entry, index) => {
    if (entry?.text?.trim()) positions.push(index);
  });
  if (!positions.length) throw new Error('No references were found after the heading.');
  const result = {references: [], summary: {references: 0, errors: 0, warnings: 0, ml_suggestions: 0}};
  const encoder = new TextEncoder();
  while (result.references.length < positions.length) {
    const offset = result.references.length;
    const items = [];
    let bytes = 0;
    for (const index of positions.slice(offset, offset + 100)) {
      const {text, italics} = paragraphs[index];
      const item = JSON.stringify({text, italics});
      bytes += encoder.encode(item).length + 1;
      if (bytes > 1900000) break;
      items.push(item);
    }
    if (!items.length) throw new Error('Reference ' + (offset + 1) + ' is too long. Check the paragraph breaks in Word.');
    statusLine.textContent = 'Checking references ' + (offset + 1) + '–' + (offset + items.length) +
      ' of ' + positions.length + '…';
    const response = await fetch((window.REFLINT_API_BASE || '') + '/scan', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: '{"paragraphs":["References",' + items.join(',') + ']}', signal: AbortSignal.timeout(30000)
    });
    const batch = await readReply(response);
    if (batch.references?.length !== items.length) throw new Error('Incomplete Word scan. Check the section headings.');
    for (const [i, ref] of batch.references.entries()) {
      const index = positions[offset + i];
      if (ref.paragraph_index !== i + 1 || ref.text !== paragraphs[index].text.trim()) {
        throw new Error('Word paragraph positions could not be verified. Scan again.');
      }
      ref.paragraph_index = index;
      if (paragraphs[index].barriers === null) ref.protected = 'Protected or complex Word content. Check it manually.';
      else ref.barriers = paragraphs[index].barriers;
      ref.reference_number = offset + i + 1;
      // Only approved operations from extraction can authorize document edits.
      ref.minor_corrections = [];
      result.references.push(ref);
    }
    for (const key of Object.keys(result.summary)) result.summary[key] += batch.summary[key];
  }
  return result;
}

function sameScannedParagraph(ref, current) {
  if (current.text.trim() !== ref.text) return false;
  const leading = Array.from(current.text).length - Array.from(current.text.trimStart()).length;
  const italics = current.italics?.slice(leading, leading + Array.from(ref.text).length) || [];
  return JSON.stringify(current.links || []) === JSON.stringify(ref.links || []) &&
    JSON.stringify(italics) === JSON.stringify(ref.italics || []);
}

async function rescanEditedReferences(numbers, resume) {
  const previous = lastScan;
  if (!previous) return scanWord(resume);
  working = true;
  updateActions();
  try {
    const paragraphs = await Word.run(readReferences);
    const changed = new Set(numbers);
    const positions = paragraphs.flatMap((entry, index) => entry?.text?.trim() ? [index] : []);
    if (positions.length !== previous.references.length ||
        JSON.stringify(paragraphs.body) !== JSON.stringify(previous.body) ||
        previous.references.some((ref, index) =>
          positions[index] !== ref.paragraph_index ||
          (!changed.has(ref.reference_number) && !sameScannedParagraph(ref, paragraphs[positions[index]])))) {
      working = false;
      return scanWord(resume);
    }
    const references = [...previous.references];
    for (const number of changed) {
      const old = references[number - 1];
      if (!old) throw new Error('The reference list changed. Scan the document again.');
      const current = paragraphs[old.paragraph_index];
      const part = await scanParagraphs(['References', current]);
      const ref = part.references[0];
      if (engine.value) await extractReferences(part, ['', current]);
      ref.paragraph_index = old.paragraph_index;
      ref.reference_number = number;
      ref.barriers = current.barriers;
      if (current.barriers === null) ref.protected = 'Protected or complex Word content. Check it manually.';
      for (const edit of ref.minor_corrections || []) {
        edit.paragraph_index = old.paragraph_index;
        edit.reference_number = number;
      }
      references[number - 1] = ref;
    }
    const data = {...previous, references};
    data.summary = {
      references: references.length,
      errors: references.reduce((sum, ref) => sum + ref.findings.filter(f => f.severity === 'error').length, 0),
      warnings: references.reduce((sum, ref) => sum + ref.findings.filter(f => f.severity === 'warning').length, 0),
      ml_suggestions: references.filter(ref => ref.reference_type_source === 'ml').length
    };
    flagRepeats(references);
    documentChecks(data, previous.body);
    lastScan = data;
    const scrollPosition = window.scrollY;
    activeReference = resume;
    page = Math.floor((resume - 1) / pageSize);
    renderSummary();
    render();
    window.scrollTo(0, scrollPosition);
    statusLine.textContent = 'Rechecked ' + changed.size + (changed.size === 1 ? ' edited reference.' : ' edited references.');
    if (typeof checkpoints !== 'undefined') checkpoints.changed();
  } catch (error) {
    statusLine.textContent = error.message + ' Run a full scan to refresh the document.';
  } finally {
    working = false;
    updateActions();
  }
}

async function scanWord(resume) {
  const previous = lastScan;
  clearFeedback();
  byId('settings').open = false;
  corrections.open = false;
  markupTools.open = false;
  working = true;
  lastScan = null;
  proposalList.replaceChildren();
  lookupStatus.textContent = '';
  activeReference = null;
  updateActions();
  renderSummary();
  results.replaceChildren();
  statusLine.textContent = 'Finding the References section…';
  try {
    let corrected = 0;
    let data;
    let extractionError;
    const skipped = new Set();
    for (let pass = 0; pass < 10; pass++) {
      const paragraphs = await Word.run(readReferences);
      data = await scanParagraphs(paragraphs);
      data.body = paragraphs.body;
      if (engine.value) {
        try { await extractReferences(data, paragraphs); }
        catch (error) {
          extractionError = error.message;
          for (const ref of data.references) {
            if (!ref.extraction) {
              ref.extractionFailed = true;
              ref.minor_corrections = [];
            }
          }
          break;
        }
      }
      const edits = data.references.flatMap(ref => ref.minor_corrections || [])
        .filter(edit => !skipped.has(edit.paragraph_index));
      if (resume || !document.getElementById('auto-minor').checked || !edits.length || pass === 9) break;
      if (canMarkup && hasMarkup()) await clearReviewMarkup();
      for (const edit of edits) {
        statusLine.textContent = `Applying safe punctuation correction ${corrected + 1}…`;
        try {
          await applyCorrection(edit);
          corrected++;
        } catch (error) {
          skipped.add(edit.paragraph_index);
        }
      }
    }
    lastScan = data;
    for (const ref of data.references) {
      if (skipped.has(ref.paragraph_index)) ref.protected = 'Could not safely locate or edit this Word text. Check it manually.';
      const old = previous?.references[ref.reference_number - 1];
      if (resume && old?.text === ref.text && old.paragraph_index === ref.paragraph_index) {
        ref.done = old.done;
        if (old.preference && ref.extraction?.candidates?.some(c => c.doi === old.preference)) {
          ref.preference = old.preference;
          ref.rationale = old.rationale;
        }
        for (const op of available(ref)) {
          if (available(old).some(prev => picks.has(prev) && prev.rule === op.rule &&
            JSON.stringify(prev.change) === JSON.stringify(op.change))) picks.add(op);
        }
      }
    }
    resetView();
    if (resume) {
      activeReference = resume;
      page = Math.floor((resume - 1) / pageSize);
    }
    button.textContent = 'Rescan';
    renderSummary();
    render();
    if (resume && typeof checkpoints !== 'undefined') checkpoints.changed();
    const suggestions = data.summary.ml_suggestions || 0;
    const total = data.references.length;
    statusLine.textContent = total + (total === 1 ? ' reference scanned.' : ' references scanned.');
    if (suggestions) statusLine.textContent += ' Suggested types to check · ' + suggestions + '.';
    if (corrected) statusLine.textContent += ` Applied and rescanned ${corrected} punctuation corrections.`;
    if (skipped.size) statusLine.textContent += ' Skipped ' + skipped.size + ' references that could not be edited safely.';
    statusLine.classList.toggle('success', !extractionError && !skipped.size);
    if (extractionError) {
      statusLine.textContent += ` Extraction incomplete. ${extractionError}`;
    } else if (data.engine) {
      const pending = data.references.filter(ref => matchesFilter(ref, 'manual')).length;
      statusLine.textContent += ' ' + pending + (pending === 1 ? ' needs review.' : ' need review.');
    }
  } catch (error) {
    statusLine.textContent = error instanceof TypeError ? 'Cannot reach the local RefLint server. Check that it is running.' : error.message;
  } finally {
    working = false;
    updateActions();
  }
  if (resume) document.getElementById('current')?.focus();
}

applyButton?.addEventListener('click', async () => {
  if (!lastScan || working) return;
  working = true;
  updateActions();
  statusLine.textContent = 'Applying markup to the scanned references…';
  try {
    if (hasMarkup()) await clearReviewMarkup();
    const result = await applyReviewMarkup(lastScan.references);
    render();
    statusLine.textContent = [
      `Added ${result.highlights} highlights.`,
      result.skipped ? `${result.skipped} findings could not be highlighted. Open a reference below for details.` : ''
    ].filter(Boolean).join(' ');
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    working = false;
    updateActions();
  }
});

clearButton?.addEventListener('click', async () => {
  working = true;
  updateActions();
  try {
    const preserved = await clearReviewMarkup();
    statusLine.textContent = preserved
      ? 'Cleared RefLint markup. Changed highlights were preserved.'
      : 'Cleared RefLint markup.';
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    working = false;
    updateActions();
  }
});
