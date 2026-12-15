"""Conexoes opcionais do Jarvis com servicos externos.

As credenciais ficam no .env privado do usuario. O modulo nunca devolve tokens
nem inclui cabecalhos de autenticacao em mensagens ou logs.
"""
from __future__ import annotations

from typing import Any

import httpx
from dotenv import dotenv_values

from jarvis import armazenamento

TIMEOUT = httpx.Timeout(12.0, connect=5.0)
SERVICOS = {
    "cloudflare": {
        "token": "CLOUDFLARE_API_TOKEN",
        "extra": None,
        "nome": "Cloudflare",
    },
    "github": {
        "token": "GITHUB_TOKEN",
        "extra": None,
        "nome": "GitHub",
    },
    "whatsapp": {
        "token": "WHATSAPP_ACCESS_TOKEN",
        "extra": "WHATSAPP_PHONE_NUMBER_ID",
        "nome": "WhatsApp",
    },
}


def _credenciais() -> dict[str, str]:
    valores = dotenv_values(armazenamento.caminho_env_usuario())
    return {str(k): str(v) for k, v in valores.items() if k and v is not None}


def estado() -> dict[str, dict[str, Any]]:
    valores = _credenciais()
    resultado: dict[str, dict[str, Any]] = {}
    for chave, item in SERVICOS.items():
        token = valores.get(item["token"], "")
        extra = valores.get(item["extra"], "") if item["extra"] else ""
        resultado[chave] = {
            "conectado": bool(token and (not item["extra"] or extra)),
            "credencial_salva": bool(token),
            "identificador": extra,
            "nome": item["nome"],
        }
    return resultado


def _requisicao(
    servico: str, token: str, identificador: str, transport: Any = None
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True, transport=transport) as client:
        if servico == "cloudflare":
            resposta = client.get(
                "https://api.cloudflare.com/client/v4/user/tokens/verify",
                headers=headers,
            )
            dados = resposta.json()
            if resposta.is_success and dados.get("success") is True:
                status = dados.get("result", {}).get("status", "active")
                if status != "active":
                    return {
                        "ok": False,
                        "mensagem": "O token Cloudflare existe, mas não está ativo.",
                    }
                return {"ok": True, "mensagem": "Cloudflare conectado e token ativo."}
            return {
                "ok": False,
                "mensagem": "A Cloudflare recusou o token. Confira a chave e as permissões.",
            }

        if servico == "github":
            resposta = client.get(
                "https://api.github.com/user",
                headers={**headers, "X-GitHub-Api-Version": "2022-11-28"},
            )
            if resposta.is_success:
                dados = resposta.json()
                usuario = dados.get("login", "conta conectada")
                return {"ok": True, "mensagem": f"GitHub conectado como @{usuario}."}
            return {
                "ok": False,
                "mensagem": "O GitHub recusou o token. Confira a chave e o acesso à conta.",
            }

        resposta = client.get(
            f"https://graph.facebook.com/v27.0/{identificador}",
            params={"fields": "display_phone_number,verified_name"},
            headers=headers,
        )
        if resposta.is_success:
            dados = resposta.json()
            numero = dados.get("display_phone_number", "número verificado")
            nome = dados.get("verified_name", "")
            detalhe = f" ({nome})" if nome else ""
            return {"ok": True, "mensagem": f"WhatsApp conectado: {numero}{detalhe}."}
        return {
            "ok": False,
            "mensagem": (
                "A Meta recusou o token ou o ID do número. "
                "Confira as permissões WhatsApp Business."
            ),
        }


def conectar(
    servico: str, token: str, identificador: str = "", transport: Any = None
) -> dict[str, Any]:
    if servico not in SERVICOS:
        return {"ok": False, "mensagem": "Integração desconhecida."}
    item = SERVICOS[servico]
    salvas = _credenciais()
    token = token.strip() or salvas.get(item["token"], "")
    identificador = identificador.strip() or (
        salvas.get(item["extra"], "") if item["extra"] else ""
    )
    if len(token) < 20 or len(token) > 4096:
        return {"ok": False, "mensagem": "Informe um token válido."}
    if servico == "whatsapp" and (not identificador.isdigit() or len(identificador) < 5):
        return {
            "ok": False,
            "mensagem": "Informe o ID numérico do telefone do WhatsApp Cloud API.",
        }
    resultado = _requisicao(servico, token, identificador, transport)
    if not resultado["ok"]:
        return resultado
    alteracoes: dict[str, str | None] = {item["token"]: token}
    if item["extra"]:
        alteracoes[item["extra"]] = identificador
    if not armazenamento.salvar_segredos(alteracoes):
        return {
            "ok": False,
            "mensagem": "Conectou, mas não consegui guardar a credencial neste computador.",
        }
    return resultado


