"""O Início, os avisos, a segurança da conta, a troca de senha e as pessoas e
os locais do administrador, num navegador de verdade (celular e PC), nas
telas de React (Fase 6a: ``/novo/...``). O segredo da segunda etapa e a
senha temporária não voltam depois de sair da tela, e nenhuma tela rola de
lado. O login continua no servidor."""
import re
import sqlite3
from datetime import datetime

from conftest import abrir, abrir_contexto, entrar, esperar, saudacao, tela_pronta
from servidor import SENHA


def _sem_rolagem(pg, onde):
    # Mede só com a página inteira carregada: com a máquina ocupada, o CSS
    # ainda chegando deixa a tabela sem estilo, mais larga que a tela.
    pg.wait_for_load_state('load')
    largura = pg.evaluate('document.documentElement.scrollWidth')
    assert largura <= pg.viewport_size['width'], f'{onde} rola de lado ({largura}px)'


def _recado(pg, texto, nome):
    pg.wait_for_selector(f'.alert:has-text("{texto}")')
    tela_pronta(pg, nome)


def _guardado(pg):
    """Tudo o que a tela deixou no aparelho e no histórico."""
    return pg.evaluate('JSON.stringify([history.state, Object.entries(localStorage),'
                       ' Object.entries(sessionStorage)])')


def _avisar(servidor, email, titulo, link):
    [(uid,)] = servidor['sql']('SELECT id FROM users WHERE email_index = ?',
                               servidor['indice'](email))
    con = sqlite3.connect(servidor['banco'])
    try:
        con.execute("INSERT INTO notifications (user_id, notification_type, title, message, link,"
                    " status, created_at) VALUES (?, 'geral', ?, 'Veja no sistema.', ?, 'unread', ?)",
                    (uid, titulo, link, datetime.utcnow().isoformat(sep=' ')))
        con.commit()
    finally:
        con.close()


def test_o_inicio_e_os_avisos(servidor, navegador, perfil, conta):
    base = servidor['base']
    _avisar(servidor, 'admin@e2e.test', 'Chamado novo no GL', '/chamados/')
    _avisar(servidor, 'admin@e2e.test', 'Pendência da noite', '/passagem-de-turno/')
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + conta + '/', 'inicio')
        assert pg.get_by_role('heading', name=saudacao('Administrador')).is_visible()
        assert pg.get_by_role('heading', name='O que espera você hoje').is_visible()
        assert pg.locator('text=Primeiros passos do administrador').is_visible()
        _sem_rolagem(pg, 'o início')
        pg.get_by_role('link', name='Ver a fila inteira').click()
        pg.wait_for_url(f'**{conta}/demandas/')

        abrir(pg, base + conta + '/avisos', 'avisos')
        assert pg.locator('.fc-aviso.nao-lido').count() == 2
        _sem_rolagem(pg, 'os avisos')
        pg.get_by_role('button', name='Marcar todos como lidos').click()
        esperar(pg, "document.querySelectorAll('.fc-aviso').length === 2 && "
                    "document.querySelectorAll('.fc-aviso.nao-lido').length === 0")
        tela_pronta(pg, 'avisos')
        assert pg.get_by_role('button', name='Marcar todos como lidos').count() == 0
        assert servidor['sql']("SELECT count(*) FROM notifications WHERE status = 'unread' "
                               "AND title IN ('Chamado novo no GL', 'Pendência da noite')") == [(0,)]
        # Abrir o aviso leva ao link dele (na tela nova, à tela nova).
        pg.locator('.fc-aviso', has_text='Chamado novo no GL').click()
        pg.wait_for_url(f'**{conta}/chamados/')
    finally:
        b.close()


