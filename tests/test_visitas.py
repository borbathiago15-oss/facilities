"""Fase 6 — visitas de supervisão programadas (D56): a coordenação programa
a visita semanal no Shopping Centro; o agendador abre na data e avisa o
supervisor; ele faz o checklist no aplicativo; o não conforme abre UM
chamado para a gestão (F6-3)."""
from datetime import timedelta

import pytest

from facilities import tempo
from tests import fabrica


@pytest.fixture()
def cena(app_module):
    from app import db
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        ids['sup'] = fabrica.pessoa(app_module, 'sup.vis@trino.com', 'supervisor',
                                    locais=['Shopping Centro'], nome='Sueli')
        ids['sup2'] = fabrica.pessoa(app_module, 'sup2.vis@trino.com', 'supervisor',
                                     locais=['Shopping Centro'])
        ids['coord'] = fabrica.pessoa(app_module, 'coord.vis@trino.com', 'pleno',
                                      locais=['Shopping Centro'])
        ids['enc'] = fabrica.pessoa(app_module, 'enc.vis@trino.com', 'encarregado',
                                    locais=['Shopping Centro'])
        ids['fora'] = fabrica.pessoa(app_module, 'fora.vis@trino.com', 'supervisor',
                                     locais=['Hospital Norte'])
        m = rotas.criar_modelo(loc.id, {'nome': 'Qualidade'}, None)
        rotas.publicar(m, rotas.normalizar_itens([
            {'texto': 'Uniforme completo?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao'},
            {'texto': 'Banheiros', 'tipo': 'conforme', 'obrigatorio': True}]), {}, None)
        foto = rotas.criar_modelo(loc.id, {'nome': 'Com foto'}, None)
        rotas.publicar(foto, rotas.normalizar_itens([{'texto': 'x', 'tipo': 'sim_nao'}]),
                       {'exige_foto_depois': '1'}, None)
        db.session.commit()
        ids.update(modelo=m.id, modelo_foto=foto.id)
    return ids


def _u(uid):
    from app import User, db
    return db.session.get(User, uid)


def _programar(cena, **extra):
    from app import db
    from facilities.visitas import servico
    dados = {'nome': 'Visita semanal', 'modelo_id': str(cena['modelo']), 'intervalo_dias': '7',
             'proxima_em': tempo.hoje().isoformat(), 'supervisor_id': str(cena['sup'])}
    dados.update(extra)
    p = servico.salvar_programada(fabrica.local(), None, dados, _u(cena['coord']))
    db.session.commit()
    return p


def _avisos(uid):
    from facilities.core.models import Notification
    return [n.title for n in Notification.query.filter_by(user_id=uid)]


def test_programacao_valida(app_module, cena):
    from facilities.visitas.servico import RegraDaVisita
    with app_module.app.app_context():
        # Fase 10: checklist que pede foto passou a valer para a visita.
        assert _programar(cena, modelo_id=str(cena['modelo_foto'])).id
        with pytest.raises(RegraDaVisita, match='não atende'):
            _programar(cena, supervisor_id=str(cena['fora']))
        with pytest.raises(RegraDaVisita, match='365'):
            _programar(cena, intervalo_dias='0')
        with pytest.raises(RegraDaVisita, match='checklist'):
            _programar(cena, modelo_id='abc')


def test_agendador_abre_uma_por_data_e_avisa_o_supervisor(app_module, cena):
    from app import db
    from facilities.visitas import servico
    from facilities.visitas.models import Visita
    with app_module.app.app_context():
        p = _programar(cena, proxima_em=(tempo.hoje() - timedelta(days=20)).isoformat())
        hoje = tempo.hoje()
        assert servico.gerar_visitas(hoje) == 1
        assert servico.gerar_visitas(hoje) == 0
        db.session.commit()
        assert Visita.query.count() == 1          # perdeu datas: abre uma só
        assert p.proxima_em > hoje
        assert any('Visita de supervisão' in t for t in _avisos(cena['sup']))
        assert not any('Visita' in t for t in _avisos(cena['sup2']))


def _visita(cena):
    from app import db
    from facilities.visitas import servico
    from facilities.visitas.models import Visita
    _programar(cena)
    servico.gerar_visitas(tempo.hoje())
    db.session.commit()
    return Visita.query.one()


