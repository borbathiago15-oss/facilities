"""Os chamados, o painel de demandas e a preventiva nas telas (Fase 4a): a
lista, abrir e o chamado (as ações, as fotos e o material usado), as demandas
e os planos preventivos do local.

* sem login, 401 em JSON; as páginas pedem login;
* os dados que a tela recebe (as funções ``contexto_*``), com as horas, as
  datas e os números já escritos;
* a porta, perfil a perfil — a mesma na página e na API;
* os envios (as funções ``acao_*``): o estado no banco, o recado e a recusa,
  com o endereço de volta já na tela nova;
* os endereços antigos só levam à tela nova (Fase 6b.2), e o envio antigo
  não existe mais;
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota com id).
"""
import io
import re
from datetime import datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS
from tests.fabrica import enviar, ler
from tests.test_chamados import so_resolvem
from tests.test_isolamento_varredura import _png

LOCAL_A, LOCAL_B = CONTRATOS_SEMEADOS[0], CONTRATOS_SEMEADOS[1]
SEGREDO = 'CHAMADO-SECRETO-A'
PONTO = 'Banheiro masculino 2º andar · Porta do banheiro'      # o da ``fabrica.estrutura``
# A operação A como a tela escreve: com o cliente da ``fabrica.estrutura`` na frente.
OPERACAO_A = f'Grupo GL · {LOCAL_A}'


def _envio(c, url, **kw):
    """POST na API: a resposta e o JSON dela (o recado, o destino, a recusa)."""
    r = c.post(url, **kw)
    assert r.is_json, (url, r.status_code, r.get_data(as_text=True)[:300])
    return r, r.get_json()


def _recados(j):
    return [(x['tipo'], x['texto']) for x in j['recados']]


def _foto(nome='f.png'):
    return (io.BytesIO(_png()), nome)


@pytest.fixture()
def cena(app_module, auth_client):
    """Em A: um checklist publicado, um plano preventivo com a ordem aberta,
    um técnico, um material com estoque e um chamado com foto, atribuído,
    com comentário e material lançado. Em B: um chamado.

    Quem resolve no posto (``facilities.responsavel``): em A, a Encarregada
    Quatro — é a responsável automática do chamado que nasce lá; em B,
    ninguém — o chamado de B espera na fila "Gestão", não atribuído."""
    from app import Client, User, db
    from facilities.chamados import servico as chs
    from facilities.chamados.models import Chamado
    from facilities.materiais import servico as mat
    from facilities.preventiva import servico as prev
    from facilities.rotas import servico as s
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        a = ids['local']
        b = fabrica.local(LOCAL_B).id
        tec = fabrica.pessoa(app_module, 'ch4a.tec@trino.com', 'tecnico', locais=[LOCAL_A],
                             nome='Técnico Quatro')
        enc = fabrica.pessoa(app_module, 'ch4a.enc@trino.com', 'encarregado', locais=[LOCAL_A],
                             nome='Encarregada Quatro')
        so_resolvem(a, enc)
        so_resolvem(b)
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        loc = db.session.get(Client, a)
        m = s.criar_modelo(a, {'nome': f'Checklist {SEGREDO}'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Filtro limpo?', 'tipo': 'sim_nao'}]), {}, None)
        plano = prev.salvar_plano(loc, None, {
            'nome': f'Plano {SEGREDO}', 'ponto_id': ids['ponto'], 'modelo_id': m.id,
            'equipamento_id': ids['equipamento'], 'intervalo_dias': '15',
            'proxima_em': tempo.hoje().isoformat(), 'responsavel_id': tec}, admin)
        db.session.flush()
        prev.gerar_ordens(tempo.hoje())
        material = mat.salvar_material(None, {'nome': 'Fita veda-rosca', 'unidade': 'un',
                                              'preco_unitario': '3,50'})
        mat.movimentar(admin, loc, {'material_id': str(material.id), 'quantidade': '20'},
                       'entrada')
        db.session.commit()
        ch, _ = chs.abrir_sem_duplicar(db.session.get(User, enc), a, f'Vazamento {SEGREDO}',
                                       descricao='Pinga sem parar', local='Copa',
                                       categoria='hidraulica', prioridade='alta')
        db.session.commit()
        chb, _ = chs.abrir_sem_duplicar(admin, b, 'Chamado de B', prioridade='baixa', fila='gestao')
        db.session.commit()
        ids.update(modelo=m.id, plano=plano.id, tec=tec, enc=enc, material=material.id,
                   chamado=ch.id, chamado_b=chb.id, local_b=b,
                   preventiva=Chamado.query.filter_by(origem='preventiva').one().id)
    c = auth_client
    enviar(c, f"/api/v1/chamados/{ids['chamado']}/acao", {'acao': 'atribuir', 'responsavel_id': ids['tec']})
    enviar(c, f"/api/v1/chamados/{ids['chamado']}/acao", {'acao': 'comentar', 'texto': 'Vou olhar'})
    enviar(c, f"/api/v1/chamados/{ids['chamado']}/anexos", {'arquivo': _foto(), 'momento': 'antes'},
           content_type='multipart/form-data')
    enviar(c, f"/api/v1/materiais/locais/{ids['local']}/consumo", {
        'material_id': ids['material'], 'quantidade': '2', 'chamado_id': ids['chamado'],
        'voltar': 'chamado'})
    return ids


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo != 'facilities.telas.chamados':
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    # Com o "Abrir agora" da preventiva e o "quem será avisado" do chamado
    # (teste 360, 26/12/2026), o "Rodar a rotina agora" (teste 360-2) e a
    # ação em massa dos avisos antigos do QR (teste de estresse 2).
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) == 9
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'GET']) == 6
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 5
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


# O endereço de cada tela: a página fica abaixo de ``/novo`` e os dados dela
# abaixo de ``/api/v1``.
TELAS = (
    '/chamados/',
    '/chamados/?client_id={local}&visao=todos',
    '/chamados/?client_id={local_b}',
    '/chamados/novo',
    '/chamados/{chamado}',
    '/chamados/{chamado_b}',
    '/chamados/999999',
    '/demandas/',
    '/demandas/?local={local}&tipo=chamado',
    '/preventiva/locais/{local}',
    '/preventiva/locais/{local_b}',
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'pleno-de-b']


def _porta(papel):
    """O código que a porta responde a este perfil, tela a tela.

    Todos os perfis são do local A, menos o ``pleno-de-b``. O administrador e
    a diretoria veem todos os locais, com ou sem a caixinha (R5, 05/11/2026)."""
    base = papel.split('-')[0]
    ve_a = not papel.endswith('de-b')
    ve_b = papel in ('master', 'visualizador', 'pleno-de-b')
    # Os planos preventivos: a gestão cadastra; o supervisor e a diretoria leem.
    planos = base in ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')
    return {
        '/chamados/': 200,
        '/chamados/?client_id={local}&visao=todos': 200 if ve_a else 403,
        '/chamados/?client_id={local_b}': 200 if ve_b else 403,
        # A diretoria lê e não abre chamado.
        '/chamados/novo': 403 if base == 'visualizador' else 200,
        '/chamados/{chamado}': 200 if ve_a else 403,
        '/chamados/{chamado_b}': 200 if ve_b else 403,
        '/chamados/999999': 404,
        # As demandas seguem a carteira: o local alheio no filtro é ignorado.
        '/demandas/': 200,
        '/demandas/?local={local}&tipo=chamado': 200,
        '/preventiva/locais/{local}': 200 if planos and ve_a else 403,
        '/preventiva/locais/{local_b}': 200 if planos and ve_b else 403,
    }


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_perfil_a_perfil(app_module, cena, papel):
    """O mesmo código de resposta na página e na API — o que a regra manda
    para cada perfil."""
    base = papel.split('-')[0]
    locais = [LOCAL_B] if papel.endswith('de-b') else [LOCAL_A]
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta4a.{papel}@trino.com', base, locais=locais)
    c = fabrica.entrar(app_module, f'porta4a.{papel}@trino.com')
    esperado = _porta(papel)
    assert set(esperado) == set(TELAS)
    for tela in TELAS:
        url = tela.format(**cena)
        r_api, r_nova = c.get('/api/v1' + url), c.get('/novo' + url)
        assert r_api.status_code == esperado[tela], (papel, tela, r_api.status_code)
        assert r_nova.status_code == esperado[tela], (papel, tela, r_nova.status_code)
        if esperado[tela] != 200:
            assert r_api.is_json and SEGREDO not in r_api.get_data(as_text=True), (papel, tela)
            assert SEGREDO not in r_nova.get_data(as_text=True), (papel, tela)


def test_o_cliente_do_portal_nao_entra(app_module, cena):
    """A conta de cliente fica no portal: as telas da equipe a recusam."""
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    try:
        with app_module.app.app_context():
            fabrica.cliente(app_module, 'cliente.ch4a@gl.com', cena['cliente'])
        c = fabrica.entrar_com_codigo(app_module, 'cliente.ch4a@gl.com')
        for tela in TELAS:
            url = tela.format(**cena)
            r_api, r_nova = c.get('/api/v1' + url), c.get('/novo' + url)
            assert r_api.status_code == r_nova.status_code == 403, tela
            assert r_api.is_json and SEGREDO not in r_api.get_data(as_text=True)
            assert SEGREDO not in r_nova.get_data(as_text=True)
    finally:
        app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False


def test_quem_so_le_nao_recebe_as_acoes_e_o_servidor_recusa(app_module, cena):
    from app import db
    from facilities.chamados.models import Chamado
    from facilities.preventiva.models import PlanoPreventivo
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'ch4a.diretoria@trino.com', 'visualizador', all_clients=True)
    c = fabrica.entrar(app_module, 'ch4a.diretoria@trino.com')
    d = ler(c, f"/api/v1/chamados/{cena['chamado']}")
    assert d['chamado']['titulo'] == f'Vazamento {SEGREDO}'         # lê o chamado...
    assert d['acoes'] == [] and d['tecnicos'] == []                 # ...sem "O que fazer agora"
    assert d['pode_anexar'] is False and d['materiais'] == []       # nem anexar, nem lançar material
    assert ler(c, '/api/v1/chamados/')['pode_abrir'] is False
    p = ler(c, f"/api/v1/preventiva/locais/{cena['local']}")
    assert [x['nome'] for x in p['planos']] == [f'Plano {SEGREDO}'] and p['pode_montar'] is False
    for url, dados in ((f"/api/v1/chamados/{cena['chamado']}/acao", {'acao': 'cancelar', 'texto': 'x'}),
                       (f"/api/v1/chamados/{cena['chamado']}/anexos", {'momento': 'antes'}),
                       ('/api/v1/chamados/', {'client_id': cena['local'], 'titulo': 'Invasão'}),
                       (f"/api/v1/preventiva/{cena['plano']}", {'ativo': '0'})):
        r = c.post(url, data=dados)
        assert r.status_code == 403 and r.is_json, url
    with app_module.app.app_context():
        assert db.session.get(Chamado, cena['chamado']).status == 'aberto'
        assert not Chamado.query.filter_by(titulo='Invasão').count()
        assert db.session.get(PlanoPreventivo, cena['plano']).is_active


