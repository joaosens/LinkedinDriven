from __future__ import annotations

import base64
import html
import logging
import mimetypes
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

DEFAULT_VIEWPORT = {"width": 1920, "height": 1080}
SQUARE_VIEWPORT = {"width": 1080, "height": 1080}
ColorScheme = Literal["dark", "light", "no-preference"]


class BrowserError(RuntimeError):
    """Erro durante a captura de screenshot com Playwright."""


@contextmanager
def _chromium_page(
    context_label: str,
    color_scheme: ColorScheme | None = None,
    viewport: dict[str, int] | None = None,
) -> Iterator[Page]:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context_kwargs: dict = {"viewport": viewport or DEFAULT_VIEWPORT}
                if color_scheme is not None:
                    context_kwargs["color_scheme"] = color_scheme
                context = browser.new_context(**context_kwargs)
                yield context.new_page()
            finally:
                browser.close()
    except PlaywrightTimeoutError as exc:
        raise BrowserError(f"Timeout no Playwright ({context_label}): {exc}") from exc
    except PlaywrightError as exc:
        raise BrowserError(
            f"Falha no Playwright ({context_label}): {exc}. "
            "Verifique se o Chromium está instalado via 'playwright install chromium'."
        ) from exc


def _save_screenshot(page: Page, output_path: Path) -> Path:
    """Captura bytes PNG e grava de forma atômica evitando falhas de I/O no Windows."""
    resolved = output_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    png_bytes = page.screenshot(full_page=False)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(resolved.parent),
            prefix=f".{resolved.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_file.write(png_bytes)
            tmp_path = Path(tmp_file.name)

        try:
            os.replace(tmp_path, resolved)
        except OSError:
            if resolved.exists():
                resolved.chmod(0o666)
                resolved.unlink()
            os.replace(tmp_path, resolved)
    except OSError as exc:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise BrowserError(f"Não foi possível salvar screenshot em '{resolved}': {exc}") from exc

    return resolved


def capture_screenshot(
    url: str,
    output_path: Path,
    timeout_ms: int = 30000,
) -> Path:
    """Abre a URL em Chromium headless (1920x1080), aguarda networkidle e salva screenshot."""
    logger.info("Iniciando Chromium headless (1920x1080) para capturar: %s", url)

    with _chromium_page(url) as page:
        page.goto(url, wait_until="networkidle", timeout=timeout_ms)
        _save_screenshot(page, output_path)

    logger.info("Screenshot salvo em: %s", output_path)
    return output_path


def capture_github_showcase(
    repo_url: str,
    output_dir: Path,
    timeout_ms: int = 30000,
    max_readme_shots: int = 10,
) -> tuple[Path, list[Path]]:
    """Captura o repositório no GitHub em tema Dark (overview das pastas + README completo) em 1920x1080."""
    logger.info("Capturando showcase completo do GitHub (Dark Mode) via Playwright: %s", repo_url)
    output_dir.mkdir(parents=True, exist_ok=True)

    for stale_path in [
        output_dir / "02_github_overview.png",
        output_dir / "03_github_readme.png",
        *output_dir.glob("*_github_readme_part*.png"),
    ]:
        stale_path.unlink(missing_ok=True)

    overview_path = output_dir / "02_github_overview.png"
    readme_paths: list[Path] = []

    with _chromium_page(repo_url, color_scheme="dark") as page:
        page.goto(repo_url, wait_until="load", timeout=timeout_ms)
        try:
            page.wait_for_selector("article.markdown-body, #readme", timeout=10000)
        except PlaywrightTimeoutError:
            pass
        page.wait_for_timeout(800)
        page.evaluate(
            """() => {
                const root = document.documentElement;
                root.setAttribute('data-color-mode', 'dark');
                root.setAttribute('data-dark-theme', 'dark');
                window.scrollTo(0, 0);
            }"""
        )
        page.wait_for_timeout(150)
        _save_screenshot(page, overview_path)

        metrics = page.evaluate(
            """() => {
                const readmeEl = document.querySelector('#readme, article.markdown-body');
                const scrollHeight = document.documentElement.scrollHeight;
                const viewportHeight = window.innerHeight;
                if (readmeEl) {
                    const rect = readmeEl.getBoundingClientRect();
                    return {
                        readmeTop: Math.max(0, Math.round(window.scrollY + rect.top)),
                        readmeBottom: Math.round(window.scrollY + rect.bottom),
                        scrollHeight,
                        viewportHeight,
                    };
                }
                return {
                    readmeTop: 720,
                    readmeBottom: scrollHeight,
                    scrollHeight,
                    viewportHeight,
                };
            }"""
        )

        viewport_height = int(metrics["viewportHeight"]) or DEFAULT_VIEWPORT["height"]
        scroll_height = int(metrics["scrollHeight"])
        readme_top = int(metrics["readmeTop"])
        readme_bottom = int(metrics["readmeBottom"])

        max_scroll = max(0, scroll_height - viewport_height)
        start_y = min(max(0, readme_top - 64), max_scroll)
        step = 940

        current_y = start_y
        part_idx = 1
        captured_ys: list[int] = []

        while len(readme_paths) < max_readme_shots:
            target_y = min(current_y, max_scroll)
            if captured_ys and target_y <= captured_ys[-1]:
                break

            page.evaluate(f"window.scrollTo(0, {target_y})")
            page.wait_for_timeout(250)

            file_num = part_idx + 2
            part_path = output_dir / f"{file_num:02d}_github_readme_part{part_idx}.png"
            _save_screenshot(page, part_path)
            readme_paths.append(part_path)
            captured_ys.append(target_y)

            if target_y >= max_scroll or (target_y + viewport_height) >= readme_bottom:
                break

            current_y = target_y + step
            part_idx += 1

    logger.info(
        "Capturas do GitHub salvas: %s + %d parte(s) do README.",
        overview_path,
        len(readme_paths),
    )
    return overview_path, readme_paths


