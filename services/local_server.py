from __future__ import annotations

import json
import logging
import os
import re
import signal
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

DEFAULT_STARTUP_TIMEOUT_SECONDS = 45
DEFAULT_INSTALL_TIMEOUT_SECONDS = 180
DEFAULT_LOCAL_URL = "http://localhost:3000"


class LocalServerError(RuntimeError):
    """Erro ao preparar ou subir o servidor localhost de fallback."""


class NoLocalWebServerDetected(LocalServerError):
    """Projeto não possui servidor web local detectável automaticamente."""


def _sanitize_error(message: str, token: str) -> str:
    if token:
        return message.replace(token, "***")
    return message


def _run_setup_command(cmd: list[str] | str, cwd: Path, timeout: int, token: str = "") -> None:
    use_shell = isinstance(cmd, str)
    try:
        subprocess.run(
            cmd,
            cwd=str(cwd),
            shell=use_shell,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise LocalServerError(f"Timeout ({timeout}s) ao executar '{cmd}'.") from exc
    except subprocess.CalledProcessError as exc:
        stderr = _sanitize_error((exc.stderr or "").strip(), token)
        raise LocalServerError(f"Falha ao executar '{cmd}': {stderr[:400]}") from exc
    except OSError as exc:
        raise LocalServerError(f"Erro ao iniciar '{cmd}': {exc}") from exc


def _clone_repo(repo_slug: str, token: str, target_dir: Path) -> Path:
    clone_url = f"https://x-access-token:{token}@github.com/{repo_slug}.git"
    logger.info("Clonando '%s' temporariamente para subir localhost...", repo_slug)
    _run_setup_command(
        ["git", "clone", "--depth", "1", clone_url, str(target_dir)],
        cwd=target_dir.parent,
        timeout=120,
        token=token,
    )
    return target_dir


def _extract_port_from_script(script: str) -> int | None:
    match = re.search(r"(?:--port|-p)\s*[=\s]?\s*(\d{2,5})", script)
    return int(match.group(1)) if match else None


def _detect_node_command(project_dir: Path) -> tuple[str, str] | None:
    pkg_path = project_dir / "package.json"
    if not pkg_path.exists():
        return None

    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LocalServerError(f"Erro ao ler package.json: {exc}") from exc

    scripts = pkg.get("scripts") or {}
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}

    if not (project_dir / "node_modules").exists():
        logger.info("Instalando dependências Node (npm install)...")
        _run_setup_command("npm install", cwd=project_dir, timeout=DEFAULT_INSTALL_TIMEOUT_SECONDS)

    for script_name, cmd in (("dev", "npm run dev"), ("start", "npm start"), ("preview", "npm run preview")):
        if script_name not in scripts:
            continue
        script_body = str(scripts[script_name])
        explicit_port = _extract_port_from_script(script_body)
        if explicit_port:
            port = explicit_port
        elif script_name == "preview":
            port = 4173
        elif "vite" in script_body or "vite" in deps:
            port = 5173
        elif "astro" in script_body or "astro" in deps:
            port = 4321
        elif "ng serve" in script_body:
            port = 4200
        else:
            port = 3000
        return cmd, f"http://localhost:{port}"

    return None


def _detect_command_and_url(project_dir: Path) -> tuple[str, str]:
    node_detected = _detect_node_command(project_dir)
    if node_detected:
        return node_detected

    if (project_dir / "manage.py").exists():
        return "python manage.py runserver 127.0.0.1:8000", "http://127.0.0.1:8000"

    if (project_dir / "index.html").exists():
        return "python -m http.server 8000", "http://127.0.0.1:8000"

    if (project_dir / "public" / "index.html").exists():
        return "python -m http.server 8000 --directory public", "http://127.0.0.1:8000"

    req_path = project_dir / "requirements.txt"
    if req_path.exists():
        reqs = req_path.read_text(encoding="utf-8", errors="ignore").lower()
        if "streamlit" in reqs:
            for candidate in ("app.py", "main.py", "streamlit_app.py", "src/app.py"):
                if (project_dir / candidate).exists():
                    return (
                        f"streamlit run {candidate} --server.headless true --server.port 8501",
                        "http://127.0.0.1:8501",
                    )

    raise NoLocalWebServerDetected(
        "Não foi possível detectar automaticamente um servidor web local neste repositório."
    )


def _start_process(command: str, cwd: Path) -> subprocess.Popen[str]:
    kwargs: dict = {
        "cwd": str(cwd),
        "shell": True,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
    }
    if os.name != "nt":
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def _stop_process_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    logger.info("Encerrando servidor localhost (PID %d)...", proc.pid)
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait(timeout=5)
    except Exception:
        proc.kill()


def _wait_until_ready(proc: subprocess.Popen[str], url: str, timeout_seconds: int) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        exit_code = proc.poll()
        if exit_code is not None:
            output = (proc.stdout.read() if proc.stdout else "").strip()
            raise LocalServerError(
                f"Servidor local encerrou inesperadamente (exit {exit_code}). Saída:\n{output[-500:]}"
            )

        try:
            response = requests.get(url, timeout=1.5)
            if response.status_code < 500:
                logger.info("Servidor localhost pronto em %s (HTTP %d).", url, response.status_code)
                return
        except requests.RequestException:
            pass

        time.sleep(0.5)

    raise LocalServerError(
        f"Timeout ({timeout_seconds}s) aguardando servidor localhost responder em '{url}'."
    )


@contextmanager
def run_local_server(
    repo_slug: str,
    token: str,
    local_dir: Path | None = None,
    local_cmd: str | None = None,
    local_url: str | None = None,
    startup_timeout: int = DEFAULT_STARTUP_TIMEOUT_SECONDS,
) -> Iterator[str]:
    """Prepara o projeto, sobe um servidor localhost em background e encerra ao sair."""
    if local_dir is not None and not local_dir.is_dir():
        raise LocalServerError(f"Diretório local não encontrado: {local_dir}")

    temp_ctx = (
        tempfile.TemporaryDirectory(prefix="linkedindriven_", ignore_cleanup_errors=True)
        if local_dir is None
        else None
    )
    try:
        project_dir = Path(temp_ctx.name) / "repo" if temp_ctx is not None else local_dir
        assert project_dir is not None

        if temp_ctx is not None:
            _clone_repo(repo_slug, token, project_dir)

        if local_cmd:
            cmd = local_cmd.strip()
            url = (local_url or DEFAULT_LOCAL_URL).strip()
        else:
            cmd, detected_url = _detect_command_and_url(project_dir)
            url = (local_url or detected_url).strip()

        logger.info("Subindo servidor localhost (%s) -> %s", cmd, url)
        proc = _start_process(cmd, cwd=project_dir)
        try:
            _wait_until_ready(proc, url, timeout_seconds=startup_timeout)
            yield url
        finally:
            _stop_process_tree(proc)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()
