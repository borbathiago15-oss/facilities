"""Testes de navegador (Playwright) das telas do sistema (React, ``/novo``) e
das que continuam no servidor (login, convite, QR público) — perfis
``celular`` e ``pc``.

Rodam só onde há Playwright e Chromium (``pip install playwright`` e o
navegador; no ambiente do Claude Code, ``/opt/pw-browsers``). Sem isso, são
pulados — a suíte do CI (``pytest -q``) não depende deles.

    pytest -q e2e

As telas precisam estar compiladas (``npm run build`` em ``frontend/``): sem
a compilação, os testes das telas são pulados.
"""
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

import pytest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from servidor import QR_DO_TESTE, SENHA  # noqa: E402

PERFIS = {
    'celular': {'viewport': {'width': 390, 'height': 844}, 'is_mobile': True,
                'has_touch': True, 'device_scale_factor': 2},
    'pc': {'viewport': {'width': 1280, 'height': 900}},
}


def _chromium():
    for caminho in (os.environ.get('CHROMIUM'), '/opt/pw-browsers/chromium-1194/chrome-linux/chrome',
                    '/opt/pw-browsers/chromium'):
        if caminho and os.path.exists(caminho) and os.path.isfile(caminho):
            return caminho
    return None


def _porta_livre():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    porta = s.getsockname()[1]
    s.close()
    return porta


def _subir(porta, banco, *extra, ambiente=None):
    proc = subprocess.Popen([sys.executable, os.path.join(AQUI, 'servidor.py'), str(porta), banco,
                             *extra], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, **(ambiente or {})})
    base = f'http://127.0.0.1:{porta}'
    for _ in range(100):
        try:
            urllib.request.urlopen(base + '/healthz', timeout=1)
            return proc
        except Exception:
            time.sleep(0.1)
    proc.kill()
    pytest.fail('o servidor de teste não subiu')


def _um_servidor(ambiente=None):
    fd, banco = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    porta = _porta_livre()
    base = f'http://127.0.0.1:{porta}'
    atual = {'proc': _subir(porta, banco, ambiente=ambiente)}

    def desligar():
        atual['proc'].terminate()
        atual['proc'].wait(timeout=10)

    def religar(**outro_ambiente):
        # ``outro_ambiente``: o servidor volta com outra configuração (um
        # deploy que muda uma variável do ambiente, por exemplo).
        atual['proc'] = _subir(porta, banco, '--sem-semear',
                               ambiente={**(ambiente or {}), **outro_ambiente})

    def consultar(sql, *args):
        con = sqlite3.connect(banco)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    from servidor import indice_email
    yield {'base': base, 'sql': consultar, 'qr': QR_DO_TESTE, 'indice': indice_email,
           'banco': banco,
           'desligar': desligar, 'religar': religar}
    atual['proc'].terminate()
    atual['proc'].wait(timeout=10)
    os.remove(banco)


@pytest.fixture()
def servidor():
    """Um servidor novo por teste: banco limpo e fila sem resto do anterior.

    ``desligar``/``religar``: a falta de sinal de verdade. O ``set_offline``
    do Playwright não alcança o service worker — com ele só, as telas com
    cópia (sw.js) continuariam vindo da rede."""
    yield from _um_servidor()


@pytest.fixture(scope='session')
def navegador(tmp_path_factory):
    # Aqui, e não no topo do arquivo: sem Playwright (o CI), cada teste é
    # pulado — um skip no topo do conftest derrubaria a coleta inteira.
    pw = pytest.importorskip('playwright.sync_api')
    caminho = _chromium()
    if not caminho:
        pytest.skip('Chromium não encontrado')
    video = str(tmp_path_factory.mktemp('camera') / 'qr.y4m')
    with pw.sync_playwright() as p:
        yield p, caminho, video


@pytest.fixture(params=list(PERFIS))
def perfil(request):
    return request.param


MANIFESTO = os.path.join(os.path.dirname(AQUI), 'facilities', 'static', 'app', '.vite', 'manifest.json')


def _telas_compiladas():
    if not os.path.exists(MANIFESTO):
        pytest.skip('telas não compiladas: rode "npm run build" em frontend/')


# Onde fica cada conjunto de telas. As telas antigas (Jinja) saíram na Fase
# 6b.2: os endereços antigos só levam aos novos (e2e/test_estreia.py). Os
# testes pedem a fixture do seu conjunto e montam os endereços a partir dela.

@pytest.fixture()
def campo():
    """O aplicativo de campo: ``/novo/app`` (o turno, o leitor de QR, a
    equipe, os materiais e as visitas de quem está no posto)."""
    _telas_compiladas()
    return '/novo/app'


@pytest.fixture()
def passagem():
    """A passagem de turno: ``/novo/passagem-de-turno`` (``tela_pronta``:
    'passagem' e 'ver-turno')."""
    _telas_compiladas()
    return '/novo/passagem-de-turno'


def _prefixo():
    _telas_compiladas()
    return '/novo'


@pytest.fixture()
def cadastros():
    """O prefixo dos cadastros (``/novo/cadastros/...``, ``/novo/clientes``,
    ``/novo/centros/...``, ``/novo/novo-contrato``, ``/novo/convites``)."""
    return _prefixo()