def test_a_segunda_etapa_e_a_troca_de_senha(servidor, navegador, perfil, conta):
    from facilities.core import totp
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'sueli@e2e.test')
        abrir(pg, base + conta + '/conta/seguranca', 'seguranca')
        segredo = pg.locator('code.user-select-all').inner_text().strip()
        assert re.fullmatch(r'[A-Z2-7]{32}', segredo)
        assert pg.locator('.fc-qr-totp').bounding_box()['width'] > 100
        _sem_rolagem(pg, 'a segurança da conta')
        # Ativar pede a senha atual: com ela errada, nada muda.
        assert pg.get_by_label('Sua senha atual').get_attribute('type') == 'password'
        pg.fill('#codigo', totp.codigo(segredo))
        pg.fill('#senha', 'senha-errada')
        pg.get_by_role('button', name='Ativar a segunda etapa').click()
        _recado(pg, 'A senha atual não confere.', 'seguranca')
        pg.fill('#codigo', '000000')
        pg.fill('#senha', SENHA)
        pg.get_by_role('button', name='Ativar a segunda etapa').click()
        _recado(pg, 'O código não confere.', 'seguranca')
        # O mesmo segredo depois da recusa.
        assert pg.locator('code.user-select-all').inner_text().strip() == segredo
        pg.fill('#codigo', totp.codigo(segredo))
        pg.fill('#senha', SENHA)
        pg.get_by_role('button', name='Ativar a segunda etapa').click()
        _recado(pg, 'Segunda etapa ativada. A partir de agora', 'seguranca')
        assert pg.locator('text=Segunda etapa ativada.').first.is_visible()
        assert pg.locator('code.user-select-all').count() == 0
        assert segredo not in pg.content() and segredo not in _guardado(pg)
        assert servidor['sql']('SELECT totp_ativo FROM users WHERE email_index = ?',
                               servidor['indice']('sueli@e2e.test')) == [(1,)]
        pg.fill('#senha', 'senha-errada')
        pg.get_by_role('button', name='Desativar a segunda etapa').click()
        _recado(pg, 'A senha não confere.', 'seguranca')
        pg.fill('#senha', SENHA)
        pg.get_by_role('button', name='Desativar a segunda etapa').click()
        _recado(pg, 'Segunda etapa desativada.', 'seguranca')

        abrir(pg, base + conta + '/trocar-senha', 'trocar-senha')
        _sem_rolagem(pg, 'a troca de senha')
        pg.fill('#atual', 'senha-errada')
        pg.fill('#nova', 'Nova-senha-do-e2e-7')
        pg.fill('#confirma', 'Nova-senha-do-e2e-7')
        pg.get_by_role('button', name='Salvar senha').click()
        _recado(pg, 'A senha atual não confere.', 'trocar-senha')
        pg.fill('#atual', SENHA)
        pg.fill('#nova', 'Nova-senha-do-e2e-7')
        pg.fill('#confirma', 'Nova-senha-do-e2e-7')
        pg.get_by_role('button', name='Salvar senha').click()
        # (O roteador das telas novas escreve o Início como /novo, sem a barra.)
        pg.wait_for_url(re.compile(re.escape(base + conta) + '/?$'))
        _recado(pg, 'Senha trocada.', 'inicio')
        # A senha nova abre o sistema noutro aparelho.
        outra = ctx.browser.new_context().new_page()
        outra.goto(base + '/login')
        outra.fill('input[name=email]', 'sueli@e2e.test')
        outra.fill('input[name=password]', 'Nova-senha-do-e2e-7')
        outra.click('button[type=submit]')
        outra.wait_for_load_state('networkidle')
        assert '/login' not in outra.url
    finally:
        b.close()


def _senha_do_recado(pg):
    texto = pg.locator('.alert-success', has_text='Senha temporária').first.inner_text()
    return re.search(r'Senha temporária(?: de [^:]+)?: (\S+)', texto).group(1)


