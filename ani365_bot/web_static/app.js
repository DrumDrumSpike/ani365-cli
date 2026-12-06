(() => {
  const telegram = window.Telegram && window.Telegram.WebApp;
  const root = document.getElementById('app');
  const initData = telegram ? telegram.initData : '';
  if (telegram) { telegram.ready(); telegram.expand(); }
  const state = { library: [], selected: null, episode: null, translation: null, quality: null, player: null, view: 'home', hls: null, hlsLoad: null, batchDownload: null, resumePosition: 0, resumeEpisodeId: null, catalogSort: 'new' };
  const esc = value => String(value ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (initData) headers['X-Telegram-Init-Data'] = initData;
    if (options.body) headers['Content-Type'] = 'application/json';
    const response = await fetch(path, { ...options, headers, credentials: 'same-origin' });
    if (!response.ok) { const body = await response.json().catch(() => ({})); const detail = typeof body.detail === 'string' ? body.detail : Array.isArray(body.detail) ? body.detail.map(item => item?.msg || 'Некорректные данные.').join(' ') : 'Не удалось выполнить запрос.'; throw new Error(detail); }
    return response.status === 204 ? null : response.json();
  }
  const fail = error => {
    const message = esc(error && error.message || error);
    root.innerHTML = `<div class="empty"><div class="error-card"><h2 class="t-h3">Не удалось загрузить Anime365</h2><p class="t-small">${message}</p><p class="t-small">Сервис не ответил. Это не ваша ошибка.</p><button class="btn btn--sm btn--ghost" id="retry">Повторить</button></div></div>`;
    const retry = root.querySelector('#retry');
    if (retry) retry.onclick = () => { const again = {home, search, library, recommendations, downloads, settings, seasonal}[state.view] || home; again(); };
  };
  function clock(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }
  function pref(key, fallback) {
    try { const value = localStorage.getItem('ani365:pref:' + key); return value == null ? fallback : value; }
    catch (_) { return fallback; }
  }
  function setPref(key, value) {
    try { localStorage.setItem('ani365:pref:' + key, value); } catch (_) {}
  }
  function shortNumber(value) {
    const text = String(value ?? '');
    const match = text.match(/(\d+(?:[.,]\d+)?)/);
    return match ? match[1] : (text || '?');
  }
  function isStoryEpisode(ep) {
    const blob = [ep && ep.type, ep && ep.number, ep && ep.title].filter(Boolean).join(' ');
    return !/trailer|трейлер|special|спешл|preview|\bpv\b|\bcm\b|music|opening|ending|recap/i.test(blob);
  }
  function storyEpisodes(episodes) {
    const story = (episodes || []).filter(isStoryEpisode);
    return story.length ? story : (episodes || []);
  }
  function nextStoryEpisode(episodes) {
    const story = storyEpisodes(episodes);
    return story.find(ep => !ep.watched) || story[story.length - 1] || null;
  }
  function wholeStory(episodes) {
    return storyEpisodes(episodes).filter(ep => {
      const value = episodeNumberValue(ep.number);
      return value > 0 && value === Math.floor(value);
    });
  }
  function playTarget(episodes, playback, preferredId) {
    const story = storyEpisodes(episodes);
    if (preferredId) {
      const chosen = story.find(ep => Number(ep.id) === Number(preferredId));
      if (chosen) return chosen;
    }
    const resume = story.find(ep => Number(ep.id) === Number(playback?.episode_id) && !ep.watched);
    return resume || story.find(ep => !ep.watched) || story[story.length - 1] || null;
  }
  function formatEpisode(value) {
    const text = String(value ?? '').trim();
    if (!text) return 'Серия';
    if (/сери/i.test(text)) return text.charAt(0).toUpperCase() + text.slice(1);
    const match = text.match(/(\d+(?:[.,]\d+)?)/);
    return 'Серия ' + (match ? match[1] : text);
  }
  function seriesCountLabel(count) {
    const n = Number(count) || 0;
    const mod10 = n % 10, mod100 = n % 100;
    const tail = mod10 === 1 && mod100 !== 11 ? 'серия' : mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14) ? 'серии' : 'серий';
    return `${n} ${tail}`;
  }
  const navItems = [
    ['home', 'home', 'Сегодня'],
    ['search', 'search', 'Каталог'],
    ['recommendations', 'spark', 'Подбор'],
    ['library', 'lib', 'Моё'],
  ];
  const moreSections = ['more', 'seasonal', 'recommendations', 'hentai', 'settings'];
  const nativeAvailable = version => Boolean(initData && telegram?.isVersionAtLeast?.(version));
  let adultPreferenceKey;
  function loadAdultPreference(userId) {
    adultPreferenceKey = `ani365:adult-catalog:${userId}`;
    try { state.adultCatalog = localStorage.getItem(adultPreferenceKey) === 'on'; }
    catch (_) { state.adultCatalog = false; }
  }
  function setAdultPreference(enabled) {
    state.adultCatalog = enabled;
    try { localStorage.setItem(adultPreferenceKey, enabled ? 'on' : 'off'); } catch (_) {}
  }
  function more() {
    state.view = 'more';
    const sections = [['seasonal', 'Новинки'], ['settings', 'Настройки']];
    if (state.adultCatalog) sections.push(['hentai', 'Каталог 18+']);
    root.innerHTML = `<section class="page-top"><h1>Ещё</h1></section><div class="group" style="margin:16px 20px">${sections.map(([id, label]) => `<button class="row" data-nav="${id}"><span class="grow">${label}</span><span class="muted">›</span></button>`).join('')}</div><button class="btn btn--ghost back" style="margin:8px 20px">Назад</button>`;
    const backBtn = root.querySelector('.back');
    if (backBtn) backBtn.onclick = home;
  }
  function applyTelegramTheme() {
    document.documentElement.classList.toggle('telegram-theme', Boolean(initData && telegram?.themeParams?.bg_color));
    document.documentElement.dataset.telegramScheme = telegram?.colorScheme || 'dark';
  }
  applyTelegramTheme();
  telegram?.onEvent?.('themeChanged', applyTelegramTheme);
  let homeMainVisible = false;
  let nativeBackVisible = false;
  const resumeFromMainButton = () => root.querySelector('#continue-watching')?.click();
  const navigateBack = () => root.querySelector('.back')?.click();
  function releaseNavigationButtons() {
    if (homeMainVisible) {
      telegram.MainButton.offClick(resumeFromMainButton);
      telegram.MainButton.hide();
      homeMainVisible = false;
    }
    if (nativeBackVisible) {
      telegram.BackButton.offClick(navigateBack);
      telegram.BackButton.hide();
      nativeBackVisible = false;
    }
  }
  function syncNavigationButtons() {
    if (state.view === 'player') return;
    const resume = state.view === 'home' && root.querySelector('#continue-watching');
    const showMain = Boolean(resume && nativeAvailable('6.0') && telegram.MainButton);
    if (showMain !== homeMainVisible) {
      if (showMain) {
        telegram.MainButton.onClick(resumeFromMainButton);
        telegram.MainButton.setText('Продолжить просмотр');
        telegram.MainButton.show();
      } else {
        telegram.MainButton.offClick(resumeFromMainButton);
        telegram.MainButton.hide();
      }
      homeMainVisible = showMain;
    }
    const showBack = Boolean(root.querySelector('.back') && nativeAvailable('6.1') && telegram.BackButton);
    if (showBack !== nativeBackVisible) {
      if (showBack) {
        telegram.BackButton.onClick(navigateBack);
        telegram.BackButton.show();
      } else {
        telegram.BackButton.offClick(navigateBack);
        telegram.BackButton.hide();
      }
      nativeBackVisible = showBack;
    }
  }
  root.addEventListener('click', event => {
    if (event.isTrusted && nativeAvailable('6.1') && pref('haptic', 'on') !== 'off' && event.target.closest('button:not(:disabled)')) {
      telegram.HapticFeedback?.impactOccurred('light');
    }
  }, true);
  function updateAppFullscreen() {
    const active = Boolean(telegram?.isFullscreen || document.fullscreenElement);
    document.body.classList.toggle('app-fullscreen', active);
    root.querySelectorAll('[data-fullscreen] .toggle').forEach(node => node.setAttribute('aria-checked', active ? 'true' : 'false'));
  }
  document.addEventListener('fullscreenchange', updateAppFullscreen);
  telegram?.onEvent?.('fullscreenChanged', updateAppFullscreen);
  async function toggleAppFullscreen(button) {
    try {
      if (telegram?.isFullscreen) telegram.exitFullscreen?.();
      else if (document.fullscreenElement) await document.exitFullscreen();
      else if (telegram?.requestFullscreen) telegram.requestFullscreen();
      else if (document.documentElement.requestFullscreen) await document.documentElement.requestFullscreen();
      else if (button) button.title = 'Полный экран недоступен в этом окне';
    } catch (_) { if (button) button.title = 'Полный экран недоступен в этом окне'; }
    updateAppFullscreen();
  }
  function tabbarHtml() {
    const current = moreSections.includes(state.view) ? 'more' : state.view;
    return `<nav class="tabbar" aria-label="Основная навигация">${navItems.map(([id, name, label]) => `<button type="button" data-nav="${id}" ${current === id ? 'aria-current="page"' : ''} aria-label="${label}">${icon(name, 22)}<span>${label}</span></button>`).join('')}</nav>`;
  }
  function bindNav(scope) {
    scope.querySelectorAll('[data-nav]').forEach(button => {
      if (button.dataset.bound === '1') return;
      button.dataset.bound = '1';
      const target = button.dataset.nav;
      button.onclick = () => ({ home, seasonal, recommendations, search, hentai, library, downloads, more, settings }[target] || home)();
    });
  }
  function addChrome() {
    if (state.player && root.contains && !root.contains(state.player.video)) {
      state.player.cleanup();
      state.player = null;
    }
    const tabbed = ['home', 'search', 'recommendations', 'library', 'downloads'].includes(state.view);
    document.body.classList.toggle('has-tabs', tabbed);
    if (state.view !== 'player' && tabbed && !root.querySelector('.tabbar')) {
      root.insertAdjacentHTML('beforeend', tabbarHtml());
    }
    bindNav(root);
    syncNavigationButtons();
  }
  const chromeObserver = new MutationObserver(() => { addChrome(); });
  chromeObserver.observe(root, { childList: true });
  function back() { home(); }
  function useBack() { syncNavigationButtons(); }
  const shikimoriStatus = status => ({planned:'Запланировано',watching:'Смотрю',rewatching:'Пересматриваю',completed:'Просмотрено',on_hold:'Отложено',dropped:'Брошено'}[status] || status);
  const NOTE_LABEL = {any:'любые', subtitles:'субтитры', voice:'озвучка'};
  async function home() {
    try {
      state.view = 'home';
      root.innerHTML = skeletonHome();
      const data = await api('/api/library');
      if (state.view !== 'home') return;
      state.library = data.items || [];
      const resume = data.continue?.[0];
      const fresh = data.new_episodes || [];
      const bg = resume?.poster_url || '/assets/anime-night.webp';
      const pos = Number(resume?.playback?.position_seconds) || 0;
      const dur = Number(resume?.playback?.duration_seconds) || 0;
      const time = pos ? clock(pos) : '';
      const remain = dur > pos ? 'осталось ' + Math.max(1, Math.round((dur - pos) / 60)) + ' мин' : '';
      const quality = resume?.playback?.quality ? resume.playback.quality + 'p' : '';
      const studio = resume?.playback?.preference_studio || '';
      const meta = [studio, quality, remain].filter(Boolean).join(' · ');
      const pct = dur ? Math.max(4, Math.min(96, Math.round(pos / dur * 100))) : 0;
      const topBar = `<div class="hdr"><div class="brand">ani<b>365</b></div><button class="icon-btn" id="open-catalog" type="button" aria-label="Каталог">${icon('search')}</button></div>`;
      const hero = resume
        ? `<section class="hero"><div class="hero__media"><img src="${esc(bg)}" alt=""></div><div class="hero__shade"></div><div class="hero__bar"><div class="brand">ani<b>365</b></div><button class="icon-btn" id="open-catalog" type="button" aria-label="Каталог">${icon('search')}</button></div><div class="hero__copy"><div class="t-cap">Продолжить</div><h1 class="t-display" style="margin:10px 0 8px;font-size:clamp(32px,9vw,40px)">${esc(resume.title)}</h1>${meta ? `<div class="t-small">${esc(meta)}</div>` : ''}${dur ? `<div class="prog" style="margin:16px 0 0"><i style="width:${pct}%"></i></div>` : ''}<div class="hero__actions"><button class="btn" id="continue-watching" type="button">${icon('play', 18)} Продолжить${time ? ' с ' + esc(time) : ''}</button><button class="icon-btn" id="continue-all" type="button" aria-label="Все серии" style="width:50px;height:50px">${icon('lib', 21)}</button></div></div></section>`
        : (state.library.length ? topBar : `<section class="welcome"><div class="hdr" style="padding-left:0;padding-right:0"><div class="brand">ani<b>365</b></div><button class="icon-btn" id="open-catalog" type="button" aria-label="Каталог">${icon('search')}</button></div><p class="t-cap">ani365</p><h1 class="t-display" style="font-size:34px;margin-top:8px">Ваше аниме<br>в одном месте</h1><p class="t-small" style="margin-top:10px;max-width:300px;font-size:15px">Найдите тайтл, добавьте его в библиотеку и продолжайте с того же места.</p><button class="btn" id="search" type="button" style="margin-top:18px">${icon('search', 18)} Найти аниме</button></section>`);
      const freshCards = fresh.slice(0, 3).map(item => {
        const num = item.last_available_episode_number || '';
        const digits = String(num).match(/(\d+(?:[.,]\d+)?)/);
        const poster = item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : '';
        return `<button class="wide-card" type="button" data-new-series="${esc(item.series_id)}" data-new-episode="${esc(item.last_available_episode_id || '')}">${poster}<span class="wide-card__body"><span class="badge">СЕРИЯ ${esc(digits ? digits[1] : '?')}</span><span class="t-h3" style="font-family:var(--font-display);display:block;margin-top:6px">${esc(item.title)}</span><span class="visually-hidden">${esc(num)}</span></span></button>`;
      }).join('');
      const freshBlock = fresh.length ? `<section style="margin-top:8px"><div class="sechead" style="padding:0 var(--page-x)"><h2>Вышло сегодня</h2><button class="text-link" id="library-updates" type="button">Все ${fresh.length}</button></div><div class="rail">${freshCards}</div></section>` : '';
      const watching = state.library.length ? `<section style="margin-top:18px"><div class="sechead" style="padding:0 var(--page-x)"><h2>Смотрю</h2><button class="text-link" id="library" type="button">Все ${state.library.length}</button></div>${homeCards(state.library, fresh)}</section>` : '';
      root.innerHTML = `<div class="home-page"><div id="home-refresh-indicator" class="home-refresh-indicator" hidden>Потяните вниз для обновления</div>${hero}${freshBlock}${watching}</div>`;
      const searchButton = document.getElementById('search'); if (searchButton) searchButton.onclick = () => search();
      const catalogButton = document.getElementById('open-catalog'); if (catalogButton) catalogButton.onclick = () => search();
      const libraryButton = document.getElementById('library'); if (libraryButton) libraryButton.onclick = () => library();
      const updatesButton = document.getElementById('library-updates'); if (updatesButton) updatesButton.onclick = () => library(true);
      root.querySelectorAll('[data-home-watch]').forEach(button => button.onclick = () => openHomeSeries(Number(button.dataset.homeWatch)));
      root.querySelectorAll('[data-new-series]').forEach(button => button.onclick = () => openNewEpisode(Number(button.dataset.newSeries), Number(button.dataset.newEpisode)));
      bindPosters(root);
      bindHomePullToRefresh();
      if (resume) {
        const seriesId = Number(resume.series_id);
        const all = root.querySelector('#continue-all'); if (all) all.onclick = () => details(seriesId, true);
        const go = root.querySelector('#continue-watching'); if (go) go.onclick = async () => {
          if (!await details(seriesId)) return;
          const playback = state.selected.playback;
          const episodes = state.selected.episodes;
          const target = playTarget(episodes, playback, state.selected.next_episode_id);
          if (!target) return;
          if (!target.watched && Number(target.id) === Number(playback?.episode_id)) return resumeDirect(target.id);
          await continueWithSaved(target.id);
        };
      }
    } catch (error) { fail(error); }
  }
  function episodeNumberValue(value) {
    const numeric = Number(value);
    if (Number.isFinite(numeric)) return numeric;
    const match = String(value ?? '').match(/(?:^|\D)(\d+(?:[.,]\d+)?)/);
    return match ? Number(match[1].replace(',', '.')) : 0;
  }
  function homeCards(items, newEpisodes) {
    if (!items.length) return '<p class="empty" style="padding-top:8px">Пока здесь пусто.</p>';
    const newIds = new Set((newEpisodes || []).map(item => Number(item.series_id)));
    return `<div class="home-rail rail" aria-label="Смотрю сейчас">${items.map(item => {
      const watchedValue = episodeNumberValue(item.last_watched_episode_number);
      const availableValue = episodeNumberValue(item.last_available_episode_number);
      const watched = watchedValue > 0 ? watchedValue : 0;
      const available = availableValue > 0 ? availableValue : 0;
      const isTrailer = /trailer|трейлер/i.test([item.series_type, item.last_watched_episode_number, item.last_available_episode_number].join(' '));
      const hasCount = !isTrailer && available > 0;
      const progress = hasCount ? Math.max(0, Math.min(100, Math.round(watched / available * 100))) : null;
      const progressMarkup = hasCount ? `<span class="home-card-progress" role="progressbar" aria-label="${watched} из ${available} серий" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100"><span style="width:${progress}%"></span></span>` : '';
      const hasNew = newIds.has(Number(item.series_id));
      const badge = hasNew ? '<span class="badge" aria-label="Новая серия" title="Новая серия">NEW</span>' : '';
      const poster = item.poster_url
        ? `<div class="title-card__poster home-poster"><div class="poster-skeleton" aria-hidden="true"></div><img src="${esc(item.poster_url)}" alt="" loading="lazy">${badge}${progressMarkup}</div>`
        : `<div class="title-card__poster poster-fallback">${badge}${progressMarkup}</div>`;
      const countText = isTrailer ? '' : hasCount ? `${watched} из ${available}` : watched > 0 ? `Просмотрено серий: ${watched}` : '';
      return `<article class="title-card home-card"><button class="home-card-button" type="button" data-home-watch="${esc(item.series_id)}">${poster}<strong class="title-card__name" title="${esc(item.title)}">${esc(item.title)}</strong>${countText ? `<span class="title-card__meta">${countText}</span>` : ''}</button></article>`;
    }).join('')}</div>`;
  }
  async function openHomeSeries(seriesId) {
    const loaded = await details(seriesId);
    if (!loaded || Number(state.selected?.item?.series_id) !== Number(seriesId)) return;
    const playback = state.selected.playback;
    const episodes = state.selected.episodes || [];
    const target = playTarget(episodes, playback, state.selected.next_episode_id);
    if (!target) return;
    if (!target.watched && Number(target.id) === Number(playback?.episode_id)) return resumeDirect(target.id);
    await continueWithSaved(target.id);
  }
  function bindHomePullToRefresh() {
    if (!root.addEventListener) return;
    state.homePullCleanup?.();
    const indicator = root.querySelector('#home-refresh-indicator');
    let startY = null, startX = null, pulling = false, busy = false;
    const start = event => {
      if (state.view !== 'home' || window.scrollY > 0 || busy) return;
      startY = event.touches?.[0]?.clientY ?? null;
      startX = event.touches?.[0]?.clientX ?? null;
      pulling = startY !== null && startX !== null;
    };
    const move = event => {
      if (!pulling || startY === null) return;
      const point = event.touches?.[0];
      const distance = Math.max(0, (point?.clientY ?? startY) - startY);
      const horizontal = Math.abs((point?.clientX ?? startX) - startX);
      if (horizontal > distance) { pulling = false; if (indicator) indicator.hidden = true; return; }
      if (indicator) { indicator.hidden = distance < 12; indicator.textContent = distance > 76 ? 'Отпустите, чтобы обновить' : 'Потяните вниз для обновления'; }
    };
    const end = async event => {
      if (!pulling) return;
      const distance = Math.max(0, (event.changedTouches?.[0]?.clientY ?? startY) - startY);
      pulling = false; startY = null; startX = null;
      if (indicator) indicator.hidden = true;
      if (distance < 76 || busy || state.view !== 'home') return;
      busy = true;
      if (indicator) { indicator.hidden = false; indicator.textContent = 'Обновляем…'; }
      await home();
      busy = false;
    };
    root.addEventListener('touchstart', start, {passive: true});
    root.addEventListener('touchmove', move, {passive: true});
    root.addEventListener('touchend', end, {passive: true});
    state.homePullCleanup = () => {
      root.removeEventListener?.('touchstart', start);
      root.removeEventListener?.('touchmove', move);
      root.removeEventListener?.('touchend', end);
    };
  }
  function icon(name, size) {
    const s = size || 20;
    const paths = {
      home: '<path d="M4 11 12 4l8 7"/><path d="M6 10.5V20h12V10.5"/>',
      search: '<circle cx="11" cy="11" r="6.5"/><path d="m16.2 16.2 4 4"/>',
      spark: '<path d="M12 3.2 13.8 8.7 19.3 10.5 13.8 12.3 12 17.8 10.2 12.3 4.7 10.5 10.2 8.7z"/>',
      lib: '<path d="M5 6.2c0-.7.6-1.2 1.3-1.2H9.2v14H6.3c-.7 0-1.3-.5-1.3-1.2zM10.4 7.2h4.2v11.8h-4.2zM15.8 6.2h2.9c.7 0 1.3.5 1.3 1.2v9.4c0 .7-.6 1.2-1.3 1.2h-2.9z" fill="currentColor" stroke="none"/>',
      play: '<path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none"/>',
      back: '<path d="M15 5 8 12l7 7"/>',
      gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3.2v2.3M12 18.5V21M3.2 12h2.3M18.5 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8 5.6 18.4"/>',
      dl: '<path d="M12 4v10"/><path d="m8 10 4 4 4-4"/><path d="M5 19h14"/>',
      bell: '<path d="M6 16V10a6 6 0 1 1 12 0v6l1.4 2H4.6z"/><path d="M10 19a2 2 0 0 0 4 0"/>',
      more: '<circle cx="6" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.2" fill="currentColor" stroke="none"/>',
      x: '<path d="M6 6l12 12M18 6 6 18"/>',
      chev: '<path d="m9 6 6 6-6 6"/>',
      check: '<path d="m5 12 5 5 9-10"/>',
      plus: '<path d="M12 6v12M6 12h12"/>',
    };
    return `<svg class="ico" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || ''}</svg>`;
  }
  function skeletonHome() {
    return `<div class="hdr"><div class="brand">ani<b>365</b></div><div class="skeleton" style="width:40px;height:40px;border-radius:50%"></div></div><div class="skeleton" style="height:250px;border-radius:0 0 28px 28px"></div><div class="page" style="margin-top:22px"><div class="skeleton" style="width:130px;height:12px;margin-bottom:14px"></div><div class="skeleton" style="width:88%;height:34px;margin-bottom:10px"></div><div class="skeleton" style="width:62%;height:34px;margin-bottom:16px"></div><div class="skeleton" style="width:70%;height:14px;margin-bottom:18px"></div><div class="row"><div class="skeleton" style="width:210px;height:50px;border-radius:25px"></div><div class="skeleton" style="width:50px;height:50px;border-radius:50%"></div></div></div><div style="margin-top:28px"><div class="skeleton" style="width:150px;height:22px;margin:0 20px 14px"></div><div class="rail"><div class="skeleton" style="flex:none;width:250px;height:112px;border-radius:18px"></div><div class="skeleton" style="flex:none;width:180px;height:112px;border-radius:18px"></div></div></div>`;
  }
  function bindPosters(scope) {
    scope.querySelectorAll('.home-poster img, .title-card__poster img, .rec-card img, .wide-card img, .lib-row img').forEach(image => {
      const mark = ok => {
        const poster = image.closest('.home-poster, .title-card__poster, .rec-card, .wide-card, .lib-row');
        poster?.classList.add(ok ? 'poster-ready' : 'poster-failed');
        if (ok) image.classList.add('loaded');
        if (!ok && image.replaceWith) {
          const holder = document.createElement('div');
          holder.className = 'catalog-placeholder';
          holder.textContent = 'ani365';
          image.replaceWith(holder);
        }
      };
      image.addEventListener('load', () => mark(true), {once:true});
      image.addEventListener('error', () => mark(false), {once:true});
      if (image.complete && image.naturalWidth === 0) mark(false);
      else if (image.complete) mark(true);
    });
  }
  async function openNewEpisode(seriesId, episodeId) {
    const loaded = await details(seriesId);
    if (!loaded || Number(state.selected?.item?.series_id) !== Number(seriesId)) return;
    if (episodeId && state.selected.episodes.some(item => Number(item.id) === Number(episodeId))) await selectEpisode(episodeId);
  }
  function cards(items) {
    if (!items.length) return '<p class="empty">Пока здесь пусто.</p>';
    return `<div class="stack">${items.map(item => libRow(item)).join('')}</div>`;
  }
  function catalogPoster(item) {
    return item.poster_url
      ? `<div class="title-card__poster"><img src="${esc(item.poster_url)}" alt="" loading="lazy"></div>`
      : `<div class="title-card__poster catalog-placeholder">${item.provider === 'hentai365' ? '18+' : 'ani365'}</div>`;
  }
  function catalogCards(items) {
    if (!items.length) return '';
    return `<div class="grid3">${items.map(item => `<article class="title-card" style="flex:none"><button type="button" data-catalog-series="${esc(item.series_id)}">${catalogPoster(item)}<div class="title-card__name">${esc(item.title)}</div><div class="title-card__meta">${esc(item.year || 'Год не указан')}${item.series_type ? ' · ' + esc(item.series_type) : ''}</div></button></article>`).join('')}</div>`;
  }
  function formatTitleCount(count) { const n = Number(count) || 0; const tail = n % 10 === 1 && n % 100 !== 11 ? 'тайтл' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'тайтла' : 'тайтлов'; return `${n} ${tail}`; }
  function rowMeta(item) {
    const numeric = value => {
      const match = String(value ?? '').match(/(?:^|\D)(\d+(?:[.,]\d+)?)/);
      return match ? Number(match[1].replace(',', '.')) : 0;
    };
    const score = Number(item.shikimori_score);
    const status = item.shikimori_status ? shikimoriStatus(item.shikimori_status).toLowerCase() : '';
    const watched = Math.max(Number(item.shikimori_episodes) || 0, numeric(item.last_watched_episode_number) || 0);
    const available = numeric(item.last_available_episode_number);
    const count = available > 0 ? `${watched}/${available}` : '';
    if (score > 0 && count) return `${score} · ${count}`;
    if (score > 0 && status) return `${score} · ${status}`;
    if (count) return count;
    return status;
  }
  function libRow(item, freshIds) {
    const numeric = value => {
      const match = String(value ?? '').match(/(?:^|\D)(\d+(?:[.,]\d+)?)/);
      return match ? Number(match[1].replace(',', '.')) : 0;
    };
    const watched = Math.max(Number(item.shikimori_episodes) || 0, numeric(item.last_watched_episode_number) || 0);
    const available = numeric(item.last_available_episode_number);
    const hasCount = available > 0 && !/trailer|трейлер/i.test(String(item.series_type || '') + item.last_watched_episode_number);
    const progress = hasCount ? Math.max(0, Math.min(100, Math.round(watched / available * 100))) : 0;
    const meta = rowMeta(item);
    const isNew = freshIds && freshIds.has(Number(item.series_id));
    const poster = item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : '<span class="lib-poster"></span>';
    return `<button class="lib-row" type="button" data-series="${esc(item.series_id)}">${poster}<span class="grow"><span class="t-h3" style="font-size:16px">${esc(item.title)}</span>${meta ? `<span class="t-small" style="display:block;margin:2px 0 8px">${esc(meta)}</span>` : ''}${hasCount ? `<span class="prog"><i style="width:${progress}%"></i></span>` : ''}</span>${isNew ? '<span class="badge">NEW</span>' : ''}<span class="muted">›</span></button>`;
  }
  async function library(onlySeriesIds = null) {
    try {
      state.view = 'library';
      state.libraryFilter = state.libraryFilter || 'watching';
      const data = await api('/api/library');
      let activeDownloads = 0;
      try {
        const jobs = await api('/api/downloads');
        activeDownloads = (jobs.items || []).filter(job => job && (job.status === 'queued' || job.status === 'preparing')).length;
      } catch (_) {}
      const groups = [['watching', 'Смотрю'], ['planned', 'Запланировано'], ['completed', 'Просмотрено'], ['rewatching', 'Пересматриваю'], ['on_hold', 'Отложено'], ['dropped', 'Брошено']];
      const hentaiItems = state.adultCatalog ? (data.hentai_items || []) : [];
      const isUpdates = onlySeriesIds === true;
      const updateSeriesIds = isUpdates ? [...new Set((data.new_episodes || []).map(item => Number(item.series_id)))] : null;
      const freshIds = new Set((data.new_episodes || []).map(item => Number(item.series_id)));
      const total = isUpdates ? updateSeriesIds.length : Object.values(data.groups || {}).reduce((sum, items) => sum + items.length, hentaiItems.length);
      const badge = activeDownloads ? `<span class="badge-count">${activeDownloads}</span>` : '';
      const glyph = name => typeof icon === 'function' ? icon(name, 19) : '';
      root.innerHTML = `<div class="hdr"><h1>${isUpdates ? 'Обновления' : 'Моё'}</h1><div class="hdr-actions"><button class="icon-btn" type="button" id="open-downloads" aria-label="Загрузки">${glyph('dl')}${badge}</button><button class="icon-btn" type="button" data-nav="settings" aria-label="Настройки">${glyph('gear')}</button></div></div><p class="t-small" style="padding:4px var(--page-x) 0">${esc(formatTitleCount(total))}</p><div class="chip-row chip-row--wrap" id="library-chips" style="margin-top:14px"></div><div class="page" style="margin-top:12px"><label class="field"><span class="muted">${glyph('search')}</span><input id="library-search" placeholder="Поиск по моему списку"></label></div><div class="page" id="library-groups" style="margin-top:16px"></div>${isUpdates ? '<div class="page"><button class="btn btn--ghost back" type="button">Назад</button></div>' : ''}`;
      useBack();
      const backBtn = root.querySelector('.back'); if (backBtn) backBtn.onclick = home;
      const downloadsBtn = root.querySelector('#open-downloads'); if (downloadsBtn) downloadsBtn.onclick = () => downloads();
      const search = root.querySelector('#library-search');
      const render = () => {
        const query = search.value.trim().toLocaleLowerCase();
        const allowed = updateSeriesIds ? new Set(updateSeriesIds) : null;
        const chips = groups.map(([status, label]) => {
          const count = (data.groups?.[status] || []).filter(item => !allowed || allowed.has(Number(item.series_id))).length;
          const pressed = state.libraryFilter === status;
          return `<button type="button" class="chip" data-status="${status}" aria-pressed="${pressed ? 'true' : 'false'}">${label} ${count}</button>`;
        });
        if (hentaiItems.length) chips.push(`<button type="button" class="chip" data-status="hentai" aria-pressed="${state.libraryFilter === 'hentai' ? 'true' : 'false'}">18+ ${hentaiItems.length}</button>`);
        const chipHost = root.querySelector('#library-chips');
        if (chipHost) {
          chipHost.innerHTML = chips.join('');
          chipHost.querySelectorAll('[data-status]').forEach(button => button.onclick = () => { state.libraryFilter = button.dataset.status; render(); });
        }
        const pool = state.libraryFilter === 'hentai' ? hentaiItems : (data.groups?.[state.libraryFilter] || []);
        const items = pool.filter(item => (!allowed || allowed.has(Number(item.series_id))) && (!query || String(item.title || '').toLocaleLowerCase().includes(query)));
        const host = root.querySelector('#library-groups');
        const numeric = value => { const match = String(value ?? '').match(/(?:^|\D)(\d+(?:[.,]\d+)?)/); return match ? Number(match[1].replace(',', '.')) : 0; };
        const row = item => {
          const watched = Math.max(Number(item.shikimori_episodes) || 0, numeric(item.last_watched_episode_number) || 0);
          const available = numeric(item.last_available_episode_number);
          const hasCount = available > 0;
          const progress = hasCount ? Math.max(0, Math.min(100, Math.round(watched / available * 100))) : 0;
          const meta = rowMeta(item);
          const poster = item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : '<span class="lib-poster"></span>';
          const isNew = freshIds.has(Number(item.series_id));
          return `<button class="lib-row" type="button" data-series="${esc(item.series_id)}">${poster}<span class="grow"><span class="t-h3" style="font-size:16px">${esc(item.title)}</span>${meta ? `<span class="t-small" style="display:block;margin:2px 0 8px">${esc(meta)}</span>` : ''}${hasCount ? `<span class="prog"><i style="width:${progress}%"></i></span>` : ''}</span>${isNew ? '<span class="badge">NEW</span>' : ''}<span class="muted">›</span></button>`;
        };
        const unlinked = (!query && state.libraryFilter === 'watching') ? (data.unlinked || []) : [];
        if (!total && !unlinked.length && !query) {
          const connect = data.shikimori_connected ? '' : '<button class="btn btn--ghost" type="button" data-nav="settings" style="width:240px">Подключить Shikimori</button>';
          host.innerHTML = `<div class="empty"><div class="empty-art" aria-hidden="true"><span></span><span></span><span></span></div><h2 class="t-h1" style="font-size:26px">Здесь пока тихо</h2><p class="t-small" style="font-size:14.5px;line-height:1.5;max-width:290px">Добавьте первое аниме, и сюда придут прогресс, новые серии и продолжения.</p><button class="btn" type="button" id="empty-search" style="width:240px">Найти аниме</button>${connect}</div>`;
          const emptySearch = host.querySelector && host.querySelector('#empty-search'); if (emptySearch) emptySearch.onclick = () => search();
        } else if (!items.length && unlinked.length) {
          host.innerHTML = `<p class="t-small">Эти тайтлы есть в Shikimori и ещё не привязаны к Anime365.</p><div class="stack">${unlinked.map(entry => `<button class="lib-row" type="button" data-unlinked-title="${esc(entry.title)}"><span class="grow"><span class="t-h3" style="font-size:16px">${esc(entry.title)}</span><span class="t-small" style="display:block">${esc(entry.score ? entry.score + ' · ' : '')}${esc(entry.status ? shikimoriStatus(entry.status) : 'Shikimori')}</span></span><span class="muted">›</span></button>`).join('')}</div>`;
          if (host.querySelectorAll) host.querySelectorAll('[data-unlinked-title]').forEach(button => button.onclick = () => search('anime365', button.dataset.unlinkedTitle));
        } else if (!items.length) {
          host.innerHTML = '<p class="empty">Ничего не найдено.</p>';
        } else {
          const extra = unlinked.length ? `<p class="t-small" style="margin-top:16px">Ещё не привязано к Anime365</p><div class="stack">${unlinked.map(entry => `<button class="lib-row" type="button" data-unlinked-title="${esc(entry.title)}"><span class="grow"><span class="t-h3" style="font-size:16px">${esc(entry.title)}</span><span class="t-small" style="display:block">${esc(entry.score ? entry.score + ' · ' : '')}${esc(entry.status ? shikimoriStatus(entry.status) : 'Shikimori')}</span></span><span class="muted">›</span></button>`).join('')}</div>` : '';
          host.innerHTML = items.map(row).join('') + extra;
          if (host.querySelectorAll) host.querySelectorAll('[data-series]').forEach(button => button.onclick = () => details(Number(button.dataset.series)));
          if (host.querySelectorAll) host.querySelectorAll('[data-unlinked-title]').forEach(button => button.onclick = () => search('anime365', button.dataset.unlinkedTitle));
        }
        if (typeof bindNav === 'function') bindNav(root);
      };
      search.addEventListener('input', render); render();
    } catch (error) { fail(error); }
  }
  function recommendationCards(items) {
    return `<div class="stack">${items.map(item => {
      const poster = item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : '<div class="title-card__poster catalog-placeholder" style="width:96px;height:144px;flex:none">ani365</div>';
      const reason = item.reason ? `<p class="recommendation-reason">${esc(item.reason)}</p><button type="button" class="reason-toggle" data-reason-toggle>Подробнее</button>` : '';
      const missing = item.anime365_series_id ? '' : '<p class="meta">Нет карточки Anime365</p>';
      const watch = item.anime365_series_id ? `<button class="btn btn--sm" type="button" data-recommendation="${esc(item.anime365_series_id)}">${typeof icon === 'function' ? icon('play', 14) : ''} Смотреть</button>` : '';
      const plan = item.shikimori_anime_id ? `<label class="btn btn--sm btn--ghost interest" aria-label="В планы"><input class="sr" type="checkbox" data-interest="${esc(item.shikimori_anime_id)}" ${item.interested ? 'checked' : ''}>В планы</label>` : '';
      return `<article class="rec-card">${poster}<div class="grow" style="display:flex;flex-direction:column;min-width:0"><div class="t-h2" style="font-size:19px">${esc(item.title)}</div><div class="t-small" style="margin:3px 0 8px">${esc(item.year || 'Год не указан')}${item.kind || item.series_type ? ' · ' + esc(item.kind || item.series_type) : ''}</div>${item.reason ? '<div class="t-cap" style="font-size:10px;margin-bottom:4px">Почему вам зайдёт</div>' : ''}${reason}${missing}<div style="display:flex;gap:8px;margin-top:auto;padding-top:10px">${watch}${plan}</div></div></article>`;
    }).join('')}</div>`;
  }
  function bindReasonToggles(scope) {
    scope.querySelectorAll('[data-reason-toggle]').forEach(button => {
      const reason = button.previousElementSibling;
      if (!reason || !reason.classList) return;
      if (reason.clientHeight && reason.scrollHeight <= reason.clientHeight + 1) {
        button.hidden = true;
        return;
      }
      button.onclick = event => {
        event?.preventDefault?.();
        event?.stopPropagation?.();
        const open = reason.classList.toggle('expanded');
        button.textContent = open ? 'Свернуть' : 'Подробнее';
      };
    });
  }
  const RECOMMENDATION_MOODS = [
    ['any', 'Любое'], ['cyberpunk', 'Киберпанк'], ['isekai', 'Исекай'], ['magic', 'Магические битвы'],
    ['swords', 'Мечники/самураи'], ['dark', 'Мрачное'], ['light', 'Лёгкое/комедия'],
    ['romance', 'Романтика'], ['psychological', 'Психологическое'], ['sports', 'Спорт'],
    ['slice', 'Повседневность'],
  ];
  function cleanMoodNote(value) {
    return String(value || '').replace(/[\u0000-\u001f\u007f<>`«»]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80);
  }
  function recommendationMoodKey(chips, note) {
    const chosen = (chips || []).filter(id => id && id !== 'any');
    const ids = chosen.length ? [...chosen].sort() : ['any'];
    const raw = String(note || '');
    const folded = cleanMoodNote(typeof raw.normalize === 'function' ? raw.normalize('NFKC') : raw)
      .toLocaleLowerCase('ru').replace(/ё/g, 'е');
    return ids.join(',') + '|' + folded;
  }
  let recommendationTimer;
  function openRecommendation(items, seriesId) {
    const item = items.find(row => Number(row.anime365_series_id) === Number(seriesId));
    if (!item || !item.anime365_series_id) throw new Error('Карточка Anime365 для этого тайтла не найдена.');
    return api('/api/library', {method:'POST', body:JSON.stringify({
      series_id:item.anime365_series_id, title:item.title, year:item.year == null ? null : String(item.year),
      series_type:item.kind || item.series_type || null, provider:'anime365',
    })}).then(() => details(item.anime365_series_id));
  }
  async function recommendationHistory(source) {
    try {
      state.view = 'recommendations';
      const data = await api(`/api/recommendations/history?source=${encodeURIComponent(source)}`);
      const blocks = (data.items || []).map(pick => {
        const when = new Date(pick.created_at * 1000).toLocaleString('ru-RU');
        const verdict = pick.pair_skipped ? 'Пропущено' : pick.pair_rating ? `Оценка пары: ${pick.pair_rating}` : 'Без отзыва';
        const moodText = pick.mood_label && pick.mood_label !== 'Любое' ? ` · Настроение: ${esc(pick.mood_label)}` : '';
        const liked = (pick.items || []).filter(item => item.interested).map(item => item.title);
        const body = pick.items && pick.items.length ? recommendationCards(pick.items) : `<p class="empty">${esc(pick.notice || 'В этой подборке не было тайтлов.')}</p>`;
        return `<section class="panel"><p class="meta">${esc(when)} · ${esc(verdict)}${moodText}${liked.length ? ` · Интересно: ${esc(liked.join(', '))}` : ''}</p>${body}</section>`;
      }).join('');
      root.innerHTML = `<section class="page-top"><p class="t-cap">${esc(source === 'xai' ? 'Grok' : 'ChatGPT')}</p><h1>История подборок</h1></section><div class="page">${blocks || '<p class="empty">Пока нет прошлых подборок.</p>'}</div><div class="page"><button class="btn btn--ghost back" type="button">Назад</button></div>`;
      useBack(); root.querySelector('.back').onclick = () => recommendations(source);
      bindPosters(root);
      root.querySelectorAll('[data-recommendation]').forEach(button => button.onclick = async () => {
        try { await openRecommendation((data.items || []).flatMap(pick => pick.items || []), button.dataset.recommendation); }
        catch (error) { fail(error); }
      });
      bindReasonToggles(root);
    } catch (error) { fail(error); }
  }
  function continuationRail(items) {
    if (!items.length) return '';
    return `<section style="margin-top:8px"><div class="sechead" style="padding:0 var(--page-x)"><h2 class="t-h3" style="font-family:var(--font-display)">Вышло продолжение</h2><span class="t-small">${items.length}</span></div><div class="rail">${items.map(item => {
      const open = item.anime365_series_id ? ` data-recommendation="${esc(item.anime365_series_id)}"` : '';
      const kind = item.kind === 'movie' ? 'ФИЛЬМ' : (item.episodes ? item.episodes + ' СЕЗОН' : 'ПРОДОЛЖЕНИЕ');
      const caption = item.caption ? `<span class="t-small" style="display:block;margin-top:4px">${esc(item.caption)}</span>` : '';
      return `<button class="wide-card" type="button" style="flex:0 0 280px;height:auto;min-height:96px"${open}>${item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : ''}<span class="wide-card__body"><span class="badge badge--accent">${esc(kind)}</span><span class="t-h3" style="font-family:var(--font-display);display:block;margin-top:5px">${esc(item.title)}</span>${caption}</span></button>`;
    }).join('')}</div></section>`;
  }
  async function recommendations(preferredSource) {
    clearTimeout(recommendationTimer);
    try {
      state.view = 'recommendations';
      const data = await api('/api/recommendations');
      if (state.view !== 'recommendations') return;
      if (!data.shikimori_connected) {
        root.innerHTML = `<section class="page-top"><p class="t-cap">Шаг 1 из 2</p><h1>Какое настроение?</h1><p class="t-small" style="margin-top:8px">Подбор опирается на список и оценки Shikimori.</p></section><section class="page" style="margin-top:16px"><div class="panel"><p>Сначала подключите Shikimori.</p>${data.shikimori_configured ? '<button class="btn" id="connect-shikimori" type="button">Подключить Shikimori</button>' : '<p class="meta">OAuth Shikimori ещё не настроен на сервере.</p>'}</div></section>`;
        const connect = root.querySelector('#connect-shikimori');
        if (connect) connect.onclick = async () => { try { const result = await api('/api/shikimori/connect', {method:'POST'}); location.href = result.authorization_url; } catch (error) { fail(error); } };
        return;
      }
      const source = data.sources[preferredSource] ? preferredSource : (state.recommendationSource || 'openai');
      state.recommendationSource = source;
      const current = data.sources[source];
      const job = current.job;
      const pick = current.pick;
      const moodOptions = data.moods && data.moods.length ? data.moods : RECOMMENDATION_MOODS.map(([id, label]) => ({id, label}));
      const remembered = state.recommendationMood || data.mood || {};
      const selectedMoods = new Set(remembered.chips || ['any']);
      if (![...selectedMoods].some(id => id !== 'any')) { selectedMoods.clear(); selectedMoods.add('any'); }
      let moodNote = cleanMoodNote(remembered.note);
      const rememberMood = () => { state.recommendationMood = {chips: [...selectedMoods], note: moodNote}; };
      const moodKey = () => recommendationMoodKey([...selectedMoods], moodNote);
      const jobForMood = () => Boolean(job && (job.mood_key || 'any|') === moodKey());
      const running = Boolean(job && (job.state === 'queued' || job.state === 'running'));
      const moodActive = () => running && jobForMood();
      const active = moodActive();
      const moodStatus = job && job.mood_label && job.mood_label !== 'Любое' ? ` Настроение: ${job.mood_label}.` : '';
      const statusText = !job ? '' : active && job.state === 'queued' ? `Подбор в очереди.${moodStatus} Можно закрыть приложение — запрос не продублируется.` : active && job.state === 'running' ? `Подбираем аниме.${moodStatus} Прошлая подборка остаётся на экране.` : jobForMood() && job.state === 'failed' ? job.error_message || 'Не удалось подобрать аниме.' : running ? `Для другого настроения подбор ещё идёт${job.mood_label ? `: ${job.mood_label}` : ''}.` : '';
      const statusClass = jobForMood() && job && job.state === 'failed' ? 'error' : 'meta';
      const remaining = Math.max(0, Number(current.daily_limit) - Number(current.daily_used));
      const continuations = data.continuations || [];
      const buttonLabel = active ? 'Обновить статус' : `Подобрать аниме · осталось ${remaining} из ${current.daily_limit}`;
      const showResults = state.recommendationStep !== 'mood' && pick && pick.items && pick.items.length;
      const sourceLine = `<div class="source-line"><button type="button" data-source="openai" aria-pressed="${source === 'openai' ? 'true' : 'false'}">ChatGPT</button><span class="t-small">·</span><button type="button" data-source="xai" aria-pressed="${source === 'xai' ? 'true' : 'false'}">Grok</button></div>`;
      let body = '';
      if (!showResults) {
        const hint = !pick && !active ? '<p class="t-small" style="text-align:center;margin-top:10px">Нажмите «Подобрать аниме». Пришлём не больше двух тайтлов и коротко объясним, почему они могут вам зайти.</p>' : '';
        const emptyNotice = pick && !(pick.items && pick.items.length) ? `<p class="empty">${esc(pick.notice || 'Сейчас нет тайтла, который хорошо подходит. Можно сменить настроение или попробовать другой источник.')}</p>` : '';
        body = `${continuationRail(continuations)}<div class="page" style="margin-top:18px"><div class="t-cap">Шаг 1 из 2</div><h1 class="t-h1" style="margin-top:8px;font-size:29px">Какое настроение?</h1>${emptyNotice}<div class="mood-wrap" style="margin-top:16px">${moodOptions.map(item => `<button type="button" class="chip${selectedMoods.has(item.id) ? ' selected' : ''}" data-mood="${esc(item.id)}" aria-pressed="${selectedMoods.has(item.id) ? 'true' : 'false'}">${esc(item.label)}</button>`).join('')}</div><label class="field" style="margin-top:16px"><input id="mood-note" maxlength="80" value="${esc(moodNote)}" placeholder="или словами: «что-то уютное под дождь»"></label><button class="btn btn--block" id="recommend" type="button" style="margin-top:12px">${buttonLabel}</button>${hint}${sourceLine}<p class="${statusClass}" id="recommendation-error">${esc(statusText)}</p><button class="text-link" id="recommendation-history" type="button" style="display:block;margin:8px auto">История</button></div>`;
      } else {
        const saved = pick.pair_skipped ? 'Пара пропущена.' : pick.pair_rating ? `Ваша оценка пары: ${pick.pair_rating}.` : '';
        const moodLabel = [...selectedMoods].filter(id => id !== 'any').map(id => (moodOptions.find(item => item.id === id) || {}).label).filter(Boolean).join(' · ');
        const oneTitle = (pick.items || []).length === 1;
        const eveningTitle = oneTitle ? 'На вечер' : 'Пара на вечер';
        const eveningQuestion = oneTitle ? 'Как вам?' : 'Как вам пара?';
        const score = pick.pair_rating || Number(data.median_score) || 7;
        body = `<div class="page" style="padding-top:12px;display:flex;justify-content:space-between;align-items:center"><button class="chip" type="button" id="back-mood" style="height:34px">‹ Настроение</button><span class="t-small">${esc(pick.mood_label && pick.mood_label !== 'Любое' ? pick.mood_label : moodLabel)}</span></div><div class="page" style="margin-top:12px"><div class="t-cap">Шаг 2 из 2</div><h1 class="t-h1" style="margin-top:6px;font-size:27px">${eveningTitle}</h1></div><div class="page stack" style="margin-top:12px">${recommendationCards(pick.items)}<section class="score-card"><div class="row" style="justify-content:space-between"><div class="t-h3">${eveningQuestion}</div><div class="t-h2" id="pair-score-value" style="color:var(--accent)">${score}</div></div><input class="range" id="pair-score" type="range" min="1" max="10" value="${score}" style="--fill:${(score - 1) / 9 * 100}%"><div class="row t-small" style="justify-content:space-between"><span>1</span><span>10</span></div><div style="display:flex;gap:8px;margin-top:12px"><button class="btn btn--sm" id="save-feedback" type="button" style="flex:1">Сохранить</button><button class="btn btn--sm btn--ghost" id="skip-pair" type="button">Пропустить</button></div><p class="meta" id="feedback-state">${esc(saved)}</p></section><button class="btn btn--ghost btn--block" id="recommend" type="button">${buttonLabel}</button><p class="${statusClass}" id="recommendation-error">${esc(statusText)}</p>${sourceLine}<button class="text-link" id="recommendation-history" type="button" style="display:block;margin:8px auto">История</button></div>`;
      }
      if (!current.configured) body += '<p class="page meta">Ключ этого источника не настроен на сервере.</p>';
      root.innerHTML = body;
      bindPosters(root);
      root.querySelectorAll('[data-source]').forEach(button => button.onclick = () => { state.recommendationStep = showResults ? 'results' : 'mood'; recommendations(button.dataset.source); });
      const paintMoods = () => {
        root.querySelectorAll('[data-mood]').forEach(button => {
          const on = selectedMoods.has(button.dataset.mood);
          button.classList.toggle('selected', on);
          button.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        const recommend = root.querySelector('#recommend');
        if (recommend && !showResults) recommend.textContent = moodActive() ? 'Обновить статус' : `Подобрать аниме · осталось ${remaining} из ${current.daily_limit}`;
      };
      root.querySelectorAll('[data-mood]').forEach(button => button.onclick = () => {
        const id = button.dataset.mood;
        if (id === 'any') { selectedMoods.clear(); selectedMoods.add('any'); }
        else {
          selectedMoods.delete('any');
          if (selectedMoods.has(id)) selectedMoods.delete(id); else selectedMoods.add(id);
          if (!selectedMoods.size) selectedMoods.add('any');
        }
        rememberMood();
        paintMoods();
      });
      const noteInput = root.querySelector('#mood-note');
      if (noteInput) noteInput.oninput = () => { moodNote = cleanMoodNote(noteInput.value); rememberMood(); paintMoods(); };
      const recommend = root.querySelector('#recommend');
      if (recommend) recommend.onclick = async () => {
        const button = root.querySelector('#recommend');
        try {
          button.disabled = true;
          moodNote = cleanMoodNote(noteInput ? noteInput.value : moodNote);
          state.recommendationStep = 'results';
          await api(`/api/recommendations/${source}`, {method:'POST', body:JSON.stringify({chips:[...selectedMoods], note:moodNote})});
          await recommendations(source);
        } catch (error) {
          const slot = root.querySelector('#recommendation-error');
          if (slot && state.view === 'recommendations') { slot.className = 'error'; slot.textContent = error.message; button.disabled = false; }
          else fail(error);
        }
      };
      const history = root.querySelector('#recommendation-history');
      if (history) history.onclick = () => recommendationHistory(source);
      const backMood = root.querySelector('#back-mood');
      if (backMood) backMood.onclick = () => { state.recommendationStep = 'mood'; recommendations(source); };
      const cards = [...(pick && pick.items || []), ...continuations];
      root.querySelectorAll('[data-recommendation]').forEach(button => button.onclick = async () => {
        try { await openRecommendation(cards, button.dataset.recommendation); }
        catch (error) { fail(error); }
      });
      bindReasonToggles(root);
      const save = root.querySelector('#save-feedback');
      if (save && pick) {
        let selected = pick.pair_rating || 8;
        const range = root.querySelector('#pair-score');
        if (range) range.oninput = () => {
          selected = Number(range.value);
          const label = root.querySelector('#pair-score-value');
          if (label) label.textContent = String(selected);
          range.style.setProperty('--fill', ((selected - 1) / 9 * 100) + '%');
        };
        const send = async skip => {
          const interested = [...root.querySelectorAll('[data-interest]:checked')].map(item => item.dataset.interest);
          const body = {pick_id: pick.id, skip, interested_ids: interested};
          if (!skip) body.pair_rating = selected;
          await api(`/api/recommendations/${source}/feedback`, {method:'POST', body:JSON.stringify(body)});
          await recommendations(source);
        };
        save.onclick = async () => { try { await send(false); } catch (error) { fail(error); } };
        root.querySelector('#skip-pair').onclick = async () => { try { await send(true); } catch (error) { fail(error); } };
      }
      if (running || data.continuations_refreshing) recommendationTimer = setTimeout(() => { if (state.view === 'recommendations') recommendations(source); }, 3000);
    } catch (error) { if (state.view === 'recommendations') fail(error); }
  }
  let seasonalTimer;
  async function seasonal() {
    clearTimeout(seasonalTimer);
    state.view = 'seasonal';
    root.innerHTML = '<p class="status">Загружаем новинки сезона…</p>';
    try {
      const data = await api('/api/seasonal');
      if (state.view !== 'seasonal') return;
      const [season, year] = String(data.season || '').split('_');
      const label = {winter:'Зима', spring:'Весна', summer:'Лето', fall:'Осень'}[season] || '';
      const items = data.items || [];
      const updated = data.updated_at ? new Date(data.updated_at * 1000).toLocaleString('ru-RU') : '';
      root.innerHTML = `<div class="hdr"><button class="icon-btn back" type="button" aria-label="Назад">${icon('back', 20)}</button></div><section class="page-top"><p class="t-cap">${esc(label)} ${esc(year)}</p><h1>Новинки сезона</h1><p class="t-small" style="margin-top:8px">Свежие сезоны с русским переводом.</p>${updated ? `<p class="t-small">Обновлено: ${esc(updated)}${data.stale ? '. Обновление задерживается.' : ''}</p>` : ''}</section><div class="page" style="margin-top:16px">${items.length ? `<div class="grid3">${items.map(item => `<article class="title-card" style="flex:none"><button type="button" data-seasonal="${esc(item.series_id)}">${item.poster_url ? `<div class="title-card__poster"><img src="${esc(item.poster_url)}" alt="" loading="lazy"></div>` : '<div class="title-card__poster catalog-placeholder">ani365</div>'}<div class="title-card__name">${esc(item.title)}</div><div class="title-card__meta">${Number(item.score) > 0 ? '★ ' + esc(item.score) + ' · ' : ''}серий: ${esc(item.available_episodes)}</div></button></article>`).join('')}</div>` : `<p class="empty">${data.updated_at ? 'Пока нет выходящих новинок с русским переводом.' : data.refreshing ? 'Собираем новинки сезона. Список появится автоматически.' : 'Не удалось загрузить новинки. Повторим обновление позже.'}</p>`}<button class="btn btn--ghost" id="reload-seasonal" type="button" style="margin-top:16px">Обновить страницу</button></div>`;
      useBack(); root.querySelector('.back').onclick = () => library();
      root.querySelector('#reload-seasonal').onclick = seasonal;
      root.querySelectorAll('[data-seasonal]').forEach(button => button.onclick = async () => {
        try {
          button.disabled = true;
          const item = items.find(row => Number(row.series_id) === Number(button.dataset.seasonal));
          await api('/api/library', {method:'POST', body:JSON.stringify({
            series_id:item.series_id, title:item.title, year:item.year == null ? null : String(item.year),
            series_type:item.series_type, provider:'anime365',
          })});
          await details(item.series_id);
        } catch (error) { button.disabled = false; fail(error); }
      });
      if (data.refreshing) seasonalTimer = setTimeout(() => { if (state.view === 'seasonal') seasonal(); }, 5000);
    } catch (error) { if (state.view === 'seasonal') fail(error); }
  }
  async function search(provider = 'anime365', initialQuery = '') {
    if (provider === 'hentai365' && !state.adultCatalog) return more();
    state.view = provider === 'hentai365' ? 'hentai' : 'search';
    const adult = state.adultCatalog ? '<button type="button" class="chip" data-provider="hentai365">18+</button>' : '';
    const kind = pref('kind', '');
    root.innerHTML = `<section class="page-top"><h1>${provider === 'hentai365' ? 'Каталог 18+' : 'Каталог'}</h1></section><div class="page" style="margin-top:14px"><label class="field" id="catalog-field"><span style="color:var(--accent)">${icon('search', 18)}</span><input id="query" value="${esc(initialQuery)}" placeholder="Название на русском или английском"><button type="button" id="clear-query" aria-label="Очистить" hidden>${icon('x', 16)}</button></label></div><div class="chip-row chip-row--wrap" style="margin-top:12px">${adult}<button type="button" class="chip" data-nav="seasonal">Новинки</button></div><div class="page" style="margin-top:16px"><div class="sechead"><div class="t-h3" id="catalog-count"></div><button class="text-link" id="catalog-sort" type="button">${state.catalogSort === 'old' ? 'Сначала старые' : 'Сначала новые'} ▾</button></div><div id="results"><p class="t-small">Введите название — по-русски или по-английски.</p></div></div>${provider === 'hentai365' ? '<div class="page"><button class="btn btn--ghost back" type="button">Назад</button></div>' : ''}`;
    useBack();
    const backBtn = root.querySelector('.back'); if (backBtn) backBtn.onclick = () => search('anime365');
    bindNav(root);
    const input = root.querySelector('#query');
    const clearBtn = root.querySelector('#clear-query');
    const paintKind = () => {
      const current = pref('kind', '');
      root.querySelectorAll('[data-kind]').forEach(button => button.setAttribute('aria-pressed', button.dataset.kind === current ? 'true' : 'false'));
    };
    root.querySelectorAll('[data-kind]').forEach(button => button.onclick = () => { setPref('kind', button.dataset.kind); paintKind(); });
    root.querySelectorAll('[data-provider]').forEach(button => button.onclick = () => search(button.dataset.provider));
    let lastItems = [];
    const render = items => {
      lastItems = items || [];
      const sorted = [...lastItems].sort((a, b) => {
        const ay = Number(a.year) || 0, by = Number(b.year) || 0;
        return state.catalogSort === 'old' ? ay - by : by - ay;
      });
      const count = root.querySelector('#catalog-count');
      if (count) count.textContent = sorted.length ? 'Найдено ' + sorted.length : '';
      const host = root.querySelector('#results');
      if (!sorted.length) {
        host.innerHTML = `<div class="empty"><div class="empty-mark">${icon('search', 32)}</div><h2>Ничего не нашлось</h2><p class="t-small" style="font-size:14.5px;line-height:1.5;max-width:290px">Попробуйте название по-русски или по-английски.</p></div>`;
        const reset = root.querySelector('#reset-filters');
        if (reset) reset.onclick = () => { input.value = ''; clearBtn.hidden = true; setPref('kind', ''); paintKind(); host.innerHTML = '<p class="t-small">Введите название — по-русски или по-английски.</p>'; if (count) count.textContent = ''; };
        return;
      }
      host.innerHTML = catalogCards(sorted.map(item => ({...item, provider})));
      bindPosters(host);
      host.querySelectorAll('[data-catalog-series]').forEach(button => button.onclick = async () => {
        try {
          const item = sorted.find(row => Number(row.series_id) === Number(button.dataset.catalogSeries));
          if (!item) throw new Error('Выбранный тайтл больше не найден. Повторите поиск.');
          await api('/api/library', { method:'POST', body: JSON.stringify({ series_id:item.series_id, title:item.title, year:item.year == null ? null : String(item.year), series_type:item.series_type, provider }) });
          await details(item.series_id);
        } catch (error) { fail(error); }
      });
    };
    const run = async () => {
      const query = input.value.trim();
      clearBtn.hidden = !query;
      if (!query) { render(null); root.querySelector('#results').innerHTML = '<p class="t-small">Введите название — по-русски или по-английски.</p>'; root.querySelector('#catalog-count').textContent = ''; return; }
      try {
        const endpoint = provider === 'hentai365' ? '/api/hentai/catalog' : '/api/catalog';
        const data = await api(`${endpoint}?query=${encodeURIComponent(query)}`);
        render(data.items || []);
      } catch (error) {
        root.querySelector('#results').innerHTML = `<div class="error-card"><div class="t-h3">Не удалось загрузить Anime365</div><p class="t-small" style="margin:3px 0 10px">${esc(error.message)}</p><button class="btn btn--sm btn--ghost" id="retry-catalog" type="button">Повторить</button></div>`;
        const retry = root.querySelector('#retry-catalog'); if (retry) retry.onclick = run;
      }
    };
    input.addEventListener('keydown', event => { if (event.key === 'Enter') run(); });
    let timer;
    input.addEventListener('input', () => { clearBtn.hidden = !input.value; clearTimeout(timer); timer = setTimeout(run, 350); });
    clearBtn.onclick = () => { input.value = ''; clearBtn.hidden = true; run(); };
    root.querySelector('#catalog-sort').onclick = () => { state.catalogSort = state.catalogSort === 'old' ? 'new' : 'old'; root.querySelector('#catalog-sort').textContent = (state.catalogSort === 'old' ? 'Сначала старые' : 'Сначала новые') + ' ▾'; if (lastItems.length) render(lastItems); };
    if (initialQuery) run();
  }
  const hentai = () => search('hentai365');
  function backgroundImportText(item) {
    if (!item) return 'Фоновый импорт будет запущен после подключения.';
    const label = {queued:'в очереди',running:'выполняется',ready:'завершён',failed:'ожидает повторной попытки'}[item.state] || item.state;
    const count = item.imported_count ? ` · ${item.imported_count} тайтлов` : '';
    return `Фоновый импорт: ${label}${count}.`;
  }
  function toggleRow(id, label, on) {
    return `<button class="row" type="button" id="${id}"><span class="grow">${label}</span><span class="toggle" aria-checked="${on ? 'true' : 'false'}"></span></button>`;
  }
  async function settings() {
    try {
      state.view = 'settings';
      const data = await api('/api/shikimori/status');
      const kind = pref('kind', 'sub') === 'voice' ? 'voice' : 'sub';
      const quality = pref('quality', '1080');
      const source = state.recommendationSource || 'openai';
      const shiki = data.connected
        ? `<div class="section-label">Shikimori</div><div class="group"><div class="row"><span class="grow">Статус</span><span class="pill" style="color:var(--ok)">Подключён</span></div><label class="row"><span class="grow">Синхронизировать серии</span><input id="shiki-sync" type="checkbox" ${data.sync_enabled ? 'checked' : ''}></label><label class="row"><span class="grow">После финала — «Просмотрено»</span><input id="shiki-auto-complete" type="checkbox" ${data.auto_complete ? 'checked' : ''}></label><div class="row"><span class="t-small">${esc(backgroundImportText(data.background_import))}</span></div><div class="row" style="gap:8px;flex-wrap:wrap"><button class="btn btn--sm" id="save-shiki-settings" type="button">Сохранить</button><button class="btn btn--sm btn--ghost" id="import" type="button">Импорт</button><button class="btn btn--sm btn--ghost" id="disconnect" type="button">Отключить</button></div></div>`
        : `<div class="section-label">Shikimori</div><div class="group"><button class="row" type="button" id="connect"><span class="grow">${data.configured ? 'Подключить Shikimori' : 'OAuth не настроен на сервере'}</span><span class="muted">›</span></button></div>`;
      root.innerHTML = `<div class="hdr"><button class="icon-btn back" type="button" aria-label="Назад">${icon('back', 20)}</button><div class="t-h3">Настройки</div><span style="width:40px"></span></div><div class="page" style="padding-bottom:24px"><div class="section-label">Просмотр</div><div class="group"><button class="row" type="button" id="pref-kind"><span class="grow">Перевод</span><span class="t-small" style="font-size:14px">${kind === 'voice' ? 'Русская озвучка' : 'Русские субтитры'}</span><span class="muted">›</span></button><button class="row" type="button" id="pref-quality"><span class="grow">Качество</span><span class="t-small" style="font-size:14px">${esc(quality)}p</span><span class="muted">›</span></button>${toggleRow('pref-next', 'Автопродолжение', pref('auto-next', 'on') !== 'off')}</div><div class="section-label">Подбор</div><div class="group"><button class="row" type="button" id="pref-source"><span class="grow">Источник</span><span class="t-small" style="font-size:14px">${source === 'xai' ? 'Grok' : 'ChatGPT'}</span><span class="muted">›</span></button></div>${shiki}<div class="section-label">Интерфейс</div><div class="group">${toggleRow('pref-haptic', 'Вибрация', pref('haptic', 'on') !== 'off')}${toggleRow('pref-full', 'Полный экран', Boolean(telegram?.isFullscreen || document.fullscreenElement))}${toggleRow('adult-catalog', 'Каталог 18+', Boolean(state.adultCatalog))}<button class="row" type="button" id="open-seasonal"><span class="grow">Новинки сезона</span><span class="muted">›</span></button>${state.adultCatalog ? '<button class="row" type="button" id="open-hentai"><span class="grow">Открыть каталог 18+</span><span class="muted">›</span></button>' : ''}</div></div>`;
      useBack(); root.querySelector('.back').onclick = () => library();
      const bindToggle = (id, apply) => { const button = root.querySelector('#' + id); if (!button) return; button.onclick = () => { const node = button.querySelector('.toggle'); const next = node.getAttribute('aria-checked') !== 'true'; node.setAttribute('aria-checked', next ? 'true' : 'false'); apply(next, button); }; };
      bindToggle('pref-next', on => setPref('auto-next', on ? 'on' : 'off'));
      bindToggle('pref-haptic', on => setPref('haptic', on ? 'on' : 'off'));
      bindToggle('pref-full', (_on, button) => toggleAppFullscreen(button));
      bindToggle('adult-catalog', on => { setAdultPreference(on); settings(); });
      root.querySelector('#pref-kind').onclick = () => { setPref('kind', pref('kind', 'sub') === 'voice' ? 'sub' : 'voice'); settings(); };
      root.querySelector('#pref-quality').onclick = () => { const order = ['1080', '720', '480']; const next = order[(order.indexOf(pref('quality', '1080')) + 1) % order.length]; setPref('quality', next); settings(); };
      root.querySelector('#pref-source').onclick = () => { state.recommendationSource = (state.recommendationSource || 'openai') === 'openai' ? 'xai' : 'openai'; settings(); };
      root.querySelector('#open-seasonal').onclick = () => seasonal();
      const openHentai = root.querySelector('#open-hentai'); if (openHentai) openHentai.onclick = () => hentai();
      const fullscreen = root.querySelector('#pref-full'); if (fullscreen) fullscreen.setAttribute('data-fullscreen', '1');
      if (data.connected) {
        root.querySelector('#disconnect').onclick = async () => { await api('/api/shikimori', {method:'DELETE'}); settings(); };
        root.querySelector('#save-shiki-settings').onclick = async () => { try { await api('/api/shikimori/settings', {method:'PATCH', body:JSON.stringify({sync_enabled:root.querySelector('#shiki-sync').checked, auto_complete:root.querySelector('#shiki-auto-complete').checked})}); settings(); } catch (error) { fail(error); } };
        root.querySelector('#import').onclick = shikimoriImport;
      } else if (data.configured) {
        root.querySelector('#connect').onclick = async () => { const result = await api('/api/shikimori/connect', {method:'POST'}); location.href = result.authorization_url; };
      }
    } catch (error) { fail(error); }
  }
  function ruBuckets(groups) {
    const find = kind => (groups || []).find(group => group.kind === kind && group.language === 'ru') || null;
    return {sub: find('sub'), voice: find('voice')};
  }
  function teamName(item) { return item?.authorsSummary || item?.title || 'Перевод'; }
  function studioKey(value) {
    return String(value || '').toLowerCase().replace(/[^a-zа-я0-9]+/gi, '');
  }
  function pickTeam(bucket) {
    const items = bucket?.items || [];
    if (!items.length || state.sourceNote) return null;
    const saved = state.selected?.playback?.preference_studio;
    if (saved) {
      const needle = studioKey(saved);
      return items.find(item => {
        const name = studioKey(teamName(item));
        return name && (name.includes(needle) || needle.includes(name));
      }) || null;
    }
    const playbackId = state.selected?.playback?.translation_id;
    return items.find(item => Number(item.id) === Number(playbackId)) || null;
  }
  function titlePage(data) {
    const item = data.item;
    const episodes = data.episodes || [];
    const playback = data.playback;
    const story = storyEpisodes(episodes);
    const counted = wholeStory(episodes);
    const focus = playTarget(episodes, playback, data.next_episode_id);
    const resumeEpisode = focus && !focus.watched && Number(focus.id) === Number(playback?.episode_id) ? focus : null;
    const watchedCount = data.list && data.list.linked && data.list.progress != null
      ? Number(data.list.progress)
      : counted.filter(ep => ep.watched).length;
    const storyTotal = Number(data.story_count) || counted.length;
    const mode = item.notifications_enabled ? item.notification_mode : '';
    const noteLabel = mode ? (NOTE_LABEL[mode] || mode) : 'выкл';
    const statusLabel = item.shikimori_status ? shikimoriStatus(item.shikimori_status) : 'В списке';
    const meta = [item.year, item.series_type, storyTotal ? seriesCountLabel(storyTotal) : ''].filter(Boolean).join(' · ');
    const resumeTime = playback && resumeEpisode ? clock(playback.position_seconds) : '';
    const playLabel = resumeEpisode
      ? `Продолжить серию ${esc(shortNumber(resumeEpisode.number))}${resumeTime ? ' · ' + esc(resumeTime) : ''}`
      : (focus ? `Смотреть серию ${esc(shortNumber(focus.number))}` : 'Смотреть');
    const focusIndex = Math.max(0, episodes.findIndex(ep => Number(ep.id) === Number(focus?.id)));
    const windowStart = Math.max(0, focusIndex - 1);
    const visible = episodes.slice(windowStart, windowStart + 4);
    const rows = visible.map(ep => {
      const current = Number(ep.id) === Number(focus?.id) && playback && Number(playback.episode_id) === Number(ep.id);
      const fresh = !ep.watched && Number(ep.id) === Number(item.last_available_episode_id) && Number(ep.id) !== Number(item.last_watched_episode_id);
      const mark = ep.watched ? icon('check', 18) : fresh ? '<span class="badge">NEW</span>' : current ? `<span style="color:var(--accent)">${icon('play', 16)}</span>` : '';
      const sub = current && playback?.duration_seconds ? `${esc(clock(playback.position_seconds))} из ${esc(clock(playback.duration_seconds))}` : (ep.title ? esc(ep.title) : (fresh ? 'новая' : ''));
      const poster = item.poster_url ? `<img src="${esc(item.poster_url)}" alt="" style="${ep.watched ? 'opacity:.45' : ''}">` : '';
      const bar = current && playback?.duration_seconds ? `<i style="width:${Math.round((playback.position_seconds || 0) / playback.duration_seconds * 100)}%"></i>` : '';
      return `<button class="ep-row" type="button" data-episode="${ep.id}"><span class="ep-thumb">${poster}${bar}</span><span class="grow"><span class="t-h3" style="font-size:15px;display:block">Серия ${esc(shortNumber(ep.number))}</span><span class="t-small" style="font-size:12.5px;display:block">${sub}</span></span>${mark}</button>`;
    }).join('');
    const noteMenu = [['', 'Выключены'], ['any', 'Любая новая серия'], ['subtitles', 'Русские субтитры'], ['voice', 'Русская озвучка']].map(([value, label]) => `<button type="button" data-note="${value}">${label}</button>`).join('');
    const list = data.list || {};
    const listOff = list.connected ? '' : 'disabled';
    const listStatuses = [['planned','Запланировано'],['watching','Смотрю'],['rewatching','Пересматриваю'],['completed','Просмотрено'],['on_hold','Отложено'],['dropped','Брошено']].map(([value, label]) => `<button type="button" class="chip${list.status === value ? ' selected' : ''}" data-list-status="${value}" ${listOff}>${label}</button>`).join('');
    const listScores = [1,2,3,4,5,6,7,8,9,10].map(score => `<button type="button" class="chip${Number(list.score) === score ? ' selected' : ''}" data-list-score="${score}" ${listOff}>${score}</button>`).join('');
    const remoteTotal = Number(list.total) || 0;
    const listTotal = storyTotal && remoteTotal ? Math.min(storyTotal, remoteTotal) : (storyTotal || remoteTotal);
    const listCount = list.linked && list.progress != null ? Number(list.progress) : (Number(list.episodes) || 0);
    const localNote = list.connected && !list.linked ? '<p class="t-small" id="list-local" style="padding:0 16px 8px">Только в боте, нет на Shikimori. Сохранится при следующем изменении.</p>' : '';
    const listEditor = `<div class="section-label" style="margin-top:18px">Список Shikimori</div><div class="group" id="list-editor" style="${list.connected ? '' : 'opacity:.6'}"><div class="row" style="flex-wrap:wrap;gap:8px">${listStatuses}<button type="button" class="chip" id="list-remove" ${listOff}>Убрать из списка</button></div><div class="row" style="flex-wrap:wrap;gap:8px">${listScores}<button type="button" class="chip" id="list-clear-score" ${listOff}>Без оценки</button></div><div class="row" style="gap:8px;flex-wrap:wrap"><button type="button" class="chip" id="list-dec" ${listOff}>−</button><span class="t-h3" id="list-episodes">${esc(listCount)}${listTotal ? ' / ' + esc(listTotal) : ''}</span><button type="button" class="chip" id="list-inc" ${listOff}>+</button><button type="button" class="chip" id="list-all" ${listOff}>Отметить всё просмотренным</button></div>${list.connected ? '' : '<p class="t-small" style="padding:0 16px 8px">Подключите Shikimori в настройках, чтобы менять список.</p>'}${localNote}<p class="t-small" id="list-stale" style="padding:0 16px 4px"></p><p class="t-small" id="list-error" style="color:var(--accent);padding:0 16px 12px"></p></div>`;
    const statusMenu = item.shikimori_status ? [['planned','Запланировано'],['watching','Смотрю'],['rewatching','Пересматриваю'],['completed','Просмотрено'],['on_hold','Отложено'],['dropped','Брошено']].map(([value, label]) => `<button type="button" data-status-set="${value}">${label}</button>`).join('') : '<button type="button" id="choose-shikimori">Привязать Shikimori</button>';
    const more = `<button type="button" id="remove-series">Удалить из списка</button>${item.provider === 'hentai365' ? '' : '<button type="button" id="batch-download">Скачать серии</button><button type="button" id="choose-shikimori">Привязать Shikimori</button>'}${item.shikimori_status ? '<button type="button" id="refresh-shikimori">Обновить обложку</button>' : ''}`;
    const bg = item.poster_url ? `<div class="title-bg"><img src="${esc(item.poster_url)}" alt=""></div>` : '';
    return `<div class="title-hero">${bg}<div class="hdr" style="padding-left:0;padding-right:0"><button class="icon-btn back" type="button" aria-label="Назад">${icon('back', 20)}</button><div class="hdr-actions"><details class="more-pop"><summary class="icon-btn" aria-label="Уведомления">${icon('bell', 18)}</summary><div class="more-pop__menu">${noteMenu}</div></details><details class="more-pop"><summary class="icon-btn" aria-label="Ещё">${icon('more', 18)}</summary><div class="more-pop__menu">${more}</div></details></div></div><div class="title-main">${item.poster_url ? `<img src="${esc(item.poster_url)}" alt="">` : '<div class="detail-poster"></div>'}<div><div class="t-cap">${esc(statusLabel)}${storyTotal ? ' · ' + watchedCount + ' из ' + storyTotal : ''}</div><h1 class="t-h2" style="font-size:26px;font-weight:700;margin:8px 0">${esc(item.title)}</h1><div class="t-small">${esc(meta)}</div></div></div><div style="margin-top:18px"><button class="btn btn--block" id="play-title" type="button">${icon('play', 18)} ${playLabel}</button><div class="title-actions"><details class="more-pop" style="flex:1"><summary class="chip" style="width:100%;justify-content:center;border-radius:12px;height:42px">${icon('bell', 16)} Уведомления: ${esc(noteLabel)}</summary><div class="more-pop__menu">${noteMenu}</div></details><details class="more-pop"><summary class="chip" style="height:42px;border-radius:12px">${esc(statusLabel)} ▾</summary><div class="more-pop__menu">${statusMenu}</div></details></div>${listEditor}<div class="sechead" style="margin-top:18px"><h2 style="font-size:19px">Серии</h2><button class="text-link" id="all-episodes" type="button">${storyTotal ? seriesCountLabel(storyTotal) : ''}</button></div>${rows}</div></div>`;
  }
  function bindTitle(data) {
    const seriesId = data.item.series_id;
    state.listGeneration = (state.listGeneration || 0) + 1;
    const listGeneration = state.listGeneration;
    useBack();
    const backBtn = root.querySelector('.title-hero .back'); if (backBtn) backBtn.onclick = () => back();
    const play = root.querySelector('#play-title');
    if (play) play.onclick = () => {
      const playback = data.playback;
      const target = playTarget(data.episodes, playback, data.next_episode_id);
      if (!target) return;
      const resume = !target.watched && Number(target.id) === Number(playback?.episode_id);
      if (resume && playback?.translation_id && playback?.quality) resumeDirect(target.id);
      else continueWithSaved(target.id);
    };
    root.querySelectorAll('[data-episode]').forEach(button => button.onclick = () => selectEpisode(Number(button.dataset.episode)));
    const all = root.querySelector('#all-episodes');
    if (all) all.onclick = () => { const focus = nextStoryEpisode(data.episodes); if (focus) continueWithSaved(focus.id); };
    const saveNote = async mode => {
      await api(`/api/library/${seriesId}/notifications`, {method:'PATCH', body:JSON.stringify({enabled:Boolean(mode), mode:mode || 'any'})});
      details(seriesId);
    };
    root.querySelectorAll('[data-note]').forEach(button => button.onclick = async () => { try { await saveNote(button.dataset.note); } catch (error) { fail(error); } });
    root.querySelectorAll('[data-status-set]').forEach(button => button.onclick = async () => {
      try {
        await api(`/api/library/${seriesId}/shikimori-list`, {method:'PATCH', body:JSON.stringify({status:button.dataset.statusSet})});
        details(seriesId);
      } catch (error) { fail(error); }
    });
    const listError = message => { const node = root.querySelector('#list-error'); if (node) node.textContent = message || ''; };
    const saveList = async body => {
      state.listEdit = true;
      listError('');
      try {
        await api(`/api/library/${seriesId}/shikimori-list`, {method:'PATCH', body:JSON.stringify(body)});
        await details(seriesId);
      } catch (error) { listError(error.message); }
    };
    const listState = data.list || {};
    if (listState.connected) {
      root.querySelectorAll('[data-list-status]').forEach(button => button.onclick = () => saveList({status:button.dataset.listStatus}));
      root.querySelectorAll('[data-list-score]').forEach(button => button.onclick = () => saveList({score:Number(button.dataset.listScore)}));
      const clearScore = root.querySelector('#list-clear-score');
      if (clearScore) clearScore.onclick = () => saveList({score:0});
      const removeList = root.querySelector('#list-remove');
      if (removeList) removeList.onclick = () => saveList({remove:true});
      const localTotal = Number(data.story_count) || wholeStory(data.episodes || []).length;
      const remoteTotal = Number(listState.total) || 0;
      const total = localTotal && remoteTotal ? Math.min(localTotal, remoteTotal) : (localTotal || remoteTotal);
      let shown = Number(listState.episodes) || 0;
      const paintCount = () => { const node = root.querySelector('#list-episodes'); if (node) node.textContent = total ? `${shown} / ${total}` : String(shown); };
      const paintRemoteList = list => {
        root.querySelectorAll('[data-list-status]').forEach(button => button.classList.toggle('selected', button.dataset.listStatus === list.status));
        root.querySelectorAll('[data-list-score]').forEach(button => button.classList.toggle('selected', Number(button.dataset.listScore) === Number(list.score)));
        shown = Number(list.episodes) || 0;
        paintCount();
        const stale = root.querySelector('#list-stale');
        if (stale) stale.textContent = list.stale ? 'Данные могут быть устаревшими' : '';
        const local = root.querySelector('#list-local');
        if (local) local.textContent = list.linked ? '' : 'Только в боте, нет на Shikimori. Сохранится при следующем изменении.';
        if (state.selected) state.selected.list = {...(state.selected.list || {}), ...list, total: (state.selected.list || {}).total || list.total};
      };
      const changeCount = delta => {
        const next = Math.max(0, shown + delta);
        shown = total ? Math.min(total, next) : next;
        paintCount();
        return saveList({episodes:shown});
      };
      const dec = root.querySelector('#list-dec'); if (dec) dec.onclick = () => changeCount(-1);
      const inc = root.querySelector('#list-inc'); if (inc) inc.onclick = () => changeCount(1);
      const all = root.querySelector('#list-all'); if (all) all.onclick = () => saveList({mark_all_watched:true, episodes: total});
      if (listState.linked) {
        api(`/api/library/${seriesId}/shikimori-list`).then(fresh => {
          if (listGeneration !== state.listGeneration || state.listEdit || state.view !== 'details') return;
          if (!fresh.linked) { details(seriesId); return; }
          paintRemoteList(fresh);
        }).catch(() => {});
      }
    }
    const remove = root.querySelector('#remove-series');
    if (remove) remove.onclick = async () => { try { await api(`/api/library/${seriesId}`, {method:'DELETE'}); home(); } catch (error) { fail(error); } };
    const batch = root.querySelector('#batch-download'); if (batch) batch.onclick = startBatchDownload;
    root.querySelectorAll('#choose-shikimori').forEach(button => button.onclick = () => shikimoriLibraryLinks(seriesId, data.item.title));
    const refresh = root.querySelector('#refresh-shikimori');
    if (refresh) refresh.onclick = async () => { try { refresh.disabled = true; await api(`/api/library/${seriesId}/shikimori-metadata`, {method:'POST'}); details(seriesId); } catch (error) { fail(error); } };
  }
  async function details(seriesId) {
    try {
      state.view = 'details';
      state.teamOpen = false;
      const data = await api(`/api/library/${seriesId}`);
      if (data.item.provider === 'hentai365' && !state.adultCatalog) { more(); return false; }
      state.selected = data;
      root.innerHTML = titlePage(data);
      bindTitle(data);
      bindPosters(root);
      return true;
    } catch (error) { fail(error); return false; }
  }
  function sheetMarkup(buckets, kind, team, qualities, quality) {
    const episode = state.episode;
    const episodes = state.selected.episodes || [];
    const currentId = state.selected.playback?.episode_id;
    const typeBtn = (id, label, miss) => {
      const bucket = buckets[id];
      const enabled = Boolean(bucket && bucket.items && bucket.items.length);
      if (!enabled) return `<button type="button" disabled aria-disabled="true">${label}<span class="seg__miss">${miss}</span></button>`;
      return `<button type="button" data-kind="${id}" aria-selected="${kind === id ? 'true' : 'false'}">${label}</button>`;
    };
    const epCell = ep => {
      const classes = ['ep'];
      if (Number(ep.id) === Number(episode.id)) classes.push('ep--selected');
      else if (ep.watched) classes.push('ep--seen');
      else if (Number(ep.id) === Number(currentId)) classes.push('ep--current');
      if (!ep.watched && Number(ep.id) === Number(state.selected.item.last_available_episode_id)) classes.push('ep--new');
      return `<button type="button" class="${classes.join(' ')}" data-sheet-episode="${ep.id}">${esc(shortNumber(ep.number))}</button>`;
    };
    const story = episodes.filter(ep => !ep.extra);
    const extras = episodes.filter(ep => ep.extra);
    const shown = story.length ? story : episodes;
    const grid = shown.map(epCell).join('') + (story.length && extras.length
      ? `<div class="t-cap" style="grid-column:1/-1;margin-top:8px">Дополнительно</div>${extras.map(epCell).join('')}`
      : '');
    const qualityBtns = (qualities || []).map(value => `<button type="button" data-quality="${value}" aria-selected="${Number(value) === Number(quality) ? 'true' : 'false'}">${esc(value)}p</button>`).join('') || '<button type="button" disabled>нет</button>';
    const teams = state.teamOpen && team ? `<div class="team-list">${(buckets[kind]?.items || []).map(item => `<button type="button" data-team="${item.id}">${esc(teamName(item))}</button>`).join('')}</div>` : '';
    const play = quality ? `Смотреть · ${quality}p` : 'Смотреть';
    const sourceNote = state.sourceNote ? `<p class="t-small" style="color:var(--accent);margin:8px 0 0">${esc(state.sourceNote)}</p>` : '';
    return `<div class="sheet-scrim" id="sheet-scrim"></div><div class="sheet" role="dialog" aria-label="Серия ${esc(shortNumber(episode.number))}"><div class="sheet__grip"></div><div class="sheet__body"><div class="row" style="justify-content:space-between;align-items:flex-start"><div><div class="t-h2">Серия ${esc(shortNumber(episode.number))}</div><div class="t-small" style="margin-top:3px">${esc(state.selected.item.title)}${episode.title ? ' · ' + esc(episode.title) : ''}</div></div><button class="icon-btn" id="close-sheet" type="button" aria-label="Закрыть" style="width:34px;height:34px">${icon('x', 16)}</button></div><div class="t-cap" style="margin:16px 0 10px;color:var(--muted)">Серия</div>${sourceNote}<div class="ep-grid">${grid}</div><div class="t-cap" style="margin:18px 0 10px;color:var(--muted)">Перевод</div><div class="seg">${typeBtn('sub', 'Русские субтитры', 'нет субтитров')}${typeBtn('voice', 'Русская озвучка', 'нет озвучки')}</div><button class="team-row row" id="change-team" type="button" ${team ? '' : 'disabled'}><span class="muted">文</span><span class="grow"><span class="t-h3" style="font-size:14.5px;display:block">${team ? esc(teamName(team)) : 'Нет перевода'}</span><span class="t-small" style="font-size:12px;display:block">${team && !state.sourceNote && studioKey(state.selected?.playback?.preference_studio) && studioKey(teamName(team)).includes(studioKey(state.selected.playback.preference_studio)) ? 'последний выбор · сменить' : team ? 'сменить' : 'для этой серии'}</span></span><span class="muted">›</span></button>${teams}<div class="t-cap" style="margin:18px 0 10px;color:var(--muted)">Качество</div><div class="seg">${qualityBtns}</div>${episode.watched ? '<p class="t-small" style="margin-top:10px">Серия отмечена просмотренной.</p>' : '<button class="text-link" id="mark-watched" type="button" style="margin-top:8px">Отметить просмотренной</button>'}</div><div class="sheet__foot"><button class="btn" id="watch-now" type="button" style="flex:1" ${quality ? '' : 'disabled'}>${icon('play', 18)} ${play}</button><button class="btn btn--ghost" id="download-episode" type="button" style="width:50px;padding:0" aria-label="Скачать" ${quality ? '' : 'disabled'}>${icon('dl', 20)}</button></div></div>`;
  }
  async function paintSheet(kind) {
    const buckets = ruBuckets(state.translationGroups || []);
    const chosen = (buckets[kind]?.items || []).length ? kind : (buckets.sub?.items || []).length ? 'sub' : (buckets.voice?.items || []).length ? 'voice' : kind;
    const team = (buckets[chosen]?.items || []).find(item => Number(item.id) === Number(state.translation)) || pickTeam(buckets[chosen]);
    state.translation = team ? Number(team.id) : null;
    state.sheetKind = chosen;
    if (team) state.lastTeamId = team.id;
    let qualities = state.sheetQualities || [];
    if (team && state.sheetQualitiesFor !== team.id) {
      const data = await api(`/api/translations/${team.id}/qualities?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      qualities = data.items || [];
      state.sheetQualities = qualities;
      state.sheetQualitiesFor = team.id;
    }
    if (!team) { qualities = []; state.sheetQualities = []; state.sheetQualitiesFor = null; }
    const wanted = Number(pref('quality', state.selected.playback?.quality || 1080));
    const quality = qualities.some(value => Number(value) === wanted) ? wanted : qualities[0];
    state.quality = quality || null;
    state.view = 'details';
    root.innerHTML = titlePage(state.selected) + sheetMarkup(buckets, chosen, team, qualities, quality);
    bindTitle(state.selected);
    bindPosters(root);
    const close = () => details(state.selected.item.series_id);
    const scrim = root.querySelector('#sheet-scrim'); if (scrim) scrim.onclick = close;
    const closeBtn = root.querySelector('#close-sheet'); if (closeBtn) closeBtn.onclick = close;
    root.querySelectorAll('[data-sheet-episode]').forEach(button => button.onclick = () => selectEpisode(Number(button.dataset.sheetEpisode)));
    root.querySelectorAll('[data-kind]').forEach(button => button.onclick = async () => {
      setPref('kind', button.dataset.kind);
      state.translation = null;
      state.sheetQualitiesFor = null;
      try { await paintSheet(button.dataset.kind); } catch (error) { fail(error); }
    });
    const change = root.querySelector('#change-team');
    if (change) change.onclick = () => { state.teamOpen = !state.teamOpen; paintSheet(chosen); };
    root.querySelectorAll('[data-team]').forEach(button => button.onclick = async () => {
      state.translation = Number(button.dataset.team);
      state.lastTeamId = state.translation;
      state.teamOpen = false;
      state.sheetQualitiesFor = null;
      try { await paintSheet(chosen); } catch (error) { fail(error); }
    });
    root.querySelectorAll('[data-quality]').forEach(button => button.onclick = () => {
      setPref('quality', button.dataset.quality);
      state.quality = Number(button.dataset.quality);
      paintSheet(chosen);
    });
    const watch = root.querySelector('#watch-now');
    if (watch) watch.onclick = () => { if (state.translation && state.quality) player(Number(state.quality)); };
    const download = root.querySelector('#download-episode');
    if (download) download.onclick = () => { if (state.quality) downloadOptions(Number(state.quality)); };
    const mark = root.querySelector('#mark-watched');
    if (mark) mark.onclick = async () => {
      try {
        mark.disabled = true;
        await api(`/api/library/${state.selected.item.series_id}/episodes/${state.episode.id}/watched`, {method:'POST'});
        details(state.selected.item.series_id);
      } catch (error) { fail(error); }
    };
  }
  async function shikimoriImport() {
    let current;
    try { current = await api('/api/shikimori/status'); } catch(error) { fail(error); return; }
    const selected = new Set(current.background_import?.statuses || ['watching', 'planned', 'completed', 'dropped']);
    root.innerHTML = `<h1>Импорт Shikimori</h1><p class="meta">Фоновый импорт сохранит список и продолжит работу после закрытия Mini App. Ручной вариант оставлен для немедленного обновления.</p><p class="meta">Статус берётся из Shikimori, а прогресс не уменьшается: используется максимум локального и Shikimori.</p><section class="panel">${[['watching','Смотрю'],['planned','Запланировано'],['rewatching','Пересматриваю'],['completed','Просмотрено'],['on_hold','Отложено'],['dropped','Брошено']].map(([value,label]) => `<label><input type="checkbox" value="${value}" ${selected.has(value) ? 'checked' : ''}> ${label}</label><br>`).join('')}</section><p class="meta" id="import-state">${esc(backgroundImportText(current.background_import))}</p><button class="action" id="start-background-import">Импортировать в фоне</button><button class="action secondary" id="start-import">Импортировать сейчас</button><button class="action secondary back">Назад</button>`;
    useBack(); root.querySelector('.back').onclick = settings;
    root.querySelector('#start-background-import').onclick = async () => {
      const button = root.querySelector('#start-background-import');
      try {
        const statuses = [...root.querySelectorAll('input:checked')].map(item => item.value);
        button.disabled = true; button.textContent = 'Ставим в очередь…';
        const data = await api('/api/shikimori/import/background', {method:'POST', body:JSON.stringify({statuses})});
        root.querySelector('#import-state').textContent = 'Фоновый импорт поставлен в очередь. Его можно не ждать.';
        button.textContent = data.background_import.state === 'running' ? 'Импорт выполняется' : 'Импорт в очереди';
      } catch(error) { fail(error); }
    };
    root.querySelector('#start-import').onclick = async () => {
      const button = root.querySelector('#start-import');
      try {
        const statuses = [...root.querySelectorAll('input:checked')].map(item => item.value);
        button.disabled = true; button.textContent = 'Импортируем список…';
        root.querySelector('#import-state').textContent = 'Сохраняем список и первые названия. Остальные будут догружены в фоне.';
        const data = await api('/api/shikimori/import', {method:'POST', body:JSON.stringify({statuses})});
        renderShikimoriImport(data);
      } catch(error) { fail(error); }
    };
  }
  function renderShikimoriImport(data) {
    const unmatched = data.unmatched || [];
    const total = Number(data.unmatched_total ?? unmatched.length);
    root.innerHTML = `<h1>Shikimori импортирован</h1><p class="meta">Импортировано: ${esc(data.imported)} · привязано: ${esc(data.linked)}</p>${data.metadata_refreshing ? '<p class="meta">Остальные названия и обложки догружаются в фоне. Обновите экран через несколько секунд.</p>' : ''}${unmatched.length ? `<button class="action" id="auto-link">Автопривязать по MAL ID</button><p class="meta">Осталось привязать: ${esc(total)}. Автоматически добавляются только точные совпадения ID.</p><div class="inline-actions"><input id="unmatched-query" value="${esc(data.query || '')}" placeholder="Название или Shikimori ID"><button class="action secondary" id="find-unmatched">Найти</button></div><h2>Нужно выбрать Anime365</h2>${unmatched.map(item => `<section class="panel"><strong>${esc(item.title)}</strong><p class="meta">${esc(shikimoriStatus(item.status))} · ${esc(item.episodes)} сер.</p><button class="action secondary" data-direct-link="${esc(item.external_rate_id)}">Проверить MAL ID</button><button class="action secondary" data-match="${esc(item.external_rate_id)}">Подобрать</button></section>`).join('')}${data.next_offset !== null && data.next_offset !== undefined ? '<button class="action secondary" id="more-unmatched">Показать ещё</button>' : ''}` : '<p class="empty">Все импортированные тайтлы привязаны.</p>'}<button class="action secondary back">К настройкам</button>`;
    root.querySelector('.back').onclick = settings;
    const autoLink = root.querySelector('#auto-link');
    if (autoLink) autoLink.onclick = async () => { try {
      autoLink.disabled = true; autoLink.textContent = 'Проверяем MAL ID…';
      const result = await api('/api/shikimori/imports/auto-link', {method:'POST'});
      const current = await api('/api/shikimori/imports?linked=false');
      renderShikimoriImport({imported:data.imported, linked:data.linked + result.linked,
                             unmatched:current.items, unmatched_total:current.total,
                             next_offset:current.next_offset});
    } catch(error) { fail(error); } };
    const findUnmatched = root.querySelector('#find-unmatched');
    if (findUnmatched) findUnmatched.onclick = async () => { try {
      const query = root.querySelector('#unmatched-query').value.trim();
      const found = await api('/api/shikimori/imports?linked=false&query=' + encodeURIComponent(query));
      renderShikimoriImport({...data, unmatched:found.items, unmatched_total:found.total,
                             next_offset:null, query:found.query || query});
    } catch(error) { fail(error); } };
    root.querySelectorAll('[data-direct-link]').forEach(button => button.onclick = async () => { try {
      button.disabled = true; button.textContent = 'Проверяем MAL ID…';
      await api('/api/shikimori/imports/' + encodeURIComponent(button.dataset.directLink) + '/auto-link', {method:'POST'});
      const current = await api('/api/shikimori/imports?linked=false');
      renderShikimoriImport({imported:data.imported, linked:data.linked + 1,
                             unmatched:current.items, unmatched_total:current.total,
                             next_offset:current.next_offset});
    } catch(error) { fail(error); } });
    const more = root.querySelector('#more-unmatched');
    if (more) more.onclick = async () => { try {
      const next = await api('/api/shikimori/imports?linked=false&offset=' + encodeURIComponent(data.next_offset));
      renderShikimoriImport({...data, unmatched:[...unmatched, ...next.items],
                             unmatched_total:next.total, next_offset:next.next_offset});
    } catch(error) { fail(error); } };
    root.querySelectorAll('[data-match]').forEach(button => button.onclick = () => shikimoriCandidates(button.dataset.match));
  }
  async function shikimoriCandidates(rateId) {
    try {
      const data = await api('/api/shikimori/imports/' + encodeURIComponent(rateId) + '/candidates');
      root.innerHTML = `<h1>Выберите Anime365</h1><p class="meta">${esc(data.rate.title)}${data.verified_mal_available ? ' · найдена надёжная привязка по MAL ID' : ' · выбор без MAL ID нужно подтвердить вручную'}</p>${data.candidates.length ? data.candidates.map(item => `<section class="panel"><strong>${esc(item.title)}</strong><p class="meta">${esc(item.year || '')} ${esc(item.type || '')} · ${esc(item.match_reason)}${item.verified_mal ? ' · проверено' : ''}</p><button class="action" data-link="${item.series_id}" data-verified="${item.verified_mal}">${item.verified_mal ? 'Привязать по MAL' : 'Выбрать вручную'}</button></section>`).join('') : '<p class="empty">Кандидатов не найдено. Добавьте тайтл через каталог и попробуйте позже.</p>'}<button class="action secondary back">Назад</button>`;
      root.querySelector('.back').onclick = () => shikimoriImport();
      root.querySelectorAll('[data-link]').forEach(button => button.onclick = async () => {
        try {
          await api('/api/shikimori/imports/' + encodeURIComponent(rateId) + '/link', {
            method:'POST', body:JSON.stringify({series_id:Number(button.dataset.link),
                                                 confirm_manual:button.dataset.verified !== 'true'}),
          });
          const imported = await api('/api/shikimori/imports?linked=false');
          renderShikimoriImport({imported:0, linked:0, unmatched:imported.items,
                                 unmatched_total:imported.total, next_offset:imported.next_offset});
        } catch(error) { fail(error); }
      });
    } catch(error) { fail(error); }
  }
  async function shikimoriLibraryLinks(seriesId, initialQuery) {
    const render = async query => {
      try {
        const data = await api(`/api/library/${seriesId}/shikimori-rates?query=${encodeURIComponent(query)}`);
        root.innerHTML = `<h1>Привязать Shikimori</h1><p class="meta">Выберите тайтл из вашего импортированного списка. Это изменит только вашу привязку; общие MAL-сопоставления не меняются вручную.</p><input id="shiki-link-query" value="${esc(query)}" placeholder="Название или Shikimori ID"><button class="action" id="find-shiki-rate">Найти</button>${data.items.length ? data.items.map(item => `<section class="panel"><strong>${esc(item.title)}</strong><p class="meta">${esc(shikimoriStatus(item.status))} · ${esc(item.episodes)} сер. · Shikimori #${esc(item.external_anime_id)}</p><button class="action" data-shiki-rate="${esc(item.external_rate_id)}">Привязать</button></section>`).join('') : '<p class="empty">Совпадений нет. Сначала импортируйте этот статус в настройках Shikimori или уточните название.</p>'}<button class="action secondary back">Назад</button>`;
        useBack(); root.querySelector('.back').onclick = () => details(seriesId);
        root.querySelector('#find-shiki-rate').onclick = () => render(root.querySelector('#shiki-link-query').value);
        root.querySelectorAll('[data-shiki-rate]').forEach(button => button.onclick = async () => { try {
          await api(`/api/library/${seriesId}/shikimori-link`, {method:'POST', body:JSON.stringify({external_rate_id:button.dataset.shikiRate})});
          details(seriesId);
        } catch(error) { fail(error); } });
      } catch(error) { fail(error); }
    };
    await render(initialQuery);
  }
  async function continueWithSaved(episodeId) {
    const seriesId = state.selected?.item?.series_id;
    const playback = state.selected?.playback;
    if (!seriesId) return selectEpisode(episodeId);
    try {
      const data = await api(`/api/library/${seriesId}/episodes/${episodeId}/continuation`);
      if (!data.matched) {
        await selectEpisode(episodeId, data.reason || '');
        return;
      }
      state.qualityNote = data.stepped_down && data.saved_quality && data.quality && Number(data.saved_quality) !== Number(data.quality)
        ? `${data.saved_quality}p нет, включили ${data.quality}p`
        : '';
      state.sourceNote = '';
      state.episode = state.selected.episodes.find(item => Number(item.id) === Number(episodeId));
      state.translation = Number(data.translation_id);
      if (Number(playback?.episode_id) === Number(episodeId)) {
        state.resumePosition = Number(playback?.position_seconds) || 0;
        state.resumeEpisodeId = Number(episodeId);
      } else {
        state.resumePosition = 0;
        state.resumeEpisodeId = null;
      }
      await player(Number(data.quality));
    } catch (_) {
      state.sourceNote = '';
      await selectEpisode(episodeId);
    }
  }
  async function resumeDirect(episodeId) {
    try {
      const playback = state.selected?.playback;
      state.episode = state.selected.episodes.find(item => Number(item.id) === Number(episodeId));
      state.resumePosition = Number(playback?.position_seconds) || 0;
      state.resumeEpisodeId = Number(episodeId);
      if (playback?.preference_kind && playback?.preference_studio) {
        await continueWithSaved(episodeId);
        return;
      }
      if (!playback?.translation_id || !playback?.quality) {
        await selectEpisode(episodeId);
        return;
      }
      const data = await api(`/api/episodes/${episodeId}/translations?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      const translation = data.groups?.flatMap(group => group.items || []).find(item => Number(item.id) === Number(playback.translation_id));
      if (!translation) { await selectEpisode(episodeId); return; }
      const qualities = await api(`/api/translations/${translation.id}/qualities?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      if (!qualities.items?.some(value => Number(value) === Number(playback.quality))) {
        await selectEpisode(episodeId);
        return;
      }
      state.translation = Number(translation.id);
      await player(Number(playback.quality));
    } catch (_) {
      // If metadata or the saved choice is stale, let the user choose a current source.
      await selectEpisode(episodeId);
    }
  }
  async function selectEpisode(episodeId, note) {
    try {
      state.sourceNote = note || '';
      state.episode = state.selected.episodes.find(item => Number(item.id) === Number(episodeId));
      if (!state.episode) throw new Error('Серия больше недоступна.');
      const data = await api(`/api/episodes/${episodeId}/translations?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      state.translationGroups = data.groups || [];
      state.translation = null;
      state.sheetQualitiesFor = null;
      state.teamOpen = false;
      await paintSheet(pref('kind', 'sub') === 'voice' ? 'voice' : 'sub');
    } catch (error) { fail(error); }
  }
  async function downloads() {
    try {
      state.view = 'downloads';
      const data = await api('/api/downloads');
      const rows = (data.items || []).map(job => {
        const active = job.status === 'preparing' || job.status === 'queued';
        const poster = job.poster_url ? `<img src="${esc(job.poster_url)}" alt="" style="width:48px;height:72px;border-radius:8px;object-fit:cover">` : '<span class="lib-poster" style="width:48px;height:72px"></span>';
        const line = `${esc(formatEpisode(job.episode_number))} · ${esc(job.quality)}p${job.delivery === 'telegram' ? ' · Telegram' : ''}`;
        const foot = job.status === 'preparing' ? `<div class="row t-small" style="justify-content:space-between;margin-top:10px"><span style="color:var(--accent)">${esc(jobStatus(job.status))}</span></div>` : job.status === 'sent' ? '<span class="pill ok">Отправлено в чат ✓</span>' : `<span class="pill">${esc(jobStatus(job.status))}</span>`;
        const actions = `${job.status === 'ready' ? `<button class="btn btn--sm" type="button" data-file="${esc(job.id)}" style="margin-top:8px">Скачать MKV</button>` : ''}${active ? `<button class="icon-btn" type="button" data-cancel="${esc(job.id)}" aria-label="Отменить" style="width:34px;height:34px">${icon('x', 16)}</button>` : ''}`;
        return `<article class="dl-card${job.status === 'preparing' ? ' dl-card--active' : ''}"><div class="row">${poster}<div class="grow"><div class="t-h3" style="font-size:15px">${esc(job.series_title || ('Аниме #' + job.series_id))}</div><div class="t-small" style="margin:2px 0 8px">${line}</div>${job.status === 'preparing' ? '<div class="prog" style="height:5px"><i style="width:40%"></i></div>' : foot}</div>${actions}</div></article>`;
      }).join('');
      const hasFinished = (data.items || []).some(job => !['queued', 'preparing'].includes(job.status));
      root.innerHTML = `<div class="hdr"><button class="icon-btn back" type="button" aria-label="Назад">${icon('back', 20)}</button></div><section class="page-top"><h1>Загрузки</h1><p class="t-small" style="margin-top:6px">Файл придёт в чат с ботом или скачается здесь. Собирается без перекодирования.</p></section><div class="page" style="margin-top:16px">${rows || '<p class="empty">Нет активных или готовых загрузок.</p>'}<div class="t-cap" style="margin:22px 0 12px;color:var(--muted)">Быстрые действия</div><button class="row" type="button" id="download-batch" style="padding:14px;border-radius:var(--r-lg);background:var(--surface-2);width:100%"><span style="color:var(--accent)">${icon('dl')}</span><span class="grow"><span class="t-h3" style="font-size:15px;display:block">Скачать несколько серий</span><span class="t-small" style="display:block">Например, 7–12, всё в одном качестве</span></span><span class="muted">›</span></button><div style="display:flex;gap:8px;margin-top:16px"><button class="btn btn--sm btn--ghost" id="refresh" type="button">Обновить</button>${hasFinished ? '<button class="btn btn--sm btn--ghost" id="clear" type="button">Скрыть завершённые</button>' : ''}</div></div>`;
      useBack();
      root.querySelector('.back').onclick = () => library();
      root.querySelector('#refresh').onclick = downloads;
      root.querySelector('#download-batch').onclick = () => state.selected ? startBatchDownload() : library();
      const clear = root.querySelector('#clear');
      if (clear) clear.onclick = async () => { try { await api('/api/downloads/clear', {method:'POST'}); downloads(); } catch (error) { fail(error); } };
      root.querySelectorAll('[data-cancel]').forEach(button => button.onclick = async () => { try { await api('/api/downloads/' + encodeURIComponent(button.dataset.cancel), {method:'DELETE'}); downloads(); } catch (error) { fail(error); } });
      root.querySelectorAll('[data-file]').forEach(button => button.onclick = async () => { try { const ticket = await api('/api/downloads/' + encodeURIComponent(button.dataset.file) + '/ticket', {method:'POST'}); location.href = ticket.url; } catch (error) { fail(error); } });
    } catch (error) { fail(error); }
  }
  async function qualities(translationId) { try { state.translation = translationId; const data = await api(`/api/translations/${translationId}/qualities?series_id=${encodeURIComponent(state.selected.item.series_id)}`); state.view = 'details'; root.innerHTML = `<h1>Качество</h1>${data.items.map(value => `<section class="panel"><strong>${value}p</strong><div><button class="action" data-watch="${value}">Смотреть</button><button class="action secondary" data-download="${value}">Скачать</button></div></section>`).join('')}<button class="action secondary back">Назад</button>`; root.querySelector('.back').onclick = () => selectEpisode(state.episode.id); root.querySelectorAll('[data-watch]').forEach(button => button.onclick = () => player(Number(button.dataset.watch))); root.querySelectorAll('[data-download]').forEach(button => button.onclick = () => downloadOptions(Number(button.dataset.download))); } catch(error) { fail(error); } }
  function downloadOptions(quality) { state.view = 'downloads'; root.innerHTML = `<h1>Скачать</h1><p class="meta">${esc(state.selected.item.title)} · ${esc(formatEpisode(state.episode.number))} · ${quality}p</p><section class="panel"><strong>Эта серия</strong><p class="meta">Подготовим MKV без перекодирования.</p><button class="action" id="download-browser">Скачать в Mini App</button><button class="action secondary" id="download-telegram">Отправить в Telegram</button></section><section class="panel"><strong>В поездку</strong><p class="meta">Поставить в очередь следующую серию или несколько непросмотренных.</p><button class="action secondary" id="download-travel">Выбрать серии</button></section><button class="action secondary back">Назад</button>`; root.querySelector('#download-browser').onclick = () => queueDownload(quality, 'browser'); root.querySelector('#download-telegram').onclick = () => queueDownload(quality, 'telegram'); root.querySelector('#download-travel').onclick = () => travelMode(quality); root.querySelector('.back').onclick = () => qualities(state.translation); }
  async function queueDownload(quality, delivery) { try { state.view = 'downloads'; const job = await api('/api/downloads', {method:'POST',body:JSON.stringify({series_id:state.selected.item.series_id,episode_id:state.episode.id,translation_id:state.translation,quality,delivery})}); root.innerHTML = `<h1>Подготовка поставлена в очередь</h1><p class="meta">${esc(formatEpisode(state.episode.number))} · ${quality}p</p><p id="job-status">${esc(job.status)}</p><button class="action secondary" id="downloads">Все загрузки</button><button class="action secondary back">К аниме</button>`; root.querySelector('#downloads').onclick = downloads; root.querySelector('.back').onclick = () => details(state.selected.item.series_id); const poll = async () => { const current = await api('/api/downloads/' + encodeURIComponent(job.id)); const node = root.querySelector('#job-status'); if (!node) return; node.textContent = jobStatus(current.status); if (current.status === 'ready') { const ticket = await api('/api/downloads/' + encodeURIComponent(job.id) + '/ticket', {method:'POST'}); node.innerHTML = `<a class="action" href="${ticket.url}">Скачать готовый MKV</a>`; return; } if (current.status === 'queued' || current.status === 'preparing') setTimeout(() => poll().catch(()=>{}), 2500); }; setTimeout(() => poll().catch(()=>{}), 1500); } catch(error) { fail(error); } }
  const jobStatus = status => ({queued:'В очереди',preparing:'Подготавливается',ready:'Готово',sent:'Отправлено в Telegram',failed:'Не удалось подготовить',cancelled:'Отменено',expired:'Срок хранения истёк'}[status] || status);
  async function travelMode(quality) { state.view = 'downloads'; root.innerHTML = `<h1>В поездку</h1><p class="meta">${esc(state.selected.item.title)} · ${quality}p. В очередь попадёт текущая серия, если она ещё не просмотрена, и следующие. Для каждой берётся та же студия и тип; если качества нет, берётся ближайшее меньшее.</p><section class="panel"><label>Куда отправить<select id="travel-delivery"><option value="browser">Скачать через Mini App</option><option value="telegram">Отправить в Telegram</option></select></label></section><button class="action" data-travel-count="1">Текущую серию</button><button class="action" data-travel-count="3">Текущую и следующие 2</button><button class="action" data-travel-count="5">Текущую и следующие 4</button><button class="action secondary" data-travel-all="true">Все непросмотренные от текущей</button><button class="action secondary back">Назад</button>`; useBack(); root.querySelector('.back').onclick = () => qualities(state.translation); const start = async (count, allAvailable) => { try { const data = await api('/api/travel', {method:'POST',body:JSON.stringify({series_id:state.selected.item.series_id,anchor_episode_id:state.episode.id,translation_id:state.translation,quality,count,all_available:allAvailable,delivery:root.querySelector('#travel-delivery').value})}); root.innerHTML = `<h1>Подготовка поставлена в очередь</h1><p class="meta">Добавлено: ${esc(data.queued)} из ${esc(data.requested)}. ${esc(data.message)}</p>${data.skipped_episodes.length ? `<p class="meta">Нет подходящего перевода у серий: ${esc(data.skipped_episodes.join(', '))}</p>` : ''}${data.batch_limited ? '<p class="meta">За один запуск можно поставить не более 25 серий.</p>' : ''}<button class="action" id="downloads">Открыть загрузки</button><button class="action secondary back">К аниме</button>`; root.querySelector('#downloads').onclick = downloads; root.querySelector('.back').onclick = () => details(state.selected.item.series_id); } catch(error) { fail(error); } }; root.querySelectorAll('[data-travel-count]').forEach(button => button.onclick = () => start(Number(button.dataset.travelCount), false)); root.querySelector('[data-travel-all]').onclick = () => start(5, true); }
  function startBatchDownload() {
    state.batchDownload = {
      selected: new Set(), configurations: new Map(), query: '', delivery: 'browser',
    };
    batchEpisodeSelection();
  }
  function batchEpisodes() {
    return state.selected?.episodes || [];
  }
  function batchEpisodeSelection() {
    state.view = 'downloads';
    const batch = state.batchDownload;
    if (!batch) return details(state.selected.item.series_id);
    const render = () => {
      const query = batch.query.trim().toLocaleLowerCase();
      const matches = batchEpisodes().filter(episode => !query ||
        `${episode.number} ${episode.title} ${episode.type}`.toLocaleLowerCase().includes(query));
      const visible = matches.slice(0, 100);
      root.innerHTML = `<h1>Скачать серии</h1><p class="meta">Выберите любые серии, включая OVA и дубли. Для каждой затем отдельно выбираются перевод и качество. За один запуск можно подготовить до 50 серий.</p><div class="search-field"><span>⌕</span><input id="batch-episode-query" value="${esc(batch.query)}" placeholder="Номер, название или тип серии"></div><div class="episode-actions"><button class="action secondary" id="batch-select-found">Выбрать найденные</button><button class="action secondary" id="batch-clear">Очистить выбор</button></div><section class="panel"><strong>Выбрано: <span id="batch-selected-count">${batch.selected.size}</span> / 50</strong><div class="batch-episodes">${visible.map(episode => `<label class="batch-episode"><input type="checkbox" data-batch-episode="${episode.id}" ${batch.selected.has(episode.id) ? 'checked' : ''}><span>Серия ${esc(episode.number)}${episode.title ? ` · ${esc(episode.title)}` : ''}${episode.type && episode.type !== 'tv' ? ` · ${esc(episode.type)}` : ''}</span></label>`).join('') || '<p class="empty">Серии не найдены.</p>'}</div>${matches.length > visible.length ? `<p class="meta">Показаны первые ${visible.length} из ${matches.length}. Уточните поиск, чтобы выбрать остальные.</p>` : ''}</section><button class="action" id="batch-configure" ${batch.selected.size ? '' : 'disabled'}>Настроить выбранные (${batch.selected.size})</button><button class="action secondary back">Назад</button>`;
      useBack();
      root.querySelector('.back').onclick = () => details(state.selected.item.series_id);
      root.querySelector('#batch-episode-query').oninput = event => { batch.query = event.target.value; render(); };
      root.querySelector('#batch-select-found').onclick = () => { matches.slice(0, Math.max(0, 50 - batch.selected.size)).forEach(episode => batch.selected.add(episode.id)); render(); };
      root.querySelector('#batch-clear').onclick = () => { batch.selected.clear(); batch.configurations.clear(); render(); };
      root.querySelectorAll('[data-batch-episode]').forEach(input => input.onchange = () => {
        const id = Number(input.dataset.batchEpisode);
        if (input.checked && batch.selected.size >= 50) { input.checked = false; return; }
        if (input.checked) batch.selected.add(id); else { batch.selected.delete(id); batch.configurations.delete(id); }
        root.querySelector('#batch-selected-count').textContent = String(batch.selected.size);
        const configure = root.querySelector('#batch-configure'); configure.disabled = !batch.selected.size;
        configure.textContent = `Настроить выбранные (${batch.selected.size})`;
      });
      root.querySelector('#batch-configure').onclick = batchConfiguration;
    };
    render();
  }
  function batchConfiguration() {
    const batch = state.batchDownload;
    if (!batch) return details(state.selected.item.series_id);
    const episodes = batchEpisodes().filter(episode => batch.selected.has(episode.id));
    const ready = episodes.filter(episode => batch.configurations.has(episode.id));
    root.innerHTML = `<h1>Настройка серий</h1><p class="meta">Выберите перевод и качество отдельно для каждой серии. Ненастроенные серии в очередь не попадут.</p><section class="panel"><label>Куда отправить<select id="batch-delivery"><option value="browser" ${batch.delivery === 'browser' ? 'selected' : ''}>Скачать через Mini App</option><option value="telegram" ${batch.delivery === 'telegram' ? 'selected' : ''}>Отправить в Telegram</option></select></label></section>${episodes.map(episode => { const choice = batch.configurations.get(episode.id); return `<section class="panel"><strong>Серия ${esc(episode.number)}${episode.title ? ` · ${esc(episode.title)}` : ''}</strong><p class="meta">${choice ? `${esc(choice.label)} · ${esc(choice.quality)}p` : 'Перевод и качество не выбраны.'}</p><button class="action secondary" data-batch-configure="${episode.id}">${choice ? 'Изменить выбор' : 'Выбрать перевод и качество'}</button></section>`; }).join('')}<button class="action" id="batch-queue" ${ready.length ? '' : 'disabled'}>Добавить в очередь (${ready.length})</button><button class="action secondary back">К выбору серий</button>`;
    useBack();
    root.querySelector('#batch-delivery').onchange = event => { batch.delivery = event.target.value; };
    root.querySelector('.back').onclick = batchEpisodeSelection;
    root.querySelectorAll('[data-batch-configure]').forEach(button => button.onclick = () => batchTranslations(Number(button.dataset.batchConfigure)));
    root.querySelector('#batch-queue').onclick = queueBatchDownload;
  }
  async function batchTranslations(episodeId) {
    try {
      const episode = batchEpisodes().find(item => item.id === episodeId);
      const data = await api(`/api/episodes/${episodeId}/translations?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      root.innerHTML = `<h1>Серия ${esc(episode?.number || '?')}</h1><p class="meta">Выберите перевод для этой серии.</p>${data.groups.map(group => `<section class="panel"><h2>${esc(group.label)}</h2>${group.items.map(item => `<button class="action secondary" data-batch-translation="${item.id}" data-batch-label="${esc(item.authorsSummary || item.title || 'Перевод')}">${esc(item.authorsSummary || item.title || 'Перевод')}</button>`).join('')}</section>`).join('') || '<p class="empty">Для этой серии нет доступных переводов.</p>'}<button class="action secondary back">Назад</button>`;
      useBack();
      root.querySelector('.back').onclick = batchConfiguration;
      root.querySelectorAll('[data-batch-translation]').forEach(button => button.onclick = () => batchQualities(episodeId, Number(button.dataset.batchTranslation), button.dataset.batchLabel));
    } catch(error) { fail(error); }
  }
  async function batchQualities(episodeId, translationId, label) {
    try {
      const data = await api(`/api/translations/${translationId}/qualities?series_id=${encodeURIComponent(state.selected.item.series_id)}`);
      root.innerHTML = `<h1>Качество</h1><p class="meta">${esc(label)} · серия ${esc(batchEpisodes().find(item => item.id === episodeId)?.number || '?')}</p>${data.items.map(quality => `<button class="action" data-batch-quality="${quality}">${esc(quality)}p</button>`).join('') || '<p class="empty">У этого перевода нет доступного качества.</p>'}<button class="action secondary back">Назад</button>`;
      useBack();
      root.querySelector('.back').onclick = () => batchTranslations(episodeId);
      root.querySelectorAll('[data-batch-quality]').forEach(button => button.onclick = () => {
        state.batchDownload.configurations.set(episodeId, {translation_id: translationId, quality: Number(button.dataset.batchQuality), label});
        batchConfiguration();
      });
    } catch(error) { fail(error); }
  }
  async function queueBatchDownload() {
    try {
      const batch = state.batchDownload;
      const items = batchEpisodes().filter(episode => batch.selected.has(episode.id)).map(episode => {
        const choice = batch.configurations.get(episode.id);
        return choice && {episode_id: episode.id, translation_id: choice.translation_id, quality: choice.quality};
      }).filter(Boolean);
      if (!items.length) return batchConfiguration();
      const button = root.querySelector('#batch-queue'); button.disabled = true; button.textContent = 'Добавляем в очередь…';
      const data = await api('/api/downloads/batch', {method:'POST', body:JSON.stringify({series_id: state.selected.item.series_id, delivery: batch.delivery, items})});
      root.innerHTML = `<h1>Подготовка поставлена в очередь</h1><p class="meta">Добавлено: ${esc(data.queued)} из ${esc(data.requested)}. ${esc(data.message)}</p>${data.skipped_episodes.length ? `<p class="meta">Больше недоступны: ${esc(data.skipped_episodes.join(', '))}. Настройте их заново.</p>` : ''}<button class="action" id="downloads">Открыть загрузки</button><button class="action secondary back">К аниме</button>`;
      state.batchDownload = null;
      root.querySelector('#downloads').onclick = downloads;
      root.querySelector('.back').onclick = () => details(state.selected.item.series_id);
    } catch(error) { fail(error); }
  }
  const isHlsSource = value => {
    try { return new URL(String(value), location.href).pathname.toLowerCase().endsWith('.m3u8'); }
    catch (_) { return false; }
  };
  function destroyHls() {
    if (state.hls) state.hls.destroy();
    state.hls = null;
  }
  function loadHls() {
    if (window.Hls) return Promise.resolve(window.Hls);
    if (state.hlsLoad) return state.hlsLoad;
    state.hlsLoad = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = '/assets/hls-1.7.3.min.js'; script.async = true;
      script.onload = () => window.Hls ? resolve(window.Hls) : reject(new Error('HLS player is unavailable.'));
      script.onerror = () => reject(new Error('HLS player could not be loaded.'));
      document.head.appendChild(script);
    }).catch(error => { state.hlsLoad = null; throw error; });
    return state.hlsLoad;
  }
  async function setVideoSource(video, source, hls, onFatal) {
    destroyHls();
    if (!hls || video.canPlayType('application/vnd.apple.mpegurl') || video.canPlayType('application/x-mpegURL')) {
      video.src = source;
      return;
    }
    const Hls = await loadHls();
    if (!Hls.isSupported()) { video.src = source; return; }
    const instance = new Hls({enableWorker: true});
    state.hls = instance;
    instance.on(Hls.Events.MEDIA_ATTACHED, () => instance.loadSource(source));
    instance.on(Hls.Events.ERROR, (_event, data) => {
      if (!data?.fatal) return;
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR) { instance.recoverMediaError(); return; }
      onFatal?.();
    });
    instance.attachMedia(video);
  }
  function playerExtrasMarkup(episodes, episode, subtitles) {
    return `<div class="video-tools" role="group" aria-label="Управление видео">
      <button type="button" class="video-back10" title="Назад на 10 секунд">−10</button>
      <button type="button" class="video-skip" title="Вперёд на 85 секунд">Пропустить опенинг</button>
      <button type="button" class="video-fwd10" title="Вперёд на 10 секунд">+10</button>
      <label class="video-speed"><select aria-label="Скорость воспроизведения"><option value="1">1×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option></select></label>
      ${subtitles ? `<details class="video-captions"><summary aria-label="Настройки субтитров" title="Субтитры">CC</summary>
        <div class="captions-panel"><p id="subtitle-status" role="status">Загружаем субтитры…</p>
        <label class="caption-size" hidden>Размер текста <select aria-label="Размер субтитров"><option value="default">Обычный</option><option value="large">Крупный</option><option value="larger">Очень крупный</option></select></label></div></details>` : ''}
      <button type="button" id="fullscreen" aria-label="На весь экран" title="На весь экран">⛶</button>
    </div>`;
  }
  function playerEpisodeList(episodes, current) {
    return `<section class="season-episodes"><h2 class="t-h3">Все серии</h2><div class="ep-grid season-scroll">${episodes.map(ep => {
      const on = ep.id === current.id;
      const cls = ['ep', ep.watched && !on ? 'ep--seen' : '', on ? 'ep--selected' : ''].filter(Boolean).join(' ');
      const label = String(ep.number).replace(/\s*серия\s*/ig, '');
      return `<button type="button" class="${cls}" data-player-episode="${esc(ep.id)}"${on ? ' aria-current="true" disabled' : ''}>${ep.watched ? '<span class="visually-hidden">Просмотрено</span>' : ''}${esc(label)}</button>`;
    }).join('')}</div></section>`;
  }
  function bindPlayerExtras(video, episodes, current, switchEpisode) {
    const surface = video.closest('.player-surface');
    const seek = delta => {
      if (Number.isFinite(video.duration)) {
        video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + delta));
      }
    };
    surface.querySelector('.video-skip').onclick = () => seek(85);
    const back10 = surface.querySelector('.video-back10');
    if (back10) back10.onclick = () => seek(-10);
    const fwd10 = surface.querySelector('.video-fwd10');
    if (fwd10) fwd10.onclick = () => seek(10);
    surface.querySelector('.video-speed select').onchange = event => {
      video.playbackRate = Number(event.target.value);
    };
    const size = surface.querySelector('.caption-size select');
    if (size) size.onchange = () => { video.dataset.captionSize = size.value; };
    let previous;
    const tap = event => {
      if (event.pointerType !== 'touch' || !event.isPrimary) return;
      const rect = video.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width;
      const side = x < 0.32 ? -1 : x > 0.68 ? 1 : 0;
      if (!side || event.clientY > rect.bottom - 44) { previous = null; return; }
      if (previous && previous.side === side && event.timeStamp - previous.time < 350 &&
          Math.hypot(event.clientX - previous.x, event.clientY - previous.y) < 36) {
        event.preventDefault();
        seek(side * 10);
        previous = null;
      } else {
        previous = {side, time: event.timeStamp, x: event.clientX, y: event.clientY};
      }
    };
    video.addEventListener('pointerup', tap);
    const list = root.querySelector('.season-scroll');
    const active = list.querySelector('[aria-current]');
    if (active) list.scrollLeft = active.offsetLeft - (list.clientWidth - active.offsetWidth) / 2;
    list.onclick = event => {
      const target = event.target.closest('[data-player-episode]');
      if (target && !target.disabled) switchEpisode(Number(target.dataset.playerEpisode));
    };
    return () => { video.removeEventListener('pointerup', tap); list.onclick = null; };
  }
  async function requestVideoFullscreen(video) {
    // A video-only native fullscreen surface excludes the libass canvas.
    const target = video.closest?.('.player-surface') || video;
    const request = target.requestFullscreen || target.webkitRequestFullscreen;
    if (!request) return false;
    try { await request.call(target); return true; }
    catch (_) { return false; }
  }
  async function playerFullscreen(video) {
    await video.togglePlayerFullscreen?.();
  }
  function watchPlayerFullscreen(video, button) {
    const surface = video.closest('.player-surface');
    const exitButton = surface.querySelector('.player-exit');
    const backButton = telegram?.BackButton;
    let active = false, disposed = false, pending = false, timer;
    let nativeOwned = false, telegramOwned = false, backVisible = false;
    const nativeElement = () => document.fullscreenElement || document.webkitFullscreenElement;
    const reveal = () => {
      clearTimeout(timer);
      surface.classList.remove('controls-idle');
      if (active) timer = setTimeout(() => {
        // Native video controls manage their own idle state. Never disable them.
        if (!exitButton.matches(':focus-visible, :hover, :active')) {
          surface.classList.add('controls-idle');
        }
      }, 3000);
    };
    const render = () => {
      document.body.classList.toggle('player-expanded', active);
      button.title = active ? 'Выйти из полного экрана' : 'На весь экран';
      button.setAttribute?.('aria-label', button.title);
      if (active) { backButton?.hide(); reveal(); }
      else {
        clearTimeout(timer);
        surface.classList.remove('controls-idle');
        if (backVisible) backButton?.show();
      }
    };
    const exit = async () => {
      active = false;
      render();
      try {
        if (nativeOwned && nativeElement() === surface) {
          const leave = document.exitFullscreen || document.webkitExitFullscreen;
          await leave?.call(document);
        }
      } catch (_) {}
      nativeOwned = false;
      if (telegramOwned && telegram?.isFullscreen) {
        try { telegram.exitFullscreen?.(); } catch (_) {}
      }
      telegramOwned = false;
    };
    const toggle = async () => {
      if (active) { await exit(); return; }
      if (pending || disposed) return;
      pending = true;
      backVisible = Boolean(backButton?.isVisible);
      active = true;
      render();
      const entered = await requestVideoFullscreen(video);
      pending = false;
      nativeOwned = entered;
      if (disposed || !active) { await exit(); return; }
      if (!entered && !telegram?.isFullscreen && telegram?.requestFullscreen &&
          (!telegram.isVersionAtLeast || telegram.isVersionAtLeast('8.0'))) {
        telegramOwned = true;
        try { telegram.requestFullscreen(); } catch (_) { telegramOwned = false; }
      }
    };
    const updateNative = () => {
      if (nativeElement() === surface) nativeOwned = true;
      else if (nativeOwned) { nativeOwned = false; void exit(); }
    };
    const updateTelegram = () => {
      if (telegramOwned && !telegram.isFullscreen) { telegramOwned = false; void exit(); }
    };
    const failed = () => { button.title = 'Доступен режим на всё окно'; };
    const escape = event => { if (event.key === 'Escape' && active) void exit(); };
    const events = ['pointermove', 'pointerdown', 'pointerup', 'focusin', 'focusout', 'keydown'];
    events.forEach(name => surface.addEventListener(name, reveal));
    document.addEventListener('keydown', escape);
    document.addEventListener('fullscreenchange', updateNative);
    document.addEventListener('webkitfullscreenchange', updateNative);
    telegram?.onEvent?.('fullscreenChanged', updateTelegram);
    telegram?.onEvent?.('fullscreenFailed', failed);
    exitButton.onclick = exit;
    video.togglePlayerFullscreen = toggle;
    return () => {
      disposed = true;
      void exit();
      clearTimeout(timer);
      events.forEach(name => surface.removeEventListener(name, reveal));
      document.removeEventListener('keydown', escape);
      document.removeEventListener('fullscreenchange', updateNative);
      document.removeEventListener('webkitfullscreenchange', updateNative);
      telegram?.offEvent?.('fullscreenChanged', updateTelegram);
      telegram?.offEvent?.('fullscreenFailed', failed);
      exitButton.onclick = null;
      delete video.togglePlayerFullscreen;
    };
  }
  function loadPlayerSubtitles(video, url, status, availableFonts = {}) {
    const controller = new AbortController();
    let objectUrl;
    let renderer;
    let toggle;
    let resizeSelect;
    const track = document.createElement('track');
    track.kind = 'subtitles'; track.srclang = 'ru'; track.label = 'Субтитры'; track.default = true;
    track.addEventListener('load', () => {
      track.track.mode = 'showing';
      const size = status.parentElement?.querySelector('.caption-size');
      if (size) size.hidden = false;
      toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.textContent = 'Скрыть субтитры';
      toggle.onclick = () => {
        const show = track.track.mode !== 'showing';
        track.track.mode = show ? 'showing' : 'disabled';
        toggle.textContent = show ? 'Скрыть субтитры' : 'Показать субтитры';
      };
      status.after(toggle);
      status.textContent = 'Русские субтитры';
    });
    track.addEventListener('error', () => { status.textContent = 'Не удалось прочитать субтитры.'; });
    (async () => {
      try {
        const response = await fetch(url, {
          headers: initData ? {'X-Telegram-Init-Data': initData} : {},
          credentials: 'same-origin', signal: controller.signal,
        });
        if (!response.ok) throw new Error('Subtitle request failed');
        const body = await response.text();
        if (controller.signal.aborted) return;
        if (/^\s*\[Script Info\]/im.test(body)) {
          // Keep the entire script, including PlayRes, styles, layers, drawings,
          // embedded fonts and animations. libass owns layout and the video clock.
          if (typeof SubtitlesOctopus !== 'function') throw new Error('libass unavailable');
          // Load only families requested by this script, but include every face
          // so libass can choose real bold/italic instead of synthesizing them.
          const families = new Set();
          const familyKey = name => name.trim().replace(/^@/, '').toLowerCase();
          let section = '', fields = [];
          for (const raw of body.split(/\r?\n/)) {
            const line = raw.trim();
            if (line.startsWith('[')) section = line.toLowerCase();
            else if (section === '[v4+ styles]' || section === '[v4 styles]') {
              if (/^Format:/i.test(line)) fields = line.slice(line.indexOf(':') + 1).split(',').map(v => v.trim().toLowerCase());
              else if (/^Style:/i.test(line)) {
                const name = line.slice(line.indexOf(':') + 1).split(',')[fields.indexOf('fontname')];
                if (name) families.add(familyKey(name));
              }
            } else if (section === '[events]' && /^Dialogue:/i.test(line)) {
              for (const block of line.matchAll(/\{([^}]*)\}/g)) {
                for (const match of block[1].matchAll(/\\fn([^\\}]+)/g)) families.add(familyKey(match[1]));
              }
            }
          }
          const fonts = [...new Set([...families].flatMap(name => availableFonts[name] || []))];
          // Change declared font sizes only on request. Keep line layout tags,
          // drawings, timing and an untouched original for the default setting.
          const resizedScript = () => {
            const factor = {large: 1.25, larger: 1.5}[resizeSelect?.value];
            if (!factor) return body;
            let inStyles = false, sizeIndex = -1;
            return body.replace(/[^\r\n]+/g, line => {
              const trimmed = line.trim();
              if (trimmed.startsWith('[')) {
                inStyles = /^\[v4\+? styles\]$/i.test(trimmed);
                sizeIndex = -1;
              }
              if (!inStyles) return line;
              const colon = line.indexOf(':');
              if (colon < 0) return line;
              const values = line.slice(colon + 1).split(',');
              if (/^Format:/i.test(trimmed)) {
                sizeIndex = values.findIndex(key => key.trim().toLowerCase() === 'fontsize');
              } else if (/^Style:/i.test(trimmed) && sizeIndex >= 0 && Number(values[sizeIndex]) > 0) {
                values[sizeIndex] = String(Number(values[sizeIndex]) * factor);
                return line.slice(0, colon + 1) + values.join(',');
              }
              return line;
            });
          };
          let visible = true;
          video.setAttribute('controlslist', 'nofullscreen');
          video.disablePictureInPicture = true;
          renderer = new SubtitlesOctopus({
            video, subContent: body, fonts,
            workerUrl: '/assets/subtitles-octopus-worker.js',
            legacyWorkerUrl: '/assets/subtitles-octopus-worker-legacy.js',
            fallbackFont: '/assets/LiberationSans-Regular.ttf',
            targetFps: 60,
            onReady: () => {
              if (controller.signal.aborted) return;
              const size = status.parentElement?.querySelector('.caption-size');
              if (size) {
                resizeSelect = size.querySelector('select');
                resizeSelect.onchange = () => { if (visible) renderer.setTrack(resizedScript()); };
                size.hidden = false;
              }
              renderer.setRate(video.playbackRate);
              renderer.setIsPaused(video.paused, video.currentTime);
              status.textContent = 'Русские субтитры';
            },
            onError: () => { if (!controller.signal.aborted) status.textContent = 'Не удалось запустить ASS/SSA-субтитры.'; },
          });
          toggle = document.createElement('button');
          toggle.type = 'button';
          toggle.textContent = 'Скрыть субтитры';
          toggle.onclick = () => {
            if (!renderer?.worker) return;
            visible = !visible;
            if (visible) renderer.setTrack(resizedScript()); else renderer.freeTrack();
            toggle.textContent = visible ? 'Скрыть субтитры' : 'Показать субтитры';
          };
          status.after(toggle);
          return;
        }
        if (!/^\s*WEBVTT(?:\s|$)/.test(body)) throw new Error('Unsupported subtitle format');
        objectUrl = URL.createObjectURL(new Blob([body], {type: 'text/vtt'}));
        track.src = objectUrl;
        video.appendChild(track);
        track.track.mode = 'showing';
      } catch (error) {
        if (error.name !== 'AbortError') status.textContent = 'Не удалось загрузить субтитры. Откройте серию заново.';
      }
    })();
    return () => {
      if (controller.signal.aborted) return;
      controller.abort();
      track.remove();
      toggle?.remove();
      if (resizeSelect) resizeSelect.onchange = null;
      if (renderer?.worker) renderer.dispose();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }
  function matchingPlayerTranslation(currentGroups, nextGroups, translationId) {
    const group = currentGroups.find(group => group.items.some(item => Number(item.id) === Number(translationId)));
    if (!group) return null;
    const selected = group.items.find(item => Number(item.id) === Number(translationId));
    const author = item => String(item.authorsSummary || item.title || '').trim().toLowerCase();
    const candidates = nextGroups.filter(next => next.kind === group.kind && next.language === group.language)
      .flatMap(next => next.items);
    return candidates.find(item => author(item) === author(selected)) || null;
  }

  async function player(quality) {
    try {
      state.view = 'player';
      const seriesId = state.selected.item.series_id;
      const episode = state.episode;
      const translationId = state.translation;
      const episodes = state.selected.episodes;
      const currentIndex = episodes.findIndex(item => item.id === episode.id);
      const nextEpisode = storyEpisodes(episodes).find(item => episodes.findIndex(ep => ep.id === item.id) > currentIndex);
      let active = true, disposed = false, pending = Promise.resolve(), countdownTimer = null;
      let last = 0, usingProxy = false, primaryAction = null;
      const result = await api('/api/play', {method:'POST', body:JSON.stringify({series_id:seriesId, episode_id:episode.id, translation_id:translationId, quality})});
      const episodeType = ({tv:'ТВ', ona:'ONA', ova:'OVA', movie:'Фильм', special:'Спецвыпуск'}[episode.type] || episode.type || 'Эпизод');
      const episodeIndex = String(episode.number).match(/^(?:(?:ONA|OVA|TV)\s+)?(\d+(?:[.,]\d+)?)(?:\s+серия)?$/i);
      const episodeLabel = episodeIndex ? `Серия ${episodeIndex[1]}` : episode.number;
      const nextCard = nextEpisode ? `<div class="next-card"><div class="grow"><div class="t-cap">Дальше</div><div class="t-h3">${esc(formatEpisode(nextEpisode.number))}</div></div><button class="btn btn--sm" type="button" data-next-episode="${esc(nextEpisode.id)}">Смотреть</button></div>` : '';
      root.innerHTML = `<section class="player-page"><header class="player-heading"><button class="icon-btn player-back" type="button" aria-label="Назад">‹</button><div class="player-heading-copy"><p class="t-small">${esc(episodeLabel)} · ${esc(state.selected.item.title)}</p></div><span style="width:40px"></span></header><div class="player-below"><div class="row" style="justify-content:space-between"><div><h1 class="t-h2">${esc(episodeLabel)}</h1><p class="t-small">${esc(state.selected.item.title)} · ${esc(episodeType)}</p></div></div></div><div class="player-surface"><video controls playsinline></video>${playerExtrasMarkup(episodes, episode, Boolean(result.subtitle_url))}<button class="player-exit" type="button">Выйти из полного экрана</button><section class="player-countdown" id="player-countdown" hidden aria-live="polite"><p>Серия закончена. Следующая начнётся через <strong id="countdown-seconds">10</strong> сек.</p><button class="action secondary" id="cancel-countdown">Отмена</button><button class="action" id="countdown-next">Следующая серия</button></section></div>${playerEpisodeList(episodes,episode)}${nextCard}<div class="player-controls"><button class="action" id="complete-episode" hidden></button><details class="player-more"><summary class="icon-btn" aria-label="Дополнительные действия">⋯</summary><button class="action secondary" id="fallback">Использовать резервный поток</button></details></div><p class="meta" id="player-progress-status" role="status" aria-live="polite"></p></section>`;
      if (state.qualityNote) {
        const note = root.querySelector('#player-progress-status');
        if (note) note.textContent = state.qualityNote;
        state.qualityNote = '';
      }
      const video = root.querySelector('video');
      const fullscreenButton = root.querySelector('#fullscreen');
      const stopWatchingFullscreen = watchPlayerFullscreen(video, fullscreenButton);
      const stopSubtitles = result.subtitle_url
        ? loadPlayerSubtitles(video, result.subtitle_url, root.querySelector('#subtitle-status'), result.subtitle_fonts)
        : () => {};
      const stopExtras = bindPlayerExtras(video, episodes, episode, async episodeId => {
        await save(true);
        state.player?.cleanup(); state.player = null;
        await selectEpisode(Number(episodeId));
      });
      const nextJump = root.querySelector('[data-next-episode]');
      if (nextJump) nextJump.onclick = async () => {
        await save(true);
        state.player?.cleanup(); state.player = null;
        await continueWithSaved(Number(nextJump.getAttribute('data-next-episode')));
      };
      const telegramBack = telegram?.BackButton;
      const domBack = root.querySelector('.player-back');
      const leavePlayer = async () => {
        await save(true);
        state.player?.cleanup(); state.player = null;
        await details(seriesId);
      };
      if (typeof releaseNavigationButtons === 'function') releaseNavigationButtons();
      if (initData && telegramBack?.show && telegramBack?.onClick) {
        domBack.hidden = true;
        telegramBack.show(); telegramBack.onClick(leavePlayer);
      } else domBack.onclick = leavePlayer;
      const telegramMain = telegram?.MainButton;
      const domAction = root.querySelector('#complete-episode');
      const mainAvailable = Boolean(initData && telegramMain?.show && telegramMain?.onClick && telegramMain?.setText);
      telegramMain?.enable?.();
      telegramMain?.hide?.();
      const hideMain = () => { telegramMain?.hide?.(); };
      let primaryVisible;
      const refreshMainVisibility = () => {
        const fullscreen = Boolean(telegram?.isFullscreen || (typeof document !== 'undefined' &&
          (document.fullscreenElement || document.body?.classList.contains('player-expanded'))));
        if (mainAvailable && primaryVisible && !fullscreen) telegramMain.show();
        else hideMain();
      };
      const onFullscreenChange = () => refreshMainVisibility();
      if (typeof document !== 'undefined') document.addEventListener?.('fullscreenchange', onFullscreenChange);
      telegram?.onEvent?.('fullscreenChanged', onFullscreenChange);
      const updatePrimaryAction = visible => {
        if (primaryVisible === visible) return;
        primaryVisible = visible;
        const label = nextEpisode ? 'Следующая серия' : 'Завершить серию';
        domAction.textContent = label;
        domAction.hidden = !visible || mainAvailable;
        if (mainAvailable) {
          telegramMain.setText(label);
          refreshMainVisibility();
        }
      };
      const clickPrimary = async () => {
        if (primaryAction) await primaryAction();
      };
      telegramMain?.onClick?.(clickPrimary);
      const hls = isHlsSource(result.media_url);
      const fallback = async () => {
        if (!active || usingProxy) return;
        usingProxy = true;
        const resumeSourceAt = Number(video.currentTime) || 0;
        const button = root.querySelector('#fallback');
        button.disabled = true;
        button.textContent = 'Подключаем резервный поток…';
        const status = root.querySelector('#player-progress-status');
        status.textContent = 'Не удалось открыть основной поток. Подключаем резервный…';
        try {
          await save(true).catch(() => {});
          video.addEventListener('loadedmetadata', () => {
            if (resumeSourceAt > 0 && Number.isFinite(video.duration)) video.currentTime = Math.min(resumeSourceAt, Math.max(0, video.duration - 1));
          }, {once:true});
          await setVideoSource(video, result.proxy_url, hls);
          video.play().catch(() => {});
          button.textContent = 'Резервный поток подключён';
          status.textContent = 'Воспроизведение продолжено через резервный поток.';
        } catch (_) {
          button.disabled = false;
          button.textContent = 'Повторить резервный поток';
          status.textContent = 'Резервный поток сейчас недоступен.';
          usingProxy = false;
        }
      };
      const shouldResume = Number(state.resumeEpisodeId) === Number(episode.id);
      const resumeAt = shouldResume ? Number(state.resumePosition) || 0 : 0;
      if (shouldResume) video.addEventListener('loadedmetadata', () => {
        if (resumeAt > 0 && Number.isFinite(video.duration)) video.currentTime = Math.min(resumeAt, Math.max(0, video.duration - 1));
        video.play().catch(() => {});
        state.resumeEpisodeId = null; state.resumePosition = 0;
      }, {once:true});
      const start = () => setVideoSource(video, result.media_url, hls, () => fallback().catch(() => {}));
      const save = (force = false, ended = false) => {
        if ((!active && !force) || (!force && (!Number.isFinite(video.duration) || !video.duration || Date.now() - last < 15000))) return pending;
        last = Date.now();
        const body = JSON.stringify({series_id:seriesId, episode_id:episode.id,
          position_seconds:video.currentTime || 0,
          duration_seconds:Number.isFinite(video.duration) ? video.duration : 0, ended});
        pending = pending.catch(() => {}).then(() => api('/api/progress', {method:'POST', body}));
        return pending;
      };
      const countdownNode = root.querySelector('#player-countdown');
      const cancelCountdown = () => {
        if (countdownTimer) clearInterval(countdownTimer);
        countdownTimer = null;
        countdownNode.hidden = true;
      };
      const completeCurrent = async () => {
        if (!active) return;
        cancelCountdown();
        domAction.disabled = true;
        if (mainAvailable) telegramMain.disable?.();
        const status = root.querySelector('#player-progress-status');
        active = false;
        video.pause();
        try {
          await save(true);
          await api(`/api/library/${seriesId}/episodes/${episode.id}/watched`, {method:'POST'});
          if (disposed) return;
          episode.watched = true;
          if (!nextEpisode) {
            domAction.textContent = '✓ Серия просмотрена';
            domAction.hidden = mainAvailable;
            hideMain();
            status.textContent = 'Серия отмечена просмотренной.';
            return;
          }
          status.textContent = 'Подбираем перевод следующей серии…';
          const saved = await api(`/api/library/${seriesId}/episodes/${nextEpisode.id}/continuation`);
          if (disposed) return;
          state.player?.cleanup(); state.player = null;
          if (!saved.matched) {
            await selectEpisode(nextEpisode.id, saved.reason || '');
            return;
          }
          state.sourceNote = '';
          state.episode = nextEpisode;
          state.translation = Number(saved.translation_id);
          state.resumePosition = 0;
          state.resumeEpisodeId = null;
          await player(Number(saved.quality));
          state.player?.video.play().catch(() => {});
        } catch (error) {
          if (disposed) return;
          status.textContent = error.message || 'Не удалось открыть следующую серию.';
          active = true;
          domAction.disabled = false;
          if (mainAvailable) telegramMain.enable?.();
        }
      };
      primaryAction = completeCurrent;
      domAction.onclick = clickPrimary;
      root.querySelector('#fallback').onclick = () => fallback();
      root.querySelector('#cancel-countdown').onclick = cancelCountdown;
      root.querySelector('#countdown-next').onclick = completeCurrent;
      const startCountdown = () => {
        if (typeof pref === 'function' && pref('auto-next', 'on') === 'off') return;
        if (!nextEpisode || countdownTimer || disposed) return;
        countdownNode.hidden = false;
        let remaining = 10;
        const seconds = root.querySelector('#countdown-seconds');
        seconds.textContent = String(remaining);
        countdownTimer = setInterval(() => {
          remaining -= 1;
          seconds.textContent = String(Math.max(0, remaining));
          if (remaining <= 0) { cancelCountdown(); completeCurrent(); }
        }, 1000);
      };
      video.addEventListener('seeking', () => {
        if (countdownTimer && Number.isFinite(video.duration) && video.currentTime < video.duration - 1) cancelCountdown();
      });
      video.addEventListener('timeupdate', () => {
        save(false).catch(() => {});
        if (!Number.isFinite(video.duration) || !video.duration) return;
        if (countdownTimer && video.currentTime < video.duration - 1) cancelCountdown();
        updatePrimaryAction(video.duration - video.currentTime <= 120);
      });
      video.addEventListener('pause', () => save(false).catch(() => {}));
      video.addEventListener('ended', () => { save(true, true).catch(() => {}); startCountdown(); updatePrimaryAction(true); });
      fullscreenButton.onclick = () => playerFullscreen(video, fullscreenButton);
      domBack.onclick ||= leavePlayer;
      state.player = {video, flushProgress: () => save(true), cleanup: () => {
        disposed = true; active = false; cancelCountdown(); hideMain();
        if (typeof document !== 'undefined') document.removeEventListener?.('fullscreenchange', onFullscreenChange);
        telegram?.offEvent?.('fullscreenChanged', onFullscreenChange);
        telegramBack?.offClick?.(leavePlayer); telegramBack?.hide?.();
        telegramMain?.offClick?.(clickPrimary);
        stopWatchingFullscreen(); stopSubtitles(); stopExtras(); video.pause(); destroyHls();
      }};
      await start();
      video.addEventListener('error', () => { if (!usingProxy) fallback().catch(() => {}); });
    } catch (error) { destroyHls(); fail(error); }
  }
  api('/api/me').then(async user => {
    loadAdultPreference(user.user_id);
    if (typeof user.shikimori_url === 'string' && user.shikimori_url.startsWith('https://')) {
      state.shikimoriUrl = user.shikimori_url.replace(/\/$/, '');
      document.documentElement.dataset.shikimoriUrl = state.shikimoriUrl;
    }
    const params = new URLSearchParams(location.search); const seriesId = Number(params.get('series_id')); const episodeId = Number(params.get('episode_id')); if (seriesId) { const opened = await details(seriesId); if (opened && episodeId && state.selected.episodes.some(item => item.id === episodeId)) await selectEpisode(episodeId); } else await home(); }).catch(error => { root.innerHTML = `<p class="error">${esc(error.message)}${initData ? '' : '<br>Откройте страницу из Telegram.'}</p>`; });
})();