@pytest.fixture()
def rotas():
    """O prefixo da rotina dos locais (``/novo/rotas/...``)."""
    return _prefixo()


@pytest.fixture()
def chamados():
    """O prefixo dos chamados, do painel de demandas e da preventiva
    (``/novo/chamados/...``, ``/novo/demandas/``, ``/novo/preventiva/...``)."""
    return _prefixo()


@pytest.fixture()
def equipes():
    """O prefixo da equipe, dos materiais e das visitas do local na gestão
    (``/novo/equipes/...``, ``/novo/materiais/...``, ``/novo/visitas/...``)."""
    return _prefixo()


@pytest.fixture()
def relatorios():
    """O prefixo dos relatórios do cliente, do painel e das chaves da
    integração (``/novo/relatorios/...``, ``/novo/painel``,
    ``/novo/admin/integracao/``). O PDF e o Excel continuam no servidor."""
    return _prefixo()


@pytest.fixture()
def portal():
    """O prefixo do portal do cliente (``/novo/cliente/...``) e das cobranças
    vistas pela equipe (``/novo/cobrancas/...``). As fotos, os POP/FIT, o PDF
    e o QR público continuam no servidor."""
    return _prefixo()


@pytest.fixture()
def conta():
    """O prefixo do Início, dos avisos, da segurança da conta, da troca de
    senha e das pessoas e locais do administrador (``/novo/``,
    ``/novo/avisos``, ``/novo/conta/seguranca``, ``/novo/trocar-senha``,
    ``/novo/admin/usuarios``, ``/novo/admin/contratos``). O login, a segunda
    etapa do login e o aceite do convite continuam no servidor."""
    return _prefixo()


def saudacao(nome):
    """O título do Início: a saudação segue a hora de Brasília ("Bom dia",
    "Boa tarde", "Boa noite" — teste de estresse 2), com o primeiro nome."""
    import re
    return re.compile(rf'^(Bom dia|Boa tarde|Boa noite), {re.escape(nome)}$')


def tela_pronta(pagina, nome='turno', timeout=15000):
    """A tela (React) busca os dados e desenha depois: espera ela marcar
    ``data-tela-pronta``. Nas telas do servidor (login, QR público), que já
    chegam desenhadas, não faz nada."""
    if '/novo/' in pagina.url:
        pagina.wait_for_selector(f'[data-tela-pronta="{nome}"]', state='attached', timeout=timeout)


def abrir(pagina, url, nome='turno'):
    """``goto`` e espera a tela desenhar (``tela_pronta``)."""
    pagina.goto(url)
    tela_pronta(pagina, nome)


def abrir_contexto(navegador, perfil, camera_com=None):
    """Um contexto (um "aparelho") no perfil pedido; ``camera_com`` = texto
    do QR que a câmera de mentira mostra."""
    p, caminho, video = navegador
    args = ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']
    if camera_com:
        from camera import gerar_video_com_qr
        gerar_video_com_qr(camera_com, video)
        args.append(f'--use-file-for-fake-video-capture={video}')
    b = p.chromium.launch(executable_path=caminho, args=args)
    ctx = b.new_context(**PERFIS[perfil])
    ctx.grant_permissions(['camera'])
    # Fase 9A: script embutido bloqueado pela CSP aparece no console — e
    # reprova o teste (ver ``_sem_violacao_de_csp``).
    ctx.on('console', lambda m: VIOLACOES_CSP.append(m.text)
           if 'Content Security Policy' in m.text else None)
    return b, ctx


VIOLACOES_CSP = []


@pytest.fixture(autouse=True)
def _sem_violacao_de_csp():
    VIOLACOES_CSP.clear()
    yield
    assert not VIOLACOES_CSP, 'A CSP bloqueou algo na tela: ' + ' | '.join(VIOLACOES_CSP[:3])


def entrar(pagina, base, email):
    pagina.goto(base + '/login')
    pagina.fill('input[name=email]', email)
    pagina.fill('input[name=password]', SENHA)
    pagina.click('button[type=submit]')
    pagina.wait_for_load_state('networkidle')


def esperar(pagina, expressao, timeout=15000):
    """Espera ``expressao`` (JavaScript) ficar verdadeira.

    No lugar do ``wait_for_function`` do Playwright: ele compila o texto
    dentro da página, e a CSP (Fase 9A) bloqueia isso — com razão.
    ``evaluate`` vai pelo protocolo do navegador, fora da CSP.
    """
    import time
    fim = time.monotonic() + timeout / 1000
    while time.monotonic() < fim:
        if pagina.evaluate(expressao):
            return
        pagina.wait_for_timeout(150)
    raise AssertionError(f'Não aconteceu a tempo: {expressao}')


def contar_quando(localizador, esperado, timeout=10000):
    """Quantos ``localizador`` há, esperando chegar a ``esperado``.

    Depois de um filtro, a tela nova muda o endereço na hora e redesenha
    quando os dados filtrados chegam: contar logo depois do ``wait_for_url``
    pega a lista de antes. Devolve a contagem final (o ``assert`` é de quem
    chama), sem esconder um número errado: se não chegar, devolve o que há.
    """
    import time
    fim = time.monotonic() + timeout / 1000
    n = localizador.count()
    while n != esperado and time.monotonic() < fim:
        localizador.page.wait_for_timeout(100)
        n = localizador.count()
    return n
