// ===========================================================================
// SOMPO Challenge — Grupo TROPA DE ELITE
// FIRMWARE FISICO (ESP32 Dev Module + 2 protoboards) + INTEGRACAO COM A NUVEM
//
// Integrantes:
//   ARTHUR COSTA DONAIRE               - RM571283
//   FELIPE PEREIRA DE JESUS            - RM573263
//   GIOVANNA PEREIRA DE OLIVEIRA       - RM570989
//   GUSTAVO PAIVA SILVA                - RM572249
//   MARIA EDUARDA SOARES LOPES E SOUZA - RM572612
//
// ---------------------------------------------------------------------------
// O QUE ESTE ARQUIVO E
// ---------------------------------------------------------------------------
// Firmware da bancada fisica mais a conversa com a nuvem do projeto:
// gateway -> API Gateway -> Lambda -> DynamoDB/RDS.
//
// TODA a logica de nuvem da versao anterior foi preservada sem mudanca:
//   A. Duas saidas (JSON do Wokwi no Serial + JSON do contrato pela rede).
//   B. A resposta da nuvem eleva o semaforo, nunca rebaixa.
//   C. Tres modos de envio por #define: MODO_SERIAL / MODO_GATEWAY / MODO_AWS.
//   D. Leitura a cada 2,5 s; envio pela rede a cada 5 s.
//   E. Timestamp real (NTP) para a nuvem; ficticio no Serial, para o dataset.
//
// ---------------------------------------------------------------------------
// O QUE MUDOU NESTA VERSAO (hardware v2)
// ---------------------------------------------------------------------------
//  1. MPU6050 NO LUGAR DO POTENCIOMETRO.
//     A aceleracao passou a ser MEDIDA, nao simulada. "aceleracao_simulada"
//     virou false e "mpu_disponivel" virou true. A feature vibracao_magnitude
//     que vai para o modelo e agora um valor real de sensor.
//
//  2. A INCLINACAO TAMBEM VIROU MEDICAO.
//     Antes "inclinacao_graus" era o giro do potenciometro multiplicado por
//     45. Agora e o angulo de verdade em relacao a vertical, calculado pelo
//     vetor da gravidade: acos(|az| / magnitude). A regra de tombamento que a
//     nuvem aplica (>= 25 graus = Alta) passa a disparar com a bancada
//     realmente inclinada — e nao com um knob girado.
//
//  3. DHT11 -> DHT22 (mesmo GPIO15).
//     Resolucao de 0,1 C / 0,1 %RH em vez de inteiros. O DHT22 exige 2 s
//     entre leituras, entao INTERVALO_LEITURA subiu de 2000 para 2500 ms.
//     ATENCAO: neste modulo o pino do MEIO e o dado (serigrafia "out"), nao
//     o VCC. A ordem e + / out / -.
//
//  4. OLED SSD1306 no mesmo barramento I2C do MPU6050 (zero pinos novos).
//     Mostra o estado E O MOTIVO dele — que e o que cumpre a US2 (alerta
//     local para o segurado). O firmware funciona sem ele.
//
//  5. DOIS PINOS MUDARAM DE LUGAR.
//     Com o ESP32 encaixado nas fileiras A e I de uma protoboard de 400, so a
//     fileira de pinos do lado 3V3 fica acessivel. O modulo de obstaculo e o
//     botao de mudo migraram para pinos livres desse lado:
//        obstaculo: GPIO14 -> GPIO16      botao mudo: GPIO27 -> GPIO17
//     Na bancada real o pino 3V3 cai na COLUNA 30, com o conector USB para
//     fora da placa, e a fileira J e a unica livre ao lado dos pinos.
//
//  6. GPIO34 ficou livre (era o potenciometro). GPIO12, RX0 e TX0 continuam
//     proibidos: strapping pin e comunicacao serial.
//
//  7. BUZZER VIA LEDC DIRETO, sem tone() / noTone().
//     O core 3.x do Arduino-ESP32 imprime
//        E (xxxxx) ledc: ledc_get_duty(745): LEDC is not initialized
//     quando noTone() tenta ler o duty de um canal que tone() ja liberou. E
//     cosmetico — o buzzer funciona — mas suja a saida do monitor serial. Aqui
//     o canal e anexado UMA vez no boot e o silencio vira ledcWriteTone(0).
//
//  8. LINHA DE BASE DA ACELERACAO MEDIDA NO BOOT.
//     O MPU6050 tem erro de escala de fabrica, pior ainda nos clones GY-521.
//     Nesta bancada ele le ~10,83 m/s2 em repouso, 10% acima dos 9,80665
//     teoricos. Isso NAO afeta a inclinacao, que e uma razao entre eixos e
//     cancela o erro de escala. Mas envenenava a VIBRACAO: o desvio em
//     relacao a 9,80665 dava ~0,07 com a maquina completamente parada, um
//     vies constante que ia para o modelo em todas as amostras.
//     Agora o firmware mede 50 amostras no boot e usa a media como zero. Se
//     o resultado cair fora de 8-12 m/s2 — alguem mexeu na bancada durante a
//     medicao — ele descarta e volta para 9,80665, avisando no Serial.
//     EXIGENCIA: a bancada precisa estar parada no primeiro segundo do boot.
//
//  9. VALIDACAO DA COLETA (versao 3.2).
//     DHT22: alem de testar NaN, confere a faixa fisica do sensor (-40 a 80 C,
//     0 a 100 %RH), imprime {"erro":"dht22",...} a cada falha e, se o sensor
//     ficar mais de VALIDADE_LEITURA_DHT_MS sem leitura boa, para de reenviar
//     o ultimo valor como se fosse atual (passa a mandar null / omitir).
//     MPU6050: se a janela inteira vier com magnitude ~0 (sensor caiu do
//     barramento depois do boot), a leitura vira NaN e sai {"erro":"mpu6050"}.
//
// 10. TEMPO DE RESPOSTA (versao 3.2.1).
//     a) O obstaculo e lido a CADA volta do loop (com filtro de 100 ms), e nao
//        so no ciclo de 2,5 s. O estado local reage na hora.
//     b) Quando a nuvem responde SEM alertas, o alerta anterior dela e
//        apagado. Antes ele ficava preso ate 12 s mesmo com o risco resolvido.
//        A regra B continua valendo: a nuvem nunca rebaixa o estado LOCAL.
//     c) Quando o obstaculo muda, o proximo ciclo de leitura envia para a
//        nuvem na hora, sem esperar os 5 s do INTERVALO_ENVIO.
//
// ---------------------------------------------------------------------------
// COMO A VIBRACAO CHEGA NO MODELO
// ---------------------------------------------------------------------------
// O modelo de risco de sinistro (notebook, Parte 3, secoes 23-25) usa quatro
// features: temperatura_c, umidade_pct, indice_poeira e vibracao_magnitude.
//   - temperatura e umidade vao direto do DHT22;
//   - indice_poeira e DERIVADO da umidade, na nuvem, com a formula da secao 18
//     do notebook (clip(120 - 1.3*umidade, 0, 100)) — o firmware nao calcula;
//   - vibracao_magnitude agora e a magnitude real do acelerometro, em m/s2.
//
// Nota honesta sobre a escala, que MUDOU de natureza: o dataset sintetico foi
// gerado com base 9,80665 mais impactos de 3 a 10 m/s2, ou seja, ate ~19,8.
// Antes, o potenciometro limitava a leitura a 25 por construcao. Agora o
// sensor e real e NAO TEM TETO: uma batida seca na bancada passa de 30 ou 40
// m/s2 com facilidade. Valores acima de ~20 estao fora da faixa de treino e a
// regressao logistica satura, deixando o score colado em 100. Isso nao e bug;
// e o modelo sendo honesto sobre nao ter visto aquilo. Para a demonstracao,
// sacuda com firmeza moderada em vez de bater.
//
// ---------------------------------------------------------------------------
// ANTES DE COMPILAR — os valores que voce precisa preencher
// ---------------------------------------------------------------------------
//   DEVICE_ID       tem que existir na tabela sompo.dispositivo do RDS
//   WIFI_SSID       rede de 2,4 GHz — o ESP32 NAO enxerga 5 GHz
//   WIFI_SENHA
//   GATEWAY_URL     http://IP-DO-NOTEBOOK:8080/ingest   (em MODO_GATEWAY)
//   AWS_URL         o UrlIngest de cloud/ENDERECOS.txt  (em MODO_AWS)
//   CHAVE_INGESTAO  a "chave do ESP32" de cloud/ENDERECOS.txt
//
// Bibliotecas: DHT sensor library + Adafruit Unified Sensor,
//              Adafruit MPU6050, Adafruit SSD1306, Adafruit GFX,
//              Adafruit BusIO, ArduinoJson 7.x
// ===========================================================================

