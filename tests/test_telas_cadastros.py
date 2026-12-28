"""Os Cadastros nas telas (React, Fase 3a): os cadastros do grupo, a estrutura
do local, o cadastro simplificado (cliente, centro de custo, áreas e rotas) e
o assistente "Novo contrato" com os convites.

* sem login, 401 em JSON; as páginas pedem login; o endereço antigo de cada
  tela só leva à nova (302), sem decidir nada;
* os dados que cada tela recebe (as funções ``contexto_*``, em JSON);
* a porta, perfil a perfil (o administrador, a gestão, a diretoria que só lê
  e quem é do posto), a mesma na página e na leitura;
* os envios: a ação (``acao_*``) — o estado no banco, o recado e a recusa,
  com o endereço de volta já na tela nova; os envios dos formulários antigos
  saíram com as telas (Fase 6b.2);
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota nova com id).
"""
import io
import json
import re
import uuid
from datetime import date

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS, MANIFESTO_DE_TESTE

LOCAL_A, LOCAL_B = CONTRATOS_SEMEADOS[0], CONTRATOS_SEMEADOS[1]
SEGREDO = 'CADASTRO-SECRETO-A'
API = '/api/v1/cadastros'
# O que a página de uma tela entrega: a casca, com a entrada compilada.
CASCA = MANIFESTO_DE_TESTE['src/main.tsx']['file']


def _png(lado=40):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGBA', (lado, lado), (157, 32, 44, 255)).save(buf, format='PNG')
    return buf.getvalue()


def _hora(dt):
    """A hora como a tela mostra: gravada em UTC, exibida em Brasília."""
    return tempo.local(dt).strftime('%d/%m/%Y %H:%M')


def _ok(texto, destino):
    """A resposta de um envio que deu certo: o recado e o endereço de volta."""
    return {'recados': [{'tipo': 'success', 'texto': texto}], 'destino': destino}


def _recusa(texto, destino):
    """A resposta de um envio que a regra recusou (400): a frase em ``error``
    e no recado em vermelho, com o endereço de volta."""
    return {'recados': [{'tipo': 'danger', 'texto': texto}], 'destino': destino, 'error': texto}


def _contrato_e_teste(app_module, cid):
    """O que cada operação leva às telas desde Cliente › Contrato › Operação
    (27/12/2026): o contrato dela (nenhum, na operação sem cliente) e a marca
    de teste — aqui, operação real, dentro dos indicadores."""
    with app_module.app.app_context():
        from app import Client, db
        k = db.session.get(Client, cid).contrato
        return {'contrato': k.nome if k else None, 'contrato_id': k.id if k else None,
                'de_teste': False, 'de_teste_marcada': False, 'selo_de_teste': None}


@pytest.fixture()
def cena(app_module):
    """A estrutura de A (empresa, cliente, local com setor, ambiente,
    equipamento e ponto), um gerente responsável pelo cliente de A, áreas e
    uma rota no centro de custo, e um convite aberto para A."""
    from app import db
    from facilities.cadastros import montagem
    from facilities.cadastros.models import Contratante
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        gerente = fabrica.pessoa(app_module, 'cad.gerente@trino.com', 'gerente',
                                 locais=[LOCAL_A], nome='Gerente Cadastros')
        db.session.get(Contratante, ids['cliente']).gerente_id = gerente
        db.session.commit()
    c = fabrica.entrar(app_module, 'cad.gerente@trino.com')
    a = ids['local']
    fabrica.enviar(c, f'{API}/centros/{a}/areas', {'areas': f'Banheiro {SEGREDO}\nCopa'})
    j = fabrica.enviar(c, f'{API}/centros/{a}/rotas', {
        'nome': f'Rota {SEGREDO}', 'turno': '1º Turno', 'hora_inicio': '06:00',
        'hora_fim': '14:00', 'dias_semana': ['1', '2', '3']})
    rid = int(re.fullmatch(rf'/novo/centros/{a}/rotas/(\d+)', j['destino']).group(1))
    with app_module.app.app_context():
        from facilities.cadastros.models import PontoInspecao
        area = PontoInspecao.query.filter_by(client_id=a, nome=f'Banheiro {SEGREDO}').one().id
    fabrica.enviar(c, f'{API}/centros/{a}/rotas/{rid}/linhas', {'hora': ['06:00', '07:30'],
                                                               'area': [str(area), str(area)]})
    with app_module.app.app_context():
        from app import User
        conv, _ = montagem.criar_convite(db.session.get(User, gerente), {
            'nome': f'Convidada {SEGREDO}', 'email': f'conv.{uuid.uuid4().hex[:6]}@trino.com',
            'role': 'encarregado', 'locais': [str(a)]})
        db.session.commit()
        conv = conv.id
    return {**ids, 'gerente': c, 'gerente_id': gerente, 'rota': rid, 'area': area,
            'convite': conv}


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo != 'facilities.telas.cadastros':
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1').replace(f'<{arg}>', 'setor')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


TELAS = (
    # (a tela: o endereço antigo, que é o da nova abaixo de ``/novo``; a
    #  leitura que a alimenta; a porta)
    ('/cadastros/', f'{API}/inicio', 'consulta'),
    ('/cadastros/empresas', f'{API}/empresas', 'admin'),
    ('/cadastros/clientes', f'{API}/clientes', 'admin'),
    ('/cadastros/estados', f'{API}/estados', 'admin'),
    ('/cadastros/trilha', f'{API}/trilha', 'admin'),
    ('/cadastros/locais/{local}', API + '/locais/{local}', 'local'),
    ('/cadastros/locais/{local}/trilha', API + '/locais/{local}/trilha', 'local'),
    ('/clientes', f'{API}/centros/clientes', 'monta'),
    ('/clientes/{cliente}', API + '/centros/clientes/{cliente}', 'cliente'),
    ('/centros/{local}', API + '/centros/{local}', 'centro'),
    ('/centros/{local}/rotas/{rota}', API + '/centros/{local}/rotas/{rota}', 'centro'),
    ('/novo-contrato', f'{API}/novo-contrato', 'monta'),
    ('/novo-contrato/cliente/{cliente}/local', API + '/novo-contrato/cliente/{cliente}/local',
     'cliente'),
    ('/novo-contrato/{local}/estrutura', API + '/novo-contrato/{local}/estrutura', 'centro'),
    ('/novo-contrato/{local}/equipe', API + '/novo-contrato/{local}/equipe', 'centro'),
    ('/convites', f'{API}/convites', 'monta'),
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'pleno-de-b', 'gerente-sem-cliente']

# Quem cada porta deixa entrar (todos com o local A na carteira, menos o
# "pleno-de-b", que é de B; o "gerente" é o responsável pelo cliente de A, o
# "gerente-sem-cliente" não):
ENTRA = {
    # os cadastros: a gestão e a diretoria, que consulta;
    'consulta': {'master', 'visualizador', 'gerente', 'pleno', 'pleno-de-b',
                 'gerente-sem-cliente'},
    # empresas, clientes, estados e o histórico do grupo: só o administrador;
    'admin': {'master'},
    # a estrutura e o histórico do local A: quem consulta e tem A na carteira;
    'local': {'master', 'visualizador', 'gerente', 'pleno', 'gerente-sem-cliente'},
    # as listas de quem monta (clientes, novo contrato, convites): a gestão;
    'monta': {'master', 'gerente', 'pleno', 'pleno-de-b', 'gerente-sem-cliente'},
    # o cliente de A: o administrador, o gerente dele e o coordenador com
    # local dele na carteira;
    'cliente': {'master', 'gerente', 'pleno'},
    # o centro de custo A (áreas, rotas, estrutura e equipe): quem monta e
    # tem A na carteira.
    'centro': {'master', 'gerente', 'pleno', 'gerente-sem-cliente'},
}


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) >= 25
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url
    # O endereço antigo de cada tela só leva à nova, com a busca como veio e
    # sem guardar; quem pede o login é a tela nova.
    for tela, _api, _porta in TELAS:
        tela = tela.format(local=1, cliente=1, rota=1)
        r = client.get(tela + '?inativos=1&aba=rotas')
        assert r.status_code == 302, tela
        assert r.headers['Location'] == f'/novo{tela}?inativos=1&aba=rotas', tela
        assert r.headers['Cache-Control'] == 'no-store', tela
        r = client.get('/novo' + tela)
        assert r.status_code == 302 and '/login' in r.headers['Location'], tela


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_de_cada_tela_perfil_a_perfil(app_module, cena, papel):
    """A página (``/novo`` + o endereço) e a leitura da API têm a mesma porta:
    quem entra recebe a casca e os dados (200); quem não entra, 403 nas duas.
    O que é só do administrador volta ao Início com um aviso na página e
    responde 403 em JSON na API. O endereço antigo não decide nada: leva à
    tela nova, que é quem tem a porta."""
    base = papel.split('-')[0]
    locais = [LOCAL_B] if papel.endswith('de-b') else [LOCAL_A]
    if papel == 'gerente':
        c = cena['gerente']
    else:
        with app_module.app.app_context():
            fabrica.pessoa(app_module, f'porta3a.{papel}@trino.com', base, locais=locais)
        c = fabrica.entrar(app_module, f'porta3a.{papel}@trino.com')
    for tela, api, porta in TELAS:
        tela, api = (u.format(**cena) for u in (tela, api))
        r_antiga, r_api, r_nova = c.get(tela), c.get(api), c.get('/novo' + tela)
        assert r_antiga.status_code == 302, (papel, tela)
        assert r_antiga.headers['Location'] == '/novo' + tela, (papel, tela)
        if papel in ENTRA[porta]:
            assert r_api.status_code == 200 and r_api.is_json, (papel, api)
            assert r_nova.status_code == 200, (papel, tela)
            assert CASCA in r_nova.get_data(as_text=True), (papel, tela)
            continue
        assert r_api.status_code == 403 and r_api.is_json, (papel, api)
        if porta == 'admin':
            assert r_api.get_json() == {'error': 'Acesso restrito ao administrador.'}, (papel, api)
            assert r_nova.status_code == 302, (papel, tela)
            assert r_nova.headers['Location'] == '/novo/', (papel, tela)
            with c.session_transaction() as sessao:
                assert ('danger', 'Acesso restrito ao administrador.') in sessao['_flashes']
        else:
            assert r_nova.status_code == 403, (papel, tela)
        for recusada in (r_api, r_nova):
            assert SEGREDO not in recusada.get_data(as_text=True), (papel, tela)
            assert CASCA not in recusada.get_data(as_text=True), (papel, tela)
    # Contraprova: quem a porta deixa entrar e quem ela recusa.
    admin = c.get(f'{API}/empresas').status_code == 200
    monta = c.get(f'{API}/novo-contrato').status_code == 200
    abre_local = c.get(f"{API}/locais/{cena['local']}").status_code == 200
    abre_centro = c.get(f"{API}/centros/{cena['local']}").status_code == 200
    assert admin == (papel == 'master'), papel
    assert monta == (base in ('master', 'gerente', 'pleno')), papel
    if papel in ('master', 'gerente', 'pleno', 'gerente-sem-cliente'):
        assert abre_local and abre_centro, papel
    elif papel == 'visualizador':
        assert abre_local and not abre_centro
    else:
        assert not abre_local and not abre_centro, papel


