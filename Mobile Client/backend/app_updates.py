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
    """Deterministic decorative verification matrix derived from the APK SHA-256 digest."""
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
                cells.append(f'<rect x="{6 + c * 6}" y="{6 + r * 6}" width="4.8" height="4.8" rx="1.2" fill="currentColor"/>')
    return (
        '<svg class="qr-glyph" viewBox="0 0 54 54" width="54" height="54" aria-hidden="true">'
        '<rect x="1" y="1" width="52" height="52" rx="10" fill="none" stroke="currentColor" stroke-opacity=".28" stroke-width="1.5"/>'
        + ''.join(cells)
        + '</svg>'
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
        blocks.append(
            f'<section class="card release-card">'
            f'<div class="card-main">'
            f'<div class="card-top"><span class="edition-pill">{tier_tag}</span>'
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
            '<div class="card-top"><span class="edition-pill sakura-pill">限定主题预览</span><span class="sdk-pill">Android 10+</span></div>'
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
            '<section class="card changes"><h2>版本更新日志 · v'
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
  <title>ScreenMind · AuraFlow 灵流客户端下载</title>
  <link rel="icon" type="image/png" href="/plan-assets/screenmind.png">
  <style>
    :root {
      color-scheme: light;
      --canvas: #f4f7fc;
      --surface: rgba(255, 255, 255, .92);
      --surface-alt: #eef3fb;
      --ink: #0f1c33;
      --muted: #52637c;
      --line: rgba(24, 52, 98, .12);
      --accent: #0077ff;
      --accent-2: #00b8d9;
      --accent-ink: #005fd1;
      --on-button: #ffffff;
      --glow-a: rgba(0, 184, 217, .16);
      --glow-b: rgba(129, 140, 248, .14);
      --pill-bg: rgba(0, 119, 255, .09);
      --pill-ink: #0c53b7;
      --code-bg: rgba(15, 28, 51, .05);
      --sakura: #db2777;
      --radius-panel: 22px;
      --radius-control: 14px;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        color-scheme: dark;
        --canvas: #070b14;
        --surface: rgba(16, 24, 40, .84);
        --surface-alt: rgba(24, 35, 58, .78);
        --ink: #ecf3ff;
        --muted: #9eb0cc;
        --line: rgba(148, 179, 232, .16);
        --accent: #00e5ff;
        --accent-2: #6366f1;
        --accent-ink: #5ef0ff;
        --on-button: #061322;
        --glow-a: rgba(0, 229, 255, .16);
        --glow-b: rgba(192, 132, 252, .14);
        --pill-bg: rgba(0, 229, 255, .12);
        --pill-ink: #72f2ff;
        --code-bg: rgba(255, 255, 255, .06);
        --sakura: #f472b6;
      }
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      color: var(--ink);
      background:
        radial-gradient(52rem 28rem at 14% -4%, var(--glow-a), transparent 62%),
        radial-gradient(46rem 24rem at 92% 6%, var(--glow-b), transparent 60%),
        var(--canvas);
      font: 1rem/1.62 "PingFang SC", "SF Pro Display", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
    }
    .topbar {
      max-width: 60rem;
      margin: 0 auto;
      padding: 1.1rem clamp(1.2rem, 4vw, 2rem) 0;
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
      text-decoration: none;
      color: var(--ink);
      font-weight: 700;
      letter-spacing: -.01em;
    }
    .brand-link img { width: 2rem; height: 2rem; border-radius: 8px; }
    .nav-links { display: flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
    .nav-pill {
      display: inline-flex;
      align-items: center;
      gap: .35rem;
      padding: .45rem .9rem;
      border-radius: 999px;
      border: 1px solid var(--line);
      background: var(--surface);
      color: var(--ink);
      font-size: .875rem;
      font-weight: 600;
      text-decoration: none;
      transition: transform .15s ease, border-color .15s ease, background .15s ease;
    }
    .nav-pill:hover { border-color: var(--accent); transform: translateY(-1px); }
    .nav-pill.primary {
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      border-color: transparent;
    }
    main { max-width: 60rem; margin: 0 auto; padding: clamp(1.8rem, 5vw, 3.2rem) clamp(1.2rem, 4vw, 2rem) 3.5rem; }
    .hero {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: center;
      gap: 1.5rem;
      margin-bottom: 1.8rem;
      padding: clamp(1.4rem, 4vw, 2.2rem);
      border: 1px solid var(--line);
      border-radius: calc(var(--radius-panel) + 4px);
      background: var(--surface);
      backdrop-filter: blur(18px);
      box-shadow: 0 20px 44px -30px rgba(7, 15, 35, .45);
    }
    .hero-head { display: flex; align-items: center; gap: 1.15rem; }
    .hero-head img { width: clamp(3.2rem, 7vw, 4.4rem); height: auto; border-radius: 16px; flex: none; }
    .eyebrow {
      display: inline-block;
      margin-bottom: .35rem;
      padding: .2rem .65rem;
      border-radius: 999px;
      background: var(--pill-bg);
      color: var(--pill-ink);
      font-size: .78rem;
      font-weight: 700;
      letter-spacing: .04em;
    }
    h1, h2, p { margin: 0; }
    h1 {
      font: 800 clamp(1.7rem, 4.5vw, 2.45rem)/1.18 ui-rounded, "PingFang SC", "Microsoft YaHei UI", sans-serif;
      letter-spacing: -.025em;
    }
    .hero-sub { margin-top: .45rem; color: var(--muted); font-size: .96rem; max-width: 42rem; }
    .trust-row { display: flex; flex-wrap: wrap; gap: .55rem; margin-top: 1rem; }
    .trust-chip {
      padding: .3rem .72rem;
      border-radius: 10px;
      background: var(--surface-alt);
      border: 1px solid var(--line);
      font-size: .8rem;
      color: var(--muted);
      font-weight: 600;
    }
    .hero-actions { display: flex; flex-direction: column; gap: .55rem; min-width: 11.5rem; }
    .hero-cta {
      display: inline-flex;
      justify-content: center;
      align-items: center;
      padding: .68rem 1.15rem;
      border-radius: var(--radius-control);
      text-decoration: none;
      font-weight: 700;
      font-size: .9rem;
      border: 1px solid var(--line);
      background: var(--surface-alt);
      color: var(--ink);
      transition: transform .15s ease, border-color .15s ease;
    }
    .hero-cta.glow {
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      border-color: transparent;
    }
    .hero-cta:hover { transform: translateY(-1px); border-color: var(--accent); }
    .release-grid { display: grid; gap: 1rem; margin-bottom: 1rem; }
    .card {
      margin: 0 0 1rem;
      padding: clamp(1.25rem, 4vw, 1.75rem);
      border: 1px solid var(--line);
      border-radius: var(--radius-panel);
      background: var(--surface);
      backdrop-filter: blur(14px);
      box-shadow: 0 12px 30px -24px rgba(10, 22, 48, .38);
      overflow-wrap: anywhere;
      transition: transform .18s ease, border-color .18s ease;
    }
    .release-grid .card { margin-bottom: 0; }
    .card:hover { border-color: var(--accent); }
    .release-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 1.4rem; align-items: center; }
    .card-top { display: flex; flex-wrap: wrap; gap: .45rem; margin-bottom: .55rem; }
    .edition-pill, .sdk-pill, .abi-pill {
      padding: .18rem .58rem;
      border-radius: 999px;
      font-size: .75rem;
      font-weight: 700;
    }
    .edition-pill { background: var(--pill-bg); color: var(--pill-ink); }
    .sdk-pill, .abi-pill { background: var(--surface-alt); color: var(--muted); border: 1px solid var(--line); }
    .sakura-pill { background: rgba(244, 114, 182, .16); color: var(--sakura); }
    h2 { font-size: 1.24rem; line-height: 1.35; }
    .desc { margin-top: .3rem; color: var(--muted); font-size: .94rem; }
    .metadata { margin-top: .5rem; font-size: .88rem; font-weight: 600; color: var(--ink); }
    .checksum {
      margin-top: .7rem;
      display: flex;
      align-items: baseline;
      gap: .55rem;
      padding: .45rem .7rem;
      border-radius: 10px;
      background: var(--code-bg);
      font-size: .76rem;
      color: var(--muted);
    }
    .checksum span { font-weight: 700; flex: none; letter-spacing: .04em; }
    .checksum code { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; word-break: break-all; color: var(--ink); }
    .notes { margin-top: .85rem; white-space: pre-wrap; color: var(--ink); font-size: .93rem; }
    .changes h2 { font-size: 1.05rem; margin-bottom: .4rem; }
    .changes .notes { margin-top: .25rem; color: var(--muted); }
    .card-aside { display: flex; flex-direction: column; align-items: center; gap: .75rem; min-width: 9.5rem; }
    .qr-glyph { color: var(--accent); opacity: .9; }
    .download {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 100%;
      min-height: 2.85rem;
      padding: .62rem 1.4rem;
      border-radius: var(--radius-control);
      background: linear-gradient(135deg, var(--accent), var(--accent-2));
      color: var(--on-button);
      font-weight: 700;
      text-decoration: none;
      transition: filter .16s ease, transform .14s ease;
    }
    .download:hover { filter: brightness(1.08); }
    .download:active { transform: scale(.98); }
    .download:focus-visible { outline: 3px solid var(--accent); outline-offset: 4px; }
    .sakura-btn { background: linear-gradient(135deg, #ec4899, #f472b6); color: #fff; }
    .notice-warn { border-color: rgba(245, 158, 11, .45); color: var(--ink); }
    .steps {
      margin-top: 1.6rem;
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: .85rem;
    }
    .step {
      padding: 1rem 1.1rem;
      border-radius: 16px;
      border: 1px solid var(--line);
      background: var(--surface);
    }
    .step strong { display: block; font-size: .9rem; margin-bottom: .25rem; }
    .step p { font-size: .82rem; color: var(--muted); }
    footer { margin-top: 1.6rem; font-size: .85rem; color: var(--muted); text-align: center; }
    @media (max-width: 46rem) {
      .hero, .release-card { grid-template-columns: 1fr; }
      .hero-actions { flex-direction: row; flex-wrap: wrap; }
      .card-aside { flex-direction: row; justify-content: space-between; width: 100%; }
      .download { width: auto; flex: 1; }
      .steps { grid-template-columns: 1fr; }
    }
    @media (prefers-reduced-motion: reduce) {
      .card, .download, .nav-pill, .hero-cta { transition: none; }
    }
  </style>
</head>
<body>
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
        <img src="/plan-assets/screenmind.png" width="68" height="68" alt="">
        <div>
          <span class="eyebrow">AURAFLOW LIVE RELEASE</span>
          <h1>下载 ScreenMind</h1>
          <p class="hero-sub">端侧脱敏感知与多模态云端 SuperAgent 协同引擎 · 让聊天截图自动演化为可验证的灵流时间轴。</p>
        </div>
      </div>
      <div class="trust-row">
        <span class="trust-chip">0 原始截图上传</span>
        <span class="trust-chip">端侧 PII 自动拦截脱敏</span>
        <span class="trust-chip">高德 MCP 实时天气与 POI</span>
        <span class="trust-chip">SHA-256 不可变校验</span>
      </div>
    </div>
    <div class="hero-actions">
      <a class="hero-cta glow" href="/studio">打开端云总控台 →</a>
      <a class="hero-cta" href="/plans">查看方案看板</a>
    </div>
  </section>
'''

_DOWNLOAD_FOOTER = '''  <section class="steps" aria-label="安装与隐私说明">
    <div class="step"><strong>1. 核验 SHA-256 下载</strong><p>安装包均使用不可变哈希分发，支持浏览器直接下载与断点续传。</p></div>
    <div class="step"><strong>2. 端侧离线 OCR 脱敏</strong><p>截图仅在本机识别并自动拦截手机号、身份证与验证码，从不上传原图。</p></div>
    <div class="step"><strong>3. 端云实时联动</strong><p>登录后自动与 /studio 总控台及 /plans 方案看板保持实时状态同步。</p></div>
  </section>
  <footer>安装时请按手机的系统提示确认 · ScreenMind AuraFlow</footer>
</main>
</body>
</html>'''
