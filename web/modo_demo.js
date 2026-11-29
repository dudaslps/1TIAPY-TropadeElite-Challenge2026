/* ---------------------------------------------------------------------------
   modo_demo.js — rede de segurança do site publicado.

   PROBLEMA QUE ISTO RESOLVE
   O site estático no S3 fica no ar sempre, mas os números vêm da API na AWS.
   Se a API não responder — Learner Lab encerrado, stack fora do ar, rede ruim
   na banca — todas as telas ficavam num cartão de erro. Numa apresentação ao
   vivo isso é o pior resultado possível.

   O QUE ELE FAZ
   Intercepta as chamadas à API. Enquanto a API responde, nada muda: o dado é
   real e este arquivo não entra no caminho. Quando uma chamada falha, ele
   devolve o dado congelado de dados_demo.js e acende uma tarja vermelha no
   topo da página dizendo, em bom português, que aquilo ali é demonstração.

   O QUE ELE NÃO FAZ
   Não inventa número: o conteúdo de dados_demo.js veio do próprio back-end.
   Não disfarça: a tarja fica visível o tempo todo, em todas as telas.
   Não finge que gravou: cadastrar fazenda ou equipamento continua falhando,
   com mensagem explicando que não há API para gravar.
--------------------------------------------------------------------------- */
(function () {
    "use strict";

    // Só faz sentido no site publicado. Rodando o Flask local, o próprio
    // back-end já tem o modo demonstração dele.
    if (!window.SOMPO || window.SOMPO.MODO !== "nuvem") return;

    var ligado = false;

    // ------------------------------------------------------------------
    // A tarja
    // ------------------------------------------------------------------
    function acenderTarja(motivo) {
        if (ligado) return;
        ligado = true;
        window.SOMPO_EM_DEMO = true;
        var t = document.createElement("div");
        t.id = "tarjaDemo";
        t.setAttribute("role", "status");
        t.style.cssText = [
            "position:fixed", "top:0", "left:0", "right:0", "z-index:99999",
            "background:#9B2C2C", "color:#fff", "padding:9px 16px",
            "font:600 13px/1.4 system-ui,-apple-system,Segoe UI,sans-serif",
            "text-align:center", "box-shadow:0 2px 8px rgba(0,0,0,.25)"
        ].join(";");
        t.innerHTML = "MODO DEMONSTRAÇÃO — a API não respondeu, então os "
            + "números abaixo são dados de exemplo, não leituras do ESP32."
            + "<span style='font-weight:400;opacity:.85'> &nbsp;·&nbsp; "
            + (motivo || "falha ao chamar a API") + "</span>";
        document.body.appendChild(t);
        document.body.style.paddingTop = "38px";
        console.warn("[SOMPO] modo demonstração ligado:", motivo);
    }
    window.SOMPO_LIGAR_DEMO = acenderTarja;

    // ------------------------------------------------------------------
    // De uma URL da API para a chave do dado congelado
    // ------------------------------------------------------------------
    function rotaDe(url) {
        try {
            var u = new URL(url, window.location.origin);
            var m = u.pathname.match(/\/api\/(.+)$/);
            if (!m) return null;
            return {
                rota: m[1].replace(/\/$/, ""),
                fazenda: u.searchParams.get("fazenda")
                      || u.searchParams.get("fazenda_id")
                      || null
            };
        } catch (e) { return null; }
    }

    function dadoCongelado(info) {
        var D = window.SOMPO_DEMO;
        if (!D || !info) return undefined;
        if (D["global"][info.rota] !== undefined) return D["global"][info.rota];

        var fazendas = Object.keys(D.porFazenda);
        var alvo = info.fazenda;
        // o filtro manda o nome; a API da nuvem manda o id — aceitamos os dois
        if (!alvo || !D.porFazenda[alvo]) {
            if (alvo === "2" || alvo === 2) alvo = fazendas[1] || fazendas[0];
            else alvo = fazendas[0];
        }
        var pacote = D.porFazenda[alvo] || {};
        return pacote[info.rota];
    }

    // ------------------------------------------------------------------
    // /predict offline: o mesmo modelo, avaliado aqui
    //   Os coeficientes abaixo são os de ml/modelo_export.json. Não é um
    //   número inventado: é a mesma conta que a Lambda faz.
    // ------------------------------------------------------------------
    var MODELO = {
        versao: "sompo_logreg_sinistro_v2",
        features: ["temperatura_c", "umidade_pct", "indice_poeira",
                   "vibracao_magnitude", "inclinacao_graus", "obstaculo_detectado"],
        medianas: [28.3, 53.2, 51.4, 9.88, 8.3, 0.0],
        medias: [28.386438, 52.648913, 51.569738, 10.831243, 9.945775, 0.117375],
        desvios: [7.784033, 24.444783, 31.315225, 2.532074, 7.104953, 0.321867],
        coeficientes: [0.32172, -0.020285, 0.243868, 0.521145, 0.805676, 0.534396],
        intercepto: -0.232624
    };
    var ROTULO = {
        inclinacao_graus: "Inclinação (°)", obstaculo_detectado: "Obstáculo à frente",
        vibracao_magnitude: "Vibração (m/s²)", temperatura_c: "Temperatura (°C)",
        indice_poeira: "Índice de poeira", umidade_pct: "Umidade do ar (%)"
    };
    function preverLocal(entrada) {
        var z = MODELO.intercepto, fatores = [];
        MODELO.features.forEach(function (nome, i) {
            var bruto = entrada[nome];
            var imputado = (bruto === undefined || bruto === null || bruto === "");
            var x = Number(imputado ? MODELO.medianas[i] : bruto);
            var parte = MODELO.coeficientes[i] * (x - MODELO.medias[i]) / MODELO.desvios[i];
            z += parte;
            fatores.push({fator: nome, valor: Math.round(x * 1000) / 1000,
                          contribuicao: Math.round(parte * 10000) / 10000,
                          imputado: imputado});
        });
        var p = 1 / (1 + Math.exp(-Math.max(-30, Math.min(30, z))));
        var score = Math.round(p * 100);
        fatores.sort(function (a, b) { return Math.abs(b.contribuicao) - Math.abs(a.contribuicao); });
        var positivos = fatores.filter(function (f) { return f.contribuicao > 0; });
        var principal = positivos.length ? (ROTULO[positivos[0].fator] || positivos[0].fator) : "";
        var rec = score < 40
            ? "Operação dentro dos parâmetros. Manter monitoramento padrão."
            : (score >= 70 ? "RISCO ALTO — " : "Atenção — ")
              + "fator dominante: " + principal + ".";
        return {probabilidade_sinistro: Math.round(p * 10000) / 10000,
                score: score,
                classe: score >= 70 ? "ALTO" : (score >= 40 ? "MEDIO" : "BAIXO"),
                fatores: fatores, modelo: MODELO.versao + " (avaliado no navegador)",
                origem: "demo", recomendacao: rec};
    }

    // ------------------------------------------------------------------
    // A interceptação
    // ------------------------------------------------------------------
    function resposta(obj) {
        return new Response(JSON.stringify(obj), {
            status: 200, headers: {"Content-Type": "application/json"}
        });
    }

    var fetchOriginal = window.fetch.bind(window);

    window.fetch = function (entrada, opcoes) {
        var url = (typeof entrada === "string") ? entrada
                : (entrada && entrada.url) ? entrada.url : "";
        var metodo = ((opcoes && opcoes.method)
                   || (entrada && entrada.method) || "GET").toUpperCase();
        var info = rotaDe(url);

        // não é chamada de API: segue o fluxo normal
        if (!info) return fetchOriginal(entrada, opcoes);

        function plano(motivo) {
            // /predict é POST mas não grava nada: é só a conta do modelo, e
            // ela roda aqui mesmo. Tem de vir ANTES da regra de escrita.
            if (info.rota === "predict") {
                acenderTarja(motivo);
                var corpo = {};
                try { corpo = JSON.parse((opcoes && opcoes.body) || "{}"); } catch (e) {}
                return resposta(preverLocal(corpo.features || {}));
            }
            // escrita de verdade não tem plano B: fingir que gravou seria mentir
            if (metodo !== "GET") {
                acenderTarja(motivo);
                return resposta({erro: "Sem API no ar: neste modo dá para "
                    + "consultar, mas não para gravar cadastro."});
            }
            var d = dadoCongelado(info);
            if (d === undefined) return null;      // nada congelado para esta rota
            acenderTarja(motivo);
            return resposta(d);
        }

        return fetchOriginal(entrada, opcoes).then(function (r) {
            if (r.ok) return r;
            var p = plano("HTTP " + r.status + " em /" + info.rota);
            return p || r;
        }).catch(function (e) {
            var p = plano("rede indisponível");
            if (p) return p;
            throw e;
        });
    };

    console.info("[SOMPO] rede de segurança de demonstração armada "
               + "(só entra em ação se a API falhar).");
})();
