"""As correções do teste de estresse 2 (27/12/2026) — um bloco por item.

4. Relatório do mês: o agendador gera o dia de hoje E o de amanhã; a projeção
   contava amanhã de novo. Agora cada tarefa entra uma vez só, e a conta fecha
   na tela, no PDF e na planilha (previstas = apuradas + a vencer; total do
   mês = previstas + programadas).
3. Nota: com o período aberto e quase nada apurado, UMA tarefa vencida virava
   "0,0 · Crítica". A nota só aparece com o período fechado ou com a base
   mínima — no painel, no relatório, no portal e na integração. E o cartão de
   Chamados diz o que conta: chamados; os avisos do QR têm o cartão deles.
"""
import io
import uuid
from datetime import date, datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.fabrica import enviar, frases, ler
from tests.test_teste_estresse import (  # noqa: F401  (fixtures e auxiliares)
    MARCO, _as, _feita_no_prazo, _gerar, _mes_pela_metade, base, dois_clientes, rotina_do_mes,
    _avisar_pelo_qr, qr_do_sla, supervisao)


# ── 4. O relatório do mês não conta o dia de amanhã em dobro ──────────────

def test_relatorio_nao_conta_o_dia_de_amanha_em_dobro(app_module, rotina_do_mes):
    """O defeito: às 13:00 do dia 10 o agendador já tinha gerado as três
    tarefas do dia 11. Elas entravam em "a vencer" (estão no banco) e de novo
    em "programadas" (a projeção começava em amanhã): o dia 11 valia seis.
    Agora a projeção pula o que já tem tarefa gravada, e o que falta é igual
    com ou sem o dia de amanhã gerado."""
    from app import Client, db
    from facilities.relatorios import cliente as rel
    from facilities.telas.relatorios import corpo_do_relatorio
    with app_module.app.app_context():
        agora = _mes_pela_metade(rotina_do_mes['a1'])
        loc = db.session.get(Client, rotina_do_mes['a1'])
        antes = rel.dados(loc, MARCO, agora=agora)['andamento']['tarefas']
        assert (antes['a_vencer'], antes['programadas'], antes['faltam']) == (1, 60, 61)
        # O agendador faz isto a cada rodada (``rotas.servico.rodar``).
        assert len(_gerar(rotina_do_mes['a1'], date(2027, 3, 11))) == 3
        d = rel.dados(loc, MARCO, agora=agora)
        [r] = d['rotinas']
        # Na tabela: 12 no banco; as 3 de amanhã estão em "a vencer".
        assert (r['previstas'], r['a_vencer'], r['a_vencer_depois']) == (12, 4, 3)
        assert r['previstas'] == (r['no_prazo'] + r['com_atraso'] + r['nao_feitas']
                                  + r['vencidas'] + r['a_vencer'])
        t = d['andamento']['tarefas']
        assert (t['a_vencer'], t['a_vencer_hoje'], t['a_vencer_depois']) == (4, 1, 3)
        # De 12 a 31/03 são 20 dias; menos o feriado, 19 × 3 = 57. Antes: 60.
        assert t['programadas'] == 57
        # O que falta não mudou por o dia 11 ter sido gerado: 61, não 64.
        assert t['faltam'] == 61 == t['a_vencer'] + t['programadas']
        # Os totais fecham.
        assert t['previstas'] == 12 == r['previstas'] == t['apuradas'] + t['a_vencer']
        assert t['total_do_mes'] == 69 == t['previstas'] + t['programadas']
        # A projeção é a mesma de antes de gerar o dia 11 (67 de 69).
        assert d['andamento']['aderencia'] == {'no_ritmo': 75.0, 'melhor': 97.1}
        frase = corpo_do_relatorio(d, [], None, False)['andamento']['frases'][1]
        assert ('Ainda vão vencer: 1 de hoje, 3 já na agenda dos próximos dias e 57 '
                'programadas até o fim do mês') in frase
        assert 'Total previsto para o mês: 69 tarefas (8 + 4 + 57)' in frase


def test_relatorio_conta_o_dia_de_hoje_que_a_rotina_ainda_nao_gerou(app_module, rotina_do_mes):
    """O caso-limite do outro lado: às 07:30 a rotina ainda não passou e o dia
    de hoje não tem tarefa no banco — ele entra pela programação. Quando a
    rotina gera hoje e amanhã, o total do mês continua o mesmo."""
    from app import Client, db
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        loc = db.session.get(Client, rotina_do_mes['a1'])
        agora = _as(date(2027, 3, 10), '07:30')
        t = rel.dados(loc, MARCO, agora=agora)['andamento']['tarefas']
        # De 10 a 31/03: 22 dias, menos o feriado = 21 × 3.
        assert (t['apuradas'], t['a_vencer'], t['programadas'], t['total_do_mes']) == (0, 0, 63, 63)
        _gerar(loc.id, date(2027, 3, 10))
        _gerar(loc.id, date(2027, 3, 11))
        t = rel.dados(loc, MARCO, agora=agora)['andamento']['tarefas']
        assert (t['a_vencer_hoje'], t['a_vencer_depois'], t['programadas']) == (3, 3, 57)
        assert (t['faltam'], t['total_do_mes']) == (63, 63)


def test_ultimo_dia_do_mes_nao_projeta_o_mes_seguinte(app_module, rotina_do_mes):
    """No dia 31 o agendador gera o dia 1º do mês seguinte: ele não entra no
    relatório de março — nem como "a vencer", nem como "programada"."""
    from app import Client, db
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        loc = db.session.get(Client, rotina_do_mes['a1'])
        _gerar(loc.id, date(2027, 3, 31))
        _gerar(loc.id, date(2027, 4, 1))
        d = rel.dados(loc, MARCO, agora=_as(date(2027, 3, 31), '07:30'))
        t = d['andamento']['tarefas']
        assert d['andamento']['dias_restantes'] == 0
        assert (t['a_vencer'], t['a_vencer_depois'], t['programadas'], t['faltam']) == (3, 0, 0, 3)
        assert t['total_do_mes'] == 3 == d['rotinas'][0]['previstas']


def test_pdf_e_planilha_escrevem_a_mesma_conta_da_tela(app_module, rotina_do_mes):
    """A tela, o PDF e a planilha saem da MESMA frase: a conta sem dobro vale
    nas três. E o relatório congelado antes disto (sem as chaves novas) ainda
    abre, com o texto de antes."""
    from openpyxl import load_workbook
    from app import Client, db
    from facilities.relatorios import arquivos
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        agora = _mes_pela_metade(rotina_do_mes['a1'])
        _gerar(rotina_do_mes['a1'], date(2027, 3, 11))
        d = rel.dados(db.session.get(Client, rotina_do_mes['a1']), MARCO, agora=agora)
        esperado = rel.frases_do_andamento(d['andamento'])[1]
        assert '3 já na agenda dos próximos dias e 57 programadas' in esperado
        planilha = load_workbook(io.BytesIO(arquivos.excel(d)))
        celulas = [str(c.value) for ws in planilha for linha in ws.iter_rows() for c in linha
                   if c.value is not None]
        assert esperado in celulas
        # Na aba das rotinas, "Já na agenda" é o que está no banco (12) e
        # "Previstas no mês", o total do quadro (69) — teste de estresse 3.
        rotinas = planilha['Rotinas por ambiente']
        assert [c.value for c in rotinas[2]][:3] == ['Banheiro', 69, 12]
        assert arquivos.pdf(d, [], None)[:4] == b'%PDF'
        # Relatório liberado antes do teste de estresse 2: só as chaves antigas.
        antigo = {'apurado_ate': date(2027, 3, 10), 'dias_restantes': 21,
                  'tarefas': {'apuradas': 8, 'no_prazo': 6, 'vencidas': 1, 'a_vencer': 1,
                              'programadas': 60, 'faltam': 61},
                  'aderencia': {'no_ritmo': 75.0, 'melhor': 97.1},
                  'nota': {'no_ritmo': 75.0, 'melhor': 97.1}}
        frases = rel.frases_do_andamento(antigo)
        assert '1 de hoje e 60 programadas até o fim do mês' in frases[1]
        assert 'Total previsto' not in frases[1]
        assert 'aderência à rota de 75,0%' in frases[2]


