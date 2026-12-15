"""Testes do diagnostico local de desempenho do computador."""

from __future__ import annotations

from types import SimpleNamespace

import psutil

from jarvis.tools.system_tools import SystemTools


def test_diagnostico_retorna_cpu_ram_disco_e_bateria(monkeypatch) -> None:
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval: 37.0)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=52.0, used=8 * 1024**3, total=16 * 1024**3),
    )
    monkeypatch.setattr(
        psutil,
        "disk_usage",
        lambda path: SimpleNamespace(percent=61.0, free=100 * 1024**3, total=256 * 1024**3),
    )
    monkeypatch.setattr(
        psutil,
        "sensors_battery",
        lambda: SimpleNamespace(percent=84, power_plugged=True),
    )
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [])
    resultado = SystemTools().system_status()
    assert "CPU): 37%" in resultado
    assert "RAM: 52%" in resultado
    assert "Armazenamento: 61%" in resultado
    assert "Bateria: 84%, carregando" in resultado


def test_diagnostico_avisa_quando_recursos_estao_no_limite(monkeypatch) -> None:
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval: 96.0)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=93.0, used=15 * 1024**3, total=16 * 1024**3),
    )
    monkeypatch.setattr(
        psutil,
        "disk_usage",
        lambda path: SimpleNamespace(percent=97.0, free=3 * 1024**3, total=100 * 1024**3),
    )
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [])
    resultado = SystemTools().system_status()
    assert "processador esta muito alto" in resultado
    assert "memoria RAM esta quase cheia" in resultado
    assert "armazenamento esta quase cheio" in resultado


def test_diagnostico_lida_com_computador_sem_bateria(monkeypatch) -> None:
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval: 1.0)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=10.0, used=1, total=10),
    )
    monkeypatch.setattr(
        psutil,
        "disk_usage",
        lambda path: SimpleNamespace(percent=10.0, free=90, total=100),
    )
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [])
    assert "computador de mesa" in SystemTools().system_status()


def test_diagnostico_nao_quebra_se_dados_do_sistema_falharem(monkeypatch) -> None:
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval: (_ for _ in ()).throw(OSError()))
    assert "Nao consegui consultar" in SystemTools().system_status()
