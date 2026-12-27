"""Os relatórios do cliente, o painel e as chaves da integração nas telas
novas (Fase 4c).

* sem login, 401 em JSON; as páginas pedem login;
* os dados das funções ``contexto_*``, com os números, as datas e as horas
  já escritos como a tela mostra;
* a porta, perfil a perfil, igual na página e na API (a integração: só o
  administrador); o endereço antigo de cada tela só leva à nova;
* os envios (``acao_*``): o estado no banco, o recado e a recusa da regra,
  com o endereço de volta na tela nova; os formulários antigos saíram;
* a chave da integração: a leitura nunca traz o texto nem o hash; o texto
  vai só na resposta que a cria, sem cópia (``no-store``) e sem recado;
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota nova com id).
"""
import re
from datetime import date, datetime, timedelta

import pytest

from facilities import tempo
from facilities.relatorios.cliente import NOTA_DAS_TAREFAS_EM_ABERTO
from tests import fabrica
from tests.test_relatorio_cliente import SETEMBRO, cena  # noqa: F401 (a fixture)

MODULOS = ('facilities.telas.relatorios', 'facilities.telas.integracao')
MES = '2026-09'
MESES = ('Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto',
         'Setembro', 'Outubro', 'Novembro', 'Dezembro')
INDICADORES = ['Aderência à rota', 'Ocorrências no prazo', 'Visitas conformes',
               'Chamados no prazo']


def _texto_do_json(r):
    """O corpo JSON com os acentos de volta: o ``jsonify`` escreve
    ``L\\u00e2mpada``, e procurar "Lâmpada" no corpo cru não acharia nunca
    (a conferência passaria sem olhar nada)."""
    import json
    return json.dumps(r.get_json(), ensure_ascii=False)


def _nova(c, url, **kw):
    r = c.post(url, **kw)
    assert r.is_json, (url, r.status_code, r.get_data(as_text=True)[:300])
    return r, r.get_json()


def _confere(r, j, tipo, texto, destino):
    """A resposta de um envio: o recado, o endereço de volta (na tela nova)
    e — na recusa da regra — 400 com a mesma frase em ``error``."""
    assert j['recados'] == [{'tipo': tipo, 'texto': texto}], j
    assert j['destino'] == destino, (j['destino'], destino)
    assert r.status_code == (400 if tipo == 'danger' else 200), (r.status_code, j)
    if tipo == 'danger':
        assert j['error'] == texto
    else:
        assert 'error' not in j


def _leva_a_nova(c, endereco):
    """O endereço antigo de uma tela só leva à nova: o mesmo caminho abaixo
    de ``/novo``, com a busca que veio."""
    r = c.get(endereco)
    assert r.status_code == 302, (endereco, r.status_code)
    assert r.headers['Location'] == '/novo' + endereco, (endereco, r.headers['Location'])
    assert r.headers['Cache-Control'] == 'no-store'


def _envio_antigo_saiu(c, url, **kw):
    """O formulário antigo não existe mais: quem envia é a tela nova, pela API."""
    r = c.post(url, **kw)
    assert r.status_code in (404, 405), (url, r.status_code)


def _mes_que_abre():
    """O mês que a tela abre quando ninguém escolhe um (ou escolhe errado):
    o mês ATUAL (era o mês passado até o teste 360-3)."""
    return tempo.hoje().replace(day=1)


def _ym(dia):
    return dia.strftime('%Y-%m')


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo not in MODULOS:
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1').replace(f'<{arg}>', 'x')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) == 3
    # Com a prévia "como o cliente vê" (teste 360, 26/12/2026): a página e os dados.
    # Mais o cumprimento do SLA dos avisos pelo QR (teste de estresse, 27/12/2026).
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'GET']) == 6
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 6
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


TELAS = (
    # a API é o mesmo endereço abaixo de /api/v1; a página, abaixo de /novo
    '/relatorios/',
    '/relatorios/?mes=2026-09',
    '/relatorios/cliente/{local}/2026-09',
    '/relatorios/cliente/{local}/xpto',
    '/relatorios/cliente/{hosp}/2026-09',
    '/relatorios/cliente/999999/2026-09',
    '/painel',
    '/painel?de=2026-09-01&ate=2026-09-30',
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'pleno-de-b']


