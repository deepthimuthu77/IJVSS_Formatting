// Guide real controls. The user owns every scan, approval and download.
(() => {
  const launch = byId('start-tour');
  const card = element('aside');
  card.id = 'walkthrough';
  card.hidden = true;
  card.setAttribute('aria-label', 'Interactive tutorial');
  const title = element('strong');
  const counter = element('span', '', 'tour-step');
  const track = element('div', null, 'tour-track');
  const fill = element('div');
  track.append(fill);
  const veil = element('div', null, 'tour-veil');
  const frame = element('div', null, 'tour-frame');
  veil.hidden = frame.hidden = true;
  veil.setAttribute('aria-hidden', 'true');
  frame.setAttribute('aria-hidden', 'true');
  const text = element('p');
  text.id = 'walkthrough-tip';
  text.setAttribute('role', 'status');
  const action = control('Next', () => advance(), 'primary');
  const end = control('End tutorial', () => stop(), 'link');
  const tools = element('div', null, 'row');
  tools.append(end, action);
  card.append(counter, track, title, text, tools);
  document.body.append(veil, frame, card);

  const webSteps = [
    ['example', 'Load five references', 'Select the highlighted Try an example button. It fills the text box with five sample entries so you can practice without opening a file.'],
    ['scan', 'Check the references', 'Leave the Crossref boxes unchecked. Select Scan references and wait for the results. Scanning leaves the original text unchanged.'],
    ['table-view', 'Compare your results', 'Open Table to see all five rows. Editorial means an edit or conflict needs attention. Verify only means more evidence is needed.'],
    ['pick-filtered', 'Pick several edits at once', 'Choose Select filtered to pick all available edits in these results. You can also pick individual rows.'],
    ['confirm-picks', 'Check your choices', 'Choose Review batch. In the window that opens, compare the original punctuation with each proposed change before you approve.'],
    ['approve-picks', 'Approve the sample edits', 'Choose Approve for copy to include these changes in the download. You can still go back to change your selection.'],
    ['focus-view', 'Inspect a single entry', 'Choose Focus to return to the original and the selected changes.'],
    ['preview', 'Read the preview', 'Look after 2024 in the first reference. You should see a full stop replacing the comma. Green highlights show what will change. Choose Next.', true],
    ['download', 'Save your sample', 'Choose Download text. Your browser will save a real text file, and RefLint will check it again. End the tutorial here if you want to skip the download.'],
    ['inspect-copy', 'Check the result', 'Choose Review the downloaded copy to see which issues remain. In entry 5, the pages run from 95 to 84. Check the source before guessing the correct range.'],
    ['restart', 'Ready for your manuscript', 'Choose Back to input when ready. Leave the sample review, then choose Word documents or replace the examples with your own text.', true]
  ];
  const wordSteps = [
    ['engine', 'Choose your parser', 'This setting controls how RefLint reads the author, year and title. Choose Local to work without Docker. Choose Next to keep going.', true],
    ['online', 'Choose what to share', 'A DOI identifies a publication. Leave this box unchecked to work offline. Checking it sends printed identifiers to Crossref to compare publication details.', true],
    ['auto-minor', 'Protect the original', 'Leave Apply safe punctuation off for a read-only scan. Enabling it writes changes during the scan.', true],
    ['scan', 'Start when ready', 'Use a copy with a References heading and one entry per paragraph. End this tour, then choose Scan references when ready.', true]
  ];
  const steps = isBrowser ? webSteps : wordSteps;
  let index = -1;
  let target;
  let exampleText;
  let previousDescription;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
  let animation, origin, position, started;
  const resize = new ResizeObserver(schedule);

  function schedule() {
    if (target && !animation) animation = requestAnimationFrame(place);
  }

  function anchor() {
    if (!target) return null;
    if (target.id === 'scan' && !target.getClientRects().length) return byId('progress');
    return target.closest('label') || target;
  }

  function place(now) {
    animation = null;
    if (!target || card.parentElement !== document.body) return;
    const node = anchor();
    if (!node?.getClientRects().length) return;
    const {left, top, right, bottom} = node.getBoundingClientRect();
    const w = document.documentElement.clientWidth, h = innerHeight;
    const cw = card.offsetWidth, ch = card.offsetHeight;
    const gap = 30;
    const side = right + gap + cw + 12 <= w ? 'right' : left >= cw + gap + 12 ? 'left' :
      h - bottom >= ch + gap + 12 || h - bottom > top ? 'below' : 'above';
    const x = side === 'right' ? right + gap : side === 'left' ? left - cw - gap : (left + right - cw) / 2;
    const y = side === 'below' ? bottom + gap : side === 'above' ? top - ch - gap : (top + bottom - ch) / 2;
    const goal = [left - 8, top - 8, right + 8, bottom + 8,
      clamp(x, 12, w - cw - 12), clamp(y, 12, h - ch - 12)];
    const progress = origin && !reduced.matches ? clamp((now - started) / 380, 0, 1) : 1;
    position = progress === 1 ? goal : goal.map((v, i) => v + (origin[i] - v) * (1 - progress) ** 3);
    const [l, t, r, b, cx, cy] = position.map(Math.round);
    const radius = Math.min(16, (b - t) / 2, (r - l) / 2);
    // A real opening in the blur keeps the live control crisp and clickable.
    const path = ['M', 0, 0, 'H', w, 'V', h, 'H', 0, 'Z',
      'M', l + radius, t, 'H', r - radius, 'Q', r, t, r, t + radius,
      'V', b - radius, 'Q', r, b, r - radius, b,
      'H', l + radius, 'Q', l, b, l, b - radius,
      'V', t + radius, 'Q', l, t, l + radius, t, 'Z'];
    veil.style.clipPath = 'path(evenodd, "' + path.join(' ') + '")';
    frame.style.transform = 'translate3d(' + l + 'px,' + t + 'px,0)';
    frame.style.width = (r - l) + 'px';
    frame.style.height = (b - t) + 'px';
    card.style.translate = cx + 'px ' + cy + 'px';
    card.dataset.side = side;
    card.style.setProperty('--point-x', clamp((r + l) / 2 - cx, 24, cw - 24) + 'px');
    card.style.setProperty('--point-y', clamp((t + b) / 2 - cy, 24, ch - 24) + 'px');
    veil.hidden = frame.hidden = false;
    if (progress < 1) schedule();
    else origin = null;
  }

  function follow() {
    if (!target) return;
    if (card.parentElement !== document.body) {
      frame.hidden = veil.hidden = true;
      card.style.removeProperty('translate');
      position = null;
      return;
    }
    origin = position;
    started = performance.now();
    resize.observe(card);
    if (anchor()) resize.observe(anchor());
    schedule();
  }

  window.addEventListener('resize', schedule);
  document.addEventListener('scroll', schedule, true);

  function detach() {
    resize.disconnect();
    cancelAnimationFrame(animation);
    animation = null;
    if (!target) return;
    target.classList.remove('tutorial-target');
    if (previousDescription) target.setAttribute('aria-describedby', previousDescription);
    else target.removeAttribute('aria-describedby');
    target = null;
  }

  function stop() {
    const current = target;
    detach();
    index = -1;
    card.hidden = true;
    frame.hidden = veil.hidden = true;
    position = origin = null;
    document.body.classList.remove('learning');
    document.body.append(card);
    if (launch.getClientRects().length) launch.focus({preventScroll: true});
    else if (current?.isConnected) current.focus({preventScroll: true});
  }

  function guide(i) {
    detach();
    if (!steps[i]) return stop();
    index = i;
    const [id, heading, tip, manual] = steps[i];
    target = byId(id);
    if (!target || !target.getClientRects().length || target.disabled) {
      return stop();
    }
    const container = target.closest('dialog') || document.body;
    if (card.parentElement !== container) container.append(card);
    previousDescription = target.getAttribute('aria-describedby');
    target.setAttribute('aria-describedby', [previousDescription, text.id].filter(Boolean).join(' '));
    target.classList.add('tutorial-target');
    counter.textContent = 'Guided tour  ·  ' + (i + 1) + ' of ' + steps.length;
    fill.style.width = (i + 1) * 100 / steps.length + '%';
    title.textContent = heading;
    text.textContent = tip;
    action.hidden = !manual;
    action.textContent = i === steps.length - 1 ? 'Finish' : 'Next';
    card.hidden = false;
    document.body.classList.add('learning');
    follow();
    const current = target;
    requestAnimationFrame(() => {
      if (target !== current) return;
      if (id === 'preview') action.focus({preventScroll: true});
      else current.focus({preventScroll: true});
      current.scrollIntoView({block: 'center', behavior: reduced.matches ? 'instant' : 'smooth'});
    });
  }

  function advance() {
    guide(index + 1);
  }

  launch.onclick = () => {
    if (index >= 0) stop();
    if (isBrowser) {
      if (byId('text').value || byId('filenames').childElementCount || online.checked || byId('library-file').files.length) {
        window.open('/#tutorial', '_blank', 'noopener');
        return;
      }
    } else byId('settings').open = true;
    guide(0);
  };

  document.addEventListener('keydown', e => {
    if (index >= 0 && e.key === 'Escape') stop();
    if (index < 0 || e.key !== 'Tab' || card.parentElement !== document.body) return;
    const items = [anchor()?.id === 'progress' ? byId('cancel') : target, end, action]
      .filter(item => item?.getClientRects().length && !item.disabled && item.tabIndex >= 0);
    e.preventDefault();
    const current = items.indexOf(document.activeElement);
    items[(current + (e.shiftKey ? -1 : 1) + items.length) % items.length].focus();
  });
  document.addEventListener('click', e => {
    if (index < 0 || card.contains(e.target) || launch.contains(e.target)) return;
    if (!isBrowser) {
      if (button.contains(e.target) || byId('open-setup').contains(e.target)) stop();
      return;
    }
    if (byId('restart').contains(e.target) || byId('open-setup').contains(e.target)) return stop();
    if (byId('cancel-picks').contains(e.target)) return guide(4);
    if (button.contains(e.target) && index !== 1) return stop();
    if (!target?.contains(e.target)) return;
    if (index === 0) exampleText = byId('text').value;
    if (index === 1 || index === 8) {
      text.textContent = index === 1 ? 'Scanning the sample…' : 'Checking your download…';
      follow();
      return;
    }
    if (!steps[index][3]) advance();
  });
  if (!isBrowser) return;

  // Leave the walkthrough if the user switches to their own input or another workflow.
  byId('text').addEventListener('input', () => {
    if (index >= 0 && byId('text').value !== exampleText) stop();
  });
  for (const id of ['online', 'files', 'library-file']) {
    byId(id).addEventListener('change', () => { if (index >= 0) stop(); });
  }
  byId('files-tab').addEventListener('click', () => { if (index >= 0) stop(); });
  document.addEventListener('reflint-scan-end', () => {
    if (index !== 1) return;
    if (!lastScan) {
      text.textContent = byId('status').textContent + ' Try scanning again or end the tutorial to change settings.';
      follow();
      return;
    }
    if (lastScan.file || lastScan.references.map(r => r.text).join('\n') !== exampleText) return stop();
    advance();
  });
  document.addEventListener('reflint-export-end', () => {
    if (index !== 8) return;
    if (byId('inspect-copy').hidden) {
      text.textContent = byId('export-status').textContent + ' Retry or choose End tutorial.';
      return;
    }
    advance();
  });
  byId('approval-dialog').addEventListener('close', () => {
    if (index === 5) guide(4);
  });
})();
