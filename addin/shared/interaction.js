// Context actions stay inside the review workspace so busy states also disable them.
const actionsMenu = element('div', null, 'actions-menu');
actionsMenu.id = 'reference-actions';
actionsMenu.setAttribute('role', 'menu');
actionsMenu.hidden = true;
byId('review-tools').append(actionsMenu);
let actionsTrigger, triggerTop;

function closeActions(restore = false) {
  if (!actionsTrigger) return;
  actionsTrigger.setAttribute('aria-expanded', 'false');
  actionsMenu.hidden = true;
  actionsMenu.replaceChildren();
  if (restore) actionsTrigger.focus({preventScroll: true});
  actionsTrigger = null;
}

function reveal(node) {
  if (!node) return;
  const motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  node.focus({preventScroll: true});
  node.scrollIntoView({block: 'center', behavior: motion ? 'smooth' : 'instant'});
}

function copyNotice(message) {
  let notice = byId('copy-notice');
  if (!notice) {
    notice = element('div', null, 'copy-notice');
    notice.id = 'copy-notice';
    notice.setAttribute('role', 'status');
    document.body.append(notice);
  }
  notice.textContent = message;
  clearTimeout(notice.timeout);
  notice.timeout = setTimeout(() => notice.remove(), 3500);
}

function referenceActions(ref, container) {
  const trigger = control('•••', () => openActions(), 'more-actions');
  const title = 'Actions for reference ' + ref.reference_number;
  trigger.title = title;
  trigger.setAttribute('aria-label', title);
  trigger.setAttribute('aria-controls', actionsMenu.id);
  trigger.setAttribute('aria-haspopup', 'menu');
  trigger.setAttribute('aria-expanded', 'false');
  container.oncontextmenu = event => {
    if (event.target.closest('input, select, textarea, a') || !window.getSelection().isCollapsed) return;
    event.preventDefault();
    openActions(event);
  };
  trigger.onkeydown = e => {
    if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault();
      openActions(null, e.key === 'ArrowUp');
    }
  };

  function openActions(event, last = false) {
    const toggled = !event && trigger === actionsTrigger;
    closeActions();
    if (toggled || working) return;
    actionsTrigger = trigger;
    trigger.setAttribute('aria-expanded', 'true');
    actionsMenu.setAttribute('aria-label', title);
    const add = (label, action) => {
      const button = control(label, () => {
        closeActions(true);
        if (!working && lastScan?.references.includes(ref)) action();
      });
      button.setAttribute('role', 'menuitem');
      button.tabIndex = -1;
      actionsMenu.append(button);
    };
    const focus = () => openReference(visible.indexOf(ref));
    if (inTable()) {
      add('Open in Focus', focus);
      const ops = available(ref);
      const safe = ops.filter(op => op.action === 'auto');
      if (safe.length && safe.length < ops.length) {
        add('Pick punctuation only', () => {
          pick(ops, false);
          pick(safe, true, false);
        });
      }
      if (ops.some(op => picks.has(op))) add('Clear row picks', () => pick(ops, false));
      if (ops.some(op => !picks.has(op))) add('Pick all row edits', () => pick(ops, true));
    }
    if (ref.extraction?.glassbox) {
      if (available(ref).length) add('Locate next edit', () => {
        if (inTable()) focus();
        const op = available(ref)[0];
        const line = Array.from(byId('detail').querySelectorAll('.operation')).find(el => el.operation === op);
        reveal(line?.querySelector('input,button'));
        if (!isBrowser) jumpToReference(ref, op.edit?.before ?? op.original, ++navigation)
          .catch(() => feedback('Word could not locate this edit. Rescan to refresh the reference.'));
      });
      add('Review verification', () => {
        if (inTable()) focus();
        reveal(byId('verification-heading'));
      });
      add('Show field evidence', () => {
        if (inTable()) focus();
        const evidence = byId('detail').querySelector('.evidence');
        evidence.open = true;
        reveal(evidence.querySelector('summary'));
      });
    }
    if (!isBrowser) add('Locate in Word', () => jumpToReference(ref)
      .catch(() => feedback('Word could not locate this reference. Please rescan.')));
    if (navigator.clipboard?.writeText) {
      const copy = async text => {
        try {
          await navigator.clipboard.writeText(text);
          copyNotice('Copied reference ' + ref.reference_number + ' as plain text.');
        } catch {
          copyNotice('Clipboard unavailable. Select the text and copy it manually.');
        }
      };
      add('Copy original text', () => copy(ref.text));
      if (isBrowser && editable(ref).some(op => op.selected)) {
        add('Copy selected revision', () => copy(transformed(ref).map(p => p.text).join('')));
      }
    }
    actionsMenu.hidden = false;
    const rect = trigger.getBoundingClientRect();
    triggerTop = rect.top;
    const x = event?.clientX || (rect.right < actionsMenu.offsetWidth ? rect.left : rect.right - actionsMenu.offsetWidth);
    const y = event?.clientY || rect.bottom + 5;
    const above = y + actionsMenu.offsetHeight > innerHeight - 8;
    const top = above ? (event?.clientY || rect.top) - actionsMenu.offsetHeight - 5 : y;
    actionsMenu.classList.toggle('above', above);
    actionsMenu.style.left = Math.max(8, Math.min(x, innerWidth - actionsMenu.offsetWidth - 8)) + 'px';
    actionsMenu.style.top = Math.max(8, Math.min(top, innerHeight - actionsMenu.offsetHeight - 8)) + 'px';
    (last ? actionsMenu.lastElementChild : actionsMenu.firstElementChild).focus({preventScroll: true});
  }
  return trigger;
}

