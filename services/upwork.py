from __future__ import annotations

import logging
from pathlib import Path

from services.llm import UpworkProjectCopy

logger = logging.getLogger(__name__)


def save_upwork_project_guide(
    copy: UpworkProjectCopy,
    repo_url: str,
    homepage: str | None,
    saved_images: list[tuple[str, Path, str]],
    output_path: Path,
) -> Path:
    """Salva o guia completo de preenchimento de Portfolio Project do Upwork."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    skills_line = ", ".join(copy.skills)
    stack_bullets = "\n".join(f"- {item}" for item in copy.tech_stack)
    deliverables_bullets = "\n".join(f"- {item}" for item in copy.deliverables)

    media_lines = []
    for index, (label, path, caption) in enumerate(saved_images, start=1):
        media_lines.append(
            f"{index}. Arquivo: {path.as_posix()}\n"
            f"   Tipo: {label}\n"
            f"   Caption sugerida no Upwork: {caption}"
        )
    media_block = "\n\n".join(media_lines) if media_lines else "Nenhuma imagem gerada."

    content = f"""======================================================================
UPWORK PORTFOLIO PROJECT - GUIA DE PREENCHIMENTO
======================================================================

[1] PROJECT TITLE (Título do Projeto)
{copy.title}

[2] YOUR ROLE (Seu Papel)
{copy.role}

[3] SKILLS & DELIVERABLES (Tags para selecionar no Upwork)
{skills_line}

[4] PROJECT OVERVIEW / SUMMARY (Descrição Principal)
{copy.summary}

[5] CHALLENGE (Problema de Negócio / Gargalo Técnico)
{copy.challenge}

[6] SOLUTION & ARCHITECTURE (Solução de Engenharia)
{copy.solution}

[7] KEY DELIVERABLES (Entregáveis)
{deliverables_bullets}

[8] TECH STACK
{stack_bullets}

[9] BUSINESS IMPACT / VALUE FOR CLIENT
{copy.business_impact}

[10] PROJECT LINK (Link de Referência)
- GitHub Repository: {repo_url}
- Live Demo / Domain: {homepage or "N/A (Backend / Data Engineering / CLI Pipeline)"}

[11] VISUAL ASSETS & IMAGE CAPTIONS (Imagens salvas pelo Playwright)
{media_block}
======================================================================
"""

    output_path.write_text(content, encoding="utf-8")
    logger.info("Guia de projeto Upwork salvo em: %s", output_path)
    return output_path
