"""As correções do teste de estresse 3 (27/12/2026) — um bloco por item.

1. Rotas ao vivo: as paradas que já passaram no dia operacional (a madrugada
   do turno que começou ontem) contam no total, nas atrasadas e no percentual.
2. Turno noturno: a madrugada é do dia seguinte ao começo do turno — a chegada
   lida antes da meia-noite vale depois dela, a rota mudada de madrugada refaz
   o turno em curso, e os horários saem na ordem do turno.
3. Incluir pontos na rota: cada ponto entra com o checklist DELE (inferido
   pelo ambiente), e o checklist escolhido à mão que não combina alerta.
4. Convite: o encarregado do local, com o convite ainda pendente, já vem como
   "Responde a" do auxiliar — como o encarregado que já aceitou.
5. Relatório do mês em andamento: "Previstas no mês" (o mês inteiro) separado
   de "Já na agenda" (o que o sistema já gerou).
6. Atraso: uma conta só (``facilities.atrasos``) para o Painel, o Rotas ao
   vivo, a Equipe de hoje e o portal do cliente.
7. SLA dos avisos pelo QR: a conta fecha — o aviso antigo encerrado como
   legado tem a parcela dele e nunca conta como estourado.
8. Pessoas e convites: cada pessoa uma vez (a convidada contava como pessoa
   da equipe E como convite aberto).
9. Mensagem de inclusão com a contagem do que entrou; tempo estimado intacto.
   (A busca em Pessoas é da tela: ``Administracao.test.tsx``.)
"""
import io
from datetime import date, datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.fabrica import enviar, ler
from tests.test_novo_contrato import _convidar, _token
from tests.test_portal_cliente import liberado  # noqa: F401  (fixture)
from tests.test_rotas_ao_vivo import (  # noqa: F401  (fixtures e auxiliares)
    DIA, _executar, _locais, _tarefas, _turno, cena)
from tests.test_teste_estresse import (  # noqa: F401  (fixtures e auxiliares)
    MARCO, _as, _avisar_pelo_qr, _gerar, _mes_pela_metade, _ponto_de_qr, base, dois_clientes,
    qr_do_sla, rotina_do_mes)

CADASTROS = '/api/v1/cadastros'


def _recados(j):
    """Os recados da resposta, sem os da agenda de hoje (que dependem da hora
    em que o teste roda): ``[(tipo, texto)]``."""
    return [(r['tipo'], r['texto']) for r in j['recados']
            if not r['texto'].startswith(('Agenda de hoje e amanhã refeita',
                                          'Hoje não há tarefa desta rota'))]
CENTROS = '/api/v1/cadastros/centros'
ROTAS = '/api/v1/rotas'
PADRAO = ' — padrão Trino'


# ── 1. O dia operacional: a madrugada do turno de ontem conta em hoje ─────

def test_paradas_passadas_do_dia_operacional_contam_no_total_e_no_percentual(app_module, cena):
    """O defeito: às 06:00 o turno noturno que começou ontem saía do painel,
    e com ele as paradas da madrugada — que aconteceram HOJE. O total, as
    atrasadas/não feitas e o percentual do dia ficavam só com o que ainda ia
    acontecer. Agora o turno fica até o fim do dia e as paradas dele contam."""
    from app import db
    from facilities.rotas import ao_vivo, dia_operacional
    from facilities.rotas import servico as rotas
    d = cena
    ontem = DIA - timedelta(days=1)
    with app_module.app.app_context():
        # A vigília de ontem: a das 23:00 feita; a das 02:00 (de hoje), não.
        t23, t02 = _tarefas(d['vigilia'], ontem)
        assert (t23.data, t02.data) == (ontem, ontem)        # o dia em que o turno começa
        assert tempo.local(t02.previsto_para).date() == DIA  # e a parada acontece hoje
        _executar(t23, d['bia'], _as(ontem, '23:05'))
        db.session.commit()
        as_05 = ao_vivo.painel(_locais(d), agora=_as(DIA, '05:00'))
        as_10 = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:00'))
        # A régua é uma: as atrasadas do painel são as de ``dia_operacional``.
        for hora, painel in (('05:00', as_05), ('10:00', as_10)):
            atrasadas = dia_operacional.paradas_atrasadas(
                [d['a1'], d['a2'], d['b1']], _as(DIA, hora))
            assert {cid: x['atrasadas'] for cid, x in painel['locais'].items()
                    if x['atrasadas']} == atrasadas
        rotas.fechar_perdidas(_as(DIA, '10:01'))             # o agendador passa
        db.session.commit()
        fechado = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:02'))
    # 05:00, turno em curso: 2 paradas, 1 feita, a das 02:00 atrasada → 50%.
    v = _turno(as_05, d['a2'], 'Noturno', de_ontem=True)
    assert (v['estado'], v['total'], v['feitas'], v['atrasadas'], v['pct']) == (
        'em_andamento', 2, 1, 1, 50)
    # 10:00, o turno acabou às 06:00 e CONTINUA no painel de hoje, com as
    # paradas passadas: no total, nas atrasadas e no percentual do local.
    v = _turno(as_10, d['a2'], 'Noturno', de_ontem=True)
    assert (v['estado'], v['total'], v['feitas'], v['atrasadas'], v['pct']) == (
        'encerrado', 2, 1, 1, 50)
    a2 = as_10['locais'][d['a2']]
    # Vigília de ontem (2) + ronda (2) + vigília de hoje (2); a das 08:00 da
    # ronda também já passou. Feitas: 1 de 6.
    assert (a2['total'], a2['feitas'], a2['atrasadas'], a2['pct']) == (6, 1, 2, 17)
    assert as_10['resumo']['total'] == 6 + 6 + 2             # nada some do total do dia
    # Depois do agendador, a que ficou em aberto vira "não feita" — e segue na conta.
    v = _turno(fechado, d['a2'], 'Noturno', de_ontem=True)
    assert (v['total'], v['feitas'], v['atrasadas'], v['nao_feitas'], v['pct']) == (2, 1, 0, 1, 50)


def test_filtro_do_dia_operacional(app_module, cena):
    """A régua em si: hoje + o turno de ontem que atravessou a meia-noite
    (o dia inteiro); ``so_em_curso`` só enquanto ele corre."""
    from facilities.rotas import dia_operacional
    from facilities.rotas.models import TarefaDia
    d = cena

    def rotas_no_filtro(hora, **kw):
        q = TarefaDia.query.filter(TarefaDia.client_id == d['a2'],
                                   dia_operacional.filtro(_as(DIA, hora), **kw))
        return sorted({(t.rota.nome, t.data == DIA) for t in q})
    with app_module.app.app_context():
        # (rota, é de hoje?) — a ronda de ontem acabou ontem: nunca entra.
        completo = [('Ronda', True), ('Vigília', False), ('Vigília', True)]
        assert rotas_no_filtro('02:30') == completo
        assert rotas_no_filtro('10:00') == completo
        assert rotas_no_filtro('23:30') == completo
        assert rotas_no_filtro('02:30', so_em_curso=True) == completo
        # Depois das 06:00 o turno de ontem não está mais em curso.
        assert rotas_no_filtro('06:00', so_em_curso=True) == [('Ronda', True), ('Vigília', True)]
        assert dia_operacional.turno_de_ontem_em_curso([d['a1'], d['a2']], _as(DIA, '02:30')) \
            == {d['a2']: _as(DIA - timedelta(days=1), '22:00')}
        assert dia_operacional.turno_de_ontem_em_curso([d['a2']], _as(DIA, '06:00')) == {}


# ── 2. O turno noturno: a madrugada é do dia seguinte ao começo do turno ──

