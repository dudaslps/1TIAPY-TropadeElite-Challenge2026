# Passo a passo da nuvem AWS — SOMPO / Tropa de Elite

> ## ⚠ A conta do grupo é a AWS Academy da FIAP
> **Siga `docs/LEARNER_LAB.md`**, que é o guia adaptado ao Lab (LabRole, login
> próprio no lugar do Cognito, script de deploy separado). Este arquivo
> descreve a versão com **conta AWS pessoal** — vale como referência do que
> cada peça faz e por quê, mas os comandos de deploy são outros.
>
> A **Fase 0** abaixo é igual nos dois casos e é por onde começar.

> Ordem recomendada: **Fase 0 → 1 → 2 → 3 → 4 → 5**.
> As Fases 0 e 1 rodam sem AWS nenhuma. Só entre na AWS quando a Fase 1 estiver
> funcionando, senão você vai depurar dois sistemas ao mesmo tempo.

Tempo total estimado: **2h30** (sendo ~10 min de espera do RDS).
Custo: fica dentro do Free Tier. Fora dele, ~US$ 18/mês (quase tudo RDS).

---

## Fase 0 — Rodar tudo na sua máquina (30 min, sem AWS)

O objetivo é validar o fluxo inteiro antes de gastar tempo com IAM e VPC.

```bash
# 0.1 dependências
cd sompo_e2e
python -m venv .venv
# Windows: .venv\Scripts\activate     |  Mac/Linux: source .venv/bin/activate
pip install -r gateway/requirements.txt -r dash_fazenda_sompo/requirements.txt
pip install scikit-learn joblib          # só para treinar o modelo

# 0.2 gerar o modelo (pula se já vai usar o do Colab)
python ml/treinar_modelo.py

# 0.3 conferir que tudo bate
python tests/test_fluxo.py
```

Agora **4 terminais**:

| Terminal | Comando | O que é |
|---|---|---|
| 1 | `python tests/nuvem_local.py` | as Lambdas reais rodando em `localhost:9000` |
| 2 | `cd gateway && AWS_INGEST_URL=http://localhost:9000/ingest python gateway.py` | o gateway em `localhost:8080` |
| 3 | `cd gateway && python simulador_esp32.py --url http://localhost:8080/ingest --devices 3` | o "ESP32" |
| 4 | `cd dash_fazenda_sompo && API_BASE=http://localhost:9000 python app.py` | o dashboard em `localhost:5000` |

No Windows, em vez de `VAR=valor comando`, use `set VAR=valor` antes:
```cmd
set AWS_INGEST_URL=http://localhost:9000/ingest
python gateway.py
```

**Como saber que funcionou:**

1. `http://localhost:8080/painel` → leituras chegando em tempo real.
2. `http://localhost:9000/_dump` → contagem no "DynamoDB" em memória.
3. `http://localhost:5000` → o selo no topo direito vira **verde: "tempo real (ESP32)"**.
4. Aba **Previsão de Sinistros** → um card por trator, com score do modelo.
5. Aba **Relatórios** → "leituras em 24h" acompanha o simulador; o CSV baixa.

Se qualquer um dos cinco falhar, resolva aqui. Na AWS o mesmo erro custa 10× mais tempo.

---

## Fase 1 — Preparar a conta AWS (15 min)

1. **Conta e região.** Use `us-east-1` (Norte da Virgínia): é a mais barata e
   todo tutorial usa ela. Fixe a região no canto superior direito do Console e
   **não mude** — recurso criado em outra região simplesmente "some".
2. **Usuário IAM para você** (não use a conta raiz):
   Console → IAM → Users → Create user → nome `sompo-dev`
   → Attach policies directly → `PowerUserAccess` + `IAMFullAccess`
   → depois: Security credentials → Create access key → *Command Line Interface*.
3. **AWS CLI:**
   ```bash
   aws configure
   # AWS Access Key ID / Secret / região us-east-1 / formato json
   aws sts get-caller-identity     # tem que responder com o seu ID
   ```
4. **SAM CLI:**
   - Windows: `winget install Amazon.SAM-CLI`
   - Mac: `brew install aws-sam-cli`
   - `sam --version`

