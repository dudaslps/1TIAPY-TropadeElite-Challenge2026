# Modelo v2 — por que inclinação e obstáculo passaram a contar

Este arquivo é a defesa técnica da mudança. Serve para documentar a decisão.

---

## O problema não era implementação, era o alvo

A v1 do modelo foi treinada sobre a coluna `falha_mecanica` do dataset
sintético do notebook. A tela que consome esse modelo se chama **Previsão de
Sinistros**. Essas duas coisas não são a mesma coisa.

Falha mecânica é *uma* das causas de sinistro em maquinário agrícola — e nem é
a mais cara. Tombamento em declive é a causa de sinistro mais grave da
operação; colisão com obstáculo é a mais frequente em manobra. Um modelo
treinado só em falha mecânica não tem como responder por nenhuma das duas.

Por isso inclinar a bancada e passar a mão na frente do sensor acendiam o LED,
tocavam o buzzer e geravam alerta — mas não moviam o score. Não era bug: era o
modelo respondendo, corretamente, a uma pergunta mais estreita do que a que a
tela fazia.

Essa lacuna também contradizia as próprias user stories do projeto: a **US6**
pede alerta contra colisão e a **US7**, alerta sobre o solo. As duas estavam
atendidas pela camada de regra, nenhuma estava no modelo.

**A v2 corrige o alvo:**

```
sinistro  =  falha_mecanica   OU   tombamento   OU   colisao
```

## O que mudou e o que não mudou

| | v1 | v2 |
|---|---|---|
| Alvo | `falha_mecanica` | `sinistro` (3 causas) |
| Features | 4 | 6 |
| Algoritmo | Regressão logística padronizada | **a mesma** |
| Pipeline | Imputer(mediana) → StandardScaler → LogReg | **o mesmo** |
| Bloco de falha mecânica | seção 18 do notebook | **importado sem alteração** |
| Firmware | — | **nenhuma mudança** |

As duas variáveis novas **já eram medidas e já viajavam no payload** desde a v2
do hardware:

```
inclinacao_graus      MPU6050, acos(|az| / magnitude)
obstaculo_detectado   módulo IR, 0/1 (algo a menos de ~40 cm)
```

O ESP32 já mandava as duas; a Lambda de ingestão já as aceitava; só o modelo
não olhava para elas. A v2 não precisou de uma linha de firmware nem de um
componente novo.

## O ganho, medido do jeito certo

A comparação honesta não é "AUC da v1 contra AUC da v2" — são alvos
diferentes, logo problemas diferentes, e os números não se comparam. A
comparação que vale é **a mesma base, o mesmo alvo, só mudando as variáveis**
(ablação). O script imprime isto toda vez que roda:

| Variáveis | ROC AUC (CV) | ROC AUC (holdout) | Recall |
|---|---|---|---|
| As 4 da v1 (sem inclinação, sem obstáculo) | 0,632 | 0,646 | 0,527 |
| **As 6 da v2** | **0,777** | **0,805** | **0,704** |

**+0,159 de AUC e +0,18 de recall.** O salto é grande porque as 4 variáveis
antigas simplesmente não contêm informação sobre tombar ou bater: pedir a elas
que prevejam sinistro é pedir o impossível.

Para referência, a v1 no alvo dela (`falha_mecanica`) dava 0,797 de AUC em CV
e 0,783 no holdout. A v2 entrega 0,777 e 0,805 num alvo **mais amplo e mais
difícil**, que cobre três causas em vez de uma. Não houve perda de desempenho:
houve ampliação de escopo com AUC de holdout maior.

## De onde vêm os pesos — e o limite disso

A base é 100% sintética, como a da v1. Os pesos das duas causas novas são
**suposições de domínio**, não estimativas sobre sinistros reais. São três, e
todas as três dá para defender em voz alta:

1. **Tombamento é desprezível em terreno quase plano e cresce rápido depois de
   um ângulo de corte.** Por isso o efeito é uma dobradiça — `max(0, ângulo −
   10°)` — e não uma reta desde zero. Trator tem ângulo de estabilidade:
   abaixo dele, o peso próprio devolve a máquina; acima, não devolve mais.
2. **Solo encharcado derruba esse ângulo**, porque reduz aderência. O kit não
   tem sensor de solo, então a umidade do ar entra como proxy — exatamente a
   mesma lógica que a v1 já usava para derivar poeira da umidade.