// ---------------------------------------------------------------------------
// 1. MODO DE ENVIO — deixe UM descomentado
// ---------------------------------------------------------------------------
//#define MODO_SERIAL   // sem rede: so imprime no Serial (bancada isolada)
#define MODO_GATEWAY      // WiFi -> notebook (gateway.py) -> AWS   [recomendado]
//#define MODO_AWS        // WiFi -> AWS direto, sem notebook no meio

// A inclinacao medida entra tambem na regra LOCAL do modo 0? Em 1, a bancada
// acusa tombamento sozinha, sem depender da nuvem. Em 0, a inclinacao so vai
// no JSON e quem decide e a Lambda — que era o comportamento da versao
// anterior. Deixe 0 se nao quiser mexer na logica que gerou o dataset.
#define USAR_INCLINACAO_NA_REGRA 1

// Derivados dos modos acima — nao mexa.
#if defined(MODO_GATEWAY) || defined(MODO_AWS)
  #define USAR_WIFI 1
#else
  #define USAR_WIFI 0
#endif

#include <Arduino.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ArduinoJson.h>   // ArduinoJson 7.x
#include <time.h>          // gmtime_r()/strftime() e time() para o epoch real
#include <esp_system.h>    // esp_random(): gerador de hardware

#if USAR_WIFI
  #include <WiFi.h>
  #include <HTTPClient.h>
  #ifdef MODO_AWS
    #include <WiFiClientSecure.h>
  #endif
#endif

// ============================== IDENTIDADE =================================
#define DEVICE_ID    "ESP32-TE-01"
#define FAZENDA_ID   1
#define TRATOR_ID    1
#define FW_VERSAO    "3.2.1-fisico-mpu"

// ============================== MAPA DE PINOS ==============================
// Todos na fileira de pinos do lado 3V3 — a unica acessivel no encaixe
// de fileiras A e I. Veja a secao 03 do guia de montagem.
const int PIN_DHT        = 15;  // DHT22 DATA
const int PIN_OBSTACULO  = 16;  // Modulo IR OUT        (era GPIO14)
const int PIN_LED_VERM   = 2;   // LED vermelho
const int PIN_LED_AMAR   = 18;  // LED amarelo
const int PIN_LED_VERDE  = 19;  // LED verde
const int PIN_BUZZER     = 4;   // Buzzer PASSIVO
const int PIN_BOTAO_MODO = 23;  // Botao vermelho — modo
const int PIN_BOTAO_MUDO = 17;  // Botao branco — silenciar  (era GPIO27)
const int PIN_I2C_SDA    = 21;  // MPU6050 + OLED
const int PIN_I2C_SCL    = 22;  // MPU6050 + OLED

const bool OBSTACULO_ATIVO_EM_LOW = true;

// ------------------------- Buzzer: LEDC direto -----------------------------
// Ver nota 7 do cabecalho. O core 3.x mudou a API do LEDC (o pino virou a
// chave, nao o canal); as duas versoes ficam cobertas pelas funcoes abaixo.
#ifndef ESP_ARDUINO_VERSION_MAJOR
  #define ESP_ARDUINO_VERSION_MAJOR 3
#endif
const int CANAL_LEDC_BUZZER   = 0;
const int FREQ_LEDC_INICIAL   = 2000;
const int RESOLUCAO_LEDC_BITS = 8;

static inline void buzzerAttach() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttach(PIN_BUZZER, FREQ_LEDC_INICIAL, RESOLUCAO_LEDC_BITS);
#else
    ledcSetup(CANAL_LEDC_BUZZER, FREQ_LEDC_INICIAL, RESOLUCAO_LEDC_BITS);
    ledcAttachPin(PIN_BUZZER, CANAL_LEDC_BUZZER);
#endif
}

static inline void buzzerTom(unsigned int frequenciaHz) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcWriteTone(PIN_BUZZER, frequenciaHz);   // 0 = silencio
#else
    ledcWriteTone(CANAL_LEDC_BUZZER, frequenciaHz);
#endif
}

// ============================ LIMIARES DE ALERTA ===========================
const int   MAX_DISTANCIA          = 400;
const float LIMITE_TEMP_ATEN       = 33.0;
const float LIMITE_TEMP_CRIT       = 38.0;
const float LIMIAR_UMIDADE_BAIXA   = 30.0;
const float LIMIAR_UMIDADE_CRITICA = 20.0;
const float LIMITE_DIST_ATEN       = 200.0;
const float LIMITE_DIST_CRIT       = 80.0;
const float LIMIAR_IMPACTO_ATEN    = 4.0;
const float LIMIAR_IMPACTO_CRIT    = 8.0;
const float GRAVIDADE_MS2          = 9.80665;

// Zero real da magnitude, medido no boot (nota 8). Comeca no valor teorico e
// e substituido pela media medida se a calibracao der um numero plausivel.
// TUDO que calcula "desvio de aceleracao" usa esta variavel, nao a constante.
float baselineMagnitude = GRAVIDADE_MS2;
const int   AMOSTRAS_CALIBRACAO     = 50;
const int   INTERVALO_CALIBRACAO_MS = 20;
const float BASELINE_MIN_ACEITAVEL  = 8.0;
const float BASELINE_MAX_ACEITAVEL  = 12.0;

