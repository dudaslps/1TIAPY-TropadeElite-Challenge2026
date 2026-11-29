-- =============================================================================
-- SOMPO Challenge — Modelo relacional (PostgreSQL 15+ / Amazon RDS)
-- Tropa de Elite
--
-- Pensado na SOMPO como SEGURADORA, não só como "banco do dashboard":
--   comercial  -> cliente, apolice, cobertura, item_segurado
--   operação   -> fazenda, talhao, equipamento, operador, dispositivo
--   IoT        -> leitura_sensor, alerta
--   sinistro   -> sinistro, sinistro_evento, previsao_risco
--   acesso     -> usuario (espelho do Cognito), log_acesso
--
-- Rode:  psql "postgresql://USUARIO:SENHA@ENDPOINT:5432/sompo" -f 01_schema.sql
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS sompo;
SET search_path TO sompo, public;

-- ----------------------------------------------------------------- COMERCIAL
CREATE TABLE IF NOT EXISTS cliente (
    cliente_id      SERIAL PRIMARY KEY,
    documento       VARCHAR(18) NOT NULL UNIQUE,     -- CNPJ/CPF
    tipo_pessoa     CHAR(1) NOT NULL CHECK (tipo_pessoa IN ('F','J')),
    razao_social    VARCHAR(150) NOT NULL,
    nome_fantasia   VARCHAR(150),
    email           VARCHAR(150),
    telefone        VARCHAR(30),
    cidade          VARCHAR(100),
    uf              CHAR(2),
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS produto_seguro (
    produto_id      SERIAL PRIMARY KEY,
    codigo          VARCHAR(30) NOT NULL UNIQUE,     -- ex.: 'AGRO-MAQ-01'
    nome            VARCHAR(120) NOT NULL,
    ramo            VARCHAR(60) NOT NULL,            -- 'Agrícola', 'Frota', ...
    descricao       TEXT
);

CREATE TABLE IF NOT EXISTS apolice (
    apolice_id      SERIAL PRIMARY KEY,
    numero          VARCHAR(40) NOT NULL UNIQUE,
    cliente_id      INT NOT NULL REFERENCES cliente(cliente_id),
    produto_id      INT NOT NULL REFERENCES produto_seguro(produto_id),
    inicio_vigencia DATE NOT NULL,
    fim_vigencia    DATE NOT NULL,
    premio_mensal   NUMERIC(12,2) NOT NULL,
    franquia        NUMERIC(12,2) NOT NULL DEFAULT 0,
    status          VARCHAR(20) NOT NULL DEFAULT 'ATIVA'
                    CHECK (status IN ('ATIVA','SUSPENSA','CANCELADA','VENCIDA')),
    -- fator de risco realimentado pelo modelo de ML (0.50 a 2.00)
    fator_risco     NUMERIC(4,2) NOT NULL DEFAULT 1.00,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (fim_vigencia > inicio_vigencia)
);

CREATE TABLE IF NOT EXISTS cobertura (
    cobertura_id    SERIAL PRIMARY KEY,
    apolice_id      INT NOT NULL REFERENCES apolice(apolice_id) ON DELETE CASCADE,
    tipo            VARCHAR(60) NOT NULL,   -- 'Tombamento', 'Incêndio', 'Roubo'...
    limite_indeniz  NUMERIC(14,2) NOT NULL,
    carencia_dias   INT NOT NULL DEFAULT 0
);

-- ----------------------------------------------------------------- OPERAÇÃO
CREATE TABLE IF NOT EXISTS fazenda (
    fazenda_id      SERIAL PRIMARY KEY,
    cliente_id      INT NOT NULL REFERENCES cliente(cliente_id),
    nome            VARCHAR(120) NOT NULL,
    area_total_ha   NUMERIC(10,2) NOT NULL,
    area_monit_ha   NUMERIC(10,2) NOT NULL DEFAULT 0,
    latitude        NUMERIC(9,6),
    longitude       NUMERIC(9,6),
    cidade          VARCHAR(100),
    uf              CHAR(2),
    cultura         VARCHAR(60),
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS talhao (
    talhao_id       SERIAL PRIMARY KEY,
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id) ON DELETE CASCADE,
    codigo          VARCHAR(20) NOT NULL,
    area_ha         NUMERIC(10,2) NOT NULL,
    declividade_med NUMERIC(5,2),           -- % — entra na regra de tombamento
    tipo_solo       VARCHAR(60),
    UNIQUE (fazenda_id, codigo)
);

CREATE TABLE IF NOT EXISTS operador (
    operador_id     SERIAL PRIMARY KEY,
    nome            VARCHAR(120) NOT NULL,
    cpf             VARCHAR(14) UNIQUE,
    cnh_categoria   VARCHAR(5),
    admissao        DATE,
    ativo           BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS equipamento (
    equipamento_id  SERIAL PRIMARY KEY,
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id),
    apolice_id      INT REFERENCES apolice(apolice_id),
    codigo          VARCHAR(30) NOT NULL UNIQUE,    -- 'Trator 01'
    tipo            VARCHAR(40) NOT NULL DEFAULT 'Trator',
    marca           VARCHAR(60),
    modelo          VARCHAR(60),
    ano_fabricacao  INT,
    chassi          VARCHAR(40),
    valor_segurado  NUMERIC(14,2),
    horimetro       NUMERIC(10,1) NOT NULL DEFAULT 0,
    status          VARCHAR(20) NOT NULL DEFAULT 'Parado'
                    CHECK (status IN ('Em operação','Parado','Manutenção','Inativo'))
);

CREATE TABLE IF NOT EXISTS dispositivo (
    dispositivo_id  SERIAL PRIMARY KEY,
    device_id       VARCHAR(60) NOT NULL UNIQUE,    -- 'ESP32-TE-01' (o do firmware)
    equipamento_id  INT REFERENCES equipamento(equipamento_id),
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id),
    modelo_hw       VARCHAR(60) DEFAULT 'ESP32 Dev Module',
    firmware        VARCHAR(20),
    instalado_em    DATE DEFAULT CURRENT_DATE,
    ultimo_contato  TIMESTAMPTZ,
    ativo           BOOLEAN NOT NULL DEFAULT TRUE
);

