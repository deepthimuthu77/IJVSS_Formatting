// History is per scan, in memory. Portable files contain decisions and fingerprints only.
const histories = new WeakMap();
const sessionDialog = byId('session-dialog');
const sessionStatus = byId('session-status');

function snapshot() {
  const rows = [];
  for (const ref of lastScan.references) {
    const selected = [], draft = [];
    editable(ref).forEach((op, i) => {
      if (op.selected) selected.push(i);
      else if (picks.has(op)) draft.push(i);
    });
    if (ref.done || selected.length || draft.length || ref.preference || ref.rationale) {
      rows.push({n: ref.reference_number, done: Boolean(ref.done), selected, draft,
        preference: ref.preference || '', note: ref.rationale || ''});
    }
  }
  return {rows, current: activeReference || 1, table: inTable()};
}

function historyForScan() {
  if (!histories.has(lastScan)) histories.set(lastScan, {past: [], future: []});
  return histories.get(lastScan);
}

function remember() {
  if (!lastScan) return;
  checkpoints.changed();
  const history = historyForScan();
  history.past.push(snapshot());
  if (history.past.length > 50) history.past.shift();
  history.future.length = 0;
  historyButtons();
}

function historyButtons() {
  if (!lastScan) return;
  const {past, future} = historyForScan();
  byId('undo-review').disabled = !past.length;
  byId('redo-review').disabled = !future.length;
}

function restoreReview(state, external = false) {
  const saved = new Map(state.rows.map(r => [r.n, r]));
  for (const ref of lastScan.references) {
    const row = saved.get(ref.reference_number);
    ref.done = Boolean(row?.done);
    ref.preference = row?.preference || '';
    ref.rationale = row?.note || '';
    editable(ref).forEach((op, i) => {
      const approved = row?.selected.includes(i);
      op.selected = Boolean(approved && !external);
      if (row?.draft.includes(i) || (approved && external)) picks.add(op);
      else picks.delete(op);
    });
  }
  resetView();
  activeReference = state.current;
  page = Math.floor((activeReference - 1) / pageSize);
  setTable(state.table);
  renderSummary();
  render();
  if (!inTable()) focusReference(visible[activeReference - 1]);
  checkpoints.changed();
}

function rewind(from, to) {
  if (!lastScan || working) return;
  const history = historyForScan();
  if (!history[from].length) return;
  history[to].push(snapshot());
  restoreReview(history[from].pop());
  feedback(from === 'past' ? 'Review decision undone.' : 'Review decision restored.');
}

byId('undo-review').onclick = () => rewind('past', 'future');
byId('redo-review').onclick = () => rewind('future', 'past');
byId('open-session').onclick = () => {
  sessionStatus.textContent = '';
  byId('session-code').value = '';
  byId('file-password').value = '';
  historyButtons();
  sessionDialog.showModal();
};
byId('close-session').onclick = () => sessionDialog.close();
sessionDialog.onclose = () => { byId('file-password').value = ''; };

async function fingerprint(data) {
  const bytes = data instanceof ArrayBuffer ? data : new TextEncoder().encode(JSON.stringify(data));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}

async function sourceHash(scan) {
  if (scan.file) return fingerprint(await scan.file.arrayBuffer());
  return fingerprint([isBrowser ? 'text' : 'word', scan.body,
    scan.references.map(r => [r.paragraph_index, r.text, r.italics, r.links])]);
}

async function decisionHash(scan) {
  return fingerprint(scan.references.map(r => [editable(r).map(o => [o.rule, o.change]),
    r.extraction?.glassbox?.verification, r.extraction?.publication,
    r.extraction?.candidates?.map(c => c.doi), r.citationIssue, r.repeat, r.similar?.next]));
}

async function validateCurrentWord(scan) {
  if (isBrowser) return;
  const live = await Word.run(readReferences);
  if (scan.references.some(ref => {
    const entry = live[ref.paragraph_index];
    if (!entry || entry.text.trim() !== ref.text || JSON.stringify(entry.links) !== JSON.stringify(ref.links)) return true;
    const start = Array.from(entry.text).length - Array.from(entry.text.trimStart()).length;
    return JSON.stringify(entry.italics.slice(start, start + Array.from(ref.text).length)) !== JSON.stringify(ref.italics);
  }) || live.filter(p => p?.text?.trim()).length !== scan.references.length ||
      JSON.stringify(live.body) !== JSON.stringify(scan.body)) {
    throw new Error('Word changed. Rescan before saving or resuming.');
  }
}