def test_quem_so_le_nao_recebe_as_acoes_e_o_servidor_recusa(app_module, cena):
    """A diretoria consulta a estrutura do local (sem as ações:
    ``pode_alterar``) e o envio direto é recusado, sem mudar nada."""
    from app import db
    from facilities.cadastros.models import Setor
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'cad.diretoria@trino.com', 'visualizador', all_clients=True)
    c = fabrica.entrar(app_module, 'cad.diretoria@trino.com')
    d = fabrica.ler(c, f"{API}/locais/{cena['local']}")
    assert d['pode_alterar'] is False
    assert [(s['id'], s['nome']) for s in d['setores']][0] == (cena['setor'], 'Administrativo')
    for url in (f"{API}/locais/{cena['local']}/setor",
                f"{API}/locais/{cena['local']}/setor/{cena['setor']}/ativo"):
        j = fabrica.enviar(c, url, {'nome': 'Invasão', 'ativo': '0'}, status=403)
        assert j['error'] == 'Seu perfil pode consultar, mas não alterar a estrutura.'
        # O envio do formulário antigo não existe mais.
        assert c.post(url.replace('/api/v1', ''),
                      data={'nome': 'Invasão', 'ativo': '0'}).status_code in (404, 405)
    with app_module.app.app_context():
        assert db.session.get(Setor, cena['setor']).is_active
        assert not Setor.query.filter_by(nome='Invasão').count()


def test_os_envios_antigos_sairam_com_as_telas(app_module, cena, auth_client):
    """Dos módulos dos cadastros, só o aceite do convite (público) ainda
    recebe envio fora da API: o endereço antigo de cada formulário responde
    405 (ou 404) e não grava nada, nem para o administrador."""
    from app import Client
    from facilities.cadastros.models import Contratante, Convite, Empresa, PontoInspecao, Setor
    regras = app_module.app.url_map.iter_rules()
    fora_da_api = sorted((r.endpoint, m) for r in regras
                         if r.endpoint.split('.')[0] in ('cadastros', 'centros', 'montagem')
                         for m in r.methods - {'GET', 'HEAD', 'OPTIONS'})
    assert fora_da_api == [('montagem.aceitar_enviar', 'POST')]
    a, ct = cena['local'], cena['cliente']
    with app_module.app.app_context():
        antes = (Empresa.query.count(), Contratante.query.count(), Setor.query.count(),
                 PontoInspecao.query.count(), Convite.query.count(), Client.query.count())
    for url, dados in (
            ('/cadastros/empresas', {'nome': 'Empresa Fantasma'}),
            ('/cadastros/clientes', {'nome': 'Cliente Fantasma', 'empresa_id': cena['empresa']}),
            (f"/cadastros/estados/{cena['estado']}/ativo", {'ativo': '0'}),
            (f'/cadastros/locais/{a}/setor', {'nome': 'Setor Fantasma'}),
            (f"/cadastros/locais/{a}/setor/{cena['setor']}/ativo", {'ativo': '0'}),
            (f'/clientes/{ct}/centros', {'name': 'Centro Fantasma', 'estado_id': cena['estado']}),
            (f'/centros/{a}/areas', {'areas': 'Área Fantasma'}),
            (f"/centros/{a}/rotas/{cena['rota']}/linhas", {'hora': ['09:00'],
                                                           'area': [str(cena['area'])]}),
            ('/novo-contrato/cliente', {'nome': 'Cliente Fantasma',
                                        'empresa_id': cena['empresa']}),
            (f'/novo-contrato/cliente/{ct}/local', {'name': 'Local Fantasma',
                                                    'estado_id': cena['estado']}),
            (f'/novo-contrato/{a}/estrutura', {'setor_nome': 'Setor Fantasma',
                                               'ambiente_nome': 'Fantasma'}),
            (f'/novo-contrato/{a}/equipe', {'nome': 'Fantasma', 'email': 'fantasma@trino.com',
                                            'role': 'encarregado', 'locais': str(a)}),
            (f"/convites/{cena['convite']}/cancelar", {}),
            (f"/convites/{cena['convite']}/novo-link", {})):
        r = auth_client.post(url, data=dados)
        assert r.status_code in (404, 405), (url, r.status_code)
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import Estado
        assert antes == (Empresa.query.count(), Contratante.query.count(), Setor.query.count(),
                         PontoInspecao.query.count(), Convite.query.count(), Client.query.count())
        assert db.session.get(Estado, cena['estado']).is_active
        assert db.session.get(Setor, cena['setor']).is_active
        assert db.session.get(Convite, cena['convite']).situacao() == 'pendente'


# ── Os dados que cada tela recebe ─────────────────────────────────────────

