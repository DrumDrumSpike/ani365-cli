const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('ani365_bot/web_static/app.js', 'utf8');
function setup({native = true, telegram = null} = {}) {
  const classes = new Set(), listeners = new Map(), timers = new Map();
  let nextTimer = 0, focused = false, hovered = false;
  const classList = {
    contains: key => classes.has(key), add: key => classes.add(key),
    remove: (...keys) => keys.forEach(key => classes.delete(key)),
    toggle: (key, enabled) => enabled ? classes.add(key) : classes.delete(key),
  };
  const target = name => ({
    addEventListener: (event, fn) => listeners.set(name + event, fn),
    removeEventListener: event => listeners.delete(name + event),
  });
  const exitButton = {matches: () => focused || hovered};
  const surface = {...target('surface'), classList,
    matches: () => focused, querySelector: () => exitButton,
    requestFullscreen: async () => {
      if (!native) throw Error('denied');
      context.document.fullscreenElement = surface;
      listeners.get('docfullscreenchange')();
    },
  };
  const video = {closest: () => surface};
  const button = {};
  const context = {
    document: {...target('doc'), body: {classList},
      exitFullscreen: async () => {
        context.document.fullscreenElement = null;
        listeners.get('docfullscreenchange')?.();
      },
    }, telegram,
    setTimeout: fn => {timers.set(++nextTimer, fn); return nextTimer;},
    clearTimeout: id => timers.delete(id),
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  async function requestVideoFullscreen('),
    source.indexOf('  function loadPlayerSubtitles(')), context);
  const cleanup = context.watchPlayerFullscreen(video, button);
  return {context, classes, video, surface, button, exitButton, listeners, timers, cleanup,
    focus: value => focused = value, hover: value => hovered = value,
    toggle: () => context.playerFullscreen(video),
    idle: () => {const callbacks = [...timers.values()]; timers.clear(); callbacks.forEach(fn => fn());},
  };
}
test('native fullscreen includes ASS surface and toggles repeatedly without Telegram request', async () => {
  let requested = 0;
  const h = setup({telegram: {requestFullscreen: () => requested++}});
  for (let i = 0; i < 3; i++) {
    await h.toggle();
    assert.equal(h.context.document.fullscreenElement, h.surface);
    assert.ok(h.classes.has('player-expanded'));
    await h.toggle();
    assert.equal(h.context.document.fullscreenElement, null);
    assert.ok(!h.classes.has('player-expanded'));
  }
  assert.equal(requested, 0);
  h.cleanup();
});
test('denied native fullscreen uses cinema fallback and restores Telegram BackButton', async () => {
  let requested = 0, exited = 0;
  const back = {isVisible: true, hide() {this.isVisible = false;}, show() {this.isVisible = true;}};
  const telegram = {BackButton: back, requestFullscreen() {requested++; this.isFullscreen = true;},
    exitFullscreen() {exited++; this.isFullscreen = false;}};
  const h = setup({native: false, telegram});
  await h.toggle();
  assert.equal(requested, 1);
  assert.equal(back.isVisible, false);
  assert.ok(h.classes.has('player-expanded'));
  h.listeners.get('dockeydown')({key: 'Escape'});
  assert.equal(exited, 1);
  assert.equal(back.isVisible, true);
  assert.ok(!h.classes.has('player-expanded'));
  h.cleanup();
});
test('external native exit restores interface; idle button respects interaction; cleanup removes listeners and timers', async () => {
  const h = setup();
  await h.toggle();
  h.idle();
  assert.ok(h.classes.has('controls-idle'));
  h.listeners.get('surfacepointermove')();
  assert.ok(!h.classes.has('controls-idle'));
  h.focus(true); h.idle();
  assert.ok(!h.classes.has('controls-idle'));
  h.focus(false); h.listeners.get('surfacefocusout')(); h.idle();
  assert.ok(h.classes.has('controls-idle'));
  await h.context.document.exitFullscreen();
  assert.ok(!h.classes.has('player-expanded'));
  await h.toggle();
  h.cleanup();
  assert.equal(h.listeners.size, 0);
  assert.equal(h.timers.size, 0);
  assert.equal(h.video.togglePlayerFullscreen, undefined);
  assert.ok(!h.classes.has('player-expanded'));
});
test('existing Telegram fullscreen is preserved on cinema exit', async () => {
  let exited = 0;
  const h = setup({native: false, telegram: {isFullscreen: true, exitFullscreen: () => exited++}});
  await h.toggle(); await h.toggle();
  assert.equal(exited, 0);
  h.cleanup();
});
test('subtitles use authenticated fetch, enable native track, and release blob', async () => {
  let request, revoked, appended;
  const track = {track: {}, addEventListener() {}, remove() {}};
  const context = {
    document: {createElement: () => track}, initData: 'signed-init-data', AbortController, Blob,
    URL: {createObjectURL: () => 'blob:captions', revokeObjectURL: url => revoked = url},
    fetch: async (url, options) => {
      request = {url, options};
      return {ok: true, text: async () => 'WEBVTT\n\n00:00.000 --> 00:01.000\nПривет'};
    },
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  function loadPlayerSubtitles('),
    source.indexOf('  async function player(quality)')), context);
  const cleanup = context.loadPlayerSubtitles({appendChild: value => appended = value}, '/api/subtitles/ticket', {});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(request.options.headers['X-Telegram-Init-Data'], 'signed-init-data');
  assert.equal(appended.src, 'blob:captions');
  assert.equal(track.track.mode, 'showing');
  cleanup();
  assert.equal(revoked, 'blob:captions');
  assert.ok(request.options.signal.aborted);
});