@pytest.fixture()
def hosp(app_module, cena):  # noqa: F811
    from tests.conftest import CONTRATOS_SEMEADOS
    with app_module.app.app_context():
        cena['hosp'] = fabrica.local(CONTRATOS_SEMEADOS[1]).id
    return cena


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_perfil_a_perfil(app_module, hosp, papel):
    """O mesmo código de resposta na página e na API, perfil a perfil; o
    endereço antigo de cada tela só leva à nova (quem abre ou recusa é ela)."""
    base = papel.split('-')[0]
    de_a = not papel.endswith('de-b')
    locais = ['Shopping Centro'] if de_a else ['Hospital Norte']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta4c.{papel}@trino.com', base, locais=locais)
    c = fabrica.entrar(app_module, f'porta4c.{papel}@trino.com')
    le = base in ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')
    tudo = base in ('master', 'visualizador')       # o administrador e a diretoria
    a, b = hosp['local'], hosp['hosp']
    nao_le = 'Os relatórios são da supervisão, da gestão e da diretoria.'
    fora = 'Este contrato não está entre os seus contratos. Se precisa dele, peça ao administrador.'
    lista = (200, None) if le else (403, nao_le)
    painel = (200, None) if le else (403, 'O painel é da supervisão, da gestão e da diretoria.')

    def do_local(dele):
        if not le:
            return 403, nao_le
        return (200, None) if tudo or dele else (403, fora)
    esperado = {
        '/relatorios/': lista,
        '/relatorios/?mes=2026-09': lista,
        f'/relatorios/cliente/{a}/2026-09': do_local(de_a),
        f'/relatorios/cliente/{a}/xpto': do_local(de_a),
        f'/relatorios/cliente/{b}/2026-09': do_local(not de_a),
        # O local que não existe: 404 para quem lê relatórios; 403 para os demais.
        '/relatorios/cliente/999999/2026-09': (404, None) if le else (403, nao_le),
        '/painel': painel,
        '/painel?de=2026-09-01&ate=2026-09-30': painel,
    }
    assert list(esperado) == [t.format(**hosp) for t in TELAS]
    for tela, (codigo, frase) in esperado.items():
        r_api, r_nova = c.get('/api/v1' + tela), c.get('/novo' + tela)
        assert r_api.status_code == codigo, (papel, tela, r_api.status_code)
        assert r_nova.status_code == codigo, (papel, tela, r_nova.status_code)
        if codigo != 200:
            assert r_api.is_json and 'Lâmpada' not in _texto_do_json(r_api)
        if frase:
            assert r_api.get_json()['error'] == frase, (papel, tela)
        _leva_a_nova(c, tela)
    # A integração é só do administrador.
    r_api, r_nova = c.get('/api/v1/admin/integracao/'), c.get('/novo/admin/integracao/')
    if base == 'master':
        assert r_api.status_code == r_nova.status_code == 200
    else:
        assert r_nova.status_code == 302 and r_nova.headers['Location'] == '/novo/'
        for r in (r_api, c.post('/api/v1/admin/integracao/', data={'nome': 'x', 'todos': '1'}),
                  c.post('/api/v1/admin/integracao/1/revogar')):
            assert r.status_code == 403
            assert r.get_json() == {'error': 'Acesso restrito ao administrador.'}
    _leva_a_nova(c, '/admin/integracao/')


def test_o_cliente_do_portal_nao_entra(app_module, hosp):
    """A conta de cliente fica no portal: nem o endereço antigo a leva às telas."""
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    try:
        with app_module.app.app_context():
            fabrica.cliente(app_module, 'cliente.rel4c@gl.com', hosp['cliente'])
        c = fabrica.entrar_com_codigo(app_module, 'cliente.rel4c@gl.com')
        for tela in TELAS + ('/admin/integracao/',):
            tela = tela.format(**hosp)
            r_antigo, r_api, r_nova = c.get(tela), c.get('/api/v1' + tela), c.get('/novo' + tela)
            assert r_antigo.status_code == r_api.status_code == r_nova.status_code == 403, tela
            assert r_api.is_json and 'Lâmpada' not in _texto_do_json(r_api)
    finally:
        app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False


# ── Relatórios: os dados de cada tela ─────────────────────────────────────

def test_o_inicio_traz_os_locais_do_mes(app_module, cena, auth_client):  # noqa: F811
    from facilities.relatorios import cliente as rel
    from tests.conftest import CONTRATOS_SEMEADOS
    c = auth_client
    a = cena['local']
    r, j = _nova(c, f'/api/v1/relatorios/cliente/{a}/{MES}/liberar')
    assert r.status_code == 200, j
    with app_module.app.app_context():
        liberado_em = tempo.fmt(rel.relatorio_do_mes(a, SETEMBRO).liberado_em, '%d/%m %H:%M')
        ids = {nome: fabrica.local(nome).id for nome in CONTRATOS_SEMEADOS}
    atual = _mes_que_abre()
    # (a busca, o mês que abre): sem mês, ou com um mês errado, o mês ATUAL.
    for busca, mes in (('', atual), (f'?mes={MES}', SETEMBRO), ('?mes=xpto', atual),
                       ('?mes=2026-08', date(2026, 8, 1))):
        d = fabrica.ler(c, '/api/v1/relatorios/' + busca)
        assert d['mes'] == _ym(mes)
        assert d['nome_do_mes'] == f'{MESES[mes.month - 1]} de {mes.year}'
        # O mês em andamento não pode ser liberado: a tela diz isso e aponta
        # o mês que fechou.
        anterior = mes - timedelta(days=1)
        assert d['em_andamento'] is (mes == atual)
        assert d['nome_do_anterior'] == f'{MESES[anterior.month - 1].lower()} de {anterior.year}'
        assert d['links'] == {
            'anterior': '/novo/relatorios/?mes=' + _ym(mes - timedelta(days=1)),
            'seguinte': '/novo/relatorios/?mes=' + _ym(mes + timedelta(days=32))}
        # Os locais em ordem de nome, com o cliente de cada um; o endereço leva
        # ao relatório daquele local naquele mês. (O administrador vê também
        # os locais que outros testes da rodada deixaram: aqui, os semeados.)
        liberado = mes == SETEMBRO
        assert [x for x in d['locais'] if x['nome'] in ids] == [
            {'id': ids[nome], 'nome': nome, 'cliente': cliente,
             'url': f'/novo/relatorios/cliente/{ids[nome]}/{_ym(mes)}',
             'liberado': liberado and nome == 'Shopping Centro',
             'liberado_em': liberado_em if liberado and nome == 'Shopping Centro' else None}
            for nome, cliente in (('Condomínio Sul', 'Sem cliente'),
                                  ('Hospital Norte', 'Sem cliente'),
                                  ('Shopping Centro', 'Grupo GL'))]
        _leva_a_nova(c, '/relatorios/' + busca)
    assert re.fullmatch(r'\d\d/\d\d \d\d:\d\d', liberado_em)