def test_as_pessoas_e_os_locais(servidor, navegador, perfil, conta):
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + conta + '/admin/usuarios', 'pessoas')
        assert pg.get_by_role('heading', name='Pessoas').is_visible()
        _sem_rolagem(pg, 'as pessoas')
        pg.locator('summary', has_text='Cadastrar pessoa').click()
        novo = pg.locator('details', has=pg.locator('summary', has_text='Cadastrar pessoa'))
        novo.locator('input[name=name]').fill('Paula do E2E')
        novo.locator('input[name=email]').fill('paula@e2e.test')
        novo.locator('select[name=role]').select_option('supervisor')
        novo.locator('label', has_text='GL Armazém 1').locator('input').check()
        novo.get_by_role('button', name='Cadastrar').click()
        _recado(pg, 'Cadastro de Paula do E2E criado. Senha temporária:', 'pessoas')
        senha = _senha_do_recado(pg)
        assert re.fullmatch(r'[a-km-zA-HJ-NP-Z2-9]{12}', senha)
        assert senha not in _guardado(pg)
        # A senha temporária abre o sistema e pede a troca.
        outra = ctx.browser.new_context().new_page()
        outra.goto(base + '/login')
        outra.fill('input[name=email]', 'paula@e2e.test')
        outra.fill('input[name=password]', senha)
        outra.click('button[type=submit]')
        outra.wait_for_url('**/trocar-senha')
        # Saiu da tela e voltou: a senha não aparece de novo.
        abrir(pg, base + conta + '/admin/contratos', 'locais')
        abrir(pg, base + conta + '/admin/usuarios', 'pessoas')
        assert pg.locator('.alert', has_text='Senha temporária').count() == 0
        assert senha not in pg.content()

        paula = pg.locator('details', has=pg.locator('summary', has_text='Paula do E2E'))
        paula.locator('summary').click()
        paula.locator('input[name=name]').fill('Paula Editada')
        paula.get_by_role('button', name='Salvar').click()
        _recado(pg, 'Cadastro de Paula Editada atualizado.', 'pessoas')
        paula = pg.locator('details', has=pg.locator('summary', has_text='Paula Editada'))
        paula.locator('summary').click()
        # Gerar a senha pede a senha do próprio administrador: errada, nada muda.
        gerar = paula.locator('form', has=pg.get_by_role('button', name='Gerar senha temporária'))
        gerar.get_by_label('Sua senha atual').fill('senha-errada')
        paula.get_by_role('button', name='Gerar senha temporária').click()
        pg.get_by_role('button', name='Sim, gerar a senha').click()
        _recado(pg, 'A sua senha não confere. Nada foi alterado.', 'pessoas')
        paula = pg.locator('details', has=pg.locator('summary', has_text='Paula Editada'))
        if paula.get_attribute('open') is None:
            paula.locator('summary').click()
        gerar = paula.locator('form', has=pg.get_by_role('button', name='Gerar senha temporária'))
        gerar.get_by_label('Sua senha atual').fill(SENHA)
        paula.get_by_role('button', name='Gerar senha temporária').click()
        pg.get_by_role('button', name='Sim, gerar a senha').click()
        _recado(pg, 'Senha temporária de Paula Editada:', 'pessoas')
        assert _senha_do_recado(pg) != senha

        abrir(pg, base + conta + '/admin/contratos', 'locais')
        assert pg.get_by_role('heading', name='Operações').is_visible()
        _sem_rolagem(pg, 'os locais')
        pg.locator('summary', has_text='Cadastrar operação').click()
        cad = pg.locator('details', has=pg.locator('summary', has_text='Cadastrar operação'))
        cad.locator('input[name=name]').fill('CD do E2E')
        cad.locator('input[name=cost_center]').fill('E2E-01')
        cad.get_by_role('button', name='Cadastrar').click()
        _recado(pg, 'Operação CD do E2E cadastrada.', 'locais')
        local = pg.locator('details', has=pg.locator('summary', has_text='CD do E2E'))
        local.locator('summary').click()
        assert local.locator('text=CC E2E-01').count() == 1
        _sem_rolagem(pg, 'os locais abertos')
        local.get_by_role('link', name='Estrutura (setores, ambientes, QR)').click()
        pg.wait_for_url(f'**{conta}/cadastros/locais/*')
    finally:
        b.close()


