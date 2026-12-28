"""Os endereços antigos depois da saída das telas antigas (Fase 6b.2): as
telas do sistema são as de React (``/novo``) e o endereço antigo só leva à
nova.

* o inventário: toda rota de leitura do sistema é um endereço antigo que leva
  à tela nova, uma tela que continua no servidor (com o motivo) ou não é tela
  (arquivo, dado, infraestrutura) — nada fica sem decisão;
* atrás do endereço antigo não há tela: é só o redirecionamento (302, com os
  mesmos parâmetros e a mesma busca), e o envio do formulário antigo não
  existe mais (a regra atende pela ``/api/v1``);
* cada endereço antigo tem a rota no servidor (``/novo/...``) e no React
  (``frontend/src/App.tsx``), no mesmo endereço;
* o que não é tela (o PDF, o arquivo, o dado) fica onde está; o login, a
  segunda etapa do login, o aceite do convite, as páginas de erro, o QR
  público e a página de instalar continuam no servidor;
* o menu, o sino, a marca, a conta, o depois do login e as travas da sessão
  apontam para ``/novo`` — e as travas abrem só o que já abriam;
* não há mais chave para voltar: desfazer é reverter o PR da 6b.2.
"""
import os
import re

import pytest

from facilities import telas
from facilities.telas import estreia as est
from tests import fabrica
from tests.conftest import ADMIN_EMAIL, CONTRATOS_SEMEADOS, TEST_ADMIN_PASSWORD

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SENHA = fabrica.SENHA

# O que responde a um GET e NÃO é tela: arquivos, dados (JSON) e a
# infraestrutura do aplicativo. Nunca são levados a ``/novo``.
NAO_E_TELA = {
    # Infraestrutura.
    'static', 'core.healthz', 'core.readyz', 'app_instalavel.manifesto',
    'app_instalavel.service_worker', 'app_instalavel.sessao', 'app_instalavel.versao',
    'campo.manifesto',
    # Arquivos: PDF, Excel, fotos, logo, POP/FIT.
    'cadastros.etiquetas', 'cadastros.etiqueta_do_ponto', 'montagem.logo',
    'chamados.baixar_anexo',
    'diario_operacional.baixar_anexo', 'materiais.foto', 'visitas.foto',
    'portal.documento', 'portal.foto_aviso', 'portal.foto_chamado', 'portal.foto_checklist', 'portal.foto_visita',
    'portal.relatorio_arquivo', 'relatorios.baixar', 'relatorios.baixar_sla', 'rotas.documento', 'rotas.foto',
    'paineis.baixar_prejuizo',
    'rotas.referencia', 'publico.foto_da_ocorrencia',
    # Dados (JSON) das telas e da integração.
    'diario_operacional.listar_tarefas_turno', 'publico.presenca_agora', 'publico.push_chave',
    'rotas.api_materiais', 'rotas.api_turno',
    'integracao_api.aderencia', 'integracao_api.chamados', 'integracao_api.locais',
    'integracao_api.nao_conformidades', 'integracao_api.nota', 'integracao_api.visitas',
}


def _pessoa(app_module, email, papel='encarregado', **extra):
    with app_module.app.app_context():
        return fabrica.pessoa(app_module, email, papel, **extra)


def _regras_de_leitura(app):
    return [r for r in app.url_map.iter_rules() if 'GET' in r.methods]


# ── O inventário ──────────────────────────────────────────────────────────

def test_toda_rota_de_leitura_tem_destino_decidido(app_module):
    """Rota de leitura que nascer entra numa das listas de caso pensado:
    endereço antigo (só leva à tela nova), tela que continua no servidor (com
    o motivo) ou não é tela."""
    app = app_module.app
    antigas = {r.endpoint for r in _regras_de_leitura(app)
               if not r.endpoint.startswith(('telas.', 'api_v1.'))}
    decididas = est.COM_TELA_NOVA | set(est.SEM_TELA_NOVA) | NAO_E_TELA
    assert antigas - decididas == set(), 'rota de leitura sem decisão'
    # E nenhuma lista cita rota que não existe mais, nem a mesma rota duas vezes.
    assert decididas - antigas == set()
    assert not est.COM_TELA_NOVA & set(est.SEM_TELA_NOVA)
    assert not (est.COM_TELA_NOVA | set(est.SEM_TELA_NOVA)) & NAO_E_TELA
    assert all(motivo.strip() for motivo in est.SEM_TELA_NOVA.values())


def _generico(caminho):
    """``/rotas/locais/<int:cid>/dia`` e ``/rotas/locais/:id/dia`` → o mesmo."""
    caminho = re.sub(r'<[^>]+>|:\w+', ':x', caminho)
    return caminho.rstrip('/') or '/'


def test_cada_tela_antiga_com_tela_nova_tem_a_rota_no_servidor_e_no_react(app_module):
    app = app_module.app
    with open(os.path.join(RAIZ, 'frontend', 'src', 'App.tsx'), encoding='utf-8') as f:
        do_react = {_generico(p) for p in re.findall(r'<Route path="([^"*]+)"', f.read())}
    do_servidor = {_generico(r.rule) for r in _regras_de_leitura(app)
                   if r.endpoint.startswith('telas.') and r.endpoint != 'telas.casca'}
    # O aplicativo de campo (o início, o turno e o leitor) sai pela rota
    # geral ``/novo/<caminho>``: a casca é a mesma e a porta é a da API.
    pela_rota_geral = {'/novo/app', '/novo/app/turno', '/novo/app/ler-qr'}
    for regra in _regras_de_leitura(app):
        if regra.endpoint not in est.COM_TELA_NOVA:
            continue
        antiga = _generico(regra.rule)
        nova = _generico('/novo' + regra.rule)
        assert antiga in do_react, f'{regra.endpoint}: sem rota no React para {regra.rule}'
        assert nova in do_servidor | pela_rota_geral, f'{regra.endpoint}: sem /novo{regra.rule}'


# ── As telas antigas levam às novas ───────────────────────────────────────

