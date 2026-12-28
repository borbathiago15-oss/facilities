"""O portal do cliente e as cobranças vistas pela equipe nas telas (Fase 5;
desde a Fase 6b.2 as telas do servidor saíram: estas são as únicas).

* sem login, 401 em JSON; as páginas pedem login;
* a porta: só a conta de cliente entra no portal (a equipe recebe 403), e a
  conta de cliente continua fora do resto das telas (só o portal e o
  ``/api/v1/eu`` da casca);
* local, chamado, relatório e cobrança de OUTRO cliente: 404, na página e na
  API, sem nada do outro na resposta;
* os dados que o cliente vê, e só eles (nada de custo, material, comentário
  interno, PDF de orçamento ou nome de quem é da equipe);
* os envios: o estado no banco, o recado e a recusa de cada regra, com o
  endereço de volta já na tela; o limite de cobranças por hora;
* o endereço antigo de cada página só leva à tela (302, com a mesma busca), e
  o envio do formulário antigo não existe mais.
"""
import json
from datetime import date, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_portal_cliente import COMENTARIO, MATERIAL, cena, liberado  # noqa: F401

MODULOS = ('facilities.telas.portal',)
PROIBIDOS = (MATERIAL, 'R$', COMENTARIO, 'Carla Coordenadora', 'orcamento', 'Eva Encarregada')
MESES = ('Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto',
         'Setembro', 'Outubro', 'Novembro', 'Dezembro')
ONDE = 'Shopping Centro · Banheiro masculino 2º andar · Porta do banheiro'
SO_O_CLIENTE = 'Esta parte do sistema é da equipe da Trino. Use o portal do cliente.'


def _data(dias):
    return (tempo.hoje() + timedelta(days=dias)).isoformat()


def _br(iso):
    """``AAAA-MM-DD`` como a tela escreve: ``DD/MM/AAAA``."""
    return date.fromisoformat(iso).strftime('%d/%m/%Y')


def _menos_de_24h():
    """A recusa do prazo curto (``portal.servico.prazo_escolhido``)."""
    return ('A coordenação precisa de pelo menos 24 horas: escolha uma data a partir de '
            f'{_br(_data(1))}.')


def _corpo(r):
    """O texto de uma resposta, para procurar o que NÃO pode estar nela. O
    JSON da API vem com os acentos escapados (``\\u00e2``): aqui, por extenso."""
    if r.is_json:
        return json.dumps(r.get_json(), ensure_ascii=False)
    return r.get_data(as_text=True)


def _recusa(c, url, dados, frase, destino):
    """A regra recusou o envio: 400, com a frase em ``error`` e nos recados, e
    o endereço de volta já na tela."""
    j = fabrica.enviar(c, url, dados, status=400)
    assert j == {'error': frase, 'recados': [{'tipo': 'danger', 'texto': frase}],
                 'destino': destino}, (url, j)


def _o_antigo_so_leva_a_tela(c, caminho):
    """O endereço antigo da página não tem tela nem porta: só leva à tela,
    com a mesma busca (a porta é a da tela e a da API)."""
    r = c.get(caminho)
    assert r.status_code == 302 and r.headers['Location'] == '/novo' + caminho, caminho


def _cliente(app_module):
    return fabrica.entrar_com_codigo(app_module, 'cliente@gl.com')


@pytest.fixture()
def mais(app_module, cena, liberado):  # noqa: F811
    """O relatório do mês passado liberado; uma cobrança respondida; um aviso
    pelo QR resolvido; o Hospital Norte de OUTRO cliente, com chamado,
    cobrança e relatório liberado."""
    from app import User, db
    from facilities.cadastros import servico as cad
    from facilities.chamados import servico as chs
    from facilities.portal import servico as portal
    from facilities.relatorios import cliente as rel
    from facilities.rotas import ocorrencias
    from facilities.cadastros.models import PontoInspecao
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        passado = rel.mes_anterior(tempo.hoje().replace(day=1))
        rel.salvar_recado(cena['local'], passado, 'Recado ao GL', admin)
        rel.liberar(cena['local'], passado, admin)
        cob = portal.abrir(db.session.get(User, cena['cli']), {
            'client_id': str(cena['local']), 'titulo': 'Vidros', 'texto': 'Limpar os vidros',
            'prazo': _data(3)})
        db.session.flush()
        portal.responder(db.session.get(User, cena['coord']), cob, {'texto': 'Vidros limpos.'})
        ponto = db.session.get(PontoInspecao, cena['ponto'])
        oc = ocorrencias.abrir(ponto, 'sujo', 'Pia entupida', None)
        db.session.flush()
        ocorrencias.resolver(oc, db.session.get(User, cena['coord']), 'Desentupida')
        # O outro cliente.
        emp = cad.salvar_empresa(None, {'nome': 'Outra empresa'}, None)
        hn = cad.salvar_contratante(None, {'nome': 'Grupo HN', 'empresa_id': emp.id}, None)
        db.session.flush()
        hosp = fabrica.local('Hospital Norte')
        hosp.contratante_id = hn.id
        cli_hn = fabrica.cliente(app_module, 'cliente@hn.com', hn.id)
        # O Hospital Norte não tem ninguém na rota nem encarregado: o chamado
        # aberto à mão espera na fila que quem abre escolhe (não atribuído).
        ch_hn = chs.abrir(db.session.get(User, cena['outro']), hosp.id, 'Segredo do HN',
                          fila='manutencao')
        db.session.flush()
        cob_hn = portal.abrir(db.session.get(User, cli_hn), {
            'client_id': str(hosp.id), 'titulo': 'Segredo do HN', 'texto': 'x',
            'prazo': _data(3)})
        rel.liberar(hosp.id, passado, admin)
        db.session.commit()
        cena.update(mes=passado.strftime('%Y-%m'), cobranca=cob.id, aviso=oc.id,
                    hosp=hosp.id, chamado_hn=ch_hn.id, cobranca_hn=cob_hn.id)
    return cena


# Responsável, previsão e próximo passo (``facilities.responsavel``): toda
# cobrança e todo chamado em aberto mostram os três. O cliente vê a função
# ("Equipe da operação"), nunca o nome de quem é da equipe.
EQUIPE = 'Equipe da operação'
DATA_ERRADA = ('A data inicial “xpto” não é uma data válida. Escolha a data no calendário '
               '(dia, mês e ano) e tente de novo.')


def _resolve(nome=EQUIPE, rotulo=EQUIPE, papel='encarregado', regra='encarregado da operação',
             pessoa=None):
    """Quem resolve, como a tela recebe (``responsavel.exibir``)."""
    return {'id': pessoa, 'nome': nome, 'papel': papel, 'regra': regra, 'rotulo': rotulo,
            'atribuido': True, 'motivo': None, 'acao': None, 'acompanha': None}


def _ja_foi(texto):
    """A "previsão" do que já aconteceu (respondida, resolvido): só o texto."""
    return {'quando': None, 'texto': texto, 'tem': True, 'vencida': False, 'motivo': None,
            'acao': None}


def _vidros_respondida():
    return _ja_foi(f'Respondida em {_br(_data(0))} (o prazo era {_br(_data(3))})')


def _acompanha_vidros():
    """A cobrança respondida, para o cliente: falta ele confirmar ou reabrir."""
    return {'responsavel': _resolve(), 'previsao': _vidros_respondida(),
            'proximo_passo': 'Leia a resposta e confirme que ficou bom, ou reabra com uma '
                             'data nova.'}


def _vidros(m):
    """A cobrança respondida do ``mais``, como o cliente a vê nas listas."""
    cid = m['cobranca']
    return {'id': cid, 'numero': f'CB-{cid:05d}', 'titulo': 'Vidros', 'local': 'Shopping Centro',
            'prazo': _br(_data(3)),
            'situacao': {'classe': 'text-bg-primary', 'texto': 'Respondida — confirme ou reabra'},
            'acompanhamento': _acompanha_vidros(),
            'url': f'/novo/cliente/cobrancas/{cid}'}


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
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'GET']) == 9
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 9
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


