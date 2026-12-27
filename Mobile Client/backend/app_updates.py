"""Public, immutable internal-test APK distribution; never exposes model credentials."""
from html import escape
import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Release(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal[1] = 1
    package_name: Literal['cn.weiguang.app'] = 'cn.weiguang.app'
    channel: Literal['debug', 'pilot']
    version_code: int = Field(ge=1)
    version_name: str = Field(min_length=1, max_length=40)
    min_sdk: int = Field(ge=29)
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    size_bytes: int = Field(ge=1, le=200 * 1024 * 1024)
    notes: str = Field(default='', max_length=4000)
    download_url: str = Field(default='', max_length=2000)

    @field_validator('download_url')
    @classmethod
    def https_or_local(cls, value):
        if not value:
            return value
        uri = urlsplit(value)
        if uri.scheme != 'https' or not uri.hostname or uri.username or uri.password or uri.fragment:
            raise ValueError('Remote downloads require an HTTPS URL without credentials or fragment')
        return value


def release_root():
    return Path(os.getenv('WEIGUANG_RELEASE_DIR', str(Path(__file__).with_name('releases')))).resolve()


def read_release(channel):
    path = release_root() / f'update-{channel}.json'
    if not path.exists():
        return None
    try:
        if path.stat().st_size > 20000:
            raise ValueError('Manifest too large')
        release = Release.model_validate(json.loads(path.read_text(encoding='utf-8')))
        if release.channel != channel:
            raise ValueError('Channel mismatch')
        if not release.download_url:
            apk = release_root() / (release.sha256 + '.apk')
            if not apk.is_file() or apk.is_symlink() or apk.stat().st_size != release.size_bytes:
                raise ValueError('APK missing or incomplete')
        return release
    except (ValueError, OSError):
        raise HTTPException(503, '当前更新包尚未准备完整，请稍后再试') from None


router = APIRouter(tags=['App updates'])
EDITIONS = {
    'debug': ('通用内测版', 'universal', '不确定手机的处理器型号时，选这一版。包含完整 ABI 支持。'),
    'pilot': ('ARM64 轻量内测版', 'arm64', '适用于主流 ARM64 安卓手机，安装包体积更小、启动更快。'),
}


@router.get('/v1/app/update')
def latest(channel: Literal['debug', 'pilot'] = 'debug', version_code: int = Query(default=0, ge=0)):
    release = read_release(channel)
    if release is None or release.version_code <= version_code:
        return Response(status_code=204, headers={'Cache-Control': 'no-store'})
    from fastapi.responses import JSONResponse
    return JSONResponse(release.model_dump(), headers={'Cache-Control': 'no-store'})


def sakura_preview():
    root = release_root()
    manifest = root / 'preview-sakura.json'
    try:
        if manifest.stat().st_size > 2048:
            return None
        data = json.loads(manifest.read_text(encoding='utf-8'))
        sha, size, version = data['sha256'], data['size_bytes'], data['version_name']
        if not re.fullmatch(r'[a-f0-9]{64}', sha) or not re.fullmatch(r'\d+\.\d+\.\d+', version):
            return None
        path = root / (sha + '.apk')
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size or size <= 0:
            return None
        return sha, size, version
    except (OSError, ValueError, KeyError, TypeError):
        return None


@router.get('/v1/app/releases/{digest}.apk')
def artifact(digest: str):
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise HTTPException(404, '安装包不存在')
    root = release_root()
    path = root / (digest + '.apk')
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, '安装包不存在')
    filename = 'ScreenMind-Android.apk'
    for channel, (_, edition, _) in EDITIONS.items():
        try:
            release = read_release(channel)
        except HTTPException as error:
            if error.status_code != 503:
                raise
            continue
        if release and release.sha256 == digest:
            version = release.version_name
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,39}', version):
                version = str(release.version_code)
            filename = f'ScreenMind-{version}-{edition}.apk'
            break
    if preview := sakura_preview():
        if preview[0] == digest:
            filename = f'ScreenMind-Sakura-{preview[2]}-arm64.apk'
    return FileResponse(path, media_type='application/vnd.android.package-archive', filename=filename,
        headers={'Cache-Control': 'public, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff'})