-- ----------------------------------------------------------------- IoT
-- Tabela quente do histórico. Particionada por mês: o RDS free tier tem
-- 20 GB e telemetria cresce rápido. DROP PARTITION é instantâneo.
CREATE TABLE IF NOT EXISTS leitura_sensor (
    leitura_id      BIGSERIAL,
    device_id       VARCHAR(60) NOT NULL,
    fazenda_id      INT NOT NULL,
    equipamento_id  INT,
    lida_em         TIMESTAMPTZ NOT NULL,
    temperatura_c   NUMERIC(5,2),
    umidade_pct     NUMERIC(5,2),
    luminosidade    INT,
    vibracao        NUMERIC(5,3),      -- potenciômetro 0..1 (interface)
    vibracao_magnitude NUMERIC(6,3),   -- m/s², feature do modelo (9,80665 = repouso)
    indice_poeira   NUMERIC(5,2),      -- derivado da umidade, feature do modelo
    inclinacao_graus NUMERIC(5,2),
    presenca        BOOLEAN,
    obstaculo       BOOLEAN,
    botao_emergencia BOOLEAN,
    latitude        NUMERIC(9,6),
    longitude       NUMERIC(9,6),
    rssi            INT,
    origem          VARCHAR(20) NOT NULL DEFAULT 'esp32',  -- esp32 | simulador
    PRIMARY KEY (leitura_id, lida_em)
) PARTITION BY RANGE (lida_em);

-- Crie as partições dos meses que for usar (o ETL cria sozinho se faltar)
CREATE TABLE IF NOT EXISTS leitura_sensor_2026_09 PARTITION OF leitura_sensor
    FOR VALUES FROM ('2026-09-01') TO ('2026-10-01');
CREATE TABLE IF NOT EXISTS leitura_sensor_2026_10 PARTITION OF leitura_sensor
    FOR VALUES FROM ('2026-10-01') TO ('2026-11-01');
CREATE TABLE IF NOT EXISTS leitura_sensor_2026_11 PARTITION OF leitura_sensor
    FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');

CREATE INDEX IF NOT EXISTS ix_leitura_device_tempo
    ON leitura_sensor (device_id, lida_em DESC);
CREATE INDEX IF NOT EXISTS ix_leitura_fazenda_tempo
    ON leitura_sensor (fazenda_id, lida_em DESC);

CREATE TABLE IF NOT EXISTS clima_registro (
    clima_id        BIGSERIAL PRIMARY KEY,
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id),
    registrado_em   TIMESTAMPTZ NOT NULL,
    temperatura_c   NUMERIC(5,2),
    sensacao_c      NUMERIC(5,2),
    umidade_pct     NUMERIC(5,2),
    vento_kmh       NUMERIC(5,2),
    chuva_mm        NUMERIC(6,2),
    pressao_hpa     NUMERIC(6,1),
    radiacao_uv     VARCHAR(20),
    condicao        VARCHAR(40),
    fonte           VARCHAR(40) DEFAULT 'openweather'
);
CREATE INDEX IF NOT EXISTS ix_clima_fazenda ON clima_registro (fazenda_id, registrado_em DESC);

