> **Source of truth:** GitHub private repository `XDE10/colab-control-center`; canonical WSL project directory `~/projects/colab-control-center`.
> First clone: `git clone https://github.com/XDE10/colab-control-center.git ~/projects/colab-control-center`.
> Update: `cd ~/projects/colab-control-center && git pull --ff-only origin main && pipx install --force .`.
> Keep CU history databases, Colab/Drive OAuth credentials, logs, runtime state, training files and model weights **out of Git**.

# Colab Control Center v0.4.23 — 桌面页面滚动与文件双栏对齐修复

针对 v0.4.22 的两项实测问题修复：

- 桌面布局中的 Grid/Flex 子元素之前被内容的最小高度撑出视口，`body` 又禁止页面滚动，导致「总览」等页面在小高度浏览器里被裁切。现在 `main-shell` 固定在可视高度内，`#main` 独立纵向滚动，顶部与左侧导航保持不变；进入不同页面时自动回到顶部。
- 「文件」页面左右两栏采用同一高度的路径/Drive 导航区；本地空目录和未连接云端的提示垂直居中对齐，已连接会话的文件列表行也对齐。云端 `/content` 根目录不再重复显示路径文字。
- 继续遵守全部滚动条不可见的要求，保留鼠标滚轮、触控板、PageDown、文件列表、日志和弹窗滚动。

验证：`python tests/verify_page_scroll_and_explorer_alignment_0423.py`（Chromium 实际 HTML/CSS/JS，覆盖 1380×640、1440×620、1366×768、1024×650、600×470、360×520 及文件三类状态）；`python tests/verify_hidden_scrollbars_0422.py`；`python -m pytest -q`。全为离线模拟测试，不会创建云端会话或消耗 CU。

## v0.4.22 — 隐藏全部滚动条，保留滚动功能

本版仅精修滚动条：主页面、设置及其他弹窗、文件双栏、日志、会话下拉列表和 CU 历史，滚动条全部隐藏。鼠标滚轮、触控板、触屏、键盘 PageDown，以及 CU 表格横向滚动保持可用。缩小窗口后仍可访问底部内容。未修改后端、会话安全、训练启动、文件传输和 CU 计算。

验收方式：`python tests/verify_hidden_scrollbars_0422.py` 使用模拟数据在 Chromium 中测试滚轮、PageDown、弹窗内滚动、文件列表、会话菜单、长日志和 CU 历史的双方向滚动，并生成 `previews/scroll-*.png`。不连接真实 Colab 或消耗 CU。

# Colab Control Center v0.4.21 — 视觉与状态修正

本版修复：CU 历史最后一列的右对齐、删除 CU 历史标题信息图标及说明、日志空状态统一使用日志图标、无有效选中会话时显示禁用的「开始训练」按钮。后台统计、终端、会话身份验证规则不变。

# Colab Control Center · v0.4.20

## v0.4.20 · 1000 轮 CPU/T4 离线压力测试与安全修复

- 1000 轮真实 localhost API + 状态模拟 CLI 测试，880 次模拟创建（730 CPU、150 T4）；不实际分配云端 GPU，不消耗 CU。
- 修复高风险边界：所有需要指定会话的远程 API 在缺少 `endpoint` 时一律拒绝，不再允许同名新 VM 被缺少身份字段的请求停止、重启或删除文件。
- 增加服务端回归测试。真实 Colab GPU/账号端到端操作仍需单独验收。
- 本版本不改变 v0.4.19 的视觉布局；原有 31 张页面截图仍适用。

## v0.4.19 · 会话按钮顺序与全界面截图

- 会话页面「运行环境」按钮靠右排列，严格从左到右：**环境管理 → Colab/Ubuntu 终端 → 开始训练**；当前有会话时，「开始训练」始终最右。无会话时维持 Ubuntu 终端入口，隐藏训练按钮。监控状态保留在左侧。
- 交付真实 HTML/CSS/JS 在 Chromium 中渲染的所有主页面及关键弹窗截图（使用模拟数据，未接入真实账号）；截图索引见 `previews/SCREENSHOTS.md`。
- 仅调整展示顺序与响应式布局；不修改终端、训练门禁及其他后端行为。

## v0.4.18 · 会话标题简化

- 删除“会话”大标题旁的来源说明图标，不再重复放置低频提示。
- 保留各会话的来源标签和悬停详细信息：创建/发现时间、WSL 设备标识及其证据局限。
- 不修改本地 CLI 来源匹配逻辑、终端入口和后台通知行为。


## v0.4.18 · 标题减法

- 移除「会话」大标题旁的 ⓘ 图标，不再在主标题旁展示解释性符号。来源说明仍可通过每条会话的来源标签查看。
- 保留「本控制台创建」「本机 CLI 记录」「来源未核实」标签与原有匹配逻辑，其他页面、通知规则与终端行为不变。

## v0.4.17 · 安静通知与会话来源（本地证据）

