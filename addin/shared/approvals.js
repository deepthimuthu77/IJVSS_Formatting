// Table picks are provisional. Browser approvals are selections for a new copy.
const picks = new WeakSet();
const tablePanel = byId('table-panel');
const reviewDialog = byId('approval-dialog');
let confirmedBatch = null;
let navigation = 0;

function inTable() {
  return !tablePanel.hidden;
}

function setTable(enabled) {
  tablePanel.hidden = !enabled;
  byId('review-tools').classList.toggle('tabular', enabled);
  byId('table-view').setAttribute('aria-pressed', String(enabled));
  byId('focus-view').setAttribute('aria-pressed', String(!enabled));
  if (!isBrowser) {
    byId('browse').setAttribute('aria-expanded', 'false');
    byId('browse').setAttribute('aria-label', 'List of references');
    byId('queue').hidden = summary.hidden = !enabled;
  }
  byId('detail').hidden = results.hidden = enabled;
  if (!enabled) byId('edit-rows').replaceChildren();
}

function changeView(enabled) {
  setTable(enabled);
  render();
  if (!enabled && byId('current')) focusReference(visible.find(r => r.reference_number === activeReference));
}

byId('table-view').onclick = () => changeView(true);
byId('focus-view').onclick = () => changeView(false);

function clearFeedback() {
  const bar = byId('review-feedback');
  bar.hidden = true;
  bar.replaceChildren();
}

function feedback(message, undo) {
  const bar = byId('review-feedback');
  bar.classList.toggle('warning', /^(No edits|Check |Word could)/.test(message));
  bar.replaceChildren(element('span', message));
  if (undo) bar.append(control('Undo approval', () => {
    remember();
    undo();
    clearFeedback();
    renderSummary();
    render();
    byId(inTable() ? 'table-view' : 'current')?.focus();
  }, 'link'));
  bar.hidden = false;
}

function editable(ref) {
  if (ref.protected || ref.extractionFailed || ref.extraction?.extraction_error) return [];
  return (ref.extraction?.glassbox?.operations || []).filter(op =>
    op.change && !op.manual_only && ['auto', 'approve', 'preview'].includes(op.action) &&
    (!isBrowser || !lastScan.file || op.receipt));
}

function available(ref) {
  return editable(ref).filter(op => !op.selected);
}

function selectedBatch(refs) {
  return refs.map(ref => ({ref, ops: available(ref).filter(op => picks.has(op))}))
    .filter(entry => entry.ops.length);
}

function counts(batch) {
  const n = batch.reduce((sum, entry) => sum + entry.ops.length, 0);
  return n + (n === 1 ? ' edit' : ' edits') + ' in ' + batch.length +
    (batch.length === 1 ? ' reference' : ' references');
}

function partText(ref, proposed) {
  const box = element('div', null, 'table-text');
  if (proposed && editable(ref).length) {
    const parts = transformed({...ref, extraction: {glassbox: {
      operations: editable(ref).map(op => ({...op, selected: true}))
    }}});
    for (const p of parts) box.append(element(p.italic ? 'em' : 'span', p.text, p.changed ? 'changed' : ''));
  } else if (proposed) {
    box.append(element('span', ref.protected ? 'Read only' : 'No eligible edits', 'hint'));
  } else {
    for (const p of transformed({text: ref.text, italics: ref.italics})) {
      box.append(element(p.italic ? 'em' : 'span', p.text));
    }
  }
  return box;
}

function checkState(input, ops) {
  const n = ops.filter(op => picks.has(op)).length;
  input.disabled = ops.length === 0;
  input.checked = n > 0 && n === ops.length;
  input.indeterminate = n > 0 && n !== ops.length;
}

function pick(ops, value, record = true) {
  if (record) remember();
  for (const op of ops) {
    if (value) picks.add(op);
    else picks.delete(op);
  }
  updatePicks();
}

function updatePicks() {
  const currentPage = visible.slice(page * pageSize, (page + 1) * pageSize);
  checkState(byId('pick-page'), currentPage.flatMap(available));
  for (const [index, tr] of Array.from(byId('edit-rows').children).entries()) {
    const ops = available(currentPage[index]);
    checkState(tr.querySelector('.row-pick'), ops);
    tr.classList.toggle('picked', ops.some(op => picks.has(op)));
    tr.querySelectorAll('.edit-pick').forEach((input, i) => { input.checked = picks.has(ops[i]); });
  }
  const batch = selectedBatch(visible);
  const hidden = selectedBatch(lastScan.references).length - batch.length;
  byId('picked').textContent = counts(batch) + (hidden ? ' · ' + hidden + ' hidden, excluded' : '');
  byId('confirm-picks').disabled = batch.length === 0;
  byId('unpick').disabled = batch.length === 0 && !hidden;
  const total = visible.filter(ref => available(ref).length).length;
  byId('pick-filtered').textContent = 'Select filtered (' + total + ')';
  byId('pick-filtered').disabled = !total;
}