# (o endereço antigo pedido, o endereço novo esperado)
REDIRECIONAMENTOS = [
    ('/', '/novo/'),
    ('/avisos', '/novo/avisos'),
    ('/conta/seguranca', '/novo/conta/seguranca'),
    ('/trocar-senha', '/novo/trocar-senha'),
    ('/admin/usuarios', '/novo/admin/usuarios'),
    ('/admin/contratos', '/novo/admin/contratos'),
    ('/admin/integracao/', '/novo/admin/integracao/'),
    # O aplicativo de campo: o início sem a barra final (a cópia do aparelho).
    ('/app/', '/novo/app'),
    ('/app/?origem=app', '/novo/app?origem=app'),
    ('/app/ler-qr', '/novo/app/ler-qr'),
    ('/app/turno', '/novo/app/turno'),
    ('/app/turno?local=7', '/novo/app/turno?local=7'),
    ('/app/turno?ponto=ABC123&lat=-12.9&lng=-38.5', '/novo/app/turno?ponto=ABC123&lat=-12.9&lng=-38.5'),
    ('/app/equipe?data=2026-11-03', '/novo/app/equipe?data=2026-11-03'),
    ('/app/materiais', '/novo/app/materiais'),
    ('/app/visitas', '/novo/app/visitas'),
    ('/app/visitas/9', '/novo/app/visitas/9'),
    # Os cadastros.
    ('/cadastros/', '/novo/cadastros/'),
    ('/cadastros/empresas', '/novo/cadastros/empresas'),
    ('/cadastros/clientes', '/novo/cadastros/clientes'),
    ('/cadastros/estados', '/novo/cadastros/estados'),
    ('/cadastros/trilha', '/novo/cadastros/trilha'),
    ('/cadastros/locais/3?inativos=1', '/novo/cadastros/locais/3?inativos=1'),
    ('/cadastros/locais/3/trilha', '/novo/cadastros/locais/3/trilha'),
    ('/clientes', '/novo/clientes'),
    ('/clientes/4', '/novo/clientes/4'),
    ('/centros/5?aba=rotas', '/novo/centros/5?aba=rotas'),
    ('/centros/5/rotas/6', '/novo/centros/5/rotas/6'),
    ('/novo-contrato', '/novo/novo-contrato'),
    ('/novo-contrato/cliente/4/local', '/novo/novo-contrato/cliente/4/local'),
    ('/novo-contrato/3/estrutura', '/novo/novo-contrato/3/estrutura'),
    ('/novo-contrato/3/equipe', '/novo/novo-contrato/3/equipe'),
    ('/convites', '/novo/convites'),
    # A rotina dos locais.
    ('/rotas/', '/novo/rotas/'),
    ('/rotas/8', '/novo/rotas/8'),
    ('/rotas/biblioteca', '/novo/rotas/biblioteca'),
    ('/rotas/biblioteca/rotas/nova', '/novo/rotas/biblioteca/rotas/nova'),
    ('/rotas/biblioteca/rotas/2', '/novo/rotas/biblioteca/rotas/2'),
    ('/rotas/locais/3', '/novo/rotas/locais/3'),
    ('/rotas/ao-vivo?cliente=1&local=3&turno=1%C2%BA+Turno',
     '/novo/rotas/ao-vivo?cliente=1&local=3&turno=1%C2%BA+Turno'),
    ('/rotas/locais/3/dia?data=2026-11-03', '/novo/rotas/locais/3/dia?data=2026-11-03'),
    ('/rotas/locais/3/feriados?ano=2027', '/novo/rotas/locais/3/feriados?ano=2027'),
    ('/rotas/locais/3/importar-plano', '/novo/rotas/locais/3/importar-plano'),
    ('/rotas/locais/3/rota-pronta?modelo=2', '/novo/rotas/locais/3/rota-pronta?modelo=2'),
    ('/rotas/modelos/7', '/novo/rotas/modelos/7'),
    ('/rotas/execucoes/11', '/novo/rotas/execucoes/11'),
    # Os chamados, as demandas, a preventiva.
    ('/chamados/', '/novo/chamados/'),
    ('/chamados/?status=aberto&q=porta%20da%20doca', '/novo/chamados/?status=aberto&q=porta%20da%20doca'),
    ('/chamados/novo?client_id=3', '/novo/chamados/novo?client_id=3'),
    ('/chamados/12', '/novo/chamados/12'),
    ('/demandas/?situacao=atrasada&tipo=chamado', '/novo/demandas/?situacao=atrasada&tipo=chamado'),
    ('/preventiva/locais/3', '/novo/preventiva/locais/3'),
    # A equipe, as visitas e os materiais do local.
    ('/equipes/locais/3', '/novo/equipes/locais/3'),
    ('/equipes/locais/3/mes?m=2026-10', '/novo/equipes/locais/3/mes?m=2026-10'),
    ('/visitas/locais/3', '/novo/visitas/locais/3'),
    ('/materiais/', '/novo/materiais/'),
    ('/materiais/custo?de=2026-10-01&ate=2026-10-31', '/novo/materiais/custo?de=2026-10-01&ate=2026-10-31'),
    ('/materiais/pedidos', '/novo/materiais/pedidos'),
    ('/materiais/locais/3', '/novo/materiais/locais/3'),
    ('/materiais/locais/3/mes', '/novo/materiais/locais/3/mes'),
    # O painel e os relatórios.
    ('/painel?de=2026-10-01&ate=2026-10-31', '/novo/painel?de=2026-10-01&ate=2026-10-31'),
    ('/painel/prejuizo?local=3', '/novo/painel/prejuizo?local=3'),
    ('/relatorios/?mes=2026-10', '/novo/relatorios/?mes=2026-10'),
    ('/relatorios/cliente/3/2026-10', '/novo/relatorios/cliente/3/2026-10'),
    # A passagem de turno.
    ('/passagem-de-turno/', '/novo/passagem-de-turno/'),
    ('/passagem-de-turno/?client_id=3&de=2026-10-01', '/novo/passagem-de-turno/?client_id=3&de=2026-10-01'),
    ('/passagem-de-turno/relatorio-mensal?client_id=3&mes=10&ano=2026',
     '/novo/passagem-de-turno/relatorio-mensal?client_id=3&mes=10&ano=2026'),
    ('/passagem-de-turno/configuracao?client_id=3&editar=2',
     '/novo/passagem-de-turno/configuracao?client_id=3&editar=2'),
    ('/passagem-de-turno/turno?client_id=3', '/novo/passagem-de-turno/turno?client_id=3'),
    ('/passagem-de-turno/turno/15', '/novo/passagem-de-turno/turno/15'),
    # O portal do cliente e as cobranças vistas pela equipe.
    ('/cliente/', '/novo/cliente/'),
    ('/cliente/?de=2026-10-01&ate=2026-10-31', '/novo/cliente/?de=2026-10-01&ate=2026-10-31'),
    ('/cliente/locais/3', '/novo/cliente/locais/3'),
    ('/cliente/chamados/12', '/novo/cliente/chamados/12'),
    ('/cliente/relatorios', '/novo/cliente/relatorios'),
    ('/cliente/relatorios/3/2026-10', '/novo/cliente/relatorios/3/2026-10'),
    ('/cliente/cobrancas?aba=qr', '/novo/cliente/cobrancas?aba=qr'),
    ('/cliente/cobrancas/5', '/novo/cliente/cobrancas/5'),
    ('/cobrancas/', '/novo/cobrancas/'),
    ('/cobrancas/5', '/novo/cobrancas/5'),
]


def test_a_lista_de_redirecionamentos_cobre_todas_as_telas_com_tela_nova(app_module):
    adaptador = app_module.app.url_map.bind('localhost')
    cobertas = {adaptador.match(antiga.split('?')[0], method='GET')[0]
                for antiga, _ in REDIRECIONAMENTOS}
    assert cobertas == est.COM_TELA_NOVA


