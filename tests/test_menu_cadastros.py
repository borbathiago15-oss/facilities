"""Menu de Cadastros (pedido do dono, 19/10/2026): um grupo próprio, sempre
aberto, na ordem em que se monta um contrato; cada item só para quem abre a
tela.

O menu sai de ``core/menu.py`` e chega à tela pela ``/api/v1/eu`` (o campo
``menu``: os grupos, cada um com os itens e o endereço de cada item, já o da
tela nova)."""
from tests import fabrica


def _menu(app_module, email, papel):
    """O menu da pessoa, como a tela o recebe: ``(cliente logado, grupos)``."""
    with app_module.app.app_context():
        fabrica.pessoa(app_module, email, papel, locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, email)
    return c, fabrica.ler(c, '/api/v1/eu')['menu']


def _rotulos(menu):
    """Os itens do menu inteiro, na ordem em que aparecem."""
    return [i['rotulo'] for g in menu for i in g['itens']]


def _grupo(menu, titulo):
    [g] = [g for g in menu if g['titulo'] == titulo]
    return g


def test_administrador_ve_todos_os_cadastros_em_ordem(app_module):
    _c, menu = _menu(app_module, 'menu.master@trino.com', 'master')
    ordem = ['Empresas do grupo', 'Clientes', 'Estados em uso', 'Operações',
             'Estrutura e QR das operações', 'Biblioteca de checklists']
    rotulos = _rotulos(menu)
    posicoes = [rotulos.index(t) for t in ordem]
    assert posicoes == sorted(posicoes)
    assert 'Integração' in rotulos
    # Um grupo próprio, sempre aberto, com os endereços das telas novas.
    cadastros = _grupo(menu, 'Cadastros')
    assert cadastros['sempre_aberto'] and cadastros['aberto']
    do_grupo = [i['rotulo'] for i in cadastros['itens']]
    assert [t for t in do_grupo if t in ordem] == ordem
    assert {i['rotulo']: i['url'] for i in cadastros['itens'] if i['rotulo'] in ordem} == {
        'Empresas do grupo': '/novo/cadastros/empresas', 'Clientes': '/novo/cadastros/clientes',
        'Estados em uso': '/novo/cadastros/estados', 'Operações': '/novo/admin/contratos',
        'Estrutura e QR das operações': '/novo/cadastros/', 'Biblioteca de checklists':
        '/novo/rotas/biblioteca'}
    assert [i['url'] for i in _grupo(menu, 'Configuração')['itens']] == ['/novo/admin/integracao/']


def test_administracao_do_sistema_so_do_administrador(app_module):
    """Pedido do dono (01/11/2026): "Pessoas e acessos" e "Armazenamento de
    fotos" num grupo próprio, depois dos cadastros, só para o administrador."""
    _c, menu = _menu(app_module, 'menu.master2@trino.com', 'master')
    titulos = [g['titulo'] for g in menu]
    assert titulos.index('Cadastros') < titulos.index('Administração do sistema')
    rotulos = _rotulos(menu)
    assert rotulos.index('Biblioteca de checklists') < rotulos.index('Pessoas e acessos') \
        < rotulos.index('Armazenamento de fotos')
    grupo = _grupo(menu, 'Administração do sistema')
    assert [(i['rotulo'], i['url']) for i in grupo['itens']] == [
        ('Pessoas e acessos', '/novo/admin/usuarios'),
        ('Armazenamento de fotos', '/novo/admin/armazenamento')]
    for papel in ('pleno', 'gerente', 'supervisor'):
        c, outro = _menu(app_module, f'menu.adm.{papel}@trino.com', papel)
        assert 'Administração do sistema' not in [g['titulo'] for g in outro]
        assert 'Armazenamento de fotos' not in _rotulos(outro)
        assert 'Pessoas e acessos' not in _rotulos(outro)
        # E a rota recusa (esconder não é a trava).
        assert c.get('/novo/admin/armazenamento').status_code == 403
        assert c.get('/api/v1/admin/armazenamento').status_code == 403


def test_coordenacao_ve_so_o_que_pode_abrir(app_module):
    c, menu = _menu(app_module, 'menu.pleno@trino.com', 'pleno')
    rotulos = _rotulos(menu)
    assert 'Estrutura e QR das operações' in rotulos and 'Biblioteca de checklists' in rotulos
    for so_admin in ('Empresas do grupo', 'Pessoas e acessos', 'Integração'):
        assert so_admin not in rotulos
    cadastros = _grupo(menu, 'Cadastros')['itens']
    assert [i['rotulo'] for i in cadastros] == [
        'Áreas e rotas dos clientes', 'Nova operação', 'Convites',
        'Estrutura e QR das operações', 'Biblioteca de checklists']
    # Cada cadastro que ela vê abre a tela (a porta da página é a mesma regra)…
    for i in cadastros:
        assert i['url'].startswith('/novo/'), i
        assert c.get(i['url']).status_code == 200, i['url']
    # …e o que é só do administrador, a rota recusa (volta ao início com o aviso).
    for so_admin in ('/novo/cadastros/empresas', '/novo/cadastros/clientes',
                     '/novo/cadastros/estados', '/novo/admin/contratos'):
        r = c.get(so_admin)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/', so_admin


def test_campo_nao_ve_cadastros(app_module):
    c, menu = _menu(app_module, 'menu.asg@trino.com', 'encarregado')
    assert 'Cadastros' not in [g['titulo'] for g in menu]
    assert not [t for t in _rotulos(menu) if 'adastro' in t]
    urls = [i['url'] for g in menu for i in g['itens']]
    assert not [u for u in urls if u.startswith(('/novo/cadastros', '/novo/clientes',
                                                '/novo/novo-contrato', '/novo/convites',
                                                '/novo/admin'))]
    assert c.get('/novo/cadastros/').status_code == 403
