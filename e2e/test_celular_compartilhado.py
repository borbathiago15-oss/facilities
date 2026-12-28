"""O celular compartilhado do armazém e o turno novo da rota modelo (regras do
dono, 28/12/2026), num navegador de verdade.

* quem pega o aparelho escolhe o próprio nome e a rota/turno (ASG sem login),
  lê o QR, faz o checklist e o registro sai no nome dele; troca de operador e o
  que já foi feito não muda;
* "Incluir turno" numa rota modelo: as mesmas áreas e checklists, com horário
  próprio;
* nada disso rola de lado em 360 px.
"""
import os
import re
import sqlite3

from conftest import abrir, abrir_contexto, entrar, tela_pronta
from test_celular_estreito import ESTREITO, MEDIR

# Capturas para conferir a tela com os olhos: E2E_CAPTURAS=<pasta>.
CAPTURAS = os.environ.get('E2E_CAPTURAS')


def _capturar(pg, nome):
    if CAPTURAS:
        pg.screenshot(path=os.path.join(CAPTURAS, f'{nome}-{pg.viewport_size["width"]}.png'),
                      full_page=True)


def _sem_rolagem(pg, onde):
    pg.wait_for_load_state('load')
    assert not pg.evaluate(MEDIR), f'{onde}: {pg.evaluate(MEDIR)}'


def _foto(tmp_path):
    from camera import _qr_em_imagem
    caminho = tmp_path / 'depois.jpg'
    _qr_em_imagem('foto', 120).save(caminho, 'JPEG')
    return str(caminho)


ASG = 'Joana Prado'      # da equipe, sem login


def _cadastrar_asg(servidor):
    con = sqlite3.connect(servidor['banco'])
    try:
        con.execute('INSERT INTO funcionarios (client_id, nome, funcao, is_active, created_at) '
                    "SELECT id, ?, 'ASG', 1, CURRENT_TIMESTAMP FROM clients "
                    "WHERE name = 'GL Armazém 1'", (ASG,))
        con.commit()
    finally:
        con.close()


def _assumir(pg, base, campo, nome, operacao='GL Armazém 1', rota='Limpeza 2º andar'):
    abrir_operador(pg, base, campo)
    seletor = pg.locator('#operador-local')
    if seletor.count():
        seletor.select_option(label=operacao)
    pg.locator('label', has_text=nome).locator('input[name=pessoa]').check()
    pg.locator('label', has_text=rota).locator('input[name=rota]').check()
    pg.get_by_role('button', name=f'Assumir o celular: {nome}').click()
    pg.wait_for_url(f'**{campo}/turno?local=*')
    tela_pronta(pg)


def abrir_operador(pg, base, campo):
    pg.goto(base + campo + '/operador')
    pg.wait_for_selector('input[name=pessoa]')


def test_troca_de_operador_qr_e_atribuicao(servidor, navegador, campo, tmp_path):
    base = servidor['base']
    _cadastrar_asg(servidor)
    b, ctx = abrir_contexto(navegador, 'celular', camera_com=base + '/q/' + servidor['qr'])
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'ana@e2e.test')
        abrir_operador(pg, base, campo)
        _capturar(pg, 'operador-escolher')
        _sem_rolagem(pg, 'a escolha do nome')
        _assumir(pg, base, campo, ASG)
        assert f'Operando: {ASG}' in pg.locator('body').inner_text()
        _capturar(pg, 'operador-turno')
        _sem_rolagem(pg, 'o turno de quem assumiu')

        pg.goto(base + campo)
        pg.wait_for_selector('text=Joana')
        pg.wait_for_load_state('networkidle')
        _capturar(pg, 'operador-inicio')
        _sem_rolagem(pg, 'o início de quem assumiu')

        # O QR do ponto abre direto o checklist da rota assumida.
        pg.goto(base + campo + '/ler-qr')
        pg.wait_for_url(f'**{campo}/turno?ponto=*', timeout=20000)
        tela_pronta(pg)
        pg.get_by_role('button', name='Feito: Papel higiênico reposto?').click()
        pg.set_input_files('[data-foto="depois"]', _foto(tmp_path))
        pg.get_by_role('button', name='Pronto').click()
        pg.wait_for_selector('text=Registro feito às', timeout=15000)
        quem = ('SELECT f.nome FROM execucoes e JOIN turnos_assumidos t ON t.id = e.assumido_id '
                'JOIN funcionarios f ON f.id = t.funcionario_id')
        assert servidor['sql'](quem) == [(ASG,)]

        # O material também sai no nome dela.
        pg.goto(base + campo + '/materiais')
        pg.wait_for_selector('[data-testid=em-nome-de]')
        _capturar(pg, 'operador-materiais')
        _sem_rolagem(pg, 'o material')
        pg.get_by_label('O que precisa').fill('saco de lixo')
        pg.get_by_role('button', name='Avisar a gestão').click()
        pg.wait_for_selector(f'text=pedido por {ASG}')

        # Passa o aparelho: o que a Joana fez continua dela.
        _assumir(pg, base, campo, 'Ana Souza')
        assert 'Operando: Ana Souza' in pg.locator('body').inner_text()
        assert servidor['sql'](quem) == [(ASG,)]
        assert servidor['sql']('SELECT count(*) FROM turnos_assumidos '
                               'WHERE encerrado_em IS NOT NULL') == [(1,)]
        abrir_operador(pg, base, campo)
        _capturar(pg, 'operador-trocar')
        _sem_rolagem(pg, 'a troca')
        pg.get_by_role('button', name='Deixar de operar como Ana Souza').click()
        pg.wait_for_selector('text=(a conta deste aparelho)')
    finally:
        b.close()


