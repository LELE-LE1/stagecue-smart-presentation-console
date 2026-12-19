(() => {
  const token = window.STAGECUE_HOST_TOKEN;
  const qs = (selector) => document.querySelector(selector);
  const toastNode = qs('#toast');
  let toastTimer;
  let lastRenderedEvents = '';
  let currentState = null;
  let laserSendTimer = 0;
  let pendingLaserPosition = null;

  function toast(message) {
    toastNode.textContent = message;
    toastNode.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastNode.hidden = true; }, 2800);
  }

  async function api(path, payload) {
    const response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, ...payload }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '操作失败');
    return data;
  }

  function formatTime(seconds) {
    const value = Math.max(0, Number(seconds) || 0);
    const hours = Math.floor(value / 3600);
    const minutes = Math.floor((value % 3600) / 60);
    const secs = value % 60;
    return [hours ? String(hours).padStart(2, '0') : null, String(minutes).padStart(2, '0'), String(secs).padStart(2, '0')].filter(Boolean).join(':');
  }

  function imageContentRect(container, image) {
    const width = container.clientWidth;
    const height = container.clientHeight;
    const naturalWidth = image.naturalWidth || width;
    const naturalHeight = image.naturalHeight || height;
    const scale = Math.min(width / Math.max(1, naturalWidth), height / Math.max(1, naturalHeight));
    const contentWidth = naturalWidth * scale;
    const contentHeight = naturalHeight * scale;
    return { left: (width - contentWidth) / 2, top: (height - contentHeight) / 2, width: contentWidth, height: contentHeight };
  }

  function setLaserPosition(container, image, laser, x, y) {
    const rect = imageContentRect(container, image);
    laser.style.left = `${rect.left + rect.width * Number(x ?? 50) / 100}px`;
    laser.style.top = `${rect.top + rect.height * Number(y ?? 50) / 100}px`;
  }

  function pointerToSlidePosition(container, image, event) {
    const bounds = container.getBoundingClientRect();
    const content = imageContentRect(container, image);
    return {
      x: Math.max(0, Math.min(100, (event.clientX - bounds.left - content.left) / Math.max(1, content.width) * 100)),
      y: Math.max(0, Math.min(100, (event.clientY - bounds.top - content.top) / Math.max(1, content.height) * 100)),
    };
  }

  function renderEvents(events) {
    const signature = JSON.stringify(events);
    if (signature === lastRenderedEvents) return;
    lastRenderedEvents = signature;
    const list = qs('#event-list');
    if (!events.length) {
      list.innerHTML = '<div class="event"><time>—</time><strong>暂无操作</strong><em>等待控制</em></div>';
      return;
    }
    list.replaceChildren(...events.slice(0, 5).map((item) => {
      const row = document.createElement('div');
      row.className = 'event';
      const time = document.createElement('time'); time.textContent = item.time;
      const message = document.createElement('strong'); message.textContent = item.message;
      const kind = document.createElement('em'); kind.textContent = item.kind;
      row.append(time, message, kind);
      return row;
    }));
  }

  function render(state) {
    currentState = state;
    qs('#host-connection').textContent = state.phoneConnected ? '手机已连接' : '等待手机连接';
    qs('#host-connection-detail').textContent = state.phoneConnected ? `${state.pairedCount} 台设备已配对` : '配对后开始遥控';
    qs('#host-dot').classList.toggle('offline', !state.phoneConnected);
    qs('#host-slide-number').textContent = state.hasDeck ? state.slide : '—';
    qs('#host-total').textContent = state.hasDeck ? `共 ${state.total} 张` : '尚未加载文件';
    qs('#host-next-title').textContent = state.nextTitle;
    qs('#host-timer').textContent = formatTime(state.timerSeconds);
    qs('#mode-caption').textContent = state.hasDeck ? state.deckName : '等待选择 PPT';
    qs('#deck-sync-status').textContent = state.hasDeck ? '已同步' : '等待文件';
    const image = qs('#host-slide-image');
    const empty = qs('#host-deck-empty');
    const laser = qs('#host-laser-dot');
    if (state.hasDeck) {
      empty.hidden = true; image.hidden = false;
      const nextSrc = `/api/slide-image?token=${encodeURIComponent(token)}&deck=${encodeURIComponent(state.deckId)}&slide=${state.slide}&v=${encodeURIComponent(state.updatedAt)}`;
      if (image.dataset.src !== nextSrc) { image.src = nextSrc; image.dataset.src = nextSrc; }
    } else { empty.hidden = false; image.hidden = true; image.removeAttribute('src'); image.dataset.src = ''; }
    laser.hidden = !state.laser || !state.hasDeck || state.black;
    setLaserPosition(qs('.host-slide.deck-preview'), image, laser, state.laserX, state.laserY);
    image.style.visibility = state.black ? 'hidden' : 'visible';
    const whiteboard = qs('#host-whiteboard');
    if (whiteboard && document.activeElement !== whiteboard && whiteboard.value !== (state.whiteboardText || '')) whiteboard.value = state.whiteboardText || '';
    document.querySelectorAll('[data-action="previous"], [data-action="next"], #jump-button, #start-show, #end-show, #fullscreen-show').forEach((button) => { button.disabled = !state.hasDeck; button.title = state.hasDeck ? '' : '请先在右侧加载 PPT'; });
    qs('#host-progress').style.width = state.total ? `${Math.min(100, Math.max(0, state.slide / state.total * 100))}%` : '0%';
    updatePresentationStage(state);
    renderEvents(state.events || []);
  }

  function updatePresentationStage(state) {
    const stage = qs('#presentation-stage');
    const image = qs('#stage-image');
    const empty = qs('#stage-empty');
    const laser = qs('#stage-laser-dot');
    qs('#stage-deck-name').textContent = state.hasDeck ? state.deckName : 'StageCue · 尚未选择 PPT';
    qs('#stage-page').textContent = state.hasDeck ? `${state.slide} / ${state.total}` : '— / —';
    if (state.hasDeck) {
      empty.hidden = true; image.hidden = false;
      const nextSrc = `/api/slide-image?token=${encodeURIComponent(token)}&deck=${encodeURIComponent(state.deckId)}&slide=${state.slide}&v=${encodeURIComponent(state.updatedAt)}`;
      if (image.dataset.src !== nextSrc) { image.src = nextSrc; image.dataset.src = nextSrc; }
    } else { empty.hidden = false; image.hidden = true; image.removeAttribute('src'); image.dataset.src = ''; }
    image.style.visibility = state.black ? 'hidden' : 'visible';
    laser.hidden = !state.laser || !state.hasDeck || state.black;
    setLaserPosition(qs('.presentation-canvas'), image, laser, state.laserX, state.laserY);
  }

  async function openPresentation() {
    if (!currentState?.hasDeck) { toast('请先选择并加载 PPT'); return; }
    const stage = qs('#presentation-stage');
    stage.hidden = false;
    document.body.classList.add('presentation-open');
    updatePresentationStage(currentState);
    try { await stage.requestFullscreen?.(); } catch { /* fallback keeps the stage open */ }
  }

  async function closePresentation() {
    if (document.fullscreenElement) {
      try { await document.exitFullscreen(); } catch { }
    }
    qs('#presentation-stage').hidden = true;
    document.body.classList.remove('presentation-open');
  }

  async function poll() {
    try {
      const response = await fetch('/api/state', { cache: 'no-store', headers: { 'X-StageCue-Token': token } });
      if (!response.ok) throw new Error('控制台连接中断');
      const data = await response.json();
      render(data.state);
    } catch (error) {
      qs('#host-connection').textContent = '服务连接中断';
      qs('#host-connection-detail').textContent = '请检查电脑端服务窗口';
      qs('#host-dot').classList.add('offline');
    }
  }

  document.querySelectorAll('[data-action]').forEach((button) => {
    button.addEventListener('click', async () => {
      try { const result = await api('/api/control', { action: button.dataset.action }); render(result.state); }
      catch (error) { toast(error.message); }
    });
  });

  qs('#jump-button').addEventListener('click', async () => {
    const value = window.prompt('输入要跳转的页码');
    if (value === null || !/^\d+$/.test(value.trim())) return;
    try { const result = await api('/api/control', { action: 'goto', value: Number(value) }); render(result.state); }
    catch (error) { toast(error.message); }
  });

  qs('#start-show').addEventListener('click', async () => {
    try { const result = await api('/api/control', { action: 'start' }); render(result.state); }
    catch (error) { toast(error.message); }
  });
  qs('#end-show').addEventListener('click', async () => {
    if (!window.confirm('结束当前放映？')) return;
    try { const result = await api('/api/control', { action: 'end' }); render(result.state); }
    catch (error) { toast(error.message); }
  });
  qs('#unpair-button').addEventListener('click', async () => {
    try { const result = await api('/api/control', { action: 'unpair' }); render(result.state); toast('已断开所有手机设备'); }
    catch (error) { toast(error.message); }
  });
  qs('#fullscreen-show').addEventListener('click', openPresentation);
  qs('#stage-exit').addEventListener('click', closePresentation);
  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement && !qs('#presentation-stage').hidden) {
      qs('#presentation-stage').hidden = true;
      document.body.classList.remove('presentation-open');
    }
  });
  document.addEventListener('keydown', async (event) => {
    if (qs('#presentation-stage').hidden || !currentState?.hasDeck) return;
    if (event.key === 'ArrowRight' || event.key === 'PageDown') { event.preventDefault(); try { const result = await api('/api/control', { action: 'next' }); render(result.state); } catch (error) { toast(error.message); } }
    if (event.key === 'ArrowLeft' || event.key === 'PageUp') { event.preventDefault(); try { const result = await api('/api/control', { action: 'previous' }); render(result.state); } catch (error) { toast(error.message); } }
    if (event.key === 'Escape' && !document.fullscreenElement) closePresentation();
  });

  qs('#deck-upload-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const input = qs('#deck-file');
    const status = qs('#upload-status');
    if (!input.files.length) { toast('请先选择 .ppt 或 .pptx 文件'); return; }
    const file = input.files[0];
    const form = new FormData(); form.append('presentation', file);
    status.textContent = '正在渲染幻灯片，请稍候…';
    try {
      const response = await fetch('/api/upload', { method: 'POST', headers: { 'X-StageCue-Token': token }, body: form });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'PPT 加载失败');
      render(data.state); status.textContent = `已加载：${data.state.deckName}`; toast('PPT 已加载，手机端已同步');
    } catch (error) { status.textContent = error.message; toast(error.message); }
  });

  function queueLaserPosition(x, y) {
    pendingLaserPosition = { x, y };
    const now = performance.now();
    const wait = Math.max(0, 45 - (now - laserSendTimer));
    if (wait > 0) {
      if (!queueLaserPosition.timer) queueLaserPosition.timer = setTimeout(() => { queueLaserPosition.timer = 0; queueLaserPosition.flush(); }, wait);
      return;
    }
    queueLaserPosition.flush();
  }
  queueLaserPosition.flush = async () => {
    if (!pendingLaserPosition || !currentState?.laser) return;
    const position = pendingLaserPosition; pendingLaserPosition = null; laserSendTimer = performance.now();
    try { const result = await api('/api/control', { action: 'laser_move', value: position }); render(result.state); } catch (error) { toast(error.message); }
  };
  const hostPreview = qs('.host-slide.deck-preview');
  const hostImage = qs('#host-slide-image');
  const stageCanvas = qs('.presentation-canvas');
  const stageImage = qs('#stage-image');
  const refreshLaserLayouts = () => {
    if (!currentState) return;
    setLaserPosition(hostPreview, hostImage, qs('#host-laser-dot'), currentState.laserX, currentState.laserY);
    setLaserPosition(stageCanvas, stageImage, qs('#stage-laser-dot'), currentState.laserX, currentState.laserY);
  };
  hostImage.addEventListener('load', refreshLaserLayouts);
  stageImage.addEventListener('load', refreshLaserLayouts);
  window.addEventListener('resize', refreshLaserLayouts);
  function updateHostLaserFromPointer(event) {
    if (!currentState?.laser || !currentState?.hasDeck) return;
    event.preventDefault();
    const position = pointerToSlidePosition(hostPreview, hostImage, event);
    queueLaserPosition(position.x, position.y);
  }
  hostPreview.addEventListener('pointerdown', (event) => {
    if (!currentState?.laser) return;
    event.preventDefault();
    hostPreview.setPointerCapture?.(event.pointerId);
    updateHostLaserFromPointer(event);
  });
  hostPreview.addEventListener('pointermove', updateHostLaserFromPointer);

  qs('#host-whiteboard-save').addEventListener('click', async () => {
    try { const result = await api('/api/control', { action: 'whiteboard_set', value: qs('#host-whiteboard').value }); render(result.state); toast('白板已保存'); }
    catch (error) { toast(error.message); }
  });
  qs('#host-whiteboard-clear').addEventListener('click', async () => {
    qs('#host-whiteboard').value = '';
    try { const result = await api('/api/control', { action: 'whiteboard_set', value: '' }); render(result.state); toast('白板已清空'); }
    catch (error) { toast(error.message); }
  });

  const urls = window.STAGECUE_PHONE_URLS || [];
  const urlList = qs('#url-list');
  if (!urls.length) {
    const empty = document.createElement('div'); empty.className = 'url-item'; empty.textContent = '未检测到局域网地址。请确认电脑已连接 Wi-Fi。'; urlList.append(empty);
  } else {
    urls.slice(0, 3).forEach((url) => {
      const row = document.createElement('div'); row.className = 'url-item';
      const code = document.createElement('code'); code.textContent = url;
      const copy = document.createElement('button'); copy.type = 'button'; copy.textContent = '复制';
      copy.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(url); toast('手机地址已复制'); }
        catch { window.prompt('复制手机地址', url); }
      });
      row.append(code, copy); urlList.append(row);
    });
  }
  qs('#pair-code').textContent = window.STAGECUE_PAIR_CODE || '------';
  poll();
  setInterval(poll, 900);
})();

