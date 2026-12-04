from __future__ import annotations

import base64
import logging
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

WEBHOOK_TIMEOUT_SECONDS = 30


class WebhookError(RuntimeError):
    """Erro ao persistir saída local ou enviar payload ao Webhook."""


def save_local_post(post_text: str, output_path: Path) -> Path:
    """Salva o texto gerado em arquivo local para auditoria/log."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(post_text, encoding="utf-8")
    logger.info("Post salvo localmente em: %s", output_path)
    return output_path


def send_to_webhook(
    webhook_url: str,
    repo_name: str,
    homepage: str | None,
    post_text: str,
    screenshot_path: Path,
) -> None:
    """Codifica o screenshot em Base64 e envia o payload JSON via POST para o Webhook."""
    url = webhook_url.strip()
    if not url:
        raise WebhookError("Variável WEBHOOK_URL não configurada.")
    if not screenshot_path.exists():
        raise WebhookError(f"Screenshot não encontrado em: {screenshot_path}")

    image_b64 = base64.b64encode(screenshot_path.read_bytes()).decode("ascii")
    payload = {
        "repo": repo_name,
        "homepage": homepage,
        "post": post_text,
        "image_base64": image_b64,
        "image_filename": screenshot_path.name,
    }

    logger.info("Enviando payload para o Webhook...")
    try:
        response = requests.post(url, json=payload, timeout=WEBHOOK_TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise WebhookError(
            f"Timeout ({WEBHOOK_TIMEOUT_SECONDS}s) ao enviar dados para o Webhook."
        ) from exc
    except requests.RequestException as exc:
        raise WebhookError(f"Falha de rede ao enviar dados para o Webhook: {exc}") from exc

    if not response.ok:
        raise WebhookError(
            f"Webhook retornou erro HTTP {response.status_code}: {response.text[:300]}"
        )

    logger.info("Webhook acionado com sucesso (HTTP %d).", response.status_code)