def test_os_enderecos_antigos_so_levam_a_tela_nova(app_module, cena, auth_client):
    """As páginas antigas saíram (Fase 6b.2): o endereço de cada uma só
    redireciona para a tela nova, com a mesma busca, sem perguntar quem é. O
    envio antigo não existe mais: nada é gravado por ele."""
    antes = _retrato(app_module, cena['chamado'])
    visitante = app_module.app.test_client()                # sem login
    assert visitante.get('/api/v1/eu').status_code == 401
    for c in (visitante, auth_client):
        for tela in TELAS + ('/chamados/{chamado}?x=1',):
            url = tela.format(**cena)
            r = c.get(url)
            assert r.status_code == 302 and r.headers['Location'] == '/novo' + url, url
            assert r.headers['Cache-Control'] == 'no-store', url
    c = auth_client
    for url, dados in (('/chamados/', {'client_id': str(cena['local']), 'titulo': 'Pelo endereço antigo'}),
                       (f"/chamados/{cena['chamado']}/acao", {'acao': 'comentar', 'texto': 'Pelo endereço antigo'}),
                       (f"/chamados/{cena['chamado']}/anexos", {'arquivo': _foto(), 'momento': 'antes'}),
                       (f"/materiais/locais/{cena['local']}/consumo", {
                           'material_id': str(cena['material']), 'quantidade': '1',
                           'chamado_id': str(cena['chamado'])}),
                       (f"/preventiva/locais/{cena['local']}", {'nome': 'Pelo endereço antigo'}),
                       (f"/preventiva/{cena['plano']}", {'ativo': '0'})):
        r = c.post(url, data=dados, content_type='multipart/form-data')
        assert r.status_code in (404, 405), (url, r.status_code)
    assert _retrato(app_module, cena['chamado']) == antes
    with app_module.app.app_context():
        from app import db
        from facilities.chamados.models import Chamado
        from facilities.preventiva.models import PlanoPreventivo
        assert not Chamado.query.filter_by(titulo='Pelo endereço antigo').count()
        assert [p.nome for p in PlanoPreventivo.query] == [f'Plano {SEGREDO}']
        assert db.session.get(PlanoPreventivo, cena['plano']).is_active
    assert [x['quantidade'] for x in ler(c, f"/api/v1/chamados/{cena['chamado']}")['consumos']] == ['2']


# ── Os dados que as telas recebem ─────────────────────────────────────────

def _locais_ativos(app_module):
    """As operações que o administrador escolhe (todas as ativas), por nome:
    o nome e, em ``rotulo``, com o cliente e o contrato na frente."""
    from app import Client
    from facilities import nomes
    with app_module.app.app_context():
        return [{'id': x.id, 'nome': x.name, 'rotulo': nomes.hierarquia(x)}
                for x in Client.query.filter(
                    Client.is_active.is_(True), Client.is_deleted.is_(False)).order_by(Client.name)]


# O responsável que a tela mostra (``facilities.responsavel``): o atribuído
# que resolve no posto, e o alerta do chamado que espera na fila.
ATRIBUIDO_AO_TECNICO = {
    'nome': 'Técnico Quatro', 'papel': 'atribuido', 'regra': None, 'rotulo': 'Técnico Quatro',
    'atribuido': True, 'motivo': None, 'acao': None, 'acompanha': None}
ATRIBUA = ('Atribua o chamado a alguém da equipe. Para o próximo já nascer com responsável: '
           'escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação '
           '(Pessoas e acessos).')
NAO_ATRIBUIDO = {
    'id': None, 'nome': None, 'papel': None, 'regra': None, 'rotulo': 'Não atribuído',
    'atribuido': False, 'motivo': 'ninguém foi atribuído a este chamado', 'acao': ATRIBUA,
    'acompanha': None}


def _previsao(prazo_utc, texto):
    """A previsão de um item com prazo, como a tela recebe."""
    return {'quando': prazo_utc.isoformat(), 'texto': texto, 'tem': True, 'vencida': False,
            'motivo': None, 'acao': None}


def _tecnicos(app_module, cid):
    """Quem pode receber chamado do local (``tecnicos_do_contrato``), por nome."""
    from facilities.chamados import servico as chs
    with app_module.app.app_context():
        return [(u.id, u.name) for u in chs.tecnicos_do_contrato(cid)]


def test_a_lista_traz_os_dados(app_module, cena, auth_client):
    from app import db
    from facilities.chamados.models import Chamado
    c = auth_client
    a, b, prev = cena['chamado'], cena['chamado_b'], cena['preventiva']
    # O que cada busca lista, na ordem. Em aberto: do mais urgente para o
    # menos (alta, média, baixa). "Todos": do mais novo para o mais antigo.
    # "Comigo": a ordem preventiva, que saiu do plano que o administrador
    # cadastrou. Visão que não existe: a "Em aberto".
    buscas = (
        # (busca, visão, os chamados, em aberto no topo, sem responsável no topo)
        ('', 'abertos', [a, prev, b], 3, 1),
        ('?visao=todos', 'todos', [b, a, prev], 3, 1),
        (f"?client_id={cena['local']}&visao=meus", 'meus', [prev], 2, 0),
        ('?visao=atrasados', 'atrasados', [], 3, 1),
        # Só o chamado de B espera na fila, sem ninguém que possa atender.
        ('?visao=sem_responsavel', 'sem_responsavel', [b], 3, 1),
        ('?prioridade=alta&categoria=hidraulica', 'abertos', [a], 3, 1),
        ('?visao=xpto', 'abertos', [a, prev, b], 3, 1),
    )
    for busca, visao, ids, em_aberto, sem_dono in buscas:
        d = ler(c, '/api/v1/chamados/' + busca)
        assert [ch['id'] for ch in d['chamados']] == ids, busca
        assert d['visao'] == visao and d['cortada'] is False and d['pode_abrir'] is True, busca
        # Os números do topo valem para a carteira (ou o local escolhido),
        # qualquer que seja a aba.
        # Teste de estresse 2: os avisos do QR em aberto têm o cartão deles
        # (o número depende do que os outros testes da rodada deixaram).
        avisos_qr, fora_do_prazo = (d['numeros'].pop(k) for k in ('avisos_qr',
                                                                  'avisos_qr_atrasados'))
        assert 0 <= fora_do_prazo <= avisos_qr, busca
        # Sem nenhum chamado resolvido, a % e o tempo médio não têm base:
        # "Sem dados" (ausência não é zero), e a tela diz de onde sai a conta.
        assert d['numeros'] == {
            'em_aberto': em_aberto, 'atrasados': 0, 'aguardando_confirmacao': 0, 'dias': 30,
            'pct_no_prazo': 'Sem dados', 'tempo_medio': 'Sem dados', 'sem_responsavel': sem_dono,
            'base_no_prazo': 'nenhum chamado resolvido com prazo no período',
            'de_teste': None}, busca
        assert d['visoes'] == [['abertos', 'Em aberto'], ['atrasados', 'Atrasados'],
                               ['sem_responsavel', 'Sem responsável'],
                               ['meus', 'Comigo'], ['confirmar', 'Aguardando confirmação'],
                               ['todos', 'Todos']]
        assert d['contratos'] == _locais_ativos(app_module)
        assert [k for k, _ in d['prioridades']] == ['urgente', 'alta', 'media', 'baixa']
        assert ['hidraulica', 'Hidráulica'] in d['categorias']
    d = ler(c, '/api/v1/chamados/?prioridade=alta&categoria=hidraulica')
    assert (d['prioridade'], d['categoria'], d['client_id']) == ('alta', 'hidraulica', None)
    assert ler(c, f"/api/v1/chamados/?client_id={cena['local']}&visao=meus")['client_id'] == cena['local']
    # A linha de cada chamado: a operação (com o cliente na frente), a área,
    # o lugar, a categoria, a fila, o selo do prazo e o acompanhamento —
    # responsável, previsão e próximo passo, os três sempre.
    por_id = {ch['id']: ch for ch in ler(c, '/api/v1/chamados/?visao=todos')['chamados']}
    with app_module.app.app_context():
        prazo_a = db.session.get(Chamado, a).prazo
        prazo_b = db.session.get(Chamado, b).prazo
    assert por_id[a] == {
        'id': a, 'numero': f'OS-{a:05d}', 'titulo': f'Vazamento {SEGREDO}',
        'prioridade': 'alta', 'prioridade_rotulo': 'Alta', 'status': 'aberto',
        'status_rotulo': 'Aberto', 'atrasado': False,
        # Prioridade alta: 24 h da abertura (aberto há instantes).
        'prazo_selo': {'tipo': 'vence', 'perto': False, 'texto': 'vence em 23h'},
        'contrato': LOCAL_A, 'area': None, 'local': 'Copa', 'categoria_rotulo': 'Hidráulica',
        'responsavel': 'Técnico Quatro',
        'operacao': OPERACAO_A, 'onde': 'Copa', 'linha': f'{OPERACAO_A} · Copa · Hidráulica',
        'fila': 'manutencao', 'fila_rotulo': 'Manutenção', 'sem_responsavel': False,
        'responsavel_inativo': None, 'de_teste': None,
        'acompanhamento': {
            'responsavel': {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO},
            'previsao': _previsao(prazo_a, 'amanhã às ' + tempo.fmt(prazo_a, '%H:%M')),
            'proximo_passo': 'Aguardando Técnico Quatro iniciar o atendimento.'}}
    # O chamado de B não tem quem resolva: espera na fila, com o alerta "Não
    # atribuído", o motivo e o que fazer — e o próximo passo é atribuir.
    assert por_id[b] == {
        'id': b, 'numero': f'OS-{b:05d}', 'titulo': 'Chamado de B',
        'prioridade': 'baixa', 'prioridade_rotulo': 'Baixa', 'status': 'aberto',
        'status_rotulo': 'Aberto', 'atrasado': False,
        'prazo_selo': {'tipo': 'vence', 'perto': False,
                       'texto': 'vence ' + tempo.fmt(prazo_b, '%d/%m %H:%M')},
        'contrato': LOCAL_B, 'area': None, 'local': '', 'categoria_rotulo': 'Outro',
        'responsavel': None,
        'operacao': LOCAL_B, 'onde': '', 'linha': f'{LOCAL_B} · Outro',
        'fila': 'gestao', 'fila_rotulo': 'Gestão e administração', 'sem_responsavel': True,
        'responsavel_inativo': None, 'de_teste': None,
        'acompanhamento': {
            'responsavel': NAO_ATRIBUIDO,
            'previsao': _previsao(prazo_b, tempo.fmt(prazo_b, '%d/%m/%Y às %H:%M')),
            'proximo_passo': 'Atribuir um responsável: ' + ATRIBUA}}
    x = por_id[prev]
    assert (x['titulo'], x['contrato'], x['local'], x['categoria_rotulo'], x['responsavel'],
            x['prioridade_rotulo'], x['atrasado']) == (
        f'Preventiva: Plano {SEGREDO}', LOCAL_A, PONTO, 'Equipamento', 'Técnico Quatro',
        'Média', False)
    assert (x['linha'], x['fila_rotulo'], x['sem_responsavel']) == (
        f'{OPERACAO_A} · {PONTO} · Equipamento', 'Manutenção', False)
    assert x['acompanhamento']['responsavel'] == {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO}
    assert x['acompanhamento']['previsao']['texto'] == 'hoje às 23:59'


