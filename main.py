from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from services.browser import BrowserError, capture_screenshot
from services.github import GitHubError, fetch_repo_details
from services.llm import LLMError, generate_linkedin_post
from services.local_server import LocalServerError, run_local_server
from services.webhook import WebhookError, save_local_post, send_to_webhook

ASSETS_DIR = Path("assets")
SCREENSHOT_PATH = ASSETS_DIR / "screenshot.png"
POST_PATH = ASSETS_DIR / "post.txt"


class ConfigError(RuntimeError):
    """Erro de configuração de variáveis de ambiente obrigatórias."""


@dataclass(frozen=True)
class Settings:
    github_token: str
    gemini_api_key: str | None
    groq_api_key: str | None
    webhook_url: str


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def _load_settings() -> Settings:
    load_dotenv()

    github_token = os.getenv("GITHUB_TOKEN", "").strip()
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip() or None
    groq_api_key = os.getenv("GROQ_API_KEY", "").strip() or None
    webhook_url = os.getenv("WEBHOOK_URL", "").strip()

    missing: list[str] = []
    if not github_token:
        missing.append("GITHUB_TOKEN")
    if not webhook_url:
        missing.append("WEBHOOK_URL")
    if not gemini_api_key and not groq_api_key:
        missing.append("GEMINI_API_KEY ou GROQ_API_KEY")

    if missing:
        raise ConfigError(
            "Variáveis obrigatórias ausentes no .env: " + ", ".join(missing)
        )

    return Settings(
        github_token=github_token,
        gemini_api_key=gemini_api_key,
        groq_api_key=groq_api_key,
        webhook_url=webhook_url,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera posts técnicos para o LinkedIn a partir de repositórios do GitHub."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="Repositório no formato 'usuario/nome-do-repo'.",
    )
    parser.add_argument(
        "--local-cmd",
        default=None,
        help="Comando para subir localhost caso o repositório não tenha domínio (homepage).",
    )
    parser.add_argument(
        "--local-url",
        default=None,
        help="URL localhost esperada pelo comando local (ex: http://localhost:3000).",
    )
    parser.add_argument(
        "--local-dir",
        type=Path,
        default=None,
        help="Diretório local do projeto para evitar clone temporário no fallback localhost.",
    )
    return parser.parse_args()


def _capture_with_fallback(
    repo_slug: str,
    homepage: str | None,
    github_token: str,
    args: argparse.Namespace,
    logger: logging.Logger,
) -> None:
    if homepage:
        capture_screenshot(homepage, SCREENSHOT_PATH)
        return

    logger.info("Campo 'homepage' vazio. Ativando fallback de servidor localhost...")
    with run_local_server(
        repo_slug=repo_slug,
        token=github_token,
        local_dir=args.local_dir,
        local_cmd=args.local_cmd,
        local_url=args.local_url,
    ) as local_url:
        capture_screenshot(local_url, SCREENSHOT_PATH)


def main() -> int:
    _configure_logging()
    logger = logging.getLogger(__name__)
    args = _parse_args()

    try:
        settings = _load_settings()
        repo = fetch_repo_details(args.repo, settings.github_token)
        _capture_with_fallback(
            repo_slug=repo.full_name,
            homepage=repo.homepage,
            github_token=settings.github_token,
            args=args,
            logger=logger,
        )

        post_text = generate_linkedin_post(
            repo_name=repo.full_name,
            homepage=repo.homepage,
            readme=repo.readme,
            gemini_api_key=settings.gemini_api_key,
            groq_api_key=settings.groq_api_key,
        )

        save_local_post(post_text, POST_PATH)
        send_to_webhook(
            webhook_url=settings.webhook_url,
            repo_name=repo.full_name,
            homepage=repo.homepage,
            post_text=post_text,
            screenshot_path=SCREENSHOT_PATH,
        )
    except (
        ConfigError,
        GitHubError,
        LocalServerError,
        BrowserError,
        LLMError,
        WebhookError,
    ) as exc:
        logger.error("Execução interrompida: %s", exc)
        return 1
    except KeyboardInterrupt:
        logger.warning("Execução cancelada pelo usuário.")
        return 130

    logger.info("Pipeline concluído com sucesso.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
