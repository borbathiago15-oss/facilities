"""A equipe, os materiais e as visitas de supervisão nas telas (Fase 4b; as
únicas desde a Fase 6b.2): a equipe do local e a grade do mês, o catálogo, o
estoque do local, o consumo do mês, o custo operacional, os pedidos de insumo
e as visitas do local.

* sem login, 401 em JSON; as páginas pedem login;
* os dados que a tela escreve (as funções ``contexto_*``), com as datas, as
  quantidades e os valores já escritos como a tela mostra;
* a porta, perfil a perfil: o mesmo código na página (``/novo``) e na API; o
  endereço antigo só leva à tela (302), sem porta;
* os envios (as funções ``acao_*``): o estado no banco, o recado e a recusa
  da regra (400 com a frase), com o endereço de volta já na tela;
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota com id).
"""
import calendar
import re
from datetime import date, time, timedelta
from decimal import Decimal

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS

LOCAL_A, LOCAL_B = CONTRATOS_SEMEADOS[0], CONTRATOS_SEMEADOS[1]
SEGREDO = 'EQUIPE-SECRETA-A'
MODULOS = ('facilities.telas.equipes', 'facilities.telas.materiais')
DIA_HORA = r'\d\d/\d\d/\d{4} \d\d:\d\d$'


def _envio(c, url, dados=None, status=200, json=False):
    """O envio da tela pela API (formulário ou JSON): confere o status e
    devolve o corpo. Na recusa da regra (400), ``error`` é a frase do recado."""
    r = c.post(url, **({'json': dados or {}} if json else {'data': dados or {}}))
    assert r.status_code == status and r.is_json, (url, r.status_code,
                                                   r.get_data(as_text=True)[:300])
    corpo = r.get_json()
    if status == 400:
        assert corpo['error'] == corpo['recados'][0]['texto'], (url, corpo)
        assert corpo['recados'][0]['tipo'] == 'danger', (url, corpo)
    return corpo


def _feito(c, url, dados, recado, destino, json=False):
    """O envio que a regra aceita: 200, o recado e o endereço de volta."""
    corpo = _envio(c, url, dados, json=json)
    assert corpo['recados'] == [{'tipo': 'success', 'texto': recado}], (url, corpo)
    assert corpo['destino'] == destino, (url, corpo)
    return corpo


def _recusado(c, url, dados, frase, destino, json=False):
    """O envio que a regra recusa: 400, a frase e o endereço de volta."""
    corpo = _envio(c, url, dados, 400, json=json)
    assert corpo['recados'] == [{'tipo': 'danger', 'texto': frase}], (url, corpo)
    assert corpo['destino'] == destino, (url, corpo)
    return corpo


@pytest.fixture()
def cena(app_module, auth_client):
    """Em A: dois funcionários ativos (um com login) e um desligado, dois
    postos (um com rota, um desativado), uma escala com falta coberta hoje e
    atraso ontem; um checklist publicado e duas visitas programadas (uma
    desativada) com a de hoje aberta; três materiais (com preço, sem preço,
    desativado), entrada, consumo e um pedido de insumo. Em B: um local."""
    from app import Client, User, db
    from facilities.equipes import servico as eq
    from facilities.materiais import servico as mat
    from facilities.rotas import servico as s
    from facilities.visitas import servico as vis
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        a = ids['local']
        b = fabrica.local(LOCAL_B).id
        loc = db.session.get(Client, a)
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        enc = fabrica.pessoa(app_module, 'eq4b.enc@trino.com', 'encarregado', locais=[LOCAL_A],
                             nome='Encarregada Quatro')
        sup = fabrica.pessoa(app_module, 'eq4b.sup@trino.com', 'supervisor', locais=[LOCAL_A],
                             nome='Supervisora Quatro')
        m = s.criar_modelo(a, {'nome': f'Checklist {SEGREDO}'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Uniforme?', 'tipo': 'sim_nao'}]), {}, None)
        rota = s.salvar_rota(loc, None, {'nome': f'Rota {SEGREDO}', 'turno': 'T1',
                                         'hora_inicio': '00:00', 'hora_fim': '23:59',
                                         'tolerancia_min': '60', 'dias_semana': '1234567'})
        ana = eq.salvar_funcionario(loc, None, {'nome': f'Ana {SEGREDO}', 'funcao': 'ASG',
                                                'matricula': '123', 'user_id': str(enc)}, admin)
        mariana = eq.salvar_funcionario(loc, None, {'nome': 'Mariana', 'funcao': 'ASG'}, admin)
        velho = eq.salvar_funcionario(loc, None, {'nome': 'Zé Desligado'}, admin)
        velho.is_active = False
        posto = eq.salvar_posto(loc, None, {'nome': 'Limpeza 2º andar — manhã',
                                            'hora_inicio': '07:00', 'hora_fim': '15:00',
                                            'rota_id': str(rota.id)})
        p2 = eq.salvar_posto(loc, None, {'nome': 'Portaria noite', 'hora_inicio': '22:00',
                                         'hora_fim': '06:00'})
        p2.is_active = False
        esc = eq.salvar_escala(loc, {'funcionario_id': ana.id, 'posto_id': posto.id,
                                     'dias_semana': '1234567',
                                     'data_inicio': (tempo.hoje() - timedelta(days=20)).isoformat(),
                                     'data_fim': (tempo.hoje() + timedelta(days=60)).isoformat()},
                               admin)
        db.session.flush()
        falta = eq.registrar_presenca(admin, esc, tempo.hoje(), 'faltou', 'atestado')
        eq.registrar_cobertura(admin, falta, {'funcionario_id': str(mariana.id),
                                              'motivo': 'Folga trocada'})
        eq.registrar_presenca(admin, esc, tempo.hoje() - timedelta(days=1), 'atrasou', '')
        prog = vis.salvar_programada(loc, None, {
            'nome': f'Visita {SEGREDO}', 'modelo_id': str(m.id), 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat(), 'supervisor_id': str(sup)}, admin)
        parada = vis.salvar_programada(loc, None, {
            'nome': 'Visita parada', 'modelo_id': str(m.id), 'intervalo_dias': '30',
            'proxima_em': (tempo.hoje() + timedelta(days=5)).isoformat()}, admin)
        parada.is_active = False
        db.session.flush()
        vis.gerar_visitas(tempo.hoje())
        detergente = mat.salvar_material(None, {'nome': 'Detergente neutro', 'unidade': 'L',
                                                'preco_unitario': '1.234,5'})
        pano = mat.salvar_material(None, {'nome': 'Pano de chão', 'unidade': 'un'})
        sumido = mat.salvar_material(None, {'nome': 'Cera antiga', 'unidade': 'L'})
        sumido.is_active = False
        mat.movimentar(admin, loc, {'material_id': str(detergente.id), 'quantidade': '10'},
                       'entrada')
        mat.movimentar(admin, loc, {'material_id': str(pano.id), 'quantidade': '3'}, 'entrada')
        mat.consumir(admin, loc, {'material_id': str(detergente.id), 'quantidade': '1,5',
                                  'motivo': f'Consumo {SEGREDO}'})
        mat.consumir(admin, loc, {'material_id': str(pano.id), 'quantidade': '1'})
        pedido = mat.pedir(db.session.get(User, enc), loc, {
            'material_id': str(pano.id), 'quantidade': '5', 'texto': f'Pedido {SEGREDO}'})
        db.session.commit()
        from facilities.visitas.models import Visita
        ids.update(local_b=b, enc=enc, sup=sup, modelo=m.id, rota=rota.id, ana=ana.id,
                   mariana=mariana.id, velho=velho.id, posto=posto.id, posto_parado=p2.id,
                   escala=esc.id, programada=prog.id, parada=parada.id,
                   visita=Visita.query.filter_by(programada_id=prog.id).one().id,
                   detergente=detergente.id, pano=pano.id, sumido=sumido.id, pedido=pedido.id)
    return ids


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo not in MODULOS:
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    # Com o "Abrir agora" da visita (teste 360, 26/12/2026) e, do estoque, o
    # mínimo por material e o pedido de reposição (28/12/2026).
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) == 15
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'GET']) == 8
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 8
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