def test_cadastros_do_grupo_trazem_os_dados_da_tela(app_module, cena, auth_client):
    from app import Client
    from facilities.cadastros.models import Empresa
    c = auth_client
    # Mais duas empresas, para a ordem da lista: as ativas primeiro, pelo
    # nome; a desativada no fim.
    for nome in ('Zeta Limpeza', 'Alfa Desativada'):
        fabrica.enviar(c, f'{API}/empresas', {'nome': nome})
    with app_module.app.app_context():
        zeta, alfa = (Empresa.query.filter_by(nome=n).one().id
                      for n in ('Zeta Limpeza', 'Alfa Desativada'))
        ativos = {x.id for x in Client.query.filter_by(is_active=True, is_deleted=False)}
    fabrica.enviar(c, f'{API}/empresas/{alfa}/ativo', {'ativo': '0'})

    d = fabrica.ler(c, f'{API}/inicio')
    assert d['e_admin'] is True and d['pode_novo_contrato'] is True
    # "3 cadastrada(s)", "1 cadastrado(s)", "1 em uso".
    assert (d['n_empresas'], d['n_clientes'], d['n_estados']) == (3, 1, 1)
    # O administrador vê todos os locais ativos, uma vez cada.
    assert sorted(x['id'] for x in d['locais']) == sorted(ativos)
    [a] = [x for x in d['locais'] if x['id'] == cena['local']]
    do_contrato = _contrato_e_teste(app_module, cena['local'])
    # O contrato único do cliente tem o nome dele (a tela não escreve os dois).
    assert do_contrato['contrato'] == 'Grupo GL' and do_contrato['contrato_id']
    assert a == {'id': cena['local'], 'nome': LOCAL_A, 'cliente': 'Grupo GL', 'estado': 'BA',
                 **do_contrato}
    [b] = [x for x in d['locais'] if x['nome'] == LOCAL_B]
    # A operação sem cliente não tem contrato.
    assert (b['cliente'], b['estado'], b['contrato'], b['contrato_id']) == (None, None, None, None)
    # A conta da tela: só os ativos e reais (a empresa desativada não entra
    # em "1 ativa"; ``n_empresas`` continua o total cadastrado).
    assert (d['n_empresas_ativas'], d['n_clientes_ativos']) == (2, 1)
    assert d['links'] == {'locais_admin': '/novo/admin/contratos'}

    d = fabrica.ler(c, f'{API}/empresas')
    assert d == {'empresas': [
        {'id': cena['empresa'], 'nome': 'Trino Serviços', 'cnpj': '', 'ativo': True},
        {'id': zeta, 'nome': 'Zeta Limpeza', 'cnpj': '', 'ativo': True},
        {'id': alfa, 'nome': 'Alfa Desativada', 'cnpj': '', 'ativo': False}]}

    d = fabrica.ler(c, f'{API}/clientes')
    [gl] = d['clientes']
    sla, contratos, operacoes = gl.pop('sla'), gl.pop('contratos'), gl.pop('locais')
    assert gl == {'id': cena['cliente'], 'nome': 'Grupo GL', 'centro_custo': 'GL',
                  'empresa_id': cena['empresa'], 'gerente_id': cena['gerente_id'],
                  'gerente': 'Gerente Cadastros', 'ativo': True,
                  'prazo_pedido_insumo_horas': None, 'mostrar_nome_executor': False,
                  'regua': {}, 'prazos': {},
                  # Teste 360-2: a foto de conclusão por tipo ou por área.
                  'foto_conclusao': {'tipos': [], 'areas': []}, 'areas': [],
                  # Cliente real: dentro dos indicadores.
                  'de_teste_marcada': False, 'de_teste': False, 'selo_de_teste': None}
    # Cliente › Contrato › Operação: a operação do cliente, dentro do contrato
    # único dele; "pessoas" é o MESMO número da tela de Equipes.
    with app_module.app.app_context():
        from facilities.equipes.servico import contar_pessoas
        na_equipe = contar_pessoas([cena['local']]).get(cena['local'], 0)
    operacao = {'id': cena['local'], 'nome': LOCAL_A, 'estado': 'BA', 'ativo': True,
                **do_contrato, 'pessoas': na_equipe,
                'links': {'equipe': f"/novo/equipes/locais/{cena['local']}",
                          'estrutura': f"/novo/cadastros/locais/{cena['local']}"}}
    assert operacoes == [operacao]
    assert contratos == [{'id': do_contrato['contrato_id'], 'nome': 'Grupo GL', 'ativo': True,
                          'unico': True, 'operacoes': [operacao]}]
    # Os prazos: nada definido para o cliente, tudo herdado — e a tela recebe
    # o que VALE e de onde vem, em vez do campo mudo.
    assert [x['dica'] for x in sla['chamados']] == [
        'Herdado: 4 h — padrão do sistema', 'Herdado: 24 h (1 dia) — padrão do sistema',
        'Herdado: 72 h (3 dias) — padrão do sistema',
        'Herdado: 168 h (7 dias) — padrão do sistema']
    assert sla['pedido']['dica'] == 'Herdado: 48 h (2 dias) — padrão do sistema'
    assert all(x['explicito'] is None for x in sla['avisos'] + sla['chamados'] + [sla['pedido']])
    # O formulário do cliente novo mostra os mesmos padrões.
    assert d['sla_padrao'] == sla
    # A régua dos chamados: "Alta (padrão 24 h)"…
    assert d['prioridades'] == [['urgente', 'Urgente'], ['alta', 'Alta'], ['media', 'Média'],
                                ['baixa', 'Baixa']]
    assert d['regua_padrao'] == {'urgente': 4, 'alta': 24, 'media': 72, 'baixa': 168}
    # …e um prazo por tipo de ocorrência do QR público.
    # (O "Pedido de limpeza" do QR público também tem o seu prazo: teste 360-2.)
    assert [k for k, _ in d['tipos_ocorrencia']] == [
        'itens', 'limpeza', 'falta_papel', 'falta_sabonete', 'sujo', 'lixo', 'vazamento',
        'quebrado', 'outro']
    assert {'id': cena['gerente_id'], 'nome': 'Gerente Cadastros'} in d['gerentes']
    assert d['empresas'] == [{'id': alfa, 'nome': 'Alfa Desativada', 'ativo': False},
                             {'id': cena['empresa'], 'nome': 'Trino Serviços', 'ativo': True},
                             {'id': zeta, 'nome': 'Zeta Limpeza', 'ativo': True}]
    assert d['pode_mostrar_nome'] is True

    d = fabrica.ler(c, f'{API}/estados')
    # O estado em uso primeiro; os outros 26, desativados.
    assert d['estados'][0] == {'id': cena['estado'], 'nome': 'Bahia', 'sigla': 'BA', 'ativo': True}
    assert len(d['estados']) == 27 and not any(e['ativo'] for e in d['estados'][1:])
    assert len({e['sigla'] for e in d['estados']}) == 27


def test_estrutura_do_local_traz_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    # Um ponto desativado: a tela só o desenha com ``inativos=1``.
    fabrica.enviar(c, f'{API}/locais/{a}/ponto', {'nome': f'Ponto {SEGREDO}',
                                                  'ambiente_id': cena['ambiente']})
    with app_module.app.app_context():
        from facilities.cadastros.models import PontoInspecao
        pid = PontoInspecao.query.filter_by(nome=f'Ponto {SEGREDO}').one().id
    fabrica.enviar(c, f'{API}/locais/{a}/ponto/{pid}/ativo', {'ativo': '0'})
    with app_module.app.app_context():
        from app import Client, db
        cc = db.session.get(Client, a).cost_center or ''
    for q in ('', '?inativos=1'):
        d = fabrica.ler(c, f'{API}/locais/{a}{q}')
        assert d['com_inativos'] == (q != '') and d['pode_alterar']
        assert d['local'] == {'id': a, 'nome': LOCAL_A, 'cliente': 'Grupo GL', 'estado': 'Bahia',
                              'subcentro': cc, **_contrato_e_teste(app_module, a)}
        [s] = [x for x in d['setores'] if x['nome'] == 'Administrativo']
        [amb] = s['ambientes']
        assert (s['id'], s['ativo']) == (cena['setor'], True)
        assert (amb['id'], amb['nome'], amb['ativo']) == (
            cena['ambiente'], 'Banheiro masculino 2º andar', True)
        # O que a tela desenha: os ativos, e os desativados só com ``inativos=1``.
        assert [(p['nome'], p['ativo']) for p in amb['pontos']] == [
            ('Ponto ' + SEGREDO, False), ('Porta do banheiro', True)]
        visiveis = [p['nome'] for p in amb['pontos'] if p['ativo'] or d['com_inativos']]
        assert visiveis == (['Ponto ' + SEGREDO, 'Porta do banheiro'] if q else ['Porta do banheiro'])
        assert [(e['id'], e['nome'], e['ativo']) for e in amb['equipamentos']] == [
            (cena['equipamento'], 'Secador de mãos', True)]
        assert d['todos_setores'][0] == {'id': cena['setor'], 'nome': 'Administrativo',
                                         'ambientes': [{'id': cena['ambiente'],
                                                        'nome': 'Banheiro masculino 2º andar'}]}
        assert [x['nome'] for x in d['todos_setores']] == ['Administrativo', 'Geral']
        assert d['links'] == {'etiquetas': f'/cadastros/locais/{a}/etiquetas.pdf',
                              'etiquetas_previa': f'/novo/cadastros/locais/{a}/etiquetas'}
    # As etiquetas continuam no servidor: o endereço entrega o PDF.
    pdf = c.get(d['links']['etiquetas'])
    assert pdf.status_code == 200 and pdf.mimetype == 'application/pdf' and pdf.data[:4] == b'%PDF'


def test_trilha_traz_os_dados_da_tela(app_module, cena, auth_client):
    from facilities.cadastros.models import ENTIDADES, CadastroEvento
    c = auth_client
    a = cena['local']
    with app_module.app.app_context():
        do_local = CadastroEvento.query.filter_by(client_id=a).count()
        de_ponto = CadastroEvento.query.filter_by(entidade='ponto').count()
        todos = CadastroEvento.query.count()
        quando = _hora(CadastroEvento.query.filter_by(entidade='ponto',
                                                      entidade_id=cena['area']).one().criado_em)
    # Os pontos da cena: o da estrutura e as duas áreas do gerente.
    assert de_ponto == 3 and 0 < do_local < todos <= 200

    d = fabrica.ler(c, f'{API}/locais/{a}/trilha')
    assert d['local'] == {'id': a, 'nome': LOCAL_A} and d['entidade'] is None
    assert len(d['eventos']) == do_local

    d = fabrica.ler(c, f'{API}/trilha?entidade=ponto')
    assert d['entidade'] == 'ponto' and d['local'] is None
    assert d['entidades'] == [[k, v] for k, v in ENTIDADES.items()]
    assert ['contratante', 'Cliente'] in d['entidades'] and ['ponto', 'Ponto'] in d['entidades']
    assert {e['entidade'] for e in d['eventos']} == {'Ponto'} and len(d['eventos']) == de_ponto
    # Do mais novo para o mais antigo.
    assert [e['id'] for e in d['eventos']] == sorted((e['id'] for e in d['eventos']), reverse=True)
    # A área que o gerente cadastrou: quem, quando (na hora de Brasília) e o quê.
    [area] = [e for e in d['eventos'] if e['entidade_id'] == cena['area']]
    assert (area['acao'], area['autor'], area['quando'], area['com_antes']) == (
        'Cadastrado', 'Gerente Cadastros', quando, False)
    assert ['Nome', '—', f'Banheiro {SEGREDO}'] in area['mudancas']
    # O ponto que veio sem autor (a fábrica): "sistema".
    [porta] = [e for e in d['eventos'] if e['entidade_id'] == cena['ponto']]
    assert porta['autor'] == 'sistema' and ['Nome', '—', 'Porta do banheiro'] in porta['mudancas']

    # Tipo que não existe: sem filtro (o histórico inteiro).
    d = fabrica.ler(c, f'{API}/trilha?entidade=xpto')
    assert d['entidade'] is None and len(d['eventos']) == todos
    assert {'Empresa', 'Cliente', 'Setor', 'Ambiente', 'Equipamento', 'Ponto'} <= {
        e['entidade'] for e in d['eventos']}


