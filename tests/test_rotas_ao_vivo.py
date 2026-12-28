"""Rotas ao vivo (pedido do dono do produto, 27/12/2026): o painel das rotas
de hoje, agora, para o gestor do contrato — por cliente, local e turno.

Uma tela responde: quem está em rota (por auxiliar), as paradas feitas, as
pendentes e as atrasadas, o desvio em aberto, o percentual do turno e o que já
terminou. O filtro é por cliente e por local, e um cliente não se mistura com
outro.

A conta (``rotas.ao_vivo.painel``) é provada com o relógio fixo; os filtros, a
carteira e a porta, pela API (``/api/v1/rotas/ao-vivo``).
"""
import uuid
from datetime import date, timedelta

import pytest

from tests import fabrica
from tests.fabrica import ler
from tests.test_teste_estresse import _as, base, dois_clientes  # noqa: F401  (fixtures)

API = '/api/v1/rotas/ao-vivo'
DIA = date(2027, 4, 6)          # uma terça, longe dos outros testes


@pytest.fixture()
def cena(app_module, dois_clientes):  # noqa: F811
    """Dois clientes. No Alfa: o Armazém 1 com a rota da manhã (1º Turno, da
    Ana, quatro paradas) e a da tarde (2º Turno, da Bia, duas paradas); o
    Armazém 2 com a ronda da manhã (1º Turno, sem ninguém escalado, duas
    paradas) e a vigília (Noturno, das 22h às 6h, duas paradas). No Beta: a
    Loja 1 com a rota comercial (do Bruno, duas paradas). As tarefas do dia
    (e as da véspera, no Armazém 2) já estão geradas; nada foi feito ainda."""
    from app import Client, db
    from facilities.cadastros import servico as cad
    from facilities.rotas import servico as rotas
    d, s, ids = dois_clientes, dois_clientes['sufixo'], {}
    with app_module.app.app_context():
        ids['ana'] = fabrica.pessoa(app_module, f'ana.vivo.{s}@trino.com', 'asg',
                                    locais=[d['a1']], nome='Ana Auxiliar')
        ids['bia'] = fabrica.pessoa(app_module, f'bia.vivo.{s}@trino.com', 'asg',
                                    locais=[d['a1'], d['a2']], nome='Bia Auxiliar')
        ids['bruno'] = fabrica.pessoa(app_module, f'bruno.vivo.{s}@trino.com', 'asg',
                                      locais=[d['b1']], nome='Bruno Auxiliar')

        def rota(local_id, nome, turno, inicio, fim, horarios, quem=None):
            loc = db.session.get(Client, local_id)
            setor = cad.salvar_setor(loc, None, {'nome': f'Setor {nome}'}, None)
            amb = cad.salvar_ambiente(loc, None, {'nome': f'Banheiro {nome}',
                                                  'setor_id': setor.id}, None)
            ponto = cad.salvar_ponto(loc, None, {'nome': 'Porta', 'ambiente_id': amb.id}, None)
            m = rotas.criar_modelo(loc.id, {'nome': f'Checklist {nome}'}, None)
            rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]),
                           {}, None)
            r = rotas.salvar_rota(loc, None, {
                'nome': nome, 'turno': turno, 'hora_inicio': inicio, 'hora_fim': fim,
                'tolerancia_min': '15', 'dias_semana': '1234567', 'presencas_por_turno': '0'})
            rotas.salvar_item(r, None, {'ponto_id': ponto.id, 'modelo_id': m.id,
                                        'horarios': horarios})
            if quem:
                rotas.salvar_escala(r, {'user_id': quem, 'dias_semana': '1234567',
                                        'data_inicio': '2026-01-01'})
            return r.id
        ids['manha'] = rota(d['a1'], 'Manhã', '1º Turno', '06:00', '14:00',
                            '07:00, 09:00, 11:00, 13:00', ids['ana'])
        ids['tarde'] = rota(d['a1'], 'Tarde', '2º Turno', '14:00', '22:00', '15:00, 17:00',
                            ids['bia'])
        ids['ronda'] = rota(d['a2'], 'Ronda', '1º Turno', '06:00', '14:00', '08:00, 10:00')
        ids['vigilia'] = rota(d['a2'], 'Vigília', 'Noturno', '22:00', '06:00', '23:00, 02:00')
        ids['loja'] = rota(d['b1'], 'Comercial', 'Comercial', '08:00', '16:00', '09:00, 12:00',
                           ids['bruno'])
        db.session.commit()
        rotas.gerar(DIA, client_ids=[d['a1'], d['a2'], d['b1']], agora_utc=_as(DIA, '00:00'))
        ontem = DIA - timedelta(days=1)
        rotas.gerar(ontem, client_ids=[d['a2']], agora_utc=_as(ontem, '00:00'))
        db.session.commit()
    return {**d, **ids}


def _tarefas(rota_id, dia=DIA):
    from facilities.rotas.models import TarefaDia
    return (TarefaDia.query.filter_by(rota_id=rota_id, data=dia)
            .order_by(TarefaDia.previsto_para).all())


def _executar(t, user_id, quando, no_prazo=True):
    """A execução gravada direto (o registro pelo aplicativo tem os testes
    dele): quem fez, quando, e a parada encerrada."""
    from app import db
    from facilities.rotas.models import CONCLUIDA_COM_ATRASO, CONCLUIDA_NO_PRAZO, Execucao
    ex = Execucao(tarefa_id=t.id, client_id=t.client_id, ponto_id=t.ponto_id,
                  versao_id=t.versao_id, user_id=user_id, lido_em=quando - timedelta(minutes=4),
                  iniciada_em=quando - timedelta(minutes=4), concluida_em=quando,
                  envio_id=uuid.uuid4().hex, respostas_json='{}')
    db.session.add(ex)
    t.status = CONCLUIDA_NO_PRAZO if no_prazo else CONCLUIDA_COM_ATRASO
    t.encerrada_em = quando
    db.session.flush()
    return ex


