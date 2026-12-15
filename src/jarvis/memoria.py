"""Memoria local do Jarvis: historico separado das preferencias e dos segredos.

As conversas ficam em %APPDATA%/Jarvis/memoria/conversas.jsonl. Cada registro tem
data, interlocutor e texto. A retencao e configuravel e a limpeza ocorre na leitura e
a cada nova fala. Nenhuma credencial e armazenada aqui.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from jarvis.armazenamento import pasta_usuario

logger = logging.getLogger(__name__)
DIAS_PADRAO = 30
DIAS_PERMITIDOS = (1, 7, 15, 30, 60, 90, 180, 365)
_lock = threading.RLock()
_limpeza_iniciada = False


def pasta_memoria() -> Path:
    return pasta_usuario() / "memoria"


def caminho_registros() -> Path:
    return pasta_memoria() / "conversas.jsonl"


def caminho_config() -> Path:
    return pasta_memoria() / "config.json"


def _ler_config() -> dict[str, Any]:
    try:
        dados = json.loads(caminho_config().read_text(encoding="utf-8"))
        if (
            isinstance(dados, dict)
            and not isinstance(dados.get("dias"), bool)
            and dados.get("dias") in DIAS_PERMITIDOS
        ):
            return dados
    except (OSError, ValueError, TypeError):
        pass
    return {"dias": DIAS_PADRAO}


def _gravar_atomico(arquivo: Path, conteudo: str) -> bool:
    temporario = None
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        fd, temporario = tempfile.mkstemp(prefix=".memoria-", suffix=".tmp", dir=arquivo.parent)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as saida:
            saida.write(conteudo)
            saida.flush()
            os.fsync(saida.fileno())
        os.replace(temporario, arquivo)
        temporario = None
        return True
    except (OSError, UnicodeError):
        logger.warning("nao consegui gravar a memoria local", exc_info=True)
        return False
    finally:
        if temporario:
            try:
                os.unlink(temporario)
            except OSError:
                pass


def _registros_validos() -> list[dict[str, str]]:
    arquivo = caminho_registros()
    if not arquivo.exists():
        return []
    resultado = []
    try:
        with arquivo.open("r", encoding="utf-8") as entrada:
            for linha in entrada:
                try:
                    item = json.loads(linha)
                    if (
                        isinstance(item, dict)
                        and isinstance(item.get("data"), str)
                        and item.get("interlocutor") in {"voce", "jarvis"}
                        and isinstance(item.get("texto"), str)
                    ):
                        resultado.append(item)
                except (ValueError, TypeError):
                    continue
    except OSError:
        logger.warning("nao consegui ler a memoria local", exc_info=True)
    return resultado


def _limpar_expirados() -> int:
    dias = _ler_config()["dias"]
    limite = datetime.now(UTC) - timedelta(days=dias)
    atuais = []
    removidos = 0
    for item in _registros_validos():
        try:
            data = datetime.fromisoformat(item["data"])
            if data.tzinfo is None:
                data = data.replace(tzinfo=UTC)
        except (ValueError, TypeError):
            removidos += 1
            continue
        if data >= limite:
            atuais.append(item)
        else:
            removidos += 1
    if removidos:
        texto = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in atuais)
        _gravar_atomico(caminho_registros(), texto)
    return removidos


def iniciar_limpeza_periodica(intervalo_segundos: int = 6 * 60 * 60) -> None:
    """Limpa vencidos ao iniciar e depois periodicamente enquanto o Jarvis estiver aberto."""
    global _limpeza_iniciada
    with _lock:
        if _limpeza_iniciada:
            return
        _limpeza_iniciada = True
        _limpar_expirados()

    def rotina() -> None:
        while True:
            threading.Event().wait(max(300, intervalo_segundos))
            try:
                with _lock:
                    _limpar_expirados()
            except Exception:  # noqa: BLE001 - limpeza nunca pode derrubar o assistente
                logger.warning("falha na limpeza periodica da memoria", exc_info=True)

    threading.Thread(target=rotina, name="jarvis-memoria-limpeza", daemon=True).start()


def registrar(interlocutor: str, texto: str) -> bool:
    """Guarda somente falas do usuario/Jarvis; avisos internos nunca entram na memoria."""
    if interlocutor not in {"voce", "jarvis"} or not isinstance(texto, str):
        return False
    limpo = texto.strip()
    if not limpo:
        return False
    item = {
        "data": datetime.now(UTC).isoformat(),
        "interlocutor": interlocutor,
        "texto": limpo[:12000],
    }
    with _lock:
        _limpar_expirados()
        arquivo = caminho_registros()
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            with arquivo.open("a", encoding="utf-8", newline="\n") as saida:
                saida.write(json.dumps(item, ensure_ascii=False) + "\n")
            return True
        except OSError:
            logger.warning("nao consegui adicionar fala a memoria", exc_info=True)
            return False


def estado() -> dict[str, Any]:
    with _lock:
        _limpar_expirados()
        itens = _registros_validos()
        return {
            "ok": True,
            "dias": _ler_config()["dias"],
            "total": len(itens),
            "arquivo": str(caminho_registros()),
        }


def contexto_recente(max_caracteres: int = 12000) -> str:
    """Devolve um trecho recente para continuidade entre sessoes, sem exceder o limite."""
    if isinstance(max_caracteres, bool) or not isinstance(max_caracteres, int):
        return ""
    limite = max(0, min(max_caracteres, 30000))
    if not limite:
        return ""
    with _lock:
        _limpar_expirados()
        linhas = []
        for item in _registros_validos():
            nome = "Usuário" if item["interlocutor"] == "voce" else "Jarvis"
            linhas.append(f"{nome}: {item['texto']}")
        texto = "\n".join(linhas)
        return texto[-limite:]


def configurar(dias: object) -> dict[str, Any]:
    if isinstance(dias, bool) or not isinstance(dias, int) or dias not in DIAS_PERMITIDOS:
        return {"ok": False, "mensagem": "Escolha um prazo válido para a memória."}
    with _lock:
        if not _gravar_atomico(caminho_config(), json.dumps({"dias": dias}, indent=2)):
            return {"ok": False, "mensagem": "Não consegui salvar o prazo da memória."}
        removidos = _limpar_expirados()
        return {
            "ok": True,
            "dias": dias,
            "removidos": removidos,
            "mensagem": f"Retenção de {dias} dias salva.",
        }


def apagar_tudo() -> dict[str, Any]:
    with _lock:
        arquivo = caminho_registros()
        try:
            arquivo.unlink(missing_ok=True)
            return {"ok": True, "total": 0, "mensagem": "Toda a memória de conversas foi apagada."}
        except OSError:
            logger.warning("nao consegui apagar a memoria", exc_info=True)
            return {"ok": False, "mensagem": "Não consegui apagar a memória. Tente novamente."}
