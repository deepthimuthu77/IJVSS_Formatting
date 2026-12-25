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

let lastWordEdit = null;
const revertButton = document.getElementById('revert-edit');

function updateActions() {
  revertButton.hidden = !lastWordEdit;
  revertButton.disabled = working || !lastScan || !lastWordEdit;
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
  return Array.from(paragraphs[0].children).every(n => ['r', 'pPr', 'proofErr'].includes(n.localName) ||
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
  const candidates = matches.items;
  let chosen = null;
  if (Number.isInteger(proposal.anchor_start)) {
    // Word can find the same literal several times. Use the position recorded by
    // the rule only when Word and the scanned paragraph agree on every occurrence.
    const positions = [];
    let offset = 0;
    while ((offset = proposal.reference_text.indexOf(proposal.before, offset)) !== -1) {
      positions.push(offset);
      offset++;
    }
    const index = positions.indexOf(proposal.anchor_start);
    if (index >= 0 && positions.length === candidates.length &&
        candidates.every(match => match.text === proposal.before)) chosen = candidates[index];
  } else if (candidates.length === 1 && candidates[0].text === proposal.before) chosen = candidates[0];
  if (!chosen) {
    throw new Error(candidates.length ?
      'Word found several possible locations for this edit. Review it manually.' :
      'Word could not find the exact text for this edit. Rescan and try again.');
  }
  entry.target = chosen;
  entry.fragment = entry.target.getOoxml();
  entry.target.font?.load('italic');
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
        ready.push({proposal: entry.proposal, target: entry.target, paragraph: entry.paragraph,
          original: entry.whole.value, fragment: entry.fragment?.value,
          originalItalic: entry.target?.font?.italic});
      }
    }
    paragraphs.load('items/text');
    await context.sync();
    for (const p of proposals) wordTarget(paragraphs, p);
    onWrite?.(ready);
    for (const entry of ready) insertWordEdit(entry);
    await context.sync();
  });
}

function applyCorrection(proposal) {
  return writeWordEdits([proposal]);
}

function wordProposal(ref, op) {
  let before = op.edit?.before ?? op.original;
  let after = op.edit?.after ?? op.change.replacement;
  const editStart = op.change?.start;
  const editOffset = Number.isInteger(editStart) ? Array.from(ref.text).slice(0, editStart).join('').length : -1;
  let anchorStart = typeof before === 'string' && editOffset >= 0 ?
    ref.text.lastIndexOf(before, editOffset) : -1;
  if (op.rule === 'TITLE_SEPARATOR' && editOffset > 0 &&
      /^[.;,] +$/.test(before || '') && /^[.;,] +$/.test(after || '') &&
      before.slice(1) === after.slice(1) && ref.text.slice(editOffset, editOffset + before.length) === before) {
    // Word's search does not reliably locate punctuation alone. Anchor to the
    // preceding title word, leaving the existing space and italic venue intact.
    const word = /[^\s.,;]+$/u.exec(ref.text.slice(0, editOffset))?.[0];
    if (word) {
      before = word + before[0];
      after = word + after[0];
      anchorStart = editOffset - word.length;
    }
  }
  return {paragraph_index: ref.paragraph_index, reference_text: ref.text, links: ref.links,
    before, anchor_start: anchorStart >= 0 && editOffset < anchorStart + before.length ? anchorStart : null,
    after,
    url: op.change.url, previous_url: op.change.previous_url, italic: op.change.italic};
}