def test_o_ver_como(servidor, navegador, perfil, conta):
    """Teste 360 (26/12/2026), item 6: o administrador vê o sistema como a
    Sueli sem senha temporária — a faixa do modo em toda tela, o envio
    bloqueado no "só ver", a volta ao Administrador e o registro."""
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + conta + '/admin/usuarios', 'pessoas')
        assert pg.locator('text=Ninguém usou o "Ver como" ainda.').is_visible()
        pg.locator('summary', has_text='Sueli Supervisora').click()
        pg.get_by_role('button', name='Ver como Sueli Supervisora, só para ver').click()
        pg.wait_for_url('**/novo/app')
        pg.get_by_role('heading', name=saudacao('Sueli')).wait_for()
        faixa = pg.get_by_test_id('faixa-ver-como')
        faixa.wait_for()
        assert 'está vendo o sistema como Sueli Supervisora (Supervisor)' in faixa.inner_text()
        assert 'Só para ver: os envios ficam bloqueados.' in faixa.inner_text()
        _sem_rolagem(pg, 'o aplicativo no Ver como')
        # A faixa não cobre o topo da tela: o cabeçalho começa onde ela acaba.
        assert pg.evaluate("document.querySelector('.fc-app-topo').getBoundingClientRect().top"
                           " >= document.querySelector('[data-testid=faixa-ver-como]')"
                           ".getBoundingClientRect().bottom - 1")
        # O site é o da Sueli: o menu dela (sem Pessoas), o nome dela, a faixa.
        abrir(pg, base + conta + '/', 'inicio')
        assert pg.get_by_role('heading', name=saudacao('Sueli')).is_visible()
        assert pg.get_by_test_id('faixa-ver-como').is_visible()
        assert pg.locator('#fc-lateral a', has_text='Pessoas e acessos').count() == 0
        _sem_rolagem(pg, 'o início no Ver como')
        # A tela das pessoas é do administrador: a Sueli não abre, e ele, no modo, também não.
        assert pg.evaluate("fetch('/api/v1/admin/usuarios').then(r => r.status)") == 403
        # "Só ver": o envio volta com o recado e nada é gravado.
        abrir(pg, base + conta + '/chamados/novo', 'chamados-novo')
        pg.select_option('select[name=client_id]', label='Grupo GL · GL Armazém 1')
        pg.locator('section[aria-labelledby=quem-avisado] li').first.wait_for()
        pg.fill('input[name=titulo]', 'Envio no modo só ver')
        pg.locator('form button[type=submit]', has_text='Abrir chamado').click()
        pg.wait_for_selector('.alert:has-text("nada foi enviado")')
        assert servidor['sql']("SELECT COUNT(*) FROM chamados WHERE titulo = 'Envio no modo só ver'") \
            == [(0,)]
        # Volta ao Administrador: a faixa some e o registro mostra a entrada e a saída.
        pg.get_by_role('button', name='Voltar ao Administrador').click()
        pg.wait_for_url('**/novo/admin/usuarios')
        tela_pronta(pg, 'pessoas')
        assert pg.get_by_test_id('faixa-ver-como').count() == 0
        linha = pg.locator('section[aria-labelledby=tit-registro-ver-como] tbody tr')
        assert linha.count() == 1
        texto = ' '.join(linha.inner_text().split())
        assert 'Administrador' in texto and 'Sueli Supervisora (Supervisor)' in texto
        assert 'Só ver' in texto and 'Voltou ao Administrador' in texto
        _sem_rolagem(pg, 'o registro do Ver como')
        [(admin, pessoa, perfil_visto, fim, motivo, agir, envios)] = servidor['sql'](
            'SELECT a.name, p.name, r.perfil, r.encerrado_em, r.motivo_fim, r.pode_agir, r.envios'
            ' FROM ver_como_registros r JOIN users a ON a.id = r.admin_id'
            ' JOIN users p ON p.id = r.pessoa_id')
        assert (admin, pessoa, perfil_visto, motivo, agir, envios) == (
            'Administrador', 'Sueli Supervisora', 'supervisor', 'voltou', 0, 0)
        assert fim

        # "Ver e testar envios": pede confirmação, e o chamado fica em nome da Sueli.
        pg.locator('summary', has_text='Sueli Supervisora').click()
        pg.get_by_role('button', name='Ver como Sueli Supervisora e testar envios').click()
        pergunta = pg.get_by_role('alertdialog', name='Confirmação')
        assert 'fica gravado em nome de Sueli Supervisora' in pergunta.inner_text()
        _sem_rolagem(pg, 'a pergunta do Ver como')
        pergunta.get_by_role('button', name='Sim, ver e testar envios').click()
        pg.wait_for_url('**/novo/app')
        pg.get_by_role('heading', name=saudacao('Sueli')).wait_for()
        pg.get_by_test_id('faixa-ver-como').wait_for()
        assert 'Os envios valem' in pg.get_by_test_id('faixa-ver-como').inner_text()
        abrir(pg, base + conta + '/chamados/novo', 'chamados-novo')
        pg.select_option('select[name=client_id]', label='Grupo GL · GL Armazém 1')
        pg.locator('section[aria-labelledby=quem-avisado] li').first.wait_for()
        pg.fill('input[name=titulo]', 'Envio no modo de teste')
        pg.locator('form button[type=submit]', has_text='Abrir chamado').click()
        pg.wait_for_url(re.compile(r'/novo/chamados/\d+$'))
        assert servidor['sql'](
            'SELECT u.name FROM chamados c JOIN users u ON u.id = c.solicitante_id'
            " WHERE c.titulo = 'Envio no modo de teste'") == [('Sueli Supervisora',)]
        # Sair do sistema no modo: é o administrador que sai, e o registro fecha.
        pg.locator('.fc-usuario button.dropdown-toggle').click()
        pg.locator('form[action$="/logout"] button').click()
        pg.wait_for_url('**/login')
        assert servidor['sql'](
            'SELECT motivo_fim, pode_agir, envios FROM ver_como_registros ORDER BY id') == [
            ('voltou', 0, 0), ('saiu', 1, 1)]
        pg.goto(base + conta + '/')
        pg.wait_for_url('**/login**')
    finally:
        b.close()