def _telas_do_cliente(m):
    a, h = m['local'], m['hosp']
    return [
        # (o caminho, código para o cliente de A) — a página é o caminho
        # abaixo de /novo e a API abaixo de /api/v1
        ('/cliente/', 200),
        ('/cliente/?de=2026-01-01&ate=2026-01-31', 200),
        (f'/cliente/locais/{a}', 200),
        (f'/cliente/locais/{h}', 404),
        ('/cliente/locais/999999', 404),
        (f"/cliente/chamados/{m['chamado']}", 200),
        (f"/cliente/chamados/{m['chamado_hn']}", 404),
        ('/cliente/chamados/999999', 404),
        ('/cliente/relatorios', 200),
        (f"/cliente/relatorios/{a}/{m['mes']}", 200),
        (f"/cliente/relatorios/{h}/{m['mes']}", 404),
        (f'/cliente/relatorios/{a}/2020-01', 404),      # não liberado
        ('/cliente/cobrancas', 200),
        ('/cliente/cobrancas?aba=qr', 200),
        ('/cliente/cobrancas?aba=qr&situacao=resolvida', 200),
        (f"/cliente/cobrancas/{m['cobranca']}", 200),
        (f"/cliente/cobrancas/{m['cobranca_hn']}", 404),
        ('/cliente/cobrancas/999999', 404),
    ]


def test_a_porta_do_cliente(app_module, mais):
    c = _cliente(app_module)
    for caminho, codigo in _telas_do_cliente(mais):
        r_api, r_nova = c.get('/api/v1' + caminho), c.get('/novo' + caminho)
        assert r_api.status_code == r_nova.status_code == codigo, \
            (caminho, r_api.status_code, r_nova.status_code)
        _o_antigo_so_leva_a_tela(c, caminho)
        corpo = _corpo(r_api)
        assert 'Segredo do HN' not in corpo and 'Grupo HN' not in corpo, caminho
        assert 'Hospital Norte' not in corpo, caminho
        if codigo != 200:
            assert r_api.is_json
    # O cliente do outro contratante não vê nada de A, na página e na API.
    hn = fabrica.entrar_com_codigo(app_module, 'cliente@hn.com')
    a = mais['local']
    for caminho in (f'/cliente/locais/{a}', f"/cliente/chamados/{mais['chamado']}",
                    f"/cliente/relatorios/{a}/{mais['mes']}",
                    f"/cliente/cobrancas/{mais['cobranca']}"):
        assert hn.get('/api/v1' + caminho).status_code == \
            hn.get('/novo' + caminho).status_code == 404, caminho
    for caminho in ('/cliente/', '/cliente/cobrancas', '/cliente/cobrancas?aba=qr',
                    '/cliente/relatorios'):
        r = hn.get('/api/v1' + caminho)
        assert r.status_code == 200, caminho
        corpo = _corpo(r)
        for de_a in ('Shopping Centro', 'Vidros', 'Pia entupida', 'Lâmpada'):
            assert de_a not in corpo, (caminho, de_a)


@pytest.mark.parametrize('papel', ['master', 'gerente', 'pleno', 'supervisor', 'visualizador',
                                   'encarregado', 'tecnico'])
def test_a_equipe_nao_abre_o_portal_novo(app_module, mais, papel):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta5.{papel}@trino.com', papel,
                       locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, f'porta5.{papel}@trino.com')
    for caminho, codigo in _telas_do_cliente(mais):
        if codigo != 200:
            continue
        r_api = c.get('/api/v1' + caminho)
        assert r_api.status_code == c.get('/novo' + caminho).status_code == 403, (papel, caminho)
        assert r_api.is_json and 'Vidros' not in _corpo(r_api)
        _o_antigo_so_leva_a_tela(c, caminho)
    r = c.post('/api/v1/cliente/cobrancas', data={'client_id': mais['local'], 'titulo': 'x',
                                                   'texto': 'x', 'prazo': _data(3)})
    assert r.status_code == 403 and r.is_json
    r = c.post(f"/api/v1/cliente/cobrancas/{mais['cobranca']}/confirmar")
    assert r.status_code == 403 and r.is_json
    from app import db
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        assert db.session.get(Cobranca, mais['cobranca']).status == 'respondida'
        assert Cobranca.query.filter_by(titulo='x').count() == 0


# (O Início, ``/novo/``, leva o cliente ao portal — Fase 6a,
# ``tests/test_telas_conta.py``; a API dele, ``/api/v1/inicio``, continua
# fechada.)
@pytest.mark.parametrize('url', ['/novo/chamados/', '/novo/painel', '/novo/cobrancas/',
                                 '/novo/relatorios/', '/novo/app', '/api/v1/chamados/',
                                 '/api/v1/cobrancas/', '/api/v1/painel', '/api/v1/campo/inicio',
                                 '/api/v1/relatorios/', '/api/v1/inicio',
                                 '/novo/admin/usuarios', '/api/v1/admin/usuarios',
                                 '/api/v1/qualquer'])
def test_o_cliente_continua_fora_do_resto_das_telas_novas(app_module, mais, url):
    c = _cliente(app_module)
    r = c.get(url)
    assert r.status_code == 403, url
    assert 'Lâmpada' not in _corpo(r)
    if url.startswith('/api/'):
        assert r.is_json


def test_o_eu_da_casca_do_cliente(app_module, mais):
    d = _cliente(app_module).get('/api/v1/eu').get_json()
    assert d['cliente'] is True and d['links']['inicio'] == '/novo/cliente/'
    itens = [(i['rotulo'], i['url']) for g in d['menu'] for i in g['itens']]
    assert itens == [('Suas operações', '/novo/cliente/'),
                     ('Cobranças', '/novo/cliente/cobrancas'),
                     ('Relatórios', '/novo/cliente/relatorios')]
    assert 'Chamados' not in [rotulo for rotulo, _ in itens]


def test_sem_segunda_etapa_ou_com_o_portal_desligado(app_module, mais):
    from facilities import MSG_SEGUNDA_ETAPA_DO_CLIENTE
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cliente@gl.com', mais['cliente'], segunda_etapa=False)
        antes = Cobranca.query.count()
    c = fabrica.entrar(app_module, 'cliente@gl.com')
    # Sem a segunda etapa, nada do portal: nem os dados, nem os envios. A
    # recusa diz o porquê e para onde ir (a tela de segurança).
    trava = {'error': MSG_SEGUNDA_ETAPA_DO_CLIENTE, 'destino': '/novo/conta/seguranca'}
    assert 'segunda etapa' in trava['error']
    for url in ('/api/v1/cliente/', f"/api/v1/cliente/locais/{mais['local']}",
                '/api/v1/cliente/cobrancas', f"/api/v1/cliente/cobrancas/{mais['cobranca']}",
                '/api/v1/cliente/relatorios'):
        r = c.get(url)
        assert r.status_code == 403 and r.is_json and r.get_json() == trava, url
    r = c.post('/api/v1/cliente/cobrancas', data={
        'client_id': mais['local'], 'titulo': 'Sem a segunda etapa', 'texto': 'x',
        'prazo': _data(3)})
    assert r.status_code == 403 and r.get_json() == trava
    r = c.post(f"/api/v1/cliente/cobrancas/{mais['cobranca']}/confirmar")
    assert r.status_code == 403 and r.get_json() == trava
    from app import db
    with app_module.app.app_context():
        assert Cobranca.query.count() == antes
        assert db.session.get(Cobranca, mais['cobranca']).status == 'respondida'
    for pagina in ('/novo/cliente/', '/novo/cliente/cobrancas', '/cliente/'):
        r = c.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/conta/seguranca', pagina
    # A casca da tela de segurança abre (o nome, o perfil e o menu), sem nada
    # dos dados do portal.
    r = c.get('/api/v1/eu')
    assert r.status_code == 200 and r.get_json()['cliente'] is True
    for dado in ('Shopping Centro', 'Vidros', 'Lâmpada'):
        assert dado not in _corpo(r)
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cliente@gl.com', mais['cliente'])
    c = _cliente(app_module)
    assert c.get('/api/v1/cliente/').status_code == 200
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False
    r = c.get('/api/v1/cliente/')
    assert r.status_code == 401 and r.is_json
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    assert c.get('/api/v1/cliente/').status_code == 401        # a sessão caiu


# ── O que o cliente vê: os dados dele, e só eles ──────────────────────────

def _sem_nada_da_equipe(corpo):
    for p in PROIBIDOS:
        assert p not in corpo, p


