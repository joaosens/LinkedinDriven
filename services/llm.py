from __future__ import annotations

import logging

from google import genai
from google.genai import types
from groq import Groq

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.8-flash"
GROQ_MODEL = "openai/gpt-oss-120b"
MAX_README_CHARS = 30000

SYSTEM_PROMPT = """Você é um Engenheiro de Software Sênior escrevendo um post no LinkedIn para outros engenheiros e líderes técnicos.

Com base no README fornecido, redija um post direto, pragmático e focado em engenharia.

Regras obrigatórias:
- Deixe claro qual problema real o projeto resolve e o impacto técnico da solução.
- Destaque a stack tecnológica e as escolhas de arquitetura presentes no README.
- Mantenha tom sênior, objetivo e sem clichês de marketing, frases vazias ou excesso de emojis.
- Use parágrafos curtos para boa leitura no feed do LinkedIn e no máximo 3 a 5 hashtags técnicas no final.
- Responda APENAS com o texto final do post pronto para publicação, sem preâmbulos, comentários extras ou cercas de markdown."""


class LLMError(RuntimeError):
    """Erro ao gerar o post via Gemini e fallback Groq."""


def _build_user_prompt(repo_name: str, homepage: str | None, readme: str) -> str:
    trimmed_readme = readme[:MAX_README_CHARS]
    homepage_label = homepage or "Não informada (projeto sem domínio público)"
    return (
        f"Repositório: {repo_name}\n"
        f"URL em produção: {homepage_label}\n\n"
        f"Conteúdo do README.md:\n{trimmed_readme}"
    )


def _generate_with_gemini(user_prompt: str, api_key: str) -> str:
    logger.info("Gerando copy via Gemini (%s)...", GEMINI_MODEL)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.4,
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise RuntimeError("Resposta vazia retornada pela API do Gemini.")
    return text


def _generate_with_groq(user_prompt: str, api_key: str) -> str:
    logger.info("Gerando copy via Groq (%s)...", GROQ_MODEL)
    client = Groq(api_key=api_key)
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
    )
    text = (completion.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("Resposta vazia retornada pela API do Groq.")
    return text


def generate_linkedin_post(
    repo_name: str,
    homepage: str | None,
    readme: str,
    gemini_api_key: str | None = None,
    groq_api_key: str | None = None,
) -> str:
    """Gera o texto do post no LinkedIn usando Gemini como primário e Groq como fallback."""
    gemini_key = (gemini_api_key or "").strip()
    groq_key = (groq_api_key or "").strip()

    if not gemini_key and not groq_key:
        raise LLMError(
            "Nenhuma chave de LLM configurada. Defina GEMINI_API_KEY e/ou GROQ_API_KEY no .env."
        )

    user_prompt = _build_user_prompt(repo_name, homepage, readme)
    errors: list[str] = []

    if gemini_key:
        try:
            return _generate_with_gemini(user_prompt, gemini_key)
        except Exception as exc:
            logger.warning("Falha no Gemini (%s): %s", GEMINI_MODEL, exc)
            errors.append(f"Gemini: {exc}")
    else:
        logger.info("GEMINI_API_KEY ausente; usando Groq diretamente.")

    if groq_key:
        try:
            return _generate_with_groq(user_prompt, groq_key)
        except Exception as exc:
            logger.warning("Falha no Groq (%s): %s", GROQ_MODEL, exc)
            errors.append(f"Groq: {exc}")

    raise LLMError("Falha ao gerar texto do post. " + " | ".join(errors))
