"""Ferramentas Cloudflare: listar contas/projetos e publicar sites como Workers.

Todas as chamadas usam o token salvo pelo painel de Conexões. O token nunca e retornado
nem registrado. Operacoes de escrita sao limitadas a publicar/atualizar um Worker.
"""

from __future__ import annotations

import json
import logging
import re
import webbrowser
from typing import Any

import httpx
from dotenv import dotenv_values

from jarvis import armazenamento
from jarvis.config import Settings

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
        "cloudflare_build_and_publish_site",
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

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
                url = f"https://{nome}.{host}.workers.dev"
                try:
                    # Mostra imediatamente a versao recem-publicada no navegador padrao.
                    # new=0 reutiliza a janela do navegador quando o navegador permitir.
                    webbrowser.open(url, new=0)
                except Exception:  # noqa: BLE001 - falha ao abrir navegador nao desfaz a publicacao
                    logging.getLogger(__name__).warning(
                        "site publicado, mas nao consegui abrir a pagina automaticamente",
                        exc_info=True,
                    )
                return f"Site publicado/atualizado e aberto no navegador: {url}"
        return f"Worker {nome} publicado. Ative workers.dev no painel se necessario."

    def cloudflare_build_and_publish_site(
        self, descricao: str, nome: str, account_id: str = ""
    ) -> str:
        """Cria um site completo com IA e publica na Cloudflare sem exigir codigo do usuario.

        Se houver uma unica conta Cloudflare acessivel, ela e selecionada automaticamente.
        Se houver varias, retorna a lista para o usuario escolher.
        """
        descricao = str(descricao).strip()
        nome = str(nome).strip().lower()
        if len(descricao) < 12 or len(descricao) > 12000:
            return "Descreva o site com pelo menos 12 caracteres e no maximo 12 mil."
        if not _NAME.fullmatch(nome):
            return "Nome invalido. Use letras minusculas, numeros e hifens, com ate 58 caracteres."

        if not account_id:
            contas = self._request("GET", "/accounts", params={"per_page": 50})
            if not contas["ok"]:
                return f"Cloudflare: {contas['mensagem']}"
            rows = contas["dados"] if isinstance(contas["dados"], list) else []
            if not rows:
                return "Nenhuma conta Cloudflare acessivel pelo token conectado."
            if len(rows) > 1:
                opcoes = "\n".join(f"- {x.get('name', 'Conta')} | ID: {x.get('id')}" for x in rows)
                return "Encontrei varias contas Cloudflare. Pergunte qual devo usar:\n" + opcoes
            account_id = str(rows[0].get("id", ""))

        if not re.fullmatch(r"[a-fA-F0-9]{32}", str(account_id).strip()):
            return "ID da conta Cloudflare invalido. Liste as contas e tente novamente."

        prompt = f"""Voce e um engenheiro senior de frontend. Crie um site completo, profissional,
bonito e pronto para publicar, atendendo ao pedido abaixo.

PEDIDO DO CLIENTE:
{descricao}

REQUISITOS OBRIGATORIOS:
- Responda SOMENTE com o documento HTML completo, iniciando em <!doctype html>.
- Um unico arquivo HTML autocontido, com CSS e JavaScript inline.
- Design premium, atual, responsivo para celular/tablet/desktop, com hierarquia visual clara.
- Criar todas as secoes, navegacao, botoes e interacoes coerentes com o pedido; nada de lorem ipsum.
- Incluir acessibilidade, SEO basico, metatags, estados de foco e contraste legivel.
- Formularios devem validar os campos no navegador e informar claramente que precisam de backend
  para enviar/armazenar dados; nunca simular envio real nem prometer integracao inexistente.
- Nao incluir chaves, tokens, senhas, codigo de servidor ou segredos.
- Nao usar markdown, cercas de codigo, explicacoes ou placeholders.
- Use fontes e icones via CSS/HTML simples; evite depender de bibliotecas externas.
- Garanta que o HTML e o JavaScript sejam validos e que nao existam links/botoes sem acao.
"""
        try:
            with httpx.Client(
                timeout=httpx.Timeout(110.0, connect=10.0), follow_redirects=True
            ) as client:
                response = client.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self._settings.text_model}:generateContent",
                    params={"key": self._settings.api_key},
                    json={
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.25,
                            "maxOutputTokens": 8192,
                            "responseMimeType": "text/plain",
                        },
                    },
                )
            if not response.is_success:
                logger = logging.getLogger(__name__)
                logger.warning("Gemini recusou a geracao do site: HTTP %s", response.status_code)
                return (
                    "Não consegui gerar o site agora. Verifique a chave/cota do Google "
                    "e tente novamente."
                )
            payload = response.json()
            candidates = payload.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            html = "\n".join(str(p.get("text", "")) for p in parts).strip()
        except (httpx.HTTPError, ValueError, TypeError):
            return "Falha de conexao ao gerar o site. Tente novamente em instantes."

        html = re.sub(r"^\s*```(?:html)?\s*", "", html, flags=re.IGNORECASE)
        html = re.sub(r"\s*```\s*$", "", html)
        if (
            not html
            or len(html.encode("utf-8")) > 1_000_000
            or not re.search(r"<!doctype\s+html|<html[\s>]", html, re.IGNORECASE)
            or not re.search(r"</html>\s*$", html, re.IGNORECASE)
        ):
            return "A IA nao entregou um HTML completo e valido. Nenhum site foi publicado."
        return self.cloudflare_publish_site(account_id, nome, html)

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
