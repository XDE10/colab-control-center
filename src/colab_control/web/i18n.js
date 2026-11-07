/* Interface translations only. Remote data, filenames and code remain untouched. */
'use strict';
(() => {
  const english = Object.freeze({
    '统计说明':'About the data','备份说明':'Backup details','按日':'Daily','按月':'Monthly','按年':'Yearly','月份':'Month','年份':'Year',
    '上一页':'Previous','下一页':'Next','共':'Total','条':'records','第':'Page','页':'page',
    '返回全部':'All periods','当前范围暂无记录':'No records in this period','时间粒度':'Time period',
    'CU 历史 Drive 备份':'CU history Drive backup','开启':'On','关闭':'Off',
    '仅在自定义 rclone 模式下，每日备份到 Drive；不会删除 WSL 数据。':'Daily backup with custom rclone. WSL data is never deleted.',
    'Drive 自动备份已关闭':'Drive backup off','切换到自定义 rclone 后可备份到 Drive':'Select custom rclone for Drive backup',
    'Drive 备份中':'Backing up to Drive','Drive 上次备份':'Last Drive backup',
    'Drive 尚未完成首次备份':'No completed Drive backup yet','最近备份失败':'Last backup failed',
    '查看历史':'View history','查看 CU 使用历史':'View CU history','CU 使用历史':'CU usage history','日期':'Date','会话数':'Sessions','实际运行':'Wall time','累计会话时长':'Total session time','CU 消耗':'CU used','峰值并行':'Peak concurrent','会话详情':'Session details','读取中…':'Loading…','读取历史失败':'Unable to load history','尚无使用历史':'No usage history yet','开始记录':'Recording since','每两分钟采样一次':'Sampled every 2 minutes','数据缺口':'Missing intervals','当天未观测到活动会话':'No active sessions observed','小时':'h','分钟':'min','关闭':'Close',
    '从开启本版本的记录服务后开始统计，过去的用量无法补算。':'Recording starts when this version runs. Earlier usage cannot be reconstructed.',
    'CU 为采样期间账户余额下降量；时长为估算，断线期间不补算。':'CU reflects observed balance decreases; durations are estimated and gaps are excluded.',
    '实际运行时间不重复计算并行会话，累计会话时长会累计各会话。':'Wall time counts parallel sessions once; total session time sums their durations.',
    'GPU 监控间隔':'GPU monitoring interval',
    '自动挂载':'Auto-mount',
    '从电脑上传文件':'Upload files from computer',
    '从电脑选择文件夹':'Choose computer folder',
    '当前网盘':'Selected Drive',
    '文件夹名称':'Folder name',
    '文件名称':'File name',
    '新硬件':'New hardware',
    '输入会话名以确认释放':'Type session name to confirm',
    '已确认重要文件保存完毕':'I have saved my files',
    '停止并重建':'Stop and rebuild',
    '同时复制到 Colab':'Also copy to Colab',
    '保留在 Drive':'Keep in Drive',
    '完成上传后':'After upload',
    '开始上传':'Start upload',
    '文件传输':'File transfer',
    '传输未完成':'Transfer incomplete',
    '重试':'Retry',
    '开始传输':'Start transfer',
    '重命名':'Rename',
    '上传位置':'Upload destination',
    '新建文件夹':'New folder',
    '目标同名文件已存在，是否覆盖？':'Destination already exists. Overwrite?',
    '项目根目录已有 requirements.txt，确定覆盖吗？':'Project requirements.txt exists. Overwrite?',
    '确认覆盖':'Confirm overwrite',
    '覆盖环境快照':'Overwrite snapshot',
    '右键打开文件菜单':'Right-click for file actions',
    '点击切换此会话':'Click to select this session',
    '上传到 Drive':'Upload to Drive',
    '正在等待采样':'Waiting for GPU sample',
    '在 Ubuntu 中启动':'Start in Ubuntu',
    '下载到 WSL':'Download to WSL',
    '保存到 WSL':'Save to WSL',
    '复制到 WSL':'Copy to WSL',
    '复制到 Colab':'Copy to Colab',
    '剪切到其他目录':'Cut to another folder',
    '复制到其他目录':'Copy to another folder',
    '从电脑上传':'Upload from computer',
    '检查网盘':'Check Drive',
    '挂载云盘':'Mount Drive',
    '挂载状态':'Mount status',
    '文件夹重命名尚未开放':'Folder rename is not supported yet',
    '训练脚本':'Training script',
    '训练脚本启动前还会校验两次采样':'Two samples required before training',
    '完成':'Done',
    '进行中':'In progress',
    '已完成':'Completed',
    '立即刷新':'Refresh',
    '自动挂载监控':'Auto-mount monitor',
    '启动监控':'Start watcher',
    '停止监控':'Stop watcher',
    '查看状态':'View status',
    '确认开启':'Confirm enable',
    '确认停止':'Confirm stop',
    '选择上传目标':'Choose upload destination',
    '等待采样':'Waiting for sample',
    '云端文件':'Cloud files',
    '本地':'Local',
    '云端':'Cloud',
    '暂无文件':'No files',
    '暂无记录':'No records',
    '文件夹过大，请分批上传':'Folder too large; upload in batches',
    '上传网络错误':'Upload network error',
    '监控尚未就绪':'Monitor not ready',
    '监控检查失败':'Monitor check failed',
    '演示模式不可删除':'Demo mode is read-only',
    '演示模式不可创建文件夹':'Demo mode is read-only',
    '请先复制或剪切文件':'Copy or cut a file first',
    '当前没有云端会话':'No active cloud session',
    '已有文件操作进行中':'Another file operation is running',
    '显存接近上限 · 注意 OOM':'VRAM near capacity · OOM risk',
    '这会占用本地磁盘空间。确定继续吗？':'This uses local disk space. Continue?',
    '原件保留在 Drive':'Source remains in Drive',
    '切换会话':'Switch session',
    '挂载自定义 Google Drive':'Mount custom Google Drive',
    '传输中':'Transferring',
    '处理完成':'Completed',
    '开始':'Start',
    '新建':'Create',
    '检查监控':'Check monitor',
    '项目':'Project',
    '准备中':'Preparing',
    '错误':'Error',
    '目标已有':'Destination exists',
    '复制完成':'Copy completed',
    '移动完成':'Move completed',
    '文件已存在':'File already exists',
    '请先选择 Colab 会话':'Select a Colab session first',
    '远程文件已存在，未执行覆盖':'Remote file exists; not overwritten',
    '主导航':'Main navigation','页面':'Pages','菜单':'Menu','环境管理':'Environment management','进行中':'Running','已完成':'Completed','确认覆盖':'Confirm overwrite','上传到 Drive':'Upload to Drive','从电脑上传文件':'Upload from computer','从电脑选择文件夹':'Select folder from computer','高内存 High-RAM':'High memory High-RAM','监控不可用 / 数据已过期':'Monitoring stale or unavailable',
    '网盘挂载方式':'Drive integration', '官方挂载':'Official Drive', '自定义 rclone':'Custom rclone',
    '官方 Google Drive':'Official Google Drive', '运行环境':'Runtime tools', '连接会话后可使用以下功能':'Connect a session to use runtime tools',
    '项目名称':'Project name','WSL 项目':'WSL project','当前网盘':'Selected Drive',
    '项目启动脚本':'Project bootstrap script','脚本所在位置':'Script location',
    '脚本路径（留空则使用项目默认位置）':'Script path (blank uses project default)',
    '保存环境快照':'Save environment snapshot','快照来源':'Snapshot source',
    '环境快照':'Environment snapshot', '恢复环境':'Restore environment', '启动脚本':'Start script',
    '训练监控':'Training monitor', '检查监控':'Check monitoring', '开始训练':'Start training', '启动训练':'Start training', '监控正常 · 训练前复检':'Monitoring live · verified before start', '监控准备中 · 禁止启动训练':'Monitoring initializing · training blocked', '监控不可用 / 数据已过期':'Monitoring unavailable / stale', '训练脚本启动前还会校验两次采样':'Two fresh samples required before running',
    '复制':'Copy','剪切':'Cut','粘贴':'Paste','下载到电脑':'Download','新建文件夹':'New folder','重命名':'Rename','打开文件夹':'Open folder','删除':'Delete','从电脑上传':'Upload from computer','监控正常':'Monitoring live','等待监控':'Waiting for monitoring','个':'active','Colab 终端':'Colab console','Ubuntu 终端':'Ubuntu terminal','正在传输文件…':'Transferring file…',
    '切换 GPU':'Change GPU', '打开 Ubuntu 终端':'Open Ubuntu terminal', '进入 Colab 终端':'Open Colab console',
    'WSL 本地':'Local WSL', 'Colab 云端':'Colab runtime', '连接会话后浏览云端文件':'Connect a session to browse remote files',
    '暂无日志':'No logs', '最近活动':'Recent activity', '刷新频率':'Refresh interval', '安装字体':'Install font',

    '自定义网盘 · 自动挂载':'Custom Drive · Auto-mount', '检查网盘':'Check Drive', '挂载':'Mount',
    '官方 Google Drive 挂载':'Mount official Google Drive', '打开终端':'Open terminal',
    '总览':'Overview','会话':'Sessions','文件':'Files','日志':'Logs','终端':'Terminal',
    '正在连接':'Connecting','本地连接':'Connected locally','连接异常':'Connection issue',
    '演示模式':'Demo mode','暂无会话':'No sessions',
    '当前会话':'Current session','选择会话':'Select session','新建会话':'New session',
    '立即刷新':'Refresh now','设置':'Settings','切换到浅色模式':'Switch to light mode','切换到深色模式':'Switch to dark mode',
    '工作台':'Workspace','管理你的 Colab 计算资源':'Manage your Colab compute resources',
    '部分信息暂不可用。你可以点击右上角的刷新图标重试。':'Some data is unavailable. Use refresh to try again.',
    '当前硬件':'Current hardware','已分配':'Allocated','未连接':'Disconnected',
    '已连接':'Connected','未管理':'Unmanaged','空闲':'Idle','运行中':'Running','已过期':'Expired','未知':'Unknown','标准':'Standard','高内存':'High RAM', '高系统内存':'High system memory',
    'GPU 使用率':'GPU utilization','显存占用':'GPU memory',
    '计算单元余额':'Compute units','消耗速率':'Usage rate','活动分配':'Active allocations',
    'CPU 使用率':'CPU utilization','系统内存':'System memory','磁盘':'Disk',
    '查看全部':'View all','还没有活动会话':'No active sessions',
    '新建一个 CPU 或 GPU 会话，即可开始使用。':'Create a CPU or GPU session to get started.',
    '所有已分配运行环境':'Your allocated runtimes',
    '名称':'Name','硬件':'Hardware','规格':'Memory profile','状态':'Status',
    '暂无活动会话':'No active sessions','创建会话后会自动显示在这里。':'New sessions will appear here.',
    '在 Colab 中打开':'Open in Colab', '打开 Colab':'Open Colab', '重启内核':'Restart kernel',
    '停止会话':'Stop session','选择此会话':'Select session',
    '尚未选择会话':'No session selected',
    '选择一个会话后，可浏览 /content 和个人 Google Drive。':'Select a session to browse /content and your Drive.',
    '上传':'Upload','下载':'Download','刷新':'Refresh','运行空间':'Runtime files','我的网盘':'My Drive',
    '检查挂载':'Check mount','挂载网盘':'Mount Drive','上一级':'Parent folder',
    '目录为空':'This folder is empty','尚无文件':'No files',
    '删除文件':'Delete file','删除':'Delete',
    '代码与日志':'Code & logs','在当前会话运行 Python':'Run Python in the selected runtime',
    '更新日志':'Refresh logs','运行代码':'Run code','运行':'Run','输出 / 历史':'Output / history',
    '尚无记录':'No activity yet','请先创建或选择一个会话。':'Create or select a session first.',
    '完整远程终端':'Remote terminal',
    '浏览器内无法直接模拟原生交互式 Console。请在 WSL 使用 colab console -s 会话名。':'For a fully interactive console, use colab console -s NAME in WSL.',
    '复制命令':'Copy command','关闭':'Close','取消':'Cancel','确定':'Confirm',
    '处理中…':'Working…','演示模式仅供浏览，不能修改真实会话':'Demo mode is read-only.',
    '会话名称':'Session name','例如 research-01':'e.g. research-01','选择硬件':'Hardware',
    '硬件是否能分配，取决于你的账号和 Colab 当前容量。':'Availability depends on your plan and current capacity.',
    '创建':'Create','请填写合法的会话名称':'Enter a valid session name.',
    '找不到选中的会话':'The selected session was not found.','请先选择会话':'Select a session first.',
    '运行环境将被释放。请先确认 /content 中的重要文件已保存到 Drive。':'This will release the runtime. Save important /content files to Drive first.',
    '当前内核中的变量会丢失，正在运行的代码会中断。':'Kernel variables will be lost and running code interrupted.',
    '操作成功':'Action completed','确定删除以下远程文件吗？此操作可能无法撤销。':'Delete this remote file? This may be irreversible.',
    '演示模式不能下载文件':'Downloads are disabled in demo mode.',
    '下载失败':'Download failed','演示模式不能上传':'Uploads are disabled in demo mode.',
    '上传成功':'Upload complete','上传失败':'Upload failed','会话已创建':'Session created','会话已停止':'Session stopped','内核已重启':'Kernel restarted','文件已删除':'File deleted',
    'Web 上传单文件最大 128 MB，请使用 colab upload':'Web uploads are limited to 128 MB per file; use colab upload.',
    '文件已存在':'File exists','覆盖上传':'Overwrite','Drive 挂载状态':'Drive mount status',
    '挂载个人 Google Drive':'Mount personal Google Drive',
    '将通过你已经安装的 colab-drive v1.2 将个人网盘挂载到 /content/mydrive。':'This uses your existing colab-drive v1.2 to mount Drive at /content/mydrive.',
    '注意：这可能会把你自己的 rclone OAuth 配置上传到 Colab VM。请确认信任该运行环境。':'Note: your rclone OAuth credentials may be uploaded to the Colab VM. Only continue if you trust it.',
    '确认挂载':'Mount Drive',
    '远程资源采样':'Remote metrics','自动读取 GPU、显存和内存。忙碌时跳过。':'Read GPU, VRAM and RAM automatically; skip busy runtimes.',
    '自动刷新间隔':'Refresh interval','10 秒':'10 seconds','20 秒':'20 seconds','60 秒':'60 seconds',
    '界面语言':'Language', '中文':'中文','English':'English',
    '字体':'Typeface','下载字体':'Install font','字体安装失败':'Font installation failed','字体安装成功，即将刷新页面':'Font installed; reloading…','Anthropic Sans（本机已安装）':'Anthropic Sans (installed locally)',
    '系统回退字体（未安装 Anthropic Sans）':'System fallback (Anthropic Sans not installed)',
    '保存':'Save','请先输入 Python 代码':'Enter Python code first.',
    '演示模式不执行代码':'Code execution is disabled in demo mode.',
    '运行中…':'Running…','完成':'Completed','执行结束':'Execution complete',
    '命令已复制':'Command copied','退出控制台':'Exit dashboard',
    '关闭本地控制台服务？这不会停止你的 Colab GPU 会话。':'Stop the local dashboard server? Your Colab GPU sessions will keep running.',
    '退出':'Exit','控制台已退出':'Dashboard stopped','可以关闭此浏览器标签页。':'You can close this browser tab.',
    '找不到 colab 命令。请在已安装官方 CLI 的 WSL 中启动。':'The colab command was not found. Start this app from WSL with the official CLI installed.',
    '刷新失败':'Refresh failed','文件加载失败':'Failed to load files',
    '日志读取失败':'Failed to load logs','无法初始化':'Initialization failed',
    '目标目录已有':'The destination already contains','是否覆盖？':'Overwrite?',
    '保存环境快照':'Save environment snapshot',
    '保存位置':'Save to', '当前网盘':'Selected Drive', '仅 WSL':'WSL only',
    'WSL 副本':'WSL copy', '快照来源':'Snapshot source',
    '恢复':'Restore', '初始化脚本':'Initialization script',
    '脚本存储位置':'Script location', 'WSL 项目':'WSL project',
    '脚本绝对路径':'Absolute script path', '执行脚本':'Run script',
    '自定义 rclone · 已沿用设置':'Custom rclone · Using your settings',
    '官方 Google Drive · 已沿用设置':'Official Google Drive · Using your settings',
    '切换到此会话':'Switch to this session',
  });
  const originals = new WeakMap();
  const attrOriginals = new WeakMap();
  const locale = () => document.documentElement.lang === 'en' ? 'en' : 'zh';
  function convert(source, language = locale()) {
    if (language !== 'en') return source;
    const text = String(source);
    const normalized = text.trim();
    if (!normalized) return text;
    let translated = english[normalized];
    if (!translated) {
      let match;
      if ((match = normalized.match(/^选择 (.+)$/))) translated = `Select ${match[1]}`;
      else if ((match = normalized.match(/^打开 (.+)$/))) translated = `Open ${match[1]}`;
      else if ((match = normalized.match(/^重启 (.+) 内核$/))) translated = `Restart ${match[1]} kernel`;
      else if ((match = normalized.match(/^停止 (.+)$/))) translated = `Stop ${match[1]}`;
      else if ((match = normalized.match(/^目标目录已有 (.+)。是否覆盖？$/))) translated = `The destination already contains ${match[1]}. Overwrite?`;
      else if ((match = normalized.match(/^(.+?)([：:])(.+)$/)) && english[match[1]]) translated = `${english[match[1]]}: ${match[3]}`;
      else if ((match = normalized.match(/^(.+) · 已连接$/))) translated = `${match[1]} · Connected`;
    }
    if (!translated) return text;
    const lead = text.match(/^\s*/)?.[0] || '';
    const tail = text.match(/\s*$/)?.[0] || '';
    return lead + translated + tail;
  }
  function excluded(node) {
    const parent = node.parentElement;
    return !parent || !!parent.closest('script, style, svg, textarea, pre, code, [data-no-translate]');
  }
  function localize(root = document, language = locale()) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (excluded(node)) continue;
      const previous = originals.get(node);
      const source = previous && node.nodeValue === previous.rendered ? previous.source : node.nodeValue;
      const result = convert(source, language);
      originals.set(node, {source, rendered:result});
      if (node.nodeValue !== result) node.nodeValue = result;
    }
    const elements = [root, ...root.querySelectorAll?.('*') || []];
    for (const element of elements) {
      if (!(element instanceof Element) || element.closest('[data-no-translate]')) continue;
      let cached = attrOriginals.get(element) || {};
      for (const attr of ['title','aria-label','placeholder']) {
        if (!element.hasAttribute(attr)) continue;
        const current = element.getAttribute(attr);
        const previous = cached[attr];
        const source = previous && current === previous.rendered ? previous.source : current;
        const result = convert(source, language);
        cached[attr] = {source, rendered:result};
        if (result !== current) element.setAttribute(attr, result);
      }
      attrOriginals.set(element, cached);
    }
  }
  window.CCCi18n = {convert, localize, locale};
})();
