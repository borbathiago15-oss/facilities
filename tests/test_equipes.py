"""Fase 6 — equipe do posto: funcionários, escala sem sobreposição, presença
lançada pelo supervisor e cobertura de falta que reescala a rota.

O caso: no Shopping Centro, a Ana (com login) e a Mariana (sem login) são
ASG do posto "Limpeza 2º andar — manhã", que executa a rota da manhã. A Ana
falta; a Mariana cobre por atestado; as tarefas da rota passam para ela.
"""
from datetime import time, timedelta

import pytest

from facilities import tempo
from tests import fabrica

TODOS = '1234567'


@pytest.fixture()
def cena(app_module):
    from app import User, db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        ids['ana_u'] = fabrica.pessoa(app_module, 'ana.eq@trino.com', 'encarregado',
                                      locais=['Shopping Centro'], nome='Ana')
        ids['bia_u'] = fabrica.pessoa(app_module, 'bia.eq@trino.com', 'encarregado',
                                      locais=['Shopping Centro'], nome='Bia')
        ids['sup'] = fabrica.pessoa(app_module, 'sup.eq@trino.com', 'supervisor',
                                    locais=['Shopping Centro'])
        ids['coord'] = fabrica.pessoa(app_module, 'coord.eq@trino.com', 'pleno',
                                      locais=['Shopping Centro'])
        ids['sup_fora'] = fabrica.pessoa(app_module, 'sup.fora.eq@trino.com', 'supervisor',
                                         locais=['Hospital Norte'])
        coord = db.session.get(User, ids['coord'])
        m = rotas.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]),
                       {}, None)
        rota = rotas.salvar_rota(loc, None, {'nome': 'Manhã', 'turno': '1º Turno',
                                             'hora_inicio': '00:00', 'hora_fim': '23:59',
                                             'tolerancia_min': '60', 'dias_semana': TODOS,
                                             'presencas_por_turno': '2'})
        rotas.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': m.id,
                                       'horarios': '08:00, 12:00, 20:00'})
        rotas.salvar_escala(rota, {'user_id': ids['ana_u'], 'dias_semana': TODOS,
                                   'data_inicio': (tempo.hoje() - timedelta(days=30))
                                   .isoformat()})
        ana = eq.salvar_funcionario(loc, None, {'nome': 'Ana', 'funcao': 'ASG',
                                                'user_id': str(ids['ana_u'])}, coord)
        mariana = eq.salvar_funcionario(loc, None, {'nome': 'Mariana', 'funcao': 'ASG'}, coord)
        bia = eq.salvar_funcionario(loc, None, {'nome': 'Bia', 'user_id': str(ids['bia_u'])},
                                    coord)
        posto = eq.salvar_posto(loc, None, {'nome': 'Limpeza 2º andar — manhã',
                                            'hora_inicio': '07:00', 'hora_fim': '15:00',
                                            'rota_id': str(rota.id)})
        esc = eq.salvar_escala(loc, {'funcionario_id': ana.id, 'posto_id': posto.id,
                                     'dias_semana': TODOS,
                                     'data_inicio': (tempo.hoje() - timedelta(days=30))
                                     .isoformat()}, coord)
        db.session.commit()
        ids.update(rota=rota.id, ana=ana.id, mariana=mariana.id, bia=bia.id, posto=posto.id,
                   escala=esc.id)
    return ids


def _u(uid):
    from app import User, db
    return db.session.get(User, uid)


# ── Sobreposição (regra pura) ─────────────────────────────────────────────

@pytest.mark.parametrize('a, b, cruza', [
    (('12345', '07:00', '15:00'), ('12345', '14:00', '22:00'), True),
    (('12345', '07:00', '15:00'), ('12345', '15:00', '23:00'), False),   # encosta, não cruza
    (('1', '07:00', '15:00'), ('2', '07:00', '15:00'), False),
    (('1', '22:00', '06:00'), ('2', '05:00', '12:00'), True),            # noite invade a terça
    (('7', '22:00', '06:00'), ('1', '05:00', '12:00'), True),            # domingo → segunda
    (('7', '22:00', '06:00'), ('1', '06:00', '12:00'), False),
])
def test_sobreposicao_semanal(a, b, cruza):
    from facilities.equipes.servico import se_sobrepoem

    def h(x):
        return time(*map(int, x.split(':')))
    assert se_sobrepoem(a[0], h(a[1]), h(a[2]), b[0], h(b[1]), h(b[2])) is cruza