def test_o_inicio_traz_os_locais_a_nota_e_as_cobrancas(app_module, mais):
    c = _cliente(app_module)
    a = mais['local']
    padrao = (_data(-29), _data(0))                      # os últimos 30 dias, até hoje
    # Teste de estresse 2: 1 chamado e 1 aviso do QR resolvidos no prazo, num
    # período ainda aberto, não dão nota (nem "100,0 · Boa", nem "0,0 ·
    # Crítica"): o portal diz que a base é pequena, com o que há.
    pequena = {'situacao': 'base_insuficiente', 'texto': 'sem nota ainda: base pequena',
               'detalhe': 'Só 2 itens apurados no período (avisos pelo QR no prazo: 1 de 1; '
                          'chamados no prazo: 1 de 1). A nota aparece com pelo menos 5 '
                          'itens apurados ou quando o período fechar: com tão pouco, um '
                          'item só decidiria a nota.'}
    # Sem nada no período é "Sem dados" (ausência não é nota zero), com o porquê.
    nada = {'situacao': 'sem_movimento', 'texto': 'Sem dados: sem movimento no período',
            'detalhe': 'Nada para medir no período: nenhuma tarefa da rota, aviso pelo QR, '
                       'visita ou chamado. A nota aparece quando houver o que medir.'}
    # A data errada é recusada com o motivo: não vira os últimos 30 dias.
    r = c.get('/api/v1/cliente/?de=xpto')
    assert r.status_code == 400 and r.get_json() == {'error': DATA_ERRADA}
    for busca, (de, ate), sem_nota in (
            ('', padrao, pequena),
            ('?de=2026-01-01&ate=2026-01-31', ('2026-01-01', '2026-01-31'), nada)):
        r = c.get('/api/v1/cliente/' + busca)
        _sem_nada_da_equipe(_corpo(r))
        assert r.get_json() == {
            'de': de, 'ate': ate, 'de_br': _br(de), 'ate_br': _br(ate),
            # Só as cobranças em andamento, cada uma com a situação e o prazo.
            'cobrancas': [_vidros(mais)],
            # Só os locais do cliente; sem movimento no período, sem nota.
            'linhas': [{'id': a, 'nome': 'Shopping Centro', 'nota': None, 'abertos': 0,
                        # A operação de teste viria com o selo (esta não é).
                        'de_teste': None,
                        # Os avisos do público pelo QR em aberto no local.
                        'avisos_qr': 0,
                        # Atrasados agora: os chamados e as cobranças do
                        # cliente com o prazo vencido (estresse 3).
                        'atrasados': 0, 'atrasados_texto': '',
                        # Sem nota em janeiro: não houve nada (não é "em andamento").
                        'sem_nota': sem_nota,
                        'url': f'/novo/cliente/locais/{a}?de={de}&ate={ate}'}],
            'links': {'cobrancas': '/novo/cliente/cobrancas'},
        }, busca
    # Os chamados em aberto de cada local.
    from app import User, db
    from facilities.chamados import servico as chs
    with app_module.app.app_context():
        chs.abrir(db.session.get(User, mais['coord']), a, 'Torneira pingando')
        db.session.commit()
    [linha] = fabrica.ler(c, '/api/v1/cliente/')['linhas']
    assert linha['abertos'] == 1
    # A operação de teste continua na tela do cliente dela, com o selo.
    with app_module.app.app_context():
        fabrica.local().de_teste = True
        db.session.commit()
    [linha] = fabrica.ler(c, '/api/v1/cliente/')['linhas']
    assert linha['de_teste'] == 'Teste — fora dos indicadores'
    assert fabrica.ler(c, f'/api/v1/cliente/locais/{a}')['de_teste'] == linha['de_teste']
    with app_module.app.app_context():
        fabrica.local().de_teste = False
        db.session.commit()
    # A cobrança encerrada sai do início.
    fabrica.enviar(c, f"/api/v1/cliente/cobrancas/{mais['cobranca']}/confirmar")
    assert fabrica.ler(c, '/api/v1/cliente/')['cobrancas'] == []


def test_o_local_traz_indicadores_chamados_e_checklists(app_module, mais):
    from app import db
    from facilities.chamados.models import Chamado
    from facilities.rotas.models import Execucao
    c = _cliente(app_module)
    a, ch, ex, foto = mais['local'], mais['chamado'], mais['execucao'], mais['foto_checklist']
    foto_do_chamado = mais['foto']
    with app_module.app.app_context():
        resolvido = tempo.fmt(db.session.get(Chamado, ch).resolvido_em, '%d/%m %H:%M')
        concluida = tempo.fmt(db.session.get(Execucao, ex).concluida_em)
    r = c.get(f'/api/v1/cliente/locais/{a}')
    _sem_nada_da_equipe(_corpo(r))
    d = r.get_json()
    assert d['local'] == {'id': a, 'nome': 'Shopping Centro'}
    # Cliente › Contrato › Operação: cada nível com o nome dele (o contrato
    # único tem o nome do cliente e não se repete).
    assert d['cabecalho'] == [['Cliente:', 'Grupo GL'], ['Operação:', 'Shopping Centro']]
    assert d['de_teste'] is None
    assert (d['de'], d['ate']) == (_data(-29), _data(0))
    assert (d['de_br'], d['ate_br']) == (_br(_data(-29)), _br(_data(0)))
    # A data errada é recusada com o motivo: não vira os últimos 30 dias.
    r = c.get(f'/api/v1/cliente/locais/{a}?de=xpto')
    assert r.status_code == 400 and r.get_json() == {'error': DATA_ERRADA}
    # Teste de estresse 2: com 2 itens apurados e o período em aberto, sem nota.
    assert d['nota'] is None and d['sem_nota']['situacao'] == 'base_insuficiente'
    assert [(i['chave'], i['rotulo'], i['pct'], i['base']) for i in d['indicadores']] == [
        # Sem tarefa da rota nem visita no período: "Sem dados" (não zero).
        ('aderencia', 'Aderência à rota', 'Sem dados', 'nada a medir'),
        # O aviso do público do período: o cliente não definiu prazo, vale o SLA
        # padrão da categoria (teste de estresse) — resolvido dentro dele.
        ('ocorrencias', 'Avisos pelo QR no prazo', '100,0%', '1 de 1'),
        ('visitas', 'Visitas conformes', 'Sem dados', 'nada a medir'),
        ('chamados', 'Chamados no prazo', '100,0%', '1 de 1')]
    assert d['chamados'] == [{
        'id': ch, 'numero': f'OS-{ch:05d}', 'titulo': 'Lâmpada queimada no hall',
        'situacao': 'Resolvido — aguardando confirmação', 'atrasado': False,
        'fotos': 1,                                   # só a foto: o PDF não conta
        # A evidência à vista do cliente: as MESMAS fotos da contagem, pelo
        # endereço do portal que já existe (o PDF de orçamento não vem).
        'fotos_lista': [{'id': foto_do_chamado, 'url': f'/cliente/fotos/chamado/{foto_do_chamado}',
                         'alt': 'Foto do serviço feito', 'legenda': 'Depois'}],
        # Resolvido: não há o que acompanhar (o "quando" já diz).
        'acompanhamento': None,
        'quando': f'resolvido {resolvido}', 'url': f'/novo/cliente/chamados/{ch}'}]
    assert c.get(d['chamados'][0]['fotos_lista'][0]['url']).mimetype == 'image/png'
    assert d['execucoes'] == [{
        'id': ex, 'onde': 'Banheiro masculino 2º andar · Porta do banheiro',
        # R5: a função, não o nome.
        'detalhe': f'Checklist do banheiro · {concluida} · Encarregado',
        'nao_conformes': 0,
        'fotos': [{'id': foto, 'url': f'/cliente/fotos/checklist/{foto}',
                   'alt': 'Foto depois do checklist'}]}]
    assert d['visitas'] == [] and d['documentos'] == []
    # As fotos e os POP/FIT continuam servidos pelo servidor.
    assert c.get(d['execucoes'][0]['fotos'][0]['url']).status_code == 200
    assert d['links'] == {'inicio': '/novo/cliente/',
                          'cobrar': f'/novo/cliente/cobrancas?local={a}'}
    # O chamado EM ABERTO mostra quem resolve (a função, sem o nome), para
    # quando e o que acontece agora.
    from app import User
    from facilities.chamados import servico as chs
    with app_module.app.app_context():
        novo = chs.abrir(db.session.get(User, mais['coord']), a, 'Torneira pingando')
        db.session.commit()
        nid, prazo = novo.id, novo.prazo
        assert novo.responsavel_id == mais['enc'] and prazo is not None
    r = c.get(f'/api/v1/cliente/locais/{a}')
    _sem_nada_da_equipe(_corpo(r))
    [aberto] = [x for x in r.get_json()['chamados'] if x['id'] == nid]
    assert aberto['quando'] == 'prazo ' + tempo.fmt(prazo, '%d/%m %H:%M')
    assert aberto['fotos'] == 0 and aberto['fotos_lista'] == []
    acomp = aberto['acompanhamento']
    assert acomp['responsavel'] == _resolve(papel='atribuido', regra=None)
    assert acomp['previsao']['tem'] is True and acomp['previsao']['vencida'] is False
    assert acomp['previsao']['texto'] and acomp['previsao']['motivo'] is None
    assert acomp['proximo_passo'] == 'A equipe vai atender o chamado.'
    # Sem prazo combinado, a tela diz isso, o motivo e o que o cliente pode fazer.
    with app_module.app.app_context():
        db.session.get(Chamado, nid).prazo = None
        db.session.commit()
    [aberto] = [x for x in fabrica.ler(c, f'/api/v1/cliente/locais/{a}')['chamados']
                if x['id'] == nid]
    assert aberto['quando'] == 'sem prazo combinado'
    assert aberto['acompanhamento']['previsao'] == {
        'quando': None, 'texto': 'Sem previsão', 'tem': False, 'vencida': False,
        'motivo': 'este chamado não tem prazo combinado',
        'acao': 'Se precisar de uma data, abra uma cobrança com o prazo que você quer.'}
    assert fabrica.ler(c, f'/api/v1/cliente/chamados/{nid}')['prazo'] == 'Sem prazo combinado'


