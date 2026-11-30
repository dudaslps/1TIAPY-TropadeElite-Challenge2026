(function () {
    const menuNomes = [
        "Dashboard",
        "Monitoramento",
        "Sinistros",
        "Tratores",
        "Clima",
        "Alertas",
        "Previsão de Sinistros",
        "Relatórios",
        "Fazendas",
        "Configurações"
    ];

    const paginas = {
        "Dashboard": null,
        "Monitoramento": {
            titulo: "Monitoramento",
            subtitulo: "Acompanhe a operação da fazenda em tempo real",
            render: renderMonitoramento
        },
        "Sinistros": {
            titulo: "Sinistros",
            subtitulo: "Ocorrências registradas e histórico da operação",
            render: renderSinistros
        },
        "Tratores": {
            titulo: "Tratores",
            subtitulo: "Frota, operadores e status dos equipamentos",
            render: renderTratores,
            // o cadastro é um extra da aba: se falhar, a lista operacional
            // continua aparecendo normalmente
            carregar: async () => {
                try { return await window.SOMPO_EQUIPAMENTOS.listar(); }
                catch (e) { console.warn("[equipamentos]", e.message); return null; }
            }
        },
        "Clima": {
            titulo: "Clima",
            subtitulo: "Condições meteorológicas e previsão",
            render: renderClima
        },
        "Alertas": {
            titulo: "Alertas",
            subtitulo: "Central de notificações e situações que precisam de atenção",
            render: renderAlertas
        },
        "Previsão de Sinistros": {
            titulo: "Previsão de Sinistros",
            subtitulo: "Risco calculado pelo modelo com os dados do ESP32",
            render: renderPrevisao,
            carregar: async () => await window.apiFetch("/previsao",
                        { fazenda: fazendaAtualSelecionada() })
        },
        "Relatórios": {
            titulo: "Relatórios",
            subtitulo: "Emissão com dados de telemetria em tempo real",
            render: renderRelatorios,
            carregar: async () => await window.apiFetch("/relatorio",
                        { fazenda: fazendaAtualSelecionada(), dias: 30 })
        },
        "Fazendas": {
            titulo: "Cadastro de Fazendas",
            subtitulo: "Cadastre as fazendas que aparecem no filtro do cabeçalho",
            render: renderFazendas,
            semDashboard: true,
            carregar: async () => await window.SOMPO_FAZENDAS.listar(true)
        },
        "Configurações": {
            titulo: "Configurações",
            subtitulo: "Preferências do sistema e regras de monitoramento",
            render: renderConfiguracoes
        }
    };

    let dashboardOriginal = null;
    let dadosCache = null;
    let ultimoExtra = null;   // payload de /relatorio e /previsao da página atual

    document.addEventListener("DOMContentLoaded", iniciarAbas);

    async function iniciarAbas() {
        const main = document.querySelector(".main");
        const menus = Array.from(document.querySelectorAll(".menu-item"));
        if (!main || menus.length === 0) return;

        dashboardOriginal = main.innerHTML;

        document.addEventListener("click", function (event) {
            const botao = event.target.closest(".notification");
            if (!botao) return;
            event.preventDefault();
            abrirPagina("Alertas");
        });

        menus.forEach((menu, index) => {
            const nome = menuNomes[index];
            if (!nome) return;

            menu.dataset.pagina = nome;
            menu.href = "#" + slug(nome);
            menu.addEventListener("click", function (event) {
                event.preventDefault();
                abrirPagina(nome);
            });
        });

        aplicarPerfil(menus);

        window.addEventListener("popstate", () => {
            const pagina = paginaPelaUrl();
            if (pagina === "Dashboard") restaurarDashboard(false);
            else abrirPagina(pagina, false);
        });

        const inicial = paginaPelaUrl();
        if (inicial !== "Dashboard") await abrirPagina(inicial, false);
    }

    /* ---------------------------------------------------------------------
       Ajusta a interface ao perfil da sessão.

       Isto é CONFORTO: tira da frente o que não interessa àquele perfil. A
       barreira de verdade está na API, que devolve 403 quando um operador
       tenta gravar cadastro. Se alguém reexibir o menu pelo inspetor, vai
       conseguir abrir a tela e vai levar 403 ao tentar salvar.
       --------------------------------------------------------------------- */
    function aplicarPerfil(menus) {
        const P = window.SOMPO_PERFIL;
        if (!P) return;
        const cfg = P.config();

        menus.forEach(menu => {
            const nome = menu.dataset.pagina;
            if (nome && !P.podeVer(nome)) menu.style.display = "none";
        });

        // Identidade na barra lateral: é o que deixa óbvio, mesmo de relance, que são
        // visões diferentes do mesmo sistema.
        const area = document.querySelector(".user-area");
        if (area) {
            const forte = area.querySelector("strong");
            const fraco = area.querySelector("small");
            const inicial = area.querySelector(".avatar");
            if (forte) forte.textContent = cfg.pessoa;
            if (fraco) fraco.textContent = cfg.cargo;
            if (inicial) {
                inicial.textContent = cfg.iniciais;
                inicial.style.background = "#" + cfg.cor;
            }
        }

        marcarSeloPerfil();
    }

    /** Selo fixo dizendo em qual visão a pessoa está, na cor do perfil. */
    function marcarSeloPerfil() {
        const P = window.SOMPO_PERFIL;
        if (!P) return;
        const cfg = P.config();
        let selo = document.getElementById("seloPerfil");
        if (!selo) {
            selo = document.createElement("div");
            selo.id = "seloPerfil";
            document.body.appendChild(selo);
        }
        selo.className = "selo-perfil";
        selo.style.background = "#" + cfg.cor;
        selo.innerHTML = "Visão: <strong>" + cfg.rotulo + "</strong>" +
            ' <button type="button" title="Sair e entrar com outro perfil">trocar</button>';
        const botao = selo.querySelector("button");
        if (botao) botao.onclick = () => P.sair();
    }

    function paginaPelaUrl() {
        const hash = window.location.hash.replace("#", "").trim();
        if (!hash) return "Dashboard";
        return menuNomes.find(nome => slug(nome) === hash) || "Dashboard";
    }

    function slug(texto) {
        return texto.toLowerCase()
            .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            .replace(/[^a-z0-9]+/g, "-")
            .replace(/^-|-$/g, "");
    }

    function fazendaAtualSelecionada() {
        const el = document.getElementById("fazenda");
        return el ? el.value : "Fazenda Tropa de Elite";
    }
    window.fazendaAtualSelecionada = fazendaAtualSelecionada;

    async function carregarDados() {
        if (dadosCache) return dadosCache;
        dadosCache = await window.apiFetch("/dashboard",
                                           { fazenda: fazendaAtualSelecionada() });
        if (!dadosCache) throw new Error("Não foi possível carregar os dados.");
        return dadosCache;
    }

    async function abrirPagina(nome, alterarUrl = true) {
        if (nome === "Dashboard") {
            restaurarDashboard(alterarUrl);
            return;
        }

        const pagina = paginas[nome];
        if (!pagina) return;

        // Alguém colou a URL de uma tela que este perfil não acessa:
        // volta para o Dashboard em vez de mostrar meia tela.
        if (window.SOMPO_PERFIL && !window.SOMPO_PERFIL.podeVer(nome)) {
            restaurarDashboard(true);
            return;
        }

        if (alterarUrl) history.pushState({}, "", "#" + slug(nome));
        marcarMenu(nome);

        
        if (mapaMonitoramentoLeaflet) {
            mapaMonitoramentoLeaflet.remove();
            mapaMonitoramentoLeaflet = null;
        }

        const selectHeader = document.getElementById("fazenda");
        const fazendaSel = selectHeader ? selectHeader.value : "Fazenda Tropa de Elite";

        const main = document.querySelector(".main");
        main.innerHTML = `
            <header class="header">
                <div>
                    <h1>${pagina.titulo} <span>- ${pagina.subtitulo}</span></h1>
                    <p id="subOrigem">${fazendaSel}</p>
                </div>
                <div class="header-controls">
                    <select id="fazenda" onchange="mudarFazendaGlobal(this.value)">
                        <option value="${fazendaSel}" selected>${fazendaSel}</option>
                    </select>
                    <button class="notification">♧ <span>3</span></button>
                </div>
            </header>
            <div class="page-view" id="pageView">
                <div class="empty-state">Carregando dados...</div>
            </div>
        `;

        // o <select> do cabeçalho é reconstruído a cada troca de página:
        // repopula com o cadastro atual para não perder as fazendas novas
        if (window.SOMPO_FAZENDAS) {
            window.SOMPO_FAZENDAS.popularSelects().catch(() => {});
        }

        try {
            // A tela de cadastro tem que funcionar mesmo com a API de dashboard
            // fora do ar — senão não dá para cadastrar nada quando o RDS cai.
            if (pagina.semDashboard) {
                let itens = [];
                try { itens = await pagina.carregar(); }
                catch (e) {
                    document.getElementById("pageView").innerHTML = `
                        <div class="page-card empty-state">
                            Não foi possível carregar o cadastro de fazendas.<br>
                            <small>${e.message || e}</small>
                        </div>`;
                    if (e && e.expirou) window.SOMPO_SESSAO.irParaLogin();
                    return;
                }
                document.getElementById("pageView").innerHTML = pagina.render(null, itens);
                prepararFazendas();
                return;
            }

            const dados = await carregarDados();
            const sub = document.getElementById("subOrigem");
            if (sub) sub.textContent = (dados.fazenda || fazendaSel) + " · " +
                (dados.origem === "tempo_real"
                    ? "dados em tempo real do ESP32" + (dados.fonte ? " (" + dados.fonte + ")" : "")
                    : "dados de demonstração");
            let extra = null;
            if (pagina.carregar) {
                try { extra = await pagina.carregar(); }
                catch (e) { console.warn("dados ao vivo indisponíveis:", e); }
            }
            ultimoExtra = extra;
            document.getElementById("pageView").innerHTML = pagina.render(dados, extra);
            prepararInteracoes(nome, dados);
            if (nome === "Monitoramento") renderizarMonitoramento();
            if (nome === "Fazendas") prepararFazendas();
            if (nome === "Tratores") prepararEquipamentos();
        } catch (erro) {
            // Mensagem que diz QUAL api falhou. A versão antiga mandava
            // "verifique se o Flask está rodando" mesmo no site publicado,
            // onde não existe Flask nenhum — e isso mandava procurar o
            // problema no lugar errado.
            const naNuvem = (window.SOMPO || {}).MODO === "nuvem";
            const base = (window.SOMPO || {}).API_BASE || "";
            const onde = naNuvem
                ? `a API da AWS em <code>${base}</code>`
                : "o Flask local (<code>python app.py</code> ou <code>iniciar_local.py</code>)";
            const dica = naNuvem
                ? "Confira se a stack está no ar e se o Learner Lab está ligado. "
                + "Abra a URL acima direto no navegador: se ela não responder JSON, "
                + "o problema é do lado da AWS, não desta tela."
                : "Suba o servidor local e recarregue a página.";
            document.getElementById("pageView").innerHTML = `
                <div class="page-card empty-state" style="text-align:left">
                    <strong>Não consegui carregar os dados desta tela.</strong><br><br>
                    Quem deveria responder é ${onde}.<br><br>
                    ${dica}<br><br>
                    <small style="color:#a0aec0">Detalhe técnico: ${String(erro && erro.message || erro)}</small>
                </div>`;
            console.error(erro);
        }
    }

    function restaurarDashboard(alterarUrl = true) {
        const main = document.querySelector(".main");
        if (!main || dashboardOriginal === null) return;
        if (alterarUrl) history.pushState({}, "", window.location.pathname);

        // Guarda a fazenda escolhida ANTES de restaurar: o innerHTML salvo é o
        // do primeiro carregamento, então repô-lo apaga a escolha atual.
        const selAtual = document.getElementById("fazenda");
        const fazendaEscolhida = selAtual ? selAtual.value : null;

        main.innerHTML = dashboardOriginal;
        marcarMenu("Dashboard");

        // `dashboardOriginal` é o HTML original: o campo de data volta vazio e
        // o <select> volta com as duas opções fixas, porque valor definido por
        // JavaScript não aparece no innerHTML. Por isso reaplicamos os dois.
        if (typeof window.SOMPO_AJUSTAR_DATA === "function") window.SOMPO_AJUSTAR_DATA();
        if (window.SOMPO_FAZENDAS) {
            window.SOMPO_FAZENDAS.popularSelects().then(() => {
                const sel = document.getElementById("fazenda");
                if (sel && fazendaEscolhida &&
                    Array.from(sel.options).some(o => o.value === fazendaEscolhida)) {
                    sel.value = fazendaEscolhida;
                }
            }).catch(() => {});
        }

        if (typeof window.carregarDashboard === "function") window.carregarDashboard();
    }

    function marcarMenu(nome) {
        document.querySelectorAll(".menu-item").forEach(item => {
            item.classList.toggle("active", item.dataset.pagina === nome);
        });
    }

    function prepararInteracoes(nome, dados) {
        const atualizar = document.querySelector("#btnAtualizar");
        if (atualizar) atualizar.addEventListener("click", async () => {
            dadosCache = null;
            await abrirPagina(nome, false);
        });

        const baixar = document.querySelector("#btnBaixarCsv");
        if (baixar) baixar.addEventListener("click", () => baixarRelatorioCsv(dados));

        const simular = document.querySelector("#btnSimular");
        if (simular) simular.addEventListener("click", simularCenario);

        document.querySelectorAll("[data-filtro-status]").forEach(select => {
            select.addEventListener("change", () => {
                const valor = select.value;
                document.querySelectorAll("[data-status]").forEach(linha => {
                    linha.style.display = (!valor || linha.dataset.status === valor) ? "" : "none";
                });
            });
        });
    }

    /* O CSV é montado no próprio navegador, a partir do relatório que já está
       na tela. Antes isso era um window.open numa rota /relatorio.csv — e
       window.open não manda cabeçalho Authorization, então a API respondia 401
       e o front interpretava como "token expirado". Gerando aqui, a exportação
       não faz nenhuma chamada nova e funciona igual no Flask e no S3. */
    function baixarRelatorioCsv(dadosDashboard) {
        const r = ultimoExtra || {};
        const linhas = [];
        const campo = v => {
            if (v === undefined || v === null) return "";
            const t = String(v);
            return /[";\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
        };
        const add = (...celulas) => linhas.push(celulas.map(campo).join(";"));

        const fazenda = r.fazenda || (dadosDashboard && dadosDashboard.fazenda)
                        || fazendaAtualSelecionada();
        add("RELATÓRIO SOMPO", fazenda);
        add("Gerado em", r.gerado_em || new Date().toLocaleString("pt-BR"));
        add("Origem dos dados", r.origem || (dadosDashboard && dadosDashboard.origem) || "");
        add("");

        const t = r.telemetria_24h || {};
        add("TELEMETRIA (24h)");
        add("Leituras recebidas", t.leituras);
        add("Dispositivos ativos", t.devices);
        add("Temperatura média (°C)", t.temperatura_media);
        add("Temperatura máxima (°C)", t.temperatura_max);
        add("Inclinação máxima (°)", t.inclinacao_max);
        add("Eventos de inclinação crítica", t.eventos_inclinacao_critica);
        add("");

        add("ALERTAS");
        add("Hora", "Tipo", "Nível", "Descrição", "Dispositivo");
        (r.alertas_recentes || []).forEach(a =>
            add(a.hora, a.tipo, a.nivel, a.descricao, a.device_id || ""));
        add("");

        add("SINISTROS");
        add("Número", "Tipo", "Status", "Ocorrido em", "Estimado", "Indenizado", "Equipamento");
        (r.sinistros || []).forEach(sx =>
            add(sx.numero, sx.tipo, sx.status, sx.ocorrido_em,
                sx.valor_estimado, sx.valor_indenizado, sx.equipamento));

        // BOM na frente: sem ele o Excel abre os acentos errados
        const blob = new Blob(["\ufeff" + linhas.join("\r\n")],
                              { type: "text/csv;charset=utf-8;" });
        const d = new Date();
        const p = n => String(n).padStart(2, "0");
        const nome = `relatorio_sompo_${d.getFullYear()}${p(d.getMonth() + 1)}` +
                     `${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}.csv`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = nome;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(url), 2000);
    }

    function cabecalho(titulo, botao = true) {
        return `<div class="page-toolbar"><div><h2>${titulo}</h2></div>${botao ? '<div class="page-actions"><button class="page-btn primary" id="btnAtualizar">↻ Atualizar</button></div>' : ''}</div>`;
    }


    // ---------------------------------------------------------- Fazendas
    function renderFazendas(_dados, lista) {
        const itens = Array.isArray(lista) ? lista : [];
        const esc = window.SOMPO_ESCAPAR;
        const linhas = itens.map(f => `
            <tr data-fid="${f.fazenda_id}">
                <td>${esc(f.nome)}</td>
                <td>${esc(f.cidade || "—")}${f.uf ? "/" + esc(f.uf) : ""}</td>
                <td>${esc(f.cultura || "—")}</td>
                <td>${f.area_total_ha != null ? Number(f.area_total_ha).toLocaleString("pt-BR") : "—"}</td>
                <td>${f.area_monit_ha != null ? Number(f.area_monit_ha).toLocaleString("pt-BR") : "—"}</td>
                <td class="acoes-fazenda">
                    <button class="page-btn" data-editar="${f.fazenda_id}">Editar</button>
                    ${Number(f.fazenda_id) > 2
                        ? `<button class="page-btn perigo" data-remover="${f.fazenda_id}">Remover</button>`
                        : `<span class="dica-inline" title="As duas fazendas de demonstração não podem ser removidas">fixa</span>`}
                </td>
            </tr>`).join("");

        return `
        ${cabecalho("Cadastro de Fazendas", false)}

        <div class="page-card">
            <h3 id="tituloFormFazenda">Nova fazenda</h3>
            <p class="dica">O que você cadastrar aqui aparece no filtro de fazendas do
               cabeçalho, em todas as telas.</p>

            <form id="formFazenda" class="form-fazenda" autocomplete="off">
                <input type="hidden" id="fzId" value="">

                <label>Nome da fazenda *
                    <input type="text" id="fzNome" maxlength="120" required
                           placeholder="Fazenda Santa Clara">
                </label>
                <label>Cidade
                    <input type="text" id="fzCidade" maxlength="100" placeholder="Sorriso">
                </label>
                <label>UF
                    <input type="text" id="fzUf" maxlength="2" placeholder="MT"
                           style="text-transform:uppercase">
                </label>
                <label>Cultura
                    <input type="text" id="fzCultura" maxlength="60" placeholder="Soja">
                </label>
                <label>Área total (ha)
                    <input type="number" id="fzAreaTotal" min="0" step="0.01" placeholder="1250">
                </label>
                <label>Área monitorada (ha)
                    <input type="number" id="fzAreaMonit" min="0" step="0.01" placeholder="980">
                </label>
                <label>Latitude
                    <input type="number" id="fzLat" step="0.000001" placeholder="-12.5453">
                </label>
                <label>Longitude
                    <input type="number" id="fzLon" step="0.000001" placeholder="-55.7111">
                </label>

                <div class="form-acoes">
                    <button type="submit" class="page-btn primary" id="btnSalvarFazenda">Salvar fazenda</button>
                    <button type="button" class="page-btn" id="btnCancelarFazenda" hidden>Cancelar edição</button>
                    <span id="msgFazenda" class="msg-fazenda"></span>
                </div>
            </form>
        </div>

        <div class="page-card">
            <div class="page-toolbar">
                <h3>Fazendas cadastradas <span class="dica-inline">${itens.length}</span></h3>
                <div class="page-actions">
                    <button class="page-btn" id="btnRecarregarFazendas">↻ Recarregar</button>
                </div>
            </div>
            <table class="data-table" id="tabelaFazendas">
                <thead>
                    <tr><th>Nome</th><th>Cidade/UF</th><th>Cultura</th>
                        <th>Área total (ha)</th><th>Monitorada (ha)</th><th></th></tr>
                </thead>
                <tbody>${linhas || `<tr><td colspan="6" class="empty-state">Nenhuma fazenda cadastrada ainda.</td></tr>`}</tbody>
            </table>
        </div>`;
    }

    function prepararFazendas() {
        const form = document.getElementById("formFazenda");
        if (!form) return;
        const API = window.SOMPO_FAZENDAS;
        const msg = document.getElementById("msgFazenda");
        const campos = {
            id: document.getElementById("fzId"),
            nome: document.getElementById("fzNome"),
            cidade: document.getElementById("fzCidade"),
            uf: document.getElementById("fzUf"),
            cultura: document.getElementById("fzCultura"),
            area_total_ha: document.getElementById("fzAreaTotal"),
            area_monit_ha: document.getElementById("fzAreaMonit"),
            latitude: document.getElementById("fzLat"),
            longitude: document.getElementById("fzLon"),
        };

        function aviso(texto, tipo) {
            msg.textContent = texto || "";
            msg.className = "msg-fazenda" + (tipo ? " " + tipo : "");
        }

        function limpar() {
            form.reset();
            campos.id.value = "";
            document.getElementById("tituloFormFazenda").textContent = "Nova fazenda";
            document.getElementById("btnSalvarFazenda").textContent = "Salvar fazenda";
            document.getElementById("btnCancelarFazenda").hidden = true;
        }

        async function recarregar(texto, tipo) {
            const lista = await API.listar(true);
            await API.popularSelects(lista);
            const pv = document.getElementById("pageView");
            if (pv) {
                pv.innerHTML = renderFazendas(null, lista);
                prepararFazendas();
                if (texto) {
                    const m = document.getElementById("msgFazenda");
                    if (m) { m.textContent = texto; m.className = "msg-fazenda " + (tipo || "ok"); }
                }
            }
        }

        form.addEventListener("submit", async function (ev) {
            ev.preventDefault();
            const corpo = {
                nome: campos.nome.value.trim(),
                cidade: campos.cidade.value.trim(),
                uf: campos.uf.value.trim().toUpperCase(),
                cultura: campos.cultura.value.trim(),
                area_total_ha: campos.area_total_ha.value,
                area_monit_ha: campos.area_monit_ha.value,
                latitude: campos.latitude.value,
                longitude: campos.longitude.value,
            };
            if (!corpo.nome) { aviso("Informe o nome da fazenda.", "erro"); return; }
            if (corpo.area_monit_ha && corpo.area_total_ha &&
                Number(corpo.area_monit_ha) > Number(corpo.area_total_ha)) {
                aviso("A área monitorada não pode ser maior que a área total.", "erro");
                return;
            }

            const botao = document.getElementById("btnSalvarFazenda");
            botao.disabled = true;
            aviso("Salvando...");
            try {
                const id = campos.id.value;
                if (id) await API.atualizar(id, corpo);
                else await API.criar(corpo);
                await recarregar(id ? "Fazenda atualizada." : "Fazenda cadastrada.", "ok");
            } catch (e) {
                aviso(e.message, "erro");
                botao.disabled = false;
            }
        });

        document.getElementById("btnCancelarFazenda").addEventListener("click", limpar);

        const recarregarBtn = document.getElementById("btnRecarregarFazendas");
        if (recarregarBtn) recarregarBtn.addEventListener("click", () => recarregar());

        document.querySelectorAll("[data-editar]").forEach(botao => {
            botao.addEventListener("click", async function () {
                const id = this.dataset.editar;
                const lista = await API.listar();
                const f = lista.find(x => String(x.fazenda_id) === String(id));
                if (!f) return;
                campos.id.value = f.fazenda_id;
                campos.nome.value = f.nome || "";
                campos.cidade.value = f.cidade || "";
                campos.uf.value = f.uf || "";
                campos.cultura.value = f.cultura || "";
                campos.area_total_ha.value = f.area_total_ha != null ? f.area_total_ha : "";
                campos.area_monit_ha.value = f.area_monit_ha != null ? f.area_monit_ha : "";
                campos.latitude.value = f.latitude != null ? f.latitude : "";
                campos.longitude.value = f.longitude != null ? f.longitude : "";
                document.getElementById("tituloFormFazenda").textContent =
                    "Editando: " + f.nome;
                document.getElementById("btnSalvarFazenda").textContent = "Salvar alterações";
                document.getElementById("btnCancelarFazenda").hidden = false;
                aviso("");
                campos.nome.focus();
                campos.nome.scrollIntoView({ behavior: "smooth", block: "center" });
            });
        });

        document.querySelectorAll("[data-remover]").forEach(botao => {
            botao.addEventListener("click", async function () {
                const id = this.dataset.remover;
                const linha = this.closest("tr");
                const nome = linha ? linha.children[0].textContent : ("#" + id);
                // confirm() é bloqueante mas é o padrão que a pessoa espera aqui
                if (!window.confirm(`Remover a fazenda "${nome}"? Essa ação não pode ser desfeita.`)) return;
                this.disabled = true;
                try {
                    await API.remover(id);
                    await recarregar("Fazenda removida.", "ok");
                } catch (e) {
                    aviso(e.message, "erro");
                    this.disabled = false;
                }
            });
        });
    }

    function renderMonitoramento(d) {
        const selectFazenda = document.getElementById("fazenda");
        const nomeFazenda = selectFazenda ? selectFazenda.value : "Fazenda Tropa de Elite";
        const fDados = dadosFazendasMonitoramento[nomeFazenda] || dadosFazendasMonitoramento["Fazenda Tropa de Elite"];
        
        const uMin = d?.resumo?.umidade_ideal_min ?? d?.resumo?.umidade_min ?? 40;
        const uMax = d?.resumo?.umidade_ideal_max ?? d?.resumo?.umidade_max ?? 60;
        const areaTotal = d?.resumo?.area_total ?? 400;

        return `
            ${cabecalho("Operação em tempo real")}
            <div class="kpi-grid">
                <div class="kpi-card"><small>TRATORES EM OPERAÇÃO</small><strong>${fDados.tratoresEmOperacao}</strong><span>equipamentos ativos</span></div>
                <div class="kpi-card"><small>ÁREA MONITORADA</small><strong>${fDados.areaMonitorada}</strong><span>de ${areaTotal} ha</span></div>
                <div class="kpi-card"><small>UMIDADE DO SOLO</small><strong>${fDados.umidadeSolo}</strong><span>ideal: ${uMin}% - ${uMax}%</span></div>
                <div class="kpi-card"><small>ALERTAS ATIVOS</small><strong>${fDados.alertasAtivos}</strong><span>necessitam acompanhamento</span></div>
            </div>
            <div class="page-grid">
                <div class="page-card">
                    <h3>Mapa operacional</h3>
                    <div class="mapa-operacional" style="height: 400px; min-height: 400px; width: 100%; display: block; position: relative;"></div>
                </div>
                <div class="page-card status-equipamentos">
                    <h3>Status dos equipamentos</h3>
                    <table class="data-table"><thead><tr><th>Trator</th><th>Status</th><th>Velocidade</th></tr></thead><tbody></tbody></table>
                </div>
            </div>`;
    }

    function renderSinistros(d) {
        const alertas = d.alertas || [];
        return `
            ${cabecalho("Ocorrências e sinistros")}
            <div class="kpi-grid">
                <div class="kpi-card"><small>OCORRÊNCIAS RECENTES</small><strong>${alertas.length}</strong><span>registros disponíveis</span></div>
                <div class="kpi-card"><small>ALTA PRIORIDADE</small><strong>${alertas.filter(a => a.nivel === 'Alta').length}</strong><span>atenção imediata</span></div>
                <div class="kpi-card"><small>MÉDIA PRIORIDADE</small><strong>${alertas.filter(a => a.nivel === 'Média').length}</strong><span>acompanhar</span></div>
                <div class="kpi-card"><small>BAIXA PRIORIDADE</small><strong>${alertas.filter(a => a.nivel === 'Baixa').length}</strong><span>monitoramento</span></div>
            </div>
            <div class="page-card"><h3>Histórico de ocorrências</h3>
                <table class="data-table"><thead><tr><th>Horário</th><th>Ocorrência</th><th>Descrição</th><th>Nível</th></tr></thead><tbody>
                    ${alertas.map(a => `<tr><td>${a.hora}</td><td><strong>${a.tipo}</strong></td><td>${a.descricao}</td><td><span class="badge ${a.nivel === 'Alta' ? 'red' : a.nivel === 'Média' ? 'yellow' : 'blue'}">${a.nivel}</span></td></tr>`).join("")}
                </tbody></table>
            </div>`;
    }

    function renderTratores(d, equipamentos) {
        const t = d.tratores || [];
        return renderFrotaOperacional(t) + renderCadastroEquipamentos(equipamentos);
    }

    function renderFrotaOperacional(t) {
        return `
            ${cabecalho("Frota de tratores")}
            <div class="page-card">
                <div class="page-toolbar"><h2>Frota em operação</h2><select data-filtro-status><option value="">Todos</option><option>Em operação</option><option>Parado</option></select></div>
                <table class="data-table"><thead><tr><th>Trator</th><th>Operador</th><th>Status</th><th>Combustível</th><th>Distância</th><th>Área</th></tr></thead><tbody>
                    ${t.map(x => {
                        const combustivel = x.combustivel ?? x.gasolina ?? x.combustivel_nivel ?? 100;
                        const distancia = x.distancia ?? x.distancia_km ?? 0;
                        const area = x.area_trabalhada ?? x.area ?? x.area_ha ?? 0;
                        
                        return `
                        <tr data-status="${x.status}">
                            <td><strong>${x.nome || x.id}</strong></td>
                            <td>${x.operador || 'Não informado'}</td>
                            <td><span class="badge ${x.status === 'Em operação' ? 'green' : 'red'}">${x.status}</span></td>
                            <td>${combustivel}%<div class="progress"><span style="width:${combustivel}%"></span></div></td>
                            <td>${distancia} km</td>
                            <td>${area} ha</td>
                        </tr>`;
                    }).join("")}
                </tbody></table>
            </div>`;
    }

    /* Cadastro patrimonial dos equipamentos. Fica na mesma aba, mas é uma
       lista separada da de cima: aquela mostra o que tem telemetria chegando,
       esta mostra o que está registrado na apólice. Cadastrar aqui não altera
       KPI, mapa nem dashboard. */
    function renderCadastroEquipamentos(equipamentos) {
        const esc = window.SOMPO_ESCAPAR;
        const API = window.SOMPO_EQUIPAMENTOS;

        if (equipamentos === null || equipamentos === undefined) {
            return `
            <div id="blocoCadastroEquip">
                <div class="page-card">
                    <h3>Cadastro de equipamentos</h3>
                    <p class="dica">Não foi possível carregar o cadastro agora.
                       A lista de operação acima continua funcionando.</p>
                </div>
            </div>`;
        }

        const itens = Array.isArray(equipamentos) ? equipamentos : [];
        const moeda = v => v === null || v === undefined || v === ""
            ? "—"
            : Number(v).toLocaleString("pt-BR",
                { style: "currency", currency: "BRL", maximumFractionDigits: 0 });

        const linhas = itens.map(e => `
            <tr data-eid="${e.equipamento_id}">
                <td><strong>${esc(e.codigo)}</strong></td>
                <td>${esc(e.tipo || "—")}</td>
                <td>${esc([e.marca, e.modelo].filter(Boolean).join(" ") || "—")}</td>
                <td>${e.ano_fabricacao || "—"}</td>
                <td>${moeda(e.valor_segurado)}</td>
                <td>${e.horimetro != null ? Number(e.horimetro).toLocaleString("pt-BR") + " h" : "—"}</td>
                <td><span class="badge ${e.status === "Em operação" ? "green"
                        : e.status === "Manutenção" ? "yellow"
                        : e.status === "Inativo" ? "red" : "blue"}">${esc(e.status)}</span></td>
                <td class="acoes-fazenda">
                    <button class="page-btn" data-editar-eq="${e.equipamento_id}">Editar</button>
                    <button class="page-btn perigo" data-remover-eq="${e.equipamento_id}">Remover</button>
                </td>
            </tr>`).join("");

        const opcoesTipo = API.TIPOS.map(t => `<option>${t}</option>`).join("");
        const opcoesStatus = API.STATUS.map(s => `<option>${s}</option>`).join("");

        return `
        <div id="blocoCadastroEquip">
        <div class="page-card">
            <h3 id="tituloFormEquip">Cadastrar equipamento</h3>
            <p class="dica">Registro patrimonial da frota da fazenda selecionada no
               cabeçalho. É independente da lista de operação acima, que vem da
               telemetria.</p>

            <form id="formEquip" class="form-fazenda" autocomplete="off">
                <input type="hidden" id="eqId" value="">

                <label>Código *
                    <input type="text" id="eqCodigo" maxlength="30" required
                           placeholder="Trator 03">
                </label>
                <label>Tipo
                    <select id="eqTipo">${opcoesTipo}</select>
                </label>
                <label>Marca
                    <input type="text" id="eqMarca" maxlength="60" placeholder="John Deere">
                </label>
                <label>Modelo
                    <input type="text" id="eqModelo" maxlength="60" placeholder="6110J">
                </label>
                <label>Ano de fabricação
                    <input type="number" id="eqAno" min="1950" max="2100" placeholder="2021">
                </label>
                <label>Chassi
                    <input type="text" id="eqChassi" maxlength="40" placeholder="1H0M2710TKM">
                </label>
                <label>Valor segurado (R$)
                    <input type="number" id="eqValor" min="0" step="0.01" placeholder="480000">
                </label>
                <label>Horímetro (h)
                    <input type="number" id="eqHorimetro" min="0" step="0.1" placeholder="3200">
                </label>
                <label>Status
                    <select id="eqStatus">${opcoesStatus}</select>
                </label>

                <div class="form-acoes">
                    <button type="submit" class="page-btn primary" id="btnSalvarEquip">Salvar equipamento</button>
                    <button type="button" class="page-btn" id="btnCancelarEquip" hidden>Cancelar edição</button>
                    <span id="msgEquip" class="msg-fazenda"></span>
                </div>
            </form>
        </div>

        <div class="page-card">
            <div class="page-toolbar">
                <h3>Equipamentos cadastrados <span class="dica-inline">${itens.length}</span></h3>
                <div class="page-actions">
                    <button class="page-btn" id="btnRecarregarEquip">↻ Recarregar</button>
                </div>
            </div>
            <table class="data-table" id="tabelaEquip">
                <thead>
                    <tr><th>Código</th><th>Tipo</th><th>Marca/Modelo</th><th>Ano</th>
                        <th>Valor segurado</th><th>Horímetro</th><th>Status</th><th></th></tr>
                </thead>
                <tbody>${linhas || `<tr><td colspan="8" class="empty-state">Nenhum equipamento cadastrado para esta fazenda.</td></tr>`}</tbody>
            </table>
        </div>
        </div>`;
    }

    function prepararEquipamentos() {
        const form = document.getElementById("formEquip");
        if (!form) return;
        const API = window.SOMPO_EQUIPAMENTOS;
        const msg = document.getElementById("msgEquip");
        const c = {
            id: document.getElementById("eqId"),
            codigo: document.getElementById("eqCodigo"),
            tipo: document.getElementById("eqTipo"),
            marca: document.getElementById("eqMarca"),
            modelo: document.getElementById("eqModelo"),
            ano: document.getElementById("eqAno"),
            chassi: document.getElementById("eqChassi"),
            valor: document.getElementById("eqValor"),
            horimetro: document.getElementById("eqHorimetro"),
            status: document.getElementById("eqStatus"),
        };

        function aviso(texto, tipo) {
            msg.textContent = texto || "";
            msg.className = "msg-fazenda" + (tipo ? " " + tipo : "");
        }

        function limpar() {
            form.reset();
            c.id.value = "";
            document.getElementById("tituloFormEquip").textContent = "Cadastrar equipamento";
            document.getElementById("btnSalvarEquip").textContent = "Salvar equipamento";
            document.getElementById("btnCancelarEquip").hidden = true;
        }

        /* Redesenha SÓ o bloco de cadastro. A tabela de operação acima não é
           tocada, então nada do que já estava na tela se perde. */
        async function recarregar(texto, tipo) {
            const bloco = document.getElementById("blocoCadastroEquip");
            if (!bloco) return;
            const lista = await API.listar();
            const temp = document.createElement("div");
            temp.innerHTML = renderCadastroEquipamentos(lista);
            bloco.replaceWith(temp.firstElementChild);
            prepararEquipamentos();
            if (texto) {
                const m = document.getElementById("msgEquip");
                if (m) { m.textContent = texto; m.className = "msg-fazenda " + (tipo || "ok"); }
            }
        }

        form.addEventListener("submit", async function (ev) {
            ev.preventDefault();
            const corpo = {
                fazenda_id: await API.fazendaAtualId(),
                codigo: c.codigo.value.trim(),
                tipo: c.tipo.value,
                marca: c.marca.value.trim(),
                modelo: c.modelo.value.trim(),
                ano_fabricacao: c.ano.value,
                chassi: c.chassi.value.trim(),
                valor_segurado: c.valor.value,
                horimetro: c.horimetro.value,
                status: c.status.value,
            };
            if (!corpo.codigo) { aviso("Informe o código do equipamento.", "erro"); return; }

            const botao = document.getElementById("btnSalvarEquip");
            botao.disabled = true;
            aviso("Salvando...");
            try {
                const id = c.id.value;
                if (id) await API.atualizar(id, corpo);
                else await API.criar(corpo);
                await recarregar(id ? "Equipamento atualizado." : "Equipamento cadastrado.", "ok");
            } catch (e) {
                aviso(e.message, "erro");
                botao.disabled = false;
            }
        });

        document.getElementById("btnCancelarEquip").addEventListener("click", limpar);

        const recarregarBtn = document.getElementById("btnRecarregarEquip");
        if (recarregarBtn) recarregarBtn.addEventListener("click", () => recarregar());

        document.querySelectorAll("[data-editar-eq]").forEach(botao => {
            botao.addEventListener("click", async function () {
                const id = this.dataset.editarEq;
                const lista = await API.listar();
                const e = lista.find(x => String(x.equipamento_id) === String(id));
                if (!e) return;
                c.id.value = e.equipamento_id;
                c.codigo.value = e.codigo || "";
                c.tipo.value = e.tipo || "Trator";
                c.marca.value = e.marca || "";
                c.modelo.value = e.modelo || "";
                c.ano.value = e.ano_fabricacao || "";
                c.chassi.value = e.chassi || "";
                c.valor.value = e.valor_segurado != null ? e.valor_segurado : "";
                c.horimetro.value = e.horimetro != null ? e.horimetro : "";
                c.status.value = e.status || "Parado";
                document.getElementById("tituloFormEquip").textContent =
                    "Editando: " + e.codigo;
                document.getElementById("btnSalvarEquip").textContent = "Salvar alterações";
                document.getElementById("btnCancelarEquip").hidden = false;
                aviso("");
                c.codigo.focus();
                c.codigo.scrollIntoView({ behavior: "smooth", block: "center" });
            });
        });

        document.querySelectorAll("[data-remover-eq]").forEach(botao => {
            botao.addEventListener("click", async function () {
                const id = this.dataset.removerEq;
                const linha = this.closest("tr");
                const codigo = linha ? linha.children[0].textContent : ("#" + id);
                if (!window.confirm(`Remover o equipamento "${codigo}"? ` +
                    `O sensor que estiver ligado a ele continua existindo, só deixa ` +
                    `de ficar associado.`)) return;
                this.disabled = true;
                try {
                    await API.remover(id);
                    await recarregar("Equipamento removido.", "ok");
                } catch (e) {
                    aviso(e.message, "erro");
                    this.disabled = false;
                }
            });
        });
    }

    function renderClima(d) {
        const selectHeader = document.getElementById("fazenda");
        const fazendaAtual = selectHeader ? selectHeader.value : "Fazenda Tropa de Elite";
        const c = dadosClimaFazendas[fazendaAtual] || dadosClimaFazendas["Fazenda Tropa de Elite"];

        return `
            ${cabecalho("Condições meteorológicas")}
            <div class="kpi-grid">
                <div class="kpi-card"><small>TEMPERATURA</small><strong>${c.temperatura}</strong><span>Sensação: ${c.sensacao}</span></div>
                <div class="kpi-card"><small>UMIDADE</small><strong>${c.umidade}</strong><span>umidade relativa do ar</span></div>
                <div class="kpi-card"><small>VENTO</small><strong>${c.vento}</strong><span>condição atual</span></div>
                <div class="kpi-card"><small>RADIAÇÃO UV</small><strong>${c.uv}</strong><span>atenção recomendada</span></div>
            </div>
            <div class="page-grid">
                <div class="page-card"><h3>Previsão para hoje</h3><table class="data-table"><thead><tr><th>Horário</th><th>Temperatura</th><th>Condição</th></tr></thead><tbody>
                    ${(d.previsao || []).map(p => `<tr><td>${p.hora}</td><td><strong>${p.temperatura}°C</strong></td><td>☀ Ensolarado</td></tr>`).join("")}
                </tbody></table></div>
                <div class="page-card"><h3>Outras condições</h3><table class="data-table"><tr><td>Chuva</td><td><strong>${c.chuva}</strong></td></tr><tr><td>Pressão</td><td><strong>${c.pressao}</strong></td></tr><tr><td>Condição</td><td><strong>${c.condicao}</strong></td></tr></table></div>
            </div>`;
    }

    function renderAlertas(d) {
        return `
            ${cabecalho("Central de alertas")}
            <div class="page-card">
                ${(d.alertas || []).map(a => `<div class="alert-big"><div class="icon">⚠</div><div><strong>${a.tipo}</strong><p>${a.descricao}</p><span class="badge ${a.nivel === 'Alta' ? 'red' : a.nivel === 'Média' ? 'yellow' : 'blue'}">${a.nivel}</span></div><small>${a.hora}</small></div>`).join("")}
            </div>`;
    }

    // ------------------------------------------------------------------
    // PREVISAO DE SINISTROS — alimentada pelo modelo com dados do ESP32
    // `extra` vem de GET /api/previsao (nuvem). Se vier nulo, cai para o
    // calculo local em cima de `d` para a tela nunca ficar vazia.
    // ------------------------------------------------------------------
    const ROTULO_FATOR = {
        temperatura_c: "Temperatura (°C)",
        umidade_pct: "Umidade do ar (%)",
        indice_poeira: "Índice de poeira",
        vibracao_magnitude: "Vibração (m/s²)",
        inclinacao_graus: "Inclinação (°)",
        obstaculo_detectado: "Obstáculo à frente"
    };
    const rotulo = f => ROTULO_FATOR[f] || f;

    function renderPrevisao(d, extra) {
        const p = extra || { origem: "demo", itens: [], media_score: 0 };
        const num = v => Number(v ?? 0) || 0;
        const itens = (p.itens || []).map(i => Object.assign({}, i, {
            score: num(i.score),
            fatores: (i.fatores || []).map(f => Object.assign({}, f, {
                valor: num(f.valor), contribuicao: num(f.contribuicao)
            }))
        }));
        const media = num(p.media_score);
        const cor = media >= 70 ? "red" : media >= 40 ? "yellow" : "green";
        const aoVivo = p.origem === "tempo_real";

        const cards = itens.map(i => {
            const c = i.score >= 70 ? "red" : i.score >= 40 ? "yellow" : "green";
            const quando = i.atualizado_em
                ? new Date(i.atualizado_em * 1000).toLocaleTimeString("pt-BR")
                : "-";
            const fatores = (i.fatores || []).slice(0, 3).map(f =>
                `<tr><td>${rotulo(f.fator)}</td><td>${f.valor ?? "-"}</td>
                     <td><span class="badge ${f.contribuicao > 0 ? "red" : "green"}">
                     ${f.contribuicao > 0 ? "+" : ""}${f.contribuicao.toFixed(3)}</span></td></tr>`
            ).join("");
            return `
            <div class="page-card">
                <div class="page-toolbar">
                    <h3>${i.trator || i.device_id}</h3>
                    <span class="badge ${c}">${i.classe}</span>
                </div>
                <div class="risk-score"><strong>${i.score}%</strong>
                    <small>probabilidade de sinistro nas próximas 24h</small></div>
                <p style="margin:10px 0;font-size:13px;color:#4a5568">${i.recomendacao || ""}</p>
                <small>Principais fatores</small>
                <table class="data-table"><thead><tr><th>Fator</th><th>Valor</th><th>Peso</th></tr></thead>
                <tbody>${fatores || '<tr><td colspan="3">—</td></tr>'}</tbody></table>
                <small style="color:#a0aec0">device ${i.device_id} · leitura de ${quando}
                       · modelo ${i.modelo || "-"}</small>
            </div>`;
        }).join("");

        return `
            ${cabecalho("Análise de risco" + (aoVivo ? " — em tempo real" : ""))}
            ${p.aviso ? `<div class="page-card empty-state">${p.aviso}</div>` : ""}
            <div class="kpi-grid">
                <div class="kpi-card"><small>RISCO MÉDIO DA FROTA</small>
                    <strong class="${cor}">${media}%</strong>
                    <span>${p.classe_geral || "—"}</span></div>
                <div class="kpi-card"><small>EQUIPAMENTOS AVALIADOS</small>
                    <strong>${itens.length}</strong><span>com leitura recente</span></div>
                <div class="kpi-card"><small>EM RISCO ALTO</small>
                    <strong>${itens.filter(i => i.score >= 70).length}</strong>
                    <span>ação imediata</span></div>
                <div class="kpi-card"><small>ORIGEM DOS DADOS</small>
                    <strong style="font-size:20px">${aoVivo ? "ESP32" : "demo"}</strong>
                    <span>${aoVivo ? "telemetria ao vivo" : "dados prontos"}</span></div>
            </div>
            <div class="page-grid">${cards || '<div class="page-card empty-state">Nenhuma leitura recebida. Ligue o ESP32 ou rode o simulador.</div>'}</div>
            <div class="page-card">
                <div class="page-toolbar"><h3>Simular um cenário no modelo</h3>
                    <button class="page-btn primary" id="btnSimular">Calcular risco</button></div>
                <p style="font-size:13px;color:#718096;margin:0 0 12px">
                    As cinco entradas que o kit realmente mede. O índice de poeira e a
                    magnitude da vibração são derivados aqui do mesmo jeito que na nuvem.
                </p>
                <div class="kpi-grid">
                    <label class="kpi-card"><small>TEMPERATURA (°C) · DHT22</small>
                        <input id="simTemp" type="number" value="34" step="0.5"></label>
                    <label class="kpi-card"><small>UMIDADE (%) · DHT22</small>
                        <input id="simUmid" type="number" value="38"></label>
                    <label class="kpi-card"><small>VIBRAÇÃO (0–1) · MPU6050</small>
                        <input id="simVib" type="number" value="0.45" step="0.05" min="0" max="1"></label>
                    <label class="kpi-card"><small>INCLINAÇÃO (°) · MPU6050</small>
                        <input id="simIncl" type="number" value="8" step="1" min="0" max="90"></label>
                    <label class="kpi-card"><small>OBSTÁCULO · SENSOR IR</small>
                        <select id="simObst">
                            <option value="0">0 — caminho livre</option>
                            <option value="1">1 — algo a menos de 40 cm</option>
                        </select></label>
                </div>
                <div id="simDerivadas" class="empty-state"></div>
                <div id="simResultado" class="empty-state">Preencha e clique em "Calcular risco".</div>
            </div>`;
    }

    // As MESMAS derivações de cloud/lambda_ingest/features.py.
    // Ficam repetidas aqui só para a tela mostrar o valor antes de enviar —
    // quem decide continua sendo o servidor.
    function derivar(temperatura_c, umidade_pct, pot, inclinacao_graus, obstaculo) {
        return {
            temperatura_c,
            umidade_pct,
            indice_poeira: Math.max(0, Math.min(100, 120 - 1.3 * umidade_pct)),
            vibracao_magnitude: 9.80665 + pot * 10.0,
            inclinacao_graus,
            obstaculo_detectado: obstaculo
        };
    }

    async function simularCenario() {
        const v = id => parseFloat(document.getElementById(id).value) || 0;
        const features = derivar(v("simTemp"), v("simUmid"), v("simVib"),
                                 v("simIncl"), v("simObst"));
        document.getElementById("simDerivadas").innerHTML =
            `<small>derivadas: índice de poeira <strong>${features.indice_poeira.toFixed(1)}</strong>
             · vibração <strong>${features.vibracao_magnitude.toFixed(2)} m/s²</strong>
             (9,81 = repouso) · inclinação <strong>${features.inclinacao_graus.toFixed(0)}°</strong>
             · obstáculo <strong>${features.obstaculo_detectado ? "sim" : "não"}</strong></small>`;
        const alvo = document.getElementById("simResultado");
        alvo.innerHTML = "Consultando o modelo...";
        try {
            const r = await window.apiFetch("/predict", null, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ features })
            });
            const c = r.score >= 70 ? "red" : r.score >= 40 ? "yellow" : "green";
            alvo.innerHTML = `
                <div class="risk-score"><strong>${r.score}%</strong>
                <small>${r.recomendacao || ""}</small></div>
                <span class="badge ${c}">${r.classe}</span>
                <small style="margin-left:8px;color:#a0aec0">modelo: ${r.modelo}</small>
                <table class="data-table" style="margin-top:10px">
                  <thead><tr><th>Fator</th><th>Valor</th><th>Contribuição</th></tr></thead>
                  <tbody>${(r.fatores || []).map(f =>
                    `<tr><td>${rotulo(f.fator)}</td><td>${f.valor}</td><td>${Number(f.contribuicao ?? 0).toFixed(3)}</td></tr>`
                  ).join("")}</tbody></table>`;
        } catch (e) {
            alvo.innerHTML = "Não foi possível consultar o modelo: " + e.message;
        }
    }

    // ------------------------------------------------------------------
    // RELATORIOS — telemetria real + sinistros/apolices do RDS
    // ------------------------------------------------------------------
    function renderRelatorios(d, extra) {
        const r = extra || {};
        const t = r.telemetria_24h || {};
        const aoVivo = r.origem === "tempo_real";
        const moeda = v => v == null ? "—" :
            Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

        return `
            <div class="page-toolbar"><div><h2>Relatório operacional — ${r.fazenda || ""}</h2>
                <small>gerado em ${r.gerado_em ? new Date(r.gerado_em).toLocaleString("pt-BR") : "-"}
                · origem: ${aoVivo ? "telemetria em tempo real" : "dados de demonstração"}</small></div>
                <div class="page-actions">
                    <button class="page-btn" id="btnAtualizar">↻ Atualizar</button>
                    <button class="page-btn primary" id="btnBaixarCsv">⤓ Exportar CSV</button>
                </div></div>
            ${r.aviso ? `<div class="page-card empty-state">${r.aviso}</div>` : ""}
            <div class="kpi-grid">
                <div class="kpi-card"><small>LEITURAS EM 24H</small><strong>${t.leituras ?? 0}</strong>
                    <span>${t.devices ?? 0} dispositivo(s)</span></div>
                <div class="kpi-card"><small>TEMPERATURA MÉDIA</small>
                    <strong>${t.temperatura_media ?? "—"}°</strong><span>máx ${t.temperatura_max ?? "—"}°</span></div>
                <div class="kpi-card"><small>INCLINAÇÃO MÁXIMA</small>
                    <strong>${t.inclinacao_max ?? "—"}°</strong><span>limite: 25°</span></div>
                <div class="kpi-card"><small>EVENTOS CRÍTICOS</small>
                    <strong>${t.eventos_inclinacao_critica ?? 0}</strong><span>inclinação acima do limite</span></div>
            </div>
            <div class="page-grid">
                <div class="page-card"><h3>Sinistros no período</h3>
                    <table class="data-table"><thead><tr><th>Número</th><th>Tipo</th><th>Status</th>
                    <th>Estimado</th><th>Indenizado</th></tr></thead><tbody>
                    ${(r.sinistros || []).map(s => `<tr><td><strong>${s.numero}</strong></td><td>${s.tipo}</td>
                      <td><span class="badge ${s.status === "PAGO" ? "green" : s.status === "ABERTO" ? "red" : "yellow"}">${s.status}</span></td>
                      <td>${moeda(s.valor_estimado)}</td><td>${moeda(s.valor_indenizado)}</td></tr>`).join("")
                      || '<tr><td colspan="5">Nenhum sinistro no período.</td></tr>'}
                    </tbody></table></div>
                <div class="page-card"><h3>Apólices vinculadas</h3>
                    <table class="data-table"><thead><tr><th>Número</th><th>Produto</th>
                    <th>Prêmio</th><th>Fator de risco</th></tr></thead><tbody>
                    ${(r.apolices || []).map(a => `<tr><td><strong>${a.numero}</strong></td><td>${a.produto}</td>
                      <td>${moeda(a.premio_mensal)}</td>
                      <td><span class="badge ${a.fator_risco > 1 ? "red" : "green"}">${a.fator_risco}</span></td></tr>`).join("")
                      || '<tr><td colspan="4">—</td></tr>'}
                    </tbody></table></div>
            </div>
            <div class="page-card"><h3>Alertas registrados</h3>
                <table class="data-table"><thead><tr><th>Hora</th><th>Tipo</th><th>Nível</th>
                <th>Descrição</th><th>Dispositivo</th></tr></thead><tbody>
                ${(r.alertas_recentes || []).map(a => `<tr><td>${a.hora || ""}</td><td>${a.tipo}</td>
                  <td><span class="badge ${a.nivel === "Alta" ? "red" : a.nivel === "Média" ? "yellow" : "blue"}">${a.nivel}</span></td>
                  <td>${a.descricao || ""}</td><td>${a.device_id || "—"}</td></tr>`).join("")
                  || '<tr><td colspan="5">Nenhum alerta no período.</td></tr>'}
                </tbody></table></div>`;
    }

    function renderConfiguracoes() {
        return `
            ${cabecalho("Preferências do sistema", false)}
            <div class="page-grid">
                <div class="page-card"><h3>Notificações</h3>
                    <div class="setting-row"><div><strong>Alertas de temperatura</strong><small>Notificar quando a temperatura ultrapassar o limite.</small></div><label class="switch"><input type="checkbox" checked><span></span></label></div>
                    <div class="setting-row"><div><strong>Parada de trator</strong><small>Notificar quando um equipamento ficar parado.</small></div><label class="switch"><input type="checkbox" checked><span></span></label></div>
                    <div class="setting-row"><div><strong>Previsão de chuva</strong><small>Receber avisos de chuva forte.</small></div><label class="switch"><input type="checkbox" checked><span></span></label></div>
                </div>
                <div class="page-card"><h3>Regras de monitoramento</h3>
                    <div class="setting-row"><div><strong>Umidade mínima do solo</strong><small>Limite configurado</small></div><strong>40%</strong></div>
                    <div class="setting-row"><div><strong>Umidade máxima do solo</strong><small>Limite configurado</small></div><strong>60%</strong></div>
                    <div class="setting-row"><div><strong>Atualização automática</strong><small>Intervalo do dashboard</small></div><strong>10s</strong></div>
                </div>
            </div>`;
    }

    window.abrirPaginaInterna = abrirPagina;
})();