def test_atras_do_endereco_antigo_nao_ha_tela(app_module):
    """Cada endereço antigo é só o redirecionamento: a mesma função para
    todos, só de leitura, e nenhum modelo de tela por trás."""
    app = app_module.app
    regras = {}
    for regra in app.url_map.iter_rules():
        if regra.endpoint in est.COM_TELA_NOVA:
            regras.setdefault(regra.endpoint, []).append(regra)
    assert set(regras) == est.COM_TELA_NOVA
    assert {(e, r.rule) for e, rs in regras.items() for r in rs
            if e != 'diario_operacional.relatorio_mensal'} == set(est.ANTIGAS)
    for endpoint, lista in regras.items():
        for regra in lista:
            assert regra.methods - {'HEAD', 'OPTIONS'} == {'GET'}, (endpoint, regra.methods)
        if endpoint != 'diario_operacional.relatorio_mensal':     # o PDF do mês sai dela
            assert app.view_functions[endpoint] is est.leva_a_nova, endpoint


# Os modelos de tela (Jinja) que restam: a casca das telas novas, as telas
# que continuam no servidor e a moldura delas. Modelo novo entra aqui com o
# motivo — tela nova do sistema é em React.
MODELOS_QUE_RESTAM = {
    'telas/casca.html',                       # a casca das telas novas
    'base.html', '_menu.html', 'core/_porta.html',     # a moldura das telas do servidor
    'core/login.html', 'core/login_codigo.html',       # o login e a segunda etapa
    'core/convite_aceitar.html',              # o aceite do convite
    'core/erro.html', 'core/erro_banco.html',          # as páginas de erro
    'cadastros/ponto.html',                   # a ficha do ponto (o QR, para a gestão)
    'publico/_base.html', 'publico/ocorrencia.html', 'publico/acompanhar.html',
    'publico/elogio.html', 'publico/elogio_obrigado.html',        # o QR público
    'campo/base_app.html', 'campo/instalar.html',      # instalar o aplicativo
    # O nome e o ícone do aplicativo instalado (iPhone e Android), um só para
    # a moldura, a casca e a porta (teste 360-2).
    '_app_instalavel.html',
}


def test_so_restam_os_modelos_das_telas_que_ficaram_no_servidor():
    pasta = os.path.join(RAIZ, 'facilities', 'templates')
    achados = {os.path.relpath(os.path.join(raiz, nome), pasta).replace(os.sep, '/')
               for raiz, _, nomes in os.walk(pasta) for nome in nomes}
    assert achados == MODELOS_QUE_RESTAM


@pytest.mark.parametrize('antiga,nova', REDIRECIONAMENTOS, ids=[a for a, _ in REDIRECIONAMENTOS])
def test_o_endereco_antigo_leva_a_tela_nova_com_os_parametros_e_a_busca(auth_client, client,
                                                                         antiga, nova):
    # Com ou sem login: o endereço antigo não tem porta nem dado, só leva à
    # tela nova — a porta é a dela.
    for c in (auth_client, client):
        r = c.get(antiga)
        # 302, nunca permanente, e nunca guardado (nem pelo navegador, nem no
        # caminho): reverter a 6b.2 devolve a tela antiga no pedido seguinte.
        assert r.status_code == 302, (antiga, r.status_code)
        assert r.headers['Location'] == nova
        assert r.headers['Cache-Control'] == 'no-store'
        assert 'Redirecting' in r.get_data(as_text=True)      # só a página padrão do 302


# Os envios dos formulários antigos (uma amostra de cada módulo): não existem
# mais. A regra atende pela ``/api/v1`` (o gêmeo de cada um).
ENVIOS_ANTIGOS = [
    '/avisos/ler-todos', '/avisos/7/abrir', '/trocar-senha', '/conta/seguranca/ativar',
    '/admin/usuarios', '/admin/usuarios/3/acao', '/admin/contratos',
    '/chamados/', '/chamados/12/acao', '/chamados/12/anexos',
    '/cadastros/empresas', '/cadastros/locais/3/setores', '/clientes/4/centros',
    '/novo-contrato/cliente', '/convites/5/cancelar',
    '/rotas/locais/3/rotas', '/rotas/modelos/7/publicar', '/preventiva/locais/3',
    '/equipes/locais/3/presenca', '/materiais/locais/3/consumo', '/visitas/locais/3',
    '/app/visitas', '/cliente/cobrancas', '/cobrancas/5/responder', '/relatorios/gerar',
    '/admin/integracao/', '/passagem-de-turno/configuracao',
]


@pytest.mark.parametrize('envio', ENVIOS_ANTIGOS)
def test_o_envio_do_formulario_antigo_nao_existe_mais(auth_client, envio):
    r = auth_client.post(envio, data={'x': '1'})
    # 405 onde o endereço ainda existe para leitura (o redirecionamento); 404
    # onde não sobrou nada.
    assert r.status_code in (404, 405), (envio, r.status_code)


def test_nenhum_endereco_antigo_aceita_envio(app_module):
    """Fora da API (``/api/v1``, ``.../api/...``), do login, do convite, do QR
    público e do que não tem gêmeo, não sobra rota que grave."""
    com_envio = {r.endpoint for r in app_module.app.url_map.iter_rules()
                 if r.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}
                 and not r.endpoint.startswith('api_v1.') and '/api/' not in r.rule}
    assert com_envio == {
        'auth.login', 'auth.codigo', 'auth.logout',           # entrar e sair
        'montagem.aceitar_enviar',                            # o aceite do convite (público)
        'publico.abrir_ocorrencia', 'publico.elogio',         # o QR público
        'rotas.liberar_chegada',          # sem formulário em tela nenhuma: ficou como estava
        'diario_operacional.usar_modelos_prontos',            # a tela nova da configuração usa
        'diario_operacional.excluir_anexo',                   # a tela nova da passagem usa
    }


def test_sem_login_a_tela_nova_pede_o_login_e_volta_ao_mesmo_lugar(client, app_module):
    """O link guardado de uma tela antiga, aberto sem sessão: tela nova →
    login → a mesma tela nova, com a busca."""
    r = client.get('/chamados/?status=aberto')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/chamados/?status=aberto'
    r = client.get(r.headers['Location'])
    assert r.status_code == 302
    assert r.headers['Location'] == '/login?next=/novo/chamados/?status%3Daberto'
    r = client.post(r.headers['Location'], data={'email': ADMIN_EMAIL,
                                                 'password': TEST_ADMIN_PASSWORD})
    assert r.status_code == 302 and r.headers['Location'] == '/novo/chamados/?status=aberto'
    assert client.get(r.headers['Location']).status_code == 200


