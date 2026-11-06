# v0.4.23 · 修复桌面滚动与文件左右布局对齐

- 复现 v0.4.22 在桌面 1380×640 中 main-shell 实际高度 754px、#main 内容高度 686px 且不能滚动的问题。原因是 CSS Grid 的子项具有默认 min-height:auto，撑开网格行后被 body overflow:hidden 裁剪。
- 通过 grid-template-rows:minmax(0,1fr)、main-shell min-height:0/height:100%/overflow:hidden 以及 #main overflow-y:auto，在固定视口中正确滚动，保留隐藏滚动条的要求。
- 文件双栏统一导航高度，`/content` 和 Drive 选择在同一行；WSL 本地空目录和未连接云端提示同高度居中。两端真实文件列表也从同一顶部位置开始。
- 进入新页面时将主滚动容器恢复到顶部。
- 未修改 Colab 后端的会话、训练、CU、Drive 或身份校验逻辑。
- 204 项 pytest 通过；离线 Chromium 页面交互、scrollbar 回归和 6 种分辨率滚轮/PageDown 均通过。
- 浏览器截图全部为模拟数据，不代表真实 Colab 账号的端到端验收。