def test_o_chamado_traz_so_o_que_o_cliente_pode_ver(app_module, mais):
    from app import db
    from facilities.chamados.models import Chamado
    c = _cliente(app_module)
    a, cid, foto = mais['local'], mais['chamado'], mais['foto']
    with app_module.app.app_context():
        ch = db.session.get(Chamado, cid)
        assert ch.prazo is not None
        aberto, prazo, resolvido = (tempo.fmt(x) for x in (ch.aberto_em, ch.prazo,
                                                           ch.resolvido_em))
    r = c.get(f'/api/v1/cliente/chamados/{cid}')
    _sem_nada_da_equipe(_corpo(r))
    # Estes campos e nenhum outro: nada da trilha, do custo, de quem atendeu.
    assert r.get_json() == {
        'id': cid, 'numero': f'OS-{cid:05d}', 'titulo': 'Lâmpada queimada no hall',
        'situacao': 'Resolvido — aguardando confirmação', 'categoria': 'Outro', 'onde': 'Hall',
        'aberto_em': aberto, 'prazo': prazo, 'aguardando': False, 'resolvido_em': resolvido,
        'solucao': 'Lâmpada trocada',
        # Quem resolveu (a função, sem o nome), quando e o que falta.
        'acompanhamento': {
            'responsavel': _resolve(papel='atribuido', regra=None),
            'previsao': _ja_foi(f'Resolvido em {resolvido}'),
            'proximo_passo': 'A equipe resolveu; quem abriu o chamado confirma se ficou bom.'},
        # Só a foto (o PDF anexado é o orçamento).
        'fotos': [{'id': foto, 'url': f'/cliente/fotos/chamado/{foto}',
                   'alt': 'Foto do serviço feito', 'legenda': 'Depois'}],
        'local': {'id': a, 'nome': 'Shopping Centro'},
        'links': {'inicio': '/novo/cliente/', 'local': f'/novo/cliente/locais/{a}',
                  'cobrar': f'/novo/cliente/cobrancas?local={a}'},
    }


def test_o_relatorio_liberado_e_so_o_corpo_do_cliente(app_module, mais):
    c = _cliente(app_module)
    a, mes = mais['local'], mais['mes']
    passado = date.fromisoformat(mes + '-01')
    nome_do_mes = f'{MESES[passado.month - 1]} de {passado.year}'
    pdf = f'/cliente/relatorios/{a}/{mes}/arquivo.pdf'
    d = fabrica.ler(c, '/api/v1/cliente/relatorios')
    assert [{k: x[k] for k in ('mes', 'local', 'url', 'pdf')} for x in d['relatorios']] == [
        {'mes': nome_do_mes, 'local': 'Shopping Centro',
         'url': f'/novo/cliente/relatorios/{a}/{mes}', 'pdf': pdf}]
    url = f'/api/v1/cliente/relatorios/{a}/{mes}'
    r = c.get(url)
    _sem_nada_da_equipe(_corpo(r))
    d = r.get_json()
    # O recado e o corpo, sem nada da gestão (liberar, a escolha das fotos, o
    # que mudou).
    assert set(d) == {'local', 'mes', 'nome_do_mes', 'recado', 'corpo', 'links'}
    assert d['local'] == {'id': a, 'nome': 'Shopping Centro'}
    assert (d['mes'], d['nome_do_mes'], d['recado']) == (mes, nome_do_mes, 'Recado ao GL')
    assert d['links'] == {'inicio': '/novo/cliente/relatorios', 'pdf': pdf,
                          'xlsx': f'/cliente/relatorios/{a}/{mes}/arquivo.xlsx'}
    corpo = d['corpo']
    assert set(corpo) == {'nota', 'sem_nota', 'variacao', 'variacao_sentido', 'cabecalho',
                          'periodo', 'de_teste', 'indicadores', 'rotinas',
                          'rotinas_em_aberto', 'rotinas_nota', 'rotinas_colunas', 'andamento',
                          'chamados', 'ncs', 'ocorrencias', 'visitas', 'cobrancas',
                          'linhas_do_mes', 'elogios', 'fotos', 'fotos_total'}
    # Mês fechado e sem nada: "Sem dados" (não nota zero), com o porquê; sem
    # projeção.
    assert corpo['sem_nota'] == {
        'situacao': 'sem_movimento', 'texto': 'Sem dados: sem movimento no mês',
        'detalhe': 'Nada para medir no mês: nenhuma tarefa da rota, aviso pelo QR, visita ou '
                   'chamado. A nota aparece quando houver o que medir.'}
    assert corpo['andamento'] is None and corpo['rotinas_em_aberto'] is False
    # O relatório só é liberado com o mês fechado, e é isso que o cliente lê.
    fim = date.fromisoformat(_data(0)).replace(day=1) - timedelta(days=1)
    assert corpo['periodo'] == {
        'situacao': 'fechado', 'rotulo': 'Mês fechado',
        'texto': f'Mês fechado: de {passado:%d/%m} a {fim:%d/%m/%Y}.'}
    assert corpo['cabecalho'] == [['Cliente:', 'Grupo GL'], ['Operação:', 'Shopping Centro']]
    assert corpo['de_teste'] is None
    # O mês passado não teve movimento (a cena é toda de hoje); o relatório
    # com números está em ``tests/test_relatorio_cliente.py``.
    assert corpo['nota'] is None and corpo['variacao_sentido'] is None
    assert corpo['variacao'] == ('Variação sobre o mês anterior: Sem dados (falta a nota de um '
                                 'dos dois meses para comparar).')
    assert [(i['rotulo'], i['pct'], i['base']) for i in corpo['indicadores']] == [
        (rotulo, 'Sem dados', 'nada a medir') for rotulo in (
            'Aderência à rota', 'Avisos pelo QR no prazo', 'Visitas conformes',
            'Chamados no prazo')]
    assert corpo['rotinas'] == [] and corpo['fotos'] == [] and corpo['chamados']['lista'] == []
    assert corpo['fotos_total'] == 0
    assert corpo['linhas_do_mes'] == [
        ['Avisos pelo QR', 'Nenhum aviso recebido no mês.'],
        ['Visitas de supervisão', 'Nenhuma visita prevista no mês.'],
        ['Cobranças do cliente', 'Nenhuma cobrança aberta no mês.']]
    # Sem avaliação nenhuma, a média é "Sem dados" — nunca 0,0.
    assert corpo['elogios'] == {
        'total': 0, 'media': 'Sem dados', 'comentarios': [],
        'resumo': 'Média de estrelas: Sem dados — nenhuma avaliação pelo QR no mês.',
        # Os pedidos de limpeza do QR público (teste 360-2).
        'pedidos_limpeza': {'total': 0, 'concluidos': 0, 'abertos': 0,
                            'tempo_medio': 'Sem dados'},
        'pedidos_limpeza_resumo': None}
    # O PDF e o Excel continuam servidos pelo servidor.
    assert c.get(pdf).mimetype == 'application/pdf'
    # Congelado: o recado que a gestão muda depois não chega ao cliente.
    from app import User, db
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        rel.salvar_recado(a, rel.mes_de(mes), 'Recado novo', admin)
        db.session.commit()
    assert fabrica.ler(c, url)['recado'] == 'Recado ao GL'


def test_as_cobrancas_trazem_a_lista_e_o_que_o_formulario_precisa(app_module, mais):
    c = _cliente(app_module)
    a = mais['local']
    for busca, escolhido in (('', None), (f'?local={a}', a), ('?local=xpto', None)):
        r = c.get('/api/v1/cliente/cobrancas' + busca)
        _sem_nada_da_equipe(_corpo(r))
        assert r.get_json() == {
            'aba': 'cobrancas',
            # Só os locais do cliente, para escolher.
            'locais': [{'id': a, 'nome': 'Shopping Centro'}],
            'cobrancas': [_vidros(mais)],
            # Com cobrança na lista não há "por que está vazia".
            'vazio': None,
            # A primeira data que dá para pedir: 24 h à frente.
            'minimo': _data(1), 'minimo_br': _br(_data(1)),
            'local_escolhido': escolhido,
            # O formulário já aberto quando o cliente veio de um local.
            'abrir_aberto': escolhido is not None,
            'abas': {'cobrancas': '/novo/cliente/cobrancas',
                     'qr': '/novo/cliente/cobrancas?aba=qr'},
        }, busca


