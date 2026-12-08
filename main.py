from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from services.browser import (
    BrowserError,
    capture_github_showcase,
    capture_screenshot,
    render_case_study_cover,
)
from services.github import GitHubError, RepoDetails, fetch_repo_details
from services.llm import (
    LLMError,
    generate_linkedin_post,
    generate_upwork_project,
)
from services.local_server import (
    LocalServerError,
    NoLocalWebServerDetected,
    run_local_server,
)
from services.upwork import save_upwork_project_guide
from services.webhook import WebhookError, save_local_post, send_to_webhook

ASSETS_DIR = Path("assets")
SCREENSHOT_PATH = ASSETS_DIR / "screenshot.png"
POST_PATH = ASSETS_DIR / "post.txt"

UPWORK_DIR = ASSETS_DIR / "upwork"
UPWORK_COVER_PATH = UPWORK_DIR / "01_case_study_cover.png"
UPWORK_LIVE_PATH = UPWORK_DIR / "02_live_application.png"
UPWORK_GH_OVERVIEW_PATH = UPWORK_DIR / "02_github_overview.png"
UPWORK_GH_README_PATH = UPWORK_DIR / "03_github_readme.png"
UPWORK_GUIDE_PATH = UPWORK_DIR / "upwork_project.txt"


class ConfigError(RuntimeError):
    """Erro de configuração de variáveis de ambiente obrigatórias."""


@dataclass(frozen=True)
class Settings:
    github_token: str
    gemini_api_key: str | None
    groq_api_key: str | None
    webhook_url: str | None


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def _load_settings(require_webhook: bool) -> Settings:
    load_dotenv()

    github_token = os.getenv("GITHUB_TOKEN", "").strip()
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip() or None
    groq_api_key = os.getenv("GROQ_API_KEY", "").strip() or None
    webhook_url = os.getenv("WEBHOOK_URL", "").strip() or None

    missing: list[str] = []
    if not github_token:
        missing.append("GITHUB_TOKEN")
    if require_webhook and not webhook_url:
        missing.append("WEBHOOK_URL")
    if not gemini_api_key and not groq_key_present(groq_api_key):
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


