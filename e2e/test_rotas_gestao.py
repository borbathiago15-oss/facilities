"""A rotina dos locais pela gestão, num navegador de verdade (celular e PC),
nas telas de React (Fase 3b: ``/novo/...``): o checklist, a rota com atividades e escala, a biblioteca com a
rota pronta aplicada, a planilha do cliente e os feriados. Os recados são os
da regra do servidor, e nenhuma tela rola de lado."""
import re

from conftest import abrir, abrir_contexto, entrar


def _id(servidor, nome):
    return servidor['sql']('SELECT id FROM clients WHERE name = ?', nome)[0][0]


def _sem_rolagem(pg, onde):
    # Mede só com a página inteira carregada: com a máquina ocupada, o CSS
    # ainda chegando deixa a tabela sem estilo, mais larga que a tela.
    pg.wait_for_load_state('load')
    largura = pg.evaluate('document.documentElement.scrollWidth')
    assert largura <= pg.viewport_size['width'], f'{onde} rola de lado ({largura}px)'


def _pronta(pg, nome):
    """Depois de um envio, a tela desenha de novo: espera ela (as páginas do
    servidor, como o login, já chegam carregadas)."""
    if '/novo/' in pg.url:
        pg.wait_for_selector(f'[data-tela-pronta="{nome}"]', state='attached')


def test_checklist_rota_atividade_e_escala(servidor, navegador, perfil, rotas):
    base = servidor['base']
    cid = _id(servidor, 'GL Armazém 1')
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + rotas + '/rotas/', 'rotas-inicio')
        _sem_rolagem(pg, 'o início')
        pg.locator('.fc-local', has_text='GL Armazém 1').get_by_role('link', name='Rotas e checklists').click()
        pg.wait_for_selector('text=Checklists desta operação')
        _pronta(pg, 'rotas-local')
        assert pg.url.startswith(base + rotas + f'/rotas/locais/{cid}')
        # O checklist novo: cria, escreve a pergunta e publica.
        pg.fill('#novock', 'Checklist do e2e')
        pg.get_by_role('button', name='Criar', exact=True).click()
        pg.wait_for_selector('text=Ainda não publicado.')
        _pronta(pg, 'rotas-modelo')
        pg.fill('#t0', 'Pia limpa?')
        pg.fill('#cf0', 'Esfregue a cuba')
        pg.get_by_role('button', name='Publicar a primeira versão').click()
        pg.wait_for_selector('text=Versão 1 publicada')
        _pronta(pg, 'rotas-modelo')
        assert pg.locator('text=Código:').count() == 1
        _sem_rolagem(pg, 'o checklist')
        # A rota do zero, pelo caminho de migalhas até o local.
        pg.locator('.breadcrumb').get_by_role('link', name='GL Armazém 1').click()
        pg.wait_for_selector('text=Criar rota do zero')
        _pronta(pg, 'rotas-local')
        pg.locator('summary', has_text='Criar rota do zero').click()
        pg.fill('#rnome', 'Rota do e2e')
        pg.fill('#rturno', 'Manhã')
        pg.get_by_role('button', name='Criar rota').click()
        pg.wait_for_selector('text=Rota criada. Agora inclua as atividades')
        _pronta(pg, 'rotas-rota')
        _sem_rolagem(pg, 'a rota')
        # As atividades (o formulário já vem aberto na rota sem atividade).
        pg.locator('.fc-ponto-opcao', has_text='Porta do banheiro').locator('input').check()
        pg.select_option('#imnovo', label='Checklist do e2e')
        pg.fill('#ihnovo', '08:00, 10:00')
        pg.get_by_role('button', name='Incluir', exact=True).click()
        pg.wait_for_selector('text=Atividade incluída na rota.')
        _pronta(pg, 'rotas-rota')
        assert pg.locator('text=Horários: 08:00, 10:00').count() == 1
        # A escala.
        pg.locator('summary', has_text='+ Escalar pessoa').click()
        pg.select_option('#epes', label='Ana Souza — Encarregado')
        pg.get_by_role('button', name='Escalar', exact=True).click()
        pg.wait_for_selector('text=Ana Souza entrou na escala desta rota.')
        _pronta(pg, 'rotas-rota')
        assert servidor['sql']("SELECT COUNT(*) FROM rota_escalas e JOIN rotas r ON r.id = e.rota_id "
                               "WHERE r.nome = 'Rota do e2e' AND e.is_active") == [(1,)]
        # O dia do local.
        pg.locator('.breadcrumb').get_by_role('link', name='GL Armazém 1').click()
        _pronta(pg, 'rotas-local')
        pg.get_by_role('link', name='Acompanhar hoje').click()
        pg.wait_for_selector('text=Aderência à rota')
        _pronta(pg, 'rotas-dia')
        _sem_rolagem(pg, 'o dia')
    finally:
        b.close()


