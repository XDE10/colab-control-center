# Colab Control Center v0.4.19 — 全界面截图索引

**截图来源：**用 Chromium 加载项目真实 HTML/CSS/JS，在离线浏览器中提供模拟 Colab CLI 返回值。**不是用户账号的真实 GPU、CU、文件、会话或日志，不能代替实机端到端测试。**

## 三张快速总览图

- `00-all-pages.png`：总览／会话／文件／日志四个主页面。
- `00-all-modals.png`：新建、切换 GPU、环境快照、恢复、训练、设置等操作弹窗。
- `00-history-and-states.png`：CU 日／月／年视图，窄窗口／无会话／浅色模式。

## 四个主页面

| 图片 | 界面 |
|---|---|
| `01-overview.png` | 总览：GPU、CU、CPU、RAM、磁盘 |
| `02-sessions.png` | 会话：来源、列表、运行环境操作（环境管理 → Colab 终端 → 开始训练） |
| `03-files.png` | 文件：WSL 与 Colab 双栏 |
| `04-logs.png` | 日志：活动历史 |

## CU 历史

| 图片 | 界面 |
|---|---|
| `01b-history-daily.png` | 按日 |
| `01c-history-page2.png` | 第二页 |
| `01d-history-monthly.png` | 按月 |
| `01e-history-month-detail.png` | 月度下钻 |
| `01f-history-yearly.png` | 按年 |
| `01g-history-year-detail.png` | 年度下钻 |
| `01h-history-info-open.png` | 点击 info 图标后打开说明 |

## 会话、训练及环境管理

| 图片 | 界面 |
|---|---|
| `02b-training.png` | 启动训练弹窗 |
| `02c-environment-menu.png` | 环境管理下拉菜单 |
| `02d-change-gpu.png` | 切换 GPU 弹窗 |
| `02e-environment-snapshot.png` | 保存环境快照弹窗 |
| `02f-restore-environment.png` | 恢复环境弹窗 |
| `02g-bootstrap-script.png` | 启动脚本弹窗 |
| `02h-new-session.png` | 新建会话弹窗 |

## 文件、设置与特殊状态

| 图片 | 界面 |
|---|---|
| `03b-files-menu.png` | 文件操作右键菜单 |
| `05-settings.png` | 设置弹窗 |
| `05c-settings-backup.png` | 设置下方 CU 备份选项 |
| `05d-settings-info-open.png` | 点击备份说明 info 图标后的状态 |
| `07-session-origin-labels.png` | 会话来源演示（本控制台、本机 CLI、来源未知） |
| `08-empty-sessions-no-toasts.png` | 无会话且不弹出无意义通知 |
| `09-file-fail-inline-no-toast.png` | 文件错误在面板内显示，不反复弹通知 |
| `10-sessions-laptop-1366.png` | 1366px 宽笔记本会话页 |
| `10b-settings-laptop-1366.png` | 1366px 宽设置弹窗 |
| `11-sessions-narrow-600.png` | 600px 窄窗口会话页 |
| `12-sessions-light-theme.png` | 浅色模式 |
| `13-sessions-english.png` | 英文模式 |
| `14-sessions-no-active-session.png` | 无活动会话：保留 Ubuntu 终端、无训练按钮 |

## 验收方法

```bash
python -m pytest -q
python tests/render_every_screen_0419.py
python tests/render_notifications_origins_0417.py
```

这次修改范围限于会话页运行环境按钮排列与相应响应式样式；原始 Colab 终端/Ubuntu 终端、训练逻辑及 GPU 门禁未改动。
