// External setup commands are instructions. Shortcut actions use a fixed local API.
(() => {
  const key = 'reflint.setup.v1.' + (isBrowser ? 'web' : 'word');
  const launch = byId('open-setup');
  const help = byId('setup-engine');
  if (!isBrowser && window.REFLINT_API_BASE) {
    launch.hidden = help.hidden = true;
    return;
  }
  const modal = element('dialog');
  modal.id = 'welcome';
  modal.setAttribute('aria-labelledby', 'setup-title');
  const top = element('div', null, 'row');
  const brand = element('div', null, 'brand');
  const logo = element('img');
  logo.src = '/icon.svg';
  logo.alt = '';
  logo.width = logo.height = 32;
  brand.append(logo, 'RefLint');
  const meter = element('progress');
  meter.setAttribute('aria-label', 'Setup progress');
  const stage = element('div', null, 'setup-page');
  const footer = element('div', null, 'row setup-footer');
  const skip = control('Skip setup', () => close(false), 'link');
  top.append(brand, skip);
  modal.append(top, meter, stage, footer);
  document.body.append(modal);

  const platforms = ['Windows', 'macOS', 'Linux', 'Unix'];
  function detect() {
    const id = navigator.userAgentData?.platform || navigator.platform || '';
    if (/^Win/i.test(id)) return 'Windows';
    if (/^Mac/i.test(id)) return 'macOS';
    if (/Linux/i.test(id)) return 'Linux';
    return 'Unix';
  }

  const shortcuts = {
    start: 'Find RefLint in the Windows Start menu. Pin it for faster access or add a desktop icon.',
    desktop: 'Next time, double-click RefLint.command on your Mac desktop.',
    applications: 'Next time, open the applications menu and search for RefLint.',
    conflict: 'An existing RefLint shortcut was left untouched. Use the start script in this folder to reopen this copy.',
    unavailable: 'A shortcut could not be created. Reopen RefLint with the same start script in this folder.',
    manual: 'To create a shortcut, run the start script without extra options on a desktop computer.'
  };
  const shortcut = isBrowser ? fetch('/health', {cache: 'no-store'})
    .then(response => response.json()).catch(() => ({shortcut: 'unavailable'})) : null;

  function launchTip() {
    if (!shortcut) return;
    const tip = element('div', null, 'setup-sample quick-launch');
    tip.append(element('strong', 'Quick launch'));
    stage.append(tip);
    shortcut.then(({shortcut: location, instance}) => {
      if (!tip.isConnected) return;
      tip.append(element('p', shortcuts[location] || shortcuts.manual));
      const labels = {start: 'Pin to Start', desktop: 'Pin to Dock', applications: 'Pin to favorites'};
      if (instance && labels[location]) {
        const actions = element('div', null, 'row');
        const result = element('p');
        result.setAttribute('role', 'status');
        const messages = {
          desktop: 'RefLint is on your desktop. Double-click it to open the workspace.',
          pinned: 'RefLint is pinned.',
          requested: 'Pin requested. If your system asks, confirm the pin.',
          explorer: 'In the folder that opened, right-click RefLint and choose Pin to Start. You may need Show more options. If unavailable, choose Add to desktop here.',
          finder: 'In Finder, drag the selected RefLint.command to the Dock beside the Trash, past the divider.',
          'linux-help': 'Open your applications menu, right-click RefLint and choose Add to Favorites or Pin to Panel.',
          conflict: 'An existing shortcut was left unchanged. Check which RefLint folder it opens.',
          unavailable: 'Your desktop could not complete that action. You can still use the launcher above.'
        };
        function option(label, action) {
          const button = control(label, async () => {
            actions.inert = true;
            result.textContent = 'Checking the shortcut…';
            try {
              const response = await fetch('/quick-launch', {
                method: 'POST', redirect: 'error', signal: AbortSignal.timeout(25000),
                headers: {'Content-Type': 'application/json', 'X-RefLint-Instance': instance},
                body: JSON.stringify({action})
              });
              if (!response.ok) throw new Error();
              const {result: outcome} = await response.json();
              result.textContent = messages[outcome] || messages.unavailable;
              if (outcome === 'pinned' || outcome === 'desktop') {
                button.textContent = outcome === 'pinned' ? 'Pinned' : 'Added to desktop';
                button.disabled = true;
              }
            } catch {
              result.textContent = 'Could not reach the local launcher. Restart RefLint and try again.';
            } finally {
              actions.inert = false;
              result.scrollIntoView({block: 'nearest'});
            }
          });
          actions.append(button);
        }
        option(labels[location], 'pin');
        if (location === 'start') option('Add to desktop', 'desktop');
        tip.append(actions, result);
      }
      tip.append(element('small', 'Keep the RefLint folder in place. Leave the terminal open while reviewing.'));
    });
  }

  const names = {local: 'RefLint Local', crf: 'GROBID CRF', deep: 'GROBID deep learning', both: 'Both GROBID engines'};
  let os, mode, parser, active, page, opener, short, wordLater, revision = 0;
  const desktopWord = () => ['Windows', 'macOS'].includes(os);
  const engines = () => parser === 'both' ? ['crf', 'deep'] : [parser];
  const steps = () => [
    ...(short ? [] : ['welcome', ...(isBrowser ? ['method'] : [])]),
    'parser', ...(parser === 'local' ? [] : ['docker']),
    ...(!short && isBrowser && mode !== 'web' ? ['certificate', 'installWord'] : []),
    'finish'
  ];

  function close(apply) {
    if (!localAccount.unlocked) return;
    revision++;
    if (apply && active !== engine.value) {
      engine.value = active;
      engine.dispatchEvent(new Event('change', {bubbles: true}));
    }
    try {
      if (!short) localStorage.setItem(key, 'done');
      if (apply) localStorage.setItem(key + '.parser', active);
    } catch { /* Private browsing can block storage. */ }
    modal.close();
    if (!isBrowser && apply) byId('settings').open = true;
    const target = apply ? (isBrowser && !byId('text').value && !byId('filenames').childElementCount ?
      byId('choose') : engine) : opener;
    (target.hidden ? engine : target).focus();
  }

  function begin(fromEngine) {
    os = detect();
    short = fromEngine;
    opener = short ? help : launch;
    mode = isBrowser ? (os === 'Windows' ? 'both' : 'web') : 'word';
    parser = short ? engine.value : 'both';
    active = parser === 'both' ? 'crf' : parser;
    wordLater = false;
    skip.textContent = short ? 'Cancel' : 'Skip setup';
    skip.hidden = !localAccount.unlocked;
    modal.showModal();
    show(short ? 'parser' : 'welcome');
  }

  function show(id) {
    const ticket = ++revision;
    page = id;
    const order = steps();
    const index = order.indexOf(page);
    meter.max = order.length;
    meter.value = index + 1;
    const title = element('h2');
    title.id = 'setup-title';
    title.tabIndex = -1;
    const label = element('div', null, 'setup-kicker');
    stage.replaceChildren(label, title);
    const next = control('Continue', () => {
      if (id === 'welcome' && !localAccount.unlocked) {
        next.disabled = true;
        modal.close();
        localAccount.start(os, () => {
          skip.hidden = false;
          modal.showModal();
          show(steps()[1]);
        });
        return;
      }
      if (id === 'finish') {
        close(true);
        if (!short) byId('start-tour').click();
        return;
      }
      if (id === 'installWord') wordLater = false;
      show(steps()[steps().indexOf(id) + 1]);
    }, 'primary');
    const back = control('Back', () => show(order[index - 1]), 'link');
    back.hidden = index === 0;
    footer.replaceChildren(back, next);

    function heading(section, text, detail) {
      label.textContent = section;
      title.textContent = text;
      stage.append(element('p', detail));
    }

    function choice(group, value, heading, description, selected, onPick, disabled = false) {
      const card = element('label', null, 'setup-choice');
      const radio = element('input');
      radio.type = 'radio';
      radio.name = group;
      radio.value = value;
      radio.checked = selected;
      radio.disabled = disabled;
      radio.onchange = () => {
        onPick(value);
        meter.max = steps().length;
      };
      const copy = element('span');
      copy.append(element('strong', heading), element('small', description));
      card.append(radio, copy);
      stage.append(card);
    }

    function link(text, url) {
      const anchor = element('a', text);
      anchor.href = url;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
      return anchor;
    }

    function instruction(text, external) {
      const row = element('p', text, 'setup-instruction');
      if (external) row.append(' ', external);
      stage.append(row);
    }

    function command(text) {
      const row = element('div', null, 'setup-command');
      const code = element('code', text);
      const copy = control('Copy', async () => {
        try {
          await navigator.clipboard.writeText(text);
          copy.textContent = 'Copied';
        } catch {
          const range = document.createRange();
          range.selectNodeContents(code);
          const selection = window.getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
          copy.textContent = os === 'macOS' ? 'Press ⌘C' : 'Press Ctrl+C';
        }
      });
      row.append(code, copy);
      stage.append(row);
    }

    function platformSelector() {
      const row = element('label', 'Your operating system', 'setup-system');
      const select = element('select');
      for (const name of platforms) select.add(new Option(name, name));
      select.value = os;
      select.onchange = () => {
        os = select.value;
        if (isBrowser) mode = os === 'Windows' ? 'both' : 'web';
        show(page);
        stage.querySelector('select').focus();
      };
      row.append(select);
      stage.append(row);
    }

    function useLocal() {
      active = parser = 'local';
      show(!short && isBrowser && mode !== 'web' ? 'certificate' : 'finish');
    }

    function terminal() {
      if (os === 'Windows') return 'Open the RefLint folder in File Explorer. You should see start.py and compose.yaml. Click the address bar, type powershell and press Enter. A new command window opens in that folder.';
      if (os === 'macOS') return 'In Finder, find the RefLint folder containing start.py. Press Command+Space, type Terminal and press Return. In a new window, type cd followed by a space, drag the folder into Terminal and press Return.';
      return 'Find the folder containing start.py and compose.yaml. Right-click an empty area and choose Open in Terminal. If that option is missing, open a terminal, type cd followed by a space and the folder path, then press Enter.';
    }

    if (page === 'welcome') {
      heading('IJVSS reference review', 'Welcome to RefLint', isBrowser ?
        'RefLint checks the references at the end of your paper. Choose where to work and how to read the entries. Then try the real controls with five examples. You won’t need your own manuscript.' :
        'RefLint checks the references at the end of your paper. Choose how to read them, then explore this Word sidebar. The tutorial leaves your document untouched.');
      const preview = element('div', null, 'setup-sample');
      preview.append(element('small', 'A punctuation fix'), 'A. Rao. ', element('del', '2024,'),
        ' ', element('ins', '2024.'), ' Road safety in cities…');
      stage.append(preview);
      platformSelector();
      launchTip();
      stage.append(element('p', 'Change the detected system if needed. Local sign-in is required for encrypted review saves. You won’t need email or a RefLint cloud account. Word and the browser keep separate local accounts.', 'hint'));
      next.textContent = 'Get started';
    } else if (page === 'method') {
      heading('Workspace', 'Where do you want to review?',
        os === 'Windows' ? 'We recommend both options if you have Word installed. To get started without installing an add-in, choose Browser workspace.' :
          'The browser is ready now. It can review a Word file even if you don’t have Microsoft Word installed.');
      const pick = value => { mode = value; wordLater = false; };
      choice('method', 'web', os === 'Windows' ? 'Browser workspace' : 'Browser workspace · Recommended',
        'Paste a list or choose a .docx file. Compare the original with each suggested change, then download a separate copy.', mode === 'web', pick);
      choice('method', 'word', 'Microsoft Word', desktopWord() ?
        'Jump to each reference in your open document and approve edits in a sidebar. You’ll need desktop Word and permission to set up a secure local connection.' :
        'Desktop setup is available on Windows and macOS. You can review DOCX files here.', mode === 'word', pick, !desktopWord());
      choice('method', 'both', os === 'Windows' ? 'Both workspaces · Recommended' : 'Both workspaces',
        'Use the browser for batches and Word for individual edits. We’ll walk you through the Word setup. Review progress stays separate in each workspace.', mode === 'both', pick, !desktopWord());
    } else if (page === 'parser') {
      heading('Reference parser', 'How should RefLint read your references?',
        'A parser separates each reference into authors, title, year and publication details. GROBID gives RefLint a second reading. All options use the same formatting rules.');
      const pick = value => { parser = value; active = value === 'both' ? 'crf' : value; };
      choice('parser', 'both', names.both + ' · Recommended', 'Set up CRF and deep learning with Docker. Choose one per scan and switch later without reinstalling. Keeping both running uses the most memory.', parser === 'both', pick);
      choice('parser', 'crf', names.crf, 'Choose this lighter model if your computer has limited memory. It needs Docker.', parser === 'crf', pick);
      choice('parser', 'deep', names.deep, 'Try this model for complex references with unusual wording or layout. It uses more memory than CRF and needs Docker.', parser === 'deep', pick);
      choice('parser', 'local', 'RefLint Local', 'Start immediately with the built-in parser. Choose this if you cannot install Docker or want to work offline without extra downloads.', parser === 'local', pick);
      stage.append(element('p', 'Docker is an app that runs GROBID on your computer. If you choose it, the next screen walks you through setup.', 'hint'));
      if (short) platformSelector();
    } else if (page === 'docker') {
      heading('Optional parser · ' + os, parser === 'both' ? 'Connect both GROBID engines' : 'Connect ' + names[parser],
        'Already running GROBID? Choose Check connection below. Otherwise follow these steps in order. No references are sent during this check.');
      if (desktopWord()) {
        instruction('1. Open the installer from the link below. ' + (os === 'Windows' ?
          'Follow the prompts, restart if asked, then open Docker Desktop from the Start menu.' :
          'Choose the installer for the chip shown in Apple menu → About This Mac. Open the .dmg file, drag Docker to Applications and open Docker Desktop.') +
          ' Wait until Docker says its engine is running.',
          link('Get Docker for ' + os, 'https://docs.docker.com/desktop/setup/install/' + (os === 'Windows' ? 'windows-install/' : 'mac-install/')));
      } else {
        instruction('1. Find your system in the installation guide and follow its Docker Engine and Compose plugin steps. If your system is missing or you lack permission, choose Use Local instead.',
          link('Docker installation guide', 'https://docs.docker.com/engine/install/'));
      }
      instruction('2. ' + terminal());
      instruction('3. Choose Copy below. Paste into that new window with ' +
        (os === 'macOS' ? 'Command+V' : os === 'Windows' ? 'Ctrl+V' : 'Ctrl+Shift+V') +
        ' and press Enter. You should see “Docker Compose version” and a number. If the command is missing, reopen the terminal after installation.');
      command('docker compose version');
      instruction('4. Copy and run this next command in the same window. The first download may take several minutes. Wait for the prompt to return. If you see “no configuration file”, repeat step 2 in the folder containing compose.yaml.');
      command('docker compose up -d ' + engines().join(' '));
      const result = element('p', '5. Choose Check connection. When you see “Connected”, choose Continue. You can also use the built-in parser and set up Docker later.', 'setup-instruction');
      result.setAttribute('role', 'status');
      const check = control('Check connection', async () => {
        check.disabled = next.disabled = true;
        result.textContent = 'Checking the local services…';
        const checks = await Promise.all(engines().map(async name => {
          try {
            const response = await referenceRequest('/setup-check', {
              method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({engine: name}), signal: AbortSignal.timeout(6000)
            });
            return response.ok && (await response.json()).ready === true;
          } catch { return false; }
        }));
        if (revision !== ticket) return;
        check.disabled = false;
        const missing = engines().filter((_, i) => !checks[i]);
        next.disabled = missing.length > 0;
        result.textContent = missing.length ? missing.map(name => names[name]).join(' and ') +
          ' not ready. Check Docker is running, wait a minute and try again. Run docker compose ps to see container status.' :
          'Connected. ' + names[parser] + ' ready to use.';
        if (!missing.length) next.focus();
      });
      stage.append(result, check);
      if (parser === 'both') {
        instruction('Which parser should the first scan use? Both will be available under Scan settings.');
        for (const name of engines()) choice('active', name, names[name], name === 'crf' ? 'Use less memory for this scan.' : 'Try the larger model for this scan.',
          active === name, value => { active = value; });
      }
      footer.insertBefore(control('Use Local instead', useLocal, 'link'), next);
      next.disabled = true;
    } else if (page === 'certificate' || page === 'installWord') {
      const mac = os === 'macOS';
      if (page === 'certificate') {
        heading('Word · ' + os, 'Connect Word to your computer',
          'Word needs a certificate to trust the RefLint service on this computer. The setup tool, mkcert, changes your system trust settings. If this is a work computer, check with your administrator first. You can set up Word later.');
        instruction('1. ' + terminal());
        instruction('2. Copy and run the command below to install mkcert. Reopen the terminal in the same folder, type mkcert -version and press Enter. If you see a version number, continue. If the command is missing, use the installation guide.',
          link('Installation help', 'https://github.com/FiloSottile/mkcert#installation'));
        command(mac ? 'brew install mkcert' : 'winget install --id FiloSottile.mkcert --exact');
        instruction('3. For first-time setup, create the certificate folder and trust a local certificate authority. Only approve this if permitted.');
        command(mac ? 'mkdir -p addin/certs' : 'New-Item -ItemType Directory -Force -Path addin/certs');
        command('mkcert -install');
        instruction('4. Create a localhost certificate. Keep the key private. Skip this step if you already have a working certificate.');
        command('mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1');
        instruction('5. Run this command to start the Word service. Wait for the address ending in 8765. Leave this window open while using Word. Repeat this step when you start a new Word session.');
        command(mac ? 'sh "Start RefLint.command" word' : '& ".\\Start RefLint.cmd" word');
        instruction('6. Open this link in a new tab. Look for “status” followed by “ok”, then come back here. If there is a certificate warning, stop and check the previous steps.',
          link('Check Word service', 'https://localhost:8765/health'));
        next.textContent = 'I see “ok”';
      } else {
        heading('Word · ' + os, 'Add the RefLint sidebar',
          'Keep the service running. Only the manifest.xml file belongs in the add-in folder.');
        if (mac) {
          instruction('1. Quit Word. Open a second Terminal window in the RefLint folder. Run each command in order.');
          command('mkdir -p "$HOME/Library/Containers/com.microsoft.Word/Data/Documents/wef"');
          command('cp -i addin/manifest.xml "$HOME/Library/Containers/com.microsoft.Word/Data/Documents/wef/RefLint.xml"');
          instruction('2. Reopen Word and select Home → Add-ins → RefLint.',
            link('Microsoft’s Mac guide', 'https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-an-office-add-in-on-mac'));
        } else {
          instruction('1. In File Explorer, open the addin folder inside RefLint. Copy only manifest.xml into a new folder reserved for add-ins. Follow the guide to share that folder and copy its network path. Never share the certs folder.',
            link('Create a shared catalog', 'https://learn.microsoft.com/en-us/office/dev/add-ins/testing/create-a-network-shared-folder-catalog-for-task-pane-and-content-add-ins'));
          instruction('2. In Word, open File → Options → Trust Center → Trust Center Settings → Trusted Add-in Catalogs. Paste the network path into Catalog Url, choose Add catalog, check Show in Menu and choose OK.');
          instruction('3. Restart Word. Open Home → Add-ins → Advanced, select the shared folder and add RefLint.');
        }
        instruction('Open a copy of your document. With automatic punctuation off, Scan references leaves it unchanged.');
        next.textContent = 'I see the sidebar';
      }
      footer.insertBefore(control('Set up Word later', () => {
        wordLater = true;
        show('finish');
      }, 'link'), next);
    } else {
      heading('Ready to review', 'Your next scan', 'You’ll use ' + names[active] +
        '. To switch later, open Scan settings and choose another Reference parser.');
      if (mode !== 'word' || wordLater) {
        instruction('Browser · Choose a Word file (.docx) or paste one reference per line. Scanning shows a preview. Download a separate copy to keep the edits you select.');
      }
      if (mode !== 'web' && !wordLater) {
        instruction('Word · Open a copy of your manuscript. Put the heading References on its own line and press Enter after each entry. Apply in Word writes directly to the open file.');
        if (active !== 'local' && isBrowser) instruction('Select ' + names[active] + ' in Word’s Scan settings too.');
      }
      if (wordLater && mode !== 'web') instruction('Return to Guided setup to finish the Word connection when you’re ready.');
      if (!short) launchTip();
      instruction('Review decisions save here automatically. Keep your original. After a restart, sign in locally, scan the same original with the same settings and choose Resume saved review.');
      instruction('Online checks are optional. A DOI is the identifier for a publication. If you enable verification, RefLint sends those identifiers to Crossref to compare publication details. Title search also sends titles.');
      if (engine.value !== active && online.checked) instruction('Changing parsers will switch off online verification. Enable it again in Scan settings if needed.');
      if (short) next.textContent = isBrowser ? 'Open workspace' : 'Return to Word';
      else {
        instruction(isBrowser ? 'Next, follow the highlights on the real review page. Use five sample references and try a download.' :
          'Next, explore the controls in your Word pane without scanning or editing your document.');
        footer.insertBefore(control('Skip tutorial', () => close(true), 'link'), next);
        next.textContent = 'Start tutorial';
      }
    }
    stage.scrollTop = 0;
    title.focus({preventScroll: true});
  }

  modal.addEventListener('keydown', event => {
    if (!localAccount.unlocked && event.key === 'Escape') event.preventDefault();
  });
  modal.addEventListener('cancel', event => {
    event.preventDefault();
    close(false);
  });
  launch.onclick = () => begin(false);
  help.onclick = () => begin(true);
  engine.addEventListener('change', () => { help.hidden = engine.value === 'local'; });
  let seen = false;
  try {
    seen = localStorage.getItem(key) === 'done';
    const saved = localStorage.getItem(key + '.parser');
    if (seen && ['crf', 'deep'].includes(saved) && location.hash !== '#tutorial') {
      engine.value = saved;
      engine.dispatchEvent(new Event('change', {bubbles: true}));
    }
  } catch { /* Optional preferences. */ }
  const tutorial = isBrowser && location.hash === '#tutorial';
  if (!seen && !tutorial) begin(false);
  else localAccount.start(detect(), () => {
    if (tutorial) {
      history.replaceState(null, '', location.pathname);
      byId('start-tour').click();
    } else button.focus();
  });
})();