def test_biblioteca_rota_pronta_e_planilha(servidor, navegador, perfil, rotas):
    from facilities.rotas.plano_limpeza import caminho_da_planilha_trino_frio
    base = servidor['base']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + rotas + '/rotas/biblioteca', 'rotas-biblioteca')
        pg.get_by_role('button', name='Instalar na biblioteca').click()
        pg.wait_for_selector('text=modelos instalados')
        _pronta(pg, 'rotas-biblioteca')
        _sem_rolagem(pg, 'a biblioteca')
        # Aplicar uma rota pronta no local 2: escolhe, vê a prévia, cria.
        cid = _id(servidor, 'GL Armazém 2')
        abrir(pg, base + rotas + f'/rotas/locais/{cid}/rota-pronta', 'rotas-aplicar')
        pg.select_option('#escolha', index=1)
        pg.get_by_role('button', name='Ver a prévia').click()
        pg.wait_for_selector('text=A rota que será criada')
        _pronta(pg, 'rotas-aplicar')
        _sem_rolagem(pg, 'aplicar a rota pronta')
        pg.get_by_role('button', name='Criar a rota nesta operação').click()
        pg.wait_for_selector('text=Falta a escala: quem faz esta rota.')
        _pronta(pg, 'rotas-rota')
        assert '/rotas/' in pg.url and pg.url.startswith(base + rotas + '/rotas/')
        # A planilha do cliente no local 3: a prévia e o "Criar".
        cid = _id(servidor, 'GL Armazém 3')
        abrir(pg, base + rotas + f'/rotas/locais/{cid}/importar-plano', 'rotas-importar-plano')
        pg.set_input_files('#arquivo', caminho_da_planilha_trino_frio())
        pg.get_by_role('button', name='Ver a prévia').click()
        pg.wait_for_selector('text=Responsável: ROSA')
        _sem_rolagem(pg, 'a prévia da planilha')
        pg.get_by_role('button', name='Criar blocos, checklists e rotas nesta operação').click()
        pg.wait_for_selector('text=Plano importado: 8 rota(s)')
        _pronta(pg, 'rotas-local')
        assert servidor['sql']('SELECT COUNT(*) FROM rotas WHERE client_id = ?', cid)[0][0] >= 8
    finally:
        b.close()


def test_feriados_do_local(servidor, navegador, perfil, rotas):
    base = servidor['base']
    cid = _id(servidor, 'GL Armazém 1')
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + rotas + f'/rotas/locais/{cid}/feriados?ano=2030', 'rotas-feriados')
        pg.get_by_role('heading', name='Feriados de 2030').wait_for()
        pg.fill('#fdata', '2030-07-02')
        pg.fill('#fnome', 'Independência da Bahia')
        pg.get_by_role('button', name='Cadastrar').click()
        pg.wait_for_selector('text=Independência da Bahia (02/07/2030) cadastrado.')
        _pronta(pg, 'rotas-feriados')
        linha = pg.locator('.fc-cartao.p-0 > div', has_text='Independência da Bahia')
        assert 'desta operação' in linha.inner_text()
        _sem_rolagem(pg, 'os feriados')
        linha.get_by_role('button', name='Remover').click()
        pg.wait_for_selector('text=Feriado removido.')
        _pronta(pg, 'rotas-feriados')
        assert servidor['sql']("SELECT COUNT(*) FROM feriados WHERE nome = 'Independência da Bahia'") == [(0,)]
        # O ano seguinte, pelo botão.
        pg.get_by_role('link', name='2031').click()
        pg.get_by_role('heading', name='Feriados de 2031').wait_for()
    finally:
        b.close()


def _filtro(pg, seletor, valor):
    """Escolhe no filtro e espera a tela redesenhar com ele (a troca busca de
    novo: a tela passa por "Carregando…" antes de voltar)."""
    import time
    from urllib.parse import unquote_plus
    pg.select_option(seletor, valor)
    for _ in range(100):
        campo = pg.locator(seletor)
        if campo.count() == 1 and campo.input_value() == valor and valor in unquote_plus(pg.url):
            return
        time.sleep(0.1)
    raise AssertionError(f'{seletor} não ficou em {valor!r} ({pg.url})')