def test_chegada_do_noturno_vale_depois_da_meia_noite(app_module, cena):
    """O defeito: quem leu o QR da entrada às 21:50 e seguia no posto à 01:00
    tinha a chegada "apagada" pela meia-noite — o checklist da madrugada pedia
    a chegada de novo. Agora a chegada de ontem vale enquanto o turno que
    começou ontem corre. A de ontem de manhã não abre o noturno."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import chegadas
    from facilities.rotas.models import TarefaDia
    d = cena
    ontem = DIA - timedelta(days=1)
    with app_module.app.app_context():
        ponto = PontoInspecao.query.filter_by(client_id=d['a2']).first()
        # A vigília de ontem é da Bia (escalada na hora da geração: ninguém —
        # a tarefa sem dono é de todo o pessoal).
        assert {t.user_id for t in TarefaDia.query.filter_by(rota_id=d['vigilia'], data=ontem)} \
            == {None}
        chegadas._gravar(d['bia'], ponto, ontem, _as(ontem, '21:50'), True)
        db.session.commit()
        # 23:30 de ontem: é a chegada do dia.
        assert chegadas.de_hoje(d['bia'], d['a2'], _as(ontem, '23:30')) is not None
        # 01:00 de hoje, turno em curso: a chegada de ontem continua valendo.
        vale = chegadas.de_hoje(d['bia'], d['a2'], _as(DIA, '01:00'))
        assert vale is not None and vale.data == ontem
        _entradas, de_hoje = chegadas.dos_locais(d['bia'], [d['a1'], d['a2']], _as(DIA, '01:00'))
        assert set(de_hoje) == {d['a2']}
        # 06:00: o turno acabou — a chegada de ontem não vale para o dia de hoje.
        assert chegadas.de_hoje(d['bia'], d['a2'], _as(DIA, '06:00')) is None
        assert chegadas.dos_locais(d['bia'], [d['a2']], _as(DIA, '06:00'))[1] == {}
        # Quem não leu o QR continua sem chegada (a exigência não afrouxou).
        assert chegadas.de_hoje(d['ana'], d['a2'], _as(DIA, '01:00')) is None
        # A chegada de ontem de MANHÃ (08:00) não abre o noturno das 22:00.
        chegadas._gravar(d['ana'], ponto, ontem, _as(ontem, '08:00'), True)
        db.session.commit()
        assert chegadas.de_hoje(d['ana'], d['a2'], _as(DIA, '01:00')) is None


def test_mudar_a_rota_de_madrugada_refaz_o_turno_em_curso(app_module, cena):
    """O defeito: mudar o horário de uma atividade do noturno à 00:30 refazia
    só o "dia de hoje" — o turno que começa às 22:00 de hoje. O turno em
    curso (o que começou ontem) ficava com o horário antigo."""
    from app import db
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import Rota, RotaItem
    d = cena
    ontem = DIA - timedelta(days=1)
    with app_module.app.app_context():
        r = db.session.get(Rota, d['vigilia'])
        item = RotaItem.query.filter_by(rota_id=r.id).one()
        assert [tempo.local(t.previsto_para).strftime('%H:%M')
                for t in _tarefas(r.id, ontem)] == ['23:00', '02:00']
        # 00:30: a das 23:00 foi feita; a gestão troca a das 02:00 pela das 03:00.
        _executar(_tarefas(r.id, ontem)[0], d['bia'], _as(ontem, '23:05'))
        rotas.salvar_item(r, item, {'ponto_id': item.ponto_id, 'modelo_id': item.modelo_id,
                                    'horarios': '23:00, 03:00'})
        db.session.commit()
        rotas.replanejar(r, _as(DIA, '00:30'))          # o que a tela faz ao salvar
        db.session.commit()
        do_turno = _tarefas(r.id, ontem)
        # O que foi feito fica; a que ainda não começou sai no horário novo,
        # no MESMO turno (data de ontem) e no dia certo do relógio (hoje).
        assert [(tempo.local(t.previsto_para).strftime('%d %H:%M'), t.status)
                for t in do_turno] == [(ontem.strftime('%d') + ' 23:00', 'concluida_no_prazo'),
                                       (DIA.strftime('%d') + ' 03:00', 'prevista')]
        # E o turno que começa hoje também.
        assert [tempo.local(t.previsto_para).strftime('%H:%M')
                for t in _tarefas(r.id, DIA)] == ['23:00', '03:00']
        # A tela da rota diz qual é o turno em curso.
        agenda = rotas.agenda_de_hoje(r, _as(DIA, '00:30'))
        assert agenda['em_curso'] == ['23:00', '03:00']
        # No texto, a hora da madrugada e a de outro dia saem com o dia escrito
        # (``tempo.hora_com_data``): "03:00" sozinho não diz de que dia é.
        assert agenda['texto'].startswith(
            'Turno em curso, que começou ontem: 2 tarefas na agenda — '
            f'{ontem.strftime("%d/%m/%Y")} 23:00, {DIA.strftime("%d/%m/%Y")} 03:00. Hoje: ')


def test_horarios_do_noturno_saem_na_ordem_do_turno(app_module, dois_clientes):
    """O defeito: na rota das 22:00 às 06:00 a madrugada aparecia ANTES da
    noite (01:00, 03:00, 22:30) — a ordem do relógio, não a do turno."""
    from app import db
    from facilities.cadastros import centros
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import Rota
    d = dois_clientes
    c, cid = d['c'], d['a1']
    enviar(c, f'{CENTROS}/{cid}/areas', {'areas': 'Doca 1'})
    j = enviar(c, f'{CENTROS}/{cid}/rotas', {
        'nome': 'Vigília', 'turno': 'Noturno', 'hora_inicio': '22:00', 'hora_fim': '06:00',
        'tolerancia_min': '20', 'dias_semana': ['1', '2', '3', '4', '5', '6', '7']})
    rid = int(j['destino'].rsplit('/', 1)[1])
    area = next(a for a in ler(c, f'{CENTROS}/{cid}')['areas'] if a['nome'] == 'Doca 1')
    for hora in ('01:00', '22:30', '03:00', '23:45'):
        enviar(c, f'{CENTROS}/{cid}/rotas/{rid}/linhas', {'hora': hora, 'area': str(area['id'])})
    tela = ler(c, f'{CENTROS}/{cid}/rotas/{rid}')
    assert [(x['hora'], x['dia_seguinte']) for x in tela['linhas']] == [
        ('22:30', False), ('23:45', False), ('01:00', True), ('03:00', True)]
    with app_module.app.app_context():
        r = db.session.get(Rota, rid)
        # A atividade guarda os horários na ordem do turno.
        assert [i.horarios for i in r.itens if i.is_active] == ['22:30, 23:45, 01:00, 03:00']
        assert [rotas.minutos_no_turno(r, h) for h in ('22:00', '23:45', '00:00', '05:59')] \
            == [0, 105, 120, 479]
        assert [x['hora'] for x in centros.linhas_da_rota(r)] == ['22:30', '23:45', '01:00', '03:00']


def test_equipe_de_hoje_mostra_o_noturno_em_curso(app_module, cena):
    """O defeito: à 00:30 a "Equipe de hoje" olhava só o dia do calendário —
    o noturno que estava acontecendo não existia para ela."""
    from facilities.equipes import telas as equipes
    d = cena
    ontem = DIA - timedelta(days=1)
    with app_module.app.app_context():
        rotas_do_dia = equipes._rotas_do_dia_por_local([d['a2']], DIA, _as(DIA, '02:30'))[d['a2']]
        # Primeiro o turno que começou ontem (em curso), depois os de hoje.
        assert [(r['rota'].nome, r['de_ontem'], r['total'], r['atrasadas'], r['pendentes'])
                for r in rotas_do_dia] == [('Vigília', True, 2, 2, 0), ('Ronda', False, 2, 0, 2),
                                           ('Vigília', False, 2, 0, 2)]
        # Olhando um dia que não é hoje, vale o dia do calendário (como antes).
        de_ontem = equipes._rotas_do_dia_por_local([d['a2']], ontem, _as(DIA, '02:30'))[d['a2']]
        assert [(r['rota'].nome, r['de_ontem']) for r in de_ontem] == [
            ('Ronda', False), ('Vigília', False)]


# ── 3. Incluir pontos na rota: o checklist de cada ponto, e o alerta ──────

@pytest.fixture()
def rota_com_tres_pontos(app_module, dois_clientes):
    """No 1º armazém do Alfa: três pontos em ambientes de tipos diferentes
    (um banheiro, uma doca, uma recepção), sem checklist, e uma rota vazia."""
    from app import Client, db
    from facilities.cadastros import servico as cad
    from facilities.rotas import servico as rotas
    d = dois_clientes
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a1'])
        setor = cad.salvar_setor(loc, None, {'nome': 'Geral'}, None)
        pontos = {}
        for n, ambiente in enumerate(('Banheiro masculino', 'Doca 3', 'Recepção'), 1):
            amb = cad.salvar_ambiente(loc, None, {'nome': ambiente, 'setor_id': setor.id}, None)
            # O nome do ponto não diz nada: a inferência vem do AMBIENTE.
            pontos[ambiente] = cad.salvar_ponto(loc, None, {'nome': f'Ponto {n}',
                                                            'ambiente_id': amb.id}, None).id
        r = rotas.salvar_rota(loc, None, {
            'nome': 'Limpeza geral', 'turno': '1º Turno', 'hora_inicio': '06:00',
            'hora_fim': '14:00', 'tolerancia_min': '15', 'dias_semana': '1234567'})
        db.session.commit()
        return {**d, 'rota': r.id, 'pontos': pontos}


def test_incluir_pontos_usa_o_checklist_de_cada_ponto(app_module, rota_com_tres_pontos):
    """O defeito: "+ Incluir pontos na rota" pedia UM checklist para todos os
    pontos marcados — o banheiro, a doca e a recepção entravam os três com o
    checklist do primeiro. Agora o padrão é "automático": cada ponto com o
    checklist dele, inferido pelo ambiente."""
    from facilities.rotas.models import RotaItem
    d = rota_com_tres_pontos
    c, rid, pts = d['c'], d['rota'], d['pontos']
    tela = ler(c, f'{ROTAS}/{rid}')
    assert tela['checklist_automatico'] == 'auto'
    # A tela diz o que cada ponto pede, e de onde vem a inferência.
    pedem = {p['id']: (p['pede'], p['pede_origem'], p['checklist']) for p in tela['pontos']}
    assert pedem[pts['Banheiro masculino']] == ('Limpeza de banheiro', 'pelo ambiente', None)
    assert pedem[pts['Doca 3']] == ('Piso operacional, docas e armazém', 'pelo ambiente', None)
    assert pedem[pts['Recepção']][0] == 'Limpeza de recepção e escritório'
    j = enviar(c, f'{ROTAS}/{rid}/itens', {
        'ponto_id': [str(x) for x in pts.values()], 'modelo_id': 'auto', 'horarios': '08:00'})
    assert _recados(j) == [(
        'success',
        '3 pontos incluídos na rota, com os mesmos horários e cada um com o checklist do seu '
        f'ponto (Limpeza de banheiro{PADRAO}, Limpeza de recepção e escritório{PADRAO}, '
        f'Piso operacional, docas e armazém{PADRAO}).')]
    with app_module.app.app_context():
        itens = {i.ponto_id: i.modelo.nome for i in RotaItem.query.filter_by(rota_id=rid)}
    assert itens == {pts['Banheiro masculino']: 'Limpeza de banheiro' + PADRAO,
                     pts['Doca 3']: 'Piso operacional, docas e armazém' + PADRAO,
                     pts['Recepção']: 'Limpeza de recepção e escritório' + PADRAO}
    # O ponto ficou com o checklist dele: a tela passa a mostrar.
    tela = ler(c, f'{ROTAS}/{rid}')
    assert {p['id']: p['checklist']['nome'] for p in tela['pontos']} == itens
    assert [m['origem'] for m in tela['modelos']] == [
        'Limpeza de banheiro', 'Limpeza de recepção e escritório',
        'Piso operacional, docas e armazém']


def test_checklist_escolhido_a_mao_que_nao_combina_alerta(app_module, rota_com_tres_pontos):
    """A escolha à mão continua valendo (a gestão conhece o local), mas a tela
    alerta os pontos em que o checklist não é o do tipo do ambiente — na
    inclusão e na alteração. O alerta não bloqueia."""
    from app import db
    from facilities.rotas.models import RotaItem
    d = rota_com_tres_pontos
    c, rid, pts = d['c'], d['rota'], d['pontos']
    # O banheiro entra no automático: o local ganha a cópia do checklist de banheiro.
    enviar(c, f'{ROTAS}/{rid}/itens', {'ponto_id': str(pts['Banheiro masculino']),
                                       'modelo_id': 'auto', 'horarios': '07:00'})
    banheiro = next(m for m in ler(c, f'{ROTAS}/{rid}')['modelos']
                    if m['nome'].startswith('Limpeza de banheiro'))
    # A doca e a recepção, à mão, com o checklist de BANHEIRO.
    j = enviar(c, f'{ROTAS}/{rid}/itens', {
        'ponto_id': [str(pts['Doca 3']), str(pts['Recepção'])], 'modelo_id': str(banheiro['id']),
        'horarios': '09:00'})
    assert _recados(j) == [
        ('success', '2 pontos incluídos na rota, com o mesmo checklist e os mesmos horários.'),
        ('warning',
         'Confira o checklist: "Ponto 2" (pelo ambiente, pede o de "Piso operacional, '
         'docas e armazém") entrou com o de "Limpeza de banheiro"; "Ponto 3" (pelo '
         'ambiente, pede o de "Limpeza de recepção e escritório") entrou com o de "Limpeza de '
         'banheiro". Para trocar, abra a atividade em "Alterar" e escolha outro checklist.')]
    with app_module.app.app_context():
        doca = RotaItem.query.filter_by(rota_id=rid, ponto_id=pts['Doca 3']).one()
        assert doca.modelo_id == banheiro['id']              # a inclusão valeu
        iid = doca.id
    # Trocar pelo "automático" na alteração acerta o checklist, sem alerta.
    j = enviar(c, f'{ROTAS}/{rid}/itens/{iid}', {
        'ponto_id': str(pts['Doca 3']), 'modelo_id': 'auto', 'horarios': '09:00'})
    assert _recados(j) == [('success', 'Atividade atualizada.')]
    with app_module.app.app_context():
        assert db.session.get(RotaItem, iid).modelo.nome == (
            'Piso operacional, docas e armazém' + PADRAO)
    # Checklist que não é deste local continua recusado (a validação não mudou).
    r = c.post(f'{ROTAS}/{rid}/itens', data={'ponto_id': str(pts['Recepção']),
                                             'modelo_id': '999999999', 'horarios': '10:00'})
    assert r.status_code == 400


# ── 9. A mensagem de inclusão conta o que entrou; o tempo estimado fica ───

def test_mensagem_de_inclusao_conta_o_que_entrou(app_module, rota_com_tres_pontos):
    """O defeito: o recado contava os ids recebidos — o mesmo ponto marcado
    duas vezes virava "2 pontos incluídos" com um só na rota."""
    from facilities.rotas.models import RotaItem
    d = rota_com_tres_pontos
    c, rid, pts = d['c'], d['rota'], d['pontos']
    banheiro, doca = str(pts['Banheiro masculino']), str(pts['Doca 3'])
    j = enviar(c, f'{ROTAS}/{rid}/itens', {'ponto_id': [banheiro, banheiro],
                                           'modelo_id': 'auto', 'horarios': '08:00',
                                           'tempo_previsto_min': '25'})
    assert _recados(j) == [(
        'success', f'Atividade incluída na rota, com o checklist "Limpeza de banheiro{PADRAO}".')]
    j = enviar(c, f'{ROTAS}/{rid}/itens', {'ponto_id': [doca, banheiro, doca],
                                           'modelo_id': 'auto', 'horarios': '10:00'})
    assert _recados(j)[0][1].startswith('2 pontos incluídos na rota, com os mesmos horários')
    with app_module.app.app_context():
        itens = RotaItem.query.filter_by(rota_id=rid).order_by(RotaItem.id).all()
        assert [(i.ponto_id, i.horarios) for i in itens] == [
            (pts['Banheiro masculino'], '08:00'), (pts['Doca 3'], '10:00'),
            (pts['Banheiro masculino'], '10:00')]
        # O tempo estimado é o que foi escrito — e só onde foi escrito.
        assert [i.tempo_previsto_min for i in itens] == [25, None, None]


def test_incluir_horario_repetido_nao_mexe_no_tempo_estimado(app_module, dois_clientes):
    """O construtor simples: o recado diz quantos horários ENTRARAM (o que já
    estava na rota não é repetido nem contado) e a atividade que já existia
    fica com o tempo estimado, a ordem e os dias que tinha."""
    from app import db
    from facilities.rotas.models import RotaItem
    d = dois_clientes
    c, cid = d['c'], d['a1']
    enviar(c, f'{CENTROS}/{cid}/areas', {'areas': 'Doca 1\nDoca 2'})
    j = enviar(c, f'{CENTROS}/{cid}/rotas', {
        'nome': 'Ronda', 'turno': '1º Turno', 'hora_inicio': '06:00', 'hora_fim': '14:00',
        'tolerancia_min': '20', 'dias_semana': ['1', '2', '3', '4', '5', '6', '7']})
    rid = int(j['destino'].rsplit('/', 1)[1])
    areas = {a['nome']: a['id'] for a in ler(c, f'{CENTROS}/{cid}')['areas']}
    linhas = f'{CENTROS}/{cid}/rotas/{rid}/linhas'
    j = enviar(c, linhas, {'hora': '08:00', 'area': str(areas['Doca 1'])})
    assert _recados(j) == [('success', '1 horário incluído na rota.')]
    with app_module.app.app_context():
        item = RotaItem.query.filter_by(rota_id=rid, ponto_id=areas['Doca 1']).one()
        item.tempo_previsto_min, item.ordem, item.dias_semana = 35, 7, '135'
        db.session.commit()
        iid = item.id
    # O mesmo horário de novo: nada entra, e o recado diz.
    j = enviar(c, linhas, {'hora': '08:00', 'area': str(areas['Doca 1'])})
    assert _recados(j) == [
        ('info', 'Nenhum horário novo: a rota já tinha todos os que você escreveu.')]
    # Um novo na mesma área: entra 1.
    j = enviar(c, linhas, {'hora': '10:00', 'area': str(areas['Doca 1'])})
    assert _recados(j) == [('success', '1 horário incluído na rota.')]
    with app_module.app.app_context():
        item = db.session.get(RotaItem, iid)
        assert item.horarios == '08:00, 10:00'
        assert (item.tempo_previsto_min, item.ordem, item.dias_semana) == (35, 7, '135')
        assert RotaItem.query.filter_by(rota_id=rid).count() == 1


def test_recado_das_linhas_conta_incluidos_e_repetidos():
    from facilities.cadastros.centros import recado_das_linhas
    assert recado_das_linhas({'incluidos': 3, 'repetidos': 0}) == '3 horários incluídos na rota.'
    assert recado_das_linhas({'incluidos': 3, 'repetidos': 1}) == (
        '3 horários incluídos na rota. 1 já estava na rota e não foi repetido.')
    assert recado_das_linhas({'incluidos': 1, 'repetidos': 2}) == (
        '1 horário incluído na rota. 2 já estavam na rota e não foram repetidos.')
    assert recado_das_linhas({'incluidos': 0, 'repetidos': 2}) == (
        'Nenhum horário novo: a rota já tinha todos os que você escreveu.')


# ── 4. O encarregado com convite pendente é o "Responde a" do auxiliar ────

def _equipe(c, local_id):
    return ler(c, f'{CADASTROS}/novo-contrato/{local_id}/equipe')


def test_encarregado_pendente_vem_escolhido_para_o_auxiliar(app_module, dois_clientes):
    """O comportamento a igualar: o encarregado que JÁ aceitou e o que ainda
    tem o convite pendente respondem do mesmo jeito no convite do auxiliar —
    os dois são oferecidos em "Responde a", os dois são aceitos como superior
    do ASG, e agora o encarregado do local já vem ESCOLHIDO (antes, quem
    convidava o auxiliar tinha de lembrar de trocar o "Você" pelo encarregado,
    e o auxiliar ficava respondendo ao gerente)."""
    from app import User, db
    d, s = dois_clientes, dois_clientes['sufixo']
    c = d['c']
    assert _equipe(c, d['a1'])['encarregado_do_local'] is None
    # 1º armazém: o encarregado é CONVIDADO agora — convite pendente.
    r, j = _convidar(c, d['a1'], role='encarregado', nome='Enzo Pendente',
                     email=f'enzo.{s}@trino.com')
    assert r.status_code == 200, j
    token = _token(j['link'])
    # 2º armazém: o encarregado já tem conta (aceitou há tempos).
    with app_module.app.app_context():
        aceito = fabrica.pessoa(app_module, f'elis.{s}@trino.com', 'encarregado',
                                locais=[d['a2']], nome='Elis Aceita')
        db.session.get(User, aceito).superior_id = d['gerente']
        db.session.commit()
    respostas = {}
    for chave, nome in (('a1', 'Enzo Pendente'), ('a2', 'Elis Aceita')):
        tela = _equipe(c, d[chave])
        [enc] = [x for x in tela['superiores'] if x['nome'] == nome]
        assert enc['papel'] == 'encarregado'
        respostas[chave] = (enc['nome'], enc['pendente'], tela['encarregado_do_local'] == enc['id'])
        # O auxiliar convidado respondendo ao encarregado do local.
        r, j = _convidar(c, d[chave], role='asg', nome=f'Auxiliar {chave}',
                         email=f'aux.{chave}.{s}@trino.com', superior_id=str(enc['id']))
        assert r.status_code == 200, j
        with app_module.app.app_context():
            assert User.por_email(f'aux.{chave}.{s}@trino.com').superior_id == enc['id']
    # O pendente e o aceito: a mesma resposta — oferecidos e já escolhidos.
    assert respostas == {'a1': ('Enzo Pendente', True, True), 'a2': ('Elis Aceita', False, True)}
    # Aceito o convite, nada muda para quem convida (só some a marca).
    publico = app_module.app.test_client()
    r = publico.post(f'/convite/{token}', data={'senha': 'senha-forte-1',
                                                'confirma': 'senha-forte-1'})
    assert r.status_code == 302
    fabrica.CRIADAS.add(f'enzo.{s}@trino.com')
    tela = _equipe(c, d['a1'])
    [enc] = [x for x in tela['superiores'] if x['nome'] == 'Enzo Pendente']
    assert (enc['pendente'], tela['encarregado_do_local']) == (False, enc['id'])
    # Com DOIS encarregados no local, ninguém vem escolhido: quem convida decide.
    r, j = _convidar(c, d['a1'], role='encarregado', nome='Edu Segundo',
                     email=f'edu.{s}@trino.com')
    assert r.status_code == 200, j
    tela = _equipe(c, d['a1'])
    assert {'Enzo Pendente', 'Edu Segundo'} <= {x['nome'] for x in tela['superiores']
                                                if x['papel'] == 'encarregado'}
    assert tela['encarregado_do_local'] is None


def test_hierarquia_do_convite_continua_valendo(app_module, dois_clientes):
    """O que NÃO mudou: o encarregado (pendente ou não) só é superior de ASG,
    e só entra quem é da equipe de quem convida."""
    from app import User
    d, s = dois_clientes, dois_clientes['sufixo']
    c = d['c']
    r, j = _convidar(c, d['a1'], role='encarregado', nome='Enzo Pendente',
                     email=f'enzo.h.{s}@trino.com')
    assert r.status_code == 200, j
    with app_module.app.app_context():
        enc = User.por_email(f'enzo.h.{s}@trino.com').id
    for papel in ('encarregado', 'tecnico', 'supervisor'):
        r, j = _convidar(c, d['a1'], role=papel, nome='Fulano', email=f'fulano.{papel}.{s}@trino.com',
                         superior_id=str(enc))
        assert r.status_code == 400 and j['error'].startswith(
            'O superior precisa estar num nível acima'), (papel, j)
    # A coordenadora do 2º armazém não convida para o 1º, nem usa o encarregado de lá.
    coord = fabrica.entrar(app_module, 'coord.alfa@trino.com')
    r, j = _convidar(coord, d['a2'], role='asg', nome='Aux Alheio',
                     email=f'aux.alheio.{s}@trino.com', superior_id=str(enc))
    assert r.status_code == 400 and j['error'] == (
        'Escolha como superior você ou alguém da sua equipe.')
    assert coord.get(f"{CADASTROS}/novo-contrato/{d['a1']}/equipe").status_code in (403, 404)


def test_tela_pessoas_marca_o_superior_com_convite_pendente(app_module, auth_client,
                                                            dois_clientes):
    """Na tela Pessoas do administrador o convidado pendente já era oferecido
    como superior — sem dizer que o convite estava pendente, como diz a tela
    do convite."""
    d, s = dois_clientes, dois_clientes['sufixo']
    r, j = _convidar(d['c'], d['a1'], role='encarregado', nome='Enzo Pendente',
                     email=f'enzo.p.{s}@trino.com')
    assert r.status_code == 200, j
    superiores = ler(auth_client, '/api/v1/admin/usuarios')['superiores']
    [enc] = [x for x in superiores if x['nome'] == 'Enzo Pendente' and x['pendente']]
    assert enc['papel'] == 'encarregado'
    assert any(x['nome'] == 'Supervisor Alfa' and x['pendente'] is False for x in superiores)


# ── 8. Pessoas e convites: cada pessoa uma vez ────────────────────────────

def _conta(tela):
    a = tela['andamento']
    return a['pessoas'], a['convites']


def test_convidada_conta_uma_vez_e_o_convite_e_parte_das_pessoas(app_module, dois_clientes):
    """O defeito: a conta nasce com o convite — a convidada que ainda não
    aceitou contava em "pessoas" (a conta dela) E em "convites abertos" (o
    convite), e a tela somava: "2 pessoa(s) · 1 convite(s) aberto(s)" para
    duas pessoas. Agora a tela diz o total de pessoas e, DELE, quantas têm o
    convite pendente — "2 pessoa(s), 1 com convite pendente"."""
    d, s = dois_clientes, dois_clientes['sufixo']
    c, loc = d['c'], d['a1']
    antes = _equipe(c, loc)
    pessoas, pendentes = _conta(antes)
    # No começo: nenhum convite; o cabeçalho é o tamanho da lista.
    assert pendentes == 0 and pessoas == len(antes['equipe'])
    r, j = _convidar(c, loc, role='encarregado', nome='Enzo Convidado',
                     email=f'enzo.c.{s}@trino.com')
    assert r.status_code == 200, j
    token = _token(j['link'])
    tela = _equipe(c, loc)
    # Uma pessoa a mais, contada UMA vez; ela é a pendente.
    assert _conta(tela) == (pessoas + 1, 1)
    assert len(tela['equipe']) == pessoas + 1               # a lista e o cabeçalho batem
    assert [u['pendente'] for u in tela['equipe'] if u['nome'] == 'Enzo Convidado'] == [True]
    assert sum(1 for u in tela['equipe'] if u['pendente']) == 1
    # A lista do passo 1 (todos os locais) mostra a mesma conta.
    inicio = ler(c, f'{CADASTROS}/novo-contrato')
    [linha] = [l for cli in inicio['clientes'] for l in cli['locais'] if l['id'] == loc]
    assert (linha['andamento']['pessoas'], linha['andamento']['convites']) == (pessoas + 1, 1)
    # Aceitou: deixa de ser pendente — segue uma pessoa só.
    publico = app_module.app.test_client()
    assert publico.post(f'/convite/{token}', data={
        'senha': 'senha-forte-1', 'confirma': 'senha-forte-1'}).status_code == 302
    fabrica.CRIADAS.add(f'enzo.c.{s}@trino.com')
    assert _conta(_equipe(c, loc)) == (pessoas + 1, 0)
    # Outro convite, cancelado: a pessoa sai da conta (e o convite também).
    r, j = _convidar(c, loc, role='asg', nome='Ari Desistente', email=f'ari.{s}@trino.com')
    assert r.status_code == 200, j
    tela = _equipe(c, loc)
    assert _conta(tela) == (pessoas + 2, 1)
    [conv] = [x for x in tela['convites'] if x['situacao'] == 'pendente']
    enviar(c, f"{CADASTROS}/convites/{conv['id']}/cancelar")
    tela = _equipe(c, loc)
    assert _conta(tela) == (pessoas + 1, 0)
    assert len(tela['equipe']) == pessoas + 1


def test_dois_convites_para_a_mesma_pessoa_contam_uma_vez(app_module, auth_client,
                                                          dois_clientes):
    """A mesma pessoa convidada por dois gestores (o convite de um não cancela
    o do outro): dois convites abertos, UMA pessoa pendente."""
    from app import Client, db
    from facilities.cadastros import montagem
    from facilities.cadastros.models import Convite
    d, s = dois_clientes, dois_clientes['sufixo']
    email = f'duda.{s}@trino.com'
    with app_module.app.app_context():
        antes = montagem.andamento(db.session.get(Client, d['a1']))
    for quem in (d['c'], auth_client):                      # o gerente e o administrador
        r, j = _convidar(quem, d['a1'], role='encarregado', nome='Duda Dupla', email=email)
        assert r.status_code == 200, j
    with app_module.app.app_context():
        abertos = [x for x in Convite.query.filter_by(email=email) if x.situacao() == 'pendente']
        assert len(abertos) == 2 and len({x.usuario_id for x in abertos}) == 1
        depois = montagem.andamento(db.session.get(Client, d['a1']))
    assert (depois['pessoas'], depois['convites'], depois['equipe']) == (
        antes['pessoas'] + 1, antes['convites'] + 1, antes['equipe'] + 1)


def test_contato_do_cliente_convidado_conta_uma_vez(app_module, dois_clientes):
    """O contato do cliente (a conta do portal) é uma pessoa do local; o
    convidado que ainda não aceitou, uma pessoa pendente — uma vez cada."""
    from app import Client, db
    from facilities.cadastros import montagem
    d, s = dois_clientes, dois_clientes['sufixo']
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a1'])
        antes = montagem.andamento(loc)
        fabrica.cliente(app_module, f'contato.{s}@alfa.com', d['alfa'])
        com_contato = montagem.andamento(loc)
        assert (com_contato['pessoas'], com_contato['contatos'], com_contato['convites']) == (
            antes['pessoas'] + 1, antes['contatos'] + 1, antes['convites'])
    r, j = _convidar(d['c'], d['a1'], role='cliente', nome='Carla do Cliente',
                     email=f'carla.{s}@alfa.com', cliente_id=str(d['alfa']))
    assert r.status_code == 200, j
    with app_module.app.app_context():
        depois = montagem.andamento(db.session.get(Client, d['a1']))
    assert (depois['pessoas'], depois['contatos'], depois['convites']) == (
        com_contato['pessoas'] + 1, com_contato['contatos'] + 1, com_contato['convites'] + 1)


# ── 6. Atraso: a mesma conta no Painel, no Rotas ao vivo, na Equipe de hoje
#       e no portal do cliente ──────────────────────────────────────────────

EQUIPE_DE_HOJE = '/api/v1/campo/equipe'


@pytest.fixture()
def atrasados_agora(app_module, dois_clientes, liberado):
    """Agora, no relógio de verdade. No 1º armazém do Alfa: uma parada da rota
    atrasada (2 h), um chamado, um aviso pelo QR e uma cobrança do cliente com
    o prazo vencido — e um de cada que NÃO está atrasado. Na loja do Beta: um
    chamado atrasado. No 2º armazém do Alfa, nada."""
    from app import Client, User, db
    from facilities.chamados.models import Chamado
    from facilities.portal.models import Cobranca
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import OcorrenciaPublica, TarefaDia
    d, s = dois_clientes, dois_clientes['sufixo']
    with app_module.app.app_context():
        agora = datetime.utcnow()
        hora = timedelta(hours=1)
        loc = db.session.get(Client, d['a1'])
        ponto = _ponto_de_qr(loc.id)
        m = rotas.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]), {},
                       None)
        # A rota do dia inteiro, com um horário que nunca atrasa durante o
        # teste (23:58) — a parada atrasada é posta à mão, logo abaixo.
        rota = rotas.salvar_rota(loc, None, {
            'nome': 'Ronda', 'turno': '1º Turno', 'hora_inicio': '00:00', 'hora_fim': '23:59',
            'tolerancia_min': '15', 'dias_semana': '1234567'})
        item = rotas.salvar_item(rota, None, {'ponto_id': ponto, 'modelo_id': m.id,
                                              'horarios': '23:58'})
        db.session.flush()
        db.session.add(TarefaDia(
            rota_id=rota.id, rota_item_id=item.id, client_id=loc.id, ponto_id=ponto,
            versao_id=m.versao_atual.id, data=tempo.local(agora).date(),
            previsto_para=agora - 2 * hora, fim_do_turno=agora + 3 * hora, tolerancia_min=15))
        gerente = d['gerente']

        def chamado(local_id, titulo, status, prazo):
            db.session.add(Chamado(client_id=local_id, titulo=titulo, status=status,
                                   prioridade='media', solicitante_id=gerente,
                                   aberto_em=agora - 6 * hora, prazo=prazo))
        chamado(d['a1'], 'Atrasado', 'aberto', agora - hora)
        chamado(d['a1'], 'No prazo', 'aberto', agora + hora)
        chamado(d['a1'], 'Aguardando peça', 'aguardando', agora - hora)   # prazo parado
        chamado(d['a1'], 'Resolvido', 'resolvido', agora - hora)
        chamado(d['b1'], 'Atrasado no Beta', 'em_atendimento', agora - hora)
        # Avisos pelo QR: o de 3 h atrás ("sujo", 30 min) estourou; o de agora, não.
        _avisar_pelo_qr(ponto, 'sujo', agora - 3 * hora)
        _avisar_pelo_qr(ponto, 'quebrado', agora)
        cli = fabrica.cliente(app_module, f'cliente.{s}@alfa.com', d['alfa'])
        for titulo, prazo in (('Vencida', agora - hora), ('No prazo', agora + hora)):
            db.session.add(Cobranca(client_id=d['a1'], titulo=titulo, texto='Resolver.',
                                    prazo=prazo, autor_id=cli))
        db.session.commit()
        assert OcorrenciaPublica.query.filter_by(client_id=d['a1']).count() == 2
        assert db.session.get(User, cli).cliente_id == d['alfa']
    return {**d, 'email_do_cliente': f'cliente.{s}@alfa.com'}


def _linha_do_painel(c, local_id):
    [linha] = [x for x in ler(c, '/api/v1/painel')['linhas'] if x['local_id'] == local_id]
    return linha


def _local_ao_vivo(c, local_id):
    """(o local no "Rotas ao vivo", está entre os que têm rota hoje?)."""
    tela = ler(c, f'{ROTAS}/ao-vivo')
    for g in tela['grupos']:
        for chave in ('locais', 'sem_rota'):
            for x in g[chave]:
                if x['id'] == local_id:
                    return x, chave == 'locais'
    return None, False


def _local_da_equipe(c, local_id):
    for cliente in ler(c, EQUIPE_DE_HOJE)['clientes']:
        for loc in cliente['locais']:
            if loc['id'] == local_id:
                return loc
    return None


def _so_a_conta(atraso):
    return None if atraso is None else {k: atraso[k] for k in ('paradas', 'demandas', 'total',
                                                               'texto')}


def test_atraso_e_o_mesmo_no_painel_no_ao_vivo_e_na_equipe_de_hoje(app_module, atrasados_agora):
    """O defeito: na mesma hora, o Painel dizia "3 atrasados" (só demandas), o
    Rotas ao vivo "1 atrasada" (só paradas) e a Equipe de hoje outro número.
    Agora as três leem ``facilities.atrasos`` — o mesmo número e a mesma frase."""
    from app import User, db
    from facilities import atrasos
    d = atrasados_agora
    with app_module.app.app_context():
        gerente = db.session.get(User, d['gerente'])
        conta = atrasos.para(gerente, [d['a1'], d['a2'], d['b1']])
    # A conta da fonte: 1 parada + 3 demandas no 1º armazém; 1 chamado no Beta.
    assert set(conta) == {d['a1'], d['b1']}
    a1 = {'paradas': 1, 'demandas': 3, 'total': 4,
          'texto': '1 parada da rota, 1 chamado, 1 aviso pelo QR e 1 cobrança do cliente'}
    b1 = {'paradas': 0, 'demandas': 1, 'total': 1, 'texto': '1 chamado'}
    assert (atrasos.resumo(conta[d['a1']]), atrasos.resumo(conta[d['b1']])) == (a1, b1)
    for quem, locais in ((d['c'], {'a1': a1, 'a2': None, 'b1': b1}),
                         (fabrica.entrar(app_module, 'sup.alfa@trino.com'), {'a1': a1})):
        for chave, esperado in locais.items():
            lid = d[chave]
            # Painel: a coluna "Atrasados agora" e as partes dela.
            linha = _linha_do_painel(quem, lid)
            assert linha['atrasadas'] == (esperado or {}).get('total', 0), chave
            assert _so_a_conta(linha['atraso']) == esperado, chave
            # Rotas ao vivo: o local com rota hoje e o local sem rota.
            ao_vivo, com_rota = _local_ao_vivo(quem, lid)
            assert _so_a_conta(ao_vivo['atraso']) == esperado, chave
            assert com_rota is (chave == 'a1')
            # Equipe de hoje.
            assert _so_a_conta(_local_da_equipe(quem, lid)['atraso']) == esperado, chave
    # A parada atrasada da conta é a "atrasada" do painel ao vivo.
    ao_vivo, _ = _local_ao_vivo(d['c'], d['a1'])
    assert ao_vivo['atrasadas'] == a1['paradas']
    # Os links: as demandas atrasadas do local; as paradas, no Rotas ao vivo.
    linha = _linha_do_painel(d['c'], d['a1'])
    assert linha['atraso']['url_demandas'] == f"/novo/demandas/?local={d['a1']}&situacao=atrasada"
    assert linha['atraso']['url_paradas'].startswith('/novo/rotas/ao-vivo')
    assert _linha_do_painel(d['c'], d['b1'])['atraso']['url_paradas'] is None


def test_portal_do_cliente_usa_a_mesma_conta_so_com_o_que_e_dele(app_module, atrasados_agora):
    """O portal lê a mesma fonte, com o recorte do cliente: os chamados e as
    cobranças dele. A operação ao vivo (a parada da rota) e o prazo interno do
    aviso pelo QR continuam fora — e nenhum texto do portal fala deles."""
    import json
    from app import User, db
    from facilities import atrasos
    d = atrasados_agora
    cli = fabrica.entrar_com_codigo(app_module, d['email_do_cliente'])
    inicio = ler(cli, '/api/v1/cliente/')
    linhas = {x['id']: x for x in inicio['linhas']}
    assert set(linhas) == {d['a1'], d['a2']}                 # só os locais do cliente dele
    assert (linhas[d['a1']]['atrasados'], linhas[d['a1']]['atrasados_texto']) == (
        2, '1 chamado e 1 cobrança do cliente')
    assert (linhas[d['a2']]['atrasados'], linhas[d['a2']]['atrasados_texto']) == (0, '')
    texto = json.dumps(inicio, ensure_ascii=False)
    assert 'parada' not in texto
    # O atraso do portal não conta o aviso pelo QR (o prazo dele é interno). O
    # "Sem dados" da nota cita o aviso só como um dos movimentos que a nota
    # mede (os avisos pelo QR da operação já são do cliente, na aba dele).
    assert all('aviso' not in x['atrasados_texto'] for x in inicio['linhas'])
    with app_module.app.app_context():
        conta = atrasos.para(User.por_email(d['email_do_cliente']), [d['a1'], d['a2'], d['b1']])
        # O recorte do perfil cliente é o mesmo do portal — e a conta do
        # cliente é uma PARTE da conta da gestão, com os mesmos números.
        assert atrasos.partes_de(User.por_email(d['email_do_cliente'])) == atrasos.DO_CLIENTE
        gestao = atrasos.por_local([d['a1']])[d['a1']]
        assert (conta[d['a1']]['chamados'], conta[d['a1']]['cobrancas']) == (
            gestao['chamados'], gestao['cobrancas']) == (1, 1)
        assert (conta[d['a1']]['paradas'], conta[d['a1']]['avisos'], conta[d['a1']]['total']) == (
            0, 0, 2)
    # O cliente não abre as telas internas (as proteções não mudaram).
    for url in ('/api/v1/painel', f'{ROTAS}/ao-vivo', EQUIPE_DE_HOJE):
        assert cli.get(url).status_code in (302, 403, 404), url


def test_conta_do_atraso_bate_com_a_fila_de_demandas(app_module, atrasados_agora):
    """A guarda da régua única: as demandas atrasadas de ``atrasos`` são, tipo
    a tipo e local a local, as da fila de Demandas na situação "Atrasada"; e
    as paradas, as que ``rotas.servico.situacao`` chama de atrasadas."""
    from facilities import atrasos, demandas
    from facilities.rotas import dia_operacional
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import TarefaDia
    d = atrasados_agora
    ids = [d['a1'], d['a2'], d['b1']]
    parte_do_tipo = {'chamado': 'chamados', 'preventiva': 'chamados', 'publico': 'avisos',
                     'visita': 'visitas', 'insumo': 'pedidos', 'cobranca': 'cobrancas'}
    with app_module.app.app_context():
        agora = datetime.utcnow()
        conta = atrasos.por_local(ids, agora)
        da_fila = {}
        for i in demandas.demandas(ids, agora):
            if i['situacao'] == 'atrasada':
                chave = (i['client_id'], parte_do_tipo[i['tipo']])
                da_fila[chave] = da_fila.get(chave, 0) + 1
        assert da_fila == {(cid, parte): x[parte] for cid, x in conta.items()
                           for parte in atrasos.DEMANDAS if x[parte]}
        assert da_fila == {(d['a1'], 'chamados'): 1, (d['a1'], 'avisos'): 1,
                           (d['a1'], 'cobrancas'): 1, (d['b1'], 'chamados'): 1}
        do_dia = TarefaDia.query.filter(TarefaDia.client_id.in_(ids),
                                        dia_operacional.filtro(agora)).all()
        atrasadas = {}
        for t in do_dia:
            if rotas.situacao(t, agora) == 'atrasada':
                atrasadas[t.client_id] = atrasadas.get(t.client_id, 0) + 1
        assert atrasadas == {cid: x['paradas'] for cid, x in conta.items() if x['paradas']} \
            == {d['a1']: 1}
        # Uma hora antes, nada disso tinha vencido (a parada estava na tolerância? não:
        # 2 h atrás ela já estava prevista) — três horas e meia antes, nada.
        assert atrasos.por_local(ids, agora - timedelta(hours=3, minutes=30)) == {}


def test_frase_do_atraso_e_recorte_de_quem_olha(app_module, dois_clientes):
    from app import User, db
    from facilities import atrasos
    conta = dict(atrasos.vazio(), paradas=2, chamados=1, visitas=3)
    assert atrasos.em_palavras(conta) == (
        '2 paradas da rota, 1 chamado e 3 visitas de supervisão')
    assert atrasos.em_palavras(conta, atrasos.DO_CLIENTE) == '1 chamado'
    assert atrasos.em_palavras(atrasos.vazio()) == '' and atrasos.em_palavras(None) == ''
    assert atrasos.resumo(None) is None and atrasos.por_local([]) == {}
    with app_module.app.app_context():
        # A parada da rota entra para toda a operação; a visita, só para quem visita.
        sup = db.session.get(User, dois_clientes['sup_a'])
        assert {'paradas', 'chamados', 'avisos', 'visitas', 'cobrancas'} <= set(
            atrasos.partes_de(sup))
        enc = db.session.get(User, fabrica.pessoa(app_module, 'enc.partes@trino.com',
                                                  'encarregado', locais=[dois_clientes['a1']]))
        assert 'visitas' not in atrasos.partes_de(enc) and 'paradas' in atrasos.partes_de(enc)


# ── 5. Relatório do mês em andamento: o mês inteiro e a agenda gerada ─────

def test_relatorio_separa_o_previsto_do_mes_da_agenda_gerada(app_module, rotina_do_mes):
    """O defeito: no dia 10, a coluna "Previstas" de "Rotinas por ambiente"
    mostrava 12 (o que o agendador já tinha gerado) ao lado de um quadro que
    dizia "Total previsto para o mês: 69". Agora a linha traz as duas coisas
    com o nome de cada uma: "Previstas no mês" (69) e "Já na agenda" (12) —
    e a soma das previstas no mês é o total do quadro."""
    from openpyxl import load_workbook
    from app import Client, db
    from facilities.cadastros import servico as cad
    from facilities.relatorios import arquivos
    from facilities.relatorios import cliente as rel
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import Rota
    from facilities.telas.relatorios import corpo_do_relatorio
    d = rotina_do_mes
    with app_module.app.app_context():
        agora = _mes_pela_metade(d['a1'])
        _gerar(d['a1'], date(2027, 3, 11))
        loc = db.session.get(Client, d['a1'])
        dados = rel.dados(loc, MARCO, agora=agora)
        [banheiro] = dados['rotinas']
        total = dados['andamento']['tarefas']['total_do_mes']
        assert (banheiro['previstas'], banheiro['programadas'], banheiro['previstas_no_mes']) == (
            12, 57, 69)
        assert total == 69
        colunas = rel.colunas_das_rotinas(dados)
        assert colunas == {'agenda': 'Já na agenda', 'do_mes': True,
                           'nota': rel.NOTA_DO_MES_INTEIRO}
        # As outras colunas continuam contando o que está na agenda.
        assert (banheiro['no_prazo'], banheiro['nao_feitas'], banheiro['vencidas'],
                banheiro['a_vencer']) == (6, 1, 1, 4)
        # Um ambiente que entrou na rota hoje e ainda não tem tarefa gerada:
        # aparece com a linha dele — só com o que está programado.
        setor = cad.salvar_setor(loc, None, {'nome': 'Apoio'}, None)
        amb = cad.salvar_ambiente(loc, None, {'nome': 'Refeitório', 'setor_id': setor.id}, None)
        ponto = cad.salvar_ponto(loc, None, {'nome': 'Mesa', 'ambiente_id': amb.id}, None)
        rota = db.session.get(Rota, d['rota'])
        modelo = next(i.modelo_id for i in rota.itens)
        rotas.salvar_item(rota, None, {'ponto_id': ponto.id, 'modelo_id': modelo,
                                       'horarios': '17:00'})
        db.session.commit()
        dados = rel.dados(loc, MARCO, agora=agora)
        linhas = {r['ambiente']: r for r in dados['rotinas']}
        assert list(linhas) == ['Banheiro', 'Refeitório']
        assert (linhas['Refeitório']['previstas'], linhas['Refeitório']['previstas_no_mes'],
                linhas['Refeitório']['pct']) == (0, 19, None)        # 12 a 31/03, sem o feriado
        assert linhas['Banheiro']['previstas_no_mes'] == 69
        total = dados['andamento']['tarefas']['total_do_mes']
        assert sum(r['previstas_no_mes'] for r in dados['rotinas']) == total == 88
        # A tela recebe os nomes das colunas e a frase; o PDF e a planilha, idem.
        corpo = corpo_do_relatorio(dados, [], None, False)
        assert corpo['rotinas_colunas'] == {'agenda': 'Já na agenda', 'do_mes': True,
                                            'nota': rel.NOTA_DO_MES_INTEIRO}
        assert [(r['ambiente'], r['previstas_no_mes'], r['previstas']) for r in corpo['rotinas']] \
            == [('Banheiro', 69, 12), ('Refeitório', 19, 0)]
        aba = load_workbook(io.BytesIO(arquivos.excel(dados)))['Rotinas por ambiente']
        tabela = [[c.value for c in linha] for linha in aba.iter_rows()]
        assert tabela[0][:3] == ['Ambiente', 'Previstas no mês (estimativa)', 'Já na agenda']
        assert [x[:3] for x in tabela[1:3]] == [['Banheiro', 69, 12], ['Refeitório', 19, 0]]
        assert tabela[3][1] == rel.NOTA_DO_MES_INTEIRO
        assert arquivos.pdf(dados, [], None)[:4] == b'%PDF'


def test_relatorio_do_mes_fechado_e_o_congelado_antes_nao_mudam(app_module, rotina_do_mes):
    """Mês fechado: tudo o que estava previsto já foi gerado — a coluna segue
    "Previstas", sem projeção. E o relatório liberado antes desta mudança, com
    o mês em andamento (sem a projeção por ambiente), abre com a agenda já
    rotulada como agenda — nunca como o previsto do mês."""
    from openpyxl import load_workbook
    from app import Client, db
    from facilities.relatorios import arquivos
    from facilities.relatorios import cliente as rel
    from facilities.telas.relatorios import corpo_do_relatorio
    d = rotina_do_mes
    with app_module.app.app_context():
        agora = _mes_pela_metade(d['a1'])
        loc = db.session.get(Client, d['a1'])
        # Visto de abril, março está fechado.
        fechado = rel.dados(loc, MARCO, agora=_as(date(2027, 4, 5), '10:00'))
        assert fechado.get('andamento') is None
        assert rel.colunas_das_rotinas(fechado) == {'agenda': 'Previstas', 'do_mes': False,
                                                    'nota': None}
        assert all('previstas_no_mes' not in r for r in fechado['rotinas'])
        corpo = corpo_do_relatorio(fechado, [], None, False)
        assert corpo['rotinas_colunas']['agenda'] == 'Previstas'
        assert [r['previstas_no_mes'] for r in corpo['rotinas']] == [None]
        aba = load_workbook(io.BytesIO(arquivos.excel(fechado)))['Rotinas por ambiente']
        assert [c.value for c in aba[1]][:2] == ['Ambiente', 'Previstas']
        assert arquivos.pdf(fechado, [], None)[:4] == b'%PDF'
        # O congelado de antes: mês em andamento, linhas sem ``previstas_no_mes``.
        antigo = rel.dados(loc, MARCO, agora=agora)
        for r in antigo['rotinas']:
            del r['previstas_no_mes'], r['programadas']
        assert rel.colunas_das_rotinas(antigo) == {'agenda': 'Já na agenda', 'do_mes': False,
                                                   'nota': rel.NOTA_SO_DA_AGENDA}
        aba = load_workbook(io.BytesIO(arquivos.excel(antigo)))['Rotinas por ambiente']
        assert [c.value for c in aba[1]][:2] == ['Ambiente', 'Já na agenda']
        assert arquivos.pdf(antigo, [], None)[:4] == b'%PDF'
        assert corpo_do_relatorio(antigo, [], None, False)['rotinas_colunas']['do_mes'] is False


# ── 7. SLA dos avisos pelo QR: a conta dos avisos antigos fecha ───────────

SANEAR = '/api/v1/demandas/avisos-antigos'
PARCELAS = ('no_prazo', 'fora_do_prazo', 'estourados', 'em_aberto_no_prazo', 'nao_realizados',
            'sem_prazo', 'legado')


def _aviso_antigo(ponto_id, dias, tipo='sujo'):
    """Um aviso de antes de o aviso ganhar prazo e dono: em aberto, sem prazo
    e sem responsável, aberto há ``dias`` dias. Devolve o id."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    oid = _avisar_pelo_qr(ponto_id, tipo, datetime.utcnow() - timedelta(days=dias))
    oc = db.session.get(OcorrenciaPublica, oid)
    oc.prazo = oc.responsavel_id = None
    db.session.commit()
    return oid


