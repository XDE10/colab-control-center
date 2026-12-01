/* Colab Control Center — no framework, no remote assets, no Google OAuth of its own.
 * Reads from the existing official Colab CLI through the localhost server.
 */
'use strict';
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const html = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const icon = (id) => `<svg class="ico" aria-hidden="true"><use href="#i-${id}"/></svg>`;
let clientToken = '', csrf = '';
const authenticatedHeaders = (headers = {}) => ({...headers, 'X-Colab-Client': clientToken, 'X-Colab-CSRF': csrf});
const state = {
  page: 'overview', demo: false, busy: false, remoteActionInFlight: false, refreshInFlight: false, metricsInFlight: false,
  sessions: [], usage: null, selected: '', endpoint: '', metrics: null, metricsAt: 0, metricsInfo: '', errors: {},
  filePath: '/content', files: [], fileError: '', localFileError: '', localPath: '', localRoot: '', localFiles: [], localSelected: '', remoteSelected: '', drive: null, watcher: '', logs: '', gpuHistory: [], logLoading: false,
  settings: { refresh: 20, gpuRefresh: 5, language: 'zh', theme: 'dark', driveMode: 'official', historyBackup: true },
  historyReport: null, historyDay: null, historyPeriod: 'day', historyPage: 0, historyMonth: null, historyYear: null, historyBackupStatus: null, updated: null, fontInstalled: false, pendingCreatedSession: '', fileClipboard: null, initialProject: '', fileBusy: false, multiLocal: [], multiRemote: [], fileAnchor: null, activePane: 'local',
};
const titles = {overview: '总览', sessions: '会话', files: '文件', logs: '日志'};
const locale = () => state.settings.language;
const t = (value) => window.CCCi18n.convert(value, locale());
const localize = (root = document) => window.CCCi18n.localize(root, locale());
function saveSettings() {
  localStorage.setItem('colab-control-settings', JSON.stringify(state.settings));
  // The server-side WSL copy survives switching browsers/ephemeral localhost ports.
  if (!state.demo) api('/api/preferences',{method:'POST',json:{settings:state.settings}})
    .catch(e=>console.warn('WSL 设置暂未保存',e.message));
}
function applyTheme(theme) {
  state.settings.theme = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = state.settings.theme;
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', state.settings.theme);
  const label = state.settings.theme === 'dark' ? '切换到浅色模式' : '切换到深色模式';
  const button = $('#theme-toggle');
  button.setAttribute('aria-label', label); button.setAttribute('title', label);
  button.setAttribute('aria-pressed', String(state.settings.theme === 'light'));
  button.querySelector('use').setAttribute('href', state.settings.theme === 'dark' ? '#i-sun' : '#i-moon');
  localize(button);
}
function applyLanguage(language) {
  state.settings.language = language === 'en' ? 'en' : 'zh';
  document.documentElement.lang = state.settings.language === 'en' ? 'en' : 'zh-CN';
  renderHeader(); render(); localize(document);
}
const fmt = (value, digits = 1) => value === null || value === undefined || !Number.isFinite(Number(value)) ? '—' : Number(value).toLocaleString('zh-CN', {minimumFractionDigits: digits, maximumFractionDigits: digits});
const pct = (n) => Number.isFinite(Number(n)) && n !== null ? Math.max(0, Math.min(100, Number(n))) : 0;
const current = () => state.sessions.find((s) => s.name === state.selected && s.endpoint === state.endpoint);
const shapeLabel = (shape) => ({'STANDARD':t('标准'),'Standard':t('标准'),'HIGH_RAM':t('高内存'),'HIGH RAM':t('高内存')}[shape] || shape || '—');
function statusLabel(raw, fallback = '已分配') {
  const value = String(raw || '').trim();
  if (!value || value === '—') return t(fallback);
  if (value.toUpperCase() === 'IDLE') return t('空闲');
  if (value.toUpperCase().startsWith('BUSY')) return t('运行中') + value.slice(4);
  if (value.toUpperCase() === 'EXPIRED') return t('已过期');
  if (value.toUpperCase() === 'UNKNOWN') return t('未知');
  return value;
}
const driveRoot = () => state.settings.driveMode === 'custom' ? '/content/mydrive' : '/content/drive/MyDrive';
// Display-only state; the server repeats a strict two-sample validation before
// executing a script. Old samples are NEVER labelled live after 12 seconds.
function monitorHealthy() {
  const session=current(), m=state.metrics;
  if(!session || !m || !state.metricsAt || Date.now()-state.metricsAt>12000) return false;
  const valid=(v,min,max)=>v!==null && v!==undefined && Number.isFinite(Number(v)) && Number(v)>=min && (max===undefined || Number(v)<=max);
  if(!valid(m.cpu_percent,0,100) || !valid(m.ram_total_gib,0.01) || !valid(m.ram_used_gib,0,m.ram_total_gib) || !valid(m.disk_total_gib,0.01) || !valid(m.disk_used_gib,0,m.disk_total_gib))return false;
  if(['CPU','NONE'].includes(session.hardware))return true;
  if(/TPU|^v5e|^v6e/i.test(String(session.hardware)))return false;
  return Boolean(m.gpu_name) && valid(m.gpu_percent,0,100) && valid(m.vram_total_mib,128) && valid(m.vram_used_mib,0,m.vram_total_mib) && Number(m.vram_total_mib)-Number(m.vram_used_mib)>=256;
}
function monitorStatusText(){
  if(!current())return '未连接';
  if(monitorHealthy())return '监控正常';
  if(state.metricsAt)return '监控不可用 / 数据已过期';
  return '等待监控';
}
const params = (extras = {}) => new URLSearchParams({session: state.selected, endpoint: state.endpoint, drive_mode: state.settings.driveMode, ...extras});
let activeToastTimer;
let lastToast = {text: '', at: 0};
function alertToast(message, error = false) {
  const now=Date.now(), messageText=String(message);
  if(lastToast.text === messageText && now-lastToast.at < 8000)return;
  lastToast={text:messageText,at:now};
  const region = $('#toast-region');
  region.querySelectorAll('.toast').forEach(n => n.remove());
  clearTimeout(activeToastTimer);
  const node = document.createElement('div');
  node.className = `toast${error ? ' error' : ''}`;
  node.textContent = t(String(message)).slice(0, 450);
  region.appendChild(node);
  activeToastTimer = setTimeout(() => node.remove(), error ? 5400 : 2400);
}
// Real long-running work continues even if its original dialog is closed.
const longTaskTitles = new Set(['新建会话','切换 GPU','恢复环境','项目启动脚本','保存环境快照','启动训练','挂载自定义 Google Drive']);
function backgroundTask(title, operation) {
  const region = $('#task-region');
  const card = document.createElement('div');
  card.className = 'task-card';
  const label = document.createElement('span');
  label.textContent = t(title)+' · '+t('进行中');
  const close = document.createElement('button');
  close.type='button';close.className='task-dismiss';close.textContent='×';close.setAttribute('aria-label',t('关闭'));
  close.onclick=()=>card.remove();
  card.append(label,close);region.prepend(card);
  let result;
  try { result = operation(); } catch(err) { result = Promise.reject(err); }
  Promise.resolve(result).then(()=>{
    card.classList.add('done');label.textContent=t(title)+' · '+t('已完成');
    setTimeout(()=>{if(card.classList.contains('done'))card.remove();},5500);
  }).catch(err=>{
    card.classList.add('error');label.textContent=t(title)+' · '+t(err.message);
  });
}
function confirmSheet(title, message, dangerous=false) {
  return new Promise(resolve=>{
    const root=$('#modal-root');
    root.innerHTML=`<div class="modal-backdrop"><div class="modal confirm-sheet" role="alertdialog" aria-modal="true" aria-labelledby="sheet-title"><div class="modal-header"><h2 id="sheet-title">${html(t(title))}</h2></div><div class="modal-content"><p>${html(t(message))}</p></div><div class="modal-footer"><button class="btn" data-sheet-no>${html(t('取消'))}</button><button class="btn ${dangerous?'danger':'primary'}" data-sheet-yes>${html(t(dangerous?'覆盖':'确定'))}</button></div></div></div>`;
    const finish=(answer)=>{if(root.querySelector('.confirm-sheet'))root.innerHTML='';resolve(answer);};
    root.querySelector('[data-sheet-no]').onclick=()=>finish(false);
    root.querySelector('[data-sheet-yes]').onclick=()=>finish(true);
    root.querySelector('[data-sheet-no]').focus();
  });
}
async function api(path, opts = {}) {
  const headers = authenticatedHeaders(opts.headers);
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, {...opts, headers, cache:'no-store'});
  if (!res.ok) {
    const obj = await res.json().catch(() => ({error:`HTTP ${res.status}`}));
    const e = new Error(obj.error || `HTTP ${res.status}`); e.status = res.status; e.details = obj;
    throw e;
  }
  return res.json();
}
async function establishSession() {
  const fragment = new URLSearchParams(location.hash.slice(1));
  const pairingToken = fragment.get('pair');
  let res, data;
  if (pairingToken) {
    // Fragments are not sent in HTTP requests; erase the one-time capability
    // before exchanging it so it is not retained in browser history.
    history.replaceState(null, '', location.pathname + location.search);
    res = await fetch('/api/auth/pair', {
      method:'POST', headers:{'Content-Type':'application/json'}, cache:'no-store',
      body:JSON.stringify({pairing_token:pairingToken}),
    });
    data = await res.json().catch(() => ({error:`HTTP ${res.status}`}));
    if (!res.ok || !data.client_token || !data.csrf_token) {
      throw new Error(data.error || '本地客户端配对失败');
    }
    clientToken = data.client_token; csrf = data.csrf_token;
    localStorage.setItem('colab-control-auth', JSON.stringify({clientToken, csrf}));
  } else {
    try {
      const saved = JSON.parse(localStorage.getItem('colab-control-auth') || '{}');
      clientToken = saved.clientToken || ''; csrf = saved.csrf || '';
    } catch {}
    if (!clientToken || !csrf) throw new Error('请使用终端中显示的一次性配对地址');
    res = await fetch('/api/auth/session', {headers:authenticatedHeaders(), cache:'no-store'});
    data = await res.json().catch(() => ({error:`HTTP ${res.status}`}));
    if (!res.ok) throw new Error(data.error || '本地客户端配对失败');
  }
}
function go(page) {
  closeFileMenu();
  state.page = page;
  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  $('#page-heading').textContent = t(titles[page]);
  $('.sidebar').classList.remove('open');
  render();
  $('#main').scrollTop=0; // A new page must start from its top, not inherit the last page's scroll.
  if (page === 'files') {loadLocalFiles(); if(current()) loadFiles();}
  if (page === 'logs') loadLogs();
  if (page === 'files') loadWatcher();
}
function button(label, action, style = 'btn') {return `<button class="${style}" data-action="${action}">${label}</button>`;}
function emptyState(title, subtitle, action = true) {
  return `<div class="surface empty"><span class="round-icon">${icon('server')}</span><h2>${html(title)}</h2><p>${html(subtitle)}</p>${action ? button(`${icon('plus')} 新建会话`, 'new', 'btn primary') : ''}</div>`;
}
function safeRatio(used, total) {return Number.isFinite(Number(used)) && Number(total)>0 ? Number(used)/Number(total)*100 : null;}
function usageRunway(u) {
  if (Number(u?.balance) < 0 || !(Number(u?.rate_hourly)>0)) return null;
  if (u?.balance == null) return null;
  return Number(u.balance)/Number(u.rate_hourly);
}
function progressBar(used, total) {
  const n = safeRatio(used,total);
  return `<div class="track ${n !== null && n >= 85 ? 'near-limit' : ''}"><span style="width:${pct(n)}%"></span></div>`;
}
function sparkline(values) {
  if (!values || values.length < 2) return '';
  const pts=values.map((v,i)=>`${(i*300/(values.length-1)).toFixed(1)},${(49-pct(v)*0.46).toFixed(1)}`).join(' ');
  return `<svg class="history-line" viewBox="0 0 300 52" preserveAspectRatio="none" aria-label="GPU 使用率变化"><polyline fill="none" stroke="currentColor" stroke-width="1.8" vector-effect="non-scaling-stroke" points="${pts}"/></svg>`;
}
function showOverview() {
  const s = current(), u = state.usage || {}, m = state.metricsAt && Date.now()-state.metricsAt <= 12000 ? state.metrics || {} : {};
  const gpu = s ? (s.hardware === 'CPU' || s.hardware === 'NONE' ? 'CPU' : s.hardware) : '—';
  const vram = (m.vram_used_mib != null && m.vram_total_mib) ? `${fmt(m.vram_used_mib/1024)} / ${fmt(m.vram_total_mib/1024)} GB` : '—';
  const vramPct = safeRatio(m.vram_used_mib, m.vram_total_mib);
  const runway = null;
  const sampleAge = state.metricsAt ? Math.max(0, Math.round((Date.now()-state.metricsAt)/1000)) : null;
  const sampleText = !s ? '未连接' : sampleAge != null && sampleAge <= 18 ? '已更新 · ' + sampleAge + 's' : '等待采样';
  const nearOom = m.vram_total_mib && vramPct >= 90;
  const ram = m.ram_total_gib ? `${fmt(m.ram_used_gib)} / ${fmt(m.ram_total_gib)} GB` : '—';
  const disk = m.disk_total_gib ? `${fmt(m.disk_used_gib)} / ${fmt(m.disk_total_gib)} GB` : '—';
  return `<div class="content">
    <div class="title-row"><h1>工作台</h1></div>
    ${state.sessions.length && Object.keys(state.errors).length ? `<div class="inline-error">部分信息暂不可用</div>` : ''}
    <section class="hero">
      <div class="surface gpu-panel"><div class="panel-head"><span>当前硬件</span><span class="pill" title="GPU 由 Colab 云端独立进程采样，默认每 3 秒写入一次。">${sampleText}</span></div>
        <div class="gpu-model" data-no-translate>${html(gpu)}</div>
        <div class="gpu-bottom"><div class="gpu-props"><span>GPU 使用率</span><strong>${m.gpu_percent == null ? '—' : fmt(m.gpu_percent, 0) + '%'}</strong></div>${progressBar(m.gpu_percent, 100)}${sparkline(state.gpuHistory)}
          <div class="gpu-props"><span>显存占用</span><span>${html(vram)}</span></div>${progressBar(m.vram_used_mib, m.vram_total_mib)}${nearOom ? '<span class="monitor-warning">显存接近上限 · 注意 OOM</span>' : ''}</div></div>
      <div class="surface cu-panel cu-history-trigger" data-action="usage-history" role="button" tabindex="0" title="查看 CU 使用历史" aria-label="查看 CU 使用历史"><div class="panel-head"><span>计算单元余额</span><span class="history-open-link">查看历史 ${icon('chevron')}</span></div>
        <div class="cu-big">${fmt(u.balance, 2)} <span class="unit">CU</span></div>
        <div class="cu-foot"><div><div class="metric-title">消耗速率</div><div class="metric-value">${fmt(u.rate_hourly, 2)} <span class="unit">/ h</span></div></div><div><div class="metric-title">活动分配</div><div class="metric-value">${u.allocations ?? state.sessions.length} <span class="unit allocation-unit">个</span></div></div></div>
      </div></section>
    <section class="overview-secondary">
      <div class="surface mini-card"><span class="panel-head">CPU 使用率</span><div class="mini-value">${m.cpu_percent == null ? '—' : fmt(m.cpu_percent, 0) + '%'}</div>${progressBar(m.cpu_percent,100)}</div>
      <div class="surface mini-card"><span class="panel-head">系统内存</span><div class="mini-value">${html(ram)}</div>${progressBar(m.ram_used_gib,m.ram_total_gib)}</div>
      <div class="surface mini-card"><span class="panel-head">磁盘</span><div class="mini-value">${html(disk)}</div>${progressBar(m.disk_used_gib,m.disk_total_gib)}</div>
    </section>
  </div>`;
}
function sessionOriginLabel(s) {
  return s.origin === 'dashboard' ? '本控制台创建' : s.origin === 'wsl_cli' ? '本机 CLI 记录' : '来源未核实';
}
function sessionOriginTitle(s) {
  const stamp=s.created_at||s.first_seen;
  const when=stamp?new Date(stamp*1000).toLocaleString():'暂无时间记录';
  const device=s.device_id?' · WSL 标识 '+s.device_id.slice(0,8):'';
  if(s.origin==='dashboard')return `控制台成功创建，已匹配当前 VM · ${when}${device}。本地记录可被更改，并非 Google 服务器审计。`;
  if(s.origin==='wsl_cli')return `本机官方 Colab CLI 的 session_created 历史与 VM 一致 · ${when}${device}。不能排除日志被复制或修改。`;
  return `本机未找到创建记录 · 首次发现 ${when}。可能由其他设备、旧版 CLI 或未记录的本机操作创建，不能据此认定他人使用。`;
}
function showSessions() {
  return `<div class="content"><div class="title-row"><h1>会话</h1></div>
    ${state.sessions.length ? `<div class="surface sessions-panel"><div class="session-line heading"><span>名称</span><span>硬件</span><span>规格</span><span>状态</span><span></span></div>
      ${state.sessions.map(s => `<div class="session-line selectable-session ${s.name===state.selected?'is-current':''}" data-action="choose" data-name="${html(s.name)}" title="点击切换此会话"><div class="session-title"><span class="session-state-dot"></span><span data-no-translate>${html(s.name)}</span><span class="session-origin ${['dashboard','wsl_cli'].includes(s.origin)?'origin-local':'origin-unknown'}" title="${html(sessionOriginTitle(s))}">${sessionOriginLabel(s)}</span></div><span>${html(s.hardware)}</span><span>${html(shapeLabel(s.shape))}</span><span>${html(statusLabel(s.status))}</span>
        <div class="session-action"><button class="icon-button" data-action="colab-open" data-name="${html(s.name)}" title="在 Colab 中打开" aria-label="打开 ${html(s.name)}">${icon('external')}</button><button class="icon-button session-restart" data-action="restart" data-name="${html(s.name)}" title="重启内核（需要确认）" aria-label="重启 ${html(s.name)} 内核">${icon('restart')}</button><button class="icon-button" data-action="stop" data-name="${html(s.name)}" title="停止会话" aria-label="停止 ${html(s.name)}">${icon('trash')}</button></div>
      </div>`).join('')}
      <div class="sessions-create-row"><button class="sessions-create-button" data-action="new">${icon('plus')}<span>新建会话</span></button></div>
      </div>` : emptyState('暂无活动会话', '', true)}
    <section class="session-tools surface"><div class="tool-head"><strong>运行环境</strong></div>
      <div class="runtime-main-actions">
        ${current()?`<span class="runtime-monitor ${monitorHealthy()?'healthy':'pending'}"><span class="monitor-indicator"></span>${monitorStatusText()}</span>`:''}
        <div class="runtime-action-buttons">
        <details class="environment-menu"><summary class="btn">环境管理 ${icon('down')}</summary><div class="environment-actions">
          <button class="btn" data-action="rebuild" ${current()?'':'disabled'}>切换 GPU</button>
          <button class="btn" data-action="snapshot" ${current()?'':'disabled'}>环境快照</button>
          <button class="btn" data-action="restore" ${current()?'':'disabled'}>恢复环境</button>
          <button class="btn" data-action="bootstrap-script" ${current()?'':'disabled'}>启动脚本</button>
        </div></details>
        ${button(`${icon('terminal')} ${current()?'Colab 终端':'Ubuntu 终端'}`, current()?'open-console':'open-wsl', 'btn terminal-launch')}
        <button class="btn primary" data-action="start-training" ${current()?'':'disabled title="请先创建或选择会话"'}>${icon('play')} 开始训练</button>
        </div>
      </div>
    </section>
    </div>`;
}
function explorerRows(side, files) {
  const selected=side==='local'?state.localSelected:state.remoteSelected;
  const multi=side==='local'?state.multiLocal:state.multiRemote;
  return files.map(f=>`<button class="explorer-row ${(selected===f.name||multi.includes(f.name))?'selected':''}" draggable="true"
    data-action="${side==='local'?'local-open':'remote-open'}" data-side="${side}"
    data-name="${html(f.name)}" data-dir="${Boolean(f.is_dir)}" title="右键打开文件菜单">
    ${icon(f.is_dir?'folder':'file')}<span data-no-translate>${html(f.name)}</span>${f.is_dir?icon('chevron'):''}</button>`).join('');
}
function showFiles() {
  const ready=Boolean(current());
  const localRows=explorerRows('local',state.localFiles);
  const remoteRows=explorerRows('remote',state.files);
  const driveTabs=ready?`<div class="explorer-roots"><button class="root-chip ${!state.filePath.startsWith(driveRoot())?'active':''}" data-action="file-root" data-path="/content">/content</button><button class="root-chip ${state.filePath.startsWith(driveRoot())?'active':''}" data-action="file-root" data-path="${driveRoot()}">Drive</button><button class="root-chip drive-mount-chip" data-action="drive-mount" title="挂载云盘">${icon('hard-drive')}</button><button class="root-chip drive-check-chip" data-action="drive-check" title="检查挂载">${icon('check')}</button></div>`:`<div class="explorer-roots"><span class="root-chip">/content</span><span class="root-chip">Drive</span></div>`;
  return `<div class="content"><div class="title-row"><h1>文件</h1></div>
    <div class="dual-explorer">
      <section class="surface explorer-pane drop-zone" data-drop-target="wsl" data-side="local" tabindex="0" aria-label="WSL 文件">
        <div class="drop-hint">复制到 WSL</div><div class="explorer-head"><span class="explorer-label">WSL 本地</span><div class="explorer-head-actions"><button class="icon-button" title="从电脑上传文件" data-action="upload-computer">${icon('upload')}</button><button class="icon-button" title="从电脑选择文件夹" data-action="choose-folder">${icon('folder')}</button><button class="icon-button" title="上一级" data-action="local-up">${icon('chevron')}</button></div></div>
        <div class="explorer-navigation"><div class="explorer-path" data-no-translate title="${html(state.localPath||'~/projects')}">${html(state.localPath||'~/projects')}</div></div>
        <div class="explorer-scroller${!localRows&&!state.localFileError?' explorer-blank':''}">${state.localFileError?`<div class="inline-file-error" role="status">${html(t('本地文件暂不可用'))}<span data-no-translate>${html(state.localFileError)}</span></div>`:localRows||'<div class="muted-empty">暂无文件</div>'}</div>${state.multiLocal.length?`<div class="explorer-footer selection-footer"><span>${state.multiLocal.length} 项已选</span><button class="btn btn-quiet" data-action="drive-stage-selected">上传到 Drive</button></div>`:''}</section>
      <section class="surface explorer-pane drop-zone" data-drop-target="remote" data-side="remote" tabindex="0" aria-label="Colab 云端文件">
        <div class="drop-hint">复制到 Colab</div><div class="explorer-head"><span class="explorer-label">Colab 云端</span>${ready?`<button class="icon-button" title="上一级" data-action="file-up">${icon('chevron')}</button>`:''}</div>
        <div class="explorer-navigation">${ready && state.filePath!=='/content'?`<div class="explorer-path" data-no-translate title="${html(state.filePath)}">${html(state.filePath)}</div>`:''}${driveTabs}</div>
        ${ready?`<div class="explorer-scroller${!remoteRows&&!state.fileError?' explorer-blank':''}">${state.fileError?`<div class="inline-file-error" role="status">${html(t('云端文件暂不可用'))}<span data-no-translate>${html(state.fileError)}</span></div>`:remoteRows||'<div class="muted-empty">暂无文件</div>'}</div>`:'<div class="explorer-empty">连接会话后浏览云端文件</div>'}</section>
    </div>
    
    ${state.settings.driveMode==='custom'?`<details class="drive-details"><summary>自动挂载</summary><div class="tool-actions">${button('查看状态','drive-watch-status','btn')}${button('启动监控','drive-watch-start','btn')}${button('停止监控','drive-watch-stop','btn')}</div></details>`:''}
    </div>`;
}