def _corpo_de_setembro(app_module, cena, elogios):  # noqa: F811
    """O corpo do relatório de setembro do Shopping Centro (a cena de
    ``test_relatorio_cliente``), escrito como a tela mostra."""
    from app import db
    from facilities.chamados.models import Chamado, ChamadoAnexo
    from facilities.rotas.models import ExecucaoFoto
    with app_module.app.app_context():
        numero = db.session.get(Chamado, cena['chamado']).numero
        anexo = ChamadoAnexo.query.filter_by(chamado_id=cena['chamado']).one().id
        foto = ExecucaoFoto.query.one().id
    do_chamado = {'ref': f'chamado:{anexo}', 'url': f'/chamados/anexos/{anexo}',
                  'legenda': f'{numero} · Lâmpada queimada · depois'}
    da_rotina = {'ref': f'execucao:{foto}', 'url': f'/rotas/fotos/{foto}',
                 'legenda': 'Banheiro masculino 2º andar · Porta do banheiro · Banheiro · '
                            '14/09/2026 09:06'}
    return {
        # (50 da rotina + 100 dos chamados) / 2
        'nota': {'faixa': 'atencao', 'texto': '75,0 · Atenção'},
        # Tem nota: não há "sem nota" a explicar. Mês fechado: sem tarefa em
        # aberto, sem as colunas delas e sem projeção (teste de estresse).
        'sem_nota': None, 'rotinas_em_aberto': False, 'andamento': None,
        'rotinas_nota': NOTA_DAS_TAREFAS_EM_ABERTO,
        # Mês fechado: a coluna é "Previstas", sem a do mês inteiro (estresse 3).
        'rotinas_colunas': {'agenda': 'Previstas', 'do_mes': False, 'nota': None},
        'variacao': 'sem comparação com o mês anterior',
        'indicadores': [
            {'chave': 'aderencia', 'rotulo': 'Aderência à rota', 'pct': '50,0%', 'base': '1 de 2'},
            {'chave': 'ocorrencias', 'rotulo': 'Ocorrências no prazo', 'pct': '—',
             'base': 'sem movimento'},
            {'chave': 'visitas', 'rotulo': 'Visitas conformes', 'pct': '—',
             'base': 'sem movimento'},
            {'chave': 'chamados', 'rotulo': 'Chamados no prazo', 'pct': '100,0%',
             'base': '1 de 1'}],
        'rotinas': [{'ambiente': 'Banheiro masculino 2º andar', 'previstas': 2, 'no_prazo': 1,
                     'com_atraso': 0, 'nao_feitas': 1, 'vencidas': 0, 'a_vencer': 0,
                     'pct': '50,0%', 'previstas_no_mes': None}],
        'chamados': {
            'abertos': 1, 'resolvidos': 1, 'pendentes_no_fim': 0, 'pct_no_prazo': '100,0%',
            'tempo_medio': '24,0 h', 'lista_cortada': False,
            'lista': [{'numero': numero, 'titulo': 'Lâmpada queimada', 'categoria': 'Outro',
                       'aberto_em': '10/09 08:00', 'resolvido_em': '11/09 08:00',
                       'situacao': 'Fechado · no prazo'}]},
        'ncs': {'total': 1, 'corrigidas': 0, 'itens': [['Piso limpo?', 1]]},
        'ocorrencias': {'total': 0, 'resolvidas': 0, 'pct_no_prazo': '—', 'tempo_medio': '—'},
        'visitas': {'programadas': 0, 'feitas': 0, 'conformes': 0},
        'cobrancas': {'abertas': 0, 'respondidas': 0, 'no_prazo': 0, 'encerradas': 0},
        'elogios': elogios,
        'fotos': [do_chamado, da_rotina],
    }, do_chamado, da_rotina


# Os pedidos de limpeza do QR público (teste 360-2): nenhum nesta cena.
SEM_PEDIDOS_DE_LIMPEZA = {'total': 0, 'concluidos': 0, 'abertos': 0, 'tempo_medio': '—'}
SEM_ELOGIOS = {'total': 0, 'media': '—', 'comentarios': [],
               'pedidos_limpeza': SEM_PEDIDOS_DE_LIMPEZA}