def _qr_badge_svg(digest: str) -> str:
    """Deterministic bubbly cartoon verification matrix derived from the APK SHA-256 digest."""
    cells = []
    bits = bytes.fromhex(digest[:32])
    size = 7
    for r in range(size):
        for c in range(size):
            # Finder corners
            if (r < 2 and c < 2) or (r < 2 and c >= size - 2) or (r >= size - 2 and c < 2):
                filled = True
            else:
                idx = (r * size + c) % len(bits)
                filled = bool((bits[idx] >> ((r + c) % 8)) & 1)
            if filled:
                cells.append(f'<rect x="{6 + c * 6}" y="{6 + r * 6}" width="4.8" height="4.8" rx="1.8" fill="currentColor"/>')
    return (
        '<svg class="qr-glyph" viewBox="0 0 54 54" width="56" height="56" aria-hidden="true">'
        '<rect x="1.5" y="1.5" width="51" height="51" rx="14" fill="currentColor" fill-opacity=".07" '
        'stroke="currentColor" stroke-opacity=".35" stroke-width="1.8"/>'
        + ''.join(cells)
        + '</svg>'
    )


_MINI_BLOSSOM_SVG = (
    '<svg class="mini-blossom" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">'
    '<g fill="#FF85B3" stroke="#E04B85" stroke-width="1.1">'
    '<ellipse cx="12" cy="5.8" rx="3.1" ry="4.4"/>'
    '<ellipse cx="12" cy="5.8" rx="3.1" ry="4.4" transform="rotate(72 12 12)"/>'
    '<ellipse cx="12" cy="5.8" rx="3.1" ry="4.4" transform="rotate(144 12 12)"/>'
    '<ellipse cx="12" cy="5.8" rx="3.1" ry="4.4" transform="rotate(216 12 12)"/>'
    '<ellipse cx="12" cy="5.8" rx="3.1" ry="4.4" transform="rotate(288 12 12)"/>'
    '</g><circle cx="12" cy="12" r="2.6" fill="#FFE07D"/></svg>'
)


def _android_label(min_sdk: int) -> str:
    sdk_map = {29: 'Android 10+', 30: 'Android 11+', 31: 'Android 12+', 33: 'Android 13+', 34: 'Android 14+'}
    return sdk_map.get(min_sdk, f'API {min_sdk}+')