def test_a_tela_nova_abre_depois_do_redirecionamento(auth_client):
    for antiga in ('/', '/avisos', '/chamados/', '/app/', '/passagem-de-turno/',
                   '/cadastros/empresas', '/rotas/', '/painel'):
        r = auth_client.get(antiga, follow_redirects=True)
        assert r.status_code == 200, antiga
        assert r.request.path.startswith('/novo'), antiga
        assert 'assets/main-abc123.js' in r.get_data(as_text=True), antiga


def test_o_que_nao_e_tela_fica_onde_esta(auth_client, app_module):
    """Arquivo, dado e infraestrutura não mudam de endereço."""
    with app_module.app.app_context():
        local = fabrica.local().id
    # O PDF do fechamento do mês sai da rota antiga (o "Baixar PDF" da tela
    # nova aponta para ela); a tela, sem o ``format=pdf``, vai para a nova.
    pdf = auth_client.get(f'/passagem-de-turno/relatorio-mensal?client_id={local}&format=pdf')
    assert pdf.status_code == 200 and pdf.mimetype == 'application/pdf'
    tela = auth_client.get(f'/passagem-de-turno/relatorio-mensal?client_id={local}')
    assert tela.status_code == 302 and tela.headers['Location'].startswith('/novo/')
    for url in ('/healthz', '/sw.js', '/manifest.webmanifest', '/app/manifest.webmanifest',
                '/app/versao', '/app/sessao', '/app/instalar',
                '/passagem-de-turno/api/tarefas-turno?client_id=%d' % local):
        r = auth_client.get(url)
        assert r.status_code == 200, (url, r.status_code, r.headers.get('Location'))
    # O dado do turno (JSON) responde ele mesmo — aqui, que falta o ponto.
    assert auth_client.get('/app/api/turno').status_code == 400
    # O PDF do mês continua atrás do login (a tela, que só redireciona, não).
    sem_login = app_module.app.test_client()
    r = sem_login.get(f'/passagem-de-turno/relatorio-mensal?client_id={local}&format=pdf')
    assert r.status_code == 302 and r.headers['Location'].startswith('/login')


def test_as_telas_sem_tela_nova_continuam_no_servidor(auth_client, app_module):
    with app_module.app.app_context():
        qr = fabrica.estrutura(app_module)['qr']
    sem_login = app_module.app.test_client()
    # O login e a página de instalar o aplicativo.
    assert sem_login.get('/login').status_code == 200
    assert auth_client.get('/app/instalar').status_code == 200
    # O QR do ponto: formulário público para quem não entrou; a ficha do
    # ponto para a gestão (sem tela nova).
    assert sem_login.get(f'/q/{qr}').status_code == 200
    ficha = auth_client.get(f'/q/{qr}')
    assert ficha.status_code == 200 and 'Porta do banheiro' in ficha.get_data(as_text=True)
    # A ficha usa o menu de sempre (``_menu.html``): os itens, a marca, o
    # sino e a conta apontam direto para ``/novo``.
    hrefs = set(re.findall(r'href="(/[^"#]*)"', ficha.get_data(as_text=True)))
    assert {'/novo/', '/novo/chamados/', '/novo/app', '/novo/admin/usuarios', '/novo/avisos',
            '/novo/trocar-senha', '/novo/conta/seguranca'} <= hrefs
    assert not {'/', '/chamados/', '/avisos', '/trocar-senha', '/conta/seguranca'} & hrefs
    # Quem é do campo sai do QR para o turno — e o turno, para a tela nova,
    # com o ponto lido.
    _pessoa(app_module, 'estreia.qr@trino.com', 'encarregado', locais=[CONTRATOS_SEMEADOS[0]])
    c = fabrica.entrar(app_module, 'estreia.qr@trino.com')
    r = c.get(f'/q/{qr}')
    assert r.status_code == 302 and r.headers['Location'] == f'/novo/app/turno?ponto={qr}'
    # O endereço antigo do turno (um QR lido antes, o histórico) também.
    r = c.get(f'/app/turno?ponto={qr}')
    assert r.status_code == 302 and r.headers['Location'] == f'/novo/app/turno?ponto={qr}'


# ── O menu, o sino, a marca e a conta ─────────────────────────────────────

def test_o_menu_e_os_links_da_casca_levam_as_telas_novas(auth_client):
    eu = auth_client.get('/api/v1/eu').get_json()
    assert eu['links'] == {'inicio': '/novo/', 'avisos': '/novo/avisos',
                           'trocar_senha': '/novo/trocar-senha',
                           'seguranca': '/novo/conta/seguranca', 'sair': '/logout'}
    itens = {i['endpoint']: i['url'] for g in eu['menu'] for i in g['itens']}
    # Todo item do menu do administrador (o mais completo) abre uma tela nova.
    assert all(url.startswith('/novo/') for url in itens.values()), itens
    assert itens['core.inicio'] == '/novo/'
    assert itens['chamados.index'] == '/novo/chamados/'
    assert itens['diario_operacional.index'] == '/novo/passagem-de-turno/'
    assert itens['campo.inicio'] == '/novo/app'
    assert itens['admin.usuarios'] == '/novo/admin/usuarios'
    assert itens['telas.armazenamento'] == '/novo/admin/armazenamento'


def test_os_links_que_as_telas_novas_oferecem_ja_sao_os_novos(app_module, auth_client):
    """O link de um aviso, o endereço de volta de uma ação e os atalhos que a
    API das telas novas devolve: direto na tela nova, sem passar pela antiga
    (a passagem de turno e o aplicativo de campo, que a lista de prefixos do
    ``nova()`` não cobria, inclusive)."""
    from app import db
    from facilities.core.models import Notification, User
    from facilities.telas.cadastros import nova
    with app_module.app.test_request_context('/'):
        for antiga, esperada in (
                ('/passagem-de-turno/', '/novo/passagem-de-turno/'),
                ('/passagem-de-turno/turno?client_id=3', '/novo/passagem-de-turno/turno?client_id=3'),
                ('/passagem-de-turno/relatorio-mensal?client_id=3&mes=2026-11',
                 '/novo/passagem-de-turno/relatorio-mensal?client_id=3&mes=2026-11'),
                ('/app/', '/novo/app'), ('/app/turno?ponto=abc', '/novo/app/turno?ponto=abc'),
                ('/app/ler-qr', '/novo/app/ler-qr'), ('/chamados/5#comentarios', '/novo/chamados/5#comentarios'),
                ('/', '/novo/'), ('/avisos', '/novo/avisos'),
                # O que não é tela antiga com tela nova volta como veio.
                ('/passagem-de-turno/relatorio-mensal?client_id=3&format=pdf',
                 '/passagem-de-turno/relatorio-mensal?client_id=3&format=pdf'),
                ('/cadastros/locais/1/etiquetas.pdf', '/cadastros/locais/1/etiquetas.pdf'),
                ('/app/instalar', '/app/instalar'), ('/login', '/login'), ('/logout', '/logout'),
                ('/q/abc', '/q/abc'), ('/nao-existe', '/nao-existe'),
                ('/novo/chamados/', '/novo/chamados/'), ('//outro.site/x', '//outro.site/x'),
                ('https://outro.site/x', 'https://outro.site/x'), ('', ''), (None, None)):
            assert nova(antiga) == esperada, antiga
    # O aviso da passagem abre a tela nova da passagem.
    with app_module.app.app_context():
        uid = User.query.filter_by(email=ADMIN_EMAIL).first().id
        n = Notification(user_id=uid, title='Pendência', message='m', link='/passagem-de-turno/',
                         status='unread')
        db.session.add(n)
        db.session.commit()
        aviso = n.id
    assert auth_client.post(f'/api/v1/avisos/{aviso}/abrir').get_json()['destino'] == \
        '/novo/passagem-de-turno/'
    # Os atalhos do Início (o da passagem também) e os links soltos das telas.
    inicio = auth_client.get('/api/v1/inicio').get_json()
    assert {a['url'] for a in inicio['atalhos']} >= {'/novo/chamados/', '/novo/passagem-de-turno/'}
    assert all(a['url'].startswith('/novo/') for a in inicio['atalhos']), inicio['atalhos']
    assert auth_client.get('/api/v1/cadastros/inicio').get_json()['links']['locais_admin'] == \
        '/novo/admin/contratos'
    assert auth_client.get('/api/v1/demandas/').get_json()['links']['cobrancas'] == '/novo/cobrancas/'
    campo = auth_client.get('/api/v1/campo/links').get_json()
    assert campo['site'] == '/novo/' and campo['ler_qr'] == '/novo/app/ler-qr'
    assert campo['instalar'] == '/app/instalar'     # sem tela nova: fica no servidor
    locais = auth_client.get('/api/v1/admin/contratos').get_json()
    passagens = [x['links']['passagem'] for x in locais['locais']]
    assert passagens and all(u.startswith('/novo/passagem-de-turno/configuracao') for u in passagens)