function checkbox(name, handler, style) {
  const input = element('input', null, style);
  input.type = 'checkbox';
  input.setAttribute('aria-label', name);
  input.onchange = () => handler(input.checked);
  return input;
}

function editDescription(op) {
  const group = element('span', op.reason);
  const before = op.edit?.before ?? op.original;
  const after = op.edit?.after ?? op.change.replacement;
  const line = element('span', null, 'diff');
  if (after != null) {
    line.append(element('del', before || 'Missing'), ' → ', element('ins', after || 'Remove'));
  } else if (before) line.append(element(op.change.italic ? 'em' : 'span', before));
  group.append(line);
  if (op.change.previous_url) group.append(element('small', 'Current link · ' + op.change.previous_url));
  if (op.change.url) group.append(element('small', 'New link · ' + op.change.url));
  return group;
}

function renderTable(rows) {
  const body = byId('edit-rows');
  body.replaceChildren();
  byId('table-empty').hidden = Boolean(rows.length);
  for (const [i, ref] of rows.entries()) {
    const tr = element('tr');
    const num = ref.reference_number;
    const ops = available(ref);
    const box = ref.extraction?.glassbox;
    const pending = box?.verification.length || 0;
    const col = element('td');
    col.append(checkbox('Select reference ' + num, on => pick(ops, on), 'row-pick'));
    const name = element('th');
    name.scope = 'row';
    const open = control('Ref. ' + num + ' ↗', () => openReference(page * pageSize + i), 'link');
    open.setAttribute('aria-label', 'Ref. ' + num + ' · Review reference ' + num);
    name.append(open, referenceActions(ref, tr), element('small', ref.extraction?.plan?.template || ref.reference_type, 'type'));
    const before = element('td'), after = element('td'), decisions = element('td');
    before.append(partText(ref, false));
    after.append(partText(ref, true));
    if (ops.length) {
      const detail = element('details');
      detail.append(element('summary', ops.length + (ops.length === 1 ? ' edit' : ' edits')));
      for (const op of ops) {
        const label = element('label');
        label.append(checkbox('Reference ' + num + ' · ' + op.reason, on => pick([op], on), 'edit-pick'),
          editDescription(op));
        detail.append(label);
      }
      decisions.append(detail);
    }
    for (const notice of ref.extraction?.publication?.notices || []) decisions.append(element('small', notice.label, 'attention'));
    if (ref.citationIssue) decisions.append(element('small', ref.citationIssue, 'attention'));
    if (ref.similar) decisions.append(element('small', 'Similar · Ref. ' + ref.similar.next, 'attention'));
    if (ref.repeat) decisions.append(element('small', ref.repeat.reason + ' · Ref. ' + ref.repeat.next, 'attention'));
    const approved = editable(ref).length - ops.length;
    const route = reviewRoute(ref);
    if (route) decisions.append(element('small', route === 'editorial' ? 'Editorial' : 'Verify only', 'attention'));
    if (approved) decisions.append(element('small', approved + ' approved', 'ok'));
    if (ref.protected || ref.extractionFailed || ref.extraction?.extraction_error) {
      decisions.append(element('small', ref.protected ? 'Protected' : 'Incomplete', 'attention'));
    } else if (pending || box?.operations.some(op => op.manual_only || op.action === 'review' || (op.action === 'approve' && !op.change))) {
      decisions.append(element('small', pending ? 'Verify · ' + pending : 'Manual check', 'attention'));
    } else if (!ops.length && !approved && !ref.repeat && !ref.similar && !ref.citationIssue) decisions.append(element('small', 'Clear', 'ok'));
    tr.append(col, name, before, after, decisions);
    body.append(tr);
  }
  updatePicks();
}

byId('pick-page').onchange = event =>
  pick(visible.slice(page * pageSize, (page + 1) * pageSize).flatMap(available), event.target.checked);
byId('pick-filtered').onclick = () => pick(visible.flatMap(available), true);
byId('unpick').onclick = () => pick(lastScan.references.flatMap(available), false);