def test_cadastro_simplificado_traz_os_dados_da_tela(app_module, cena):
    c = cena['gerente']
    a = cena['local']
    with app_module.app.app_context():
        from app import Client, db
        cc = db.session.get(Client, a).cost_center or ''
    do_contrato = _contrato_e_teste(app_module, a)
    d = fabrica.ler(c, f'{API}/centros/clientes')
    assert d == {'clientes': [{'id': cena['cliente'], 'nome': 'Grupo GL', 'selo_de_teste': None,
                               'centros': [{'id': a, 'nome': LOCAL_A, 'centro_custo': cc,
                                            **do_contrato}]}],
                 'pode_criar': True}

    d = fabrica.ler(c, f"{API}/centros/clientes/{cena['cliente']}")
    # "3 área(s) · 1 rota(s)".
    # Os 27 estados vêm na lista do local (teste de estresse) — antes só os
    # que o administrador tinha ativado.
    estados = d.pop('estados')
    assert len(estados) == 27 and {'id': cena['estado'], 'nome': 'Bahia'} in estados
    assert [e['nome'] for e in estados][:3] == ['Acre', 'Alagoas', 'Amapá']
    # O campo "Contrato" da operação nova: os contratos ativos do cliente e o
    # que vem escolhido (o único).
    unico = {'id': do_contrato['contrato_id'], 'nome': 'Grupo GL', 'unico': True}
    assert d == {'cliente': {'id': cena['cliente'], 'nome': 'Grupo GL', 'selo_de_teste': None},
                 'centros': [{'id': a, 'nome': LOCAL_A, 'centro_custo': cc, 'areas': 3,
                              'rotas': 1, **do_contrato}],
                 'contratos': [unico], 'contrato_padrao_id': unico['id']}

    for aba in ('areas', 'rotas'):
        d = fabrica.ler(c, f'{API}/centros/{a}?aba={aba}')
        assert d['aba'] == aba
        # A posição ainda não foi marcada; o raio é o padrão (300 m).
        assert d['raio'] == 300
        assert d['local'] == {'id': a, 'nome': LOCAL_A, 'centro_custo': cc,
                              'cliente': {'id': cena['cliente'], 'nome': 'Grupo GL'},
                              'marcada': False, 'marcada_em': None, 'valor_cobertura': '',
                              **do_contrato}
        # "1. Áreas (3)": cada uma com o número do QR ("QR 001"…), na ordem
        # em que foram cadastradas.
        assert [(p['numero'], p['nome'], p['entrada']) for p in d['areas']] == [
            (1, 'Porta do banheiro', False), (2, f'Banheiro {SEGREDO}', False), (3, 'Copa', False)]
        assert [p['id'] for p in d['areas']][:2] == [cena['ponto'], cena['area']]
        nomes = {m['id']: m['nome'] for m in d['checklists']}
        assert sorted(nomes.values()) == ['Limpeza de banheiro — padrão Trino',
                                          'Limpeza de copa e cozinha — padrão Trino']
        # O ponto da estrutura completa não tem checklist; as áreas, o que
        # combina com o nome.
        assert [nomes.get(p['checklist_id']) for p in d['areas']] == [
            None, 'Limpeza de banheiro — padrão Trino', 'Limpeza de copa e cozinha — padrão Trino']
        # "2. Rotas (1)": "1º Turno · 06:00 às 14:00", "1 área(s)".
        assert d['rotas'] == [{'id': cena['rota'], 'nome': f'Rota {SEGREDO}', 'turno': '1º Turno',
                               'inicio': '06:00', 'fim': '14:00', 'ativa': True, 'areas': 1,
                               'tolerancia_min': 15}]
        assert d['links'] == {'etiquetas': f'/cadastros/locais/{a}/etiquetas.pdf',
                              'etiquetas_previa': f'/novo/cadastros/locais/{a}/etiquetas'}

    d = fabrica.ler(c, f"{API}/centros/{a}/rotas/{cena['rota']}")
    assert d['local'] == {'id': a, 'nome': LOCAL_A}
    # "06:00 às 14:00 · seg, ter, qua".
    assert d['rota'] == {'id': cena['rota'], 'nome': f'Rota {SEGREDO}', 'turno': '1º Turno',
                         'inicio': '06:00', 'fim': '14:00', 'dias': ['seg', 'ter', 'qua'],
                         'tolerancia_min': 15}
    assert [(x['hora'], x['area'], x['checklist']) for x in d['linhas']] == [
        ('06:00', f'Banheiro {SEGREDO}', 'Limpeza de banheiro — padrão Trino'),
        ('07:30', f'Banheiro {SEGREDO}', 'Limpeza de banheiro — padrão Trino')]
    assert len({x['item_id'] for x in d['linhas']}) == 1     # a mesma área: um item só
    assert [p['id'] for p in d['areas']][:2] == [cena['ponto'], cena['area']]
    assert d['vazias'] == 8                                   # as linhas em branco para digitar
    assert d['hoje'] == tempo.hoje().isoformat()
    assert d['links'] == {'avancado': f"/novo/rotas/{cena['rota']}"}
    assert d['escalados'] == []                               # "Ninguém escalado"
    # Quem pode ser escalado: a lista da regra (``pessoas_escalaveis``). A
    # cena não põe ninguém do posto em A; outros testes, no mesmo banco, põem.
    with app_module.app.app_context():
        from facilities.rotas import servico as rotas
        assert d['pessoas'] == [{'id': x.id, 'nome': x.name}
                                for x in rotas.pessoas_escalaveis(a)]


