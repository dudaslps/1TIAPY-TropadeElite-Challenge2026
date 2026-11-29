-- =============================================================================
-- Dados iniciais — precisam existir ANTES de o ESP mandar a primeira leitura,
-- porque leitura_sensor referencia fazenda_id/device_id.
-- Rode:  psql "postgresql://..." -f 02_seed.sql
-- =============================================================================
SET search_path TO sompo, public;

INSERT INTO cliente (documento, tipo_pessoa, razao_social, nome_fantasia, email, cidade, uf)
VALUES ('12.345.678/0001-90','J','Agropecuária Tropa de Elite Ltda','Tropa de Elite','contato@tropadeelite.com.br','Presidente Prudente','SP'),
       ('98.765.432/0001-10','J','Fazendas Sompo Agro S.A.','Sompo Agro','agro@sompo.com.br','Franca','SP')
ON CONFLICT (documento) DO NOTHING;

INSERT INTO produto_seguro (codigo, nome, ramo, descricao) VALUES
 ('AGRO-MAQ-01','Seguro de Máquinas Agrícolas','Agrícola','Cobertura de danos a tratores e implementos monitorados por IoT'),
 ('AGRO-PROD-01','Seguro de Produtividade','Agrícola','Cobertura de quebra de safra por evento climático')
ON CONFLICT (codigo) DO NOTHING;

INSERT INTO apolice (numero, cliente_id, produto_id, inicio_vigencia, fim_vigencia, premio_mensal, franquia, fator_risco)
VALUES ('AP-2026-000101', 1, 1, '2026-01-01','2026-12-31', 4850.00, 12000.00, 1.15),
       ('AP-2026-000102', 2, 1, '2026-03-01','2027-02-28', 3200.00,  9000.00, 0.95)
ON CONFLICT (numero) DO NOTHING;

INSERT INTO cobertura (apolice_id, tipo, limite_indeniz, carencia_dias) VALUES
 (1,'Tombamento',        350000.00, 0),
 (1,'Incêndio',          500000.00, 15),
 (1,'Colisão',           250000.00, 0),
 (2,'Tombamento',        280000.00, 0),
 (2,'Fenômeno climático',400000.00, 30);

INSERT INTO fazenda (cliente_id, nome, area_total_ha, area_monit_ha, latitude, longitude, cidade, uf, cultura)
VALUES (1,'Fazenda Tropa de Elite', 400.00, 320.00, -22.123000, -51.386000,'Presidente Prudente','SP','Soja'),
       (2,'Fazenda Sompo',          250.00, 180.00, -20.536000, -47.399000,'Franca','SP','Cana-de-açúcar');

INSERT INTO talhao (fazenda_id, codigo, area_ha, declividade_med, tipo_solo) VALUES
 (1,'T-01', 45.0,  4.2,'Latossolo'), (1,'T-07', 38.5, 18.7,'Argissolo'),
 (1,'T-12', 52.0,  9.1,'Latossolo'), (2,'S-01', 60.0,  3.0,'Neossolo');

INSERT INTO operador (nome, cpf, cnh_categoria, admissao) VALUES
 ('Carlos Silva','111.111.111-11','C','2021-03-01'),
 ('João Santos','222.222.222-22','C','2022-07-15'),
 ('Pedro Costa','333.333.333-33','D','2020-01-20'),
 ('Roberto Alves','444.444.444-44','C','2023-05-02');

INSERT INTO equipamento (fazenda_id, apolice_id, codigo, tipo, marca, modelo, ano_fabricacao, valor_segurado, horimetro, status) VALUES
 (1,1,'Trator 01','Trator','John Deere','6110J',2021, 420000.00, 3120.5,'Em operação'),
 (1,1,'Trator 02','Trator','Massey Ferguson','4292',2019, 310000.00, 5480.0,'Parado'),
 (1,1,'Trator 03','Trator','New Holland','TL75E',2022, 285000.00, 1240.2,'Em operação'),
 (2,2,'Trator A1','Trator','Valtra','A114',2020, 265000.00, 2890.0,'Em operação'),
 (2,2,'Trator A2','Trator','John Deere','5090E',2023, 330000.00,  640.7,'Em operação');

-- device_id tem que bater EXATAMENTE com o #define DEVICE_ID do firmware
INSERT INTO dispositivo (device_id, equipamento_id, fazenda_id, firmware) VALUES
 ('ESP32-TE-01', 1, 1, '1.0.0'),
 ('ESP32-TE-02', 2, 1, '1.0.0'),
 ('ESP32-TE-03', 3, 1, '1.0.0'),
 ('ESP32-TE-04', 4, 2, '1.0.0'),
 ('ESP32-TE-05', 5, 2, '1.0.0')
ON CONFLICT (device_id) DO NOTHING;

INSERT INTO usuario (email, nome, perfil, cliente_id) VALUES
 ('admin@sompo.com.br','Administrador SOMPO','ADMIN', NULL),
 ('analista@sompo.com.br','Analista de Risco','ANALISTA', NULL),
 ('gestor@tropadeelite.com.br','Gestor Tropa de Elite','CLIENTE', 1)
ON CONFLICT (email) DO NOTHING;

-- Histórico de sinistros (alimenta o gráfico "Histórico de Sinistros")
INSERT INTO sinistro (numero, apolice_id, equipamento_id, tipo, causa_provavel, ocorrido_em, status, valor_estimado, valor_indenizado) VALUES
 ('SIN-2026-0001',1,2,'Tombamento','Operação em talhão com declividade acima do recomendado','2026-08-14 09:30-03','PAGO',   58000.00, 46000.00),
 ('SIN-2026-0002',1,1,'Colisão','Obstáculo não sinalizado no talhão T-12','2026-08-27 15:10-03','EM_ANALISE', 21000.00, NULL),
 ('SIN-2026-0003',2,4,'Fenômeno climático','Chuva de granizo','2026-09-02 17:45-03','ABERTO', 87000.00, NULL);

INSERT INTO sinistro_evento (sinistro_id, tipo, descricao, autor) VALUES
 (1,'ABERTURA','Aviso de sinistro registrado via app','gestor@tropadeelite.com.br'),
 (1,'VISTORIA','Vistoria presencial concluída','regulador.externo'),
 (1,'PAGAMENTO','Indenização paga com desconto de franquia','sistema'),
 (2,'ABERTURA','Alerta IoT convertido em sinistro','sistema');