const float DISTANCIA_COM_OBSTACULO_CM = 40.0;

// Limites de VALIDADE (o dado e confiavel?) — diferentes dos limiares de
// ALERTA acima (o dado e perigoso?). Faixa fisica do DHT22 pelo datasheet.
const float DHT22_TEMP_MIN = -40.0, DHT22_TEMP_MAX = 80.0;
const float DHT22_UMID_MIN = 0.0,   DHT22_UMID_MAX = 100.0;
const unsigned long VALIDADE_LEITURA_DHT_MS = 10000;  // 4 ciclos de leitura

// Abaixo disto a magnitude nao e fisica para uma bancada parada na Terra:
// o MPU6050 parou de responder e devolveu zeros.
const float MAGNITUDE_MINIMA_VALIDA = 0.5;

// Limiares de inclinacao. O critico e o MESMO que a Lambda usa na regra de
// tombamento (>= 25 graus = Alta), para que bancada e nuvem cheguem ao mesmo
// veredito em vez de se contradizerem no semaforo. Como todos os outros
// limiares deste projeto, sao estimativas defensaveis a partir de literatura
// de seguranca agricola, nao calibracao com dados de sinistro.
const float LIMIAR_INCLINACAO_ATEN = 15.0;
const float LIMIAR_INCLINACAO_CRIT = 25.0;

// Desvio de aceleracao que corresponde a 1.0 na escala normalizada que o
// dashboard consome. 15 m/s2 mantem a mesma escala que o potenciometro
// entregava antes (ele ia de 9,81 a 25), entao as telas nao precisam mudar.
const float VIBRACAO_ESCALA_MS2 = 15.0;

// Vibracao se mede numa JANELA, nunca num instante. Nas versoes anteriores
// o firmware mandava UMA amostra do acelerometro a cada 2,5 s: sacudir a
// bancada so aparecia se a sacudida calhasse de coincidir com o instante da
// leitura, e na maior parte das vezes o numero enviado era o de repouso. Aqui
// colhemos JANELA_VIBRACAO_AMOSTRAS leituras seguidas, espacadas de
// JANELA_VIBRACAO_MS, e mandamos o PICO da magnitude na janela. 40 x 5 ms =
// 200 ms de janela, que cabe folgado dentro dos 2,5 s entre leituras.
// Efeito colateral conhecido: com a bancada parada o pico fica uns centesimos
// acima da media, porque pega o topo do ruido do sensor. Isso sobe o score de
// repouso em menos de 1 ponto percentual.
const int JANELA_VIBRACAO_AMOSTRAS = 40;
const int JANELA_VIBRACAO_MS       = 5;

const unsigned long INTERVALO_LEITURA  = 2500;  // DHT22 exige >= 2000 ms
const unsigned long INTERVALO_ENVIO    = 5000;  // rede: ver nota D no cabecalho
const unsigned long INTERVALO_OLED_MS  = 500;
const unsigned long DEBOUNCE_BOTAO_MS  = 200;
const unsigned long FILTRO_OBSTACULO_MS = 100;  // ignora piscadas do sensor IR
const unsigned long PISCA_LED_MS       = 250;

const unsigned long VALIDADE_ALERTA_NUVEM_MS = 12000;

// ------------------------- Metadados da simulacao --------------------------
const char* NOMES_MAQUINAS[] = {
    "TRATOR-MT-01", "COLHEITADEIRA-MT-02", "PULVERIZADOR-MT-03", "TRATOR-MT-04"
};
const int QTD_MAQUINAS = sizeof(NOMES_MAQUINAS) / sizeof(NOMES_MAQUINAS[0]);

const float LAT_MIN = -16.0, LAT_MAX = -9.0;
const float LON_MIN = -60.0, LON_MAX = -50.0;

const float VELOCIDADE_MPS      = 2.0;
const float METROS_POR_GRAU_LAT = 111320.0;

// ----------------------- Configuracao WiFi / HTTP --------------------------
const char* WIFI_SSID  = "SUA_REDE_2GHZ";
const char* WIFI_SENHA = "SUA_SENHA_DO_WIFI";

const char* GATEWAY_URL = "http://SEU_IP_LOCAL:8080/ingest";
const char* AWS_URL = "https://1tkm4d09m5.execute-api.us-east-1.amazonaws.com/ingest";
const char* CHAVE_INGESTAO = "SUA_CHAVE_DE_INGESTAO";

const unsigned long TIMEOUT_CONEXAO_WIFI_MS = 15000;
const unsigned long TIMEOUT_HTTP_MS         = 8000;

// =============================== ESTADO GLOBAL =============================
enum EstadoSistema { ESTADO_NORMAL, ESTADO_ATENCAO, ESTADO_CRITICO };

DHT dht(PIN_DHT, DHT22);                 // <-- DHT22 (era DHT11)

Adafruit_MPU6050 mpu;
bool mpuDisponivel = false;

const int LARGURA_OLED = 128;
const int ALTURA_OLED  = 64;
Adafruit_SSD1306 oled(LARGURA_OLED, ALTURA_OLED, &Wire, -1);
bool oledDisponivel = false;

unsigned long tempoAnteriorLeitura = 0;
unsigned long tempoAnteriorEnvio   = 0;
unsigned long tempoAnteriorOled    = 0;
int modoOperacao = 0;
EstadoSistema estadoLocal  = ESTADO_NORMAL;   // decidido pelas regras da bancada
EstadoSistema estadoNuvem  = ESTADO_NORMAL;   // decidido pela Lambda
EstadoSistema estadoAtual  = ESTADO_NORMAL;   // o pior dos dois — vai para o LED
unsigned long estadoNuvemAte = 0;
char ultimoAlertaNuvem[48] = "";

bool buzzerSilenciado = false;

bool botaoModoAnterior = HIGH, botaoMudoAnterior = HIGH;
unsigned long botaoModoUltimoClique = 0, botaoMudoUltimoClique = 0;

float ultimaTemperaturaValida = NAN;
float ultimaUmidadeValida     = NAN;
bool  leituraDhtValida        = false;
unsigned long ultimaLeituraDhtOk = 0;
int   falhasDhtSeguidas       = 0;

// Guardados para o OLED e para a funcao de motivo, sem reler sensor.
float ultimaMagnitude  = NAN;
float ultimaInclinacao = NAN;
bool  ultimoObstaculo  = false;
float ultimaDistancia  = MAX_DISTANCIA;

// Filtro do obstaculo lido fora do ciclo (nota 10a).
bool  obstaculoCandidato     = false;
unsigned long obstaculoDesde = 0;
bool  envioUrgente           = false;   // nota 10c

uint32_t idLeituraAtual = 0;
const char* maquinaAtual = nullptr;
unsigned long baseTimestampFicticio = 0;