def test_novo_contrato_traz_os_dados_da_tela(app_module, cena):
    from app import Client, User, db
    from facilities.cadastros.models import Convite
    c = cena['gerente']
    a = cena['local']
    with app_module.app.app_context():
        # A equipe do local: quem está ativo e ligado a ele (pessoas de
        # outros testes podem estar), pelo nome.
        equipe = sorted(u.name for u in User.query.filter(
            User.clients.any(Client.id == a), User.is_active.is_(True),
            User.is_deleted.is_(False)))
        criado_em = _hora(db.session.get(Convite, cena['convite']).criado_em)
    assert 'Gerente Cadastros' in equipe

    d = fabrica.ler(c, f'{API}/novo-contrato')
    [cli] = d['clientes']
    assert (cli['id'], cli['nome'], cli['centro_custo'], cli['logo']) == (
        cena['cliente'], 'Grupo GL', 'GL', None)
    [loc] = cli['locais']
    # "3 QR · N pessoa(s), 1 com convite pendente" — a convidada é UMA das N
    # pessoas (a conta dela nasce com o convite), não uma a mais (estresse 3).
    do_contrato = _contrato_e_teste(app_module, a)
    andamento = loc.pop('andamento')
    assert loc == {'id': a, 'nome': LOCAL_A, **do_contrato}
    # A implantação: o que falta para concluir (a mesma lista da recusa). A
    # cena tem gerente no cliente e o gerente ligado à operação; falta escalar
    # alguém numa rota ativa.
    pendencias, implantacao = andamento.pop('pendencias'), andamento.pop('implantacao')
    assert [(p['chave'], p['falta']) for p in pendencias] == [
        ('escala', 'Ninguém está escalado numa rota ativa desta operação.')]
    assert implantacao == {'completa': False, 'concluida_em': None}
    # "pessoas" (contas e convites da operação) continua; "pessoas_na_equipe"
    # é o número da tela de Equipes (a fonte única da contagem).
    with app_module.app.app_context():
        from facilities.equipes.servico import contar_pessoas
        na_equipe = contar_pessoas([a]).get(a, 0)
    assert andamento == {
        'pontos': 3, 'entrada': False, 'rotas': 1, 'equipe': len(equipe), 'convites': 1,
        'contatos': 0, 'pessoas': len(equipe), 'pessoas_na_equipe': na_equipe}
    assert d['passos'] == {'atual': 1, 'local': None, 'cliente': None}
    assert d['pode_criar'] is True
    assert d['empresas'] == [{'id': cena['empresa'], 'nome': 'Trino Serviços'}]

    d = fabrica.ler(c, f"{API}/novo-contrato/cliente/{cena['cliente']}/local")
    # Os 27 estados (teste de estresse) — antes só os ativados.
    estados = d.pop('estados')
    assert len(estados) == 27 and {'id': cena['estado'], 'nome': 'Bahia'} in estados
    # O campo "Contrato" da operação nova: os contratos ativos do cliente; o
    # único vem escolhido.
    unico = {'id': do_contrato['contrato_id'], 'nome': 'Grupo GL', 'unico': True}
    assert d == {'cliente': {'id': cena['cliente'], 'nome': 'Grupo GL', 'logo': None},
                 'pode_logo': True, 'contratos': [unico], 'contrato_padrao_id': unico['id'],
                 'passos': {'atual': 2, 'local': None,
                            'cliente': {'id': cena['cliente'], 'nome': 'Grupo GL'}}}

    d = fabrica.ler(c, f'{API}/novo-contrato/{a}/estrutura')
    # O que a tela escreve de cada ponto: "QR 001 · Porta do banheiro".
    assert [(s['nome'], sorted((amb['nome'], [(p['numero'], p['nome'], p['entrada'])
                                             for p in amb['pontos']])
                               for amb in s['ambientes'])) for s in d['setores']] == [
        ('Administrativo', [('Banheiro masculino 2º andar', [(1, 'Porta do banheiro', False)])]),
        ('Geral', [(f'Banheiro {SEGREDO}', [(2, f'Banheiro {SEGREDO}', False)]),
                   ('Copa', [(3, 'Copa', False)])])]
    # "3 QR neste local, ainda sem o QR da entrada".
    assert d['andamento']['pontos'] == 3 and d['andamento']['entrada'] is False
    # A rotina dos locais tem tela nova; as etiquetas continuam no servidor.
    assert d['links'] == {'importar': f'/novo/rotas/locais/{a}/importar-plano',
                          'etiquetas': f'/cadastros/locais/{a}/etiquetas.pdf',
                          'etiquetas_previa': f'/novo/cadastros/locais/{a}/etiquetas',
                          'rotas': f'/novo/rotas/locais/{a}'}
    assert d['local'] == {'id': a, 'nome': LOCAL_A, **do_contrato}
    assert d['passos'] == {'atual': 3, 'local': {'id': a, 'nome': LOCAL_A},
                           'cliente': {'id': cena['cliente'], 'nome': 'Grupo GL'}}

    d = fabrica.ler(c, f'{API}/novo-contrato/{a}/equipe')
    # Quem o gerente pode convidar, na ordem da lista.
    assert d['perfis'] == [['pleno', 'Coordenador'], ['supervisor', 'Supervisor'],
                           ['encarregado', 'Encarregado'], ['asg', 'ASG'],
                           ['tecnico', 'Técnico de manutenção'],
                           ['cliente', 'Cliente (portal do cliente)']]
    # "Responde a": "Você (Gerente Cadastros)" e a equipe dele — só a
    # encarregada convidada, que a tela oferece apenas para o convite de ASG
    # (teste de estresse: o ASG pode responder a um encarregado).
    # Teste de estresse 4: a tela recebe o perfil de quem convida, para só
    # oferecer "Você" como superior a quem pode responder a esse perfil.
    assert d['eu'] == {'nome': 'Gerente Cadastros', 'e_admin': False, 'papel': 'gerente'}
    assert [(s['nome'], s['papel'], s['perfil'], s['pendente']) for s in d['superiores']] == [
        (f'Convidada {SEGREDO}', 'encarregado', 'Encarregado', True)]
    assert d['convites'] == [{'id': cena['convite'], 'nome': f'Convidada {SEGREDO}',
                              'perfil': 'Encarregado', 'situacao': 'pendente'}]
    assert [x['nome'] for x in d['equipe']] == equipe
    # Cada pessoa com os locais dela (teste 360, 26/12/2026): o gerente não
    # altera os próprios locais.
    [eu] = [x for x in d['equipe'] if x['nome'] == 'Gerente Cadastros']
    assert (eu['perfil'], eu['locais'], eu['locais_nomes'], eu['pode_alterar']) == (
        'Gerente', [a], [LOCAL_A], False)
    # Os locais do cliente deste local, dentro da carteira dele; os de outro
    # cliente iriam à parte (teste de estresse) — aqui não há nenhum.
    assert d['locais'] == [{'id': a, 'nome': LOCAL_A}]
    assert d['outros_locais'] == []
    assert d['clientes'] == [{'id': cena['cliente'], 'nome': 'Grupo GL'}]
    assert d['local'] == {'id': a, 'nome': LOCAL_A, 'cliente_id': cena['cliente'],
                          'cliente': 'Grupo GL', **do_contrato}
    # O que falta para concluir, com o caminho de cada item (o botão leva às
    # rotas desta operação).
    assert d['pendencias'] == [{
        'chave': 'escala', 'falta': 'Ninguém está escalado numa rota ativa desta operação.',
        'acao': 'Crie a rota e escale quem faz, nas rotas desta operação.',
        'link': f'/novo/centros/{a}?aba=rotas', 'rotulo_do_link': 'Abrir as rotas desta operação'}]
    assert d['passos']['atual'] == 4
    assert d['links'] == {'concluir': f'/novo/rotas/locais/{a}'}

    d = fabrica.ler(c, f'{API}/convites')
    # "Shopping Centro · convidado por Gerente Cadastros em dd/mm/aaaa hh:mm".
    [conv] = d['convites']
    assert conv['email'].startswith('conv.') and conv['email'].endswith('@trino.com')
    assert {k: v for k, v in conv.items() if k != 'email'} == {
        'id': cena['convite'], 'nome': f'Convidada {SEGREDO}', 'perfil': 'Encarregado',
        'situacao': 'pendente', 'onde': LOCAL_A, 'criado_por': 'Gerente Cadastros',
        'criado_em': criado_em}
    # O link do convite não está em leitura nenhuma (só na resposta do envio).
    assert '/convite/' not in json.dumps(d)


# ── Os envios: a ação, o recado e a recusa ────────────────────────────────

def test_empresas_clientes_e_estados_gravam_e_recusam(app_module, cena, auth_client):
    from app import db
    from facilities.cadastros.models import Contratante, Empresa, Estado
    c = auth_client
    # Cadastrar: o recado, o endereço de volta e o registro.
    j = fabrica.enviar(c, f'{API}/empresas', {'nome': 'Empresa Nova', 'cnpj': '1'})
    assert j == _ok('Empresa Empresa Nova cadastrada.', '/novo/cadastros/empresas')
    # Também em JSON (a API das telas aceita os dois corpos).
    r = c.post(f'{API}/empresas', json={'nome': 'Empresa Json', 'cnpj': '1'})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json() == _ok('Empresa Empresa Json cadastrada.', '/novo/cadastros/empresas')
    with app_module.app.app_context():
        nova, js = (Empresa.query.filter_by(nome=n).one() for n in ('Empresa Nova', 'Empresa Json'))
        assert (nova.cnpj, nova.is_active) == (js.cnpj, js.is_active) == ('1', True)
        eid = nova.id
    # A recusa: 400 com a frase.
    j = fabrica.enviar(c, f'{API}/empresas', {'nome': 'empresa nova'}, status=400)
    assert j == _recusa('Já existe uma empresa com este nome.', '/novo/cadastros/empresas')
    # Desativar e editar.
    j = fabrica.enviar(c, f'{API}/empresas/{eid}/ativo', {'ativo': '0'})
    assert j == _ok('Empresa desativada.', '/novo/cadastros/empresas')
    j = fabrica.enviar(c, f'{API}/empresas/{eid}', {'nome': 'Empresa Nova 2'})
    assert j == _ok('Empresa atualizada.', '/novo/cadastros/empresas')
    with app_module.app.app_context():
        e = db.session.get(Empresa, eid)
        assert (e.is_active, e.nome, e.cnpj) == (False, 'Empresa Nova 2', None)
        assert Empresa.query.filter(Empresa.nome.like('%mpresa nova')).count() == 0
    j = fabrica.enviar(c, f'{API}/empresas/{eid}/ativo', {'ativo': '1'})
    assert j == _ok('Empresa reativada.', '/novo/cadastros/empresas')

    # Cliente: com régua, prazos e o nome de quem fez (só o administrador).
    form = {'empresa_id': str(cena['empresa']), 'centro_custo': 'CC', 'regua_alta': '5',
            'prazo_sujo': '30', 'prazo_pedido_insumo_horas': '12', 'mostrar_nome_executor': '1',
            'gerente_id': str(cena['gerente_id'])}
    j = fabrica.enviar(c, f'{API}/clientes', {**form, 'nome': 'Cliente Novo'})
    assert j == _ok('Cliente Cliente Novo cadastrado. Agora ligue as operações dele em Operações.',
                    '/novo/cadastros/clientes')
    with app_module.app.app_context():
        y = Contratante.query.filter_by(nome='Cliente Novo').one()
        assert (y.empresa_id, y.centro_custo, y.gerente_id) == (
            cena['empresa'], 'CC', cena['gerente_id'])
        assert json.loads(y.prazos_chamado_json) == {'alta': 5}
        assert json.loads(y.prazos_ocorrencia_json) == {'sujo': 30}
        assert y.mostrar_nome_executor is True and y.prazo_pedido_insumo_horas == 12
        cid = y.id
    # …e é o que a tela dos clientes passa a mostrar.
    [na_tela] = [x for x in fabrica.ler(c, f'{API}/clientes')['clientes'] if x['id'] == cid]
    assert (na_tela['regua'], na_tela['prazos'], na_tela['prazo_pedido_insumo_horas'],
            na_tela['mostrar_nome_executor'], na_tela['gerente']) == (
        {'alta': 5}, {'sujo': 30}, 12, True, 'Gerente Cadastros')
    # Outro código: o centro de custo é de um cliente só (teste de estresse).
    ruim = {**form, 'nome': 'Cliente Ruim', 'centro_custo': 'CC-R', 'regua_alta': '99999'}
    j = fabrica.enviar(c, f'{API}/clientes', ruim, status=400)
    assert 'de 1 a 2160' in j['error'] and j == _recusa(j['error'], '/novo/cadastros/clientes')
    with app_module.app.app_context():
        assert Contratante.query.filter_by(nome='Cliente Ruim').count() == 0
    j = fabrica.enviar(c, f'{API}/clientes/{cid}/ativo', {'ativo': '0'})
    assert j == _ok('Cliente desativado.', '/novo/cadastros/clientes')
    j = fabrica.enviar(c, f'{API}/clientes/{cid}', {**form, 'nome': 'Cliente Novo'})
    assert j == _ok('Cliente atualizado.', '/novo/cadastros/clientes')
    with app_module.app.app_context():
        assert db.session.get(Contratante, cid).is_active is False

    # Estado: ativar e desativar; e a recusa com local ativo nele.
    with app_module.app.app_context():
        mg = Estado.query.filter_by(sigla='MG').one().id
    j = fabrica.enviar(c, f'{API}/estados/{mg}/ativo', {'ativo': '1'})
    assert j == _ok('Minas Gerais ativado.', '/novo/cadastros/estados')
    with app_module.app.app_context():
        assert db.session.get(Estado, mg).is_active
    j = fabrica.enviar(c, f'{API}/estados/{mg}/ativo', {'ativo': '0'})
    assert j == _ok('Minas Gerais desativado.', '/novo/cadastros/estados')
    j = fabrica.enviar(c, f"{API}/estados/{cena['estado']}/ativo", {'ativo': '0'}, status=400)
    assert j == _recusa('Bahia tem 1 operação ativa. Mude o estado delas antes de '
                        'desativar.', '/novo/cadastros/estados')
    with app_module.app.app_context():
        assert not db.session.get(Estado, mg).is_active and db.session.get(Estado, cena['estado']).is_active