let mapaMonitoramentoLeaflet = null;
let marcadoresTratoresGroup = null;

const dadosFazendasMonitoramento = {
    "Fazenda Tropa de Elite": {
        coords: [-22.125, -51.388],
        tratoresEmOperacao: "2",
        areaMonitorada: "320 ha",
        umidadeSolo: "38%",
        alertasAtivos: "5",
        equipamentos: [
            { id: "Trator 01", operador: "Carlos Silva", status: "Em operação", badgeClass: "status-green", velocidade: "12 km/h", lat: -22.123, lng: -51.386 },
            { id: "Trator 02", operador: "João Santos", status: "Parado", badgeClass: "status-red", velocidade: "0 km/h", lat: -22.127, lng: -51.391 },
            { id: "Trator 03", operador: "Pedro Costa", status: "Em operação", badgeClass: "status-green", velocidade: "8 km/h", lat: -22.124, lng: -51.382 }
        ]
    },
    "Fazenda Sompo": {
        coords: [-20.538, -47.400],
        tratoresEmOperacao: "4",
        areaMonitorada: "180 ha",
        umidadeSolo: "65%",
        alertasAtivos: "1",
        equipamentos: [
            { id: "Trator A1", operador: "Roberto Alves", status: "Em operação", badgeClass: "status-green", velocidade: "10 km/h", lat: -20.536, lng: -47.399 },
            { id: "Trator A2", operador: "Lucas Mendes", status: "Em operação", badgeClass: "status-green", velocidade: "14 km/h", lat: -20.540, lng: -47.403 }
        ]
    }
};