def _prazo(app_module, cid, **campos):
    from app import db
    from facilities.chamados.models import Chamado
    with app_module.app.app_context():
        ch = db.session.get(Chamado, cid)
        for k, v in campos.items():
            setattr(ch, k, v)
        db.session.commit()


def test_o_selo_do_prazo_e_os_numeros(app_module, cena, auth_client):
    """Cada caso do selo do prazo — atrasado em horas e em dias, vencendo
    perto, em menos de 1 h, numa data, resolvido, parado — e os números do
    topo (a % e o tempo médio com vírgula)."""
    from app import User, db
    from facilities.chamados import servico as chs
    c = auth_client
    agora = datetime.utcnow()
    longe = agora + timedelta(days=4)
    resolvido_em = agora - timedelta(hours=5)
    casos = {
        'atrasado 2h': dict(prazo=agora - timedelta(hours=2, minutes=20)),
        'atrasado 1 dia': dict(prazo=agora - timedelta(hours=30)),
        'atrasado 3 dias': dict(prazo=agora - timedelta(days=3, hours=1)),
        'atrasado pouco': dict(prazo=agora - timedelta(minutes=20)),
        'vence perto': dict(prazo=agora + timedelta(hours=2, minutes=30)),
        'vence logo': dict(prazo=agora + timedelta(minutes=30)),
        'vence longe': dict(prazo=longe),
        'sem prazo': dict(prazo=None),
        'resolvido': dict(status='resolvido', resolvido_em=resolvido_em,
                          aberto_em=agora - timedelta(hours=60)),
        'fechado': dict(status='fechado', resolvido_em=agora - timedelta(hours=1),
                        aberto_em=agora - timedelta(hours=3), prazo=agora - timedelta(hours=2)),
        'aguardando vencido': dict(status='aguardando', prazo=agora - timedelta(hours=5),
                                   motivo_espera='Peça'),
        'aguardando no prazo': dict(status='aguardando', prazo=agora + timedelta(hours=2),
                                    motivo_espera='Terceiro'),
    }
    ids = {}
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        for nome in casos:
            ch, _ = chs.abrir_sem_duplicar(admin, cena['local'], f'Caso {nome}')
            db.session.commit()
            ids[nome] = ch.id
    for nome, campos in casos.items():
        _prazo(app_module, ids[nome], **campos)
    d = ler(c, '/api/v1/chamados/?visao=todos')
    por_id = {ch['id']: ch for ch in d['chamados']}
    # O selo de cada caso (o tom, se está perto de vencer e a frase) e a
    # borda de atrasado da linha.
    esperado = {
        'atrasado 2h': ({'tipo': 'atrasado', 'perto': False, 'texto': 'atrasado há 2h'}, True),
        'atrasado 1 dia': ({'tipo': 'atrasado', 'perto': False, 'texto': 'atrasado há 1 dia'}, True),
        'atrasado 3 dias': ({'tipo': 'atrasado', 'perto': False, 'texto': 'atrasado há 3 dias'}, True),
        'atrasado pouco': ({'tipo': 'atrasado', 'perto': False,
                            'texto': 'atrasado há menos de 1h'}, True),
        'vence perto': ({'tipo': 'vence', 'perto': True, 'texto': 'vence em 2h'}, False),
        'vence logo': ({'tipo': 'vence', 'perto': True, 'texto': 'vence em menos de 1h'}, False),
        'vence longe': ({'tipo': 'vence', 'perto': False,
                         'texto': 'vence ' + tempo.fmt(longe, '%d/%m %H:%M')}, False),
        # Em aberto e sem prazo: o selo diz "sem prazo" (antes não aparecia nada).
        'sem prazo': ({'tipo': 'sem_prazo', 'perto': False, 'texto': 'sem prazo'}, False),
        'resolvido': ({'tipo': 'ok', 'perto': False,
                       'texto': 'resolvido ' + tempo.fmt(resolvido_em, '%d/%m %H:%M')}, False),
        'fechado': (None, False),
        # Em "Aguardando" o relógio do prazo está parado (D8): nem "atrasado
        # há" nem "vence em" — o selo diz "prazo parado", como a borda e os
        # contadores.
        'aguardando vencido': ({'tipo': 'parado', 'perto': False, 'texto': 'prazo parado'}, False),
        'aguardando no prazo': ({'tipo': 'parado', 'perto': False, 'texto': 'prazo parado'}, False),
    }
    assert set(esperado) == set(casos)
    for nome, (selo, atrasado) in esperado.items():
        assert por_id[ids[nome]]['prazo_selo'] == selo, nome
        assert por_id[ids[nome]]['atrasado'] is atrasado, nome
    assert re.match(r'vence \d\d/\d\d \d\d:\d\d$', por_id[ids['vence longe']]['prazo_selo']['texto'])
    assert re.match(r'resolvido \d\d/\d\d \d\d:\d\d$', por_id[ids['resolvido']]['prazo_selo']['texto'])
    # Sem prazo, a previsão não fica muda: "Sem previsão", com o motivo e o
    # que fazer — na lista e no detalhe, que escreve "Sem prazo".
    sem_prazo = {'quando': None, 'texto': 'Sem previsão', 'tem': False, 'vencida': False,
                 'motivo': chs.MOTIVO_SEM_PRAZO, 'acao': chs.ACAO_SEM_PRAZO}
    assert por_id[ids['sem prazo']]['acompanhamento']['previsao'] == sem_prazo
    detalhe = ler(c, f"/api/v1/chamados/{ids['sem prazo']}")['chamado']
    assert detalhe['prazo'] == 'Sem prazo' and detalhe['acompanhamento']['previsao'] == sem_prazo
    assert 'Mude a prioridade do chamado' in sem_prazo['acao']
    # Vencida é a régua do chamado: em "Aguardando" o relógio está parado.
    assert por_id[ids['atrasado 2h']]['acompanhamento']['previsao']['vencida'] is True
    assert por_id[ids['aguardando vencido']]['acompanhamento']['previsao']['vencida'] is False
    # A aba "Atrasados" lista os quatro atrasados — e nenhum "Aguardando".
    atrasados = ler(c, '/api/v1/chamados/?visao=atrasados')['chamados']
    assert {ch['id'] for ch in atrasados} == {ids[n] for n in casos if n.startswith('atrasado')}
    # Os números do topo: 2 resolvidos (um fora do prazo) → 50,0%; média de
    # (55 h + 2 h) / 2 = 28,5 h → "28h"; a contagem dos atrasados.
    n = d['numeros']
    assert n['pct_no_prazo'] == '50,0%' and n['tempo_medio'] == '28h'
    assert n['atrasados'] == 4 and n['aguardando_confirmacao'] == 1
    from facilities.telas.chamados import numeros_escritos
    # O "% no prazo" mede só o resolvido que TINHA prazo, e a tela diz a base.
    assert n['base_no_prazo'] == '2 chamados resolvidos com prazo' and n['de_teste'] is None
    base = {'em_aberto': 1, 'atrasados': 1, 'aguardando_confirmacao': 0, 'dias': 30}
    sem_base = {'sem_responsavel': 0, 'de_teste': None,
                'base_no_prazo': 'nenhum chamado resolvido com prazo no período'}
    assert numeros_escritos({**base, 'pct_no_prazo': 66.7, 'horas_medias': 0.5}) == {
        **base, **sem_base, 'pct_no_prazo': '66,7%', 'tempo_medio': 'menos de 1h'}
    # Sem base, "Sem dados" — nunca "—" (faltou dado ou a tela falhou?) nem 0%.
    assert numeros_escritos({**base, 'pct_no_prazo': None, 'horas_medias': None}) == {
        **base, **sem_base, 'pct_no_prazo': 'Sem dados', 'tempo_medio': 'Sem dados'}
    assert numeros_escritos({**base, 'pct_no_prazo': 100.0, 'horas_medias': 61.0})['tempo_medio'] == '2,5 dias'
    # O que ficou fora da conta: o resolvido sem prazo e os de operação de teste.
    fora = numeros_escritos({**base, 'pct_no_prazo': 50.0, 'horas_medias': 3.0, 'sem_responsavel': 2,
                             'resolvidos_com_prazo': 1, 'resolvidos_sem_prazo': 1,
                             'de_teste_em_aberto': 2})
    assert fora['sem_responsavel'] == 2
    assert fora['base_no_prazo'] == ('1 chamado resolvido com prazo; 1 resolvido sem prazo fica '
                                     'fora da conta')
    assert fora['de_teste'] == ('2 chamados em aberto de operações de teste não entram nestes '
                                'números (aparecem na lista com o selo "Teste — fora dos '
                                'indicadores").')