def test_o_relatorio_traz_os_dados_do_mes(app_module, cena, auth_client):  # noqa: F811
    from app import db
    from facilities.rotas.models import ElogioPublico
    with app_module.app.app_context():
        for nota, texto in ((5, 'Banheiro impecável'), (1, None)):
            db.session.add(ElogioPublico(client_id=cena['local'], ponto_id=cena['ponto'], nota=nota,
                                         texto=texto,
                                         criado_em=datetime(2026, 9, 20, 15)))
        db.session.commit()
    c = auth_client
    a = cena['local']
    url = f'/relatorios/cliente/{a}/{MES}'
    d = fabrica.ler(c, '/api/v1' + url)
    # Duas avaliações (5 e 1): a média; só a que tem texto vira comentário.
    corpo, do_chamado, da_rotina = _corpo_de_setembro(app_module, cena, {
        'total': 2, 'media': '3,0',
        'comentarios': [{'nota': 5, 'estrelas': 'estrelas', 'texto': 'Banheiro impecável',
                         'onde': 'Banheiro masculino 2º andar · Porta do banheiro',
                         'quando': '20/09'}],
        'pedidos_limpeza': SEM_PEDIDOS_DE_LIMPEZA})
    assert d.pop('corpo') == corpo
    # A escolha das fotos: as candidatas do mês, as marcadas e o "até 12".
    assert d.pop('escolha') == {
        'automatica': True, 'fotos_max': 12,
        'todas': [dict(da_rotina, escolhida=True), dict(do_chamado, escolhida=True)]}
    assert d == {
        'mes': MES, 'nome_do_mes': 'Setembro de 2026', 'cliente': 'Grupo GL',
        'local': {'id': a, 'nome': 'Shopping Centro'}, 'liberado_em': None,
        'pode_gerir': True, 'mes_fechado': True, 'mudou': [], 'recado': '',
        # O PDF e o Excel: os endereços de sempre, no servidor.
        'links': {'inicio': f'/novo/relatorios/?mes={MES}', 'pdf': url + '/arquivo.pdf',
                  'xlsx': url + '/arquivo.xlsx',
                  # A prévia "como o cliente vê" (teste 360, 26/12/2026).
                  'previa': f'/novo{url}/previa'}}
    assert c.get(d['links']['pdf']).mimetype == 'application/pdf'
    _leva_a_nova(c, url)
    # O mês inválido vira o mês atual.
    d = fabrica.ler(c, f'/api/v1/relatorios/cliente/{a}/xpto')
    atual = _mes_que_abre()
    assert d['mes'] == _ym(atual)
    assert d['nome_do_mes'] == f'{MESES[atual.month - 1]} de {atual.year}'
    assert d['links']['pdf'] == f'/relatorios/cliente/{a}/{_ym(atual)}/arquivo.pdf'


def test_quem_so_le_nao_recebe_a_gestao_e_o_servidor_recusa(app_module, cena):  # noqa: F811
    from facilities.relatorios import cliente as rel
    sup = fabrica.entrar(app_module, 'sup.rel@trino.com')
    url = f"/relatorios/cliente/{cena['local']}/{MES}"
    d = fabrica.ler(sup, '/api/v1' + url)
    # Lê o mesmo relatório; a escolha das fotos e o "liberar" não vão.
    assert d['pode_gerir'] is False and d['escolha'] is None
    assert d['corpo'] == _corpo_de_setembro(app_module, cena, SEM_ELOGIOS)[0]
    for acao, dados, frase in (
            ('liberar', {}, 'Quem libera o relatório para o cliente é a gestão.'),
            ('recado', {'recado': 'Invasão'}, 'O recado ao cliente é da gestão do contrato.'),
            ('fotos', {'foto': 'x'}, 'Quem escolhe as fotos é a gestão do contrato.'),
            ('amostra', {}, 'Quem escolhe as fotos é a gestão do contrato.'),
            ('recolher', {}, 'Só a gestão recolhe um relatório liberado.')):
        _envio_antigo_saiu(sup, f'{url}/{acao}', data=dados)
        r, j = _nova(sup, f'/api/v1{url}/{acao}', data=dados)
        _confere(r, j, 'danger', frase, '/novo' + url)
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(cena['local'], SETEMBRO) is None


# ── Relatórios: os envios ─────────────────────────────────────────────────

