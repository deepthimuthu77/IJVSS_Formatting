// Password, recovery code and platform authenticator independently protect one
// random review key. Password changes preserve existing encrypted saves.
const localVault = (() => {
  const utf8 = new TextEncoder();
  const random = size => crypto.getRandomValues(new Uint8Array(size));
  const hex = bytes => Array.from(bytes, x => x.toString(16).padStart(2, '0')).join('');
  const encode = bytes => {
    let binary = '';
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return btoa(binary);
  };
  const decode = text => Uint8Array.from(atob(text), ch => ch.charCodeAt(0));
  const aes = bytes => crypto.subtle.importKey('raw', bytes, 'AES-GCM', false, ['encrypt', 'decrypt']);

  async function derive(password, salt) {
    const base = await crypto.subtle.importKey('raw', utf8.encode(password), 'PBKDF2', false, ['deriveKey']);
    return crypto.subtle.deriveKey({name: 'PBKDF2', salt, iterations: 600000, hash: 'SHA-256'},
      base, {name: 'AES-GCM', length: 256}, false, ['encrypt', 'decrypt']);
  }

  async function seal(key, context, data) {
    const iv = random(12);
    const bytes = await crypto.subtle.encrypt({name: 'AES-GCM', iv, additionalData: utf8.encode(context)},
      key, utf8.encode(JSON.stringify(data)));
    return {iv: encode(iv), ciphertext: encode(new Uint8Array(bytes))};
  }

  async function unseal(key, context, box) {
    const bytes = await crypto.subtle.decrypt({name: 'AES-GCM', iv: decode(box.iv),
      additionalData: utf8.encode(context)}, key, decode(box.ciphertext));
    return JSON.parse(new TextDecoder().decode(bytes));
  }

  async function protect(password, context, value) {
    const salt = random(16);
    return {salt: encode(salt), ...await seal(await derive(password, salt), context, value)};
  }

  async function unlock(password, context, box) {
    return unseal(await derive(password, decode(box.salt)), context, box);
  }

  let connection;
  function database() {
    if (!connection) connection = new Promise((resolve, reject) => {
      const request = indexedDB.open('reflint-local-v1');
      request.onupgradeneeded = () => {
        request.result.createObjectStore('accounts');
        request.result.createObjectStore('reviews');
        request.result.createObjectStore('recent');
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => {
        connection = null;
        reject(request.error);
      };
    });
    return connection;
  }

  async function read(store, key) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const table = db.transaction(store).objectStore(store);
      const request = key === undefined ? table.getAllKeys() : table.get(key);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  // Compare and write in the same transaction. Never silently replace a
  // checkpoint from another tab, or announce a save before commit.
  async function write(store, key, revision, value, recent) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(recent ? [store, 'recent'] : store, 'readwrite', {durability: 'strict'});
      const table = tx.objectStore(store);
      const request = table.get(key);
      tx.onabort = () => reject(tx.error || new Error('Changed in another window. Reopen to load the latest save.'));
      tx.oncomplete = () => resolve(revision + 1);
      request.onsuccess = () => {
        if ((request.result?.revision ?? 0) !== revision) return tx.abort();
        table.put({...value, revision: revision + 1}, key);
        if (recent) tx.objectStore('recent').put(recent.box, recent.id);
      };
    });
  }

  async function platformKey(device) {
    const result = await navigator.credentials.get({publicKey: {
      challenge: random(32), userVerification: 'required', timeout: 60000,
      allowCredentials: [{type: 'public-key', id: device.id, transports: ['internal']}],
      extensions: {prf: {eval: {first: device.salt}}}
    }});
    const secret = result?.getClientExtensionResults().prf?.results?.first;
    if (!result || encode(new Uint8Array(result.rawId)) !== encode(device.id)) {
      throw new Error('The selected passkey did not match. Use the original passkey or your password.');
    }
    if (secret?.byteLength !== 32) {
      throw new DOMException('This passkey cannot unlock encrypted saves.', 'NotSupportedError');
    }
    return aes(secret);
  }

  async function account(name, record, master) {
    const key = await aes(decode(master));
    const recentId = await fingerprint(['latest', master]);
    let pending;
    return {
      name, hasDevice: () => Boolean(record.device),
      async latest() {
        const box = await read('recent', recentId);
        return box && unseal(key, recentId, box);
      },
      async enroll() {
        if (!pending) {
          const salt = random(32);
          const created = await navigator.credentials.create({publicKey: {
            rp: {name: 'RefLint Local'}, user: {id: random(32), name, displayName: name},
            challenge: random(32), timeout: 60000, attestation: 'none',
            pubKeyCredParams: [-7, -257].map(alg => ({type: 'public-key', alg})),
            authenticatorSelection: {authenticatorAttachment: 'platform', userVerification: 'required',
              residentKey: 'preferred'}, extensions: {prf: {eval: {first: salt}}}
          }});
          if (!created?.rawId?.byteLength) throw new DOMException('No passkey created.', 'NotAllowedError');
          pending = {id: new Uint8Array(created.rawId), salt};
        }
        // Test the same verified operation used at sign-in. Registration flags
        // alone cannot establish whether the provider will return a usable key.
        const device = pending;
        device.box = await seal(await platformKey(device), 'device:' + name, master);
        const revision = await write('accounts', name, record.revision, {...record, device});
        record = {...record, revision, device};
        pending = null;
      },
      async changePassword(password) {
        const code = hex(random(16)).match(/.{4}/g).join('-');
        const login = await protect(password, 'password:' + name, master);
        const backup = await protect(code, 'backup:' + name, master);
        const updated = {...record, login, backup};
        const revision = await write('accounts', name, record.revision, updated);
        record = {...updated, revision};
        return code;
      },
      async review(source, plan) {
        const id = await fingerprint(['review', master, source]);
        const saved = await read('reviews', id);
        let revision = saved?.revision || 0;
        const previous = saved && await unseal(key, id, saved);
        return {
          previous,
          async save(state, settings) {
            const when = Date.now();
            const box = await seal(key, id, {plan, state, when});
            const summary = {...settings, when, reviewed: state.rows.filter(row => row.done).length};
            const recent = {id: recentId, box: await seal(key, recentId, summary)};
            revision = await write('reviews', id, revision, box, recent);
            return when;
          }
        };
      }
    };
  }

  async function signIn(name, method, secret) {
    const record = await read('accounts', name);
    if (!record) throw new Error('No such local account in this profile. Check the name and workspace address.');
    let master;
    if (method === 'device') {
      if (!record.device) throw new Error('Device unlock was not set up. Enter your recovery code instead.');
      master = await unseal(await platformKey(record.device), 'device:' + name, record.device.box);
    } else if (method === 'code') {
      const code = secret.toLowerCase().replace(/[\s-]/g, '').replace(/(.{4})(?=.)/g, '$1-');
      master = await unlock(code, 'backup:' + name, record.backup);
    } else {
      master = await unlock(secret, 'password:' + name, record.login);
    }
    return account(name, record, master);
  }

  return {
    names: () => read('accounts'),
    create: name => account(name, {revision: 0}, encode(random(32))),
    hasDevice: async name => Boolean((await read('accounts', name))?.device),
    signIn, protect, unlock
  };
})();
