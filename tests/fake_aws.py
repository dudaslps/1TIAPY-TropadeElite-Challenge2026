"""
Mini-AWS em memória — permite rodar as Lambdas REAIS (o mesmo código que vai
para a nuvem) na sua máquina, sem conta AWS, sem boto3 instalado.

Implementa só o que as Lambdas usam:
  boto3.resource("dynamodb").Table(nome).put_item / get_item / update_item / query
  boto3.dynamodb.conditions.Key(...).eq / begins_with / gte  e o operador &
  boto3.client("lambda").invoke

Isso é instalado em sys.modules ANTES de importar os handlers, então o código
das Lambdas não sabe que está num simulador. É a mesma lógica que roda na AWS.
"""
import json
import sys
import types


# --------------------------------------------------------------- condições
class _Cond:
    def __init__(self, campo, op, valor):
        self.campo, self.op, self.valor = campo, op, valor

    def avaliar(self, item):
        v = item.get(self.campo)
        if v is None:
            return False
        if self.op == "eq":
            return v == self.valor
        if self.op == "begins_with":
            return str(v).startswith(self.valor)
        if self.op == "gte":
            return str(v) >= str(self.valor)
        if self.op == "lte":
            return str(v) <= str(self.valor)
        return False

    def __and__(self, outra):
        return _E(self, outra)


class _E:
    def __init__(self, *partes):
        self.partes = partes

    def avaliar(self, item):
        return all(p.avaliar(item) for p in self.partes)

    def __and__(self, outra):
        return _E(*self.partes, outra)


class Key:
    def __init__(self, campo):
        self.campo = campo

    def eq(self, v):          return _Cond(self.campo, "eq", v)
    def begins_with(self, v): return _Cond(self.campo, "begins_with", v)
    def gte(self, v):         return _Cond(self.campo, "gte", v)
    def lte(self, v):         return _Cond(self.campo, "lte", v)


# --------------------------------------------------------------- DynamoDB
class _Tabela:
    def __init__(self, nome):
        self.nome = nome
        self.itens = []

    def put_item(self, Item=None, **_):
        chave = (Item.get("pk"), Item.get("sk"))
        self.itens = [i for i in self.itens if (i.get("pk"), i.get("sk")) != chave]
        self.itens.append(dict(Item))
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def query(self, KeyConditionExpression=None, IndexName=None,
              ScanIndexForward=True, Limit=1000, **_):
        cond = KeyConditionExpression
        achados = [i for i in self.itens if cond is None or cond.avaliar(i)]
        chave = "gsi1sk" if IndexName else "sk"
        achados.sort(key=lambda i: str(i.get(chave, "")), reverse=not ScanIndexForward)
        return {"Items": achados[:Limit], "Count": len(achados[:Limit])}

    def get_item(self, Key=None, **_):
        for i in self.itens:
            if all(i.get(k) == v for k, v in (Key or {}).items()):
                return {"Item": dict(i)}
        return {}

    def update_item(self, Key=None, UpdateExpression="",
                    ExpressionAttributeValues=None, **_):
        """Suporta só o SET simples que as Lambdas usam: 'SET campo = :x'."""
        alvo = None
        for i in self.itens:
            if all(i.get(k) == v for k, v in (Key or {}).items()):
                alvo = i
                break
        if alvo is None:
            alvo = dict(Key or {})
            self.itens.append(alvo)
        corpo = UpdateExpression.strip()
        if corpo.upper().startswith("SET"):
            for atrib in corpo[3:].split(","):
                campo, _, marcador = atrib.partition("=")
                alvo[campo.strip()] = (ExpressionAttributeValues or {}).get(marcador.strip())
        return {"Attributes": dict(alvo)}

    def delete_item(self, Key=None, **_):
        antes = len(self.itens)
        self.itens = [i for i in self.itens
                      if not all(i.get(k) == v for k, v in (Key or {}).items())]
        return {"ResponseMetadata": {"HTTPStatusCode": 200},
                "Attributes": {} if len(self.itens) == antes else {"removido": True}}

    def scan(self, **_):
        return {"Items": list(self.itens)}


class _RecursoDynamo:
    _tabelas = {}

    def Table(self, nome):
        return _RecursoDynamo._tabelas.setdefault(nome, _Tabela(nome))


# --------------------------------------------------------------- Lambda
class _ClienteLambda:
    """Chama a função de ML no MESMO processo (import direto)."""
    def invoke(self, FunctionName=None, InvocationType=None, Payload=None):
        import importlib
        ml = importlib.import_module("app_ml")
        evento = json.loads(Payload) if isinstance(Payload, (str, bytes)) else Payload
        resposta = ml.handler(evento, None)
        return {"Payload": _Corpo(json.dumps(resposta))}


class _Corpo:
    def __init__(self, texto):
        self.texto = texto

    def read(self):
        return self.texto.encode()


class _ClienteS3:
    def download_file(self, *a, **k):
        raise RuntimeError("S3 não disponível no modo local")


# --------------------------------------------------------------- instalação
def instalar():
    boto3 = types.ModuleType("boto3")

    def resource(servico, **_):
        if servico == "dynamodb":
            return _RecursoDynamo()
        raise ValueError(servico)

    def client(servico, **_):
        if servico == "lambda":
            return _ClienteLambda()
        if servico == "s3":
            return _ClienteS3()
        raise ValueError(servico)

    boto3.resource = resource
    boto3.client = client

    conditions = types.ModuleType("boto3.dynamodb.conditions")
    conditions.Key = Key
    conditions.Attr = Key
    dynamodb = types.ModuleType("boto3.dynamodb")
    dynamodb.conditions = conditions
    boto3.dynamodb = dynamodb

    sys.modules["boto3"] = boto3
    sys.modules["boto3.dynamodb"] = dynamodb
    sys.modules["boto3.dynamodb.conditions"] = conditions
    return boto3