function wordBatchPlan({ref, ops}) {
  if (!lastScan.references.includes(ref) || ops.some(op => !available(ref).includes(op))) {
    throw new Error('Selection changed. Review your choices again.');
  }
  const proposals = ops.map(op => wordProposal(ref, op));
  // Word searches sometimes use an expanded anchor around a punctuation change.
  const start = p => p.before ? (p.anchor_start ?? ref.text.indexOf(p.before)) : ref.text.length;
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

function paragraphSignature(xml, text) {
  if (!safeWordContent(xml, false)) return null;
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const p = doc.getElementsByTagNameNS('*', 'body')[0].getElementsByTagNameNS('*', 'p')[0];
  const normalized = value => value.trim().replace(/\s+/gu, ' ');
  if (normalized(p.textContent) !== normalized(text)) return null;
  // Word can regenerate spelling markers without changing the document.
  for (const marker of Array.from(p.getElementsByTagNameNS('*', 'proofErr'))) marker.remove();
  // Word regenerates revision IDs and hyperlink relationship IDs on each read.
  const relationships = new Map(Array.from(doc.getElementsByTagNameNS('*', 'Relationship'),
    rel => [rel.getAttribute('Id'), rel.getAttribute('Target')]));
  function properties(node) {
    const attrs = Array.from(node.attributes)
      .filter(attr => !attr.localName.startsWith('rsid') && !['paraId', 'textId'].includes(attr.localName)
        && attr.prefix !== 'xmlns' && attr.name !== 'xmlns')
      .map(attr => [attr.localName, node.localName === 'hyperlink' && attr.localName === 'id'
        ? relationships.get(attr.value) : attr.value]).sort();
    return [node.localName, attrs, Array.from(node.children, properties)];
  }
  const runs = [];
  for (const run of p.getElementsByTagNameNS('*', 'r')) {
    const style = JSON.stringify([Array.from(run.children).filter(n => n.localName === 'rPr').map(properties),
      run.parentElement.localName === 'hyperlink' ? properties(run.parentElement).slice(0, 2) : null]);
    const previous = runs.at(-1);
    if (previous?.style === style) previous.text += run.textContent;
    else runs.push({style, text: run.textContent});
  }
  return JSON.stringify([Array.from(p.children).filter(n => n.localName === 'pPr').map(properties),
    runs, wordLinks(xml)]);
}

function reverseRanges(plan, ref, range) {
  // Restore only the edited runs. Replacing a whole paragraph can collapse
  // nonbreaking spaces and change the paragraph's numbering in Word Web.
  if (!plan.fragments?.length) return null;
  const targets = [];
  for (const {proposal, fragment, originalItalic} of plan.fragments) {
    const expected = proposal.after ?? proposal.before;
    if (!expected) return null;
    const pattern = expected.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/gu, '\\s+');
    const found = Array.from(ref.text.matchAll(new RegExp(pattern, 'gu')));
    if (found.length !== 1) return null;
    const text = found[0][0];
    if (!text || text.length > 250 || text.includes('^') || !fragment ||
        proposal.url || !safeWordContent(fragment, false) ||
        ref.text.indexOf(text) < 0 || ref.text.indexOf(text) !== ref.text.lastIndexOf(text)) {
      return null;
    }
    const matches = range.search(text, {matchCase: true, matchWildcards: false});
    matches.load('items/text');
    targets.push({text, fragment, matches, proposal, originalItalic});
  }
  return targets;
}

async function readEditSnapshots(plans, restore = false) {
  return Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const entries = plans.map(plan => {
      const ref = lastScan.references[plan.ref.reference_number - 1];
      const paragraph = ref && verifiedParagraph(paragraphs.items, ref);
      if (!paragraph || ref.paragraph_index !== plan.ref.paragraph_index) {
        throw new Error('The reference moved or changed. Rescan before editing.');
      }
      const range = paragraph.getRange('Content');
      return {plan, ref, range, xml: range.getOoxml()};
    });
    await context.sync();
    for (const {plan, ref, xml} of entries) {
      const signature = paragraphSignature(xml.value, ref.text);
      if (!signature || (restore && signature !== plan.saved)) {
        throw new Error('Word content or formatting changed. Review the reference before restoring it.');
      }
      if (!restore) plan.saved = signature;
    }
    if (restore) {
      for (const entry of entries) {
        entry.targets = reverseRanges(entry.plan, entry.ref, entry.range);
      }
      if (entries.some(entry => entry.targets)) await context.sync();
      for (const {targets} of entries) {
        if (targets?.some(({matches, text}) => matches.items.length !== 1 || matches.items[0].text !== text)) {
          throw new Error('Word could not locate the edited text uniquely. Check the reference before restoring it.');
        }
      }
      for (const {plan, range, targets} of entries.reverse()) {
        if (!targets) range.insertOoxml(plan.original, Word.InsertLocation.replace);
        else for (const {matches, fragment, proposal, originalItalic} of targets) {
          const target = matches.items[0];
          if (typeof originalItalic !== 'boolean') {
            target.insertOoxml(fragment, Word.InsertLocation.replace);
          } else {
            const restored = proposal.after == null ? target :
              target.insertText(proposal.before, Word.InsertLocation.replace);
            restored.font.italic = originalItalic;
          }
        }
      }
      await context.sync();
      // Word's word-range reader can return null on mixed runs. Compare the
      // restored paragraph XML directly, including run styles and link targets.
      for (const entry of entries) {
        entry.xml = entry.range.getOoxml();
      }
      await context.sync();
      for (const {plan, xml} of entries) {
        const original = paragraphSignature(plan.original, plan.ref.text);
        plan.restoredExactly = Boolean(original && original === paragraphSignature(xml.value, plan.ref.text));
      }
    }
  });
}