def test_a_lista_vazia_do_cliente_diz_por_que_e_o_que_fazer(app_module):
    """Sem cobrança, a tela não fica só no "nenhuma": diz o motivo e a ação —
    e o botão é chamado pelo nome que ele tem na tela ("Abrir uma cobrança")."""
    from facilities.portal import servico
    assert servico.lista_vazia_do_cliente([object()]) == {
        'motivo': 'Você ainda não abriu nenhuma cobrança.',
        'acao': 'Use "Abrir uma cobrança" para pedir algo à equipe com a data em que quer a resposta.'}
    assert servico.lista_vazia_do_cliente([]) == {
        'motivo': 'Sua conta ainda não está ligada a nenhuma operação.',
        'acao': 'Fale com a equipe da Trino para ligar a sua conta às operações do seu contrato.'}


def test_os_avisos_pelo_qr_do_cliente(app_module, mais):
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    c = _cliente(app_module)
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, mais['aviso'])
        quando, resolvido = (tempo.fmt(x, '%d/%m %H:%M') for x in (oc.criada_em,
                                                                   oc.resolvida_em))
    # O cliente vê quando foi resolvido e o que a equipe escreveu — e não quem
    # ficou com a tarefa.
    aviso = {'id': mais['aviso'], 'status': 'resolvida', 'situacao': 'Resolvida',
             'titulo': 'Local sujo', 'onde': ONDE, 'texto': 'Pia entupida', 'quando': quando,
             'resolvido': resolvido, 'resolucao': 'Desentupida',
             # Já resolvido: nada a acompanhar. O público não mandou foto e
             # ninguém registrou decisão.
             'acompanhamento': None, 'tem_foto': False, 'foto': None, 'decisao': None}
    situacoes = (('', 'Todos'), ('aberta', 'Recebida'), ('em_atendimento', 'Em atendimento'),
                 ('resolvida', 'Resolvida'),
                 ('nao_realizada', 'Não será realizado neste momento'),
                 ('legado', 'Legado (encerrado sem atendimento)'))
    # A lista vazia diz por quê e o que fazer.
    nenhum_recebido = {'motivo': 'Nenhum aviso pelo QR na situação "Recebida".',
                       'acao': 'Escolha "Todos" para ver os avisos das outras situações.'}
    for busca, situacao, avisos, vazio in (
            ('?aba=qr', '', [aviso], None),
            ('?aba=qr&situacao=resolvida', 'resolvida', [aviso], None),
            ('?aba=qr&situacao=aberta', 'aberta', [], nenhum_recebido),
            ('?aba=qr&situacao=xpto', '', [aviso], None)):   # filtro que não existe: todos
        r = c.get('/api/v1/cliente/cobrancas' + busca)
        corpo = _corpo(r)
        assert 'Carla Coordenadora' not in corpo and 'Eva Encarregada' not in corpo
        assert r.get_json() == {
            'aba': 'qr', 'situacao': situacao, 'avisos': avisos, 'vazio': vazio,
            'filtros': [[rotulo, '/novo/cliente/cobrancas?aba=qr'
                         + (f'&situacao={k}' if k else ''), k == situacao]
                        for k, rotulo in situacoes],
            'abas': {'cobrancas': '/novo/cliente/cobrancas',
                     'qr': '/novo/cliente/cobrancas?aba=qr'},
        }, busca
    # O aviso EM ABERTO, com foto: o cliente vê quem resolve (a função, sem o
    # nome), para quando e o próximo passo, e a foto pelo endereço do portal
    # (a rota da equipe continua só da equipe).
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    from tests.test_rotas_servico import Arquivo
    with app_module.app.app_context():
        novo = ocorrencias.abrir(db.session.get(PontoInspecao, mais['ponto']), 'lixo', None,
                                 Arquivo())
        db.session.commit()
        nid, prazo = novo.id, novo.prazo
        assert novo.foto_key and prazo is not None
    r = c.get('/api/v1/cliente/cobrancas?aba=qr&situacao=aberta')
    _sem_nada_da_equipe(_corpo(r))
    [aberto] = r.get_json()['avisos']
    assert (aberto['id'], aberto['tem_foto']) == (nid, True)
    assert aberto['foto'] == f'/cliente/fotos/aviso/{nid}' and aberto['decisao'] is None
    assert aberto['resolvido'] is None and 'responsavel' not in aberto
    acomp = aberto['acompanhamento']
    assert acomp['responsavel']['nome'] == acomp['responsavel']['rotulo'] == EQUIPE
    assert acomp['responsavel']['id'] is None and acomp['responsavel']['atribuido'] is True
    assert acomp['previsao']['tem'] is True and acomp['previsao']['texto']
    assert acomp['proximo_passo'] == 'A equipe vai ao ponto resolver.'
    assert c.get(f'/rotas/ocorrencias/{nid}/foto').status_code == 403


def _aviso_com_foto(app_module, mais):
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    from tests.test_rotas_servico import Arquivo
    with app_module.app.app_context():
        novo = ocorrencias.abrir(db.session.get(PontoInspecao, mais['ponto']), 'lixo', None,
                                 Arquivo())
        db.session.commit()
        return novo.id


def test_a_foto_do_aviso_so_para_o_cliente_daquela_operacao(app_module, mais):
    """A foto de quem avisou pelo QR, no portal: a mesma porta da foto do
    chamado. O cliente da operação vê; o de outro contratante, a equipe (que
    tem a rota dela) e quem não entrou, não."""
    nid = _aviso_com_foto(app_module, mais)
    url = f'/cliente/fotos/aviso/{nid}'
    coord = fabrica.entrar(app_module, 'coord.gl@trino.com')
    da_equipe = coord.get(f'/rotas/ocorrencias/{nid}/foto')
    assert da_equipe.status_code == 200
    cli = _cliente(app_module)
    r = cli.get(url)
    # A mesma foto que a equipe vê.
    assert r.status_code == 200 and r.mimetype.startswith('image/') and r.data == da_equipe.data
    outro = fabrica.entrar_com_codigo(app_module, 'cliente@hn.com')
    r = outro.get(url)
    assert r.status_code == 404 and r.data != da_equipe.data
    r = app_module.app.test_client().get(url)
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert coord.get(url).status_code == 403
    # Sem foto, aviso que não existe e número absurdo: 404, nunca 500.
    for ruim in (mais['aviso'], 999999, 10 ** 30):
        assert cli.get(f'/cliente/fotos/aviso/{ruim}').status_code == 404, ruim


@pytest.mark.parametrize('decisao, recado, situacao', (
    ('voltar', None, 'Em atendimento'),
    ('nao_agora', 'O banheiro está em obra.', 'Não será realizado neste momento')))
def test_o_cliente_le_a_decisao_sobre_o_aviso(app_module, mais, decisao, recado, situacao):
    from app import User, db
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import MENSAGEM_DA_DECISAO, OcorrenciaPublica
    nid = _aviso_com_foto(app_module, mais)
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, nid)
        ocorrencias.decidir(oc, db.session.get(User, mais['coord']), decisao, recado)
        db.session.commit()
        quando = tempo.fmt(oc.decisao_em, '%d/%m %H:%M')
    r = _cliente(app_module).get('/api/v1/cliente/cobrancas?aba=qr')
    _sem_nada_da_equipe(_corpo(r))
    [aviso] = [a for a in r.get_json()['avisos'] if a['id'] == nid]
    assert aviso['situacao'] == situacao
    assert aviso['decisao'] == {
        'rotulo': situacao if decisao == 'nao_agora' else 'Voltar para limpar',
        'quando': quando, 'recado': recado or MENSAGEM_DA_DECISAO[decisao]}