- 无会话、自动文件目录刷新失败、GPU 采样失败、页面恢复历史失败任务：不再反复弹右下角 Toast。文件列表读取错误保留在对应文件面板中；真正由用户发起的操作仍保留成功 / 失败反馈。
- 会话页显示「本控制台创建」「本机 CLI 记录」「来源未核实」。本地 CLI 证据从默认 `~/.config/colab-cli/history/<会话名>.jsonl` 的 `session_created` 事件读取，并要求名称和 VM endpoint 同时匹配。**它不能鉴定另一台设备是谁，更不能证明未知会话就是原号主创建**。
- 会话来源的本地记录保存在 `~/.config/colab-cli-control-center/session-origins.json`；随机设备标识保存在同目录 `device-id`，不读取硬件序列号、不修改或包装官方 `colab` 命令、不上传标识。此标识只说明安装实例，不能防篡改。
- 如果 CLI 使用自定义 `--config`、不同的 WSL 用户 / 分发版、历史被删改，或旧版本没有对应事件，来源可能显示「未核实」。同名 VM 重建后不继承旧来源。
- 本轮截图 `previews/07-session-origin-labels.png`、`08-empty-sessions-no-toasts.png`、`09-file-fail-inline-no-toast.png` 均为 **Chromium 离线模拟数据**，不是用户真实账号。
- 真实 WSL + Colab 的端到端来源核对、网络异常和 UI 功能验收仍需在安装后测试。

## v0.4.16 · 全站微文案精简

- CU 历史不再显示常驻「统计说明」。点击标题右侧的 ⓘ 可以查看统计依据、记录起始时间及 Drive 备份状态。
- 移除总览、会话、日志页与当前选中会话重复的辅助文字；保留训练门禁状态、文件路径、错误和安全确认。
- 设置中的 CU 历史备份规则移入标题旁信息图标；提高部分实际数据和日志的小字字号。
- 不修改 CU 统计、Drive 传输、Colab/Ubuntu 终端、认证及会话管理的后端行为。

---

## 原始说明（v0.4.15）

## v0.4.15：CU 历史弹窗视觉精简

- 「按日 / 按月 / 按年」改为 34px 轻量下划线标签，不再继承设置页 48px 胶囊按钮。
- 将 CU 统计依据、时间计算、记录起点与 Drive 备份状态集中在默认收起的「统计说明」中；需要时展开阅读。
- 单页不显示无效分页器，当天无活动会话时不再显示空的会话详情框。
- 调整统计表字号与层级；不改变 CU 采样、会话算法或终端入口。

## v0.4.14：长期 CU 历史、三级汇总、Drive 自动备份

- 点击首页「计算单元余额 → 查看历史」，可切换 **按日 / 按月 / 按年**；每页最多返回 30 条，使用 SQLite 的 `LIMIT/OFFSET` 查询，避免加载多年的全部日期。上一页/下一页可以一直查到最早记录。点击 **年份 → 月份 → 日期** 可以逐级展开，按日查看已观测的 GPU 会话、硬件和估算时长。
- 月 / 年汇总按**不同云端实例身份**去重计算会话数；累加各日的 CU 下降、实际活动时长、累计会话时长、采样缺口。并行会话的活动时长不重复计入“实际运行”。保留旧版 `GET /api/history?days=30` 兼容接口，新版采用 `GET /api/history?period=day|month|year&page=0&size=30`，支持 `month=YYYY-MM`（日视图）和 `year=YYYY`（月视图）。
- 自动备份 **默认开启，但仅在「自定义 rclone」网盘模式下生效**：运行中的 `colab-monitor` 每日尝试一次；先生成经 SQLite 在线备份与完整性校验的一致性快照，再使用 WSL 已配置的 `rclone` 上传到 `mydrive:ColabControl/backups/cu-history/`，保存 `latest.sqlite3` 和 `monthly/YYYY-MM.sqlite3`。月度副本每月只保留一个最新版本，不为每日创建无限多的文件。浏览器刷新或切换页面不影响备份线程；退出本地服务后不执行后台备份。
- 设置 →「CU 历史 Drive 备份」可以关闭；历史弹窗底部显示最近成功备份时间或最近错误。**普通官方 Drive 挂载不等于 WSL rclone 授权**；官方模式下仅保留 WSL 数据库，不会伪装已上传云盘。备份失败 30 分钟后在本地服务运行期间重试，失败不会阻塞 GPU 监控或 CU 采样。
- 依旧只采集**账号级余额变化和会话活动**，不记录历史 CU/h 速率，不强行分摊到单次会话，也不编造停机后的历史；不能将观察到的余额下降等同官方账单。

**备份恢复（需要时手动操作）**：先停止 `colab-monitor`，确认 WSL 中当前数据库的位置，再将远端 `mydrive:ColabControl/backups/cu-history/latest.sqlite3` 用 rclone 下载到单独的临时文件，先执行 `PRAGMA integrity_check`，最后备份旧数据库并替换。程序不会自动用云盘旧快照覆盖当前数据库，也不会删除真实 Drive 文件。跨电脑恢复请核实两个机器连接的是同一 rclone 账号，避免历史串账。

## v0.4.13：每日 CU 与会话使用历史

