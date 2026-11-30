# Como reproduzir cenários de risco alto — só com o notebook e o ESP

Com o **modelo v2**, inclinar a placa e passar a mão na frente do sensor
mudam o score. Não precisa de secador, de lâmpada, nem de nada além do que
cabe na mesa. A justificativa técnica da mudança está em
`docs/MODELO_V2_SINISTRO.md`; aqui está só o procedimento.

---

## A trajetória, medida ponta a ponta

Estes números saíram de um teste real do pipeline — payload igual ao que o
firmware manda, passando pela Lambda de ingestão e pela de ML, com a sala a
24 °C e a placa lendo 10,88 m/s² parada:

| O que você faz | Score | Faixa | A regra, em paralelo |
|---|---|---|---|
| Placa na mesa, plana | **17%** | BAIXO | nenhum alerta |
| Levanta um lado, ~25° | **73%** | ALTO | Risco de tombamento |
| Levanta mais, ~40° | **94%** | ALTO | Risco de tombamento |
| Volta à mesa, mão na frente do IR | **51%** | MÉDIO | Obstáculo detectado |
| Mão + 40° ao mesmo tempo | **99%** | ALTO | os dois alertas |
| De volta à mesa, mão fora | **17%** | BAIXO | nenhum alerta |

Sobe quando você inclina, sobe mais com obstáculo, **e volta a cair** quando
você devolve a placa para a mesa. Essa última parte é a mais convincente: o
número não é um contador que só cresce, ele acompanha o estado real.

Um aviso de calibragem: 25° fica entre 68% e 73% dependendo de quanto a placa
está vibrando — ou seja, em cima da fronteira dos 70%. **Levante até uns
35–40°**, onde o score passa de 90% e não há dúvida na tela.

---

## A sequência de 60 segundos

1. **Comece com a placa parada e plana sobre a mesa.** Abra a tela de Previsão
   de Sinistros. Mostre o card em **17% BAIXO** e leia os fatores embaixo:
   todos negativos, puxando o risco para baixo.

2. **Levante um lado da protoboard devagar**, falando enquanto levanta:
   *"estou simulando o trator entrando num declive"*. Olhe o LED: por volta de
   25° ele fica vermelho e o buzzer toca — **antes** de a tela mudar.

3. **Explique essa diferença de tempo, porque ela é o ponto alto do projeto.**
   O LED acendeu na placa, em milissegundos, por regra determinística, sem
   rede. A tela vai mudar daqui a alguns segundos, porque a leitura precisa
   subir para a nuvem, passar pelo modelo e voltar. *"Para não tombar, você
   não pode esperar a nuvem concordar. Para precificar o seguro, pode."*

4. **Volte para a tela e clique em Atualizar.** O card vira **ALTO**, e o
   fator `Inclinação (°)` aparece no topo com contribuição **positiva** — era
   negativa trinta segundos antes.

5. **Devolva a placa para a mesa e passe a mão na frente do sensor IR.** O
   score cai do pico e se estabiliza em torno de **51% MÉDIO**, com
   `Obstáculo à frente` agora no topo. Outro fator, outra recomendação escrita
   pelo modelo.

6. **Faça os dois juntos** — inclinada e com a mão na frente: **99%**.

7. **Devolva tudo para a mesa e atualize uma última vez: volta para 17%.**

O passo 4 e o passo 7 juntos são o que prova que o modelo está consumindo dado
novo a cada leitura, e não repetindo valor guardado. Vale mais que o número em
si.

---

## O que dizer sobre cada fator

Se perguntarem por que cada variável está ali:

- **Inclinação** — tombamento em declive é a causa de sinistro mais grave da
  operação agrícola. Entra com o maior peso do modelo (+0,806).
- **Obstáculo** — colisão em manobra é a mais frequente. Binário: presença de
  algo a menos de 40 cm da máquina em movimento.
- **Vibração** — desgaste e falha mecânica. É a **magnitude** do vetor de
  aceleração, independente da direção.
- **Temperatura** — estresse térmico acelera desgaste.
- **Índice de poeira** — derivado da umidade (`120 − 1,3 × umidade`), porque o
  kit não tem sensor de particulado. Ar seco = poeira em suspensão.
- **Umidade** — entra quase toda através do índice de poeira; sozinha, peso
  quase nulo (−0,020). Isso aparece no modelo e não é escondido.

---

## Plano B, se o IR ou o MPU falharem na hora

**Se o MPU6050 não subir no boot**, o firmware não manda `inclinacao_graus` e
o pipeline imputa a mediana do treino — o score fica morno e não reage a
inclinar. Dá para ver no Serial: `"mpu":false` na linha de boot. Religue a
placa com ela parada sobre a mesa (a calibração do zero acontece no boot e
precisa da bancada imóvel).

**Se nada disso funcionar**, use a aba **Previsão → Simular um cenário no
modelo**, que agora tem campo de inclinação e de obstáculo. Você digita os
valores e o modelo responde na hora. Não é leitura ao vivo do hardware, e você
deve dizer isso — mas prova que o modelo consome as seis variáveis.

**O caminho do calor continua existindo** e é independente dos dois sensores:
ar quente e seco (40 °C com 25% de umidade) leva o score a ALTO sozinho, mas
exige uma fonte de calor — é o caminho menos prático dos três.

---

## Antes de rodar fora do ambiente local

A mudança está no modelo e nas Lambdas, não no firmware. Para que o
comportamento novo apareça **no site publicado**, é preciso republicar:

```
python configurar_aws.py     # credenciais do Learner Lab do dia
python deploy_aws.py         # sobe as Lambdas com o modelo v2
python publicar_site.py      # sobe o dashboard com a tela nova
```

Sem esses três comandos, o site continua rodando o modelo v1 e inclinar não vai
adiantar. **Faça e confira antes**, não na hora.

Teste de dois minutos para confirmar que pegou: abra a Previsão, incline a
placa até uns 40°, espere 10 segundos, Atualizar. Se o card for para ALTO com
`Inclinação (°)` no topo dos fatores, está tudo no ar.
