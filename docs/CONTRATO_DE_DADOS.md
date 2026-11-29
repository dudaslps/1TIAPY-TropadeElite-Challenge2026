# Contrato de dados — SOMPO Challenge (Tropa de Elite)

Este é o **único** formato que trafega do ESP32 até o dashboard. Se todo mundo
respeitar este contrato, cada peça pode ser trocada sem quebrar o resto
(ESP físico ↔ simulador ↔ gateway ↔ nuvem ↔ front).

## 1. ESP32 → Gateway (ou → AWS direto)

`POST /ingest`
`Content-Type: application/json`
`x-api-key: <INGEST_API_KEY>`

```json
{
  "device_id": "ESP32-TE-01",
  "fazenda_id": 1,
  "trator_id": 1,
  "ts": 1757370000,
  "fw": "1.0.0",
  "leituras": {
    "temperatura_c": 34.2,
    "umidade_pct": 38.5,
    "luminosidade": 812,
    "vibracao": 0.42,
    "inclinacao_graus": 27.0,
    "presenca": true,
    "obstaculo": false,
    "botao_emergencia": false
  },
  "gps": { "lat": -22.123, "lon": -51.386 },
  "rssi": -62
}
```

| Campo | Tipo | Origem no kit físico | Obrigatório |
|---|---|---|---|
| `device_id` | string | `#define DEVICE_ID` no firmware | sim |
| `fazenda_id` | int | `#define FAZENDA_ID` | sim |
| `trator_id` | int | `#define TRATOR_ID` | sim |
| `ts` | int (epoch s, UTC) | NTP; se falhar, o gateway/nuvem carimba | não |
| `fw` | string | versão do firmware | não |
| `leituras.temperatura_c` | float | DHT22 (GPIO15) | sim |
| `leituras.umidade_pct` | float | DHT22 (GPIO15) | sim |
| `leituras.luminosidade` | int 0–4095 | módulo fotoresistor (ADC) | não |
| `leituras.vibracao` | float 0.0–1.0 | **MPU6050**, desvio em relação à linha de base medida no boot | sim |
| `leituras.inclinacao_graus` | float 0–45 | derivado da vibração: `vibracao * 45` | não |
| `leituras.presenca` | bool | PIR HC-SR501 | não |
| `leituras.obstaculo` | bool | módulo IR de obstáculo | não |
| `leituras.botao_emergencia` | bool | botão | não |
| `gps.lat` / `gps.lon` | float | fixo no firmware (kit não tem GPS) | não |
| `rssi` | int | `WiFi.RSSI()` | não |

### Resposta do gateway / da API

```json
{ "ok": true, "id": "ESP32-TE-01#1757370000", "alertas": [] }
```

Se a regra de risco disparar no ingest:

```json
{ "ok": true, "id": "...", "alertas": [
  { "tipo": "Risco de tombamento", "nivel": "Alta", "descricao": "Inclinação 27°" }
] }
```

O firmware pode usar isso para **acionar o buzzer / LED vermelho / relé** —
é o caminho de volta da nuvem para o hardware.

## 2. Features do modelo de ML (contrato fixo)

O modelo em uso é a **v2**, `sompo_logreg_sinistro_v2`, treinada sobre o alvo
`sinistro` = *falha mecânica OU tombamento OU colisão*. O bloco de falha
mecânica é o do notebook do grupo (`modelo_risco_sinistro_esp32_sprint.ipynb`,
Parte 3, seções 23 a 25), importado sem alteração; a v2 acrescenta as outras
duas causas. O porquê está em `docs/MODELO_V2_SINISTRO.md`.

São **6 features, nesta ordem**:

```
["temperatura_c", "umidade_pct", "indice_poeira",
 "vibracao_magnitude", "inclinacao_graus", "obstaculo_detectado"]
```

| Feature | De onde vem | Faixa vista no treino |
|---|---|---|
| `temperatura_c` | DHT22, direto | 15 a 42 °C |
| `umidade_pct` | DHT22, direto | 10 a 95 % |
| `indice_poeira` | **derivada** da umidade | 0 a 100 |
| `vibracao_magnitude` | **medida** pelo MPU6050, magnitude do vetor | 9,8 a ~20 m/s² |
| `inclinacao_graus` | **medida** pelo MPU6050, `acos(|az| / magnitude)` | 0 a 45 ° |
| `obstaculo_detectado` | **medido** pelo módulo IR, 0/1 | 0 ou 1 |

As duas últimas já viajavam no payload desde o hardware v2 — a mudança para a
v2 do modelo **não exigiu alteração nenhuma de firmware**, só passou a lê-las.

### As duas derivações