- 点击总览页的 **计算单元余额 / 查看历史**，展开最近 30 天的每日记录。每天显示：**活动过的不同 VM 实例数、实际经过的运行时长、所有会话累计时长、CU 消耗**。点击任一天可查看当日每个会话的名称、硬件、High-RAM 规格与估算运行时长。**不进行单会话 CU 分摊，也不保存历史 CU/h 速率。**
- 独立于浏览器页面，由运行中的 `colab-monitor` 本地服务约每 **120 秒**调用官方 `colab usage` 和 `colab sessions`。每日 CU 为连续、有效余额采样之间的**余额下降量**；余额增加另计，不能把充值或赠送误算成负消耗。
- 会话时长来自观察到的实例状态：相邻采样都出现的 VM 计完整区间，只在单侧出现的 VM 计半个区间。**并发 2 台 VM 各运行 1 小时＝实际经过 1 小时、累计会话时长 2 小时**（近似；受采样精度影响）。同名会话换 VM 会重新计数。
- 超过 6 分钟的采样缺口、CLI 错误及服务停止期间**不补造** CU/运行时长。首次升级当天以前的历史无法倒查；余额调整也会影响统计，**本功能并非 Google 官方账单**。
- SQLite 数据库仅保存每日汇总、当日每个 VM 的汇总及最后一次采样（不保存大规模逐分钟数据），默认路径为 `~/.local/share/colab-cli-control-center/usage-history.sqlite3`。这是很小的 WSL 本地状态文件，保证无需已启动的 GPU 或 Drive 挂载也能记录；v0.4.14 已加入自定义 rclone 模式下的每日 Drive 快照。
- 日期使用 **运行控制台的 WSL 本地时区**，建议确认 WSL 时区与自己希望核算的自然日一致；改变时区可能造成跨天汇总边界变化。GPU 的 3–5 秒监控不受 120 秒历史采样影响。