// History stays as compact daily aggregates on disk; browser fetches one page.
function durationText(seconds) {
  const total = Math.max(0, Math.round(Number(seconds || 0) / 60));
  const h = Math.floor(total / 60), m = total % 60;
  return h ? `${h} ${t('小时')} ${m} ${t('分钟')}` : `${m} ${t('分钟')}`;
}
function cuHistoryContents(report, selected) {
  const rows = report.rows || [];
  const period = report.period || 'day';
  const filters = report.month ? report.month : report.year ? report.year : '';
  const chosen = rows.find(d=>d.date===selected);
  const tabs = [['day','按日'],['month','按月'],['year','按年']].map(([key,label])=>
    `<button class="history-period" type="button" data-history-period="${key}" aria-pressed="${key===period}">${html(t(label))}</button>`).join('');
  const back = filters ? `<button class="history-back" type="button" data-history-back>${html(t('返回全部'))} · ${html(filters)} ×</button>` : '';
  // A 1/1 pager has no action and only adds visual clutter.
  const pages=Math.max(1,Number(report.pages)||1);
  const navigation = pages > 1 ? `<div class="history-navigation"><span>${(report.page||0)+1} / ${pages}</span>
    <div class="history-page-controls"><button class="btn btn-quiet" data-history-page="prev" ${report.page<=0?'disabled':''}>${html(t('上一页'))}</button>
    <button class="btn btn-quiet" data-history-page="next" ${report.page>=pages-1?'disabled':''}>${html(t('下一页'))}</button></div></div>` : '';
  const header = `<div class="history-toolbar"><div class="history-periods" role="group" aria-label="${html(t('时间粒度'))}">${tabs}</div>${back}</div>`;
  if(!rows.length) return header + `<div class="history-empty">${html(t('当前范围暂无记录'))}</div>` + navigation;
  const detail = period==='day' && chosen?.sessions?.length ?
    `<section class="history-detail"><div class="history-detail-head"><strong>${html(chosen.date)} · ${html(t('会话详情'))}</strong>${chosen.max_concurrent>1?`<span>${html(t('峰值并行'))} ${chosen.max_concurrent} ${html(t('个'))}</span>`:''}</div>
    ${chosen.sessions.map(s=>`<div class="history-session"><span class="history-session-name" data-no-translate>${html(s.name)}</span><span data-no-translate>${html(s.hardware)}${s.shape && s.shape!=='—'?' · '+html(s.shape):''}</span><strong>${durationText(s.duration_seconds)}</strong></div>`).join('')}</section>` : '';
  return header + `<div class="history-table-wrap"><table class="history-table"><thead><tr><th>${html(t(period==='day'?'日期':period==='month'?'月份':'年份'))}</th><th>${html(t('会话数'))}</th><th>${html(t('实际运行'))}</th><th>${html(t('累计会话时长'))}</th><th>${html(t('CU 消耗'))}</th></tr></thead><tbody>
    ${rows.map(d=>`<tr data-history-entry="${html(d.date)}" tabindex="0" class="${chosen?.date===d.date?'selected':''}" aria-selected="${chosen?.date===d.date}"><td>${html(d.date)}</td><td>${d.session_count}</td><td>${durationText(d.active_seconds)}</td><td>${durationText(d.session_seconds)}</td><td class="numeric">${d.covered_seconds?fmt(d.cu_used,2):'—'}${period!=='day'?' CU':''}</td></tr>`).join('')}
    </tbody></table></div>` + navigation + detail;
}
async function loadUsageHistory(){
  const content=$('#history-content'); if(!content)return;
  const token=Symbol('history');state.historyRequest=token;
  content.innerHTML=`<p class="history-footnote">${html(t('读取中…'))}</p>`;
  try {
    const query=new URLSearchParams({period:state.historyPeriod,page:String(state.historyPage),size:'30'});
    if(state.historyPeriod==='day' && state.historyMonth)query.set('month',state.historyMonth);
    if(state.historyPeriod==='month' && state.historyYear)query.set('year',state.historyYear);
    const data = await api('/api/history?'+query.toString());
    if(!content.isConnected || state.historyRequest!==token)return;
    state.historyReport=data;
    state.historyDay=data.period==='day'?(data.rows?.[0]?.date||null):null;
    content.innerHTML=cuHistoryContents(data,state.historyDay);
    localize(content);
  } catch(e) {if(content.isConnected && state.historyRequest===token)content.textContent=t('读取历史失败')+'：'+e.message;}
}
async function openUsageHistory(){
  const root=$('#modal-root');
  root.innerHTML=`<div class="modal-backdrop"><div class="modal wide history-modal" role="dialog" aria-modal="true" aria-labelledby="history-title"><div class="modal-header"><h2 id="history-title">${html(t('CU 使用历史'))}</h2><button class="icon-button" data-action="modal-close" title="${html(t('关闭'))}" aria-label="${html(t('关闭'))}">${icon('close')}</button></div><div class="modal-content" id="history-content">${html(t('读取中…'))}</div></div></div>`;
  state.historyPeriod='day';state.historyPage=0;state.historyMonth=null;state.historyYear=null;
  await loadUsageHistory();
}
function selectUsageHistoryEntry(entry){
  const report=state.historyReport;
  if(!report?.rows?.some(x=>x.date===entry))return;
  if(report.period==='year') {state.historyPeriod='month';state.historyYear=entry;state.historyPage=0;loadUsageHistory();return;}
  if(report.period==='month') {state.historyPeriod='day';state.historyMonth=entry;state.historyYear=null;state.historyPage=0;loadUsageHistory();return;}
  state.historyDay=entry;
  const content=$('#history-content');if(content)content.innerHTML=cuHistoryContents(report,entry);
  if(content)localize(content);
}

