"""Fase 8 — nota por local, painel por perfil e a API só de leitura para o
Trino Intelligence.

O caso: ontem, no Shopping Centro, a rota teve 2 tarefas (uma no prazo, uma
perdida) e dois chamados foram resolvidos (um no prazo, um atrasado). Sem
visita nem ocorrência do QR no período: esses dois indicadores ficam fora
da média. Nota = (50 + 50) / 2 = 50 → crítica.
"""
import os
import re
from datetime import timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture()
def cena(app_module):
    from app import User, db
    from facilities.chamados import servico as chamados
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import CONCLUIDA_NO_PRAZO, PERDIDA, NaoConformidade
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        ids['hosp'] = fabrica.local(CONTRATOS_SEMEADOS[1]).id
        ids['sup'] = fabrica.pessoa(app_module, 'sup.pn@trino.com', 'supervisor',
                                    locais=['Shopping Centro'])
        ids['coord'] = fabrica.pessoa(app_module, 'coord.pn@trino.com', 'pleno',
                                      locais=['Shopping Centro'])
        ids['enc'] = fabrica.pessoa(app_module, 'enc.pn@trino.com', 'encarregado',
                                    locais=['Shopping Centro'])
        coord = db.session.get(User, ids['coord'])
        ontem = tempo.hoje() - timedelta(days=1)
        m = rotas.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]),
                       {}, None)
        rota = rotas.salvar_rota(loc, None, {'nome': 'Manhã', 'turno': 'T1',
                                             'hora_inicio': '07:00', 'hora_fim': '15:00',
                                             'tolerancia_min': '15', 'dias_semana': '1234567',
                                             'presencas_por_turno': '0'})
        rotas.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': m.id,
                                       'horarios': '08:00, 10:00'})
        rotas.gerar(ontem, [loc.id])
        t1, t2 = rotas.tarefas_do_dia([loc.id], ontem)
        t1.status, t2.status = CONCLUIDA_NO_PRAZO, PERDIDA
        agora = tempo.para_utc(ontem, __import__('datetime').time(18, 0))
        for atrasado in (False, True):
            ch = chamados.abrir(coord, loc.id, f'Chamado {atrasado}')
            ch.aberto_em = agora - timedelta(hours=10)
            ch.prazo = agora - timedelta(hours=5)
            ch.status = 'resolvido'
            ch.resolvido_em = agora if atrasado else agora - timedelta(hours=6)
        db.session.commit()
        from app import User as U
        dono = db.session.get(U, ids['coord'])
        ex, _ = rotas.registrar_execucao(dono, {
            'envio_id': 'envio-painel-1', 'ponto': ids['qr'], 'versao_id': m.versao_atual.id,
            'respostas': {}, 'sem_sinal': True,
            'lido_em': (agora - timedelta(hours=1)).isoformat()}, {}, agora_utc=agora)
        db.session.add(NaoConformidade(execucao_id=ex.id, client_id=loc.id,
                                       item_codigo='limpo', item_texto='Limpo?', resposta='nao'))
        db.session.commit()
        ids.update(ontem=ontem.isoformat())
    return ids


# ── A nota ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('nota, faixa', [(None, None), (0, 'critica'), (69.9, 'critica'),
                                         (70, 'atencao'), (84.9, 'atencao'), (85, 'boa'),
                                         (100, 'boa')])
def test_faixas(nota, faixa):
    from facilities.paineis.servico import faixa as f
    assert f(nota) == faixa


