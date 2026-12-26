"""Teste 360-2 num navegador de verdade (celular e PC).

O que só o navegador mostra: o "Abrir agora" que parecia morto (a pergunta
era a caixa do navegador, que não aparece em todo aparelho — agora é um
quadro da própria tela, e a resposta traz o link da ordem), o "Rodar a rotina
agora", a prévia da etiqueta com o PDF que BAIXA, e o "Pedir limpeza" do QR
público, que fica aberto até a equipe concluir.
"""
import re

from conftest import abrir, abrir_contexto, contar_quando, entrar, tela_pronta


def _local(servidor):
    [(lid,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
    return lid


def _sem_rolagem(pg, onde):
    largura = pg.evaluate('document.documentElement.scrollWidth')
    assert largura <= pg.viewport_size['width'], f'{onde} rola de lado ({largura}px)'


def _sem_caixa_do_navegador(pg):
    """Nenhuma caixa do navegador pode aparecer: se aparecer, fica na lista
    (e é dispensada, como faz o aparelho que as engole)."""
    caixas = []
    pg.on('dialog', lambda d: (caixas.append(d.message), d.dismiss()))
    return caixas


def test_abrir_agora_da_preventiva_pergunta_na_tela_e_entrega_o_link_da_ordem(
        servidor, navegador, perfil, chamados):
    base, lid = servidor['base'], _local(servidor)
    ordens = "SELECT COUNT(*) FROM chamados WHERE origem = 'preventiva'"
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        caixas = _sem_caixa_do_navegador(pg)
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + chamados + f'/preventiva/locais/{lid}', 'preventiva')
        [(antes,)] = servidor['sql'](ordens)
        pg.get_by_role('button', name='Abrir agora a ordem de Filtro do secador').click()
        pergunta = pg.get_by_role('alertdialog', name='Confirmação')
        assert 'Abrir agora a ordem de Filtro do secador' in pergunta.inner_text()
        assert 'O aviso sai na hora para Caio Técnico.' in pergunta.inner_text()
        _sem_rolagem(pg, 'a pergunta do Abrir agora')
        # Cancelar não abre nada, e o botão volta.
        pergunta.get_by_role('button', name='Cancelar').click()
        assert pg.get_by_role('alertdialog').count() == 0
        assert servidor['sql'](ordens) == [(antes,)]
        # Confirmar abre a ordem; a tela volta com o recado e o link dela.
        pg.get_by_role('button', name='Abrir agora a ordem de Filtro do secador').click()
        pg.get_by_role('button', name='Sim, abrir a ordem agora').click()
        link = pg.get_by_test_id('recado-link')
        link.wait_for(timeout=15000)
        assert servidor['sql'](ordens) == [(antes + 1,)]
        [(cid,)] = servidor['sql'](
            "SELECT id FROM chamados WHERE origem = 'preventiva' ORDER BY id DESC LIMIT 1")
        assert link.inner_text().strip() == f'Abrir a ordem OS-{cid:05d}'
        assert link.get_attribute('href') == f'/novo/chamados/{cid}'
        # Já aberta: o plano mostra a ordem e o botão some (não abre duas).
        assert contar_quando(pg.get_by_role(
            'button', name='Abrir agora a ordem de Filtro do secador'), 0) == 0
        assert pg.get_by_role('link', name=f'OS-{cid:05d}').count() >= 1
        link.click()
        pg.wait_for_selector('text=Manutenção preventiva programada')
        tela_pronta(pg, 'chamado')
        assert pg.url == base + f'/novo/chamados/{cid}'
        assert caixas == []
    finally:
        b.close()


def test_abrir_agora_da_visita_e_rodar_a_rotina_agora(servidor, navegador, perfil, equipes):
    base, lid = servidor['base'], _local(servidor)
    visitas = 'SELECT COUNT(*) FROM visitas'
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        caixas = _sem_caixa_do_navegador(pg)
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + equipes + f'/visitas/locais/{lid}', 'visitas-local')
        # A rotina nunca passou neste servidor de teste: a tela avisa e
        # oferece o botão.
        assert 'A rotina automática está parada.' in pg.get_by_test_id('rotina-parada').inner_text()
        [(antes,)] = servidor['sql'](visitas)
        pg.get_by_role('button', name='Abrir agora a visita Visita semanal').click()
        pergunta = pg.get_by_role('alertdialog', name='Confirmação')
        assert 'Abrir agora a visita Visita semanal' in pergunta.inner_text()
        pg.get_by_role('button', name='Sim, abrir a visita agora').click()
        link = pg.get_by_test_id('recado-link')
        link.wait_for(timeout=15000)
        assert servidor['sql'](visitas) == [(antes + 1,)]
        [(vid,)] = servidor['sql']('SELECT id FROM visitas ORDER BY id DESC LIMIT 1')
        assert link.inner_text().strip() == 'Abrir a visita'
        assert link.get_attribute('href') == f'/novo/app/visitas/{vid}'

        # "Rodar a rotina agora": roda na hora, diz o que fez e a tela passa
        # a mostrar a última passada (com quem a chamou e sem erro).
        tela_pronta(pg, 'visitas-local')
        pg.get_by_role('button', name='Rodar a rotina agora').click()
        pg.wait_for_selector('text=Rotina executada agora:', timeout=20000)
        ultima = pg.get_by_test_id('rotina-ultima')
        ultima.wait_for(timeout=15000)
        assert 'pelo botão "Rodar a rotina agora"' in ultima.inner_text()
        assert 'sem erro' in ultima.inner_text()
        assert pg.get_by_test_id('rotina-parada').count() == 0
        assert servidor['sql']('SELECT origem, ok FROM agendador_execucoes') == [('tela', 1)]
        # Não duplicou a visita que o "Abrir agora" já tinha aberto.
        assert servidor['sql'](visitas) == [(antes + 1,)]
        _sem_rolagem(pg, 'as visitas do local')
        assert caixas == []
    finally:
        b.close()


