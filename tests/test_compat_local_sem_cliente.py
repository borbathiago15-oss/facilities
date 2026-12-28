"""Fase 1 — o que já existia continua igual num local com e sem cliente.

A Passagem de Turno e os Chamados não sabem nada de cliente, setor ou
ambiente nesta fase: as telas abrem do mesmo jeito nos dois casos.
"""
from tests import fabrica
from tests.fabrica import enviar, ler


def test_passagem_e_chamados_abrem_igual_com_e_sem_cliente(app_module, auth_client):
    with app_module.app.app_context():
        com = fabrica.estrutura(app_module)['local']
        sem = fabrica.local('Hospital Norte').id
    for cid in (com, sem):
        # A página da configuração da passagem e os dados dela, do local pedido.
        assert auth_client.get(
            f'/novo/passagem-de-turno/configuracao?client_id={cid}').status_code == 200
        d = ler(auth_client, f'/api/v1/passagem/configuracao?client_id={cid}')
        assert d['client_id'] == cid
    assert auth_client.get('/novo/chamados/').status_code == 200
    assert {x['id'] for x in ler(auth_client, '/api/v1/chamados/')['contratos']} >= {com, sem}
    abertos = {}
    for cid, titulo, categoria in ((sem, 'Lâmpada', 'eletrica'), (com, 'Torneira', 'hidraulica')):
        # Sem ninguém na rota nem encarregado, o chamado pede a fila de
        # atendimento (a regra é a mesma na operação com e sem cliente).
        d = enviar(auth_client, '/api/v1/chamados/', {
            'client_id': cid, 'titulo': titulo, 'prioridade': 'media', 'categoria': categoria,
            'fila': 'manutencao'})
        abertos[cid] = int(d['destino'].rsplit('/', 1)[1])
        assert d['destino'] == f'/novo/chamados/{abertos[cid]}'
    with app_module.app.app_context():
        from facilities.chamados.models import Chamado
        assert {c.client_id: c.id for c in Chamado.query} == abertos
    # O chamado abre do mesmo jeito nos dois locais.
    for cid, ch_id in abertos.items():
        assert auth_client.get(f'/novo/chamados/{ch_id}').status_code == 200
        assert ler(auth_client, f'/api/v1/chamados/{ch_id}')['chamado']['client_id'] == cid