def render_linkedin_typographic_post(
    background_path: Path,
    output_path: Path,
    repo_name: str,
    eyebrow: str,
    headline: str,
    subheadline: str,
    tags: list[str],
) -> Path:
    """Renderiza template tipográfico 1:1 (1080x1080) sobre uma imagem de fundo via Playwright."""
    if not background_path.is_file():
        raise BrowserError(f"Imagem de fundo não encontrada: {background_path}")

    logger.info("Renderizando template tipográfico 1:1 (1080x1080) em: %s", output_path)
    mime_type, _ = mimetypes.guess_type(background_path.name)
    resolved_mime = mime_type or "image/png"
    bg_b64 = base64.b64encode(background_path.read_bytes()).decode("ascii")
    bg_data_uri = f"data:{resolved_mime};base64,{bg_b64}"

    tags_html = "".join(
        f'<span class="tag">{html.escape(tag)}</span>' for tag in tags[:4]
    )

    document = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1080px;
    height: 1080px;
    position: relative;
    overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    color: #f8fafc;
    background-color: #060913;
    background-image: url("{bg_data_uri}");
    background-size: cover;
    background-position: center;
  }}
  .scrim {{
    position: absolute;
    inset: 0;
    background: linear-gradient(
      180deg,
      rgba(6, 9, 19, 0.62) 0%,
      rgba(6, 9, 19, 0.08) 36%,
      rgba(6, 9, 19, 0.78) 70%,
      rgba(6, 9, 19, 0.95) 100%
    );
  }}
  .content {{
    position: relative;
    z-index: 1;
    width: 100%;
    height: 100%;
    padding: 52px 60px 58px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .top-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
  }}
  .eyebrow-pill {{
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: #38bdf8;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.35);
    backdrop-filter: blur(10px);
    padding: 10px 18px;
    border-radius: 999px;
  }}
  .repo-badge {{
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 16px;
    color: #e2e8f0;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(148, 163, 184, 0.28);
    backdrop-filter: blur(10px);
    padding: 10px 18px;
    border-radius: 999px;
    max-width: 460px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .bottom-block {{
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .accent-line {{
    width: 72px;
    height: 5px;
    border-radius: 999px;
    background: #38bdf8;
  }}
  h1 {{
    font-size: 54px;
    font-weight: 800;
    line-height: 1.08;
    letter-spacing: -0.03em;
    color: #ffffff;
    text-shadow: 0 4px 24px rgba(0, 0, 0, 0.45);
  }}
  .subheadline {{
    font-size: 24px;
    line-height: 1.38;
    color: #e2e8f0;
    max-width: 920px;
    text-shadow: 0 2px 14px rgba(0, 0, 0, 0.5);
  }}
  .tags {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 6px;
  }}
  .tag {{
    font-size: 16px;
    font-weight: 600;
    color: #e0f2fe;
    background: rgba(14, 116, 144, 0.42);
    border: 1px solid rgba(56, 189, 248, 0.38);
    backdrop-filter: blur(8px);
    padding: 8px 16px;
    border-radius: 10px;
  }}
</style>
</head>
<body>
  <div class="scrim"></div>
  <div class="content">
    <div class="top-bar">
      <span class="eyebrow-pill">{html.escape(eyebrow)}</span>
      <span class="repo-badge">{html.escape(repo_name)}</span>
    </div>
    <div class="bottom-block">
      <div class="accent-line"></div>
      <h1>{html.escape(headline)}</h1>
      <p class="subheadline">{html.escape(subheadline)}</p>
      <div class="tags">{tags_html}</div>
    </div>
  </div>
</body>
</html>"""

    with _chromium_page("linkedin_typographic_post", color_scheme="dark", viewport=SQUARE_VIEWPORT) as page:
        page.set_content(document, wait_until="load")
        _save_screenshot(page, output_path)

    logger.info("Template tipográfico 1:1 salvo em: %s", output_path)
    return output_path


def render_case_study_cover(
    output_path: Path,
    repo_name: str,
    headline: str,
    subheadline: str,
    stack: list[str],
    highlights: list[str],
    repo_url: str,
) -> Path:
    """Renderiza uma capa executiva de Case Study (1920x1080) via Playwright."""
    logger.info("Renderizando capa Case Study (1920x1080) em: %s", output_path)

    stack_badges = "".join(
        f'<span class="badge">{html.escape(item)}</span>' for item in stack[:8]
    )
    highlight_cards = "".join(
        f'<div class="card"><span class="bullet">0{idx}</span><p>{html.escape(item)}</p></div>'
        for idx, item in enumerate(highlights[:4], start=1)
    )

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px;
    height: 1080px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    background: radial-gradient(circle at 15% 15%, #162447 0%, #0b1120 55%, #060913 100%);
    color: #f8fafc;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: 84px 104px;
    overflow: hidden;
  }}
  .top-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid rgba(148, 163, 184, 0.2);
    padding-bottom: 28px;
  }}
  .eyebrow {{
    font-size: 20px;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: #38bdf8;
    font-weight: 700;
  }}
  .repo-pill {{
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 20px;
    color: #cbd5e1;
    background: rgba(30, 41, 59, 0.85);
    border: 1px solid rgba(148, 163, 184, 0.25);
    padding: 10px 20px;
    border-radius: 999px;
  }}
  .hero {{
    margin-top: 20px;
  }}
  h1 {{
    font-size: 74px;
    line-height: 1.08;
    letter-spacing: -0.025em;
    max-width: 1500px;
    color: #ffffff;
    margin-bottom: 24px;
  }}
  .subheadline {{
    font-size: 30px;
    line-height: 1.45;
    color: #cbd5e1;
    max-width: 1380px;
  }}
  .highlights {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 24px;
    margin: 36px 0;
  }}
  .card {{
    background: rgba(15, 23, 42, 0.82);
    border: 1px solid rgba(56, 189, 248, 0.22);
    border-radius: 16px;
    padding: 26px 30px;
    display: flex;
    align-items: flex-start;
    gap: 20px;
  }}
  .bullet {{
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 20px;
    font-weight: 700;
    color: #38bdf8;
    background: rgba(56, 189, 248, 0.12);
    padding: 6px 12px;
    border-radius: 8px;
    flex-shrink: 0;
  }}
  .card p {{
    font-size: 23px;
    line-height: 1.4;
    color: #e2e8f0;
  }}
  .footer {{
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 32px;
    border-top: 1px solid rgba(148, 163, 184, 0.2);
    padding-top: 28px;
  }}
  .badges {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
  }}
  .badge {{
    font-size: 20px;
    font-weight: 600;
    color: #e0f2fe;
    background: rgba(14, 116, 144, 0.35);
    border: 1px solid rgba(56, 189, 248, 0.35);
    padding: 10px 18px;
    border-radius: 10px;
  }}
  .repo-url {{
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 18px;
    color: #94a3b8;
    white-space: nowrap;
  }}
</style>
</head>
<body>
  <div class="top-bar">
    <span class="eyebrow">Engineering Case Study</span>
    <span class="repo-pill">{html.escape(repo_name)}</span>
  </div>
  <div class="hero">
    <h1>{html.escape(headline)}</h1>
    <p class="subheadline">{html.escape(subheadline)}</p>
  </div>
  <div class="highlights">
    {highlight_cards}
  </div>
  <div class="footer">
    <div class="badges">{stack_badges}</div>
    <div class="repo-url">{html.escape(repo_url)}</div>
  </div>
</body>
</html>"""

    with _chromium_page("case_study_cover", color_scheme="dark") as page:
        page.set_content(document, wait_until="load")
        _save_screenshot(page, output_path)

    logger.info("Capa Case Study salva em: %s", output_path)
    return output_path