def test_rotas_ao_vivo_por_cliente_local_e_turno(servidor, navegador, perfil, rotas):
    """Rotas ao vivo (27/12/2026): o gestor abre pelo início das rotas, vê as
    rotas de hoje por cliente › local › turno › auxiliar, e filtra por cliente
    e por local — um cliente não se mistura com outro."""
    base = servidor['base']
    a1, a2 = _id(servidor, 'GL Armazém 1'), _id(servidor, 'GL Armazém 2')
    gl = servidor['sql']('SELECT id FROM contratantes WHERE nome = ?', 'Grupo GL')[0][0]
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + rotas + '/rotas/', 'rotas-inicio')
        pg.get_by_role('link', name='Rotas ao vivo').click()
        pg.wait_for_url('**/rotas/ao-vivo')
        _pronta(pg, 'rotas-ao-vivo')
        pg.get_by_role('heading', name='Rotas ao vivo', exact=True).wait_for()
        assert 'atualiza sozinha a cada 1 min' in pg.get_by_test_id('atualizado').inner_text()
        # No menu, a tela é do item "Rotina das operações".
        assert pg.locator('.fc-lat-item.ativo').all_inner_texts() == ['Rotina das operações']
        # Todos os locais da carteira: cada um debaixo do cliente dele.
        do_gl = pg.get_by_test_id(f'cliente-{gl}')
        assert 'Grupo GL' in do_gl.get_by_role('heading', level=2).inner_text()
        assert do_gl.get_by_test_id(f'local-{a1}').count() == 1
        assert do_gl.get_by_test_id(f'local-{a2}').count() == 0
        assert pg.get_by_test_id(f'local-{a2}').count() == 1        # sem cliente ligado
        # A rota da Ana no Armazém 1, no turno dela, com a conta das paradas.
        um = pg.get_by_test_id(f'local-{a1}')
        turno = um.get_by_test_id(f'turno-{a1}-1º Turno')
        assert 'das 00:00 às 23:59' in turno.get_by_role('heading', level=4).inner_text()
        assert 'das paradas do turno feitas' in turno.inner_text()
        rota = turno.locator('.rv-rota', has_text='Limpeza 2º andar')
        assert 'Ana Souza' in rota.inner_text() and 'feita' in rota.inner_text()
        # Teste de estresse 4: o texto do cartão não sai colado — cada número
        # com o rótulo dele ("2 de 4 feitas; 2 pendentes"), e cada fato da rota
        # (última parada, o que está devendo, a próxima) na linha dele.
        texto = rota.inner_text()
        assert not re.search(r'(feitas?|pendentes?|atrasadas?|não feitas?|desvios?)\d', texto), texto
        fatos = rota.get_by_test_id(re.compile(r'^onde-rota-\d+$')).locator('p')
        assert fatos.count() >= 1
        for i in range(fatos.count()):
            assert re.match(r'^(Última parada feita|Está devendo|Próxima parada|Terminou|'
                            r'Encerrada|Nenhuma parada feita|Passou no ponto)',
                            fatos.nth(i).inner_text()), fatos.nth(i).inner_text()
        assert 'data completa (dia/mês/ano)' in pg.locator('main').inner_text()
        _sem_rolagem(pg, 'as rotas ao vivo')
        # Só o cliente Grupo GL: o Armazém 2 (de outro grupo) sai da tela e do filtro.
        _filtro(pg, '#rv-cliente', str(gl))
        pg.wait_for_url(f'**/rotas/ao-vivo?cliente={gl}')
        pg.get_by_test_id(f'local-{a1}').wait_for()
        assert pg.get_by_test_id(f'local-{a2}').count() == 0
        assert pg.locator('#rv-local option').all_inner_texts() == [
            'Todas as operações deste cliente', 'GL Armazém 1']
        # Um local só, e o turno dele.
        _filtro(pg, '#rv-local', str(a1))
        pg.wait_for_url(f'**/rotas/ao-vivo?cliente={gl}&local={a1}')
        _filtro(pg, '#rv-turno', '1º Turno')
        pg.wait_for_url(f'**/rotas/ao-vivo?cliente={gl}&local={a1}&turno=*')
        pg.get_by_test_id(f'turno-{a1}-1º Turno').wait_for()
        _sem_rolagem(pg, 'as rotas ao vivo filtradas')
        # O detalhe é a tela do dia do local, que traz o caminho de volta.
        pg.get_by_role('link', name='Ver o dia desta operação, parada por parada').click()
        pg.wait_for_url(f'**/rotas/locais/{a1}/dia')
        _pronta(pg, 'rotas-dia')
        assert pg.get_by_role('link', name='Rotas ao vivo desta operação').get_attribute('href').endswith(
            f'/rotas/ao-vivo?local={a1}')
    finally:
        b.close()