def desconectar(servico: str) -> dict[str, Any]:
    if servico not in SERVICOS:
        return {"ok": False, "mensagem": "Integração desconhecida."}
    item = SERVICOS[servico]
    alteracoes: dict[str, str | None] = {item["token"]: None}
    if item["extra"]:
        alteracoes[item["extra"]] = None
    if not armazenamento.salvar_segredos(alteracoes):
        return {"ok": False, "mensagem": "Não consegui remover a credencial salva."}
    return {"ok": True, "mensagem": f"{item['nome']} desconectado."}


GITHUB_OAUTH_CLIENT_ID = "Iv23liqkao2bAXxNucHY"
_GITHUB_DEVICE: dict[str, str] = {}


def github_iniciar_login(transport: Any = None) -> dict[str, Any]:
    """Inicia o Device Flow oficial do GitHub."""
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            resposta = client.post(
                "https://github.com/login/device/code",
                data={"client_id": GITHUB_OAUTH_CLIENT_ID, "scope": "repo"},
                headers={"Accept": "application/json"},
            )
            dados = resposta.json()
        if (
            not resposta.is_success
            or not dados.get("device_code")
            or not dados.get("user_code")
        ):
            return {
                "ok": False,
                "mensagem": (
                    "O GitHub não iniciou a autorização. Confira se o Device Flow "
                    "está ativado no aplicativo OAuth."
                ),
            }
        _GITHUB_DEVICE.clear()
        _GITHUB_DEVICE.update(
            device_code=str(dados["device_code"]),
            interval=str(max(5, int(dados.get("interval", 5)))),
        )
        return {
            "ok": True,
            "codigo": str(dados["user_code"]),
            "verificacao": str(
                dados.get("verification_uri", "https://github.com/login/device")
            ),
            "intervalo": int(_GITHUB_DEVICE["interval"]),
            "expira_em": max(60, int(dados.get("expires_in", 900))),
        }
    except (httpx.HTTPError, ValueError, TypeError):
        return {"ok": False, "mensagem": "Não consegui iniciar o login do GitHub."}


def github_concluir_login(transport: Any = None) -> dict[str, Any]:
    """Consulta a autorização pendente e salva o token somente após validá-lo."""
    device = _GITHUB_DEVICE.get("device_code", "")
    if not device:
        return {"ok": False, "mensagem": "Inicie o login do GitHub novamente."}
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            resposta = client.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": GITHUB_OAUTH_CLIENT_ID,
                    "device_code": device,
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                },
                headers={"Accept": "application/json"},
            )
            dados = resposta.json()
        erro = dados.get("error")
        if erro in {"authorization_pending", "slow_down"}:
            intervalo = int(_GITHUB_DEVICE.get("interval", "5"))
            if erro == "slow_down":
                intervalo += 5
                _GITHUB_DEVICE["interval"] = str(intervalo)
            return {
                "ok": True,
                "pendente": True,
                "intervalo": intervalo,
                "mensagem": "Aguardando você autorizar no GitHub…",
            }
        if erro:
            _GITHUB_DEVICE.clear()
            return {
                "ok": False,
                "mensagem": "A autorização expirou ou foi cancelada. Tente novamente.",
            }
        token = str(dados.get("access_token", ""))
        if not token:
            return {
                "ok": False,
                "mensagem": "O GitHub não retornou uma autorização válida.",
            }
        resultado = conectar("github", token, transport=transport)
        _GITHUB_DEVICE.clear()
        return {**resultado, "pendente": False}
    except (httpx.HTTPError, ValueError, TypeError):
        return {"ok": False, "mensagem": "Falha ao concluir o login do GitHub."}