def test_a_casca_sabe_de_que_tela_e_cada_endereco(app_module, auth_client):
    """O ``/api/v1/eu`` leva o mapa endereço → tela e a regra de cada item e
    de cada grupo: a casca nova acende o menu como a antiga (``core/menu.py``),
    também dentro de um chamado, de um local, de um turno."""
    from facilities.core.menu import montar
    eu = auth_client.get('/api/v1/eu').get_json()
    mapa = [(re.compile(e), tela) for e, tela in eu['telas']]
    assert {tela for _, tela in mapa} == set(est.COM_TELA_NOVA)
    # Só o que o JavaScript também entende, do mesmo jeito.
    for e, _ in eu['telas']:
        assert re.fullmatch(r'\^(?:[A-Za-z0-9/_]|\\-|\\\.|\\d\+|\[\^/\]\+|\.\+)*/\?\$', e), e

    def tela_de(caminho):
        return next((tela for e, tela in mapa if e.search(caminho)), '')

    # Cada endereço novo da lista de redirecionamentos é da tela antiga de
    # onde veio.
    adaptador = app_module.app.url_map.bind('')
    for antiga, nova_url in REDIRECIONAMENTOS:
        endpoint, _ = adaptador.match(antiga.split('?')[0], method='GET')
        dentro = nova_url.split('?')[0][len('/novo'):] or '/'
        assert tela_de(dentro) == endpoint, (antiga, nova_url)
    assert tela_de('/admin/armazenamento') == ''        # só das telas novas

    # A regra que vai para a casca dá o mesmo menu que o servidor monta para
    # a tela antiga: o item aceso e o grupo aberto, tela por tela.
    def aceso(prefixos, tela):
        if any(p.startswith('-') and tela == p[1:] for p in prefixos):
            return False
        return any((tela == p[1:]) if p.startswith('=') else tela.startswith(p)
                   for p in prefixos if not p.startswith('-'))

    with app_module.app.test_request_context('/'):
        from flask_login import login_user
        from facilities.core.models import User
        admin = User.query.filter_by(email=ADMIN_EMAIL).first()
        login_user(admin)
        for tela in sorted(est.COM_TELA_NOVA):
            for g_casca, g_servidor in zip(eu['menu'], montar(admin, tela)):
                aberto = (True if g_casca['sempre_aberto']
                          else not aceso(g_casca['aberto_fora_de'], tela)
                          if g_casca['aberto_fora_de'] is not None
                          else aceso(g_casca['aberto_em'], tela))
                assert aberto == g_servidor['aberto'], (tela, g_casca['titulo'])
                for i_casca, i_servidor in zip(g_casca['itens'], g_servidor['itens']):
                    assert aceso(i_casca['acende_em'], tela) == i_servidor['ativo'], \
                        (tela, i_casca['endpoint'])
    # Dentro de um chamado: "Chamados"; dentro dos materiais de um local, o
    # grupo "Recursos" abre.
    acesos = lambda tela: [i['endpoint'] for g in eu['menu'] for i in g['itens']  # noqa: E731
                           if aceso(i['acende_em'], tela)]
    assert acesos(tela_de('/chamados/7')) == ['chamados.index']
    assert acesos(tela_de('/materiais/locais/3')) == ['materiais.catalogo']
    assert acesos(tela_de('/passagem-de-turno/turno')) == ['diario_operacional.index']


def test_o_cliente_ve_o_portal_novo_no_menu(app_module):
    c = _entrar_como_cliente(app_module, 'estreia.menu@x.com')
    eu = c.get('/api/v1/eu').get_json()
    assert eu['links']['inicio'] == '/novo/cliente/'
    assert [i['url'] for g in eu['menu'] for i in g['itens']] == [
        '/novo/cliente/', '/novo/cliente/cobrancas', '/novo/cliente/relatorios']


# ── O depois do login ─────────────────────────────────────────────────────

@pytest.mark.parametrize('papel,destino', [
    ('master', '/novo/'), ('gerente', '/novo/'), ('pleno', '/novo/'),
    ('visualizador', '/novo/'),
    ('encarregado', '/novo/app'), ('tecnico', '/novo/app'), ('supervisor', '/novo/app'),
])
def test_depois_do_login_cada_perfil_cai_na_tela_nova(app_module, papel, destino):
    _pessoa(app_module, f'estreia.{papel}@trino.com', papel)
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': f'estreia.{papel}@trino.com', 'password': SENHA})
    assert r.status_code == 302 and r.headers['Location'] == destino
    assert c.get(destino).status_code == 200
    # Quem já entrou e abre o login de novo chega à tela nova.
    r = c.get('/login', follow_redirects=True)
    assert r.status_code == 200 and r.request.path == '/novo/'