def test_sla_fecha_a_conta_com_os_avisos_antigos(app_module, qr_do_sla):
    """O defeito: o aviso antigo encerrado como legado entrava nos
    "Recebidos" e em nenhuma coluna da tela — 7 recebidos com colunas que
    somavam 4. Agora o legado e o "sem prazo" têm a coluna deles, a tela
    escreve a conta, e os recebidos são SEMPRE a soma das seis parcelas."""
    from app import User, db
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import OcorrenciaPublica
    d, c = qr_do_sla, qr_do_sla['c']
    hoje = tempo.hoje()
    ontem_cedo = _as(hoje - timedelta(days=1), '08:00')
    with app_module.app.app_context():
        sup = db.session.get(User, d['sup_a'])
        ponto = d['pontos']['a1']

        def resolvido_em(minutos):
            oc = db.session.get(OcorrenciaPublica, _avisar_pelo_qr(ponto, 'sujo', ontem_cedo))
            ocorrencias.resolver(oc, sup, 'Feito.', ontem_cedo + timedelta(minutes=minutos))
        resolvido_em(10)                                     # no prazo (30 min)
        resolvido_em(90)                                     # fora do prazo
        _avisar_pelo_qr(ponto, 'sujo', ontem_cedo)           # estourado em aberto
        _avisar_pelo_qr(ponto, 'quebrado', datetime.utcnow())  # em aberto, no prazo (4 h)
        _aviso_antigo(ponto, 45)                             # vai virar legado
        _aviso_antigo(ponto, 8)                              # vai virar legado
        _aviso_antigo(ponto, 6)                              # recente demais: fica sem prazo
        db.session.commit()
    busca = f'?de={(hoje - timedelta(days=60)).isoformat()}&ate={hoje.isoformat()}'
    antes = {x['cliente_id']: x for x in ler(c, f'/api/v1/relatorios/sla{busca}')['clientes']}
    # Antes do saneamento os três antigos estão "sem prazo" (em aberto).
    total = antes[d['alfa']]['total']
    assert (total['recebidos'], total['sem_prazo'], total['sem_prazo_em_aberto'],
            total['legado']) == (7, 3, 3, 0)
    enviar(c, SANEAR, {'acao': 'legado', 'local': str(d['a1'])})
    j = ler(c, f'/api/v1/relatorios/sla{busca}')
    alfa = {x['cliente_id']: x for x in j['clientes']}[d['alfa']]
    total = alfa['total']
    assert [total[k] for k in PARCELAS] == [1, 1, 1, 1, 0, 1, 2] and total['recebidos'] == 7
    assert total['fechamento'] == (
        '7 recebidos = 1 resolvido no prazo + 1 resolvido fora do prazo + '
        '1 estourado em aberto + 1 em aberto no prazo + 0 não serão realizados + '
        '1 sem prazo + 2 legados')
    # O cumprimento não muda com o legado: 1 no prazo sobre 3 com resultado.
    assert (total['medidos'], total['pct'], total['fora_do_cumprimento']) == (3, '33,3%', 4)
    assert total['sem_prazo_em_aberto'] == 1
    # A conta fecha em TODAS as linhas: cada categoria, cada cliente e o geral.
    contas = [j['total']] + [x['total'] for x in j['clientes']] + [
        cat for x in j['clientes'] for cat in x['categorias']]
    assert len(contas) >= 4
    for conta in contas:
        assert conta['recebidos'] == sum(conta[k] for k in PARCELAS), conta
        assert conta['fora_do_cumprimento'] == conta['recebidos'] - conta['medidos']
    sujo = next(x for x in alfa['categorias'] if x['tipo'] == 'sujo')
    assert [sujo[k] for k in PARCELAS] == [1, 1, 1, 0, 0, 1, 2]
    # Quem pode sanear recebe o caminho para dar prazo ao que ficou sem.
    assert j['links']['sanear'] == '/novo/demandas/?tipo=publico'
    # A planilha traz a coluna do legado, e as parcelas dela também somam.
    from openpyxl import load_workbook
    r = c.get(f'/relatorios/sla/arquivo.xlsx{busca}')
    assert r.status_code == 200
    linhas = [list(x) for x in load_workbook(io.BytesIO(r.data))['Cumprimento do SLA']
              .iter_rows(values_only=True)]
    cab = linhas[0]
    assert cab[4:12] == ['Recebidos', 'Resolvidos no prazo', 'Resolvidos fora do prazo',
                         'Estourados em aberto', 'Em aberto no prazo', 'Não serão realizados',
                         'Sem prazo', 'Legado (encerrado sem atendimento)']
    com_numero = [x for x in linhas[1:] if isinstance(x[4], int)]
    assert com_numero and all(x[4] == sum(x[5:12]) for x in com_numero)