# ── 3. Nota sem base não é nota ───────────────────────────────────────────

def test_uma_tarefa_vencida_nao_vira_nota_zero_critica(app_module, rotina_do_mes):
    """O defeito: o local que começou hoje, com UMA tarefa vencida (08:00, já
    são 08:45) e duas a vencer, aparecia com "0,0 · Crítica". Agora fica sem
    nota e sem faixa, dizendo o que foi apurado; a conta fica em
    ``nota_parcial``, para conferir."""
    from app import Client, db
    from facilities.paineis import servico as notas
    from facilities.relatorios import cliente as rel
    from facilities.telas import portal as tela_do_portal
    from facilities.telas.relatorios import corpo_do_relatorio
    with app_module.app.app_context():
        dia = date(2027, 3, 10)
        _gerar(rotina_do_mes['a1'], dia)
        agora = _as(dia, '08:45')
        loc = db.session.get(Client, rotina_do_mes['a1'])
        linha = notas.nota_do_local(loc, MARCO, date(2027, 3, 31), agora)
        assert linha['nota'] is None and linha['faixa'] is None
        assert linha['situacao'] == 'base_insuficiente'
        assert (linha['base'], linha['nota_parcial']) == (1, 0.0)
        assert linha['indicadores']['aderencia'] == {'bom': 0, 'base': 1, 'pct': 0.0}
        sem = notas.sem_nota(linha, 'no mês')
        assert sem['situacao'] == 'base_insuficiente'
        assert sem['texto'] == 'sem nota ainda: base pequena'
        assert sem['detalhe'] == (
            'Só 1 item apurado no mês (aderência à rota: 0 de 1). A nota aparece com pelo '
            'menos 5 itens apurados ou quando o período fechar: com tão pouco, um item só '
            'decidiria a nota.')
        # O painel não põe o local entre os críticos.
        resumo = notas.resumo([linha])
        assert resumo['faixas'] == {'critica': 0, 'atencao': 0, 'boa': 0}
        assert (resumo['media'], resumo['sem_dado'], resumo['base_insuficiente']) == (None, 1, 1)
        # No relatório: sem nota, sem "0,0 no ritmo de hoje" na projeção.
        d = rel.dados(loc, MARCO, agora=agora)
        corpo = corpo_do_relatorio(d, [], None, False)
        assert corpo['nota'] is None and corpo['sem_nota'] == sem
        projecao = corpo['andamento']['frases'][2]
        assert projecao.startswith('Projeção do fechamento: ainda há pouco apurado')
        assert '0,0' not in projecao and '5 itens apurados' in projecao
        # No portal do cliente, a mesma régua (é a mesma função).
        assert tela_do_portal._nota(linha, notas.FAIXAS) is None
        assert tela_do_portal._sem_nota(linha)['situacao'] == 'base_insuficiente'


def test_nota_aparece_com_a_base_minima_ou_com_o_periodo_fechado(app_module, rotina_do_mes):
    """Os dois lados da régua. Período aberto: com 4 itens apurados não há
    nota; com 5, há (e pode ser crítica — agora com base). Período fechado: a
    nota é o resultado final, qualquer que seja a base."""
    from app import Client, db
    from facilities.paineis import servico as notas
    with app_module.app.app_context():
        loc = db.session.get(Client, rotina_do_mes['a1'])
        ate = date(2027, 3, 31)
        _gerar(loc.id, date(2027, 3, 8))
        _gerar(loc.id, date(2027, 3, 9))
        # Dia 9, 08:45: as três do dia 8 e a das 08:00 do dia 9 venceram = 4.
        com_4 = notas.nota_do_local(loc, MARCO, ate, _as(date(2027, 3, 9), '08:45'))
        assert (com_4['base'], com_4['nota'], com_4['situacao']) == (4, None, 'base_insuficiente')
        # Dia 9, 12:45: mais a das 12:00 = 5 (a base mínima).
        assert notas.BASE_MINIMA == 5
        com_5 = notas.nota_do_local(loc, MARCO, ate, _as(date(2027, 3, 9), '12:45'))
        assert (com_5['base'], com_5['nota'], com_5['faixa']) == (5, 0.0, 'critica')
        assert com_5['situacao'] == 'com_nota' and notas.sem_nota(com_5) is None
        # O período que já fechou mostra a nota mesmo com base pequena: é o
        # resultado dele. De 8 a 8/03, visto no dia 9 às 08:45: 3 itens.
        fechado = notas.nota_do_local(loc, date(2027, 3, 8), date(2027, 3, 8),
                                      _as(date(2027, 3, 9), '08:45'))
        assert (fechado['base'], fechado['nota'], fechado['situacao']) == (3, 0.0, 'com_nota')
        # O mesmo dia 8, ainda aberto (visto às 16:45 do próprio dia): sem nota.
        aberto = notas.nota_do_local(loc, date(2027, 3, 8), date(2027, 3, 8),
                                     _as(date(2027, 3, 8), '16:45'))
        assert (aberto['base'], aberto['nota'], aberto['situacao']) == (3, None,
                                                                       'base_insuficiente')
        # A integração leva a situação e a base junto da nota vazia.
        from facilities.integracao import servico as integracao
        [n] = integracao.dados_nota([loc], MARCO, ate, _as(date(2027, 3, 9), '08:45'))
        assert (n['nota'], n['faixa'], n['situacao'], n['base']) == (None, None,
                                                                    'base_insuficiente', 4)


def _cliente_do_portal(app_module, contratante_id):
    """Uma conta do portal do cliente, já logada (com a segunda etapa). O
    conftest desliga o portal de novo ao fim do teste."""
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    email = f'portal.{uuid.uuid4().hex[:6]}@cliente.com'
    with app_module.app.app_context():
        uid = fabrica.cliente(app_module, email, contratante_id)
    return uid, fabrica.entrar_com_codigo(app_module, email)


def _uma_vencida_hoje(local_id):
    """As três tarefas de hoje (relógio de verdade): uma venceu há duas horas,
    as outras duas ainda vão vencer."""
    from app import db
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import TarefaDia
    hoje = tempo.hoje()
    rotas.gerar(hoje, client_ids=[local_id], agora_utc=tempo.para_utc(hoje, datetime.min.time()))
    db.session.flush()
    agora = datetime.utcnow()
    ts = TarefaDia.query.filter_by(client_id=local_id, data=hoje).order_by(TarefaDia.id).all()
    assert len(ts) == 3
    for t, horas in zip(ts, (-2, 2, 3)):
        t.previsto_para = agora + timedelta(hours=horas)
        t.fim_do_turno = agora + timedelta(hours=6)
    db.session.commit()


def test_painel_e_portal_nao_mostram_a_nota_sem_base(app_module, rotina_do_mes):
    """Pelas telas (o relógio é o de verdade): no painel da gestão e no portal
    do cliente, o local com uma tarefa vencida hoje aparece "sem nota ainda:
    base pequena" — e não entra na conta dos críticos."""
    from app import Client, db
    r = rotina_do_mes
    with app_module.app.app_context():
        _uma_vencida_hoje(r['a1'])
        nome = db.session.get(Client, r['a1']).name
    _uid, cli = _cliente_do_portal(app_module, r['alfa'])
    painel = ler(r['c'], '/api/v1/painel')
    linha = next(x for x in painel['linhas'] if x['local_id'] == r['a1'])
    assert linha['nota'] is None and linha['faixa'] is None
    assert linha['sem_nota']['situacao'] == 'base_insuficiente'
    assert 'Só 1 item apurado no período (aderência à rota: 0 de 1)' in linha['sem_nota']['detalhe']
    assert painel['base_minima'] == 5 and painel['resumo']['base_insuficiente'] >= 1
    # O indicador continua à vista, com a base dele: "0 de 1".
    assert linha['indicadores'][0] == {'pct': '0,0%', 'base': '0 de 1'}
    portal = ler(cli, '/api/v1/cliente/')
    do_local = next(x for x in portal['linhas'] if x['nome'] == nome)
    assert do_local['nota'] is None
    assert do_local['sem_nota']['situacao'] == 'base_insuficiente'
    assert do_local['sem_nota']['texto'] == 'sem nota ainda: base pequena'
    # Na tela do local, no portal: a mesma resposta.
    no_local = ler(cli, f"/api/v1/cliente/locais/{r['a1']}")
    assert no_local['nota'] is None
    assert no_local['sem_nota']['situacao'] == 'base_insuficiente'


