"""A estreia das telas novas (Fase 6b.1), num navegador de verdade, com a
chave ligada como em produção (fixture ``servidor_na_estreia``):

* o login cai na tela nova de cada perfil; o menu, a marca, o sino e a conta
  ficam nas telas novas, sem recarregar a página;
* o endereço antigo guardado (favorito, link de aviso, QR lido) abre a tela
  nova com os mesmos parâmetros e a mesma busca; voltar e avançar funcionam;
* as travas da sessão (trocar a senha, ativar a segunda etapa) levam às
  telas novas e soltam a pessoa depois;
* o aplicativo instalado, que abre em ``/app/``, chega à tela nova — com
  sinal e sem sinal (a cópia do aparelho).

As telas antigas, com a chave desligada, são o resto da suíte (as fixtures
``campo``, ``conta``… rodam cada teste nas duas).
"""
import os
import re
import sqlite3
from datetime import datetime

import pytest

from conftest import MANIFESTO, abrir_contexto, entrar, esperar
from servidor import SENHA


def _marcar(pg):
    """Uma marca na janela: se a página recarregar, some."""
    pg.evaluate('window.__mesma_pagina = true')


def _sem_recarregar(pg):
    return pg.evaluate('window.__mesma_pagina === true')


def _gravar(servidor, sql, *args):
    con = sqlite3.connect(servidor['banco'])
    try:
        con.execute(sql, args)
        con.commit()
    finally:
        con.close()


def _id(servidor, email):
    [(uid,)] = servidor['sql']('SELECT id FROM users WHERE email_index = ?',
                               servidor['indice'](email))
    return uid


def _caminho(pg, base):
    return pg.url[len(base):]


def tela_pronta(pg, nome):
    """A tela nova desenhada (``data-tela-pronta``). Aqui, e não o
    ``tela_pronta`` do conftest: aquele só espera em endereço com ``/novo/``,
    e o roteador escreve o Início como ``/novo``, sem a barra."""
    pg.wait_for_selector(f'[data-tela-pronta="{nome}"]', state='attached', timeout=15000)


def _marca(pg, perfil):
    """A marca que leva ao Início: na barra do topo no celular, no menu
    lateral no PC."""
    pg.locator('.fc-barra-marca' if perfil == 'celular' else '.fc-lat-marca').click()


def test_o_login_cai_na_tela_nova_e_o_menu_o_sino_e_a_conta_ficam_nela(
        servidor_na_estreia, navegador, perfil):
    servidor = servidor_na_estreia
    base = servidor['base']
    _gravar(servidor, "INSERT INTO notifications (user_id, notification_type, title, message, link,"
                      " status, created_at) VALUES (?, 'geral', 'Passagem da noite', 'Veja.', ?,"
                      " 'unread', ?)", _id(servidor, 'admin@e2e.test'), '/passagem-de-turno/',
            datetime.utcnow().isoformat(sep=' '))
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        tela_pronta(pg, 'inicio')
        assert _caminho(pg, base) == '/novo/'
        assert pg.get_by_role('heading', name='Olá, Administrador').is_visible()
        _marcar(pg)

        def menu(rotulo):
            if perfil == 'celular':
                pg.get_by_role('button', name='Menu').click()
            pg.locator('.fc-lat-item', has_text=rotulo).click()

        # O menu: tela nova, sem recarregar; o item fica aceso.
        menu('Chamados')
        pg.wait_for_url('**/novo/chamados/')
        tela_pronta(pg, 'chamados')
        assert _sem_recarregar(pg)
        assert pg.locator('.fc-lat-item.ativo').inner_text().strip() == 'Chamados'
        menu('Passagem de turno')
        pg.wait_for_url('**/novo/passagem-de-turno/')
        tela_pronta(pg, 'painel')
        assert _sem_recarregar(pg)
        # O sino: os avisos na tela nova; abrir um aviso de endereço antigo
        # (a passagem) já leva à tela nova.
        pg.locator('.fc-sino').click()
        pg.wait_for_url('**/novo/avisos')
        tela_pronta(pg, 'avisos')
        pg.locator('.fc-aviso', has_text='Passagem da noite').click()
        pg.wait_for_url('**/novo/passagem-de-turno/')
        tela_pronta(pg, 'painel')
        # A conta e a marca. O menu da pessoa abre para dentro da tela (no
        # celular ele saía cortado pela borda: "Trocar senha", "Segurança da
        # conta" e "Sair" quase fora de alcance).
        pg.locator('.fc-usuario .dropdown-toggle').click()
        caixa = pg.locator('.fc-usuario .dropdown-menu').bounding_box()
        assert caixa['x'] >= 0 and caixa['x'] + caixa['width'] <= pg.viewport_size['width'], caixa
        assert pg.evaluate('document.documentElement.scrollWidth') <= pg.viewport_size['width']
        pg.get_by_role('link', name='Segurança da conta').click()
        pg.wait_for_url('**/novo/conta/seguranca')
        tela_pronta(pg, 'seguranca')
        pg.locator('.fc-usuario .dropdown-toggle').click()
        pg.get_by_role('link', name='Trocar senha').click()
        pg.wait_for_url('**/novo/trocar-senha')
        tela_pronta(pg, 'trocar-senha')
        _marca(pg, perfil)
        pg.wait_for_url(re.compile(re.escape(base) + '/novo/?$'))
        tela_pronta(pg, 'inicio')
        # O atalho da passagem no Início: tela nova, sem passar pela antiga.
        pg.locator('.fc-modulo', has_text='Passagem de turno').click()
        pg.wait_for_url('**/novo/passagem-de-turno/')
        tela_pronta(pg, 'painel')
    finally:
        b.close()


