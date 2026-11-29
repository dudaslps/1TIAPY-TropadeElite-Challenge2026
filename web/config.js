/* ---------------------------------------------------------------------------
   Endereço da sua API. Normalmente você não mexe aqui: o deploy_aws.py
   preenche, e o build_web.py reconstrói a partir de cloud/ENDERECOS.txt se
   este arquivo se perder.

   Este arquivo NÃO vem no pacote de propósito — assim, descompactar uma
   versão nova por cima nunca apaga o seu endereço.
--------------------------------------------------------------------------- */
window.SOMPO = {
    API_BASE: "https://1tkm4d09m5.execute-api.us-east-1.amazonaws.com",  // ApiUrl
    PREFIXO: "/api",
    MODO: "nuvem",

    // "proprio"  -> Learner Lab / sem Cognito: usa a Lambda sompo-auth
    // "cognito"  -> conta AWS pessoal: preencha COGNITO_* abaixo
    MODO_AUTH: "proprio",

    PAGINA_LOGIN: "login.html",
    COGNITO_REGION: "",
    COGNITO_CLIENT_ID: "",
    INTERVALO_ATUALIZACAO: 10000
};

window.apiUrl = function (rota, params) {
    const url = new URL(window.SOMPO.API_BASE + window.SOMPO.PREFIXO + rota);
    Object.entries(params || {}).forEach(([k, v]) => {
        if (v !== undefined && v !== null) url.searchParams.set(k, v);
    });
    return url.toString();
};

window.apiFetch = async function (rota, params, opcoes) {
    const cabecalhos = Object.assign({}, (opcoes || {}).headers);
    const t = localStorage.getItem("sompo_token");
    if (!t) { location.href = window.SOMPO.PAGINA_LOGIN; return null; }
    if (t !== "demo") cabecalhos["Authorization"] = t;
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
