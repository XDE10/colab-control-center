# Colab Control Center / Colab 控制中心

[简体中文](#colab-控制中心) · [English](#colab-control-center)

## Colab 控制中心

Colab Control Center 是一个运行在本机的 Google Colab CLI 网页控制台，用于查看和管理已登录的官方 `colab` CLI 会话。

**当前源码版本：v0.4.23 · MIT 许可 · Python 3.12+**

### 功能与边界

- 查看会话、CU 余额、资源监控和 CLI 活动记录；提供训练前监控门禁。
- 管理 Colab `/content` 与 WSL `~/projects` 文件，并支持可选的 Drive/rclone 工作流。
- 提供离线演示模式，不需要登录，也不会创建会话或消耗 CU。
- 这是非官方社区工具；真实 Colab 操作需要本机已安装并登录 Google 官方 `google-colab-cli`。GPU 分配、Google Drive、rclone 和 WSL 集成仍需由使用者在自己的环境中验收。
- 服务仅监听 `127.0.0.1`。不要将其暴露给公网或不可信网络；仓库和安装包不包含用户凭据、字体二进制、训练数据或模型权重。

### 环境要求

- Python 3.12 或更新版本。
- 推荐 Windows 11 + WSL2 Ubuntu。其他支持 Python 的 Linux 环境可运行；Windows Terminal 快捷功能需要 WSL 和 `wt.exe`。
- 真实会话操作需要当前 WSL 用户已安装并完成认证的 [Google Colab CLI](https://github.com/googlecolab/google-colab-cli)。
- 自定义 Drive 模式为可选功能，需要使用者自行配置 `rclone` 和相应远端。

### 从干净克隆安装和运行

在 WSL 终端中：

```bash
git clone https://github.com/XDE10/colab-control-center.git
cd colab-control-center
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

先运行完全离线的演示界面，再连接已配置的官方 CLI：

```bash
colab-monitor --demo
colab-monitor
```

启动后使用终端显示的一次性本机配对地址（请勿分享）；它会建立 HttpOnly 浏览器会话与精确来源客户端凭据。关闭网页不会停止 Colab 会话；停止本地控制台请在启动它的终端按 `Ctrl+C`。更多功能边界及当前改动见[变更记录](CHANGELOG.md)。

### 测试与复现

安装测试依赖并运行自动化测试：

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

可选的离线 Chromium 回归还需要安装 `browser-test` extra 和本机 Chromium。若浏览器不在 `/usr/bin/chromium`，通过 `CHROMIUM_EXECUTABLE` 指定路径。测试截图写入被忽略的 `.test-output/previews/`，不会覆盖公开截图：

```bash
python -m pip install -e ".[browser-test]"
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_page_scroll_and_explorer_alignment.py
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_hidden_scrollbars.py
```

浏览器回归和自动化测试使用模拟数据，不连接真实 Colab 账号。v0.4.20 历史压力报告及其复跑限制见 [`stress_tests/REPORT.md`](stress_tests/REPORT.md)；它不是当前版本的端到端结果。当前仓库的[模拟界面截图](previews/SCREENSHOTS.md)同样不代表真实账号或 GPU 验收。

### 社区与安全

- [贡献指南](.github/CONTRIBUTING.md)
- [行为准则](.github/CODE_OF_CONDUCT.md)
- [安全漏洞报告](.github/SECURITY.md)

## Colab Control Center

Colab Control Center is a local web dashboard for viewing and managing sessions through the user's existing, authenticated Google Colab CLI.

**Current source version: v0.4.23 · MIT licensed · Python 3.12+**

### Features and boundaries

- View sessions, CU balance, resource monitoring, and CLI activity; includes a pre-training monitoring gate.
- Manage files between Colab `/content` and WSL `~/projects`, with an optional Drive/rclone workflow.
- Offline demo mode works without login and does not create sessions or consume CU.
- This is an unofficial community project. Real Colab operations require the official `google-colab-cli` to be installed and authenticated locally. GPU allocation, Google Drive, rclone, and WSL integrations still require validation in the user's own environment.
- The service listens only on `127.0.0.1`. Do not expose it to the public internet or an untrusted network. User credentials, font binaries, training data, and model weights are not included in the repository or package.

### Requirements

- Python 3.12 or newer.
- Windows 11 with WSL2 Ubuntu is recommended. Other Python-capable Linux environments can run the app; Windows Terminal shortcuts require WSL and `wt.exe`.
- Real session operations require the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli), installed and authenticated for the current WSL user.
- The optional custom Drive mode requires the user to configure `rclone` and its remote.

### Install and run from a clean clone

From a WSL terminal:

```bash
git clone https://github.com/XDE10/colab-control-center.git
cd colab-control-center
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

Run the fully offline demo first, then connect to the configured official CLI:

```bash
colab-monitor --demo
colab-monitor
```

Open the one-time pairing address printed in the terminal. It is scoped to the launching OS user and is exchanged for an HttpOnly browser session plus an exact-origin client proof, so do not share it. Closing the browser does not stop Colab sessions; stop the local dashboard with `Ctrl+C` in its terminal. See the [changelog](CHANGELOG.md) for recent changes and feature notes.

### Tests and reproducibility

Install the test dependency and run the automated suite:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

Optional offline Chromium regressions also require the `browser-test` extra and a local Chromium browser. Set `CHROMIUM_EXECUTABLE` if it is not at `/usr/bin/chromium`. Generated test screenshots go to the ignored `.test-output/previews/` directory and do not overwrite the published gallery:

```bash
python -m pip install -e ".[browser-test]"
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_page_scroll_and_explorer_alignment.py
CHROMIUM_EXECUTABLE=/path/to/chromium python tests/verify_hidden_scrollbars.py
```

The browser regressions and automated tests use simulated data; they do not connect to a real Colab account. The [historical v0.4.20 stress-test report](stress_tests/REPORT.md) documents its scope and replay limitations; it is not an end-to-end result for the current version. The [UI screenshots](previews/SCREENSHOTS.md) also do not represent real account or GPU validation.

### Community and security

- [Contributing guide](.github/CONTRIBUTING.md)
- [Code of Conduct](.github/CODE_OF_CONDUCT.md)
- [Security reporting](.github/SECURITY.md)