def test_os_envios_do_relatorio_gravam_e_recusam(app_module, cena, auth_client):  # noqa: F811
    from app import db
    from facilities.relatorios import cliente as rel
    from facilities.rotas.models import ElogioPublico
    c = auth_client
    a = cena['local']
    url = f'/relatorios/cliente/{a}/{MES}'
    api, volta = '/api/v1' + url, '/novo' + url

    def envia(acao, tipo, texto, **kw):
        r, j = _nova(c, f'{api}/{acao}', **kw)
        _confere(r, j, tipo, texto, volta)

    # O formulário antigo saiu: nada é gravado por ele.
    for acao in ('recado', 'fotos', 'amostra', 'liberar', 'recolher'):
        _envio_antigo_saiu(c, f'{url}/{acao}', data={'recado': 'Pelo formulário antigo'})
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(a, SETEMBRO) is None
    envia('recado', 'success', 'Recado salvo.', data={'recado': 'Reforçamos o 2º andar.'})
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(a, SETEMBRO).recado == 'Reforçamos o 2º andar.'
    d = fabrica.ler(c, api)
    assert d['recado'] == 'Reforçamos o 2º andar.'
    _corpo, do_chamado, da_rotina = _corpo_de_setembro(app_module, cena, SEM_ELOGIOS)
    refs = [f['ref'] for f in d['escolha']['todas']]
    assert refs == [da_rotina['ref'], do_chamado['ref']]
    # Escolher as fotos, pelo formulário e em JSON: só a escolhida vai ao relatório.
    envia('fotos', 'success', 'Fotos do relatório salvas.', data={'foto': refs[:1]})
    envia('fotos', 'success', 'Fotos do relatório salvas.', json={'foto': refs[:1]})
    d = fabrica.ler(c, api)
    assert d['corpo']['fotos'] == [da_rotina]
    assert d['escolha'] == {'automatica': False, 'fotos_max': 12, 'todas': [
        dict(da_rotina, escolhida=True), dict(do_chamado, escolhida=False)]}
    envia('amostra', 'success', 'Voltou para a amostra automática de fotos.', data={})
    d = fabrica.ler(c, api)
    assert d['corpo']['fotos'] == [do_chamado, da_rotina] and d['escolha']['automatica'] is True
    # A mesma foto repetida conta uma vez só: 26 marcas de 2 fotos cabem no "até 12".
    envia('fotos', 'success', 'Fotos do relatório salvas.', json={'foto': refs * 13})
    d = fabrica.ler(c, api)
    assert [(f['ref'], f['escolhida']) for f in d['escolha']['todas']] == [
        (refs[0], True), (refs[1], True)]
    # Liberar o mês que ainda não acabou: a recusa da regra.
    aberto = _ym(tempo.hoje())
    r, j = _nova(c, f'/api/v1/relatorios/cliente/{a}/{aberto}/liberar')
    _confere(r, j, 'danger', 'O mês ainda não acabou: libere a partir do dia 1º do mês seguinte.',
             f'/novo/relatorios/cliente/{a}/{aberto}')
    assert fabrica.ler(c, f'/api/v1/relatorios/cliente/{a}/{aberto}')['mes_fechado'] is False
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(a, tempo.hoje().replace(day=1)) is None
    # Liberar; depois um número muda, e a tela avisa o que mudou desde a liberação.
    envia('liberar', 'success', 'Relatório liberado: o cliente já vê no portal, nesta versão.')
    with app_module.app.app_context():
        r = rel.relatorio_do_mes(a, SETEMBRO)
        assert r.liberado_em is not None and r.congelado_json
        liberado_em = tempo.fmt(r.liberado_em)
        db.session.add(ElogioPublico(client_id=a, ponto_id=cena['ponto'], nota=5,
                                     criado_em=datetime(2026, 9, 20, 15)))
        db.session.commit()
    d = fabrica.ler(c, api)
    assert d['liberado_em'] == liberado_em and re.fullmatch(r'\d\d/\d\d/\d{4} \d\d:\d\d',
                                                           liberado_em)
    assert d['mudou'] == [['Elogios do público', '0', '1']]
    envia('recolher', 'success', 'Relatório recolhido: o cliente deixa de ver até liberar de novo.')
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(a, SETEMBRO).liberado_em is None
    assert fabrica.ler(c, api)['liberado_em'] is None
    # Ação que não existe: 404.
    r = c.post(api + '/apagar')
    assert r.status_code == 404 and r.is_json


def test_quem_e_de_outro_local_nao_ve_nem_altera_o_relatorio(app_module, cena):  # noqa: F811
    from facilities.relatorios import cliente as rel
    fora = fabrica.entrar(app_module, 'fora.rel@trino.com')
    url = f"/api/v1/relatorios/cliente/{cena['local']}/{MES}"
    r = fora.get(url)
    assert r.status_code == 403 and r.is_json and 'Lâmpada' not in _texto_do_json(r)
    for acao in ('recado', 'fotos', 'amostra', 'liberar', 'recolher'):
        r = fora.post(f'{url}/{acao}', data={'recado': 'Invasão'})
        assert r.status_code == 403 and r.is_json, acao
    d = fora.get('/api/v1/relatorios/').get_json()
    assert cena['local'] not in [x['id'] for x in d['locais']]
    d = fora.get('/api/v1/painel').get_json()
    assert 'Shopping Centro' not in str(d)
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(cena['local'], SETEMBRO) is None


