"""
Acesso ao RDS PostgreSQL usando pg8000.

Por que pg8000 e não psycopg2: pg8000 é Python PURO. Basta
`pip install pg8000 -t .` e zipar junto com a Lambda — sem layer compilada,
sem Docker, sem "invalid ELF header". É o caminho mais curto para funcionar.

Variáveis de ambiente:
  DB_HOST, DB_PORT (5432), DB_NAME (sompo), DB_USER, DB_PASSWORD
  DB_SSL (1 = exige TLS, padrão 1)
Se DB_HOST estiver vazio, as funções levantam DBIndisponivel e a API cai
automaticamente para os dados do DynamoDB / demo — o dashboard nunca fica em branco.
"""
import os
import ssl

DB_HOST = os.environ.get("DB_HOST", "").strip()
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "sompo")
DB_USER = os.environ.get("DB_USER", "postgres")
DB_PASS = os.environ.get("DB_PASSWORD", "")
DB_SSL = os.environ.get("DB_SSL", "1") == "1"

_conexao = None          # reaproveitada entre invocações quentes


class DBIndisponivel(Exception):
    pass


def conectar():
    global _conexao
    if not DB_HOST:
        raise DBIndisponivel("DB_HOST não configurado")
    if _conexao is not None:
        try:
            _conexao.run if hasattr(_conexao, "run") else None
            cur = _conexao.cursor(); cur.execute("SELECT 1"); cur.close()
            return _conexao
        except Exception:
            _conexao = None
    import pg8000.dbapi
    ctx = None
    if DB_SSL:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE     # RDS usa CA própria; para o desafio, ok
    _conexao = pg8000.dbapi.connect(
        host=DB_HOST, port=DB_PORT, database=DB_NAME,
        user=DB_USER, password=DB_PASS, ssl_context=ctx, timeout=8)
    return _conexao


def executar(cx, sql, params=()):
    cur = cx.cursor()
    cur.execute(sql, params)
    return cur


def buscar(sql, params=()):
    """SELECT -> lista de dicionários."""
    cx = conectar()
    cur = cx.cursor()
    cur.execute(sql, params)
    colunas = [d[0] for d in cur.description]
    linhas = [dict(zip(colunas, r)) for r in cur.fetchall()]
    cur.close()
    return linhas


def um(sql, params=()):
    r = buscar(sql, params)
    return r[0] if r else None
