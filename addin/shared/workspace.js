// Shared presentation for Word and the local workspace. Manuscript content is text only.
const byId = id => document.getElementById(id);
const pageSize = 25;
let page = 0;
let visible = [];
const moreFilters = byId('more-filters');

moreFilters?.addEventListener('click', () => {
  const expanded = byId('summary').classList.toggle('expanded');
  moreFilters.textContent = expanded ? 'Fewer filters' : 'More filters';
});

function browseList(open, focus = false) {
  const button = byId('browse');
  if (!button) return;
  if (focus && !open && !byId('current')) {
    resetView();
    renderSummary();
    render();
  }
  button.setAttribute('aria-expanded', String(open));
  button.textContent = 'List';
  button.setAttribute('aria-label', open ? 'List · Return to reference' : 'List of references');
  byId('focus-view').setAttribute('aria-pressed', String(!open));
  byId('queue').hidden = summary.hidden = !open;
  byId('detail').hidden = open;
  if (focus) (open ? byId('query') : byId('current') || button).focus();
}

byId('browse')?.addEventListener('click', () => {
  if (inTable()) { setTable(false); render(); }
  browseList(byId('queue').hidden, true);
});
byId('review-tools').addEventListener('keydown', event => {
  if (!inTable() && event.key === 'Escape' && byId('browse') && !byId('queue').hidden && !byId('query').value) {
    browseList(false, true);
  }
});

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function control(label, handler, style) {
  const node = element('button', label, style);
  node.type = 'button';
  node.addEventListener('click', handler);
  return node;
}

function resetView() {
  setTable(false);
  clearFeedback();
  browseList(false);
  filter = 'all';
  page = 0;
  activeReference = null;
  byId('query').value = '';
  const options = [['all', 'All fields'], ['open', 'Not reviewed'], ['high', 'High confidence edits'],
    ['error', 'Errors'], ['warning', 'Warnings'], ['clear', 'No findings']];
  if (lastScan.references.some(r => matchesFilter(r, 'notices'))) options.push(['notices', 'Publication notices']);
  for (const [state, label] of [['retry', 'Retry DOI verification'], ['not_found', 'No Crossref record'],
    ['uncertain', 'Uncertain DOI matches'], ['conflict', 'DOI conflicts']]) {
    const count = lastScan.references.filter(r => matchesFilter(r, 'doi-' + state)).length;
    if (count) options.push(['doi-' + state, label + ' (' + count + ')']);
  }
  if (lastScan.references.some(r => matchesFilter(r, 'candidates'))) options.push(['candidates', 'DOI candidates']);
  if (lastScan.references.some(r => r.citationIssue)) options.push(['citations', 'Citation checks']);
  const repeated = lastScan.references.filter(r => r.repeat || r.similar).length;
  if (repeated) options.push(['repeats', 'Possible duplicates (' + repeated + ')']);
  if (isBrowser) options.push(['selected', 'Selected changes']);
  for (const [key, label] of Object.entries(fieldLabels)) {
    if (lastScan.references.some(ref => matchesFilter(ref, 'field-' + key))) {
      options.push(['field-' + key, 'Check ' + label.toLowerCase()]);
    }
  }
  byId('narrow').replaceChildren(...options.map(([value, label]) => new Option(label, value)));
}

