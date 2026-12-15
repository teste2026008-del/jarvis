"""Ferramentas Cloudflare: listar contas/projetos e publicar sites como Workers.

Todas as chamadas usam o token salvo pelo painel de Conexões. O token nunca e retornado
nem registrado. Operacoes de escrita sao limitadas a publicar/atualizar um Worker.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from dotenv import dotenv_values

from jarvis import armazenamento

API = "https://api.cloudflare.com/client/v4"
TIMEOUT = httpx.Timeout(30.0, connect=8.0)
_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,56}[a-z0-9])?$")


class CloudflareTools:
    """Acoes Cloudflare autorizadas pelo token pessoal salvo nas Conexoes."""

    TOOL_NAMES = (
        "cloudflare_list_accounts",
        "cloudflare_list_workers",
        "cloudflare_list_pages_projects",
        "cloudflare_publish_site",
        "cloudflare_create_pages_project",
    )

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        values = dotenv_values(armazenamento.caminho_env_usuario())
        token = str(values.get("CLOUDFLARE_API_TOKEN") or "")
        if len(token) < 20:
            return {"ok": False, "mensagem": "Conecte a Cloudflare na aba Conexoes primeiro."}
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        try:
            with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
                response = client.request(method, f"{API}{path}", headers=headers, **kwargs)
            try:
                data = response.json()
            except ValueError:
                data = {}
            if not response.is_success or data.get("success") is False:
                errors = data.get("errors") or []
                detail = "; ".join(str(x.get("message", "erro da API")) for x in errors[:2])
                return {
                    "ok": False,
                    "mensagem": detail or f"Cloudflare HTTP {response.status_code}.",
                }
            return {"ok": True, "dados": data.get("result", data)}
        except httpx.HTTPError:
            return {"ok": False, "mensagem": "Falha de acesso a API Cloudflare."}

    @staticmethod
    def _format(result: dict[str, Any], transform: Any) -> str:
        if not result["ok"]:
            return f"Cloudflare: {result['mensagem']}"
        return transform(result["dados"])

    def cloudflare_list_accounts(self) -> str:
        """Lista as contas Cloudflare acessiveis pelo token conectado."""
        result = self._request("GET", "/accounts", params={"per_page": 50})
        return self._format(
            result,
            lambda rows: (
                "Contas Cloudflare:\n"
                + (
                    "\n".join(f"- {x.get('name')} (ID: {x.get('id')})" for x in rows)
                    or "Nenhuma conta."
                )
            ),
        )

    def cloudflare_list_workers(self, account_id: str) -> str:
        """Lista os Workers de uma conta. Use o ID retornado por cloudflare_list_accounts."""
        if not re.fullmatch(r"[a-fA-F0-9]{32}", str(account_id).strip()):
            return "ID da conta invalido. Liste as contas e copie o ID."
        result = self._request("GET", f"/accounts/{account_id}/workers/scripts")
        return self._format(
            result,
            lambda rows: (
                "Workers publicados:\n"
                + (
                    "\n".join(f"- {x.get('id') or x.get('script')}" for x in rows)
                    or "Nenhum Worker encontrado."
                )
            ),
        )

    def cloudflare_list_pages_projects(self, account_id: str) -> str:
        """Lista projetos Cloudflare Pages da conta informada."""
        if not re.fullmatch(r"[a-fA-F0-9]{32}", str(account_id).strip()):
            return "ID da conta invalido. Liste as contas e copie o ID."
        result = self._request("GET", f"/accounts/{account_id}/pages/projects")
        return self._format(
            result,
            lambda rows: (
                "Projetos Pages:\n"
                + (
                    "\n".join(f"- {x.get('name')} ({x.get('subdomain', '')})" for x in rows)
                    or "Nenhum projeto Pages encontrado."
                )
            ),
        )

    def cloudflare_publish_site(self, account_id: str, nome: str, html: str) -> str:
        """Publica ou atualiza um site HTML como Worker."""
        nome = str(nome).strip().lower()
        if not re.fullmatch(r"[a-fA-F0-9]{32}", str(account_id).strip()):
            return "ID da conta invalido. Liste as contas e copie o ID."
        if not _NAME.fullmatch(nome):
            return "Nome invalido. Use letras minusculas, numeros e hifens, com ate 58 caracteres."
        if not isinstance(html, str) or not html.strip() or len(html.encode("utf-8")) > 1_000_000:
            return "Envie o HTML completo do site (ate 1 MB)."
        script = (
            "export default { fetch() { return new Response("
            + json.dumps(html, ensure_ascii=False)
            + ', { headers: { "content-type": "text/html; charset=utf-8" } }); } };'
        )
        metadata = {"main_module": "index.js", "compatibility_date": "2026-12-15"}
        result = self._request(
            "PUT",
            f"/accounts/{account_id}/workers/scripts/{nome}",
            files={
                "metadata": (None, __import__("json").dumps(metadata), "application/json"),
                "index.js": ("index.js", script.encode("utf-8"), "application/javascript+module"),
            },
        )
        if not result["ok"]:
            return f"Cloudflare: {result['mensagem']}"
        subdomain = self._request("GET", f"/accounts/{account_id}/workers/subdomain")
        if subdomain["ok"] and isinstance(subdomain["dados"], dict):
            host = subdomain["dados"].get("subdomain")
            if host:
                return f"Site publicado/atualizado: https://{nome}.{host}.workers.dev"
        return f"Worker {nome} publicado. Ative workers.dev no painel se necessario."

    def cloudflare_create_pages_project(
        self, account_id: str, nome: str, production_branch: str = "main"
    ) -> str:
        """Cria projeto vazio no Cloudflare Pages."""
        nome = str(nome).strip().lower()
        if not re.fullmatch(r"[a-fA-F0-9]{32}", str(account_id).strip()):
            return "ID da conta invalido. Liste as contas e copie o ID."
        if not _NAME.fullmatch(nome):
            return "Nome invalido. Use letras minusculas, numeros e hifens."
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", str(production_branch)):
            return "Nome de branch invalido."
        result = self._request(
            "POST",
            f"/accounts/{account_id}/pages/projects",
            json={"name": nome, "production_branch": production_branch},
        )
        return self._format(result, lambda data: f"Projeto Pages criado: {data.get('name', nome)}.")