CREATE TABLE IF NOT EXISTS alerta (
    alerta_id       BIGSERIAL PRIMARY KEY,
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id),
    equipamento_id  INT REFERENCES equipamento(equipamento_id),
    device_id       VARCHAR(60),
    tipo            VARCHAR(80) NOT NULL,
    descricao       TEXT,
    nivel           VARCHAR(10) NOT NULL CHECK (nivel IN ('Alta','Média','Baixa')),
    gerado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    reconhecido_em  TIMESTAMPTZ,
    reconhecido_por VARCHAR(120),
    resolvido_em    TIMESTAMPTZ,
    virou_sinistro  BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_alerta_fazenda ON alerta (fazenda_id, gerado_em DESC);
CREATE INDEX IF NOT EXISTS ix_alerta_abertos ON alerta (fazenda_id) WHERE resolvido_em IS NULL;

-- ----------------------------------------------------------------- SINISTRO
CREATE TABLE IF NOT EXISTS sinistro (
    sinistro_id     SERIAL PRIMARY KEY,
    numero          VARCHAR(40) NOT NULL UNIQUE,
    apolice_id      INT NOT NULL REFERENCES apolice(apolice_id),
    equipamento_id  INT REFERENCES equipamento(equipamento_id),
    alerta_id       BIGINT REFERENCES alerta(alerta_id),   -- rastreia IoT -> sinistro
    tipo            VARCHAR(60) NOT NULL,   -- Tombamento, Incêndio, Colisão...
    causa_provavel  TEXT,
    ocorrido_em     TIMESTAMPTZ NOT NULL,
    avisado_em      TIMESTAMPTZ NOT NULL DEFAULT now(),
    status          VARCHAR(20) NOT NULL DEFAULT 'ABERTO'
                    CHECK (status IN ('ABERTO','EM_ANALISE','APROVADO','NEGADO','PAGO')),
    valor_estimado  NUMERIC(14,2),
    valor_indenizado NUMERIC(14,2),
    regulador       VARCHAR(120),
    observacoes     TEXT
);
CREATE INDEX IF NOT EXISTS ix_sinistro_apolice ON sinistro (apolice_id, ocorrido_em DESC);

CREATE TABLE IF NOT EXISTS sinistro_evento (
    evento_id       BIGSERIAL PRIMARY KEY,
    sinistro_id     INT NOT NULL REFERENCES sinistro(sinistro_id) ON DELETE CASCADE,
    ocorrido_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    tipo            VARCHAR(60) NOT NULL,  -- 'ABERTURA','VISTORIA','DOC','PAGAMENTO'
    descricao       TEXT,
    autor           VARCHAR(120)
);

-- Saída do modelo de ML: uma linha por avaliação
CREATE TABLE IF NOT EXISTS previsao_risco (
    previsao_id     BIGSERIAL PRIMARY KEY,
    fazenda_id      INT NOT NULL REFERENCES fazenda(fazenda_id),
    equipamento_id  INT REFERENCES equipamento(equipamento_id),
    device_id       VARCHAR(60),
    avaliado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    probabilidade   NUMERIC(5,4) NOT NULL,     -- 0.0000 a 1.0000
    score           INT NOT NULL,              -- 0 a 100
    classe          VARCHAR(10) NOT NULL CHECK (classe IN ('BAIXO','MEDIO','ALTO')),
    modelo_versao   VARCHAR(40) NOT NULL,
    features        JSONB NOT NULL,            -- o que entrou no modelo
    fatores         JSONB,                     -- contribuição por feature
    virou_sinistro  BOOLEAN                    -- preenchido depois: mede acurácia
);
CREATE INDEX IF NOT EXISTS ix_previsao_equip ON previsao_risco (equipamento_id, avaliado_em DESC);

CREATE TABLE IF NOT EXISTS manutencao (
    manutencao_id   SERIAL PRIMARY KEY,
    equipamento_id  INT NOT NULL REFERENCES equipamento(equipamento_id),
    tipo            VARCHAR(20) NOT NULL CHECK (tipo IN ('PREVENTIVA','CORRETIVA')),
    agendada_para   DATE,
    executada_em    DATE,
    horimetro       NUMERIC(10,1),
    custo           NUMERIC(12,2),
    descricao       TEXT
);