def test_abrir_traz_os_dados(app_module, cena, auth_client):
    c = auth_client
    with app_module.app.app_context():
        from app import db
        from facilities.passagem.models import DiarioArea
        area = DiarioArea(client_id=cena['local'], nome='Limpeza', ativo=True)
        db.session.add_all([area, DiarioArea(client_id=cena['local'], nome='Desativada', ativo=False)])
        db.session.commit()
        area_id = area.id
    d = ler(c, f"/api/v1/chamados/novo?client_id={cena['local']}")
    # Os locais da carteira, o que veio escolhido no endereço e as áreas
    # (ativas) de cada local.
    assert d['contratos'] == _locais_ativos(app_module)
    assert {LOCAL_A, LOCAL_B} <= {x['nome'] for x in d['contratos']}
    assert d['client_id'] == cena['local']
    # As áreas da Passagem (só as ativas) e, depois delas, as áreas do local
    # que têm QR, como ``ponto:<id>`` (teste 360-3).
    areas = d['areas'][str(cena['local'])]
    assert [a for a in areas if isinstance(a['id'], int)] == [{'id': area_id, 'nome': 'Limpeza'}]
    assert areas[0] == {'id': area_id, 'nome': 'Limpeza'}
    assert all(str(a['id']).startswith('ponto:') for a in areas[1:])
    assert d['prioridades'] == [['urgente', 'Urgente'], ['alta', 'Alta'], ['media', 'Média'],
                                ['baixa', 'Baixa']]
    assert [k for k, _ in d['categorias']] == [
        'eletrica', 'hidraulica', 'ar_condicionado', 'civil', 'marcenaria', 'limpeza',
        'seguranca', 'equipamento', 'outro']
    # As filas de atendimento (obrigatória quando a operação não tem quem
    # receba o chamado sozinho) e a que cada categoria sugere.
    assert d['filas'] == [['manutencao', 'Manutenção'], ['limpeza', 'Limpeza e conservação'],
                          ['seguranca', 'Segurança e portaria'],
                          ['gestao', 'Gestão e administração']]
    assert (d['fila_da_categoria']['hidraulica'], d['fila_da_categoria']['limpeza'],
            d['fila_da_categoria']['outro']) == ('manutencao', 'limpeza', 'gestao')
    # Antes de salvar, na operação que veio escolhida: quem será o
    # responsável automático (a encarregada da operação), quem recebe o aviso
    # e a régua de prazo que vale, com a origem.
    previsto = d['avisados']
    assert previsto['client_id'] == cena['local'] and previsto['pessoas'] == []
    assert previsto['responsavel'] == {
        'id': cena['enc'], 'nome': 'Encarregada Quatro', 'papel': 'encarregado',
        'regra': 'encarregado da operação',
        'rotulo': 'Encarregada Quatro (encarregado da operação)', 'atribuido': True,
        'motivo': None, 'acao': None, 'acompanha': None, 'e_voce': False}
    assert previsto['regua']['texto'] == (
        'Prazo para resolver: urgente 4 h · alta 24 h · média 3 dias · baixa 7 dias. '
        'Origem: padrão do sistema.')
    assert previsto['regua']['do_cliente'] is False
    assert ler(c, '/api/v1/chamados/novo')['client_id'] is None
    assert ler(c, '/api/v1/chamados/novo')['avisados'] is None
    # Em B não há ninguém na rota nem encarregado: a tela diz "Não atribuído"
    # com o motivo e o que fazer — é aí que a fila passa a ser obrigatória.
    b = ler(c, f"/api/v1/chamados/avisados?client_id={cena['local_b']}")['responsavel']
    assert (b['atribuido'], b['rotulo'], b['id']) == (False, 'Não atribuído', None)
    assert b['motivo'] == ('não há ninguém escalado na rota desta operação hoje nem encarregado '
                           'ativo ligado a ela')
    assert b['acao'] == ('Escale alguém na rota (Rotina das operações) ou ligue um encarregado '
                         'à operação (Pessoas e acessos).')


def test_o_chamado_traz_os_dados(app_module, cena, auth_client):
    from app import db
    from facilities.chamados.models import Chamado
    c = auth_client
    a = cena['chamado']
    d = ler(c, f'/api/v1/chamados/{a}')
    with app_module.app.app_context():
        no_banco = db.session.get(Chamado, a)
        aberto_em, prazo = tempo.fmt(no_banco.aberto_em), tempo.fmt(no_banco.prazo)
        anexo_id = no_banco.anexos[0].id
    ch = d['chamado']
    assert (ch['titulo'], ch['numero'], ch['client_id']) == (
        f'Vazamento {SEGREDO}', f'OS-{a:05d}', cena['local'])
    assert (ch['contrato'], ch['local'], ch['categoria_rotulo']) == (LOCAL_A, 'Copa', 'Hidráulica')
    assert (ch['solicitante'], ch['aberto_em']) == ('Encarregada Quatro', aberto_em)
    assert (ch['responsavel'], ch['responsavel_id'], ch['prazo']) == (
        'Técnico Quatro', cena['tec'], prazo)
    assert re.match(r'\d\d/\d\d/\d{4} \d\d:\d\d$', ch['aberto_em'])
    assert re.match(r'\d\d/\d\d/\d{4} \d\d:\d\d$', ch['prazo'])
    assert ch['descricao'] == 'Pinga sem parar' and ch['origem'] == 'manual'
    # A operação com o cliente na frente, a fila e o acompanhamento:
    # responsável (o técnico atribuído), previsão e próximo passo.
    assert (ch['operacao'], ch['onde'], ch['fila_rotulo']) == (OPERACAO_A, 'Copa', 'Manutenção')
    assert (ch['sem_responsavel'], ch['responsavel_inativo'], ch['de_teste']) == (False, None, None)
    assert ch['acompanhamento'] == {
        'responsavel': {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO},
        'previsao': _previsao(no_banco.prazo, 'amanhã às ' + tempo.fmt(no_banco.prazo, '%H:%M')),
        'proximo_passo': 'Aguardando Técnico Quatro iniciar o atendimento.'}
    assert (ch['pausa'], ch['solucao'], ch['motivo_espera'], ch['visita']) == (None, '', '', None)
    # O que o administrador pode fazer num chamado aberto e já atribuído.
    assert set(d['acoes']) == {'comentar', 'atribuir', 'prioridade', 'cancelar', 'iniciar'}
    assert [(t['id'], t['nome']) for t in d['tecnicos']] == _tecnicos(app_module, cena['local'])
    assert {'id': cena['tec'], 'nome': 'Técnico Quatro',
            'perfil': 'Técnico de manutenção'} in d['tecnicos']
    # Quem resolve no posto também recebe chamado: a encarregada da operação.
    assert {'id': cena['enc'], 'nome': 'Encarregada Quatro', 'perfil': 'Encarregado'} in d['tecnicos']
    assert d['sem_tecnicos'] is None
    assert d['prioridades'] == [['urgente', 'Urgente'], ['alta', 'Alta'], ['media', 'Média'],
                                ['baixa', 'Baixa']]
    # O histórico: quem fez, o que fez e o texto.
    assert [(e['tipo'], e['autor'], e['rotulo'], e['texto']) for e in d['eventos']] == [
        ('aberto', 'Encarregada Quatro', 'abriu o chamado', 'Prioridade alta.'),
        # Nasceu com a encarregada da operação (a regra do responsável); o
        # administrador passou ao técnico.
        ('atribuido_auto', 'Sistema', 'escolheu o responsável',
         'Atribuído automaticamente a Encarregada Quatro (encarregado da operação).'),
        ('atribuido', 'Administrador', 'atribuiu',
         'Responsável: Técnico Quatro (antes: Encarregada Quatro)'),
        ('comentario', 'Administrador', 'comentou', 'Vou olhar')]
    assert all(re.match(r'\d\d/\d\d/\d{4} \d\d:\d\d$', e['quando']) for e in d['eventos'])
    # A foto: a miniatura e o arquivo continuam servidos pelo servidor.
    assert d['anexos'] == [{'id': anexo_id, 'nome': 'f.png', 'momento': 'antes', 'imagem': True,
                            'url': f'/chamados/anexos/{anexo_id}'}]
    arquivo = c.get(d['anexos'][0]['url'])
    assert arquivo.status_code == 200 and arquivo.mimetype == 'image/png' and arquivo.data == _png()
    # O material usado, com o valor (2 × R$ 3,50) para quem vê custo.
    [m] = d['consumos']
    assert re.match(r'\d\d/\d\d \d\d:\d\d$', m.pop('quando'))
    assert m == {'quantidade': '2', 'unidade': 'un', 'material': 'Fita veda-rosca',
                 'pessoa': 'Administrador', 'valor': 'R$ 7,00'}
    assert d['ve_custo'] is True and d['pode_anexar'] is True
    assert d['materiais'] == [{'id': cena['material'], 'nome': 'Fita veda-rosca', 'unidade': 'un'}]
    # A ordem da preventiva: a origem, o responsável do plano e quem abriu.
    d = ler(c, f"/api/v1/chamados/{cena['preventiva']}")
    assert d['chamado']['origem'] == 'preventiva'
    assert d['chamado']['titulo'] == f'Preventiva: Plano {SEGREDO}'
    assert d['chamado']['responsavel'] == 'Técnico Quatro' and d['chamado']['local'] == PONTO
    assert [(e['tipo'], e['autor'], e['texto']) for e in d['eventos']] == [
        ('aberto', 'Sistema', 'Aberto pelo plano preventivo.'),
        ('atribuido_auto', 'Sistema',
         'Atribuído a Técnico Quatro, responsável do plano preventivo.')]


def test_chamado_nao_atribuido_e_sem_ninguem_para_receber(app_module, cena, auth_client):
    """O chamado de B espera na fila: o detalhe traz o alerta "Não atribuído"
    (a fila, o motivo e o que fazer) e a trilha diz por quê. Sem ninguém
    ligado à operação para receber, a troca de responsável fica bloqueada com
    a explicação — a mesma frase da recusa do servidor, que não grava nada."""
    from facilities.chamados import servico as chs
    c = auth_client
    b = cena['chamado_b']
    d = ler(c, f'/api/v1/chamados/{b}')
    ch = d['chamado']
    assert (ch['sem_responsavel'], ch['responsavel'], ch['responsavel_id']) == (True, None, None)
    assert (ch['fila'], ch['fila_rotulo']) == ('gestao', 'Gestão e administração')
    assert ch['acompanhamento']['responsavel'] == NAO_ATRIBUIDO
    assert ch['acompanhamento']['proximo_passo'] == 'Atribuir um responsável: ' + ATRIBUA
    assert [(e['tipo'], e['autor'], e['rotulo'], e['texto']) for e in d['eventos']] == [
        ('aberto', 'Administrador', 'abriu o chamado', 'Prioridade baixa.'),
        ('sem_responsavel', 'Sistema', 'não achou responsável',
         'Chamado não atribuído: ficou na fila Gestão e administração. Motivo: não há ninguém '
         'escalado na rota desta operação hoje nem encarregado ativo ligado a ela.')]
    # A ação existe para o administrador, mas não há a quem atribuir.
    assert 'atribuir' in d['acoes'] and d['tecnicos'] == []
    assert d['sem_tecnicos'] == chs.MSG_NINGUEM_PARA_ATRIBUIR
    assert 'Ligue alguém à operação em Pessoas e acessos' in d['sem_tecnicos']
    antes = _retrato(app_module, b)
    for dados in ({'acao': 'atribuir', 'responsavel_id': str(cena['tec'])}, {'acao': 'atribuir'}):
        r, j = _envio(c, f'/api/v1/chamados/{b}/acao', data=dados)
        assert r.status_code == 400 and j['error'] == chs.MSG_NINGUEM_PARA_ATRIBUIR, dados
    assert _retrato(app_module, b) == antes
    # Com alguém ligado à operação, a lista aparece e a atribuição vale.
    with app_module.app.app_context():
        tec_b = fabrica.pessoa(app_module, 'ch4a.tecb@trino.com', 'tecnico', locais=[LOCAL_B],
                               nome='Técnica de B')
    d = ler(c, f'/api/v1/chamados/{b}')
    assert d['sem_tecnicos'] is None
    assert d['tecnicos'] == [{'id': tec_b, 'nome': 'Técnica de B', 'perfil': 'Técnico de manutenção'}]
    r, j = _envio(c, f'/api/v1/chamados/{b}/acao', data={'acao': 'atribuir', 'responsavel_id': str(tec_b)})
    assert r.status_code == 200
    assert _recados(j) == [('success', 'Chamado atribuído a Técnica de B, que já recebeu o aviso.')]
    ch = ler(c, f'/api/v1/chamados/{b}')['chamado']
    assert (ch['sem_responsavel'], ch['responsavel']) == (False, 'Técnica de B')
    assert ch['acompanhamento']['responsavel']['atribuido'] is True