def test_legado_nunca_conta_como_estourado(app_module, qr_do_sla):
    """O legado não espera ninguém: mesmo com um prazo vencido gravado, não é
    "estourado em aberto" no SLA nem falha no indicador da nota — e quem só
    lê o relatório não recebe o caminho do saneamento."""
    from facilities.paineis import servico as paineis
    from facilities.rotas import sla
    from facilities.rotas.models import OcorrenciaPublica
    from app import db
    d = qr_do_sla
    agora = datetime.utcnow()
    conta = sla._conta_vazia()
    sla._somar(conta, 'legado', agora - timedelta(days=30), agora - timedelta(days=31), None,
               agora)
    sla._somar(conta, 'aberta', agora - timedelta(days=30), agora - timedelta(days=31), None,
               agora)
    conta = sla._fechar(conta)
    assert (conta['recebidos'], conta['legado'], conta['estourados'], conta['medidos']) == (
        2, 1, 1, 1)
    assert sla.fechamento(conta).startswith('2 recebidos = 0 resolvidos no prazo + ')
    with app_module.app.app_context():
        # Um legado com prazo vencido (um aviso com prazo, marcado à mão).
        oid = _avisar_pelo_qr(d['pontos']['a2'], 'sujo', agora - timedelta(days=2))
        oc = db.session.get(OcorrenciaPublica, oid)
        assert oc.prazo is not None and oc.prazo < agora
        oc.status = 'legado'
        db.session.commit()
        hoje = tempo.hoje()
        assert paineis._ocorrencias([d['a2']], hoje - timedelta(days=5), hoje, agora) == {}
    sup = fabrica.entrar(app_module, 'sup.alfa@trino.com')
    links = ler(sup, '/api/v1/relatorios/sla')['links']
    with app_module.app.app_context():
        from app import User
        from facilities.rotas import saneamento
        pode = saneamento.pode_sanear(db.session.get(User, d['sup_a']))
    assert (links['sanear'] is not None) is pode