float latitudeAtual = 0, longitudeAtual = 0;
float rumoGraus = 0;

bool  relogioSincronizado = false;
unsigned long envios = 0, falhasEnvio = 0;

// ------------------------------- Prototipos --------------------------------
float numeroAleatorioEntre(float minVal, float maxVal);
void  inicializarTrajeto();
void  avancarTrajeto();
void  inicializarOled();
void  atualizarOled();
float lerDistanciaEstimadaCm(bool &obstaculoDetectado);
float calcularInclinacaoGraus(float az, float magnitude);
void  calibrarBaseline();
EstadoSistema processarEstado(float temp, float umid, float dist,
                              float magnitude, float inclinacao);
void  consolidarEstado(unsigned long agora);
void  atualizarAtuadores(unsigned long agora);
const char* nomeEstado(EstadoSistema estado);
const char* motivoEstado();
void  publicarLeituraSerial(unsigned long agora, float distancia, bool obstaculo,
                            float ax, float ay, float az, float magnitude,
                            float inclinacao);
#if USAR_WIFI
void  conectarWiFi();
void  sincronizarRelogio();
String montarJsonNuvem(float magnitude, float inclinacao, bool obstaculo);
void  enviarParaNuvem(const String &json);
void  aplicarRespostaDaNuvem(const String &corpo, unsigned long agora);
#endif

// ================================== SETUP ==================================
void setup() {
    Serial.begin(115200);
    delay(200);

    pinMode(PIN_OBSTACULO,  INPUT_PULLUP);
    pinMode(PIN_LED_VERM,   OUTPUT);
    pinMode(PIN_LED_AMAR,   OUTPUT);
    pinMode(PIN_LED_VERDE,  OUTPUT);
    buzzerAttach();                 // nota 7: LEDC direto, sem tone()
    pinMode(PIN_BOTAO_MODO, INPUT_PULLUP);
    pinMode(PIN_BOTAO_MUDO, INPUT_PULLUP);

    dht.begin();

    // Um unico barramento para os dois dispositivos I2C.
    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);

    mpuDisponivel = mpu.begin(0x68) || mpu.begin(0x69);
    if (mpuDisponivel) {
        mpu.setAccelerometerRange(MPU6050_RANGE_8_G);
        mpu.setGyroRange(MPU6050_RANGE_500_DEG);
        mpu.setFilterBandwidth(MPU6050_BAND_21_HZ);
        calibrarBaseline();          // nota 8: bancada precisa estar parada
    } else {
        Serial.println("{\"aviso\":\"MPU6050 nao respondeu no boot\"}");
    }

    inicializarOled();

    randomSeed(esp_random());
    maquinaAtual = NOMES_MAQUINAS[random(0, QTD_MAQUINAS)];

    const unsigned long AGORA_REAL_UNIX = 1787507840UL; // 2026-08-23 17:57:20 UTC
    baseTimestampFicticio = AGORA_REAL_UNIX + random(-3600, 3601);

    Serial.printf("{\"boot\":\"ok\",\"device_id\":\"%s\",\"maquina_escolhida\":\"%s\","
                  "\"fw\":\"%s\",\"mpu\":%s,\"oled\":%s,\"baseline_ms2\":%.3f,"
                  "\"base_timestamp\":%lu}\n",
                  DEVICE_ID, maquinaAtual, FW_VERSAO,
                  mpuDisponivel ? "true" : "false",
                  oledDisponivel ? "true" : "false",
                  baselineMagnitude,
                  baseTimestampFicticio);

    inicializarTrajeto();

#if USAR_WIFI
    conectarWiFi();
    sincronizarRelogio();
  #ifdef MODO_GATEWAY
    Serial.printf("{\"destino\":\"gateway\",\"url\":\"%s\"}\n", GATEWAY_URL);
  #else
    Serial.printf("{\"destino\":\"aws\",\"url\":\"%s\"}\n", AWS_URL);
  #endif
#else
    Serial.println("{\"destino\":\"serial\"}");
#endif

    Serial.println("{\"status\":\"inicializado\"}");
}

// ============================ FUNCOES DE APOIO =============================
float numeroAleatorioEntre(float minVal, float maxVal) {
    return minVal + (random(0, 10001) / 10000.0) * (maxVal - minVal);
}

void inicializarTrajeto() {
    latitudeAtual  = numeroAleatorioEntre(LAT_MIN, LAT_MAX);
    longitudeAtual = numeroAleatorioEntre(LON_MIN, LON_MAX);
    rumoGraus      = numeroAleatorioEntre(0, 360);
}

void avancarTrajeto() {
    rumoGraus += numeroAleatorioEntre(-15.0, 15.0);
    if (rumoGraus < 0)     rumoGraus += 360;
    if (rumoGraus >= 360)  rumoGraus -= 360;

    float distanciaM = VELOCIDADE_MPS * (INTERVALO_LEITURA / 1000.0);
    float rumoRad    = radians(rumoGraus);

    float metrosPorGrauLon = METROS_POR_GRAU_LAT * cos(radians(latitudeAtual));
    latitudeAtual  += (distanciaM * cos(rumoRad)) / METROS_POR_GRAU_LAT;
    longitudeAtual += (distanciaM * sin(rumoRad)) / metrosPorGrauLon;

    if (latitudeAtual < LAT_MIN || latitudeAtual > LAT_MAX) {
        latitudeAtual = constrain(latitudeAtual, LAT_MIN, LAT_MAX);
        rumoGraus = 180 - rumoGraus;
    }
    if (longitudeAtual < LON_MIN || longitudeAtual > LON_MAX) {
        longitudeAtual = constrain(longitudeAtual, LON_MIN, LON_MAX);
        rumoGraus = -rumoGraus;
    }
    if (rumoGraus < 0)    rumoGraus += 360;
    if (rumoGraus >= 360) rumoGraus -= 360;
}

// O OLED e opcional: se nao responder, o firmware segue publicando normalmente.
void inicializarOled() {
    if (oled.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
        oledDisponivel = true;
    } else if (oled.begin(SSD1306_SWITCHCAPVCC, 0x3D)) {
        oledDisponivel = true;
    } else {
        Serial.println("{\"aviso\":\"OLED nao respondeu no I2C (0x3C/0x3D)\"}");
        return;
    }
    oled.clearDisplay();
    oled.setTextColor(SSD1306_WHITE);
    oled.setTextSize(1);
    oled.setCursor(0, 0);
    oled.println("SOMPO CHALLENGE");
    oled.println("TROPA DE ELITE");
    oled.display();
}