def test_cartao_de_chamados_separa_o_chamado_do_aviso_do_qr(app_module, rotina_do_mes):
    """O defeito: o cartão "em aberto" de Chamados contava só chamados, com os
    avisos do público pelo QR em aberto listados logo abaixo — o número não
    batia com a tela. Agora o cartão diz "chamados em aberto" (na tela) e os
    avisos têm o número deles; no portal, a linha do local conta os dois."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    r = rotina_do_mes
    antes = ler(r['c'], f"/api/v1/chamados/?client_id={r['a1']}")['numeros']
    assert (antes['em_aberto'], antes['avisos_qr'], antes['avisos_qr_atrasados']) == (0, 0, 0)
    with app_module.app.app_context():
        ponto = PontoInspecao.query.filter_by(client_id=r['a1']).first()
        ocorrencias.abrir(ponto, 'sujo', 'piso molhado')
        velho = ocorrencias.abrir(ponto, 'lixo', 'lixeira cheia')
        velho.prazo = datetime.utcnow() - timedelta(hours=1)      # já fora do prazo
        db.session.commit()
    _uid, cli = _cliente_do_portal(app_module, r['alfa'])
    tela = ler(r['c'], f"/api/v1/chamados/?client_id={r['a1']}")
    n = tela['numeros']
    assert (n['em_aberto'], n['avisos_qr'], n['avisos_qr_atrasados']) == (0, 2, 1)
    assert len(tela['avisos_do_qr']) == 2
    # O número do cartão não muda com a visão da lista (como os outros).
    so_atrasados = ler(r['c'], f"/api/v1/chamados/?client_id={r['a1']}&visao=atrasados")
    assert so_atrasados['numeros']['avisos_qr'] == 2 and len(so_atrasados['avisos_do_qr']) == 1
    portal = ler(cli, '/api/v1/cliente/')
    do_local = next(x for x in portal['linhas'] if x['id'] == r['a1'])
    assert (do_local['abertos'], do_local['avisos_qr']) == (0, 2)


# ── 1. O checklist da área: os 6 modelos, a inferência e o alerta ─────────

CENTROS = '/api/v1/cadastros/centros'
PADRAO = ' — padrão Trino'


@pytest.mark.parametrize('nome, ambiente, setor, modelo, origem', [
    # O nome diz o tipo: vale ele, mesmo com outro tipo no ambiente e no setor.
    ('Banheiro', 'Doca 3', 'Operação', 'Limpeza de banheiro', 'nome'),
    # O nome não diz: vale o ambiente.
    ('Porta lateral', 'Doca 3', 'Administrativo', 'Piso operacional, docas e armazém',
     'ambiente'),
    ('Ponto 2', 'Copa do 2º andar', 'Geral', 'Limpeza de copa e cozinha', 'ambiente'),
    # Nem o nome nem o ambiente dizem: vale o setor.
    ('Ponto 1', 'Térreo', 'Vestiários', 'Limpeza de vestiário', 'setor'),
    ('Ponto 3', 'Bloco B', 'Área externa', 'Área externa e calçada', 'setor'),
    # Nenhum dos três diz: não há modelo inferido (e a área alerta).
    ('Ponto 7', 'Bloco B', 'Geral', None, None),
])
def test_modelo_da_area_sai_do_nome_do_ambiente_ou_do_setor(nome, ambiente, setor, modelo,
                                                           origem):
    from facilities.cadastros import centros
    esperado = modelo + PADRAO if modelo else None
    assert centros.inferir_modelo(nome, ambiente, setor) == (esperado, origem)
    # Sem pista nenhuma, o sugerido continua sendo o de recepção e escritório.
    assert centros.nome_sugerido(nome, ambiente, setor) == (
        esperado or 'Limpeza de recepção e escritório' + PADRAO)


def _area(tela, nome):
    return next(a for a in tela['areas'] if a['nome'] == nome)


def test_tela_de_areas_lista_os_modelos_da_biblioteca_e_deixa_trocar(app_module, dois_clientes):
    """O defeito: a área sem palavra-chave ("Ponto 7") nascia com o checklist
    de recepção, e a lista da área só tinha as cópias que o centro já possuía
    — uma só: não havia para o que trocar. Agora a lista traz também os
    modelos da biblioteca; escolher um copia para o centro e troca."""
    from facilities.rotas.biblioteca_pronta import MODELOS
    d = dois_clientes
    c, cid = d['c'], d['a1']
    j = enviar(c, f'{CENTROS}/{cid}/areas', {'areas': 'Ponto 7'})
    assert frases(j) == ['1 área cadastrada, com o seu QR e o seu checklist.']
    tela = ler(c, f'{CENTROS}/{cid}')
    area = _area(tela, 'Ponto 7')
    # O centro só tem a cópia de recepção; os outros cinco vêm da biblioteca.
    assert [m['nome'] for m in tela['checklists']] == ['Limpeza de recepção e escritório' + PADRAO]
    assert area['checklist'] == 'Limpeza de recepção e escritório' + PADRAO
    todos = [m['nome'] for m in MODELOS]
    assert len(todos) == 6
    assert sorted([m['nome'] for m in tela['biblioteca']] + [m['nome'] for m in tela['checklists']]
                  ) == sorted(todos)
    assert len(tela['biblioteca']) == 5
    # A área sem pista avisa que ficou com o de recepção por falta dela.
    assert area['sugerido'] is None
    assert area['alerta']['tipo'] == 'sem_palavra'
    assert 'não dizem o tipo desta área' in area['alerta']['texto']
    assert area['trocar_para'] is None
    # Trocar para um modelo da biblioteca: copia para o centro e troca.
    piso = next(m for m in tela['biblioteca'] if m['nome'].startswith('Piso operacional'))
    j = enviar(c, f"{CENTROS}/{cid}/areas/{area['id']}/checklist", {'checklist_id': piso['id']})
    assert frases(j) == ['Ponto 7: checklist "Piso operacional, docas e armazém — padrão Trino". '
                         'Vale para as linhas de rota desta área daqui em diante.']
    tela = ler(c, f'{CENTROS}/{cid}')
    area = _area(tela, 'Ponto 7')
    assert area['checklist'] == 'Piso operacional, docas e armazém' + PADRAO
    assert area['alerta'] is None           # a gestão escolheu: sem alerta
    # A cópia agora é do centro: sai da lista da biblioteca e entra na dele.
    assert len(tela['biblioteca']) == 4 and len(tela['checklists']) == 2
    assert area['checklist_id'] in {m['id'] for m in tela['checklists']}
    # Escolher de novo o mesmo modelo da biblioteca reaproveita a cópia.
    enviar(c, f"{CENTROS}/{cid}/areas/{area['id']}/checklist", {'checklist_id': piso['id']})
    assert len(ler(c, f'{CENTROS}/{cid}')['checklists']) == 2
    # O que não é checklist do centro nem modelo da biblioteca é recusado.
    j = enviar(c, f"{CENTROS}/{cid}/areas/{area['id']}/checklist", {'checklist_id': '999999'},
               status=400)
    assert j['error'] == ('Escolha um checklist publicado desta operação ou um modelo '
                          'da biblioteca.')


def test_checklist_incompativel_com_a_area_alerta_e_troca_com_um_toque(app_module,
                                                                      dois_clientes):
    """A área "Doca 3" com o checklist de recepção (trocado à mão, ou herdado
    de antes): a tela alerta, diz qual é o do tipo dela e troca com um toque."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    d = dois_clientes
    c, cid = d['c'], d['a1']
    enviar(c, f'{CENTROS}/{cid}/areas', {'areas': 'Doca 3\nRecepção'})
    tela = ler(c, f'{CENTROS}/{cid}')
    doca, recepcao = _area(tela, 'Doca 3'), _area(tela, 'Recepção')
    # Cada uma nasceu com o do tipo dela: sem alerta.
    assert doca['checklist'].startswith('Piso operacional') and doca['alerta'] is None
    assert doca['sugerido'].startswith('Piso operacional')
    assert doca['sugerido_por'] == 'pelo nome da área'
    assert recepcao['alerta'] is None
    # A doca fica com o de recepção.
    with app_module.app.app_context():
        db.session.get(PontoInspecao, doca['id']).checklist_id = recepcao['checklist_id']
        db.session.commit()
    doca = _area(ler(c, f'{CENTROS}/{cid}'), 'Doca 3')
    assert doca['alerta'] == {
        'tipo': 'incompativel',
        'texto': 'O checklist atual é o de "Limpeza de recepção e escritório", mas pelo nome '
                 'da área esta área pede o de "Piso operacional, docas e armazém". Confira e '
                 'troque se for o caso.'}
    # "Usar o sugerido" manda a cópia que o centro já tem do modelo certo.
    assert doca['trocar_para'] is not None
    enviar(c, f"{CENTROS}/{cid}/areas/{doca['id']}/checklist",
           {'checklist_id': doca['trocar_para']})
    doca = _area(ler(c, f'{CENTROS}/{cid}'), 'Doca 3')
    assert doca['checklist'].startswith('Piso operacional') and doca['alerta'] is None