> **AWS Academy / Learner Lab:** veja `docs/LEARNER_LAB.md` — lá você não cria
> usuário IAM nem roles, usa a `LabRole` e as credenciais temporárias do lab.

---

## Fase 2 — Subir a parte serverless (20 min)

### 2A. Caminho rápido (SAM, um comando)

```bash
cd cloud
CHAVE="uma-chave-bem-secreta-123" ./deploy.sh
# Windows PowerShell:
#   $env:CHAVE="uma-chave-bem-secreta-123"; bash deploy.sh
```

No fim ele imprime uma tabela. **Anote estes 4 valores:**

| Output | Onde vai ser usado |
|---|---|
| `UrlIngest` | `#define AWS_URL` do firmware e `AWS_INGEST_URL` do gateway |
| `ApiUrl` | `API_BASE` do Flask e `API_BASE` do `web/config.js` |
| `ClientId` | `COGNITO_CLIENT_ID` (nos dois lugares acima) |
| `SiteUrl` | endereço do dashboard hospedado |

### 2B. Caminho pelo Console (para entender o que o template cria)

O que o template cria, na ordem em que você faria à mão:

**1) DynamoDB** — Console → DynamoDB → Create table
- Table name: `sompo-tropa-elite-telemetria`
- Partition key: `pk` (String) · Sort key: `sk` (String)
- Settings: *Customize* → Capacity: **On-demand**
- Depois de criada: aba **Indexes** → Create index
  - Partition key `gsi1pk` (String), Sort key `gsi1sk` (String), nome `gsi1`
- Aba **Additional settings** → Time to Live → atributo `expira_em` → Enable

> **Por que a tabela é uma só.** É o *single-table design* do DynamoDB. Uma
> leitura vira `pk = DEV#ESP32-TE-01`, `sk = TS#000001757370000`; um alerta vira
> `pk = ALERTA#1`. Como o `sk` tem o timestamp com zeros à esquerda, a ordenação
> alfabética **é** a ordenação cronológica — "as últimas 20 leituras do trator 1"
> é uma query direta, sem varrer a tabela. O `gsi1` responde a outra pergunta:
> "tudo que aconteceu na fazenda 1 na última hora".

**2) Cognito** — Console → Cognito → Create user pool
- Sign-in options: **Email**
- Password policy: mínimo 8, exigir maiúscula e número
- Self-registration: **desabilitado** (é sistema interno; o admin cria os usuários)
- App client: **Public client**, nome `sompo-web`, **sem** client secret
- Em *Authentication flows*, marque **ALLOW_USER_PASSWORD_AUTH**
  ← sem isso a tela de login devolve `InvalidParameterException`
- Anote **User pool ID** e **Client ID**

Criar o primeiro usuário:
```bash
aws cognito-idp admin-create-user \
  --user-pool-id us-east-1_XXXXXXX \
  --username admin@sompo.com.br \
  --user-attributes Name=email,Value=admin@sompo.com.br Name=email_verified,Value=true \
  --temporary-password "Sompo@2026"
```
No primeiro login a tela pede uma senha nova — isso é o desafio
`NEW_PASSWORD_REQUIRED`, e o `login.html` já trata.

**3) Lambdas** — Console → Lambda → Create function (Python 3.12), uma por pasta:

| Função | Pasta | Handler | Variáveis de ambiente |
|---|---|---|---|
| `sompo-ingest` | `cloud/lambda_ingest` | `app.handler` | `TABELA`, `INGEST_API_KEY`, `ML_FUNCTION`, `TTL_DIAS=30` |
| `sompo-ml` | `cloud/lambda_ml` | `app.handler` | `MODELO_JSON=modelo_export.json` |
| `sompo-api` | `cloud/lambda_api` | `app.handler` | `TABELA`, `ML_FUNCTION`, `DB_*` |
| `sompo-etl` | `cloud/lambda_etl` | `app.handler` | `TABELA`, `DB_*`, `JANELA_MIN=10` |