// O display mostra o ESTADO e o MOTIVO. E o motivo que cumpre a US2: o
// operador precisa saber o que fazer, e "CRITICO" sozinho nao diz nada.
void atualizarOled() {
    if (!oledDisponivel) return;

    oled.clearDisplay();
    oled.setTextSize(2);
    oled.setCursor(0, 0);
    oled.println(nomeEstado(estadoAtual));

    oled.setTextSize(1);
    oled.setCursor(0, 20);
    oled.printf("%s\n", motivoEstado());

    oled.setCursor(0, 34);
    if (leituraDhtValida) oled.printf("T:%.1fC UR:%.0f%%\n", ultimaTemperaturaValida, ultimaUmidadeValida);
    else                  oled.println("T:--   UR:--");

    oled.setCursor(0, 44);
    if (mpuDisponivel) oled.printf("Vib:%.1f  Inc:%.0f\n", ultimaMagnitude, ultimaInclinacao);
    else               oled.println("MPU6050 ausente");

    oled.setCursor(0, 54);
#if USAR_WIFI
    oled.printf("M:%d %s %s", modoOperacao,
                WiFi.status() == WL_CONNECTED ? "net" : "---",
                buzzerSilenciado ? "MUDO" : "");
#else
    oled.printf("M:%d serial %s", modoOperacao, buzzerSilenciado ? "MUDO" : "");
#endif
    oled.display();
}

float lerDistanciaEstimadaCm(bool &obstaculoDetectado) {
    int nivel = digitalRead(PIN_OBSTACULO);
    obstaculoDetectado = OBSTACULO_ATIVO_EM_LOW ? (nivel == LOW) : (nivel == HIGH);
    return obstaculoDetectado ? DISTANCIA_COM_OBSTACULO_CM : (float)MAX_DISTANCIA;
}

// Angulo entre o eixo Z da placa e a vertical, em graus. Com a bancada
// deitada da ~0; de lado, ~90. Usa |az| para que o resultado fique em 0-90
// independente de o modulo estar montado para cima ou para baixo.
//
// Limitacao honesta: so vale com a maquina parada ou em velocidade constante.
// Sob aceleracao forte o vetor medido nao e so a gravidade, e o angulo sai
// contaminado — razao a mais para os limiares serem folgados.
float calcularInclinacaoGraus(float az, float magnitude) {
    if (!mpuDisponivel || isnan(magnitude) || magnitude < MAGNITUDE_MINIMA_VALIDA) return NAN;
    float cosTheta = constrain(fabs(az) / magnitude, 0.0f, 1.0f);
    return degrees(acos(cosTheta));
}

// Mede o zero da magnitude com a bancada parada. Ver nota 8 do cabecalho.
// Nao e calibracao de laboratorio: e so remover o vies constante de escala
// deste exemplar, para que "parado" signifique vibracao zero no dashboard.
void calibrarBaseline() {
    float soma = 0;
    for (int i = 0; i < AMOSTRAS_CALIBRACAO; i++) {
        sensors_event_t a, g, t;
        mpu.getEvent(&a, &g, &t);
        soma += sqrt(a.acceleration.x * a.acceleration.x +
                     a.acceleration.y * a.acceleration.y +
                     a.acceleration.z * a.acceleration.z);
        delay(INTERVALO_CALIBRACAO_MS);
    }
    float media = soma / (float)AMOSTRAS_CALIBRACAO;

    if (media >= BASELINE_MIN_ACEITAVEL && media <= BASELINE_MAX_ACEITAVEL) {
        baselineMagnitude = media;
    } else {
        // Fora da faixa plausivel: provavelmente a bancada se mexeu durante a
        // medicao. Melhor o valor teorico do que um zero errado.
        Serial.printf("{\"aviso\":\"calibracao descartada\",\"media_medida\":%.3f,"
                      "\"usando\":%.5f}\n", media, GRAVIDADE_MS2);
        baselineMagnitude = GRAVIDADE_MS2;
    }
}

// ================================== LOOP ===================================
void loop() {
    unsigned long agora = millis();

    // --- Botao vermelho (GPIO23): alterna modo 0 -> 1 -> 2 -> 0 ---
    bool botaoModo = digitalRead(PIN_BOTAO_MODO);
    if (botaoModo == LOW && botaoModoAnterior == HIGH &&
        (agora - botaoModoUltimoClique) > DEBOUNCE_BOTAO_MS) {
        modoOperacao = (modoOperacao + 1) % 3;
        botaoModoUltimoClique = agora;
    }
    botaoModoAnterior = botaoModo;

    // --- Botao branco (GPIO17): liga/desliga o buzzer ---
    bool botaoMudo = digitalRead(PIN_BOTAO_MUDO);
    if (botaoMudo == LOW && botaoMudoAnterior == HIGH &&
        (agora - botaoMudoUltimoClique) > DEBOUNCE_BOTAO_MS) {
        buzzerSilenciado = !buzzerSilenciado;
        botaoMudoUltimoClique = agora;
    }
    botaoMudoAnterior = botaoMudo;

    // --- Obstaculo: lido a cada volta, nao so no ciclo de 2,5 s (nota 10a) ---
    // O sensor IR e um pino digital: ler e barato. So aceita a mudanca depois
    // de FILTRO_OBSTACULO_MS estavel, para uma piscada nao fazer o buzzer bipar.
    bool obstaculoLido = false;
    float distanciaLida = lerDistanciaEstimadaCm(obstaculoLido);
    if (obstaculoLido != obstaculoCandidato) {
        obstaculoCandidato = obstaculoLido;
        obstaculoDesde     = agora;
    } else if (obstaculoLido != ultimoObstaculo &&
               (agora - obstaculoDesde) >= FILTRO_OBSTACULO_MS) {
        ultimoObstaculo = obstaculoLido;
        ultimaDistancia = distanciaLida;
        estadoLocal = processarEstado(ultimaTemperaturaValida, ultimaUmidadeValida,
                                      ultimaDistancia, ultimaMagnitude, ultimaInclinacao);
        envioUrgente = true;
    }

    // --- Ciclo de leitura ---
    if (agora - tempoAnteriorLeitura >= INTERVALO_LEITURA) {
        tempoAnteriorLeitura = agora;

        avancarTrajeto();

        // --- DHT22: falha de leitura + faixa fisica + dado vencido ---
        float temperatura = dht.readTemperature();
        float umidade     = dht.readHumidity();
        bool lida      = !(isnan(temperatura) || isnan(umidade));
        bool plausivel = lida &&
            temperatura >= DHT22_TEMP_MIN && temperatura <= DHT22_TEMP_MAX &&
            umidade     >= DHT22_UMID_MIN && umidade     <= DHT22_UMID_MAX;
        leituraDhtValida = plausivel;

        if (plausivel) {
            ultimaTemperaturaValida = temperatura;
            ultimaUmidadeValida     = umidade;
            ultimaLeituraDhtOk      = agora;
            falhasDhtSeguidas       = 0;
        } else {
            falhasDhtSeguidas++;
            Serial.printf("{\"erro\":\"dht22\",\"motivo\":\"%s\",\"falhas_seguidas\":%d}\n",
                          lida ? "fora_da_faixa" : "sem_resposta", falhasDhtSeguidas);
            // dado velho demais deixa de ser enviado como se fosse atual
            if (agora - ultimaLeituraDhtOk > VALIDADE_LEITURA_DHT_MS) {
                ultimaTemperaturaValida = NAN;
                ultimaUmidadeValida     = NAN;
            }
        }

        bool obstaculo = false;
        float distancia = lerDistanciaEstimadaCm(obstaculo);

        // Aceleracao REAL. Nada aqui e inventado: os tres eixos vem do sensor.
        // A magnitude enviada e o PICO de uma janela de 200 ms (ver as
        // constantes JANELA_VIBRACAO_*). Os tres eixos usados para calcular a
        // inclinacao vem da PRIMEIRA amostra da janela, que e a mais estavel:
        // orientacao se le parado, vibracao se le no pico.
        float ax = 0, ay = 0, az = 0;
        float magnitude = NAN;
        if (mpuDisponivel) {
            sensors_event_t a, g, temp_mpu;
            float pico = 0;
            for (int i = 0; i < JANELA_VIBRACAO_AMOSTRAS; i++) {
                mpu.getEvent(&a, &g, &temp_mpu);
                float m = sqrt(a.acceleration.x * a.acceleration.x +
                               a.acceleration.y * a.acceleration.y +
                               a.acceleration.z * a.acceleration.z);
                if (m > pico) pico = m;
                if (i == 0) {
                    ax = a.acceleration.x;
                    ay = a.acceleration.y;
                    az = a.acceleration.z;
                }
                delay(JANELA_VIBRACAO_MS);
            }
            if (pico < MAGNITUDE_MINIMA_VALIDA) {
                // Janela inteira com ~0: o sensor nao esta mais respondendo.
                Serial.println("{\"erro\":\"mpu6050\",\"motivo\":\"leitura_zerada\"}");
                ax = ay = az = 0;
            } else {
                magnitude = pico;
            }
        }
        float inclinacao = calcularInclinacaoGraus(az, magnitude);

        ultimaMagnitude  = magnitude;
        ultimaInclinacao = inclinacao;
        ultimoObstaculo  = obstaculo;
        ultimaDistancia  = distancia;
        obstaculoCandidato = obstaculo;

        estadoLocal = processarEstado(ultimaTemperaturaValida, ultimaUmidadeValida,
                                      distancia, magnitude, inclinacao);
        consolidarEstado(agora);

        publicarLeituraSerial(agora, distancia, obstaculo, ax, ay, az, magnitude, inclinacao);

#if USAR_WIFI
        if (envioUrgente || agora - tempoAnteriorEnvio >= INTERVALO_ENVIO) {
            tempoAnteriorEnvio = agora;
            envioUrgente = false;
            enviarParaNuvem(montarJsonNuvem(magnitude, inclinacao, obstaculo));
        }
#endif
    }

    consolidarEstado(agora);      // deixa o alerta da nuvem expirar na hora certa
    atualizarAtuadores(agora);

    if (agora - tempoAnteriorOled >= INTERVALO_OLED_MS) {
        tempoAnteriorOled = agora;
        atualizarOled();
    }
}