function showLogs() {
  const s = current();
  return `<div class="content"><div class="title-row"><h1>日志</h1></div>
    ${s ? `<div class="surface log-panel"><pre class="output" id="log-output">${html(state.logs || '暂无记录')}</pre></div>` : `<div class="surface empty"><span class="round-icon">${icon('log')}</span><h2>暂无日志</h2></div>`}
  </div>`;
}
function render() {
  const view = $('#main');
  const next = ({overview:showOverview, sessions:showSessions, files:showFiles, logs:showLogs}[state.page] || showOverview)();
  // Focus and scroll are not reset for background refreshes when users are editing code.
  if (document.activeElement && ['TEXTAREA', 'INPUT'].includes(document.activeElement.tagName) && view.contains(document.activeElement)) return;
  view.innerHTML = next;
  localize(view);
}
function renderHeader() {
  const menu = $('#session-menu'), trigger=$('#session-trigger');
  const available=state.sessions.filter(s=>s.manageable);
  const selected=available.find(s=>s.name===state.selected);
  $('#session-current').textContent=selected?.name || '暂无会话';
  $('#session-picker').hidden = !available.length;
  trigger.disabled = false;
  trigger.setAttribute('aria-label',selected?`当前会话 ${selected.name}，切换会话`:'选择会话');
  menu.innerHTML=available.map(s=>`<button class="session-option" role="option" aria-selected="${s.endpoint === state.endpoint && s.name === state.selected}" data-action="choose" data-name="${html(s.name)}"><span data-no-translate>${html(s.name)}</span><span class="picker-hardware">${html(s.hardware)}</span></button>`).join('');
  if(!available.length) closeSessionPicker();
  $('#side-status').textContent = state.demo ? '演示模式' : (state.errors.sessions ? '连接异常' : '本地连接');
  $('#page-heading').textContent = titles[state.page];
  localize($('.sidebar')); localize($('.topbar'));
}
function closeSessionPicker(){
  const menu=$('#session-menu'); if(!menu)return;
  menu.hidden=true; $('#session-trigger')?.setAttribute('aria-expanded','false');
}
function toggleSessionPicker(force){
  const menu=$('#session-menu');if(!menu || $('#session-picker').hidden)return;
  const open=force===undefined?menu.hidden:force;
  menu.hidden=!open;
  $('#session-trigger').setAttribute('aria-expanded',String(open));
  if(open){const target=menu.querySelector('[aria-selected="true"]')||menu.querySelector('.session-option');target?.focus();}
}

function identity() {return `${state.selected}|${state.endpoint}`;}
async function refresh(force = false) {
  if (state.refreshInFlight) return;
  state.refreshInFlight = true;
  $('#refresh').classList.add('spin');
  try {
    const data = await api('/api/overview');
    const old = identity();
    state.sessions = data.sessions || [];
    state.usage = data.usage;
    state.errors = data.errors || {};
    if (state.pendingCreatedSession) {
      const created = state.sessions.find(s => s.manageable && s.name === state.pendingCreatedSession);
      if (created) {state.selected = created.name; state.endpoint = created.endpoint; state.pendingCreatedSession = '';}
    }
    if (!current()) {
      const first = state.sessions.find(s => s.manageable);
      state.selected = first?.name || '';
      state.endpoint = first?.endpoint || '';
    }
    if (old !== identity()) {
      state.metrics = null; state.metricsAt = 0; state.gpuHistory=[]; state.files = []; state.fileError=''; state.remoteSelected = ''; state.filePath = '/content'; state.logs = '';
    }
    state.updated = Date.now(); renderHeader(); render();
    if ((force || state.metrics === null) && current()) probe();
  } catch (err) {
    console.warn('自动刷新失败',err.message); if(force)alertToast(`刷新失败：${err.message}`,true);
  } finally {
    state.refreshInFlight = false;
    $('#refresh').classList.remove('spin');
  }
}
async function probe() {
  if (state.metricsInFlight || !current()) return;
  state.metricsInFlight = true; const before = identity();
  try {
    const out = await api('/api/metrics?' + params());
    if (before === identity() && out.needs_bootstrap && !state.demo) {
      await api('/api/monitor/start', {method:'POST', json:sessionData(state.selected)});
    }
    if (before === identity() && out.metrics && !out.skipped) {
      state.metrics = out.metrics;
      state.metricsAt = Number(out.sampled_at) * 1000 || Date.now();
      state.metricsInfo = out.source || ''; 
      if (out.metrics.gpu_percent != null) state.gpuHistory = [...state.gpuHistory.slice(-29), Number(out.metrics.gpu_percent)];
      if (state.page === 'overview') render(); else if(state.page==='sessions')updateSessionMonitorBadge();
    }
  } catch (err) { if (before === identity() && !state.demo) console.warn('GPU 采样暂不可用', err.message); }
  finally {state.metricsInFlight = false;}
}
async function loadFiles() {
  if (!current() || state.page !== 'files') return;
  const before = identity(), path = state.filePath;
  try {
    const data = await api('/api/files?' + params({path}));
    if (before !== identity() || path !== state.filePath) return;
    state.files = data.files || []; state.fileError=''; render();
  } catch(e) {if (before === identity() && path === state.filePath && state.page === 'files') {
    state.fileError=String(e.message).slice(0,200);
    state.files=[];render();
  }}
}
async function loadLogs() {
  if (!current() || state.page !== 'logs' || state.logLoading) return;
  state.logLoading=true;
  const before = identity();
  try {const d = await api('/api/log?' + params()); if (before === identity()) {state.logs=d.text||''; const output=$('#log-output'); if(output && output.textContent !== state.logs) {const atBottom=output.scrollTop+output.clientHeight>=output.scrollHeight-32; output.textContent=state.logs || t('暂无记录'); if(atBottom)output.scrollTop=output.scrollHeight;}}}
  catch(e) {console.warn('日志读取暂不可用',e.message);}
  finally {state.logLoading=false;}
}
async function loadWatcher(){if(state.page!=='files')return;try{const d=await api('/api/drive/watch?drive_mode=custom');state.watcher=d.text||'';}catch(e){state.watcher='';}}
async function loadLocalFiles() {
  if (state.page !== 'files') return;
  const path = state.localPath;
  try {
    const d = await api('/api/local/files?' + new URLSearchParams(path ? {path}: {}));
    if (path !== state.localPath) return;
    state.localPath = d.path; state.localRoot = d.root; state.localFiles = d.files || [];
    state.localFileError='';render();
  } catch(e) {if(path===state.localPath && state.page==='files'){
    state.localFileError=String(e.message).slice(0,200);state.localFiles=[];render();
  }}
}
function localNavigate(name, directory) {
  state.activePane='local';
  if(!directory) {state.localSelected = name;render();return;}
  state.localPath=state.localPath.replace(/\/$/,'')+'/'+name;state.localSelected='';state.multiLocal=[];loadLocalFiles();
}
function remoteNavigate(name, directory) {
  state.activePane='remote';
  if(!directory) {state.remoteSelected=name;render();return;}
  state.filePath=state.filePath.replace(/\/$/,'')+'/'+name;state.remoteSelected='';state.multiRemote=[];state.files=[];render();loadFiles();
}
async function transferFile(mode, overwrite=false) {
  if (!current()) throw new Error('请先选择会话');
  const data = { ...sessionData(state.selected), mode, overwrite,
    local: state.localPath.replace(/\/$/,'')+'/'+state.localSelected,
    local_dir: state.localPath, remote_dir: state.filePath,
    remote: state.filePath.replace(/\/$/,'')+'/'+state.remoteSelected};
  const path='/api/files/transfer';
  if (state.demo) throw new Error('演示模式不执行文件传输');
  try {
    const out=await postAction(path,data);alertToast(out.message);await Promise.all([loadFiles(),loadLocalFiles()]);
  } catch(e) {
    if (e.status===409 && !overwrite) {
      modal('确认覆盖',`<p>${html(e.message)}</p>`,'覆盖',async()=>transferFile(mode,true),true);
      return;
    }
    throw e;
  }
}
function startTransfer(mode) {
  const name = mode==='to-remote' ? state.localSelected : state.remoteSelected;
  if (!name) {alertToast(mode==='to-remote'?'请先在左侧选择文件':'请先在右侧选择文件');return;}
  modal('文件传输',`<p>将 ${html(name)} ${mode==='to-remote'?'上传到 Colab':'保存到 WSL'}。</p><p class="path-preview">${html(mode==='to-remote'?state.filePath:state.localPath)}</p>`,'开始传输',async()=>transferFile(mode));
}
async function launchLocalShell() {
  const d=await postAction('/api/terminal/local',{});
  modal('打开 Ubuntu 终端',`<p>${html(d.reason || '启动命令已发送，请查看 Windows Terminal。')}</p><p>如果没有进入 Ubuntu，可在 Windows PowerShell 手动执行：</p><pre class="output">${html(d.command)}</pre>`,'关闭');
}
async function launchConsole() {
  if(!current()) return;
  const d=await postAction('/api/terminal/open',sessionData(state.selected));
  modal('进入 Colab Console',`<p>${html(d.reason || '启动命令已发送，请查看 Windows Terminal。')}</p><p>如未自动进入，可在已有的 WSL Ubuntu 终端运行：</p><pre class="output">${html(d.command)}</pre>`,'关闭');
}
function defaultTrainingPath(s) {
  const root=state.localRoot||'~/projects';
  const chosen=state.localPath && state.localPath.startsWith(root+'/') ? state.localPath.slice(root.length+1).split('/')[0] : '';
  const projectPath = chosen ? `${root}/${chosen}` : (state.initialProject || `${root}/${projectBinding(s.name)}`);
  return `${projectPath}/train.py`;
}
function openTraining() {
  const s=current();if(!s)return;
  const suggested=defaultTrainingPath(s);
  modal('启动训练', `<div class="field"><label for="training-path">WSL 训练脚本</label><input id="training-path" data-no-translate value="${html(suggested)}" autocomplete="off"></div>`, '启动', async()=>{
    const file=$('#training-path').value.trim();
    const response=await postAction('/api/train/launch',{...sessionData(s.name),file});
    if(response.opened){alertToast('训练终端已打开；监控通过后才会执行脚本');return;}
    modal('在 Ubuntu 中启动', `<pre class="output" data-no-translate>${html(response.command)}</pre>`, '关闭');
  });
}