function renderSummary() {
  if (typeof checkpoints !== 'undefined') checkpoints.open();
  byId('review-tools').hidden = !lastScan;
  document.body.classList.toggle('reviewing', Boolean(lastScan));
  summary.replaceChildren();
  if (!lastScan) return;
  summary.classList.remove('expanded');
  historyButtons();
  showCitationReport();
  const reviewed = lastScan.references.filter(ref => ref.done).length;
  const needsAction = lastScan.references.filter(ref => matchesFilter(ref, 'action')).length;
  const verification = lastScan.references.filter(ref => matchesFilter(ref, 'verification')).length;
  const metrics = byId('review-metrics');
  if (metrics) {
    metrics.replaceChildren(...[
      ['References', lastScan.references.length, 'total'],
      ['Needs action', needsAction, needsAction ? 'attention' : 'ok'],
      ['Checks', verification, verification ? 'attention' : 'ok'],
      ['Reviewed', reviewed, 'ok']
    ].map(([label, value, state]) => {
      const item = element('div', null, 'metric ' + state);
      item.title = label + ': ' + value;
      item.append(element('strong', String(value)), element('span', label));
      return item;
    }));
  }
  byId('reviewed-meter').max = lastScan.references.length;
  byId('reviewed-meter').value = reviewed;
  byId('reviewed-count').textContent = reviewed + ' of ' + lastScan.references.length + ' reviewed';
  for (const [key, label] of [['all', 'All'], ['manual', 'Needs review'],
    ['editorial', 'Editorial'], ['verify-only', 'Verify only'], ['formatting', 'Formatting'],
    ['verification', 'Verification'], ['changes', 'Changes'], ['done', 'Reviewed']]) {
    const count = lastScan.references.filter(ref => matchesFilter(ref, key)).length;
    const tile = control(label + ' ', () => {
      filter = key;
      for (const sibling of summary.children) sibling.setAttribute('aria-pressed', String(sibling === tile));
      startList();
    });
    tile.append(element('span', count));
    tile.setAttribute('aria-pressed', String(filter === key));
    summary.append(tile);
  }
  if (moreFilters) {
    moreFilters.hidden = summary.children.length <= 3;
    moreFilters.textContent = 'More filters';
  }
  if (isBrowser) updateSelection();
}

function startList() {
  activeReference = null;
  page = 0;
  render();
}

function openReference(index) {
  if (!visible[index]) return;
  setTable(false);
  page = Math.floor(index / pageSize);
  activeReference = visible[index].reference_number;
  browseList(false);
  render();
  focusReference(visible[index]);
  if (typeof checkpoints !== 'undefined') checkpoints.changed();
}

function render() {
  closeActions();
  results.replaceChildren();
  const detail = byId('detail');
  detail.replaceChildren();
  if (!lastScan) return;
  const needle = byId('query').value.trim().toLowerCase();
  const field = byId('narrow').value;
  visible = lastScan.references.filter(ref => matchesFilter(ref, filter) && matchesFilter(ref, field) &&
    (!needle || ref.text.toLowerCase().includes(needle) || String(ref.reference_number) === needle));
  page = Math.min(page, Math.max(0, Math.ceil(visible.length / pageSize) - 1));
  const first = page * pageSize;
  const rows = visible.slice(first, first + pageSize);
  const current = rows.find(r => r.reference_number === activeReference) || rows[0];
  activeReference = current?.reference_number;
  byId('page-back').disabled = !first;
  byId('page-next').disabled = first + pageSize >= visible.length;
  byId('queue-count').textContent = rows.length ? (first + 1) + '–' + (first + rows.length) +
    ' of ' + visible.length : 'No matches';
  if (inTable()) {
    renderTable(rows);
    return;
  }
  if (!current) {
    const target = isBrowser ? detail : element('li', null, 'empty');
    target.append(element('h2', 'No matching references'), element('p', 'Try a different filter or search.'),
      control('Clear filters', () => { resetView(); renderSummary(); render(); browseList(true); byId('query').focus(); }));
    if (!isBrowser) {
      results.append(target);
      browseList(true);
    }
    return;
  }
  rows.forEach((ref, index) => {
    const li = element('li');
    const box = ref.extraction?.glassbox;
    const title = ref.extraction?.fields.title || ref.text;
    const select = control('', () => openReference(first + index));
    select.id = 'ref-' + ref.reference_number;
    if (isBrowser && box?.operations.some(o => o.selected)) select.dataset.selected = 'true';
    if (ref === current) select.setAttribute('aria-current', 'true');
    const meta = element('span', 'Ref. ' + ref.reference_number, 'meta');
    const label = ref.done ? 'Reviewed' : ref.protected ? 'Read only' :
      ref.extractionFailed || ref.extraction?.extraction_error ? 'Incomplete' :
      ref.citationIssue ? 'Check citation' : ref.repeat || ref.similar ? 'Possible duplicate' :
      reviewRoute(ref) === 'verify-only' ? 'Verify only' : box?.needs_review ? 'Editorial' :
      ref.findings.length || box?.operations.some(o => o.change) ? 'Changes' : 'Clear';
    meta.append(element('span', label, ref.done || label === 'Clear' ? 'ok' : label === 'Changes' ? 'actionable' : 'attention'));
    select.append(meta, element('span', title, 'ref-title'));
    li.append(select);
    results.append(li);
  });
  renderDetail(current, visible.indexOf(current));
  const active = byId('ref-' + activeReference);
  if (active.offsetTop < results.scrollTop ||
      active.offsetTop + active.offsetHeight > results.scrollTop + results.clientHeight) {
    results.scrollTop = active.offsetTop;
  }
}