TELAS = (
    # (endereço antigo, api) — a tela é o endereço antigo abaixo de /novo
    ('/equipes/locais/{local}', '/api/v1/equipes/locais/{local}'),
    ('/equipes/locais/{local}/mes?m=2026-02', '/api/v1/equipes/locais/{local}/mes?m=2026-02'),
    ('/equipes/locais/{local_b}', '/api/v1/equipes/locais/{local_b}'),
    ('/equipes/locais/999999/mes', '/api/v1/equipes/locais/999999/mes'),
    ('/visitas/locais/{local}', '/api/v1/visitas/locais/{local}'),
    ('/visitas/locais/{local_b}', '/api/v1/visitas/locais/{local_b}'),
    ('/materiais/', '/api/v1/materiais/'),
    ('/materiais/custo?de=2026-01-01&ate=2026-12-31', '/api/v1/materiais/custo?de=2026-01-01&ate=2026-12-31'),
    ('/materiais/pedidos', '/api/v1/materiais/pedidos'),
    ('/materiais/locais/{local}', '/api/v1/materiais/locais/{local}'),
    ('/materiais/locais/{local}/mes?m=2026-02', '/api/v1/materiais/locais/{local}/mes?m=2026-02'),
    ('/materiais/locais/{local_b}', '/api/v1/materiais/locais/{local_b}'),
    ('/materiais/locais/999999', '/api/v1/materiais/locais/999999'),
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'pleno-de-b']


def _porta(tela, base, de_a):
    """O código que a porta de cada tela dá ao perfil (o que a tela antiga
    respondia): estas telas são da supervisão, da gestão e da diretoria; o
    local que não existe é 404 para quem passa dessa primeira checagem; o
    local fora da carteira, 403 (o administrador e a diretoria veem todos)."""
    if base not in ('master', 'gerente', 'pleno', 'supervisor', 'visualizador'):
        return 403
    if '999999' in tela:
        return 404
    ve_todos = base in ('master', 'visualizador')
    if '{local}' in tela:
        return 200 if de_a or ve_todos else 403
    if '{local_b}' in tela:
        return 200 if ve_todos or not de_a else 403
    return 200


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_e_a_mesma_na_pagina_e_na_api(app_module, cena, papel):
    """O mesmo código de resposta na página (``/novo``) e na API, perfil a
    perfil. O endereço antigo não tem porta nem tela: só leva à página, com a
    busca como veio."""
    base = papel.split('-')[0]
    de_a = not papel.endswith('de-b')
    locais = [LOCAL_A] if de_a else [LOCAL_B]
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta4b.{papel}@trino.com', base, locais=locais)
    c = fabrica.entrar(app_module, f'porta4b.{papel}@trino.com')
    codigos = {}
    for tela, api in TELAS:
        esperado = _porta(tela, base, de_a)
        antiga, api = tela.format(**cena), api.format(**cena)
        r_antiga, r_api, r_nova = c.get(antiga), c.get(api), c.get('/novo' + antiga)
        assert r_antiga.status_code == 302, (papel, antiga, r_antiga.status_code)
        assert r_antiga.headers['Location'] == '/novo' + antiga, (papel, antiga)
        assert r_antiga.headers['Cache-Control'] == 'no-store', (papel, antiga)
        assert r_api.status_code == esperado, (papel, api, r_api.status_code)
        assert r_nova.status_code == esperado, (papel, antiga, r_nova.status_code)
        if r_api.status_code != 200:
            assert r_api.is_json and SEGREDO not in r_api.get_data(as_text=True), (papel, api)
        codigos[antiga] = r_api.status_code
    # Contraprova: quem a porta deixa entrar e quem ela recusa.
    gestao = base in ('master', 'gerente', 'pleno')
    ve_custo = gestao or base in ('supervisor', 'visualizador')
    a = cena['local']
    assert (codigos[f'/equipes/locais/{a}'] == 200) == (ve_custo and de_a), papel
    assert (codigos[f'/visitas/locais/{a}'] == 200) == (ve_custo and de_a), papel
    assert (codigos['/materiais/'] == 200) == ve_custo, papel
    assert (codigos['/materiais/pedidos'] == 200) == ve_custo, papel
    assert (codigos[f'/materiais/locais/{a}'] == 200) == (ve_custo and de_a), papel
    assert codigos['/equipes/locais/999999/mes'] == (404 if ve_custo else 403)
    assert codigos['/materiais/locais/999999'] == (404 if ve_custo else 403)


def test_o_cliente_do_portal_nao_entra(app_module, cena):
    """A conta de cliente fica no portal: a página, a API e até o endereço
    antigo (que para os outros só redireciona) recusam."""
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    try:
        with app_module.app.app_context():
            fabrica.cliente(app_module, 'cliente.eq4b@gl.com', cena['cliente'])
        c = fabrica.entrar_com_codigo(app_module, 'cliente.eq4b@gl.com')
        for antiga, api in TELAS:
            antiga, api = antiga.format(**cena), api.format(**cena)
            r_antiga, r_api, r_nova = c.get(antiga), c.get(api), c.get('/novo' + antiga)
            assert r_antiga.status_code == r_api.status_code == r_nova.status_code == 403, antiga
            assert SEGREDO not in r_api.get_data(as_text=True)
    finally:
        app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False


def test_quem_so_le_nao_recebe_as_acoes_e_o_servidor_recusa(app_module, cena):
    from app import db
    from facilities.equipes.models import Funcionario
    from facilities.materiais.models import Material, PedidoInsumo
    from facilities.visitas.models import VisitaProgramada
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'eq4b.diretoria@trino.com', 'visualizador', all_clients=True)
    c = fabrica.entrar(app_module, 'eq4b.diretoria@trino.com')
    a = cena['local']
    # A tela só oferece "Cadastrar funcionário", "Programar visita", "Cadastrar
    # material" e "Lançar entrada" a quem pode montar; o "Marcar como visto",
    # a quem pode marcar.
    for api in (f'/api/v1/equipes/locais/{a}', f'/api/v1/visitas/locais/{a}',
                '/api/v1/materiais/', f'/api/v1/materiais/locais/{a}'):
        assert fabrica.ler(c, api)['pode_montar'] is False, api
    assert fabrica.ler(c, f'/api/v1/materiais/locais/{a}')['gestor_do_contrato'] is False
    pedidos = fabrica.ler(c, '/api/v1/materiais/pedidos')['pedidos']
    assert [p['id'] for p in pedidos] == [cena['pedido']]
    assert not any(p['pode_marcar'] for p in pedidos)
    for url, dados in ((f'/api/v1/equipes/locais/{a}/funcionarios', {'nome': 'Invasão'}),
                       (f"/api/v1/equipes/funcionarios/{cena['ana']}", {'ativo': '0'}),
                       (f'/api/v1/equipes/locais/{a}/postos', {'nome': 'Invasão'}),
                       (f"/api/v1/equipes/postos/{cena['posto']}", {'ativo': '0'}),
                       (f'/api/v1/equipes/locais/{a}/escalas', {'funcionario_id': str(cena['mariana'])}),
                       (f"/api/v1/equipes/escalas/{cena['escala']}/encerrar", {'data_fim': '2026-01-01'}),
                       (f'/api/v1/visitas/locais/{a}', {'nome': 'Invasão'}),
                       (f"/api/v1/visitas/programadas/{cena['programada']}", {'ativo': '0'}),
                       ('/api/v1/materiais/', {'nome': 'Invasão', 'unidade': 'un'}),
                       (f"/api/v1/materiais/{cena['detergente']}", {'ativo': '0'})):
        r = c.post(url, data=dados)
        assert r.status_code == 403 and r.is_json, url
        # O envio do formulário antigo saiu com a tela: não há o que aceite.
        assert c.post(url.replace('/api/v1', ''), data=dados).status_code in (404, 405), url
    # O movimento e o "visto" recusam pela regra: a frase e o endereço de volta.
    _recusado(c, f'/api/v1/materiais/locais/{a}/movimento',
              {'tipo': 'saida', 'material_id': str(cena['detergente']), 'quantidade': '1',
               'motivo': 'x'},
              'Entrada, saída e ajuste de estoque são da gestão.', f'/novo/materiais/locais/{a}')
    _recusado(c, f"/api/v1/materiais/pedidos/{cena['pedido']}/visto", {},
              'Quem marca o pedido como visto é a gestão da operação.', '/novo/materiais/pedidos')
    for antigo in (f'/materiais/locais/{a}/movimento', f"/materiais/pedidos/{cena['pedido']}/visto"):
        assert c.post(antigo, data={}).status_code in (404, 405), antigo
    with app_module.app.app_context():
        from facilities.materiais.models import MovimentoEstoque
        assert MovimentoEstoque.query.filter_by(tipo='saida').count() == 0
        assert db.session.get(Funcionario, cena['ana']).is_active
        assert db.session.get(VisitaProgramada, cena['programada']).is_active
        assert db.session.get(Material, cena['detergente']).is_active
        assert db.session.get(PedidoInsumo, cena['pedido']).status == 'aberto'
        assert not Funcionario.query.filter_by(nome='Invasão').count()


