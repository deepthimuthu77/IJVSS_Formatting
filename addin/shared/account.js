const localAccount = (() => {
  const dialog = element('dialog');
  dialog.id = 'local-account';
  dialog.setAttribute('aria-labelledby', 'account-title');
  document.body.append(dialog);
  const menu = byId('account-menu');
  const status = element('p', '', 'account-status');
  status.setAttribute('role', 'status');
  const main = document.querySelector('main');
  let current, names, complete, platform, unlocked = false, busy = false, savingCode = false;
  const deviceName = () => ({Windows: 'Windows Hello', macOS: 'Touch ID', Linux: 'screen lock'}[platform] || 'device unlock');
  const signInHint = () => 'Only on this ' + (isBrowser ? 'browser' : 'Word') + ' profile at ' +
    location.origin + '. No RefLint cloud account. Clearing site data removes accounts and saves. Avoid private browsing.';

  function screen(title, hint) {
    const h = element('h2', title);
    h.id = 'account-title';
    h.tabIndex = -1;
    status.textContent = '';
    dialog.replaceChildren(element('div', 'RefLint · Local sign-in', 'setup-kicker'), h,
      element('p', hint, 'hint'), status);
    if (!dialog.open) dialog.showModal();
    h.focus();
    dialog.scrollTop = 0;
  }

  function add(...nodes) {
    for (const node of nodes) dialog.insertBefore(node, status);
  }

  function field(id, label, type = 'password', autocomplete = 'new-password') {
    const caption = element('label', label);
    caption.htmlFor = id;
    const input = element('input');
    Object.assign(input, {id, type, autocomplete, maxLength: type === 'text' ? 48 : 256});
    input.spellcheck = false;
    input.autocapitalize = 'none';
    add(caption, input);
    return input;
  }

  function action(text, fn, primary = false) {
    return control(text, async () => {
      if (busy) return;
      busy = true;
      dialog.setAttribute('aria-busy', 'true');
      status.textContent = 'Working locally…';
      try { await fn(); }
      catch (e) {
        status.textContent = ({
          NotAllowedError: 'Unlock was cancelled or unavailable. Try again or use the recovery code.',
          OperationError: 'Could not unlock. Check your password or recovery code.',
          SecurityError: 'Device unlock is unavailable here. Use your recovery code or password.',
          NotSupportedError: 'This passkey cannot unlock your saves here. Use your local password or recovery code.'
        })[e.name] || e.message;
        status.scrollIntoView({block: 'nearest'});
      } finally {
        busy = false;
        dialog.removeAttribute('aria-busy');
      }
    }, primary ? 'primary' : 'link');
  }

  const locked = () => !unlocked || busy || savingCode;
  dialog.oncancel = event => { if (locked()) event.preventDefault(); };
  dialog.onkeydown = e => {
    if (e.key === 'Escape' && locked()) e.preventDefault();
    if (e.key === 'Enter' && e.target.matches('input:not([type=checkbox])') && !e.isComposing) {
      e.preventDefault();
      dialog.querySelector('.primary')?.click();
    }
  };

  function enter(account) {
    const returning = unlocked;
    current = account;
    unlocked = true;
    main.inert = false;
    menu.disabled = false;
    menu.title = 'Signed in locally as ' + account.name;
    dialog.close();
    dialog.replaceChildren();
    if (returning) return;
    complete();
    account.latest().then(saved => {
      if (!saved) return;
      const tip = element('p', 'Last saved ' + new Date(saved.when).toLocaleString() + ' · ' + saved.kind +
        ' · ' + saved.reviewed + ' of ' + saved.count + ' reviewed. Scan the same original with ' +
        saved.engine + ' · ' + saved.verification + (saved.citations ? ' · Match in-text citations' : '') +
        ', then choose Resume saved review.', 'hint latest-review');
      (isBrowser ? byId('setup').querySelector('.lead') : byId('start-tour')).after(tip);
    }).catch(() => copyNotice('Could not load the last review summary. Scan your original to check its save.'));
  }

  function offerDevice(account) {
    if (account.hasDevice()) {
      add(element('p', 'Quick sign-in is enabled. Choose ' + deviceName() + ' next time to unlock your saves.', 'hint'));
      return;
    }
    const enable = action('Set up ' + deviceName(), async () => {
      try {
        await account.enroll();
      } catch (error) {
        if (error.name !== 'NotSupportedError') throw error;
        enable.hidden = true;
        tip.textContent = 'Quick sign-in was not enabled. This provider cannot unlock encrypted saves with ' +
          deviceName() + ' here. Continue with your local password and keep the recovery code. Your saves are unchanged.';
        status.textContent = '';
        tip.setAttribute('role', 'status');
        tip.scrollIntoView({block: 'nearest'});
        return;
      }
      tip.remove();
      enable.replaceWith(element('p', 'Quick sign-in and password recovery enabled.', 'hint'));
      status.textContent = '';
    });
    enable.hidden = true;
    const tip = element('p', 'Checking whether this workspace supports ' + deviceName() + '…', 'hint');
    add(tip, enable);
    (async () => {
      let available = false;
      try {
        available = location.hostname === 'localhost' && Boolean(navigator.credentials?.get && navigator.credentials.create) &&
          await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
        if (available && PublicKeyCredential.getClientCapabilities) {
          const capabilities = await PublicKeyCredential.getClientCapabilities();
          if (capabilities['extension:prf'] === false) available = false;
        }
      } catch { /* Some Word hosts lack WebAuthn. */ }
      enable.hidden = !available;
      tip.textContent = available ?
        'Optional · Try ' + deviceName() + ' for quick sign-in. First create a passkey, then verify it to check encrypted saves. Wait for confirmation. Your provider may sync or retain the passkey even if setup fails.' :
        deviceName() + ' is unavailable here. Use your local password and keep the recovery code safe.';
    })();
  }

  function backup(account, code) {
    savingCode = true;
    screen('Keep your recovery code', 'Write this code down or put it in a password manager. Anyone with the code and access to this profile can reset your password. This code replaces any older code.');
    const output = element('code', code);
    output.id = 'recovery-code';
    add(output, action('Copy code', async () => {
      await navigator.clipboard.writeText(code);
      status.textContent = 'Copied. Keep it separate from the device.';
    }));
    offerDevice(account);
    const label = element('label');
    const confirm = element('input');
    confirm.type = 'checkbox';
    confirm.id = 'stored-code';
    label.append(confirm, 'I saved my recovery code somewhere safe.');
    const next = action('Continue', () => {
      savingCode = false;
      enter(account);
    }, true);
    next.disabled = true;
    confirm.onchange = () => { next.disabled = !confirm.checked; };
    add(label, next);
  }

  function setPassword(account) {
    screen(account ? 'Choose a new local password' : 'Create a local account', signInHint());
    const name = account ? null : field('local-name', 'Local name · visible on this device', 'text', 'username');
    const password = field('local-password', 'Local password · at least 12 characters');
    const repeat = field('repeat-password', 'Repeat your password');
    add(element('p', 'Use a unique phrase. RefLint encrypts your review decisions here. Keep the original document to resume after a restart.', 'hint'));
    add(action(account ? 'Reset local password' : 'Create local account', async () => {
      const id = account?.name ?? name.value.trim().normalize('NFC');
      if (!id) throw new Error('Enter a local name.');
      if (!account && names.includes(id)) throw new Error('This name already exists. Sign in or choose another.');
      if (password.value.trim().length < 12) throw new Error('Use at least 12 characters.');
      if (password.value !== repeat.value) throw new Error('The two passwords do not match.');
      const user = account || await localVault.create(id);
      const code = await user.changePassword(password.value);
      password.value = repeat.value = '';
      backup(user, code);
    }, true));
    if (unlocked) add(action('Cancel', () => dialog.close()));
    else if (names.length) add(action('Back to sign-in', () => login()));
  }

  async function login(forgot = false, selected = names[0]) {
    screen(forgot ? 'Recover your local account' : 'Local sign-in', forgot ?
      'Use the device unlock you set up earlier or enter your recovery code. You’ll choose a new password and keep your encrypted saves. Without either, RefLint cannot reset a forgotten password.' : signInHint());
    const label = element('label', 'Local account');
    const select = element('select');
    select.id = label.htmlFor = 'local-user';
    for (const name of names) select.add(new Option(name, name));
    select.value = selected;
    add(label, select);
    const device = action((forgot ? 'Recover with ' : 'Sign in with ') + deviceName(), async () => {
      const account = await localVault.signIn(selected, 'device');
      if (forgot) setPassword(account);
      else enter(account);
    });
    device.hidden = true;
    add(device);
    const secret = forgot ? field('local-code', 'Recovery code', 'password', 'off') :
      field('local-password', 'Local password', 'password', 'current-password');
    add(action(forgot ? 'Verify recovery code' : 'Sign in locally', async () => {
      const account = await localVault.signIn(selected, forgot ? 'code' : 'password', secret.value);
      secret.value = '';
      if (forgot) setPassword(account);
      else enter(account);
    }, true));
    add(action(forgot ? 'Back to sign-in' : 'Forgot password?', () => login(!forgot, selected)));
    if (!forgot) add(action('Create another local account', () => setPassword()));
    select.onchange = () => login(forgot, select.value);
    device.hidden = !(await localVault.hasDevice(selected));
  }

  menu.onclick = () => {
    if (!unlocked) return;
    screen(current.name, signInHint());
    add(element('p', 'To resume, scan the same original with the same settings. Choose Resume saved review when it appears. Quick Save protects your decisions. Save document edits in Word too.'));
    offerDevice(current);
    add(action('Change password and replace recovery code', async () => {
      const user = current;
      screen('Confirm your local password', 'Your next recovery code will replace the old one.');
      const password = field('confirm-current', 'Current local password', 'password', 'current-password');
      add(action('Continue', async () => {
        const verified = await localVault.signIn(user.name, 'password', password.value);
        setPassword(verified);
      }, true), action('Cancel', () => dialog.close()));
    }));
    add(action('Return to workspace', () => dialog.close(), true), action('Sign out of this tab', async () => {
      if (working) throw new Error('Wait for the current operation to finish.');
      if (await checkpoints.confirmExit()) location.reload();
      else status.textContent = '';
    }));
  };

  return {
    get unlocked() { return unlocked; },
    get user() { return current; },
    async start(os, done) {
      if (unlocked) return done();
      platform = os;
      complete = done;
      try {
        if (!window.crypto?.subtle) throw new Error('Secure storage unavailable.');
        names = await localVault.names();
        if (names.length) await login();
        else setPassword();
      } catch {
        screen('Local sign-in unavailable', 'Allow site storage in this browser or Word profile and reopen RefLint at localhost. Keep existing site data so you can recover any saved reviews.');
        add(action('Try again', () => this.start(os, done), true));
      }
    }
  };
})();