@router.get('/download', response_class=HTMLResponse)
def download_page():
    releases = []
    unavailable = []
    for channel, (label, _, _) in EDITIONS.items():
        try:
            release = read_release(channel)
        except HTTPException as error:
            if error.status_code != 503:
                raise
            unavailable.append(label)
            continue
        if release:
            releases.append(release)
    shared_notes = len(releases) > 1 and len({(r.version_code, r.version_name, r.notes) for r in releases}) == 1
    blocks = []
    for release in releases:
        label, edition, description = EDITIONS[release.channel]
        url = release.download_url or '/v1/app/releases/' + release.sha256 + '.apk'
        notes = f'<p class="notes">{escape(release.notes)}</p>' if release.notes and not shared_notes else ''
        tier_tag = '推荐全机型' if release.channel == 'debug' else '轻量高速'
        tier_cls = 'edition-pill' if release.channel == 'debug' else 'edition-pill mint-pill'
        blocks.append(
            f'<section class="card release-card">'
            f'<div class="card-main">'
            f'<div class="card-top"><span class="{tier_cls}">{tier_tag}</span>'
            f'<span class="sdk-pill">{_android_label(release.min_sdk)}</span>'
            f'<span class="abi-pill">{edition.upper()}</span></div>'
            f'<h2>{label}</h2>'
            f'<p class="desc">{description}</p>'
            f'<p class="metadata">v{escape(release.version_name)} (Build {release.version_code}) · {release.size_bytes / 1_000_000:.1f} MB</p>'
            f'<div class="checksum" title="完整 SHA-256 校验值"><span>SHA-256</span><code>{escape(release.sha256)}</code></div>'
            f'{notes}'
            f'</div>'
            f'<div class="card-aside">'
            f'{_qr_badge_svg(release.sha256)}'
            f'<a class="download" href="{escape(url, quote=True)}" aria-label="下载{label}安装包">下载 APK</a>'
            f'</div>'
            f'</section>'
        )
    body = '<div class="release-grid">' + ''.join(blocks) + '</div>' if blocks else ''
    if preview := sakura_preview():
        sha, size, version = preview
        body += (
            '<section class="card release-card sakura-card">'
            '<div class="card-main">'
            '<div class="card-top"><span class="edition-pill sakura-pill">樱花限定预览</span><span class="sdk-pill">Android 10+</span></div>'
            '<h2>樱花粉预览版</h2>'
            '<p class="desc">支持与内测版同时安装。适用于 ARM64 手机，需 Android 10 或更高版本。</p>'
            f'<p class="metadata">v{escape(version)} · {size / 1_000_000:.1f} MB</p>'
            f'<div class="checksum"><span>SHA-256</span><code>{escape(sha)}</code></div>'
            '</div>'
            '<div class="card-aside">'
            f'{_qr_badge_svg(sha)}'
            f'<a class="download sakura-btn" href="/v1/app/releases/{sha}.apk" aria-label="下载樱花粉预览安装包">下载樱花粉预览</a>'
            '</div>'
            '</section>'
        )
    if shared_notes and releases[0].notes:
        body += (
            '<section class="card changes"><h2 class="section-title">'
            + _MINI_BLOSSOM_SVG
            + '版本更新日志 · v'
            + escape(releases[0].version_name)
            + '</h2><p class="notes">'
            + escape(releases[0].notes)
            + '</p></section>'
        )
    if unavailable:
        body += '<p class="card notice-warn">' + '、'.join(unavailable) + '暂时无法下载，请稍后再试。</p>'
    if not body:
        body = '<p class="card notice-empty">安装包准备好后会显示在这里。可先打开上方「端云答辩总控台」体验交互式全链路演示。</p>'
    return HTMLResponse(
        _DOWNLOAD_HEADER + body + _DOWNLOAD_FOOTER,
        status_code=503 if unavailable and not blocks else 200,
        headers={
            'Cache-Control': 'no-store',
            'Content-Security-Policy': "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
        },
    )