# ── Os dados que a tela escreve ───────────────────────────────────────────

def test_a_equipe_traz_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    d = fabrica.ler(c, f'/api/v1/equipes/locais/{a}')
    assert d['local'] == {'id': a, 'nome': LOCAL_A}
    # Os ativos primeiro, por nome; o desligado no fim. Só a Ana usa o
    # aplicativo (tem login); a matrícula e a função vão como foram escritas.
    assert d['funcionarios'] == [
        {'id': cena['ana'], 'nome': f'Ana {SEGREDO}', 'funcao': 'ASG', 'matricula': '123',
         'user_id': cena['enc'], 'usa_app': True, 'ativo': True},
        {'id': cena['mariana'], 'nome': 'Mariana', 'funcao': 'ASG', 'matricula': '',
         'user_id': None, 'usa_app': False, 'ativo': True},
        {'id': cena['velho'], 'nome': 'Zé Desligado', 'funcao': '', 'matricula': '',
         'user_id': None, 'usa_app': False, 'ativo': False}]
    # Os postos: o horário escrito (07:00) e a rota do posto pelo nome.
    assert d['postos'] == [
        {'id': cena['posto'], 'nome': 'Limpeza 2º andar — manhã', 'hora_inicio': '07:00',
         'hora_fim': '15:00', 'rota_id': cena['rota'], 'rota': f'Rota {SEGREDO}', 'ativo': True},
        {'id': cena['posto_parado'], 'nome': 'Portaria noite', 'hora_inicio': '22:00',
         'hora_fim': '06:00', 'rota_id': None, 'rota': None, 'ativo': False}]
    # A escala em vigor: os dias como a tela escreve ("Seg Ter …", sem espaço
    # sobrando: o separador é da tela) e as datas em dia/mês/ano.
    assert d['escalas'] == [
        {'id': cena['escala'], 'funcionario': f'Ana {SEGREDO}',
         'posto': 'Limpeza 2º andar — manhã', 'dias': 'Seg Ter Qua Qui Sex Sáb Dom',
         'data_inicio': (hoje - timedelta(days=20)).strftime('%d/%m/%Y'),
         'data_fim': (hoje + timedelta(days=60)).strftime('%d/%m/%Y'), 'futura': False}]
    # O "Login no aplicativo": quem é do campo e atende o local (a gestão não
    # entra); a "Rota do posto": as rotas ativas do local.
    with app_module.app.app_context():
        from app import User
        from facilities.equipes import servico as eq
        assert [u['id'] for u in d['logins']] == [u.id for u in eq.logins_possiveis(a)]
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one().id
    logins = {u['id']: u for u in d['logins']}
    assert logins[cena['enc']] == {'id': cena['enc'], 'nome': 'Encarregada Quatro',
                                   'email': 'eq4b.enc@trino.com'}
    assert logins[cena['sup']] == {'id': cena['sup'], 'nome': 'Supervisora Quatro',
                                   'email': 'eq4b.sup@trino.com'}
    assert admin not in logins
    assert d['rotas'] == [{'id': cena['rota'], 'nome': f'Rota {SEGREDO}'}]
    # O "Último dia" e o "Começa em" já vêm com hoje; quem monta é a gestão.
    assert d['hoje'] == hoje.isoformat() and d['pode_montar'] is True
    assert d['dias'] == [['1', 'Seg'], ['2', 'Ter'], ['3', 'Qua'], ['4', 'Qui'], ['5', 'Sex'],
                         ['6', 'Sáb'], ['7', 'Dom']]
    assert d['links'] == {'local': f'/novo/rotas/locais/{a}', 'mes': f'/novo/equipes/locais/{a}/mes',
                          'visitas': f'/novo/visitas/locais/{a}'}


COBERTA = {'tipo': 'coberta', 'letra': 'C', 'titulo': 'Faltou; cobriu Mariana (Folga trocada)'}
ATRASOU = {'tipo': 'atrasou', 'letra': 'A', 'titulo': 'Atrasou'}
PENDENTE = {'tipo': 'pendente', 'letra': '·', 'titulo': 'Escalado, sem presença lançada'}
PREVISTO = {'tipo': 'previsto', 'letra': '○', 'titulo': 'Escalado (dia ainda não chegou)'}


def _grade_da_cena(primeiro):
    """A grade do mês que começa em ``primeiro``, como a cena deixou: a Ana
    escalada todos os dias, de 20 dias atrás a 60 dias à frente; hoje, a falta
    coberta pela Mariana; ontem, o atraso; os outros dias passados, sem
    presença lançada. → (dias, linhas, totais)."""
    hoje = tempo.hoje()
    ontem = hoje - timedelta(days=1)
    comeca, termina = hoje - timedelta(days=20), hoje + timedelta(days=60)
    dias = [primeiro.replace(day=n)
            for n in range(1, calendar.monthrange(primeiro.year, primeiro.month)[1] + 1)]

    def celula(dia):
        if not comeca <= dia <= termina:
            return None
        if dia == hoje:
            return COBERTA
        if dia == ontem:
            return ATRASOU
        return PENDENTE if dia < hoje else PREVISTO
    linhas = []
    if comeca <= dias[-1] and termina >= dias[0]:
        linhas = [{'funcionario': f'Ana {SEGREDO}', 'posto': 'Limpeza 2º andar — manhã',
                   'celulas': [celula(dia) for dia in dias]}]
    totais = {'previstos': len([1 for dia in dias if comeca <= dia <= hoje]),
              'lancados': len([1 for dia in dias if dia in (hoje, ontem)]),
              'faltas': int(hoje in dias), 'cobertas': int(hoje in dias)}
    return [dia.day for dia in dias], linhas, totais


