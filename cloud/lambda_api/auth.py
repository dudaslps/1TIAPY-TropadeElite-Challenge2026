"""
Autenticação própria — para quando o Cognito não está disponível
(é o caso do AWS Academy / Learner Lab).

Tudo com a biblioteca padrão do Python: hmac, hashlib, base64, json.
Nenhuma dependência, nenhuma layer.

  senha  -> PBKDF2-HMAC-SHA256, 200.000 iterações, salt de 16 bytes por usuário
  token  -> JWT HS256 assinado com JWT_SECRET

O mesmo arquivo é usado pela Lambda de login (para emitir) e pela Lambda de
API (para validar). Não é o Cognito, mas o formato do token é o mesmo JWT —
então trocar para o Cognito depois é mudar quem emite, não quem consome.
"""
import base64
import hashlib
import hmac
import json
import os
import time

SEGREDO = os.environ.get("JWT_SECRET", "")
VALIDADE_H = int(os.environ.get("JWT_VALIDADE_HORAS", "8"))
ITERACOES = 200_000


# ------------------------------------------------------------------ base64url
def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def _deb64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


# ------------------------------------------------------------------- senha
def hash_senha(senha: str, salt: bytes = None) -> str:
    """Devolve 'pbkdf2$<iteracoes>$<salt_b64>$<hash_b64>'."""
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode(), salt, ITERACOES)
    return f"pbkdf2${ITERACOES}${_b64(salt)}${_b64(dk)}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, it, salt_b64, hash_b64 = guardado.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", senha.encode(), _deb64(salt_b64), int(it))
        return hmac.compare_digest(_b64(dk), hash_b64)
    except Exception:
        return False


# ------------------------------------------------------------------- token
# Hierarquia de perfis. Um número maior enxerga tudo que os menores enxergam.
# Serve para uma coisa só: decidir se alguém pode ENTRAR como um perfil
# diferente do seu. Descer é permitido (a seguradora pode ver o sistema pelos
# olhos do operador); subir, nunca.
NIVEL_PERFIL = {"CLIENTE": 1, "OPERADOR": 1, "ANALISTA": 2, "ADMIN": 3}


def perfil_de_sessao(perfil_do_usuario: str, pedido) -> str:
    """Qual perfil vale nesta sessão.

    Sem pedido, vale o do cadastro. Com pedido, só é aceito se for do mesmo
    nível ou MENOR — senão ignora e devolve o do cadastro. É isso que impede
    um operador de entrar como seguradora só mandando outro JSON no login.
    """
    atual = (perfil_do_usuario or "OPERADOR").upper()
    alvo = (pedido or "").strip().upper()
    if not alvo or alvo not in NIVEL_PERFIL:
        return atual
    if NIVEL_PERFIL.get(alvo, 9) <= NIVEL_PERFIL.get(atual, 0):
        return alvo
    return atual


def gerar_token(sub: str, email: str, perfil: str = "OPERADOR", cliente_id=None,
                perfil_cadastro: str = None) -> dict:
    if not SEGREDO:
        raise RuntimeError("JWT_SECRET não configurado")
    agora = int(time.time())
    expira = agora + VALIDADE_H * 3600
    cabecalho = {"alg": "HS256", "typ": "JWT"}
    corpo = {"sub": sub, "email": email, "perfil": perfil,
             "perfil_cadastro": (perfil_cadastro or perfil),
             "cliente_id": cliente_id, "iat": agora, "exp": expira,
             "iss": "sompo-tropa-elite"}
    parte = _b64(json.dumps(cabecalho, separators=(",", ":")).encode()) + "." + \
            _b64(json.dumps(corpo, separators=(",", ":")).encode())
    assinatura = hmac.new(SEGREDO.encode(), parte.encode(), hashlib.sha256).digest()
    return {"token": parte + "." + _b64(assinatura),
            "expira_em": expira, "validade_segundos": expira - agora}


def validar_token(token: str) -> dict:
    """Devolve o payload, ou levanta ValueError. Nunca devolve None silencioso."""
    if not SEGREDO:
        raise ValueError("JWT_SECRET não configurado no servidor")
    if not token:
        raise ValueError("token ausente")
    token = token.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    partes = token.split(".")
    if len(partes) != 3:
        raise ValueError("token malformado")
    parte, assinatura = ".".join(partes[:2]), partes[2]
    esperada = _b64(hmac.new(SEGREDO.encode(), parte.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(esperada, assinatura):
        raise ValueError("assinatura inválida")
    corpo = json.loads(_deb64(partes[1]))
    if corpo.get("exp", 0) < time.time():
        raise ValueError("token expirado")
    return corpo