-- ----------------------------------------------------------------- ACESSO
-- Espelho local do Cognito: o login acontece no Cognito, aqui guardamos
-- perfil e vínculo com o cliente para saber QUE fazendas cada um enxerga.
CREATE TABLE IF NOT EXISTS usuario (
    usuario_id      SERIAL PRIMARY KEY,
    cognito_sub     VARCHAR(60) UNIQUE,
    email           VARCHAR(150) NOT NULL UNIQUE,
    nome            VARCHAR(120),
    perfil          VARCHAR(20) NOT NULL DEFAULT 'OPERADOR'
                    CHECK (perfil IN ('ADMIN','ANALISTA','OPERADOR','CLIENTE')),
    cliente_id      INT REFERENCES cliente(cliente_id),
    ativo           BOOLEAN NOT NULL DEFAULT TRUE,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_login    TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS log_acesso (
    log_id          BIGSERIAL PRIMARY KEY,
    usuario_id      INT REFERENCES usuario(usuario_id),
    acao            VARCHAR(60) NOT NULL,
    recurso         VARCHAR(120),
    ip              VARCHAR(45),
    ocorrido_em     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------- VIEWS
-- É daqui que a API do dashboard lê. Trocar a regra de negócio = trocar a view,
-- sem mexer no Lambda.

CREATE OR REPLACE VIEW vw_ultima_leitura AS
SELECT DISTINCT ON (l.device_id)
       l.device_id, l.fazenda_id, l.equipamento_id, l.lida_em,
       l.temperatura_c, l.umidade_pct, l.luminosidade, l.vibracao,
       l.vibracao_magnitude, l.indice_poeira,
       l.inclinacao_graus, l.presenca, l.obstaculo, l.botao_emergencia,
       l.latitude, l.longitude, l.rssi, l.origem
FROM leitura_sensor l
WHERE l.lida_em > now() - INTERVAL '24 hours'
ORDER BY l.device_id, l.lida_em DESC;

CREATE OR REPLACE VIEW vw_resumo_fazenda AS
SELECT f.fazenda_id,
       f.nome                                             AS fazenda,
       f.area_total_ha                                    AS area_total,
       f.area_monit_ha                                    AS area_monitorada,
       COUNT(DISTINCT e.equipamento_id)                   AS tratores_total,
       COUNT(DISTINCT e.equipamento_id)
         FILTER (WHERE e.status = 'Em operação')          AS tratores_ativos,
       ROUND(AVG(u.temperatura_c), 1)                     AS temperatura_media,
       MAX(u.temperatura_c)                               AS temperatura_max,
       MIN(u.temperatura_c)                               AS temperatura_min,
       ROUND(AVG(u.umidade_pct), 0)                       AS umidade_solo,
       (SELECT COUNT(*) FROM alerta a
         WHERE a.fazenda_id = f.fazenda_id AND a.resolvido_em IS NULL) AS alertas_ativos,
       MAX(u.lida_em)                                     AS ultima_leitura
FROM fazenda f
LEFT JOIN equipamento e     ON e.fazenda_id = f.fazenda_id
LEFT JOIN vw_ultima_leitura u ON u.fazenda_id = f.fazenda_id
GROUP BY f.fazenda_id, f.nome, f.area_total_ha, f.area_monit_ha;

CREATE OR REPLACE VIEW vw_risco_atual AS
SELECT DISTINCT ON (p.equipamento_id)
       p.equipamento_id, e.codigo AS equipamento, p.fazenda_id,
       p.probabilidade, p.score, p.classe, p.avaliado_em, p.modelo_versao, p.fatores
FROM previsao_risco p
JOIN equipamento e ON e.equipamento_id = p.equipamento_id
ORDER BY p.equipamento_id, p.avaliado_em DESC;

-- Base do relatório executivo (últimos 30 dias por fazenda)
CREATE OR REPLACE VIEW vw_relatorio_mensal AS
SELECT f.fazenda_id, f.nome AS fazenda,
       date_trunc('day', a.gerado_em)::date          AS dia,
       COUNT(*) FILTER (WHERE a.nivel = 'Alta')      AS alertas_alta,
       COUNT(*) FILTER (WHERE a.nivel = 'Média')     AS alertas_media,
       COUNT(*) FILTER (WHERE a.nivel = 'Baixa')     AS alertas_baixa,
       COUNT(*) FILTER (WHERE a.virou_sinistro)      AS viraram_sinistro
FROM fazenda f
LEFT JOIN alerta a ON a.fazenda_id = f.fazenda_id
                  AND a.gerado_em > now() - INTERVAL '30 days'
GROUP BY f.fazenda_id, f.nome, dia
ORDER BY dia DESC;