function transformed(ref) {
  const chars = Array.from(ref.text);
  const changes = (ref.extraction?.glassbox.operations || []).filter(op => op.selected)
    .map(op => op.change).sort((a,b) => a.start - b.start);
  const parts = [];
  function original(start, end) {
    for (let i = start; i < end; i++) {
      if (i + 1 === end || ref.italics?.[i] !== ref.italics?.[i + 1]) {
        parts.push({text: chars.slice(start, i + 1).join(''), italic: ref.italics?.[i]});
        start = i + 1;
      }
    }
  }
  let offset = 0;
  for (const change of changes) {
    if (change.start < offset) throw new Error('Overlapping changes. Select one edit at a time.');
    original(offset, change.start);
    parts.push({text: change.replacement ?? chars.slice(change.start, change.end).join(''),
      italic: change.url ? false : change.italic ?? ref.italics?.[change.start], changed: true});
    offset = change.end;
  }
  original(offset, chars.length);
  return parts;
}

function preview(ref) {
  const area = byId('preview');
  area.replaceChildren();
  const parts = transformed(ref);
  if (!parts.some(p => p.changed) || !isBrowser) {
    const plan = ref.extraction?.plan;
    if (!plan?.changes || ref.protected) return;
    if (ref.extraction.glassbox.operations.some(op => op.manual_only)) {
      if (editable(ref).length) area.append(element('h3', 'Eligible edits only', 'caption'), partText(ref, true));
      return;
    }
    area.append(element('h3', 'Proposed reference', 'caption'));
    const text = element('p', null, 'citation');
    const chars = Array.from(plan.text);
    let offset = 0;
    for (const [start, end] of plan.italic_spans) {
      text.append(chars.slice(offset, start).join(''), element('em', chars.slice(start, end).join('')));
      offset = end;
    }
    text.append(chars.slice(offset).join(''));
    area.append(text);
    return;
  }
  area.append(element('h3', 'Selected changes', 'caption'));
  const text = element('p', null, 'citation');
  for (const part of parts) {
    const node = element(part.italic ? 'em' : 'span', part.text, part.changed ? 'changed' : '');
    text.append(node);
  }
  area.append(text);
}

// Offsets from the engine count Unicode characters. Keep the original italic runs.
function highlightOriginal(ref, op) {
  const original = byId('detail').querySelector('.compare > :first-child .citation');
  if (!original) return;
  const anchor = op?.edit?.before;
  const start = anchor ? Array.from(ref.text.slice(0, ref.text.indexOf(anchor))).length : op?.start;
  const end = anchor ? start + Array.from(anchor).length : op?.end;
  let offset = 0;
  for (const run of original.children) {
    const chars = Array.from(run.textContent);
    const a = Math.max(0, start - offset), b = Math.min(chars.length, end - offset);
    if (a < b) {
      run.replaceChildren(chars.slice(0, a).join(''), element('mark', chars.slice(a, b).join('')),
        chars.slice(b).join(''));
    } else if (run.childElementCount) run.textContent = chars.join('');
    offset += chars.length;
  }
}