# ── Cadastro e escala ─────────────────────────────────────────────────────

def test_login_do_funcionario_e_unico_e_do_local(app_module, cena):
    from facilities.equipes import servico as eq
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        loc = fabrica.local()
        with pytest.raises(RegraDaEquipe, match='já está ligado'):
            eq.salvar_funcionario(loc, None, {'nome': 'Outra', 'user_id': str(cena['ana_u'])},
                                  None)
        with pytest.raises(RegraDaEquipe, match='não atende'):
            eq.salvar_funcionario(loc, None, {'nome': 'Outra', 'user_id': str(cena['sup_fora'])},
                                  None)
        with pytest.raises(RegraDaEquipe, match='nome'):
            eq.salvar_funcionario(loc, None, {'nome': ' '}, None)


def test_escala_nao_poe_a_pessoa_em_dois_postos_ao_mesmo_tempo(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes.models import EscalaTrabalho
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        loc = fabrica.local()
        tarde = eq.salvar_posto(loc, None, {'nome': 'Recepção tarde', 'hora_inicio': '14:00',
                                            'hora_fim': '22:00'})
        noite = eq.salvar_posto(loc, None, {'nome': 'Noite', 'hora_inicio': '15:00',
                                            'hora_fim': '23:00'})
        with pytest.raises(RegraDaEquipe, match='dois postos') as e:
            eq.salvar_escala(loc, {'funcionario_id': cena['ana'], 'posto_id': tarde.id,
                                   'dias_semana': '1'}, None)
        assert e.value.codigo == 409
        # Encostar não é cruzar; outra pessoa no mesmo horário também pode.
        eq.salvar_escala(loc, {'funcionario_id': cena['ana'], 'posto_id': noite.id,
                               'dias_semana': '1'}, None)
        eq.salvar_escala(loc, {'funcionario_id': cena['mariana'], 'posto_id': tarde.id,
                               'dias_semana': '1'}, None)
        # Escala encerrada antes não conflita mais.
        antiga = db.session.get(EscalaTrabalho, cena['escala'])
        eq.encerrar_escala(antiga, tempo.hoje() - timedelta(days=1))
        eq.salvar_escala(loc, {'funcionario_id': cena['ana'], 'posto_id': tarde.id,
                               'dias_semana': '2',
                               'data_inicio': (tempo.hoje() + timedelta(days=2)).isoformat()},
                         None)
        db.session.commit()


def test_mudar_horario_do_posto_confere_as_escalas(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes.models import Posto
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        loc = fabrica.local()
        tarde = eq.salvar_posto(loc, None, {'nome': 'Tarde', 'hora_inicio': '16:00',
                                            'hora_fim': '22:00'})
        eq.salvar_escala(loc, {'funcionario_id': cena['ana'], 'posto_id': tarde.id,
                               'dias_semana': TODOS}, None)
        db.session.commit()
        with pytest.raises(RegraDaEquipe, match='dois postos'):
            eq.salvar_posto(loc, db.session.get(Posto, cena['posto']),
                            {'nome': 'Limpeza 2º andar — manhã', 'hora_inicio': '07:00',
                             'hora_fim': '17:00'})


# ── Presença ──────────────────────────────────────────────────────────────

def _escala():
    from facilities.equipes.models import EscalaTrabalho
    return EscalaTrabalho.query.first()


def test_presenca_so_supervisor_ou_gestao_do_local(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        e = _escala()
        hoje = tempo.hoje()
        for uid in (cena['ana_u'], cena['sup_fora']):
            with pytest.raises(RegraDaEquipe) as erro:
                eq.registrar_presenca(_u(uid), e, hoje, 'veio')
            assert erro.value.codigo == 403
        with pytest.raises(RegraDaEquipe, match='antes'):
            eq.registrar_presenca(_u(cena['sup']), e, hoje + timedelta(days=1), 'veio')
        with pytest.raises(RegraDaEquipe, match='últimos'):
            eq.registrar_presenca(_u(cena['sup']), e, hoje - timedelta(days=8), 'veio')
        with pytest.raises(RegraDaEquipe, match='veio, faltou'):
            eq.registrar_presenca(_u(cena['sup']), e, hoje, 'chegou_cedo')
        p = eq.registrar_presenca(_u(cena['sup']), e, hoje, 'atrasou', 'ônibus')
        p2 = eq.registrar_presenca(_u(cena['coord']), e, hoje, 'veio')
        db.session.commit()
        assert p.id == p2.id and p2.situacao == 'veio' and p2.registrada_por == cena['coord']


def test_quem_nao_esta_escalado_no_dia_nao_recebe_presenca(app_module, cena):
    from facilities.equipes import servico as eq
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        e = _escala()
        e.dias_semana = str((tempo.hoje() + timedelta(days=1)).isoweekday())
        with pytest.raises(RegraDaEquipe, match='não está escalado'):
            eq.registrar_presenca(_u(cena['sup']), e, tempo.hoje(), 'veio')


def test_falta_dispensa_o_pedido_de_presenca_aleatoria(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import ConfirmacaoPresenca
    with app_module.app.app_context():
        hoje = tempo.hoje()
        # Começo do dia: os pedidos de presença ainda estão todos no futuro
        # (horário que já passou não vira pedido).
        cedo = tempo.para_utc(hoje, time(0, 0))
        rotas.gerar(hoje, [cena['local']], agora_utc=cedo)
        db.session.commit()
        pedidos = ConfirmacaoPresenca.query.filter_by(user_id=cena['ana_u'], data=hoje).all()
        assert len(pedidos) == 2
        eq.registrar_presenca(_u(cena['sup']), _escala(), hoje, 'faltou')
        db.session.commit()
        assert {c.status for c in pedidos} == {'dispensada'}


# ── Cobertura ─────────────────────────────────────────────────────────────

def _tarefas(uid=None, data=None):
    from facilities.rotas.models import TarefaDia
    q = TarefaDia.query.filter_by(data=data or tempo.hoje())
    return [t for t in q.all() if uid is None or t.user_id == uid]


def test_cobertura_passa_as_tarefas_da_rota_para_quem_cobriu(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes.servico import RegraDaEquipe
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import ConfirmacaoPresenca
    with app_module.app.app_context():
        hoje = tempo.hoje()
        # Começo do dia: os pedidos de presença ainda estão todos no futuro
        # (horário que já passou não vira pedido).
        cedo = tempo.para_utc(hoje, time(0, 0))
        rotas.gerar(hoje, [cena['local']], agora_utc=cedo)
        db.session.commit()
        assert len(_tarefas(cena['ana_u'])) == 3
        sup = _u(cena['sup'])
        p = eq.registrar_presenca(sup, _escala(), hoje, 'veio')
        with pytest.raises(RegraDaEquipe, match='só para falta'):
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'], 'motivo': 'x'})
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        with pytest.raises(RegraDaEquipe, match='motivo'):
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'], 'motivo': ''})
        with pytest.raises(RegraDaEquipe, match='própria falta'):
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['ana'], 'motivo': 'atestado'})
        c, passadas = eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'],
                                                      'motivo': 'atestado médico'},
                                             agora_utc=cedo)
        db.session.commit()
        assert passadas == 3
        assert len(_tarefas(cena['bia_u'])) == 3 and not _tarefas(cena['ana_u'])
        # A Bia passa a receber os pedidos de presença da rota.
        assert ConfirmacaoPresenca.query.filter_by(user_id=cena['bia_u'], data=hoje,
                                                   status='pendente').count() == 2
        # Gerar de novo não devolve nada para a Ana.
        rotas.gerar(hoje, [cena['local']], agora_utc=cedo)
        db.session.commit()
        assert not _tarefas(cena['ana_u'])
        # Com cobertura, a falta não vira "veio" sem a gestão corrigir.
        with pytest.raises(RegraDaEquipe, match='já tem cobertura'):
            eq.registrar_presenca(sup, _escala(), hoje, 'veio')
        with pytest.raises(RegraDaEquipe, match='já foi coberta'):
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['mariana'],
                                            'motivo': 'troca'})