# ── O painel ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('quem', ['admin', 'sup.rel@trino.com'])
def test_o_painel_traz_as_notas_do_periodo(app_module, cena, auth_client, quem):  # noqa: F811
    from app import db
    from facilities.rotas.models import ElogioPublico
    from tests.conftest import CONTRATOS_SEMEADOS
    with app_module.app.app_context():
        db.session.add(ElogioPublico(client_id=cena['local'], ponto_id=cena['ponto'], nota=4,
                                     criado_em=datetime(2026, 9, 20, 15)))
        db.session.commit()
        ids = {nome: fabrica.local(nome).id for nome in CONTRATOS_SEMEADOS}
    gestao = quem == 'admin'
    c = auth_client if gestao else fabrica.entrar(app_module, quem)

    def so_os_semeados(d):
        """Quem vê todos os locais vê também os que outros testes da rodada
        deixaram (sem movimento, sem cliente): saem daqui, com a conta deles."""
        a_mais = [x for x in d['linhas'] if x['local'] not in ids]
        assert all(x == linha(x['local'], local_id=x['local_id'],
                              atrasadas_url=x['atrasadas_url']) for x in a_mais)
        d['linhas'] = [x for x in d['linhas'] if x['local'] in ids]
        for g in d['grupos']:
            g['linhas'] = [x for x in g['linhas'] if x['local'] in ids]
        d['resumo']['sem_dado'] -= len(a_mais)
        return d

    def linha(nome, **com):
        """A linha de um local sem movimento no período (e o que ``com`` trocar)."""
        return dict({'local': nome, 'local_id': ids.get(nome), 'nota': None, 'faixa': None,
                     'sem_nota': {'situacao': 'sem_movimento',
                                  'texto': 'sem movimento no período', 'detalhe': ''},
                     'indicadores': [None] * 4, 'elogios': None, 'atrasadas': 0,
                     # Nada atrasado agora (``facilities.atrasos``, estresse 3).
                     'atraso': None,
                     'atrasadas_url': f'/novo/demandas/?local={ids.get(nome)}&situacao=atrasada'},
                    **com)
    # Setembro do Shopping Centro: rotina 1 de 2, chamados 1 de 1, uma avaliação (4).
    shop = linha('Shopping Centro', nota='75,0 · Atenção', faixa='atencao', sem_nota=None,
                 indicadores=[{'pct': '50,0%', 'base': '1 de 2'}, None, None,
                              {'pct': '100,0%', 'base': '1 de 1'}],
                 elogios={'media': '4,0', 'total': 1})
    sul, norte = linha('Condomínio Sul'), linha('Hospital Norte')
    setembro = {
        'de': '2026-09-01', 'ate': '2026-09-30', 'de_br': '01/09/2026', 'ate_br': '30/09/2026',
        # Com nota primeiro; a gestão vê todos os locais, agrupados por cliente.
        'linhas': [shop, sul, norte] if gestao else [shop],
        'grupos': [{'cliente': 'Grupo GL', 'media': '75,0', 'linhas': [shop]},
                   {'cliente': 'Sem cliente', 'media': '—', 'linhas': [sul, norte]}]
        if gestao else None,
        'resumo': {'media': '75,0', 'faixas': [['Crítica', 0], ['Atenção', 1], ['Boa', 0]],
                   'sem_dado': 2 if gestao else 0, 'em_andamento': 0, 'base_insuficiente': 0}}
    hoje = tempo.hoje()
    # Nos últimos 30 dias o Shopping Centro não tem nada vencido nem encerrado,
    # mas tem um chamado em aberto (o da não conformidade do checklist): está
    # "em andamento", não "sem movimento" (teste de estresse).
    sem = linha('Shopping Centro', sem_nota={
        'situacao': 'em_andamento', 'texto': 'sem nota ainda',
        'detalhe': 'Há movimento no período: 1 chamado em aberto. '
                   'A nota só conta o que já venceu ou foi encerrado.'})
    # Sem período (ou com um período errado): os últimos 30 dias, sem nota.
    ultimos = {
        'de': (hoje - timedelta(days=29)).isoformat(), 'ate': hoje.isoformat(),
        'de_br': (hoje - timedelta(days=29)).strftime('%d/%m/%Y'),
        'ate_br': hoje.strftime('%d/%m/%Y'),
        'linhas': [sul, norte, sem] if gestao else [sem],
        'grupos': [{'cliente': 'Grupo GL', 'media': '—', 'linhas': [sem]},
                   {'cliente': 'Sem cliente', 'media': '—', 'linhas': [sul, norte]}]
        if gestao else None,
        'resumo': {'media': '—', 'faixas': [['Crítica', 0], ['Atenção', 0], ['Boa', 0]],
                   'sem_dado': 3 if gestao else 1, 'em_andamento': 1, 'base_insuficiente': 0}}
    # Mais de 366 dias: o período é cortado para um ano até o fim pedido.
    cortado = dict(setembro, de='2025-09-30', de_br='30/09/2025')
    for busca, esperado in (('?de=2026-09-01&ate=2026-09-30', setembro),
                            ('?de=2026-09-30&ate=2026-09-01', setembro),     # invertido
                            ('', ultimos), ('?de=xpto', ultimos),
                            ('?de=2020-01-01&ate=2026-09-30', cortado)):
        d = fabrica.ler(c, '/api/v1/painel' + busca)
        if gestao:
            d = so_os_semeados(d)
        assert d == dict(esperado, faixa_critica=70, faixa_boa=85, base_minima=5,
                         indicadores=INDICADORES), busca
        _leva_a_nova(c, '/painel' + busca)
    assert (date.fromisoformat(cortado['ate']) - date.fromisoformat(cortado['de'])).days == 365


