"""Dados prontos (demonstração).

São o TERCEIRO nível do fallback: se o RDS estiver desligado e nenhum ESP tiver
mandado nada, o dashboard ainda abre com números coerentes. O campo `origem`
da resposta vale "demo" nesse caso — o front mostra selo cinza em vez de verde.

O mesmo dicionário existe no backend Flask (dash_fazenda_sompo/dados_demo.py)
para o modo offline. Se mudar aqui, mude lá.
"""

DEMO = {
    "1": {
        "fazenda": "Fazenda Tropa de Elite",
        "data": "30/04/2024",
        "resumo": {"tratores_ativos": 9, "tratores_total": 11, "temperatura_media": 34,
                   "temperatura_max": 38, "temperatura_min": 27, "umidade_solo": 38,
                   "area_monitorada": 320, "area_total": 400, "alertas_ativos": 5,
                   "tempo_resposta": 25, "umidade_ideal_min": 40, "umidade_ideal_max": 60},
        "clima": {"temperatura": 24, "umidade": 60, "vento": 12, "chuva": 0,
                  "pressao": 1013, "radiacao_uv": "Alto", "condicao": "Ensolarado",
                  "sensacao": 26},
        "previsao": [{"hora": "12:00", "temperatura": 30}, {"hora": "14:00", "temperatura": 33},
                     {"hora": "16:00", "temperatura": 31}, {"hora": "18:00", "temperatura": 27},
                     {"hora": "20:00", "temperatura": 24}],
        "tratores": [
            {"id": 1, "nome": "Trator 01", "status": "Em operação", "velocidade": 12,
             "operador": "Carlos Silva", "combustivel": 68, "distancia": 18.6,
             "area_trabalhada": 24.3},
            {"id": 2, "nome": "Trator 02", "status": "Parado", "velocidade": 0,
             "operador": "João Santos", "combustivel": 31, "distancia": 4.2,
             "area_trabalhada": 6.1},
            {"id": 3, "nome": "Trator 03", "status": "Em operação", "velocidade": 8,
             "operador": "Pedro Costa", "combustivel": 84, "distancia": 12.9,
             "area_trabalhada": 17.4}],
        "alertas": [
            {"tipo": "Risco de tombamento", "descricao": "Trator 03 - Talhão 07 - Inclinação: 27°",
             "hora": "10:20", "nivel": "Alta"},
            {"tipo": "Temperatura alta", "descricao": "Talhão 12 - Acima do ideal",
             "hora": "10:45", "nivel": "Alta"},
            {"tipo": "Manutenção preventiva", "descricao": "Trator 01 - Troca de óleo próxima",
             "hora": "09:15", "nivel": "Baixa"}],
        "historico_sinistros": [{"dia": "24/04", "qtd": 2}, {"dia": "25/04", "qtd": 3},
                                {"dia": "26/04", "qtd": 1}, {"dia": "27/04", "qtd": 4},
                                {"dia": "28/04", "qtd": 5}, {"dia": "29/04", "qtd": 3},
                                {"dia": "30/04", "qtd": 3}],
    },
    "2": {
        "fazenda": "Fazenda Sompo",
        "data": "30/04/2024",
        "resumo": {"tratores_ativos": 4, "tratores_total": 6, "temperatura_media": 22,
                   "temperatura_max": 26, "temperatura_min": 18, "umidade_solo": 65,
                   "area_monitorada": 180, "area_total": 250, "alertas_ativos": 1,
                   "tempo_resposta": 12, "umidade_ideal_min": 40, "umidade_ideal_max": 60},
        "clima": {"temperatura": 19, "umidade": 82, "vento": 24, "chuva": 15,
                  "pressao": 1008, "radiacao_uv": "Baixo", "condicao": "Chuvoso",
                  "sensacao": 19},
        "previsao": [{"hora": "12:00", "temperatura": 20}, {"hora": "14:00", "temperatura": 21},
                     {"hora": "16:00", "temperatura": 20}, {"hora": "18:00", "temperatura": 18},
                     {"hora": "20:00", "temperatura": 17}],
        "tratores": [
            {"id": 4, "nome": "Trator A1", "status": "Em operação", "velocidade": 10,
             "operador": "Roberto Alves", "combustivel": 72, "distancia": 9.8,
             "area_trabalhada": 11.2},
            {"id": 5, "nome": "Trator A2", "status": "Em operação", "velocidade": 14,
             "operador": "Lucas Mendes", "combustivel": 55, "distancia": 15.1,
             "area_trabalhada": 19.7}],
        "alertas": [
            {"tipo": "Proximidade de água", "descricao": "Trator A1 próximo ao Rio - 12m",
             "hora": "11:10", "nivel": "Média"}],
        "historico_sinistros": [{"dia": "24/04", "qtd": 0}, {"dia": "25/04", "qtd": 1},
                                {"dia": "26/04", "qtd": 0}, {"dia": "27/04", "qtd": 2},
                                {"dia": "28/04", "qtd": 1}, {"dia": "29/04", "qtd": 0},
                                {"dia": "30/04", "qtd": 1}],
    },
}