// ========================= LOGICA DE DECISAO DE RISCO ======================
// Os limiares de temperatura, umidade, distancia e impacto sao os mesmos de
// sempre. A unica regra nova e a de inclinacao, e ela pode ser desligada em
// USAR_INCLINACAO_NA_REGRA (secao 1).
EstadoSistema processarEstado(float temp, float umid, float dist,
                              float magnitude, float inclinacao) {
    if (modoOperacao == 0) {
        bool calorAtencao   = temp >= LIMITE_TEMP_ATEN;
        bool calorCritico   = temp >= LIMITE_TEMP_CRIT;
        bool umidadeBaixa   = !isnan(umid) && umid < LIMIAR_UMIDADE_BAIXA;
        bool umidadeCritica = !isnan(umid) && umid < LIMIAR_UMIDADE_CRITICA;

        float desvioG = isnan(magnitude) ? 0 : fabs(magnitude - baselineMagnitude);
        bool impactoAtencao = desvioG >= LIMIAR_IMPACTO_ATEN;
        bool impactoCritico = desvioG >= LIMIAR_IMPACTO_CRIT;

#if USAR_INCLINACAO_NA_REGRA
        bool inclinAtencao = !isnan(inclinacao) && inclinacao >= LIMIAR_INCLINACAO_ATEN;
        bool inclinCritica = !isnan(inclinacao) && inclinacao >= LIMIAR_INCLINACAO_CRIT;
#else
        (void)inclinacao;
        bool inclinAtencao = false, inclinCritica = false;
#endif

        if (calorCritico || umidadeCritica || impactoCritico || inclinCritica
            || dist <= LIMITE_DIST_CRIT || (calorAtencao && umidadeBaixa)) {
            return ESTADO_CRITICO;
        }
        if (calorAtencao || umidadeBaixa || impactoAtencao || inclinAtencao
            || dist <= LIMITE_DIST_ATEN) {
            return ESTADO_ATENCAO;
        }
        return ESTADO_NORMAL;
    }
    if (modoOperacao == 1) {
        if (dist <= LIMITE_DIST_CRIT) return ESTADO_CRITICO;
        if (dist <= LIMITE_DIST_ATEN) return ESTADO_ATENCAO;
        return ESTADO_NORMAL;
    }
    return ESTADO_NORMAL;
}

void consolidarEstado(unsigned long agora) {
    if (estadoNuvem != ESTADO_NORMAL && agora > estadoNuvemAte) {
        estadoNuvem = ESTADO_NORMAL;
        ultimoAlertaNuvem[0] = '\0';
    }
    estadoAtual = (estadoNuvem > estadoLocal) ? estadoNuvem : estadoLocal;
}

// Qual variavel levou o semaforo ao estado atual. E o texto que vai para o
// OLED, e o que transforma o display de enfeite em alerta acionavel.
const char* motivoEstado() {
    if (estadoAtual == ESTADO_NORMAL) return "tudo normal";
    if (modoOperacao == 2)            return "modo teste";
    if (estadoNuvem > estadoLocal && ultimoAlertaNuvem[0]) return ultimoAlertaNuvem;
    if (ultimoObstaculo)              return "obstaculo a frente";
    if (!isnan(ultimaInclinacao) && ultimaInclinacao >= LIMIAR_INCLINACAO_ATEN)
                                      return "inclinacao alta";
    if (!isnan(ultimaMagnitude) &&
        fabs(ultimaMagnitude - baselineMagnitude) >= LIMIAR_IMPACTO_ATEN)
                                      return "impacto/vibracao";
    if (!isnan(ultimaTemperaturaValida) && ultimaTemperaturaValida >= LIMITE_TEMP_ATEN)
                                      return "calor excessivo";
    if (!isnan(ultimaUmidadeValida) && ultimaUmidadeValida < LIMIAR_UMIDADE_BAIXA)
                                      return "ar muito seco";
    return "verifique a maquina";
}

// ============================== ATUADORES ==================================
unsigned int buzzerFrequenciaAtual = 0;