def _nao_conforme(ex, com_chamado=None):
    from app import db
    from facilities.rotas.models import NaoConformidade
    nc = NaoConformidade(execucao_id=ex.id, client_id=ex.client_id, item_codigo='limpo',
                         item_texto='Limpo?', resposta='nao',
                         chamado_id=com_chamado.id if com_chamado is not None else None)
    db.session.add(nc)
    db.session.flush()
    return nc


def _nao_realizada(t, quando, motivo='falta_material', texto=None, chamado=None):
    from facilities.rotas.models import NAO_REALIZADA
    t.status, t.motivo, t.motivo_texto, t.encerrada_em = NAO_REALIZADA, motivo, texto, quando
    t.chamado_id = chamado.id if chamado is not None else None


def _locais(d):
    from app import Client
    return Client.query.filter(Client.id.in_([d['a1'], d['a2'], d['b1']])).all()


def _manha_em_andamento(d):
    """São 10:00. A Ana fez a parada das 07:00 e a das 09:00 — esta com um
    item do checklist com problema e o chamado dele aberto. O Bruno deu a das
    09:00 da loja como não realizada (faltou material), sem chamado. Ninguém
    passou na ronda do Armazém 2."""
    from app import User, db
    from facilities.chamados import servico as chamados
    t07, t09, _t11, _t13 = _tarefas(d['manha'])
    _executar(t07, d['ana'], _as(DIA, '07:05'))
    ex = _executar(t09, d['ana'], _as(DIA, '09:10'))
    ch = chamados.abrir(db.session.get(User, d['gerente']), d['a1'], 'Porta · 1 item com problema')
    _nao_conforme(ex, ch)
    _nao_realizada(_tarefas(d['loja'])[0], _as(DIA, '09:20'))
    db.session.commit()
    return ch.id


def _turno(p, local_id, nome, de_ontem=False):
    [t] = [t for t in p['locais'][local_id]['turnos']
           if t['nome'] == nome and t['de_ontem'] is de_ontem]
    return t


def _conta(x):
    return {k: x[k] for k in ('total', 'feitas', 'pendentes', 'atrasadas', 'nao_feitas',
                              'desvios', 'pct')}


# ── A conta: paradas, auxiliar, desvio, percentual ────────────────────────

