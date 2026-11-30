# COMECE AQUI — passo a passo, sem enrolação

Este arquivo é o manual de instruções. Faça na ordem, sem pular.
Cada passo tem **o que fazer** e **como saber que deu certo**.

Onde tem `>` significa: digite isso no terminal e aperte Enter.

---

# ANTES DE TUDO — instalar 4 programas (uma vez só)

Se você já tem, pule.

| Programa | Onde baixar | Como conferir |
|---|---|---|
| **Python 3.11 ou mais novo** | python.org/downloads — no instalador do Windows, **marque "Add Python to PATH"** | `> python --version` |
| **Visual Studio Code** | code.visualstudio.com | é o programa que você já usa pro ESP32 |
| **AWS CLI** | aws.amazon.com/cli | `> aws --version` |
| **SAM CLI** | Windows: `> winget install Amazon.SAM-CLI` · Mac: `> brew install aws-sam-cli` | `> sam --version` |
| **Git para Windows** (só no Windows) | git-scm.com — traz o Git Bash junto, que é o que roda os scripts de deploy do Passo 5 | `> bash --version` |

> **O que é AWS CLI e SAM CLI?**
> A AWS CLI é o programa que deixa seu computador conversar com a Amazon.
> A SAM CLI é o programa que sobe tudo pra Amazon de uma vez, em vez de você
> criar cada coisa clicando na tela.

Se algum comando de conferência der "não é reconhecido como comando", feche o
terminal, abra de novo e teste outra vez. Se continuar, o programa não instalou.

---

# PASSO 0 — Abrir o projeto

1. Descompacte o arquivo **`sompo_fluxo_completo.zip`** numa pasta fácil de
   achar. Sugestão: `Documentos\sompo`.
2. Abra o **VSCode**.
3. Menu **Arquivo → Abrir Pasta** e escolha a pasta **`sompo_e2e`**
   (a que tem dentro dela `README.md`, `cloud`, `gateway`, `ml`...).
4. No VSCode, abra o terminal: menu **Terminal → Novo Terminal**
   (ou `Ctrl + '`).

**Deu certo se:** no terminal, o caminho que aparece termina em `sompo_e2e`.

### ⚠ Windows: tire a pasta do OneDrive

Se o caminho tiver `OneDrive` no meio (tipo
`C:\Users\voce\OneDrive\Área de Trabalho\SOMPO`), **mova a pasta para fora**.
Sugestão: `C:\sompo`.

Motivo: a pasta `.venv` que você vai criar no Passo 1 tem milhares de
arquivinhos. O OneDrive tenta sincronizar todos, deixa tudo lento e às vezes
trava um arquivo bem no meio de um `pip install`, com erro de "acesso negado"
que parece ser outra coisa.

Se já criou a `.venv` dentro do OneDrive: mova a pasta, **apague a `.venv`**
e refaça o Passo 1 no lugar novo.

---

# PASSO 1 — Preparar o Python (5 minutos)

No terminal do VSCode, um comando por vez:

```
> python -m venv .venv
```

Windows:
```
> .venv\Scripts\activate
```
Mac ou Linux:
```
> source .venv/bin/activate
```

**Deu certo se:** apareceu `(.venv)` no começo da linha do terminal.

### ⚠ Windows: deu erro de "execução de scripts foi desabilitada"?

Se aparecer isto:

```
.venv\Scripts\Activate.ps1 não pode ser carregado porque a execução de
scripts foi desabilitada neste sistema.
```

É o PowerShell bloqueando scripts por padrão — não tem nada a ver com o
projeto. Rode **no mesmo terminal**:

```
> Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

Ele pergunta se você confirma: digite **S** e Enter. Depois rode o
`.venv\Scripts\activate` de novo.

Isso vale só para o seu usuário, não precisa de administrador, e é permanente
— você não repete mais.

**Não quer mexer nisso?** Use o Prompt de Comando em vez do PowerShell: no
VS Code, clique na setinha **⌄** ao lado do **+** do terminal → **Command
Prompt**. Aí o comando de ativar é `.venv\Scripts\activate.bat`.

> **O que é isso?** Uma "caixinha" só para as bibliotecas deste projeto, para
> não bagunçar o Python do resto do computador. Toda vez que abrir o VSCode
> de novo, rode o comando `activate` outra vez antes de continuar.

Agora instale as bibliotecas:

```
> pip install -r gateway/requirements.txt -r dash_fazenda_sompo/requirements.txt
> pip install scikit-learn pandas joblib
```

**Deu certo se:** terminou sem linha vermelha escrito `ERROR`.

---

# PASSO 2 — Gerar o modelo de machine learning

```
> python ml/reproduzir_modelo_colab.py
```

**Deu certo se:** no fim apareceu isto:

```
regressao_logistica: 0.797 (+/- 0.007)
  modelo escolhido: regressao_logistica
  ROC AUC  : 0.783

Conferência export portátil x scikit-learn (10 amostras):
  maior diferença absoluta: 1.110e-16
  export é matematicamente idêntico ao pipeline do notebook.
