"""
Lambda sompo-auth — login sem Cognito.

Existe porque o AWS Academy / Learner Lab normalmente NÃO libera o Cognito.
Guarda os usuários no mesmo DynamoDB (pk = USUARIO#<email>) e emite um JWT
HS256 que a Lambda de API valida. O front não muda: continua guardando o
token no localStorage e mandando no header Authorization.

Rotas (todas sem autorizador, é a porta de entrada):
  POST /auth/login          {"email","senha"}  -> {"token", "expira_em", "usuario"}
  POST /auth/trocar-senha   {"email","senha","nova_senha"}
  POST /auth/criar          {"email","senha","nome","perfil"}   header x-admin-key
  GET  /auth/verificar      header Authorization -> valida o token

Variáveis de ambiente: TABELA, JWT_SECRET, ADMIN_KEY, JWT_VALIDADE_HORAS
"""
import json
import os
import time

import boto3

import auth

TABELA = os.environ.get("TABELA", "sompo_telemetria")
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")

_tabela = boto3.resource("dynamodb").Table(TABELA)

CORS = {"Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "content-type,authorization,x-admin-key",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS"}


def _resp(status, corpo):
    return {"statusCode": status, "headers": CORS,
            "body": json.dumps(corpo, ensure_ascii=False, default=str)}


def _chave(email):
    return {"pk": f"USUARIO#{email.strip().lower()}", "sk": "PERFIL"}


def buscar_usuario(email):
    r = _tabela.get_item(Key=_chave(email))
    return r.get("Item")


def criar(dados):
    email = (dados.get("email") or "").strip().lower()
    senha = dados.get("senha") or ""
    if not email or len(senha) < 8:
        return _resp(400, {"erro": "email obrigatório e senha com no mínimo 8 caracteres"})
    if buscar_usuario(email):
        return _resp(409, {"erro": "usuário já existe"})
    item = {**_chave(email),
            "tipo_registro": "USUARIO",
            "email": email,
            "nome": dados.get("nome") or email.split("@")[0],
            "perfil": dados.get("perfil") or "OPERADOR",
            "cliente_id": dados.get("cliente_id"),
            "senha_hash": auth.hash_senha(senha),
            "ativo": True,
            "criado_em": int(time.time())}
    _tabela.put_item(Item=item)
    return _resp(201, {"ok": True, "email": email, "perfil": item["perfil"]})


def login(dados):
    email = (dados.get("email") or "").strip().lower()
    senha = dados.get("senha") or ""
    u = buscar_usuario(email)
    # mensagem igual nos dois casos, de propósito: não entregamos para quem
    # está tentando adivinhar se o e-mail existe ou não
    if not u or not u.get("ativo") or not auth.conferir_senha(senha, u.get("senha_hash", "")):
        time.sleep(0.4)
        return _resp(401, {"erro": "E-mail ou senha incorretos."})

    cadastro = u.get("perfil", "OPERADOR")
    # A tela de login pode pedir para entrar com outro perfil. Quem decide se
    # pode é o servidor, não o navegador: perfil_de_sessao só deixa DESCER.
    sessao = auth.perfil_de_sessao(cadastro, dados.get("perfil_sessao"))

    t = auth.gerar_token(sub=email, email=email,
                         perfil=sessao,
                         cliente_id=u.get("cliente_id"),
                         perfil_cadastro=cadastro)
    _tabela.update_item(Key=_chave(email),
                        UpdateExpression="SET ultimo_login = :a",
                        ExpressionAttributeValues={":a": int(time.time())})
    return _resp(200, {**t, "usuario": {"email": email, "nome": u.get("nome"),
                                        "perfil": sessao,
                                        "perfil_cadastro": cadastro}})


def trocar_senha(dados):
    email = (dados.get("email") or "").strip().lower()
    u = buscar_usuario(email)
    if not u or not auth.conferir_senha(dados.get("senha") or "", u.get("senha_hash", "")):
        return _resp(401, {"erro": "E-mail ou senha incorretos."})
    nova = dados.get("nova_senha") or ""
    if len(nova) < 8:
        return _resp(400, {"erro": "A nova senha precisa ter no mínimo 8 caracteres."})
    _tabela.update_item(Key=_chave(email),
                        UpdateExpression="SET senha_hash = :h",
                        ExpressionAttributeValues={":h": auth.hash_senha(nova)})
    return _resp(200, {"ok": True})


def handler(event, context):
    rc = event.get("requestContext", {})
    metodo = rc.get("http", {}).get("method") or event.get("httpMethod", "POST")
    caminho = (rc.get("http", {}).get("path") or event.get("rawPath") or "/")
    if metodo == "OPTIONS":
        return {"statusCode": 204, "headers": CORS}

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        dados = json.loads(event.get("body") or "{}")
    except Exception:
        dados = {}

    try:
        if caminho.endswith("/login"):
            return login(dados)
        if caminho.endswith("/trocar-senha"):
            return trocar_senha(dados)
        if caminho.endswith("/criar"):
            if not ADMIN_KEY or headers.get("x-admin-key") != ADMIN_KEY:
                return _resp(403, {"erro": "x-admin-key inválida"})
            return criar(dados)
        if caminho.endswith("/verificar"):
            return _resp(200, auth.validar_token(headers.get("authorization", "")))
        return _resp(404, {"erro": "rota não encontrada", "caminho": caminho})
    except ValueError as e:
        return _resp(401, {"erro": str(e)})
    except Exception as e:
        print("[auth] erro:", repr(e))
        return _resp(500, {"erro": "falha interna"})
