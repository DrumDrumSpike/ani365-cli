const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {spawnSync} = require('node:child_process');

const sourcePath = 'ani365_bot/web_static/app.js';

test('app.js parses', () => {
  const check = spawnSync(process.execPath, ['--check', sourcePath], {encoding: 'utf8'});
  assert.equal(check.status, 0, check.stderr);
});

function parseAttrs(raw) {
  const attrs = {};
  const re = /([:@\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
  let match;
  while ((match = re.exec(raw))) {
    if (match[1] === '/') continue;
    attrs[match[1]] = match[2] ?? match[3] ?? match[4] ?? '';
  }
  return attrs;
}

class MiniElement {
  constructor(tag, doc) {
    this.doc = doc;
    this.tagName = String(tag || 'div').toUpperCase();
    this.attrs = {};
    this.children = [];
    this.parent = null;
    this.listeners = {};
    this.onclick = null;
    this.disabled = false;
    this.dataset = {};
    this.classList = {
      contains: name => (this.attrs.class || '').split(/\s+/).includes(name),
      add: name => { const names = new Set((this.attrs.class || '').split(/\s+/).filter(Boolean)); names.add(name); this.attrs.class = [...names].join(' '); },
      remove: name => { this.attrs.class = (this.attrs.class || '').split(/\s+/).filter(item => item && item !== name).join(' '); },
      toggle: (name, force) => { const has = this.classList.contains(name); const next = force === undefined ? !has : force; if (next) this.classList.add(name); else this.classList.remove(name); return next; },
    };
  }
  get id() { return this.attrs.id || ''; }
  syncDataset() {
    for (const [key, value] of Object.entries(this.attrs)) {
      if (!key.startsWith('data-')) continue;
      const name = key.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      this.dataset[name] = value;
    }
  }
  get textContent() {
    return (this._text || '') + this.children.map(child => child.textContent || child.text || '').join('');
  }
  set textContent(value) { this.children = []; this._text = String(value ?? ''); }
  get innerHTML() { return this._html || ''; }
  set innerHTML(value) {
    this._html = String(value ?? '');
    this._text = '';
    this.children = parseHTML(this._html, this.doc);
    this.children.forEach(child => { if (child.parent !== undefined) child.parent = this; });
  }
  matches(selector) {
    if (selector.startsWith('#')) return this.id === selector.slice(1);
    if (selector.startsWith('.')) return this.classList.contains(selector.slice(1));
    if (selector.startsWith('[') && selector.endsWith(']')) {
      const body = selector.slice(1, -1);
      const equal = body.indexOf('=');
      if (equal === -1) return Object.prototype.hasOwnProperty.call(this.attrs, body);
      return this.attrs[body.slice(0, equal)] === body.slice(equal + 1).replace(/^["']|["']$/g, '');
    }
    return this.tagName === selector.toUpperCase();
  }
  querySelectorAll(selector) {
    const found = [];
    const visit = node => {
      for (const child of node.children || []) {
        if (!child.matches) continue;
        if (child.matches(selector)) found.push(child);
        visit(child);
      }
    };
    visit(this);
    return found;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  contains() { return false; }
  insertAdjacentHTML(position, html) {
    const nodes = parseHTML(html, this.doc);
    nodes.forEach(node => { node.parent = this; });
    if (position === 'beforeend') this.children.push(...nodes);
  }
  addEventListener() {}
  click() { if (typeof this.onclick === 'function') this.onclick({target: this, preventDefault() {}}); }
}

function parseHTML(html, doc) {
  const roots = [];
  const stack = [{children: roots}];
  const re = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w:-]*)([^>]*?)(\/?)>|([^<]+)/g;
  let match;
  while ((match = re.exec(html))) {
    if (match[0].startsWith('<!--')) continue;
    if (match[5] !== undefined) {
      if (match[5].trim()) stack.at(-1).children.push({text: match[5], textContent: match[5]});
      continue;
    }
    const closing = match[1] === '/';
    const tag = match[2].toLowerCase();
    if (closing) {
      while (stack.length > 1 && stack.at(-1).tagName !== tag.toUpperCase()) stack.pop();
      if (stack.length > 1) stack.pop();
      continue;
    }
    const el = new MiniElement(tag, doc);
    el.attrs = parseAttrs(match[3] || '');
    el.syncDataset();
    if (el.attrs.disabled !== undefined) el.disabled = true;
    el.parent = stack.at(-1).tagName ? stack.at(-1) : null;
    stack.at(-1).children.push(el);
    const voidTag = match[4] === '/' || ['img', 'br', 'input', 'hr', 'meta', 'link'].includes(tag);
    if (!voidTag) stack.push(el);
  }
  return roots;
}

function libraryPayload(list, episodes, playback, nextId, storyCount) {
  return {
    item: {series_id: 55, title: 'Edgerunners', year: 2022, series_type: 'ONA', provider: 'anime365', shikimori_status: list.status || null},
    playback: playback || null,
    next_episode_id: nextId || null,
    story_count: storyCount || null,
    episodes: episodes || [{id: 1, number: '1', watched: true}, {id: 2, number: '2', watched: false}],
    list,
  };
}

async function boot(list, failPatch, refreshList, episodes, playback, nextId, storyCount) {
  const doc = {notify() {}};
  const root = new MiniElement('div', doc);
  root.attrs.id = 'app';
  const body = new MiniElement('body', doc);
  const calls = [];
  const documentElement = new MiniElement('html', doc);
  const document = {
    documentElement,
    body,
    getElementById: id => (root.id === id ? root : root.querySelector('#' + id)),
    addEventListener() {},
    querySelector: selector => root.querySelector(selector),
  };
  const context = {
    window: {},
    document,
    localStorage: {getItem: () => null, setItem() {}},
    location: {search: '?series_id=55', href: ''},
    MutationObserver: class { observe() {} disconnect() {} },
    fetch: async (input, options = {}) => {
      const url = String(input);
      calls.push({url, body: options.body || null, method: options.method || 'GET'});
      if (url === '/api/me') return {ok: true, status: 200, json: async () => ({user_id: 42})};
      if (url === '/api/library/55/shikimori-list' && (options.method || 'GET') === 'GET') {
        return {ok: true, status: 200, json: async () => ({...list, ...(refreshList || {}), stale: Boolean((refreshList || {}).stale)})};
      }
      if (url.startsWith('/api/library/55') && (options.method || 'GET') === 'GET') {
        return {ok: true, status: 200, json: async () => libraryPayload(list, episodes, playback, nextId, storyCount)};
      }
      if (url.includes('/shikimori-list') && failPatch) {
        return {ok: false, status: 401, json: async () => ({detail: 'Сессия Shikimori истекла. Подключите аккаунт снова.'})};
      }
      if (url.includes('/shikimori-list')) {
        const body = JSON.parse(options.body);
        return {ok: true, status: 200, json: async () => libraryPayload({...list, ...body, episodes: body.episodes ?? list.episodes})};
      }
      return {ok: true, status: 200, json: async () => ({})};
    },
    setTimeout,
    clearTimeout,
    queueMicrotask,
    URLSearchParams,
    console,
  };
  context.window = context;
  context.globalThis = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(sourcePath, 'utf8'), context);
  await new Promise(resolve => setTimeout(resolve, 0));
  await new Promise(resolve => setTimeout(resolve, 0));
  return {root, calls};
}

test('unlinked Shikimori disables the list editor and keeps the hint', async () => {
  const {root} = await boot({connected: false, linked: false, status: null, score: null, episodes: 0, total: 2});
  assert.match(root.innerHTML, /Подключите Shikimori в настройках/);
  assert.equal(root.querySelector('[data-list-status="completed"]').disabled, true);
  assert.equal(root.querySelector('#list-all').disabled, true);
});

test('a live list read replaces the cached score without an error', async () => {
  const {root} = await boot(
    {connected: true, linked: true, status: 'watching', score: 8, episodes: 1, total: 2},
    false,
    {connected: true, linked: true, status: 'completed', score: 10, episodes: 2, total: 2, stale: false},
  );
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(root.querySelector('[data-list-score="10"]').classList.contains('selected'), true);
  assert.equal(root.querySelector('#list-error').textContent, '');
});

test('a stale list read keeps the editor and only shows a hint', async () => {
  const {root, calls} = await boot(
    {connected: true, linked: true, status: 'watching', score: 8, episodes: 1, total: 2},
    false,
    {connected: true, linked: true, status: 'watching', score: 8, episodes: 1, total: 2, stale: true},
  );
  await new Promise(resolve => setTimeout(resolve, 0));
  await new Promise(resolve => setTimeout(resolve, 0));
  const staleNode = root.querySelector('#list-stale');
  assert.ok(staleNode, 'missing stale hint');
  assert.match(staleNode.textContent, /устаревшими/);
  assert.equal(root.querySelector('#list-error').textContent, '');
});

test('a local-only title stays editable and says it is not on Shikimori', async () => {
  const {root} = await boot({connected: true, linked: false, local_only: true, status: null, score: null, episodes: 0, total: 11});
  assert.match(root.innerHTML, /Только в боте, нет на Shikimori/);
  assert.doesNotMatch(root.innerHTML, /Подключите Shikimori в настройках/);
  assert.equal(root.querySelector('[data-list-status="completed"]').disabled, false);
  assert.equal(root.querySelector('#list-all').disabled, false);
});

test('the main button skips a trailer and counts story episodes', async () => {
  const {root} = await boot(
    {connected: true, linked: false, local_only: true, status: null, score: null, episodes: 0, total: 1},
    false,
    null,
    [
      {id: 1, number: 'Трейлер', title: 'Трейлер', type: 'special', watched: false},
      {id: 2, number: '1', title: '', type: 'ona', watched: false},
    ],
  );
  assert.match(root.querySelector('#play-title').textContent, /Смотреть серию 1/);
  assert.doesNotMatch(root.querySelector('#play-title').textContent, /Трейлер/);
  assert.match(root.innerHTML, /0 из 1/);
  assert.match(root.innerHTML, /1 серия/);
  assert.doesNotMatch(root.innerHTML, /1–2/);
});

test('the watch button names the next unwatched episode, not the watched playback one', async () => {
  const episodes = [
    {id: 1, number: '1 серия', type: 'tv', watched: true},
    {id: 2, number: '2 серия', type: 'tv', watched: true},
    {id: 3, number: '3 серия', type: 'tv', watched: false},
  ];
  const {root} = await boot(
    {connected: true, linked: true, status: 'watching', score: 7, episodes: 2, total: 3, progress: 2},
    false,
    null,
    episodes,
    {episode_id: 2, translation_id: 9, quality: 1080},
    3,
  );
  assert.match(root.querySelector('#play-title').textContent, /Смотреть серию 3/);
  assert.doesNotMatch(root.querySelector('#play-title').textContent, /серию 2/);
  assert.match(root.innerHTML, /2 из 3/);
  assert.match(root.innerHTML, /2 \/ 3/);
});

test('mark all watched sends the whole story count and skips 6.5', async () => {
  const episodes = [
    ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(number => ({id: number, number: `${number} серия`, type: 'tv', watched: false})),
    {id: 65, number: '6.5 серия', type: 'tv', watched: false},
    {id: 99, number: 'Трейлер', type: 'preview', watched: false},
  ];
  const {root, calls} = await boot(
    {connected: true, linked: true, status: 'watching', score: 8, episodes: 2, total: 13, progress: 2},
    false,
    null,
    episodes,
    null,
    null,
    12,
  );
  assert.match(root.querySelector('#list-episodes').textContent, /2 \/ 12/);
  root.querySelector('#list-all').click();
  await new Promise(resolve => setTimeout(resolve, 0));
  const posted = calls.map(call => call.body).filter(body => body && body.includes('mark_all_watched')).map(body => JSON.parse(body));
  assert.equal(posted.length, 1);
  assert.equal(posted[0].episodes, 12);
  assert.notEqual(posted[0].episodes, 13);
});

test('a failed list save keeps the editor and shows the error', async () => {
  const {root, calls} = await boot({connected: true, linked: true, status: 'watching', score: 8, episodes: 1, total: 2}, true);
  root.querySelector('[data-list-score="9"]').click();
  await new Promise(resolve => setTimeout(resolve, 0));
  await new Promise(resolve => setTimeout(resolve, 0));
  const posted = calls.filter(call => String(call.body || '').includes('"score":9'));
  assert.equal(posted.length, 1);
  assert.match(root.querySelector('#list-error').textContent, /истекла/);
  assert.ok(root.querySelector('#list-editor'));
  assert.match(root.innerHTML, /Edgerunners/);
});