async function checkMonitor(){
  if(!current())return;
  try{
    const result=await api('/api/monitor/health?'+params());
    if(result.ready)alertToast('云端监控有有效数据，启动训练时仍需双采样验收');
    else alertToast('监控尚未就绪：'+(result.reason||'正在等待采样'),true);
    probe();
  }catch(e){alertToast('监控检查失败：'+e.message,true);}
}
// RAM shape is separate from GPU type; L4 and TPU have a fixed memory shape.
function highRamChoice(defaultOn=false) {
  return `<label class="ram-choice"><span><strong>High-RAM</strong><small>高系统内存</small></span>
    <input id="high-ram" type="checkbox" ${defaultOn?'checked':''} aria-label="高内存 High-RAM"><span class="ram-switch" aria-hidden="true"></span></label>`;
}
function updateHighRamChoice() {
  const input=$('#high-ram'); if(!input)return;
  const accelerator=$('[data-hardware][aria-pressed="true"]')?.dataset.hardware||'CPU';
  const fixed=['L4','TPU:v5e1','TPU:v6e1'].includes(accelerator);
  input.disabled=fixed;
  if(fixed) input.checked=false;
  const label=input.closest('.ram-choice');
  label?.classList.toggle('disabled',fixed);
  if(label)label.title=fixed?'该硬件的系统内存规格固定':'选择较大的系统 RAM（不是显存）';
}
function normalizeHardware(raw) {
  const x=String(raw||'').trim().toLowerCase().replace(/\s+/g,'').replace(/-/g,'');
  if(x.includes('v5e1'))return 'TPU:v5e1';
  if(x.includes('v6e1'))return 'TPU:v6e1';
  return String(raw||'CPU').toUpperCase();
}
function rebuildSession() {
  if (!current())return;
  const s=current();
  const opts=['CPU','T4','L4','A100','G4','H100','TPU:v5e1','TPU:v6e1'];
  modal('切换 GPU',`<p>将释放当前实例；未备份的 /content 文件会丢失。</p>
    <div class="field"><label>新硬件</label><div class="chip-group">${opts.map(v=>`<button class="chip" type="button" data-hardware="${v}" aria-pressed="${v===normalizeHardware(s.hardware)}">${html(v.replace('TPU:',''))}</button>`).join('')}</div></div>
    ${highRamChoice(/HIGH[_ -]?RAM/i.test(s.shape||''))}
    <div class="field"><label>输入会话名以确认释放</label><input id="rebuild-ack" autocomplete="off" placeholder="${html(s.name)}"></div>
    <label class="confirm-check"><input type="checkbox" id="rebuild-saved"> 已确认重要文件保存完毕</label>`,'停止并重建',async()=>{
      const ack=$('#rebuild-ack').value, saved=$('#rebuild-saved').checked;
      if(ack!==s.name || !saved) throw new Error('请输入会话名并确认文件已经保存');
      const accelerator=$('[data-hardware][aria-pressed="true"]')?.dataset.hardware||'T4';
      const high_ram=Boolean($('#high-ram')?.checked);
      const out=await postAction('/api/sessions/rebuild',{...sessionData(s.name),ack,saved,accelerator,high_ram});setTimeout(() => refresh(true), 0);
    },true);
  updateHighRamChoice();
}
// Project identity is independent of a disposable Colab runtime name.
function projectBinding(name) {
  try { const saved=JSON.parse(localStorage.getItem('colab-project-bindings')||'{}');
    const value=saved[name]; return /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(value||'') ? value : name;
  } catch { return name; }
}
function rememberProject(name, value) {
  if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(value)) throw new Error('请填写合法的项目名称');
  let saved={};try{saved=JSON.parse(localStorage.getItem('colab-project-bindings')||'{}');}catch{}
  saved[name]=value;localStorage.setItem('colab-project-bindings',JSON.stringify(saved));
}
function projectNameField(session) {
  return `<div class="field"><label for="env-project">项目名称</label><input id="env-project" maxlength="64" autocomplete="off" value="${html(projectBinding(session.name))}" placeholder="my-ai-project"></div>`;
}
function chosenProject(session) {
  const project=($('#env-project')?.value||'').trim();
  rememberProject(session.name,project);return project;
}
function projectPreview(root, project) {return `${root}/ColabProjects/${project}/requirements.txt`;}
function projectScriptPreview(root, project) {return `${root}/ColabProjects/${project}/scripts/bootstrap.py`;}
async function environmentAction(type) {
  if(!current())return;
  const s=current(), d={...sessionData(state.selected),drive_mode:state.settings.driveMode};
  const remoteRoot=driveRoot(), project=projectBinding(s.name);
  if(type==='snapshot') {
    modal('保存环境快照',`${projectNameField(s)}
      <div class="field"><label>保存位置</label><div class="chip-group"><button class="chip" data-snapstore="drive" aria-pressed="true">当前网盘</button><button class="chip" data-snapstore="wsl" aria-pressed="false">WSL 项目</button></div></div>
      <p class="path-preview" id="env-path-preview" data-no-translate>${html(projectPreview(remoteRoot,project))}</p>
`, '保存', async()=>{
      const storage=$('[data-snapstore][aria-pressed="true"]')?.dataset.snapstore||'drive';
      const project=chosenProject(s);
      try {
        const out=await postAction('/api/environment/snapshot',{...d,storage,project});
        alertToast(out.message);
      } catch(e) {
        if(e.status===409 && e.details?.needs_overwrite) {
          const should=await confirmSheet('覆盖环境快照','项目根目录已有 requirements.txt，确定覆盖吗？',true);
          if(!should) return;
          const out=await postAction('/api/environment/snapshot',{...d,storage,project,overwrite:true});
          alertToast(out.message);return;
        }
        throw e;
      }
    });
  } else if(type==='restore') {
    modal('恢复环境',`${projectNameField(s)}

      <div class="field"><label>快照来源</label><div class="chip-group"><button class="chip" data-snapsource="drive" aria-pressed="true">当前网盘</button><button class="chip" data-snapsource="wsl" aria-pressed="false">WSL 项目</button></div></div>
      <p class="path-preview" id="env-path-preview" data-no-translate>${html(projectPreview(remoteRoot,project))}</p>
`, '恢复', async()=>{
      const source=$('[data-snapsource][aria-pressed="true"]')?.dataset.snapsource||'drive';
      const project=chosenProject(s);
      const out=await postAction('/api/environment/restore',{...d,source,project});
      alertToast(out.message);
    });
  } else if(type==='bootstrap-script') {
    modal('项目启动脚本',`${projectNameField(s)}

      <div class="field"><label>脚本所在位置</label><div class="chip-group"><button class="chip" data-scriptsource="drive" aria-pressed="true">当前网盘</button><button class="chip" data-scriptsource="wsl" aria-pressed="false">WSL 项目</button></div></div>
      <div class="field"><label>脚本路径（留空则使用项目默认位置）</label><input id="bootstrap-path" placeholder="${html(projectScriptPreview(remoteRoot,project))}" data-no-translate></div>
`, '执行脚本', async()=>{
      const project=chosenProject(s);
      const script=$('#bootstrap-path').value.trim();
      const source=$('[data-scriptsource][aria-pressed="true"]')?.dataset.scriptsource||'drive';
      const out=await postAction('/api/environment/bootstrap',{...d,project,script,source});
      alertToast(out.message);
    });

  }
}

function modal(title, contents, confirmLabel = '确定', cb = null, dangerous = false) {
  const root = $('#modal-root');
  root.innerHTML = `<div class="modal-backdrop" data-action="backdrop"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div class="modal-header"><h2 id="modal-title">${html(title)}</h2><button class="icon-button" data-action="modal-close" title="关闭" aria-label="关闭">${icon('close')}</button></div><div class="modal-content">${contents}<p class="modal-inline-error" id="modal-inline-error" role="alert" hidden></p></div><div class="modal-footer"><button class="btn" data-action="modal-close">取消</button><button class="btn ${dangerous ? 'danger' : 'primary'}" id="modal-ok">${html(confirmLabel)}</button></div></div></div>`;
  localize(root);
  const ok = $('#modal-ok');
  ok.onclick = async () => {
    if (!cb) {closeModal(); return;}
    if(longTaskTitles.has(title)) {
      // Long operations are not cancellable HTTP calls; closing their dialog
      // does not claim cancellation or block monitoring / other sessions.
      backgroundTask(title, cb);
      closeModal();
      return;
    }
    ok.disabled = true; ok.textContent = t('正在执行，请勿重复操作…');
    try {await cb(); if ($('#modal-ok') === ok) closeModal();}
    catch(e) {
      const inline = $('#modal-inline-error');
      if (inline && $('#modal-ok') === ok) {inline.hidden = false; inline.textContent = t(e.message);}
      ok.disabled = false; ok.textContent = t(confirmLabel);
    }
  };
  $('#modal-title').focus?.();
}
function closeModal() {$('#modal-root').innerHTML = '';}
// Only the four long-lived, server-owned operations are detached. An HTTP
// response or browser tab closing must NOT terminate a submitted task.
const detachedActions = new Set(['/api/sessions/new','/api/sessions/rebuild',
  '/api/environment/restore','/api/environment/bootstrap']);
