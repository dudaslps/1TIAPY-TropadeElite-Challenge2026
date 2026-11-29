/* ===========================================================================
   CADASTRO DE FAZENDAS + utilidades de sessão.

   Este arquivo resolve três coisas:

   1. CRUD de fazendas. As rotas são as mesmas no Flask e na AWS:
        GET    /api/fazendas
        POST   /api/fazendas
        PUT    /api/fazendas/<id>
        DELETE /api/fazendas/<id>
      No Flask ele grava em fazendas_local.json quando não há nuvem; na AWS a
      Lambda grava no RDS e, se o RDS estiver fora, no DynamoDB.

   2. O <select> de fazendas do cabeçalho passa a ser preenchido pela API, em
      vez de ter duas opções fixas no HTML. É por isso que uma fazenda criada
      na tela aparece no filtro sem precisar mexer em código.

   3. A data do cabeçalho abre no dia de hoje, e não numa data fixa.

   Também expõe window.SOMPO_SESSAO, usado para avisar antes de o token vencer
   em vez de jogar a pessoa na tela de login no meio de uma demonstração.
   =========================================================================== */
(function () {
    "use strict";

    // --------------------------------------------------------------- Sessão
    const SESSAO = {
        token() {
            try { return localStorage.getItem("sompo_token"); } catch (e) { return null; }
        },
        expiraEm() {
            try { return Number(localStorage.getItem("sompo_expira") || 0); }
            catch (e) { return 0; }
        },
        /** Minutos restantes. Infinity no modo demo e no modo Flask. */
        minutosRestantes() {
            if (this.token() === "demo") return Infinity;
            const exp = this.expiraEm();
            if (!exp) return Infinity;
            return (exp - Date.now()) / 60000;
        },
        irParaLogin() {
            const destino = (window.SOMPO && window.SOMPO.PAGINA_LOGIN) || "/login";
            window.location.href = destino;
        }
    };
    window.SOMPO_SESSAO = SESSAO;

    /* Faixa discreta avisando que a sessão está para vencer. Aparece a 15
       minutos do fim — tempo de sobra para renovar antes de apresentar. */
    function vigiarSessao() {
        if (!window.SOMPO || window.SOMPO.MODO !== "nuvem") return;
        setInterval(function () {
            const min = SESSAO.minutosRestantes();
            if (min === Infinity || min > 15) { esconderAviso(); return; }
            mostrarAviso(min);
        }, 30000);
        const min = SESSAO.minutosRestantes();
        if (min !== Infinity && min <= 15) mostrarAviso(min);
    }

    function esconderAviso() {
        const el = document.getElementById("avisoSessao");
        if (el) el.remove();
    }

    function mostrarAviso(minutos) {
        let el = document.getElementById("avisoSessao");
        if (!el) {
            el = document.createElement("div");
            el.id = "avisoSessao";
            el.className = "aviso-sessao";
            document.body.appendChild(el);
        }
        const restante = Math.max(0, Math.round(minutos));
        el.innerHTML = restante > 0
            ? `Sua sessão expira em ${restante} min. <button type="button">Renovar agora</button>`
            : `Sua sessão expirou. <button type="button">Entrar de novo</button>`;
        const botao = el.querySelector("button");
        if (botao) botao.onclick = () => SESSAO.irParaLogin();
    }

    // ------------------------------------------------------- Chamadas à API
    /** fetch cru com token. Diferente do apiFetch: em vez de redirecionar
        sozinho no 401, devolve o erro para a tela mostrar uma mensagem. */
    async function pedir(metodo, rota, corpo, params) {
        const cabecalhos = {};
        if (corpo !== undefined && corpo !== null) {
            cabecalhos["Content-Type"] = "application/json";
        }
        if (window.SOMPO && window.SOMPO.MODO === "nuvem") {
            const t = SESSAO.token();
            if (!t) { SESSAO.irParaLogin(); throw new Error("sem sessão"); }
            if (t !== "demo") cabecalhos["Authorization"] = t;
        } else {
            // Modo local: não há token, então o perfil viaja num cabeçalho só
            // para o Flask se comportar igual à nuvem. Na nuvem NÃO mandamos
            // este cabeçalho: lá o perfil vem assinado no token, e um
            // cabeçalho novo obrigaria a mexer no CORS sem necessidade.
            cabecalhos["X-Perfil"] = (window.SOMPO_PERFIL
                ? window.SOMPO_PERFIL.atual() : "ADMIN");
        }
        const url = window.apiUrl(rota, params || {});
        const r = await fetch(url, {
            method: metodo,
            headers: cabecalhos,
            body: corpo === undefined || corpo === null ? undefined : JSON.stringify(corpo)
        });
        if (r.status === 401) {
            const e = new Error("Sua sessão expirou. Entre novamente para continuar.");
            e.expirou = true;
            throw e;
        }
        let dados = null;
        try { dados = await r.json(); } catch (e) { dados = null; }
        if (!r.ok) {
            throw new Error((dados && dados.erro) || ("Falha na API (HTTP " + r.status + ")"));
        }
        return dados;
    }

    /** As duas pontas devolvem formatos diferentes; aqui vira sempre lista. */
    function normalizar(resposta) {
        if (Array.isArray(resposta)) return resposta;
        if (resposta && Array.isArray(resposta.itens)) return resposta.itens;
        return [];
    }

    let cache = null;

    const API = {
        async listar(recarregar) {
            if (cache && !recarregar) return cache;
            cache = normalizar(await pedir("GET", "/fazendas"));
            return cache;
        },
        async criar(dados) {
            const r = await pedir("POST", "/fazendas", dados);
            cache = null;
            return r;
        },
        async atualizar(id, dados) {
            const r = await pedir("PUT", "/fazendas/" + id, dados);
            cache = null;
            return r;
        },
        async remover(id) {
            const r = await pedir("DELETE", "/fazendas/" + id);
            cache = null;
            return r;
        },
        limparCache() { cache = null; },

        /** Preenche os <select id="fazenda"> mantendo o que já estava escolhido. */
        async popularSelects(itens) {
            const lista = itens || await this.listar();
            document.querySelectorAll("#fazenda").forEach(sel => {
                const anterior = sel.value;
                sel.innerHTML = lista.map(f =>
                    `<option value="${escapar(f.nome)}" data-id="${f.fazenda_id}">` +
                    `${escapar(f.nome)}</option>`).join("");
                const aindaExiste = lista.some(f => f.nome === anterior);
                if (aindaExiste) sel.value = anterior;
            });
            return lista;
        }
    };
    window.SOMPO_FAZENDAS = API;

    /* ---------------------------------------------------------------------
       PERFIL DA SESSÃO

       O perfil efetivo é decidido no login pela Lambda de autenticação e vem
       assinado dentro do token. Aqui o navegador só LÊ o que foi concedido,
       para ajustar o que mostra. Esconder menu é conforto de interface — quem
       barra de verdade é a API, que recusa com 403 a escrita de cadastro para
       quem não é ADMIN nem ANALISTA.
       --------------------------------------------------------------------- */
    /* Três perfis, com acesso em degraus. A diferença não é cosmética: o
       menu, as cores e o que a API deixa fazer mudam juntos.

           Seguradora (ADMIN/ANALISTA)  10 telas  — vê a carteira inteira
           Segurado   (CLIENTE)          8 telas  — vê o que é da fazenda dele
           Operador   (OPERADOR)         6 telas  — vê a operação da máquina
    */
    const PERFIS = {
        ADMIN: {
            rotulo: "Seguradora",
            descricao: "SOMPO · carteira, sinistros e cadastros",
            cor: "1A365D",
            pessoa: "Tropa de Elite",
            cargo: "SOMPO · Seguradora",
            iniciais: "TE",
            menus: null                      // null = vê tudo
        },
        ANALISTA: {
            rotulo: "Seguradora",
            descricao: "SOMPO · análise de risco",
            cor: "1A365D",
            pessoa: "Analista SOMPO",
            cargo: "SOMPO · Análise",
            iniciais: "AS",
            menus: null
        },
        CLIENTE: {
            rotulo: "Segurado",
            descricao: "Dono da fazenda · frota, sinistros e relatórios",
            cor: "9C4221",
            pessoa: "Helena Prado",
            cargo: "Segurada · Fazenda",
            iniciais: "HP",
            menus: ["Dashboard", "Monitoramento", "Sinistros", "Tratores",
                    "Clima", "Alertas", "Previsão de Sinistros", "Relatórios"]
        },
        OPERADOR: {
            rotulo: "Operador",
            descricao: "Na máquina · alertas e risco em tempo real",
            cor: "276749",
            pessoa: "João Alves",
            cargo: "Operador · Máquina",
            iniciais: "JA",
            menus: ["Dashboard", "Monitoramento", "Clima", "Alertas",
                    "Previsão de Sinistros", "Relatórios"]
        }
    };

    const PERFIL = {
        /** Perfil efetivo desta sessão. Padrão ADMIN para não quebrar quem
            já estava logado antes desta versão existir. */
        atual() {
            try {
                const v = (localStorage.getItem("sompo_perfil") || "ADMIN").toUpperCase();
                return PERFIS[v] ? v : "ADMIN";
            } catch (e) { return "ADMIN"; }
        },
        config() { return PERFIS[this.atual()]; },
        ehSeguradora() { return ["ADMIN", "ANALISTA"].includes(this.atual()); },
        ehOperador() { return this.atual() === "OPERADOR"; },
        ehSegurado() { return this.atual() === "CLIENTE"; },
        rotulo() { return this.config().rotulo; },
        /** Nome do menu é permitido neste perfil? */
        podeVer(nomeDoMenu) {
            const permitidos = this.config().menus;
            return permitidos === null || permitidos.includes(nomeDoMenu);
        },
        catalogo: PERFIS,
        sair() {
            try {
                localStorage.removeItem("sompo_token");
                localStorage.removeItem("sompo_perfil");
            } catch (e) {}
            SESSAO.irParaLogin();
        }
    };
    window.SOMPO_PERFIL = PERFIL;

    /* --------------------------------------------------------------------
       Cadastro de equipamentos (tratores, colheitadeiras...).
       Mesmas rotas nos dois modos:
           GET    /api/equipamentos?fazenda_id=N
           POST   /api/equipamentos
           PUT    /api/equipamentos/<id>
           DELETE /api/equipamentos/<id>
       É registro patrimonial: NÃO alimenta o dashboard, os KPIs nem o mapa.
       -------------------------------------------------------------------- */
    const EQUIPAMENTOS = {
        STATUS: ["Em operação", "Parado", "Manutenção", "Inativo"],
        TIPOS: ["Trator", "Colheitadeira", "Pulverizador", "Plantadeira",
                "Caminhão", "Outro"],

        /** Descobre o id da fazenda escolhida no <select> do cabeçalho. */
        async fazendaAtualId() {
            const sel = document.getElementById("fazenda");
            const opt = sel && sel.selectedOptions && sel.selectedOptions[0];
            if (opt && opt.dataset && opt.dataset.id) return Number(opt.dataset.id);
            try {
                const lista = await API.listar();
                const achou = lista.find(f => f.nome === (sel ? sel.value : ""));
                if (achou) return Number(achou.fazenda_id);
            } catch (e) { /* sem cadastro ainda */ }
            return 1;
        },

        async listar(fazendaId) {
            const fid = fazendaId || await this.fazendaAtualId();
            return normalizar(await pedir("GET", "/equipamentos", null,
                                          { fazenda_id: fid }));
        },
        criar(dados) { return pedir("POST", "/equipamentos", dados); },
        atualizar(id, dados) { return pedir("PUT", "/equipamentos/" + id, dados); },
        remover(id) { return pedir("DELETE", "/equipamentos/" + id); }
    };
    window.SOMPO_EQUIPAMENTOS = EQUIPAMENTOS;

    function escapar(t) {
        return String(t === undefined || t === null ? "" : t)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }
    window.SOMPO_ESCAPAR = escapar;

    // ------------------------------------------------------ Data de hoje
    function hojeISO() {
        const d = new Date();
        const p = n => String(n).padStart(2, "0");
        return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    }
    window.SOMPO_HOJE = hojeISO;

    /* A data escolhida fica guardada aqui. Precisa disso porque, ao voltar
       para o Dashboard, o abas.js repõe o HTML original da tela — e valor
       definido por JavaScript não aparece no innerHTML salvo, então o campo
       voltava vazio (aquele "dd/mm/aaaa"). */
    let dataEscolhida = null;

    function ajustarData() {
        document.querySelectorAll("#dataFiltro").forEach(input => {
            input.value = dataEscolhida || hojeISO();
            input.max = hojeISO();
            // O controle de "já liguei o evento" é uma PROPRIEDADE do objeto,
            // não um data-attribute: atributo entra no innerHTML, e o abas.js
            // guarda o innerHTML do dashboard para restaurar depois. Com
            // data-attribute, o elemento restaurado vinha marcado como ligado
            // sem ter evento nenhum, e a data escolhida se perdia.
            if (!input.__sompoLigado) {
                input.__sompoLigado = true;
                // "change" e "input": campos de data disparam um ou outro
                // dependendo do navegador e de como a pessoa escolhe a data
                const lembrar = function () { dataEscolhida = this.value || null; };
                input.addEventListener("change", lembrar);
                input.addEventListener("input", lembrar);
            }
        });
    }
    window.SOMPO_AJUSTAR_DATA = ajustarData;

    // ------------------------------------------------------------- Arranque
    document.addEventListener("DOMContentLoaded", function () {
        ajustarData();
        vigiarSessao();
        API.popularSelects().catch(e => {
            // sem API ainda: o HTML já traz as duas fazendas de demonstração
            console.warn("[fazendas] não foi possível carregar o cadastro:", e.message);
        });
    });
})();
