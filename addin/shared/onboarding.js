// A tour never initiates a scan or changes the current verification settings.
(() => {
  const steps = [
    ['Prepare your references',
      isBrowser ? 'Choose a Word file or paste one reference per line. You can try five examples at the end.' :
        'Open a copy of your manuscript. Put References on a line of its own, then use one paragraph per entry.',
      'References', 'A. Rao. 2024, Road safety in cities, Transport Dynamics, 15, 12–23.'],
    ['Choose what leaves this device',
      'Start with the local parser. CRF and deep learning require a running GROBID service. ' +
      (isBrowser ? 'Scanning leaves your original unchanged.' :
        'Leave Apply safe punctuation off for a read-only scan. Enabling it edits the open document during scanning.'),
      'Crossref is optional', 'DOI verification sends identifiers. A separate option sends titles when a DOI is missing.'],
    ['Start with Editorial',
      (isBrowser ? 'Use the filters above the results.' : 'Open List to see the filters.') +
      ' Resolve edits and conflicts in Editorial first. Then check the sources in Verify only. Both count toward Needs review.',
      'Verify only', 'A lookup timed out. Retry it before treating the citation as verified.'],
    ['Approve only what you trust',
      (isBrowser ? 'Compare each preview or select changes in Table. Download a copy and inspect it.' :
        'Use Focus to jump to a reference or Table to approve a group. Applying edits changes the open document.') +
      ' Mark reviewed tracks progress only.',
      'Example correction', 'Replace the comma after the year with a full stop.']
  ];
  const launch = byId('start-tour');
  const dialog = element('dialog');
  dialog.id = 'tour';
  dialog.setAttribute('aria-labelledby', 'tour-title');
  const top = element('div', null, 'row');
  const count = element('strong');
  top.append(count, control('Close tour', () => dialog.close(), 'link'));
  const progress = element('progress');
  progress.max = steps.length;
  progress.setAttribute('aria-label', 'Tour progress');
  const title = element('h2');
  title.id = 'tour-title';
  title.tabIndex = -1;
  const body = element('p');
  const example = element('div', null, 'tour-example');
  const actions = element('div', null, 'row');
  let step;
  const back = control('Back', () => show(step - 1));
  const canLoad = () => isBrowser && !byId('filenames').childElementCount &&
    !byId('text').value && !byId('online').checked && engine.value === 'local' && !button.disabled;
  const next = control('Next', () => {
    if (step < steps.length - 1) return show(step + 1);
    dialog.close();
    if (!isBrowser) {
      byId('settings').open = true;
      reveal(engine);
    } else if (canLoad()) {
      byId('example').click();
      reveal(button);
    } else {
      reveal(engine);
    }
  }, 'primary');
  actions.append(back, next);
  dialog.append(top, progress, title, body, example, actions);
  document.body.append(dialog);

  function show(index) {
    step = index;
    const [heading, explanation, label, sample] = steps[index];
    count.textContent = 'Step ' + (index + 1) + ' of ' + steps.length;
    progress.value = index + 1;
    title.textContent = heading;
    title.setAttribute('aria-label', count.textContent + ' · ' + heading);
    body.textContent = explanation;
    example.replaceChildren(element('strong', label), element('div', sample));
    if (index === steps.length - 1) {
      example.append(element('del', '2024,'), ' → ', element('ins', '2024.'));
    }
    back.disabled = index === 0;
    next.textContent = index < steps.length - 1 ? 'Next' :
      !isBrowser ? 'Open settings' : canLoad() ? 'Load example' : 'Return to setup';
    if (!dialog.open) dialog.showModal();
    title.focus();
  }
  launch.onclick = () => show(0);
})();