def test_estrutura_do_local_grava_e_recusa(app_module, cena, auth_client):
    from app import db
    from facilities.cadastros.models import Ambiente, CadastroEvento, Equipamento, PontoInspecao, Setor
    c = auth_client
    a = cena['local']
    api, volta = f'{API}/locais/{a}', f'/novo/cadastros/locais/{a}'
    # Setor, ambiente, equipamento e ponto: o recado e o endereço de volta
    # (com os desativados à mostra, a volta continua mostrando).
    j = fabrica.enviar(c, api + '/setor', {'nome': 'Setor Novo', 'inativos': '1'})
    assert j == _ok('Setor "Setor Novo" cadastrado.', volta + '?inativos=1')
    with app_module.app.app_context():
        s2 = Setor.query.filter_by(client_id=a, nome='Setor Novo').one().id
    j = fabrica.enviar(c, api + '/ambiente', {'nome': 'Copa', 'setor_id': s2, 'descricao': 'x'})
    assert j == _ok('Ambiente "Copa" cadastrado.', volta)
    with app_module.app.app_context():
        amb = Ambiente.query.filter_by(setor_id=s2, nome='Copa').one()
        assert amb.descricao == 'x'
        a2 = amb.id
    j = fabrica.enviar(c, api + '/equipamento', {'nome': 'Geladeira', 'ambiente_id': a2,
                                                 'patrimonio': 'P1'})
    assert j == _ok('Equipamento "Geladeira" cadastrado.', volta)
    with app_module.app.app_context():
        eq = Equipamento.query.filter_by(ambiente_id=a2).one()
        assert (eq.nome, eq.patrimonio) == ('Geladeira', 'P1')
        e2 = eq.id
    j = fabrica.enviar(c, api + '/ponto', {'nome': 'Bancada', 'ambiente_id': a2,
                                           'equipamento_id': e2})
    assert j == _ok('Ponto "Bancada" cadastrado.', volta)
    # A recusa: o mesmo nome no mesmo ambiente.
    j = fabrica.enviar(c, api + '/ponto', {'nome': 'bancada', 'ambiente_id': a2}, status=400)
    assert j == _recusa('Já existe "Bancada" aqui.', volta)
    # O equipamento de outro ambiente é recusado.
    j = fabrica.enviar(c, api + '/ponto', {'nome': 'Pia', 'ambiente_id': a2,
                                           'equipamento_id': cena['equipamento']}, status=400)
    assert j == _recusa('O equipamento precisa estar no mesmo ambiente do ponto.', volta)
    with app_module.app.app_context():
        assert [p.nome for p in PontoInspecao.query.filter_by(ambiente_id=a2)] == ['Bancada']
    # Editar e desativar em cascata.
    j = fabrica.enviar(c, api + f'/ambiente/{a2}', {'nome': 'Copa 2', 'setor_id': s2})
    assert j == _ok('Ambiente atualizado.', volta)
    j = fabrica.enviar(c, api + f'/setor/{s2}/ativo', {'ativo': '0'})
    assert j == _ok('Setor desativado (com o que estava dentro dele).', volta)
    with app_module.app.app_context():
        p = PontoInspecao.query.filter_by(ambiente_id=a2).one()
        amb = db.session.get(Ambiente, a2)
        assert (db.session.get(Setor, s2).is_active, amb.is_active, amb.nome) == (False, False, 'Copa 2')
        assert (p.nome, p.is_active, p.equipamento_id) == ('Bancada', False, e2)
        assert db.session.get(Equipamento, e2).is_active is False

        def trilha(entidade, oid):
            return sorted(ev.acao for ev in CadastroEvento.query.filter_by(entidade=entidade,
                                                                           entidade_id=oid))
        assert trilha('setor', s2) == ['criado', 'desativado']
        assert trilha('ambiente', a2) == ['alterado', 'criado', 'desativado']
        assert trilha('equipamento', e2) == ['criado', 'desativado']
        assert trilha('ponto', p.id) == ['criado', 'desativado']
        # A estrutura que já estava lá não foi tocada.
        assert db.session.get(Setor, cena['setor']).is_active
        assert db.session.get(PontoInspecao, cena['ponto']).is_active
    # Entidade que não existe: 404.
    fabrica.enviar(c, api + '/xpto', {'nome': 'x'}, status=404)
    # De outro local: 404 (o item não é deste local).
    with app_module.app.app_context():
        outro = fabrica.local(LOCAL_B).id
    fabrica.enviar(c, f'{API}/locais/{outro}/ponto/{cena["ponto"]}', {'nome': 'x'}, status=404)
    with app_module.app.app_context():
        assert db.session.get(PontoInspecao, cena['ponto']).nome == 'Porta do banheiro'