def test_o_endereco_antigo_abre_a_tela_nova_com_a_busca_e_o_voltar_funciona(
        servidor_na_estreia, navegador, perfil):
    servidor = servidor_na_estreia
    base = servidor['base']
    [(local,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        # Sem sessão: a tela nova pede o login e volta para ela, com a busca.
        pg.goto(base + f'/demandas/?situacao=atrasada')
        pg.wait_for_url('**/login?next=**')
        pg.fill('input[name=email]', 'admin@e2e.test')
        pg.fill('input[name=password]', SENHA)
        pg.click('button[type=submit]')
        pg.wait_for_url('**/novo/demandas/?situacao=atrasada')
        tela_pronta(pg, 'demandas')
        # Os endereços antigos, com parâmetro no caminho e na busca.
        for antigo, novo, nome in (
                (f'/cadastros/locais/{local}?inativos=1', f'/novo/cadastros/locais/{local}?inativos=1',
                 'local'),
                (f'/rotas/locais/{local}', f'/novo/rotas/locais/{local}', None),
                (f'/passagem-de-turno/turno?client_id={local}',
                 f'/novo/passagem-de-turno/turno?client_id={local}', 'passagem'),
                ('/chamados/', '/novo/chamados/', 'chamados')):
            pg.goto(base + antigo)
            pg.wait_for_selector(f'[data-tela-pronta="{nome}"]' if nome else '[data-tela-pronta]',
                                 state='attached')
            assert _caminho(pg, base) == novo, antigo
            assert pg.locator('text=Tentar de novo').count() == 0, antigo
        # Voltar e avançar: o redirecionamento não deixa a tela antiga no
        # histórico (voltar não cai num endereço que joga para a frente).
        pg.goto(base + '/')
        tela_pronta(pg, 'inicio')
        pg.goto(base + '/chamados/')
        tela_pronta(pg, 'chamados')
        pg.get_by_role('link', name=re.compile('Abrir chamado|Novo chamado')).first.click()
        pg.wait_for_url('**/novo/chamados/novo**')
        pg.go_back()
        pg.wait_for_url('**/novo/chamados/')
        tela_pronta(pg, 'chamados')
        pg.go_back()
        pg.wait_for_url(re.compile(re.escape(base) + '/novo/?$'))
        tela_pronta(pg, 'inicio')
        pg.go_forward()
        pg.wait_for_url('**/novo/chamados/')
        tela_pronta(pg, 'chamados')
    finally:
        b.close()


def test_o_campo_cai_no_aplicativo_novo_e_o_qr_lido_chega_ao_turno(
        servidor_na_estreia, navegador, perfil):
    servidor = servidor_na_estreia
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'ana@e2e.test')
        assert _caminho(pg, base) == '/novo/app'
        pg.get_by_text('Ler o QR do local').first.wait_for()
        # O QR impresso (``/q/<código>``) lido pela câmera do celular: o
        # servidor leva ao turno, na tela nova, com o ponto lido.
        pg.goto(base + '/q/' + servidor['qr'])
        pg.wait_for_url(f"**/novo/app/turno?ponto={servidor['qr']}")
        tela_pronta(pg, 'turno')
        assert pg.get_by_text('Porta do banheiro').first.is_visible()
        # "Abrir o site" leva ao Início novo.
        pg.locator('.fc-app-pessoa').click()
        pg.get_by_role('link', name='Abrir o site').click()
        pg.wait_for_url(re.compile(re.escape(base) + '/novo/?$'))
        tela_pronta(pg, 'inicio')
        # E o "Aplicativo de campo" do menu volta ao aplicativo novo.
        if perfil == 'celular':
            pg.get_by_role('button', name='Menu').click()
        pg.locator('.fc-lat-item', has_text='Aplicativo de campo').click()
        pg.wait_for_url('**/novo/app')
        pg.get_by_text('Ler o QR do local').first.wait_for()
    finally:
        b.close()


def test_a_trava_da_troca_de_senha_leva_a_tela_nova_e_solta_depois(
        servidor_na_estreia, navegador, perfil):
    servidor = servidor_na_estreia
    base = servidor['base']
    _gravar(servidor, 'UPDATE users SET must_change_password = 1 WHERE id = ?',
            _id(servidor, 'gerente@e2e.test'))
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'gerente@e2e.test')
        tela_pronta(pg, 'trocar-senha')
        assert _caminho(pg, base) == '/novo/trocar-senha'
        assert pg.get_by_text('Este é o seu primeiro acesso').is_visible()
        # Qualquer outra tela (antiga ou nova) traz de volta.
        for outra in ('/chamados/', '/novo/chamados/', '/'):
            pg.goto(base + outra)
            pg.wait_for_url('**/novo/trocar-senha')
            tela_pronta(pg, 'trocar-senha')
        # O menu aparece, como na tela antiga; clicar num item (sem
        # recarregar) também traz de volta: a API recusa (403) e diz a tela.
        if perfil == 'celular':
            pg.get_by_role('button', name='Menu').click()
        pg.locator('.fc-lat-item', has_text='Painel').click()
        pg.wait_for_url('**/novo/trocar-senha')
        tela_pronta(pg, 'trocar-senha')
        pg.fill('#atual', SENHA)
        pg.fill('#nova', 'Nova-senha-do-e2e-7')
        pg.fill('#confirma', 'Nova-senha-do-e2e-7')
        pg.get_by_role('button', name='Salvar senha').click()
        pg.wait_for_url(re.compile(re.escape(base) + '/novo/?$'))
        tela_pronta(pg, 'inicio')
        pg.wait_for_selector('.alert:has-text("Senha trocada.")')
        assert servidor['sql']('SELECT must_change_password FROM users WHERE id = ?',
                               _id(servidor, 'gerente@e2e.test')) == [(0,)]
    finally:
        b.close()