```

> **O que aconteceu?** Ele refez o treino do seu notebook do Colab aqui no seu
> computador (deu os mesmos números, olha o `0.797` e o `0.783`) e salvou o
> modelo em dois arquivos dentro da pasta `ml`. Um deles, o
> `modelo_export.json`, é o que vai rodar na nuvem.

Agora rode o teste geral:

```
> python tests/test_fluxo.py
```

**Deu certo se:** a última linha for `TODOS OS TESTES PASSARAM`.

---

# PASSO 3 — Rodar o projeto inteiro no seu computador

Aqui você vê tudo funcionando **sem AWS e sem o ESP32**. Faça este passo antes
de mexer na Amazon — se der problema depois, você já sabe que não é o código.

## Um comando só

```
> python iniciar_local.py
```

Ele sobe as quatro peças na ordem certa, já configuradas: a nuvem local, o
gateway, o "ESP32 de mentira" e o dashboard. Espere uns 20 segundos.

**Deu certo se** aparecer, no fim:

```
[ok] dashboard conectado à nuvem (http://localhost:9000)

====================================================================
  ABRA NO NAVEGADOR:   http://localhost:5000
  login:               admin@sompo.com.br / Sompo@2026
  painel do gateway:   http://localhost:8080/painel
  parar tudo:          Ctrl+C aqui nesta janela
====================================================================
```

Se em vez do `[ok]` aparecer `[erro] o dashboard subiu em modo OFFLINE`, algo
não subiu — role a tela para cima e procure a primeira linha vermelha.

**Para parar tudo:** `Ctrl+C` **uma vez** nesta janela. Ele encerra os quatro.

### Abra http://localhost:5000

**Deu certo se você vir as 4 coisas abaixo:**

1. No canto de cima à direita, o selo está **verde** escrito
   *"tempo real (ESP32) · dynamodb"*. Se estiver cinza escrito
   *"dados de demonstração"*, espere 10 segundos e atualize a página.
2. Os números dos cards mudam sozinhos de vez em quando.
3. Clicando em **Previsão de Sinistros** no menu da esquerda, aparece um card
   por trator com uma porcentagem grande.
4. Clicando em **Relatórios**, o número de "leituras em 24h" cresce a cada vez
   que você clica em **Atualizar**, e o botão **Exportar CSV** baixa um arquivo.

### Outras formas de usar o mesmo comando

| Quando | Comando |
|---|---|
| O ESP32 de verdade está ligado | `python iniciar_local.py --sem-simulador` |
| Já subiu a AWS e quer usar ela | `python iniciar_local.py --nuvem SEU_APIURL --chave SUA_CHAVE` |
| Quer mais tratores no simulador | `python iniciar_local.py --devices 5` |

---

## Se preferir abrir 4 terminais na mão

Não é obrigatório — o comando acima faz o mesmo. Mas se quiser ver cada peça
separada, é assim. **Em cada terminal novo**, rode o `activate` do Passo 1
primeiro.

> ### ⚠ A parte que erra todo mundo
> Cada sistema tem uma forma diferente de definir uma variável de ambiente, e
> usar a errada faz o comando **não dar erro nenhum** — ele só ignora, e aí o
> dashboard sobe achando que está sozinho no mundo e mostra "dados de
> demonstração" para sempre.
>
> | Onde você está | Forma certa |
> |---|---|
> | **PowerShell** (o padrão do VS Code no Windows) | `$env:NOME="valor"` |
> | **Prompt de Comando** (cmd) | `set NOME=valor` |
> | **Mac / Linux / Git Bash** | `NOME=valor` na frente do comando |
>
> Como saber em qual você está: se o começo da linha tem `PS C:\...`, é
> PowerShell.

### Terminal 1 — a nuvem, fingindo rodar aqui
```
> python tests/nuvem_local.py
```

### Terminal 2 — o gateway
PowerShell:
```
> cd gateway
> $env:AWS_INGEST_URL="http://localhost:9000/ingest"
> python gateway.py
```
Mac, Linux ou Git Bash:
```
> cd gateway
> AWS_INGEST_URL=http://localhost:9000/ingest python gateway.py
```

**Confira:** a segunda linha que ele imprime tem que ser
`[gateway] AWS: http://localhost:9000/ingest`. Se disser
`AWS: NÃO CONFIGURADA`, a variável não pegou.

### Terminal 3 — o "ESP32 de mentira"
```
> cd gateway
> python simulador_esp32.py --url http://localhost:8080/ingest --devices 3
```

### Terminal 4 — o dashboard
PowerShell:
```
> cd dash_fazenda_sompo
> $env:API_BASE="http://localhost:9000"
> $env:SERVICE_EMAIL="admin@sompo.com.br"
> $env:SERVICE_PASSWORD="Sompo@2026"
> python app.py
```
Mac, Linux ou Git Bash:
```
> cd dash_fazenda_sompo
> API_BASE=http://localhost:9000 SERVICE_EMAIL=admin@sompo.com.br SERVICE_PASSWORD=Sompo@2026 python app.py
```

**Confira:** ele tem que imprimir `[flask] modo: NUVEM (http://localhost:9000)`.
Se imprimir `modo: OFFLINE`, a variável não pegou.

---

# PASSO 4 — Ligar o laboratório da AWS

Você faz isso **toda vez** que for mexer na AWS, porque o laboratório expira
depois de ~4 horas.

## 4.1 — Instale a AWS CLI (uma vez só)

Se `aws --version` já responde, pule.

PowerShell:
```
> winget install --id Amazon.AWSCLI -e
```
Mac:
```
> brew install awscli
```

**Depois de instalar, FECHE o terminal e abra outro.** O terminal só enxerga
programas novos depois de reiniciar — se você não fizer isso, vai continuar
dando `'aws' não é reconhecido` mesmo com a AWS CLI instalada.

**Deu certo se:** `> aws --version` responde algo como `aws-cli/2.x.x`.

## 4.2 — Pegue as credenciais do laboratório

1. Entre no **AWS Academy** e abra o **Learner Lab**.
2. Clique em **Start Lab**. Espere a bolinha ficar **verde** (~1 minuto).
3. Clique em **AWS Details**, no topo. Ao lado de *AWS CLI*, clique em **Show**.
4. Vai aparecer um bloco começando com `[default]` e com **três** linhas
   embaixo. **Copie tudo**, do `[default]` até o fim da última linha.

## 4.3 — Salve as credenciais

Na pasta `sompo_e2e`:

```
> python configurar_aws.py
```

Ele pede para você colar o bloco. Cole (Ctrl+V), aperte **Enter**, e depois
aperte **Enter de novo** numa linha vazia. Ele salva no lugar certo, com o
nome certo, define a região `us-east-1` e testa sozinho.

**Deu certo se** aparecer:

```
==============================================================
 TUDO CERTO. Você está conectada como:
   arn:aws:sts::123456789012:assumed-role/voclabs/user...
==============================================================
```

> **Por que um script para isso?** O arquivo precisa se chamar exatamente
> `credentials`, **sem extensão**. No Windows o Explorer esconde a extensão e
> o Bloco de Notas salva `credentials.txt` sem avisar — aí a AWS diz que você
> não tem credencial nenhuma e não explica o motivo. O script escreve o
> arquivo certo e apaga o `.txt` errado, se existir.

### Se preferir fazer na mão

O arquivo vai em `C:\Users\SEU_USUARIO\.aws\credentials` (Windows) ou
`~/.aws/credentials` (Mac/Linux). Para criar sem extensão no Windows, use o
PowerShell — não o Bloco de Notas:

```
> mkdir "$env:USERPROFILE\.aws" -Force
> notepad "$env:USERPROFILE\.aws\credentials"
```

O Bloco de Notas vai perguntar se quer criar o arquivo: diga que sim, cole o
bloco, salve e feche. Chamado assim, ele **não** acrescenta `.txt`.

Já criou o `credentials.txt` por engano? Apague e refaça:
```
> Remove-Item "$env:USERPROFILE\.aws\credentials.txt" -ErrorAction SilentlyContinue
```

---

# PASSO 5 — Subir tudo para a AWS

Um comando, na pasta `sompo_e2e`:

```
> python deploy_aws.py
```

Demora uns 5 minutos e passa muito texto na tela. É normal.

**Não precisa inventar senha nenhuma.** Na primeira vez ele gera as três
sozinho e guarda em `cloud/segredos.json`, para os deploys seguintes
reaproveitarem as mesmas.

> **Quais três senhas?**
> - a que assina o "crachá" de quem faz login (`JWT_SECRET`);
> - a que deixa você criar usuários (`ADMIN_KEY`);
> - a que o ESP32 usa para provar que é ele mandando os dados.

**Deu certo se** no fim aparecer:

```
====================================================================
 PRONTO
====================================================================
  ApiUrl         https://ab12cd34.execute-api.us-east-1.amazonaws.com
  UrlIngest      https://ab12cd34.execute-api.us-east-1.../ingest
  UrlLogin       https://ab12cd34.execute-api.us-east-1.../auth/login
--------------------------------------------------------------------
  login          admin@sompo.com.br / Sompo@2026
  chave do ESP32 xK3n...
--------------------------------------------------------------------
  tudo isso ficou salvo em  cloud/ENDERECOS.txt

  Já preenchi para você:
    web/config.js               (endereço da API)
    dash_fazenda_sompo/.env     (API + login de serviço)
    gateway/.env                (para onde o gateway reenvia)
```

### Se aparecer "rollback"

Quer dizer que um recurso falhou e a AWS desfez tudo. O script mostra qual foi.
Antes de tentar de novo, apague a pilha pela metade:

```
> aws cloudformation delete-stack --stack-name sompo-tropa-elite
```

---

# PASSO 6 — Conferir os endereços

O script já preencheu os três arquivos que precisavam do endereço da API — você
**não** precisa copiar nada à mão. Só confira que o arquivo existe:

```
> type cloud\ENDERECOS.txt
```

(no Mac ou Linux: `cat cloud/ENDERECOS.txt`)

Ele tem os endereços, o login e a chave do ESP32. **Guarde esse arquivo** — é o
que você vai consultar no Passo 9, quando for configurar o firmware.

Perdeu? Rode o `python deploy_aws.py` de novo: ele reaproveita as senhas de
`cloud/segredos.json` e reescreve tudo.

### Já dá para testar contra a AWS de verdade

```
> python iniciar_local.py --nuvem SEU_APIURL --chave SUA_CHAVE
```

Os dois valores estão no `ENDERECOS.txt`. Cole o `ApiUrl` **inteiro**, com o
`https://` incluído e uma vez só — fica assim:

```
> python iniciar_local.py --nuvem https://ab12cd34.execute-api.us-east-1.amazonaws.com --chave xK3n...
```

Agora o simulador manda para a Amazon e o dashboard lê de lá — mesma tela,
dados de verdade na nuvem.

---

# PASSO 7 — Criar os usuários do grupo

O deploy já criou um: **admin@sompo.com.br** com senha **Sompo@2026**. Para
criar um por integrante:

```
> python criar_usuario.py
```

Ele pergunta e-mail, nome, perfil e senha, cria o usuário e **testa o login**
em seguida. O endereço da API e a chave de administrador ele descobre sozinho,
lendo o que o Passo 5 salvou.

**Deu certo se** aparecer:

```
[OK] Usuário criado: duda@sompo.com.br (ADMIN)
[OK] Login testado e funcionando.
```

Se preferir sem perguntas:

```
> python criar_usuario.py --email duda@sompo.com.br --nome "Maria Eduarda" --perfil ADMIN
```

Perfis disponíveis: `ADMIN`, `ANALISTA`, `OPERADOR`, `CLIENTE`. O perfil vai
dentro do token, então o sistema distingue quem é quem.

Para conferir depois se um login funciona:

```
> python criar_usuario.py --testar duda@sompo.com.br
```

> **Por que não usar `curl`?** No PowerShell, `curl` é apelido do
> `Invoke-WebRequest`, que não entende `-H` nem `-d` — o mesmo comando que
> funciona no Mac dá erro no Windows. Se quiser mesmo usar curl, chame
> `curl.exe`, que é o curl de verdade.

---

# PASSO 8 — Colocar o dashboard na internet

Um comando:

```
> python publicar_site.py
```

Ele gera a pasta `web/`, confere se o endereço da API está preenchido (o
Passo 5 já fez isso), cria o bucket, libera a leitura pública, liga o modo
site, sobe os arquivos e abre no navegador.

**Deu certo se** aparecer:

```
====================================================================
 SITE NO AR
====================================================================

   http://sompo-tropa-elite-site-123456789.s3-website-us-east-1.amazonaws.com
```

Entre com o login que está no `cloud/ENDERECOS.txt`. **Não tem nada rodando no
seu computador** — o site está na Amazon.

> **Apareceu "o S3 público não foi liberado"?**
> Acontece bastante no laboratório da faculdade e **não é problema**. O script
> não quebra: ele abre para você o arquivo `web/login.html` direto no
> navegador. O login e o dashboard funcionam exatamente igual, com a API na
> nuvem, e continua sem Python rodando. A única diferença é o endereço na
> barra — na prática ninguém nota.
>
> Se quiser um endereço de verdade mesmo assim: arraste a pasta `web/` inteira
> para o Netlify Drop (app.netlify.com/drop). É só HTML, CSS e JS.

---

# PASSO 9 — Ligar o ESP32 de verdade

> Deu erro de `undefined reference to setup()`, ou o Upload gravou um código
> diferente do que você estava editando? Está tudo explicado em
> **`docs/SUBIR_O_FIRMWARE.md`**, com o caminho curto e um plano B.

O firmware desta versão é o **3.1**, com o acelerômetro MPU6050 de verdade no
lugar do potenciômetro.

1. Feche o VS Code. Abra em **Arquivo → Abrir Pasta** a pasta **`firmware`** —
   e só ela, sem nenhuma outra pasta na mesma janela. O arquivo que você vai
   editar é o **`src/esp32_sompo.ino`**.
2. Confira o bloco de modo, por volta da linha 117. Tem que estar assim, com
   **um só** sem as duas barras:
   ```cpp
   //#define MODO_SERIAL
   #define MODO_GATEWAY
   //#define MODO_AWS
   ```
   No pacote já vem desse jeito.
3. Logo abaixo, as quatro linhas de configuração:
   ```cpp
   const char* WIFI_SSID  = "SUA_REDE_2GHZ";
   const char* WIFI_SENHA = "...";
   const char* GATEWAY_URL = "http://SEU_IP_LOCAL:8080/ingest";
   const char* CHAVE_INGESTAO = "...";
   ```
   - **WIFI_SSID / WIFI_SENHA** — o hotspot do celular. O ESP32 **só enxerga
     2,4 GHz**: no Android, Configurações → Ponto de acesso → Banda 2,4 GHz.
     No iPhone, deixe ligado *Maximizar Compatibilidade*.
   - **GATEWAY_URL** — o IPv4 do notebook no hotspot, que o `ipconfig` mostra.
     É o endereço do notebook, nunca o do celular (o `SEU_IP_LOCAL` é o celular).
   - **CHAVE_INGESTAO** — a mesma chave que está no `gateway/.env` e em
     `cloud/ENDERECOS.txt`. Ela não é credencial da AWS: é só a senha da rota
     `/ingest`, para ninguém de fora injetar leitura falsa.
4. Plugue a placa e clique no **Upload** (a seta do rodapé azul).
5. Ligue o gateway: clique duas vezes no `LIGAR_DEMO.bat` da raiz.

**Deu certo se:** no Monitor Serial aparecer, a cada 5 segundos:
```
[http] 200 {"ok":true,"id":"ESP32-TE-01#...","alertas":[]}
```
e a leitura aparecer no painel do gateway, em `http://SEU-IP:8080/painel`.

**Os dois testes bonitos**, agora que o acelerômetro é real:

- **Inclinação:** levante um lado da protoboard devagar. Passando de 25° o
  estado vira `Risco de tombamento`, o **LED vermelho acende e o buzzer toca**.
- **Obstáculo:** passe a mão na frente do sensor infravermelho. O estado vira
  `Obstáculo próximo`.

Esses dois são **regra determinística**, decidida na placa em milissegundos,
sem depender de rede. E, desde o **modelo v2**, as duas também são variáveis do
modelo: inclinar a bancada leva a tela de Previsão de Sinistros de ~17% para
73% em 25° e 94% em 40°, e a mão na frente do IR leva a ~51%. O procedimento
para reproduzir esses cenários está em `docs/SIMULAR_RISCO_ALTO.md` e a
justificativa técnica da mudança em `docs/MODELO_V2_SINISTRO.md`.

---

# PASSO 10 (opcional) — O banco de dados RDS

Só faça se quiser mostrar o banco relacional. **Sem isso o projeto funciona
inteiro** — ele guarda tudo no DynamoDB, que já subiu no Passo 5.

```
> python criar_rds.py --senha "SuaSenhaForte123!"
```

Demora uns 10 minutos. Ele cria o banco, libera a porta, espera ficar pronto e
aplica o schema. Se o `psql` não estiver instalado, ele te dá os dois comandos
prontos para copiar — ou você abre os arquivos de `cloud/sql/` no DBeaver
(dbeaver.io), que é gráfico.

No fim ele mostra o comando para religar a pilha com o banco:

```
> python deploy_aws.py --com-rds SEU_ENDPOINT --senha-rds "SuaSenhaForte123!"
```

Isso também cria a Lambda de ETL, que a cada 5 minutos leva o que está no
DynamoDB para o Postgres.

> **Deu "AccessDenied"?** O laboratório não deixou criar banco. O script
> explica as duas saídas: subir um Postgres local com Docker e aplicar o mesmo
> `01_schema.sql`, ou ficar só com o DynamoDB. O dashboard funciona nos dois
> casos.

---

# PASSO 11 — Rodando a demonstração completa

Ordem sugerida, 5 minutos:

1. Abra o **site do S3** e faça **login**. Diga: *"não tem nada rodando no meu
   computador."*
2. O selo está **cinza**: ninguém mandou dado ainda.
3. **Ligue o ESP32.** Em 10 segundos o selo fica **verde** e os números se mexem.
4. **Gire o potenciômetro.** LED vermelho + buzzer. Diga: *"essa decisão veio
   da nuvem."*
5. Vá em **Previsão de Sinistros**: aquele trator está em **ALTO**, e a tabela
   mostra que quem pesou foi a **vibração**.
6. Vá em **Relatórios** → **Exportar CSV**. Abra o arquivo.
7. Feche explicando o desenho: o ESP manda pro gateway, o gateway manda pra
   AWS, a AWS calcula o risco com o modelo do Colab e devolve.

**Se a internet cair no meio:** rode o simulador no lugar do ESP
(`python simulador_esp32.py --url http://localhost:8080/ingest --cenario tombamento`)
e mostre o modo local. Tudo continua funcionando.

---

# DEPOIS QUE ESTIVER NO AR — o dia a dia

## O que fica rodando sozinho e o que você liga

| Peça | Estado | Precisa de você? |
|---|---|---|
| DynamoDB, Lambda, API Gateway, site no S3 | **sempre no ar** | não — são serverless, ficam publicados |
| Simulador do ESP32 | só enquanto a janela do `iniciar_local.py` estiver aberta | sim |
| Gateway no notebook | idem | sim, e só se o ESP usar `MODO_GATEWAY` |
| ESP32 real com `MODO_AWS` | manda direto para a Amazon | não precisa de Python nenhum |
| RDS | ligado 24/7 depois de criado | pare quando não usar |

## Ligar e desligar o fluxo de dados

**Ligar** (simulador mandando para a AWS):
```
> python iniciar_local.py --nuvem SEU_APIURL --chave SUA_CHAVE
```

**Desligar:** `Ctrl+C` **uma vez** nessa janela.

O dashboard volta a mostrar **"dados de demonstração"** sozinho **2 horas**
depois da última leitura — é a janela que a API usa para decidir se o dado
ainda é recente. Não dá para forçar antes disso sem mexer no código.

Deixar rodando não quebra nada: só consome crédito devagar, e o DynamoDB se
limpa sozinho depois de 30 dias (é o TTL configurado na tabela).

## Encerrar o Learner Lab

O botão **End Lab** encerra a sua *sessão de acesso*: o console e a AWS CLI
param de funcionar até você dar **Start Lab** de novo, e instâncias EC2 e RDS
são paradas.

**O site e a API continuam no ar.** Lambda, API Gateway, DynamoDB e S3 não são
"ligados" ou "desligados" — ficam publicados e respondendo. Você abre o
dashboard de qualquer lugar, inclusive do celular, com o lab encerrado.

> **Confirme isso antes de depender do site publicado:** encerre o lab, espere um
> minuto e abra o site no celular, **fora do wi-fi de casa**. Se abrir, está
> comprovado. Se não abrir, seu plano B é abrir o `web/login.html` local, que
> funciona igual.

## Voltar a mexer depois

Toda vez que reabrir o laboratório:

```
> python configurar_aws.py        (as credenciais expiram em ~4h)
```

E, se você tiver criado o RDS, ele foi parado junto com a sessão:

```
> aws rds start-db-instance --db-instance-identifier sompo-db
> aws rds wait db-instance-available --db-instance-identifier sompo-db
```

Nada mais precisa ser refeito. A pilha continua lá.

## Quanto isso custa

| O quê | Custo aproximado |
|---|---|
| Tudo parado (sem simulador, sem RDS) | **centavos por semana** |
| Simulador rodando 24h por dia | **~US$ 2 na semana** (3 tratores, ~86 mil leituras/dia) |
| RDS `db.t3.micro` ligado 24/7 | **~US$ 0,40 por dia** — o único item que gasta parado |

Com $50 de crédito, dá para deixar tudo de pé por semanas. O RDS é o único que
merece atenção: pare quando não estiver usando.

```
> aws rds stop-db-instance --db-instance-identifier sompo-db
```

(Ele religa sozinho depois de 7 dias — a AWS não deixa parar por mais tempo.)

Para ver o que já gastou: no Console, procure **Billing** → **Bills**. No
Learner Lab, o saldo aparece no topo da página do laboratório.

## Consultar o banco de dados

> **O banco é PostgreSQL, não MySQL.** O MySQL Workbench **não** conecta nele.
> Use o **DBeaver** (dbeaver.io, gratuito, fala com os dois) ou o **pgAdmin**.

Primeiro, o banco precisa existir — é o Passo 10, que é opcional:

```
> python criar_rds.py --senha "SuaSenhaForte123"
```

No fim ele mostra o endereço (o *endpoint*). No DBeaver:

1. **Database → New Database Connection → PostgreSQL**
2. **Host**: o endpoint · **Port**: `5432`
3. **Database**: `sompo` · **Username**: `postgres` · **Password**: a sua
4. **Test Connection** → **Finish**

As tabelas ficam no schema `sompo`, não no `public`. Consultas para começar:

```sql
-- resumo de cada fazenda, já calculado
SELECT * FROM sompo.vw_resumo_fazenda;

-- as últimas leituras que chegaram do ESP32
SELECT device_id, lida_em, temperatura_c, umidade_pct, vibracao_magnitude
FROM sompo.leitura_sensor ORDER BY lida_em DESC LIMIT 20;

-- o risco calculado pelo modelo, por equipamento
SELECT * FROM sompo.vw_risco_atual;

-- sinistros com a apólice e o equipamento
SELECT s.numero, s.tipo, s.status, e.codigo AS equipamento, a.numero AS apolice
FROM sompo.sinistro s
JOIN sompo.equipamento e ON e.equipamento_id = s.equipamento_id
JOIN sompo.apolice a     ON a.apolice_id     = s.apolice_id;

-- quantas leituras chegaram por dia
SELECT date_trunc('day', lida_em)::date AS dia, count(*)
FROM sompo.leitura_sensor GROUP BY dia ORDER BY dia DESC;
```

Se o DBeaver não conectar, quase sempre é o security group: a porta 5432
precisa estar liberada para o seu IP. O `criar_rds.py` já faz isso, mas **seu
IP muda** quando você troca de rede. Para liberar de novo:

```
> python criar_rds.py --senha "SuaSenhaForte123"
```
(ele reaproveita a instância existente e só reabre a porta)

## Antes de cada demonstração

### O que o site publicado precisa — e o que não precisa

O endereço do S3 serve a **página**. Os **números** vêm da API na AWS. São
coisas separadas, e isso muda o que você precisa ter ligado:

| Camada | Depende de quê | Com o Learner Lab encerrado |
|---|---|---|
| Página (HTML, CSS, JS) no S3 | de nada seu | **abre normalmente** |
| API Gateway | da conta AWS | responde, mas sem a Lambda atrás |
| Lambdas (dados, login, modelo) | do Learner Lab **ligado** | **não respondem** — HTTP 500 |
| Gateway local | do seu notebook | irrelevante para a página abrir |

Com o laboratório encerrado, abrir a API no navegador devolve
`{"message":"Internal Server Error"}`. Esse texto, com "message" em inglês, é
do **API Gateway**, não do nosso código: quer dizer que a função atrás da rota
não conseguiu executar. Se fosse erro nosso, a resposta viria com `"erro"` em
português.

**Conclusão prática: o Learner Lab precisa estar ligado.**

### A rede de segurança

Se a API cair mesmo assim — lab encerrado, crédito esgotado, wi-fi instável — o site **não mostra mais tela de erro**. Ele cai sozinho para dados de
demonstração congelados e acende uma tarja vermelha no topo:

> MODO DEMONSTRAÇÃO — a API não respondeu, então os números abaixo são dados
> de exemplo, não leituras do ESP32.

Todas as telas continuam navegáveis e preenchidas. O simulador da aba Previsão
continua funcionando, porque os coeficientes do modelo estão embutidos na
página e a conta roda no próprio navegador — é o mesmo modelo, com o mesmo
resultado. O que **não** funciona nesse modo é gravar cadastro: salvar fazenda
ou equipamento devolve um aviso em vez de fingir que gravou.

Na tela de login, se a API não responder, aparece um link
**"Entrar em modo demonstração"**. Ele é explícito e opcional, nunca
automático — e depois dele a tarja fica visível em todas as telas.

Isso é rede de segurança, não plano A. Com a tarja vermelha na tela você
**tem que avisar quem está assistindo** que aqueles números são de exemplo. A honestidade é
o que torna aceitável ter o plano B.

### Checklist, na ordem

**No dia anterior:**

1. **Ligue o Learner Lab.**
2. `python configurar_aws.py` — credenciais do dia.
3. `python deploy_aws.py` — sobe as Lambdas. **Obrigatório nesta entrega**: o
   modelo v2, com inclinação e obstáculo, ainda não está na nuvem. Sem este
   passo, inclinar a placa não move o score no site publicado.
4. `python build_web.py && python publicar_site.py` — sobe o site.
5. Abra no navegador, sem estar na sua rede:
   `https://SEU-ID.execute-api.us-east-1.amazonaws.com/api/dashboard?fazenda_id=1`
   Veio JSON? A API está no ar. Veio `Internal Server Error`? Volte ao passo 1.
6. Entre no site e confira que **não** aparece a tarja vermelha. Se aparecer,
   a página está em modo demonstração e algo acima falhou.

**Cinco minutos antes:**

7. Learner Lab **ligado** — confira de novo, ele encerra sozinho depois de
   algumas horas.
8. **Faça login de novo**, mesmo com a tela já aberta. A sessão dura 24 h;
   entrar na hora garante que não vence no meio.
9. Sem tarja vermelha no topo.
10. O selo do dashboard está **verde**.
11. A aba **Previsão de Sinistros** mostra os cards.
12. **Incline a placa até uns 40°** e confira que o score sobe. É o teste que
    prova, de uma vez, que o ESP32, o gateway, a ingestão e o modelo v2 estão
    todos no ar.
13. O **Exportar CSV** baixa.
14. As abas **Fazendas** e **Tratores** abrem e listam.

Se for usar o ESP32 real, ligue-o **uns 2 minutos antes** e deixe-o parado na
mesa: a calibração do zero do acelerômetro acontece no boot e precisa da
bancada imóvel.

**Precisa rodar Python na hora da demonstração?**

| O que você quer mostrar | Precisa de Python? |
|---|---|
| O dashboard com os dados que já estão na nuvem | **não** — só abrir o site |
| Dados entrando ao vivo, com o ESP32 real em `MODO_AWS` | **não** |
| Dados entrando ao vivo, com o ESP32 usando o gateway | sim, o gateway |
| Dados entrando ao vivo, sem hardware | sim, o simulador |

Em nenhum caso o site publicado depende do VS Code aberto. O que ele depende
é do **Learner Lab ligado**.

### Se quiser regerar os dados de demonstração

Eles são congelados a partir do próprio back-end, para terem exatamente o
formato que o front espera:

```
> python dash_fazenda_sompo\app.py          (num terminal)
> python gerar_dados_demo.py                 (noutro)
> python build_web.py
> python publicar_site.py
```

---

# Perfis de acesso e a demonstração sem passo prévio

## Três perfis, três logins, três cores

A tela de login tem três botões antes do e-mail: **Seguradora**, **Segurado** e
**Operador**. Clicar num deles muda a cor da tela inteira e já preenche o
e-mail daquele perfil — basta digitar a senha.

Cada perfil tem **usuário e senha próprios**. Isso é de propósito: entrar com
o mesmo login e só trocar um botão enfraquece a separação entre os perfis.

| Perfil | Cor | E-mail | Senha | Telas |
|---|---|---|---|---|
| Seguradora | azul | `seguradora@sompo.com.br` | `Sompo@2026` | 10 |
| Segurado | terracota | `segurado@fazenda.com.br` | `Segurado@2026` | 8 |
| Operador | verde | `operador@fazenda.com.br` | `Operador@2026` | 6 |

Para criar os três de uma vez, depois de publicar:

```
python criar_usuarios_perfis.py
```

Se algum já existir, ele avisa e segue — não sobrescreve senha.

### O que cada um vê

| Tela | Seguradora | Segurado | Operador |
|---|---|---|---|
| Dashboard | sim | sim | sim |
| Monitoramento | sim | sim | sim |
| Clima | sim | sim | sim |
| Alertas | sim | sim | sim |
| Previsão de Sinistros | sim | sim | sim |
| Relatórios | sim | sim | sim |
| Sinistros | sim | sim | **não** |
| Tratores | sim | sim | **não** |
| Fazendas | sim | **não** | **não** |
| Configurações | sim | **não** | **não** |

A lógica é a de uma seguradora de verdade. O **operador** está na máquina:
recebe alerta, vê o risco do equipamento que está dirigindo e o relatório do
dia. O **segurado** é o dono da fazenda: além disso, acompanha a frota e os
sinistros da propriedade dele. A **seguradora** vê tudo, e é a única que
altera cadastro.

Dentro do dashboard, um selo no canto inferior esquerdo mostra a visão atual
na cor do perfil, com um botão **trocar** que volta para o login. A barra
lateral também muda o nome e as iniciais da pessoa.


## Isso não é só esconder menu

Esse é o ponto que vale explicar se perguntarem, porque esconder item de menu
qualquer um fura pelo inspetor do navegador.

O perfil é decidido **no servidor**, no momento do login, e viaja assinado
dentro do token. A API confere esse perfil em toda requisição e **recusa com
403** quando alguém sem permissão tenta gravar cadastro. Se você reexibir o
menu pelo inspetor e abrir a tela de Fazendas como operador, a tela até abre —
e o salvar devolve *"Seu perfil pode consultar o cadastro, mas não alterá-lo"*.

Há ainda uma regra de hierarquia: no login você só consegue entrar com um
perfil **igual ou menor** que o do seu cadastro. A seguradora pode ver o
sistema pelos olhos do operador; o operador não consegue o contrário, nem
mandando outro JSON na mão. Quem decide é a Lambda, não o navegador.

---

# A demonstração sem passo prévio

## Resposta curta às três perguntas

**O dashboard está publicado?** Está. O endereço é o que aparece no fim do
`cloud/ENDERECOS.txt`, aquele `sompo-tropa-elite-site-...s3-website...`. Ele
abre de qualquer lugar, inclusive do celular, sem nada rodando no seu notebook.

**Preciso das credenciais da AWS para rodar?** Não. As credenciais só servem
para **publicar** — `configurar_aws.py`, `deploy_aws.py` e `publicar_site.py`.
O que já está no ar (site, API, Lambdas, DynamoDB) continua funcionando sozinho.
Se você não for mexer no código, não precisa de credencial nenhuma.

**E o gateway?** Também não usa credencial da AWS. Ele fala com a nuvem usando
a chave de API que já está no `gateway\.env` — a mesma chave do ESP32.

## O clique único

Na raiz do projeto há o **`LIGAR_DEMO.bat`**. Clique duas vezes e ele:

1. acha o Python sozinho;
2. descobre o IP do notebook e **avisa se ele mudou** desde a última vez — que
   é o motivo número um de a demonstração falhar, porque o ESP32 fica tentando
   o IP antigo;
3. sobe o gateway em outra janela;
4. espera o gateway responder de verdade antes de seguir;
5. abre duas abas: o painel do gateway e a tela de login do dashboard publicado.

Depois disso é só ligar a placa. Nenhum comando digitado, nenhum VS Code.

### Se o clique duplo não fizer nada

Acontece, e quase sempre pelo mesmo motivo: o Windows marca como suspeito todo
arquivo que saiu de um `.zip` baixado, e um `.bat` nessa condição simplesmente
não roda — sem janela, sem aviso, sem erro. Três coisas, na ordem:

**1. Desbloqueie o zip e extraia de novo.** Clique com o botão direito no
arquivo `.zip` → **Propriedades** → marque **Desbloquear** embaixo → **OK**.
Só então extraia. Desbloquear o zip resolve de uma vez todos os arquivos de
dentro; desbloquear só o `.bat` depois de extraído também funciona.

**2. Veja o que ele escreveu.** Esta versão do `LIGAR_DEMO.bat` grava cada passo
num arquivo **`ligar_demo.log`**, na mesma pasta. Se o log existir, o `.bat`
rodou e parou em algum passo — a última linha diz qual. Se o log **não existir**,
o Windows nem deixou ele começar, e aí é o item 1 ou o item 3.

**3. Rode pelo terminal, onde o erro fica visível.** Abra a pasta do projeto no
Explorer, clique na barra de endereço, apague o que está lá, digite `cmd` e
Enter. Na janela preta:

```
> LIGAR_DEMO.bat
```

Assim a janela não fecha e a mensagem fica na tela.

### O plano B em Python

Na raiz há também o **`ligar_demo.py`**, que faz exatamente os mesmos cinco
passos. Serve para quando o Windows está teimando com o `.bat` — e o Python
você já tem instalado, porque o gateway é Python. Na mesma janela preta:

```
> py ligar_demo.py
```

Ele é um pouco melhor que o `.bat` em dois pontos: descobre o IP sem depender do
idioma do `ipconfig`, e se o gateway já estiver no ar ele aproveita em vez de
subir um segundo.

## Sem nem o clique

Se quiser que nem isso exista no dia, rode uma vez o
**`INICIAR_COM_O_WINDOWS.bat`**. Ele cria um atalho na pasta de inicialização,
e o gateway passa a subir junto com o notebook. Rodar o mesmo arquivo de novo
desfaz.

## Se o IP mudar na hora

É o risco que sobra. O `LIGAR_DEMO.bat` avisa na tela, mas a correção é manual:
abrir o firmware, trocar a linha `GATEWAY_URL` para o IP que ele mostrou e
regravar a placa. Leva um minuto.

Para eliminar esse risco de vez existe o caminho alternativo: trocar o firmware
para `MODO_AWS`, em que o ESP32 fala **direto com a API da AWS**, sem gateway e
sem IP nenhum envolvido. Nessa versão o `AWS_URL` já está corrigido (faltava o
`/ingest` no fim, o que fazia esse modo falhar silenciosamente). O custo de usar
esse modo é perder o painel do gateway e a fila offline — que são
dois bons argumentos do projeto. Por isso ele fica como plano B, não como
padrão.

## Vale confirmar antes

Encerre o Learner Lab, espere um minuto e abra o site do celular, **fora do
wi-fi de casa**. Se abrir, está provado que a demonstração não depende de
laboratório ligado nem de credencial.

---

# Cadastros, data e sessão — o que mudou

## A tela de Fazendas

No menu da esquerda existe agora **Fazendas — Cadastro de propriedades**. Ela é
funcional de verdade: o que você cadastrar ali aparece **no filtro de fazendas
do cabeçalho**, em todas as telas.

- **Nome** é o único campo obrigatório.
- As fazendas **1 e 2** são as de demonstração. Dá para editar o nome e as
  áreas delas, mas não dá para removê-las: várias telas de demonstração
  dependem desses dois códigos.
- O botão **Editar** carrega a fazenda no formulário; **Cancelar edição** volta
  para o modo "nova fazenda".
- A área monitorada não pode ser maior que a área total — a tela avisa.

**Onde o cadastro fica guardado**, na mesma lógica de resiliência do resto do
projeto:

| Situação | Onde grava |
|---|---|
| RDS ligado | tabela `sompo.fazenda` do PostgreSQL |
| RDS desligado (Learner Lab comum) | DynamoDB, sem prazo de validade |
| Rodando só o Flask, sem nuvem | arquivo `dash_fazenda_sompo/fazendas_local.json` |

Ou seja: a tela funciona mesmo com o Learner Lab parado. Se um dia você ligar o
RDS, o cadastro passa a vir de lá automaticamente.

## Cadastro de equipamentos, na aba Tratores

A aba **Tratores** agora tem duas listas, e a diferença entre elas é o ponto:

| Lista | De onde vem | Para que serve |
|---|---|---|
| **Frota em operação** (em cima) | telemetria do ESP32 / dados de demonstração | mostra o que está mandando dado agora |
| **Equipamentos cadastrados** (embaixo) | o cadastro que você preenche | registro patrimonial, como a seguradora enxerga |

O cadastro guarda código, tipo, marca, modelo, ano, chassi, valor segurado,
horímetro e status. Só o **código** é obrigatório, e ele não pode repetir.

Três coisas que vale saber:

- O cadastro é **por fazenda**. Ele mostra os equipamentos da fazenda escolhida
  no filtro do cabeçalho, e trocar de fazenda recarrega a lista.
- Cadastrar um equipamento **não altera nada** no resto do projeto: não mexe nos
  KPIs, no mapa de monitoramento, no score de risco nem no relatório. Foi feito
  assim de propósito — é registro, não telemetria.
- Ao remover um equipamento, o sensor que estiver ligado a ele **continua
  existindo**; só deixa de ficar associado. Isso preserva a telemetria já
  gravada, que é o que a seguradora usaria para instruir um sinistro.

Onde grava, igual ao cadastro de fazendas: RDS quando existe, DynamoDB quando
não, e `dash_fazenda_sompo/equipamentos_local.json` quando você roda só o Flask.

## A data do cabeçalho

O campo de data abre no **dia de hoje**. Antes ele tinha uma data fixa escrita
no HTML, que é por que aparecia sempre a mesma.

A data também **se mantém** quando você troca de aba e volta para o Dashboard.
Antes o campo voltava em branco (aquele "dd/mm/aaaa"): ao voltar, a tela repõe o
HTML original do dashboard, e um valor colocado por JavaScript não fica salvo
nesse HTML. Agora a data escolhida é lembrada e reaplicada — e o filtro de
fazendas, que tinha o mesmo problema, também.

## Exportar CSV e o "token expirado"

O botão **Exportar CSV** não faz mais uma chamada nova à API: ele monta o
arquivo no próprio navegador, com o relatório que já está na tela.

Era isso que causava a mensagem de token expirado. A exportação antiga abria uma
aba nova apontando para `/relatorio.csv`, e uma aba nova **não consegue mandar o
cabeçalho de autorização** — então a API respondia 401 e o dashboard traduzia
como "token expirado", mesmo com o token perfeitamente válido.

## Quanto tempo a sessão dura

O login vale **24 horas** (antes eram 8). Quinze minutos antes de vencer,
aparece uma faixa no canto inferior direito com o botão **Renovar agora**.

Se mesmo assim ela vencer, a tela de login passa a dizer *"Sua sessão expirou.
Entre novamente para continuar."*, em vez de simplesmente voltar para o login
sem explicar nada.

Duas coisas diferentes que vencem, e não devem ser confundidas:

| O que vence | Quanto dura | Como renovar |
|---|---|---|
| Sua sessão no dashboard | 24 h | fazer login de novo |
| A sessão do AWS Academy | ~4 h | **Start Lab** no Learner Lab |

Se o Learner Lab estiver parado, o login falha por outro motivo (a API inteira
está fora do ar) — e aí a mensagem é de falha de conexão, não de sessão.

## Como aplicar esta atualização

Descompactar o pacote por cima **não** atualiza o que já está no ar. São dois
comandos, na ordem:

```
python deploy_aws.py
```

Esse republica as funções Lambda — é o que leva o cadastro de fazendas para a
nuvem. Antes dele, rode `python configurar_aws.py` se a sessão do Lab tiver
expirado.

```
python publicar_site.py
```

Esse reconstrói a pasta `web/` e manda para o S3 — é o que leva a tela de
Fazendas, a data de hoje e o CSV novo para o site.

Para testar antes, sem AWS nenhuma:

```
python iniciar_local.py
```

e abra `http://localhost:5000`.

---

# Se preferir clicar na tela da AWS em vez de usar comando

O Passo 5 faz tudo de uma vez. Mas se o professor pedir para você mostrar
criando na tela, é assim. Repita para cada uma das 5 funções.

### Criar uma função Lambda pela tela

1. No Console da AWS, na barra de busca do topo, digite **Lambda** e clique.
2. Confira no canto superior direito que está escrito **N. Virginia
   (us-east-1)**. Se não estiver, troque.
3. Botão laranja **Create function**.
4. Deixe marcado **Author from scratch**.
5. Em **Function name**, digite: `sompo-ingest`.
6. Em **Runtime**, escolha **Python 3.12**.
7. Clique em **Change default execution role** (logo abaixo) →
   marque **Use an existing role** → no campo que aparece, escolha **LabRole**.
   > Isso é obrigatório no laboratório da faculdade: ele não deixa criar
   > permissões novas, só usar essa que já existe.
8. Botão **Create function**.

### Colocar o código dentro dela

1. No seu terminal, entre na pasta da função e junte tudo num zip:
```
> cd cloud/lambda_ingest
> pip install -r requirements.txt -t .
> Compress-Archive -Path * -DestinationPath ..\lambda_ingest.zip -Force
```
(no Mac/Linux, o último comando é `zip -r ../lambda_ingest.zip .`)

2. Na tela da Lambda, aba **Code** → botão **Upload from** → **.zip file** →
   escolha o `lambda_ingest.zip` → **Save**.

### Configurar

1. Aba **Configuration** → **General configuration** → **Edit** →
   **Timeout**: 10 segundos → **Save**.
2. Aba **Configuration** → **Environment variables** → **Edit** →
   **Add environment variable**, uma por linha:

| Key | Value |
|---|---|
| `TABELA` | `sompo-tropa-elite-telemetria` |
| `INGEST_API_KEY` | a `CHAVE` que você inventou |
| `TTL_DIAS` | `30` |
| `ML_FUNCTION` | `sompo-tropa-elite-ml` |

3. **Save**.

### As outras funções

Mesma receita, mudando o nome, a pasta e as variáveis:

| Nome da função | Pasta | Variáveis de ambiente |
|---|---|---|
| `sompo-ingest` | `cloud/lambda_ingest` | `TABELA`, `INGEST_API_KEY`, `ML_FUNCTION`, `TTL_DIAS` |
| `sompo-ml` | `cloud/lambda_ml` | `MODELO_JSON` = `modelo_export.json` |
| `sompo-auth` | `cloud/lambda_auth` | `TABELA`, `JWT_SECRET`, `ADMIN_KEY` |
| `sompo-api` | `cloud/lambda_api` | `TABELA`, `ML_FUNCTION`, `JWT_SECRET`, `MODELO_JSON` |
| `sompo-etl` | `cloud/lambda_etl` | `TABELA`, `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `JANELA_MIN` |

### Criar a tabela do DynamoDB pela tela

1. Busque **DynamoDB** → **Create table**.
2. **Table name**: `sompo-tropa-elite-telemetria`
3. **Partition key**: `pk` — tipo **String**
4. **Sort key**: `sk` — tipo **String**
5. Em **Table settings**, escolha **Customize settings** →
   **Read/write capacity**: **On-demand**.
6. **Create table**. Espere ficar **Active**.
7. Abra a tabela → aba **Indexes** → **Create index**:
   - Partition key `gsi1pk` (String), Sort key `gsi1sk` (String)
   - **Index name**: `gsi1` → **Create index**
8. Aba **Additional settings** → **Time to Live (TTL)** → **Turn on** →
   atributo: `expira_em` → **Save**.

### Criar a API pela tela

1. Busque **API Gateway** → **Create API** → no bloco **HTTP API**, clique
   em **Build**.
2. **API name**: `sompo-api` → **Next**.
3. Em **Configure routes**, clique **Add route** três vezes:

| Method | Resource path | Integration |
|---|---|---|
| POST | `/ingest` | Lambda `sompo-ingest` |
| ANY | `/auth/{proxy+}` | Lambda `sompo-auth` |
| ANY | `/api/{proxy+}` | Lambda `sompo-api` |

4. **Next** → **Next** → **Create**.
5. Menu da esquerda → **CORS** → **Configure**:
   - **Access-Control-Allow-Origin**: `*`
   - **Access-Control-Allow-Headers**: `content-type,authorization,x-api-key,x-admin-key`
   - **Access-Control-Allow-Methods**: `GET,POST,OPTIONS`
   - **Save**
6. O endereço da sua API aparece em **Stages → $default → Invoke URL**.
   É esse o `ApiUrl`.

> **Importante:** a rota `/ingest` **não pode ter autorização**. Ela é a porta
> por onde o ESP32 entra, e ele se identifica com a chave `x-api-key`, não com
> login. Se você puser autorização nela, o ESP vai receber erro 403.

---

# Deu erro? Procure aqui

| O que apareceu na tela | O que é | O que fazer |
|---|---|---|
| `python não é reconhecido` | Python não instalou direito | Reinstale marcando *"Add Python to PATH"* |
| `a execução de scripts foi desabilitada neste sistema` | PowerShell bloqueia scripts por padrão | `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, responda **S**, e ative de novo |
| `bash não é reconhecido` | o Git para Windows não põe o `bash` no PATH — só o `git` | você não precisa mais dele: use `python deploy_aws.py`, `python publicar_site.py` e `python criar_rds.py`. Se ainda quiser o bash: `$env:Path += ";C:\Program Files\Git\bin"` |
| `cp: -r not specified; omitting directory` | script `.sh` antigo | use os scripts `.py`; os `.sh` são só para Mac e Linux |
| `aws não é reconhecido` | AWS CLI não instalada, ou o PATH do terminal não atualizou | `winget install --id Amazon.AWSCLI -e`, depois feche e abra o terminal. Os scripts `.py` procuram sozinhos nos lugares conhecidos |
| `sam não é reconhecido` (mesmo instalado) | o winget escreve o PATH no registro, e a janela aberta não vê | os scripts `.py` acham sozinhos. Se precisar na mão: `$env:Path += ";C:\Program Files\Amazon\AWSSAMCLI\bin"` |
| `InvalidSamDocumentException` | propriedade que não pode estar no bloco `Globals` do template (`Role` e `Policies` são as campeãs) | use o pacote atualizado; o `deploy_aws.py` detecta isso antes de rodar e diz qual é a linha |
| `Invalid value for '--parameter-overrides': DbHost= is not a valid format` | o SAM recusa parâmetro com valor vazio | pacote atualizado: o script agora só envia os parâmetros preenchidos |
| `venv` trava e você aperta Ctrl+C | a etapa que instala o pip dentro do ambiente demora 30–60s parecendo travada | `Remove-Item -Recurse -Force .venv`, depois `python -m venv .venv` e **espere**. Se travar de novo: `python -m venv .venv --without-pip` e `python -m ensurepip --upgrade` |
| `PythonPipBuilder:Validation - Binary validation failed for python` | o `sam build` exige um Python **exatamente** da versão do runtime (3.12) instalado na sua máquina | use o pacote atualizado: o deploy não usa mais `sam build`. Ele instala o `pg8000` (Python puro) dentro das pastas com o **seu** Python e manda direto |
| `Unable to locate credentials` | o arquivo virou `credentials.txt` | rode `python configurar_aws.py` |
| `pip` trava ou dá "acesso negado" no meio | OneDrive sincronizando a `.venv` | mova o projeto para fora do OneDrive, apague a `.venv` e refaça o Passo 1 |
| `(.venv)` sumiu do terminal | você abriu um terminal novo | rode `.venv\Scripts\activate` de novo |
| Tela de login diz **"Preencha API_BASE em config.js"** | a página não conseguiu carregar o `config.js` | use o pacote atualizado e rode `python publicar_site.py` de novo. Contorno na hora: abra o endereço **raiz** do site, sem `/login.html` no fim |
| `Invoke-WebRequest : Não é possível associar o parâmetro 'Headers'` | no PowerShell, `curl` é apelido do `Invoke-WebRequest` | use `python criar_usuario.py`, ou chame `curl.exe` em vez de `curl` |
| `HTTPSConnection(host='https', port=443)` | o endereço ficou `https://https://...` — você colou o ApiUrl num lugar que já tinha o prefixo | cole o `ApiUrl` inteiro, uma vez só. O `iniciar_local.py` agora conserta sozinho e avisa |
| `ModuleNotFoundError: No module named 'flask'` | os pacotes do Passo 1 não estão nesse ambiente — costuma acontecer depois de recriar o `.venv` | `pip install -r gateway/requirements.txt -r dash_fazenda_sompo/requirements.txt`. O `iniciar_local.py` agora detecta e oferece instalar |
| `InvalidClientTokenId` | credenciais do lab venceram | refaça o Passo 4 inteiro |
| `iam:CreateRole is not authorized` | usou o script errado | use `deploy-learnerlab.sh`, não `deploy.sh` |
| `Role LabRole not found` | o lab não está ligado | clique em **Start Lab** e espere ficar verde |
| Dashboard fica **cinza** e não muda nunca | o Flask subiu sem `API_BASE` | abra `http://localhost:5000/api/config`: se disser `"modo": "offline"`, é isso. Use `python iniciar_local.py`, ou a sintaxe `$env:` do PowerShell |
| Dashboard fica **cinza** mas já esteve verde | nenhum dado chegou nas últimas 2h | ligue o simulador ou o ESP32 |
| Tela de Relatórios não atualiza | o gateway não está reenviando | veja `http://localhost:8080/health`: se `enviadas` está em 0 e `pendentes_na_fila` só cresce, faltou o `AWS_INGEST_URL` |
| `403` quando o ESP manda dado | a rota `/ingest` está com autorização | tire a autorização dessa rota |
| `401` quando o ESP manda dado | a chave está diferente | a `CHAVE` do Passo 5 tem que ser igual ao `INGEST_API_KEY` do firmware |
| Login sempre dá erro | senha digitada errada, ou usuário não criado | refaça o Passo 7 |
| `undefined reference to setup()` / `loop()` no fim da compilação | o PlatformIO não compilou nenhum arquivo seu: o código estava fora da pasta `src/` | use o pacote atualizado, onde o firmware está em `firmware/src/esp32_sompo.ino`. Detalhes e o caminho curto para gravar: `docs/SUBIR_O_FIRMWARE.md` |
| O Upload grava um código diferente do que você está editando | o PlatformIO grava o **projeto ativo** (rodapé azul), não o arquivo aberto | feche o VS Code, abra **só** a pasta `firmware` em Arquivo → Abrir Pasta, e confira `env:esp32` no rodapé |
| Compilação estranha depois de extrair o zip num caminho novo | sobrou a pasta `.pio` gerada no caminho antigo | apague a pasta `.pio` e compile de novo (ela é descartável) |
| `LIGAR_DEMO.bat` não faz nada no clique duplo | o Windows bloqueia `.bat` vindo de zip baixado | botão direito no zip → Propriedades → **Desbloquear** → extrair de novo. Ou rode `py ligar_demo.py`. Veja também o `ligar_demo.log` |
| O ESP não acha o gateway | firewall do Windows | PowerShell como administrador: `New-NetFirewallRule -DisplayName "Gateway SOMPO" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow` |
| Erro de `CORS` no navegador | falta liberar CORS na API | Passo do CORS na criação da API |

---

# No fim do semestre

Para apagar tudo e não gastar crédito à toa:

```
> aws cloudformation delete-stack --stack-name sompo-tropa-elite
> aws rds delete-db-instance --db-instance-identifier sompo-db --skip-final-snapshot
```

O laboratório apaga sozinho quando o crédito acaba. Antes disso, **guarde**:
a tabela de endereços do Passo 6, um print do dashboard funcionando e uma gravação
do fluxo completo.

E lembre: o **Passo 3 continua funcionando para sempre**, sem AWS nenhuma.
