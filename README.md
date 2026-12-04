# LinkedinDriven

CLI interna em Python para automatizar a criação de conteúdo técnico para **LinkedIn** e **Upwork Portfolio** a partir de repositórios do GitHub.

## Fluxo de Execução

1. **GitHub (`services/github.py`)**: busca metadados (`homepage`, `description`, `language`, `topics`, visibilidade) e decodifica o `README.md` via GitHub REST API.
2. **Captura Visual (`services/browser.py` + `services/local_server.py`)**:
   - Se `homepage` estiver preenchida, abre a URL em Chromium headless (`1920x1080`, `networkidle`) e salva `assets/screenshot.png`.
   - Se `homepage` estiver vazia, tenta subir o projeto em `localhost` (autodetecta Node/Django/Streamlit/HTML estático ou executa `--local-cmd`).
   - Se o repositório for backend/CLI/Data Engineering sem servidor web local, captura automaticamente screenshots do GitHub (se público) e renderiza uma capa executiva de **Case Study (1920x1080)** via Playwright.
3. **LinkedIn (`services/llm.py` + `services/webhook.py`)**: gera o post focado em engenharia via Gemini (`gemini-3.8-flash`) com fallback para Groq (`openai/gpt-oss-120b`), salva em `assets/post.txt` e envia `POST` JSON com a imagem em Base64 para `WEBHOOK_URL`.
4. **Upwork (`services/upwork.py`)**: gera um pacote pronto em `assets/upwork/` contendo:
   - `upwork_project.txt`: guia completo em inglês com todas as seções de Portfolio Project do Upwork (Title, Role, Skills, Overview, Challenge, Solution, Deliverables, Tech Stack, Business Impact e Captions).
   - Imagens `1920x1080` salvas pelo Playwright (`01_case_study_cover.png`, `02_live_application.png` ou `02_github_overview.png` + `03_github_readme.png`).

## Stack

- Python 3.10+
- `requests`
- `playwright` (Chromium headless)
- `google-genai` (`gemini-3.8-flash`)
- `groq` (`openai/gpt-oss-120b`)
- `python-dotenv`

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
# Gera LinkedIn + Upwork (padrão: --target all)
.\.venv\Scripts\python.exe main.py --repo usuario/nome-do-repo

# Gera apenas os assets e texto do Upwork (não dispara o Webhook do LinkedIn)
.\.venv\Scripts\python.exe main.py --repo joaosens/DataforgeEndToEnd --target upwork

# Gera apenas LinkedIn
.\.venv\Scripts\python.exe main.py --repo usuario/nome-do-repo --target linkedin

# Fallback localhost com comando/URL/diretório explícitos
.\.venv\Scripts\python.exe main.py --repo usuario/nome-do-repo --local-cmd "uvicorn app:app --port 8000" --local-url "http://127.0.0.1:8000" --local-dir C:\caminho\do\projeto
```
