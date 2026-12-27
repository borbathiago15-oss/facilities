"""A página de instalar o aplicativo (teste 360-3): UM botão "Instalar o
aplicativo", igual no Android e no iPhone.

No Android o botão abre a instalação do navegador (o ``beforeinstallprompt``
guardado); no iPhone — o Safari não deixa a página abrir a instalação — ele
mostra os passos do iPhone, destacados. A página é do servidor
(``campo/instalar.html``) e o que o botão faz está em
``static/js/instalar-app.js``, sem script embutido (a CSP reprovaria).
"""
import pytest

from conftest import PERFIS, VIOLACOES_CSP

IPHONE = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 '
          '(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')
ANDROID = ('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) '
           'Chrome/126.0.0.0 Mobile Safari/537.36')

# O aviso do navegador de que a página pode ser instalada, de mentira: o
# Chromium de teste não o dispara sozinho. Conta quantas vezes a instalação
# foi aberta e devolve a resposta escolhida.
AVISO_DO_NAVEGADOR = """(resposta) => {
  const ev = new Event('beforeinstallprompt', { cancelable: true });
  window.__abriu = 0;
  ev.prompt = () => { window.__abriu += 1; };
  ev.userChoice = Promise.resolve({ outcome: resposta });
  window.dispatchEvent(ev);
  return ev.defaultPrevented;
}"""


def _aparelho(navegador, user_agent):
    p, caminho, _ = navegador
    b = p.chromium.launch(executable_path=caminho)
    ctx = b.new_context(user_agent=user_agent, **PERFIS['celular'])
    ctx.on('console', lambda m: VIOLACOES_CSP.append(m.text)
           if 'Content Security Policy' in m.text else None)
    return b, ctx


def _abrir(ctx, servidor):
    pg = ctx.new_page()
    pg.goto(servidor['base'] + '/app/instalar')
    pg.wait_for_function("document.documentElement.hasAttribute('data-aparelho')")
    return pg


def _o_que_o_botao_mostra(pg):
    botao = pg.locator('[data-instalar-app]')
    caixa = botao.bounding_box()
    return {'texto': botao.inner_text().strip(), 'x': round(caixa['x']), 'y': round(caixa['y']),
            'largura': round(caixa['width']), 'altura': round(caixa['height'])}


def test_o_botao_de_instalar_e_o_mesmo_no_android_e_no_iphone(servidor, navegador):
    vistos = {}
    for nome, ua in (('android', ANDROID), ('iphone', IPHONE)):
        b, ctx = _aparelho(navegador, ua)
        try:
            pg = _abrir(ctx, servidor)
            assert pg.evaluate("document.documentElement.getAttribute('data-aparelho')") == nome
            assert pg.locator('[data-instalar-app]').count() == 1
            vistos[nome] = _o_que_o_botao_mostra(pg)
            # Os dois roteiros na página, com os mesmos quatro passos.
            for qual in ('android', 'iphone'):
                assert pg.locator(f'[data-passos="{qual}"] ol > li').count() == 4, (nome, qual)
            # Sem rolagem para o lado no celular.
            assert pg.evaluate('document.documentElement.scrollWidth') <= 390
        finally:
            b.close()
    # Mesmo nome, mesmo lugar e mesmo tamanho nos dois aparelhos.
    assert vistos['android'] == vistos['iphone'], vistos
    assert vistos['android']['texto'] == 'Instalar o aplicativo'
    assert vistos['android']['altura'] >= 48      # alvo de toque


def test_no_android_o_botao_abre_a_instalacao_do_navegador(servidor, navegador):
    b, ctx = _aparelho(navegador, ANDROID)
    try:
        pg = _abrir(ctx, servidor)
        # A página segura o aviso (sem a faixa do navegador) até o toque.
        assert pg.evaluate(AVISO_DO_NAVEGADOR, 'accepted') is True
        pg.locator('[data-instalar-app][data-pronto="1"]').click()
        assert pg.evaluate('window.__abriu') == 1
        recado = pg.locator('[data-instalar-recado]')
        recado.get_by_text('Instalando…').wait_for()
        # Instalou: o botão diz isso e não abre de novo.
        pg.evaluate("window.dispatchEvent(new Event('appinstalled'))")
        botao = pg.locator('[data-instalar-app]')
        assert botao.inner_text().strip() == 'Aplicativo já instalado'
        assert botao.get_attribute('aria-disabled') == 'true'
        assert 'Aplicativo instalado' in recado.inner_text()
    finally:
        b.close()


def test_no_android_sem_o_aviso_do_navegador_o_botao_mostra_os_passos(servidor, navegador):
    """O Chrome que já recusou, ou outro navegador: o botão não fica mudo."""
    b, ctx = _aparelho(navegador, ANDROID)
    try:
        pg = _abrir(ctx, servidor)
        pg.locator('[data-instalar-app]').click()
        assert 'Siga os passos do Android' in pg.locator('[data-instalar-recado]').inner_text()
        assert pg.locator('.fc-passos-meu').get_attribute('data-passos') == 'android'
        assert pg.locator('.fc-passos-meu').count() == 1
        # Cancelou a instalação do navegador: o recado diz como tentar de novo.
        assert pg.evaluate(AVISO_DO_NAVEGADOR, 'dismissed') is True
        pg.locator('[data-instalar-app]').click()
        assert pg.evaluate('window.__abriu') == 1
        pg.locator('[data-instalar-recado]').get_by_text('Instalação cancelada.').wait_for()
    finally:
        b.close()


def test_no_iphone_o_botao_mostra_os_passos_do_safari(servidor, navegador):
    b, ctx = _aparelho(navegador, IPHONE)
    try:
        pg = _abrir(ctx, servidor)
        pg.locator('[data-instalar-app]').click()
        assert 'Siga os passos do iPhone' in pg.locator('[data-instalar-recado]').inner_text()
        meu = pg.locator('.fc-passos-meu')
        assert meu.count() == 1 and meu.get_attribute('data-passos') == 'iphone'
        assert 'Adicionar à Tela de Início' in meu.inner_text()
        # O roteiro destacado está à vista depois do toque.
        pg.wait_for_function("""() => {
          const r = document.querySelector('.fc-passos-meu').getBoundingClientRect();
          return r.top >= 0 && r.bottom <= window.innerHeight;
        }""", timeout=5000)
    finally:
        b.close()


@pytest.mark.parametrize('ua', [ANDROID, IPHONE], ids=['android', 'iphone'])
def test_aberto_pelo_icone_o_botao_diz_que_ja_esta_instalado(servidor, navegador, ua):
    b, ctx = _aparelho(navegador, ua)
    try:
        # Aberto pelo ícone: o Android responde ``display-mode: standalone``;
        # o iPhone, ``navigator.standalone``.
        ctx.add_init_script("""
          Object.defineProperty(navigator, 'standalone', { get: () => true });
        """)
        pg = _abrir(ctx, servidor)
        botao = pg.locator('[data-instalar-app]')
        assert botao.inner_text().strip() == 'Aplicativo já instalado'
        assert botao.get_attribute('aria-disabled') == 'true'
        assert 'já está instalado neste aparelho' in pg.locator(
            '[data-instalar-recado]').inner_text()
    finally:
        b.close()
