/* ---------------------------------------------------------------------------
   Configuração do front. É o ÚNICO arquivo que muda entre os dois modos.

   MODO FLASK (rodando python app.py):  API_BASE = ""  -> chama o próprio Flask
   MODO NUVEM (site estático no S3):    API_BASE = "https://xxx.execute-api..."
                                        + COGNITO_* preenchidos

   A versão que vai para o S3 fica em web/config.js.
--------------------------------------------------------------------------- */
window.SOMPO = {
    API_BASE: "",                 // "" = mesma origem (Flask)
    PREFIXO: "/api",              // rotas: /api/dashboard, /api/previsao...
    MODO: "flask",                // "flask" | "nuvem"
    MODO_AUTH: "proprio",         // "proprio" (sem Cognito) | "cognito"
    PAGINA_LOGIN: "/login",
    COGNITO_REGION: "",
    COGNITO_CLIENT_ID: "",
    INTERVALO_ATUALIZACAO: 10000  // ms
};

/* Monta a URL e injeta o token do Cognito quando estamos no modo nuvem. */
window.apiUrl = function (rota, params) {
    const base = window.SOMPO.API_BASE || "";
    const url = new URL(base + window.SOMPO.PREFIXO + rota,
                        base || window.location.origin);
    Object.entries(params || {}).forEach(([k, v]) => {
        if (v !== undefined && v !== null) url.searchParams.set(k, v);
    });
    return url.toString();
};

window.apiFetch = async function (rota, params, opcoes) {
    const cabecalhos = Object.assign({}, (opcoes || {}).headers);
    if (window.SOMPO.MODO === "nuvem") {
        const t = localStorage.getItem("sompo_token");
        if (!t) { window.location.href = window.SOMPO.PAGINA_LOGIN; return null; }
        cabecalhos["Authorization"] = t;
    } else {
        // modo local: sem token, o perfil vai no cabeçalho (ver fazendas.js)
        try {
            cabecalhos["X-Perfil"] = localStorage.getItem("sompo_perfil") || "ADMIN";
        } catch (e) {}
    }
    const r = await fetch(window.apiUrl(rota, params),
                          Object.assign({}, opcoes, { headers: cabecalhos }));
    if (r.status === 401) {
        // Sessão vencida: limpa e volta para o login DIZENDO o motivo, em vez
        // de simplesmente jogar a pessoa na tela de entrada sem explicação.
        try {
            localStorage.removeItem("sompo_token");
            localStorage.setItem("sompo_motivo_saida", "expirou");
        } catch (e) {}
        location.href = window.SOMPO.PAGINA_LOGIN;
        return null;
    }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
};