function validateState(state, scan) {
  const refs = scan.references;
  const seen = new Set();
  if (!state || !Array.isArray(state.rows) || state.rows.length > refs.length ||
      typeof state.table !== 'boolean' || !Number.isInteger(state.current) || !refs[state.current - 1]) return false;
  return state.rows.every(row => {
    if (!row || !Number.isInteger(row.n) || !refs[row.n - 1] || seen.has(row.n) ||
        typeof row.done !== 'boolean' || typeof row.note !== 'string' || row.note.length > 400 ||
        typeof row.preference !== 'string' || !Array.isArray(row.selected) || !Array.isArray(row.draft)) return false;
    seen.add(row.n);
    const ref = refs[row.n - 1];
    if (row.preference && !ref.extraction?.candidates?.some(c => c.doi === row.preference)) return false;
    const choices = editable(ref);
    const indexes = row.selected.concat(row.draft);
    return indexes.length <= choices.length && new Set(indexes).size === indexes.length &&
      indexes.every(i => Number.isInteger(i) && Boolean(choices[i]));
  });
}

async function sessionAction(action) {
  const scan = lastScan;
  if (!scan || working || sessionDialog.dataset.busy) return;
  sessionDialog.dataset.busy = 'yes';
  sessionStatus.textContent = 'Checking the source and current proposals…';
  try {
    await validateCurrentWord(scan);
    const source = await sourceHash(scan);
    const plan = await decisionHash(scan);
    if (scan === lastScan && sessionDialog.open) await action(scan, source, plan);
  } catch (e) {
    sessionStatus.textContent = e instanceof SyntaxError ? 'Choose a valid RefLint review file.' : e.message;
  } finally {
    delete sessionDialog.dataset.busy;
  }
}

byId('save-session').onclick = () => sessionAction(async (scan, source, plan) => {
  const password = byId('file-password').value;
  if (password.trim().length < 12) throw new Error('Choose a file password with at least 12 characters.');
  const box = await localVault.protect(password, 'reflint-review-2', {source, plan, state: snapshot()});
  if (!sessionDialog.open || scan !== lastScan) return;
  const json = JSON.stringify({format: 'reflint-review-2', ...box});
  if (json.length > 8000000) throw new Error('Review exceeds the 8 MB portable file limit. Use Quick Save instead.');
  byId('session-code').value = json;
  const file = new Blob([json], {type: 'application/json'});
  const url = URL.createObjectURL(file);
  const link = element('a');
  link.href = url;
  link.download = 'RefLint-review.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  sessionStatus.textContent = 'Review prepared. If downloads are blocked, copy the recovery text below.';
});

function resumeSession(read) {
  return sessionAction(async (scan, source, plan) => {
    const json = await read();
    if (!sessionDialog.open || scan !== lastScan) return;
    let file = JSON.parse(json);
    if (file?.format === 'reflint-review-2') {
      try { file = await localVault.unlock(byId('file-password').value, file.format, file); }
      catch { throw new Error('Wrong file password or damaged review file.'); }
      if (!sessionDialog.open || scan !== lastScan) return;
    } else if (file?.format !== 'reflint-review-1') throw new Error('Choose a valid RefLint review file.');
    if (file.source !== source) {
      throw new Error('Different source. Scan the original file or text with the same citation settings.');
    }
    if (file.plan !== plan) throw new Error('Proposals or evidence changed. Review the fresh scan instead.');
    if (!validateState(file.state, scan)) throw new Error('Invalid review decisions. No selections changed.');
    remember();
    sessionDialog.close();
    restoreReview(file.state, true);
    const batch = selectedBatch(scan.references);
    feedback('Review restored.' + (batch.length ? ' Check ' + counts(batch) + ' in Table before approving.' : ''));
  });
}

byId('load-session').onchange = event => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file) return;
  if (file.size > 8000000) {
    sessionStatus.textContent = 'Choose a review file up to 8 MB.';
    return;
  }
  resumeSession(() => file.text());
};
byId('restore-code').onclick = () => resumeSession(() => byId('session-code').value);