def test_painel_conta_as_paradas_por_local_turno_e_auxiliar(app_module, cena):
    from app import db
    from facilities.rotas import ao_vivo
    from facilities.rotas import servico as rotas
    d = cena
    with app_module.app.app_context():
        chamado = _manha_em_andamento(d)
        # 06:05: a vigília de ontem acabou; o agendador dá por perdidas as duas.
        rotas.fechar_perdidas(_as(DIA, '06:05'))
        db.session.commit()
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:00'))
    # Os turnos do dia, na ordem do relógio (o filtro da tela).
    assert p['turnos'] == ['1º Turno', 'Comercial', '2º Turno', 'Noturno'] and p['turno'] is None
    assert set(p['locais']) == {d['a1'], d['a2'], d['b1']}

    # Armazém 1: primeiro o turno em andamento, depois o que ainda não começou.
    assert [(t['nome'], t['estado']) for t in p['locais'][d['a1']]['turnos']] == [
        ('1º Turno', 'em_andamento'), ('2º Turno', 'nao_comecou')]
    t1 = _turno(p, d['a1'], '1º Turno')
    assert _conta(t1) == {'total': 4, 'feitas': 2, 'pendentes': 2, 'atrasadas': 0,
                          'nao_feitas': 0, 'desvios': 1, 'pct': 50}
    # 10:00 num turno das 06:00 às 14:00: metade do horário já passou.
    assert (t1['horario'], t1['tempo_pct'], t1['em_rota'], t1['rotas_concluidas']) == (
        'das 06:00 às 14:00', 50, 1, 0)
    [manha] = t1['rotas']
    assert (manha['nome'], manha['auxiliar'], manha['tambem'], manha['estado'],
            manha['estado_rotulo']) == ('Manhã', 'Ana Auxiliar', [], 'em_rota', 'Em rota')
    assert manha['ultima'] == {'onde': 'Banheiro Manhã · Porta', 'hora': '09:10'}
    assert manha['proxima'] == {'onde': 'Banheiro Manhã · Porta', 'hora': '11:00',
                                'atrasada': False}
    assert manha['terminou'] is None and manha['atrasadas_lista'] == []
    # O desvio em aberto: o item com problema, com o chamado dele.
    [desvio] = manha['desvios_lista']
    assert desvio == {'tipo': 'nao_conforme', 'onde': 'Banheiro Manhã · Porta', 'hora': '09:10',
                      'texto': 'Item do checklist com problema: Limpo?',
                      'chamado': {'id': chamado, 'numero': f'OS-{chamado:05d}',
                                  'situacao': 'Aberto'}}
    # A tarde ainda não é hora: nada feito, nada atrasado.
    t2 = _turno(p, d['a1'], '2º Turno')
    assert _conta(t2) == {'total': 2, 'feitas': 0, 'pendentes': 2, 'atrasadas': 0,
                          'nao_feitas': 0, 'desvios': 0, 'pct': 0}
    assert (t2['tempo_pct'], t2['rotas'][0]['auxiliar'], t2['rotas'][0]['estado']) == (
        0, 'Bia Auxiliar', 'aguardando')

    # Armazém 2: a ronda sem ninguém — a das 08:00 atrasou (passou das 08:15),
    # a das 10:00 ainda está no horário (dentro da tolerância).
    ronda = _turno(p, d['a2'], '1º Turno')
    assert _conta(ronda) == {'total': 2, 'feitas': 0, 'pendentes': 1, 'atrasadas': 1,
                             'nao_feitas': 0, 'desvios': 0, 'pct': 0}
    [r] = ronda['rotas']
    assert (r['auxiliar'], r['estado'], r['estado_rotulo'], r['ultima']) == (
        None, 'nao_comecou', 'Não começou', None)
    assert r['atrasadas_lista'] == [{'onde': 'Banheiro Ronda · Porta', 'hora': '08:00'}]
    assert r['proxima'] == {'onde': 'Banheiro Ronda · Porta', 'hora': '08:00', 'atrasada': True}
    # A vigília de hoje só começa às 22:00. A de ontem acabou às 06:00 e
    # CONTINUA no painel até o fim do dia, como encerrada (teste de estresse
    # 3): a madrugada dela é de hoje, e as paradas que ninguém fez contam no
    # total, nas não feitas e no percentual.
    assert [(t['nome'], t['estado'], t['de_ontem']) for t in p['locais'][d['a2']]['turnos']] == [
        ('1º Turno', 'em_andamento', False), ('Noturno', 'nao_comecou', False),
        ('Noturno', 'encerrado', True)]
    vigilia = _turno(p, d['a2'], 'Noturno', de_ontem=True)
    assert _conta(vigilia) == {'total': 2, 'feitas': 0, 'pendentes': 0, 'atrasadas': 0,
                               'nao_feitas': 2, 'desvios': 0, 'pct': 0}
    assert (vigilia['tempo_pct'], vigilia['rotas'][0]['estado']) == (100, 'encerrada')
    assert _conta(p['locais'][d['a2']]) == {'total': 6, 'feitas': 0, 'pendentes': 3,
                                            'atrasadas': 1, 'nao_feitas': 2, 'desvios': 0,
                                            'pct': 0}

    # Loja 1 (o outro cliente): a parada dada como não realizada é desvio em
    # aberto e conta como não feita; quem a registrou está em rota.
    loja = _turno(p, d['b1'], 'Comercial')
    assert _conta(loja) == {'total': 2, 'feitas': 0, 'pendentes': 1, 'atrasadas': 0,
                            'nao_feitas': 1, 'desvios': 1, 'pct': 0}
    assert loja['tempo_pct'] == 25                       # 10:00 num turno das 08:00 às 16:00
    [r] = loja['rotas']
    assert (r['auxiliar'], r['estado'], r['ultima']) == ('Bruno Auxiliar', 'em_rota', None)
    assert r['desvios_lista'] == [{
        'tipo': 'nao_realizada', 'onde': 'Banheiro Comercial · Porta', 'hora': '09:20',
        'texto': 'Parada não realizada: Falta de material', 'chamado': None}]

    # O resumo é a soma — cada parada uma vez.
    assert p['resumo'] == {'total': 14, 'feitas': 2, 'pendentes': 8, 'atrasadas': 1,
                           'nao_feitas': 3, 'desvios': 2, 'pct': 14, 'em_rota': 2, 'rotas': 6,
                           'rotas_concluidas': 1}
    for chave in ('total', 'feitas', 'pendentes', 'atrasadas', 'nao_feitas', 'desvios'):
        assert p['resumo'][chave] == sum(x[chave] for x in p['locais'].values())
        for loc in p['locais'].values():
            assert loc[chave] == sum(t[chave] for t in loc['turnos'])
            for t in loc['turnos']:
                assert t[chave] == sum(r[chave] for r in t['rotas'])
    for loc in p['locais'].values():
        for t in loc['turnos']:
            assert t['total'] == t['feitas'] + t['pendentes'] + t['atrasadas'] + t['nao_feitas']


def test_painel_filtra_pelo_turno(app_module, cena):
    from facilities.rotas import ao_vivo
    d = cena
    with app_module.app.app_context():
        _manha_em_andamento(d)
        agora = _as(DIA, '10:00')
        # O nome do turno, sem diferenciar maiúsculas nem espaços nas pontas.
        p = ao_vivo.painel(_locais(d), agora=agora, turno='  2º turno ')
        todos = ao_vivo.painel(_locais(d), agora=agora, turno='Madrugada')
        primeiro = ao_vivo.painel(_locais(d), agora=agora, turno='1º Turno')
    assert p['turno'] == '2º Turno'
    # Só o turno pedido, só nos locais que o têm; o filtro segue oferecendo todos.
    assert set(p['locais']) == {d['a1']}
    assert [t['nome'] for t in p['locais'][d['a1']]['turnos']] == ['2º Turno']
    assert p['turnos'] == ['1º Turno', 'Comercial', '2º Turno', 'Noturno']
    assert p['resumo'] == {'total': 2, 'feitas': 0, 'pendentes': 2, 'atrasadas': 0,
                           'nao_feitas': 0, 'desvios': 0, 'pct': 0, 'em_rota': 0, 'rotas': 1,
                           'rotas_concluidas': 0}
    # O 1º Turno existe em dois locais do mesmo cliente: cada um com a conta dele.
    assert set(primeiro['locais']) == {d['a1'], d['a2']}
    assert (primeiro['resumo']['total'], primeiro['resumo']['feitas'],
            primeiro['resumo']['atrasadas'], primeiro['resumo']['em_rota']) == (6, 2, 1, 1)
    # Turno que não existe hoje: o filtro é ignorado (a tela mostra tudo — as
    # 12 paradas dos turnos de hoje e as 2 da vigília que começou ontem).
    assert todos['turno'] is None and todos['resumo']['total'] == 14


