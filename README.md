# SOMPO Challenge — Tropa de Elite
### Fluxo completo: ESP32 → Gateway → AWS → Dashboard

**FIAP — Tecnologia em Inteligência Artificial · Turma 1TIAPY · 2026**

| Integrante | RM |
|---|---|
| Arthur Costa Donaire | 571283 |
| Felipe Pereira de Jesus | 573263 |
| Giovanna Pereira de Oliveira | 570989 |
| Gustavo Paiva Silva | 572249 |
| Maria Eduarda Soares Lopes e Souza | 572612 |

> **Credenciais:** o firmware e os guias trazem `SUA_REDE_2GHZ`, `SUA_SENHA_DO_WIFI`,
> `SUA_CHAVE_DE_INGESTAO` e `SEU_IP_LOCAL` como espaços reservados — preencha com os
> seus valores antes de gravar a placa. Os arquivos `.env`, `cloud/segredos.json` e
> `cloud/ENDERECOS.txt` não são versionados.

Projeto ponta a ponta de monitoramento de máquinas agrícolas seguradas, com
telemetria IoT, previsão de sinistro por machine learning e dashboard com login.

**Ele roda hoje, mesmo sem o ESP32 físico funcionando** — há um simulador de
device e uma "nuvem local" que executa as Lambdas reais na sua máquina.

**Conta AWS: Academy da FIAP (Learner Lab).** O guia a seguir é
`docs/LEARNER_LAB.md`; o deploy é `cloud/deploy-learnerlab.sh`.

**Modelo de ML:** é o do notebook do grupo
(`modelo_risco_sinistro_esp32_sprint.ipynb`, Parte 3, seções 23–25), exportado
**exato** — a Lambda calcula o mesmo número que o Colab, até a 16ª casa
decimal, sem scikit-learn e sem layer.

---

## Começar em 5 minutos (sem AWS, sem hardware)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r gateway/requirements.txt -r dash_fazenda_sompo/requirements.txt
pip install scikit-learn pandas joblib
python ml/reproduzir_modelo_colab.py   # regenera o modelo da Sprint 3 (grava modelo_export_v1.json)
python tests/test_fluxo.py             # 35 checagens, tem que passar tudo
```

Depois, **um comando só**:

```bash
python iniciar_local.py
```

Ele sobe as quatro peças já configuradas — a nuvem local (as Lambdas de
verdade), o gateway, o simulador do ESP32 e o dashboard — e confere no fim se
o dashboard realmente enxergou a nuvem. `Ctrl+C` uma vez encerra tudo.

| Variação | Comando |
|---|---|
| ESP32 real ligado | `python iniciar_local.py --sem-simulador` |
| Usando a AWS | `python iniciar_local.py --nuvem SEU_APIURL --chave SUA_CHAVE` |

<details><summary>Prefere abrir os 4 terminais na mão?</summary>

```bash
# 1 — a nuvem, rodando localmente (as Lambdas de verdade)
python tests/nuvem_local.py

# 2 — o gateway     (PowerShell: $env:AWS_INGEST_URL="http://localhost:9000/ingest")
cd gateway && AWS_INGEST_URL=http://localhost:9000/ingest python gateway.py

# 3 — o "ESP32"
cd gateway && python simulador_esp32.py --url http://localhost:8080/ingest --devices 3

# 4 — o dashboard   (PowerShell: $env:API_BASE="http://localhost:9000", etc.)
cd dash_fazenda_sompo && API_BASE=http://localhost:9000 \
    SERVICE_EMAIL=admin@sompo.com.br SERVICE_PASSWORD=Sompo@2026 python app.py