# ── A integração ──────────────────────────────────────────────────────────

def test_a_lista_traz_as_chaves_os_acessos_e_os_locais(app_module, cena, auth_client):  # noqa: F811
    from app import db
    from facilities.integracao import servico
    from facilities.integracao.models import IntegracaoChave
    from tests.conftest import CONTRATOS_SEMEADOS
    c = auth_client
    textos = {}
    for nome, escolha in (('Produção', {'todos': '1'}),
                          ('Só o shopping', {'client_id': [str(cena['local'])]})):
        r, j = _nova(c, '/api/v1/admin/integracao/', data=dict(escolha, nome=nome))
        assert r.status_code == 200, j
        textos[nome] = j['chave']['texto']
    with app_module.app.app_context():
        ch = IntegracaoChave.query.filter_by(nome='Só o shopping').one()
        servico.revogar(ch)
        servico.registrar_acesso(None, 'locais', {'de': '2026-09-01', 'x': 'y'}, 401)
        db.session.commit()
        ids = {x.nome: x.id for x in IntegracaoChave.query.all()}
        locais = {nome: fabrica.local(nome).id for nome in CONTRATOS_SEMEADOS}
    d = fabrica.ler(c, '/api/v1/admin/integracao/')
    hoje = tempo.hoje().strftime('%d/%m/%Y')
    # Da chave, só o começo; a revogada continua na lista, marcada.
    assert d['chaves'] == [
        {'id': ids[nome], 'nome': nome, 'prefixo': f"fac_{textos[nome].split('_')[1]}_…",
         'locais': onde, 'criada_em': hoje, 'ultimo_uso_em': None, 'ativa': ativa}
        for nome, onde, ativa in (('Produção', 'todos os locais', True),
                                  ('Só o shopping', 'Shopping Centro', False))]
    # O acesso recusado fica registrado, só com os parâmetros conhecidos.
    [acesso] = d['acessos']
    assert re.fullmatch(hoje + r' \d\d:\d\d', acesso.pop('em'))
    assert isinstance(acesso.pop('id'), int)
    assert acesso == {'chave': 'chave inválida', 'rota': 'locais', 'parametros': 'de=2026-09-01',
                      'status': 401, 'itens': ''}
    # Os locais que uma chave nova pode ler, em ordem de nome (outros testes
    # da rodada deixam locais a mais: aqui, os semeados).
    assert [x for x in d['locais'] if x['nome'] in locais] == [
        {'id': locais[nome], 'nome': nome}
        for nome in ('Condomínio Sul', 'Hospital Norte', 'Shopping Centro')]
    _leva_a_nova(c, '/admin/integracao/')


def test_a_leitura_nunca_traz_o_texto_nem_o_hash_da_chave(app_module, cena, auth_client):  # noqa: F811
    from facilities.integracao.models import IntegracaoChave
    c = auth_client
    r, j = _nova(c, '/api/v1/admin/integracao/', json={'nome': 'Intelligence', 'todos': '1'})
    texto = j['chave']['texto']
    with app_module.app.app_context():
        hashes = [x.hash_chave for x in IntegracaoChave.query.all()]
    corpo = c.get('/api/v1/admin/integracao/').get_data(as_text=True)
    segredo = texto.split('_', 2)[2]
    for proibido in [texto, segredo] + hashes:
        assert proibido not in corpo
    assert 'hash' not in corpo
    # Também não sai na página nova (a casca) nem num recado guardado na sessão.
    assert texto not in c.get('/novo/admin/integracao/').get_data(as_text=True)
    with c.session_transaction() as s:
        assert texto not in str(dict(s))


