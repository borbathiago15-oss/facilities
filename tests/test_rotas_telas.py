"""Fase 4A — as rotas pela tela (site) e pelo aplicativo.

* a gestão monta checklist, rota, atividade e escala pela tela (os envios da
  tela vão pela API, ``/api/v1/rotas/...``);
* o encarregado abre "Meu turno" (com os dados para funcionar sem sinal),
  lê o QR (selo do servidor) e registra a execução com foto;
* quem não é da gestão não monta; quem não é do local não vê;
* o agendador por HTTP não existe (R9): roda só pelo comando.
"""
import io
import json

import pytest

from facilities import tempo
from tests import fabrica
from tests.fabrica import enviar, ler
from tests.test_rotas_servico import _png

API = '/api/v1/rotas'


def _id_do_destino(corpo):
    """O id do que o envio criou: o fim do endereço para onde a tela vai."""
    return int(corpo['destino'].rsplit('/', 1)[1])


@pytest.fixture()
def montado(app_module, auth_client):
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        fabrica.pessoa(app_module, 'ana.tela@trino.com', 'encarregado',
                       locais=['Shopping Centro'], nome='Ana Tela')
        ana = app_module.User.query.filter_by(email='ana.tela@trino.com').one().id
    cid = ids['local']
    corpo = enviar(auth_client, f'{API}/locais/{cid}/modelos', {'nome': 'Limpeza de banheiro'})
    assert corpo['destino'].startswith('/novo/rotas/modelos/')
    mid = _id_do_destino(corpo)
    enviar(auth_client, f'{API}/modelos/{mid}', {
        'texto': ['Papel reposto?', 'Piso limpo?'], 'tipo': ['sim_nao', 'conforme'],
        'opcoes': ['', ''], 'minimo': ['', ''], 'maximo': ['', ''],
        'problema_se': ['nao', ''], 'mostrar_se': ['', ''], 'codigo': ['', ''],
        'ordem': ['1', '2'], 'obrigatorio': ['0', '1'], 'exige_foto_depois': '1'})
    corpo = enviar(auth_client, f'{API}/locais/{cid}/rotas', {
        'nome': 'Limpeza T1', 'turno': '1º Turno', 'hora_inicio': '00:00', 'hora_fim': '23:59',
        'tolerancia_min': '240', 'dias_semana': list('1234567')})
    assert corpo['destino'].startswith('/novo/rotas/')
    rid = _id_do_destino(corpo)
    agora = tempo.agora()
    hora = agora.strftime('%H:%M')
    enviar(auth_client, f'{API}/{rid}/itens', {'ponto_id': ids['ponto'], 'modelo_id': mid,
                                               'horarios': hora})
    enviar(auth_client, f'{API}/{rid}/escalas', {'user_id': ana,
                                                 'data_inicio': agora.date().isoformat(),
                                                 'dias_semana': list('1234567')})
    ids.update(mid=mid, rid=rid, ana=ana)
    return ids


def test_gestao_monta_pela_tela(app_module, montado, auth_client):
    with app_module.app.app_context():
        from facilities.rotas.models import ChecklistModelo, Rota
        m = app_module.db.session.get(ChecklistModelo, montado['mid'])
        assert m.versao_atual.numero == 1 and m.versao_atual.exige_foto_depois
        assert [i['texto'] for i in json.loads(m.versao_atual.itens_json)] == \
            ['Papel reposto?', 'Piso limpo?']
        r = app_module.db.session.get(Rota, montado['rid'])
        assert len(r.itens) == 1 and r.escalas[0].pessoa.name == 'Ana Tela'
    # A tela da rota mostra quem está escalado e a atividade (o ponto).
    d = ler(auth_client, f"{API}/{montado['rid']}")
    assert [e['nome'] for e in d['escalas']] == ['Ana Tela']
    assert [i['ponto'] for i in d['itens']] == ['Banheiro masculino 2º andar · Porta do banheiro']
    assert [i['modelo'] for i in d['itens']] == ['Limpeza de banheiro']
    # A tela do local lista o checklist publicado e a rota; a do checklist, as perguntas.
    assert auth_client.get(f"/novo/rotas/locais/{montado['local']}").status_code == 200
    d = ler(auth_client, f"{API}/locais/{montado['local']}")
    assert [(m['id'], m['nome'], m['versao']) for m in d['modelos']] == \
        [(montado['mid'], 'Limpeza de banheiro', 1)]
    assert [(r['id'], r['nome'], r['atividades']) for r in d['rotas']] == \
        [(montado['rid'], 'Limpeza T1', 1)]
    assert auth_client.get(f"/novo/rotas/modelos/{montado['mid']}").status_code == 200
    d = ler(auth_client, f"{API}/modelos/{montado['mid']}")
    assert [i['texto'] for i in d['itens']] == ['Papel reposto?', 'Piso limpo?']
    # O endereço antigo de cada tela só leva à nova.
    for antigo in (f"/rotas/{montado['rid']}", f"/rotas/locais/{montado['local']}",
                   f"/rotas/modelos/{montado['mid']}"):
        r = auth_client.get(antigo)
        assert r.status_code == 302 and r.headers['Location'] == '/novo' + antigo