def test_etiqueta_tem_previa_na_tela_o_pdf_baixa_e_o_link_publico_abre(
        servidor, navegador, perfil, cadastros):
    base, lid, qr = servidor['base'], _local(servidor), servidor['qr']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, base + cadastros + f'/cadastros/locais/{lid}', 'local')
        [(pid, nome)] = servidor['sql'](
            'SELECT id, nome FROM pontos_inspecao WHERE codigo_qr = ?', qr)
        # Ao lado de "Copiar link" e "Etiqueta": o "Abrir link" e o endereço à vista.
        endereco = f'{base}/q/{qr}'
        assert endereco in pg.locator('[data-testid="url-publica-qr"]').all_inner_texts()
        # "Etiqueta" abre a prévia NA TELA (antes abria o PDF direto numa aba).
        pg.get_by_role('link', name=f'Etiqueta de {nome}', exact=True).click()
        tela_pronta(pg, 'etiquetas')
        assert pg.url == base + f'/novo/cadastros/locais/{lid}/etiquetas?ponto={pid}'
        assert pg.get_by_test_id('etiqueta-previa').count() == 1
        assert pg.get_by_test_id('qr-desenhado').is_visible()
        assert pg.locator('[data-testid="qr-desenhado"] rect').count() > 50
        assert pg.get_by_test_id('url-publica-qr').inner_text() == endereco
        _sem_rolagem(pg, 'a prévia da etiqueta')
        # "Baixar o PDF": o arquivo desce de verdade, com nome de etiqueta.
        with pg.expect_download() as baixado:
            pg.get_by_test_id('baixar-pdf').click()
        assert baixado.value.suggested_filename == f'etiqueta-qr-{qr}.pdf'
        with open(baixado.value.path(), 'rb') as arq:
            assert arq.read(5) == b'%PDF-'
        # "Abrir o PDF em outra aba" aponta para o mesmo arquivo, sem o "baixar".
        resposta = pg.request.get(base + pg.get_by_test_id('abrir-pdf').get_attribute('href'))
        assert resposta.ok and resposta.headers['content-type'] == 'application/pdf'
        assert resposta.headers['content-disposition'].startswith('inline')
        assert resposta.body().startswith(b'%PDF-')
        # "Abrir link": a página do visitante, numa aba nova — mesmo logado.
        with pg.expect_popup() as aba:
            pg.get_by_test_id('abrir-link-qr').click()
        publica = aba.value
        publica.wait_for_load_state()
        assert re.search(r'É aqui\?', publica.get_by_role('heading', level=1).inner_text())
        assert publica.locator('[data-previa-da-equipe]').is_visible()
        publica.get_by_role('button', name='Sim').click()
        assert publica.get_by_role('button', name='Pedir limpeza').is_visible()
        assert publica.get_by_role('link', name='Fazer um elogio').is_visible()
        publica.close()
        # A folha inteira do local.
        pg.get_by_role('link', name='Ver todas as etiquetas do local').click()
        pg.wait_for_url(base + f'/novo/cadastros/locais/{lid}/etiquetas')
        [(pontos,)] = servidor['sql'](
            'SELECT COUNT(*) FROM pontos_inspecao WHERE client_id = ? AND is_active = 1', lid)
        # A folha do local não oferece "ver todas" (já são todas).
        assert contar_quando(pg.get_by_role('link', name='Ver todas as etiquetas do local'), 0) == 0
        assert contar_quando(pg.get_by_test_id('etiqueta-previa'), pontos) == pontos
    finally:
        b.close()


