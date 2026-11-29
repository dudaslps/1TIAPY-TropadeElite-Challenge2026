// ============================================================================
// DASHBOARD — carrega os dados da API e pinta a tela.
//
// Mudanças em relação à versão original:
//   * usa window.apiFetch (config.js): funciona igual no Flask e no S3+Cognito
//   * tolera campos ausentes (o backend antigo não mandava clima/previsao e
//     isso derrubava a função inteira no primeiro undefined)
//   * atualiza o selo "tempo real / demonstração" conforme o campo `origem`
//   * expõe window.carregarDashboard para as abas poderem chamar de volta
// ============================================================================

function fazendaSelecionada() {
    const el = document.getElementById("fazenda");
    const opcao = el && el.selectedOptions && el.selectedOptions[0];
    return {
        nome: el ? el.value : "Fazenda Tropa de Elite",
        id: opcao && opcao.dataset && opcao.dataset.id
            ? Number(opcao.dataset.id) : null
    };
}

function definir(id, valor) {
    const el = document.getElementById(id);
    if (el && valor !== undefined && valor !== null) el.textContent = valor;
}

function atualizarSelo(dados) {
    const selo = document.getElementById("seloOrigem");
    if (!selo) return;
    const real = dados.origem === "tempo_real";
    selo.className = "selo-origem " + (real ? "selo-real" : "selo-demo");
    const fonte = dados.fonte ? " · " + dados.fonte : "";
    selo.textContent = real ? "● tempo real (ESP32)" + fonte
                            : "● dados de demonstração";
    if (dados.ultima_leitura_em) {
        const seg = Math.round(Date.now() / 1000 - dados.ultima_leitura_em);
        selo.title = "Última leitura há " + seg + "s";
    }
}

async function carregarDashboard() {
    try {
        const fazenda = fazendaSelecionada();
        const parametros = { fazenda: fazenda.nome };
        if (Number.isInteger(fazenda.id) && fazenda.id > 0) {
            parametros.fazenda_id = fazenda.id;
        }
        const dados = await window.apiFetch("/dashboard", parametros);
        if (!dados) return;
        window.__dadosDashboard = dados;      // as abas reaproveitam

        const r = dados.resumo || {};
        definir("tratoresAtivos", r.tratores_ativos);
        definir("temperaturaMedia", r.temperatura_media);
        definir("umidadeSolo", r.umidade_solo);
        definir("areaMonitorada", r.area_monitorada);
        definir("alertasAtivos", r.alertas_ativos);
        definir("tempoResposta", r.tempo_resposta);
        definir("badgeAlertas", r.alertas_ativos);

        const c = dados.clima || {};
        definir("nomeFazendaClima", dados.fazenda);
        if (c.temperatura !== undefined) definir("climaTemperatura", c.temperatura + "°");
        if (c.umidade !== undefined) definir("climaUmidade", c.umidade + "%");
        if (c.vento !== undefined) definir("climaVento", c.vento + " km/h");
        if (c.chuva !== undefined) definir("climaChuva", c.chuva + " mm");
        if (c.pressao !== undefined) definir("climaPressao", c.pressao + " hPa");
        definir("climaUV", c.radiacao_uv);

        const box = document.getElementById("previsao");
        if (box) {
            box.innerHTML = (dados.previsao || []).map(p => `
                <div class="forecast-item">
                    <small>${p.hora}</small>
                    <span>☀</span>
                    <strong>${p.temperatura}°C</strong>
                </div>`).join("");
        }

        const alertas = document.getElementById("alertasContainer");
        if (alertas) {
            const lista = dados.alertas || [];
            alertas.innerHTML = lista.length ? lista.map(a => {
                const classe = a.nivel === "Alta" ? "level-high"
                             : a.nivel === "Média" ? "level-medium" : "level-low";
                return `
                <div class="alert-item">
                    <div class="alert-icon">⚠</div>
                    <div class="alert-content">
                        <strong>${a.tipo}</strong>
                        <p>${a.descricao || ""}</p>
                        <span class="alert-level ${classe}">${a.nivel}</span>
                    </div>
                    <span class="alert-time">${a.hora || ""}</span>
                </div>`;
            }).join("") : '<div class="empty-state">Nenhum alerta ativo.</div>';
        }

        atualizarSelo(dados);
    } catch (erro) {
        console.error("Erro ao carregar dashboard:", erro);
        const selo = document.getElementById("seloOrigem");
        if (selo) {
            selo.className = "selo-origem selo-erro";
            selo.textContent = "● sem conexão com a API";
        }
    }
}

window.carregarDashboard = carregarDashboard;

document.addEventListener("DOMContentLoaded", () => {
    carregarDashboard();
    setInterval(() => {
        // só atualiza quando a aba Dashboard está visível
        if (!window.location.hash || window.location.hash === "#dashboard") {
            carregarDashboard();
        }
    }, (window.SOMPO && window.SOMPO.INTERVALO_ATUALIZACAO) || 10000);
});
