from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jarvis import memoria


def _paths(monkeypatch, tmp_path: Path):
    pasta = tmp_path / "memoria"
    monkeypatch.setattr(memoria, "pasta_memoria", lambda: pasta)
    monkeypatch.setattr(memoria, "caminho_registros", lambda: pasta / "conversas.jsonl")
    monkeypatch.setattr(memoria, "caminho_config", lambda: pasta / "config.json")
    return pasta


def test_memoria_separada_registra_falas_e_ignora_sistema(monkeypatch, tmp_path):
    _paths(monkeypatch, tmp_path)
    assert memoria.registrar("voce", "Olá Jarvis")
    assert memoria.registrar("jarvis", "Olá, senhor")
    assert not memoria.registrar("sistema", "aviso interno")
    estado = memoria.estado()
    assert estado["dias"] == 30
    assert estado["total"] == 2
    assert memoria.caminho_registros().exists()


def test_configurar_prazo_e_validado(monkeypatch, tmp_path):
    _paths(monkeypatch, tmp_path)
    assert memoria.configurar(7)["ok"]
    assert memoria.estado()["dias"] == 7
    assert not memoria.configurar(0)["ok"]
    assert not memoria.configurar(True)["ok"]


def test_limpeza_automatica_remove_registros_antigos(monkeypatch, tmp_path):
    _paths(monkeypatch, tmp_path)
    memoria.configurar(7)
    antigos = {
        "data": (datetime.now(UTC) - timedelta(days=8)).isoformat(),
        "interlocutor": "voce",
        "texto": "antigo",
    }
    recentes = {"data": datetime.now(UTC).isoformat(), "interlocutor": "jarvis", "texto": "recente"}
    memoria.caminho_registros().write_text(
        json.dumps(antigos) + "\n" + json.dumps(recentes) + "\n", encoding="utf-8"
    )
    estado = memoria.estado()
    assert estado["total"] == 1
    assert json.loads(memoria.caminho_registros().read_text(encoding="utf-8"))["texto"] == "recente"


def test_apagar_tudo_nao_apaga_configuracao(monkeypatch, tmp_path):
    _paths(monkeypatch, tmp_path)
    memoria.configurar(15)
    memoria.registrar("voce", "segredo de teste")
    assert memoria.apagar_tudo()["ok"]
    assert memoria.estado()["total"] == 0
    assert memoria.estado()["dias"] == 15



def test_contexto_recente_retorna_falas_em_ordem_e_respeita_limite(monkeypatch, tmp_path):
    _paths(monkeypatch, tmp_path)
    memoria.registrar("voce", "Lembre que meu projeto se chama Nexus")
    memoria.registrar("jarvis", "Vou lembrar, senhor.")
    contexto = memoria.contexto_recente()
    assert contexto.index("Usuário:") < contexto.index("Jarvis:")
    assert "Nexus" in contexto
    assert len(memoria.contexto_recente(12)) == 12