def test_o_tempo_parado_e_a_solucao(app_module, cena, auth_client):
    c = auth_client
    _prazo(app_module, cena['chamado'], pausa_total_seg=2 * 3600 + 5 * 60, status='resolvido',
           solucao='Troquei o reparo', resolvido_em=datetime.utcnow())
    d = ler(c, f"/api/v1/chamados/{cena['chamado']}")
    assert d['chamado']['pausa'] == '2 h 5 min aguardando (somado ao prazo)'
    assert d['chamado']['solucao'] == 'Troquei o reparo'
    assert d['chamado']['status_rotulo'] == 'Resolvido — aguardando confirmação'
    assert d['chamado']['prazo_selo']['tipo'] == 'ok'
    assert set(d['acoes']) == {'confirmar', 'reabrir', 'comentar'}
    assert d['tecnicos'] == []          # a lista de quem atende só vai com o "atribuir"


def test_as_demandas_trazem_os_dados(app_module, cena, auth_client):
    c = auth_client
    a, b, prev = cena['chamado'], cena['chamado_b'], cena['preventiva']
    # A ordem preventiva vence hoje (às 23:59 do vencimento); o chamado de A
    # (alta, 24 h) e o de B (baixa, 7 dias) estão no prazo. A fila põe
    # primeiro o que vence antes.
    link = {x: f'/novo/chamados/{x}' for x in (a, b, prev)}
    buscas = (
        # (busca, os itens na ordem, os cartões)
        ('', [prev, a, b], {'hoje': 1, 'no_prazo': 2}),
        (f"?local={cena['local']}", [prev, a], {'hoje': 1, 'no_prazo': 1}),
        ('?tipo=preventiva', [prev], {'hoje': 1}),
        # A situação escolhida filtra a lista, não os cartões.
        ('?situacao=no_prazo', [a, b], {'hoje': 1, 'no_prazo': 2}),
        (f"?local={cena['local']}&tipo=chamado&situacao=", [a], {'no_prazo': 1}),
        # Local que não é da carteira no filtro: ignorado.
        ('?local=999999', [prev, a, b], {'hoje': 1, 'no_prazo': 2}),
    )
    zerada = {'atrasada': 0, 'hoje': 0, 'no_prazo': 0, 'parada': 0, 'sem_prazo': 0}
    for busca, ids, contagem in buscas:
        d = ler(c, '/api/v1/demandas/' + busca)
        assert [i['link'] for i in d['itens']] == [link[x] for x in ids], busca
        assert d['contagem'] == {**zerada, **contagem}, busca
        assert d['situacoes'] == [['atrasada', 'Atrasada'], ['hoje', 'Vence hoje'],
                                  ['no_prazo', 'No prazo'], ['parada', 'Aguardando (prazo parado)'],
                                  ['sem_prazo', 'Sem prazo']]
        assert d['locais'] == _locais_ativos(app_module)
        for i in d['itens']:
            assert re.match(r'\d\d/\d\d \d\d:\d\d$', i['prazo']), (busca, i)
    # Cada linha: o tipo, a situação, o número, o título, a operação (com o
    # cliente na frente), o estado, o responsável e a fila; o chamado em
    # aberto sem ninguém que possa atender vem marcado.
    d = ler(c, '/api/v1/demandas/')
    linhas = [{k: v for k, v in i.items() if k not in ('prazo', 'acompanhamento')}
              for i in d['itens']]
    # O histórico é do pedido do QR público (teste 360-2) e o "pedido por",
    # do pedido de insumo; aqui, vazios.
    comum = {'estado': 'Aberto', 'historico': [], 'pedido_por': None, 'de_teste': None,
             # Nada urgente nem preventiva vencida neste cenário.
             'urgente': False, 'vencida': None}
    assert linhas == [
        {'tipo': 'preventiva', 'tipo_rotulo': 'Preventiva', 'situacao': 'hoje',
         'situacao_rotulo': 'Vence hoje', 'numero': f'OS-{prev:05d}',
         'titulo': f'Preventiva: Plano {SEGREDO}', 'local': LOCAL_A, 'operacao': OPERACAO_A,
         'responsavel': 'Técnico Quatro', 'sem_responsavel': False,
         'fila_rotulo': 'Manutenção', 'link': link[prev], **comum},
        {'tipo': 'chamado', 'tipo_rotulo': 'Chamado', 'situacao': 'no_prazo',
         'situacao_rotulo': 'No prazo', 'numero': f'OS-{a:05d}',
         'titulo': f'Vazamento {SEGREDO}', 'local': LOCAL_A, 'operacao': OPERACAO_A,
         'responsavel': 'Técnico Quatro', 'sem_responsavel': False,
         'fila_rotulo': 'Manutenção', 'link': link[a], **comum},
        {'tipo': 'chamado', 'tipo_rotulo': 'Chamado', 'situacao': 'no_prazo',
         'situacao_rotulo': 'No prazo', 'numero': f'OS-{b:05d}', 'titulo': 'Chamado de B',
         'local': LOCAL_B, 'operacao': LOCAL_B, 'responsavel': '', 'sem_responsavel': True,
         'fila_rotulo': 'Gestão e administração', 'link': link[b], **comum}]
    # Responsável, previsão e próximo passo — os três, em toda demanda. A de B
    # não tem responsável: o alerta, com o motivo e o que fazer.
    for i in d['itens']:
        assert set(i['acompanhamento']) == {'responsavel', 'previsao', 'proximo_passo'}, i
        assert i['acompanhamento']['previsao']['tem'] is True and i['acompanhamento']['proximo_passo']
    assert [i['acompanhamento']['responsavel'] for i in d['itens']] == [
        {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO}, {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO},
        NAO_ATRIBUIDO]
    assert d['itens'][0]['acompanhamento']['previsao']['texto'] == 'hoje às 23:59'
    assert d['itens'][2]['acompanhamento']['proximo_passo'] == 'Atribuir um responsável: ' + ATRIBUA
    assert d['fora_por_teste'] is None
    assert d['itens'][0]['prazo'] == tempo.hoje().strftime('%d/%m') + ' 23:59'
    assert (d['local'], d['tipo'], d['situacao']) == (None, '', '')
    assert [k for k, _ in d['tipos']] == ['chamado', 'preventiva', 'publico', 'visita', 'insumo',
                                          'cobranca']
    # Os cartões contam com o mesmo filtro de tipo (e de local) da lista:
    # sem situação escolhida, a soma deles é o tamanho da lista.
    for busca in ('', '?tipo=preventiva', '?tipo=chamado', f"?local={cena['local']}&tipo=chamado"):
        d = ler(c, '/api/v1/demandas/' + busca)
        assert sum(d['contagem'].values()) == len(d['itens']), busca
    so_chamados = ler(c, '/api/v1/demandas/?tipo=chamado')
    assert len(so_chamados['itens']) < len(ler(c, '/api/v1/demandas/')['itens'])
    for k in so_chamados['contagem']:
        com_situacao = ler(c, f'/api/v1/demandas/?tipo=chamado&situacao={k}')
        assert so_chamados['contagem'][k] == len(com_situacao['itens']), k
    d = ler(c, f"/api/v1/demandas/?local={cena['local']}")
    tipos = {i['tipo'] for i in d['itens']}
    assert {'chamado', 'preventiva'} <= tipos and d['local'] == cena['local']
    [p] = [i for i in d['itens'] if i['tipo'] == 'preventiva']
    assert p['link'] == f"/novo/chamados/{cena['preventiva']}" and p['tipo_rotulo'] == 'Preventiva'
    assert re.match(r'\d\d/\d\d \d\d:\d\d$', p['prazo'])
    # As cobranças do cliente: a tela nova delas.
    assert d['links']['cobrancas'] == '/novo/cobrancas/'