def test_visitante_pede_limpeza_sem_login_e_o_pedido_fica_aberto_ate_a_equipe_concluir(
        servidor, navegador, perfil, chamados):
    base, qr = servidor['base'], servidor['qr']
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        # Quem usou o banheiro: sem login, um toque.
        visitante = ctx.new_page()
        visitante.goto(base + '/q/' + qr)
        visitante.get_by_role('button', name='Sim').click()
        visitante.get_by_role('button', name='Pedir limpeza').click()
        visitante.wait_for_url('**/acompanhar/**')
        texto = visitante.inner_text('main')
        assert 'Recebemos o seu pedido de limpeza' in texto
        assert 'Recebido pelo QR do local' in texto
        assert 'fica aberto até a equipe concluir' in texto
        _sem_rolagem(visitante, 'o acompanhamento do pedido')
        link = visitante.url
        assert servidor['sql']('SELECT tipo, status FROM ocorrencias_publicas') == [
            ('limpeza', 'aberta')]

        # A gestão vê o pedido nas Demandas, com o andamento.
        gestao = ctx.browser.new_context()
        adm = gestao.new_page()
        entrar(adm, base, 'admin@e2e.test')
        abrir(adm, base + chamados + '/demandas/?tipo=publico', 'demandas')
        linha = adm.locator('.fc-cartao.p-0 a', has_text='Pedido de limpeza')
        linha.wait_for(timeout=15000)
        andamento = linha.get_by_test_id('historico-da-demanda').inner_text()
        assert 'Recebido pelo QR do local' in andamento
        assert 'aberto até a equipe concluir' in andamento
        gestao.close()

        # A Ana, no posto, conclui pelo aplicativo.
        equipe = ctx.browser.new_context()
        ana = equipe.new_page()
        entrar(ana, base, 'ana@e2e.test')
        ana.goto(base + '/novo/app/turno?ponto=' + qr)
        ana.get_by_role('button', name='Outras coisas neste ponto').click()
        ana.get_by_role('button', name='Resolvido').click()
        ana.wait_for_selector('text=Aviso resolvido')
        equipe.close()

        # O visitante vê concluído, com quem concluiu no andamento.
        visitante.goto(link)
        texto = visitante.inner_text('main')
        assert 'Concluído.' in texto and 'fica aberto até a equipe concluir' not in texto
        assert servidor['sql']('SELECT status FROM ocorrencias_publicas') == [('resolvida',)]
    finally:
        b.close()
