"""Prejuízo e causa, do posto ao painel: a supervisora registra a falta, quem
cobriu, a causa e o valor no aplicativo; a gestão abre o painel, lê o total e
chega ao lançamento; a planilha baixa. No celular e no PC."""
from conftest import abrir_contexto, entrar, tela_pronta


def _sem_rolagem_lateral(pg):
    pg.wait_for_load_state('load')
    assert pg.evaluate('document.documentElement.scrollWidth') <= pg.viewport_size['width']


def test_do_lancamento_ao_painel(servidor, navegador, perfil, campo):
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, servidor['base'], 'sueli@e2e.test')
        pg.goto(servidor['base'] + campo + '/equipe')
        tela_pronta(pg, 'campo-equipe')
        pg.get_by_role('region', name='GL Armazém 1').get_by_role('button', name='Faltou').click()
        pg.get_by_text('Registrar quem cobriu esta falta').click()
        pg.get_by_label('Quem cobriu').select_option(label='Mariana Lima')
        pg.get_by_label('Motivo').fill('atestado médico')
        pg.get_by_label('Causa (opcional)').select_option(label='Atestado')
        pg.get_by_label('Valor em R$ (opcional)').fill('1.250,50')
        pg.get_by_role('button', name='Registrar cobertura').click()
        pg.wait_for_selector('text=Valor da cobertura: R$ 1.250,50')
        _sem_rolagem_lateral(pg)
    finally:
        b.close()

    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, servidor['base'], 'admin@e2e.test')
        pg.goto(servidor['base'] + '/novo/painel')
        pg.get_by_role('link', name='Prejuízo e causa').click()
        tela_pronta(pg, 'prejuizo')
        assert 'R$ 1.250,50' in pg.get_by_test_id('custo-total').inner_text()
        assert 'Atestado' in pg.get_by_test_id('por-causa').inner_text()
        assert 'atestado médico' in pg.get_by_test_id('lancamentos').inner_text()
        _sem_rolagem_lateral(pg)
        with pg.expect_download() as baixado:
            pg.get_by_role('link', name='Planilha').click()
        assert baixado.value.suggested_filename.startswith('prejuizo-e-causa-')
        # O valor de referência se informa a partir da tabela por operação.
        pg.get_by_role('link', name='informar o valor de GL Armazém 1').click()
        tela_pronta(pg, 'centro')
        pg.get_by_label('Valor de referência (R$)').fill('180')
        pg.get_by_role('button', name='Salvar valor').click()
        pg.wait_for_selector('text=Valor de referência de GL Armazém 1 salvo.')
        assert servidor['sql']("SELECT valor_cobertura FROM clients "
                               "WHERE name='GL Armazém 1'") == [(180,)]
        _sem_rolagem_lateral(pg)
    finally:
        b.close()