def test_a_preventiva_traz_os_dados(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    d = ler(c, f'/api/v1/preventiva/locais/{a}')
    hoje = tempo.hoje()
    assert d['local'] == {'id': a, 'nome': LOCAL_A, 'rotulo': OPERACAO_A, 'de_teste': None}
    # O plano: a ordem de hoje já abriu, e o próximo vencimento andou um
    # intervalo (15 dias).
    assert d['planos'] == [{
        'id': cena['plano'], 'nome': f'Plano {SEGREDO}', 'ativo': True,
        'ponto_id': cena['ponto'], 'ponto': PONTO,
        'equipamento_id': cena['equipamento'], 'equipamento': 'Secador de mãos',
        'modelo_id': cena['modelo'], 'modelo': f'Checklist {SEGREDO}',
        'intervalo_dias': 15, 'antecedencia_dias': 0,
        'proxima_em': (hoje + timedelta(days=15)).strftime('%d/%m/%Y'),
        'proxima_em_iso': (hoje + timedelta(days=15)).isoformat(),
        'prioridade': 'media', 'prioridade_rotulo': 'Média',
        'responsavel_id': cena['tec'], 'responsavel': 'Técnico Quatro',
        # Quem recebe a próxima ordem: o responsável do plano, que está ativo.
        'responsavel_inativo': False, 'proxima_vencida': False,
        'quem_recebe': {'id': cena['tec'], **ATRIBUIDO_AO_TECNICO},
        'ciclos': [{'vencimento': hoje.strftime('%d/%m/%Y'), 'quando': 'Vence hoje',
                    'vencido': False,
                    # Só a ordem vencida e não feita traz o atraso e o acompanhamento.
                    'atraso': None, 'acompanhamento': None,
                    'chamado': {'url': f"/novo/chamados/{cena['preventiva']}",
                                'numero': f"OS-{cena['preventiva']:05d}",
                                'status_rotulo': 'Aberto'}}],
        # Quando a ordem do próximo vencimento abre (teste 360): no dia dele
        # (antecedência zero), ainda não aberta, e o administrador pode abrir já.
        'abre_em': (hoje + timedelta(days=15)).strftime('%d/%m/%Y'), 'abre': 'depois',
        'ordem_aberta': None, 'pode_abrir_agora': True}]
    assert d['pode_abrir'] is True
    assert set(d['rotina']) >= {'a_cada_min', 'parada', 'ultima'} and d['rotina']['a_cada_min'] == 5
    # O que o "Novo plano" oferece: os pontos, os checklists publicados, os
    # equipamentos e quem atende o local.
    assert d['pontos'] == [{'id': cena['ponto'], 'rotulo': PONTO, 'ativo': True}]
    assert d['modelos'] == [{'id': cena['modelo'], 'nome': f'Checklist {SEGREDO}', 'ativo': True}]
    assert d['equipamentos'] == [{'id': cena['equipamento'], 'nome': 'Secador de mãos', 'ativo': True}]
    assert [(t['id'], t['nome']) for t in d['tecnicos']] == _tecnicos(app_module, a)
    assert {'id': cena['tec'], 'nome': 'Técnico Quatro',
            'perfil': 'Técnico de manutenção'} in d['tecnicos']
    assert d['sem_tecnicos'] is None
    assert d['prioridades'] == [['urgente', 'Urgente'], ['alta', 'Alta'], ['media', 'Média'],
                                ['baixa', 'Baixa']]
    assert d['hoje'] == hoje.isoformat() and d['pode_montar'] is True
    assert d['links'] == {'pontos': f'/novo/cadastros/locais/{a}', 'checklists': f'/novo/rotas/locais/{a}'}


# ── Os envios ─────────────────────────────────────────────────────────────

def _retrato(app_module, cid):
    from app import db
    from facilities.chamados.models import Chamado
    with app_module.app.app_context():
        ch = db.session.get(Chamado, cid)
        return {'status': ch.status, 'prioridade': ch.prioridade, 'responsavel': ch.responsavel_id,
                'solucao': ch.solucao, 'motivo_espera': ch.motivo_espera, 'categoria': ch.categoria,
                'local': ch.local, 'descricao': ch.descricao, 'area': ch.area_id,
                'eventos': [(e.tipo, e.texto) for e in ch.eventos],
                'anexos': [(a.momento, a.mime) for a in ch.anexos],
                'prazo_desde_abertura': round((ch.prazo - ch.aberto_em).total_seconds()) if ch.prazo else None}


def test_abrir_chamado(app_module, cena):
    from facilities.chamados.models import Chamado
    with app_module.app.app_context():
        # Com um gestor ligado ao local, a abertura avisa alguém (D3).
        fabrica.pessoa(app_module, 'ch4a.gestor@trino.com', 'pleno', locais=[LOCAL_A])
    c = fabrica.entrar(app_module, 'ch4a.enc@trino.com')
    a = cena['local']
    form = lambda: {'client_id': str(a), 'titulo': 'Lâmpada queimada', 'local': 'Hall',  # noqa: E731
                    'descricao': 'Lâmpada', 'categoria': 'eletrica', 'prioridade': 'urgente',
                    'arquivo': [_foto('a.png'), _foto('b.png')]}
    r, j = _envio(c, '/api/v1/chamados/', data=form(), content_type='multipart/form-data')
    assert r.status_code == 200
    n = int(j['destino'].rsplit('/', 1)[1])
    assert n not in (cena['chamado'], cena['chamado_b'], cena['preventiva'])
    assert j['destino'] == f'/novo/chamados/{n}'
    # A tela diz com quem o chamado ficou e por qual regra: sem ninguém na
    # rota hoje, a encarregada da operação — que aqui é quem abriu.
    eu = 'Responsável: você (encarregado da operação), por atribuição automática.'
    assert _recados(j) == [
        ('success', f'Chamado OS-{n:05d} aberto. {eu} A gestão da operação foi avisada.')]
    aberto = _retrato(app_module, n)
    assert aberto == {
        'status': 'aberto', 'prioridade': 'urgente', 'responsavel': cena['enc'], 'solucao': None,
        'motivo_espera': None, 'categoria': 'eletrica', 'local': 'Hall', 'descricao': 'Lâmpada',
        'area': None,
        'eventos': [('aberto', 'Prioridade urgente.'),
                    ('atribuido_auto', 'Atribuído automaticamente a Encarregada Quatro '
                                       '(encarregado da operação).')],
        'anexos': [('antes', 'image/png'), ('antes', 'image/png')],
        'prazo_desde_abertura': 4 * 3600}                    # urgente: 4 h
    # O formulário enviado duas vezes (duplo toque): o mesmo chamado, sem
    # gravar as fotos de novo — a tela só repete com quem ele está.
    r, j = _envio(c, '/api/v1/chamados/', data=form(), content_type='multipart/form-data')
    assert r.status_code == 200 and j['destino'] == f'/novo/chamados/{n}'
    assert _recados(j) == [
        ('success', f'Chamado OS-{n:05d} aberto. Responsável: Encarregada Quatro.')]
    assert _retrato(app_module, n) == aberto
    with app_module.app.app_context():
        assert Chamado.query.filter_by(titulo='Lâmpada queimada').count() == 1
    # Foto que não confere: o chamado abre, com o aviso.
    r, j = _envio(c, '/api/v1/chamados/', content_type='multipart/form-data', data={
        'client_id': str(a), 'titulo': 'Foto ruim', 'arquivo': (io.BytesIO(b'nada'), 'x.png')})
    n = int(j['destino'].rsplit('/', 1)[1])
    assert r.status_code == 200 and j['destino'] == f'/novo/chamados/{n}'
    assert _recados(j) == [('warning', f'Chamado OS-{n:05d} aberto, mas arquivo recusado (formato, '
                                       'tamanho ou conteúdo não confere): x.png. '
                                       f'{eu} A gestão da operação foi avisada.')]
    ruim = _retrato(app_module, n)
    assert (ruim['status'], ruim['anexos'], ruim['prioridade']) == ('aberto', [], 'media')
    # A recusa: sem título, e em operação que não é da carteira (em JSON).
    with app_module.app.app_context():
        quantos = Chamado.query.count()
    for dados, frase in (
            ({'client_id': str(a), 'titulo': ''}, 'Diga em uma linha qual é o problema.'),
            ({'client_id': str(cena['local_b']), 'titulo': 'Fora'},
             'Esta operação não está entre as suas operações.')):
        r, j = _envio(c, '/api/v1/chamados/', json=dados)
        assert r.status_code == 400 and j['error'] == frase
        assert _recados(j) == [('danger', frase)]
        assert j['destino'] == f"/novo/chamados/novo?client_id={dados['client_id']}"
    with app_module.app.app_context():
        assert Chamado.query.count() == quantos


def test_o_ciclo_do_chamado(app_module, cena, auth_client):
    """A sequência de ações num chamado: o recado de cada passo, a recusa da
    regra (400, com a frase) e o chamado no fim. O corpo vai como formulário,
    em JSON ou com foto — a ação é a mesma."""
    from app import User, db
    from facilities.chamados import servico as chs
    c = auth_client
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        ch, _ = chs.abrir_sem_duplicar(admin, cena['local'], 'Ciclo', prioridade='media')
        db.session.commit()
        y = ch.id
    nao_disponivel = ('Esta ação não está disponível para você neste momento do chamado '
                      '(situação atual: fechado).')
    passos = [
        # (o envio, em JSON?, o código, o tom, a frase)
        ({'acao': 'atribuir', 'responsavel_id': str(cena['tec'])}, False, 200, 'success',
         'Chamado atribuído a Técnico Quatro, que já recebeu o aviso.'),
        ({'acao': 'atribuir', 'responsavel_id': str(cena['tec'])}, False, 200, 'info',
         'Técnico Quatro já é o responsável por este chamado.'),
        ({'acao': 'prioridade', 'prioridade': 'urgente', 'texto': 'Piorou'}, False, 200, 'success',
         'Prioridade alterada para urgente. Novo prazo: '),
        ({'acao': 'iniciar'}, False, 200, 'success', 'Atendimento iniciado.'),
        # Recusa: sem motivo.
        ({'acao': 'aguardar', 'texto': ''}, False, 400, 'danger',
         'Diga o que está faltando (peça, terceiro, acesso…).'),
        ({'acao': 'aguardar', 'texto': 'Peça encomendada'}, False, 200, 'success',
         'Chamado posto em espera.'),
        ({'acao': 'retomar'}, True, 200, 'success', 'Atendimento retomado.'),
        ({'acao': 'comentar', 'texto': 'Chegou a peça'}, True, 200, 'success',
         'Comentário registrado.'),
        # Quem pediu foi o próprio administrador: não há a quem avisar.
        ({'acao': 'resolver', 'texto': 'Troquei o reparo', 'arquivo': None}, False, 200, 'success',
         'Chamado marcado como resolvido.'),
        ({'acao': 'reabrir', 'texto': 'Ainda pinga'}, False, 200, 'success', 'Chamado reaberto.'),
        ({'acao': 'resolver', 'texto': 'Apertei de novo'}, False, 200, 'success',
         'Chamado marcado como resolvido.'),
        ({'acao': 'confirmar'}, False, 200, 'success', 'Chamado fechado. Obrigado por confirmar.'),
        # O mesmo toque de novo (duplo clique): confirma, sem gravar outra vez.
        ({'acao': 'confirmar'}, False, 200, 'success', 'Chamado fechado. Obrigado por confirmar.'),
        # Fechado: mais nada se faz; e ação que não existe.
        ({'acao': 'comentar', 'texto': 'Obrigado'}, True, 400, 'danger', nao_disponivel),
        ({'acao': 'xpto'}, False, 400, 'danger', nao_disponivel),
    ]
    for dados, em_json, codigo, tom, frase in passos:
        dados = dict(dados)
        if 'arquivo' in dados:
            dados['arquivo'] = _foto('depois.png')
            r, j = _envio(c, f'/api/v1/chamados/{y}/acao', data=dados, content_type='multipart/form-data')
        elif em_json:
            r, j = _envio(c, f'/api/v1/chamados/{y}/acao', json=dados)
        else:
            r, j = _envio(c, f'/api/v1/chamados/{y}/acao', data=dados)
        assert r.status_code == codigo, (dados, r.status_code, j)
        [(tipo, texto)] = _recados(j)
        assert tipo == tom, (dados, j)
        if dados['acao'] == 'prioridade':
            assert re.match(re.escape(frase) + r'\d\d/\d\d/\d{4} \d\d:\d\d\.$', texto), texto
        else:
            assert texto == frase, (dados, j)
        assert j['destino'] == f'/novo/chamados/{y}', dados
        assert j.get('error') == (frase if codigo == 400 else None), (dados, j)
    b = _retrato(app_module, y)
    eventos = b.pop('eventos')
    assert b == {
        'status': 'fechado', 'prioridade': 'urgente', 'responsavel': cena['tec'],
        'solucao': 'Apertei de novo', 'motivo_espera': None, 'categoria': 'outro', 'local': None,
        'descricao': None, 'area': None, 'anexos': [('depois', 'image/png')],
        # Reaberto: prazo novo pela régua (urgente, 4 h), contado da reabertura.
        'prazo_desde_abertura': b['prazo_desde_abertura']}
    assert 4 * 3600 <= b['prazo_desde_abertura'] < 4 * 3600 + 120
    # Nasceu com a encarregada da operação (a responsável automática); a
    # trilha guarda de quem o chamado saiu quando passou ao técnico.
    assert [t for t, _ in eventos] == [
        'aberto', 'atribuido_auto', 'atribuido', 'prioridade', 'iniciado', 'aguardando',
        'retomado', 'comentario', 'resolvido', 'reaberto', 'resolvido', 'fechado']
    textos = dict((t, x) for t, x in eventos
                  if t in ('atribuido_auto', 'atribuido', 'prioridade', 'comentario'))
    assert textos == {
        'atribuido_auto': 'Atribuído automaticamente a Encarregada Quatro (encarregado da operação).',
        'atribuido': 'Responsável: Técnico Quatro (antes: Encarregada Quatro)',
        'prioridade': 'Prioridade urgente — Piorou', 'comentario': 'Chegou a peça'}
    assert [x for t, x in eventos if t == 'resolvido'] == ['Troquei o reparo', 'Apertei de novo']
    assert [x for t, x in eventos if t == 'aguardando'] == [
        'Peça encomendada — o prazo fica parado enquanto espera.']
    # Cancelar, com uma foto junto: cancela, e a foto não entra em chamado
    # encerrado.
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        ch, _ = chs.abrir_sem_duplicar(admin, cena['local'], 'Cancelar')
        db.session.commit()
        y = ch.id
    r, j = _envio(c, f'/api/v1/chamados/{y}/acao', data={'acao': 'cancelar', 'texto': 'Duplicado', 'arquivo': _foto()},
                  content_type='multipart/form-data')
    assert r.status_code == 200 and j['destino'] == f'/novo/chamados/{y}'
    assert _recados(j) == [
        ('success', 'Chamado cancelado.'),
        ('warning', 'Os arquivos não foram guardados: o chamado está encerrado.')]
    cancelado = _retrato(app_module, y)
    assert cancelado['status'] == 'cancelado' and cancelado['anexos'] == []
    assert cancelado['eventos'] == [
        ('aberto', 'Prioridade média.'),
        ('atribuido_auto', 'Atribuído automaticamente a Encarregada Quatro (encarregado da operação).'),
        ('cancelado', 'Duplicado')]


def test_a_acao_aceita_corpo_json(app_module, cena, auth_client):
    """``POST /api/v1/chamados/<id>/acao`` lê o corpo em JSON como o
    formulário (``_dados``): a ação é feita do mesmo jeito; a recusa da regra
    volta em JSON, 400 com a frase; o formulário segue igual."""
    from facilities.chamados.models import Chamado
    c = auth_client
    url = f"/api/v1/chamados/{cena['chamado']}/acao"
    r, j = _envio(c, url, json={'acao': 'comentar', 'texto': 'Comentário em JSON'})
    assert r.status_code == 200 and j['destino'] == f"/novo/chamados/{cena['chamado']}"
    with app_module.app.app_context():
        from app import db
        ch = db.session.get(Chamado, cena['chamado'])
        assert [e.texto for e in ch.eventos if e.tipo == 'comentario'][-1] == 'Comentário em JSON'
    r, j = _envio(c, url, json={'acao': 'iniciar'})
    assert r.status_code == 200 and _recados(j) == [('success', 'Atendimento iniciado.')]
    with app_module.app.app_context():
        from app import db
        assert db.session.get(Chamado, cena['chamado']).status == 'em_atendimento'
    # A recusa por um campo do corpo (o motivo vazio) volta em JSON.
    r, j = _envio(c, url, json={'acao': 'aguardar', 'texto': ''})
    assert r.status_code == 400 and j['error'].startswith('Diga o que está faltando')
    with app_module.app.app_context():
        from app import db
        assert db.session.get(Chamado, cena['chamado']).status == 'em_atendimento'
    r, j = _envio(c, url, data={'acao': 'comentar', 'texto': 'Comentário no formulário'})
    assert r.status_code == 200 and j['destino'] == f"/novo/chamados/{cena['chamado']}"
    with app_module.app.app_context():
        from app import db
        ch = db.session.get(Chamado, cena['chamado'])
        assert [e.texto for e in ch.eventos if e.tipo == 'comentario'] == [
            'Vou olhar', 'Comentário em JSON', 'Comentário no formulário']


def test_quem_nao_e_responsavel_e_recusado(app_module, cena):
    from facilities.chamados.models import Chamado
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'ch4a.tec2@trino.com', 'tecnico', locais=[LOCAL_A])
    c = fabrica.entrar(app_module, 'ch4a.tec2@trino.com')
    antes = _retrato(app_module, cena['chamado'])
    r, j = _envio(c, f"/api/v1/chamados/{cena['chamado']}/acao", data={'acao': 'iniciar'})
    assert r.status_code == 400
    assert j['error'] == ('Esta ação não está disponível para você neste momento do chamado '
                          '(situação atual: aberto).')
    assert _recados(j) == [('danger', j['error'])]
    assert j['destino'] == f"/novo/chamados/{cena['chamado']}"
    with app_module.app.app_context():
        from app import db
        assert db.session.get(Chamado, cena['chamado']).status == 'aberto'
    assert _retrato(app_module, cena['chamado']) == antes


