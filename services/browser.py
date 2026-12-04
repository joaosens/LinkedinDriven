from __future__ import annotations

import logging
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

DEFAULT_VIEWPORT = {"width": 1920, "height": 1080}


class BrowserError(RuntimeError):
    """Erro durante a captura de screenshot com Playwright."""


def capture_screenshot(
    url: str,
    output_path: Path,
    timeout_ms: int = 30000,
) -> Path:
    """Abre a URL em Chromium headless (1920x1080), aguarda networkidle e salva screenshot."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Iniciando Chromium headless (1920x1080) para capturar: %s", url)

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport=DEFAULT_VIEWPORT)
                page = context.new_page()
                page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                page.screenshot(path=str(output_path), full_page=False)
            finally:
                browser.close()
    except PlaywrightTimeoutError as exc:
        raise BrowserError(
            f"Timeout ({timeout_ms}ms) aguardando networkidle ao carregar '{url}'."
        ) from exc
    except PlaywrightError as exc:
        raise BrowserError(
            f"Falha no Playwright ao capturar '{url}': {exc}. "
            "Verifique se o Chromium está instalado via 'playwright install chromium'."
        ) from exc

    logger.info("Screenshot salvo em: %s", output_path)
    return output_path
