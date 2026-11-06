"""Optional personal, on-device font installer.

No proprietary font bytes are included in distributions of this project.
Users initiate a one-time download from Anthropic-hosted endpoints. Assets
remain solely on their own machine and are served via the localhost UI.
"""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
from urllib.request import Request, urlopen

# Publicly served by Anthropic. Availability can change independently of us.
SOURCES = (
    ("anthropic-sans.woff2", "https://www.anthropic.com/_next/static/media/AnthropicSans_Roman_Web-s.p.1e3n6bt4oqimz.woff2", b"wOF2"),
    ("anthropic-sans.otf", "https://assets.claude.ai/Fonts/AnthropicSans-Text-Regular-Static.otf", b"OTTO"),
)


def font_directory() -> Path:
    root = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return root / "colab-cli-control-center" / "fonts"


def valid_font_file(p: Path) -> bool:
    expected = b"wOF2" if p.suffix.lower() == ".woff2" else b"OTTO"
    if not p.is_file() or p.stat().st_size <= 4000:
        return False
    with p.open("rb") as stream:
        return stream.read(4) == expected


def available_font() -> Path | None:
    directory = font_directory()
    for name, _, _ in SOURCES:
        p = directory / name
        if valid_font_file(p):
            return p
    return None


def install_anthropic_sans(*, timeout: int = 20) -> tuple[Path, str]:
    """Download a personal-use copy from the publisher's public CDN.

    Never package or return its bytes to a third party. Reject HTML/404 pages
    and accidental text instead of silently treating them as a usable font.
    """
    installed = available_font()
    if installed:
        return installed, "字体已在本机安装"
    errors = []
    for name, url, signature in SOURCES:
        try:
            req = Request(url, headers={"User-Agent": "ColabControlCenter/0.3 (personal font setup)", "Accept": "font/woff2,font/otf,application/octet-stream"})
            with urlopen(req, timeout=timeout) as resp:
                data = resp.read(8 * 1024 * 1024 + 1)
            if not 4000 <= len(data) <= 8 * 1024 * 1024 or data[:4] != signature:
                raise ValueError("下载文件不是预期的字体格式")
            target_dir = font_directory()
            target_dir.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(prefix=".font-", dir=target_dir)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                os.chmod(temp, 0o600)
                final = target_dir / name
                os.replace(temp, final)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
            return final, "已从 Anthropic 官方资源下载到本机，刷新页面即可使用"
        except Exception as e:
            errors.append(f"{name}: {e}")
    raise RuntimeError("字体下载失败。请检查网络连接或官方资源地址是否变化。\n" + "\n".join(errors))