def test_nota_media_dos_indicadores_com_dado(app_module, cena):
    from facilities.paineis import servico
    with app_module.app.app_context():
        hoje = tempo.hoje()
        x = servico.nota_do_local(fabrica.local(), hoje - timedelta(days=7), hoje)
        assert x['indicadores']['aderencia'] == {'bom': 1, 'base': 2, 'pct': 50.0}
        assert x['indicadores']['chamados'] == {'bom': 1, 'base': 2, 'pct': 50.0}
        assert x['indicadores']['visitas']['pct'] is None
        assert x['indicadores']['ocorrencias']['pct'] is None
        # Teste de estresse 2: 4 itens apurados num período ainda aberto não
        # dão nota (a base mínima é 5) — a conta fica em ``nota_parcial``.
        assert x['nota'] is None and x['faixa'] is None
        assert (x['situacao'], x['base'], x['nota_parcial']) == ('base_insuficiente', 4, 50.0)
        vazio = servico.nota_do_local(fabrica.local(CONTRATOS_SEMEADOS[1]),
                                      hoje - timedelta(days=7), hoje)
        assert vazio['nota'] is None and vazio['faixa'] is None


def test_painel_por_perfil(app_module, cena):
    # Teste de estresse 2: a base do período em aberto é pequena (4 itens),
    # então o painel não classifica o local — diz o que há.
    linha = {'local': 'Shopping Centro', 'local_id': cena['local'], 'nota': None,
             'faixa': None, 'atrasadas': 0, 'elogios': None,
             'sem_nota': {
                 'situacao': 'base_insuficiente', 'texto': 'sem nota ainda: base pequena',
                 'detalhe': 'Só 4 itens apurados no período (aderência à rota: 1 de 2; '
                            'chamados no prazo: 1 de 2). A nota aparece com pelo menos 5 '
                            'itens apurados ou quando o período fechar: com tão pouco, um '
                            'item só decidiria a nota.'},
             'atrasadas_url': f"/novo/demandas/?local={cena['local']}&situacao=atrasada",
             # Nada atrasado agora (a conta única, ``facilities.atrasos``).
             'atraso': None,
             # aderência à rota, ocorrências, visitas, chamados no prazo
             'indicadores': [{'pct': '50,0%', 'base': '1 de 2'}, None, None,
                             {'pct': '50,0%', 'base': '1 de 2'}]}
    coord = fabrica.entrar(app_module, 'coord.pn@trino.com')
    d = fabrica.ler(coord, '/api/v1/painel')
    assert d['linhas'] == [linha]
    # A gestão vê agrupado por cliente, com a nota média de cada um — sem
    # nota nenhuma a média é "Sem dados" (não zero, não traço).
    assert d['grupos'] == [{'cliente': 'Grupo GL', 'media': 'Sem dados', 'linhas': [linha]}]
    assert d['resumo']['media'] == 'Sem dados'
    assert d['indicadores'] == ['Aderência à rota', 'Avisos pelo QR no prazo',
                                'Visitas conformes', 'Chamados no prazo']
    sup = fabrica.entrar(app_module, 'sup.pn@trino.com')
    r = sup.get('/api/v1/painel')
    d = r.get_json()
    assert r.status_code == 200 and d['linhas'] == [linha]
    # O supervisor vê os locais dele, sem o agrupamento nem a média do cliente.
    assert d['grupos'] is None
    assert 'Hospital Norte' not in r.get_data(as_text=True)
    enc = fabrica.entrar(app_module, 'enc.pn@trino.com')
    for url in ('/api/v1/painel', '/novo/painel'):
        assert enc.get(url).status_code == 403, url
    assert enc.get('/api/v1/painel').get_json() == {
        'error': 'O painel é da supervisão, da gestão e da diretoria.'}
    # O endereço antigo só leva à tela nova.
    r = coord.get('/painel')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/painel'
    assert coord.get('/novo/painel').status_code == 200

    # O Início e o menu levam ao painel quem pode abri-lo — e só.
    def atalhos(c):
        return [(a['nome'], a['url']) for a in fabrica.ler(c, '/api/v1/inicio')['atalhos']]

    def menu(c):
        return [i['url'] for g in fabrica.ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert ('Painel', '/novo/painel') in atalhos(coord) and '/novo/painel' in menu(coord)
    assert 'Painel' not in [nome for nome, _ in atalhos(enc)] and '/novo/painel' not in menu(enc)


# ── Teste de persona (27/12/2026): o que o painel soma e compara ──────────

def test_operacao_de_teste_fica_fora_do_painel_e_a_tela_diz_quantas(app_module, cena,
                                                                  auth_client):
    """A operação de teste ou de estresse não entra na nota média, nas faixas
    nem na tendência (``facilities.de_teste``); o painel e o cumprimento do
    SLA dizem quantas ficaram de fora, e a lista dos relatórios põe o selo."""
    from app import db
    from facilities import de_teste
    c = auth_client
    antes = fabrica.ler(c, '/api/v1/painel')
    assert antes['de_teste_fora'] == 0
    assert 'Hospital Norte' in [x['local'] for x in antes['linhas']]
    with app_module.app.app_context():
        fabrica.local('Hospital Norte').de_teste = True
        db.session.commit()
    d = fabrica.ler(c, '/api/v1/painel')
    assert d['de_teste_fora'] == 1
    assert 'Hospital Norte' not in str(d)
    assert len(d['linhas']) == len(antes['linhas']) - 1
    # O que era "Sem dados" da operação de teste sai também da contagem.
    assert d['resumo']['sem_dado'] == antes['resumo']['sem_dado'] - 1
    sla = fabrica.ler(c, '/api/v1/relatorios/sla')
    assert sla['de_teste_fora'] == 1
    # A operação de teste continua com o relatório dela, marcado com o selo.
    selos = {x['nome']: x['de_teste'] for x in fabrica.ler(c, '/api/v1/relatorios/')['locais']}
    assert selos['Hospital Norte'] == de_teste.ROTULO == 'Teste — fora dos indicadores'
    assert selos['Shopping Centro'] is None
    rel = fabrica.ler(c, f"/api/v1/relatorios/cliente/{cena['hosp']}/"
                         f"{tempo.hoje().strftime('%Y-%m')}")
    assert rel['corpo']['de_teste'] == de_teste.ROTULO


def test_chamado_sem_prazo_e_aviso_sem_prazo_ficam_fora_da_conta():
    """Sem prazo não há o que cumprir: não conta como "no prazo" nem como
    atrasado (ausência não é acerto nem zero)."""
    from datetime import datetime
    from facilities.paineis import servico
    agora = datetime(2026, 12, 20, 12)
    antes, depois = agora - timedelta(hours=2), agora + timedelta(hours=2)
    assert servico.chamado_na_conta(None, antes) is None
    assert servico.chamado_na_conta(depois, None) is None
    assert servico.chamado_na_conta(depois, antes) is True
    assert servico.chamado_na_conta(antes, depois) is False
    assert servico._pct(0, 0) is None and servico._pct(0, 2) == 0.0


def test_periodo_do_painel_e_recusado_quando_nao_da_para_ler(app_module):
    """Data errada, período invertido ou grande demais: recusa com o motivo
    (``tempo.DataInvalida``) — nunca os últimos 30 dias no lugar."""
    from datetime import date
    from facilities.paineis import servico
    with app_module.app.app_context():
        hoje = tempo.hoje()
        # Sem nada, o padrão da tela; com as duas datas, as duas.
        assert servico.ler_periodo({}) == (hoje - timedelta(days=29), hoje)
        assert servico.ler_periodo({'de': '2026-09-01', 'ate': '2026-09-30'}) == (
            date(2026, 9, 1), date(2026, 9, 30))
        for args, maximo in (({'de': 'xpto'}, None), ({'ate': '31/09/2026'}, None),
                             ({'de': '2026-09-30', 'ate': '2026-09-01'}, None),
                             ({'de': '2025-01-01', 'ate': '2026-09-30'}, 366)):
            with pytest.raises(tempo.DataInvalida):
                servico.ler_periodo(args, maximo_dias=maximo)


def test_tendencia_so_compara_quando_os_dois_periodos_tem_numero(app_module, cena):
    """A tendência do painel: o valor do período, o do período anterior (do
    mesmo tamanho) e a série. Sem dado é ``None`` ("Sem dados" na tela) —
    nunca zero; a variação só existe com número nos dois períodos."""
    from datetime import date
    from facilities.paineis import servico
    # A variação: só com os dois; zero de verdade é "igual", não ausência.
    assert servico.variacao(80.0, None) == {'variacao': None, 'sentido': None}
    assert servico.variacao(None, 80.0) == {'variacao': None, 'sentido': None}
    assert servico.variacao(0.0, 0.0) == {'variacao': 0.0, 'sentido': servico.IGUAL}
    assert servico.variacao(82.5, 80.0) == {'variacao': 2.5, 'sentido': servico.SOBE}
    assert servico.variacao(0.0, 50.0) == {'variacao': -50.0, 'sentido': servico.DESCE}
    # O período anterior tem o mesmo tamanho e encosta no começo deste.
    assert servico.periodo_anterior(date(2026, 9, 1), date(2026, 9, 30)) == (
        date(2026, 8, 2), date(2026, 8, 31))
    # Os pedaços cobrem o período inteiro, sem sobra e sem buraco.
    assert servico.baldes(date(2026, 9, 1), date(2026, 9, 3)) == [
        (date(2026, 9, d), date(2026, 9, d)) for d in (1, 2, 3)]
    semanas = servico.baldes(date(2026, 9, 1), date(2026, 9, 30))
    assert semanas[0] == (date(2026, 9, 1), date(2026, 9, 7))
    assert semanas[-1] == (date(2026, 9, 29), date(2026, 9, 30)) and len(semanas) == 5
    meses = servico.baldes(date(2026, 1, 15), date(2026, 6, 10))
    assert meses[0] == (date(2026, 1, 15), date(2026, 1, 31))
    assert meses[-1] == (date(2026, 6, 1), date(2026, 6, 10)) and len(meses) == 6
    with app_module.app.app_context():
        hoje, ontem = tempo.hoje(), date.fromisoformat(cena['ontem'])
        loc = fabrica.local()
        # 1. Com dado só neste período (ontem: rota 1 de 2, chamados 1 de 2;
        #    fechado, a nota é 50): o anterior não tem número — sem variação.
        t = servico.tendencia([loc], ontem, ontem)
        assert t['passo'] == servico.PASSO_DIA
        assert t['anterior'] == {'de': ontem - timedelta(days=1), 'ate': ontem - timedelta(days=1)}
        nota = t['itens']['nota']
        assert (nota['atual'], nota['anterior']) == (50.0, None)
        assert (nota['variacao'], nota['sentido']) == (None, None)
        assert nota['serie'] == [{'de': ontem, 'ate': ontem, 'valor': 50.0}]
        assert t['itens']['aderencia']['atual'] == 50.0
        # Sem aviso pelo QR nem visita: None, nunca 0.
        assert t['itens']['ocorrencias']['atual'] is None
        assert t['itens']['visitas']['serie'] == [{'de': ontem, 'ate': ontem, 'valor': None}]
        # 2. Sem dado nenhum (a operação sem movimento): tudo None.
        vazia = servico.tendencia([fabrica.local(CONTRATOS_SEMEADOS[1])], ontem, ontem)
        assert all(i['atual'] is None and i['anterior'] is None and i['variacao'] is None
                   and i['sentido'] is None and [x['valor'] for x in i['serie']] == [None]
                   for i in vazia['itens'].values())
        # Sem operação na carteira também (e sem conta nenhuma no banco).
        sem_carteira = servico.tendencia([], ontem, ontem)
        assert {i['atual'] for i in sem_carteira['itens'].values()} == {None}
        # 3. Com número nos dois períodos: hoje (nada venceu nem fechou) não
        #    tem número; ontem, o período anterior, tem — ainda sem variação.
        #    Já o dia de ontem contra ele mesmo, deslocado: os dois com número.
        de_hoje = servico.tendencia([loc], hoje, hoje)
        assert de_hoje['itens']['aderencia']['anterior'] == 50.0
        assert de_hoje['itens']['aderencia']['atual'] is None
        assert de_hoje['itens']['aderencia']['variacao'] is None
        dois_dias = servico.tendencia([loc], ontem - timedelta(days=1), ontem)
        # Dia que ainda não chegou não entra na série; os que chegaram, sim.
        assert [x['de'] for x in dois_dias['itens']['nota']['serie']] == [
            ontem - timedelta(days=1), ontem]
        futuro = servico.tendencia([loc], hoje, hoje + timedelta(days=3))
        assert [x['de'] for x in futuro['itens']['nota']['serie']] == [hoje]


def test_atrasado_agora_diz_quem_resolve_a_previsao_e_o_proximo_passo(app_module, cena,
                                                                    auth_client):
    """Todo atraso do painel mostra o responsável (quem está na rota ou o
    encarregado — ``facilities.responsavel``), a previsão e o próximo passo.
    Sem ninguém para resolver, a tela diz "Não atribuído", o motivo e o que
    fazer; a gestão acompanha, não é "a responsável"."""
    from datetime import datetime
    from app import User, db
    from facilities.chamados import servico as chs
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        # O Hospital Norte não tem rota nem encarregado: o chamado aberto à
        # mão espera na fila que quem abre escolhe.
        for cid, fila in ((cena['local'], None), (cena['hosp'], 'manutencao')):
            chs.abrir(admin, cid, 'Vazamento', fila=fila).prazo = \
                datetime.utcnow() - timedelta(hours=2)
        db.session.commit()
        enc = db.session.get(User, cena['enc']).name
    linhas = {x['local']: x for x in fabrica.ler(auth_client, '/api/v1/painel')['linhas']}
    # Passou do prazo de cada item: a previsão diz isso e onde ver.
    previsao = {'quando': None, 'texto': 'Sem previsão', 'tem': False, 'vencida': False,
                'motivo': 'estes itens já passaram do prazo de cada um',
                'acao': 'Abra a lista para ver o prazo e o responsável de cada item.'}
    sc = linhas['Shopping Centro']
    assert (sc['atrasadas'], sc['atraso']['texto']) == (1, '1 chamado')
    assert sc['atraso']['acompanhamento'] == {
        'responsavel': {'id': cena['enc'], 'nome': enc, 'papel': 'encarregado',
                        'regra': 'encarregado da operação',
                        'rotulo': f'{enc} (encarregado da operação)', 'atribuido': True,
                        'motivo': None, 'acao': None, 'acompanha': None},
        'previsao': previsao,
        'proximo_passo': 'Abrir os itens atrasados e cobrar o andamento de cada um.'}
    hn = linhas['Hospital Norte']
    assert hn['atrasadas'] == 1
    sem_dono = hn['atraso']['acompanhamento']
    acao = ('Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação '
            '(Pessoas e acessos).')
    assert sem_dono['responsavel'] == {
        'id': None, 'nome': None, 'papel': None, 'regra': None, 'rotulo': 'Não atribuído',
        'atribuido': False,
        'motivo': 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo '
                  'ligado a ela',
        'acao': acao, 'acompanha': None}
    assert sem_dono['previsao'] == previsao
    assert sem_dono['proximo_passo'] == 'Atribuir um responsável: ' + acao
    # Nada atrasado: nada a acompanhar.
    assert linhas['Condomínio Sul']['atraso'] is None


# ── A API ─────────────────────────────────────────────────────────────────

def _chave(app_module, cena, todos=False, locais=None):
    from app import User, db
    from facilities.integracao import servico
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        ch, texto = servico.criar_chave('Intelligence', locais or [cena['local']], todos, admin)
        db.session.commit()
        return ch.id, texto


def _get(app_module, rota, texto=None, **params):
    c = app_module.app.test_client()
    h = {'Authorization': f'Bearer {texto}'} if texto else {}
    return c.get(f'/api/integracao/v1/{rota}', query_string=params, headers=h)


def _acessos(app_module):
    from facilities.integracao.models import IntegracaoAcesso
    with app_module.app.app_context():
        return [(a.chave_id, a.rota, a.status, a.parametros)
                for a in IntegracaoAcesso.query.order_by(IntegracaoAcesso.id)]


def test_sem_chave_ou_chave_errada_nao_entra_e_fica_registrado(app_module, cena):
    _kid, texto = _chave(app_module, cena)
    assert _get(app_module, 'locais').status_code == 401
    assert _get(app_module, 'locais', texto[:-2] + 'xx').status_code == 401
    assert _get(app_module, 'locais', 'fac_naoexiste_abc').status_code == 401
    # Um registro por endereço por hora: a tabela não cresce por tentativa
    # (auditoria N-03); os três pedidos vieram do mesmo endereço.
    assert [a[2] for a in _acessos(app_module)] == [401]


def test_chave_de_um_local_nao_le_outro(app_module, cena):
    kid, texto = _chave(app_module, cena)
    r = _get(app_module, 'locais', texto)
    assert r.status_code == 200
    assert [x['id'] for x in r.get_json()['itens']] == [cena['local']]
    r = _get(app_module, 'chamados', texto, de=cena['ontem'], ate=cena['ontem'],
             local=cena['hosp'])
    assert r.status_code == 403
    r = _get(app_module, 'chamados', texto, de=cena['ontem'], ate=cena['ontem'])
    assert {x['local_id'] for x in r.get_json()['itens']} == {cena['local']}
    assert {x['no_prazo'] for x in r.get_json()['itens']} == {True, False}
    todos_kid, todos = _chave(app_module, cena, todos=True)
    ids = {x['id'] for x in _get(app_module, 'locais', todos).get_json()['itens']}
    assert {cena['local'], cena['hosp']} <= ids


def test_repetir_da_o_mesmo_resultado_e_o_registro_nao_tem_segredo(app_module, cena):
    from facilities.integracao.models import IntegracaoAcesso, IntegracaoChave
    kid, texto = _chave(app_module, cena)
    args = dict(de=cena['ontem'], ate=cena['ontem'])
    respostas = [_get(app_module, rota, texto, **args).get_data()
                 for rota in ('aderencia', 'aderencia')]
    assert respostas[0] == respostas[1]
    with app_module.app.app_context():
        segredo = texto.split('_', 2)[2]
        for a in IntegracaoAcesso.query:
            assert segredo not in repr([a.rota, a.parametros, a.ip])
        ch = IntegracaoChave.query.get(kid)
        assert segredo not in ch.hash_chave and ch.prefixo in texto
        assert ch.ultimo_uso_em is not None
    assert _acessos(app_module)[-1] == (kid, 'aderencia', 200,
                                        f'ate={cena["ontem"]}&de={cena["ontem"]}')


def test_numeros_da_api_iguais_aos_da_tela(app_module, cena):
    from facilities.paineis import servico
    _kid, texto = _chave(app_module, cena)
    args = dict(de=cena['ontem'], ate=cena['ontem'])
    nota = _get(app_module, 'nota', texto, **args).get_json()['itens'][0]
    from datetime import date
    with app_module.app.app_context():
        tela = servico.nota_do_local(fabrica.local(), date.fromisoformat(cena['ontem']),
                                     date.fromisoformat(cena['ontem']))
    assert nota['nota'] == tela['nota'] == 50.0 and nota['faixa'] == 'critica'
    assert nota['indicadores'] == tela['indicadores']
    ad = _get(app_module, 'aderencia', texto, **args).get_json()['itens']
    assert ad == [dict(ad[0], previstas=2, no_prazo=1, perdidas=1, aderencia_pct=50.0)]


def test_nao_conformidade_sai_com_a_referencia_do_plano_de_acao(app_module, cena):
    from facilities.rotas.models import NaoConformidade
    _kid, texto = _chave(app_module, cena)
    itens = _get(app_module, 'nao-conformidades', texto, de=cena['ontem'],
                 ate=cena['ontem']).get_json()['itens']
    with app_module.app.app_context():
        nc = NaoConformidade.query.one()
        assert itens[0]['referencia'] == f'NC-{nc.id}' and itens[0]['item'] == 'Limpo?'
        ncid, eid = nc.id, nc.execucao_id
    # A tela da execução mostra a mesma referência: "NC-" e o número que a
    # API da tela entrega.
    coord = fabrica.entrar(app_module, 'coord.pn@trino.com')
    d = fabrica.ler(coord, f'/api/v1/rotas/execucoes/{eid}')
    assert d['nao_conformidades'] == [{'id': ncid, 'item_texto': 'Limpo?', 'resposta': 'nao',
                                       'chamado': None}]
    with open(os.path.join(RAIZ, 'frontend', 'src', 'rotas', 'Acompanhamento.tsx'),
              encoding='utf-8') as f:
        assert '>NC-{nc.id}</span> {nc.item_texto}' in f.read()
    r = coord.get(f'/rotas/execucoes/{eid}')
    assert r.status_code == 302 and r.headers['Location'] == f'/novo/rotas/execucoes/{eid}'


def test_periodo_validado_e_chave_revogada(app_module, cena):
    from app import db
    from facilities.integracao import servico
    from facilities.integracao.models import IntegracaoChave
    kid, texto = _chave(app_module, cena)
    assert _get(app_module, 'chamados', texto).status_code == 400
    assert _get(app_module, 'chamados', texto, de='2026-01-01',
                ate='2026-06-01').status_code == 400
    assert _get(app_module, 'chamados', texto, de=cena['ontem'], ate=cena['ontem'],
                local='abc').status_code == 400
    with app_module.app.app_context():
        servico.revogar(db.session.get(IntegracaoChave, kid))
        db.session.commit()
    assert _get(app_module, 'locais', texto).status_code == 401


def test_custo_de_material_nao_sai_pela_api(app_module):
    rotas = {r.rule for r in app_module.app.url_map.iter_rules()
             if r.rule.startswith('/api/integracao/')}
    assert not any('custo' in r or 'material' in r for r in rotas)


def test_tela_de_chaves_so_do_administrador(app_module, cena, auth_client):
    r = auth_client.post('/api/v1/admin/integracao/', data={'nome': 'Intelligence', 'todos': '1'})
    # A chave aparece UMA vez, na resposta de quem criou (que não fica guardada).
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    j = r.get_json()
    assert j['destino'] == '/novo/admin/integracao/' and j['chave']['nome'] == 'Intelligence'
    chave = j['chave']['texto']
    assert re.fullmatch(r'fac_[0-9a-f]{8}_[A-Za-z0-9_-]+', chave)
    assert _get(app_module, 'locais', chave).status_code == 200
    # A lista mostra só o começo dela.
    r = auth_client.get('/api/v1/admin/integracao/')
    assert chave not in r.get_data(as_text=True)
    assert [(c['nome'], c['prefixo'], c['locais'], c['ativa']) for c in r.get_json()['chaves']] == [
        ('Intelligence', f"fac_{chave.split('_')[1]}_…", 'todas as operações', True)]
    assert auth_client.get('/novo/admin/integracao/').status_code == 200
    # Quem não é o administrador: nem a tela, nem a lista, nem criar.
    coord = fabrica.entrar(app_module, 'coord.pn@trino.com')
    r = coord.get('/novo/admin/integracao/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/'
    for r in (coord.get('/api/v1/admin/integracao/'),
              coord.post('/api/v1/admin/integracao/', data={'nome': 'x', 'todos': '1'})):
        assert r.status_code == 403
        assert r.get_json() == {'error': 'Acesso restrito ao administrador.'}
    from facilities.integracao.models import IntegracaoChave
    with app_module.app.app_context():
        assert [c.nome for c in IntegracaoChave.query.all()] == ['Intelligence']
    # O endereço antigo só leva à tela nova; o formulário antigo saiu.
    r = auth_client.get('/admin/integracao/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/admin/integracao/'
    assert auth_client.post('/admin/integracao/',
                            data={'nome': 'x', 'todos': '1'}).status_code == 405
