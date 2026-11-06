# Run once in Windows PowerShell. Requires Git for Windows and a locally extracted source tree.
$ErrorActionPreference = "Stop"
$root = 'D:\colab control center'
$remote = 'https://github.com/XDE10/colab-control-center.git'
if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw "Directory not found: $root" }
Set-Location -LiteralPath $root
if (-not (Test-Path -LiteralPath (Join-Path $root 'pyproject.toml'))) {
    throw "No pyproject.toml in $root. Extract the v0.4.23 source files directly into this folder first; nothing has been pushed."
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Install Git for Windows and run this again." }
if (-not (Test-Path -LiteralPath (Join-Path $root '.git'))) {
    git init -b main
    if ($LASTEXITCODE -ne 0) { throw "git init failed" }
    git remote add origin $remote
    if ($LASTEXITCODE -ne 0) { throw "git remote add failed" }
    git fetch origin main
    if ($LASTEXITCODE -ne 0) { throw "git fetch failed; check GitHub authentication." }
    git reset --mixed origin/main
    if ($LASTEXITCODE -ne 0) { throw "git reset failed" }
    # Keep the stricter repository ignore rules even if an older local archive has weaker rules.
    git show origin/main:.gitignore | Set-Content -LiteralPath (Join-Path $root ".gitignore") -Encoding utf8
    git restore --source=origin/main --worktree -- scripts/first_sync_windows.ps1
} else {
    $url = git remote get-url origin 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $url) {
        git remote add origin $remote
    } elseif ($url.Trim().TrimEnd('/') -notmatch 'XDE10/colab-control-center(\.git)?$') {
        throw "Existing origin points to another repository: $url"
    }
}
$paths = @('src','tests','stress_tests','previews','pyproject.toml','README.md','.gitignore','LICENSE','REVIEW.md','CHANGELOG_0.4.23.md','COLAB_1000_STRESS_REPORT.md')
foreach ($p in $paths) {
    if (Test-Path -LiteralPath $p) { git add -- $p; if ($LASTEXITCODE -ne 0) { throw "git add failed: $p" } }
}
$staged = @(git diff --cached --name-only)
if ($staged.Count -eq 0) { Write-Host "No changes to upload."; exit 0 }
$forbidden = $staged | Where-Object { $_ -match '(?i)(^|/)(\.env|mydrive\.conf|rclone\.conf|.*oauth.*\.json|.*token.*|.*credentials.*|.*\.sqlite3?|.*\.db|logs/|runtime/|backups/|datasets/|checkpoints/)' }
if ($forbidden) { git reset; throw "Sensitive files staged: $($forbidden -join ', ')" }
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw "Whitespace validation failed" }
Write-Host "Files to push:"
git diff --cached --stat
$confirmation = Read-Host "Review above. Push these files to private GitHub repo? Type YES"
if ($confirmation -cne 'YES') { throw "Cancelled without pushing." }
git commit -m "Import Colab Control Center v0.4.23 source and tests"
if ($LASTEXITCODE -ne 0) { throw "git commit failed; configure git user.name and user.email if prompted" }
git push -u origin HEAD:main
if ($LASTEXITCODE -ne 0) { throw "git push failed; check GitHub authentication" }
Write-Host "GitHub sync complete. Future updates: git pull, then pipx install --force . in WSL."