function operationLine(ref, op) {
  const line = element('div', null, 'operation');
  line.operation = op;
  const illuminate = () => highlightOriginal(ref, op);
  line.onfocusin = line.onpointerenter = illuminate;
  line.onpointerleave = line.onfocusout = () => {
    if (!line.matches(':focus-within, :hover')) highlightOriginal(ref);
  };
  const message = element('span', null, 'description');
  const wording = {auto: 'Safe punctuation', approve: 'Approval required',
    preview: op.change ? 'Approval required' : 'Preview only', review: 'Manual check'};
  const finding = ref.findings.find(f => f.rule_id === op.rule && f.start === op.start);
  message.append(element('strong', finding?.message || op.reason));
  if (finding && finding.message !== op.reason && !op.rule.endsWith('_ITALICS')) {
    message.append(element('p', op.reason, 'hint'));
  }
  if (op.edit || op.replacement != null) {
    const diff = element('p', null, 'diff');
    diff.append(element('del', op.edit?.before ?? (op.original || 'Missing')), ' → ',
      element('ins', (op.edit?.after ?? op.replacement) || 'Remove'));
    message.append(diff);
  } else if (op.original) message.append(element('p', '“' + op.original + '”', 'snippet'));
  if (!op.change && finding?.suggestion) message.append(element('p', finding.suggestion, 'hint'));
  const manual = op.manual_only || (op.action === 'approve' && !op.change);
  const verifiedField = {
    VERIFIED_AUTHORS: 'author names',
    VERIFIED_TITLE: 'title',
    VERIFIED_YEAR: 'year',
    VERIFIED_CONFERENCE: 'conference name',
    DOI_REPLACE: 'verified DOI',
    VERIFIED_JOURNAL: 'journal name',
    VERIFIED_NUMBERS: 'volume and issue',
    VERIFIED_LOCATOR: op.reason.includes('article number') ? 'article number' : 'pages',
  }[op.rule];
  if (verifiedField && op.change) message.append(element('small', 'Source: ' + op.source));
  if (op.change?.previous_url) message.append(element('p', 'Current target · ' + op.change.previous_url, 'hint'));
  message.append(element('small', manual || ref.protected ? 'Edit manually in Word' : wording[op.action]));
  if (isBrowser && editable(ref).includes(op)) {
    const label = element('label');
    const input = element('input');
    input.type = 'checkbox';
    input.checked = Boolean(op.selected);
    input.addEventListener('change', () => {
      remember();
      clearFeedback();
      picks.delete(op);
      op.selected = input.checked;
      try { preview(ref); }
      catch (error) {
        op.selected = input.checked = false;
        byId('export-status').textContent = error.message;
      }
      updateSelection();
      reviewActions(byId('detail'), ref, visible.indexOf(ref));
      if (byId('narrow').value === 'selected' && !op.selected) {
        render();
        (byId('current') || byId('narrow')).focus();
      }
    });
    label.append(input, message);
    line.append(label);
  } else {
    line.append(message);
    if (!isBrowser && editable(ref).includes(op)) {
      const label = verifiedField ? 'Apply ' + verifiedField :
        op.change.italic != null ? 'Apply formatting' : 'Apply fix';
      line.append(control(label,
        () => applyWordOperation(ref, op)));
    }
  }
  return line;
}

function fieldEvidence(extraction) {
  const panel = element('details', null, 'evidence');
  panel.append(element('summary', 'Field evidence'));
  const list = element('dl');
  for (const [key, status] of Object.entries(extraction.glassbox.evidence)) {
    const value = extraction.fields[key];
    const row = element('div');
    row.append(element('dt', fieldLabels[key] || key));
    const cell = element('dd', value?.length ? fieldValue(value) : '—');
    const agreed = extraction.agreement?.[key];
    const note = agreed === true ? ' · Both parsers agree' :
      agreed === false ? ' · Parsers differ' :
      extraction.from_print?.includes(key) ? ' · Local parser' : '';
    cell.append(element('small', status.replaceAll('_', ' ') + note));
    if (agreed === false) {
      cell.append(element('p', 'Local · ' + fieldValue(extraction.reader.fields[key])),
        element('p', 'GROBID · ' + fieldValue(extraction.grobid[key])));
    }
    row.append(cell);
    list.append(row);
  }
  panel.append(list);
  const decisions = extraction.glassbox.operations.filter(op => op.change);
  if (decisions.length) {
    panel.append(element('h3', 'Edit evidence'));
    for (const op of decisions) panel.append(element('p',
      op.rule.replaceAll('_', ' ').toLowerCase() + ' · ' + op.source + ' · ' + op.confidence + ' confidence', 'hint'));
  }
  if (extraction.reader?.notes.length) panel.append(element('p', 'Parser notes · ' + extraction.reader.notes.join(', ')));
  if (extraction.reader?.fields.source) panel.append(element('p', 'Source · ' + extraction.reader.fields.source));
  if (extraction.reader?.fields.location) panel.append(element('p', 'Location · ' + extraction.reader.fields.location));
  for (const op of extraction.glassbox.operations.filter(op => ['skip', 'linked'].includes(op.action))) {
    panel.append(element('p', op.reason, 'hint'));
  }
  return panel;
}

