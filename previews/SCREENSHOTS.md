# Colab Control Center v0.4.23 · 截图验收

所有截图由 Chromium 渲染真实项目 HTML/CSS/JS，使用离线模拟数据，未连接真实 Google Colab 会话。

## 重点修复
- `03-files-aligned-no-session-1380x640.png`: 左右文件区域空提示对齐，无会话。
- `04-files-aligned-connected-1380x640.png`: 连接会话但目录为空时对齐。
- `05-files-aligned-populated-1380x640.png`: 两边都有文件时列表首行对齐。
- `00-overview-top-1380x640.png`、`01-overview-scrolled-1380x640.png`: 固定窗口、顶部固定、总览区域滚动前后。
- `02-overview-scrolled-600x470.png`: 窄窗口滚动。
- `06-page-*.png`: 1024×520 视口中四个页面的滚动截图。

## 完整截图文件
- `00-overview-top-1380x640.png`
- `01-overview-scrolled-1380x640.png`
- `01-overview.png`
- `01b-history-daily.png`
- `01c-history-page2.png`
- `01d-history-monthly.png`
- `01e-history-month-detail.png`
- `01f-history-yearly.png`
- `01g-history-year-detail.png`
- `02-overview-scrolled-600x470.png`
- `02-sessions.png`
- `02b-training.png`
- `02c-environment-menu.png`
- `02d-change-gpu.png`
- `02e-environment-snapshot.png`
- `02f-restore-environment.png`
- `02g-bootstrap-script.png`
- `02h-new-session.png`
- `03-files-aligned-no-session-1380x640.png`
- `03-files.png`
- `03b-files-menu.png`
- `04-files-aligned-connected-1380x640.png`
- `04-logs.png`
- `05-files-aligned-populated-1380x640.png`
- `05-settings.png`
- `05c-settings-backup.png`
- `05d-settings-info-open.png`
- `06-page-files-1024x520.png`
- `06-page-logs-1024x520.png`
- `06-page-overview-1024x520.png`
- `06-page-sessions-1024x520.png`
- `10-sessions-laptop-1366.png`
- `10b-settings-laptop-1366.png`
- `11-sessions-narrow-600.png`
- `12-sessions-light-theme.png`
- `13-sessions-english.png`
- `14-sessions-no-active-session.png`
- `scroll-01-narrow-page.png`
- `scroll-02-settings-bottom.png`
- `scroll-03-files-bottom.png`
- `scroll-04-session-picker.png`
- `scroll-05-long-logs.png`
- `scroll-06-history-bottom.png`
- `scroll-07-history-horizontal.png`


## 回归命令
```bash
python -m pytest -q
python tests/verify_page_scroll_and_explorer_alignment_0423.py
python tests/verify_hidden_scrollbars_0422.py
python tests/render_every_screen_0419.py
```