```

No PowerShell, `set NOME=valor` **não** define variável de ambiente — é
`$env:NOME="valor"`. Errar isso não dá erro: o dashboard sobe em modo offline
e mostra "dados de demonstração" para sempre.

</details>

Abra **http://localhost:5000**. O selo no topo deve virar verde
(*"tempo real (ESP32)"*), e as abas **Previsão de Sinistros** e **Relatórios**
passam a mostrar os dados que o simulador está mandando.

---

## A arquitetura

```
  ESP32 (kit físico)                    ┌──────────── AWS ─────────────┐
  DHT11 · LDR · PIR · IR                │                              │
  potenciômetro = vibração   HTTP       │  API Gateway (HTTP API)      │
        │                    ────────►  │    POST /ingest  ── x-api-key│
        │                               │    ANY  /api/*   ── JWT      │
        ▼                               │         │                    │
  GATEWAY (notebook)                    │         ▼                    │
  fila SQLite + retry        HTTPS      │  λ ingest ──► DynamoDB       │
        └──────────────────  ────────►  │     │        (30d, TTL)      │
                                        │     └──► λ ml  (modelo)      │
                                        │              │               │
                                        │  λ etl ◄─────┘  (a cada 5min)│
                                        │     └──► RDS PostgreSQL      │
                                        │            (apólices,        │
                                        │             sinistros,       │
                                        │             histórico)       │
                                        │                              │
                          ◄──────────── │  λ api ◄── Cognito (login)   │
   DASHBOARD                            │                              │
   Flask (dev) ou S3 (produção)         └──────────────────────────────┘
```

**As três camadas de resiliência.** Toda rota da API tenta, nesta ordem:
`RDS` → `DynamoDB` → `dados de demonstração`, e devolve um campo `origem`
dizendo de onde veio. O dashboard nunca abre em branco, e você consegue
apresentar o projeto com o RDS desligado, com a internet caindo, ou sem o ESP.

---

## O que tem em cada pasta

| Pasta | O que é |
|---|---|
| `firmware/` | esqueleto do ESP32 com o JSON no formato do contrato e 3 modos de envio |
| `gateway/` | gateway do notebook (`gateway.py`) + **simulador do ESP32** |
| `cloud/` | dois templates SAM (conta pessoal e **Learner Lab**), as 5 Lambdas, o schema SQL e os scripts de deploy |
| `ml/` | reprodução exata do modelo do notebook, contrato de features e export |
| `dash_fazenda_sompo/` | o seu dashboard Flask, adaptado para consumir a API |
| `web/` | a versão estática (S3 + Cognito) — **login sem rodar Python** |
| `tests/` | nuvem local + testes que impedem gateway e Lambda de divergirem |
| `docs/` | contrato de dados e os passo a passo detalhados |

## Documentação

| Arquivo | Quando ler |
|---|---|
| **`docs/COMECE_AQUI.md`** | **comece por aqui** — o manual passo a passo em linguagem simples, e a seção "Depois que estiver no ar" com a rotina do dia a dia (ligar, desligar, custo, consultar o banco) |
| `docs/LEARNER_LAB.md` | o mesmo caminho, com o porquê de cada decisão do Learner Lab |
| `docs/PASSO_A_PASSO_AWS.md` | o guia completo (conta pessoal); explica o porquê de cada peça |
| `docs/CONTRATO_DE_DADOS.md` | o formato do JSON. Mexeu num sensor? leia antes |
| `docs/GATEWAY.md` | notebook, celular, modo USB, firewall |
| `docs/ACOPLAR_ESP32.md` | o checklist de quando o hardware voltar |

---

## O que mudou no dashboard que você já tinha

Nada de layout: o visual é o mesmo. As mudanças são de encanamento.

| Antes | Agora | Por quê |
|---|---|---|
| `<script>` no fim do `index.html` reescrevia os números com valores fixos 50 ms depois do `fetch` | removido; quem manda é a API | os dados da API nunca chegavam a aparecer |
| `/api/dashboard` não devolvia `clima`, `previsao` nem `tempo_resposta`, mas o `script.js` os lia | o payload agora tem tudo | o primeiro `undefined` matava a função inteira, e nenhum campo era atualizado |
| Leaflet não estava no HTML | `<script>` do Leaflet no `<head>` | por isso o mapa da aba Monitoramento não abria |
| Sem tela de login | `login.html` (Flask **e** S3), com Cognito | pedido 3 |
| "Previsão de Sinistros" era texto fixo | um card por trator, com score do modelo e os fatores que pesaram, + simulador de cenário | pedido 3 |
| Não havia relatórios | aba **Relatórios** com telemetria real e exportação CSV | pedido 3 |
| `fetch("/api/...")` fixo | `window.apiFetch` do `config.js` | o mesmo front roda no Flask e no S3 |
| — | tela de Previsão mostra as 6 features do **seu** modelo, com a contribuição de cada uma | o modelo é linear: a contribuição sai de graça |

O arquivo `dash_fazenda_sompo/dados_demo.py` guarda os dados prontos das telas
que continuam estáticas — é o mesmo dicionário do `cloud/lambda_api/demo.py`.

---

## Comandos que você vai usar toda hora

```bash
# regenerar o site estático depois de mexer no front
python build_web.py

# salvar as credenciais do Learner Lab (a cada sessão do lab)
python configurar_aws.py

# subir a AWS inteira (Learner Lab) — Python, sem bash
python deploy_aws.py

# publicar o dashboard no S3
python publicar_site.py

# criar o banco RDS (opcional)
python criar_rds.py --senha "SuaSenhaForte123!"

# regerar o modelo do notebook depois de mexer nele
python ml/reproduzir_modelo_colab.py

# gerar carga para a apresentação (popula o histórico rapidinho)
cd gateway && python simulador_esp32.py --url $URL --api-key $CHAVE \
    --n 300 --intervalo 0 --cenario aleatorio

# forçar um cenário crítico ao vivo
python simulador_esp32.py --url $URL --api-key $CHAVE --cenario tombamento
```

---

## Roteiro sugerido para a apresentação (5 min)

1. **Login** no site do S3 — sem nenhum backend rodando na sua máquina.
2. **Dashboard** com o selo cinza ("demonstração"): ninguém mandou dado ainda.
3. Ligar o **ESP32** (ou o simulador). Em 10 s o selo vira **verde** e os
   números começam a se mexer.
4. **Girar o potenciômetro** até a inclinação passar de 25°.
   O LED vermelho acende e o buzzer toca — a resposta veio da nuvem.
5. Aba **Previsão de Sinistros**: aquele trator pula para ALTO, e a tabela
   mostra que quem pesou foi `vibracao_magnitude` — exatamente o fator de maior
   peso (0,25) na geração do dataset do notebook.
6. Aba **Relatórios** → **Exportar CSV**: o relatório da seguradora sai com a
   telemetria real do que acabou de acontecer.
7. Fechar contando a arquitetura: por que Dynamo na entrada e RDS no histórico,
   e por que o `/ingest` usa chave de device e o dashboard usa Cognito.
