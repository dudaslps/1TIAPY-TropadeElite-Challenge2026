# AWS Academy / Learner Lab — o caminho principal deste projeto

Como a conta é a Academy da FIAP, **este é o guia a seguir**. O
`PASSO_A_PASSO_AWS.md` descreve a versão com conta pessoal (Cognito, IAM
próprio) — use-o só como referência do que cada peça faz.

O Lab impõe três limitações. Nenhuma impede o projeto; todas já estão
resolvidas no código.

| Limitação do Lab | Como o projeto resolve |
|---|---|
| Não deixa criar IAM role | `template-learnerlab.yaml` usa a `LabRole` em todas as Lambdas e não tem nenhum bloco `Policies` |
| Cognito normalmente bloqueado | Lambda `sompo-auth`: usuários no próprio DynamoDB, senha com PBKDF2, token JWT HS256. A `sompo-api` valida o token dentro dela mesma |
| Sessão expira (~4h) e credenciais mudam | Reexportar as credenciais a cada sessão (passo 1). Nada mais precisa ser refeito |

---

## 1. Toda vez que abrir o Lab

1. **Start Lab** e espere o ponto ficar verde.
2. **AWS Details → AWS CLI → Show.** Copie o bloco inteiro para
   `~/.aws/credentials` (Windows: `C:\Users\SEU_USUARIO\.aws\credentials`).
   Ele traz `aws_session_token` — **sem ele nada funciona**, e o erro que
   aparece é um genérico "InvalidClientTokenId" que não ajuda em nada.
3. Confirme:
   ```bash
   aws sts get-caller-identity
   # Arn tem que terminar em .../voclabs/user...
   ```
4. Se você criou o RDS numa sessão anterior, ele foi **parado** junto com o
   lab. Ligue de novo:
   ```bash
   aws rds start-db-instance --db-instance-identifier sompo-db
   aws rds wait db-instance-available --db-instance-identifier sompo-db
   ```

Região: **us-east-1**. O Lab costuma restringir a isso mesmo, e recurso criado
em outra região some da sua vista.

---

## 2. Subir a nuvem (um comando)

```bash
cd cloud
JWT_SECRET='troque-por-uma-frase-longa-de-no-minimo-24-caracteres' \
ADMIN_KEY='chave-de-admin-123' \
CHAVE='chave-do-esp32-123' \
./deploy-learnerlab.sh
```

O script confere a sessão, confere se a `LabRole` existe, copia o modelo do
notebook para dentro das Lambdas, faz `sam build`, `sam deploy`, imprime os
Outputs e **cria o primeiro usuário** (`admin@sompo.com.br` / `Sompo@2026`).

Anote os três valores que ele imprime:

| Output | Vai para |
|---|---|
| `UrlIngest` | `#define AWS_URL` do firmware e `AWS_INGEST_URL` do gateway |
| `ApiUrl` | `API_BASE` do Flask e do `web/config.js` |
| `UrlLogin` | é só `ApiUrl` + `/auth/login`, usado pela tela de login |

### O que subiu

```
API Gateway (HTTP API, sem authorizer)
  POST /ingest        -> λ ingest    autenticação: x-api-key (device)
  ANY  /auth/{proxy+} -> λ auth      pública: é a porta de entrada
  ANY  /api/{proxy+}  -> λ api       valida o JWT dentro da própria Lambda
                          λ ml       chamada pelas duas anteriores
                          λ etl      a cada 5 min, só se DbHost estiver setado
DynamoDB  sompo-tropa-elite-telemetria  (telemetria, alertas e usuários)
```

**Por que a validação do token fica dentro da `sompo-api`** em vez de um Lambda
authorizer: são menos peças para dar errado no Lab, o comportamento é idêntico
do ponto de vista do front, e o dia em que você migrar para o Cognito basta
apagar a variável `JWT_SECRET` da função — o código já detecta e passa a
confiar no authorizer do API Gateway.

---

## 3. Usuários

