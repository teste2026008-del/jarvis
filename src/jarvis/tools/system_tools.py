"""Ferramentas locais de sistema: data, diagnostico e otimizacao segura."""

from __future__ import annotations

import logging
import os
import tempfile
import time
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

TURBO_MIN_AGE_DAYS = 7
TURBO_MAX_FILES = 5000


class SystemTools:
    """Informacoes e manutencao local, limitada a arquivos temporarios antigos."""

    TOOL_NAMES: tuple[str, ...] = ("current_time", "system_status", "turbo_optimize")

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
                f"({ram.used / (1024**3):.1f} de {ram.total / (1024**3):.1f} GB).",
                f"- Armazenamento: {disco.percent:.0f}% em uso "
                f"({disco.free / (1024**3):.1f} GB livres de "
                f"{disco.total / (1024**3):.1f} GB).",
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
                    linhas.append(f"  • {nome}: {bytes_usados / (1024**2):.0f} MB.")
            if cpu >= 90:
                linhas.append("Aviso: o uso do processador esta muito alto.")
            if ram.percent >= 90:
                linhas.append("Aviso: a memoria RAM esta quase cheia.")
            if disco.percent >= 95:
                linhas.append("Aviso: o armazenamento esta quase cheio.")
            return "\n".join(linhas)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("nao foi possivel consultar o estado do computador: %s", exc)
            return "Nao consegui consultar todos os dados do computador agora."

    def turbo_optimize(self) -> str:
        """Limpa temporarios antigos sem tocar em arquivos pessoais."""
        try:
            temporarios = Path(tempfile.gettempdir()).resolve()
            home = Path.home().resolve()
            if (
                not temporarios.is_dir()
                or temporarios == Path(temporarios.anchor)
                or temporarios == home
                or temporarios in home.parents
            ):
                return (\n                    "Nao executei a limpeza: a pasta temporaria nao passou na verificacao de "\n                    "seguranca."\n                )

            limite = time.time() - TURBO_MIN_AGE_DAYS * 24 * 60 * 60
            removidos = 0
            bytes_liberados = 0
            ignorados = 0

            # Nao segue links simbolicos, nao remove pastas e nunca toca em arquivos recentes.
            for raiz, diretorios, arquivos in os.walk(temporarios, topdown=True, followlinks=False):
                diretorios[:] = [
                    nome
                    for nome in diretorios
                    if not (Path(raiz) / nome).is_symlink()
                ]
                for nome in arquivos:
                    if removidos + ignorados >= TURBO_MAX_FILES:
                        break
                    caminho = Path(raiz) / nome
                    try:
                        if caminho.is_symlink() or not caminho.is_file():
                            ignorados += 1
                            continue
                        info = caminho.stat(follow_symlinks=False)
                        if info.st_mtime >= limite:
                            continue
                        tamanho = info.st_size
                        caminho.unlink()
                        removidos += 1
                        bytes_liberados += tamanho
                    except OSError:
                        ignorados += 1
                if removidos + ignorados >= TURBO_MAX_FILES:
                    break

            megabytes = bytes_liberados / (1024 * 1024)
            gigabytes = bytes_liberados / (1024**3)
            espaco = f"{gigabytes:.2f} GB" if gigabytes >= 1 else f"{megabytes:.1f} MB"
            linhas = [
                "Turbo Inteligente concluido.",
                f"- Arquivos temporarios antigos removidos: {removidos}.",
                f"- Espaco liberado: {espaco}.",
                f"- Itens ignorados ou bloqueados pelo sistema: {ignorados}.",
                "- Arquivos pessoais, downloads, documentos e programas foram preservados.",
                "- Nenhum programa foi fechado e nenhuma configuracao do Windows foi alterada.",
            ]
            if removidos + ignorados >= TURBO_MAX_FILES:
                linhas.append("- Limite de seguranca atingido; execute novamente para continuar.")
            return "\n".join(linhas)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("falha na otimizacao segura: %s", exc)
            return (\n                "Nao consegui concluir a limpeza temporaria. Nenhuma configuracao do sistema "\n                "foi alterada."\n            )