[中文](#中文使用指南) · [English](#english-quick-start)

一个**本地运行、默认深色、中文优先**的 Google Colab CLI Web 控制台。它调用当前 WSL 用户已经安装和登录的官方 `colab` 命令，不另建 Google 登录系统。全部 Python 后端和 Web 前端源码可审计；MIT 许可。第三方字体不包含在仓库或发布包中。

## 中文使用指南

## v0.4.12 · 训练终端去重与服务端后台任务（2026-11-06）

- **训练只复检一次**：网页 `/api/train/launch` 验证选中会话、状态和 WSL 项目脚本，随后立即请求打开独立的 Windows Terminal；由该终端中的 `colab-monitor train` 执行权威的两次 GPU/内存/磁盘采样。检查失败时严格禁止 `colab exec`。不再先在网页等一轮，再在终端等一轮。
- **校验 VM 身份**：调用方传入当前 VM endpoint 的 SHA-256 指纹，终端分别在预检前后检查是不是同一个会话实例。只传指纹，不暴露 endpoint 明文到命令行。命令可自行复制运行。
- **服务端长任务**：新建会话、重建 GPU、恢复依赖和初始化脚本改为由本地 HTTP 服务线程执行，浏览器只持有任务 ID 并查询 `queued/running/done/failed`。即使浏览器刷新/关闭，已经接受的任务仍在**原服务进程**内继续；重新打开同一服务地址可读取状态。不同会话和 WSL 本地文件操作仍不受长任务锁阻塞。
- **限制**：关闭/重启 `colab-monitor` **不会**保证任务继续或自动恢复；除 Drive 文件传输已有自己的重试机制外，本版后台任务不能取消或跨进程续传。没有虚假的进度百分比。执行破坏性任务期间不要关闭本地服务。
- **训练输出设计**：不做新的网页 Web Terminal。`开始训练` 会打开一个专用的 WSL 训练终端，`colab exec` 的 stdout/stderr 在那个终端显示；`Colab 终端` 使用 `colab console`，是**另一个远程 PTY**，不会自动复现独立 `colab exec` 的输出。网页「日志」仍为 CLI 活动记录，不是完整训练 stdout。

### 训练流程

```text
会话已分配 → GPU 独立监控采样运行 → 点击“开始训练”
             → 打开 WSL 训练终端 → 核对原 VM 身份
             → 连续两份新鲜监控采样通过 → 执行 colab exec -f 项目/train.py
             → 训练输出直接显示在训练终端
```

如果需要在终端关闭后复查 Loss 或 OOM 堆栈，应在项目自己的训练代码中写日志到 Drive（如 `/content/mydrive/.../train.log`）。当前 CLI 控制台**不会**自动存档所有交互式终端输出。

### 服务端任务 API（仅 localhost）

- `POST /api/jobs/start`：请求体 `{ "operation": "/api/environment/restore", "payload": { ... } }`，支持且仅支持上述四种长操作；使用与原同步 API 相同的约束与锁。
- `GET /api/jobs`：最多显示有限历史任务；`GET /api/jobs?id=<id>` 查询单个任务。任务状态保存在内存中，不存储云端凭据。
- 限制同时运行/排队任务数；工作失败保留简短错误信息，避免“弹窗已关闭就是成功”的误判。

## v0.4.11 · 安全与交互整改（2026-11-06）

本版本根据独立审查进行整改；以下内容是已经落地的实现，不等同于真实 Colab 端到端验收。

- **无会话本地文件操作**：重命名、复制和新建文件夹不再错误地要求会话信息；前端与后端均允许 WSL 本地独立操作。
- **云端覆盖**：解决覆盖确认后提前返回，以及 Colab 远端脚本拒绝覆盖的两层 Bug。仅允许明确覆盖普通文件，不覆盖目录或符号链接；先复制到同目录临时文件后原子替换。
- **后端并发**：取消覆盖整个服务的长时间全局锁；独立会话使用不等待的操作锁，其他会话与 WSL 文件功能可以响应。GPU 文件监控读取不因其他会话依赖恢复而串行排队。
- **下载安全**：远程文件下载到 WSL 前必须在 Colab 空闲内核中确认文件大小（128 MiB 上限）；无法获取大小或内核忙时拒绝下载，而不是先落地完整模型后报错。
- **跨端剪切**：WSL↔Colab 的文件剪切只有远端 SHA-256 与本地完全一致后才删除源文件。无法校验则保留源文件并报告失败。远端跨文件系统移动也先校验再删源；远端文件夹跨文件系统移动被阻止。
- **Drive 大文件预检**：WSL→Drive→Colab 的任务在启动前检查目标文件名冲突，完成上传后再次验证会话 endpoint；不会误将旧会话文件复制到新分配的 VM。
- **文件快捷键与确认**：引入持久 `activePane`，避免重绘后 Ctrl+C/V 操作错侧；替换原生 `window.confirm` 为应用内确认弹窗，修复覆盖重试。
- **界面精简**：删掉重复页眉与会话勾选按钮，主操作收敛成监控状态、开始训练、终端；低频设置收纳于环境管理。文件面板内收纳上传/选择文件夹入口，去除孤立操作栏；改善英文翻译与 TPU 名称识别。
- **长操作后台化**：创建会话、恢复环境、切换 GPU 等长请求关闭启动弹窗，在当前浏览器内保留状态任务卡片；监控与日志轮询不再因为提交长请求而停下。任务卡片**不是服务端持久任务队列**，关闭网页后无法查看该任务最终回执。
- **弹窗与通知**：设置等长弹窗固定头尾、中间可滚动；提示 Toast 单槽位，错误会显示更久；超细可见滚动条；版本号来自 `/api/bootstrap`。

限制：没有真实 Google Colab Pro+ 账号实测；未实现网页训练 stdout/stderr 真流式日志、Checkpoint 完整性证明、通用长任务取消、单文件字节级断点续传。`colab log` 依然只提供 CLI 日志，非训练 stdout。

## v0.4.9 · Drive 优先的大文件传输

本版新增的是**安全的 Drive 中转**：大文件可以先存到 Google Drive，再直接从 Colab 已挂载的 Drive 复制到 `/content`，**不再让大模型在 WSL 和 Colab 之间反复占用本地空间**。

**WSL 项目文件与文件夹**：在「文件」左栏使用 `Ctrl` / `Shift` 多选，点击「上传到 Drive」，或右键文件/文件夹选择同名操作。系统先统计整个目录大小；超过 **1 GiB** 时提示 Drive 中转。可选「保留在 Drive」或「同时复制到 Colab」。后者要求已有会话、已挂载 `/content/mydrive` 且内核空闲。默认**复制**，不删除源文件。

**从 Windows 浏览器拖入**：普通小文件仍可直接上传；文件超过 **128 MiB**（包括超过 1 GiB 的文件）或拖入一个文件夹时，改为使用本地 `rclone rcat` **直接流式写入 Drive**，不在 WSL 创建等大的临时副本。文件夹目录结构会保留。可以用「选择文件夹」按钮或支持目录拖拽的 Chromium 浏览器。浏览器显示上传传送进度；结束传送后还需要等待 Drive 确认写入。

**Colab 与 Drive 之间**：在云端文件栏可右键复制、剪切并粘贴云端文件或目录，也可以把云端文件夹复制到 Drive。远程目录复制在 Colab VM 内进行，不经过 WSL；执行前必须确认内核空闲。已挂载 Drive 与 `/content` 之间的操作仍可能花费较长时间。

**上传任务与重试**：WSL→Drive 使用 `rclone copyto`，任务进度以服务端观测为准，失败可重试；同一任务 ID 的已完成文件由 rclone 按元数据/校验情况跳过。任务元信息保存在 WSL `~/.local/state/colab-cli-control-center/transfers/`（仅少量 JSON 元数据，不存文件内容和 Token），控制台重启后不会擅自继续任务，可以手动重试。**这不是严格意义的字节级断点续传**：正在上传的单个文件可能需要重传；浏览器 `rcat` 流式上传不支持断点续传，断开后须重新上传当前文件。<https://rclone.org/commands/rclone_copyto/>、<https://rclone.org/commands/rclone_rcat/>。

**适用条件**：目前的 WSL 直传仅适配「自定义 rclone」模式（你现有的 `colab-drive v1.2`），要求 WSL 已安装 rclone，且存在 `~/.config/colab-drive/mydrive.conf` 与 `mydrive:` 远端配置。普通「官方挂载」模式没有自动获得 WSL 侧 Drive 上传权限，因此不会假装能跨模式直传；开源用户应先配置自己的 rclone 连接。Drive 里的暂存文件默认保留在 `ColabControl/transfers/<任务编号>/`，需要时请自行清理；系统不会自动删除以防丢失结果。

**仍有限制**：云端文件夹目前不能直接递归下载到空间紧张的 WSL；建议先复制到 Drive。流式上传限制单文件 50 GiB。每个 WSL 中转任务最多选择 100 项，目录扫描最多 10000 个普通文件，隐藏文件与符号链接会被拒绝。不要在公网暴露本地控制台。Drive 中转和 Colab 复制需要在你的实际网络与账号中验证，自动化模拟测试不能证明所有 1 GB+ 传输均成功。


### 运行环境

- Windows 11 + WSL2 Ubuntu，Python **3.12+**；其他受支持的 Linux 也可运行，但打开 Windows Terminal 的快捷功能需要 WSL/`wt.exe`。
- 已安装并登录 Google 官方 [`google-colab-cli`](https://github.com/googlecolab/google-colab-cli)，在当前 WSL 用户下能正常运行 `colab sessions` 与 `colab usage`。
- 推荐 `pipx`，但项目本身仅依赖 Python 标准库，无 React/Vite/CDN。
- **自定义网盘模式**可选：仅当本机已经安装和配置 `colab-drive` v1.2 风格脚本时才使用。

### 安装与启动

在 WSL 中解压完整源码 ZIP 后进入项目根目录：

```bash
pipx install --force .
colab-monitor --demo  # 无需登录，先看界面；不会更改真实资源
colab-monitor         # 连接已登录的官方 Colab CLI
```

如果安装了 Wheel，在文件所在目录运行：

```bash
pipx install --force ./colab_cli_control_center-0.4.20-py3-none-any.whl
colab-monitor
```

会在终端打印本地地址 `http://127.0.0.1:端口/`，若浏览器没有自动打开，可复制到 Windows 浏览器访问。**关闭网页不会停止 GPU 会话**；结束本地 Web 服务请在启动它的 WSL 终端按 `Ctrl+C`。

### 网盘挂载方式

打开页面右上角 **齿轮 → 设置 → 网盘挂载方式**，选择：

| 模式 | 面向用户 | 云端文件路径 | 挂载操作 |
|---|---|---|---|
| **官方挂载（默认）** | 普通 Colab 用户，Google Drive 可以直接授权 | `/content/drive/MyDrive` | 「文件 → 挂载」将在 Windows Terminal 启动 `colab drivemount -s NAME /content/drive`，由 Google 官方 CLI 完成交互授权；未检测到 Windows Terminal 时提示/复制命令。 |
| **自定义 rclone** | 跨账号或其他独立 Drive（你当前的方案） | `/content/mydrive` | 「文件 → 挂载」调用现有 `colab-drive up NAME`；可按需启动/停止 `colab-drive watch-start` 后台监控。 |

**切换模式只会改变面板里使用的路径、检查/挂载方式以及持久缓存目标。** 不会主动搬动文件、删除会话、上传 Token、改变已有挂载或中断后台监控。新选择保存在 WSL 的 `~/.config/colab-cli-control-center/settings.json`（或 `$XDG_CONFIG_HOME/colab-cli-control-center/settings.json`），也缓存在浏览器中。即使服务端口变化，也会记住上次选择；仅保存主题、语言、网盘模式、刷新间隔等非敏感设置，不包含 OAuth Token。

自定义模式**不要求**把 OAuth Token 或 `mydrive.conf` 输入到网页中。脚本须先在 WSL 配好。只有用户主动点击「挂载」或「开启自动挂载」，才会运行相关脚本；运行环境可能因此收到 rclone 凭据，请仅用于信任的 Colab VM。

> 当前「自定义 rclone」按你现有的 `colab-drive` 脚本约定使用固定 `/content/mydrive`。若其他开源用户使用不同挂载路径，需修改或扩展对应适配层，不能误以为该选项自动适配所有 rclone 配置。

### 主界面

| 入口 | 已实现的功能 |
|---|---|
| 总览 | T4 / L4 / G4 / A100 / H100 等简称、CU 余额和消耗速率、GPU/VRAM、CPU/RAM/磁盘。 |
| 会话 | 列出并切换现有会话、创建/停止会话、重启内核、打开 Colab、确认后切换 GPU、环境快照/恢复、启动脚本。 |
| 文件 | WSL `~/projects` ↔ Colab `/content` 双栏文件管理，文件右键菜单、复制/剪切/粘贴、重命名、删除、浏览器下载、拖拽双向复制、Drive 挂载。 |
| 日志 | 显示官方 CLI 最近活动历史，页面打开时每 **5 秒**轮询；仅展示日志，不提供终端入口。 |

右上角有会话下拉、刷新、主题切换和设置。默认为深色；设置中可选择中文/English，刷新周期为 10 / 20 / 60 秒，默认 **20 秒**。远程 GPU 监控在会话空闲时仅通过 `colab exec` 初始化一次独立采集进程。该进程在 Colab VM 中大约每 **3 秒**运行一次 `nvidia-smi` 并原子写入 `/content/.colab-control/metrics.json`；网页默认每 **5 秒**通过官方文件接口读取，设置允许选择 **3 / 5 / 10 秒**。实际到达速率受连接及远程响应速度影响，不能保证固定 3 秒。若内核正忙且监控尚未启动，绝不插入初始化代码。采样超过 12 秒时停止显示旧资源值，并标记为数据过期。

界面没有「剩余寿命预测」「CU 可跑小时数预测」或无意义的容量估算。

### 项目优先、Drive 优先的存储设计（v0.4.6）

**运行环境不等于项目。** 创建不同 GPU 会话后，可以在「会话 → 环境快照 / 恢复环境 / 启动脚本」中填写**同一个项目名称**（例如 `my-ai-project`），复用项目文件。项目名称只允许字母、数字、`_`、`.`、`-`；本机浏览器会记住每个会话最近选择的项目名称；v0.4.11 的会话页已将低频功能折叠进「环境管理」。

默认把需要保留的依赖清单保存到当前设置的网盘：

```text
# 自定义 rclone 模式（官方模式把根换为 /content/drive/MyDrive）
/content/mydrive/ColabProjects/my-ai-project/
├── requirements.txt                 # 「环境快照」默认保存 /「恢复环境」读取
├── scripts/bootstrap.py             # 你自己编写的可选初始化脚本
├── datasets/                        # 数据集（手动管理）
├── models/                          # 模型（手动管理）
├── checkpoints/                     # 训练检查点（手动管理）
└── outputs/                         # 输出结果（手动管理）
```

- **环境快照（默认网盘）**：执行 `pip freeze`，过滤 URL/VCS 等依赖条目，使用临时文件经官方 CLI 上传至 `.../ColabProjects/<项目>/requirements.txt`。传输完成会删除 WSL 临时文件，**不会再永久复制一份到 `~/.local/share/.../snapshots`**。网盘未挂载或上传失败，明确报告失败；不会假装已存储到云盘。
- **可选 WSL 项目**：只有明确选择「WSL 项目」才写入 `~/projects/<项目>/requirements.txt`；WSL 本地文件浏览仍限制在 `~/projects` 内。
- **恢复环境**：从相同项目的 Drive 或 WSL 路径下载依赖清单、验证固定版本格式后通过官方 CLI `colab install` 安装到 **当前 Colab VM**。不安装到 WSL；驱动、系统依赖和 Python 包以外的状态不会恢复。
- **启动脚本**：你自己创建 `scripts/bootstrap.py`，可以放在 Drive 项目目录，也可以放在 WSL 项目目录。路径留空时使用选中项目的默认路径；点击后才执行，不会创建脚本或自动运行。只运行可信脚本。

**存储位置速查**

| 资源 | 推荐位置 | 理由 |
|---|---|---|
| 项目 Python 源码 | `~/projects/<项目>` 或 Drive 的 `ColabProjects/<项目>` | WSL 代码文件很小；可以 VS Code 编辑，也可将脚本放 Drive |
| 依赖快照、初始化脚本 | Drive 的 `ColabProjects/<项目>/requirements.txt` 与 `scripts` | 会话释放后仍存在，项目级复用 |
| 大模型、数据集、Checkpoint | 个人 Drive | 避免占用本地 WSL 空间 |
| GPU 上的 Python 包、训练临时文件 | Colab VM `/content` | 高速运行；VM 释放后可能丢失 |
| OAuth/rclone 凭据与 CLI 本地登录信息 | WSL 当前用户配置目录 | **不能**默认上传到 Google Drive/GitHub |
| 仪表盘代码和少量设置 | WSL pipx / 浏览器 | 必需的小体积本地组件 |

**旧版兼容**：v0.4.5 已写到 `/content/mydrive/ColabControl/snapshots/<会话>/requirements.txt` 的依赖清单保留原样；当项目名与旧会话名相同且新路径提示不存在时，新版只读尝试从旧目录恢复。WSL 旧版快照也仅在明确选择 WSL 时作为读取后备，不会被自动搬动或删除。建议恢复成功后重新保存一份项目级快照。

### 仍待完善（v0.4.9）

- 项目目录的自动初始化/模板生成；现在你需要自行创建 `scripts/bootstrap.py` 与所需的 datasets / outputs 目录。
- Drive 中转已经支持 WSL 文件/文件夹、浏览器大文件和 Colab 云端目录复制；但目前**不支持**远程大型文件夹直接回传 WSL，也不提供单文件严格字节级断点续传或自动的中转清理策略。
- 完整环境镜像或 CUDA/`apt` 包快照；当前只有经过安全过滤的 Python pinned dependencies。

### 字体

界面优先使用 **Anthropic Sans**；如果本机未安装，设置中可点「下载字体」，也可在 WSL 运行：

```bash
colab-monitor --install-claude-font
```

程序会尝试从官方公开资源下载到本机用户目录，不会将字体二进制包含在 GitHub 仓库、ZIP 或 Wheel 中。该字体属于 Anthropic 品牌资产，公开可下载不代表可以再分发。汉字由系统中的中文字体回退显示。

### 安全与限制

- 只监听本机 `127.0.0.1`，写入请求受一次性 CSRF Token 校验；**切勿把该服务转发到公网或不可信局域网**。
- 文件管理器的 WSL 本地访问范围限定为 `~/projects`，不会读取 `~/.config/colab-drive/mydrive.conf` 等凭据文件。
- 浏览器支持文件右键菜单（复制、剪切、粘贴、下载、重命名、删除），文件从 WSL 拖动到 Colab 即上传，从 Colab 拖动到 WSL 即下载，默认都是复制。右键目录空白区域可新建文件夹或选择浏览器文件上传；外部拖入与浏览器剪贴板文件粘贴继续可用。

**限制（旧版直传通道）**：不经 Drive 中转的浏览器上传仍限制单文件 128 MB；v0.4.9 提供 WSL→Drive 递归上传与浏览器大文件流式直传。云端目录可以复制到已挂载 Drive，但不能直接递归下载到 WSL。远端下载到 WSL 前必须预先检验大小（上限 128 MiB）；训练忙碌或无法检验时拒绝传输。剪切移动仅在明确选择后操作，源文件在目标写入成功前不会被删除。
- 日志读取来自 `colab log` 的事件历史，并非实时转发训练程序的 stdout/stderr 流。
- 后台监控或保持 Drive 挂载不代表无限延长 Google Colab 的会话生命周期。
- 已有单元/API 测试及离线浏览器模拟；仍需在真实账号环境分别验证官方 Google Drive 授权、rclone、GPU 分配、环境恢复和 WSL 快捷终端。

### 开发 / 测试

```bash
python -m pytest -q
# 可选：在可用 Chromium/Playwright 环境运行无网络交互测试
PYTHONPATH=src python tests/manual_browser_smoke.py
```

项目入口：`src/colab_control/server.py`；Web 界面：`src/colab_control/web/{index.html,app.css,app.js}`；网盘模式：`src/colab_control/drive.py`。请在 GitHub 提交 `.gitignore`，排除任何 Google OAuth 配置、Token、训练数据或本地私有文件。

## English quick start

Colab Control Center is a localhost-only, monochrome web dashboard for the **existing official Google Colab CLI**. It does not implement a second Google authentication flow.

```bash
pipx install --force .
colab-monitor --demo
colab-monitor
```


The dashboard also includes usage and GPU monitoring, session controls, a two-pane WSL/Colab file manager, a session history view, environment snapshots, a guarded GPU rebuild action, and a shortcut into a local WSL terminal. **No font binaries or user credentials are distributed.**

### v0.4.4 界面修正

- 用清晰可辨的 Google Colab 几何标识替换原先临时抽象品牌标识，统一浏览器标签图标与左侧品牌图标。该项目仍为非官方社区工具；Google Colab 品牌归 Google 所有。
- 没有会话时不再出现禁用的会话下拉框；总览去除重复会话列表，会话只在「会话」页管理。
- 设置弹窗重做：更清楚的语言切换、刷新间隔、两种 Drive 配置模式；网盘模式不要求有会话才能设置。
- 会话页始终展示环境快照、GPU 切换入口；无会话时明确禁用这些远程操作。
- 只在「会话 → 运行环境」保留一个打开终端按钮；「日志」页面不再重复显示。选中会话时可进入 `colab console`，没有会话则打开 WSL Ubuntu。
- 无会话时仍可在「文件」查看 WSL `~/projects`，自定义 rclone 的监控入口仍可使用。

### v0.4.4 交互修正

- 自动刷新与右上角手动刷新按当前页面执行；日志仍每 5 秒轮询，去除文件/日志页面重复刷新按钮。
- 日志页移除重复的 Ubuntu 终端按钮；会话页保留唯一终端入口，自动指定 WSL Ubuntu 发行版并提供备用命令。
- 远程缓存设置最长执行 45 秒（前端最多等待约 60 秒），正在执行时防止多次提交，失败在弹窗内显示具体错误。

### v0.4.4 新建会话入口修正

- 空会话时继续使用中间的「新建会话」按钮。
- 已有任意数量会话时，在「会话」页会话列表底部始终显示「+ 新建会话」，不会因创建第一台 GPU 而消失。
- 不在总览或顶部导航重复放创建按钮。会话仍可从顶部选择器切换。
- 延续 v0.4.3 的上下文刷新、日志页面精简超时及 Ubuntu Terminal 修正。

### v0.4.6 界面与工作流调整

- **打开终端只有一个入口**：在「会话 → 运行环境」。无选中会话时打开 WSL Ubuntu，选中会话后尝试运行 `colab console -s NAME`。「日志」页仅显示历史记录，无终端按钮。网盘官方 OAuth 授权过程仍可根据需要打开独立终端窗口。
- **环境快照**：默认将过滤后的 pip 依赖清单上传到选定网盘，并留存 WSL 副本；允许仅保存本地。恢复时可选网盘或 WSL 副本。
- **初始化脚本**：允许选 WSL 项目脚本或已挂载网盘内的脚本。该操作是显式执行，不会自动在新会话创建时运行。
- **操作反馈**：创建、停止、重建等操作完成后先关闭弹窗并在后台同步状态，避免成功提示和界面阻塞。

**重要：** 升级 `pipx` 环境后，如果浏览器仍显示旧界面，请先在启动服务的 WSL 终端按 `Ctrl+C` 停止旧进程，重新执行 `colab-monitor`，用新打印的 localhost 地址打开网页；旧页面不会自动替换仍在运行的服务。


### v0.4.8 · 轻量工作台与文件操作升级

- 总览的 CPU / RAM / 磁盘数字和进度条统一基线；CU「活动分配」补充单位「个」，删除重复的监控说明小字。
- 会话列表中的「重启内核」改成循环箭头图标（点击前仍需确认）；终端快捷入口显示「Colab 终端」/「Ubuntu 终端」。
- 「开始训练」窗口只保留训练脚本路径与启动操作。若控制台从 `~/projects/<项目>` 启动，优先使用该项目的 `train.py`；否则根据文件页当前浏览目录或会话绑定项目推导默认路径。监控强制门禁不变。
- 文件页去掉重复的上传/下载/传输按钮。普通文件可右键复制、剪切、粘贴、重命名、删除和下载；也可跨栏拖动复制。空白处右键有「从电脑上传」「新建文件夹」。WSL 文件操作限制在 `~/projects`，隐藏文件和符号链接不可操作。文件夹跨端复制/递归传输尚未支持。
- 大文件建议直接存放 Drive；GUI 不会为云端同机复制先把模型拉到 WSL。远端正在运行训练时，不允许通过内核执行远端重命名/复制，避免影响训练。
- 设置持久化：语言、主题、rclone 模式及刷新间隔会同步保存到 WSL 非敏感配置文件，避免随机服务端口造成浏览器设置丢失。
- **安全说明**：此版本已经在本地模拟和测试中验证，不代表完成你的真实 Pro+ GPU / rclone / Windows Terminal 端到端验收。

逐页截图（模拟数据，Web 原代码离线 Chromium 渲染）：`previews/01-overview.png`、`02-sessions.png`、`03-files.png`、`03b-files-context-menu.png`、`04-logs.png`、`05-settings.png`、`06-training.png`。

### v0.4.7 · 训练前监控优先（新增）

**强制顺序：新建会话 → 启动监控 → 连续两次采样有效 → 运行训练。**

- 会话页新增「训练监控」状态、手动检查入口和「开始训练」按钮；总览显示监控状态。
- 自动监控进程运行于 Colab VM，不写入 Google Drive，也不会在训练忙碌时频繁向 Python 内核插入采样代码。
- 后端针对「开始训练」「启动脚本」「运行代码」接口执行训练前检查：新鲜时间戳（不超过 12 秒）、CPU、RAM、磁盘、GPU 利用率与显存信息必须齐全；两次采样时间戳必须不同，避免重复读取同一文件。缺失或异常则拒绝执行。
- 不会因为监控失败而停止已有 GPU 会话。若已有程序在运行而监控尚未初始化，检查会失败，并提示先在空闲状态初始化监控。
- `TPU` 暂未实现可靠利用率采样，控制台的严格训练入口默认拒绝 TPU 训练，避免假装已完成监控验收。
- 容器外终端执行普通 `colab exec` 并不经过本工具，**因此无法被本控制台阻止**。如要在本机终端强制执行同样的监控门禁，请用：

```bash
colab-monitor train -s my-ai-project -f ~/projects/my-ai-project/train.py
```

这条命令会在同一 WSL 用户下检查会话及监控连续采样，检查通过才调用官方 `colab exec -f`。若失败，则不执行训练；命令直接输出训练日志，不在 WSL 保留额外的永久日志文件。

**监控限制：** 监控可检测显存占用接近上限，不能保证防止所有 OOM。CUDA/PyTorch 的缓存分配、批次峰值、进程间竞争都可能导致采样之间突然 OOM。采样过程本身也受 Colab VM 存活及文件接口可用性影响。

### v0.4.7 · 其他已实现的交互

- 项目快照统一使用项目根目录 `requirements.txt`；保存时不会悄悄覆盖已有文件，恢复时兼容 `requirement.txt` 与旧版 `env/requirements.lock`。
- 文件页支持双栏浏览 WSL `~/projects` 与云端 `/content`/所选 Drive；支持把浏览器文件拖到目标栏，或在文件页粘贴文件，提供上传进度，仍不做未经确认的覆盖。
- 模型目录优先识别所选 Drive 的 `/models`；Hugging Face 默认缓存路径需要在训练进程导入相关库前加载环境变量，**不会自动下载或复制已有模型，也不会覆盖代码显式指定的 `cache_dir`**。
- 五个页面状态（总览、会话、文件、日志、设置）和训练启动弹窗已用 Chromium 离线模拟数据截图验证。真实 GPU 会话、rclone、Windows Terminal 仍需用户在本机联调。

### v0.4.9 截图验收

逐页截图使用实际本地 Web HTML/CSS/JS 的 Chromium 离线模拟数据，**不是你真实 GPU 或 Drive**：`previews/01-overview.png`、`02-sessions.png`、`03-files.png`、`03b-files-context-menu.png`、`03c-files-multiselect.png`、`03d-drive-staging.png`、`04-logs.png`、`05-settings.png`、`06-training.png`。

## 运行环境的 High-RAM 选择（v0.4.10）

在「会话 → 新建会话」选择 CPU、T4、A100、G4 或 H100 时，可以独立打开 **High-RAM（高系统内存）** 开关；「切换 GPU」操作提供相同的设置，并默认读取当前会话的内存规格。启用时调用官方 CLI 的 `--high-mem` 参数。**High-RAM 是系统 RAM，不是 GPU 显存 VRAM。**

官方 CLI 对 L4、TPU v5e1、TPU v6e1 使用固定内存规格，不能切换，网页会自动禁用 High-RAM；后端也会拒绝无效的高内存请求。High-RAM 是否真正获配仍取决于账号权限和运行环境容量，成功创建后以 `colab sessions` / `colab status` 的 Shape 显示为准。

**按用户决定移除模型缓存按钮和配置 API。** 控制台不修改任何 Hugging Face 相关环境变量，也不会改动云盘中的 `/models` 或下载的模型文件。用户自行在项目训练代码中管理模型下载、路径及缓存。