const detachedLabels = {'/api/sessions/new':'新建会话','/api/sessions/rebuild':'切换 GPU',
  '/api/environment/restore':'恢复环境','/api/environment/bootstrap':'项目启动脚本'};
const dismissedServerJobs = new Set();
const pollingServerJobs = new Set();
function syncServerJobCard(job) {
  if(dismissedServerJobs.has(job.id))return;
  const region=$('#task-region');if(!region)return;
  let card=[...region.querySelectorAll('.task-card')].find(c=>c.dataset.jobId===job.id);
  if(!card) {
    // Reuse the modal's operation chip if one already exists.
    card=region.querySelector('.task-card:not([data-job-id])');
    if(!card){card=document.createElement('div');card.className='task-card';region.prepend(card);}
    card.dataset.jobId=job.id;
    if(!card.querySelector('.job-title')){
      card.innerHTML='';
      const label=document.createElement('span');label.className='job-title';
      const close=document.createElement('button');close.type='button';close.className='task-dismiss';
      close.textContent='×';close.setAttribute('aria-label',t('关闭'));
      close.onclick=()=>{dismissedServerJobs.add(job.id);card.remove();};
      card.append(label,close);
    }
  }
  const title=t(detachedLabels[job.operation]||'后台任务');
  const status=job.state==='done'?t('已完成'):job.state==='failed'?t('失败'):t(job.stage||'正在执行');
  card.querySelector('.job-title').textContent=title+' · '+status+(job.state==='failed'?' · '+(job.message||''): '');
  card.classList.toggle('done',job.state==='done');
  card.classList.toggle('error',job.state==='failed');
  if(job.state==='done')setTimeout(()=>{if(card.isConnected&&card.dataset.jobId===job.id)card.remove();},5000);
}
async function waitForServerJob(initial) {
  let job=initial, failures=0;
  pollingServerJobs.add(job.id);
  try {
    while(job.state==='queued'||job.state==='running'){
      syncServerJobCard(job);
      await new Promise(resolve=>setTimeout(resolve,1100));
      try {job=(await api('/api/jobs?id='+encodeURIComponent(job.id))).job;failures=0;}
      catch(e){if(++failures>=4)throw new Error('暂时无法查询任务状态；后台任务可能仍在运行，请刷新页面查看');}
    }
    syncServerJobCard(job);
    if(job.state==='failed')throw new Error(job.message||'后台操作失败');
    return {ok:true,message:job.message||'操作已完成'};
  } finally {pollingServerJobs.delete(job.id);}
}
async function restoreServerJobs() {
  try {
    const result=await api('/api/jobs');
    (result.jobs||[]).filter(j=>j.state==='running'||j.state==='queued').slice(0,5).forEach(job=>{
        syncServerJobCard(job);
        if((job.state==='running'||job.state==='queued')&&!pollingServerJobs.has(job.id)){
          waitForServerJob(job).catch(e=>console.warn('历史任务状态',e.message));
        }
      });
  }catch(e){console.warn('任务状态暂不可用',e.message);}
}
async function postAction(path, data) {
  if (state.demo) throw new Error('演示模式仅供浏览，不能修改真实会话');
  if(detachedActions.has(path)) {
    const accepted=await api('/api/jobs/start',{method:'POST',json:{operation:path,payload:data}});
    return waitForServerJob(accepted.job);
  }
  return api(path, {method:'POST', json:data});
}
function openNew() {
  const opts = ['CPU','T4','L4','A100','G4','H100','TPU:v5e1','TPU:v6e1'];
  modal('新建会话', `<div class="field"><label for="new-name">会话名称</label><input id="new-name" maxlength="64" placeholder="例如 research-01" autocomplete="off"></div><div class="field"><label>选择硬件</label><div class="chip-group" id="gpu-choices">${opts.map(x=>`<button type="button" class="chip" data-hardware="${x}" aria-pressed="${x==='T4'}">${html(x.replace('TPU:',''))}</button>`).join('')}</div></div>${highRamChoice()}<p>硬件是否能分配，取决于你的账号和 Colab 当前容量。</p>`, '创建', async () => {
    const name = $('#new-name').value.trim(), accelerator = $('[data-hardware][aria-pressed="true"]')?.dataset.hardware || 'T4', high_ram=Boolean($('#high-ram')?.checked);
    if (!/^[A-Za-z0-9_.-]{1,64}$/.test(name)) throw new Error('请填写合法的会话名称');
    const r = await postAction('/api/sessions/new', {name, accelerator, high_ram});
    state.pendingCreatedSession = name;
    // Task chip tracks completion; session refresh is independent.
    setTimeout(() => refresh(true), 0);
  });
  updateHighRamChoice();
  $('#new-name')?.focus();
}
function selectSession(name) {
  const s = state.sessions.find(s=>s.name === name && s.manageable);
  if (!s) return;
  const same = state.selected === name && state.endpoint === s.endpoint;
  state.selected = s.name; state.endpoint = s.endpoint;
  if (!same) {state.metrics=null; state.metricsAt=0; state.gpuHistory=[]; state.files=[]; state.remoteSelected=''; state.filePath='/content'; state.fileError=''; state.logs='';}
  renderHeader(); render();
  if (state.page === 'files') {loadFiles(); loadLocalFiles();}
  if (state.page === 'logs') loadLogs();
  probe();
}
function sessionData(name) {
  const s = state.sessions.find(s => s.name === name && s.manageable);
  if (!s) throw new Error('找不到选中的会话');
  return {session:s.name, endpoint:s.endpoint};
}
async function openInColab(name) {
  const s = state.sessions.find(s=>s.name === (name || state.selected));
  if (!s) {alertToast('请先选择会话'); return;}
  const d = await api('/api/url?' + new URLSearchParams(sessionData(s.name)));
  window.open(d.url, '_blank', 'noopener,noreferrer');
}
function confirmSession(action, name) {
  const path = action === 'stop' ? '/api/sessions/stop' : '/api/sessions/restart';
  const verb = action === 'stop' ? '停止会话' : '重启内核';
  const explain = action === 'stop' ? '运行环境将被释放。请先确认 /content 中的重要文件已保存到 Drive。' : '当前内核中的变量会丢失，正在运行的代码会中断。';
  modal(verb, `<p>${html(explain)}</p><p style="margin-top:12px;color:#eee">${html(name)}</p>`, verb, async () => {
    const out = await postAction(path, sessionData(name)); alertToast((out.message || '操作成功') + '，正在同步状态…'); setTimeout(() => refresh(true), 0);
  }, true);
}
function deleteFile(name) {
  const target = state.filePath.replace(/\/$/,'')+'/'+name;
  modal('删除文件', `<p>确定删除以下远程文件吗？此操作可能无法撤销。</p><p class="path-preview">${html(target)}</p>`, '删除', async () => {
    const out = await postAction('/api/files/delete', {...sessionData(state.selected), path: target}); alertToast(out.message); await loadFiles();
  }, true);
}
async function downloadFile(name) {
  if (state.demo) {alertToast('演示模式不能下载文件'); return;}
  const url = '/api/files/download?' + params({path:state.filePath.replace(/\/$/,'')+'/'+name});
  const r = await fetch(url, {headers:authenticatedHeaders(), cache:'no-store'});
  if (!r.ok) throw new Error((await r.json()).error || '下载失败');
  const blob = await r.blob(), href = URL.createObjectURL(blob), a = document.createElement('a');
  a.href=href; a.download=name; document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),30000);
}
function uploadFile(target='remote') {
  if(target==='remote' && !current()){alertToast('先创建或选择 Colab 会话',true);return;}
  const input=document.createElement('input');input.type='file';input.multiple=true;
  input.onchange=()=>uploadBrowserFiles([...input.files],target);
  input.click();
}
function chooseUpload(files) {
  if(!files.length)return;
  if(!current()) {uploadBrowserFiles(files,'wsl');return;}
  modal('上传位置', `<p>选择上传目标；文件会直接发送到本机控制服务，不会保存到浏览器缓存。</p>
      <div class="chip-group upload-target-choice"><button class="chip" data-upload-choice="wsl" aria-pressed="false">WSL</button><button class="chip" data-upload-choice="remote" aria-pressed="true">Colab</button></div>`, '继续',async()=>{
    const to=$('[data-upload-choice][aria-pressed="true"]')?.dataset.uploadChoice||'remote';
    closeModal();await uploadBrowserFiles(files,to);
  });
}
function binaryUpload(file,target,overwrite=false,onProgress=()=>{},directory=null) {
  return new Promise((resolve,reject)=>{
    const isLocal=target==='wsl';
    const query=isLocal ? new URLSearchParams({directory:directory||state.localPath,name:file.name}) : params({directory:directory||state.filePath,name:file.name});
    if(overwrite)query.set('overwrite','yes');
    const xhr=new XMLHttpRequest();
    xhr.open('POST',(isLocal?'/api/local/upload':'/api/files/upload')+'?'+query);
    xhr.setRequestHeader('X-Colab-Client',clientToken);
    xhr.setRequestHeader('X-Colab-CSRF',csrf);
    xhr.setRequestHeader('Content-Type','application/octet-stream');
    xhr.upload.onprogress=e=>{if(e.lengthComputable)onProgress(e.loaded/e.total);};
    xhr.upload.onload=()=>onProgress(1);
    xhr.onload=()=>{
      let data={};try{data=JSON.parse(xhr.responseText);}catch{}
      if(xhr.status===409 && data.needs_overwrite){resolve('exists');return;}
      if(xhr.status>=200&&xhr.status<300){resolve('ok');return;}
      reject(new Error(data.error||'上传失败'));
    };
    xhr.onerror=()=>reject(new Error('上传网络错误'));
    xhr.send(file);
  });
}
async function uploadBrowserFiles(files,target,directory=null) {
  if(state.demo){alertToast('演示模式不允许上传真实文件',true);return;}
  if(target==='remote' && !current()){alertToast('当前没有云端会话',true);return;}
  files=files.filter(f=>f instanceof File);
  if(!files.length)return;
  if(files.some(f=>f.size>128*1024*1024 || f.webkitRelativePath)){
    if(state.settings.driveMode!=='custom'){alertToast('大文件需先配置自定义 rclone 网盘，避免占满 WSL 磁盘',true);return;}
    modal('先上传 Drive',`<p>${files.length} 个文件 · ${(files.reduce((sum,f)=>sum+f.size,0)/1024**3).toFixed(2)} GiB</p><p>直传 Drive；中断后需重传当前文件。</p>`,'开始上传',async()=>{await directBrowserDrive(files);});
    return;
  }
  const targetLabel=target==='wsl'?'WSL':'Colab';
  const bar=document.createElement('div');bar.className='transfer-progress';bar.innerHTML=`<span id="transfer-caption">${html(targetLabel)} · 传输中</span><div class="track"><span id="transfer-fill"></span></div>`;
  $('#toast-region').appendChild(bar);
  try{
    let done=0;
    for(const file of files) {
      const update=p=>{
        $('#transfer-caption',bar).textContent=`${targetLabel} · ${done+1}/${files.length} · ${file.name} ${Math.round(p*100)}%${p===1?' · 云端写入中':''}`;
        $('#transfer-fill',bar).style.width=`${((done+p)/files.length)*100}%`;
      };
      let res=await binaryUpload(file,target,false,update,directory);
      if(res==='exists') {
        const ok=await confirmSheet('确认覆盖',`目标已有 ${file.name}，是否覆盖？`,true);
        if(ok) res=await binaryUpload(file,target,true,update,directory);
        else {done++;continue;}
      }
      done++;
    }
    alertToast(`${targetLabel} 文件上传完成`);
    if(state.page==='files')await Promise.all([loadFiles(),loadLocalFiles()]);
  }catch(e){alertToast(e.message,true);}
  finally{bar.remove();}
}
async function driveCheck() {if(!current())return; try {const d=await api('/api/drive?'+params()); modal('Drive 挂载状态', `<pre class="output">${html(d.text)}</pre>`, '关闭');}catch(e){alertToast(e.message,true);}}
function driveMount() {
  if(!current()) return;
  if(state.settings.driveMode === 'official') {
    modal('官方 Google Drive 挂载', '<p>将在 WSL 终端通过官方 Colab CLI 完成授权。不会要求你把账号或 Token 输入网页。</p>', '打开终端', async()=>{
      const result=await postAction('/api/drive/mount',{...sessionData(state.selected),drive_mode:'official'});
      if(result.opened){alertToast('已请求打开 Windows Terminal');return;}
      try {await navigator.clipboard.writeText(result.command);alertToast('请在 WSL 终端执行已复制的命令');}
      catch {alertToast(result.reason || '请在 WSL 终端运行：'+result.command);}
    });
    return;
  }
  modal('挂载自定义 Google Drive', '<p>将通过 colab-drive v1.2 将你的独立网盘挂载至 /content/mydrive。</p><p>此操作可能会将 rclone OAuth 凭据传入 Colab VM。请先确认信任运行环境。</p>', '确认挂载', async()=>{const d=await postAction('/api/drive/mount',{...sessionData(state.selected),drive_mode:'custom'});alertToast(d.message);await loadFiles();});
}
function settingsModal() {
  modal('设置', `<div class="settings-stack">
    <section class="settings-section"><div class="settings-heading">界面语言</div><div class="segmented settings-pills" id="lang-choices"><button class="segment" data-language="zh" aria-pressed="${state.settings.language==='zh'}">中文</button><button class="segment" data-language="en" aria-pressed="${state.settings.language==='en'}">English</button></div></section>
    <section class="settings-section"><div class="settings-heading">刷新频率</div><div class="segmented settings-pills" id="refresh-choices">${[10,20,60].map(n=>`<button class="segment" data-refresh="${n}" aria-pressed="${state.settings.refresh===n}">${n} 秒</button>`).join('')}</div></section>
    <section class="settings-section"><div class="settings-heading">GPU 监控间隔</div><div class="segmented settings-pills" id="gpu-choices">${[3,5,10].map(n=>`<button class="segment" data-gpu-refresh="${n}" aria-pressed="${state.settings.gpuRefresh===n}">${n} 秒</button>`).join('')}</div></section>
    <section class="settings-section"><div class="settings-heading">网盘挂载方式</div><div class="drive-choice-grid" id="drive-choices">
      <button class="drive-option" data-drive="official" aria-pressed="${state.settings.driveMode==='official'}"><span class="drive-option-main">${icon('hard-drive')} 官方 Google Drive</span><span class="drive-option-sub">/content/drive/MyDrive</span><span class="drive-option-check">${icon('check')}</span></button>
      <button class="drive-option" data-drive="custom" aria-pressed="${state.settings.driveMode==='custom'}"><span class="drive-option-main">${icon('hard-drive')} 自定义 rclone</span><span class="drive-option-sub">/content/mydrive</span><span class="drive-option-check">${icon('check')}</span></button>
    </div></section>
    <section class="settings-section"><div class="settings-heading settings-heading-row">CU 历史 Drive 备份 <details class="inline-info"><summary title="${html(t('备份说明'))}" aria-label="${html(t('备份说明'))}">${icon('info')}</summary><div class="inline-info-body" role="note">${html(t('仅在自定义 rclone 模式下，每日备份到 Drive；不会删除 WSL 数据。'))}</div></details></div>
      <div class="segmented settings-pills" id="history-backup-choices"><button class="segment" data-history-backup="true" aria-pressed="${state.settings.historyBackup!==false}">${html(t('开启'))}</button><button class="segment" data-history-backup="false" aria-pressed="${state.settings.historyBackup===false}">${html(t('关闭'))}</button></div>
    </section>
    ${state.fontInstalled?'':`<section class="settings-section settings-font"><span>Anthropic Sans</span>${button('安装字体','install-font','btn font-install')}</section>`}
  </div>`, '保存', async()=>{
    const language=$('[data-language][aria-pressed="true"]')?.dataset.language||'zh';
    const nextDrive=$('[data-drive][aria-pressed="true"]')?.dataset.drive||'official';
    state.settings.refresh=Number($('[data-refresh][aria-pressed="true"]')?.dataset.refresh||20);
    state.settings.gpuRefresh=Number($('[data-gpu-refresh][aria-pressed="true"]')?.dataset.gpuRefresh||5);
    state.settings.historyBackup=$('[data-history-backup="false"]')?.getAttribute('aria-pressed')!=='true';
    if(state.settings.driveMode!==nextDrive){state.settings.driveMode=nextDrive;state.filePath='/content';state.files=[];state.remoteSelected='';state.metrics=null;}
    applyLanguage(language);saveSettings();restartTimers(); if(state.page==='files'){await loadLocalFiles();if(current()) await loadFiles();}
  });
}
function updateSessionMonitorBadge(){
  const el=$('.runtime-monitor');if(!el)return;
  el.classList.toggle('healthy',monitorHealthy());
  el.classList.toggle('pending',!monitorHealthy());
  const label=el.lastChild;if(label?.nodeType===Node.TEXT_NODE)label.nodeValue=monitorStatusText();
}
let autoTimer, sampleTimer, logTimer;
function restartTimers() {
  clearInterval(autoTimer); clearInterval(sampleTimer); clearInterval(logTimer);
  autoTimer=setInterval(()=>{if(!document.hidden) refreshCurrentPage();},state.settings.refresh *1000);
  sampleTimer=setInterval(()=>{if(!document.hidden && current()) {probe();if(state.page==='sessions')updateSessionMonitorBadge();if(state.page==='overview')render();}},state.settings.gpuRefresh*1000);
  logTimer=setInterval(()=>{if(!document.hidden && state.page==='logs') loadLogs();},5000);
}
async function refreshCurrentPage(forceProbe = false) {
  if (state.refreshInFlight) return;
  const page=state.page;
  await refresh(Boolean(forceProbe) && page==='overview');
  if (page==='files' && state.page==='files') await Promise.all([loadLocalFiles(),loadFiles()]);
  if (page==='logs' && state.page==='logs') await loadLogs();
}
async function handleAction(el) {
  const a=el.dataset.action, name=el.dataset.name;
  try {
    if(a==='new')openNew();
    else if(a==='sessions')go('sessions');
    else if(a==='choose')selectSession(name);
    else if(a==='colab-open')await openInColab(name);
    else if(a==='stop'||a==='restart')confirmSession(a,name);
    else if(a==='drive-stage-selected')stageFromWsl(state.multiLocal);
    else if(a==='choose-folder')chooseBrowserFolder();
    else if(a==='upload-computer')uploadFile('wsl');
    else if(a==='file-root'){state.filePath=el.dataset.path;state.remoteSelected='';state.files=[];render();await loadFiles();}
    else if(a==='file-up'){if(!['/content',driveRoot()].includes(state.filePath)){state.filePath=state.filePath.split('/').slice(0,-1).join('/')||'/content';state.remoteSelected='';state.files=[];render();await loadFiles();}}
    else if(a==='file-open'||a==='remote-open')remoteNavigate(name,el.dataset.dir==='true');
    else if(a==='local-open')localNavigate(name,el.dataset.dir==='true');
    else if(a==='local-up'){if(state.localPath&&state.localPath!==state.localRoot){state.localPath=state.localPath.split('/').slice(0,-1).join('/');state.localSelected='';await loadLocalFiles();}}
    else if(a==='usage-history')await openUsageHistory();
    else if(a==='open-console')await launchConsole();
    else if(a==='open-wsl')await launchLocalShell();
    else if(a==='start-training')openTraining();
    else if(a==='check-monitor')await checkMonitor();
    else if(a==='rebuild')rebuildSession();
    else if(['snapshot','restore','bootstrap-script'].includes(a))await environmentAction(a);
    else if(a==='files-refresh')await refreshCurrentPage();
    else if(a==='drive-check')await driveCheck();
    else if(a==='drive-mount')driveMount();
    else if(a==='drive-watch-status') {const d=await api('/api/drive/watch?drive_mode=custom');modal('自动挂载监控', `<pre class="output">${html(d.text)}</pre>`, '关闭');}
    else if(a==='drive-watch-start'||a==='drive-watch-stop') {
      const start=a==='drive-watch-start';
      modal(start?'开启自动挂载':'停止自动挂载', start ? '<p>自动监控将检查新会话并可能把 rclone OAuth 配置传入 Colab VM。只在信任运行环境时开启。</p>' : '<p>停止 WSL 中的自动挂载监控，不会卸载已挂载的网盘。</p>', start?'确认开启':'确认停止', async()=>{const d=await postAction(start?'/api/drive/watch-start':'/api/drive/watch-stop',{drive_mode:'custom'});alertToast(d.message);await loadWatcher();});
    }
    else if(a==='logs-refresh')await refreshCurrentPage();
    else if(a==='install-font'){
      const target = $('#modal-root [data-action="install-font"]');
      if (target) target.disabled = true;
      try {
        const result = await api('/api/font/install', {method:'POST', json:{}});
        if (!result.font_installed) throw new Error(t('字体安装失败'));
        state.fontInstalled = true;
        alertToast(t('字体安装成功，即将刷新页面'));
        window.location.reload();
      } catch(e) {
        if (target) target.disabled = false;
        throw e;
      }
    }
    else if(a==='modal-close')closeModal();
    else if(a==='backdrop' && el.dataset.allowClose === 'true')closeModal();
  } catch(e){alertToast(e.message,true);}
}
// File Explorer: native right click, internal clipboard and direct pane-to-pane drag.
// No commands are sent to a shell. The server validates every path.
let fileContext = null;
function closeFileMenu(){document.getElementById('file-context-menu')?.remove();fileContext=null;}
function fileContextMenu(event,side,name='',isDir=false){
  event.preventDefault(); closeFileMenu();
  if(!['local','remote'].includes(side))return;
  const hasEntry=Boolean(name);
  fileContext={side,name,isDir,source_dir:side==='local'?state.localPath:state.filePath};
  const ready=side==='local'||Boolean(current());
  const entries=[];
  if(hasEntry&&isDir)entries.push(['open','打开文件夹']);
  if(hasEntry&&isDir&&side==='remote')entries.push(['copy','复制到其他目录'],['cut','剪切到其他目录']);
  if(side==='local'&&hasEntry)entries.push(['stage-drive','上传到 Drive']);
  if(hasEntry&&!isDir){entries.push(['copy','复制'],['cut','剪切'],['download','下载到电脑']);}
  if(!hasEntry||isDir)entries.push(['paste','粘贴']);
  if(!hasEntry){entries.push(['upload','从电脑上传'],['mkdir','新建文件夹']);}
  if(hasEntry){entries.push(['rename','重命名'],['delete','删除']);}
  const menu=document.createElement('div');menu.className='file-context-menu';menu.id='file-context-menu';menu.setAttribute('role','menu');
  for(const [action,label] of entries){
    const button=document.createElement('button');button.type='button';button.setAttribute('role','menuitem');button.dataset.fileCommand=action;
    const unavailable=!ready || (action==='paste'&&!state.fileClipboard) || (isDir&&side==='remote'&&['rename','delete'].includes(action));
    button.disabled=unavailable;button.textContent=t(label);menu.append(button);
  }
  document.body.append(menu);
  const rect=menu.getBoundingClientRect();menu.style.left=Math.max(8,Math.min(event.clientX,window.innerWidth-rect.width-8))+'px';menu.style.top=Math.max(8,Math.min(event.clientY,window.innerHeight-rect.height-8))+'px';
  menu.focus?.();
}
function selectMultiEntry(side,name,shift=false){
  const key=side==='local'?'multiLocal':'multiRemote';
  const entries=side==='local'?state.localFiles:state.files;
  if(shift&&state.fileAnchor?.side===side){
    const a=entries.findIndex(x=>x.name===state.fileAnchor.name), b=entries.findIndex(x=>x.name===name);
    if(a>=0&&b>=0)state[key]=[...new Set([...state[key],...entries.slice(Math.min(a,b),Math.max(a,b)+1).map(x=>x.name)])];
  }else{
    state[key]=state[key].includes(name)?state[key].filter(x=>x!==name):[...state[key],name];
    state.fileAnchor={side,name};
  }
  render();
}
function showTransferStatus(jobId){
  const node=document.createElement('div');node.className='transfer-progress transfer-job';node.innerHTML=`<span class="job-label">Drive · 准备中</span><div class="track"><span class="job-fill" style="width:0%"></span></div>`;
  $('#toast-region').append(node);
  const timer=setInterval(async()=>{
    try{
      const data=await api('/api/transfers');const job=data.jobs.find(x=>x.id===jobId);
      if(!job){clearInterval(timer);node.remove();return;}
      $('.job-label',node).textContent=`${job.current||job.title||'Drive'} · ${job.percent}%`;
      $('.job-fill',node).style.width=`${job.percent}%`;
      if(['done','failed'].includes(job.state)){
        clearInterval(timer);
        node.remove();
        if(job.state==='done')alertToast(job.message);
        else modal('传输未完成',`<p>${html(job.message)}</p><p class="cache-note">重试时 rclone 会跳过已经完整且未变化的文件；单个文件不能保证从断开的字节位置继续。</p>`,'重试',async()=>{
          const result=await postAction('/api/transfers/retry',{job_id:jobId});showTransferStatus(result.job.id);
        });
        if(state.page==='files'){loadLocalFiles();if(current())loadFiles();}
      }
    }catch(e){clearInterval(timer);node.remove();alertToast(e.message,true);}
  },1500);
}
async function stageFromWsl(names,directory=state.localPath){
  names=[...new Set(names||[])];
  if(!names.length){alertToast('先选择 WSL 中的文件或文件夹');return;}
  if(state.settings.driveMode!=='custom'){
    modal('Drive 中转', '<p>当前是官方挂载模式。直接从 WSL 上传大文件需要独立配置 rclone；本功能现在支持自定义 rclone 模式。</p>','了解');return;
  }
  if(state.demo){alertToast('演示模式不能传输文件',true);return;}
  try{
    const plan=await postAction('/api/transfers/plan',{directory,names});
    const gib=(plan.bytes/1024**3).toFixed(2);
    modal('上传到 Drive',`<p>${names.length} 项 · ${gib} GiB${plan.over_1gb?' · 推荐中转':''}</p>
      <div class="field"><label>完成上传后</label><div class="chip-group" id="stage-mode"><button class="chip" data-stage-mode="drive" aria-pressed="true">保留在 Drive</button><button class="chip" data-stage-mode="drive_and_colab" aria-pressed="false" ${current()?'':'disabled'}>同时复制到 Colab</button></div></div>
      `,'开始',async()=>{
      const mode=$('[data-stage-mode][aria-pressed="true"]')?.dataset.stageMode||'drive';
      const r=await postAction('/api/transfers/start',{directory,names,mode,drive_mode:state.settings.driveMode,
        session:state.selected,endpoint:state.endpoint,dest_dir:state.filePath.startsWith(driveRoot())?'/content':state.filePath});
      showTransferStatus(r.job.id);
    });
  }catch(e){alertToast(e.message,true);}
}
function chooseBrowserFolder(){
  const input=document.createElement('input');input.type='file';input.multiple=true;input.webkitdirectory=true;
  input.onchange=()=>chooseUpload([...input.files]);input.click();
}
async function directBrowserDrive(files){
  if(state.settings.driveMode!=='custom')throw new Error('大文件直传 Drive 需要在设置中启用自定义 rclone 模式');
  const jid=crypto.randomUUID().replaceAll('-','');
  const progress=document.createElement('div');progress.className='transfer-progress';progress.innerHTML='<span class="job-label">上传到 Drive</span><div class="track"><span class="job-fill"></span></div>';
  $('#toast-region').append(progress);
  try{
    for(let i=0;i<files.length;i++){
      const file=files[i];
      await new Promise((resolve,reject)=>{
        const x=new XMLHttpRequest();
        const q=new URLSearchParams({drive_mode:'custom',name:file.name,relative:file.webkitRelativePath||file.name,job_id:jid});
        x.open('POST','/api/drive/stream?'+q);
        x.setRequestHeader('X-Colab-Client',clientToken);
        x.setRequestHeader('X-Colab-CSRF',csrf);
        x.setRequestHeader('Content-Type','application/octet-stream');
        x.upload.onprogress=e=>{
          if(e.lengthComputable){$('.job-fill',progress).style.width=`${100*(i+e.loaded/e.total)/files.length}%`;
            $('.job-label',progress).textContent=`${file.name} · ${Math.round(e.loaded/e.total*100)}% · 传送中`;}
        };
        x.upload.onload=()=>{$('.job-label',progress).textContent='正在等待 Drive 完成上传…';};
        x.onload=()=>{let d={};try{d=JSON.parse(x.responseText)}catch{}
          if(x.status>=200&&x.status<300)resolve(d);else reject(new Error(d.error||'Drive 上传失败'));};
        x.onerror=()=>reject(new Error('浏览器连接中断；流式上传需要从头重试'));
        x.send(file);
      });
    }
    alertToast('已直接上传到 Drive（无需 WSL 本地暂存）');
    if(current()&&state.page==='files')loadFiles();
  }finally{progress.remove();}
}
function fileItem(side,name,isDir){return {side,name,isDir,dir:side==='local'?state.localPath:state.filePath,session:state.selected,endpoint:state.endpoint};}
function setFileClipboard(item,cut=false){if(item.isDir&&item.side==='local'){stageFromWsl([item.name],item.dir);return;}
  state.fileClipboard={...item,cut};}