def test_o_destino_pedido_no_login_continua_valendo(app_module):
    _pessoa(app_module, 'estreia.next@trino.com', 'pleno')
    c = app_module.app.test_client()
    r = c.post('/login?next=/novo/chamados/12', data={'email': 'estreia.next@trino.com',
                                                      'password': SENHA})
    assert r.headers['Location'] == '/novo/chamados/12'
    # O link antigo guardado: passa pelo endereço antigo, que leva ao novo.
    c = app_module.app.test_client()
    r = c.post('/login?next=/chamados/12?aba=fotos', data={'email': 'estreia.next@trino.com',
                                                           'password': SENHA})
    assert r.headers['Location'] == '/chamados/12?aba=fotos'
    assert c.get(r.headers['Location']).headers['Location'] == '/novo/chamados/12?aba=fotos'


def _entrar_como_cliente(app_module, email, segunda_etapa=True):
    from facilities.cadastros import servico as cad
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        emp = cad.salvar_empresa(None, {'nome': 'Empresa da estreia'}, None)
        k = cad.salvar_contratante(None, {'nome': 'Cliente da estreia', 'empresa_id': emp.id}, None)
        app_module.db.session.commit()
        fabrica.cliente(app_module, email, k.id, segunda_etapa=segunda_etapa)
    if segunda_etapa:
        return fabrica.entrar_com_codigo(app_module, email)
    return fabrica.entrar(app_module, email)


def test_o_cliente_cai_no_portal_novo_e_o_link_guardado_dele_volta(app_module):
    from facilities.core import totp
    c = _entrar_como_cliente(app_module, 'estreia.cliente@x.com')
    # O Início (o antigo e o novo) leva o cliente ao portal novo.
    assert c.get('/').headers['Location'] == '/novo/cliente/'
    assert c.get('/novo/').headers['Location'] == '/novo/cliente/'
    assert c.get('/cliente/cobrancas?aba=qr').headers['Location'] == '/novo/cliente/cobrancas?aba=qr'
    assert c.get('/novo/cliente/').status_code == 200
    # O que é da equipe continua fechado para ele, na tela antiga e na nova.
    assert c.get('/novo/chamados/').status_code == 403
    assert c.get('/api/v1/inicio').status_code == 403
    # O link guardado de uma tela do portal novo volta para ela depois do
    # login (antes, só o do portal antigo voltava).
    c2 = app_module.app.test_client()
    r = c2.post('/login?next=/novo/cliente/cobrancas/5',
                data={'email': 'estreia.cliente@x.com', 'password': SENHA})
    assert '/login/codigo' in r.headers['Location']
    with app_module.app.app_context():
        from app import User, db
        u = User.query.filter_by(email='estreia.cliente@x.com').one()
        u.totp_ultimo_passo = None
        db.session.commit()
    r = c2.post('/login/codigo', data={'codigo': totp.codigo(fabrica.SEGREDO_CLIENTE)})
    assert r.headers['Location'] == '/novo/cliente/cobrancas/5'
    # E o destino fora do portal continua não valendo para o cliente.
    c3 = app_module.app.test_client()
    c3.post('/login?next=/novo/chamados/', data={'email': 'estreia.cliente@x.com',
                                                 'password': SENHA})
    with app_module.app.app_context():
        u = User.query.filter_by(email='estreia.cliente@x.com').one()
        u.totp_ultimo_passo = None
        db.session.commit()
    r = c3.post('/login/codigo', data={'codigo': totp.codigo(fabrica.SEGREDO_CLIENTE)})
    assert r.headers['Location'] == '/novo/cliente/'


# ── As travas da sessão ───────────────────────────────────────────────────

def _com_senha_a_trocar(app_module, email, papel='pleno'):
    from app import User, db
    _pessoa(app_module, email, papel)
    with app_module.app.app_context():
        u = User.query.filter_by(email=email).one()
        u.must_change_password = True
        db.session.commit()
        return u.id


def test_a_trava_da_troca_de_senha_leva_a_tela_nova_e_abre_so_ela(app_module):
    from app import User, db
    uid = _com_senha_a_trocar(app_module, 'estreia.senha@trino.com')
    c = app_module.app.test_client()
    # O login já leva à tela nova de trocar a senha.
    r = c.post('/login', data={'email': 'estreia.senha@trino.com', 'password': SENHA})
    assert r.status_code == 302 and r.headers['Location'] == '/novo/trocar-senha'
    # Qualquer tela (antiga ou nova) leva a ela; ela abre.
    for pagina in ('/', '/novo/', '/chamados/', '/novo/chamados/', '/novo/conta/seguranca',
                   '/conta/seguranca', '/trocar-senha', '/app/', '/novo/app'):
        r = c.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/trocar-senha', pagina
    assert c.get('/novo/trocar-senha').status_code == 200
    # A tela nova precisa da casca (``/api/v1/eu``) e dos dados dela: abrem.
    # O ``/eu`` traz o que o ``base.html`` da antiga já mostra a essa sessão.
    eu = c.get('/api/v1/eu')
    assert eu.status_code == 200 and eu.get_json()['links']['trocar_senha'] == '/novo/trocar-senha'
    assert c.get('/api/v1/trocar-senha').get_json() == {'primeiro_acesso': True, 'minimo': 8}
    # O resto da API continua fechado — e diz para onde ir.
    for api in ('/api/v1/inicio', '/api/v1/avisos', '/api/v1/conta/seguranca',
                '/api/v1/chamados/lista', '/api/v1/admin/usuarios'):
        r = c.get(api)
        assert r.status_code == 403, api
        assert r.get_json() == {'error': 'Troque a sua senha antes de continuar.',
                                'destino': '/novo/trocar-senha'}, api
    for envio in ('/api/v1/conta/seguranca/codigo-novo', '/api/v1/avisos/ler-todos',
                  '/app/api/leitura'):
        assert c.post(envio, json={}).status_code == 403, envio
    # A troca pela tela nova libera a sessão e volta ao Início novo.
    r = c.post('/api/v1/trocar-senha', data={'atual': SENHA, 'nova': 'Outra-senha-9x',
                                             'confirma': 'Outra-senha-9x'})
    assert r.status_code == 200 and r.get_json()['destino'] == '/novo/'
    with app_module.app.app_context():
        assert db.session.get(User, uid).must_change_password is False
    assert c.get('/novo/').status_code == 200
    assert c.get('/api/v1/inicio').status_code == 200