def test_incluir_turno_numa_rota_modelo(servidor, navegador, perfil, rotas):
    base = servidor['base']
    [(cid,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
    b, ctx = abrir_contexto(navegador, perfil)
    try:
        pg = ctx.new_page()
        entrar(pg, base, 'admin@e2e.test')
        abrir(pg, f'{base}{rotas}/rotas/locais/{cid}', 'rotas-local')
        grupo = pg.get_by_role('article', name='Rota Limpeza 2º andar')
        grupo.locator('summary', has_text='Incluir turno').click()
        _capturar(pg, 'rotas-incluir-turno')
        grupo.get_by_label('Turno', exact=True).fill('2º Turno')
        grupo.get_by_label('Início').fill('14:00')
        grupo.get_by_label('Fim').fill('22:00')
        grupo.get_by_role('button', name='Incluir turno').click()
        # Abre o turno novo, para escalar o responsável e ajustar os horários.
        pg.wait_for_url(re.compile(r'/novo/rotas/\d+$'))
        pg.wait_for_selector('text=Turnos da rota')
        _capturar(pg, 'rotas-turno-novo')
        largura = pg.evaluate('document.documentElement.scrollWidth')
        assert largura <= pg.viewport_size['width']
        linhas = servidor['sql'](
            'SELECT r.turno, r.hora_inicio, count(i.id) FROM rotas r '
            'JOIN rota_itens i ON i.rota_id = r.id '
            "WHERE r.client_id = ? GROUP BY r.id, r.turno, r.hora_inicio ORDER BY r.id", cid)
        assert [(t, str(h)[:5], n) for t, h, n in linhas] == [('1º Turno', '00:00', 1),
                                                              ('2º Turno', '14:00', 1)]
        assert servidor['sql']('SELECT count(DISTINCT roteiro_id) FROM rotas WHERE client_id = ?',
                               cid) == [(1,)]
    finally:
        b.close()


def test_telas_novas_em_360px(servidor, navegador, campo):
    """Com tudo aberto (as caixas "Incluir turno", "Copiar para outra
    operação", os turnos da rota), nada estoura o aparelho mais estreito."""
    base = servidor['base']
    _cadastrar_asg(servidor)
    [(cid,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
    [(rid,)] = servidor['sql']('SELECT id FROM rotas WHERE client_id = ?', cid)
    p, caminho, _video = navegador
    b = p.chromium.launch(executable_path=caminho)
    try:
        estouros = []

        def medir(pg, tela, nome):
            pg.goto(base + tela)
            pg.wait_for_selector('[data-tela-pronta], input[name=pessoa]', state='attached')
            pg.wait_for_load_state('networkidle')
            pg.evaluate("document.querySelectorAll('details').forEach((d) => { d.open = true; })")
            pg.wait_for_timeout(200)
            _capturar(pg, nome)
            estouros.extend(f'{tela}: {x}' for x in pg.evaluate(MEDIR))

        gestao = b.new_context(**ESTREITO).new_page()
        entrar(gestao, base, 'admin@e2e.test')
        medir(gestao, f'/novo/rotas/locais/{cid}', 'rotas-lista')
        medir(gestao, f'/novo/rotas/{rid}', 'rotas-rota')

        posto = b.new_context(**ESTREITO).new_page()
        entrar(posto, base, 'ana@e2e.test')
        _assumir(posto, base, campo, ASG)
        medir(posto, campo, 'inicio-operando')
        medir(posto, f'{campo}/turno?local={cid}', 'turno-operando')
        medir(posto, f'{campo}/turno?ponto={servidor["qr"]}', 'ponto-operando')
        medir(posto, f'{campo}/materiais', 'materiais-operando')
        medir(posto, f'{campo}/operador', 'operador-operando')
        assert not estouros, 'Em 360 px:\n' + '\n'.join(estouros)
    finally:
        b.close()
