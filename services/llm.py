from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from google import genai
from google.genai import types
from groq import Groq

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.8-flash"
GROQ_MODEL = "openai/gpt-oss-120b"
MAX_README_CHARS = 30000

LINKEDIN_SYSTEM_PROMPT = """Você é um Engenheiro de Software Sênior escrevendo um post no LinkedIn para outros engenheiros e líderes técnicos.

Com base no README fornecido, redija um post direto, pragmático e focado em engenharia.

Regras obrigatórias:
- Deixe claro qual problema real o projeto resolve e o impacto técnico da solução.
- Destaque a stack tecnológica e as escolhas de arquitetura presentes no README.
- Mantenha tom sênior, objetivo e sem clichês de marketing, frases vazias ou excesso de emojis.
- Use parágrafos curtos para boa leitura no feed do LinkedIn e no máximo 3 a 5 hashtags técnicas no final.
- Inclua a URL completa do repositório no final do post, imediatamente ANTES das hashtags (sem formatação markdown de link).
- Responda APENAS com o texto final do post pronto para publicação, sem preâmbulos, comentários extras ou cercas de markdown."""

UPWORK_SYSTEM_PROMPT = """You are a Top-Rated Senior Software & Data Solutions Architect preparing an Upwork Portfolio Project to win high-value freelance clients.

Based strictly on the provided repository metadata and README, generate professional, client-ready copy in English that demonstrates business value, production-grade engineering, and technical authority without inventing fake metrics.

Return ONLY a valid JSON object with these exact keys:
- "title": Concise Upwork project title (max 70 characters, outcome + core stack).
- "role": Your role on this project (e.g., "Lead Data Engineer", "Senior Full-Stack Engineer").
- "skills": Array of 6 to 10 relevant Upwork skill tags (strings).
- "summary": 2 short, persuasive paragraphs explaining what was built and why it matters to a client's business.
- "challenge": Clear description of the technical/business bottleneck solved.
- "solution": Clear explanation of the engineered architecture, data/app flow, and reliability choices.
- "deliverables": Array of 4 to 6 concrete engineering deliverables.
- "tech_stack": Array of 5 to 10 key technologies/tools explicitly evidenced in the project.
- "business_impact": 2 to 3 sentences showing how this architecture translates to ROI, maintainability, or operational speed for a client.
- "cover_headline": Punchy 4 to 8 word headline for the portfolio cover image.
- "cover_subheadline": Crisp 1-sentence value proposition (max 140 characters) for the cover image.
- "architecture_highlights": Array of 3 or 4 short technical highlights (max 85 characters each) for the cover image.
- "image_captions": Object with keys "cover", "primary_visual", and "secondary_visual", each containing a concise Upwork media caption (max 120 characters)."""


class LLMError(RuntimeError):
    """Erro ao gerar conteúdo via Gemini e fallback Groq."""


@dataclass(frozen=True)
class UpworkProjectCopy:
    title: str
    role: str
    skills: list[str]
    summary: str
    challenge: str
    solution: str
    deliverables: list[str]
    tech_stack: list[str]
    business_impact: str
    cover_headline: str
    cover_subheadline: str
    architecture_highlights: list[str]
    image_captions: dict[str, str]


def _build_user_prompt(
    repo_name: str,
    homepage: str | None,
    readme: str,
    repo_url: str | None = None,
) -> str:
    trimmed_readme = readme[:MAX_README_CHARS]
    homepage_label = homepage or "Não informada (projeto sem domínio público)"
    resolved_repo_url = repo_url or f"https://github.com/{repo_name}"
    return (
        f"Repositório: {repo_name}\n"
        f"URL do repositório: {resolved_repo_url}\n"
        f"URL em produção: {homepage_label}\n\n"
        f"Conteúdo do README.md:\n{trimmed_readme}"
    )


def _generate_with_gemini(system_prompt: str, user_prompt: str, api_key: str) -> str:
    logger.info("Chamando Gemini (%s)...", GEMINI_MODEL)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.4,
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise RuntimeError("Resposta vazia retornada pela API do Gemini.")
    return text