def test_a_grade_do_mes_traz_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    este = hoje.replace(day=1)
    passado = (este - timedelta(days=1)).replace(day=1)
    # O que não é mês (2026-13, xpto) é recusado com o motivo (não vira o mês
    # de hoje em silêncio).
    for ruim in ('2026-13', 'xpto'):
        erro = fabrica.ler(c, f'/api/v1/equipes/locais/{a}/mes?m={ruim}', 400)['error']
        assert ruim in erro and 'não é um mês válido' in erro, ruim
    # O mês pedido; sem mês, o de hoje.
    for busca, primeiro in (('', este), (f'?m={hoje.strftime("%Y-%m")}', este),
                            (f'?m={passado.strftime("%Y-%m")}', passado),
                            ('?m=2020-01', date(2020, 1, 1))):
        d = fabrica.ler(c, f'/api/v1/equipes/locais/{a}/mes{busca}')
        dias, linhas, totais = _grade_da_cena(primeiro)
        assert d['mes'] == primeiro.strftime('%m/%Y') and d['m'] == primeiro.strftime('%Y-%m'), busca
        assert d['dias'] == dias, busca
        # Uma célula por dia: a letra, a classe (o tipo) e o texto de ajuda.
        assert d['linhas'] == linhas, busca
        assert d['totais'] == totais, busca
        assert d['anterior'] == (primeiro - timedelta(days=1)).strftime('%Y-%m'), busca
        assert d['seguinte'] == (primeiro + timedelta(days=32)).strftime('%Y-%m'), busca
        assert d['links'] == {'equipe': f'/novo/equipes/locais/{a}'}, busca
        assert d['local'] == {'id': a, 'nome': LOCAL_A}, busca
    # No mês de hoje: a falta coberta conta nas faltas e nas cobertas.
    d = fabrica.ler(c, f'/api/v1/equipes/locais/{a}/mes')
    assert d['linhas'][0]['celulas'][hoje.day - 1] == COBERTA
    assert d['totais']['faltas'] == d['totais']['cobertas'] == 1
    # Janeiro de 2020: ninguém escalado ("Nenhuma escala neste mês").
    d = fabrica.ler(c, f'/api/v1/equipes/locais/{a}/mes?m=2020-01')
    assert d['linhas'] == [] and d['dias'] == list(range(1, 32))
    assert d['totais'] == {'previstos': 0, 'lancados': 0, 'faltas': 0, 'cobertas': 0}
    assert (d['anterior'], d['seguinte']) == ('2019-12', '2020-02')


def test_as_visitas_trazem_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    d = fabrica.ler(c, f'/api/v1/visitas/locais/{a}')
    assert d['local'] == {'id': a, 'nome': LOCAL_A}
    # A programação: a ativa primeiro. A de hoje já abriu a visita, e a
    # próxima ficou para daqui a 7 dias; a parada não anda.
    modelo = f'Checklist {SEGREDO}'
    assert d['programadas'] == [
        {'id': cena['programada'], 'nome': f'Visita {SEGREDO}', 'ativo': True,
         'modelo_id': cena['modelo'], 'modelo': modelo, 'intervalo_dias': 7,
         'proxima_em': (hoje + timedelta(days=7)).strftime('%d/%m/%Y'),
         'proxima_em_iso': (hoje + timedelta(days=7)).isoformat(),
         'supervisor_id': cena['sup'], 'supervisor': 'Supervisora Quatro',
         # Quando a visita da próxima data abre (teste 360): no dia, ainda não
         # aberta, e o administrador pode abrir já. A parada não abre.
         'abre': 'depois', 'visita_aberta': None, 'pode_abrir_agora': True,
         'quem_faz': {'texto': 'Supervisora Quatro', 'sem_supervisor': False, 'alerta': None,
                      'acao': None, 'nomes': ['Supervisora Quatro']}},
        {'id': cena['parada'], 'nome': 'Visita parada', 'ativo': False,
         'modelo_id': cena['modelo'], 'modelo': modelo, 'intervalo_dias': 30,
         'proxima_em': (hoje + timedelta(days=5)).strftime('%d/%m/%Y'),
         'proxima_em_iso': (hoje + timedelta(days=5)).isoformat(),
         'supervisor_id': None, 'supervisor': None,
         'abre': 'depois', 'visita_aberta': None, 'pode_abrir_agora': False,
         # Ninguém escolhido: a operação tem uma supervisora, é ela quem faz.
         'quem_faz': {'texto': 'Supervisora Quatro', 'sem_supervisor': False, 'alerta': None,
                      'acao': None, 'nomes': ['Supervisora Quatro']}}]
    assert d['sem_supervisor'] is None
    assert d['pode_abrir'] is True
    assert set(d['rotina']) >= {'a_cada_min', 'parada', 'ultima'} and d['rotina']['a_cada_min'] == 5
    # A visita em si leva ao aplicativo do supervisor (Fase 1d).
    assert d['recentes'] == [
        {'id': cena['visita'], 'nome': f'Visita {SEGREDO}',
         'vencimento': hoje.strftime('%d/%m/%Y'), 'quem_fez': None, 'status': 'prevista',
         'situacao_rotulo': 'A fazer', 'n_nao_conformes': 0,
         'url': f"/novo/app/visitas/{cena['visita']}"}]
    # O "Checklist": os publicados do local. O "Supervisor": quem pode fazer
    # a visita no local (supervisão e gestão; a encarregada, não), com o perfil.
    assert d['modelos'] == [{'id': cena['modelo'], 'nome': modelo}]
    with app_module.app.app_context():
        from facilities.visitas import servico as vis
        assert [s['id'] for s in d['supervisores']] == [u.id for u in vis.supervisores_do_local(a)]
    supervisores = {s['id']: s for s in d['supervisores']}
    assert supervisores[cena['sup']] == {'id': cena['sup'], 'nome': 'Supervisora Quatro',
                                         'perfil': 'Supervisor'}
    assert cena['enc'] not in supervisores
    assert {'nome': 'Administrador', 'perfil': 'Administrador'} in [
        {'nome': s['nome'], 'perfil': s['perfil']} for s in d['supervisores']]
    assert d['hoje'] == hoje.isoformat() and d['pode_montar'] is True
    assert d['links'] == {'checklists': f'/novo/rotas/locais/{a}'}


def test_o_catalogo_traz_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    d = fabrica.ler(c, '/api/v1/materiais/')
    # Os ativos por nome e o desativado no fim; o preço escrito (R$ 1.234,50),
    # o mesmo valor sem o "R$ " para o campo de editar, e "sem preço" = None.
    assert d['materiais'] == [
        {'id': cena['detergente'], 'nome': 'Detergente neutro', 'unidade': 'L',
         'preco': 'R$ 1.234,50', 'preco_campo': '1.234,50', 'ativo': True},
        {'id': cena['pano'], 'nome': 'Pano de chão', 'unidade': 'un',
         'preco': None, 'preco_campo': '', 'ativo': True},
        {'id': cena['sumido'], 'nome': 'Cera antiga', 'unidade': 'L',
         'preco': None, 'preco_campo': '', 'ativo': False}]
    # O estoque por local: os locais ativos que a pessoa vê, por nome.
    with app_module.app.app_context():
        from app import Client
        ativos = (Client.query.filter(Client.is_active.is_(True), Client.is_deleted.is_(False))
                  .order_by(Client.name).all())
        assert d['locais'] == [{'id': x.id, 'nome': x.name, 'url': f'/novo/materiais/locais/{x.id}'}
                               for x in ativos]
    nomes = [x['nome'] for x in d['locais']]
    assert [n for n in nomes if n in CONTRATOS_SEMEADOS] == sorted(CONTRATOS_SEMEADOS)
    assert d['links'] == {'catalogo': '/novo/materiais/', 'custo': '/novo/materiais/custo',
                          'pedidos': '/novo/materiais/pedidos'} and d['pode_montar'] is True