def test_a_trava_da_segunda_etapa_leva_a_tela_nova_e_abre_so_ela(app_module):
    from facilities import MSG_SEGUNDA_ETAPA_DA_EQUIPE
    from facilities.core import totp
    _pessoa(app_module, 'estreia.mfa@trino.com', 'gerente')
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': 'estreia.mfa@trino.com', 'password': SENHA})
    assert r.headers['Location'] == '/novo/'
    for pagina in ('/', '/novo/', '/chamados/', '/novo/chamados/', '/novo/avisos', '/app/'):
        r = c.get(pagina)
        assert r.status_code == 302, pagina
        assert r.headers['Location'] == '/novo/conta/seguranca', pagina
    # Sem recado guardado na sessão: a casca não tem os recados do
    # ``base.html`` e ele apareceria depois, noutra tela. O aviso vem com a
    # própria tela.
    with c.session_transaction() as s:
        assert not s.get('_flashes')
    assert c.get('/conta/seguranca').headers['Location'] == '/novo/conta/seguranca'
    assert c.get('/novo/conta/seguranca').status_code == 200
    assert c.get('/novo/trocar-senha').status_code == 200        # como na antiga
    assert c.get('/api/v1/eu').status_code == 200
    assert c.get('/api/v1/conta/seguranca').get_json() == {
        'ativo': False, 'aviso': MSG_SEGUNDA_ETAPA_DA_EQUIPE}
    # O resto continua fechado, em JSON, dizendo para onde ir.
    for api in ('/api/v1/inicio', '/api/v1/avisos', '/api/v1/chamados/lista'):
        r = c.get(api)
        assert r.status_code == 403, api
        assert r.get_json() == {'error': MSG_SEGUNDA_ETAPA_DA_EQUIPE,
                                'destino': '/novo/conta/seguranca'}, api
    assert c.post('/api/v1/conta/seguranca/desativar', data={'senha': SENHA}).status_code == 403
    assert c.post('/app/api/leitura', json={}).status_code == 403
    # Ativar pela tela nova: o segredo vem só no envio que o prepara.
    novo = c.post('/api/v1/conta/seguranca/codigo-novo').get_json()['novo']
    r = c.post('/api/v1/conta/seguranca/ativar',
               data={'codigo': totp.codigo(novo['segredo']), 'senha': SENHA})
    assert r.status_code == 200 and r.get_json()['destino'] == '/novo/conta/seguranca'
    assert c.get('/api/v1/conta/seguranca').get_json() == {'ativo': True}
    assert c.get('/novo/').status_code == 200
    assert c.get('/api/v1/inicio').status_code == 200


@pytest.mark.parametrize('papel', ['encarregado', 'tecnico'])
def test_o_campo_segue_sem_a_segunda_etapa(app_module, papel):
    """A estreia não cria trava: quem não era obrigado continua não sendo."""
    _pessoa(app_module, f'estreia.campo.{papel}@trino.com', papel)
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    c = fabrica.entrar(app_module, f'estreia.campo.{papel}@trino.com')
    assert c.get('/novo/app').status_code == 200
    assert c.get('/api/v1/campo/inicio').status_code == 200
    assert 'aviso' not in c.get('/api/v1/conta/seguranca').get_json()


def test_o_cliente_sem_a_segunda_etapa_vai_a_tela_nova_de_seguranca(app_module):
    from facilities import MSG_SEGUNDA_ETAPA_DO_CLIENTE
    c = _entrar_como_cliente(app_module, 'estreia.cliente.mfa@x.com', segunda_etapa=False)
    for pagina in ('/', '/novo/', '/cliente/', '/novo/cliente/', '/avisos', '/novo/avisos'):
        r = c.get(pagina)
        assert r.status_code == 302, pagina
        assert r.headers['Location'] == '/novo/conta/seguranca', pagina
    assert c.get('/novo/conta/seguranca').status_code == 200
    assert c.get('/api/v1/eu').status_code == 200
    assert c.get('/api/v1/conta/seguranca').get_json() == {
        'ativo': False, 'aviso': MSG_SEGUNDA_ETAPA_DO_CLIENTE}
    r = c.get('/api/v1/cliente/inicio')
    assert r.status_code == 403
    assert r.get_json() == {'error': MSG_SEGUNDA_ETAPA_DO_CLIENTE,
                            'destino': '/novo/conta/seguranca'}