function confirmBatch(batch, advance = false) {
  if (!batch.length || working) return;
  confirmedBatch = {batch, advance, scan: lastScan};
  byId('approval-heading').textContent = 'Approve ' + counts(batch) + '?';
  byId('approval-note').textContent = (isBrowser ?
    'These edits will be selected for your download. Your original stays unchanged.' :
    'This writes to your open Word document and rescans it. Keep the pane open to use Revert last edit when available.') +
    ' Unresolved checks stay open.';
  const rows = byId('approval-rows');
  rows.replaceChildren();
  for (const {ref, ops} of batch) {
    const entry = element('details');
    entry.open = batch.length <= 3;
    entry.append(element('summary', 'Reference ' + ref.reference_number + ' · ' + ops.length +
      (ops.length === 1 ? ' edit' : ' edits')));
    for (const op of ops) entry.append(editDescription(op));
    rows.append(entry);
  }
  byId('approve-picks').textContent = isBrowser ? 'Approve for copy' : 'Apply in Word';
  reviewDialog.showModal();
}

byId('confirm-picks').onclick = () => confirmBatch(selectedBatch(visible));
byId('cancel-picks').onclick = () => reviewDialog.close();
reviewDialog.onclose = () => {
  confirmedBatch = null;
  byId('approval-rows').replaceChildren();
};
byId('approve-picks').onclick = async () => {
  const request = confirmedBatch;
  reviewDialog.close();
  if (!request || working || request.scan !== lastScan) return;
  if (isBrowser) approveCopy(request.batch, request.advance);
  else await applyWordBatch(request.batch, request.advance);
};

function approveCopy(batch, advance) {
  remember();
  const ops = batch.flatMap(item => item.ops);
  for (const op of ops) {
    op.selected = true;
    picks.delete(op);
  }
  renderSummary();
  if (advance) stepNext(batch[0].ref);
  else render();
  feedback('Approved ' + counts(batch) + ' for download.', () => {
    for (const op of ops) op.selected = false;
  });
}

function focusReference(ref) {
  if (!ref) return;
  const current = byId('current');
  if (!current) return;
  const ticket = ++navigation;
  current.focus({preventScroll: true});
  const motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (motion && byId('detail').animate) byId('detail').animate([{opacity: .42, transform: 'translateY(7px)'},
    {opacity: 1, transform: 'none'}], {duration: 195, easing: 'ease-out'});
  const top = current.getBoundingClientRect().top;
  if (top < 12 || top > window.innerHeight * .48) {
    current.scrollIntoView({block: 'start', behavior: motion ? 'smooth' : 'instant'});
  }
  if (!isBrowser && !working) {
    const first = available(ref)[0];
    jumpToReference(ref, first?.edit?.before ?? first?.original, ticket).catch(() => {
      if (ticket === navigation) feedback('Word could not locate this reference. Rescan before editing.');
    });
  }
}

function nextPending(ref) {
  const i = visible.indexOf(ref);
  return visible.slice(i + 1).find(item => !item.done && (item.repeat || item.similar || item.citationIssue || available(item).length ||
    item.extraction?.glassbox?.verification.length || item.extraction?.glassbox?.operations.some(op => op.action === 'review')));
}

function stepNext(ref) {
  const next = nextPending(ref);
  if (next) openReference(visible.indexOf(next));
  else {
    render();
    byId('current')?.focus();
  }
}

function reviewActions(detail, ref, index) {
  const row = element('div', null, 'row flow-actions');
  detail.querySelector('.flow-actions')?.remove();
  const ops = available(ref);
  const skip = control('Skip', () => openReference(index + 1), 'link');
  skip.disabled = index + 1 >= visible.length;
  if (ops.length) {
    const label = (isBrowser ? 'Approve ' : 'Apply ') + ops.length +
      (ops.length === 1 ? ' edit' : ' edits') + (nextPending(ref) ? ' & next' : '');
    const approve = control(label, () => {
      const batch = [{ref, ops}];
      if (isBrowser) approveCopy(batch, true);
      else confirmBatch(batch, true);
    }, 'primary');
    approve.title = 'Approve all remaining eligible edits for this reference and continue';
    row.append(approve);
  }
  if (!skip.disabled) row.append(skip);
  if (row.children.length) detail.querySelector('.compare').after(row);
}

byId('review-tools').addEventListener('keydown', e => {
  if (working || e.defaultPrevented || e.ctrlKey || e.metaKey || !e.altKey ||
      e.target.closest('input, select, textarea, [contenteditable]')) return;
  if (!['ArrowRight', 'ArrowLeft'].includes(e.key) || inTable()) return;
  const i = visible.findIndex(r => r.reference_number === activeReference);
  if (i < 0 || byId('detail').hidden) return;
  e.preventDefault();
  openReference(i + (e.key === 'ArrowRight' ? 1 : -1));
});