def test_desvio_sai_da_conta_quando_o_chamado_e_resolvido(app_module, cena):
    from app import User, db
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import Chamado
    from facilities.rotas import ao_vivo
    d = cena
    with app_module.app.app_context():
        ch_id = _manha_em_andamento(d)
        agora = _as(DIA, '10:00')
        # A parada não realizada da loja ganha um chamado: segue em aberto.
        ch2 = chamados.abrir(db.session.get(User, d['gerente']), d['b1'], 'Porta: falta de material')
        _tarefas(d['loja'])[0].chamado_id = ch2.id
        # Mais um item com problema na parada das 07:00, este SEM chamado.
        _nao_conforme(_tarefas(d['manha'])[0].execucoes[0])
        db.session.commit()
        antes = ao_vivo.painel(_locais(d), agora=agora)
        # Em atendimento ou aguardando peça, o desvio continua em aberto.
        db.session.get(Chamado, ch_id).status = 'aguardando'
        db.session.commit()
        aguardando = ao_vivo.painel(_locais(d), agora=agora)
        # Resolvido (ainda que esperando a confirmação), fechado ou cancelado: sai.
        db.session.get(Chamado, ch_id).status = 'resolvido'
        db.session.get(Chamado, ch2.id).status = 'fechado'
        db.session.commit()
        depois = ao_vivo.painel(_locais(d), agora=agora)
    manha = _turno(antes, d['a1'], '1º Turno')['rotas'][0]
    assert [(x['hora'], x['chamado'] and x['chamado']['situacao']) for x in manha['desvios_lista']] \
        == [('07:05', None), ('09:10', 'Aberto')]
    loja = _turno(antes, d['b1'], 'Comercial')['rotas'][0]
    assert loja['desvios_lista'][0]['chamado'] == {
        'id': ch2.id, 'numero': f'OS-{ch2.id:05d}', 'situacao': 'Aberto'}
    assert antes['resumo']['desvios'] == 3
    manha = _turno(aguardando, d['a1'], '1º Turno')['rotas'][0]
    assert [x['chamado'] and x['chamado']['situacao'] for x in manha['desvios_lista']] == [
        None, 'Aguardando']
    assert aguardando['resumo']['desvios'] == 3
    # Fica o item sem chamado; a parada continua contada como não feita.
    assert depois['resumo']['desvios'] == 1
    assert _turno(depois, d['a1'], '1º Turno')['desvios'] == 1
    loja = _turno(depois, d['b1'], 'Comercial')
    assert (loja['desvios'], loja['nao_feitas'], loja['rotas'][0]['desvios_lista']) == (0, 1, [])


def test_o_que_ja_terminou_e_o_turno_encerrado(app_module, cena):
    """A rota com todas as paradas feitas "terminou" (com a hora); a que o
    turno encerrou devendo parada fica "encerrada com parada não feita"."""
    from app import db
    from facilities.rotas import ao_vivo
    from facilities.rotas import servico as rotas
    d = cena
    with app_module.app.app_context():
        _manha_em_andamento(d)
        # A Bia (que não é a escalada: a ronda não tem ninguém) faz as duas da ronda.
        t08, t10 = _tarefas(d['ronda'])
        _executar(t08, d['bia'], _as(DIA, '09:40'), no_prazo=False)
        _executar(t10, d['bia'], _as(DIA, '10:05'))
        db.session.commit()
        as_1030 = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:30'))
        # 14:30: o 1º Turno acabou; o agendador dá por perdidas as que ficaram.
        rotas.fechar_perdidas(_as(DIA, '14:30'))
        db.session.commit()
        as_1430 = ao_vivo.painel(_locais(d), agora=_as(DIA, '14:30'))
    ronda = _turno(as_1030, d['a2'], '1º Turno')
    assert _conta(ronda) == {'total': 2, 'feitas': 2, 'pendentes': 0, 'atrasadas': 0,
                             'nao_feitas': 0, 'desvios': 0, 'pct': 100}
    [r] = ronda['rotas']
    # Ninguém escalado, mas a Bia fez: aparece em "também fez parada".
    assert (r['auxiliar'], r['tambem'], r['estado'], r['estado_rotulo'], r['terminou'],
            r['proxima']) == (None, ['Bia Auxiliar'], 'concluida', 'Terminou', '10:05', None)
    assert (ronda['rotas_concluidas'], ronda['em_rota'], ronda['estado']) == (1, 0, 'em_andamento')
    # (As 5 rotas de hoje e a vigília que começou ontem e virou a noite.)
    assert (as_1030['resumo']['rotas_concluidas'], as_1030['resumo']['rotas']) == (1, 6)

    # 14:30 — Armazém 1: a tarde em andamento vem antes; a manhã, encerrada.
    assert [(t['nome'], t['estado']) for t in as_1430['locais'][d['a1']]['turnos']] == [
        ('2º Turno', 'em_andamento'), ('1º Turno', 'encerrado')]
    manha = _turno(as_1430, d['a1'], '1º Turno')
    assert _conta(manha) == {'total': 4, 'feitas': 2, 'pendentes': 0, 'atrasadas': 0,
                             'nao_feitas': 2, 'desvios': 1, 'pct': 50}
    assert (manha['tempo_pct'], manha['rotas_concluidas'], manha['em_rota']) == (100, 1, 0)
    [r] = manha['rotas']
    assert (r['estado'], r['estado_rotulo'], r['proxima']) == (
        'encerrada', 'Encerrada com parada não feita', None)
    assert r['terminou'] is not None
    # A ronda terminada continua terminada depois do turno.
    assert _turno(as_1430, d['a2'], '1º Turno')['rotas'][0]['estado'] == 'concluida'
    # Terminadas: a manhã (devendo parada), a ronda e a vigília de ontem.
    assert as_1430['resumo']['rotas_concluidas'] == 3
    assert as_1430['resumo']['em_rota'] == 1            # o Bruno, na loja (turno até as 16:00)