def test_nao_conforme_abre_um_chamado_para_a_gestao(app_module, cena):
    from app import db
    from facilities.chamados.models import ORIGEM_VISITA, Chamado
    from facilities.visitas import servico
    from facilities.visitas.servico import RegraDaVisita
    with app_module.app.app_context():
        v = _visita(cena)
        with pytest.raises(RegraDaVisita, match='Responda'):
            servico.registrar(_u(cena['sup']), v, {'uniforme_completo': 'sim'})
        servico.registrar(_u(cena['sup']), v, {'uniforme_completo': 'nao',
                                               'banheiros': 'nao_conforme'}, 'Faltou papel')
        db.session.commit()
        assert v.status == 'feita' and v.n_nao_conformes == 2
        ch = Chamado.query.filter_by(origem=ORIGEM_VISITA, origem_id=v.id).one()
        assert v.chamado_id == ch.id and 'Uniforme completo?' in ch.descricao
        assert any(ch.numero in t for t in _avisos(cena['coord']))
        with pytest.raises(RegraDaVisita) as e:
            servico.registrar(_u(cena['sup']), v, {'uniforme_completo': 'sim',
                                                   'banheiros': 'conforme'})
        assert e.value.codigo == 409


def test_tudo_conforme_nao_abre_chamado(app_module, cena):
    from app import db
    from facilities.chamados.models import Chamado
    from facilities.visitas import servico
    with app_module.app.app_context():
        v = _visita(cena)
        servico.registrar(_u(cena['coord']), v, {'uniforme_completo': 'sim',
                                                 'banheiros': 'conforme'})
        db.session.commit()
        assert v.chamado_id is None and Chamado.query.count() == 0


def test_so_quem_foi_designado_ou_a_gestao_faz(app_module, cena):
    from facilities.visitas import servico
    with app_module.app.app_context():
        v = _visita(cena)
        assert servico.pode_fazer(_u(cena['sup'] ), v)
        assert servico.pode_fazer(_u(cena['coord']), v)
        assert not servico.pode_fazer(_u(cena['sup2']), v)
        assert not servico.pode_fazer(_u(cena['enc']), v)
        assert not servico.pode_fazer(_u(cena['fora']), v)