_DOWNLOAD_HEADER = '''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ScreenMind · AuraFlow 樱花粉客户端下载</title>
  <link rel="icon" type="image/png" href="/plan-assets/screenmind.png">
  <style>
    :root {
      color-scheme: light;
      --canvas-top: #fff7fa;
      --canvas-bottom: #ffeaf2;
      --surface: rgba(255, 255, 255, .95);
      --surface-frost: rgba(255, 251, 253, .92);
      --surface-alt: #fff0f6;
      --ink: #3d1d2c;
      --muted: #7d4d63;
      --line: #f9c6d9;
      --line-strong: #f49fbe;
      --accent: #e63e7a;
      --accent-soft: #ff6b9d;
      --accent-hover: #d82d6b;
      --accent-2: #ff8ab8;
      --on-button: #ffffff;
      --pill-bg: #ffe4ee;
      --pill-ink: #a62259;
      --mint-bg: #e2fbf0;
      --mint-ink: #126b49;
      --sky-bg: #e6f5ff;
      --sky-ink: #0f5d8f;
      --peach-bg: #fff0e8;
      --peach-ink: #9c4019;
      --lavender-bg: #f3ebff;
      --lavender-ink: #5d2fa6;
      --code-bg: #fff2f7;
      --glow-a: rgba(255, 107, 157, .20);
      --glow-b: rgba(255, 184, 214, .34);
      --glow-c: rgba(179, 124, 255, .12);
      --pillow: 0 10px 28px rgba(236, 102, 152, .14), inset 0 2px 0 rgba(255, 255, 255, .95);
      --pillow-hover: 0 16px 34px rgba(236, 102, 152, .20), inset 0 2px 0 rgba(255, 255, 255, .98);
      --btn-shadow: 0 8px 20px -6px rgba(230, 62, 122, .52), inset 0 2px 0 rgba(255, 255, 255, .36);
      --radius-panel: 26px;
      --radius-control: 999px;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        color-scheme: dark;
        --canvas-top: #1a101b;
        --canvas-bottom: #241626;
        --surface: rgba(38, 23, 41, .90);
        --surface-frost: rgba(45, 27, 49, .88);
        --surface-alt: rgba(62, 36, 66, .82);
        --ink: #fff1f6;
        --muted: #dfb7c8;
        --line: rgba(255, 133, 179, .26);
        --line-strong: rgba(255, 133, 179, .48);
        --accent: #ff85b3;
        --accent-soft: #ff9ec3;
        --accent-hover: #ffa0c5;
        --accent-2: #ff6b9d;
        --on-button: #2a0e1c;
        --pill-bg: rgba(255, 133, 179, .18);
        --pill-ink: #ffb5d2;
        --mint-bg: rgba(46, 201, 138, .18);
        --mint-ink: #7ff0be;
        --sky-bg: rgba(77, 184, 255, .18);
        --sky-ink: #9fd8ff;
        --peach-bg: rgba(255, 138, 91, .20);
        --peach-ink: #ffc1a6;
        --lavender-bg: rgba(179, 124, 255, .20);
        --lavender-ink: #dcc2ff;
        --code-bg: rgba(255, 241, 246, .08);
        --glow-a: rgba(255, 107, 157, .18);
        --glow-b: rgba(179, 124, 255, .15);
        --glow-c: rgba(255, 138, 91, .10);
        --pillow: 0 12px 32px rgba(7, 2, 10, .42), inset 0 1.5px 0 rgba(255, 200, 224, .12);
        --pillow-hover: 0 18px 38px rgba(7, 2, 10, .54), inset 0 1.5px 0 rgba(255, 200, 224, .22);
        --btn-shadow: 0 8px 22px -6px rgba(255, 107, 157, .48), inset 0 2px 0 rgba(255, 255, 255, .32);
      }
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      position: relative;
      overflow-x: hidden;
      margin: 0;
      min-height: 100vh;
      color: var(--ink);
      background:
        radial-gradient(48rem 28rem at 10% -6%, var(--glow-a), transparent 62%),
        radial-gradient(44rem 26rem at 92% 4%, var(--glow-b), transparent 60%),
        radial-gradient(36rem 22rem at 52% 96%, var(--glow-c), transparent 65%),
        linear-gradient(180deg, var(--canvas-top), var(--canvas-bottom));
      font: 1rem/1.64 ui-rounded, "PingFang SC", "Hiragino Maru Gothic ProN", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    }
    .petal-field {
      position: fixed;
      inset: 0;
      pointer-events: none;
      overflow: hidden;
      z-index: 0;
    }
    .petal {
      position: absolute;
      opacity: .52;
      animation: drift 16s ease-in-out infinite;
    }
    .petal.p1 { top: 6%; left: 5%; animation-duration: 15s; }
    .petal.p2 { top: 18%; right: 6%; animation-duration: 18s; animation-delay: -5s; }
    .petal.p3 { bottom: 22%; left: 3%; animation-duration: 20s; animation-delay: -9s; }
    .petal.p4 { bottom: 10%; right: 8%; animation-duration: 17s; animation-delay: -3s; }
    @keyframes drift {
      0%, 100% { transform: translate3d(0, 0, 0) rotate(0deg); }
      50% { transform: translate3d(12px, 18px, 0) rotate(22deg); }
    }
    @keyframes mochiBob {
      0%, 100% { transform: translateY(0); }
      50% { transform: translateY(-4px); }
    }
    .topbar, main { position: relative; z-index: 1; }
    .topbar {
      max-width: 60rem;
      margin: 0 auto;
      padding: 1.15rem clamp(1.2rem, 4vw, 2rem) 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      flex-wrap: wrap;
    }
    .brand-link {
      display: inline-flex;
      align-items: center;
      gap: .65rem;
      padding: .3rem .85rem .3rem .35rem;
      border-radius: 999px;
      background: var(--surface);
      border: 2px solid var(--line);
      box-shadow: var(--pillow);
      text-decoration: none;
      color: var(--ink);
      font-weight: 800;
      letter-spacing: -.01em;
    }
    .brand-link img { width: 2rem; height: 2rem; border-radius: 999px; border: 1.5px solid var(--line); }
    .nav-links { display: flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
    .nav-pill {
      display: inline-flex;
      align-items: center;
      gap: .35rem;
      padding: .48rem 1rem;
      border-radius: 999px;
      border: 2px solid var(--line);
      background: var(--surface);
      color: var(--ink);
      font-size: .875rem;
      font-weight: 700;
      text-decoration: none;
      box-shadow: var(--pillow);
      transition: transform .18s cubic-bezier(.34, 1.56, .64, 1), border-color .16s ease, background .16s ease;
    }
    .nav-pill:hover { border-color: var(--line-strong); transform: translateY(-2px); }
    .nav-pill.primary {
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      border-color: transparent;
      box-shadow: var(--btn-shadow);
    }
    main { max-width: 60rem; margin: 0 auto; padding: clamp(1.6rem, 5vw, 3rem) clamp(1.2rem, 4vw, 2rem) 3.5rem; }
    .hero {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: center;
      gap: 1.5rem;
      margin-bottom: 1.65rem;
      padding: clamp(1.45rem, 4vw, 2.25rem);
      border: 2px solid var(--line);
      border-radius: calc(var(--radius-panel) + 2px);
      background: var(--surface-frost);
      backdrop-filter: blur(18px);
      box-shadow: var(--pillow);
    }
    .hero-head { display: flex; align-items: center; gap: 1.15rem; }
    .mascot-badge {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      width: clamp(4.4rem, 9vw, 5.4rem);
      height: clamp(4.4rem, 9vw, 5.4rem);
      flex: none;
      border-radius: 26px;
      background: radial-gradient(circle at 30% 25%, #fff8fb, var(--pill-bg));
      border: 2px solid var(--line);
      box-shadow: 0 10px 22px -12px rgba(230, 62, 122, .35), inset 0 2px 0 rgba(255, 255, 255, .9);
    }
    .mascot-svg { width: 86%; height: 86%; animation: mochiBob 4.2s ease-in-out infinite; }
    .eyebrow {
      display: inline-flex;
      align-items: center;
      gap: .35rem;
      margin-bottom: .4rem;
      padding: .24rem .78rem;
      border-radius: 999px;
      background: var(--pill-bg);
      color: var(--pill-ink);
      font-size: .78rem;
      font-weight: 800;
      letter-spacing: .04em;
    }
    .mini-blossom { flex: none; vertical-align: -2px; }
    h1, h2, p { margin: 0; }
    h1 {
      font: 800 clamp(1.72rem, 4.5vw, 2.45rem)/1.2 ui-rounded, "PingFang SC", "Microsoft YaHei UI", sans-serif;
      letter-spacing: -.02em;
    }
    .hero-sub { margin-top: .45rem; color: var(--muted); font-size: .96rem; max-width: 42rem; }
    .trust-row { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1.05rem; }
    .trust-chip {
      padding: .34rem .82rem;
      border-radius: 999px;
      border: 1.5px solid var(--line);
      font-size: .8rem;
      font-weight: 700;
    }
    .trust-chip.t-sakura { background: var(--pill-bg); color: var(--pill-ink); border-color: transparent; }
    .trust-chip.t-mint { background: var(--mint-bg); color: var(--mint-ink); border-color: transparent; }
    .trust-chip.t-sky { background: var(--sky-bg); color: var(--sky-ink); border-color: transparent; }
    .trust-chip.t-lavender { background: var(--lavender-bg); color: var(--lavender-ink); border-color: transparent; }
    .hero-actions { display: flex; flex-direction: column; gap: .6rem; min-width: 11.8rem; }
    .hero-cta {
      display: inline-flex;
      justify-content: center;
      align-items: center;
      padding: .72rem 1.25rem;
      border-radius: var(--radius-control);
      text-decoration: none;
      font-weight: 800;
      font-size: .9rem;
      border: 2px solid var(--line);
      background: var(--surface);
      color: var(--ink);
      box-shadow: var(--pillow);
      transition: transform .18s cubic-bezier(.34, 1.56, .64, 1), border-color .16s ease, filter .16s ease;
    }
    .hero-cta.glow {
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      border-color: transparent;
      box-shadow: var(--btn-shadow);
    }
    .hero-cta:hover { transform: translateY(-2px); border-color: var(--line-strong); filter: brightness(1.03); }
    .release-grid { display: grid; gap: 1.05rem; margin-bottom: 1.05rem; }
    .card {
      margin: 0 0 1.05rem;
      padding: clamp(1.3rem, 4vw, 1.8rem);
      border: 2px solid var(--line);
      border-radius: var(--radius-panel);
      background: var(--surface);
      backdrop-filter: blur(14px);
      box-shadow: var(--pillow);
      overflow-wrap: anywhere;
      transition: transform .2s cubic-bezier(.34, 1.56, .64, 1), border-color .18s ease, box-shadow .2s ease;
    }
    .release-grid .card { margin-bottom: 0; }
    .card:hover { border-color: var(--line-strong); box-shadow: var(--pillow-hover); transform: translateY(-2px); }
    .release-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 1.4rem; align-items: center; }
    .sakura-card { background: linear-gradient(145deg, var(--surface) 60%, var(--surface-alt)); }
    .card-top { display: flex; flex-wrap: wrap; gap: .45rem; margin-bottom: .55rem; }
    .edition-pill, .sdk-pill, .abi-pill {
      padding: .22rem .68rem;
      border-radius: 999px;
      font-size: .76rem;
      font-weight: 800;
    }
    .edition-pill { background: var(--pill-bg); color: var(--pill-ink); }
    .mint-pill { background: var(--mint-bg); color: var(--mint-ink); }
    .sdk-pill { background: var(--sky-bg); color: var(--sky-ink); }
    .abi-pill { background: var(--lavender-bg); color: var(--lavender-ink); }
    .sakura-pill { background: var(--peach-bg); color: var(--peach-ink); }
    h2 { font-size: 1.24rem; line-height: 1.35; font-weight: 800; }
    .section-title { display: inline-flex; align-items: center; gap: .4rem; }
    .desc { margin-top: .32rem; color: var(--muted); font-size: .94rem; }
    .metadata { margin-top: .55rem; font-size: .88rem; font-weight: 700; color: var(--ink); }
    .checksum {
      margin-top: .72rem;
      display: flex;
      align-items: baseline;
      gap: .55rem;
      padding: .48rem .78rem;
      border-radius: 14px;
      border: 1.5px dashed var(--line);
      background: var(--code-bg);
      font-size: .76rem;
      color: var(--muted);
    }
    .checksum span { font-weight: 800; flex: none; letter-spacing: .04em; color: var(--pill-ink); }
    .checksum code { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; word-break: break-all; color: var(--ink); }
    .notes { margin-top: .85rem; white-space: pre-wrap; color: var(--ink); font-size: .93rem; }
    .changes h2 { font-size: 1.06rem; margin-bottom: .4rem; }
    .changes .notes { margin-top: .28rem; color: var(--muted); }
    .card-aside { display: flex; flex-direction: column; align-items: center; gap: .75rem; min-width: 9.8rem; }
    .qr-glyph { color: var(--accent); opacity: .94; }
    .download {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 100%;
      min-height: 2.9rem;
      padding: .65rem 1.45rem;
      border-radius: var(--radius-control);
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      font-weight: 800;
      text-decoration: none;
      box-shadow: var(--btn-shadow);
      transition: filter .16s ease, transform .18s cubic-bezier(.34, 1.56, .64, 1);
    }
    .download:hover { filter: brightness(1.06); transform: translateY(-2px); }
    .download:active { transform: scale(.97); }
    .download:focus-visible { outline: 3px solid var(--accent-soft); outline-offset: 4px; }
    .sakura-btn { background: linear-gradient(135deg, #d93678, #ff7eb3); color: #ffffff; }
    .notice-warn { border-color: #ff8a5b; color: var(--ink); background: var(--peach-bg); }
    .steps {
      margin-top: 1.65rem;
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: .95rem;
    }
    .step {
      padding: 1.1rem 1.2rem;
      border-radius: 22px;
      border: 2px solid var(--line);
      background: var(--surface);
      box-shadow: var(--pillow);
    }
    .step-badge {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 1.7rem;
      height: 1.7rem;
      margin-right: .45rem;
      border-radius: 999px;
      font-size: .8rem;
      font-weight: 800;
    }
    .step-badge.s1 { background: var(--pill-bg); color: var(--pill-ink); }
    .step-badge.s2 { background: var(--mint-bg); color: var(--mint-ink); }
    .step-badge.s3 { background: var(--sky-bg); color: var(--sky-ink); }
    .step strong { display: flex; align-items: center; font-size: .92rem; margin-bottom: .35rem; font-weight: 800; }
    .step p { font-size: .83rem; color: var(--muted); }
    footer { margin-top: 1.75rem; font-size: .85rem; color: var(--muted); text-align: center; font-weight: 600; }
    @media (max-width: 46rem) {
      .hero, .release-card { grid-template-columns: 1fr; }
      .hero-actions { flex-direction: row; flex-wrap: wrap; }
      .card-aside { flex-direction: row; justify-content: space-between; width: 100%; }
      .download { width: auto; flex: 1; }
      .steps { grid-template-columns: 1fr; }
    }
    @media (prefers-reduced-motion: reduce) {
      .petal, .mascot-svg { animation: none; }
      .card, .download, .nav-pill, .hero-cta { transition: none; }
      .card:hover, .download:hover, .nav-pill:hover, .hero-cta:hover { transform: none; }
    }
  </style>
</head>
<body>
<div class="petal-field" aria-hidden="true">
  <svg class="petal p1" width="38" height="38" viewBox="0 0 38 38"><path d="M19 4C24 9 30 17 24 28C21 32 17 32 14 28C8 17 14 9 19 4Z" fill="#FFB3D1"/><path d="M19 4L19 11" stroke="#FFF7FA" stroke-width="2" stroke-linecap="round"/></svg>
  <svg class="petal p2" width="30" height="30" viewBox="0 0 38 38"><path d="M19 4C24 9 30 17 24 28C21 32 17 32 14 28C8 17 14 9 19 4Z" fill="#FFC8DF"/></svg>
  <svg class="petal p3" width="34" height="34" viewBox="0 0 38 38"><path d="M19 4C24 9 30 17 24 28C21 32 17 32 14 28C8 17 14 9 19 4Z" fill="#FF9FC5"/></svg>
  <svg class="petal p4" width="28" height="28" viewBox="0 0 38 38"><path d="M19 4C24 9 30 17 24 28C21 32 17 32 14 28C8 17 14 9 19 4Z" fill="#FFD3E6"/></svg>
</div>
<nav class="topbar" aria-label="快捷导航">
  <a class="brand-link" href="/download"><img src="/plan-assets/screenmind.png" width="32" height="32" alt=""><span>ScreenMind · AuraFlow</span></a>
  <div class="nav-links">
    <a class="nav-pill primary" href="/studio">端云答辩总控台</a>
    <a class="nav-pill" href="/plans">方案看板</a>
    <a class="nav-pill" href="/workbench/">Agent 工作台</a>
  </div>
</nav>
<main>
  <section class="hero">
    <div>
      <div class="hero-head">
        <div class="mascot-badge" aria-hidden="true">
          <svg class="mascot-svg" viewBox="0 0 96 96">
            <defs>
              <radialGradient id="mochi" cx="38%" cy="32%" r="68%">
                <stop offset="0%" stop-color="#FFFFFF"/>
                <stop offset="68%" stop-color="#FFE4EF"/>
                <stop offset="100%" stop-color="#FFC2DA"/>
              </radialGradient>
            </defs>
            <ellipse cx="48" cy="84" rx="24" ry="5" fill="#F48FB1" fill-opacity=".28"/>
            <path d="M20 55C20 35 32 24 48 24C64 24 76 35 76 55C76 72 65 81 48 81C31 81 20 72 20 55Z" fill="url(#mochi)" stroke="#E4719D" stroke-width="2.6"/>
            <g transform="translate(61 23) rotate(14)">
              <g fill="#FF85B3" stroke="#D9457E" stroke-width="1.3">
                <ellipse cx="0" cy="-7" rx="3.8" ry="5.5"/>
                <ellipse cx="0" cy="-7" rx="3.8" ry="5.5" transform="rotate(72)"/>
                <ellipse cx="0" cy="-7" rx="3.8" ry="5.5" transform="rotate(144)"/>
                <ellipse cx="0" cy="-7" rx="3.8" ry="5.5" transform="rotate(216)"/>
                <ellipse cx="0" cy="-7" rx="3.8" ry="5.5" transform="rotate(288)"/>
              </g>
              <circle cx="0" cy="0" r="3" fill="#FFE07D"/>
            </g>
            <circle cx="37" cy="53" r="4.3" fill="#3D1D2C"/>
            <circle cx="59" cy="53" r="4.3" fill="#3D1D2C"/>
            <circle cx="38.5" cy="51.4" r="1.5" fill="#FFFFFF"/>
            <circle cx="60.5" cy="51.4" r="1.5" fill="#FFFFFF"/>
            <ellipse cx="29.5" cy="60" rx="5.2" ry="3.2" fill="#FF8AB8" fill-opacity=".58"/>
            <ellipse cx="66.5" cy="60" rx="5.2" ry="3.2" fill="#FF8AB8" fill-opacity=".58"/>
            <path d="M43 60Q45.5 64 48 60.5Q50.5 64 53 60" fill="none" stroke="#3D1D2C" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
            <path d="M18 32L20 27L22 32L27 34L22 36L20 41L18 36L13 34Z" fill="#FFD166"/>
          </svg>
        </div>
        <div>
          <span class="eyebrow">''' + _MINI_BLOSSOM_SVG + '''AURAFLOW SAKURA RELEASE</span>
          <h1>下载 ScreenMind</h1>
          <p class="hero-sub">端侧脱敏感知与多模态云端 SuperAgent 协同引擎 · 让聊天截图自动演化为可验证的樱花灵流时间轴。</p>
        </div>
      </div>
      <div class="trust-row">
        <span class="trust-chip t-sakura">0 原始截图上传</span>
        <span class="trust-chip t-mint">端侧 PII 自动拦截脱敏</span>
        <span class="trust-chip t-sky">高德 MCP 实时天气与 POI</span>
        <span class="trust-chip t-lavender">SHA-256 不可变校验</span>
      </div>
    </div>
    <div class="hero-actions">
      <a class="hero-cta glow" href="/studio">打开端云总控台 →</a>
      <a class="hero-cta" href="/plans">查看方案看板</a>
    </div>
  </section>
'''

_DOWNLOAD_FOOTER = '''  <section class="steps" aria-label="安装与隐私说明">
    <div class="step"><strong><span class="step-badge s1">1</span>核验 SHA-256 下载</strong><p>安装包均使用不可变哈希分发，支持浏览器直接下载与断点续传。</p></div>
    <div class="step"><strong><span class="step-badge s2">2</span>端侧离线 OCR 脱敏</strong><p>截图仅在本机识别并自动拦截手机号、身份证与验证码，从不上传原图。</p></div>
    <div class="step"><strong><span class="step-badge s3">3</span>端云实时联动</strong><p>登录后自动与 /studio 总控台及 /plans 方案看板保持实时状态同步。</p></div>
  </section>
  <footer>''' + _MINI_BLOSSOM_SVG + ''' 安装时请按手机的系统提示确认 · ScreenMind AuraFlow Sakura</footer>
</main>
</body>
</html>'''