def test_turno_que_virou_a_noite_continua_no_painel(app_module, cena):
    """02:30: a vigília que começou ontem às 22:00 está acontecendo agora —
    aparece, marcada, antes dos turnos de hoje que ainda não começaram. Às
    10:00 ela já acabou e FICA no painel, encerrada, até o fim do dia (teste
    de estresse 3: saía no minuto em que acabava, e as paradas da madrugada
    sumiam da conta de hoje). No dia seguinte, sai."""
    from app import db
    from facilities.rotas import ao_vivo
    from facilities.rotas import servico as rotas
    d = cena
    with app_module.app.app_context():
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, '02:30'))
        # Sem o agendador ter passado, as duas seguem em aberto: atrasadas.
        as_10_sem_agendador = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:00'))
        rotas.fechar_perdidas(_as(DIA, '06:05'))
        db.session.commit()
        as_10 = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:00'))
        amanha = DIA + timedelta(days=1)
        virou = ao_vivo.painel(_locais(d), agora=_as(amanha, '00:30'))
    for painel, chave in ((as_10_sem_agendador, 'atrasadas'), (as_10, 'nao_feitas')):
        v = _turno(painel, d['a2'], 'Noturno', de_ontem=True)
        assert (v['estado'], v['estado_rotulo'], v['total'], v[chave], v['pct']) == (
            'encerrado', 'Encerrado', 2, 2, 0)
        # Depois dos turnos de hoje (em andamento e por começar).
        assert [t['de_ontem'] for t in painel['locais'][d['a2']]['turnos']] == [False, False, True]
        assert painel['locais'][d['a2']]['total'] == 2 + 2 + 2
    # 00:30 do dia seguinte: a vigília de anteontem saiu; a que começou na
    # véspera (a de DIA) é o turno em curso. A ronda de DIA acabou em DIA: fora.
    assert [(t['nome'], t['estado'], t['de_ontem'], t['total'])
            for t in virou['locais'][d['a2']]['turnos']] == [('Noturno', 'em_andamento', True, 2)]
    assert [(t['nome'], t['estado'], t['de_ontem']) for t in p['locais'][d['a2']]['turnos']] == [
        ('Noturno', 'em_andamento', True), ('1º Turno', 'nao_comecou', False),
        ('Noturno', 'nao_comecou', False)]
    vigilia = _turno(p, d['a2'], 'Noturno', de_ontem=True)
    # A das 23:00 e a das 02:00 passaram da tolerância e ninguém fez.
    assert _conta(vigilia) == {'total': 2, 'feitas': 0, 'pendentes': 0, 'atrasadas': 2,
                               'nao_feitas': 0, 'desvios': 0, 'pct': 0}
    assert (vigilia['horario'], vigilia['tempo_pct']) == ('das 22:00 às 06:00', 56)
    assert [a['hora'] for a in vigilia['rotas'][0]['atrasadas_lista']] == ['23:00', '02:00']
    # As rotas de ontem que acabaram ontem (a ronda da véspera) não entram:
    # são as duas da vigília de ontem, as duas da ronda e as duas da vigília de hoje.
    assert [r['nome'] for t in p['locais'][d['a2']]['turnos'] for r in t['rotas']] == [
        'Vigília', 'Ronda', 'Vigília']
    assert p['locais'][d['a2']]['total'] == 2 + 2 + 2


def test_estado_da_rota_que_ninguem_comecou(app_module, cena):
    """Antes da hora da primeira parada, "ainda não é hora"; chegada a hora
    (mesmo dentro da tolerância) sem ninguém passar, "não começou"; passada a
    tolerância, a parada entra nas atrasadas."""
    from facilities.rotas import ao_vivo
    d = cena

    def ronda(hora):
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, hora))
        [r] = _turno(p, d['a2'], '1º Turno')['rotas']
        return r['estado'], r['estado_rotulo'], r['pendentes'], r['atrasadas']
    with app_module.app.app_context():
        # A ronda: paradas às 08:00 e às 10:00, com 15 min de tolerância.
        assert ronda('07:59') == ('aguardando', 'Ainda não é hora', 2, 0)
        assert ronda('08:00') == ('nao_comecou', 'Não começou', 2, 0)
        assert ronda('08:15') == ('nao_comecou', 'Não começou', 2, 0)
        assert ronda('08:16') == ('nao_comecou', 'Não começou', 1, 1)
        # Feita a primeira, está em rota — mesmo com a segunda ainda por vir.
        _executar(_tarefas(d['ronda'])[0], d['bia'], _as(DIA, '08:20'), no_prazo=False)
        assert ronda('08:30') == ('em_rota', 'Em rota', 1, 0)