def _generate_with_groq(system_prompt: str, user_prompt: str, api_key: str) -> str:
    logger.info("Chamando Groq (%s)...", GROQ_MODEL)
    client = Groq(api_key=api_key)
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
    )
    text = (completion.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("Resposta vazia retornada pela API do Groq.")
    return text


def _call_llm(
    system_prompt: str,
    user_prompt: str,
    gemini_api_key: str | None = None,
    groq_api_key: str | None = None,
) -> str:
    gemini_key = (gemini_api_key or "").strip()
    groq_key = (groq_api_key or "").strip()

    if not gemini_key and not groq_key:
        raise LLMError(
            "Nenhuma chave de LLM configurada. Defina GEMINI_API_KEY e/ou GROQ_API_KEY no .env."
        )

    errors: list[str] = []

    if gemini_key:
        try:
            return _generate_with_gemini(system_prompt, user_prompt, gemini_key)
        except Exception as exc:
            logger.warning("Falha no Gemini (%s): %s", GEMINI_MODEL, exc)
            errors.append(f"Gemini: {exc}")
    else:
        logger.info("GEMINI_API_KEY ausente; usando Groq diretamente.")

    if groq_key:
        try:
            return _generate_with_groq(system_prompt, user_prompt, groq_key)
        except Exception as exc:
            logger.warning("Falha no Groq (%s): %s", GROQ_MODEL, exc)
            errors.append(f"Groq: {exc}")

    raise LLMError("Falha ao gerar conteúdo via LLM. " + " | ".join(errors))


def _extract_json_object(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM não retornou JSON válido para o projeto Upwork: {exc}") from exc

    if not isinstance(data, dict):
        raise LLMError("Resposta JSON para o projeto Upwork não é um objeto.")
    return data


def _as_str_list(value: object, fallback: list[str]) -> list[str]:
    if isinstance(value, list):
        items = [str(item).strip() for item in value if str(item).strip()]
        if items:
            return items
    return fallback


def _is_hashtag_line(line: str) -> bool:
    tokens = line.strip().split()
    return bool(tokens) and all(tok.startswith("#") and len(tok) > 1 for tok in tokens)


def _ensure_repo_link_before_hashtags(post_text: str, repo_url: str) -> str:
    """Garante que a URL do repositório apareça no final da publicação, antes das hashtags."""
    clean_url = repo_url.strip().rstrip("/")
    lines = post_text.strip().splitlines()

    trailing_tags: list[str] = []
    while lines:
        stripped = lines[-1].strip()
        if not stripped:
            lines.pop()
            continue
        if _is_hashtag_line(stripped):
            trailing_tags.append(lines.pop().strip())
            continue
        if clean_url in stripped and len(stripped) <= len(clean_url) + 25:
            lines.pop()
            continue
        break

    trailing_tags.reverse()
    body = "\n".join(lines).rstrip()
    body_with_url = f"{body}\n\n{clean_url}" if body else clean_url

    if trailing_tags:
        tags_block = "\n".join(trailing_tags)
        return f"{body_with_url}\n\n{tags_block}"

    return body_with_url


def generate_linkedin_post(
    repo_name: str,
    homepage: str | None,
    readme: str,
    repo_url: str | None = None,
    gemini_api_key: str | None = None,
    groq_api_key: str | None = None,
) -> str:
    """Gera o texto do post no LinkedIn usando Gemini como primário e Groq como fallback."""
    logger.info("Gerando copy para LinkedIn...")
    resolved_repo_url = (repo_url or f"https://github.com/{repo_name}").strip()
    user_prompt = _build_user_prompt(repo_name, homepage, readme, repo_url=resolved_repo_url)
    raw_post = _call_llm(
        system_prompt=LINKEDIN_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        gemini_api_key=gemini_api_key,
        groq_api_key=groq_api_key,
    )
    return _ensure_repo_link_before_hashtags(raw_post, resolved_repo_url)


def generate_upwork_project(
    repo_name: str,
    homepage: str | None,
    readme: str,
    language: str | None = None,
    description: str = "",
    gemini_api_key: str | None = None,
    groq_api_key: str | None = None,
) -> UpworkProjectCopy:
    """Gera o conteúdo estruturado de portfólio para todas as seções de projeto no Upwork."""
    logger.info("Gerando copy e metadados visuais para Upwork...")
    extra_context = (
        f"Linguagem principal no GitHub: {language or 'N/A'}\n"
        f"Descrição curta do repositório: {description or 'N/A'}\n\n"
    )
    user_prompt = extra_context + _build_user_prompt(repo_name, homepage, readme)
    raw = _call_llm(
        system_prompt=UPWORK_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        gemini_api_key=gemini_api_key,
        groq_api_key=groq_api_key,
    )
    data = _extract_json_object(raw)

    default_stack = [language] if language else ["Software Engineering"]
    captions_raw = data.get("image_captions")
    captions = captions_raw if isinstance(captions_raw, dict) else {}

    return UpworkProjectCopy(
        title=str(data.get("title") or repo_name).strip(),
        role=str(data.get("role") or "Senior Software Engineer").strip(),
        skills=_as_str_list(data.get("skills"), default_stack),
        summary=str(data.get("summary") or "").strip(),
        challenge=str(data.get("challenge") or "").strip(),
        solution=str(data.get("solution") or "").strip(),
        deliverables=_as_str_list(data.get("deliverables"), ["Production-ready repository"]),
        tech_stack=_as_str_list(data.get("tech_stack"), default_stack),
        business_impact=str(data.get("business_impact") or "").strip(),
        cover_headline=str(data.get("cover_headline") or repo_name).strip(),
        cover_subheadline=str(data.get("cover_subheadline") or description or "").strip(),
        architecture_highlights=_as_str_list(data.get("architecture_highlights"), []),
        image_captions={
            "cover": str(captions.get("cover") or "Project Architecture & Value Overview").strip(),
            "primary_visual": str(captions.get("primary_visual") or "Repository & Implementation Overview").strip(),
            "secondary_visual": str(captions.get("secondary_visual") or "Documentation & Pipeline Walkthrough").strip(),
        },
    )
