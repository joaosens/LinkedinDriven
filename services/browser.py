from __future__ import annotations

import html
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

DEFAULT_VIEWPORT = {"width": 1920, "height": 1080}


class BrowserError(RuntimeError):
    """Erro durante a captura de screenshot com Playwright."""


@contextmanager
def _chromium_page(context_label: str) -> Iterator[Page]:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport=DEFAULT_VIEWPORT)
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


def capture_screenshot(
    url: str,
    output_path: Path,
    timeout_ms: int = 30000,
) -> Path:
    """Abre a URL em Chromium headless (1920x1080), aguarda networkidle e salva screenshot."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Iniciando Chromium headless (1920x1080) para capturar: %s", url)

    with _chromium_page(url) as page:
        page.goto(url, wait_until="networkidle", timeout=timeout_ms)
        page.screenshot(path=str(output_path), full_page=False)

    logger.info("Screenshot salvo em: %s", output_path)
    return output_path


def capture_github_showcase(
    repo_url: str,
    overview_path: Path,
    readme_path: Path,
    timeout_ms: int = 30000,
) -> tuple[Path, Path]:
    """Captura a visão geral do repositório no GitHub e a seção do README em 1920x1080."""
    overview_path.parent.mkdir(parents=True, exist_ok=True)
    readme_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Capturando showcase do GitHub via Playwright: %s", repo_url)

    with _chromium_page(repo_url) as page:
        page.goto(repo_url, wait_until="networkidle", timeout=timeout_ms)
        page.screenshot(path=str(overview_path), full_page=False)

        readme_locator = page.locator("#readme").first
        if readme_locator.count() > 0:
            readme_locator.scroll_into_view_if_needed()
            page.evaluate("window.scrollBy(0, -24)")
        else:
            page.evaluate("window.scrollBy(0, 720)")

        page.wait_for_timeout(300)
        page.screenshot(path=str(readme_path), full_page=False)

    logger.info("Capturas do GitHub salvas em: %s e %s", overview_path, readme_path)
    return overview_path, readme_path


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
    output_path.parent.mkdir(parents=True, exist_ok=True)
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

    with _chromium_page("case_study_cover") as page:
        page.set_content(document, wait_until="load")
        page.screenshot(path=str(output_path), full_page=False)

    logger.info("Capa Case Study salva em: %s", output_path)
    return output_path