def test_telas_da_visita(app_module, cena):
    with app_module.app.app_context():
        vid = _visita(cena).id
    from facilities.chamados.models import ORIGEM_VISITA, Chamado
    from facilities.visitas.models import VisitaProgramada
    cid = cena['local']
    tela = f'/novo/app/visitas/{vid}'
    # A gestão vê a programação e a visita aberta do local.
    coord = fabrica.entrar(app_module, 'coord.vis@trino.com')
    assert coord.get(f'/novo/visitas/locais/{cid}').status_code == 200
    d = fabrica.ler(coord, f'/api/v1/visitas/locais/{cid}')
    assert d['pode_montar'] is True
    assert [(p['nome'], p['modelo'], p['intervalo_dias'], p['supervisor'], p['ativo'])
            for p in d['programadas']] == [('Visita semanal', 'Qualidade', 7, 'Sueli', True)]
    assert [(v['id'], v['nome'], v['status'], v['url']) for v in d['recentes']] == [
        (vid, 'Visita semanal', 'prevista', tela)]
    # O supervisor não programa visita; faz a que lhe foi designada.
    sup = fabrica.entrar(app_module, 'sup.vis@trino.com')
    r = sup.post(f'/api/v1/visitas/locais/{cid}', data={'nome': 'x'})
    assert r.status_code == 403 and r.is_json
    assert sup.get('/novo/app/visitas').status_code == 200
    assert [(v['id'], v['nome'], v['local'], v['selo'], v['url'])
            for v in fabrica.ler(sup, '/api/v1/campo/visitas')['visitas']] == [
        (vid, 'Visita semanal', 'Shopping Centro', 'hoje', tela)]
    assert sup.get(tela).status_code == 200
    d = fabrica.ler(sup, f'/api/v1/campo/visitas/{vid}')
    # ``pode_fazer`` + os itens: é com isto que a tela mostra o "Registrar a visita".
    assert d['pode_fazer'] is True and d['visita']['status'] == 'prevista'
    assert [(i['codigo'], i['texto'], i['tipo'], i['obrigatorio']) for i in d['itens']] == [
        ('uniforme_completo', 'Uniforme completo?', 'sim_nao', True),
        ('banheiros', 'Banheiros', 'conforme', True)]
    itens = fabrica.ler(sup, '/api/v1/demandas/?tipo=visita')['itens']
    assert [(i['tipo'], i['tipo_rotulo'], i['titulo'], i['link']) for i in itens] == [
        ('visita', 'Visita de supervisão', 'Visita semanal', tela)]
    corpo = fabrica.enviar(sup, f'/api/v1/campo/visitas/{vid}',
                           {'r_uniforme_completo': 'nao', 'r_banheiros': 'conforme'})
    with app_module.app.app_context():
        ch = Chamado.query.filter_by(origem=ORIGEM_VISITA, origem_id=vid).one()
        numero = ch.numero
    # "1 item não conforme" (não "1 item(ns) não conforme(s)"); e a gestão
    # (a coordenadora da operação) recebeu mesmo o aviso do chamado.
    assert corpo['recados'] == [{'tipo': 'warning', 'texto': (
        f'Visita registrada. 1 item não conforme: o chamado {numero} foi aberto '
        'e a gestão foi avisada.')}]
    with app_module.app.app_context():
        assert ch.titulo == 'Visita de supervisão: 1 não conformidade — Visita semanal'
    assert corpo['destino'] == tela
    # Depois de feita: a tela mostra o "Feita por", o chamado e não oferece mais o registro.
    d = fabrica.ler(sup, f'/api/v1/campo/visitas/{vid}')
    assert d['pode_fazer'] is False and d['itens'] == []
    assert d['visita']['status'] == 'feita' and d['visita']['situacao_rotulo'] == 'Feita'
    assert d['visita']['quem_fez'] == 'Sueli' and d['visita']['n_nao_conformes'] == 1
    assert d['visita']['chamado']['numero'] == numero
    assert fabrica.ler(sup, '/api/v1/campo/visitas')['visitas'] == []
    # O supervisor de outro local não entra na visita nem a vê na lista.
    fora = fabrica.entrar(app_module, 'fora.vis@trino.com')
    assert fora.get(tela).status_code == 403
    r = fora.get(f'/api/v1/campo/visitas/{vid}')
    assert r.status_code == 403 and r.is_json and 'Visita semanal' not in r.get_data(as_text=True)
    assert fabrica.ler(fora, '/api/v1/campo/visitas')['visitas'] == []
    enc = fabrica.entrar(app_module, 'enc.vis@trino.com')
    assert enc.get('/novo/app/visitas').status_code == 403
    assert enc.get('/api/v1/campo/visitas').status_code == 403
    # O encarregado vê o chamado aberto pela visita, mas não a visita em si.
    itens = fabrica.ler(enc, '/api/v1/demandas/')['itens']
    assert [(i['tipo'], i['numero']) for i in itens] == [('chamado', numero)]
    assert not any('/app/visitas/' in i['link'] for i in itens)
    with app_module.app.app_context():
        assert VisitaProgramada.query.count() == 1


# ── Sem supervisor: o alerta, não o campo em branco (teste 360, 27/12/2026) ──

def test_quem_faz_a_visita_e_dito_pela_mesma_regra_do_aviso(app_module, cena):
    from app import db
    from facilities.visitas import servico
    with app_module.app.app_context():
        cid = cena['local']
        # Escolhido: o nome dele.
        q = servico.situacao_de_quem_faz(cid, cena['sup'])
        assert (q['papel'], q['texto'], q['sem_supervisor']) == ('escolhido', 'Sueli', False)
        # Ninguém escolhido: os supervisores da operação, pelo nome.
        q = servico.situacao_de_quem_faz(cid, None)
        assert q['papel'] == 'supervisores' and q['sem_supervisor'] is False
        assert q['texto'].startswith('qualquer supervisor da operação (') and 'Sueli' in q['texto']
        assert servico.quem_faz(cid, None) == ({cena['sup'], cena['sup2']}, 'supervisores')
        # O escolhido que foi desligado: alerta com o motivo e a ação.
        _u(cena['sup']).is_active = False
        db.session.commit()
        q = servico.situacao_de_quem_faz(cid, cena['sup'])
        assert q['sem_supervisor'] is True and q['texto'] == 'Sem supervisor'
        assert q['alerta'].startswith('Sueli foi desligado(a) ou não atende mais esta operação')
        assert q['acao'] == 'Edite a programação e escolha quem faz a visita.'
        # Sem nenhum supervisor: o aviso vai para a gestão — e a tela diz isso.
        _u(cena['sup2']).is_active = False
        db.session.commit()
        q = servico.situacao_de_quem_faz(cid, None)
        assert q['papel'] == 'gestao' and q['sem_supervisor'] is True
        assert 'não tem supervisor ativo' in q['alerta'] and 'gestão da operação' in q['alerta']
        # Nem supervisor nem gestão: ninguém recebe.
        _u(cena['coord']).is_active = False
        db.session.commit()
        q = servico.situacao_de_quem_faz(cid, None)
        assert q['papel'] is None and q['sem_supervisor'] is True and q['nomes'] == []
        assert 'ninguém recebe o aviso' in q['alerta']
        assert q['acao'] == ('Ligue um supervisor ou um gestor a esta operação em Pessoas e '
                             'acessos.')
        assert servico.quem_faz(cid, None) == (set(), None)