def test_a_cobranca_traz_a_trilha_com_coordenacao(app_module, mais):
    from app import db
    from facilities.portal.models import Cobranca
    c = _cliente(app_module)
    cid = mais['cobranca']
    with app_module.app.app_context():
        aberta, resposta = db.session.get(Cobranca, cid).eventos
        horas = [(e.id, tempo.fmt(e.created_at)) for e in (aberta, resposta)]
    r = c.get(f'/api/v1/cliente/cobrancas/{cid}')
    _sem_nada_da_equipe(_corpo(r))
    prazo = _br(_data(3))
    assert r.get_json() == {
        'id': cid, 'numero': f'CB-{cid:05d}', 'titulo': 'Vidros', 'local': 'Shopping Centro',
        'situacao': {'classe': 'text-bg-primary', 'texto': 'Respondida — confirme ou reabra'},
        'prazo': prazo, 'respondida': True, 'aberta': False,
        # Respondida: há quem responda, e falta o cliente confirmar ou reabrir.
        'sem_quem_responda': False, 'acompanhamento': _acompanha_vidros(),
        'minimo': _data(1), 'minimo_br': _br(_data(1)),
        'eventos': [
            # O cliente pelo nome; quem é da equipe, "Coordenação".
            {'id': horas[0][0], 'quando': horas[0][1], 'autor': 'Cliente',
             'tipo': 'Cobrança aberta', 'prazo': prazo, 'texto': 'Limpar os vidros'},
            {'id': horas[1][0], 'quando': horas[1][1], 'autor': 'Coordenação',
             'tipo': 'Resposta da coordenação', 'prazo': None, 'texto': 'Vidros limpos.'}],
        'links': {'cobrancas': '/novo/cliente/cobrancas'},
    }


# ── Os envios do cliente ──────────────────────────────────────────────────

def test_abrir_cobranca(app_module, mais):
    from facilities.portal.models import Cobranca
    c = _cliente(app_module)
    with app_module.app.app_context():
        antes = Cobranca.query.count()
    base = {'client_id': str(mais['local']), 'titulo': 'Banheiro', 'texto': 'Sujo'}
    # As recusas: menos de 24 h, sem assunto, local de OUTRO cliente.
    for dados, frase in (
            ({**base, 'prazo': _data(0)}, _menos_de_24h()),
            ({**base, 'titulo': '', 'prazo': _data(3)},
             'Diga em poucas palavras o que está cobrando.'),
            ({**base, 'client_id': str(mais['hosp']), 'prazo': _data(3)},
             'Escolha uma das suas operações.')):
        _recusa(c, '/api/v1/cliente/cobrancas', dados, frase, '/novo/cliente/cobrancas')
    # O envio do formulário antigo não existe mais: nada é aberto por ele.
    r = c.post('/cliente/cobrancas', data={**base, 'prazo': _data(3)})
    assert r.status_code == 403 and r.get_json() == {'error': SO_O_CLIENTE}
    with app_module.app.app_context():
        assert Cobranca.query.count() == antes
        assert Cobranca.query.filter_by(client_id=mais['hosp'], titulo='Banheiro').count() == 0
    j = fabrica.enviar(c, '/api/v1/cliente/cobrancas', {**base, 'prazo': _data(3)})
    with app_module.app.app_context():
        cob = Cobranca.query.filter_by(titulo='Banheiro').one()
        n = cob.id
        assert (cob.client_id, cob.texto, cob.status, cob.autor_id) == \
            (mais['local'], 'Sujo', 'aberta', mais['cli'])
        # O prazo é o fim do dia escolhido, em Brasília.
        assert tempo.fmt(cob.prazo, '%Y-%m-%d %H:%M') == f'{_data(3)} 23:59'
        assert [e.tipo for e in cob.eventos] == ['aberta']
        assert Cobranca.query.count() == antes + 1
    assert j == {'recados': [{'tipo': 'success', 'texto':
                              f'Cobrança CB-{n:05d} enviada à coordenação da operação.'}],
                 'destino': f'/novo/cliente/cobrancas/{n}'}


def test_o_limite_de_cobrancas_por_hora(app_module):
    """30 cobranças por hora, num contador só (``shared_limit``, com escopo):
    toda rota que abre cobrança conta junto. Hoje só a API abre — o envio do
    formulário antigo saiu, e com ele o segundo caminho."""
    from facilities.extensions import limiter
    from facilities.portal import telas as ptl
    assert (ptl.LIMITE_DE_COBRANCAS, ptl.ESCOPO_DO_LIMITE_DE_COBRANCAS) == \
        ('30 per hour', 'portal-abrir-cobranca')
    grupos = {k.rsplit('.', 1)[-1]: list(v)
              for k, v in limiter.limit_manager._decorated_limits.items()}
    assert [(g.limit_provider, g.shared, g.scope) for g in grupos['api_portal_abrir_cobranca']] \
        == [('30 per hour', True, 'portal-abrir-cobranca')]
    # Não sobrou outra rota que abra cobrança (sem o limite).
    assert 'abrir_cobranca' not in grupos
    abrem = [r.endpoint for r in app_module.app.url_map.iter_rules()
             if 'POST' in r.methods and r.rule.rstrip('/').endswith('/cliente/cobrancas')]
    assert abrem == ['api_v1.api_portal_abrir_cobranca']


def test_confirmar_e_reabrir(app_module, mais):
    from app import User, db
    from facilities.portal import servico as portal
    from facilities.portal.models import Cobranca
    c = _cliente(app_module)
    cid = mais['cobranca']
    api, volta = f'/api/v1/cliente/cobrancas/{cid}', f'/novo/cliente/cobrancas/{cid}'
    # Reabrir sem dizer o que falta, e com prazo curto: a recusa.
    _recusa(c, api + '/reabrir', {'texto': '', 'prazo': _data(5)},
            'Diga o que ainda não ficou bom.', volta)
    _recusa(c, api + '/reabrir', {'texto': 'Ainda sujo', 'prazo': _data(0)},
            _menos_de_24h(), volta)
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'respondida' and not cob.reaberturas
    assert fabrica.enviar(c, api + '/reabrir', {'texto': 'Ainda sujo', 'prazo': _data(5)}) == {
        'recados': [{'tipo': 'success',
                     'texto': 'Cobrança reaberta. A coordenação da operação foi avisada.'}],
        'destino': volta}
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'aberta' and cob.reaberturas == 1
        assert tempo.local(cob.prazo).date().isoformat() == _data(5)
    # Aberta de novo, falta a resposta: nem reabrir outra vez, nem confirmar.
    _recusa(c, api + '/reabrir', {'texto': 'De novo', 'prazo': _data(5)},
            'Só dá para reabrir depois da resposta da coordenação.', volta)
    _recusa(c, api + '/confirmar', {},
            'Só dá para confirmar depois da resposta da coordenação.', volta)
    with app_module.app.app_context():
        portal.responder(db.session.get(User, mais['coord']), db.session.get(Cobranca, cid),
                         {'texto': 'Refeito.'})
        db.session.commit()
    # O envio do formulário antigo não existe mais: não encerra nada.
    r = c.post(f'/cliente/cobrancas/{cid}/confirmar', data={'texto': 'Pelo antigo'})
    assert r.status_code == 403 and r.get_json() == {'error': SO_O_CLIENTE}
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'respondida'
    assert fabrica.enviar(c, api + '/confirmar', {'texto': 'Agora sim'}) == {
        'recados': [{'tipo': 'success', 'texto': 'Obrigado! Cobrança encerrada.'}],
        'destino': volta}
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'fechada' and cob.fechada_em is not None
        assert [e.tipo for e in cob.eventos] == ['aberta', 'resposta', 'reaberta', 'resposta',
                                                 'confirmada']
        assert cob.eventos[-1].texto == 'Agora sim'
    r = c.post(api + '/xpto')
    assert r.status_code == 404 and r.is_json
    # A cobrança do outro cliente: 404, e nada muda.
    hn = f"/api/v1/cliente/cobrancas/{mais['cobranca_hn']}/confirmar"
    assert c.post(hn).status_code == 404
    with app_module.app.app_context():
        assert db.session.get(Cobranca, mais['cobranca_hn']).status == 'aberta'


# ── A cobrança vista pela equipe ──────────────────────────────────────────

INTERNAS = ('/cobrancas/', '/cobrancas/?status=aberta', '/cobrancas/?status=xpto',
            '/cobrancas/?aba=qr', '/cobrancas/?aba=qr&situacao=resolvida')


@pytest.mark.parametrize('papel', ['master', 'gerente', 'pleno', 'supervisor', 'visualizador',
                                   'encarregado', 'tecnico', 'pleno-de-b'])