def test_area_do_modo_avancado_e_inferida_pelo_ambiente_e_pelo_setor(app_module, dois_clientes):
    """No modo avançado o ponto tem ambiente e setor de verdade: "Porta
    lateral" no ambiente "Doca 3" pede o checklist de piso operacional; sem
    checklist, a tela diz e oferece o da biblioteca."""
    from app import Client, db
    from facilities.cadastros import centros
    from facilities.cadastros import servico as cad
    d = dois_clientes
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a1'])
        setor = cad.salvar_setor(loc, None, {'nome': 'Administrativo'}, None)
        amb = cad.salvar_ambiente(loc, None, {'nome': 'Doca 3', 'setor_id': setor.id}, None)
        ponto = cad.salvar_ponto(loc, None, {'nome': 'Porta lateral', 'ambiente_id': amb.id},
                                 None)
        db.session.commit()
        sit = centros.situacao_do_checklist(ponto)
        assert sit['sugerido'] == 'Piso operacional, docas e armazém' + PADRAO
        assert sit['origem'] == 'ambiente' and sit['alerta']['tipo'] == 'sem_checklist'
        pid = ponto.id
    area = _area(ler(d['c'], f"{CENTROS}/{d['a1']}"), 'Porta lateral')
    assert area['sugerido_por'] == 'pelo ambiente'
    assert area['alerta']['tipo'] == 'sem_checklist' and area['trocar_para'] is not None
    enviar(d['c'], f"{CENTROS}/{d['a1']}/areas/{pid}/checklist",
           {'checklist_id': area['trocar_para']})
    area = _area(ler(d['c'], f"{CENTROS}/{d['a1']}"), 'Porta lateral')
    assert area['checklist'].startswith('Piso operacional') and area['alerta'] is None


def test_trocar_o_checklist_da_area_acerta_a_rota_ja_montada(app_module, dois_clientes):
    """O defeito: a troca só valia "para as linhas de rota que você incluir
    daqui em diante" — a rota já montada com o checklist errado continuava
    com ele. Agora as linhas da área passam para o checklist novo e as
    tarefas que ainda não começaram são refeitas; o que já foi feito fica."""
    from app import db
    from facilities.rotas.models import RotaItem, TarefaDia
    d = dois_clientes
    c, cid = d['c'], d['a1']
    enviar(c, f'{CENTROS}/{cid}/areas', {'areas': 'Ponto 9'})
    j = enviar(c, f'{CENTROS}/{cid}/rotas', {
        'nome': 'Ronda', 'turno': '1º Turno', 'hora_inicio': '00:00', 'hora_fim': '23:59',
        'tolerancia_min': '20', 'dias_semana': ['1', '2', '3', '4', '5', '6', '7']})
    rid = int(j['destino'].rsplit('/', 1)[1])
    tela = ler(c, f'{CENTROS}/{cid}')
    area = _area(tela, 'Ponto 9')
    enviar(c, f'{CENTROS}/{cid}/rotas/{rid}/linhas', {'hora': '23:50', 'area': str(area['id'])})
    with app_module.app.app_context():
        item = RotaItem.query.filter_by(rota_id=rid, ponto_id=area['id']).one()
        assert item.modelo_id == area['checklist_id']
    banheiro = next(m for m in tela['biblioteca'] if m['nome'].startswith('Limpeza de banheiro'))
    j = enviar(c, f"{CENTROS}/{cid}/areas/{area['id']}/checklist",
               {'checklist_id': banheiro['id']})
    assert frases(j) == ['Ponto 9: checklist "Limpeza de banheiro — padrão Trino". 1 linha '
                         'de rota desta área passou para ele; as tarefas que ainda não '
                         'começaram já saem com o checklist novo.']
    novo = _area(ler(c, f'{CENTROS}/{cid}'), 'Ponto 9')['checklist_id']
    assert novo != area['checklist_id']
    with app_module.app.app_context():
        item = RotaItem.query.filter_by(rota_id=rid, ponto_id=area['id']).one()
        assert item.modelo_id == novo
        # As tarefas em aberto da área usam a versão do checklist novo.
        abertas = TarefaDia.query.filter_by(rota_id=rid, ponto_id=area['id'],
                                            status='prevista').all()
        from facilities.rotas.models import ChecklistModelo
        versao = db.session.get(ChecklistModelo, novo).versao_atual.id
        assert all(t.versao_id == versao for t in abertas)
    linhas = ler(c, f'{CENTROS}/{cid}/rotas/{rid}')['linhas']
    assert [(x['hora'], x['checklist']) for x in linhas] == [
        ('23:50', 'Limpeza de banheiro — padrão Trino')]


# ── 2. O gestor do portal: ligado ao local, na equipe e na conta ──────────

CADASTROS = '/api/v1/cadastros'
EQUIPE_DE_HOJE = '/api/v1/campo/equipe'


def _local_da_equipe_de_hoje(tela, local_id):
    for cliente in tela['clientes']:
        for loc in cliente['locais']:
            if loc['id'] == local_id:
                return loc
    return None


