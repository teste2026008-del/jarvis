"""Testes do modo Turbo Inteligente: limpeza limitada a temporarios antigos."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from jarvis.tools.system_tools import SystemTools


def test_turbo_remove_apenas_arquivos_temporarios_antigos(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "usuario"
    temporarios = tmp_path / "temp"
    home.mkdir()
    temporarios.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temporarios))
    agora = 2_000_000_000
    monkeypatch.setattr(time, "time", lambda: agora)

    antigo = temporarios / "cache-antigo.tmp"
    recente = temporarios / "cache-recente.tmp"
    antigo.write_bytes(b"antigo")
    recente.write_bytes(b"recente")
    os.utime(antigo, (agora - 8 * 86400, agora - 8 * 86400))
    os.utime(recente, (agora - 86400, agora - 86400))

    resultado = SystemTools().turbo_optimize()

    assert not antigo.exists()
    assert recente.read_bytes() == b"recente"
    assert "Turbo Inteligente concluido" in resultado
    assert "1. Arquivos temporarios antigos removidos" not in resultado
    assert "Arquivos temporarios antigos removidos: 1" in resultado
    assert "6 bytes" not in resultado


def test_turbo_nao_remove_links_simbolicos(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "usuario"
    temporarios = tmp_path / "temp"
    home.mkdir()
    temporarios.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temporarios))
    alvo = tmp_path / "arquivo-pessoal.txt"
    alvo.write_text("preservar", encoding="utf-8")
    link = temporarios / "atalho.tmp"
    try:
        link.symlink_to(alvo)
    except (OSError, NotImplementedError):
        return

    SystemTools().turbo_optimize()

    assert alvo.read_text(encoding="utf-8") == "preservar"
    assert link.is_symlink()


def test_turbo_recusa_raiz_do_disco(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "usuario"))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(Path("/")))

    resultado = SystemTools().turbo_optimize()

    assert "nao executei a limpeza" in resultado.lower()