def test_o_recado_de_quem_volta_ao_inicio_aparece_na_tela_nova(app_module):
    """"Acesso restrito ao administrador." leva de volta ao Início; a tela
    nova mostra o recado (a antiga mostra pelo ``base.html``) — uma vez."""
    _pessoa(app_module, 'estreia.recado@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'estreia.recado@trino.com')
    # A guarda leva direto ao Início novo (sem passar pelo antigo).
    r = c.get('/novo/cadastros/empresas')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/'
    assert c.get('/api/v1/inicio').get_json()['recados'] == [
        {'tipo': 'danger', 'texto': 'Acesso restrito ao administrador.'}]
    assert c.get('/api/v1/inicio').get_json()['recados'] == []


def test_as_guardas_de_rota_levam_ao_inicio_novo(app_module, auth_client):
    """Só o administrador, a permissão fina e o login de quem já entrou: o
    destino é o Início novo, num salto só (antes: o antigo, que redirecionava).
    A recusa é a mesma — nenhuma porta abre nem fecha."""
    _pessoa(app_module, 'estreia.guarda@trino.com', 'supervisor')
    c = fabrica.entrar(app_module, 'estreia.guarda@trino.com')
    for caminho, recado in (
            ('/admin/usuarios', 'Acesso restrito ao administrador.'),
            ('/novo/admin/usuarios', 'Acesso restrito ao administrador.'),
            ('/novo/passagem-de-turno/configuracao',
             'Esta configuração precisa de permissão do administrador.')):
        r = c.get(caminho, follow_redirects=True)
        assert r.status_code == 200 and r.request.path == '/novo/', caminho
        assert len(r.history) <= 2, (caminho, [h.headers['Location'] for h in r.history])
        [aviso] = c.get('/api/v1/inicio').get_json()['recados']
        assert aviso['texto'].startswith(recado), caminho
    # Na API, a recusa continua em JSON (403), sem destino.
    r = c.get('/api/v1/admin/usuarios')
    assert r.status_code == 403 and r.get_json() == {'error': 'Acesso restrito ao administrador.'}
    # Quem já entrou e abre o login: o Início novo.
    for caminho in ('/login', '/login/codigo'):
        r = auth_client.get(caminho)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/', caminho


# ── Sem chave para voltar ─────────────────────────────────────────────────

def test_a_chave_das_telas_antigas_nao_existe_mais(app_module, monkeypatch):
    """Desfazer a 6b.2 é reverter o PR: não há configuração que devolva a
    tela antiga (ela não existe mais no servidor)."""
    assert 'TELAS_NOVAS_PADRAO' not in app_module.app.config
    assert not hasattr(est, 'ativa')
    for pasta in ('facilities', 'frontend/src', 'e2e'):
        for raiz, _, nomes in os.walk(os.path.join(RAIZ, pasta)):
            if '__pycache__' in raiz or os.sep + 'static' + os.sep + 'app' in raiz:
                continue
            for nome in nomes:
                if not nome.endswith(('.py', '.html', '.ts', '.tsx', '.js')):
                    continue
                with open(os.path.join(raiz, nome), encoding='utf-8') as f:
                    texto = f.read()
                if nome == 'estreia.py':      # o histórico, no cabeçalho do módulo
                    continue
                assert 'TELAS_NOVAS_PADRAO' not in texto, os.path.join(raiz, nome)
    # Com a variável no ambiente (um servidor que ainda a tenha), nada muda.
    monkeypatch.setenv('TELAS_NOVAS_PADRAO', '0')
    r = app_module.app.test_client().get('/chamados/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/chamados/'


def test_sem_as_telas_compiladas_o_servidor_avisa(app_module, auth_client, monkeypatch):
    """Um servidor sem o ``npm run build`` não tem tela para mostrar: a tela
    nova responde 503 dizendo o que falta (a imagem de produção compila no
    build). O login e o que continua no servidor seguem atendendo."""
    monkeypatch.setattr(telas, '_manifesto', lambda: None)
    r = auth_client.get('/novo/')
    assert r.status_code == 503 and 'npm run build' in r.get_data(as_text=True)
    assert auth_client.get('/chamados/').headers['Location'] == '/novo/chamados/'
    assert app_module.app.test_client().get('/login').status_code == 200
    assert auth_client.get('/api/v1/eu').status_code == 200
    assert auth_client.get('/healthz').status_code == 200


# ── As telas que continuam no servidor ────────────────────────────────────

def test_o_login_e_a_segunda_etapa_continuam_no_servidor(app_module):
    from app import User, db
    from facilities.core import totp
    _pessoa(app_module, 'fica.login@trino.com', 'pleno')
    with app_module.app.app_context():
        u = User.query.filter_by(email='fica.login@trino.com').one()
        u.totp_ativo, u.totp_segredo, u.totp_ultimo_passo = True, fabrica.SEGREDO_CLIENTE, None
        db.session.commit()
    c = app_module.app.test_client()
    pagina = c.get('/login')
    html = pagina.get_data(as_text=True)
    assert pagina.status_code == 200 and 'name="email"' in html and 'name="password"' in html
    # A senha errada volta à mesma tela do servidor, com o recado.
    r = c.post('/login', data={'email': 'fica.login@trino.com', 'password': 'errada-123'})
    assert r.status_code in (200, 401) and 'name="password"' in r.get_data(as_text=True)
    # A senha certa leva à segunda etapa — também do servidor.
    r = c.post('/login', data={'email': 'fica.login@trino.com', 'password': SENHA})
    assert r.status_code == 302 and r.headers['Location'] == '/login/codigo'
    etapa = c.get('/login/codigo')
    assert etapa.status_code == 200 and 'name="codigo"' in etapa.get_data(as_text=True)
    r = c.post('/login/codigo', data={'codigo': '000000'})
    assert r.status_code in (200, 400, 401) and 'name="codigo"' in r.get_data(as_text=True)
    r = c.post('/login/codigo', data={'codigo': totp.codigo(fabrica.SEGREDO_CLIENTE)})
    assert r.status_code == 302 and r.headers['Location'] == '/novo/'
    assert c.get('/novo/').status_code == 200
    # Sair: pelo servidor, de volta ao login.
    r = c.post('/logout')
    assert r.status_code == 302 and r.headers['Location'].startswith('/login')
    assert c.get('/novo/').headers['Location'].startswith('/login')


def test_o_aceite_do_convite_continua_no_servidor(app_module):
    from app import User, db
    from facilities.cadastros import montagem
    with app_module.app.app_context():
        admin = User.query.filter_by(email=ADMIN_EMAIL).one()
        _, token = montagem.criar_convite(admin, {
            'role': 'encarregado', 'nome': 'Convidada Nova', 'email': 'fica.convite@trino.com',
            'locais': [str(fabrica.local().id)]})
        db.session.commit()
    c = app_module.app.test_client()
    pagina = c.get(f'/convite/{token}')
    html = pagina.get_data(as_text=True)
    assert pagina.status_code == 200 and 'Bem-vindo, Convidada' in html and 'name="senha"' in html
    assert c.get('/convite/nao-existe').status_code == 404
    # A senha fraca volta à mesma tela, com o recado; a boa cria a conta.
    r = c.post(f'/convite/{token}', data={'senha': '123', 'confirma': '123'})
    assert r.status_code in (200, 400) and 'name="senha"' in r.get_data(as_text=True)
    r = c.post(f'/convite/{token}', data={'senha': 'Senha-do-convite-9', 'confirma': 'Senha-do-convite-9'})
    assert r.status_code == 302
    fabrica.CRIADAS.add('fica.convite@trino.com')
    with app_module.app.app_context():
        assert User.query.filter_by(email='fica.convite@trino.com').one().role == 'encarregado'
    # Quem aceitou entra e cai na tela nova do perfil.
    c2 = app_module.app.test_client()
    r = c2.post('/login', data={'email': 'fica.convite@trino.com', 'password': 'Senha-do-convite-9'})
    assert r.status_code == 302 and r.headers['Location'] == '/novo/app'


def test_as_paginas_de_erro_continuam_no_servidor(app_module, auth_client):
    navegador = {'Accept': 'text/html', 'Sec-Fetch-Mode': 'navigate'}
    # O que não existe: a página de erro do servidor, com o caminho de volta
    # para a tela nova.
    r = auth_client.get('/nao-existe', headers=navegador)
    html = r.get_data(as_text=True)
    assert r.status_code == 404 and 'Página não encontrada' in html
    assert 'href="/novo/"' in html
    # O envio do formulário antigo, por quem ficou com a tela antiga aberta.
    r = auth_client.post('/chamados/', data={'titulo': 'x'}, headers=navegador)
    assert r.status_code == 405 and 'Ação indisponível por este caminho' in r.get_data(as_text=True)
    # Sem acesso, na tela nova: a mesma página de erro.
    _pessoa(app_module, 'fica.erro@trino.com', 'encarregado', locais=[CONTRATOS_SEMEADOS[0]])
    c = fabrica.entrar(app_module, 'fica.erro@trino.com')
    with app_module.app.app_context():
        outro = fabrica.local(CONTRATOS_SEMEADOS[1]).id
    r = c.get(f'/novo/cadastros/locais/{outro}', headers=navegador)
    assert r.status_code in (403, 404) and '<title>' in r.get_data(as_text=True)
    # Para a tela nova (o ``fetch``), a recusa vai em JSON.
    r = c.get(f'/api/v1/cadastros/locais/{outro}')
    assert r.status_code in (403, 404) and r.is_json and r.get_json()['error']


def test_o_qr_publico_continua_no_servidor(app_module):
    with app_module.app.app_context():
        qr = fabrica.estrutura(app_module)['qr']
    c = app_module.app.test_client()
    pagina = c.get(f'/q/{qr}')
    html = pagina.get_data(as_text=True)
    assert pagina.status_code == 200 and '<form' in html and 'Porta do banheiro' in html
    assert c.get('/q/nao-existe').status_code == 404
    elogio = c.get(f'/q/{qr}/elogio')
    assert elogio.status_code == 200 and '<form' in elogio.get_data(as_text=True)
    assert c.get(f'/q/{qr}/acompanhar/token-que-nao-existe').status_code == 404
    # A página de instalar o aplicativo também.
    assert c.get('/app/instalar').status_code == 200