def test_muitas_atrasadas_a_rota_cita_as_primeiras(app_module, cena):
    from facilities.rotas import ao_vivo
    d = cena
    with app_module.app.app_context():
        # 13:50: as quatro da manhã venceram e a Ana não passou em nenhuma.
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, '13:50'))
        [r] = _turno(p, d['a1'], '1º Turno')['rotas']
        assert (r['atrasadas'], r['estado'], r['atrasadas_mais']) == (4, 'nao_comecou', 0)
        assert [a['hora'] for a in r['atrasadas_lista']] == ['07:00', '09:00', '11:00', '13:00']
        antes = ao_vivo.ATRASADAS_NA_LISTA
        ao_vivo.ATRASADAS_NA_LISTA = 3
        try:
            p = ao_vivo.painel(_locais(d), agora=_as(DIA, '13:50'))
        finally:
            ao_vivo.ATRASADAS_NA_LISTA = antes
    [r] = _turno(p, d['a1'], '1º Turno')['rotas']
    assert ([a['hora'] for a in r['atrasadas_lista']], r['atrasadas_mais']) == (
        ['07:00', '09:00', '11:00'], 1)


def test_area_excluida_sai_das_contas_na_hora_e_o_que_ja_foi_feito_fica(app_module, cena):
    """N1 (27/12/2026): a área (o ponto com QR) que a gestão excluiu não é
    atividade da rota e não conta — nem no painel ao vivo, nem nas atrasadas,
    nem no dia da operação —, já ANTES de a rotina tirar a tarefa da agenda.
    O que já tinha registro é história e fica."""
    from app import db
    from facilities.rotas import ao_vivo, dia_operacional
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import Rota
    d = cena
    with app_module.app.app_context():
        rotas.fechar_perdidas(_as(DIA, '06:05'))      # a vigília de ontem acabou
        db.session.commit()
        agora = _as(DIA, '10:00')
        # Antes: a ronda do Armazém 2 tem duas paradas, a das 08:00 atrasada.
        antes = _turno(ao_vivo.painel(_locais(d), agora=agora), d['a2'], '1º Turno')
        assert (antes['total'], antes['atrasadas'], antes['pendentes']) == (2, 1, 1)
        assert dia_operacional.paradas_atrasadas([d['a2']], agora) == {d['a2']: 1}
        ronda = db.session.get(Rota, d['ronda'])
        assert len(rotas.itens_ativos(ronda)) == 1

        # A gestão exclui a área da ronda. A rotina ainda não passou.
        t08, t10 = _tarefas(d['ronda'])
        t08.ponto.is_active = False
        db.session.commit()
        p = ao_vivo.painel(_locais(d), agora=agora)
        assert '1º Turno' not in [t['nome'] for t in p['locais'][d['a2']]['turnos']]
        assert dia_operacional.paradas_atrasadas([d['a2']], agora) == {}
        assert [t.rota_id for t in rotas.tarefas_do_dia([d['a2']], DIA)] == [d['vigilia']] * 2
        assert rotas.itens_ativos(ronda) == [] and len(ronda.itens) == 1
        # ...nem gera tarefa nova, nem é chamada de "hoje" na linha da rota.
        assert rotas._previstas(ronda, DIA + timedelta(days=1)) == []
        [linha] = rotas.hoje_dos_itens(ronda, agora).values()
        assert linha == {'roda_hoje': False, 'horas': [], 'motivo': 'a área foi desativada',
                         'proxima': None, 'texto': 'não roda hoje (a área foi desativada)'}

    # Na tela: a rota sem a área não conta atividade, e a linha diz por quê.
    [da_ronda] = [r for r in ler(d['c'], f"/api/v1/rotas/locais/{d['a2']}")['rotas']
                  if r['id'] == d['ronda']]
    assert da_ronda['atividades'] == 0
    [it] = ler(d['c'], f"/api/v1/rotas/{d['ronda']}")['itens']
    assert (it['area_ativa'], it['roda_hoje'], it['hoje'], it['hoje_texto']) == (
        False, False, [], 'não roda hoje (a área foi desativada)')

    with app_module.app.app_context():
        # O que já tinha registro fica: a das 08:00, feita antes de a área
        # sair, segue na conta; a das 10:00 (só agenda) não.
        t08, t10 = _tarefas(d['ronda'])
        _executar(t08, d['bia'], _as(DIA, '08:20'), no_prazo=False)
        db.session.commit()
        t1 = _turno(ao_vivo.painel(_locais(d), agora=agora), d['a2'], '1º Turno')
        assert _conta(t1) == {'total': 1, 'feitas': 1, 'pendentes': 0, 'atrasadas': 0,
                              'nao_feitas': 0, 'desvios': 0, 'pct': 100}
        # A rotina tira da agenda só o que era agenda: a parada feita fica.
        assert rotas.tirar_da_agenda_as_de_area_excluida([d['a2']]) == 1
        db.session.commit()
        assert [t.id for t in _tarefas(d['ronda'])] == [t08.id]


def test_sem_local_ou_sem_rota_o_painel_vem_vazio(app_module, cena):
    from app import Client
    from facilities.rotas import ao_vivo
    d = cena
    vazio = {'total': 0, 'feitas': 0, 'pendentes': 0, 'atrasadas': 0, 'nao_feitas': 0,
             'desvios': 0, 'pct': None, 'em_rota': 0, 'rotas': 0, 'rotas_concluidas': 0}
    with app_module.app.app_context():
        nada = ao_vivo.painel([], agora=_as(DIA, '10:00'))
        # Um dia sem tarefa gerada (um mês depois): nenhum local, nada dividido por zero.
        outro_dia = ao_vivo.painel(Client.query.filter_by(id=d['a1']).all(),
                                   agora=_as(DIA + timedelta(days=30), '10:00'))
    assert (nada['resumo'], nada['locais'], nada['turnos']) == (vazio, {}, [])
    assert (outro_dia['resumo'], outro_dia['locais'], outro_dia['turnos']) == (vazio, {}, [])


