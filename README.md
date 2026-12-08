# LinkedinDriven

CLI interna em Python para automatizar a criação de conteúdo técnico para **LinkedIn** e **Upwork Portfolio** a partir de repositórios do GitHub.

## Fluxo de Execução

1. **GitHub (`services/github.py`)**: busca metadados (`homepage`, `description`, `language`, `topics`, visibilidade) e decodifica o `README.md` via GitHub REST API.
2. **Captura Visual (`services/browser.py` + `services/local_server.py`)**:
   - Se `homepage` estiver preenchida, abre a URL em Chromium headless (`1920x1080`, `networkidle`) e salva `assets/screenshot.png`.
   - Se `homepage` estiver vazia, tenta subir o projeto em `localhost` (autodetecta Node/Django/Streamlit/HTML estático ou executa `--local-cmd`).
   - Se o repositório for backend/CLI/Data Engineering sem servidor web local, no pipeline do Upwork captura automaticamente a página completa do GitHub (se público): `02_github_overview.png` (exibindo as pastas/arquivos no topo) e uma sequência paginada `03_github_readme_part1.png`, `04_github_readme_part2.png`, ... cobrindo todo o `README.md`, além da capa executiva de **Case Study (1920x1080)** via Playwright.
3. **LinkedIn (`services/llm.py` + `services/browser.py` + `services/webhook.py`)**:
   - A LLM (Gemini `gemini-3.8-flash` com fallback para Groq `openai/gpt-oss-120b`) gera a copy de engenharia do post, o **prompt de imagem 1:1** alinhado à copy (estilo **cartunizado com alguns objetos/assets em 3D**, com os blocos obrigatórios `Quality:` e `Constraints:`) e os metadados do template tipográfico (`eyebrow`, `headline`, `subheadline`, `tags`).
   - Salva o post em `assets/post.txt`, salva o prompt de imagem em `assets/image_prompt.txt` e exibe o prompt diretamente no terminal.
   - Solicita no terminal o nome do arquivo colocado na pasta `backgrounds/` (ou caminho completo da imagem).
   - Pergunta se deseja aplicar o **template tipográfico 1:1 (`1080x1080`)** por cima da imagem (`assets/linkedin_post_1x1.png`). Se você pressionar **Enter** sem digitar nada, o template **não** é aplicado e a imagem original é enviada limpa.
   - Envia `POST` JSON com a imagem final em Base64 e o texto do post para `WEBHOOK_URL`.
4. **Upwork (`services/upwork.py`)**: gera um pacote pronto em `assets/upwork/` contendo:
   - `upwork_project.txt`: guia completo em inglês com todas as seções de Portfolio Project do Upwork (Title, Role, Skills, Overview, Challenge, Solution, Deliverables, Tech Stack, Business Impact e Captions).
   - Imagens `1920x1080` salvas pelo Playwright (`01_case_study_cover.png`, `02_live_application.png` ou `02_github_overview.png` + `03_github_readme_part1.png`, `04_github_readme_part2.png`, ... cobrindo o README completo).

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

## Pasta `backgrounds/` e Template Tipográfico 1:1

- Coloque suas imagens 1:1 geradas a partir do prompt exibido no terminal dentro da pasta `backgrounds/`.
- Quando o script solicitar o endereço no terminal, você pode informar apenas o nome do arquivo (ex.: `arte_post.png`) ou o caminho completo.
- Em seguida, o CLI pergunta:
  - Digite `s` para aplicar o **template tipográfico 1:1 (`1080x1080`)** sobre a imagem escolhida (gera `assets/linkedin_post_1x1.png`).
  - Pressione **Enter** (sem digitar nada) para **não** aplicar o template e enviar a imagem exatamente como está.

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