def test_gestor_do_portal_fica_ligado_ao_local_e_entra_na_equipe_e_na_conta(app_module,
                                                                           dois_clientes):
    """O defeito: o convite do gestor do portal jogava fora os locais
    marcados — a pessoa não era de local nenhum, ficava fora da conta de
    pessoas do local e da equipe do supervisor. Agora o convite liga o gestor
    aos locais marcados (os do cliente dele), ele aparece como "Contato do
    cliente" e entra na conta. O que ele vê no portal não muda."""
    from app import Client, User, db
    from facilities.core import hierarquia
    from facilities.rotas import servico as rotas
    from facilities.rotas import sla
    d, s = dois_clientes, dois_clientes['sufixo']
    c = d['c']
    antes = ler(c, f"{CADASTROS}/novo-contrato/{d['a1']}/equipe")['andamento']
    assert antes['contatos'] == 0
    email = f'gestora.{s}@cliente.com'
    # O convite sai da tela de equipe do 1º armazém do Alfa, com um local do
    # Alfa e (por engano) um do Beta marcados.
    enviar(c, f"{CADASTROS}/novo-contrato/{d['a1']}/equipe", {
        'nome': 'Glória Gestora', 'email': email, 'role': 'cliente',
        'cliente_id': str(d['alfa']), 'locais': [str(d['a1']), str(d['b1'])]})
    with app_module.app.app_context():
        u = User.por_email(email)
        # Ligada só ao local do cliente dela: o do Beta não entra.
        assert u.role == 'cliente' and u.cliente_id == d['alfa']
        assert [x.id for x in u.clients] == [d['a1']]
        # O portal continua mostrando todos os locais ativos do cliente.
        assert hierarquia.carteira(u) == {d['a1'], d['a2']}
        # E o vínculo não a põe no trabalho interno: não é escalável na rota
        # nem assume aviso do público do local.
        assert u.id not in {p.id for p in rotas.pessoas_escalaveis(d['a1'])}
        assert sla.quem_assume(d['a1']) != u.id
        uid = u.id
    # Na equipe do local ligado: "Contato do cliente", com o local, e na conta.
    tela = ler(c, f"{CADASTROS}/novo-contrato/{d['a1']}/equipe")
    contato = next(x for x in tela['equipe'] if x['id'] == uid)
    assert contato['perfil'] == 'Contato do cliente' and contato['pendente'] is True
    assert contato['locais_nomes'] == [f'Alfa Armazém 1 {s}']
    assert contato['portal'] == f'Alfa {s}'
    assert tela['andamento']['contatos'] == 1
    assert tela['andamento']['equipe'] == antes['equipe'] + 1
    # A lista de convites diz o cliente e de onde ela é o contato.
    convites = ler(c, f'{CADASTROS}/convites')['convites']
    assert next(x for x in convites if x['email'] == email)['onde'] == (
        f'Alfa {s} (contato de Alfa Armazém 1 {s})')
    # No outro local do mesmo cliente ela não é o contato (o vínculo manda).
    outra = ler(c, f"{CADASTROS}/novo-contrato/{d['a2']}/equipe")
    assert uid not in {x['id'] for x in outra['equipe']}
    assert outra['andamento']['contatos'] == 0
    # A lista de clientes mostra a mesma conta.
    lista = ler(c, f'{CADASTROS}/novo-contrato')
    locais = {loc['id']: loc for cli in lista['clientes'] for loc in cli['locais']}
    assert locais[d['a1']]['andamento']['contatos'] == 1
    assert locais[d['a1']]['andamento']['equipe'] == tela['andamento']['equipe']
    # A conta do portal de ANTES do vínculo (sem local marcado) é o contato
    # de todos os locais do cliente.
    with app_module.app.app_context():
        antiga = fabrica.cliente(app_module, f'antiga.{s}@cliente.com', d['alfa'])
        db.session.get(User, antiga).name = 'Antônio Antigo'
        db.session.commit()
    for cid in (d['a1'], d['a2']):
        tela = ler(c, f'{CADASTROS}/novo-contrato/{cid}/equipe')
        assert antiga in {x['id'] for x in tela['equipe']}
    assert ler(c, f"{CADASTROS}/novo-contrato/{d['a2']}/equipe")['andamento']['contatos'] == 1
    # E nenhuma das duas aparece no cliente Beta.
    beta = ler(c, f"{CADASTROS}/novo-contrato/{d['b1']}/equipe")
    assert not {uid, antiga} & {x['id'] for x in beta['equipe']}
    # O supervisor do local vê as duas na equipe de hoje, como contatos.
    cs = fabrica.entrar(app_module, 'sup.alfa@trino.com')
    loc = _local_da_equipe_de_hoje(ler(cs, EQUIPE_DE_HOJE), d['a1'])
    assert loc is not None
    contatos = [(t['nome'], t['papel'], t['tipo']) for t in loc['tambem'] if t['tipo'] == 'contato']
    assert contatos == [('Antônio Antigo', 'Contato do cliente', 'contato'),
                        ('Glória Gestora', 'Contato do cliente', 'contato')]
    # O convite pendente é dito na linha.
    assert 'convite ainda não aceito' in next(
        t['detalhe'] for t in loc['tambem'] if t['nome'] == 'Glória Gestora')
    with app_module.app.app_context():
        assert db.session.get(Client, d['a1']).is_active


# ── 5. O encarregado vê a equipe de hoje e aparece nela sem rota ──────────

def test_encarregado_ve_a_equipe_de_hoje_e_aparece_nela_sem_rota(app_module, dois_clientes):
    """Os defeitos: o encarregado não abria a "Equipe de hoje" (403) e, sem
    rota nem posto, não aparecia na equipe do supervisor. Agora ele abre a
    mesma tela, nos locais da carteira dele (os dele e os de quem responde a
    ele), só para ver; e aparece na equipe do local mesmo sem rota."""
    from app import User, db
    from facilities.equipes.models import Presenca
    d, s = dois_clientes, dois_clientes['sufixo']
    with app_module.app.app_context():
        enc = fabrica.pessoa(app_module, f'enc.{s}@trino.com', 'encarregado', locais=[d['a1']],
                             nome='Ênio Encarregado')
        asg = fabrica.pessoa(app_module, f'asg.{s}@trino.com', 'asg', locais=[d['a2']],
                             nome='Ada Auxiliar')
        db.session.get(User, enc).superior_id = d['sup_a']
        db.session.get(User, asg).superior_id = enc
        db.session.commit()
    ce = fabrica.entrar(app_module, f'enc.{s}@trino.com')
    # A página e a leitura abrem para o encarregado.
    assert ce.get('/novo/app/equipe').status_code == 200
    tela = ler(ce, EQUIPE_DE_HOJE)
    assert tela['pode_lancar'] is False
    # O escopo é a cadeia dele: o local dele e o da ASG que responde a ele.
    # O local do Beta (de outro supervisor) não aparece.
    vistos = {loc['id'] for cli in tela['clientes'] for loc in cli['locais']}
    nomes_sem_nada = {n for cli in tela['clientes'] for n in cli['sem_nada']}
    assert d['a1'] in vistos
    assert d['a2'] in vistos or f'Alfa Armazém 2 {s}' in nomes_sem_nada
    assert d['b1'] not in vistos and f'Beta Loja 1 {s}' not in nomes_sem_nada
    # Ele mesmo aparece na equipe do local, sem rota nem posto.
    loc = _local_da_equipe_de_hoje(tela, d['a1'])
    assert [(t['nome'], t['papel'], t['detalhe']) for t in loc['tambem']
            if t['tipo'] == 'encarregado'] == [
        ('Ênio Encarregado', 'Encarregado', 'sem rota nem posto neste dia')]
    # O início do aplicativo oferece a equipe ao encarregado, só para ver.
    inicio = ler(ce, '/api/v1/campo/inicio')
    assert inicio['equipe'] == '/novo/app/equipe' and inicio['equipe_so_ver'] is True
    # O supervisor do local também vê o encarregado sem rota na equipe.
    cs = fabrica.entrar(app_module, 'sup.alfa@trino.com')
    tela_sup = ler(cs, EQUIPE_DE_HOJE)
    assert tela_sup['pode_lancar'] is True
    loc = _local_da_equipe_de_hoje(tela_sup, d['a1'])
    assert 'Ênio Encarregado' in [t['nome'] for t in loc['tambem']]
    inicio = ler(cs, '/api/v1/campo/inicio')
    assert inicio['equipe'] and inicio['equipe_so_ver'] is False
    # Lançar a presença continua com o supervisor e a gestão: o envio do
    # encarregado é recusado e nada é gravado.
    with app_module.app.app_context():
        antes = Presenca.query.count()
    r = ce.post(f'{EQUIPE_DE_HOJE}/presenca', data={'escala_id': '1', 'situacao': 'veio',
                                                   'data': tempo.hoje().isoformat()})
    assert r.status_code == 403
    with app_module.app.app_context():
        assert Presenca.query.count() == antes
    # A ASG continua sem a tela da equipe.
    ca = fabrica.entrar(app_module, f'asg.{s}@trino.com')
    assert ca.get(EQUIPE_DE_HOJE).status_code == 403
    assert ca.get('/novo/app/equipe').status_code == 403
    assert ler(ca, '/api/v1/campo/inicio')['equipe'] is None


def test_encarregado_escalado_na_rota_nao_aparece_duas_vezes(app_module, supervisao):
    """Quem já está na escala do dia (pela rota) fica na linha dela — não
    entra de novo em "Também neste local"; o encarregado do mesmo local sem
    rota entra."""
    d = supervisao
    tela = ler(d['cs'], EQUIPE_DE_HOJE)
    loc = _local_da_equipe_de_hoje(tela, d['a1'])
    assert 'Ana da Rota' in [x['funcionario'] for x in loc['linhas']]
    tambem = [t['nome'] for t in loc['tambem'] if t['tipo'] == 'encarregado']
    assert 'Ana da Rota' not in tambem and 'Carla Reserva' in tambem
    # A Ana (encarregada, escalada na rota) também abre a equipe do local dela.
    ca = fabrica.entrar(app_module, 'ana.estresse@trino.com')
    tela = ler(ca, EQUIPE_DE_HOJE)
    assert tela['pode_lancar'] is False
    assert 'Ana da Rota' in [x['funcionario'] for x in
                             _local_da_equipe_de_hoje(tela, d['a1'])['linhas']]


