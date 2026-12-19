(() => {
  const qs = (selector) => document.querySelector(selector);
  const overlay = qs('#pair-overlay');
  const tokenKey = 'stagecue-token';
  let token = localStorage.getItem(tokenKey) || '';
  let toastTimer;
  let currentState = null;
  let laserSendTimer = 0;
  let pendingLaserPosition = null;
  let laserRequestInFlight = false;
  let laserFlushTimer = 0;

  function toast(message) {
    const node = qs('#toast');
    node.textContent = message;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { node.hidden = true; }, 2600);
  }

  function formatTime(seconds) {
    const value = Math.max(0, Number(seconds) || 0);
    const hours = Math.floor(value / 3600);
    const minutes = Math.floor((value % 3600) / 60);
    const secs = value % 60;
    return [hours ? String(hours).padStart(2, '0') : null, String(minutes).padStart(2, '0'), String(secs).padStart(2, '0')].filter(Boolean).join(':');
  }

  async function post(path, payload) {
    const response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, ...payload }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '操作失败');
    return data;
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

  function render(state) {
    currentState = state;
    qs('#remote-sub').textContent = state.mode === 'ppt' ? 'PowerPoint 控制模式' : '演示模拟 · 电脑端在线';
    qs('#remote-connection').textContent = state.phoneConnected ? '已连接到演示电脑' : '控制台在线';
    qs('#remote-device').textContent = 'StageCue · 局域网连接';
    qs('#remote-tag').textContent = state.hasDeck ? '已同步' : '等待文件';
    qs('#remote-tag').style.color = state.hasDeck ? '' : '#9a451d';
    qs('#remote-tag').style.background = state.hasDeck ? '' : '#fff0e8';
    qs('#remote-dot').classList.toggle('offline', false);
    qs('#remote-deck-caption').textContent = state.hasDeck ? state.deckName : '等待电脑选择 PPT';
    qs('#remote-slide').textContent = state.hasDeck ? state.slide : '—';
    qs('#remote-total').textContent = state.hasDeck ? state.total : '—';
    qs('#remote-slide-caption').textContent = state.hasDeck ? (state.active ? `正在放映 · 第 ${state.slide} 张` : `准备就绪 · 第 ${state.slide} 张`) : '等待电脑加载文件';
    qs('#remote-next-title').textContent = state.nextTitle;
    const image = qs('#remote-slide-image');
    const empty = qs('#remote-deck-empty');
    const laser = qs('#remote-laser-dot');
    if (state.hasDeck) {
      empty.hidden = true; image.hidden = false;
      const nextSrc = `/api/slide-image?token=${encodeURIComponent(token)}&deck=${encodeURIComponent(state.deckId)}&slide=${state.slide}&v=${encodeURIComponent(state.updatedAt)}`;
      if (image.dataset.src !== nextSrc) { image.src = nextSrc; image.dataset.src = nextSrc; }
    } else { empty.hidden = false; image.hidden = true; image.removeAttribute('src'); image.dataset.src = ''; }
    laser.hidden = !state.laser || !state.hasDeck || state.black;
    setLaserPosition(qs('.phone-slide .deck-preview'), image, laser, state.laserX, state.laserY);
    image.style.visibility = state.black ? 'hidden' : 'visible';
    qs('#remote-progress').style.width = state.total ? `${Math.min(100, Math.max(0, state.slide / state.total * 100))}%` : '0%';
    qs('#remote-progress').parentElement.setAttribute('aria-valuenow', String(Math.round(state.slide / state.total * 100)));
    qs('#remote-timer').textContent = formatTime(state.timerSeconds);
    qs('#timer-toggle').setAttribute('aria-label', state.timerRunning ? '暂停演讲计时' : '开始演讲计时');
    qs('#laser-button').setAttribute('aria-pressed', String(state.laser));
    const laserLabel = qs('#laser-button span:last-child');
    laserLabel.textContent = state.laser ? '关闭激光笔' : '激光笔';
    const blackButton = document.querySelector('[data-action="black"]');
    blackButton.setAttribute('aria-pressed', String(state.black));
    const whiteboardButton = document.querySelector('[data-action="whiteboard_toggle"]');
    whiteboardButton.setAttribute('aria-pressed', String(state.whiteboardVisible));
    qs('#whiteboard-panel').hidden = !state.whiteboardVisible;
    const whiteboard = qs('#remote-whiteboard');
    if (whiteboard && document.activeElement !== whiteboard && whiteboard.value !== (state.whiteboardText || '')) whiteboard.value = state.whiteboardText || '';
  }

  async function poll() {
    if (!token) { overlay.hidden = false; return; }
    try {
      const response = await fetch('/api/state', { cache: 'no-store', headers: { 'X-StageCue-Token': token } });
      if (response.status === 401) {
        token = ''; localStorage.removeItem(tokenKey); overlay.hidden = false; return;
      }
      const data = await response.json();
      render(data.state);
      overlay.hidden = true;
    } catch {
      qs('#remote-sub').textContent = '连接中断，请检查电脑端服务';
      qs('#remote-dot').classList.add('offline');
      qs('#remote-tag').textContent = '离线';
      qs('#remote-tag').style.color = '';
      qs('#remote-tag').style.background = '';
    }
  }

  qs('#pair-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const code = qs('#pair-input').value.trim();
    const error = qs('#pair-error');
    error.textContent = '';
    try {
      const result = await post('/api/pair', { code });
      token = result.token;
      localStorage.setItem(tokenKey, token);
      overlay.hidden = true;
      render(result.state);
      toast('手机已连接');
      poll();
    } catch (err) { error.textContent = err.message; }
  });

  document.querySelectorAll('[data-action]').forEach((button) => {
    button.addEventListener('click', async () => {
      if (!token) { overlay.hidden = false; return; }
      try { const result = await post('/api/control', { action: button.dataset.action }); render(result.state); }
      catch (error) { toast(error.message); }
    });
  });

  qs('#jump-button').addEventListener('click', async () => {
    if (!token) { overlay.hidden = false; return; }
    const value = window.prompt('输入要跳转的页码');
    if (value === null || !/^\d+$/.test(value.trim())) return;
    try { const result = await post('/api/control', { action: 'goto', value: Number(value) }); render(result.state); }
    catch (error) { toast(error.message); }
  });

  function scheduleLaserFlush(delay = 0) {
    if (laserFlushTimer) return;
    laserFlushTimer = setTimeout(() => {
      laserFlushTimer = 0;
      flushLaserPosition();
    }, delay);
  }

  function queueLaserPosition(x, y) {
    pendingLaserPosition = { x, y };
    // Move the local dot immediately so the phone responds at touch speed.
    const laser = qs('#remote-laser-dot');
    laser.hidden = false;
    setLaserPosition(remotePreview, qs('#remote-slide-image'), laser, x, y);
    const wait = Math.max(0, 35 - (performance.now() - laserSendTimer));
    if (!laserRequestInFlight) scheduleLaserFlush(wait);
  }

  async function flushLaserPosition() {
    if (laserRequestInFlight || !pendingLaserPosition || !currentState?.laser || !currentState?.hasDeck || !token) return;
    const position = pendingLaserPosition;
    pendingLaserPosition = null;
    laserSendTimer = performance.now();
    laserRequestInFlight = true;
    try {
      const result = await post('/api/control', { action: 'laser_move', value: position });
      render(result.state);
    } catch (error) {
      toast(error.message);
    } finally {
      laserRequestInFlight = false;
      if (pendingLaserPosition) scheduleLaserFlush(Math.max(0, 35 - (performance.now() - laserSendTimer)));
    }
  }

  const remotePreview = qs('.phone-slide .deck-preview');
  qs('#remote-slide-image').addEventListener('load', () => {
    if (currentState) setLaserPosition(remotePreview, qs('#remote-slide-image'), qs('#remote-laser-dot'), currentState.laserX, currentState.laserY);
  });
  window.addEventListener('resize', () => {
    if (currentState) setLaserPosition(remotePreview, qs('#remote-slide-image'), qs('#remote-laser-dot'), currentState.laserX, currentState.laserY);
  });
  function updateLaserFromPointer(event) {
    if (!currentState?.laser || !currentState?.hasDeck) return;
    event.preventDefault();
    const position = pointerToSlidePosition(remotePreview, qs('#remote-slide-image'), event);
    queueLaserPosition(position.x, position.y);
  }
  remotePreview.addEventListener('pointerdown', (event) => {
    if (!currentState?.laser) return;
    event.preventDefault();
    remotePreview.setPointerCapture?.(event.pointerId);
    updateLaserFromPointer(event);
  });
  remotePreview.addEventListener('pointermove', updateLaserFromPointer);

  qs('#remote-whiteboard-save').addEventListener('click', async () => {
    if (!token) { overlay.hidden = false; return; }
    try { const result = await post('/api/control', { action: 'whiteboard_set', value: qs('#remote-whiteboard').value }); render(result.state); toast('白板已保存'); }
    catch (error) { toast(error.message); }
  });

  qs('#activity-tab').addEventListener('click', async () => {
    if (!token) return overlay.hidden = false;
    try {
      const response = await fetch('/api/state', { headers: { 'X-StageCue-Token': token }, cache: 'no-store' });
      const data = await response.json();
      const latest = (data.state.events || []).slice(0, 3).map((item) => `${item.time}  ${item.message}`).join('\n');
      toast(latest || '暂无操作记录');
    } catch { toast('暂时无法读取操作记录'); }
  });
  qs('#disconnect-tab').addEventListener('click', () => {
    if (!window.confirm('断开这台手机与电脑的连接？')) return;
    token = ''; localStorage.removeItem(tokenKey); overlay.hidden = false; qs('#pair-input').value = ''; toast('手机已断开');
  });
  qs('#remote-menu').addEventListener('click', () => toast('电脑端可查看连接状态、控制模式和操作记录'));

  poll();
  setInterval(poll, 900);
})();