def test_a_porta_da_equipe(app_module, mais, papel):
    """Toda a equipe abre a lista (as duas abas), cada um com a carteira dele;
    a cobrança de um local fora da carteira dá 403 e a que não existe, 404 —
    na página e na API."""
    base = papel.split('-')[0]
    de_b = papel.endswith('de-b')
    locais = ['Hospital Norte'] if de_b else ['Shopping Centro']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta5i.{papel}@trino.com', base, locais=locais)
    c = fabrica.entrar(app_module, f'porta5i.{papel}@trino.com')
    esperado = [(lista, 200) for lista in INTERNAS] + [
        (f"/cobrancas/{mais['cobranca']}", 403 if de_b else 200), ('/cobrancas/999999', 404)]
    for caminho, codigo in esperado:
        r_api, r_nova = c.get('/api/v1' + caminho), c.get('/novo' + caminho)
        assert r_api.status_code == r_nova.status_code == codigo, \
            (papel, caminho, r_api.status_code, r_nova.status_code)
        _o_antigo_so_leva_a_tela(c, caminho)
        if codigo != 200:
            assert r_api.is_json and 'Vidros' not in _corpo(r_api)
        if de_b:
            assert 'Vidros' not in _corpo(r_api)
            assert 'Pia entupida' not in _corpo(r_api)


def test_a_lista_da_equipe_traz_as_cobrancas_e_os_avisos(app_module, mais):
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    c = fabrica.entrar(app_module, 'coord.gl@trino.com')
    a, cid = mais['local'], mais['cobranca']
    abas = {'cobrancas': '/novo/cobrancas/', 'qr': '/novo/cobrancas/?aba=qr'}
    # A equipe vê quem pediu; a respondida espera o cliente (sem destaque).
    # Cada cobrança mostra quem resolve (pela regra: quem está na rota ou o
    # encarregado — a Eva; a coordenação responde, não é "a responsável"), a
    # previsão e o próximo passo.
    eva = _resolve('Eva Encarregada', 'Eva Encarregada (encarregado da operação)',
                   pessoa=mais['enc'])
    vidros = {'id': cid, 'numero': f'CB-{cid:05d}', 'titulo': 'Vidros',
              'local': 'Shopping Centro', 'autor': 'Cliente', 'prazo': _br(_data(3)),
              'situacao': {'classe': 'text-bg-light', 'texto': 'Respondida — confirme ou reabra'},
              'acompanhamento': {
                  'responsavel': eva, 'previsao': _vidros_respondida(),
                  'proximo_passo': 'Aguardar o cliente confirmar que ficou bom ou reabrir a '
                                   'cobrança.'},
              'sem_quem_responda': False,
              'url': f'/novo/cobrancas/{cid}'}
    rotulos = (('', 'Todas'), ('aberta', 'Aguardando a coordenação'),
               ('respondida', 'Respondida — confirme ou reabra'), ('fechada', 'Encerrada'))
    # A lista vazia diz por quê e o que fazer (aqui, o filtro).
    nenhuma_aberta = {'motivo': 'Nenhuma cobrança na situação "Aguardando a coordenação".',
                      'acao': 'Escolha "Todas" para ver as cobranças das outras situações.'}
    # Só a carteira dele: a cobrança do Hospital Norte não vem.
    for busca, status, itens, vazio in (
            ('', '', [vidros], None), ('?status=aberta', 'aberta', [], nenhuma_aberta),
            ('?status=respondida', 'respondida', [vidros], None)):
        assert fabrica.ler(c, '/api/v1/cobrancas/' + busca) == {
            'aba': 'cobrancas', 'status': status, 'itens': itens, 'vazio': vazio,
            'filtros': [[rotulo, '/novo/cobrancas/' + (f'?status={k}' if k else ''),
                         k == status] for k, rotulo in rotulos],
            'abas': abas}, busca
    # Filtro que não existe: a lista inteira.
    assert fabrica.ler(c, '/api/v1/cobrancas/?status=xpto')['itens'] == [vidros]
    # Os avisos pelo QR: a equipe vê quem ficou com a tarefa e se passou do
    # prazo, e vai ao dia do local.
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, mais['aviso'])
        criada = oc.criada_em
        # Sem ninguém escalado no ponto, o aviso nasce com quem RESOLVE pela
        # regra do dono (27/12/2026): quem está na rota ou, sem ele, o
        # encarregado da operação — não mais a gestão (que acompanha).
        dono = oc.responsavel.name
        assert (oc.responsavel_id, oc.responsavel.role) == (mais['enc'], 'encarregado')
    aviso = {'id': mais['aviso'], 'status': 'resolvida', 'situacao': 'Resolvida',
             'titulo': 'Local sujo', 'onde': ONDE, 'texto': 'Pia entupida',
             'quando': tempo.fmt(criada, '%d/%m %H:%M'), 'atrasada': False,
             'responsavel': dono,
             # Já resolvido: nada a acompanhar. O público não mandou foto.
             'acompanhamento': None, 'tem_foto': False, 'foto': None,
             'url': f"/novo/rotas/locais/{a}/dia?data={tempo.fmt(criada, '%Y-%m-%d')}"}
    situacoes = (('', 'Todos'), ('aberta', 'Recebida'), ('em_atendimento', 'Em atendimento'),
                 ('resolvida', 'Resolvida'),
                 ('nao_realizada', 'Não será realizado neste momento'),
                 ('legado', 'Legado (encerrado sem atendimento)'))
    nenhum_recebido = {'motivo': 'Nenhum aviso pelo QR na situação "Recebida".',
                       'acao': 'Escolha "Todos" para ver os avisos das outras situações.'}
    for busca, situacao, avisos, vazio in (
            ('?aba=qr', '', [aviso], None),
            ('?aba=qr&situacao=resolvida', 'resolvida', [aviso], None),
            ('?aba=qr&situacao=aberta', 'aberta', [], nenhum_recebido)):
        assert fabrica.ler(c, '/api/v1/cobrancas/' + busca) == {
            'aba': 'qr', 'situacao': situacao, 'avisos': avisos, 'vazio': vazio,
            'filtros': [[rotulo, '/novo/cobrancas/?aba=qr' + (f'&situacao={k}' if k else ''),
                         k == situacao] for k, rotulo in situacoes],
            'abas': abas}, busca
    # O aviso EM ABERTO, com foto: a equipe vê quem resolve (com o nome), o
    # prazo e o próximo passo — e a foto, pelo endereço que já é dela.
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    from tests.test_rotas_servico import Arquivo
    with app_module.app.app_context():
        novo = ocorrencias.abrir(db.session.get(PontoInspecao, mais['ponto']), 'lixo', None,
                                 Arquivo())
        db.session.commit()
        nid, prazo = novo.id, novo.prazo
    [aberto] = fabrica.ler(c, '/api/v1/cobrancas/?aba=qr&situacao=aberta')['avisos']
    assert (aberto['id'], aberto['tem_foto']) == (nid, True)
    assert aberto['foto'] == f'/rotas/ocorrencias/{nid}/foto'
    r = c.get(aberto['foto'])
    assert r.status_code == 200 and r.mimetype.startswith('image/')
    # O prazo do aviso, do jeito que a tela escreve: "hoje às 14:00" (ou
    # "amanhã às 00:30", quando o prazo vira o dia).
    la = tempo.local(prazo)
    assert aberto['acompanhamento'] == {
        'responsavel': dict(eva, papel='atribuido', regra=None, rotulo='Eva Encarregada'),
        'previsao': {'quando': prazo.isoformat(), 'tem': True, 'vencida': False,
                     'texto': f"{tempo.dia_relativo(la.date(), tempo.hoje())} às {la:%H:%M}",
                     'motivo': None, 'acao': None},
        'proximo_passo': 'Ir ao ponto, resolver e registrar o que foi feito.'}