actionsMenu.addEventListener('keydown', e => {
  const entries = Array.from(actionsMenu.children);
  const index = entries.indexOf(e.target);
  const n = entries.length;
  const to = {Home: 0, End: n - 1, ArrowDown: (index + 1) % n, ArrowUp: (index + n - 1) % n};
  e.stopPropagation();
  if (e.key === 'Tab') return closeActions(true);
  if (e.key === 'Escape') {
    e.preventDefault();
    closeActions(true);
  } else if (Object.hasOwn(to, e.key)) {
    e.preventDefault();
    entries[to[e.key]].focus();
  }
});
document.addEventListener('pointerdown', event => {
  if (!actionsMenu.contains(event.target) && !actionsTrigger?.contains(event.target)) closeActions();
});
window.addEventListener('resize', () => closeActions(true));
window.addEventListener('scroll', event => {
  if (actionsTrigger && event.target !== actionsMenu &&
      Math.abs(actionsTrigger.getBoundingClientRect().top - triggerTop) > 1) closeActions(true);
}, true);

// Keep the hit area fixed. Only the label and highlight follow a fine pointer.
const canAttract = matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference) and (forced-colors: none)');
document.addEventListener('pointermove', event => {
  if (!canAttract.matches || event.pointerType !== 'mouse') return;
  const button = event.target.closest('button.primary:enabled');
  if (!button || button.matches(':focus-visible')) return;
  if (button.childNodes.length === 1 && button.firstChild.nodeType === Node.TEXT_NODE) {
    button.replaceChildren(element('span', button.textContent, 'magnetic-label'));
  }
  const bounds = button.getBoundingClientRect();
  const x = (event.clientX - bounds.left) / bounds.width;
  const y = (event.clientY - bounds.top) / bounds.height;
  button.style.setProperty('--spot', (100 * x).toFixed() + '% ' + (100 * y).toFixed() + '%');
  button.style.setProperty('--pull-x', ((x - .5) * 5).toFixed(1) + 'px');
  button.style.setProperty('--pull-y', ((y - .5) * 3).toFixed(1) + 'px');
});