Para subir o código de cada uma:
```bash
cd cloud/lambda_api
pip install -r requirements.txt -t .        # pg8000 é Python puro: zipa junto
zip -r ../lambda_api.zip .
aws lambda update-function-code --function-name sompo-api \
    --zip-file fileb://../lambda_api.zip
```
(para `lambda_ml`, copie antes `ml/modelo_export.json` e `ml/feature_contract.json` para dentro da pasta)

Permissões: em cada função → Configuration → Permissions → clique na role →
Add permissions → `AmazonDynamoDBFullAccess` (e, na `sompo-ingest` e `sompo-api`,
`AWSLambdaRole` para poder invocar a `sompo-ml`).

**4) API Gateway** — Console → API Gateway → **HTTP API** → Build
- Nome: `sompo-api`
- Rotas:
  | Método | Caminho | Integração | Autorização |
  |---|---|---|---|
  | POST | `/ingest` | Lambda `sompo-ingest` | **nenhuma** (o ESP usa `x-api-key`) |
  | ANY | `/api/{proxy+}` | Lambda `sompo-api` | **JWT** |
- Authorization → Create authorizer → JWT
  - Issuer: `https://cognito-idp.us-east-1.amazonaws.com/SEU_USER_POOL_ID`
  - Audience: o **Client ID** do app client
  - Identity source: `$request.header.Authorization`
- CORS → Configure → Origins `*`, Headers `content-type,authorization,x-api-key`,
  Methods `GET,POST,OPTIONS`

> **Por que `/ingest` não usa Cognito.** O ESP32 não faz login: ele não tem onde
> guardar refresh token com segurança e o handshake gastaria memória e bateria.
> Autenticação de *device* é por chave compartilhada (`x-api-key`), que é o
> padrão em IoT. Quem faz login com usuário e senha é a *pessoa*, no dashboard.

**5) EventBridge (o ETL)** — Console → EventBridge → Rules → Create rule
- Schedule → rate `5 minutes` → Target: Lambda `sompo-etl`

---

## Fase 3 — O banco RDS (30 min, sendo 10 de espera)

### Por que DOIS bancos

Você pediu os dois, e eles de fato resolvem problemas diferentes:

| | **DynamoDB** | **RDS PostgreSQL** |
|---|---|---|
| Papel | porta de entrada, dados quentes | verdade histórica da seguradora |
| Guarda | últimos 30 dias de telemetria (TTL) | tudo: apólices, sinistros, clientes, histórico |
| Escrita | milhares/seg, latência de ms | em lote, a cada 5 min (o ETL) |
| Consulta | "últimas leituras do trator 1" | `JOIN` entre apólice, sinistro, equipamento e leitura |
| Custo parado | R$ 0 | a instância roda 24/7 |
| Precisa de VPC | não | sim |

A Lambda de ingest grava **só no Dynamo**: assim ela responde ao ESP em ~50 ms,
não precisa entrar na VPC (o que adicionaria 1–2 s de cold start e um NAT
Gateway pago) e continua funcionando se o RDS estiver em manutenção. O ETL leva
os dados para o RDS depois, em lote, que é como o Postgres gosta de receber.

### Criar

```bash
cd cloud
SENHA='SuaSenhaForte123!' ./criar_rds.sh
```

Ou pelo Console → RDS → Create database:
- Standard create · **PostgreSQL 16** · Template **Free tier**
- DB instance identifier `sompo-db` · master user `postgres` · senha sua
- Instance: `db.t4g.micro` · Storage 20 GB gp3
- Connectivity: **Public access = Yes**, novo security group `sompo-db-sg`
- Additional configuration → **Initial database name: `sompo`** ← não esqueça
- Depois de criada: EC2 → Security Groups → `sompo-db-sg` → Inbound rules →
  porta **5432** liberada para o seu IP (e `0.0.0.0/0` para as Lambdas chegarem;
  em produção, colocaria a Lambda dentro da VPC).

### Aplicar o schema

```bash
psql "postgresql://postgres:SENHA@sompo-db.xxxx.us-east-1.rds.amazonaws.com:5432/sompo" \
     -f sql/01_schema.sql
psql "postgresql://...same.../sompo" -f sql/02_seed.sql
```
Sem `psql` instalado? Use o DBeaver, ou:
`docker run --rm -it -v "$PWD/sql:/sql" postgres:16 psql "postgresql://..." -f /sql/01_schema.sql`