def test_tela_das_visitas_mostra_sem_supervisor_e_o_recado_nao_promete_aviso(app_module, cena):
    from app import db
    cid = cena['local']
    api = f'/api/v1/visitas/locais/{cid}'
    coord = fabrica.entrar(app_module, 'coord.vis@trino.com')
    # Com supervisor: o recado diz quem recebe o aviso.
    corpo = fabrica.enviar(coord, api, {
        'nome': 'Visita quinzenal', 'modelo_id': str(cena['modelo']), 'intervalo_dias': '15',
        'proxima_em': (tempo.hoje() + timedelta(days=3)).isoformat(),
        'supervisor_id': str(cena['sup'])})
    assert fabrica.frases(corpo) == [
        'Visita programada. Ela abre sozinha na data e avisa Sueli.']
    d = fabrica.ler(coord, api)
    assert d['sem_supervisor'] is None
    [p] = d['programadas']
    assert p['quem_faz'] == {'texto': 'Sueli', 'sem_supervisor': False, 'alerta': None,
                             'acao': None, 'nomes': ['Sueli']}
    # A operação fica sem supervisor: a programação que apontava para a Sueli
    # e a que não aponta para ninguém viram ALERTA, com o motivo e a ação.
    with app_module.app.app_context():
        _u(cena['sup']).is_active = False
        _u(cena['sup2']).is_active = False
        db.session.commit()
    corpo = fabrica.enviar(coord, api, {
        'nome': 'Visita mensal', 'modelo_id': str(cena['modelo']), 'intervalo_dias': '30',
        'proxima_em': (tempo.hoje() + timedelta(days=5)).isoformat(), 'supervisor_id': ''})
    [recado] = corpo['recados']
    assert recado['tipo'] == 'warning'
    assert recado['texto'].startswith(
        'Visita programada. Atenção — sem supervisor: esta operação não tem supervisor ativo')
    assert 'Ligue um supervisor a esta operação em Pessoas e acessos' in recado['texto']
    d = fabrica.ler(coord, api)
    assert d['sem_supervisor']['alerta'].startswith('esta operação não tem supervisor ativo')
    por_nome = {p['nome']: p['quem_faz'] for p in d['programadas']}
    assert por_nome['Visita quinzenal']['sem_supervisor'] is True
    assert por_nome['Visita quinzenal']['alerta'].startswith('Sueli foi desligado(a)')
    assert por_nome['Visita mensal']['sem_supervisor'] is True
    assert por_nome['Visita mensal']['texto'] == 'Sem supervisor'
    # Data que não é data: recusada com o motivo, não vira "hoje".
    r = coord.post(api, data={'nome': 'Visita X', 'modelo_id': str(cena['modelo']),
                              'intervalo_dias': '7', 'proxima_em': '31/02/2027'})
    assert r.status_code == 400 and r.is_json
    assert r.get_json()['error'] == ('Informe a data da próxima visita: escolha o dia no '
                                     'calendário.')
    assert len(fabrica.ler(coord, api)['programadas']) == 2


def test_recado_da_visita_concorda_com_o_numero(app_module, cena):
    from facilities.chamados.models import ORIGEM_VISITA, Chamado
    with app_module.app.app_context():
        vid = _visita(cena).id
    sup = fabrica.entrar(app_module, 'sup.vis@trino.com')
    corpo = fabrica.enviar(sup, f'/api/v1/campo/visitas/{vid}',
                           {'r_uniforme_completo': 'nao', 'r_banheiros': 'nao_conforme'})
    [recado] = fabrica.frases(corpo)
    assert recado.startswith('Visita registrada. 2 itens não conformes: o chamado ')
    assert '(s)' not in recado and '(ns)' not in recado
    with app_module.app.app_context():
        ch = Chamado.query.filter_by(origem=ORIGEM_VISITA, origem_id=vid).one()
        assert ch.titulo == 'Visita de supervisão: 2 não conformidades — Visita semanal'