# ── A tela: filtros por cliente e local, a carteira e a porta ─────────────

def _ids_dos_locais(j):
    """Todos os locais que a resposta cita: com rota hoje e sem rota hoje."""
    return {x['id'] for g in j['grupos'] for x in g['locais'] + g['sem_rota']}


def test_filtro_por_cliente_e_local_nao_mistura_contratos(app_module, cena):
    d = cena
    c = d['c']                                           # o gerente dos dois clientes
    alfa, beta = d['alfa'], d['beta']
    tudo = ler(c, API)
    assert {alfa, beta} <= {x['id'] for x in tudo['clientes']}
    assert (tudo['cliente'], tudo['local'], tudo['turno']) == (None, None, '')
    assert {d['a1'], d['a2'], d['b1']} <= _ids_dos_locais(tudo)
    assert tudo['atualiza_a_cada_s'] == 60 and tudo['data_br'] and tudo['agora']
    # Cada local aparece debaixo do cliente dele, uma vez só.
    onde = {x['id']: g['cliente']['id'] for g in tudo['grupos'] for x in g['locais'] + g['sem_rota']}
    assert (onde[d['a1']], onde[d['a2']], onde[d['b1']]) == (alfa, alfa, beta)
    assert sum(len(g['locais']) + len(g['sem_rota']) for g in tudo['grupos']) == len(onde)

    # Só o cliente Alfa: os dois armazéns dele, e nada do Beta.
    so_alfa = ler(c, f'{API}?cliente={alfa}')
    assert (so_alfa['cliente'], so_alfa['local']) == (alfa, None)
    assert [g['cliente']['id'] for g in so_alfa['grupos']] == [alfa]
    assert _ids_dos_locais(so_alfa) == {d['a1'], d['a2']}
    assert {x['id'] for x in so_alfa['locais']} == {d['a1'], d['a2']}     # as opções do filtro
    # Só um local: o cliente é o dele.
    so_b1 = ler(c, f"{API}?local={d['b1']}")
    assert (so_b1['cliente'], so_b1['local']) == (beta, d['b1'])
    assert [g['cliente']['id'] for g in so_b1['grupos']] == [beta]
    assert _ids_dos_locais(so_b1) == {d['b1']}
    so_a2 = ler(c, f"{API}?cliente={alfa}&local={d['a2']}")
    assert (so_a2['cliente'], so_a2['local'], _ids_dos_locais(so_a2)) == (alfa, d['a2'], {d['a2']})
    # Cliente Alfa com um local do Beta: o local é ignorado — o Beta não entra.
    misto = ler(c, f"{API}?cliente={alfa}&local={d['b1']}")
    assert (misto['cliente'], misto['local']) == (alfa, None)
    assert _ids_dos_locais(misto) == {d['a1'], d['a2']}
    assert f"Beta Loja 1 {d['sufixo']}" not in str(misto)
    # Filtro que não existe ou não é número: é como não filtrar (nunca erro).
    for busca in ('cliente=999999999&local=999999999', 'cliente=abc&local=x%00y&turno=%00',
                  'cliente=99999999999999999999&local=-1', 'turno=' + 'T' * 500):
        j = ler(c, f'{API}?{busca}')
        assert (j['cliente'], j['local'], j['turno']) == (None, None, '')
    # O resumo é o dos locais mostrados.
    for j in (tudo, so_alfa, so_b1, misto):
        assert j['resumo']['total'] == sum(x['total'] for g in j['grupos'] for x in g['locais'])
    # A atualização sozinha (só lê) responde igual.
    de_novo = ler(c, f'{API}?cliente={alfa}&atualizando=1')
    assert _ids_dos_locais(de_novo) == {d['a1'], d['a2']}


def test_a_tela_traz_as_rotas_de_hoje_com_os_links(app_module, cena):
    """Pela API, com o relógio de verdade: as tarefas de hoje nascem ao abrir
    (a rede de segurança) e cada local traz o link do dia dele."""
    d = cena
    j = ler(d['c'], f"{API}?local={d['a1']}")
    [g] = j['grupos']
    assert g['cliente'] == {'id': d['alfa'], 'nome': f"Alfa {d['sufixo']}"}
    assert (g['sem_rota'], [x['id'] for x in g['locais']]) == ([], [d['a1']])
    [loc] = g['locais']
    assert loc['nome'] == f"Alfa Armazém 1 {d['sufixo']}"
    assert loc['url_dia'] == f"/novo/rotas/locais/{d['a1']}/dia"
    # As duas rotas do local, cada uma no turno dela, com o auxiliar escalado.
    rotas = {r['nome']: (t['nome'], r['auxiliar']) for t in loc['turnos'] for r in t['rotas']}
    assert rotas == {'Manhã': ('1º Turno', 'Ana Auxiliar'), 'Tarde': ('2º Turno', 'Bia Auxiliar')}
    assert j['turnos'] == ['1º Turno', '2º Turno']
    assert j['resumo']['total'] == loc['total'] >= 2
    so_tarde = ler(d['c'], f"{API}?local={d['a1']}&turno=2º Turno")
    assert so_tarde['turno'] == '2º Turno'
    assert [t['nome'] for t in so_tarde['grupos'][0]['locais'][0]['turnos']] == ['2º Turno']
    # O local sem rota no turno pedido fica citado, não some.
    so_noturno = ler(d['c'], f"{API}?cliente={d['alfa']}&turno=Noturno")
    [g] = so_noturno['grupos']
    assert [x['id'] for x in g['locais']] == [d['a2']]
    assert [x['id'] for x in g['sem_rota']] == [d['a1']]


