# Acoplar o ESP32 físico quando o hardware voltar a funcionar

O sistema inteiro foi montado para que este passo seja **trocar três `#define`**.
Nada mais no projeto muda: nem a nuvem, nem o banco, nem o dashboard.

## O checklist

1. **Suba o firmware** `firmware/src/esp32_sompo.ino` no ESP32 pelo VSCode
   (PlatformIO ou a extensão Arduino).
   Bibliotecas: ArduinoJson, DHT sensor library, Adafruit Unified Sensor.

2. **Encaixe o seu código de sensores** na função `lerSensores()`.
   Ela está marcada com `>>> COLE AQUI <<<`. Só precisa preencher a struct
   `Leituras` — o resto do firmware (JSON, envio, retorno, atuação) já está pronto.

3. **Confira a pinagem** no bloco `// 3. PINAGEM` contra a sua protoboard.
   O padrão usa o **potenciômetro 10K no GPIO35 como simulador de vibração**,
   que é a decisão que você tomou para cobrir a ausência do MPU6050 sem perder
   a feature no modelo. `vibracao` sai normalizada em 0.0–1.0 e
   `inclinacao_graus = vibracao * 45`.

4. **Escolha o modo de envio:**
   ```cpp
   //#define MODO_SERIAL     // sem WiFi: gateway lê pela USB
   #define MODO_GATEWAY      // WiFi -> notebook -> AWS   (comece por aqui)
   //#define MODO_AWS        // WiFi -> AWS direto
   ```

5. **Preencha a identidade e a rede:**
   ```cpp
   #define DEVICE_ID   "ESP32-TE-01"   // TEM que existir na tabela dispositivo
   #define FAZENDA_ID  1
   #define TRATOR_ID   1
   #define WIFI_SSID   "..."
   #define WIFI_PASS   "..."
   #define GATEWAY_URL "http://192.168.1.10:8080/ingest"
   ```

6. **Desligue o simulador** e ligue o ESP. É só isso.

## O teste de que deu certo

Abra o Monitor Serial em 115200. Você deve ver, a cada 5 s:

```
{"device_id":"ESP32-TE-01","fazenda_id":1,...,"leituras":{...}}
[http] 200 {"ok":true,"id":"ESP32-TE-01#1757370000","alertas":[]}
```

Gire o potenciômetro até passar de ~55% do curso (inclinação > 25°):

```
[http] 200 {"ok":true,...,"alertas":[{"tipo":"Risco de tombamento","nivel":"Alta",...}]}
```

e o **LED vermelho acende + o buzzer toca**, porque `aplicarResposta()` leu a
resposta da nuvem. Esse é o momento de mostrar na apresentação: o dado sobe,
o modelo avalia, e a decisão volta para o hardware em menos de um segundo.

No dashboard, o card do `ESP32-TE-01` na aba **Previsão de Sinistros** muda de
BAIXO para ALTO em até 10 s.

## Se o `device_id` for diferente

Duas opções, escolha uma:

- Mudar o `#define DEVICE_ID` para bater com o `02_seed.sql`; **ou**
- Cadastrar o novo no banco:
  ```sql
  INSERT INTO sompo.dispositivo (device_id, equipamento_id, fazenda_id, firmware)
  VALUES ('MEU-ESP-01', 1, 1, '1.0.0');
  ```

Sem isso, o DynamoDB recebe normalmente (ele não valida nada), mas o ETL
descarta a linha ao tentar descobrir a qual trator ela pertence — e você vai ver
telemetria no dashboard mas nada no RDS.

## Adicionando um sensor novo depois (ex.: o MPU6050 chegou)

Mexa em **quatro** lugares, na ordem, e nada quebra:

1. `firmware/src/esp32_sompo.ino` → campo novo na struct `Leituras` e em `montarJson()`
2. `docs/CONTRATO_DE_DADOS.md` → documente o campo (é o combinado do time)
3. `cloud/lambda_ingest/app.py` → adicione em `CAMPOS`
   e `gateway/gateway.py` → em `CAMPOS_LEITURA`
4. `cloud/sql/01_schema.sql` → `ALTER TABLE sompo.leitura_sensor ADD COLUMN ...`
   e o `INSERT` do `lambda_etl/app.py`

Se a feature também entrar no modelo, atualize `ml/feature_contract.json` e
retreine — o `lambda_ml` lê a ordem das features desse arquivo.

## Detalhes do hardware que costumam morder

| Problema | Causa | Solução |
|---|---|---|
| `analogRead` sempre 4095 no GPIO35 | pino de ADC2 usado com WiFi ligado | ADC2 (GPIO 0,2,4,12–15,25–27) **não funciona** com WiFi. Use ADC1: 32–39 |
| DHT11 devolve `nan` | leitura rápida demais | o DHT11 aceita 1 leitura a cada 2 s; o intervalo de 5 s já resolve |
| PIR dispara sozinho no começo | aquecimento do sensor | HC-SR501 precisa de ~60 s parado depois de ligar |
| Buzzer passivo não toca com `digitalWrite` | precisa de PWM | use `tone(PIN, freq, ms)`; buzzer **ativo** é que usa `digitalWrite` |
| Relé aciona sozinho no boot | GPIO flutuando | evite GPIO 0, 2, 12 e 15 para o relé (são strapping pins) |
| ESP reinicia ao acionar o relé | queda de tensão | alimente o módulo relé por fonte separada, unindo só o GND |
| Porta COM não aparece | driver | instale o CP210x da Silicon Labs (é o chip do seu kit) |