> **O `02_seed.sql` é obrigatório**, não é enfeite: a tabela `dispositivo`
> precisa ter o `device_id` que está no `#define DEVICE_ID` do firmware, senão o
> ETL não sabe a qual trator a leitura pertence e descarta a linha.

### Religar a pilha com o banco

```bash
DB_HOST=sompo-db.xxxx.us-east-1.rds.amazonaws.com \
DB_PASSWORD='SuaSenhaForte123!' \
CHAVE="uma-chave-bem-secreta-123" ./deploy.sh
```

Agora `GET /api/dashboard` passa a responder `"fonte": "rds"`, e o relatório traz
sinistros e apólices de verdade.

**Conferir se o ETL rodou:**
```sql
SELECT count(*), max(lida_em) FROM sompo.leitura_sensor;
SELECT * FROM sompo.vw_resumo_fazenda;
SELECT * FROM sompo.vw_risco_atual;
```

---

## Fase 4 — O modelo de ML na nuvem (10 min)

### O modelo: v1 do notebook, v2 em produção

Em produção roda a **v2** (`ml/treinar_modelo_v2_sinistro.py`), treinada sobre
o alvo `sinistro` = falha mecânica OU tombamento OU colisão, com 6 features.
Ela importa o bloco de falha mecânica da v1 sem alterar uma linha. O porquê e
a ablação que mede o ganho estão em `docs/MODELO_V2_SINISTRO.md`:

```
4 features (v1):  ROC AUC  CV 0.632 · holdout 0.646 · recall 0.527
6 features (v2):  ROC AUC  CV 0.777 · holdout 0.805 · recall 0.704
```

`ml/reproduzir_modelo_colab.py` continua no repositório e reproduz a **Parte 3
(seções 23–25)** do `modelo_risco_sinistro_esp32_sprint.ipynb`: o classificador
de falha mecânica restrito às 4 variáveis que o firmware media então. Rodando
aqui, ele reproduz os mesmos números do notebook:

```
regressao_logistica: ROC AUC 0.797 (+/- 0.007)   <- vencedor
random_forest:       ROC AUC 0.772 (+/- 0.009)
melhor C: 0.1
holdout: accuracy 0.708 · recall 0.716 · ROC AUC 0.783
```

Como o modelo final é `SimpleImputer(median) → StandardScaler →
LogisticRegression`, o script exporta medianas, médias, desvios, coeficientes e
intercepto para `modelo_export.json` e **prova** que o export bate com o
scikit-learn (diferença máxima ~1e-16). A Lambda avalia essa mesma matemática
em Python puro: **sem layer, sem Docker, zip de 20 KB, cold start de ~200 ms**.

```bash
pip install scikit-learn pandas joblib
python ml/reproduzir_modelo_colab.py
```

Saída esperada no fim:

```
Conferência export portátil x scikit-learn (10 amostras):
  maior diferença absoluta: 1.110e-16
  export é matematicamente idêntico ao pipeline do notebook.
```

O `deploy.sh` (e o `deploy-learnerlab.sh`) copiam o `modelo_export.json` para
dentro da `lambda_ml` e da `lambda_api` automaticamente.

### As 6 features e as derivações

```
temperatura_c        DHT22, direto
umidade_pct          DHT22, direto
indice_poeira        = clip(120 - 1.3 * umidade_pct, 0, 100)
vibracao_magnitude   pico do MPU6050 numa janela de 200 ms  (m/s²)
                     (bancada antiga: 9.80665 + potenciometro * 10.0)
inclinacao_graus     = acos(|az| / magnitude) no MPU6050    (graus)
obstaculo_detectado  modulo IR, 0/1
```

A segunda derivação é a ponte entre o hardware que você tem e o modelo que
você treinou: o notebook aprendeu com **magnitude de acelerômetro** (9,80665 =
repouso, impactos de 3 a 10 m/s²), e o potenciômetro 10K cobre exatamente essa
faixa. Quando o MPU6050 chegar, o firmware manda `vibracao_magnitude` direto e
`features.derivar()` já dá prioridade a ele — nada mais no sistema muda.