def test_o_estoque_do_local_traz_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    dia = tempo.hoje().strftime('%d/%m')
    d = fabrica.ler(c, f'/api/v1/materiais/locais/{a}')
    assert d['local'] == {'id': a, 'nome': LOCAL_A}
    # O saldo: 10 − 1,5 de detergente e 3 − 1 de pano, com a vírgula.
    sem_alerta = {'minimo': None, 'alerta': None, 'sugerida': '', 'pedido_aberto': None}
    assert d['com_saldo'] == [
        {'id': cena['detergente'], 'nome': 'Detergente neutro', 'unidade': 'L', 'saldo': '8,5',
         'negativo': False, **sem_alerta},
        {'id': cena['pano'], 'nome': 'Pano de chão', 'unidade': 'un', 'saldo': '2',
         'negativo': False, **sem_alerta}]

    # Os últimos lançamentos: o dia, o tipo, a quantidade com o sinal e a
    # unidade, o valor (o material sem preço fica com o traço), quem e o motivo.
    def linha(tipo, material, quantidade, valor, motivo=''):
        return {'dia': dia, 'tipo_rotulo': tipo, 'material': material, 'quantidade': quantidade,
                'valor': valor, 'pessoa': 'Administrador', 'motivo': motivo, 'autorizou': None}
    esperados = [linha('Entrada', 'Detergente neutro', '10 L', 'R$ 12.345,00'),
                 linha('Entrada', 'Pano de chão', '3 un', '—'),
                 linha('Consumo', 'Detergente neutro', '-1,5 L', 'R$ 1.851,75',
                       f'Consumo {SEGREDO}'),
                 linha('Consumo', 'Pano de chão', '-1 un', '—')]
    assert len(d['movimentos']) == 4
    assert all(mv in d['movimentos'] for mv in esperados)
    # Os formulários: o tipo (o consumo tem o formulário dele), os materiais
    # ativos, as rotas do local e quem autoriza o saldo negativo.
    assert d['tipos'] == [['entrada', 'Entrada'], ['saida', 'Saída (perda, devolução)'],
                          ['ajuste', 'Ajuste de inventário']]
    assert d['materiais'] == [{'id': cena['detergente'], 'nome': 'Detergente neutro', 'unidade': 'L'},
                              {'id': cena['pano'], 'nome': 'Pano de chão', 'unidade': 'un'}]
    assert d['rotas'] == [{'id': cena['rota'], 'nome': f'Rota {SEGREDO}'}]
    assert d['gestor_do_contrato'] is True and d['pode_montar'] is True
    assert d['links'] == {'catalogo': '/novo/materiais/', 'custo': '/novo/materiais/custo',
                          'pedidos': '/novo/materiais/pedidos',
                          'mes': f'/novo/materiais/locais/{a}/mes'}


