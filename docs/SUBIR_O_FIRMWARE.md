# Subir o firmware para o ESP32 — e o que fazer quando dá erro

Este arquivo existe por causa de dois erros reais que apareceram na véspera da
apresentação. Os dois estão resolvidos; o passo a passo abaixo é o caminho curto.

---

## O erro `undefined reference to setup()`

A mensagem completa termina assim:

```
.pio/build/esp32/libFrameworkArduinoVariant.a(main.cpp.o):(.literal._Z8loopTaskPv+0x0):
    undefined reference to `setup()'
    undefined reference to `loop()'
*** [.pio\build\esp32\firmware.elf] Error 1
```

**O que ela significa.** Não é erro do código. O compilador não reclamou de
nenhuma linha — ele chegou até o fim e só então o *linker* disse que não achou
`setup()` nem `loop()`. Isso acontece quando o PlatformIO **não compilou
nenhum arquivo seu**. Ele montou só o esqueleto do Arduino, que chama `setup()`
e `loop()`, e ficou sem ninguém para atender.

**Por que não compilou nada.** O PlatformIO só olha para dentro da pasta
`src/`. Qualquer `.ino` ou `.cpp` fora dela é ignorado em silêncio. A pasta
`firmware/` que eu te mandei na versão anterior tinha o `esp32_sompo.ino` solto
na raiz, ao lado do `platformio.ini`, **sem a pasta `src/`** — então ele
compilou zero arquivo e caiu exatamente nesse erro. Foi erro meu ao montar o
pacote, não seu.

**Como está agora.** A pasta vem assim, que é o formato que o PlatformIO espera:

```
firmware/
├── platformio.ini          <- fica na raiz
├── diagram.json
├── wokwi.toml
└── src/
    └── esp32_sompo.ino     <- o código fica AQUI dentro
```

---

## Por que o `app-modelo` também deu erro

Pelo arquivo que você mandou, o `app-modelo` está correto: tem
`src/app.ino` no lugar certo e o `platformio.ini` na raiz. Conferi também o
código em si — rodei o pré-processador nos três modos (`MODO_SERIAL`,
`MODO_GATEWAY` e `MODO_AWS`) e o `setup()` e o `loop()` sobrevivem em todos.
Não é o `#define` que está derrubando.

Sobram dois motivos, e os dois dão **a mesma mensagem** que você viu — o que
explica o erro ter se repetido nas duas tentativas:

**1. O VS Code tinha mais de um projeto aberto.** O botão de Upload do
PlatformIO não grava o arquivo que você está olhando: ele grava o *projeto
ativo*, que aparece no rodapé azul lá embaixo. Com a pasta quebrada e o
`app-modelo` abertos na mesma janela, os dois cliques podem ter compilado a
pasta quebrada. É o mesmo tropeço de antes, quando você editava o
`esp32_sompo.ino` e o Upload gravava o `main.cpp` do outro projeto.

**2. Sobrou build antigo.** O `.pio` que veio dentro do seu zip foi gerado no
*seu* caminho de pasta. Depois de extrair em outro lugar, essa pasta vira lixo
e às vezes confunde a compilação. Ela é descartável: apagar só faz o PlatformIO
baixar as bibliotecas e compilar de novo, demora uns 2 minutos a mais na
primeira vez.

---

## Caminho curto para gravar a placa

1. **Feche o VS Code inteiro.** Isso zera qual projeto está ativo.
2. Apague a pasta `.pio`, se existir, dentro de `firmware/`.
3. Abra o VS Code e vá em **Arquivo → Abrir Pasta**. Escolha a pasta
   `firmware` — a que tem o `platformio.ini` **dentro dela**, não a de cima.
   Abra **só ela**, sem nenhuma outra pasta na mesma janela.
4. Olhe o rodapé azul: tem que estar escrito `env:esp32`. Se estiver escrito
   outra coisa, clique ali e escolha o `esp32`.
5. Plugue a placa pelo USB.
6. Clique na **seta para a direita** do rodapé (Upload). Na primeira vez ele
   baixa as bibliotecas; espere.
7. Quando aparecer `SUCCESS`, clique no **plugue** ao lado (Monitor) para ver as
   leituras saindo.

Se o passo 6 reclamar de porta COM, é driver: instale o CP210x ou o CH340,
conforme a placa.

---

## Plano B: colar no projeto que já funciona

Você já tem um projeto que compila — o `esp32_SOMPO_fisico`. Se na hora da
apresentação algo travar, não brigue com pasta nova: use o que já funciona.

Dentro de `firmware/COLAR_NO_SEU_PROJETO/` tem o arquivo **`main.cpp`**. É o
mesmo firmware 3.1, só convertido de `.ino` para `.cpp`.

1. Abra o seu projeto `esp32_SOMPO_fisico` no VS Code.
2. Abra o `src/main.cpp` dele.
3. Apague tudo e cole o conteúdo do `main.cpp` que eu mandei.
4. Confira que o `platformio.ini` do seu projeto tem as sete bibliotecas da
   lista `lib_deps` (a do MPU6050 é a nova; sem ela não compila).
5. Upload.

**Por que existe um `.cpp` separado.** Em arquivo `.ino` o PlatformIO escreve
sozinho, antes de compilar, a lista de protótipos das funções. Em `.cpp` ele não
faz isso — então o `main.cpp` já vem com esse bloco de protótipos pronto, logo
antes do `setup()`. Fora isso os dois arquivos são idênticos, linha por linha.

Não misture os dois: se puser o `.ino` **e** o `.cpp` dentro da mesma pasta
`src/`, o compilador vai achar duas vezes o mesmo `setup()` e reclamar de
símbolo duplicado.

---

## Antes do upload, confirme três linhas

No alto do arquivo, por volta da linha 117:

```cpp
//#define MODO_SERIAL   // sem rede: so imprime no Serial
#define MODO_GATEWAY    // WiFi -> notebook -> AWS   [e este que vale]
//#define MODO_AWS      // WiFi -> AWS direto
```

**Um só** sem as duas barras. No pacote que estou te mandando, o `MODO_GATEWAY`
já está ativo e os outros dois comentados — era isso que faltava no
`app-modelo`, que vinha com o `MODO_SERIAL` ligado.

E mais abaixo, o endereço do gateway:

```cpp
const char* GATEWAY_URL = "http://SEU_IP_LOCAL:8080/ingest";
```

Esse `SEU_IP_LOCAL` é o IPv4 do seu notebook no hotspot. Você já confirmou no
`ipconfig` que continua igual. Se um dia mudar, o `LIGAR_DEMO.bat` avisa na
tela, e aí é trocar essa linha e regravar.
