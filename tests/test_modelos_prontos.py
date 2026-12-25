"""Modelos prontos de facilities (limpeza, portaria, manutenção predial).

* criam a área e um modelo utilizável de verdade: a nova passagem abre com
  os turnos e as perguntas, e o encerramento conta a aderência pela rotina;
* rodar de novo não duplica nem apaga o que o gestor ajustou;
* o código de cada pergunta é o mesmo que a tela de configuração gera;
* quem não configura a passagem não cria modelo pronto.
"""
import json

from facilities.passagem.models import DiarioArea, DiarioConfiguracao
from facilities.passagem.modelos_prontos import MODELOS, codigo_de
from tests.fabrica import ler


def _cid(app_module):
    with app_module.app.app_context():
        from app import Client
        return Client.query.order_by(Client.id).first().id


def test_o_formulario_cria_area_e_modelo(app_module, auth_client):
    cid = _cid(app_module)
    # "Começar com um modelo pronto": a tela oferece os três serviços, cada um
    # com a área e os turnos, e diz para onde o formulário envia.
    tela = ler(auth_client, f'/api/v1/passagem/configuracao?client_id={cid}')
    assert tela['configs'] == [] and tela['areas'] == []
    assert tela['modelos_prontos'] == [
        {'chave': chave, 'area': m['area'], 'turnos': list(m['turnos'])}
        for chave, m in MODELOS.items()]
    assert {m['chave'] for m in tela['modelos_prontos']} == {
        'limpeza', 'portaria', 'manutencao'}
    assert tela['links']['modelos_prontos'] == '/passagem-de-turno/modelos-prontos'
    r = auth_client.post(tela['links']['modelos_prontos'],
                         data={'client_id': cid, 'servico': ['limpeza', 'portaria']})
    assert r.status_code == 302
    assert r.headers['Location'].endswith(f'/passagem-de-turno/configuracao?client_id={cid}')
    # A tela que abre em seguida mostra o recado e o que foi criado.
    tela = ler(auth_client, f'/api/v1/passagem/configuracao?client_id={cid}')
    assert tela['recados'] == [{
        'tipo': 'success',
        'texto': 'Modelo(s) criado(s): ' + ', '.join(
            MODELOS[k]['nome'] for k in ('limpeza', 'portaria'))
                 + '. Ajuste o que precisar.'}]
    assert {a['nome'] for a in tela['areas']} == {'Limpeza e conservação',
                                                  'Portaria e segurança'}
    assert {c['nome'] for c in tela['configs']} == {MODELOS['limpeza']['nome'],
                                                    MODELOS['portaria']['nome']}
    with app_module.app.app_context():
        areas = {a.nome for a in DiarioArea.query.filter_by(client_id=cid)}
        assert areas == {'Limpeza e conservação', 'Portaria e segurança'}
        cfg = DiarioConfiguracao.query.filter_by(client_id=cid,
                                                 nome=MODELOS['portaria']['nome']).one()
        assert [t['nome'] for t in json.loads(cfg.turnos_json)] == ['Diurno', 'Noturno']
        atividades = json.loads(cfg.atividades_json)
        assert atividades[0]['codigo'] == 'rondas_realizadas_nos_horarios_previstos'
        assert all(a['obrigatorio'] for a in atividades if 'Iluminação' not in a['nome'])
        campos = json.loads(cfg.campos_json)
        assert any(c['tipo'] == 'escolha' and c['opcoes'] for c in campos)


def test_rodar_de_novo_nao_duplica(app_module, auth_client):
    cid = _cid(app_module)
    for _ in range(2):
        auth_client.post('/passagem-de-turno/modelos-prontos',
                         data={'client_id': cid, 'servico': ['manutencao']})
    with app_module.app.app_context():
        assert DiarioArea.query.filter_by(client_id=cid).count() == 1
        assert DiarioConfiguracao.query.filter_by(client_id=cid).count() == 1


def test_o_modelo_pronto_serve_para_passar_o_turno(app_module, auth_client):
    cid = _cid(app_module)
    auth_client.post('/passagem-de-turno/modelos-prontos',
                     data={'client_id': cid, 'servico': ['limpeza']})
    with app_module.app.app_context():
        cfg = DiarioConfiguracao.query.filter_by(client_id=cid).one()
        atividades = json.loads(cfg.atividades_json)
        cfg_id = cfg.id
    tela = ler(auth_client, f'/api/v1/passagem/turno?client_id={cid}')
    # As perguntas vão no JSON da tela (o navegador desenha o formulário),
    # com os turnos do modelo e a área que ele criou.
    assert [c['id'] for c in tela['configs']] == [cfg_id]
    modelo = tela['configs'][0]
    assert modelo['turnos'] == [{'nome': n} for n in MODELOS['limpeza']['turnos']]
    assert [a['codigo'] for a in modelo['atividades']] == [a['codigo'] for a in atividades]
    assert modelo['perguntas'][0]['codigo'] == \
        'sanitarios_limpos_e_abastecidos_papel_sabonete_alcool'
    assert [a['nome'] for a in tela['areas']] == ['Limpeza e conservação']
    dados = {f'atividade:{a["codigo"]}': {'concluido': True} for a in atividades}
    from facilities import tempo
    r = auth_client.post('/passagem-de-turno/api/turnos', json={
        'client_id': cid, 'configuracao_id': cfg_id, 'data_turno': tempo.hoje().isoformat(),
        'turno': '1º Turno', 'dados': dados, 'pendencias': [], 'ocorrencias': [],
        'finalizar': True})
    assert r.status_code == 201, r.get_data(as_text=True)


def test_codigo_igual_ao_da_tela():
    assert codigo_de('Bombas, caixas d’água e reservatórios verificados') == \
        'bombas_caixas_d_agua_e_reservatorios_verificados'
    assert codigo_de('  Situação geral do turno ') == 'situacao_geral_do_turno'


def test_sem_permissao_de_configurar_nao_cria(app_module):
    from tests.test_authz import _cleanup_users, _login, _make_user
    cid = _cid(app_module)
    with app_module.app.app_context():
        _uid, email = _make_user(app_module, role='encarregado', client_ids=[cid])
    c = app_module.app.test_client()
    _login(c, email)
    r = c.post('/passagem-de-turno/modelos-prontos', data={'client_id': cid, 'servico': ['limpeza']})
    assert r.status_code == 403
    with app_module.app.app_context():
        assert DiarioConfiguracao.query.filter_by(client_id=cid).count() == 0
        _cleanup_users(app_module, email)