3. **Obstáculo a menos de 40 cm de uma máquina em movimento é um
   quase-acidente**, com chance alta de escalar, e mais alta ainda se a máquina
   estiver vibrando muito (proxy de velocidade e de terreno irregular).

O que precisa ser dito junto, e está escrito dentro do próprio
`modelo_export.json`, no campo `aviso`:

> O AUC mede se o modelo recupera a regra que gerou os dados — **não** se ele
> acerta sinistro no mundo real. Com dados reais de sinistro, estes pesos têm
> de ser reestimados.

Isso vale igual para a v1. Dizer isso antes de perguntarem é mais forte do que
ser perguntado.

## Perguntas difíceis

**"Você não escolheu os pesos para a demonstração funcionar?"**
Os pesos saem das três premissas acima, que são anteriores à demonstração e
estão escritas no cabeçalho do script. O que eu de fato verifiquei foi que o
resultado fica **coerente com a regra determinística que já existia**: a regra
dispara tombamento em 25°, e é por volta de 25° que o modelo cruza para ALTO.
Duas camadas construídas separadamente chegando ao mesmo ponto é um bom sinal
de que o limiar não é arbitrário. E o número que importa — o ganho de 0,159 de
AUC — não vem de escolha de peso: vem de dar ao modelo variáveis que o alvo
exige e que ele não tinha.

**"Por que não usar só a regra, já que ela pega tombamento?"**
Porque elas respondem perguntas diferentes. A regra responde *"está perigoso
agora?"* e precisa responder em milissegundos, na placa, sem rede — é o que
aciona LED e buzzer. O modelo responde *"qual a chance de sinistro nas
próximas 24 h?"* e é o que a seguradora usa para precificar, priorizar
inspeção e acionar o segurado. Uma não substitui a outra: a regra evita o
acidente de agora, o modelo evita o sinistro do mês que vem.

**"Inclinação e vibração não são a mesma coisa?"**
Não. Vibração é a **magnitude** do vetor de aceleração; inclinação é a
**direção** dele. Parada, a placa mede ~9,8 m/s² em qualquer ângulo — a
magnitude não muda ao inclinar. São informações independentes do mesmo sensor,
e o modelo dá peso a cada uma (0,52 para vibração, 0,81 para inclinação).

**"O modelo é linear — não é simples demais?"**
É linear de propósito. Isso permite exportar o modelo como coeficientes num
JSON e avaliá-lo em Python puro dentro da Lambda, sem layer de scikit-learn,
que o Learner Lab não comporta bem. O teste automatizado compara, a cada
execução, o export com o `predict_proba` do scikit-learn: a maior diferença
encontrada foi de 2,2 × 10⁻¹⁶. Além disso, linear significa que cada card da
tela pode mostrar **a contribuição de cada fator** — a tela é explicável
porque o modelo é. Um gradient boosting daria talvez um ponto a mais de AUC e
tiraria isso.

## Os coeficientes da v2

Em unidades padronizadas, quanto cada variável empurra o log-odds:

| Variável | Coeficiente | Leitura |
|---|---|---|
| `inclinacao_graus` | **+0,806** | o fator mais forte |
| `obstaculo_detectado` | +0,534 | binário: liga/desliga ~1,5 de contribuição |
| `vibracao_magnitude` | +0,521 | desgaste mecânico |
| `temperatura_c` | +0,322 | estresse térmico |
| `indice_poeira` | +0,244 | derivado da umidade |
| `umidade_pct` | −0,020 | praticamente nulo sozinho |

Intercepto −0,233. Faixas: BAIXO < 40, MÉDIO 40–69, ALTO ≥ 70.

Repare que `umidade_pct` quase zera: ela age quase toda **através** do índice
de poeira, que é derivado dela. Isso já era verdade na v1.

## Reproduzir

```
pip install scikit-learn pandas joblib
python ml/treinar_modelo_v2_sinistro.py
```

Gera `modelo_export_v2.json`, `feature_contract_v2.json` e o `.joblib`, imprime
a ablação, as métricas, e confere que o export bate com o scikit-learn. Tudo
com `seed=42`: roda de novo e sai igual.

Os arquivos da v1 continuam no repositório (`reproduzir_modelo_colab.py`), não
foram apagados. A v2 importa a v1 em vez de reescrevê-la — se alguém quiser
conferir que o bloco de falha mecânica é o mesmo do notebook, é só abrir.