def test_anexar_e_o_material(app_module, cena, auth_client):
    from facilities.chamados.models import ChamadoAnexo
    c = auth_client
    ch = cena['chamado']
    # A foto de depois; o envio sem arquivo; e o arquivo que não confere.
    for dados, recado in (
            ({'arquivo': _foto(), 'momento': 'depois'}, ('success', 'Arquivo anexado.')),
            ({'momento': 'antes'}, ('warning', 'Escolha ao menos um arquivo.')),
            ({'arquivo': (io.BytesIO(b'nada'), 'x.png'), 'momento': 'xpto'},
             ('warning', 'arquivo recusado (formato, tamanho ou conteúdo não confere): x.png.'))):
        r, j = _envio(c, f'/api/v1/chamados/{ch}/anexos', data=dados, content_type='multipart/form-data')
        assert r.status_code == 200 and _recados(j) == [recado], dados
        assert j['destino'] == f'/novo/chamados/{ch}'
    with app_module.app.app_context():
        assert [a.momento for a in ChamadoAnexo.query.filter_by(chamado_id=ch).order_by(ChamadoAnexo.id)] == \
            ['antes', 'depois']
    # O material usado: de volta ao chamado.
    form = {'material_id': str(cena['material']), 'quantidade': '1,5', 'chamado_id': str(ch), 'voltar': 'chamado'}
    r, j = _envio(c, f"/api/v1/materiais/locais/{cena['local']}/consumo", data=form)
    assert r.status_code == 200 and j['destino'] == f'/novo/chamados/{ch}'
    assert _recados(j) == [('success', 'Consumo registrado: 1,5 un de Fita veda-rosca.')]
    d = ler(c, f'/api/v1/chamados/{ch}')
    assert [(x['quantidade'], x['valor']) for x in d['consumos']] == [('2', 'R$ 7,00'), ('1,5', 'R$ 5,25')]
    for ruim, frase in (({**form, 'quantidade': 'abc'}, 'A quantidade: use só números (ex.: 1,5).'),
                        ({**form, 'material_id': '999999'}, 'Escolha um material do catálogo.')):
        r, j = _envio(c, f"/api/v1/materiais/locais/{cena['local']}/consumo", json=ruim)
        assert r.status_code == 400 and j['error'] == frase and j['destino'] == f'/novo/chamados/{ch}'
    assert len(ler(c, f'/api/v1/chamados/{ch}')['consumos']) == 2
    # Sem voltar ao chamado: o destino é o estoque do local (na tela nova
    # desde a Fase 4b: o mesmo endereço abaixo de /novo).
    r, j = _envio(c, f"/api/v1/materiais/locais/{cena['local']}/consumo", data={**form, 'voltar': ''})
    assert r.status_code == 200 and j['destino'] == f"/novo/materiais/locais/{cena['local']}"