const dadosClimaFazendas = {
    "Fazenda Tropa de Elite": {
        temperatura: "24°C",
        sensacao: "26°C",
        condicao: "Ensolarado",
        umidade: "60%",
        vento: "12 km/h",
        chuva: "0 mm",
        pressao: "1013 hPa",
        uv: "Alto"
    },
    "Fazenda Sompo": {
        temperatura: "19°C",
        sensacao: "19°C",
        condicao: "Chuvoso",
        umidade: "82%",
        vento: "24 km/h",
        chuva: "15 mm",
        pressao: "1008 hPa",
        uv: "Baixo"
    }
};

function renderizarMonitoramento() {
    const selectFazenda = document.getElementById("fazenda");
    const nomeFazenda = selectFazenda ? selectFazenda.value : "Fazenda Tropa de Elite";
    const dados = dadosFazendasMonitoramento[nomeFazenda] || dadosFazendasMonitoramento["Fazenda Tropa de Elite"];

    const tabelaBody = document.querySelector(".status-equipamentos tbody") || document.querySelector("table tbody");
    if (tabelaBody) {
        tabelaBody.innerHTML = dados.equipamentos.map(eq => `
            <tr>
                <td>
                    <strong>${eq.id}</strong><br>
                    <small style="color:#718096;">${eq.operador}</small>
                </td>
                <td>
                    <span class="badge ${eq.badgeClass}" style="padding: 4px 8px; border-radius: 12px; font-size: 11px; ${eq.badgeClass === 'status-green' ? 'background:#e6fffa; color:#234e52;' : 'background:#fff5f5; color:#742a2a;'}">
                        ${eq.status}
                    </span>
                </td>
                <td><strong>${eq.velocidade}</strong></td>
            </tr>
        `).join("");
    }

    const containerMapa = document.querySelector(".mapa-operacional");
    
    if (containerMapa) {
        containerMapa.innerHTML = `<div id="mapaSateliteDiv" style="width:100%; height:100%; min-height:380px; border-radius:8px; z-index:1; position:relative;"></div>`;

        setTimeout(() => {
            const elMapa = document.getElementById("mapaSateliteDiv");
            if (!elMapa || typeof L === "undefined") {
                console.error("Leaflet não encontrado. Verifique se as tags do Leaflet estão no HTML.");
                return;
            }

            if (mapaMonitoramentoLeaflet) {
                mapaMonitoramentoLeaflet.remove();
                mapaMonitoramentoLeaflet = null;
            }

            mapaMonitoramentoLeaflet = L.map("mapaSateliteDiv").setView(dados.coords, 14);

            L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom: 19,
                attribution: '&copy; OpenStreetMap'
            }).addTo(mapaMonitoramentoLeaflet);

            marcadoresTratoresGroup = L.layerGroup().addTo(mapaMonitoramentoLeaflet);

            dados.equipamentos.forEach(eq => {
                let marker = L.marker([eq.lat, eq.lng]).addTo(marcadoresTratoresGroup);
                marker.bindPopup(`
                    <div style="font-family:sans-serif; font-size:12px;">
                        <strong style="color:#2b6cb0;">🚜 ${eq.id}</strong><br>
                        <b>Operador:</b> ${eq.operador}<br>
                        <b>Status:</b> ${eq.status}<br>
                        <b>Velocidade:</b> ${eq.velocidade}
                    </div>
                `);
            });

            mapaMonitoramentoLeaflet.invalidateSize();
            setTimeout(() => {
                if (mapaMonitoramentoLeaflet) mapaMonitoramentoLeaflet.invalidateSize();
            }, 200);
        }, 100);
    }
}

function mudarFazendaGlobal(valor) {
    const hash = window.location.hash.replace("#", "").trim();
    const abaAtual = hash ? hash : "dashboard";

    // Abas cujo conteúdo depende da fazenda escolhida precisam ser
    // redesenhadas na troca. "tratores" entrou aqui porque o cadastro de
    // equipamentos é por fazenda — sem isso a tabela ficava mostrando os
    // equipamentos da fazenda anterior.
    const porFazenda = { monitoramento: "Monitoramento", clima: "Clima",
                         tratores: "Tratores" };
    const alvo = porFazenda[abaAtual];
    if (alvo && typeof window.abrirPaginaInterna === "function") {
        window.abrirPaginaInterna(alvo, false);
    }
}

document.addEventListener("change", function(e) {
    if (e.target && e.target.id === "fazenda") {
        mudarFazendaGlobal(e.target.value);
    }
});