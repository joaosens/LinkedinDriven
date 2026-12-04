# LinkedinDriven

CLI interna em Python para automatizar a criação de posts técnicos no LinkedIn a partir de repositórios do GitHub.

Dado um repositório (`usuario/nome-do-repo`), a ferramenta coleta metadados e `README.md` via GitHub API, captura uma screenshot da aplicação em produção via Playwright (ou sobe um servidor `localhost` como fallback), gera o texto do post com foco em engenharia via Gemini (com fallback automático para Groq) e dispara o payload para um Webhook (Make.com).

## Fluxo de Execução

1. **GitHub (`services/github.py`)**: busca o campo `homepage` e decodifica o `README.md` via GitHub REST API.
2. **Captura de Tela (`services/browser.py` + `services/local_server.py`)**:
   - Se `homepage` estiver preenchida, acessa a URL em Chromium headless (`1920x1080`, aguardando `networkidle`) e salva `assets/screenshot.png`.
   - Se `homepage` estiver vazia, clona o repositório temporariamente (ou usa `--local-dir`), detecta o comando local (Node/Django/HTML estático) ou usa `--local-cmd`/`--local-url`, aguarda o servidor responder em `localhost`, captura a tela e encerra o processo local.
3. **LLM (`services/llm.py`)**: envia o `README.md` para o Gemini (`gemini-3.8-flash` via `google-genai`) usando Groq (`openai/gpt-oss-120b`) como fallback automático, gerando apenas o texto final do post.
4. **Output & Webhook (`services/webhook.py`)**: salva o texto em `assets/post.txt` e envia `POST` JSON com o texto e a imagem em Base64 para `WEBHOOK_URL`.

## Stack

- Python 3.10+
- `requests`
- `playwright` (Chromium headless)
- `google-genai` (`gemini-3.8-flash`)
- `groq` (`openai/gpt-oss-120b`)
- `python-dotenv`

## Estrutura

```text
LinkedinDriven/
├── services/
│   ├── __init__.py
│   ├── browser.py
│   ├── github.py
│   ├── llm.py
│   ├── local_server.py
│   └── webhook.py
├── main.py
├── requirements.txt
├── .env.example
└── .gitignore
```

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
Copy-Item .env.example .env
```

Preencha o `.env`:

```env
GITHUB_TOKEN=ghp_...
GEMINI_API_KEY=...
GROQ_API_KEY=gsk_...
WEBHOOK_URL=https://hook.us1.make.com/...
```

## Uso

```powershell
# Fluxo padrão (usa homepage do GitHub ou fallback localhost automático)
python main.py --repo usuario/nome-do-repo

# Fallback localhost com comando/URL/diretório explícitos
python main.py --repo usuario/nome-do-repo --local-cmd "uvicorn app:app --port 8000" --local-url "http://127.0.0.1:8000" --local-dir C:\caminho\do\projeto
```

## Payload enviado ao Webhook

```json
{
  "repo": "usuario/nome-do-repo",
  "homepage": "https://app.exemplo.com",
  "post": "Texto final gerado...",
  "image_base64": "...",
  "image_filename": "screenshot.png"
}
```