def groq_key_present(groq_api_key: str | None) -> bool:
    return bool(groq_api_key)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera conteúdo técnico para LinkedIn e Upwork a partir de repositórios do GitHub."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="Repositório no formato 'usuario/nome-do-repo'.",
    )
    parser.add_argument(
        "--target",
        choices=("all", "linkedin", "upwork"),
        default="all",
        help="Destino de saída: 'linkedin', 'upwork' ou 'all' (padrão: all).",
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


def _capture_live_or_local(
    repo: RepoDetails,
    github_token: str,
    args: argparse.Namespace,
    logger: logging.Logger,
) -> bool:
    """Tenta capturar aplicação em produção ou localhost. Retorna True se capturou app web."""
    if repo.homepage:
        capture_screenshot(repo.homepage, SCREENSHOT_PATH)
        return True

    logger.info("Campo 'homepage' vazio. Tentando fallback de servidor localhost...")
    try:
        with run_local_server(
            repo_slug=repo.full_name,
            token=github_token,
            local_dir=args.local_dir,
            local_cmd=args.local_cmd,
            local_url=args.local_url,
        ) as local_url:
            capture_screenshot(local_url, SCREENSHOT_PATH)
            return True
    except NoLocalWebServerDetected as exc:
        if args.local_cmd:
            raise
        logger.info(
            "%s Prosseguindo com captura visual do repositório + Case Study Cover.",
            exc,
        )
        return False


def _run_upwork_pipeline(
    repo: RepoDetails,
    settings: Settings,
    has_live_app_shot: bool,
    github_shots: tuple[Path, Path] | None,
) -> Path:
    upwork_copy = generate_upwork_project(
        repo_name=repo.full_name,
        homepage=repo.homepage,
        readme=repo.readme,
        language=repo.language,
        description=repo.description,
        gemini_api_key=settings.gemini_api_key,
        groq_api_key=settings.groq_api_key,
    )

    render_case_study_cover(
        output_path=UPWORK_COVER_PATH,
        repo_name=repo.full_name,
        headline=upwork_copy.cover_headline,
        subheadline=upwork_copy.cover_subheadline,
        stack=upwork_copy.tech_stack,
        highlights=upwork_copy.architecture_highlights,
        repo_url=repo.html_url,
    )

    saved_images: list[tuple[str, Path, str]] = [
        ("Case Study Cover (1920x1080)", UPWORK_COVER_PATH, upwork_copy.image_captions["cover"])
    ]

    if has_live_app_shot and SCREENSHOT_PATH.exists():
        UPWORK_LIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SCREENSHOT_PATH, UPWORK_LIVE_PATH)
        saved_images.append(
            (
                "Live Application Screenshot (1920x1080)",
                UPWORK_LIVE_PATH,
                upwork_copy.image_captions["primary_visual"],
            )
        )
    elif github_shots is not None:
        overview_path, readme_path = github_shots
        saved_images.append(
            (
                "GitHub Repository Overview (1920x1080)",
                overview_path,
                upwork_copy.image_captions["primary_visual"],
            )
        )
        saved_images.append(
            (
                "Architecture & Documentation Preview (1920x1080)",
                readme_path,
                upwork_copy.image_captions["secondary_visual"],
            )
        )

    save_upwork_project_guide(
        copy=upwork_copy,
        repo_url=repo.html_url,
        homepage=repo.homepage,
        saved_images=saved_images,
        output_path=UPWORK_GUIDE_PATH,
    )
    return UPWORK_COVER_PATH


def main() -> int:
    _configure_logging()
    logger = logging.getLogger(__name__)
    args = _parse_args()

    include_linkedin = args.target in ("all", "linkedin")
    include_upwork = args.target in ("all", "upwork")

    try:
        settings = _load_settings(require_webhook=include_linkedin)
        repo = fetch_repo_details(args.repo, settings.github_token)

        has_live_app_shot = _capture_live_or_local(
            repo=repo,
            github_token=settings.github_token,
            args=args,
            logger=logger,
        )

        github_shots: tuple[Path, Path] | None = None
        if not has_live_app_shot and not repo.is_private:
            github_shots = capture_github_showcase(
                repo.html_url,
                overview_path=UPWORK_GH_OVERVIEW_PATH,
                readme_path=UPWORK_GH_README_PATH,
            )

        cover_path: Path | None = None
        if include_upwork:
            cover_path = _run_upwork_pipeline(
                repo=repo,
                settings=settings,
                has_live_app_shot=has_live_app_shot,
                github_shots=github_shots,
            )

        if include_linkedin:
            if not has_live_app_shot:
                fallback_image = cover_path
                if fallback_image is None:
                    fallback_image = (
                        github_shots[0]
                        if github_shots is not None
                        else render_case_study_cover(
                            output_path=SCREENSHOT_PATH,
                            repo_name=repo.full_name,
                            headline=repo.full_name,
                            subheadline=repo.description or "Engineering project showcase",
                            stack=[repo.language] if repo.language else ["Software Engineering"],
                            highlights=list(repo.topics[:4]),
                            repo_url=repo.html_url,
                        )
                    )
                if fallback_image != SCREENSHOT_PATH:
                    SCREENSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(fallback_image, SCREENSHOT_PATH)

            post_text = generate_linkedin_post(
                repo_name=repo.full_name,
                homepage=repo.homepage,
                readme=repo.readme,
                repo_url=repo.html_url,
                gemini_api_key=settings.gemini_api_key,
                groq_api_key=settings.groq_api_key,
            )
            save_local_post(post_text, POST_PATH)

            assert settings.webhook_url is not None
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
