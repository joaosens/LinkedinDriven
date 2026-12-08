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
    render_linkedin_typographic_post,
)
from services.github import GitHubError, RepoDetails, fetch_repo_details
from services.llm import (
    LinkedInPostBundle,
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
BACKGROUNDS_DIR = Path("backgrounds")
SCREENSHOT_PATH = ASSETS_DIR / "screenshot.png"
POST_PATH = ASSETS_DIR / "post.txt"
IMAGE_PROMPT_PATH = ASSETS_DIR / "image_prompt.txt"
LINKEDIN_POST_IMAGE_PATH = ASSETS_DIR / "linkedin_post_1x1.png"

UPWORK_DIR = ASSETS_DIR / "upwork"
UPWORK_COVER_PATH = UPWORK_DIR / "01_case_study_cover.png"
UPWORK_LIVE_PATH = UPWORK_DIR / "02_live_application.png"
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


def _resolve_background_image(raw_input: str) -> Path | None:
    """Resolve caminho completo ou nome de arquivo dentro da pasta backgrounds/."""
    cleaned = raw_input.strip().strip('"').strip("'").strip()
    if not cleaned:
        return None

    direct = Path(cleaned)
    if direct.is_file():
        return direct

    in_backgrounds = BACKGROUNDS_DIR / cleaned
    if in_backgrounds.is_file():
        return in_backgrounds

    return None


def _prompt_linkedin_image_and_template(
    bundle: LinkedInPostBundle,
    repo: RepoDetails,
    fallback_path: Path | None,
) -> Path:
    """Exibe o prompt de imagem da LLM, recebe a imagem da pasta backgrounds/ e aplica template opcional."""
    BACKGROUNDS_DIR.mkdir(parents=True, exist_ok=True)

    separator = "=" * 72
    print(f"\n{separator}")
    print("PROMPT DE IMAGEM 1:1 GERADO PELA LLM (ESTILO CARTUNIZADO + ASSETS 3D)")
    print(separator)
    print(bundle.image_prompt)
    print(separator)
    print(f"Prompt também salvo em: {IMAGE_PROMPT_PATH.as_posix()}")
    print(f"Coloque a imagem gerada na pasta: {BACKGROUNDS_DIR.resolve()}")

    chosen_image: Path | None = None
    while chosen_image is None:
        prompt_msg = (
            f"\nInforme o arquivo em '{BACKGROUNDS_DIR}/' ou o caminho completo da imagem"
            + (" (Enter usa fallback): " if fallback_path is not None else ": ")
        )
        try:
            raw_path = input(prompt_msg)
        except EOFError as exc:
            if fallback_path is not None and fallback_path.is_file():
                chosen_image = fallback_path
                break
            raise ConfigError("Entrada interativa encerrada sem informar a imagem do LinkedIn.") from exc

        if not raw_path.strip():
            if fallback_path is not None and fallback_path.is_file():
                chosen_image = fallback_path
                break
            print("Nenhuma imagem informada. Informe o nome do arquivo em backgrounds/ ou o caminho completo.")
            continue

        resolved = _resolve_background_image(raw_path)
        if resolved is not None:
            chosen_image = resolved
            break

        print(
            f"Arquivo não encontrado em '{raw_path.strip()}' nem em '{BACKGROUNDS_DIR / raw_path.strip()}'. "
            "Tente novamente."
        )

    try:
        apply_template = input(
            "Aplicar template tipográfico 1:1 por cima da imagem? (s/N - Enter para NÃO aplicar): "
        ).strip().lower()
    except EOFError:
        apply_template = ""

    if apply_template in ("s", "sim", "y", "yes", "1"):
        return render_linkedin_typographic_post(
            background_path=chosen_image,
            output_path=LINKEDIN_POST_IMAGE_PATH,
            repo_name=repo.full_name,
            eyebrow=bundle.template_eyebrow,
            headline=bundle.template_headline,
            subheadline=bundle.template_subheadline,
            tags=bundle.template_tags,
        )

    logger.info("Template tipográfico não aplicado. Enviando imagem original: %s", chosen_image)
    return chosen_image


def _run_upwork_pipeline(
    repo: RepoDetails,
    settings: Settings,
    has_live_app_shot: bool,
    github_shots: tuple[Path, list[Path]] | None,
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
        overview_path, readme_paths = github_shots
        saved_images.append(
            (
                "GitHub Repository Overview (1920x1080)",
                overview_path,
                upwork_copy.image_captions["primary_visual"],
            )
        )
        total_parts = len(readme_paths)
        for idx, readme_path in enumerate(readme_paths, start=1):
            caption = upwork_copy.image_captions["secondary_visual"]
            if total_parts > 1:
                caption = f"{caption} (Part {idx}/{total_parts})"
            saved_images.append(
                (
                    f"GitHub README & Documentation - Part {idx}/{total_parts} (1920x1080)",
                    readme_path,
                    caption,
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

        github_shots: tuple[Path, list[Path]] | None = None
        if include_upwork and not has_live_app_shot and not repo.is_private:
            github_shots = capture_github_showcase(
                repo.html_url,
                output_dir=UPWORK_DIR,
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
            linkedin_bundle = generate_linkedin_post(
                repo_name=repo.full_name,
                homepage=repo.homepage,
                readme=repo.readme,
                repo_url=repo.html_url,
                language=repo.language,
                description=repo.description,
                gemini_api_key=settings.gemini_api_key,
                groq_api_key=settings.groq_api_key,
            )
            save_local_post(linkedin_bundle.post_text, POST_PATH)
            IMAGE_PROMPT_PATH.parent.mkdir(parents=True, exist_ok=True)
            IMAGE_PROMPT_PATH.write_text(linkedin_bundle.image_prompt, encoding="utf-8")

            fallback_image: Path | None = None
            if has_live_app_shot and SCREENSHOT_PATH.exists():
                fallback_image = SCREENSHOT_PATH
            elif cover_path is not None and cover_path.exists():
                fallback_image = cover_path
            elif github_shots is not None and github_shots[0].exists():
                fallback_image = github_shots[0]

            final_linkedin_image = _prompt_linkedin_image_and_template(
                bundle=linkedin_bundle,
                repo=repo,
                fallback_path=fallback_image,
            )

            assert settings.webhook_url is not None
            send_to_webhook(
                webhook_url=settings.webhook_url,
                repo_name=repo.full_name,
                homepage=repo.homepage,
                post_text=linkedin_bundle.post_text,
                screenshot_path=final_linkedin_image,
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