def test_criar_e_revogar(app_module, cena, auth_client):  # noqa: F811
    from tests.test_paineis_integracao import _get
    from facilities.integracao.models import IntegracaoChave
    c = auth_client
    lista = '/novo/admin/integracao/'

    def chaves():
        with app_module.app.app_context():
            return {x.nome: (x.id, x.todos_os_locais, [l.id for l in x.locais], x.revogada_em)
                    for x in IntegracaoChave.query.all()}
    # Criar: a chave vai só nesta resposta, sem cópia e sem recado.
    criadas = {}
    for nome, escolha in (('De todos', {'todos': '1'}),
                          ('Nova', {'client_id': [str(cena['local'])]})):
        r, j = _nova(c, '/api/v1/admin/integracao/', data=dict(escolha, nome=nome))
        assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
        assert j['recados'] == [] and j['destino'] == lista and 'error' not in j
        assert j['chave']['nome'] == nome
        assert re.fullmatch(r'fac_[0-9a-f]{8}_[A-Za-z0-9_-]{20,}', j['chave']['texto'])
        with c.session_transaction() as s:
            assert not s.get('_flashes')
        assert _get(app_module, 'locais', j['chave']['texto']).status_code == 200
        criadas[nome] = j['chave']['texto']
    antes = chaves()
    kid = antes['Nova'][0]
    assert antes['Nova'][1:] == (False, [cena['local']], None)
    assert antes['De todos'][1:] == (True, [], None)
    # As recusas: sem nome, sem local.
    for dados, frase in (
            ({'nome': '', 'todos': '1'}, 'Dê um nome à chave (ex.: Trino Intelligence — produção).'),
            ({'nome': 'Sem local'}, 'Escolha os locais que a chave pode ler (ou "todos").')):
        r, j = _nova(c, '/api/v1/admin/integracao/', data=dados)
        _confere(r, j, 'danger', frase, lista)
        assert 'chave' not in j
    # Os formulários antigos saíram: não criam nem revogam.
    _envio_antigo_saiu(c, '/admin/integracao/', data={'nome': 'Pelo antigo', 'todos': '1'})
    _envio_antigo_saiu(c, f'/admin/integracao/{kid}/revogar')
    assert chaves() == antes
    # Revogar: a chave deixa de funcionar na hora.
    r, j = _nova(c, f'/api/v1/admin/integracao/{kid}/revogar')
    _confere(r, j, 'success', 'Chave "Nova" revogada: deixa de funcionar agora.', lista)
    assert _get(app_module, 'locais', criadas['Nova']).status_code == 401
    assert _get(app_module, 'locais', criadas['De todos']).status_code == 200
    # Revogar de novo (segunda aba, envio repetido): a data da revogação é
    # auditoria e não muda; a resposta diz que já estava revogada.
    revogada_em = chaves()['Nova'][3]
    assert revogada_em is not None
    r, j = _nova(c, f'/api/v1/admin/integracao/{kid}/revogar')
    _confere(r, j, 'info', f'A chave "Nova" já estava revogada desde {tempo.fmt(revogada_em)}. '
                           f'Nada mudou.', lista)
    assert chaves() == dict(antes, Nova=antes['Nova'][:3] + (revogada_em,))
    r = c.post('/api/v1/admin/integracao/999999/revogar')
    assert r.status_code == 404 and r.is_json


# ── Os endereços que levam a estas telas ──────────────────────────────────

def test_os_links_levam_as_telas_novas(app_module, cena, auth_client):  # noqa: F811
    from facilities.telas.cadastros import nova
    with app_module.app.app_context():
        assert nova('/relatorios/') == '/novo/relatorios/'
        assert nova('/relatorios/?mes=2026-09') == '/novo/relatorios/?mes=2026-09'
        assert nova('/relatorios/cliente/1/2026-09') == '/novo/relatorios/cliente/1/2026-09'
        # O PDF e o Excel continuam onde estão; o portal do cliente entrou na Fase 5.
        assert nova('/relatorios/cliente/1/2026-09/arquivo.pdf') == '/relatorios/cliente/1/2026-09/arquivo.pdf'
        assert nova('/relatorios/cliente/1/2026-09/arquivo.xlsx') == '/relatorios/cliente/1/2026-09/arquivo.xlsx'
        assert nova('/cliente/relatorios/1/2026-09') == '/novo/cliente/relatorios/1/2026-09'
        assert nova('/cliente/relatorios/1/2026-09/arquivo.pdf') == '/cliente/relatorios/1/2026-09/arquivo.pdf'
        assert nova('/painel') == '/novo/painel'
        assert nova('/painel?de=2026-09-01') == '/novo/painel?de=2026-09-01'
        assert nova('/painel-x') == '/painel-x' and nova('/painelzinho') == '/painelzinho'
        assert nova('/admin/integracao/') == '/novo/admin/integracao/'
        # (As pessoas do administrador entraram na Fase 6a; o armazenamento não muda.)
        assert nova('/admin/usuarios') == '/novo/admin/usuarios'
        assert nova('/admin/armazenamento') == '/admin/armazenamento'
        assert nova('/api/integracao/v1/locais') == '/api/integracao/v1/locais'
    # O menu leva às telas novas.
    c = auth_client
    menu = [i['url'] for g in fabrica.ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert {'/novo/painel', '/novo/relatorios/', '/novo/admin/integracao/'} <= set(menu)
    assert not {'/painel', '/relatorios/', '/admin/integracao/'} & set(menu)
    # A lista dos relatórios leva ao relatório de cada local, na tela nova; os
    # arquivos (PDF e Excel) continuam no endereço de sempre, que responde.
    d = fabrica.ler(c, f'/api/v1/relatorios/?mes={MES}')
    assert f"/novo/relatorios/cliente/{cena['local']}/{MES}" in [x['url'] for x in d['locais']]
    links = fabrica.ler(c, f"/api/v1/relatorios/cliente/{cena['local']}/{MES}")['links']
    assert links['xlsx'] == f"/relatorios/cliente/{cena['local']}/{MES}/arquivo.xlsx"
    assert c.get(links['xlsx']).status_code == 200