```bash
API=$(aws cloudformation describe-stacks --stack-name sompo-tropa-elite \
      --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)

# criar (precisa da x-admin-key)
curl -X POST "$API/auth/criar" \
  -H "content-type: application/json" -H "x-admin-key: chave-de-admin-123" \
  -d '{"email":"duda@sompo.com.br","senha":"Sompo@2026","nome":"Maria Eduarda","perfil":"ADMIN"}'

# entrar
curl -X POST "$API/auth/login" -H "content-type: application/json" \
  -d '{"email":"duda@sompo.com.br","senha":"Sompo@2026"}'
```

Crie um usuário por integrante do grupo — fica bom na apresentação e o token
carrega o perfil (`ADMIN`, `ANALISTA`, `OPERADOR`, `CLIENTE`).

A senha é guardada como **PBKDF2-HMAC-SHA256, 200.000 iterações, salt de 16
bytes por usuário** — nunca em texto puro. O login responde a mesma mensagem
para e-mail inexistente e senha errada, de propósito: não entrega para quem
está tentando adivinhar se aquele e-mail existe.

---

## 4. Publicar o front

```bash
python build_web.py
# edite web/config.js: API_BASE = o ApiUrl,  MODO_AUTH = "proprio"
cd cloud && ./criar_site_s3.sh
```

Se o Lab bloquear política de bucket público, o script **não quebra nada** —
ele te diz e oferece o plano B: abrir `web/login.html` direto no navegador.
A API tem CORS liberado, então o login e o dashboard funcionam a partir do
arquivo local, e continua **sem Python nenhum rodando**. Para a banca é
indistinguível; a única diferença é a barra de endereço.

---

## 5. RDS no Lab

O Lab costuma permitir `db.t3.micro`. Tente:

```bash
cd cloud && SENHA='SuaSenhaForte123!' CLASSE=db.t3.micro ./criar_rds.sh
```

Se der `AccessDenied`, você tem duas saídas — as duas defensáveis na
apresentação:

- **Postgres local.** `docker run -e POSTGRES_PASSWORD=sompo -p 5432:5432 -d postgres:16`,
  aplique `sql/01_schema.sql` e `sql/02_seed.sql`, e aponte o Flask para ele.
  O modelo relacional continua existindo e sendo demonstrável.
- **Só DynamoDB.** A API cai para ele sozinha e o dashboard funciona 100% —
  você perde só os `JOIN` de apólice e sinistro no relatório.

Com o RDS de pé, redeploye ligando o banco (isso também cria a Lambda de ETL,
que só existe quando `DbHost` está preenchido):

```bash
DB_HOST=sompo-db.xxxx.us-east-1.rds.amazonaws.com DB_PASSWORD='SuaSenhaForte123!' \
JWT_SECRET='...' ADMIN_KEY='...' CHAVE='...' ./deploy-learnerlab.sh
```

---

## 6. Erros que só acontecem no Lab

| Sintoma | Causa | Solução |
|---|---|---|
| `InvalidClientTokenId` / `ExpiredToken` | sessão do lab expirou | Start Lab de novo e recopie as credenciais (com o `aws_session_token`) |
| `User is not authorized to perform: iam:CreateRole` | usou o `template.yaml` errado | use `deploy-learnerlab.sh`, que aponta para `template-learnerlab.yaml` |
| `Role LabRole not found` | conta errada, ou lab não iniciado | `aws iam get-role --role-name LabRole` |
| `AccessDenied` no `put-bucket-policy` | bloqueio de bucket público | plano B do `criar_site_s3.sh` |
| RDS "stopped" ao voltar | o lab para as instâncias | `aws rds start-db-instance --db-instance-identifier sompo-db` |
| Deploy funcionava e parou | crédito do lab acabou | veja o saldo no topo do lab |

---

## 7. Antes de fechar o semestre

O Learner Lab **apaga tudo** quando o crédito termina. Guarde:

- os Outputs do CloudFormation, num arquivo de texto dentro do projeto;
- um `pg_dump` do RDS, se usou;
- o vídeo/prints do fluxo rodando ponta a ponta.

E deixe anotado no README que a região era `us-east-1` — voltar e procurar em
outra região é o erro mais comum na retomada.

O projeto inteiro roda sem AWS pela Fase 0 (`python tests/nuvem_local.py`),
então mesmo depois que o lab morrer você continua conseguindo demonstrar tudo.