async function fileManage(item,targetSide,targetDir,{move=false,destName=null,overwrite=false}={}){
  if(state.fileBusy){alertToast('已有文件操作进行中');return;}
  if(!item) throw new Error('请选择文件');
  if(item.isDir && !(item.side==='remote'&&targetSide==='remote')) throw new Error('文件夹目前只能在 Colab 与已挂载 Drive 之间复制；WSL 文件夹请选择上传 Drive');
  if(item.side==='remote' && (item.session!==state.selected||item.endpoint!==state.endpoint)) throw new Error('源会话已改变，请重新选择文件');
  if((item.side==='remote'||targetSide==='remote')&&!current())throw new Error('请先选择 Colab 会话');
  if(item.side==='remote'&&targetSide==='local'&&!overwrite&&!await confirmSheet('下载到 WSL','这会占用本地磁盘空间。确定继续吗？'))return;
  if(state.demo)throw new Error('演示模式不能修改真实文件');
  let retryOverwrite=false;state.fileBusy=true;const loading=document.createElement('div');loading.className='transfer-progress';loading.textContent=t('正在传输文件…');$('#toast-region').append(loading);
  try {
    const sessionFields=(item.side==='remote'||targetSide==='remote')?sessionData(state.selected):{};
    const result=await postAction('/api/files/manage',{...sessionFields,source:item.side,source_dir:item.dir,name:item.name,
      destination:targetSide,destination_dir:targetDir,move,overwrite,dest_name:destName});
    if(move&&state.fileClipboard?.name===item.name&&state.fileClipboard?.dir===item.dir)state.fileClipboard=null;
    if(state.page==='files')await Promise.all([loadLocalFiles(),current()?loadFiles():Promise.resolve()]);
  }catch(e){
    if(e.status===409&&!overwrite){
      retryOverwrite=true;
    } else throw e;
  } finally {state.fileBusy=false;loading.remove();}
  if(retryOverwrite && await confirmSheet('确认覆盖','目标同名文件已存在，是否覆盖？',true)) {
    return fileManage(item,targetSide,targetDir,{move,destName,overwrite:true});
  }
}
async function pasteFile(targetSide,targetDir){
  if(!state.fileClipboard){alertToast('请先复制或剪切文件');return;}
  const item=state.fileClipboard;
  return fileManage(item,targetSide,targetDir,{move:Boolean(item.cut)});
}
async function saveToBrowser(item){
  if(item.isDir)throw new Error('暂不支持在浏览器中下载文件夹');
  if(state.demo)throw new Error('演示模式不能下载文件');
  const url=item.side==='remote' ? '/api/files/download?'+params({path:item.dir+'/'+item.name}) : '/api/local/download?'+new URLSearchParams({directory:item.dir,name:item.name});
  const res=await fetch(url,{headers:authenticatedHeaders(),cache:'no-store'});
  if(!res.ok)throw new Error((await res.json()).error||'下载失败');
  const blob=await res.blob(),urlBlob=URL.createObjectURL(blob),a=document.createElement('a');
  a.href=urlBlob;a.download=item.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(urlBlob),30000);
}
function fileRename(item){
  modal('重命名',`<div class="field"><label>文件名称</label><input id="file-rename-input" value="${html(item.name)}" autocomplete="off"></div>`,'重命名',async()=>{
    const destName=$('#file-rename-input').value.trim();
    if(item.isDir)throw new Error('文件夹重命名尚未开放');
    await fileManage(item,item.side,item.dir,{move:true,destName});
  });
}
function fileDelete(item){
  modal('删除',`<p class="path-preview" data-no-translate>${html(item.dir+'/'+item.name)}</p>`,'删除',async()=>{
    if(state.demo)throw new Error('演示模式不可删除');
    if(item.side==='remote'){
      if(item.isDir)throw new Error('请先清空文件夹；暂不支持云端文件夹删除');
      await postAction('/api/files/delete',{...sessionData(state.selected),path:item.dir+'/'+item.name});
    }else await postAction('/api/local/delete',{directory:item.dir,name:item.name});
    alertToast('已删除');await Promise.all([loadLocalFiles(),current()?loadFiles():Promise.resolve()]);
  },true);
}
function makeDirectory(side,dir){
  modal('新建文件夹',`<div class="field"><label>文件夹名称</label><input id="new-folder-name" autocomplete="off"></div>`,'创建',async()=>{
    if(state.demo)throw new Error('演示模式不可创建文件夹');
    const name=$('#new-folder-name').value.trim();
    const sessionFields=side==='remote'?sessionData(state.selected):{};
    const result=await postAction('/api/files/folder',{...sessionFields,side,directory:dir,name});
    alertToast(result.message);await Promise.all([loadLocalFiles(),current()?loadFiles():Promise.resolve()]);
  });
}
async function runFileCommand(command,item){
  if(!item)return;
  if(command==='stage-drive')return stageFromWsl((state.multiLocal.includes(item.name)?state.multiLocal:[item.name]),item.dir);
  if(command==='open')return item.side==='local'?localNavigate(item.name,true):remoteNavigate(item.name,true);
  if(command==='copy'||command==='cut')return setFileClipboard(item,command==='cut');
  if(command==='paste')return pasteFile(item.side,item.isDir?item.dir+'/'+item.name:item.dir);
  if(command==='upload')return uploadFile(item.side==='local'?'wsl':'remote');
  if(command==='mkdir')return makeDirectory(item.side,item.dir);
  if(command==='download')return saveToBrowser(item);
  if(command==='rename')return fileRename(item);
  if(command==='delete')return fileDelete(item);
}
document.addEventListener('contextmenu',event=>{
  if(state.page!=='files')return;
  const row=event.target.closest('.explorer-row[data-side]');
  if(row){const side=row.dataset.side;state.activePane=side;fileContextMenu(event,side,row.dataset.name,row.dataset.dir==='true');return;}
  const pane=event.target.closest('.explorer-pane[data-side]');
  if(pane){state.activePane=pane.dataset.side;fileContextMenu(event,pane.dataset.side);}
});
document.addEventListener('click',event=>{
  const action=event.target.closest('#file-context-menu [data-file-command]');
  if(action){const item=fileContext?{side:fileContext.side,name:fileContext.name,isDir:fileContext.isDir,dir:fileContext.source_dir,session:state.selected,endpoint:state.endpoint}:null;
    const command=action.dataset.fileCommand;closeFileMenu();Promise.resolve(runFileCommand(command,item)).catch(e=>alertToast(e.message,true));return;}
  if(!event.target.closest('#file-context-menu'))closeFileMenu();
});
document.addEventListener('dragstart',event=>{
  if(state.page!=='files')return;
  const row=event.target.closest('.explorer-row[data-side]');if(!row)return;
  const item=fileItem(row.dataset.side,row.dataset.name,row.dataset.dir==='true');
  const selected=item.side==='local'?state.multiLocal:state.multiRemote;
  const names=selected.includes(item.name)?selected:[item.name];
  event.dataTransfer.effectAllowed='copy';event.dataTransfer.setData('application/x-colab-control-entry',JSON.stringify({...item,names}));
  event.dataTransfer.setData('text/plain',item.name);
});
document.addEventListener('click',(event)=>{
  const hist=event.target.closest('[data-history-entry]');if(hist){selectUsageHistoryEntry(hist.dataset.historyEntry);return;}
  const tab=event.target.closest('[data-history-period]');if(tab){state.historyPeriod=tab.dataset.historyPeriod;state.historyPage=0;state.historyMonth=null;state.historyYear=null;loadUsageHistory();return;}
  const paging=event.target.closest('[data-history-page]');if(paging){const next=state.historyPage+(paging.dataset.historyPage==='next'?1:-1);if(next>=0&&next<(state.historyReport?.pages||1)){state.historyPage=next;loadUsageHistory();}return;}
  if(event.target.closest('[data-history-back]')){state.historyMonth=null;state.historyYear=null;state.historyPage=0;loadUsageHistory();return;}
  const chip=event.target.closest('[data-hardware]');
  if(chip){$$('[data-hardware]').forEach(x=>x.setAttribute('aria-pressed',x===chip?'true':'false'));updateHighRamChoice();return;}
  const toggle=event.target.closest('[data-stage-mode],[data-upload-choice],[data-language],[data-refresh],[data-gpu-refresh],[data-drive],[data-history-backup],[data-snapstore],[data-snapsource],[data-scriptsource]');if(toggle){const attr=['data-stage-mode','data-upload-choice','data-language','data-refresh','data-gpu-refresh','data-drive','data-history-backup','data-snapstore','data-snapsource','data-scriptsource'].find(key=>toggle.hasAttribute(key));$$(`[${attr}]`,toggle.parentElement).forEach(x=>x.setAttribute('aria-pressed',String(x===toggle)));if(attr==='data-scriptsource'){const inp=$('#bootstrap-path'),p=$('#env-project')?.value||state.selected;if(inp)inp.placeholder=toggle.dataset.scriptsource==='drive'?projectScriptPreview(driveRoot(),p):(state.localRoot||'~/projects')+'/'+p+'/scripts/bootstrap.py';}if(attr==='data-snapstore'||attr==='data-snapsource')updateProjectPathPreview();return;}
  if(event.target.closest('#session-trigger')){toggleSessionPicker();return;}
  const nav=event.target.closest('[data-page]');if(nav){go(nav.dataset.page);return;}
  const fileRow=event.target.closest('.explorer-row[data-side]');
  const activePane=event.target.closest('.explorer-pane[data-side]');
  if(activePane)state.activePane=activePane.dataset.side;
  if(fileRow&&(event.ctrlKey||event.metaKey||event.shiftKey)){
    event.preventDefault();selectMultiEntry(fileRow.dataset.side,fileRow.dataset.name,event.shiftKey);return;
  }
  const target=event.target.closest('[data-action]');if(target)handleAction(target);
});
document.addEventListener('keydown',(event)=>{
  if((event.key==='Enter'||event.key===' ') && event.target.matches('[data-history-entry]')){event.preventDefault();selectUsageHistoryEntry(event.target.dataset.historyEntry);return;}
  if((event.key==='Enter'||event.key===' ') && event.target.matches('[data-action=usage-history]')){event.preventDefault();openUsageHistory();return;}
  if(event.key==='Escape'){
    event.preventDefault();
    if($('#modal-root').childElementCount){closeModal();return;}
    if(document.getElementById('file-context-menu')){closeFileMenu();return;}
    if(!$('#session-menu').hidden){closeSessionPicker();$('#session-trigger').focus();return;}
    // On a normal web page, Escape only dismisses transient UI.
    // Close the browser tab/window to leave; never stop the server here.
  }
});
document.addEventListener('click',event=>{if(!event.target.closest('#session-picker'))closeSessionPicker();});
$('#session-picker').addEventListener('keydown',e=>{const options=$$('.session-option', $('#session-menu'));if(!options.length)return;if(['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();if($('#session-menu').hidden){toggleSessionPicker(true);return;}const i=options.indexOf(document.activeElement);options[(i+(e.key==='ArrowDown'?1:-1)+options.length)%options.length].focus();}else if(e.key==='Enter' && document.activeElement?.classList.contains('session-option')){selectSession(document.activeElement.dataset.name);closeSessionPicker();$('#session-trigger').focus();}});
$('#refresh').addEventListener('click',()=>refreshCurrentPage(true));
document.addEventListener('input',(event)=>{if(event.target?.id==='env-project')updateProjectPathPreview();});
function updateProjectPathPreview() {
  const p=$('#env-project')?.value?.trim()||state.selected;
  const node=$('#env-path-preview');if(!node)return;
  const useWsl=($('[data-snapstore="wsl"][aria-pressed="true"]')||$('[data-snapsource="wsl"][aria-pressed="true"]'));
  node.textContent=useWsl ? (state.localRoot||'~/projects')+'/'+p+'/requirements.txt' : projectPreview(driveRoot(),p);
}
// Browser directory drops: recursively enumerate entries without writing any file
// to WSL first.  Chromium exposes FileSystemEntry for Windows Explorer folders.
async function droppedBrowserFiles(dataTransfer){
  const entries=[...(dataTransfer?.items||[])].map(i=>i.webkitGetAsEntry?.()).filter(Boolean);
  if(!entries.some(e=>e.isDirectory))return [...(dataTransfer?.files||[])];
  const files=[];
  async function visit(entry,prefix='',depth=0){
    if(depth>20||files.length>10000)throw new Error('文件夹过大，请分批上传');
    if(entry.name.startsWith('.')||['.','..'].includes(entry.name))throw new Error('不传输隐藏文件或特殊目录');
    if(entry.isFile){
      const f=await new Promise((resolve,reject)=>entry.file(resolve,reject));
      Object.defineProperty(f,'webkitRelativePath',{configurable:true,value:prefix+f.name});
      files.push(f);return;
    }
    if(entry.isDirectory){
      const reader=entry.createReader();
      while(true){
        const page=await new Promise((resolve,reject)=>reader.readEntries(resolve,reject));
        if(!page.length)break;
        for(const child of page)await visit(child,prefix+entry.name+'/',depth+1);
      }
    }
  }
  for(const entry of entries)await visit(entry);
  return files;
}
// Dragging internal rows means copy; external files are uploaded.
document.addEventListener('dragover',event=>{
  if(state.page!=='files')return;
  const types=[...(event.dataTransfer?.types||[])];
  if(!types.includes('Files')&&!types.includes('application/x-colab-control-entry'))return;
  event.preventDefault();event.dataTransfer.dropEffect='copy';
  $$('.drop-zone').forEach(n=>n.classList.toggle('drag-over',n===event.target.closest('.drop-zone')));
});
document.addEventListener('dragleave',event=>{if(!event.relatedTarget)$$('.drop-zone').forEach(n=>n.classList.remove('drag-over'));});
document.addEventListener('drop',event=>{
  if(state.page!=='files')return;
  const pane=event.target.closest('.drop-zone');
  if(!pane)return;
  event.preventDefault();$$('.drop-zone').forEach(n=>n.classList.remove('drag-over'));
  const target=pane.dataset.dropTarget, side=target==='wsl'?'local':'remote';state.activePane=side;
  const row=event.target.closest('.explorer-row[data-side]');
  const folder=row?.dataset.dir==='true'?row.dataset.name:null;
  const directory=(side==='local'?state.localPath:state.filePath)+(folder?'/'+folder:'');
  const raw=event.dataTransfer.getData('application/x-colab-control-entry');
  if(raw){try{const item=JSON.parse(raw);
    if(item.side==='local'&&side==='remote'&&(item.isDir||item.names?.length>1||item.names?.some(n=>state.localFiles.find(f=>f.name===n)?.is_dir||Number(state.localFiles.find(f=>f.name===n)?.size)>1024**3))){
      stageFromWsl(item.names||[item.name],item.dir);return;
    }
    fileManage(item,side,directory).catch(e=>{
      if(item.side==='local'&&side==='remote'&&String(e.message).includes('128 MB'))stageFromWsl(item.names||[item.name],item.dir);
      else alertToast(e.message,true);
    });
  }catch(e){alertToast(e.message,true);}return;}
  if(event.dataTransfer?.items?.length||event.dataTransfer?.files?.length){
    droppedBrowserFiles(event.dataTransfer).then(files=>uploadBrowserFiles(files,target,directory))
      .catch(e=>alertToast(e.message,true));
  }
});
document.addEventListener('paste',event=>{
  if(state.page!=='files'||event.target.closest('input,textarea,[contenteditable]'))return;
  const files=[...(event.clipboardData?.files||[])];
  if(files.length){event.preventDefault();chooseUpload(files);return;}
  if(state.fileClipboard){event.preventDefault();const side=state.activePane;pasteFile(side,side==='local'?state.localPath:state.filePath).catch(e=>alertToast(e.message,true));}
});
document.addEventListener('keydown',event=>{
  if(state.page!=='files'||event.target.closest('input,textarea,[contenteditable]'))return;
  const cmd=event.ctrlKey||event.metaKey;
  if(!cmd)return;
  const side=state.activePane;
  const name=side==='local'?state.localSelected:state.remoteSelected;
  if((event.key.toLowerCase()==='c'||event.key.toLowerCase()==='x')&&name){event.preventDefault();setFileClipboard(fileItem(side,name,false),event.key.toLowerCase()==='x');}
  if(event.key.toLowerCase()==='v' && state.fileClipboard){event.preventDefault();pasteFile(side,side==='local'?state.localPath:state.filePath).catch(e=>alertToast(e.message,true));}

});
$('#settings').addEventListener('click',settingsModal);
$('#theme-toggle').addEventListener('click', () => {
  applyTheme(state.settings.theme === 'dark' ? 'light' : 'dark');
  saveSettings();
});
$('#mobile-menu').addEventListener('click',()=>$('.sidebar').classList.toggle('open'));
(async function bootstrap(){
  try {
    const saved = JSON.parse(localStorage.getItem('colab-control-settings')||'{}');
    if([10,20,60].includes(saved.refresh))state.settings.refresh=saved.refresh;
    if([3,5,10].includes(saved.gpuRefresh))state.settings.gpuRefresh=saved.gpuRefresh;
    if(['zh','en'].includes(saved.language))state.settings.language=saved.language;
    if(['dark','light'].includes(saved.theme))state.settings.theme=saved.theme;
    if(['official','custom'].includes(saved.driveMode))state.settings.driveMode=saved.driveMode;
  }catch{}
  applyTheme(state.settings.theme); applyLanguage(state.settings.language);
  try {
    await establishSession();
    const config=await api('/api/bootstrap');if(config.version)$('.side-version').textContent='v'+config.version;state.demo=!!config.demo;state.fontInstalled=!!config.font_installed;state.initialProject=config.wsl_project||'';
    if(config.saved_settings && Object.keys(config.saved_settings).length){
      Object.assign(state.settings,config.saved_settings);
      applyTheme(state.settings.theme);applyLanguage(state.settings.language);
      localStorage.setItem('colab-control-settings',JSON.stringify(state.settings));
    }
    if(!config.cli_available&&!config.demo)state.errors.cli='找不到 colab 命令，请确认在已安装官方 CLI 的 WSL 中启动';
    await refresh();restartTimers();restoreServerJobs();
  } catch(e) {state.errors.bootstrap=e.message;console.warn('初始化失败',e.message);render();}
})();