def test_cadastro_simplificado_grava_e_recusa(app_module, cena):
    from app import Client, db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas.models import Rota, RotaEscala, RotaItem
    c = cena['gerente']
    sufixo = uuid.uuid4().hex[:6]
    ct = cena['cliente']
    api = f'{API}/centros'
    # O centro de custo novo: o recado e o destino (o centro novo).
    form = {'estado_id': str(cena['estado']), 'cost_center': 'X'}
    nome = f'CC Novo {sufixo}'
    j = fabrica.enviar(c, f'{api}/clientes/{ct}/centros', {**form, 'name': nome})
    with app_module.app.app_context():
        loc = Client.query.filter_by(name=nome).one()
        assert (loc.contratante_id, loc.estado_id, loc.cost_center, loc.responsible_user_id,
                loc.is_active) == (ct, cena['estado'], 'X', cena['gerente_id'], True)
        c2 = loc.id
    assert j == _ok(f'Operação "{nome}" criada. Agora cadastre as áreas.',
                    f'/novo/centros/{c2}')
    j = fabrica.enviar(c, f'{api}/clientes/{ct}/centros', {**form, 'name': nome}, status=400)
    assert j['error'].startswith(f'Já existe uma operação chamada "{nome}".')
    assert j == _recusa(j['error'], f'/novo/clientes/{ct}')
    with app_module.app.app_context():
        assert Client.query.filter_by(name=nome).count() == 1
    # As áreas (e a recusa do nome repetido, tudo ou nada).
    j = fabrica.enviar(c, f'{api}/{c2}/areas', {'areas': 'Banheiro 01\nRecepção'})
    assert j == _ok('2 áreas cadastradas, cada uma com o seu QR e o seu checklist.',
                    f'/novo/centros/{c2}')
    j = fabrica.enviar(c, f'{api}/{c2}/areas', {'areas': 'Vestiário\nbanheiro 01'}, status=400)
    assert j == _recusa('Já existe nesta operação: banheiro 01. Use outro nome (ex.: '
                        'Banheiro 01 — 2º andar).', f'/novo/centros/{c2}')
    with app_module.app.app_context():
        assert [(p.nome, p.checklist.nome if p.checklist else None)
                for p in PontoInspecao.query.filter_by(client_id=c2).order_by(PontoInspecao.id)] == [
            ('Banheiro 01', 'Limpeza de banheiro — padrão Trino'),
            ('Recepção', 'Limpeza de recepção e escritório — padrão Trino')]
        p2 = PontoInspecao.query.filter_by(client_id=c2).order_by(PontoInspecao.id).first()
        checklist, p2 = p2.checklist_id, p2.id
    # Trocar o checklist: a recusa com um checklist que não é do centro.
    j = fabrica.enviar(c, f'{api}/{c2}/areas/{p2}/checklist', {'checklist_id': '999999'},
                       status=400)
    assert j == _recusa('Escolha um checklist publicado desta operação ou um modelo '
                        'da biblioteca.',
                        f'/novo/centros/{c2}')
    # A área de outro centro (a de A) também não troca por aqui.
    j = fabrica.enviar(c, f"{api}/{c2}/areas/{cena['area']}/checklist",
                       {'checklist_id': str(checklist)}, status=400)
    assert j == _recusa('Esta área não é desta operação.', f'/novo/centros/{c2}')
    with app_module.app.app_context():
        assert db.session.get(PontoInspecao, p2).checklist_id == checklist
    # A posição do GPS: a recusa do raio e o recado de sucesso.
    pos = {'lat': '-12.97', 'lng': '-38.50', 'precisao': '10', 'raio': '10'}
    j = fabrica.enviar(c, f'{api}/{c2}/posicao', pos, status=400)
    assert j == _recusa('O raio vai de 50 a 5000 metros.', f'/novo/centros/{c2}')
    j = fabrica.enviar(c, f'{api}/{c2}/posicao', {**pos, 'raio': '400'})
    assert j == _ok(f'Posição de {nome} marcada. Leitura de QR a mais de 400 m daqui fica '
                    'marcada "fora do local" e avisa o supervisor.', f'/novo/centros/{c2}')
    with app_module.app.app_context():
        y = db.session.get(Client, c2)
        assert (float(y.latitude), float(y.longitude), y.raio_gps_m) == (-12.97, -38.5, 400)
        assert y.posicao_marcada_por == cena['gerente_id']
        marcada_em = _hora(y.posicao_marcada_em)
    d = fabrica.ler(c, f'{api}/{c2}')
    assert (d['raio'], d['local']['marcada'], d['local']['marcada_em']) == (400, True, marcada_em)
    # A rota: os dias em lista (as caixas de marcar), também em JSON.
    rota = {'nome': 'Banheiros', 'turno': '1º Turno', 'hora_inicio': '06:00', 'hora_fim': '14:00',
            'dias_semana': ['1', '3', '5']}
    r = c.post(f'{api}/{c2}/rotas', json=rota)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    j = r.get_json()
    with app_module.app.app_context():
        r2 = Rota.query.filter_by(client_id=c2).one()
        assert (r2.nome, r2.dias_semana, r2.hora_inicio.strftime('%H:%M'), r2.turno) == (
            'Banheiros', '135', '06:00', '1º Turno')
        r2 = r2.id
    assert j == _ok('Rota "Banheiros" criada. Agora digite os horários e as áreas.',
                    f'/novo/centros/{c2}/rotas/{r2}')
    volta = f'/novo/centros/{c2}/rotas/{r2}'
    # As linhas: o recado (e o da agenda refeita, se houver).
    j = fabrica.enviar(c, f'{api}/{c2}/rotas/{r2}/linhas',
                       {'hora': ['06:00', '', '08:00'], 'area': [str(p2), '', str(p2)]})
    assert j['recados'][0] == {'tipo': 'success', 'texto': '2 horários incluídos na rota.'}
    assert j['destino'] == volta
    j = fabrica.enviar(c, f'{api}/{c2}/rotas/{r2}/linhas', {'hora': ['25:00'], 'area': [str(p2)]},
                       status=400)
    assert j == _recusa('Linha 1: escreva o horário (ex.: 06:00).', volta)
    with app_module.app.app_context():
        i2 = RotaItem.query.filter_by(rota_id=r2, is_active=True).one()
        assert (i2.ponto_id, i2.horarios) == (p2, '06:00, 08:00')
        i2 = i2.id
    j = fabrica.enviar(c, f'{api}/{c2}/rotas/{r2}/linhas/{i2}/remover', {'hora': '06:00'})
    assert j['recados'][0] == {
        'tipo': 'success',
        'texto': 'Horário tirado da rota (o que já foi feito continua no histórico).'}
    assert j['destino'] == volta
    with app_module.app.app_context():
        assert db.session.get(RotaItem, i2).horarios == '08:00'
    # Escalar: a pessoa da equipe do centro.
    with app_module.app.app_context():
        enc = fabrica.pessoa(app_module, f'cad.enc.{sufixo}@trino.com', 'encarregado', locais=[c2],
                             nome='Encarregada Rota')
    esc = {'user_id': str(enc), 'data_inicio': '2026-11-01'}
    j = fabrica.enviar(c, f'{api}/{c2}/rotas/{r2}/escala', esc)
    assert j['recados'][0] == {'tipo': 'success', 'texto': 'Encarregada Rota faz esta rota.'}
    assert j['destino'] == volta
    with app_module.app.app_context():
        e2 = RotaEscala.query.filter_by(rota_id=r2).one()
        # Sem escolher os dias, a escala fica com os da rota.
        assert (e2.dias_semana, e2.user_id, e2.data_inicio) == ('135', enc, date(2026, 11, 1))
    assert fabrica.ler(c, f'{api}/{c2}/rotas/{r2}')['escalados'] == [
        {'nome': 'Encarregada Rota', 'desde': '01/11/2026'}]
    # Quem não é do centro não entra na escala.
    j = fabrica.enviar(c, f'{api}/{c2}/rotas/{r2}/escala',
                       {'user_id': str(cena['gerente_id']), 'data_inicio': '2026-11-01'},
                       status=400)
    assert j == _recusa('Escolha uma pessoa ativa desta operação (encarregado, ASG, técnico '
                        'ou supervisor).', volta)
    # A rota de outro centro (a de A): 404.
    fabrica.enviar(c, f"{api}/{c2}/rotas/{cena['rota']}/escala", esc, status=404)
    with app_module.app.app_context():
        assert RotaEscala.query.filter_by(rota_id=cena['rota']).count() == 0
        assert RotaEscala.query.filter_by(rota_id=r2).count() == 1


def test_novo_contrato_grava_e_recusa(app_module, cena):
    from app import Client, db
    from facilities.cadastros.models import Contratante, Convite, PontoInspecao
    c = cena['gerente']
    a = cena['local']
    sufixo = uuid.uuid4().hex[:6]
    api = f'{API}/novo-contrato'
    # Passo 1: o cliente com a logo (o arquivo vai pela mesma ação).
    j = fabrica.enviar(c, f'{api}/cliente', content_type='multipart/form-data', dados={
        'nome': f'Cli Novo {sufixo}', 'empresa_id': str(cena['empresa']),
        'logo': (io.BytesIO(_png()), 'l.png')})
    with app_module.app.app_context():
        y = Contratante.query.filter_by(nome=f'Cli Novo {sufixo}').one()
        # Quem cadastra vira o gerente do cliente.
        assert y.gerente_id == cena['gerente_id'] and y.logo_key.endswith('.png')
        k2, logo = y.id, y.logo_key
    volta = f'/novo/novo-contrato/cliente/{k2}/local'
    assert j == _ok(f'Cliente Cli Novo {sufixo} cadastrado. Agora a primeira operação dele.', volta)
    # A logo aparece no passo seguinte e abre (o arquivo continua no servidor).
    d = fabrica.ler(c, f'{api}/cliente/{k2}/local')
    assert d['cliente']['logo'] == f'/cadastros/clientes/{k2}/logo.png'
    r = c.get(d['cliente']['logo'])
    assert r.status_code == 200 and r.mimetype == 'image/png'
    # A logo que não é imagem: a recusa, e a que estava fica.
    j = fabrica.enviar(c, f'{api}/cliente/{k2}/logo', content_type='multipart/form-data',
                       dados={'logo': (io.BytesIO(b'nao e imagem'), 'l.png')}, status=400)
    assert j == _recusa('Não foi possível abrir esta imagem. Envie a logo em PNG ou JPG.', volta)
    j = fabrica.enviar(c, f'{api}/cliente/{k2}/logo', status=400)
    assert j == _recusa('Escolha o arquivo da logo.', volta)
    with app_module.app.app_context():
        assert db.session.get(Contratante, k2).logo_key == logo
    j = fabrica.enviar(c, f'{api}/cliente/{k2}/logo', content_type='multipart/form-data',
                       dados={'logo': (io.BytesIO(_png(80)), 'l.png')})
    assert j == _ok('Logo salva. Ela já sai nas etiquetas de QR deste cliente.', volta)
    # Passo 2: o local.
    form = {'estado_id': str(cena['estado'])}
    j = fabrica.enviar(c, f'{api}/cliente/{k2}/local', {**form, 'name': f'L Novo {sufixo}'})
    with app_module.app.app_context():
        loc = Client.query.filter_by(name=f'L Novo {sufixo}').one()
        assert (loc.contratante_id, loc.estado_id, loc.responsible_user_id) == (
            k2, cena['estado'], cena['gerente_id'])
        l2 = loc.id
    assert j == _ok(f'Operação L Novo {sufixo} cadastrada. Agora a estrutura: onde ficam os QR.',
                    f'/novo/novo-contrato/{l2}/estrutura')
    j = fabrica.enviar(c, f'{api}/cliente/{k2}/local', {'name': f'L Sem {sufixo}'}, status=400)
    assert j == _recusa('Escolha o estado da operação.', volta)
    with app_module.app.app_context():
        assert Client.query.filter_by(name=f'L Sem {sufixo}').count() == 0
    # Passo 3: a estrutura rápida, com a entrada.
    est = {'setor_nome': 'Administrativo', 'ambiente_nome': 'Recepção', 'pontos': 'Porta\nBalcão',
           'entrada': '1'}
    j = fabrica.enviar(c, f'{api}/{l2}/estrutura', est)
    assert j == _ok('Recepção: 2 pontos com QR cadastrados.',
                    f'/novo/novo-contrato/{l2}/estrutura')
    j = fabrica.enviar(c, f'{api}/{l2}/estrutura', est, status=400)
    assert j == _recusa('Já existe "Recepção" aqui.', f'/novo/novo-contrato/{l2}/estrutura')
    with app_module.app.app_context():
        assert [(p.nome, p.entrada_do_local, p.ambiente.nome, p.ambiente.setor.nome)
                for p in PontoInspecao.query.filter_by(client_id=l2).order_by(PontoInspecao.id)] == [
            ('Porta', True, 'Recepção', 'Administrativo'),
            ('Balcão', False, 'Recepção', 'Administrativo')]
    assert fabrica.ler(c, f'{api}/{l2}/estrutura')['andamento']['entrada'] is True
    # Passo 4: o convite. A resposta é a página "Convite pronto": o link só
    # aparece aqui, e não fica guardado.
    conv = {'nome': 'Joana', 'telefone': '71 98888-7777', 'role': 'encarregado',
            'locais': [str(a), str(l2)], 'email': f'Joana.N.{sufixo}@trino.com'}
    r = c.post(f'{api}/{l2}/equipe', data=conv)
    j = r.get_json()
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store', j
    assert j['convite'] == {'nome': 'Joana', 'email': f'joana.n.{sufixo}@trino.com'}
    assert j['perfil'] == 'Encarregado'
    # "Joana · Encarregado · <os locais>".
    assert sorted(j['locais']) == sorted([LOCAL_A, f'L Novo {sufixo}'])
    assert j['enviado'] is None                          # sem servidor de e-mail
    link = re.fullmatch(r'http://localhost/convite/([A-Za-z0-9_-]{30,})', j['link'])
    assert link, j['link']
    assert j['whatsapp'].startswith('https://wa.me/5571988887777?text=')
    assert j['email'].startswith(f'mailto:joana.n.{sufixo}@trino.com?subject=')
    assert j['local'] == {'id': l2, 'nome': f'L Novo {sufixo}'}
    assert j['passos'] == {'atual': 4, 'local': {'id': l2, 'nome': f'L Novo {sufixo}'},
                           'cliente': {'id': k2, 'nome': f'Cli Novo {sufixo}'}}
    assert 'recados' not in j and 'destino' not in j
    # O link abre a página pública do aceite, que continua no servidor.
    publico = app_module.app.test_client()
    assert 'Joana' in publico.get(f'/convite/{link.group(1)}').get_data(as_text=True)
    with app_module.app.app_context():
        y = Convite.query.filter_by(email=f'joana.n.{sufixo}@trino.com').one()
        assert (y.role, y.superior_id, sorted(json.loads(y.locais_json)), y.telefone) == (
            'encarregado', cena['gerente_id'], sorted([a, l2]), '5571988887777')
        assert link.group(1) not in (y.token_hash or '')         # só o hash no banco
        cy = y.id
    # A recusa do convite: 400 com a frase, e nada gravado.
    j = fabrica.enviar(c, f'{api}/{l2}/equipe', {**conv, 'email': 'sem-arroba'}, status=400)
    assert j == {'error': 'Informe um e-mail válido: é com ele que a pessoa vai entrar.'}
    with app_module.app.app_context():
        assert Convite.query.filter_by(email='sem-arroba').count() == 0
    # Os convites: link novo (a mesma página, sem os passos) e cancelar.
    r = c.post(f'{API}/convites/{cy}/novo-link')
    j = r.get_json()
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store', j
    assert j['local'] is None and j['passos'] is None
    novo = re.fullmatch(r'http://localhost/convite/([A-Za-z0-9_-]{30,})', j['link'])
    assert novo and novo.group(1) != link.group(1)
    # O link antigo deixa de valer; o novo abre.
    assert publico.get(f'/convite/{link.group(1)}').status_code == 404
    assert publico.get(f'/convite/{novo.group(1)}').status_code == 200
    j = fabrica.enviar(c, f'{API}/convites/{cy}/cancelar')
    assert j == _ok('Convite de Joana cancelado: o link não abre mais.', '/novo/convites')
    assert publico.get(f'/convite/{novo.group(1)}').status_code == 404
    j = fabrica.enviar(c, f'{API}/convites/{cy}/cancelar', status=400)
    assert j == _recusa('Este convite já não está aberto.', '/novo/convites')
    with app_module.app.app_context():
        assert db.session.get(Convite, cy).cancelado_em
        assert db.session.get(Convite, cena['convite']).situacao() == 'pendente'


