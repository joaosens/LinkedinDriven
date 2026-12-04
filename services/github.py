from __future__ import annotations

import base64
import logging
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"
REQUEST_TIMEOUT_SECONDS = 15


class GitHubError(RuntimeError):
    """Erro ao consultar ou validar dados de um repositório no GitHub."""


@dataclass(frozen=True)
class RepoDetails:
    full_name: str
    description: str
    homepage: str | None
    html_url: str
    language: str | None
    topics: tuple[str, ...]
    is_private: bool
    readme: str


def _parse_repo_slug(repo_slug: str) -> tuple[str, str]:
    parts = [part.strip() for part in repo_slug.strip().split("/")]
    if len(parts) != 2 or not all(parts):
        raise GitHubError(
            f"Formato inválido para --repo: '{repo_slug}'. Use 'usuario/nome-do-repo'."
        )
    return parts[0], parts[1]


def _normalize_url(url: str) -> str:
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        return f"https://{cleaned}"
    return cleaned


def _request_github(url: str, token: str) -> requests.Response:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        response = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise GitHubError(f"Timeout ao acessar a API do GitHub: {url}") from exc
    except requests.RequestException as exc:
        raise GitHubError(f"Falha de rede ao acessar a API do GitHub: {exc}") from exc

    if response.status_code == 401:
        raise GitHubError("Token do GitHub inválido ou expirado (HTTP 401).")
    if response.status_code == 403:
        raise GitHubError(
            "Acesso negado ou rate limit atingido na API do GitHub (HTTP 403)."
        )
    if response.status_code == 404:
        raise GitHubError(f"Recurso não encontrado no GitHub (HTTP 404): {url}")
    if not response.ok:
        raise GitHubError(
            f"Erro inesperado na API do GitHub (HTTP {response.status_code}): {response.text}"
        )

    return response


def fetch_repo_details(repo_slug: str, token: str) -> RepoDetails:
    """Busca homepage de produção e conteúdo do README.md de um repositório."""
    if not token.strip():
        raise GitHubError("Variável GITHUB_TOKEN não configurada.")

    owner, repo = _parse_repo_slug(repo_slug)
    repo_url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"

    logger.info("Buscando metadados do repositório '%s/%s' no GitHub...", owner, repo)
    repo_payload = _request_github(repo_url, token).json()

    raw_homepage = (repo_payload.get("homepage") or "").strip()
    homepage = _normalize_url(raw_homepage) if raw_homepage else None

    readme_url = f"{repo_url}/readme"
    logger.info("Buscando README.md de '%s/%s'...", owner, repo)
    readme_payload = _request_github(readme_url, token).json()

    content = readme_payload.get("content", "")
    encoding = readme_payload.get("encoding", "")
    if encoding == "base64" and content:
        readme_text = base64.b64decode(content).decode("utf-8", errors="replace")
    elif readme_payload.get("download_url"):
        raw_resp = _request_github(readme_payload["download_url"], token)
        readme_text = raw_resp.text
    else:
        raise GitHubError(f"Não foi possível decodificar o README.md de '{owner}/{repo}'.")

    if not readme_text.strip():
        raise GitHubError(f"O README.md de '{owner}/{repo}' está vazio.")

    full_name = repo_payload.get("full_name", f"{owner}/{repo}")
    html_url = repo_payload.get("html_url", f"https://github.com/{owner}/{repo}")
    description = (repo_payload.get("description") or "").strip()
    language = repo_payload.get("language")
    topics = tuple(repo_payload.get("topics") or ())
    is_private = bool(repo_payload.get("private", False))

    logger.info(
        "Homepage: %s | README: %d caracteres.",
        homepage or "não informada (tentará fallback localhost / visual)",
        len(readme_text),
    )
    return RepoDetails(
        full_name=full_name,
        description=description,
        homepage=homepage,
        html_url=html_url,
        language=language,
        topics=topics,
        is_private=is_private,
        readme=readme_text,
    )