def test_responder(app_module, mais):
    from app import User, db
    from facilities.portal import servico as portal
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        cob = portal.abrir(db.session.get(User, mais['cli']), {
            'client_id': str(mais['local']), 'titulo': 'Piso', 'texto': 'Encerar',
            'prazo': _data(3)})
        db.session.commit()
        cid = cob.id
        aberta = (cob.eventos[0].id, tempo.fmt(cob.eventos[0].created_at))
        prazo_utc = cob.prazo.isoformat()
    api, volta = f'/api/v1/cobrancas/{cid}', f'/novo/cobrancas/{cid}'
    prazo = _br(_data(3))
    coord = fabrica.entrar(app_module, 'coord.gl@trino.com')
    assert fabrica.ler(coord, api) == {
        'id': cid, 'numero': f'CB-{cid:05d}', 'titulo': 'Piso', 'local': 'Shopping Centro',
        'autor': 'Cliente', 'situacao': 'Aguardando a coordenação', 'prazo': prazo,
        'reaberturas': 0, 'status': 'aberta', 'pode_responder': True,
        # Há quem responda (a coordenação e a supervisão da operação). Quem
        # resolve é o encarregado; a previsão é o dia que o cliente escolheu.
        'sem_quem_responda': False,
        'acompanhamento': {
            'responsavel': _resolve('Eva Encarregada',
                                    'Eva Encarregada (encarregado da operação)',
                                    pessoa=mais['enc']),
            'previsao': {'quando': prazo_utc, 'texto': f'{prazo} às 23:59', 'tem': True,
                         'vencida': False, 'motivo': None, 'acao': None},
            'proximo_passo': f'Responder ao cliente até {prazo} (a coordenação ou o '
                             'supervisor da operação).'},
        'eventos': [{'id': aberta[0], 'quando': aberta[1], 'autor': 'Cliente',
                     'tipo': 'Cobrança aberta', 'prazo': prazo, 'texto': 'Encerar'}],
        'links': {'lista': '/novo/cobrancas/'}}
    # O encarregado vê, mas não responde. (Era o supervisor; desde a regra B,
    # 05/11/2026, ele responde.)
    enc = fabrica.entrar(app_module, 'enc.gl@trino.com')
    assert fabrica.ler(enc, api)['pode_responder'] is False
    _recusa(enc, api + '/responder', {'texto': 'do encarregado'},
            'Quem responde a cobrança é a coordenação ou a supervisão da operação.', volta)
    _recusa(coord, api + '/responder', {'texto': ''}, 'Escreva a resposta para o cliente.',
            volta)
    # O envio do formulário antigo não existe mais.
    assert coord.post(f'/cobrancas/{cid}/responder',
                      data={'texto': 'pelo antigo'}).status_code == 404
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'aberta' and [e.tipo for e in cob.eventos] == ['aberta']
    assert fabrica.enviar(coord, api + '/responder', {'texto': 'Encerado às 10h.'}) == {
        'recados': [{'tipo': 'success', 'texto':
                     'Resposta enviada. O cliente confirma ou reabre pelo portal.'}],
        'destino': volta}
    _recusa(coord, api + '/responder', {'texto': 'segunda'},
            'Esta cobrança já foi respondida. Espere o cliente confirmar ou reabrir.', volta)
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'respondida' and [e.tipo for e in cob.eventos] == ['aberta', 'resposta']
        assert cob.eventos[1].texto == 'Encerado às 10h.'
    # Respondida: ninguém responde de novo; a equipe vê o nome de quem respondeu.
    d = fabrica.ler(coord, api)
    assert d['pode_responder'] is False and d['status'] == 'respondida'
    assert [(e['autor'], e['tipo'], e['texto']) for e in d['eventos']] == [
        ('Cliente', 'Cobrança aberta', 'Encerar'),
        ('Carla Coordenadora', 'Resposta da coordenação', 'Encerado às 10h.')]
    # Coordenador de outro local: 403.
    outro = fabrica.entrar(app_module, 'coord.hn@trino.com')
    r = outro.post(api + '/responder', data={'texto': 'x'})
    assert r.status_code == 403 and r.is_json
    # O cliente não responde pela equipe.
    assert _cliente(app_module).post(api + '/responder', data={'texto': 'x'}).status_code == 403
    with app_module.app.app_context():
        assert [e.tipo for e in db.session.get(Cobranca, cid).eventos] == ['aberta', 'resposta']


# ── Os endereços do portal e das cobranças levam às telas ─────────────────

def test_nova_leva_o_portal_e_as_cobrancas_as_telas_novas(app_module):
    from facilities.telas.cadastros import nova
    with app_module.app.app_context():
        assert nova('/cliente/') == '/novo/cliente/'
        assert nova('/cliente/locais/3?de=2026-01-01') == '/novo/cliente/locais/3?de=2026-01-01'
        assert nova('/cliente/cobrancas?aba=qr') == '/novo/cliente/cobrancas?aba=qr'
        assert nova('/cobrancas/5') == '/novo/cobrancas/5'
        # Os arquivos continuam servidos pelo servidor.
        for arquivo in ('/cliente/fotos/chamado/1', '/cliente/fotos/checklist/1',
                        '/cliente/fotos/visita/1', '/cliente/documentos/1',
                        '/cliente/relatorios/3/2026-09/arquivo.pdf',
                        '/cliente/relatorios/3/2026-09/arquivo.xlsx'):
            assert nova(arquivo) == arquivo


# ── A prévia do portal: o administrador no "Ver como" de um cliente ───────

def _leituras_do_portal(c, mais, nid):
    """O que as telas do portal pedem: os dados e, à parte, os arquivos."""
    a, mes = mais['local'], mais['mes']
    lidas = {u: fabrica.ler(c, u) for u in (
        '/api/v1/cliente/', f'/api/v1/cliente/locais/{a}',
        f"/api/v1/cliente/chamados/{mais['chamado']}", '/api/v1/cliente/relatorios',
        f'/api/v1/cliente/relatorios/{a}/{mes}', '/api/v1/cliente/cobrancas',
        '/api/v1/cliente/cobrancas?aba=qr', f"/api/v1/cliente/cobrancas/{mais['cobranca']}")}
    for u in (f'/cliente/relatorios/{a}/{mes}/arquivo.pdf', f'/cliente/fotos/aviso/{nid}'):
        assert c.get(u).status_code == 200, u
    return lidas


def _tudo_o_que_esta_gravado(app_module):
    """Todas as tabelas, linha a linha, menos o registro do próprio "Ver como"."""
    from app import db
    from sqlalchemy import inspect, text
    with app_module.app.app_context():
        return {t: sorted(str(tuple(r)) for r in
                          db.session.execute(text(f'SELECT * FROM "{t}"')).fetchall())
                for t in inspect(db.engine).get_table_names() if t != 'ver_como_registros'}


def test_a_previa_do_administrador_e_a_tela_do_cliente_e_nao_grava_nada(app_module, mais,
                                                                        auth_client):
    """Antes de ligar o portal, o administrador confere o que o cliente vai
    ver: o mesmo conteúdo, sem cobrança, resposta nem aviso criados."""
    from app import User
    from facilities.core.ver_como import MSG_SO_VER_CLIENTE
    nid = _aviso_com_foto(app_module, mais)
    do_cliente = _leituras_do_portal(_cliente(app_module), mais, nid)
    with app_module.app.app_context():
        conta = User.query.filter_by(email='cliente@gl.com').one().id
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False
    antes = _tudo_o_que_esta_gravado(app_module)
    fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{conta}/ver-como')
    assert _leituras_do_portal(auth_client, mais, nid) == do_cliente
    # A tela sabe que é a prévia pelo "quem sou eu".
    eu = fabrica.ler(auth_client, '/api/v1/eu')
    assert eu['cliente'] is True and eu['ver_como']['admin']
    cob = f"/api/v1/cliente/cobrancas/{mais['cobranca']}"
    for url, corpo in (
            ('/api/v1/cliente/cobrancas', {'client_id': mais['local'], 'titulo': 'Teste',
                                           'texto': 'Não grava', 'prazo': _data(3)}),
            (cob + '/confirmar', {'texto': 'Não grava'}),
            (cob + '/reabrir', {'texto': 'Não grava', 'prazo': _data(3)}),
            ('/api/v1/avisos/ler-todos', {})):
        r = auth_client.post(url, json=corpo)
        assert r.status_code == 403 and r.get_json()['error'] == MSG_SO_VER_CLIENTE, url
    depois = _tudo_o_que_esta_gravado(app_module)
    assert [t for t in antes if antes[t] != depois[t]] == []


def test_o_atalho_da_previa_e_so_do_administrador(app_module, mais, auth_client):
    from app import db
    from facilities.cadastros.models import Contratante
    contas = fabrica.ler(auth_client, '/api/v1/cobrancas/')['previa_do_portal']
    assert [(x['cliente'], x['nome']) for x in contas] == [('Grupo GL', 'Cliente'),
                                                           ('Grupo HN', 'Cliente')]
    assert contas[0]['url'] == f"/api/v1/admin/usuarios/{contas[0]['id']}/ver-como"
    # Cliente desativado não tem o que mostrar: a conta sai da lista.
    with app_module.app.app_context():
        Contratante.query.filter_by(nome='Grupo HN').one().is_active = False
        db.session.commit()
    [gl] = fabrica.ler(auth_client, '/api/v1/cobrancas/')['previa_do_portal']
    assert gl['cliente'] == 'Grupo GL'
    # A equipe que não é administrador não recebe o atalho (nem as contas).
    coord = fabrica.entrar(app_module, 'coord.gl@trino.com')
    assert 'previa_do_portal' not in fabrica.ler(coord, '/api/v1/cobrancas/')
    assert coord.post(gl['url']).status_code == 403
    assert fabrica.enviar(auth_client, gl['url'])['destino'] == '/novo/cliente/'
