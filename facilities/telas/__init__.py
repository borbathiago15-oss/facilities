"""As telas do sistema, em React (``frontend/``), servidas pelo próprio Flask.

Migração decidida pelo dono (31/10/2026): o servidor (regras, banco, testes)
continua em Python; as telas passaram a ser em React, módulo por módulo, com
o sistema sempre no ar. Ver ``docs/REACT.md``.

* ``/novo/`` (e tudo abaixo) entrega a casca React. O login, a segunda etapa
  e a troca de senha continuam valendo antes, pelas mesmas travas do site.
  Desde a Fase 6b.2 são as ÚNICAS telas do sistema: as antigas (os templates
  do servidor) foram apagadas, e os endereços delas só levam às novas
  (``estreia.py``). No servidor ficaram o login, a segunda etapa, o aceite do
  convite, as páginas de erro, o QR público e "Instalar no celular".
* ``/api/v1/...`` é a API das telas novas: JSON sempre, mesma sessão e o
  mesmo CSRF (cabeçalho ``X-CSRFToken``) — nenhum token novo, nenhuma porta
  nova de entrada.
"""
import json
import os

from flask import Blueprint, abort, current_app, jsonify, render_template, request, url_for
from flask_login import current_user, login_required

bp = Blueprint('telas', __name__)
api = Blueprint('api_v1', __name__, url_prefix='/api/v1')

PASTA_BUILD = os.path.join('static', 'app')    # saída do ``npm run build``
ENTRADA = 'src/main.tsx'


def estado_do_mes(primeiro, hoje=None):
    """O estado REAL do mês de uma tela mensal (a conferência da equipe, o
    consumo de materiais): só é "encerrado" o mês que acabou. O mês corrente
    é "em aberto — parcial até dd/mm/aaaa", e o que ainda não começou diz
    isso (teste de persona, 27/12/2026: o mês em curso lido como fechado).
    ``primeiro``: o dia 1º do mês da tela. → ``{'estado', 'rotulo', 'texto'}``
    (``estado``: ``'fechado'`` | ``'aberto'`` | ``'futuro'``)."""
    from facilities import tempo
    hoje = hoje or tempo.hoje()
    este = hoje.replace(day=1)
    if primeiro < este:
        return {'estado': 'fechado', 'rotulo': 'Mês encerrado',
                'texto': 'Mês encerrado: os números são do mês inteiro.'}
    if primeiro > este:
        return {'estado': 'futuro', 'rotulo': 'Mês ainda não começou',
                'texto': 'Este mês ainda não começou: não há o que conferir por enquanto.'}
    ate = hoje.strftime('%d/%m/%Y')
    return {'estado': 'aberto', 'rotulo': f'Mês em aberto — parcial até {ate}',
            'texto': f'Mês em aberto: os números são parciais, até hoje ({ate}), e ainda mudam.'}