As derivações vivem em `cloud/lambda_ingest/features.py`, copiado para a API, o
ETL e o Flask. Um arquivo só, quatro pontas, zero chance de divergirem.

### Caminhos alternativos (se precisar)

| Caminho | Quando | Como |
|---|---|---|
| **joblib + layer** | se um dia o vencedor virar Random Forest, ou se o trabalho exigir o `.joblib` original | `cloud/build_layer_sklearn.sh` (requer Docker), depois `MODELO_JOBLIB=modelo_risco_sinistro.joblib` |
| **SageMaker Serverless** | modelo grande demais para os 250 MB da Lambda | `SAGEMAKER_ENDPOINT=nome` |

O `lambda_ml/app.py` já trata os três casos; muda só a variável de ambiente.

> **O modelo é chamado duas vezes, de propósito.** A `sompo-ingest` chama a
> cada leitura e guarda o score junto do dado (histórico do risco, e o ESP
> recebe a resposta a tempo de acender o LED). A `sompo-api` chama sob demanda
> quando você mexe no simulador da tela. Se a `sompo-ml` cair, a `sompo-api`
> avalia o **mesmo** modelo dentro dela — o número não muda, só quem calculou.

> **A outra previsão do notebook.** A Parte 1 (risco ambiental, SISSER + IBGE +
> Open-Meteo) não entra nesta API, e essa separação é a que o próprio notebook
> defende: aquele rótulo é perda de produção agrícola por clima, não falha da
> máquina. Se quiser expor as duas, crie uma `sompo-ml-ambiental` com o mesmo
> molde e um segundo `modelo_export.json` — o `lambda_ml` é genérico, ele lê a
> ordem das features do próprio JSON.

## Fase 5 — Front-end hospedado, sem Python (20 min)

```bash
python build_web.py            # gera a pasta web/ a partir do Flask
```

Edite `web/config.js` com os Outputs do deploy:
```js
window.SOMPO = {
    API_BASE: "https://xxxxxxxx.execute-api.us-east-1.amazonaws.com",
    PREFIXO: "/api",
    MODO: "nuvem",
    MODO_AUTH: "cognito",          // "proprio" no Learner Lab
    PAGINA_LOGIN: "login.html",
    COGNITO_REGION: "us-east-1",
    COGNITO_CLIENT_ID: "xxxxxxxxxxxxxxxxxxxxxxxxxx",
    INTERVALO_ATUALIZACAO: 10000
};
```

A mesma tela de login atende os dois modos. Em `"proprio"` ela chama
`POST {API_BASE}/auth/login` (a Lambda `sompo-auth`); em `"cognito"` ela chama
o `InitiateAuth` do Cognito. O resto — token no `localStorage`, header
`Authorization`, redirect no 401 — é idêntico.

Publique:
```bash
aws s3 sync web/ s3://sompo-tropa-elite-site-SEUACCOUNTID/ --delete
```

Abra a `SiteUrl` do output → cai no `login.html` → entra com o usuário do
Cognito → dashboard. **Nenhum Python rodando.**

### Como o login funciona sem backend

1. `login.html` faz `fetch` direto em `https://cognito-idp.us-east-1.amazonaws.com/`
   com `X-Amz-Target: ...InitiateAuth` e `AuthFlow: USER_PASSWORD_AUTH`.
   O Cognito responde CORS, então o navegador pode chamar sozinho.
2. Se o usuário foi criado pelo admin, a resposta é o desafio
   `NEW_PASSWORD_REQUIRED`; a tela mostra o campo de nova senha e chama
   `RespondToAuthChallenge`.
3. O `IdToken` (um JWT) vai para o `localStorage`.
4. Toda chamada à API manda `Authorization: <IdToken>`. O **JWT authorizer** do
   API Gateway valida a assinatura contra o Cognito **antes** de acionar a
   Lambda — token inválido nem chega no seu código.
5. Se a API devolver 401, o `config.js` limpa o token e volta para o login.

### HTTPS (opcional, 15 min)