test('ASS is passed intact to libass without creating a native text track', async () => {
  const body = fs.readFileSync('tests/fixtures/rendering.ass', 'utf8');
  let options, disposed = false, freed = false, restored;
  const button = {remove() {}};
  const sizeSelect = {value:'default'};
  const sizeLabel = {hidden:true, querySelector: () => sizeSelect};
  const status = {after() {}, parentElement:{querySelector: () => sizeLabel}};
  const context = {
    document: {createElement: tag => tag === 'button' ? button : {addEventListener() {}, remove() {}}},
    initData: '', AbortController,
    SubtitlesOctopus: function(value) {
      this.setRate = this.setIsPaused = () => {};
      options = value; this.worker = {}; this.dispose = () => disposed = true;
      this.freeTrack = () => freed = true; this.setTrack = value => restored = value;
    },
    fetch: async () => ({ok: true, text: async () => body}),
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  function loadPlayerSubtitles('), source.indexOf('  async function player(quality)')), context);
  const video = {setAttribute() {}};
  const cleanup = context.loadPlayerSubtitles(video, '/subtitle', status);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(options.subContent, body);
  assert.equal(options.video, video);
  assert.equal(options.workerUrl, '/assets/subtitles-octopus-worker.js');
  button.onclick(); assert.ok(freed);
  button.onclick(); assert.equal(restored, body);
  options.onReady();
  assert.equal(sizeLabel.hidden, false);
  sizeSelect.value = 'larger'; sizeSelect.onchange();
  assert.notEqual(restored, body);
  assert.equal(restored.split('[Events]')[1], body.split('[Events]')[1]);
  sizeSelect.value = 'default'; sizeSelect.onchange();
  assert.equal(restored, body);
  cleanup(); assert.ok(disposed);
});

test('ASS font loading respects Format, inline overrides and all available faces', async () => {
  const body = '[Script Info]\n[V4+ Styles]\nFormat: Fontsize, Name, Fontname\nStyle: 22,Main,@Tahoma\n[Events]\nDialogue: 0,0:00:01,0:00:02,Main,,0,0,0,,{\\fnImpact\\b1}Title{\\fnGeorgia}Other';
  let options;
  const context = {
    document: {createElement: () => ({addEventListener() {}, remove() {}})},
    initData: '', AbortController,
    SubtitlesOctopus: function(value) {options = value;},
    fetch: async () => ({ok: true, text: async () => body}),
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  function loadPlayerSubtitles('), source.indexOf('  async function player(quality)')), context);
  context.loadPlayerSubtitles({setAttribute() {}}, '/subtitle', {after() {}}, {
    tahoma: ['/tahoma.ttf','/tahomabd.ttf'], impact: ['/impact.ttf'],
    georgia: ['/georgia.ttf','/georgiab.ttf'], unused: ['/unused.ttf'],
  });
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(options.subContent, body);
  assert.deepEqual(Array.from(options.fonts), ['/tahoma.ttf','/tahomabd.ttf','/impact.ttf','/georgia.ttf','/georgiab.ttf']);
});

test('late native fullscreen completion after player close exits and does not revive cinema', async () => {
  const h = setup();
  let complete;
  h.surface.requestFullscreen = () => new Promise(resolve => complete = () => {
    h.context.document.fullscreenElement = h.surface;
    resolve();
  });
  const entering = h.toggle();
  h.cleanup();
  complete();
  await entering;
  assert.equal(h.context.document.fullscreenElement, null);
  assert.ok(!h.classes.has('player-expanded'));
  assert.equal(h.timers.size, 0);
});

test('Telegram fullscreen failure keeps fallback; external exit and cleanup restore state', async () => {
  const callbacks = new Map();
  const telegram = {
    requestFullscreen() {}, isVersionAtLeast: () => true,
    onEvent: (name, fn) => callbacks.set(name, fn),
    offEvent: name => callbacks.delete(name),
  };
  const h = setup({native: false, telegram});
  await h.toggle();
  callbacks.get('fullscreenFailed')({error: 'UNSUPPORTED'});
  assert.ok(h.classes.has('player-expanded'));
  telegram.isFullscreen = true;
  callbacks.get('fullscreenChanged')();
  telegram.isFullscreen = false;
  callbacks.get('fullscreenChanged')();
  assert.ok(!h.classes.has('player-expanded'));
  h.cleanup();
  assert.equal(callbacks.size, 0);
});

test('libass repeated resize preserves paused subtitle pixels when geometry is unchanged', () => {
  const rendererSource = fs.readFileSync('ani365_bot/web_static/subtitles-octopus.js', 'utf8');
  let resets = 0, messages = 0, width = 0, height = 0;
  const canvas = {style: {},
    get width() {return width;}, set width(value) {width = value; resets++;},
    get height() {return height;}, set height(value) {height = value; resets++;},
  };
  const renderer = {video: {getBoundingClientRect: () => ({top: 0})}, canvas,
    canvasParent: {style: {}, getBoundingClientRect: () => ({top: 800})},
    getVideoPosition: () => ({width: 1280, height: 720, x: 0, y: 40}),
    pixelRatio: 1, worker: {postMessage: () => messages++},
  };
  const context = {self: renderer, _computeCanvasSize: (width, height) => ({width, height})};
  vm.createContext(context);
  vm.runInContext(rendererSource.slice(rendererSource.indexOf('    self.resize = function ('),
    rendererSource.indexOf('    self.resizeWithTimeout = function (')), context);
  renderer.resize();
  assert.equal(resets, 2);
  assert.equal(canvas.style.top, '-760px');
  renderer.resize();
  assert.equal(resets, 2, 'unchanged resize must not clear canvas');
  assert.equal(messages, 1);
  renderer.getVideoPosition = () => ({width: 1000, height: 562, x: 0, y: 169});
  renderer.resize();
  assert.equal(resets, 4);
  assert.equal(messages, 2);
});

function episodePlayer({last = false, missingTranslation = false, missingQuality = false, telegramEnabled = false, duration = 100} = {}) {
  const events = {}, calls = [], nodes = {}, intervals = new Map(); let intervalId = 0, playCount = 0;
  const video = {duration, currentTime: 25, pause() {events.pause?.();},
    play: async () => {playCount++;}, addEventListener(name, fn) {events[name] = fn;}};
  for (const key of ['#fullscreen', '#fallback', '#complete-episode', '#player-progress-status', '.player-back', '#player-countdown', '#countdown-seconds', '#cancel-countdown', '#countdown-next']) nodes[key] = {};
  const episodes = [{id: 10, number: '1'}, {id: 20, number: '2'}];
  const groups = id => [{kind: 'sub', language: 'ru', items: [{id, authorsSummary: 'Studio'}]}];
  const state = {selected: {item: {series_id: 1, title: 'Title'}, episodes: last ? episodes.slice(0, 1) : episodes},
    episode: episodes[0], translation: 100};
  const mainButton = {visible:false, disabled:false, text:'', handler:null, setText(value) {this.text = value;}, show() {this.visible = true;}, hide() {this.visible = false;}, enable() {this.disabled = false;}, disable() {this.disabled = true;}, onClick(fn) {this.handler = fn;}, offClick(fn) {if (this.handler === fn) this.handler = null;}};
  const backButton = {visible:false, handler:null, show() {this.visible = true;}, hide() {this.visible = false;}, onClick(fn) {this.handler = fn;}, offClick(fn) {if (this.handler === fn) this.handler = null;}};
  const context = {state, Date, Number, JSON, String, Promise, esc: String, telegram: telegramEnabled ? {MainButton:mainButton, BackButton:backButton, isFullscreen:false, onEvent(){}, offEvent(){}} : null, initData: telegramEnabled ? 'signed-init-data' : '',
    document: {fullscreenElement:null, body:{classList:{contains:()=>false}}, addEventListener(){}, removeEventListener(){}},
    setInterval: fn => { intervals.set(++intervalId, fn); return intervalId; }, clearInterval: id => intervals.delete(id),
    releaseNavigationButtons() {}, playerExtrasMarkup: () => '', playerEpisodeList: () => '', bindPlayerExtras: () => () => {},
    root: {querySelector: key => key === 'video' ? video : nodes[key]},
    api: async (path, options) => {
      calls.push([path, options?.body && JSON.parse(options.body)]);
      if (path === '/api/play') return {media_url: 'video', proxy_url: 'proxy'};
      if (path.includes('/continuation')) {
        if (missingTranslation) return {matched: false, reason: 'Озвучка Studio недоступна для этой серии.'};
        if (missingQuality) return {matched: false, reason: 'Качество 720p недоступно для этого перевода.'};
        return {matched: true, translation_id: 200, quality: 720};
      }
      if (path.includes('/10/translations')) return {groups: groups(100)};
      if (path.includes('/20/translations')) return {groups: missingTranslation ? [] : groups(200)};
      if (path.includes('/qualities')) return {items: missingQuality ? [480] : [720]};
      return {};
    },
    watchPlayerFullscreen: () => () => {}, loadPlayerSubtitles: () => () => {},
    isHlsSource: () => false, setVideoSource: async () => {}, destroyHls() {},
    playerFullscreen() {}, fail(error) {throw error;}, details() {},
    selectEpisode: async id => calls.push(['select', id]),
    qualities: async id => calls.push(['qualities', id]),
  };
  vm.createContext(context);
  const helpers = source.slice(source.indexOf('  function isStoryEpisode('), source.indexOf('  const navItems'));
  vm.runInContext(helpers, context);
  vm.runInContext(source.slice(source.indexOf('  function matchingPlayerTranslation('), source.indexOf("  api('/api/me')")), context);
  return {context, state, calls, events, nodes, intervals, mainButton, backButton, get playCount() {return playCount;}};
}

test('next episode completes before play, preserves translation and quality, ignores stale video events', async () => {
  const h = episodePlayer();
  await h.context.player(720);
  h.events.timeupdate();
  assert.equal(h.nodes['#complete-episode'].hidden, false, 'DOM action appears within two minutes of the end');
  assert.equal(h.nodes['#complete-episode'].textContent, 'Следующая серия');
  const oldTimeupdate = h.events.timeupdate;
  await h.nodes['#complete-episode'].onclick();
  const plays = h.calls.filter(([path]) => path === '/api/play');
  assert.equal(plays.length, 2);
  assert.equal(plays[1][1].episode_id, 20);
  assert.equal(plays[1][1].translation_id, 200);
  assert.equal(plays[1][1].quality, 720);
  assert.ok(h.calls.findIndex(([path]) => path.endsWith('/watched')) < h.calls.lastIndexOf(plays[1]));
  const count = h.calls.length;
  oldTimeupdate();
  await Promise.resolve();
  assert.equal(h.calls.length, count);
  assert.equal(h.calls.find(([path]) => path === '/api/progress')[1].episode_id, 10);
});

test('Telegram BackButton and timed MainButton replace DOM actions and are released on cleanup', async () => {
  const h = episodePlayer({telegramEnabled:true});
  await h.context.player(720);
  assert.equal(h.backButton.visible, true);
  assert.equal(h.nodes['.player-back'].hidden, true);
  h.events.timeupdate();
  assert.equal(h.mainButton.visible, true);
  assert.equal(h.mainButton.text, 'Следующая серия');
  assert.equal(h.nodes['#complete-episode'].hidden, true);
  h.context.state.player.cleanup();
  assert.equal(h.mainButton.visible, false);
  assert.equal(h.mainButton.handler, null);
  assert.equal(h.backButton.visible, false);
});

test('MainButton hides again when seeking back outside the 1-2 minute action window', async () => {
  const h = episodePlayer({telegramEnabled:true, duration:300});
  await h.context.player(720);
  h.events.timeupdate();
  assert.equal(h.mainButton.visible, false);
  h.context.root.querySelector('video').currentTime = 190;
  h.events.timeupdate();
  assert.equal(h.mainButton.visible, true);
  h.context.root.querySelector('video').currentTime = 25;
  h.events.timeupdate();
  assert.equal(h.mainButton.visible, false);
});

test('proxy fallback keeps the current playback position', async () => {
  const h = episodePlayer();
  await h.context.player(720);
  h.nodes['#fallback'].onclick();
  await new Promise(resolve => setImmediate(resolve));
  h.events.loadedmetadata();
  assert.equal(h.context.root.querySelector('video').currentTime, 25);
  assert.equal(h.calls.find(([path]) => path === '/api/progress')[1].position_seconds, 25);
});

test('ended episode offers a cancellable ten-second transition; cancel keeps the player', async () => {
  const h = episodePlayer();
  await h.context.player(720);
  h.events.ended();
  assert.equal(h.nodes['#player-countdown'].hidden, false);
  assert.equal(h.nodes['#countdown-seconds'].textContent, '10');
  h.nodes['#cancel-countdown'].onclick();
  assert.equal(h.nodes['#player-countdown'].hidden, true);
  assert.equal(h.intervals.size, 0);
  assert.equal(h.calls.filter(([path]) => path.endsWith('/watched')).length, 0);
});

test('seeking back cancels the end countdown and its fullscreen overlay stays in the video surface', async () => {
  const h = episodePlayer();
  await h.context.player(720);
  h.events.ended();
  h.context.root.querySelector('video').currentTime = 50;
  h.events.seeking();
  assert.equal(h.nodes['#player-countdown'].hidden, true);
  assert.equal(h.intervals.size, 0);
  const surfaceStart = source.indexOf('<div class="player-surface"><video controls playsinline>');
  const countdown = source.indexOf('<section class="player-countdown"', surfaceStart);
  const surfaceEnd = source.indexOf('</div>${playerEpisodeList', surfaceStart);
  assert.ok(surfaceStart >= 0 && countdown > surfaceStart && countdown < surfaceEnd);
  assert.ok(!fs.readFileSync('ani365_bot/web_static/app.css', 'utf8').includes('.player-expanded .player-countdown'));
});

test('ended episode advances after countdown, after completing the current episode', async () => {
  const h = episodePlayer();
  await h.context.player(720);
  h.events.ended();
  const tick = [...h.intervals.values()][0];
  for (let i = 0; i < 10; i++) tick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.calls.filter(([path]) => path === '/api/play').length, 2);
  assert.equal(h.playCount, 1, 'automatically opened next episode starts playing');
  const plays = h.calls.map(([path], index) => path === '/api/play' ? index : -1).filter(index => index >= 0);
  assert.ok(h.calls.findIndex(([path]) => path.endsWith('/watched')) < plays[1]);
});

test('last episode is marked without opening another player', async () => {
  const h = episodePlayer({last: true});
  await h.context.player(720);
  await h.nodes['#complete-episode'].onclick();
  assert.equal(h.nodes['#complete-episode'].textContent, '✓ Серия просмотрена');
  assert.equal(h.calls.filter(([path]) => path === '/api/play').length, 1);
});

function resumeHarness({translationAvailable = true, qualityAvailable = true, choice = {translation_id: 501, quality: 1080}} = {}) {
  const calls = [];
  const episode = {id: 10, number: '3'};
  const state = {selected: {item: {series_id: 7}, episodes: [episode], playback: {
    episode_id: 10, position_seconds: 47, ...choice,
  }}, episode: null, resumePosition: 47, resumeEpisodeId: 10};
  const context = {
    state, Number, encodeURIComponent, Promise,
    api: async path => {
      calls.push(path);
      if (path.includes('/translations?')) return {groups: [{items: translationAvailable ? [{id: 501}] : [{id: 999}]}]};
      if (path.includes('/qualities')) return {items: qualityAvailable ? [1080, 720] : [720]};
      throw Error('unexpected API request');
    },
    player: async quality => calls.push(['player', state.translation, quality]),
    selectEpisode: async id => calls.push(['select', id, state.resumePosition, state.resumeEpisodeId]),
  };
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('  async function resumeDirect('),
    source.indexOf('  async function selectEpisode(')), context);
  return {context, calls, state};
}

test('resume opens the saved episode, translation and quality directly', async () => {
  const h = resumeHarness();
  await h.context.resumeDirect(10);
  assert.ok(h.calls.some(call => Array.isArray(call) && call[0] === 'player' && call[1] === 501 && call[2] === 1080));
  assert.equal(h.state.resumePosition, 47);
  assert.equal(h.state.resumeEpisodeId, 10);
});

test('resume falls back to source selection without losing the saved position', async () => {
  const h = resumeHarness({translationAvailable: false});
  await h.context.resumeDirect(10);
  assert.ok(h.calls.some(call => Array.isArray(call) && call[0] === 'select' && call[1] === 10 && call[2] === 47));
  assert.equal(h.state.resumePosition, 47);
  assert.equal(h.state.resumeEpisodeId, 10);
});

for (const [option, destination, id] of [['missingTranslation', 'select', 20], ['missingQuality', 'select', 20]]) {
  test(`${option} opens selection`, async () => {
    const h = episodePlayer({[option]: true});
    await h.context.player(720);
    await h.nodes['#complete-episode'].onclick();
    assert.ok(h.calls.some(([path, value]) => path === destination && value === id));
  });
}

test('failed completion keeps current episode and allows retry', async () => {
  const h = episodePlayer();
  const api = h.context.api;
  h.context.api = async (path, options) => {
    if (path.endsWith('/watched')) throw Error('Сеть недоступна');
    return api(path, options);
  };
  await h.context.player(720);
  await h.nodes['#complete-episode'].onclick();
  assert.equal(h.state.episode.id, 10);
  assert.equal(h.nodes['#complete-episode'].disabled, false);
  assert.equal(h.nodes['#player-progress-status'].textContent, 'Сеть недоступна');
  h.context.api = api;
  await h.nodes['#complete-episode'].onclick();
  assert.equal(h.state.episode.id, 20);
});
