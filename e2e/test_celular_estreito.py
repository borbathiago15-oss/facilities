"""Celular estreito (360 px): nenhuma tela rola de lado e nenhuma tabela
estoura a tela (teste 360, 27/12/2026).

O ``test_visual`` já olha as telas principais em 390 px. Aqui a régua é a do
aparelho mais estreito que a equipe usa (360 px) e a lista é a de TODAS as
telas do menu de cada perfil, mais as telas de dentro de uma operação — onde
moram as tabelas largas (rota, equipe do mês, materiais, relatórios).

A regra da casa para tabela: no celular ela vira cartões (``tab-cartao`` +
``data-rot``) ou fica dentro de uma caixa que rola sozinha
(``table-responsive``, ``fc-mes-rolar``). A PÁGINA nunca rola de lado.
"""
import pytest

from conftest import entrar

ESTREITO = {'viewport': {'width': 360, 'height': 740}, 'is_mobile': True,
            'has_touch': True, 'device_scale_factor': 2}

# O que estoura: a página mais larga que a tela, ou uma tabela que passa da
# borda sem estar numa caixa que rola.
MEDIR = """(() => {
  const largura = document.documentElement.clientWidth;
  const problemas = [];
  const pagina = document.documentElement.scrollWidth;
  if (pagina > largura + 1) problemas.push(`a página tem ${pagina}px numa tela de ${largura}px`);
  for (const tabela of document.querySelectorAll('table')) {
    const caixa = tabela.getBoundingClientRect();
    if (!caixa.width || !caixa.height) continue;
    let rola = false;
    for (let pai = tabela.parentElement; pai && pai !== document.body; pai = pai.parentElement) {
      const estilo = getComputedStyle(pai).overflowX;
      if (estilo === 'auto' || estilo === 'scroll') { rola = true; break; }
    }
    if (!rola && (caixa.right > largura + 1 || caixa.left < -1)) {
      problemas.push(`tabela "${tabela.className}" vai de ${Math.round(caixa.left)} a ${Math.round(caixa.right)}px`);
    }
  }
  return problemas;
})()"""

# As telas de dentro de uma operação (``{cid}``) e as que não estão no menu.
DA_OPERACAO = [
    '/novo/cadastros/locais/{cid}', '/novo/cadastros/locais/{cid}/etiquetas',
    '/novo/cadastros/locais/{cid}/trilha', '/novo/cadastros/trilha', '/novo/cadastros/clientes',
    '/novo/cadastros/empresas', '/novo/cadastros/estados', '/novo/clientes', '/novo/convites',
    '/novo/rotas/locais/{cid}', '/novo/rotas/locais/{cid}/dia', '/novo/rotas/locais/{cid}/feriados',
    '/novo/rotas/ao-vivo', '/novo/rotas/biblioteca',
    '/novo/equipes/locais/{cid}', '/novo/equipes/locais/{cid}/mes',
    '/novo/materiais/locais/{cid}', '/novo/materiais/locais/{cid}/mes', '/novo/materiais/custo',
    '/novo/materiais/pedidos', '/novo/preventiva/locais/{cid}', '/novo/visitas/locais/{cid}',
    '/novo/relatorios/', '/novo/relatorios/sla', '/novo/chamados/novo',
    '/novo/passagem-de-turno/relatorio-mensal', '/novo/passagem-de-turno/configuracao',
    '/novo/admin/usuarios', '/novo/admin/contratos', '/novo/admin/armazenamento',
    '/novo/conta/seguranca', '/novo/avisos',
]

PESSOAS = [
    ('admin@e2e.test', True),          # a gestão: o menu inteiro + as telas da operação
    ('gerente@e2e.test', True),
    ('sueli@e2e.test', False),         # a supervisora: o menu dela
    ('ana@e2e.test', False),           # a encarregada: o aplicativo de campo
    ('caio@e2e.test', False),          # o técnico
]


def _telas_do_menu(pg):
    """Os endereços do menu de quem está logado (``/api/v1/eu``)."""
    eu = pg.evaluate("fetch('/api/v1/eu', {headers: {Accept: 'application/json'}})"
                     ".then((r) => r.json())")
    urls = []
    for grupo in eu.get('menu') or []:
        for item in grupo.get('itens') or []:
            url = item.get('url') or ''
            if url.startswith('/novo') and url not in urls:
                urls.append(url)
    return urls


@pytest.mark.parametrize('email,com_operacao', PESSOAS)
def test_nenhuma_tela_estoura_em_360px(servidor, navegador, email, com_operacao):
    p, caminho, _video = navegador
    b = p.chromium.launch(executable_path=caminho)
    try:
        ctx = b.new_context(**ESTREITO)
        pg = ctx.new_page()
        entrar(pg, servidor['base'], email)
        pg.wait_for_selector('[data-tela-pronta]', state='attached')
        telas = ['/novo/'] + _telas_do_menu(pg)
        if com_operacao:
            [(cid,)] = servidor['sql']("SELECT id FROM clients WHERE name = 'GL Armazém 1'")
            telas += [t.format(cid=cid) for t in DA_OPERACAO]
        vistas, estouros = [], []
        for tela in dict.fromkeys(telas):
            pg.goto(servidor['base'] + tela)
            pg.wait_for_load_state('networkidle')
            # A tela que a pessoa não pode abrir responde a página de erro: ela
            # também não pode estourar, então entra na medida do mesmo jeito.
            pg.wait_for_timeout(150)
            vistas.append(tela)
            for problema in pg.evaluate(MEDIR):
                estouros.append(f'{tela}: {problema}')
        assert len(vistas) >= 3, f'{email} só abriu {vistas}'
        assert not estouros, f'{email} em 360 px:\n' + '\n'.join(estouros)
    finally:
        b.close()