def test_o_saldo_negativo_e_o_autorizado(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    _feito(c, f'/api/v1/materiais/locais/{a}/consumo',
           {'material_id': str(cena['pano']), 'quantidade': '5', 'autorizar_negativo': '1',
            'motivo': 'Acabou no meio do serviço'},
           'Consumo registrado: 5 un de Pano de chão.', f'/novo/materiais/locais/{a}')
    d = fabrica.ler(c, f'/api/v1/materiais/locais/{a}')
    # O saldo em vermelho (negativo) e, no lançamento, quem autorizou.
    [pano] = [s for s in d['com_saldo'] if s['id'] == cena['pano']]
    assert pano['negativo'] is True and pano['saldo'] == '-3' and pano['unidade'] == 'un'
    [det] = [s for s in d['com_saldo'] if s['id'] == cena['detergente']]
    assert det['negativo'] is False
    ultimo = d['movimentos'][0]
    assert ultimo['autorizou'] == 'Administrador' and ultimo['quantidade'] == '-5 un'
    assert ultimo['motivo'] == 'Acabou no meio do serviço'
    assert [mv['autorizou'] for mv in d['movimentos'][1:]] == [None] * 4


def test_o_consumo_do_mes_e_o_custo_trazem_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    este = hoje.replace(day=1)
    parcial = 'R$ 1.851,75 — 1 item sem preço cadastrado'
    do_mes = {'mes': este.strftime('%m/%Y'), 'total': parcial, 'sem_preco': ['Pano de chão'],
              'linhas': [{'material': 'Detergente neutro', 'quantidade': '1,5 L', 'vezes': 1,
                          'valor': 'R$ 1.851,75'},
                         {'material': 'Pano de chão', 'quantidade': '1 un', 'vezes': 1,
                          'valor': 'sem preço'}],
              'anterior': (este - timedelta(days=1)).strftime('%Y-%m'),
              'seguinte': (este + timedelta(days=32)).strftime('%Y-%m')}
    vazio = {'mes': '01/2020', 'total': 'Sem dados', 'sem_preco': [], 'linhas': [],
             'anterior': '2019-12', 'seguinte': '2020-02'}
    # O que não é mês (abc) é recusado com o motivo. O material sem preço
    # entra na lista, fora do custo ("sem preço"), e o total diz que é parcial.
    erro = fabrica.ler(c, f'/api/v1/materiais/locais/{a}/mes?m=abc', 400)['error']
    assert 'abc' in erro and 'não é um mês válido' in erro
    for busca, esperado in (('', do_mes), ('?m=2020-01', vazio)):
        d = fabrica.ler(c, f'/api/v1/materiais/locais/{a}/mes{busca}')
        estado = d.pop('estado')['estado']
        assert estado == ('fechado' if esperado is vazio else 'aberto'), busca
        assert d == {**esperado, 'local': {'id': a, 'nome': LOCAL_A},
                     'links': {'local': f'/novo/materiais/locais/{a}'}}, busca
    # O custo: o período e as três somas, cada uma dizendo quando é parcial.
    com_custo = {'total': parcial, 'sem_preco': 1, 'de_teste': 0,
                 'clientes': [['Grupo GL', parcial]], 'estados': [['BA', parcial]],
                 'locais': [{'url': f'/novo/materiais/locais/{a}', 'nome': LOCAL_A,
                             'cliente': 'Grupo GL', 'estado': 'BA', 'consumos': 2,
                             'sem_preco': 1, 'valor': parcial}]}
    sem_custo = {'total': 'Sem dados', 'sem_preco': 0, 'de_teste': 0, 'clientes': [],
                 'estados': [], 'locais': []}
    # Período invertido ou data que não é data: recusado com o motivo.
    for ruim, trecho in ((f'?de={hoje.isoformat()}&ate=2020-01-01', 'é depois da data final'),
                         ('?de=xpto&ate=', 'não é uma data válida')):
        erro = fabrica.ler(c, '/api/v1/materiais/custo' + ruim, 400)['error']
        assert trecho in erro, ruim
    ano_2020 = date(2020, 1, 1)
    for busca, de, ate, esperado in (
            ('', este, hoje, com_custo),
            (f'?de={hoje.isoformat()}&ate={hoje.isoformat()}', hoje, hoje, com_custo),
            ('?de=2020-01-01&ate=2020-01-31', ano_2020, date(2020, 1, 31), sem_custo)):
        d = fabrica.ler(c, '/api/v1/materiais/custo' + busca)
        assert d == {**esperado, 'de': de.isoformat(), 'ate': ate.isoformat(),
                     'de_br': de.strftime('%d/%m/%Y'), 'ate_br': ate.strftime('%d/%m/%Y'),
                     'links': {'catalogo': '/novo/materiais/', 'custo': '/novo/materiais/custo',
                               'pedidos': '/novo/materiais/pedidos'}}, busca


def test_os_pedidos_trazem_os_dados_da_tela(app_module, cena, auth_client):
    from datetime import datetime
    from app import db
    from facilities.materiais.models import PedidoInsumo
    c = auth_client
    [p] = fabrica.ler(c, '/api/v1/materiais/pedidos')['pedidos']
    # No prazo: o selo, quem pediu e onde, e o prazo (dia/mês hora).
    assert p['id'] == cena['pedido'] and p['status'] == 'aberto'
    assert p['resumo'] == f'5 un de Pano de chão · Pedido {SEGREDO}' and p['pode_marcar'] is True
    assert (p['selo'], p['situacao_rotulo'], p['atrasado']) == ('no_prazo', 'Aguardando o gestor',
                                                               False)
    assert (p['local'], p['pessoa']) == (LOCAL_A, 'Encarregada Quatro')
    assert re.match(DIA_HORA, p['criado_em']) and re.match(r'\d\d/\d\d \d\d:\d\d$', p['prazo'])
    assert p['foto'] is None and p['quem_viu'] is None and p['visto_em'] is None
    # O prazo diz de onde veio e o pedido aberto, quem responde e até quando.
    assert p['prazo_origem'] == 'Herdado: 48 h — padrão do sistema'
    assert set(p['acompanhamento']) == {'responsavel', 'previsao', 'proximo_passo'}
    assert p['acompanhamento']['previsao']['tem'] and p['acompanhamento']['proximo_passo']
    # Atrasado: o selo vermelho e o "· atrasado"; visto: o cinza e quem viu.
    with app_module.app.app_context():
        db.session.get(PedidoInsumo, cena['pedido']).prazo = datetime.utcnow() - timedelta(hours=1)
        db.session.commit()
    [p] = fabrica.ler(c, '/api/v1/materiais/pedidos')['pedidos']
    assert p['selo'] == 'atrasada' and p['atrasado'] is True and p['pode_marcar'] is True
    assert p['situacao_rotulo'] == 'Aguardando o gestor' and re.match(r'\d\d/\d\d \d\d:\d\d$', p['prazo'])
    _feito(c, f"/api/v1/materiais/pedidos/{cena['pedido']}/visto", {},
           'Pedido marcado como visto. A compra segue no sistema de compras.',
           '/novo/materiais/pedidos')
    [p] = fabrica.ler(c, '/api/v1/materiais/pedidos')['pedidos']
    assert p['selo'] == 'visto' and not p['atrasado'] and p['prazo'] is None
    assert p['pode_marcar'] is False and p['status'] == 'visto'
    assert p['prazo_origem'] is None and p['acompanhamento'] is None
    assert p['situacao_rotulo'] == 'Visto pelo gestor'
    assert p['quem_viu'] == 'Administrador' and re.match(DIA_HORA, p['visto_em'])
    assert (p['local'], p['pessoa']) == (LOCAL_A, 'Encarregada Quatro')


# ── Os envios: a ação, o recado e a recusa da regra ───────────────────────

def _func(app_module, nome):
    from facilities.equipes.models import Funcionario
    with app_module.app.app_context():
        f = Funcionario.query.filter_by(nome=nome).one()
        return f.id, (f.client_id, f.funcao, f.matricula, f.user_id, f.is_active)


def _posto(app_module, nome):
    from facilities.equipes.models import Posto
    with app_module.app.app_context():
        p = Posto.query.filter_by(nome=nome).one()
        return p.id, (p.client_id, p.hora_inicio, p.hora_fim, p.rota_id, p.is_active)


def test_funcionarios_e_postos(app_module, cena, auth_client):
    from facilities.equipes.models import Funcionario, Posto
    c = auth_client
    a = cena['local']
    volta = f'/novo/equipes/locais/{a}'
    criar = f'/api/v1/equipes/locais/{a}/funcionarios'
    form = {'nome': 'João', 'funcao': 'Porteiro', 'matricula': '', 'user_id': ''}
    _feito(c, criar, form, 'Funcionário cadastrado.', volta)
    f, retrato = _func(app_module, 'João')
    assert retrato == (a, 'Porteiro', None, None, True)
    editar = f'/api/v1/equipes/funcionarios/{f}'
    _feito(c, editar, {**form, 'matricula': '78'}, 'Funcionário atualizado.', volta)
    assert _func(app_module, 'João')[1] == (a, 'Porteiro', '78', None, True)
    desligado = 'Funcionário desligado: sai da escala (o histórico fica).'
    for ativo, recado in (('0', desligado), ('1', 'Funcionário reativado.'), ('0', desligado)):
        _feito(c, editar, {'ativo': ativo}, recado, volta, json=True)
        assert _func(app_module, 'João')[1] == (a, 'Porteiro', '78', None, ativo == '1')
    # As recusas: sem nome; matrícula repetida no local.
    _recusado(c, criar, {'nome': ''}, 'Informe o nome do funcionário.', volta, json=True)
    _recusado(c, editar, {'nome': 'João', 'matricula': '123'},
              f'A matrícula 123 já é de Ana {SEGREDO} nesta operação.', volta)
    # O login que já é de outro funcionário (a Ana) e o que não atende o local.
    _recusado(c, editar, {'nome': 'João', 'user_id': str(cena['enc'])},
              f'Este login já está ligado a Ana {SEGREDO} ({LOCAL_A}).', volta)
    _recusado(c, editar, {'nome': 'João', 'user_id': '999999'},
              'O login escolhido não atende esta operação.', volta)
    # Nenhuma recusa gravou; o login que serve (a supervisora) é aceito.
    assert _func(app_module, 'João')[1] == (a, 'Porteiro', '78', None, False)
    _feito(c, editar, {'nome': 'João', 'funcao': 'Porteiro', 'matricula': '78',
                       'user_id': str(cena['sup'])}, 'Funcionário atualizado.', volta)
    assert _func(app_module, 'João')[1] == (a, 'Porteiro', '78', cena['sup'], False)
    assert c.post('/api/v1/equipes/funcionarios/999999', data={'ativo': '1'}).status_code == 404
    with app_module.app.app_context():
        assert Funcionario.query.filter_by(client_id=a).count() == 4
    # Os postos.
    criar = f'/api/v1/equipes/locais/{a}/postos'
    posto = lambda nome: {'nome': nome, 'hora_inicio': '06:00', 'hora_fim': '14:00',  # noqa: E731
                          'rota_id': str(cena['rota'])}
    _feito(c, criar, posto('Recepção'), 'Posto cadastrado.', volta)
    p, retrato = _posto(app_module, 'Recepção')
    assert retrato == (a, time(6, 0), time(14, 0), cena['rota'], True)
    editar = f'/api/v1/equipes/postos/{p}'
    _feito(c, editar, {**posto('Recepção'), 'hora_fim': '18:00', 'rota_id': ''},
           'Posto atualizado.', volta)
    for ativo, recado in (('0', 'Posto desativado.'), ('1', 'Posto reativado.')):
        _feito(c, editar, {'ativo': ativo}, recado, volta)
        assert _posto(app_module, 'Recepção')[1] == (a, time(6, 0), time(18, 0), None, ativo == '1')
    # As recusas: sem nome; a hora que não é hora; o nome repetido no local.
    for ruim, frase in (({**posto('X'), 'nome': ''},
                         'Dê um nome ao posto (ex.: Limpeza 2º andar — manhã).'),
                        ({**posto('Y'), 'hora_inicio': 'xx'}, 'Início: use o formato 07:00.'),
                        (posto('Limpeza 2º andar — manhã'),
                         'Já existe um posto com este nome nesta operação.')):
        _recusado(c, criar, ruim, frase, volta, json=True)
    assert c.post('/api/v1/equipes/postos/999999', data={'ativo': '1'}).status_code == 404
    with app_module.app.app_context():
        assert Posto.query.filter_by(client_id=a).count() == 3
        assert not Posto.query.filter(Posto.nome.in_(['X', 'Y'])).count()


def test_a_escala(app_module, cena, auth_client):
    from facilities.equipes.models import EscalaTrabalho
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    volta = f'/novo/equipes/locais/{a}'
    with app_module.app.app_context():
        from app import Client, db
        from facilities.equipes import servico as eq
        loc = db.session.get(Client, a)
        carlos = eq.salvar_funcionario(loc, None, {'nome': 'Carlos da escala'}, None)
        db.session.commit()
        carlos = carlos.id
    criar = f'/api/v1/equipes/locais/{a}/escalas'
    form = {'funcionario_id': str(carlos), 'posto_id': str(cena['posto']),
            'data_inicio': hoje.isoformat(), 'data_fim': '',
            'dia_1': '1', 'dia_3': '1', 'dia_5': '1'}
    _feito(c, criar, form, 'Escala lançada.', volta)

    def escalas():
        with app_module.app.app_context():
            return [(e.id, (e.posto_id, e.dias_semana, e.data_inicio, e.data_fim, e.is_active))
                    for e in EscalaTrabalho.query.filter_by(funcionario_id=carlos)]
    [(eid, retrato)] = escalas()
    assert retrato == (cena['posto'], '135', hoje, None, True)
    # As recusas: a mesma pessoa no mesmo horário; sem dia; o fim antes do
    # começo; o posto desativado.
    for ruim, frase in (
            (form, 'Carlos da escala já está escalado(a) em "Limpeza 2º andar — manhã" '
                   '(07:00 às 15:00) nesses dias. Uma pessoa não fica em dois postos ao '
                   'mesmo tempo.'),
            ({k: v for k, v in form.items() if not k.startswith('dia_')},
             'Escolha pelo menos um dia da semana.'),
            ({**form, 'data_fim': (hoje - timedelta(days=3)).isoformat()},
             'O fim da escala é antes do começo.'),
            ({**form, 'posto_id': str(cena['posto_parado'])},
             'Escolha um posto ativo desta operação.')):
        _recusado(c, criar, ruim, frase, volta)
    assert escalas() == [(eid, retrato)]
    # Encerrar (e a data que não é data, recusada sem gravar).
    fim = hoje + timedelta(days=9)
    encerrar = f'/api/v1/equipes/escalas/{eid}/encerrar'
    _feito(c, encerrar, {'data_fim': fim.isoformat()},
           f"Escala de Carlos da escala encerrada em {fim.strftime('%d/%m/%Y')}.", volta)
    _recusado(c, encerrar, {'data_fim': 'amanhã'}, 'O último dia da escala: data inválida.', volta)
    assert escalas() == [(eid, (cena['posto'], '135', hoje, fim, True))]
    assert c.post('/api/v1/equipes/escalas/999999/encerrar',
                  data={'data_fim': fim.isoformat()}).status_code == 404


def test_as_visitas(app_module, cena, auth_client):
    from facilities.visitas.models import VisitaProgramada
    c = auth_client
    a = cena['local']
    volta = f'/novo/visitas/locais/{a}'
    criar = f'/api/v1/visitas/locais/{a}'
    proxima = tempo.hoje() + timedelta(days=2)
    form = lambda nome: {'nome': nome, 'modelo_id': str(cena['modelo']), 'intervalo_dias': '14',  # noqa: E731
                         'proxima_em': proxima.isoformat(), 'supervisor_id': str(cena['sup'])}
    _feito(c, criar, form('Qualidade'),
           'Visita programada. Ela abre sozinha na data e avisa Supervisora Quatro.', volta)

    def retrato(nome):
        with app_module.app.app_context():
            p = VisitaProgramada.query.filter_by(nome=nome).one()
            return p.id, (p.client_id, p.modelo_id, p.intervalo_dias, p.proxima_em,
                          p.supervisor_id, p.is_active)
    p, x = retrato('Qualidade')
    assert x == (a, cena['modelo'], 14, proxima, cena['sup'], True)
    editar = f'/api/v1/visitas/programadas/{p}'
    _feito(c, editar, {**form('Qualidade'), 'intervalo_dias': '21', 'supervisor_id': ''},
           'Programação atualizada. Ela abre sozinha na data e avisa Supervisora Quatro.', volta)
    desativada = 'Programação desativada: não abre mais visitas (o histórico fica).'
    for ativo, recado in (('0', desativada), ('1', 'Programação reativada.'), ('0', desativada)):
        _feito(c, editar, {'ativo': ativo}, recado, volta, json=True)
        assert retrato('Qualidade')[1] == (a, cena['modelo'], 21, proxima, None, ativo == '1')
    # As recusas: sem nome; o intervalo fora de 1 a 365; o checklist que não é do local.
    for ruim, frase in (({**form('X'), 'nome': ''},
                         'Dê um nome à visita (ex.: Visita semanal de qualidade).'),
                        ({**form('Y'), 'intervalo_dias': '0'}, 'A cada quantos dias: de 1 a 365.'),
                        ({**form('Z'), 'modelo_id': '999999'},
                         'Escolha um checklist publicado desta operação.')):
        _recusado(c, criar, ruim, frase, volta, json=True)
    with app_module.app.app_context():
        assert VisitaProgramada.query.filter_by(client_id=a).count() == 3
        assert not VisitaProgramada.query.filter(VisitaProgramada.nome.in_(['Y', 'Z'])).count()
    assert c.post('/api/v1/visitas/programadas/999999', data={'ativo': '1'}).status_code == 404


def test_o_catalogo_e_o_estoque(app_module, cena, auth_client):
    from app import db
    from facilities.materiais.models import Consumo, Material, MovimentoEstoque
    c = auth_client
    a = cena['local']
    catalogo = '/novo/materiais/'
    _feito(c, '/api/v1/materiais/', {'nome': 'Sabão', 'unidade': 'kg', 'preco_unitario': '7,5'},
           'Material "Sabão" cadastrado.', catalogo)

    def retrato(nome):
        with app_module.app.app_context():
            m = Material.query.filter_by(nome=nome).one()
            return m.id, (m.unidade, m.preco_unitario, m.is_active)
    m, x = retrato('Sabão')
    assert x == ('kg', Decimal('7.50'), True) and str(x[1]) == '7.50'
    editar = f'/api/v1/materiais/{m}'
    _feito(c, editar, {'nome': 'Sabão', 'unidade': 'kg', 'preco_unitario': ''},
           'Material atualizado. O preço novo vale para os próximos lançamentos.', catalogo)
    for ativo, recado in (('0', 'Material desativado: some das listas (o histórico fica).'),
                          ('1', 'Material reativado.')):
        _feito(c, editar, {'ativo': ativo}, recado, catalogo, json=True)
        assert retrato('Sabão')[1] == ('kg', None, ativo == '1')
    # As recusas: sem nome; o nome que já existe (sem olhar maiúsculas); o
    # preço que não é número.
    for ruim, frase in (({'nome': '', 'unidade': 'un'},
                         'Informe o nome do material e a unidade (ex.: L, kg, un, cx).'),
                        ({'nome': 'Detergente NEUTRO', 'unidade': 'L'},
                         'Já existe um material com este nome.'),
                        ({'nome': 'Caro', 'unidade': 'un', 'preco_unitario': 'muito'},
                         'O preço: use só números (ex.: 1,5).')):
        _recusado(c, '/api/v1/materiais/', ruim, frase, catalogo, json=True)
    with app_module.app.app_context():
        assert Material.query.count() == 4 and not Material.query.filter_by(nome='Caro').count()
    assert c.post('/api/v1/materiais/999999', data={'ativo': '1'}).status_code == 404
    # Entrada, saída e ajuste: o recado diz o que entrou ou saiu e o saldo.
    estoque = f'/novo/materiais/locais/{a}'
    movimento = f'/api/v1/materiais/locais/{a}/movimento'
    for tipo, q, motivo, recado in (
            ('entrada', '10', '', 'Entrada: 10 kg de Sabão. Saldo agora: 10 kg.'),
            ('saida', '2', 'Quebrou', 'Saída (perda, devolução): 2 kg de Sabão. Saldo agora: 8 kg.'),
            ('ajuste', '-1', 'Inventário', 'Ajuste de inventário: 1 kg de Sabão. Saldo agora: 7 kg.')):
        _feito(c, movimento, {'tipo': tipo, 'material_id': str(m), 'quantidade': q,
                              'motivo': motivo}, recado, estoque)
    # O consumo do local (o mesmo formulário do estoque, sem voltar ao chamado).
    consumo = f'/api/v1/materiais/locais/{a}/consumo'
    _feito(c, consumo, {'material_id': str(m), 'quantidade': '1,5',
                        'rota_id': str(cena['rota']), 'motivo': 'Piso'},
           'Consumo registrado: 1,5 kg de Sabão.', estoque)
    # As recusas: o tipo, o motivo que falta, o saldo que não dá, o material
    # que não existe.
    falta = ('Saldo insuficiente: há 5,5 kg de Sabão nesta operação. Peça reposição — ou a gestão '
             'da operação autoriza o saldo negativo.')
    for ruim, frase in (
            ({'tipo': 'consumo', 'material_id': str(m), 'quantidade': '1'},
             'Escolha entrada, saída ou ajuste.'),
            ({'tipo': 'xpto'}, 'Escolha entrada, saída ou ajuste.'),
            ({'tipo': 'saida', 'material_id': str(m), 'quantidade': '1', 'motivo': ''},
             'Diga o motivo (ex.: produto vencido, contagem do inventário).'),
            ({'tipo': 'saida', 'material_id': str(m), 'quantidade': '999', 'motivo': 'x'}, falta),
            ({'tipo': 'entrada', 'material_id': '999999', 'quantidade': '1'},
             'Escolha um material do catálogo.')):
        _recusado(c, movimento, ruim, frase, estoque, json=True)
    _recusado(c, consumo, {'material_id': str(m), 'quantidade': '999'}, falta, estoque, json=True)
    with app_module.app.app_context():
        # O que ficou gravado: só o que a regra aceitou, com o sinal de cada
        # tipo; sem preço no catálogo, o lançamento fica sem valor.
        movs = MovimentoEstoque.query.filter_by(material_id=m).order_by(MovimentoEstoque.id).all()
        assert [(x.tipo, x.quantidade, x.valor, x.motivo, x.data, x.client_id) for x in movs] == [
            ('entrada', Decimal('10'), None, None, tempo.hoje(), a),
            ('saida', Decimal('-2'), None, 'Quebrou', tempo.hoje(), a),
            ('ajuste', Decimal('-1'), None, 'Inventário', tempo.hoje(), a),
            ('consumo', Decimal('-1.5'), None, 'Piso', tempo.hoje(), a)]
        [gasto] = Consumo.query.filter_by(movimento_id=movs[-1].id).all()
        assert (gasto.rota_id, gasto.chamado_id) == (cena['rota'], None)
        assert db.session.get(Material, m).is_active


def test_marcar_o_pedido_como_visto(app_module, cena, auth_client):
    from app import Client, User, db
    from facilities.materiais import servico as mat
    from facilities.materiais.models import PedidoInsumo
    c = auth_client
    with app_module.app.app_context():
        loc = db.session.get(Client, cena['local'])
        outro = mat.pedir(db.session.get(User, cena['enc']), loc, {'texto': 'Saco de lixo'})
        db.session.commit()
        outro = outro.id
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one().id
    visto = f'/api/v1/materiais/pedidos/{outro}/visto'
    recado = 'Pedido marcado como visto. A compra segue no sistema de compras.'
    _feito(c, visto, {}, recado, '/novo/materiais/pedidos')
    with app_module.app.app_context():
        p = db.session.get(PedidoInsumo, outro)
        assert (p.status, p.visto_por) == ('visto', admin) and p.visto_em is not None
        quando = p.visto_em
        # Só o pedido marcado: o da cena continua esperando o gestor.
        assert db.session.get(PedidoInsumo, cena['pedido']).status == 'aberto'
    # De novo: o pedido já visto fica como está (quem viu e quando).
    _feito(c, visto, {}, recado, '/novo/materiais/pedidos')
    with app_module.app.app_context():
        p = db.session.get(PedidoInsumo, outro)
        assert (p.status, p.visto_por, p.visto_em) == ('visto', admin, quando)
    assert c.post('/api/v1/materiais/pedidos/999999/visto').status_code == 404


# ── Isolamento ────────────────────────────────────────────────────────────

def test_quem_e_de_outro_local_nao_ve_nem_altera_a(app_module, cena):
    from app import db
    from facilities.equipes.models import EscalaTrabalho, Funcionario, Posto
    from facilities.materiais.models import MovimentoEstoque, PedidoInsumo
    from facilities.visitas.models import VisitaProgramada
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'eq4b.plenob@trino.com', 'pleno', locais=[LOCAL_B])
        movimentos = MovimentoEstoque.query.count()
    c = fabrica.entrar(app_module, 'eq4b.plenob@trino.com')
    a = cena['local']
    for url in (f'/api/v1/equipes/locais/{a}', f'/api/v1/equipes/locais/{a}/mes',
                f'/api/v1/visitas/locais/{a}', f'/api/v1/materiais/locais/{a}',
                f'/api/v1/materiais/locais/{a}/mes'):
        r = c.get(url)
        assert r.status_code in (403, 404) and r.is_json and SEGREDO not in r.get_data(as_text=True), url
    for url in ('/api/v1/materiais/', '/api/v1/materiais/pedidos', '/api/v1/materiais/custo'):
        r = c.get(url)
        assert r.status_code == 200 and SEGREDO not in r.get_data(as_text=True), url
    assert c.get('/api/v1/materiais/pedidos').get_json()['pedidos'] == []
    assert c.get('/api/v1/materiais/custo').get_json()['locais'] == []
    for url, dados in ((f'/api/v1/equipes/locais/{a}/funcionarios', {'nome': 'Invasão'}),
                       (f"/api/v1/equipes/funcionarios/{cena['ana']}", {'ativo': '0'}),
                       (f'/api/v1/equipes/locais/{a}/postos', {'nome': 'Invasão', 'hora_inicio': '07:00', 'hora_fim': '08:00'}),
                       (f"/api/v1/equipes/postos/{cena['posto']}", {'ativo': '0'}),
                       (f'/api/v1/equipes/locais/{a}/escalas', {'funcionario_id': str(cena['mariana']),
                                                                'posto_id': str(cena['posto']), 'dia_1': '1'}),
                       (f"/api/v1/equipes/escalas/{cena['escala']}/encerrar", {'data_fim': '2026-01-01'}),
                       (f'/api/v1/visitas/locais/{a}', {'nome': 'Invasão', 'modelo_id': str(cena['modelo'])}),
                       (f"/api/v1/visitas/programadas/{cena['programada']}", {'ativo': '0'}),
                       (f'/api/v1/materiais/locais/{a}/movimento', {'tipo': 'entrada', 'quantidade': '1',
                                                                   'material_id': str(cena['pano'])}),
                       (f'/api/v1/materiais/locais/{a}/consumo', {'quantidade': '1', 'material_id': str(cena['pano'])}),
                       (f"/api/v1/materiais/pedidos/{cena['pedido']}/visto", {})):
        r = c.post(url, data=dados)
        assert r.status_code in (403, 404) and r.is_json, url
    with app_module.app.app_context():
        assert db.session.get(Funcionario, cena['ana']).is_active
        assert db.session.get(Posto, cena['posto']).is_active
        assert db.session.get(EscalaTrabalho, cena['escala']).data_fim > tempo.hoje()
        assert db.session.get(VisitaProgramada, cena['programada']).is_active
        assert db.session.get(PedidoInsumo, cena['pedido']).status == 'aberto'
        assert MovimentoEstoque.query.count() == movimentos
        assert not Funcionario.query.filter_by(nome='Invasão').count()
        assert not VisitaProgramada.query.filter_by(nome='Invasão').count()


