"""Ferramentas locais de sistema: data, hora e diagnostico do computador."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

import psutil

logger = logging.getLogger(__name__)

WEEKDAYS: tuple[str, ...] = (
    "segunda-feira",
    "terca-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sabado",
    "domingo",
)


class SystemTools:
    """Informacoes locais e somente de leitura sobre o proprio computador."""

    TOOL_NAMES: tuple[str, ...] = ("current_time", "system_status")

    def current_time(self) -> str:
        """Informa a data, o dia da semana e a hora atuais do computador."""
        now = datetime.now()
        return f"{WEEKDAYS[now.weekday()]}, {now:%d/%m/%Y}, {now:%H:%M}"

    def system_status(self) -> str:
        """Mostra uso de CPU, memoria RAM, armazenamento, bateria e apps que mais consomem RAM."""
        try:
            cpu = psutil.cpu_percent(interval=0.25)
            ram = psutil.virtual_memory()
            disco = psutil.disk_usage(str(Path.home().anchor or Path.home()))
            linhas = [
                "Diagnostico do computador:",
                f"- Processador (CPU): {cpu:.0f}% de uso.",
                f"- Memoria RAM: {ram.percent:.0f}% em uso "
                f"({ram.used / (1024 ** 3):.1f} de {ram.total / (1024 ** 3):.1f} GB).",
                f"- Armazenamento: {disco.percent:.0f}% em uso "
                f"({disco.free / (1024 ** 3):.1f} GB livres de "
                f"{disco.total / (1024 ** 3):.1f} GB).",
            ]
            bateria = psutil.sensors_battery()
            if bateria is None:
                linhas.append("- Bateria: nao detectada (pode ser um computador de mesa).")
            else:
                estado = "carregando" if bateria.power_plugged else "na bateria"
                linhas.append(f"- Bateria: {bateria.percent:.0f}%, {estado}.")
            processos = []
            for processo in psutil.process_iter(["name", "memory_info"]):
                try:
                    nome = processo.info.get("name") or "processo desconhecido"
                    memoria = processo.info.get("memory_info")
                    if memoria is not None and memoria.rss > 0:
                        processos.append((memoria.rss, nome))
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
            processos.sort(reverse=True)
            if processos:
                linhas.append("- Maiores consumidores de RAM:")
                for bytes_usados, nome in processos[:3]:
                    linhas.append(f"  • {nome}: {bytes_usados / (1024 ** 2):.0f} MB.")
            if cpu >= 90:
                linhas.append("Aviso: o uso do processador esta muito alto.")
            if ram.percent >= 90:
                linhas.append("Aviso: a memoria RAM esta quase cheia.")
            if disco.percent >= 95:
                linhas.append("Aviso: o armazenamento esta quase cheio.")
            return "\\n".join(linhas)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("nao foi possivel consultar o estado do computador: %s", exc)
            return "Nao consegui consultar todos os dados do computador agora."