def test_quem_e_de_outro_local_nao_ve_nem_altera_a(app_module, cena):
    """O coordenador de B (e o gerente sem o cliente de A) não abre nada de
    A pelas telas novas, nem envia para A."""
    from app import db
    from facilities.cadastros.models import Setor
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'cad.plenob@trino.com', 'pleno', locais=[LOCAL_B])
    c = fabrica.entrar(app_module, 'cad.plenob@trino.com')
    a = cena['local']
    for url in (f'/api/v1/cadastros/locais/{a}', f'/api/v1/cadastros/locais/{a}/trilha',
                f'/api/v1/cadastros/centros/{a}', f"/api/v1/cadastros/centros/{a}/rotas/{cena['rota']}",
                f"/api/v1/cadastros/centros/clientes/{cena['cliente']}",
                f'/api/v1/cadastros/novo-contrato/{a}/estrutura', f'/api/v1/cadastros/novo-contrato/{a}/equipe',
                f"/api/v1/cadastros/novo-contrato/cliente/{cena['cliente']}/local"):
        r = c.get(url)
        assert r.status_code in (403, 404) and r.is_json and SEGREDO not in r.get_data(as_text=True), url
    for url, dados in ((f'/api/v1/cadastros/locais/{a}/setor/{cena["setor"]}/ativo', {'ativo': '0'}),
                       (f'/api/v1/cadastros/centros/{a}/areas', {'areas': 'Invasão'}),
                       (f'/api/v1/cadastros/novo-contrato/{a}/estrutura', {'ambiente_nome': 'Invasão',
                                                                           'setor_nome': 'Invasão'}),
                       (f"/api/v1/cadastros/convites/{cena['convite']}/novo-link", {})):
        r = c.post(url, data=dados)
        assert r.status_code in (403, 404) and r.is_json, url
    d = c.get('/api/v1/cadastros/inicio').get_json()
    assert a not in [x['id'] for x in d['locais']]
    assert c.get('/api/v1/cadastros/convites').get_json()['convites'] == []
    with app_module.app.app_context():
        assert db.session.get(Setor, cena['setor']).is_active
        assert not Setor.query.filter_by(nome='Invasão').count()


def test_dentro_das_telas_novas_os_links_sao_os_novos(app_module, cena, auth_client):
    """O endereço de volta é o da tela nova, e o menu leva às telas novas; os
    arquivos (as etiquetas) continuam no endereço do servidor."""
    c = auth_client
    j = fabrica.enviar(c, f"{API}/locais/{cena['local']}/setor", {'nome': 'Setor Links'})
    assert j['destino'] == f"/novo/cadastros/locais/{cena['local']}"
    r = c.get(f"/cadastros/locais/{cena['local']}")
    assert r.status_code == 302 and r.headers['Location'] == j['destino']
    menu = [i['url'] for g in fabrica.ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert {'/novo/cadastros/', '/novo/cadastros/empresas', '/novo/cadastros/clientes',
            '/novo/cadastros/estados', '/novo/clientes', '/novo/novo-contrato',
            '/novo/convites'} <= set(menu)
    assert all(u.startswith('/novo/') for u in menu), menu
    from facilities.telas.cadastros import nova
    with app_module.app.test_request_context():
        assert nova('/cadastros/locais/1/etiquetas.pdf') == '/cadastros/locais/1/etiquetas.pdf'
        assert nova('/cadastros/clientes/1/logo.png') == '/cadastros/clientes/1/logo.png'
        assert nova('/rotas/locais/1') == '/novo/rotas/locais/1'      # Fase 3b
        assert nova('/convites') == '/novo/convites'
        assert nova('/cadastros/locais/1?inativos=1') == '/novo/cadastros/locais/1?inativos=1'


def test_o_limite_de_convites_por_hora(app_module):
    """60 convites por hora, num contador só: o limite compartilhado (com
    escopo) na rota da tela. O envio do formulário antigo saiu com a tela
    (Fase 6b.2): não há segunda rota de convidar com contador próprio, que
    levaria a gestão a 120 por hora."""
    from facilities.cadastros import novo_contrato
    from facilities.extensions import limiter
    grupos = {k.rsplit('.', 1)[-1]: list(v) for k, v in limiter.limit_manager._decorated_limits.items()}
    assert [(g.limit_provider, g.shared, g.scope) for g in grupos['api_montagem_convidar']] == \
        [('60 per hour', True, 'montagem-convidar')]
    assert (novo_contrato.LIMITE_DE_CONVITES, novo_contrato.ESCOPO_DO_LIMITE_DE_CONVITES) == \
        ('60 per hour', 'montagem-convidar')
    assert 'convidar' not in grupos
    # Só um endereço recebe o envio do convite: o da API.
    que_convidam = [(r.rule, r.endpoint) for r in app_module.app.url_map.iter_rules()
                    if 'POST' in r.methods and r.rule.endswith('/equipe')
                    and 'novo-contrato' in r.rule]
    assert que_convidam == [('/api/v1/cadastros/novo-contrato/<int:cid>/equipe',
                             'api_v1.api_montagem_convidar')]


def test_limite_das_telas_e_sempre_compartilhado_por_escopo():
    """Toda rota das telas (``facilities.telas``) com limite do Flask-Limiter
    usa ``shared_limit`` com escopo nomeado, nunca um ``limit`` próprio: outra
    porta para a mesma ação divide o contador em vez de abrir um teto novo. E
    quem divide um escopo tem o mesmo teto."""
    from facilities.extensions import limiter
    marcados = limiter.limit_manager._decorated_limits
    novas = {k: list(v) for k, v in marcados.items() if k.startswith('facilities.telas.')}
    assert novas, 'a varredura não achou rota nenhuma'
    for rota, limites in novas.items():
        for g in limites:
            assert g.shared and g.scope, (rota, g.limit_provider, g.scope)
    tetos = {}
    for rota, limites in marcados.items():
        for g in limites:
            if g.shared:
                tetos.setdefault(g.scope, set()).add(g.limit_provider)
    assert all(len(t) == 1 for t in tetos.values()), tetos
    assert tetos['montagem-convidar'] == {'60 per hour'}