revertButton.addEventListener('click', async () => {
  if (working || !lastWordEdit || !lastScan) return;
  const plans = lastWordEdit;
  const dialog = document.createElement('dialog');
  const message = document.createElement('p');
  message.textContent = 'Restore the previous text, formatting and links for ' + plans.length + ' reference(s)?';
  const cancel = control('Cancel', () => dialog.close('cancel'));
  const restore = control('Restore in Word', () => dialog.close('restore'), 'primary');
  dialog.append(message, cancel, restore);
  document.body.append(dialog);
  const accepted = await new Promise(resolve => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'restore'), {once: true});
    dialog.showModal();
  });
  dialog.remove();
  if (!accepted || working || lastWordEdit !== plans || !lastScan) return;
  working = true;
  updateActions();
  let restoring = false;
  try {
    if (hasMarkup()) await clearReviewMarkup();
    statusLine.textContent = 'Checking the last edit…';
    restoring = true;
    await readEditSnapshots(plans, true);
    lastWordEdit = null;
    const numbers = plans.map(plan => plan.ref.reference_number);
    await rescanEditedReferences(numbers, numbers[0]);
    const verified = plans.every(({ref, restoredExactly}) => {
      const actual = lastScan?.references[ref.reference_number - 1];
      return actual?.paragraph_index === ref.paragraph_index &&
        sameRestoredReference(ref, actual, restoredExactly);
    });
    statusLine.textContent = verified ? 'Reverted and checked the last edit.' :
      'Check the restored text and formatting in Word. Verification was incomplete.';
    clearFeedback();
  } catch (error) {
    statusLine.textContent = error.message;
    if (restoring) lastWordEdit = null;
  } finally {
    working = false;
    updateActions();
  }
});

function sameRestoredReference(original, restored, restoredExactly = false) {
  const normalize = text => text.trim().replace(/\s+/gu, ' ');
  if (normalize(original.text) !== normalize(restored.text) ||
      JSON.stringify(original.links) !== JSON.stringify(restored.links)) return false;
  const visible = ref => Array.from(ref.text).flatMap((char, index) =>
    /\s/u.test(char) ? [] : [ref.italics?.[index]]);
  const expected = visible(original);
  const actual = visible(restored);
  return expected.every((flag, index) => {
    const current = actual[index];
    if (typeof flag !== 'boolean' || typeof current !== 'boolean') return restoredExactly;
    return flag === current;
  });
}