def test_o_cliente_ativa_a_segunda_etapa_na_tela_nova_e_chega_ao_portal(
        servidor_na_estreia, navegador, perfil):
    """A conta de cliente nasce sem a segunda etapa (obrigatória para ela):
    a trava leva à tela nova de segurança, que diz o porquê; ativada, o
    portal novo abre."""
    from facilities.core import totp
    servidor = servidor_na_estreia
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'cliente@e2e.test')
        tela_pronta(pg, 'seguranca')
        assert _caminho(pg, base) == '/novo/conta/seguranca'
        assert pg.locator('.alert-warning',
                          has_text='Para usar o portal, ative antes a segunda etapa').is_visible()
        pg.goto(base + '/cliente/')
        pg.wait_for_url('**/novo/conta/seguranca')
        tela_pronta(pg, 'seguranca')
        segredo = pg.locator('code.user-select-all').inner_text().strip()
        pg.fill('#codigo', totp.codigo(segredo))
        pg.fill('#senha', SENHA)
        pg.get_by_role('button', name='Ativar a segunda etapa').click()
        pg.wait_for_selector('.alert:has-text("Segunda etapa ativada.")')
        assert pg.locator('.alert-warning').count() == 0
        # A marca leva ao portal novo; o endereço antigo do portal também.
        _marca(pg, perfil)
        pg.wait_for_url('**/novo/cliente/')
        tela_pronta(pg, 'portal-inicio')
        pg.goto(base + '/cliente/cobrancas?aba=qr')
        pg.wait_for_url('**/novo/cliente/cobrancas?aba=qr')
        pg.wait_for_selector('[data-tela-pronta]', state='attached')
    finally:
        b.close()