def test_cobertura_por_quem_nao_usa_o_app_deixa_as_tarefas_sem_escalado(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        hoje = tempo.hoje()
        rotas.gerar(hoje, [cena['local']])
        sup = _u(cena['sup'])
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        _c, passadas = eq.registrar_cobertura(sup, p, {'funcionario_id': cena['mariana'],
                                                       'motivo': 'folga trocada'})
        db.session.commit()
        assert passadas == 3 and len(_tarefas()) == 3
        assert all(t.user_id is None for t in _tarefas())


def test_cobertura_antes_da_rodada_gera_ja_com_quem_cobre(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        hoje = tempo.hoje()
        sup = _u(cena['sup'])
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'], 'motivo': 'atestado'})
        db.session.commit()
        rotas.gerar(hoje, [cena['local']])
        db.session.commit()
        assert len(_tarefas(cena['bia_u'])) == 3


def test_quem_tambem_faltou_nao_cobre(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        loc = fabrica.local()
        hoje = tempo.hoje()
        tarde = eq.salvar_posto(loc, None, {'nome': 'Tarde', 'hora_inicio': '15:00',
                                            'hora_fim': '23:00'})
        eb = eq.salvar_escala(loc, {'funcionario_id': cena['bia'], 'posto_id': tarde.id,
                                    'dias_semana': TODOS,
                                    'data_inicio': hoje.isoformat()}, None)
        sup = _u(cena['sup'])
        eq.registrar_presenca(sup, eb, hoje, 'faltou')
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        db.session.commit()
        with pytest.raises(RegraDaEquipe, match='também está com falta'):
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'], 'motivo': 'atestado'})


# ── Mês ───────────────────────────────────────────────────────────────────

def test_mes_mostra_previsto_lancado_e_faltas(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    with app_module.app.app_context():
        hoje = tempo.hoje()
        sup = _u(cena['sup'])
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        eq.registrar_cobertura(sup, p, {'funcionario_id': cena['mariana'], 'motivo': 'atestado'})
        db.session.commit()
        g = eq.mes(cena['local'], hoje.year, hoje.month)
        assert len(g['linhas']) == 1
        assert g['totais']['previstos'] == hoje.day
        assert g['totais']['lancados'] == 1
        assert g['totais']['faltas'] == 1 and g['totais']['cobertas'] == 1
        celula = g['linhas'][0]['celulas'][hoje.day - 1]
        assert celula['presenca'].cobertura is not None


# ── Telas ─────────────────────────────────────────────────────────────────

def test_gestao_cadastra_supervisor_so_ve(app_module, cena):
    from facilities.equipes.models import Funcionario
    cid = cena['local']
    tela, api = f'/novo/equipes/locais/{cid}', f'/api/v1/equipes/locais/{cid}'
    coord = fabrica.entrar(app_module, 'coord.eq@trino.com')
    corpo = fabrica.enviar(coord, f'{api}/funcionarios', {'nome': 'Carla', 'funcao': 'ASG'})
    assert fabrica.frases(corpo) == ['Funcionário cadastrado.'] and corpo['destino'] == tela
    d = fabrica.ler(coord, api)
    assert d['pode_montar'] is True
    assert [(f['nome'], f['funcao'], f['usa_app']) for f in d['funcionarios']] == [
        ('Ana', 'ASG', True), ('Bia', '', True), ('Carla', 'ASG', False), ('Mariana', 'ASG', False)]
    assert coord.get(tela).status_code == 200 and coord.get(f'{tela}/mes').status_code == 200
    mes = fabrica.ler(coord, f'{api}/mes')
    assert [(x['funcionario'], x['posto']) for x in mes['linhas']] == [
        ('Ana', 'Limpeza 2º andar — manhã')]
    # O supervisor vê a equipe, mas a tela não lhe oferece o cadastro — e o
    # servidor recusa o envio.
    sup = fabrica.entrar(app_module, 'sup.eq@trino.com')
    assert sup.get(tela).status_code == 200
    d = fabrica.ler(sup, api)
    assert d['pode_montar'] is False
    assert [f['nome'] for f in d['funcionarios']] == ['Ana', 'Bia', 'Carla', 'Mariana']
    r = sup.post(f'{api}/funcionarios', data={'nome': 'Invasão'})
    assert r.status_code == 403 and r.is_json
    # O supervisor de outro local não entra: nem na página, nem na API.
    fora = fabrica.entrar(app_module, 'sup.fora.eq@trino.com')
    assert fora.get(tela).status_code == 403
    r = fora.get(api)
    assert r.status_code == 403 and r.is_json and 'Carla' not in r.get_data(as_text=True)
    # O endereço antigo só leva à tela; o envio antigo não existe mais.
    r = coord.get(f'/equipes/locais/{cid}')
    assert r.status_code == 302 and r.headers['Location'] == tela
    assert coord.post(f'/equipes/locais/{cid}/funcionarios',
                      data={'nome': 'Antiga'}).status_code in (404, 405)
    with app_module.app.app_context():
        assert sorted(f.nome for f in Funcionario.query.filter_by(client_id=cid)) == [
            'Ana', 'Bia', 'Carla', 'Mariana']


def test_app_supervisor_lanca_falta_e_cobertura(app_module, cena):
    from facilities.equipes.models import Presenca
    hoje = tempo.hoje().isoformat()
    sup = fabrica.entrar(app_module, 'sup.eq@trino.com')
    assert sup.get('/novo/app/equipe').status_code == 200
    d = fabrica.ler(sup, '/api/v1/campo/equipe')
    [loc] = d['locais']
    assert loc['nome'] == 'Shopping Centro' and d['data'] == hoje
    assert loc['linhas'] == [{'escala_id': cena['escala'], 'funcionario_id': cena['ana'],
                              'funcionario': 'Ana',
                              'detalhe': 'Limpeza 2º andar — manhã · das 07:00 às 15:00 · ASG',
                              'presenca': None,
                              # Teste de estresse 4: quem é a pessoa da linha (o
                              # login dela) e se é a 2ª linha da mesma pessoa.
                              'pessoa': f"u{cena['ana_u']}", 'continua': False}]
    corpo = fabrica.enviar(sup, '/api/v1/campo/equipe/presenca',
                           {'escala_id': cena['escala'], 'situacao': 'faltou'})
    # A falta sem cobertura sai como AVISO, e diz o que acontece com a rota.
    assert fabrica.frases(corpo) == [
        'Ana: faltou. Falta sem cobertura: as tarefas da rota de hoje continuam no nome de '
        'Ana até alguém cobrir. Registre quem cobriu.']
    assert corpo['recados'][0]['tipo'] == 'warning'
    assert corpo['destino'] == f"/novo/app/equipe?data={hoje}#escala-{cena['escala']}"
    with app_module.app.app_context():
        pid = Presenca.query.one().id
    # Falta sem cobertura: é com isto que a tela pergunta "Alguém cobriu esta
    # falta?" e lista quem pode cobrir.
    [loc] = fabrica.ler(sup, '/api/v1/campo/equipe')['locais']
    assert loc['linhas'][0]['presenca'] == {'id': pid, 'situacao': 'faltou', 'rotulo': 'Faltou',
                                            'cobertura': None}
    assert {'id': cena['mariana'], 'nome': 'Mariana'} in loc['cobridores']
    corpo = fabrica.enviar(sup, f'/api/v1/campo/equipe/presencas/{pid}/cobertura',
                           {'funcionario_id': cena['mariana'], 'motivo': 'atestado'})
    [recado] = fabrica.frases(corpo)
    assert recado.startswith('Cobertura registrada: Mariana.')
    [loc] = fabrica.ler(sup, '/api/v1/campo/equipe')['locais']
    # Causa e valor são opcionais: sem eles, nulos (nunca zero).
    assert loc['linhas'][0]['presenca']['cobertura'] == {'funcionario': 'Mariana',
                                                        'motivo': 'atestado',
                                                        'causa': None, 'valor': None}
    # A encarregada VÊ a equipe de hoje dos locais dela (teste de estresse 2),
    # mas não lança presença: a tela vem sem os botões e a API recusa o envio.
    ana = fabrica.entrar(app_module, 'ana.eq@trino.com')
    assert ana.get('/novo/app/equipe').status_code == 200
    r = ana.get('/api/v1/campo/equipe')
    assert r.status_code == 200 and r.get_json()['pode_lancar'] is False
    r = ana.post('/api/v1/campo/equipe/presenca', data={'escala_id': cena['escala'],
                                                        'situacao': 'veio'})
    assert r.status_code == 403 and r.is_json
    # O supervisor de outro local não vê a Ana nem lança por ela.
    fora = fabrica.entrar(app_module, 'sup.fora.eq@trino.com')
    r = fora.get('/api/v1/campo/equipe')
    assert r.status_code == 200 and 'Ana' not in r.get_data(as_text=True)
    # (a tela só lista o local que tem escalado no dia: o Hospital Norte não tem)
    assert r.get_json()['locais'] == []
    r = fora.post('/api/v1/campo/equipe/presenca', data={'escala_id': cena['escala'],
                                                         'situacao': 'veio'})
    assert r.status_code == 403 and r.is_json
    with app_module.app.app_context():
        assert Presenca.query.one().situacao == 'faltou'


# ── Correções do teste 360 e do teste de persona (27/12/2026) ──────────────

def test_contar_pessoas_e_a_fonte_unica_e_bate_com_a_tela(app_module, cena):
    """A contagem de pessoas tem UMA fonte (``contar_pessoas``): o número da
    tela de Equipes é o dela — ativos, cada pessoa uma vez, sem desligado,
    sem login inativo ou excluído, sem rota desativada."""
    from app import User, db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import Rota
    cid = cena['local']
    api = f'/api/v1/equipes/locais/{cid}'
    coord = fabrica.entrar(app_module, 'coord.eq@trino.com')
    with app_module.app.app_context():
        outro = fabrica.local('Hospital Norte')
        # Ana e Bia (cadastro + login, a Ana também na rota) e Mariana: 3
        # pessoas, cada uma contada uma vez.
        assert eq.contar_pessoas([cid]) == {cid: 3}
        # Operação sem ninguém vem com zero (não some do dicionário).
        assert eq.contar_pessoas([cid, outro.id]) == {cid: 3, outro.id: 0}
        assert eq.contar_pessoas([]) == {} and eq.contar_pessoas(None) == {}
        # Quem está só na rota (sem cadastro de funcionário) entra na conta.
        duda = fabrica.pessoa(app_module, 'duda.eq@trino.com', 'encarregado',
                              locais=['Shopping Centro'], nome='Duda')
        rota = db.session.get(Rota, cena['rota'])
        rotas.salvar_escala(rota, {'user_id': duda, 'dias_semana': '6',
                                   'data_inicio': tempo.hoje().isoformat()})
        db.session.commit()
        assert eq.contar_pessoas([cid]) == {cid: 4}
        # O funcionário desligado continua na lista, mas não conta.
        db.session.get(eq.Funcionario, cena['mariana']).is_active = False
        db.session.commit()
        assert eq.contar_pessoas([cid]) == {cid: 3}
    d = fabrica.ler(coord, api)
    # A tela mostra os 5 registros (a desligada com o selo) e conta 3.
    assert d['total_de_pessoas'] == 3
    assert sum(1 for p in d['equipe'] if p['ativo']) == 3
    assert [p['nome'] for p in d['equipe'] if not p['ativo']] == ['Mariana']
    with app_module.app.app_context():
        # O login inativo e o excluído saem da rota — e da conta.
        db.session.get(User, duda).is_active = False
        db.session.commit()
        assert eq.contar_pessoas([cid]) == {cid: 2}
        # … e a rota desativada não põe ninguém na equipe.
        db.session.get(User, duda).is_active = True
        db.session.get(Rota, cena['rota']).is_active = False
        db.session.commit()
        assert eq.contar_pessoas([cid]) == {cid: 2}
        assert eq.contar_pessoas([cid]) == {
            cid: eq.pessoas_na_equipe(eq.equipe_do_local(fabrica.local()))}
    assert fabrica.ler(coord, api)['total_de_pessoas'] == 2


def test_rota_que_ja_se_chama_rota_nao_repete_o_prefixo():
    from facilities.equipes import servico as eq
    assert eq.rotulo_da_rota('Manhã') == 'Rota Manhã'
    assert eq.rotulo_da_rota('Rota Banheiros') == 'Rota Banheiros'
    assert eq.rotulo_da_rota('ROTA 2 — tarde') == 'ROTA 2 — tarde'
    assert eq.rotulo_da_rota('rotas da manhã') == 'rotas da manhã'
    # "Rotativa" não é "Rota": o prefixo entra.
    assert eq.rotulo_da_rota('Rotativa') == 'Rota Rotativa'
    assert eq.rotulo_da_rota('  Banheiros ') == 'Rota Banheiros'


def test_mes_conta_cada_falta_uma_vez_mesmo_com_a_escala_relancada(app_module, cena):
    """A escala encerrada e relançada no MESMO posto dá duas linhas no mês; a
    presença do dia aparecia (e contava) nas duas."""
    from app import db
    from facilities.equipes import servico as eq
    with app_module.app.app_context():
        loc = fabrica.local()
        hoje = tempo.hoje()
        sup = _u(cena['sup'])
        # (a escala nova começa dois dias depois do fim da antiga: a regra da
        # sobreposição guarda um dia de folga para o turno da noite)
        anteontem = hoje - timedelta(days=2)
        eq.encerrar_escala(_escala(), anteontem)
        nova = eq.salvar_escala(loc, {'funcionario_id': cena['ana'], 'posto_id': cena['posto'],
                                      'dias_semana': TODOS, 'data_inicio': hoje.isoformat()},
                                _u(cena['coord']))
        db.session.commit()
        eq.registrar_presenca(sup, nova, hoje, 'faltou')
        db.session.commit()
        g = eq.mes(cena['local'], hoje.year, hoje.month)
        assert g['totais']['faltas'] == 1 and g['totais']['lancados'] == 1
        # Cada dia do mês é previsto numa linha só (ontem, entre uma escala e
        # a outra, é da linha da rota em que a Ana está escalada).
        assert g['totais']['previstos'] == hoje.day
        com_presenca = [(n, c['dia']) for n, linha in enumerate(g['linhas'])
                        for c in linha['celulas'] if c['presenca'] is not None]
        assert len(com_presenca) == 1 and com_presenca[0][1] == hoje
        # A presença está na linha em que o dia estava PREVISTO (a escala nova).
        dona = g['linhas'][com_presenca[0][0]]
        assert dona['escala'].id == nova.id
        # A escala antiga só aparece se ainda valeu algum dia deste mês.
        das_escalas = [linha for linha in g['linhas'] if linha['escala'] is not None]
        assert len(das_escalas) == (2 if anteontem.month == hoje.month else 1)


def test_mes_nao_mostra_a_escala_que_nao_previu_dia_nenhum(app_module, cena):
    from app import db
    from facilities.equipes import servico as eq
    with app_module.app.app_context():
        loc = fabrica.local()
        hoje = tempo.hoje()
        # A escala lançada e encerrada antes de valer um dia (só aos domingos,
        # de uma segunda a uma terça) não vira linha vazia na conferência.
        segunda = hoje - timedelta(days=hoje.isoweekday() - 1)
        tarde = eq.salvar_posto(loc, None, {'nome': 'Tarde', 'hora_inicio': '15:00',
                                            'hora_fim': '23:00'})
        e = eq.salvar_escala(loc, {'funcionario_id': cena['mariana'], 'posto_id': tarde.id,
                                   'dias_semana': '7', 'data_inicio': segunda.isoformat()},
                             _u(cena['coord']))
        e.data_fim = segunda + timedelta(days=1)
        db.session.commit()
        g = eq.mes(cena['local'], segunda.year, segunda.month)
        assert [linha['nome'] for linha in g['linhas']] == ['Ana']


def test_mes_da_conferencia_diz_o_estado_real_e_recusa_mes_invalido(app_module, cena):
    api = f"/api/v1/equipes/locais/{cena['local']}/mes"
    coord = fabrica.entrar(app_module, 'coord.eq@trino.com')
    hoje = tempo.hoje()
    d = fabrica.ler(coord, api)
    assert d['estado']['estado'] == 'aberto'
    assert d['estado']['rotulo'] == f"Mês em aberto — parcial até {hoje.strftime('%d/%m/%Y')}"
    passado = (hoje.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
    d = fabrica.ler(coord, f'{api}?m={passado}')
    assert d['estado'] == {'estado': 'fechado', 'rotulo': 'Mês encerrado',
                           'texto': 'Mês encerrado: os números são do mês inteiro.'}
    futuro = (hoje.replace(day=1) + timedelta(days=32)).strftime('%Y-%m')
    d = fabrica.ler(coord, f'{api}?m={futuro}')
    assert d['estado']['estado'] == 'futuro' and d['totais']['previstos'] == 0
    # Mês que não é mês: recusado com o motivo, não vira o mês de hoje.
    for errado in ('2026-13', 'abc', '13/2026'):
        corpo = fabrica.ler(coord, f'{api}?m={errado}', status=400)
        assert 'não é um mês válido' in corpo['error'], corpo


def test_dia_invalido_na_equipe_do_dia_e_recusado_e_nao_vira_hoje(app_module, cena):
    from facilities.equipes.models import Presenca
    sup = fabrica.entrar(app_module, 'sup.eq@trino.com')
    hoje = tempo.hoje()
    assert fabrica.ler(sup, '/api/v1/campo/equipe')['data'] == hoje.isoformat()
    ontem = (hoje - timedelta(days=1)).isoformat()
    assert fabrica.ler(sup, f'/api/v1/campo/equipe?data={ontem}')['data'] == ontem
    corpo = fabrica.ler(sup, '/api/v1/campo/equipe?data=2026-02-31', status=400)
    assert 'não é uma data válida' in corpo['error']
    antigo = hoje - timedelta(days=30)
    corpo = fabrica.ler(sup, f'/api/v1/campo/equipe?data={antigo.isoformat()}', status=400)
    assert antigo.strftime('%d/%m/%Y') in corpo['error'] and 'até hoje' in corpo['error']
    amanha = (hoje + timedelta(days=1)).isoformat()
    fabrica.ler(sup, f'/api/v1/campo/equipe?data={amanha}', status=400)
    # O envio com a data errada é recusado: a falta NÃO é lançada em hoje.
    r = sup.post('/api/v1/campo/equipe/presenca?data=31-12-2026',
                 data={'escala_id': cena['escala'], 'situacao': 'faltou'})
    assert r.status_code == 400 and r.is_json
    with app_module.app.app_context():
        assert Presenca.query.count() == 0


def test_cobertura_sem_ninguem_disponivel_e_recusada_com_o_motivo(app_module, cena):
    """N9: sem ninguém para cobrir, o servidor recusa com o motivo e o que
    fazer (a mesma frase que a tela mostra) — não aceita um envio vazio."""
    from app import db
    from facilities.equipes import servico as eq
    from facilities.equipes import telas as eqt
    from facilities.equipes.servico import RegraDaEquipe
    with app_module.app.app_context():
        loc = fabrica.local()
        hoje = tempo.hoje()
        sup, coord = _u(cena['sup']), _u(cena['coord'])
        p = eq.registrar_presenca(sup, _escala(), hoje, 'faltou')
        db.session.commit()
        assert [nome for _, nome in eq.quem_pode_cobrir(p)] == ['Bia', 'Mariana']
        assert eqt._recado_da_presenca('Ana', p)[1] == 'warning'
        # A Mariana é desligada e a Bia também falta: não sobra ninguém.
        db.session.get(eq.Funcionario, cena['mariana']).is_active = False
        tarde = eq.salvar_posto(loc, None, {'nome': 'Tarde', 'hora_inicio': '15:00',
                                            'hora_fim': '23:00'})
        eb = eq.salvar_escala(loc, {'funcionario_id': cena['bia'], 'posto_id': tarde.id,
                                    'dias_semana': TODOS, 'data_inicio': hoje.isoformat()}, coord)
        eq.registrar_presenca(sup, eb, hoje, 'faltou')
        db.session.commit()
        assert eq.quem_pode_cobrir(p) == []
        with pytest.raises(RegraDaEquipe) as recusa:
            eq.registrar_cobertura(sup, p, {'funcionario_id': cena['bia'], 'motivo': 'atestado'})
        assert recusa.value.mensagem == eq.MSG_SEM_QUEM_CUBRA and recusa.value.codigo == 409
        texto, tom = eqt._recado_da_presenca('Ana', p)
        assert tom == 'warning' and eq.MSG_SEM_QUEM_CUBRA in texto
        pid = p.id
    # A tela do supervisor recebe quais faltas estão sem ninguém para cobrir.
    sup_c = fabrica.entrar(app_module, 'sup.eq@trino.com')
    r = sup_c.post(f'/api/v1/campo/equipe/presencas/{pid}/cobertura',
                   data={'funcionario_id': cena['bia'], 'motivo': 'atestado'})
    assert r.is_json and eq.MSG_SEM_QUEM_CUBRA in fabrica.frases(r.get_json())
    with app_module.app.app_context():
        from facilities.equipes.models import Cobertura
        assert Cobertura.query.count() == 0


def test_recado_da_cobertura_concorda_com_o_numero(app_module, cena):
    """"3 tarefa(s) da rota" → "3 tarefas da rota passaram" / "1 tarefa da
    rota passou"; sem aplicativo, é aviso e diz o que fazer."""
    from app import db
    from facilities.equipes.models import Presenca
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        rotas.gerar(tempo.hoje(), [cena['local']])
        db.session.commit()
    sup = fabrica.entrar(app_module, 'sup.eq@trino.com')
    fabrica.enviar(sup, '/api/v1/campo/equipe/presenca',
                   {'escala_id': cena['escala'], 'situacao': 'faltou'})
    with app_module.app.app_context():
        pid = Presenca.query.one().id
    corpo = fabrica.enviar(sup, f'/api/v1/campo/equipe/presencas/{pid}/cobertura',
                           {'funcionario_id': cena['mariana'], 'motivo': 'atestado'})
    [recado] = corpo['recados']
    assert recado['tipo'] == 'warning'
    assert recado['texto'] == (
        'Cobertura registrada: Mariana. 3 tarefas da rota passaram para Mariana, que não usa '
        'o aplicativo: não recebe aviso no celular. Avise a equipe.')
    assert '(s)' not in recado['texto']