function checkWordResult({ref, proposals, parts}, verifyFormatting = true) {
  const actual = lastScan.references[ref.reference_number - 1];
  // Word can add spaces at run boundaries. Keep word boundaries and punctuation exact.
  const normalized = text => text.trim().replace(/\s+/gu, ' ');
  if (!actual || actual.paragraph_index !== ref.paragraph_index ||
      normalized(actual.text) !== normalized(parts.map(part => part.text).join(''))) return false;
  const links = [...(ref.links || [])];
  for (const proposal of proposals) {
    if (proposal.previous_url) links[links.indexOf(proposal.previous_url)] = proposal.url;
    else if (proposal.url) links.push(proposal.url);
  }
  if (JSON.stringify(links) !== JSON.stringify(actual.links || [])) return false;
  if (!verifyFormatting) return true;
  const positions = Array.from(actual.text, (char, index) => /\s/u.test(char) ? null : index)
    .filter(index => index !== null);
  let i = 0;
  for (const part of parts) {
    for (const char of part.text) {
      if (/\s/u.test(char)) continue;
      const flag = actual.italics?.[positions[i++]];
      if (typeof part.italic === 'boolean' && flag !== part.italic) return false;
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
    await writeWordEdits(plans.flatMap(item => item.proposals), entries => {
      lastWordEdit = null;
      for (const plan of plans) {
        const entry = entries.find(item => item.proposal.paragraph_index === plan.ref.paragraph_index);
        if (entry && paragraphSignature(entry.original, plan.ref.text)) {
          plan.original = entry.original;
          plan.fragments = entries.filter(item => item.proposal.paragraph_index === plan.ref.paragraph_index)
            .map(({proposal, fragment, originalItalic}) => ({proposal, fragment, originalItalic}));
        }
      }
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
    statusLine.textContent = 'Word stopped before making changes.';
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
  if (!error && plans.every(plan => plan.original && checkWordResult(plan, false))) {
    try {
      await readEditSnapshots(plans);
      lastWordEdit = plans;
    } catch {
      lastWordEdit = null;
    }
  }
  updateActions();
  if (error || failed) {
    feedback(lastWordEdit ? 'Word saved the text and links. Check the formatting or use Revert last edit.' :
      'Check ' + (failed ? 'reference ' + failed.ref.reference_number : 'the changes') +
      ' in Word. Some edits may have applied. Use Word Undo if needed.');
  } else {
    feedback('Applied and checked ' + counts(batch) + '.' +
      (lastWordEdit ? '' : ' Word could not prepare a safe reversal for this edit.'));
  }
  if (failed || !table) openReference((failed?.ref || resume).reference_number - 1);
  else byId('review-feedback').scrollIntoView({block: 'nearest'});
}

async function applyWordOperation(ref, op) {
  if (!op.change) return;
  clearFeedback();
  await applyWordBatch([{ref, ops: [op]}], false);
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
      const response = await referenceRequest('/proposals', {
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

async function returnToReference(ref) {
  if (!lastScan?.references.includes(ref)) {
    feedback('This reference changed. Scan the document again.');
    return;
  }
  try {
    await jumpToReference(ref);
  } catch (error) {
    feedback(error.message);
  }
}

// Word can return the full paragraph in one request. Fall back to word ranges
// when the XML cannot establish the effective italics or the exact text.
function directItalics(xml, expected) {
  const ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const body = doc.getElementsByTagNameNS(ns, 'body')[0];
  const paragraphs = body?.getElementsByTagNameNS(ns, 'p');
  if (paragraphs?.length !== 1 || doc.getElementsByTagName('parsererror').length) return null;
  const paragraph = paragraphs[0];
  if (['rStyle', 'rPrChange', 'pPrChange', 'iCs', 'vanish', 'del', 'ins', 'fldChar', 'instrText'].some(tag =>
    paragraph.getElementsByTagNameNS(ns, tag).length)) return null;
  for (const style of doc.getElementsByTagNameNS(ns, 'styles')) {
    if (style.getElementsByTagNameNS(ns, 'i').length) return null;
  }
  if (paragraph.getElementsByTagNameNS(ns, 'pPr')[0]?.getElementsByTagNameNS(ns, 'i').length) return null;
  let text = '';
  const flags = [];
  for (const run of paragraph.getElementsByTagNameNS(ns, 'r')) {
    const value = Array.from(run.getElementsByTagNameNS(ns, 't'), t => t.textContent).join('');
    const italic = run.getElementsByTagNameNS(ns, 'i')[0];
    const active = !!italic && !['0', 'false', 'off'].includes(italic.getAttributeNS(ns, 'val'));
    text += value;
    for (const char of value) flags.push(active);
  }
  return text === expected ? flags : null;
}

function wordItalicEvidence(text, words) {
  // Word includes punctuation and spaces in some ranges. Match the complete
  // sequence before using any value, so repeated words cannot shift offsets.
  const chars = Array.from(text);
  const flags = Array(chars.length).fill(null);
  let offset = 0;
  for (const word of words) {
    const value = Array.from(word.text || '');
    if (!value.length) continue;
    while (offset < chars.length && /\s/u.test(chars[offset]) && !/\s/u.test(value[0])) offset++;
    if (value.some((char, i) => char !== chars[offset + i])) return null;
    if (typeof word.font.italic === 'boolean') flags.fill(word.font.italic, offset, offset + value.length);
    offset += value.length;
  }
  return chars.slice(offset).every(char => /\s/u.test(char)) ? flags : null;
}

async function confirmWordFormatting(batch, rows) {
  const requests = [];
  const confirmed = [];
  for (const [index, ref] of batch.entries()) {
    const row = rows[index];
    if (!row.glassbox.verification.includes('Check unreadable italics in Word') || !ref.italics) continue;
    const field = {journal: 'journal', article: 'journal', conference: 'conference',
      'book-chapter': 'title', book: 'title', thesis: 'title', report: 'title'}[row.layout?.kind];
    const span = row.layout?.spans?.[field];
    if (!span) continue;
    const [start, end] = span;
    const text = Array.from(ref.text).slice(start, end).join('');
    if (!text || text.length > 250 || text.includes('^') || ref.text.indexOf(text) !== ref.text.lastIndexOf(text)) continue;
    requests.push({ref, index, text, start, end});
  }
  if (!requests.length) return confirmed;
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    for (const request of requests) {
      const paragraph = verifiedParagraph(paragraphs.items, request.ref);
      if (!paragraph) continue;
      request.matches = paragraph.getRange('Content').search(request.text, {matchCase: true, matchWildcards: false});
      request.matches.load('items/text,items/font/italic');
    }
    await context.sync();
    for (const request of requests) {
      const items = request.matches?.items;
      if (items?.length !== 1 || items[0].text !== request.text) continue;
      const range = items[0];
      if (typeof range.font.italic === 'boolean') {
        request.flags = Array(request.end - request.start).fill(range.font.italic);
      } else if (range.getTextRanges) {
        request.words = range.getTextRanges([' ', ',', '.', ':', ';'], false);
        request.words.load('items/text,items/font/italic');
      }
    }
    if (requests.some(request => request.words)) await context.sync();
    for (const {ref, index, text, start, end, flags, words} of requests) {
      const evidence = flags || (words && wordItalicEvidence(text, words.items));
      if (!evidence) continue;
      const chars = Array.from(text);
      const previous = ref.italics.slice(start, end);
      if (evidence.some((value, i) => /[\p{L}\p{N}]/u.test(chars[i]) &&
          (typeof value !== 'boolean' || (previous[i] != null && previous[i] !== value)))) continue;
      evidence.forEach((value, i) => {
        if (typeof value === 'boolean') ref.italics[start + i] = value;
      });
      confirmed.push(index);
    }
  });
  return confirmed;
}

async function readReferences(context, selected = null) {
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
    if (!selected || selected.has(index)) ranges.push({index, paragraph});
  }
  if (!ranges.length) return paragraphs;
  const batchSize = 20;
  for (let batchStart = 0; batchStart < ranges.length; batchStart += batchSize) {
    const batch = ranges.slice(batchStart, batchStart + batchSize);
    statusLine.textContent = `Reading formatting: ${batchStart} of ${ranges.length} reference paragraphs…`;
    for (const entry of batch) {
      entry.range = entry.paragraph.getRange('Content');
      entry.xml = entry.range.getOoxml?.();
    }
    if (batch.some(entry => entry.xml)) await context.sync();
    for (const entry of batch) {
      entry.flags = entry.xml && directItalics(entry.xml.value, paragraphs[entry.index]);
      if (entry.flags) continue;
      entry.words = entry.range.getTextRanges([' '], false);
      entry.words.load({text: true, font: {italic: true}});
    }
    if (batch.some(entry => entry.words)) await context.sync();

    for (const {index, words, xml, flags} of batch) {
      const text = paragraphs[index];
      const italics = new Array(text.length).fill(null);
      let offset = 0;
      for (const word of words?.items || []) {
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
      paragraphs[index] = {text, barriers, links: xml ? wordLinks(xml.value) : null, italics: flags || Array.from(text, char => {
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
    const response = await referenceRequest('/scan', {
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
  if (typeof current === 'string') return current.trim() === ref.text;
  if (current.text.trim() !== ref.text) return false;
  const leading = Array.from(current.text).length - Array.from(current.text.trimStart()).length;
  const italics = current.italics?.slice(leading, leading + Array.from(ref.text).length) || [];
  return JSON.stringify(current.links || []) === JSON.stringify(ref.links || []) &&
    JSON.stringify(italics) === JSON.stringify(ref.italics || []);
}

function referencePositions(paragraphs, firstReferenceIndex) {
  return paragraphs.flatMap((entry, index) =>
    index >= firstReferenceIndex && (typeof entry === 'string' ? entry : entry?.text)?.trim() ? [index] : []);
}

async function rescanEditedReferences(numbers, resume) {
  const previous = lastScan;
  if (!previous) return scanWord(resume);
  working = true;
  updateActions();
  try {
    const changed = new Set(numbers);
    const selected = new Set(previous.references.filter(ref => changed.has(ref.reference_number))
      .map(ref => ref.paragraph_index));
    const paragraphs = await Word.run(context => readReferences(context, selected));
    const firstReferenceIndex = previous.references[0]?.paragraph_index ?? paragraphs.length;
    const positions = referencePositions(paragraphs, firstReferenceIndex);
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
      if (ref.reference_type === 'unknown' && old.reference_type !== 'unknown' &&
          ref.extraction?.doi_status === 'matched' && ref.extraction?.fields?.doi &&
          ref.extraction.fields.doi === old.extraction?.fields?.doi) {
        ref.reference_type = old.reference_type;
        ref.reference_type_source = old.reference_type_source;
      }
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
      result.sidebarOnly ? `${result.sidebarOnly} checks have no exact text span and remain in the sidebar.` : '',
      result.skipped ? `${result.skipped} located findings need a manual check. Open a reference below for details.` : ''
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