def test_encarregado_executa_pelo_aplicativo(app_module, montado):
    c = fabrica.entrar(app_module, 'ana.tela@trino.com')
    # O "Meu turno" é a tela nova; os dados dela (os mesmos que ficam no
    # aparelho para funcionar sem sinal) vêm da API.
    assert c.get(f"/novo/app/turno?ponto={montado['qr']}").status_code == 200
    dados = ler(c, '/api/v1/campo/turno')['dados']
    assert montado['qr'] in dados['pontos']
    t = dados['tarefas'][0]
    assert t['minha'] and t['ponto'] == montado['qr']
    versao = dados['versoes'][str(t['versao'])]
    assert versao['foto_depois'] and versao['itens'][0]['texto'] == 'Papel reposto?'
    selo = c.post('/app/api/leitura', json={'ponto': montado['qr']}).get_json()['selo']
    corpo = {'envio_id': 'tela-envio-0001', 'ponto': montado['qr'], 'tarefa_id': t['id'],
             'respostas': {'papel_reposto': 'nao', 'piso_limpo': 'conforme'},
             'selo_leitura': selo}
    r = c.post('/app/api/execucoes', data={'corpo': json.dumps(corpo),
                                           'depois': (io.BytesIO(_png()), 'd.png')},
               content_type='multipart/form-data')
    assert r.status_code == 201, r.get_data(as_text=True)
    assert r.get_json()['nao_conformes'] == 1
    assert r.get_json()['status'] == 'concluida_no_prazo'
    # Reenvio (a fila) devolve a mesma execução.
    r2 = c.post('/app/api/execucoes', data={'corpo': json.dumps(corpo),
                                            'depois': (io.BytesIO(_png()), 'd.png')},
                content_type='multipart/form-data')
    assert r2.status_code == 200 and r2.get_json()['id'] == r.get_json()['id']


def test_gestao_acompanha_o_dia_e_ve_a_execucao(app_module, montado, auth_client):
    test_encarregado_executa_pelo_aplicativo(app_module, montado)
    with app_module.app.app_context():
        from facilities.rotas.models import Execucao, ExecucaoFoto
        eid = Execucao.query.one().id
        fid = ExecucaoFoto.query.one().id
    d = ler(auth_client, f"{API}/locais/{montado['local']}/dia")
    [t] = d['tarefas']
    assert t['execucao']['id'] == eid and t['execucao']['pessoa'] == 'Ana Tela'
    assert t['execucao']['nao_conformes'] == 1
    assert t['situacao'] == 'concluida_no_prazo' and t['situacao_rotulo'] == 'Concluída no prazo'
    assert d['aderencia'] == {'no_prazo': 1, 'base': 1, 'pct': 100.0}
    d = ler(auth_client, f'{API}/execucoes/{eid}')
    assert d['execucao']['pessoa'] == 'Ana Tela'
    assert [(x['texto'], x['resposta']) for x in d['respostas']] == \
        [('Papel reposto?', 'nao'), ('Piso limpo?', 'conforme')]
    assert [(nc['item_texto'], nc['resposta']) for nc in d['nao_conformidades']] == \
        [('Papel reposto?', 'nao')]
    assert [f['url'] for f in d['fotos']] == [f'/rotas/fotos/{fid}']
    assert auth_client.get(f'/rotas/fotos/{fid}').mimetype == 'image/png'


