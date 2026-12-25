"""Visual (padrão do Trino Intelligence): o login com o painel da marca, o
menu lateral no PC e a gaveta no celular, e nenhuma tela principal com
rolagem lateral — nos dois formatos."""
from conftest import abrir_contexto, entrar

TELAS = ['/novo/', '/novo/painel', '/novo/demandas/', '/novo/chamados/', '/novo/rotas/',
         '/novo/materiais/', '/novo/cadastros/', '/novo/passagem-de-turno/', '/novo/cobrancas/',
         '/novo/avisos']


def test_login_menu_e_telas_sem_rolagem_lateral(servidor, navegador, perfil):
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        pg.goto(servidor['base'] + '/login')
        assert pg.get_by_role('heading', name='Entrar').is_visible()
        marca = pg.locator('.fc-porta-marca')
        assert marca.is_visible() == (perfil == 'pc')     # no celular, só o formulário
        pg.fill('#password', 'abc')
        pg.click('[data-ver-senha]')
        assert pg.get_attribute('#password', 'type') == 'text'
        entrar(pg, servidor['base'], 'admin@e2e.test')
        # Depois do login, o Início (a casca das telas, com o menu).
        pg.wait_for_selector('[data-tela-pronta]', state='attached')
        menu = pg.locator('#fc-lateral')
        botao = pg.locator('button.fc-barra-menu[aria-controls="fc-lateral"]')
        assert botao.count() == 1
        if perfil == 'pc':
            assert menu.is_visible() and not botao.is_visible()
        else:
            caixa = menu.bounding_box()
            assert caixa['x'] + caixa['width'] <= 0       # fora da tela
            botao.click()
            pg.wait_for_timeout(350)
            assert menu.bounding_box()['x'] >= 0
            assert botao.get_attribute('aria-expanded') == 'true'
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(350)
            assert menu.bounding_box()['x'] < 0
        for t in TELAS:
            pg.goto(servidor['base'] + t)
            pg.wait_for_selector('[data-tela-pronta]', state='attached')
            pg.wait_for_load_state('networkidle')
            largura = pg.evaluate('document.documentElement.scrollWidth')
            assert largura <= pg.viewport_size['width'], f'{t} rola de lado ({largura}px)'
            assert pg.locator('.fc-lat-item.ativo').count() <= 1
    finally:
        b.close()


def test_nova_passagem_sem_rolagem_lateral(servidor, navegador, perfil, passagem):
    """A nova passagem no menu da gestão: sem rolagem lateral e com no máximo
    um item do menu marcado."""
    from conftest import abrir
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, servidor['base'], 'admin@e2e.test')
        abrir(pg, servidor['base'] + passagem + '/turno', 'passagem')
        pg.get_by_role('heading', name='Nova passagem de turno').wait_for()
        caixa = pg.locator('#fc-lateral').bounding_box()
        assert (caixa['x'] >= 0) == (perfil == 'pc')        # no celular, a gaveta fechada
        largura = pg.evaluate('document.documentElement.scrollWidth')
        assert largura <= pg.viewport_size['width'], f'a nova passagem rola de lado ({largura}px)'
        assert pg.locator('.fc-lat-item.ativo').count() <= 1
    finally:
        b.close()


def test_gestao_da_passagem_sem_rolagem_lateral(servidor, navegador, perfil, passagem):
    """O painel, o relatório mensal e a configuração: sem rolagem lateral e
    com no máximo um item do menu marcado."""
    from conftest import abrir
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, servidor['base'], 'admin@e2e.test')
        [(cid,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
        for caminho, nome in (('/', 'painel'), ('/relatorio-mensal', 'relatorio'),
                              ('/configuracao', 'configuracao')):
            abrir(pg, servidor['base'] + passagem + caminho + f'?client_id={cid}', nome)
            pg.wait_for_load_state('networkidle')
            largura = pg.evaluate('document.documentElement.scrollWidth')
            assert largura <= pg.viewport_size['width'], f'{caminho} rola de lado ({largura}px)'
            assert pg.locator('.fc-lat-item.ativo').count() <= 1
    finally:
        b.close()