def _manifesto():
    """O manifesto do Vite: qual arquivo (com hash) é a entrada de hoje."""
    caminho = os.path.join(current_app.root_path, PASTA_BUILD, '.vite', 'manifest.json')
    try:
        with open(caminho, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def _casca():
    manifesto = _manifesto()
    if manifesto is None or ENTRADA not in manifesto:
        # O servidor sem as telas compiladas: em desenvolvimento, rodar
        # ``npm run build`` em frontend/ (ou ``npm run dev``). Não há tela
        # antiga para onde cair: a imagem de produção compila no build
        # (``Dockerfile``).
        abort(503, description='As telas do sistema ainda não foram compiladas neste '
                               'servidor (rode "npm run build" em frontend/).')
    entrada = manifesto[ENTRADA]
    # As telas do aplicativo de campo (``/novo/app…``) ligam o manifesto do
    # campo, como as antigas ligavam: quem instala a partir delas instala o
    # aplicativo que abre no início do campo, não no site. O NOME e o ÍCONE
    # são os mesmos nos dois manifestos (``core/app_instalavel.py``).
    do_campo = request.path == '/novo/app' or request.path.startswith('/novo/app/')
    return render_template('telas/casca.html',
                           js=url_for('static', filename=f'app/{entrada["file"]}'),
                           css=[url_for('static', filename=f'app/{c}')
                                for c in entrada.get('css', [])],
                           manifesto_do_app=url_for('campo.manifesto' if do_campo
                                                    else 'app_instalavel.manifesto'))


# ``/novo/`` (o Início) tem rota própria (``telas.conta.inicio``, Fase 6a).
@bp.get('/novo/<path:caminho>')
@login_required
def casca(caminho):
    return _casca()


@bp.get('/novo/admin/armazenamento')
@login_required
def armazenamento():
    """A tela "Armazenamento de fotos": só do administrador. Endpoint próprio
    para o menu (``core/menu.py``) e para recusar já na entrada."""
    if current_user._effective_role() != 'master':
        abort(403)
    return _casca()


@api.get('/eu')
@login_required
def eu():
    """Quem está logado, o menu dela e um CSRF novo: o que a casca precisa."""
    from flask_wtf.csrf import generate_csrf
    from facilities.core.app_instalavel import versao_do_sistema
    from facilities.core.menu import montar
    from facilities import tempo
    from facilities.core import ver_como
    from facilities.core.rotas import numero_do_sino
    from facilities.telas.estreia import mapa_das_telas, url_nova
    u = current_user
    modo = ver_como.para_a_casca()
    papel = u._effective_role()
    nome = (u.name or '').strip()
    resp = jsonify({
        'id': u.id,
        'nome': nome,
        'primeiro_nome': tempo.primeiro_nome(nome),
        # "Bom dia" / "Boa tarde" / "Boa noite", na hora de Brasília.
        'saudacao': tempo.saudacao(),
        'perfil': u.perfil_rotulo,
        'papel': papel,
        'cliente': papel == 'cliente',
        # Os não lidos mais os alertas fixos (demanda sem ninguém avisado).
        'avisos_nao_lidos': numero_do_sino(u),
        'menu': montar(u),
        # De que tela é cada endereço: a casca acende o item do menu e abre o
        # grupo pela regra do ``core/menu.py``.
        'telas': mapa_das_telas(),
        'csrf': generate_csrf(),
        'versao': versao_do_sistema(current_app.root_path),
        # A marca, o sino e a conta: as telas novas (o sair é do servidor).
        'links': {
            'inicio': url_nova('portal.inicio' if papel == 'cliente' else 'core.inicio'),
            'avisos': url_nova('core.avisos'),
            'trocar_senha': url_nova('auth.trocar_senha'),
            'seguranca': url_nova('auth.seguranca'),
            'sair': url_for('auth.logout'),
        },
        # "Ver como" (teste 360, 26/12/2026): quando o administrador está
        # vendo o sistema como esta pessoa, a casca mostra a faixa do modo em
        # toda tela, com a saída. Fora do modo, ``None``.
        'ver_como': modo and {
            'pessoa': modo['pessoa'], 'perfil': modo['perfil'], 'admin': modo['admin'],
            'agir': modo['agir'],
            'desde': tempo.fmt(modo['desde'], '%d/%m/%Y às %H:%M'),
            'sair': url_for('api_v1.api_ver_como_sair'),
        },
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.route('/<path:_resto>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
@login_required
def nao_existe(_resto):
    abort(404)


# As APIs de cada módulo migrado registram as rotas no ``api`` acima.
from facilities.telas import admin as _admin  # noqa: E402,F401
from facilities.telas import administracao as _administracao  # noqa: E402,F401
from facilities.telas import cadastros as _cadastros  # noqa: E402,F401
from facilities.telas import chamados as _chamados  # noqa: E402,F401
from facilities.telas import conta as _conta  # noqa: E402,F401
from facilities.telas import campo as _campo  # noqa: E402,F401
from facilities.telas import campo_app as _campo_app  # noqa: E402,F401
from facilities.telas import equipes as _equipes  # noqa: E402,F401
from facilities.telas import integracao as _integracao  # noqa: E402,F401
from facilities.telas import materiais as _materiais  # noqa: E402,F401
from facilities.telas import passagem as _passagem  # noqa: E402,F401
from facilities.telas import portal as _portal  # noqa: E402,F401
from facilities.telas import relatorios as _relatorios  # noqa: E402,F401
from facilities.telas import rotas as _rotas  # noqa: E402,F401
