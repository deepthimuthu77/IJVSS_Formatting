// One encrypted checkpoint per original, with independent queues for batch files.
const checkpoints = (() => {
  const slots = new WeakMap();
  const pending = new Set();
  const failed = new Set();
  const row = element('div', null, 'checkpoint row');
  const status = element('span');
  status.setAttribute('role', 'status');
  const quick = control('Quick Save', () => save(true), 'link');
  quick.id = 'quick-save';
  const resume = control('Resume saved review', () => restore(), 'link');
  resume.id = 'resume-local';
  const startOver = control('Use current review', () => {
    const slot = slots.get(lastScan);
    if (slot?.waiting && !working && confirm('Replace your previous encrypted save with this review?')) {
      slot.waiting = false;
      save(true);
    }
  }, 'link');
  row.append(quick, status, resume, startOver);
  byId('review-tools').prepend(row);

  function show(slot) {
    if (!lastScan || slots.get(lastScan) !== slot) return;
    status.textContent = slot.message;
    row.classList.toggle('save-error', failed.has(slot));
    resume.hidden = !slot.waiting || !slot.match;
    startOver.hidden = !slot.waiting;
    quick.hidden = Boolean(slot.waiting);
    quick.disabled = !slot.store;
  }

  function track(slot, work) {
    const task = slot.queue.then(work).catch(e => {
      failed.add(slot);
      slot.message = 'Not saved. ' + (e.name === 'Error' ? e.message : 'Check site storage or save an encrypted file in Session.');
    }).finally(() => {
      pending.delete(task);
      if (slot.queue === task) show(slot);
    });
    slot.queue = task;
    pending.add(task);
  }

  function open() {
    const scan = lastScan;
    if (!scan || !localAccount.user || !scan.references.length) {
      row.hidden = true;
      return;
    }
    row.hidden = false;
    if (slots.has(scan)) return show(slots.get(scan));
    const settings = {engine: scan.engine, count: scan.references.length,
      kind: isBrowser ? (scan.file ? 'Word file' : 'Pasted text') : 'Word document',
      verification: online.checked ? (searchTitles.checked ? 'DOI and title search' : 'DOI verification') : 'Offline',
      citations: byId('check-body').checked && (!isBrowser || Boolean(scan.file))};
    const slot = {queue: Promise.resolve(), settings, message: 'Checking local saves…'};
    slots.set(scan, slot);
    show(slot);
    const plan = decisionHash(scan);
    track(slot, async () => {
      slot.plan = await plan;
      slot.store = await localAccount.user.review(await sourceHash(scan), slot.plan);
      const old = slot.store.previous;
      slot.waiting = Boolean(old);
      slot.match = old && old.plan === slot.plan && validateState(old.state, scan);
      slot.message = !old ? 'Autosave on' : slot.match ?
        'Saved locally · ' + new Date(old.when).toLocaleString() + ' · ' +
        old.state.rows.filter(r => r.done).length + ' reviewed. Autosave paused.' :
        'Evidence or proposals changed. Autosave paused. Check your original settings before replacing the save.';
    });
  }

  function save(explicit = false) {
    const scan = lastScan;
    const slot = scan && slots.get(scan);
    if (!slot || slot.waiting || (explicit && working)) return;
    const state = snapshot();
    slot.message = 'Saving…';
    show(slot);
    track(slot, async () => {
      if (slot.waiting || !slot.store) return;
      if (explicit) await validateCurrentWord(scan);
      const when = await slot.store.save(state, slot.settings);
      failed.delete(slot);
      slot.message = 'Saved locally · ' + new Date(when).toLocaleTimeString();
    });
  }

  async function restore() {
    const scan = lastScan;
    const slot = slots.get(scan);
    if (!slot?.waiting || !slot.match || working) return;
    const old = slot.store.previous;
    if (snapshot().rows.length && !confirm('Replace the current decisions with the saved review?')) return;
    try {
      await validateCurrentWord(scan);
      if (scan !== lastScan || working || !slot.waiting) return;
      if (await decisionHash(scan) !== old.plan || !validateState(old.state, scan)) {
        throw new Error('Review evidence changed. Rescan the original with the same settings.');
      }
      if (scan !== lastScan || working || !slot.waiting) return;
      slot.waiting = false;
      remember();
      restoreReview(old.state, true);
      feedback('Saved review restored. Confirm any restored picks in Table before applying them.');
    } catch (e) {
      slot.message = e.message;
      show(slot);
    }
  }

  let scheduled;
  function changed() {
    const scan = lastScan;
    if (!scan || scheduled === scan) return;
    scheduled = scan;
    queueMicrotask(() => {
      scheduled = null;
      if (scan === lastScan) save();
    });
  }

  window.addEventListener('beforeunload', event => {
    if (!pending.size && !failed.size) return;
    event.preventDefault();
    event.returnValue = true;
  });
  return {open, changed, async confirmExit() {
    await Promise.all([...pending]);
    if (!confirm(failed.size ? 'Some changes are unsaved. Cancel and use Session to export a backup, or sign out and lose those changes.' :
      'Close this workspace? Keep your original and download any edited copies first.')) return false;
    failed.clear();
    return true;
  }};
})();