def test_desvio_na_tela_leva_ao_chamado(app_module, cena):
    """O desvio em aberto de hoje vem com o link do chamado dele."""
    from app import User, db
    from facilities import tempo
    from facilities.chamados import servico as chamados
    from facilities.rotas import servico as rotas
    d = cena
    hoje = tempo.hoje()
    with app_module.app.app_context():
        rotas.gerar(hoje, client_ids=[d['b1']])
        db.session.commit()
        t = _tarefas(d['loja'], hoje)[0]
        ch = chamados.abrir(db.session.get(User, d['gerente']), d['b1'], 'Porta: falta de material')
        _nao_realizada(t, t.previsto_para, motivo='outro', texto='porta emperrada', chamado=ch)
        db.session.commit()
        numero, ch_id = ch.numero, ch.id
    j = ler(d['c'], f"{API}?local={d['b1']}&atualizando=1")
    [r] = j['grupos'][0]['locais'][0]['turnos'][0]['rotas']
    [desvio] = r['desvios_lista']
    assert desvio['texto'] == 'Parada não realizada: Outro motivo — porta emperrada'
    assert desvio['chamado'] == {'numero': numero, 'situacao': 'Aberto',
                                 'url': f'/novo/chamados/{ch_id}'}
    assert (j['resumo']['desvios'], j['resumo']['nao_feitas']) == (1, 1)


def test_a_carteira_vale_para_o_painel(app_module, cena):
    """O supervisor do Alfa (só o Armazém 1) não vê o Beta nem pedindo pelo
    endereço; o do Beta, só a loja dele."""
    d, s = cena, cena['sufixo']
    sup_a = fabrica.entrar(app_module, 'sup.alfa@trino.com')
    j = ler(sup_a, API)
    assert _ids_dos_locais(j) == {d['a1']}
    assert [x['id'] for x in j['clientes']] == [d['alfa']]
    for busca in (f"local={d['b1']}", f"cliente={d['beta']}", f"cliente={d['beta']}&local={d['b1']}",
                  f"local={d['a2']}"):
        j = ler(sup_a, f'{API}?{busca}')
        assert (j['cliente'], j['local']) == (None, None), busca
        assert _ids_dos_locais(j) == {d['a1']}, busca
        assert f'Beta Loja 1 {s}' not in str(j) and f'Alfa Armazém 2 {s}' not in str(j)
    sup_b = fabrica.entrar(app_module, 'sup.beta@trino.com')
    j = ler(sup_b, f"{API}?cliente={d['alfa']}")
    assert (j['cliente'], _ids_dos_locais(j)) == (None, {d['b1']})
    assert [x['id'] for x in j['clientes']] == [d['beta']]


@pytest.mark.parametrize('papel, abre', [
    ('master', True), ('gerente', True), ('pleno', True), ('supervisor', True),
    ('visualizador', True), ('encarregado', False), ('asg', False), ('tecnico', False)])
def test_a_porta_do_painel(app_module, cena, papel, abre):
    """Abre quem já acompanha as rotas (a mesma porta do dia do local); quem
    executa a rota usa o aplicativo."""
    d = cena
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'vivo.{papel}@trino.com', papel, locais=[d['a1']])
    c = fabrica.entrar(app_module, f'vivo.{papel}@trino.com')
    esperado = 200 if abre else 403
    assert c.get(API).status_code == esperado
    assert c.get('/novo/rotas/ao-vivo').status_code == esperado
    # A mesma régua da tela do dia do local.
    assert c.get(f"/api/v1/rotas/locais/{d['a1']}/dia").status_code == esperado


def test_o_endereco_curto_leva_a_tela_e_o_menu_acende(app_module, cena):
    """``/rotas/ao-vivo`` (sem o ``/novo``) leva à tela, com os filtros; e a
    casca sabe que a tela é do item "Rotina das operações" do menu."""
    import re
    from facilities.telas import estreia
    d = cena
    r = d['c'].get(f"/rotas/ao-vivo?cliente={d['alfa']}&local={d['a1']}")
    assert r.status_code == 302
    assert r.headers['Location'] == f"/novo/rotas/ao-vivo?cliente={d['alfa']}&local={d['a1']}"
    with app_module.app.test_request_context('/'):
        assert estreia.url_nova('rotas.ao_vivo') == '/novo/rotas/ao-vivo'
        telas = [tela for expressao, tela in estreia.mapa_das_telas()
                 if re.match(expressao, '/rotas/ao-vivo')]
    assert telas == ['rotas.ao_vivo']
    # O item "Rotina das operações" acende em toda tela ``rotas.*`` (menos as da biblioteca).
    menu = ler(d['c'], '/api/v1/eu')['menu']
    [item] = [i for g in menu for i in g['itens'] if i['endpoint'] == 'rotas.inicio']
    assert any('rotas.ao_vivo'.startswith(p) for p in item['acende_em'] if p[0] not in '=-')


def test_o_painel_pede_login(app_module):
    c = app_module.app.test_client()
    assert c.get(API).status_code in (401, 302)
    assert c.get('/novo/rotas/ao-vivo').status_code in (401, 302)