O site S3 é HTTP puro. Para HTTPS: CloudFront → Create distribution → Origin =
o endpoint *website* do bucket → Viewer protocol policy = *Redirect HTTP to HTTPS*
→ Default root object `login.html`. Use o domínio `d123.cloudfront.net`.

---

## Fase 6 — Ligar o ESP32 de verdade

Ver `docs/ACOPLAR_ESP32.md`. Resumo: trocar 3 `#define` no firmware e nada mais
no resto do sistema — é exatamente esse o ponto do contrato de dados.

---

## Verificação final (a lista que você roda antes de apresentar)

```bash
# 1. o ESP/simulador consegue falar com a nuvem?
curl -X POST "$URL_INGEST" -H "x-api-key: $CHAVE" -H "content-type: application/json" \
  -d '{"device_id":"ESP32-TE-01","fazenda_id":1,"trator_id":1,
       "leituras":{"temperatura_c":41,"umidade_pct":20,"vibracao":0.9}}'
# esperado: {"ok":true,...,"alertas":[...],"risco":{"score":9x,...}}

# 2. o dado chegou no Dynamo?
aws dynamodb query --table-name sompo-tropa-elite-telemetria \
  --key-condition-expression "pk = :p" \
  --expression-attribute-values '{":p":{"S":"DEV#ESP32-TE-01"}}' \
  --limit 1 --scan-index-forward false

# 3. o ETL levou para o RDS?
psql "$PG" -c "SELECT device_id, lida_em, temperatura_c FROM sompo.leitura_sensor
               ORDER BY lida_em DESC LIMIT 5;"

# 4. a API protegida exige login?
curl -i "$API/api/dashboard?fazenda_id=1"              # 401 esperado
curl -i "$API/api/dashboard?fazenda_id=1" -H "Authorization: $TOKEN"   # 200

# 5. o modelo responde?
curl -X POST "$API/api/predict" -H "Authorization: $TOKEN" \
  -H "content-type: application/json" \
  -d '{"features":{"temperatura_c":41,"umidade_pct":22,"vibracao":0.85,
       "inclinacao_graus":38,"luminosidade_norm":0.2,"horas_operacao":12,"chuva_mm":25}}'
```

Pegar um token para testar no terminal:
```bash
aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH \
  --client-id SEU_CLIENT_ID \
  --auth-parameters USERNAME=admin@sompo.com.br,PASSWORD=SuaSenha \
  --query 'AuthenticationResult.IdToken' --output text
```

---

## Quando der errado

| Sintoma | Causa quase sempre | Solução |
|---|---|---|
| `403 Forbidden` no `/ingest` | rota criada com authorizer | tire o JWT da rota `/ingest` |
| `401` no `/ingest` | `x-api-key` diferente | a chave do firmware/gateway tem que ser igual à variável `INGEST_API_KEY` |
| `InvalidParameterException` no login | fluxo não habilitado | App client → marque `ALLOW_USER_PASSWORD_AUTH` |
| Dashboard abre mas fica em "demonstração" | nenhuma leitura nas últimas 2h | rode o simulador; confira o `fazenda_id` |
| CORS error no console do navegador | CORS não configurado na HTTP API | Origins `*`, Headers `content-type,authorization` |
| Lambda `Task timed out` ao usar RDS | security group fechado | libere 5432; confirme `Public access = Yes` |
| `No module named pg8000` | esqueceu o `pip install -t .` | `sam build` faz isso sozinho; no Console, zipe as dependências junto |
| ETL não grava nada | `device_id` sem cadastro | rode `02_seed.sql`; o `INSERT ... SELECT FROM dispositivo` filtra desconhecidos |
| Custo subindo | RDS ligado 24/7 | `aws rds stop-db-instance --db-instance-identifier sompo-db` (para por 7 dias) |

## Desligar tudo no fim do semestre

```bash
aws cloudformation delete-stack --stack-name sompo-tropa-elite --region us-east-1
aws rds delete-db-instance --db-instance-identifier sompo-db --skip-final-snapshot
aws s3 rb s3://sompo-tropa-elite-site-SEUACCOUNTID --force
```