void tocarSeMudou(unsigned int frequenciaHz) {
    if (buzzerSilenciado) frequenciaHz = 0;
    if (frequenciaHz == buzzerFrequenciaAtual) return;
    buzzerTom(frequenciaHz);          // 0 = silencio; sem tone()/noTone()
    buzzerFrequenciaAtual = frequenciaHz;
}

void atualizarAtuadores(unsigned long agora) {
    bool piscaLento = ((agora / PISCA_LED_MS) % 2) == 0;

    switch (estadoAtual) {
        case ESTADO_CRITICO:
            digitalWrite(PIN_LED_VERM,  HIGH);
            digitalWrite(PIN_LED_AMAR,  LOW);
            digitalWrite(PIN_LED_VERDE, LOW);
            tocarSeMudou(2000);
            break;

        case ESTADO_ATENCAO:
            digitalWrite(PIN_LED_VERM,  LOW);
            digitalWrite(PIN_LED_AMAR,  piscaLento ? HIGH : LOW);
            digitalWrite(PIN_LED_VERDE, LOW);
            tocarSeMudou(1000);
            break;

        default:
            digitalWrite(PIN_LED_VERM,  LOW);
            digitalWrite(PIN_LED_AMAR,  LOW);
            digitalWrite(PIN_LED_VERDE, HIGH);
            tocarSeMudou(0);
            break;
    }
}

const char* nomeEstado(EstadoSistema estado) {
    if (estado == ESTADO_CRITICO) return "CRITICO";
    if (estado == ESTADO_ATENCAO) return "ATENCAO";
    return "NORMAL";
}

// ============================ REDE (opcional) ==============================
#if USAR_WIFI
void conectarWiFi() {
    if (WiFi.status() == WL_CONNECTED) return;

    Serial.println("{\"evento_wifi\":\"conectando\"}");
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    WiFi.begin(WIFI_SSID, WIFI_SENHA);

    unsigned long inicioTentativa = millis();
    while (WiFi.status() != WL_CONNECTED &&
           (millis() - inicioTentativa) < TIMEOUT_CONEXAO_WIFI_MS) {
        delay(250);
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("{\"evento_wifi\":\"conectado\",\"ip\":\"%s\",\"rssi\":%d}\n",
                      WiFi.localIP().toString().c_str(), WiFi.RSSI());
    } else {
        Serial.println("{\"evento_wifi\":\"falha_ao_conectar\"}");
    }
}

void sincronizarRelogio() {
    if (WiFi.status() != WL_CONNECTED) return;
    configTime(0, 0, "pool.ntp.org", "time.nist.gov");
    unsigned long inicio = millis();
    while (time(nullptr) < 1700000000UL && (millis() - inicio) < 6000) delay(200);
    relogioSincronizado = time(nullptr) > 1700000000UL;
    Serial.printf("{\"evento_ntp\":\"%s\"}\n",
                  relogioSincronizado ? "sincronizado" : "sem_resposta");
}

// --------------------------------------------------------------------------
// O JSON que a NUVEM espera. Formato em docs/CONTRATO_DE_DADOS.md.
// O CONTRATO NAO MUDOU: os mesmos campos, com os mesmos nomes e as mesmas
// escalas. O que mudou e a procedencia de dois deles, que passaram de
// derivados do potenciometro para medidos pelo acelerometro.
// --------------------------------------------------------------------------
String montarJsonNuvem(float magnitude, float inclinacao, bool obstaculo) {
    JsonDocument doc;

    doc["device_id"]  = DEVICE_ID;
    doc["fazenda_id"] = FAZENDA_ID;
    doc["trator_id"]  = TRATOR_ID;
    doc["fw"]         = FW_VERSAO;
    doc["rssi"]       = WiFi.RSSI();

    if (relogioSincronizado) doc["ts"] = (long) time(nullptr);

    JsonObject leituras = doc["leituras"].to<JsonObject>();

    if (!isnan(ultimaTemperaturaValida)) {
        leituras["temperatura_c"] = round(ultimaTemperaturaValida * 10) / 10.0;
        leituras["umidade_pct"]   = round(ultimaUmidadeValida     * 10) / 10.0;
    }

    // Terceira feature do modelo, na mesma escala do treino (m/s2) — agora
    // medida. Se o MPU nao respondeu, o campo nao vai: o pipeline trata
    // ausencia (imputa a mediana) melhor do que trata um valor inventado.
    if (!isnan(magnitude)) {
        leituras["vibracao_magnitude"] = round(magnitude * 100) / 100.0;

        // Versao normalizada 0-1 que o dashboard usa para estimar velocidade e
        // status do trator. A escala foi escolhida para bater com a que o
        // potenciometro entregava antes, entao as telas nao precisam mudar.
        float desvio = fabs(magnitude - baselineMagnitude);
        float vibracaoNorm = constrain(desvio / VIBRACAO_ESCALA_MS2, 0.0f, 1.0f);
        leituras["vibracao"] = round(vibracaoNorm * 1000) / 1000.0;
    }

    // Entra na regra de tombamento da nuvem (>= 25 graus = alerta Alta).
    // Antes era o giro do potenciometro vezes 45; agora e o angulo real.
    if (!isnan(inclinacao)) {
        leituras["inclinacao_graus"] = round(inclinacao * 10) / 10.0;
    }

    leituras["obstaculo"] = obstaculo;

    JsonObject gps = doc["gps"].to<JsonObject>();
    gps["lat"] = round(latitudeAtual  * 10000) / 10000.0;
    gps["lon"] = round(longitudeAtual * 10000) / 10000.0;

    String saida;
    serializeJson(doc, saida);
    return saida;
}

void enviarParaNuvem(const String &json) {
    if (WiFi.status() != WL_CONNECTED) {
        conectarWiFi();
        if (WiFi.status() != WL_CONNECTED) {
            Serial.println("{\"evento_http\":\"pulado_sem_wifi\"}");
            return;
        }
    }

    HTTPClient http;
    bool abriu = false;

#ifdef MODO_GATEWAY
    abriu = http.begin(GATEWAY_URL);
#else
    static WiFiClientSecure clienteSeguro;
    clienteSeguro.setInsecure();
    abriu = http.begin(clienteSeguro, AWS_URL);
#endif

    if (!abriu) {
        Serial.println("{\"evento_http\":\"falha_ao_abrir_conexao\"}");
        return;
    }

    http.setTimeout(TIMEOUT_HTTP_MS);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("x-api-key", CHAVE_INGESTAO);

    int codigo = http.POST(json);

    if (codigo > 0) {
        String corpo = http.getString();
        envios++;
        Serial.printf("{\"evento_http\":\"enviado\",\"codigo\":%d,\"envios\":%lu,"
                      "\"falhas\":%lu,\"heap_livre\":%lu}\n",
                      codigo, envios, falhasEnvio, (unsigned long) ESP.getFreeHeap());
        if (codigo == 200 || codigo == 201) {
            aplicarRespostaDaNuvem(corpo, millis());
        } else if (codigo == 401) {
            Serial.println("{\"evento_http\":\"chave_recusada\",\"dica\":\"CHAVE_INGESTAO "
                           "precisa ser igual a 'chave do ESP32' de cloud/ENDERECOS.txt\"}");
        } else if (codigo == 403) {
            Serial.println("{\"evento_http\":\"proibido\",\"dica\":\"a rota /ingest nao pode "
                           "ter autorizador JWT no API Gateway\"}");
        }
    } else {
        falhasEnvio++;
        Serial.printf("{\"evento_http\":\"falha\",\"erro\":\"%s\",\"falhas\":%lu,"
                      "\"heap_livre\":%lu}\n",
                      http.errorToString(codigo).c_str(), falhasEnvio,
                      (unsigned long) ESP.getFreeHeap());
    }
    http.end();
}