# ── 6. Os avisos antigos do QR, sem prazo e sem dono: a ação em massa ─────

DEMANDAS = '/api/v1/demandas/'
SANEAR = '/api/v1/demandas/avisos-antigos'


def _aviso_antigo(ponto_id, dias, tipo='sujo', texto='piso molhado'):
    """Um aviso como os de antes de o aviso ganhar prazo e dono: em aberto,
    sem prazo e sem responsável, aberto há ``dias`` dias. Devolve o id."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    oid = _avisar_pelo_qr(ponto_id, tipo, datetime.utcnow() - timedelta(days=dias), texto)
    oc = db.session.get(OcorrenciaPublica, oid)
    oc.prazo = oc.responsavel_id = None
    db.session.commit()
    return oid


def _saneamento(c, local_id):
    return ler(c, f'{DEMANDAS}?local={local_id}&tipo=publico')['saneamento']


def test_avisos_antigos_do_qr_ganham_responsavel_e_prazo_em_massa(app_module, qr_do_sla):
    """O defeito: avisos do QR em aberto sem prazo e sem responsável ficavam
    na fila sem ninguém cobrado, e só dava para tratar um a um. Agora as
    Demandas contam quantos são e dão responsável (quem assume o local) e
    prazo a todos de uma vez — com UM aviso no sino para cada responsável."""
    from app import db
    from facilities.core.models import Notification
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import OcorrenciaPublica
    from facilities.rotas.saneamento import TIPO_DO_AVISO
    d, c = qr_do_sla, qr_do_sla['c']
    with app_module.app.app_context():
        antigos = [_aviso_antigo(d['pontos']['a1'], 30), _aviso_antigo(d['pontos']['a1'], 10),
                   _aviso_antigo(d['pontos']['a1'], 1)]
        do_beta = _aviso_antigo(d['pontos']['b1'], 40)
        # Fora do saneamento: o aviso de hoje (já nasce com prazo e dono) e o
        # antigo que alguém já pegou (em atendimento).
        de_hoje = _avisar_pelo_qr(d['pontos']['a1'], 'sujo', datetime.utcnow())
        pego = _aviso_antigo(d['pontos']['a1'], 20)
        ocorrencias.atender(db.session.get(OcorrenciaPublica, pego),
                            db.session.get(__import__('app').User, d['sup_a']))
        db.session.commit()
        fotos = {oid: (o.criada_em, o.texto, o.token) for oid in antigos
                 for o in [db.session.get(OcorrenciaPublica, oid)]}
        prazo_de_hoje = db.session.get(OcorrenciaPublica, de_hoje).prazo
        sinos_antes = Notification.query.filter_by(notification_type=TIPO_DO_AVISO).count()
    s = _saneamento(c, d['a1'])
    assert (s['total'], s['antigos'], s['legados']) == (3, 2, 0)
    assert s['mais_antigo'] == tempo.fmt(datetime.utcnow() - timedelta(days=30), '%d/%m/%Y')
    assert (s['dias_para_legado'], s['prazo_padrao_dias']) == (7, 3)
    # A ação em massa, no local do filtro, com 2 dias de prazo.
    antes = datetime.utcnow()
    j = enviar(c, SANEAR, {'acao': 'prazo', 'dias': '2', 'local': str(d['a1'])})
    assert j['destino'] == f"/novo/demandas/?tipo=publico&local={d['a1']}"
    frase = frases(j)[0]
    assert frase.startswith('3 avisos do QR agora têm responsável e prazo até ')
    assert frase.endswith('(1 pessoa avisada no sino).')
    with app_module.app.app_context():
        for oid in antigos:
            o = db.session.get(OcorrenciaPublica, oid)
            assert o.responsavel_id == d['sup_a'] and o.status == 'aberta'
            assert antes + timedelta(days=2) <= o.prazo <= datetime.utcnow() + timedelta(days=2)
            # O histórico do aviso continua como era.
            assert (o.criada_em, o.texto, o.token) == fotos[oid]
        # Os de fora não mudam: o do outro local, o de hoje e o já atendido.
        assert db.session.get(OcorrenciaPublica, do_beta).prazo is None
        assert db.session.get(OcorrenciaPublica, do_beta).responsavel_id is None
        assert db.session.get(OcorrenciaPublica, de_hoje).prazo == prazo_de_hoje
        assert db.session.get(OcorrenciaPublica, pego).prazo is None
        # Um aviso só no sino, para o responsável, com a quantidade.
        sinos = Notification.query.filter_by(notification_type=TIPO_DO_AVISO).all()
        assert len(sinos) == sinos_antes + 1
        novo = max(sinos, key=lambda n: n.id)
        assert novo.user_id == d['sup_a']
        assert novo.title == '3 avisos antigos do público ficaram com você'
        assert 'Prazo para tratar:' in novo.message and novo.link == '/demandas/?tipo=publico'
    # A fila mostra o dono e o prazo; não sobra nada para sanear no local.
    tela = ler(c, f"{DEMANDAS}?local={d['a1']}&tipo=publico")
    assert tela['saneamento']['total'] == 0
    # Os saneados têm dono. O aviso de hoje, numa operação sem rota nem
    # encarregado, fica "Não atribuído" (quem resolve é a rota ou o
    # encarregado) — e a tela diz isso, não fica em branco.
    assert {i['responsavel'] for i in tela['itens']} == {'', 'Supervisor Alfa'}
    for i in tela['itens']:
        if not i['responsavel']:
            assert i['acompanhamento']['responsavel']['rotulo'] == 'Não atribuído', i
            assert i['acompanhamento']['responsavel']['acao']
    assert sum(1 for i in tela['itens'] if i['prazo']) >= 4
    # Repetir não faz nada (e diz).
    j = enviar(c, SANEAR, {'acao': 'prazo', 'local': str(d['a1'])})
    assert frases(j) == ['Nenhum aviso do QR sem prazo e sem responsável por aqui.']


def test_avisos_antigos_do_qr_viram_legado_sem_perder_o_historico(app_module, qr_do_sla):
    """A outra saída: o aviso com mais de 7 dias, sem prazo e sem responsável,
    sai da fila como LEGADO. Nada é apagado, não conta como resolvido nem
    como aberto, a página pública diz o que houve, e dá para reabrir."""
    from app import Client, User, db
    from facilities.relatorios import cliente as rel
    from facilities.rotas import ocorrencias
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import OcorrenciaPublica
    d, c = qr_do_sla, qr_do_sla['c']
    with app_module.app.app_context():
        velhos = [_aviso_antigo(d['pontos']['a1'], 45, texto='torneira pingando'),
                  _aviso_antigo(d['pontos']['a1'], 8)]
        novo = _aviso_antigo(d['pontos']['a1'], 6)
        total = OcorrenciaPublica.query.count()
        fotos = {oid: (o.criada_em, o.texto, o.token, o.tipo) for oid in velhos
                 for o in [db.session.get(OcorrenciaPublica, oid)]}
    assert _saneamento(c, d['a1'])['antigos'] == 2
    j = enviar(c, SANEAR, {'acao': 'legado', 'local': str(d['a1'])})
    assert frases(j) == ['2 avisos do QR com mais de 7 dias, sem prazo e sem responsável, '
                         'marcados como legado: saíram da fila, continuam gravados e podem ser '
                         'reabertos aqui.']
    with app_module.app.app_context():
        assert OcorrenciaPublica.query.count() == total          # nada foi apagado
        for oid in velhos:
            o = db.session.get(OcorrenciaPublica, oid)
            assert o.status == 'legado' and o.resolvida_por == d['gerente']
            assert o.resolvida_em is not None and o.resolucao.startswith('Legado: aviso antigo')
            assert (o.criada_em, o.texto, o.token, o.tipo) == fotos[oid]
            # O histórico diz o passo, com quem marcou.
            ultimo = ocorrencias.historico(o)[-1]
            assert ultimo['passo'] == 'legado' and 'sem atendimento' in ultimo['texto']
            assert not ocorrencias.atrasada(o)
        # O de 6 dias é recente demais: continua na fila.
        assert db.session.get(OcorrenciaPublica, novo).status == 'aberta'
        assert [o.id for o in ocorrencias.abertas([d['a1']])] == [novo]
        # Não é "resolvido" nas contas do relatório do cliente.
        loc = db.session.get(Client, d['a1'])
        hoje = tempo.hoje()
        conta = rel._ocorrencias(loc.id, hoje - timedelta(days=60), hoje)
        assert conta['total'] == 3 and conta['resolvidas'] == 0
        # Atender ou resolver um legado é recusado: primeiro se reabre.
        legado = db.session.get(OcorrenciaPublica, velhos[0])
        with pytest.raises(rotas.RegraDaRota) as recusa:
            ocorrencias.resolver(legado, db.session.get(User, d['sup_a']))
        assert recusa.value.codigo == 409 and 'legado' in recusa.value.mensagem
        codigo, token = legado.ponto.codigo_qr, legado.token
    # A fila só tem o recente; a tela conta os legados e deixa reabrir.
    tela = ler(c, f"{DEMANDAS}?local={d['a1']}&tipo=publico")
    assert len(tela['itens']) == 1
    assert (tela['saneamento']['total'], tela['saneamento']['legados']) == (1, 2)
    # A página pública de quem avisou diz como é.
    pagina = app_module.app.test_client().get(f'/q/{codigo}/acompanhar/{token}')
    texto = pagina.get_data(as_text=True)
    assert pagina.status_code == 200
    assert 'Legado (encerrado sem atendimento)' in texto
    assert 'encerrado sem atendimento registrado' in texto and 'Resolvido às' not in texto
    # Reabrir devolve os dois à fila, como estavam.
    j = enviar(c, SANEAR, {'acao': 'reabrir', 'local': str(d['a1'])})
    assert frases(j) == ['2 avisos legados voltaram à fila, sem prazo e sem responsável.']
    with app_module.app.app_context():
        for oid in velhos:
            o = db.session.get(OcorrenciaPublica, oid)
            assert (o.status, o.resolvida_por, o.resolvida_em, o.resolucao) == (
                'aberta', None, None, None)
    assert _saneamento(c, d['a1'])['total'] == 3


def test_saneamento_respeita_a_carteira_o_perfil_e_os_casos_limite(app_module, qr_do_sla,
                                                                  monkeypatch):
    from app import db
    from facilities.cadastros.models import Contratante
    from facilities.rotas import sla
    from facilities.rotas.models import OcorrenciaPublica
    d, s = qr_do_sla, qr_do_sla['sufixo']
    with app_module.app.app_context():
        do_alfa = _aviso_antigo(d['pontos']['a1'], 30)
        do_beta = _aviso_antigo(d['pontos']['b1'], 30)
        enc = fabrica.pessoa(app_module, f'enc.san.{s}@trino.com', 'encarregado',
                             locais=[d['a1']], nome='Enzo Encarregado')
        db.session.commit()
        assert enc

    def situacao(oid):
        with app_module.app.app_context():
            o = db.session.get(OcorrenciaPublica, oid)
            return o.status, o.prazo, o.responsavel_id
    # O supervisor do Beta não age no local do Alfa.
    cb = fabrica.entrar(app_module, 'sup.beta@trino.com')
    j = enviar(cb, SANEAR, {'acao': 'legado', 'local': str(d['a1'])}, status=400)
    assert j['error'] == 'Esta operação não está entre as suas operações.'
    assert situacao(do_alfa) == ('aberta', None, None)
    # Sem local, age só na carteira dele: o do Alfa continua como estava.
    enviar(cb, SANEAR, {'acao': 'legado'})
    assert situacao(do_beta)[0] == 'legado' and situacao(do_alfa)[0] == 'aberta'
    enviar(cb, SANEAR, {'acao': 'reabrir'})
    assert situacao(do_beta)[0] == 'aberta'
    # O encarregado não faz o saneamento (nem vê o bloco).
    ce = fabrica.entrar(app_module, f'enc.san.{s}@trino.com')
    assert ce.post(SANEAR, data={'acao': 'legado'}).status_code == 403
    assert ler(ce, DEMANDAS)['saneamento'] is None
    assert situacao(do_alfa)[0] == 'aberta'
    # Entradas ruins: recusa com a frase, e nada muda.
    c = d['c']
    for dados, frase in (
            ({'acao': 'prazo', 'dias': 'abc', 'local': str(d['a1'])}, 'Prazo em dias, só o número.'),
            ({'acao': 'prazo', 'dias': '0', 'local': str(d['a1'])},
             'O prazo do saneamento vai de 1 a 30 dias.'),
            ({'acao': 'prazo', 'dias': '31', 'local': str(d['a1'])},
             'O prazo do saneamento vai de 1 a 30 dias.'),
            ({'acao': 'apagar', 'local': str(d['a1'])},
             'Escolha o que fazer com os avisos: dar prazo e responsável, marcar como legado '
             'ou reabrir os legados.'),
            ({'acao': 'prazo', 'local': '99999999999999999999'},
             'Esta operação não está entre as suas operações.')):
        assert enviar(c, SANEAR, dados, status=400)['error'] == frase
    assert situacao(do_alfa) == ('aberta', None, None)
    # A categoria que o cliente deixou SEM prazo ganha só o responsável.
    with app_module.app.app_context():
        db.session.get(Contratante, d['alfa']).prazos_ocorrencia_json = '{"sujo": 0}'
        db.session.commit()
    j = enviar(c, SANEAR, {'acao': 'prazo', 'local': str(d['a1'])})
    assert frases(j) == ['1 aviso do QR agora tem responsável (1 pessoa avisada no '
                         'sino). 1 ficou só com responsável: o cliente definiu que essa '
                         'categoria não tem prazo.']
    assert situacao(do_alfa) == ('aberta', None, d['sup_a'])
    # Local sem ninguém para assumir: o aviso fica como está, e a tela diz.
    monkeypatch.setattr(sla, 'quem_assume', lambda client_id: None)
    j = enviar(c, SANEAR, {'acao': 'prazo', 'local': str(d['b1'])})
    assert frases(j) == [f'1 ficou como estava: Beta Loja 1 {s} não tem supervisor, '
                         'coordenador nem gerente para assumir. Ligue alguém à operação em Pessoas e acessos e repita.']
    assert situacao(do_beta) == ('aberta', None, None)


# ── 7. Rota simples com tolerância e SLA; convites, saudações e horários ──

def test_rota_simples_define_a_tolerancia_e_mostra_o_sla(app_module, dois_clientes):
    """O defeito: a criação simples da rota (centro de custo) não deixava
    definir a tolerância — toda rota saía com a padrão — e não dizia o prazo
    (SLA) dos avisos do público que vale para as áreas dela."""
    from app import db
    from facilities.rotas.models import Rota
    from facilities.rotas.servico import TOLERANCIA_PADRAO_MIN
    d, c = dois_clientes, dois_clientes['c']
    base_da_rota = {'turno': 'Manhã', 'hora_inicio': '08:00', 'hora_fim': '12:00',
                    'dias_semana': list('12345')}

    def criar(nome, **campos):
        j = enviar(c, f"{CENTROS}/{d['a1']}/rotas", {**base_da_rota, 'nome': nome, **campos})
        rid = int(j['destino'].rstrip('/').rsplit('/', 1)[1])
        with app_module.app.app_context():
            return rid, db.session.get(Rota, rid).tolerancia_min
    # A tolerância digitada vale — inclusive ZERO (antes o zero virava a padrão).
    r30, tol = criar('Manhã 30', tolerancia_min='30')
    assert tol == 30
    r0, tol = criar('Manhã sem tolerância', tolerancia_min='0')
    assert tol == 0
    # Sem o campo (ou vazio), a padrão.
    assert criar('Manhã padrão')[1] == TOLERANCIA_PADRAO_MIN
    assert criar('Manhã vazia', tolerancia_min='')[1] == TOLERANCIA_PADRAO_MIN
    # Texto no lugar do número: recusa com a frase, e a rota não nasce.
    j = enviar(c, f"{CENTROS}/{d['a1']}/rotas",
               {**base_da_rota, 'nome': 'Manhã errada', 'tolerancia_min': 'quinze'}, status=400)
    assert j['error'] == 'Tolerância em minutos, só o número.'
    # A recusa volta à MESMA tela (a aba de rotas do centro): a tela nova não
    # navega nesse caso, e o que foi digitado fica.
    assert j['destino'].startswith(f"/novo/centros/{d['a1']}")
    with app_module.app.app_context():
        assert Rota.query.filter_by(client_id=d['a1'], nome='Manhã errada').count() == 0
    # A tela do centro mostra a tolerância de cada rota, a padrão do campo e o
    # SLA dos avisos do público, por categoria.
    tela = ler(c, f"{CENTROS}/{d['a1']}")
    rotas = {r['id']: r for r in tela['rotas']}
    assert rotas[r30]['tolerancia_min'] == 30 and rotas[r0]['tolerancia_min'] == 0
    assert tela['tolerancia_padrao'] == TOLERANCIA_PADRAO_MIN
    assert tela['sla'] and all(set(x) >= {'tipo', 'rotulo', 'prazo', 'origem'} for x in tela['sla'])
    assert all(x['prazo'] for x in tela['sla'])
    # E a tela da rota também.
    assert ler(c, f"{CENTROS}/{d['a1']}/rotas/{r0}")['rota']['tolerancia_min'] == 0


def test_local_repetido_recusa_e_devolve_a_mesma_tela(app_module, dois_clientes):
    """O defeito: o centro de custo (local) com nome repetido era recusado e a
    tela recarregava em branco. A recusa responde 400 com a frase e o endereço
    da PRÓPRIA tela do formulário — é o que faz a tela nova manter o que foi
    digitado (``useFormulario``: recusa na mesma tela não navega)."""
    d, s = dois_clientes, dois_clientes['sufixo']
    url = f"{CADASTROS}/novo-contrato/cliente/{d['alfa']}/local"
    j = enviar(d['c'], url, {'name': f'Alfa Armazém 1 {s}', 'estado_id': '1'}, status=400)
    assert j['error'].startswith(f'Já existe uma operação chamada "Alfa Armazém 1 {s}"')
    assert j['destino'] == f"/novo/novo-contrato/cliente/{d['alfa']}/local"


def test_aceites_de_convite_viram_um_aviso_so_no_sino(app_module, dois_clientes):
    """O defeito: convidar a equipe inteira enchia o sino de quem convidou
    com um aviso por aceite. Enquanto o aviso não é lido, os aceites
    seguintes entram nele; depois de lido, começa outro."""
    from app import User, db
    from facilities.cadastros import montagem
    from facilities.core.models import Notification
    d, s = dois_clientes, dois_clientes['sufixo']
    with app_module.app.app_context():
        gerente = db.session.get(User, d['gerente'])
        Notification.query.filter_by(user_id=gerente.id, notification_type='convite').update(
            {'status': 'read'})
        db.session.commit()

        def convidar_e_aceitar(nome, papel):
            _convite, token = montagem.criar_convite(gerente, {
                'nome': nome, 'email': f"{nome.split()[0].lower()}.{s}@trino.com",
                'role': papel, 'locais': [str(d['a1'])]})
            db.session.commit()
            montagem.aceitar(token, 'Senha-forte-9!x', 'Senha-forte-9!x')
            db.session.commit()

        def do_sino():
            return [(n.title, n.message) for n in Notification.query.filter_by(
                user_id=gerente.id, notification_type='convite', status='unread')
                .order_by(Notification.id)]
        convidar_e_aceitar('Ana Aceita', 'encarregado')
        assert do_sino() == [('Ana Aceita aceitou o convite',
                              'Ana Aceita criou a conta como Encarregado.')]
        convidar_e_aceitar('Bia Aceita', 'asg')
        convidar_e_aceitar('Caio Aceita', 'encarregado')
        [(titulo, mensagem)] = do_sino()
        assert titulo == '3 pessoas aceitaram o convite'
        assert [x.split(' criou')[0] for x in mensagem.split('\n')] == [
            'Ana Aceita', 'Bia Aceita', 'Caio Aceita']
        # Lido o aviso, o próximo aceite começa outro.
        Notification.query.filter_by(user_id=gerente.id, notification_type='convite').update(
            {'status': 'read'})
        db.session.commit()
        convidar_e_aceitar('Davi Aceita', 'encarregado')
        assert [t for t, _m in do_sino()] == ['Davi Aceita aceitou o convite']


def test_saudacao_segue_a_hora_e_o_convite_fala_pelo_primeiro_nome(app_module, dois_clientes):
    from app import User, db
    from facilities.cadastros import montagem
    # A saudação da hora, em Brasília (grava-se em UTC).
    for hora_utc, esperado in ((8, 'Bom dia'), (14, 'Bom dia'), (15, 'Boa tarde'),
                               (20, 'Boa tarde'), (21, 'Boa noite'), (3, 'Boa noite'),
                               (7, 'Boa noite')):
        assert tempo.saudacao(datetime(2026, 12, 27, hora_utc, 0)) == esperado, hora_utc
    # O primeiro nome, sem espaço sobrando e com a inicial maiúscula.
    assert [tempo.primeiro_nome(x) for x in ('  ana  maria souza', 'José da Silva', 'DJ Bruno',
                                              '', None, '   ')] == ['Ana', 'José', 'DJ', '', '', '']
    d, s = dois_clientes, dois_clientes['sufixo']
    eu = ler(d['c'], '/api/v1/eu')
    assert eu['saudacao'] in ('Bom dia', 'Boa tarde', 'Boa noite')
    assert eu['saudacao'] == tempo.saudacao() and eu['primeiro_nome']
    assert ler(d['c'], '/api/v1/inicio')['saudacao'] == eu['saudacao']
    with app_module.app.app_context():
        gerente = db.session.get(User, d['gerente'])
        convite, token = montagem.criar_convite(gerente, {
            'nome': 'maria aparecida lima', 'email': f'maria.{s}@trino.com',
            'role': 'encarregado', 'locais': [str(d['a1'])]})
        texto = montagem.texto_do_convite(convite, 'https://exemplo/c/x')
        assert texto.startswith(f'Olá, Maria! {gerente.name} convidou você para o Trino '
                                f'Facilities como Encarregado em Alfa Armazém 1 {s}.')
        # O contato do cliente: o convite diz o cliente (é o portal dele) e de
        # quais locais a pessoa é o contato.
        convite, token = montagem.criar_convite(gerente, {
            'nome': 'Paulo Portal', 'email': f'paulo.{s}@cliente.com', 'role': 'cliente',
            'cliente_id': str(d['alfa']), 'locais': [str(d['a1'])]})
        texto = montagem.texto_do_convite(convite, 'https://exemplo/c/y')
        assert (f'como {montagem.PERFIS["cliente"]} do cliente Alfa {s} '
                f'(contato de Alfa Armazém 1 {s}).') in texto
        db.session.rollback()


def test_horarios_da_tela_dizem_o_que_sao(app_module, qr_do_sla):
    """O defeito: horários soltos na tela ("Porta · 10:15", "06:00 às 14:00")
    sem dizer o que eram. O aviso do público diz quando foi aberto — com o
    dia, se não é de hoje."""
    from facilities.telas.campo import _aberto_as
    d = qr_do_sla
    agora = datetime.utcnow()
    with app_module.app.app_context():
        hoje = tempo.local(agora)
        assert _aberto_as(agora) == f'aberto às {hoje:%H:%M}'
        antigo = tempo.local(agora - timedelta(days=9))
        assert _aberto_as(agora - timedelta(days=9)) == (
            f'aberto em {antigo:%d/%m} às {antigo:%H:%M}')
        _avisar_pelo_qr(d['pontos']['a1'], 'sujo', agora - timedelta(days=9))
    c = fabrica.entrar(app_module, 'sup.alfa@trino.com')
    avisos = ler(c, '/api/v1/campo/inicio')['ocorrencias']
    assert avisos and all(a['aberto'].startswith('aberto ') for a in avisos)
    assert any(a['aberto'].startswith('aberto em ') for a in avisos)