def test_quem_nao_e_gestao_nao_monta(app_module, montado):
    c = fabrica.entrar(app_module, 'ana.tela@trino.com')
    enviar(c, f"{API}/locais/{montado['local']}/rotas",
           {'nome': 'X', 'turno': 'X', 'hora_inicio': '07:00',
            'hora_fim': '08:00', 'dias_semana': '1'}, status=403)
    enviar(c, f"{API}/modelos/{montado['mid']}", {'texto': ['Hack']}, status=403)
    assert c.get('/novo/rotas/').status_code == 403
    ler(c, f'{API}/inicio', status=403)
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'sup.tela@trino.com', 'supervisor', locais=['Shopping Centro'])
    sup = fabrica.entrar(app_module, 'sup.tela@trino.com')
    assert sup.get(f"/novo/rotas/locais/{montado['local']}/dia").status_code == 200
    assert ler(sup, f"{API}/locais/{montado['local']}/dia")['local']['id'] == montado['local']
    enviar(sup, f"{API}/{montado['rid']}/itens", status=403)
    with app_module.app.app_context():
        from facilities.rotas.models import ChecklistModelo, Rota
        assert Rota.query.filter_by(client_id=montado['local']).count() == 1
        assert len(app_module.db.session.get(Rota, montado['rid']).itens) == 1
        assert app_module.db.session.get(ChecklistModelo, montado['mid']).versao_atual.numero == 1


def test_biblioteca_so_o_administrador_edita(app_module, montado, auth_client):
    corpo = enviar(auth_client, f'{API}/biblioteca', {'nome': 'Padrão Trino — copa'})
    assert corpo['destino'].startswith('/novo/rotas/modelos/')
    mid = _id_do_destino(corpo)
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'coord.lib@trino.com', 'pleno', locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'coord.lib@trino.com')
    # A gestão consulta o checklist da biblioteca, mas não recebe o editor.
    assert c.get(f'/novo/rotas/modelos/{mid}').status_code == 200
    d = ler(c, f'{API}/modelos/{mid}')
    assert d['modelo']['nome'] == 'Padrão Trino — copa' and d['modelo']['local'] is None
    assert d['pode_montar'] is False
    enviar(c, f'{API}/modelos/{mid}', {'texto': ['X']}, status=403)
    with app_module.app.app_context():
        from facilities.rotas.models import ChecklistModelo
        assert app_module.db.session.get(ChecklistModelo, mid).versao_atual is None


def test_qr_leva_o_posto_ao_turno(app_module, montado):
    c = fabrica.entrar(app_module, 'ana.tela@trino.com')
    r = c.get(f"/q/{montado['qr']}")
    assert r.status_code == 302 and r.headers['Location'] == f"/novo/app/turno?ponto={montado['qr']}"


def test_agendador_http_nao_existe_nem_com_o_token(app_module, monkeypatch):
    """R9 (05/11/2026): a rota foi desligada. Antes este teste garantia que
    ela exigia o token; agora nem o token certo a liga."""
    c = app_module.app.test_client()
    monkeypatch.delenv('AGENDADOR_TOKEN', raising=False)
    assert c.post('/rotas/agendador').status_code == 404
    monkeypatch.setenv('AGENDADOR_TOKEN', 'segredo-do-relogio')
    assert c.post('/rotas/agendador').status_code == 404
    r = c.post('/rotas/agendador', headers={'Authorization': 'Bearer segredo-do-relogio'})
    assert r.status_code == 404


def test_comando_do_agendador(app_module):
    runner = app_module.app.test_cli_runner()
    r = runner.invoke(args=['agendador', 'rodar'])
    assert r.exit_code == 0 and 'tarefa(s) gerada(s)' in r.output
