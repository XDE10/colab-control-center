# Colab Control Center

A local web dashboard for the official Google Colab CLI.

- **Canonical Windows project directory:** `D:\colab control center`
- **WSL equivalent:** `/mnt/d/colab control center`
- **Repository:** https://github.com/XDE10/colab-control-center (private)
- **Last prepared release:** v0.4.23

> The repository has been initialized. Source import from the owner's Windows project directory is still required. Do not assume that a GitHub clone already contains the v0.4.23 code.

## After initial source import

In WSL Ubuntu:

```bash
cd "/mnt/d/colab control center"
pipx install --force .
colab-monitor
```

To synchronize code changes later:

```bash
cd "/mnt/d/colab control center"
git status
git add src tests README.md pyproject.toml .gitignore
git diff --cached --stat
git commit -m "Update Colab Control Center"
git push origin main
```

Do not commit OAuth tokens, Colab authentication, `mydrive.conf`, rclone credentials, CU usage databases, logs, runtime state, training data, or model checkpoints. Always inspect staged changes before pushing.

## Scope

This dashboard reuses the user's installed and authenticated official `colab` CLI. It should preserve VM identity checks, training guards, local-only security boundaries, and Drive data protections.

For changes to UI, attach Chromium screenshots for the main pages and relevant states, and run the Python tests before publishing.