void aplicarRespostaDaNuvem(const String &corpo, unsigned long agora) {
    JsonDocument doc;
    if (deserializeJson(doc, corpo)) return;      // resposta invalida: ignora

    EstadoSistema novo = ESTADO_NORMAL;
    const char* pior = "";

    JsonArray alertas = doc["alertas"].as<JsonArray>();
    for (JsonObject a : alertas) {
        const char* nivel = a["nivel"] | "";
        const char* tipo  = a["tipo"]  | "";
        if (!strcmp(nivel, "Alta")) {
            novo = ESTADO_CRITICO;
            pior = tipo;
            break;
        }
        if ((!strcmp(nivel, "Media") || !strcmp(nivel, "Média")) && novo == ESTADO_NORMAL) {
            novo = ESTADO_ATENCAO;
            pior = tipo;
        }
    }

    if (novo != ESTADO_NORMAL) {
        estadoNuvem    = novo;
        estadoNuvemAte = agora + VALIDADE_ALERTA_NUVEM_MS;
        strncpy(ultimoAlertaNuvem, pior, sizeof(ultimoAlertaNuvem) - 1);
        ultimoAlertaNuvem[sizeof(ultimoAlertaNuvem) - 1] = '\0';

        int score = doc["risco"]["score"] | -1;
        Serial.printf("{\"alerta_da_nuvem\":\"%s\",\"nivel\":\"%s\",\"score_modelo\":%d}\n",
                      pior, nomeEstado(novo), score);
    } else if (doc["alertas"].is<JsonArray>() && estadoNuvem != ESTADO_NORMAL) {
        // Nota 10b: a nuvem avaliou a leitura nova e nao viu risco. O alerta
        // anterior dela deixa de valer agora, sem esperar os 12 s. Se a
        // resposta nem trouxer a lista "alertas", nada muda (nao da para
        // concluir que o risco passou).
        estadoNuvem = ESTADO_NORMAL;
        ultimoAlertaNuvem[0] = '\0';
        Serial.println("{\"alerta_da_nuvem\":\"encerrado\"}");
    }

    consolidarEstado(agora);
}
#endif  // USAR_WIFI

// =========================== PUBLICACAO DO JSON ============================
// Formato ORIGINAL, o mesmo do Wokwi. O notebook de ML le daqui e nao precisa
// de ajuste nenhum. As chaves de auditoria (estado_local / estado_nuvem /
// alerta_nuvem) continuam, e entrou "inclinacao_graus", que o notebook ignora.
void publicarLeituraSerial(unsigned long agora, float distancia, bool obstaculo,
                           float ax, float ay, float az, float magnitude,
                           float inclinacao) {
    JsonDocument doc;

    doc["id_leitura"] = ++idLeituraAtual;
    doc["maquina"]    = maquinaAtual;

    time_t timestampFicticio = (time_t)(baseTimestampFicticio + (agora / 1000UL));
    struct tm infoTempo;
    gmtime_r(&timestampFicticio, &infoTempo);
    char bufTimestamp[25];
    strftime(bufTimestamp, sizeof(bufTimestamp), "%Y-%m-%dT%H:%M:%SZ", &infoTempo);
    doc["timestamp"] = bufTimestamp;

    JsonObject localizacao = doc["localizacao"].to<JsonObject>();
    localizacao["latitude"]  = round(latitudeAtual  * 10000) / 10000.0;
    localizacao["longitude"] = round(longitudeAtual * 10000) / 10000.0;

    doc["tempo_ms"]      = agora;
    doc["modo_operacao"] = modoOperacao;

    if (!isnan(ultimaTemperaturaValida)) {
        doc["temperatura_c"] = round(ultimaTemperaturaValida * 10) / 10.0;
        doc["umidade_pct"]   = round(ultimaUmidadeValida     * 10) / 10.0;
    } else {
        doc["temperatura_c"] = nullptr;
        doc["umidade_pct"]   = nullptr;
    }
    doc["leitura_dht_valida"] = leituraDhtValida;

    doc["distancia_cm"]       = round(distancia * 10) / 10.0;
    doc["distancia_estimada"] = true;
    doc["obstaculo"]          = obstaculo;
    doc["status"]             = nomeEstado(estadoAtual);

    doc["estado_local"] = nomeEstado(estadoLocal);
    doc["estado_nuvem"] = nomeEstado(estadoNuvem);
    if (ultimoAlertaNuvem[0]) doc["alerta_nuvem"] = ultimoAlertaNuvem;

    // Sem leitura valida do MPU, os eixos vao como null — e nao como 0, que
    // pareceria uma medicao real de "aceleracao nula".
    JsonObject aceleracao = doc["aceleracao"].to<JsonObject>();
    if (isnan(magnitude)) {
        aceleracao["x"] = nullptr;
        aceleracao["y"] = nullptr;
        aceleracao["z"] = nullptr;
        aceleracao["magnitude"] = nullptr;
    } else {
        aceleracao["x"] = round(ax * 100) / 100.0;
        aceleracao["y"] = round(ay * 100) / 100.0;
        aceleracao["z"] = round(az * 100) / 100.0;
        aceleracao["magnitude"] = round(magnitude * 100) / 100.0;
    }

    // Novo: o angulo medido. O notebook ignora; o relatorio agradece.
    if (isnan(inclinacao)) doc["inclinacao_graus"] = nullptr;
    else                   doc["inclinacao_graus"] = round(inclinacao * 10) / 10.0;

    // Agora dizem a verdade: a aceleracao vem de sensor, nao de potenciometro.
    doc["aceleracao_simulada"] = false;
    doc["mpu_disponivel"]      = mpuDisponivel;

    if (doc.overflowed()) {
        Serial.printf("{\"erro\":\"leitura_descartada\",\"motivo\":\"sem_memoria\","
                      "\"heap_livre\":%lu,\"id_leitura\":%lu}\n",
                      (unsigned long) ESP.getFreeHeap(), (unsigned long) idLeituraAtual);
        return;
    }

    String saida;
    serializeJson(doc, saida);
    Serial.println(saida);
}