def test_o_aplicativo_instalado_abre_na_tela_nova_com_e_sem_sinal(
        servidor_na_estreia, navegador, perfil):
    """O aplicativo instalado abre em ``/app/?origem=app`` (o manifesto não
    mudou). Com sinal, o servidor leva à tela nova; sem sinal, o service
    worker abre a cópia da tela nova — e não a cópia velha da antiga."""
    servidor = servidor_na_estreia
    base = servidor['base']
    copias = ("caches.open('trino-telas').then((c) => c.keys())"
              ".then((k) => k.map((r) => new URL(r.url).pathname))")
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'ana@e2e.test')
        esperar(pg, '!!(navigator.serviceWorker && navigator.serviceWorker.controller)')
        pg.goto(base + '/app/?origem=app')
        pg.wait_for_url('**/novo/app?origem=app')
        pg.get_by_text('Ler o QR do local').first.wait_for()
        pg.wait_for_load_state('networkidle')
        pg.goto(base + '/app/turno')
        pg.wait_for_url('**/novo/app/turno')
        tela_pronta(pg, 'turno')
        pg.wait_for_load_state('networkidle')
        guardadas = pg.evaluate(copias)
        assert '/novo/app' in guardadas and '/novo/app/turno' in guardadas
        assert '/app/' not in guardadas and '/app/turno' not in guardadas
        # Sem sinal: o endereço de sempre do aplicativo abre a tela nova.
        ctx.set_offline(True)
        servidor['desligar']()
        pg.goto(base + '/app/?origem=app')
        pg.wait_for_url('**/novo/app?origem=app')
        pg.get_by_text('Ler o QR do local').first.wait_for()
        pg.goto(base + '/app/turno')
        pg.wait_for_url('**/novo/app/turno')
        tela_pronta(pg, 'turno')
        assert pg.locator('.fc-local-turno').count() == 2
        assert pg.locator('.fc-app-rede', has_text='Sem sinal').is_visible()
        servidor['religar']()
        ctx.set_offline(False)
    finally:
        b.close()


def test_o_celular_que_ja_usava_o_aplicativo_no_dia_da_estreia_e_no_dia_de_desfazer(
        servidor, navegador, perfil):
    """O aparelho já tem a cópia das telas ANTIGAS quando a estreia liga.
    Sem sinal, o endereço de sempre do aplicativo abre a última tela que o
    servidor entregou com sinal: a nova, depois da estreia; a antiga de
    novo, se a estreia for desligada (``TELAS_NOVAS_PADRAO=0``)."""
    if not os.path.exists(MANIFESTO):
        pytest.skip('telas novas não compiladas: rode "npm run build" em frontend/')
    base = servidor['base']
    copias = ("caches.open('trino-telas').then((c) => c.keys())"
              ".then((k) => k.map((r) => new URL(r.url).pathname))")
    b, ctx = abrir_contexto(navegador, perfil)

    def sem_sinal():
        ctx.set_offline(True)
        servidor['desligar']()

    def com_sinal(estreia):
        servidor['religar'](TELAS_NOVAS_PADRAO=estreia)
        ctx.set_offline(False)

    try:
        pg = ctx.new_page()
        # Antes da estreia: as telas antigas, com cópia no aparelho.
        entrar(pg, base, 'ana@e2e.test')
        assert _caminho(pg, base) == '/app/'
        esperar(pg, '!!(navigator.serviceWorker && navigator.serviceWorker.controller)')
        for tela in ('/app/?origem=app', '/app/turno'):
            pg.goto(base + tela)
            pg.wait_for_load_state('networkidle')
        assert {'/app/', '/app/turno'} <= set(pg.evaluate(copias))

        # O deploy da estreia: com sinal, o servidor leva às telas novas.
        servidor['desligar']()
        com_sinal('1')
        pg.goto(base + '/app/?origem=app')
        pg.wait_for_url('**/novo/app?origem=app')
        pg.get_by_text('Ler o QR do local').first.wait_for()
        pg.wait_for_load_state('networkidle')
        pg.goto(base + '/app/turno')
        pg.wait_for_url('**/novo/app/turno')
        tela_pronta(pg, 'turno')
        pg.wait_for_load_state('networkidle')
        # Sem sinal: a tela nova — não a cópia antiga que ficou no aparelho.
        sem_sinal()
        pg.goto(base + '/app/?origem=app')
        pg.wait_for_url('**/novo/app?origem=app')
        pg.get_by_text('Ler o QR do local').first.wait_for()
        pg.goto(base + '/app/turno')
        pg.wait_for_url('**/novo/app/turno')
        tela_pronta(pg, 'turno')
        assert pg.locator('.fc-local-turno').count() == 2

        # Desfazer a estreia: com sinal, as telas antigas atendem de novo…
        com_sinal('0')
        for tela in ('/app/?origem=app', '/app/turno'):
            pg.goto(base + tela)
            pg.wait_for_load_state('networkidle')
            assert _caminho(pg, base) == tela
        # …e, sem sinal, é a cópia delas que abre.
        sem_sinal()
        pg.goto(base + '/app/turno')
        pg.wait_for_selector('.fc-local-turno')
        assert _caminho(pg, base) == '/app/turno'
        assert pg.locator('[data-tela-pronta]').count() == 0     # a tela antiga
        com_sinal('0')
    finally:
        b.close()