function publicationEvidence(verify, ref) {
  const row = ref.extraction;
  const notices = (host, result) => {
    for (const notice of result?.notices || []) {
      host.append(element('p', [notice.label, notice.source, notice.date, notice.doi].filter(Boolean).join(' · '), 'notice'));
    }
  };
  notices(verify, row.publication);
  if (row.publication?.status === 'none_reported') {
    verify.append(element('p', 'No retraction notice reported by Crossref. Coverage can be incomplete.', 'hint'));
  } else if (row.publication?.status === 'unavailable' && row.fields?.doi) {
    verify.append(element('p', 'Retraction check unavailable.', 'hint'));
  }
  if (!row.candidates?.length) return;
  const panel = element('details', null, 'candidate-panel');
  panel.append(element('summary', 'Compare DOI candidates (' + row.candidates.length + ')'),
    element('p', ref.text, 'citation'),
    element('p', 'Record a preference for review. This does not insert or verify a DOI.', 'hint'));
  const group = element('div', null, 'candidate-grid');
  function choice(value, title) {
    const label = element('label');
    const radio = element('input');
    radio.type = 'radio';
    radio.name = 'candidate';
    radio.checked = (ref.preference || '') === value;
    radio.onchange = () => { remember(); ref.preference = value; };
    label.append(radio, title);
    return label;
  }
  for (const c of row.candidates) {
    const card = element('section');
    card.append(choice(c.doi, c.doi), element('strong', c.title || 'Title unavailable'),
      element('p', [c.authors.join(', '), c.year, c.venue, c.volume, c.issue, c.pages].filter(Boolean).join(' · ')),
      element('small', c.supported ? 'Publication details agree' :
        c.identity ? 'Title, authors and year agree. Check source details.' : 'Identity not confirmed'));
    notices(card, c.publication);
    group.append(card);
  }
  const note = element('input');
  note.type = 'text';
  note.value = ref.rationale || '';
  note.maxLength = 400;
  note.placeholder = 'Reason for this choice (optional)';
  note.setAttribute('aria-label', 'Reason for DOI preference');
  let editing = false;
  note.onblur = () => { editing = false; };
  note.oninput = () => {
    if (!editing) remember();
    editing = true;
    ref.rationale = note.value;
    checkpoints.changed();
  };
  panel.append(group, choice('', 'Leave unresolved'), note);
  verify.append(panel);
}

