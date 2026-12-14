"""Atualizador automatico do Jarvis instalado no Windows."""
from __future__ import annotations
import hashlib, logging, os, subprocess, sys, tempfile
from pathlib import Path
import httpx
from jarvis import __version__

logger = logging.getLogger(__name__)
_REPO = "teste2026008-del/jarvis"
_API = f"https://api.github.com/repos/{_REPO}/releases/latest"
_TIMEOUT = httpx.Timeout(4.0, connect=2.0)

def _versao_partes(valor: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in valor.lstrip("v").split("."))
    except ValueError:
        return (0,)

def _baixar_atualizacao() -> Path | None:
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=True) as client:
            r = client.get(_API, headers={"Accept": "application/vnd.github+json"})
            r.raise_for_status()
            release = r.json()
            versao = str(release.get("tag_name", "")).lstrip("v")
            if not versao or _versao_partes(versao) <= _versao_partes(__version__):
                return None
            assets = {a.get("name"): a.get("browser_download_url") for a in release.get("assets", [])}
            nome = f"Jarvis-Setup-{versao}.exe"
            if not assets.get(nome) or not assets.get(nome + ".sha256.txt"):
                return None
            exe = client.get(assets[nome])
            exe.raise_for_status()
            checksum = client.get(assets[nome + ".sha256.txt"])
            checksum.raise_for_status()
            esperado = checksum.text.strip().split()[0].lower()
            if len(esperado) != 64 or hashlib.sha256(exe.content).hexdigest() != esperado:
                logger.error("Checksum invalido para %s", versao)
                return None
        destino = Path(tempfile.gettempdir()) / nome
        destino.write_bytes(exe.content)
        return destino
    except (httpx.HTTPError, OSError, ValueError, KeyError):
        logger.info("Verificacao de atualizacao indisponivel", exc_info=True)
        return None

def verificar_e_instalar() -> bool:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    instalador = _baixar_atualizacao()
    if instalador is None:
        return False
    programa, pid = Path(sys.executable).resolve(), os.getpid()
    script = Path(tempfile.gettempdir()) / "jarvis-atualizar.cmd"
    conteudo = (
        "@echo off\r\n"
        f'powershell -NoProfile -ExecutionPolicy Bypass -Command "while (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ Start-Sleep -Milliseconds 500 }}"\r\n'
        f'start /wait "" "{instalador}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART\r\n'
        f'if exist "{programa}" start "" "{programa}"\r\n'
        f'del "{instalador}" >nul 2>&1\r\n'
        'del "%~f0" >nul 2>&1\r\n'
    )
    try:
        script.write_text(conteudo, encoding="utf-8")
        subprocess.Popen(["cmd.exe", "/c", str(script)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
        return True
    except OSError:
        logger.exception("Falha ao iniciar atualizador")
        return False
