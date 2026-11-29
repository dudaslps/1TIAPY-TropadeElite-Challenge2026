# Gateway — recebendo o ESP32 no notebook ou no celular

O gateway é a peça entre o ESP32 e a nuvem. Ele existe por três motivos
concretos, e vale a pena saber quais são para decidir se você precisa dele:

1. **Buffer.** Se a internet cair, o ESP32 (que tem 320 KB de RAM) perde a
   leitura. O gateway guarda numa fila SQLite e reenvia quando voltar.
2. **TLS.** HTTPS no ESP32 funciona, mas consome memória e às vezes falha em
   handshake. Com o gateway, o ESP fala HTTP simples na rede local e quem
   negocia o TLS com a AWS é o notebook.
3. **Tradução.** Se um sensor mudar de formato, você conserta em Python em vez
   de recompilar e regravar o firmware.

Se nada disso te preocupa, o ESP pode falar direto com a AWS (`MODO_AWS` no
firmware). O sistema aceita os dois — o contrato é o mesmo.

---

## Opção A — Notebook (recomendado)

```bash
cd gateway
pip install -r requirements.txt
cp .env.example .env        # edite AWS_INGEST_URL e INGEST_API_KEY
python gateway.py
```

Descubra o IP do notebook na rede e coloque no firmware:

```bash
# Windows
ipconfig            # procure "Endereço IPv4" do adaptador Wi-Fi
# Mac
ipconfig getifaddr en0
# Linux
hostname -I | awk '{print $1}'
```

```cpp
#define GATEWAY_URL "http://192.168.1.10:8080/ingest"   // o IP que apareceu
```

**Libere a porta 8080 no firewall** — é aqui que 9 em cada 10 pessoas travam:

- Windows: Painel de Controle → Firewall do Windows Defender → Configurações
  avançadas → Regras de Entrada → Nova Regra → Porta → TCP 8080 → Permitir.
  Ou, no PowerShell como administrador:
  ```powershell
  New-NetFirewallRule -DisplayName "Gateway SOMPO" -Direction Inbound `
    -Protocol TCP -LocalPort 8080 -Action Allow
  ```
- Mac: Ajustes → Rede → Firewall → Opções → permitir conexões de entrada para o Python.

Teste do próprio notebook e depois de outro aparelho na mesma rede:
```bash
curl -X POST http://192.168.1.10:8080/ingest \
  -H "content-type: application/json" -H "x-api-key: troque-esta-chave" \
  -d '{"device_id":"TESTE","fazenda_id":1,"trator_id":1,
       "leituras":{"temperatura_c":30,"umidade_pct":50,"vibracao":0.7}}'
```

Painel ao vivo: `http://localhost:8080/painel`

### Modo USB — quando o Wi-Fi do ESP não coopera

Funciona **sem rede nenhuma no ESP32**: ele imprime o JSON no Serial e o
gateway lê pela porta USB.

```bash
python gateway.py --serial COM3          # Windows
python gateway.py --serial /dev/ttyUSB0  # Linux
python gateway.py --serial /dev/cu.SLAB_USBtoUART   # Mac (driver CP210x)
```
No firmware, deixe `#define MODO_SERIAL` e comente os outros dois.

Feche o Monitor Serial do VSCode/Arduino antes — dois programas não abrem a
mesma porta ao mesmo tempo (é o erro "Access is denied"/"Resource busy").

### Rodando como serviço (para não depender do terminal aberto)

Windows, com o Agendador de Tarefas: ação "Iniciar programa",
programa `C:\caminho\.venv\Scripts\python.exe`, argumento `gateway.py`,
"iniciar em" a pasta `gateway`, gatilho "ao fazer logon".

---

## Opção B — Celular

### B1. Celular só como roteador (o mais simples e o que eu faria)

Ligue o roteador Wi-Fi do celular, conecte **o ESP32 e o notebook** nele, e rode
o gateway no notebook normalmente. Isso resolve o caso "a rede da faculdade
bloqueia dispositivos" ou "estou apresentando e não tem Wi-Fi confiável".

⚠️ O hotspot do Android costuma subir só em **5 GHz** nos aparelhos novos, e o
**ESP32 só enxerga 2,4 GHz**. Em Configurações → Ponto de acesso → Banda AP,
escolha **2,4 GHz**. Se essa opção não existir, ative "Estender compatibilidade"
ou use o hotspot do iPhone com "Maximizar compatibilidade" ligado.

O IP do notebook no hotspot muda (costuma ser `192.168.43.x` no Android).
Rode `ipconfig` de novo depois de conectar e atualize o `GATEWAY_URL`.

### B2. Gateway rodando no próprio celular (Android + Termux)

```bash
# no Termux (baixe pelo F-Droid; a versão da Play Store está defasada)
pkg update && pkg install python
pip install flask requests python-dotenv
# copie a pasta gateway/ para o celular (Termux acessa ~/storage/downloads)
termux-setup-storage
cd ~/storage/downloads/gateway
python gateway.py
```
O IP do celular no hotspot é normalmente `192.168.43.1`.
Deixe a tela ligada ou o Android mata o processo: `termux-wake-lock`.

### B3. Sem gateway nenhum — ESP direto na AWS

Descomente `#define MODO_AWS` no firmware, preencha `AWS_URL` e
`INGEST_API_KEY`. Menos peças, mas sem buffer: leitura enviada com a internet
caída é leitura perdida.

---

## Como saber onde está o problema

| O que você vê | Onde olhar |
|---|---|
| Serial do ESP mostra `[wifi] FALHOU` | SSID/senha; rede em 5 GHz; ESP longe do roteador |
| Serial mostra `[http] erro connection refused` | gateway não está rodando, ou IP errado |
| Serial mostra `[http] erro timeout` | firewall bloqueando a 8080 |
| Gateway imprime as leituras mas `enviadas: 0` | `AWS_INGEST_URL` vazia, ou `--offline` ligado |
| Gateway com `falhas` subindo | veja `ultimo_erro` em `/health`: 401 = chave errada, 403 = authorizer na rota errada |
| Dashboard em "demonstração" mas o gateway recebe | o gateway está guardando e não enviando — confira `/health` |

O `GET /health` responde tudo isso de uma vez:
```json
{"recebidas": 142, "enviadas": 140, "falhas": 2, "pendentes_na_fila": 2,
 "ultimo_erro": "HTTP 401: {\"ok\":false,\"erro\":\"api key inválida\"}"}
```