function renderDetail(ref, index) {
  const detail = byId('detail');
  const extraction = ref.extraction;
  const box = extraction?.glassbox;
  const head = element('div', null, 'row entry-nav');
  const heading = element('h2', 'Reference ' + ref.reference_number);
  heading.tabIndex = -1;
  heading.id = 'current';
  const previous = control(isBrowser ? '‹ Previous' : '‹', () => openReference(index-1));
  const next = control(isBrowser ? 'Next ›' : '›', () => openReference(index+1));
  previous.setAttribute('aria-label', 'Previous reference');
  next.setAttribute('aria-label', 'Next reference');
  previous.disabled = index === 0;
  next.disabled = index + 1 >= visible.length;
  head.append(heading, previous, next, referenceActions(ref, detail));
  const back = control('Back to list', () => byId('ref-' + activeReference).focus(), 'link back');
  if (isBrowser) detail.append(back);
  detail.append(head);
  const layout = extraction?.plan?.template;
  const type = layout && layout !== 'unknown' ? layout :
    ref.reference_type === 'unknown' ? extraction?.reader?.kind || 'unknown' : ref.reference_type;
  const hint = ref.reference_type_source === 'ml' ? ' · ML suggestion' :
    ref.reference_type === 'unknown' && type !== 'unknown' ? ' · Parser suggestion' : '';
  const info = element('div', null, 'row entry-info');
  info.append(element('span', type + hint, 'type'));
  const state = ref.extractionFailed || extraction?.extraction_error ? 'Incomplete' :
    ref.done ? 'Reviewed' : reviewRoute(ref) === 'verify-only' ? 'Verify' :
    box?.needs_action || ref.findings.length ? 'Needs action' : 'Clear';
  info.append(element('span', state, 'status-pill ' + (state === 'Clear' || state === 'Reviewed' ? 'ok' : 'attention')));
  if (!isBrowser) info.append(element('span', lastScan.engine, 'hint'));
  detail.append(info);
  const original = element('p', null, 'citation');
  for (const part of transformed({text: ref.text, italics: ref.italics})) {
    original.append(element(part.italic ? 'em' : 'span', part.text));
  }
  const compare = element('div', null, 'compare');
  const source = element('div');
  source.append(element('h3', 'Original', 'caption'), original);
  compare.append(source);
  detail.append(compare);
  if (extraction?.publication?.notices.length) detail.append(element('p',
    'Publication alert · ' + extraction.publication.notices.map(n => n.label).join(', ') + '. See Verification.', 'notice'));
  if (ref.protected) detail.append(element('p', ref.protected, 'notice'));
  else if (ref.barriers?.length) detail.append(element('p', 'Word annotations and fields stay protected. Only separate text can be edited.', 'hint'));
  if (!isBrowser) detail.append(control('Go to reference in Word', () => returnToReference(ref), 'link'));
  const changes = element('div');
  changes.id = 'preview';
  changes.setAttribute('aria-live', 'polite');
  compare.append(changes);
  if (!box) {
    detail.append(element('p', 'Extraction incomplete. Rescan with the local parser.', 'notice'));
    for (const f of ref.findings) detail.append(element('p', f.message));
    return;
  }
  preview(ref);
  reviewActions(detail, ref, index);
  const formatting = element('section', null, 'lane issue-section');
  const ops = box.operations.filter(op => !['linked', 'skip'].includes(op.action));
  const tools = element('div', null, 'row lane-header');
  tools.append(element('h3', 'Suggested changes · ' + ops.length));
  formatting.append(tools);
  const choices = editable(ref);
  if (isBrowser && choices.length > 1) {
    const toggle = control('', () => {
      remember();
      clearFeedback();
      const select = choices.some(op => !op.selected);
      for (const op of choices) {
        picks.delete(op);
        op.selected = select;
      }
      updateSelection();
      render();
      (byId('choose-entry') || byId('current') || byId('narrow')).focus();
    }, 'link');
    toggle.id = 'choose-entry';
    function updateLabel() {
      const all = choices.every(op => op.selected);
      toggle.textContent = all ? 'Deselect all' : 'Select all';
      toggle.setAttribute('aria-label', toggle.textContent + ' proposed edits for this reference');
    }
    formatting.addEventListener('change', updateLabel);
    updateLabel();
    tools.append(toggle);
  }
  if (!ops.length) formatting.append(element('p', 'No formatting changes suggested.', 'ok'));
  for (const op of ops) formatting.append(operationLine(ref, op));
  const verify = element('section', null, 'lane issue-section verification-section');
  const verifyHeading = element('h3', 'Checks · ' + (box.verification.length + Number(Boolean(ref.repeat || ref.similar)) + Number(Boolean(ref.citationIssue))));
  verifyHeading.id = 'verification-heading';
  verifyHeading.tabIndex = -1;
  verify.append(verifyHeading);
  const route = reviewRoute(ref);
  if (route === 'verify-only') {
    verify.append(element('p', 'Verify only · Evidence is incomplete. Check the source or retry verification. This reference is still pending.', 'notice'));
  } else if (route === 'editorial' && box.editorial_reasons?.length) {
    verify.append(element('p', 'Editorial · ' + box.editorial_reasons.join(' · '), 'notice'));
  }
  if (ref.citationIssue) verify.append(element('p', ref.citationIssue, 'attention'));
  if (ref.citations?.length) {
    const list = element('details');
    list.append(element('summary', 'Cited ' + ref.citations.length + ' times'));
    for (const hit of ref.citations) {
      const label = hit.label + ' · Paragraph ' + (hit.paragraph + 1);
      if (isBrowser) list.append(element('p', label));
      else {
        const line = element('p', null, 'citation-navigation');
        line.append(control(label, () => locateCitation(hit), 'link'),
          control('Return to reference', () => returnToReference(ref), 'link'));
        list.append(line);
      }
    }
    verify.append(list);
  }
  if (ref.repeat || ref.similar) {
    const {reason, count, next} = ref.repeat || ref.similar;
    const warning = element('p', ref.similar ? 'Similar title, first author and year. Compare editions or versions. ' :
      reason + ' in ' + count + ' references. Check for a duplicate or a copied identifier. ', 'attention');
    if (ref.similar) warning.append(element('span', ref.similar.title, 'citation'));
    warning.append(control('Compare with reference ' + next, () => {
      if (!visible.some(r => r.reference_number === next)) {
        resetView();
        byId('narrow').value = 'repeats';
        renderSummary();
        render();
      }
      openReference(visible.findIndex(r => r.reference_number === next));
    }, 'link'));
    verify.append(warning);
  }
  const doi = {matched: 'DOI matched', unavailable: extraction.lookup_enabled ? 'DOI metadata unavailable' :
    'DOI not checked offline', no_doi: 'DOI omitted · Optional', uncertain: 'DOI match uncertain',
    conflict: 'DOI conflict'};
  if (extraction.lookup_error === 'unavailable') {
    verify.append(element('p', 'Crossref could not be reached. Rescan to retry verification.', 'attention'));
  } else if (!extraction.lookup_error) {
    verify.append(element('p', extraction.decisions.doi === 'unresolved' ?
      'DOI requires manual review' : extraction.search_status ? 'No DOI printed' : doi[extraction.doi_status], 'hint'));
  }
  for (const task of box.verification) {
    if (task !== 'DOI metadata unavailable') verify.append(element('p', task, 'attention'));
  }
  renderFieldChecks(verify, extraction.review_fields, byId('narrow').value, ref);
  if (extraction.provider_authors?.length) {
    const authors = element('details');
    authors.append(element('summary', 'Crossref authors · ' + extraction.provider_authors.length));
    const list = element('ol');
    for (const author of extraction.provider_authors) {
      list.append(element('li', [author.literal || [author.given, author.family].filter(Boolean).join(' '),
        author.suffix].filter(Boolean).join(', ')));
    }
    authors.append(list);
    verify.append(authors);
  }
  if (extraction.search_status) verify.append(element('p', searchLabel(extraction)));
  compareLibrary(verify, ref);
  publicationEvidence(verify, ref);
  detail.append(formatting, verify, fieldEvidence(extraction));
  for (const f of ref.findings) {
    if (f.markupStatus) detail.append(element('p', f.message + ' · ' + f.markupStatus, 'hint'));
  }
  const footer = element('div', null, 'row footer');
  footer.append(element('span', 'Tracks progress only', 'hint'), control(ref.done ? 'Reopen review' : 'Mark reviewed', () => {
    remember();
    ref.done = !ref.done;
    const next = ref.done && visible.slice(index + 1).find(r => !r.done);
    renderSummary();
    if (next) openReference(visible.indexOf(next));
    else { render(); (byId('current') || byId('narrow')).focus(); }
  }, 'primary'));
  detail.append(footer);
}

byId('query').addEventListener('input', startList);
byId('narrow').addEventListener('change', startList);
function turnPage(direction) {
  if (!inTable()) return openReference((page + direction) * pageSize);
  page += direction;
  activeReference = null;
  render();
  byId('pick-page').focus();
}
byId('page-back').addEventListener('click', () => turnPage(-1));
byId('page-next').addEventListener('click', () => turnPage(1));