# ── Os links levam às telas (``/novo``) ───────────────────────────────────

def test_os_links_levam_as_telas(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    # O endereço antigo só leva à tela (com a busca como veio); o menu já
    # aponta para ela.
    for antigo in ('/materiais/', f'/materiais/locais/{a}', f'/materiais/locais/{a}/mes?m=2026-02',
                   '/materiais/custo?de=2026-01-01&ate=2026-12-31', '/materiais/pedidos',
                   f'/equipes/locais/{a}', f'/equipes/locais/{a}/mes?m=2026-02',
                   f'/visitas/locais/{a}'):
        r = c.get(antigo)
        assert r.status_code == 302 and r.headers['Location'] == '/novo' + antigo, antigo
    menu = [i['url'] for g in fabrica.ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert '/novo/materiais/' in menu
    assert not any(u.startswith(('/materiais', '/equipes', '/visitas')) for u in menu)
    # A rotina leva à equipe e às visitas; o painel de demandas, aos pedidos
    # de insumo.
    d = fabrica.ler(c, f'/api/v1/rotas/locais/{a}')
    assert d['links']['equipe'] == f'/novo/equipes/locais/{a}'
    assert d['links']['visitas'] == f'/novo/visitas/locais/{a}'
    itens = fabrica.ler(c, '/api/v1/demandas/')['itens']
    assert [i['link'] for i in itens if i['tipo'] == 'insumo'] == ['/novo/materiais/pedidos']
    # A visita em si e o aplicativo do supervisor (Fase 1d).
    assert [i['link'] for i in itens if i['tipo'] == 'visita'] == [
        f"/novo/app/visitas/{cena['visita']}"]
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'eq4b.sup@trino.com', 'supervisor', locais=[LOCAL_A])
    sup = fabrica.entrar(app_module, 'eq4b.sup@trino.com')
    d = sup.get('/api/v1/campo/inicio').get_json()
    assert d['equipe'] == '/novo/app/equipe' and d['material'] == '/novo/app/materiais'
    assert d['visitas']['url'] == '/novo/app/visitas'