def test_cadastrar_e_editar_o_plano_preventivo(app_module, cena, auth_client):
    from facilities.preventiva.models import PlanoPreventivo
    c = auth_client
    a = cena['local']
    vence = tempo.hoje() + timedelta(days=3)
    form = {'nome': 'Plano novo', 'ponto_id': str(cena['ponto']), 'modelo_id': str(cena['modelo']),
            'equipamento_id': '', 'intervalo_dias': '7', 'proxima_em': vence.isoformat(),
            'antecedencia_dias': '1', 'prioridade': 'alta', 'responsavel_id': str(cena['tec'])}
    r, j = _envio(c, f'/api/v1/preventiva/locais/{a}', data=form)
    assert r.status_code == 200 and j['destino'] == f'/novo/preventiva/locais/{a}'
    assert _recados(j) == [
        ('success', 'Plano preventivo cadastrado. A ordem de serviço abre sozinha na data.')]
    for ruim, frase in (({**form, 'nome': 'X', 'intervalo_dias': '0'}, 'Intervalo em dias: de 1 a 730.'),
                        ({**form, 'nome': ''}, 'Dê um nome ao plano (ex.: Limpeza do filtro do ar).'),
                        ({**form, 'nome': 'Y', 'ponto_id': '999999'},
                         'Escolha um ponto ativo desta operação (onde o técnico lê o QR).')):
        r, j = _envio(c, f'/api/v1/preventiva/locais/{a}', json=ruim)
        assert r.status_code == 400 and j['error'] == frase, ruim
        assert _recados(j) == [('danger', frase)] and j['destino'] == f'/novo/preventiva/locais/{a}'
    with app_module.app.app_context():
        assert sorted(p.nome for p in PlanoPreventivo.query) == [f'Plano {SEGREDO}', 'Plano novo']

    def retrato():
        with app_module.app.app_context():
            p = PlanoPreventivo.query.filter_by(nome='Plano novo').one()
            return p.id, (p.ponto_id, p.modelo_id, p.equipamento_id, p.intervalo_dias, p.proxima_em,
                          p.antecedencia_dias, p.prioridade, p.responsavel_id, p.is_active)
    pid, gravado = retrato()
    assert gravado == (cena['ponto'], cena['modelo'], None, 7, vence, 1, 'alta', cena['tec'], True)
    # Editar e desativar/reativar.
    r, j = _envio(c, f'/api/v1/preventiva/{pid}', data={**form, 'intervalo_dias': '10'})
    assert r.status_code == 200 and j['destino'] == f'/novo/preventiva/locais/{a}'
    assert _recados(j) == [('success', 'Plano atualizado. Vale para os próximos ciclos.')]
    assert retrato()[1] == (cena['ponto'], cena['modelo'], None, 10, vence, 1, 'alta', cena['tec'], True)
    for ativo, frase in (('0', 'Plano desativado: não abre mais ordens (o histórico fica).'),
                         ('1', 'Plano reativado.'),
                         ('0', 'Plano desativado: não abre mais ordens (o histórico fica).')):
        r, j = _envio(c, f'/api/v1/preventiva/{pid}', json={'ativo': ativo})
        assert r.status_code == 200 and _recados(j) == [('success', frase)]
        assert j['destino'] == f'/novo/preventiva/locais/{a}'
        assert retrato()[1][-1] is (ativo == '1')
    # Só o "ativo" mudou: o resto do plano fica como estava.
    assert retrato()[1] == (cena['ponto'], cena['modelo'], None, 10, vence, 1, 'alta', cena['tec'], False)
    r, j = _envio(c, '/api/v1/preventiva/999999', data={'ativo': '1'})
    assert r.status_code == 404


def test_editar_plano_com_ponto_checklist_e_equipamento_desativados(app_module, cena, auth_client):
    """O "Editar" do plano mantém o ponto, o checklist e o equipamento atuais
    dele mesmo desativados (a tela os marca com "(desativado)"); salvar sem
    mexer não muda o plano de lugar. O desativado não é oferecido ao "Novo
    plano", e outro plano (ou um novo) não pode escolhê-lo."""
    from app import Client, db
    from facilities.cadastros import servico as cad
    from facilities.cadastros.models import Equipamento, PontoInspecao
    from facilities.preventiva.models import PlanoPreventivo
    from facilities.rotas import servico as s
    from facilities.rotas.models import ChecklistModelo
    c = auth_client
    a, pid = cena['local'], cena['plano']
    with app_module.app.app_context():
        loc = db.session.get(Client, a)
        # Outras opções ativas, que vêm antes na ordem alfabética: era nelas
        # que o seletor caía.
        cad.salvar_equipamento(loc, None, {'nome': 'Ar-condicionado', 'ambiente_id': cena['ambiente']}, None)
        cad.salvar_ponto(loc, None, {'nome': 'Entrada', 'ambiente_id': cena['ambiente']}, None)
        m2 = s.criar_modelo(a, {'nome': 'A checklist ativo'}, None)
        s.publicar(m2, s.normalizar_itens([{'texto': 'Ok?', 'tipo': 'sim_nao'}]), {}, None)
        for modelo, oid in ((PontoInspecao, cena['ponto']), (ChecklistModelo, cena['modelo']),
                            (Equipamento, cena['equipamento'])):
            db.session.get(modelo, oid).is_active = False
        db.session.commit()
        p = db.session.get(PlanoPreventivo, pid)
        atual = (p.ponto_id, p.modelo_id, p.equipamento_id)
    assert atual == (cena['ponto'], cena['modelo'], cena['equipamento'])
    d = ler(c, f'/api/v1/preventiva/locais/{a}')
    # O plano continua apontando para os três, com o nome de cada um.
    [plano] = d['planos']
    assert (plano['ponto_id'], plano['modelo_id'], plano['equipamento_id']) == atual
    assert (plano['ponto'], plano['modelo'], plano['equipamento']) == (
        PONTO, f'Checklist {SEGREDO}', 'Secador de mãos')
    # As listas trazem o desativado que o plano usa, marcado como inativo (só
    # vai para o "Editar" dele), ao lado dos ativos que o "Novo plano" oferece.
    for lista, oid, ativos in (('pontos', cena['ponto'], ['Banheiro masculino 2º andar · Entrada']),
                               ('modelos', cena['modelo'], ['A checklist ativo']),
                               ('equipamentos', cena['equipamento'], ['Ar-condicionado'])):
        [x] = [x for x in d[lista] if x['id'] == oid]
        assert x['ativo'] is False, lista
        assert [y.get('nome') or y['rotulo'] for y in d[lista] if y['ativo']] == ativos, lista
        assert len(d[lista]) == 2, lista
    # Salvar sem mexer: aceito (como formulário e em JSON), e o plano fica
    # onde estava.
    form = {'nome': 'Plano editado', 'ponto_id': str(cena['ponto']), 'modelo_id': str(cena['modelo']),
            'equipamento_id': str(cena['equipamento']), 'intervalo_dias': '20',
            'proxima_em': tempo.hoje().isoformat(), 'antecedencia_dias': '0', 'prioridade': 'media',
            'responsavel_id': str(cena['tec'])}
    r, j = _envio(c, f'/api/v1/preventiva/{pid}', data=form)
    assert r.status_code == 200, j
    assert _recados(j) == [('success', 'Plano atualizado. Vale para os próximos ciclos.')]
    with app_module.app.app_context():
        p = db.session.get(PlanoPreventivo, pid)
        assert (p.ponto_id, p.modelo_id, p.equipamento_id) == atual and p.intervalo_dias == 20
    r, j = _envio(c, f'/api/v1/preventiva/{pid}', json={**form, 'intervalo_dias': '21'})
    assert r.status_code == 200 and [x['tipo'] for x in j['recados']] == ['success'], j
    with app_module.app.app_context():
        p = db.session.get(PlanoPreventivo, pid)
        assert (p.ponto_id, p.modelo_id, p.equipamento_id) == atual and p.intervalo_dias == 21
        assert p.nome == 'Plano editado'
    # O desativado não serve para um plano novo.
    for corpo in ({'data': {**form, 'nome': 'Outro'}}, {'json': {**form, 'nome': 'Outro'}}):
        r, j = _envio(c, f'/api/v1/preventiva/locais/{a}', **corpo)
        assert r.status_code == 400
        assert j['error'] == 'Escolha um ponto ativo desta operação (onde o técnico lê o QR).'
    with app_module.app.app_context():
        assert not PlanoPreventivo.query.filter_by(nome='Outro').count()


# ── Isolamento ────────────────────────────────────────────────────────────

def test_quem_e_de_outro_local_nao_ve_nem_altera_a(app_module, cena):
    from app import db
    from facilities.chamados.models import Chamado, ChamadoAnexo
    from facilities.preventiva.models import PlanoPreventivo
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'ch4a.plenob@trino.com', 'pleno', locais=[LOCAL_B])
        antes = _retrato(app_module, cena['chamado'])
    c = fabrica.entrar(app_module, 'ch4a.plenob@trino.com')
    a, ch = cena['local'], cena['chamado']
    for url in (f'/api/v1/chamados/{ch}', f'/api/v1/chamados/?client_id={a}',
                f'/api/v1/preventiva/locais/{a}', f'/api/v1/chamados/{cena["preventiva"]}'):
        r = c.get(url)
        assert r.status_code in (403, 404) and r.is_json and SEGREDO not in r.get_data(as_text=True), url
    for url in ('/api/v1/chamados/', '/api/v1/chamados/?visao=todos', '/api/v1/demandas/',
                f'/api/v1/demandas/?local={a}', f'/api/v1/chamados/novo?client_id={a}'):
        r = c.get(url)
        assert r.status_code == 200 and SEGREDO not in r.get_data(as_text=True), url
    for url, dados in ((f'/api/v1/chamados/{ch}/acao', {'acao': 'cancelar', 'texto': 'Invasão'}),
                       (f'/api/v1/chamados/{ch}/acao', {'acao': 'comentar', 'texto': 'Invasão'}),
                       (f'/api/v1/chamados/{ch}/anexos', {'arquivo': _foto(), 'momento': 'antes'}),
                       (f'/api/v1/materiais/locais/{a}/consumo', {'material_id': str(cena['material']),
                                                                  'quantidade': '1', 'chamado_id': str(ch)}),
                       (f'/api/v1/preventiva/locais/{a}', {'nome': 'Invasão'}),
                       (f"/api/v1/preventiva/{cena['plano']}", {'ativo': '0'})):
        r = c.post(url, data=dados, content_type='multipart/form-data')
        assert r.status_code in (403, 404) and r.is_json, url
    r, j = _envio(c, '/api/v1/chamados/', data={'client_id': str(a), 'titulo': 'Invasão'})
    assert r.status_code == 400 and 'Invasão' not in str(j.get('recados'))
    assert j['error'] == 'Esta operação não está entre as suas operações.'
    assert _retrato(app_module, ch) == antes
    with app_module.app.app_context():
        assert not Chamado.query.filter_by(titulo='Invasão').count()
        assert db.session.get(PlanoPreventivo, cena['plano']).is_active
        assert ChamadoAnexo.query.filter_by(chamado_id=ch).count() == 1


# ── Dentro das telas, os links levam às telas novas ───────────────────────

def test_dentro_das_telas_os_links_sao_os_novos(app_module, cena, auth_client):
    c = auth_client
    # O menu leva aos chamados e às demandas nas telas novas.
    menu = [i['url'] for g in ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert '/novo/chamados/' in menu and '/novo/demandas/' in menu
    assert not any(u.startswith(('/chamados', '/demandas', '/preventiva')) for u in menu)
    # A rotina leva à preventiva; o chamado, às fotos do servidor.
    d = ler(c, f"/api/v1/rotas/locais/{cena['local']}")
    assert d['links']['preventiva'] == f"/novo/preventiva/locais/{cena['local']}"
    d = ler(c, f"/api/v1/chamados/{cena['chamado']}")
    assert d['anexos'][0]['url'].startswith('/chamados/anexos/')
    # O início do aplicativo leva aos chamados.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'ch4a.tec@trino.com', 'tecnico', locais=[LOCAL_A])
    tec = fabrica.entrar(app_module, 'ch4a.tec@trino.com')
    d = ler(tec, '/api/v1/campo/inicio')
    assert d['links']['chamados'] == '/novo/chamados/'
    assert d['chamados'] and all(x['url'].startswith('/novo/chamados/') for x in d['chamados'])