Ficam em **um arquivo só** — `cloud/lambda_ingest/features.py`, copiado para a
API, o ETL e o Flask — para as quatro pontas nunca calcularem diferente.

```python
indice_poeira      = clip(120 - 1.3 * umidade_pct, 0, 100)
vibracao_magnitude = 9.80665 + vibracao_pot * 10.0
```

**Índice de poeira** é a `estimar_indice_poeira()` da seção 18 do notebook, sem
o ruído — o ruído gaussiano existe só na *geração* do dataset sintético, e a
própria autora chama a função com `rng=None` na hora de prever.

**Magnitude da vibração** é a ponte entre o hardware que existe e o modelo que
foi treinado. O modelo aprendeu com magnitude de acelerômetro: 9,80665 m/s² em
repouso, impactos somando de 3 a 10 m/s². O potenciômetro 10K, que você
escolheu para substituir o MPU6050 ausente, cobre exatamente essa faixa:
**9,81 no zero → 19,81 no fundo de escala**. Quando o MPU6050 chegar, o
firmware manda `vibracao_magnitude` direto e a função só repassa —
`derivar()` já dá prioridade ao campo do sensor real.

`POST /api/predict` aceita as duas formas: as 6 features prontas, ou uma
leitura crua do ESP (que ela mesma deriva).

```json
{ "features": { "temperatura_c": 34.2, "umidade_pct": 38.5, "vibracao": 0.45 } }
```

Resposta:

```json
{
  "probabilidade_sinistro": 0.7902,
  "score": 79,
  "classe": "ALTO",
  "fatores": [
    {"fator": "inclinacao_graus",   "valor": 32.0,   "contribuicao": 2.387, "imputado": false},
    {"fator": "obstaculo_detectado","valor": 1.0,    "contribuicao": 1.465, "imputado": false},
    {"fator": "vibracao_magnitude", "valor": 14.307, "contribuicao": 0.934, "imputado": false}
  ],
  "modelo": "sompo_logreg_sinistro_v2",
  "origem": "lambda",
  "recomendacao": "RISCO ALTO — Parar o equipamento e verificar rolamentos..."
}
```

`contribuicao` é `coef_i × z_i`, a parcela daquela feature no log-odds:
positivo empurra o risco para cima, negativo para baixo. Sai de graça porque o
modelo final é linear. `imputado: true` significa que a feature não veio e o
valor usado foi a mediana do treino — é o que o `SimpleImputer` do pipeline faz.

### Por que o export é exato, e não uma aproximação

O modelo final do notebook é `SimpleImputer(median) → StandardScaler →
LogisticRegression`. Os três passos são aritmética simples, então
`ml/reproduzir_modelo_colab.py` regenera o modelo (o dataset sintético tem
`seed=42`, é determinístico), exporta medianas, médias, desvios, coeficientes e
intercepto para um JSON, e **compara com o `predict_proba` do scikit-learn**:
a diferença máxima é da ordem de 1e-16. A Lambda calcula o mesmo número que o
Colab, sem scikit-learn, sem layer, num zip de 20 KB.

Se algum dia o vencedor da seção 23 passar a ser o Random Forest, o script
avisa e manda usar o caminho `joblib` + layer — o export exato só vale para
modelo linear.

## 3. API da nuvem → Dashboard

`GET /dashboard?fazenda_id=1&data=2026-09-08` devolve **exatamente** a mesma
forma que o Flask local devolve, para que o front funcione nos dois modos:

```json
{
  "fazenda": "Fazenda Tropa de Elite",
  "data": "08/09/2026",
  "origem": "tempo_real",
  "resumo": { "tratores_ativos": 9, "tratores_total": 11, "temperatura_media": 34,
              "temperatura_max": 38, "temperatura_min": 27, "umidade_solo": 38,
              "area_monitorada": 320, "area_total": 400, "alertas_ativos": 5,
              "tempo_resposta": 25 },
  "clima": { "temperatura": 24, "umidade": 60, "vento": 12, "chuva": 0,
             "pressao": 1013, "radiacao_uv": "Alto", "condicao": "Ensolarado" },
  "previsao": [ { "hora": "12:00", "temperatura": 30 } ],
  "tratores": [ { "id": 1, "nome": "Trator 01", "status": "Em operação",
                  "velocidade": 12, "operador": "Carlos Silva",
                  "combustivel": 68, "distancia": 18.6, "area_trabalhada": 24.3 } ],
  "alertas": [ { "tipo": "...", "descricao": "...", "hora": "10:20", "nivel": "Alta" } ]
}
```

`origem` vale `tempo_real` (veio do ESP/simulador) ou `demo` (dados prontos).
O front mostra um selo verde/cinza com base nesse campo.
