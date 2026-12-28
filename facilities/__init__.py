"""Trino Facilities — fábrica do app.

    flask --app facilities db upgrade   # o schema (SQLite em instance/, no dev)
    flask --app facilities criar-admin  # o primeiro administrador
    flask --app facilities run          # desenvolvimento

O schema vem SÓ das migrações (``flask db upgrade``), também no SQLite de
desenvolvimento: o boot não faz DDL em banco nenhum. (Antes o boot rodava
``create_all`` no SQLite; o ``flask db upgrade`` seguinte morria com "table
users already exists" e o autogenerate deixava de enxergar coluna nova — o
dev ficava sem migração. Os testes criam o schema por conta própria, em
``tests/conftest.py``.)

Fora do SQLite de desenvolvimento a fábrica RECUSA subir com configuração
que perde dado ou derruba sessão em silêncio: sem ``SECRET_KEY``, ou com os
anexos caindo no disco do contêiner sem ninguém ter pedido isso.
"""
import logging
import os
import secrets
from datetime import timedelta

import click
from flask import Flask, flash, g, jsonify, redirect, request, session, url_for
from flask_login import current_user, logout_user
from werkzeug.exceptions import Forbidden
from sqlalchemy.engine import make_url
from werkzeug.middleware.proxy_fix import ProxyFix

from facilities import tempo
from facilities.core import banco
from facilities.extensions import csrf, db, limiter, login_manager, migrate
from facilities.object_storage import ComArquivo, arquivo_do_ambiente, get_storage

log = logging.getLogger(__name__)

# As travas da sessão (trocar a senha, ativar a segunda etapa, a porta do
# cliente) levam às telas novas (React, ``/novo``) e abrem, a quem está com a
# sessão pela metade, a página da trava, o que ela busca e envia, e o
# ``/api/v1/eu`` da casca (o nome, o perfil e o menu). Os nomes ``auth.*`` e
# ``core.avisos`` são os endereços antigos dessas telas, que só redirecionam
# para as novas (``telas/estreia.py``). O "desativar" da segunda etapa fica
# de fora.
_TELA_DA_TROCA = frozenset({'auth.trocar_senha', 'telas.conta_trocar_senha', 'api_v1.eu',
                            'api_v1.api_trocar_senha_dados', 'api_v1.api_trocar_senha'})

# Endpoints que quem precisa trocar a senha ainda pode abrir.
_LIVRES_NA_TROCA = _TELA_DA_TROCA | {'auth.logout', 'static', 'core.healthz',
                                     'app_instalavel.service_worker',
                                     'app_instalavel.manifesto', 'app_instalavel.versao',
                                     'app_instalavel.sessao', 'campo.manifesto',
                                     'campo.instalar'}

# Fase 9B: o que a conta de cliente abre fora do portal (``portal.*``) — e,
# antes de ativar a segunda etapa, só isto: a tela de segurança (e a troca
# de senha, sair).
_LIVRES_SEM_SEGUNDA_ETAPA = _TELA_DA_TROCA | {'auth.logout', 'auth.seguranca',
                                              'telas.conta_seguranca', 'api_v1.api_seguranca',
                                              'api_v1.api_seguranca_codigo_novo',
                                              'api_v1.api_ativar_codigo',
                                              'static', 'core.healthz',
                                              'app_instalavel.service_worker',
                                              'app_instalavel.manifesto',
                                              'app_instalavel.versao', 'app_instalavel.sessao'}
_LIVRES_DO_CLIENTE = _LIVRES_SEM_SEGUNDA_ETAPA | {'core.avisos',
                                                 # O QR público (D47) é de qualquer pessoa no
                                                 # local; o cliente logado abre e fica como autor.
                                                 'cadastros.qr', 'publico.abrir_ocorrencia',
                                                 'publico.acompanhar', 'publico.elogio'}
MSG_SO_DA_EQUIPE = 'Esta parte do sistema é da equipe da Trino. Use o portal do cliente.'
MSG_SEGUNDA_ETAPA_DO_CLIENTE = ('Para usar o portal, ative antes a segunda etapa do login (o '
                                'código do aplicativo autenticador).')
MSG_SEGUNDA_ETAPA_DA_EQUIPE = ('Para continuar, ative a segunda etapa do login: o código do '
                               'aplicativo autenticador no seu celular. Leva um minuto.')
MSG_TROCAR_A_SENHA = 'Troque a sua senha antes de continuar.'


CSP = ("default-src 'self'; script-src 'self'; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; "
       "media-src 'self' blob:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
       "frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'self'; "
       "frame-ancestors 'self'")

_SIM = frozenset({'1', 'true', 'yes', 'on', 'sim'})
_NAO = frozenset({'0', 'false', 'no', 'off', 'nao', 'não'})


def _flag(nome, padrao):
    """Liga/desliga lido do ambiente — e valor que não se entende PARA o boot.

    A leitura antiga (``== '1'``) falhava ABERTA: ``SESSION_COOKIE_SECURE=true``
    virava False e o cookie de sessão saía sem Secure, o contrário do que a
    pessoa quis. Agora 1/true/yes/on liga, 0/false/no/off desliga, vazio fica
    no padrão, e qualquer outra coisa é erro de configuração, dito no boot.
    """
    bruto = os.environ.get(nome)
    if bruto is None or not bruto.strip():
        return padrao
    valor = bruto.strip().lower()
    if valor in _SIM:
        return True
    if valor in _NAO:
        return False
    raise RuntimeError(f'{nome}={bruto!r} não é um valor reconhecido. '
                       'Use 1 (ligado) ou 0 (desligado).')


def _saltos_de_proxy():
    """Quantos proxies de confiança há na frente do app (``PROXY_HOPS``).

    Atrás de proxy (Cloudflare, balanceador do PaaS) o ``remote_addr`` é o IP
    do PROXY: o limite de login por IP vira um balde só para todo mundo.
    Com ``PROXY_HOPS=N`` o ProxyFix confia nos N últimos saltos de
    X-Forwarded-For/-Proto. Padrão 0: sem proxy declarado, ninguém forja o
    próprio IP mandando o cabeçalho.
    """
    bruto = (os.environ.get('PROXY_HOPS') or '').strip()
    if not bruto:
        return 0
    try:
        saltos = int(bruto)
    except ValueError:
        saltos = -1
    if saltos < 0:
        raise RuntimeError(f'PROXY_HOPS={bruto!r} inválido: use o número de proxies '
                           'de confiança na frente do app (0 = nenhum).')
    return saltos


def _conferir_limites_compartilhados(app):
    """memory:// conta por processo: com N workers cada limite (login,
    código, QR público, API) vale N vezes e zera a cada deploy (auditoria
    SEC-004 / N-02). Na imagem de produção isso vira aviso no log — e recusa
    de subir quando RATELIMIT_EXIGIR_COMPARTILHADO=1, depois de o Redis
    existir no ambiente."""
    uri = (app.config.get('RATELIMIT_STORAGE_URI') or 'memory://').strip()
    if not uri.startswith('memory') or not app.config.get('RATELIMIT_ENABLED', True):
        return
    if not _flag('EXIGIR_DATABASE_URL', False):
        return
    try:
        workers = int(os.environ.get('WEB_CONCURRENCY', '4') or 4)
    except ValueError:
        workers = 4
    if workers <= 1:
        return
    aviso = (f'RATELIMIT_STORAGE_URI=memory:// com {workers} workers: cada limite de acesso '
             f'vale {workers} vezes e zera a cada deploy. Aponte para um Redis '
             '(RATELIMIT_STORAGE_URI=redis://...).')
    if _flag('RATELIMIT_EXIGIR_COMPARTILHADO', False):
        raise RuntimeError(aviso)
    app.logger.warning(aviso)


def _atras_de_proxy(app, saltos):
    if saltos:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=saltos, x_proto=saltos)


def _url_do_banco(app, proc):
    # Agendador e comandos preferem a URL direta (DIRECT_DATABASE_URL), sem
    # pooler; o site usa a DATABASE_URL (ver core/banco.py).
    url = banco.url_do_processo(proc)
    if not url:
        if _flag('EXIGIR_DATABASE_URL', False):
            # A imagem de produção liga isto (Dockerfile): sem DATABASE_URL o
            # app subiria num SQLite dentro do contêiner, que some a cada
            # reinício — com todos os dados lançados.
            raise RuntimeError('DATABASE_URL não definida. Nesta imagem ela é '
                               'obrigatória: aponte para o Postgres de produção.')
        os.makedirs(app.instance_path, exist_ok=True)
        return 'sqlite:///' + os.path.join(app.instance_path, 'facilities.db')
    # Heroku/Supabase às vezes entregam o esquema antigo.
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    return _com_tls(url)


# Rede interna: a conexão não sai da máquina nem da rede privada da
# hospedagem (no Railway, ``*.railway.internal`` já anda num túnel cifrado).
_HOSTS_INTERNOS = ('localhost', '127.0.0.1', '::1')
_SUFIXOS_INTERNOS = ('.internal', '.local')


def _host_interno(host):
    host = (host or '').lower()
    return (not host or host in _HOSTS_INTERNOS or '.' not in host
            or host.endswith(_SUFIXOS_INTERNOS))


def _com_tls(url):
    """Banco fora da rede interna: a conexão só vale cifrada (TLS).

    ``DATABASE_SSLMODE`` manda (``require``, ``verify-full``...; ``disable``
    só se for de propósito). Sem ela, na imagem de produção, banco com host
    público ganha ``sslmode=require`` — senha e dados não passam abertos
    pela internet. URL que já traz ``sslmode`` fica como veio."""
    u = make_url(url)
    if u.get_backend_name() != 'postgresql' or 'sslmode' in u.query:
        return url
    modo = (os.environ.get('DATABASE_SSLMODE') or '').strip()
    if not modo:
        if not _flag('EXIGIR_DATABASE_URL', False) or _host_interno(u.host):
            return url
        modo = 'require'
    return u.update_query_dict({'sslmode': modo}).render_as_string(hide_password=False)


def _eh_sqlite(uri):
    return make_url(uri).get_backend_name() == 'sqlite'


def _garantir_segredo(app, sqlite):
    """``SECRET_KEY`` faltando: recusa subir fora do SQLite de desenvolvimento.

    Sem ela cada worker do gunicorn sorteava a SUA chave: o cookie assinado
    por um era recusado pelo outro, e o login dava erro de CSRF e as sessões
    caíam ao acaso (reproduzido com 2 workers). No SQLite de desenvolvimento
    (um processo só) a chave aleatória continua valendo, com aviso no log.
    """
    if app.config.get('SECRET_KEY'):
        return
    # A imagem de produção (EXIGIR_DATABASE_URL) nunca aceita chave sorteada,
    # nem se alguém apontar o DATABASE_URL para um SQLite.
    if not sqlite or _flag('EXIGIR_DATABASE_URL', False):
        raise RuntimeError(
            'SECRET_KEY não definida. Fora do SQLite de desenvolvimento ela é '
            'obrigatória: sem ela cada processo do servidor sorteia a sua, e o '
            'login e as sessões falham ao acaso. Defina SECRET_KEY (o mesmo valor '
            'em todos os processos).')
    app.config['SECRET_KEY'] = secrets.token_hex(32)
    log.warning('SECRET_KEY não definida: usando uma aleatória (as sessões '
                'caem a cada reinício). Defina SECRET_KEY em produção.')


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    proc = banco.processo()
    cookie_seguro = _flag('SESSION_COOKIE_SECURE', True)
    app.config.update(
        SECRET_KEY=(os.environ.get('SECRET_KEY') or '').strip() or None,
        SQLALCHEMY_DATABASE_URI=_url_do_banco(app, proc),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_FOLDER=os.environ.get('UPLOAD_FOLDER')
        or os.path.join(app.instance_path, 'uploads'),
        MAX_CONTENT_LENGTH=30 * 1024 * 1024,
        WTF_CSRF_TIME_LIMIT=None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=cookie_seguro,
        # O "Manter conectado" é uma credencial de 14 dias sozinho (abre o
        # sistema sem o cookie de sessão): as mesmas travas do cookie de sessão.
        REMEMBER_COOKIE_DURATION=timedelta(days=14),
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SECURE=cookie_seguro,
        REMEMBER_COOKIE_SAMESITE='Lax',
        RATELIMIT_ENABLED=_flag('RATELIMIT_ENABLED', True),
        # Auditoria SEC-001: gestão, diretoria e supervisor só entram com a segunda etapa.
        # Desligar é só para os testes automatizados.
        MFA_OBRIGATORIO_GESTAO=_flag('MFA_OBRIGATORIO_GESTAO', True),
        # memory:// conta POR PROCESSO: com N workers o limite real é N vezes
        # maior. Para valer igual em todos, aponte para um Redis
        # (redis://host:6379) — ver README.
        RATELIMIT_STORAGE_URI=os.environ.get('RATELIMIT_STORAGE_URI', 'memory://'),
        # Auditoria, Fase 4: com o Redis do limitador fora do ar, o login dava
        # 500 para todo mundo. O limitador passa a engolir o erro do
        # armazenamento e a contar em memória até o Redis voltar.
        RATELIMIT_SWALLOW_ERRORS=_flag('RATELIMIT_SWALLOW_ERRORS', True),
        RATELIMIT_IN_MEMORY_FALLBACK_ENABLED=_flag('RATELIMIT_IN_MEMORY_FALLBACK_ENABLED', True),
        # Fase 9B: o portal do cliente. Desligado até o jurídico entregar os
        # termos (Grupo C): a conta de cliente não entra.
        CLIENTE_EXTERNO_LIBERADO=_flag('CLIENTE_EXTERNO_LIBERADO', False),
    )
    if config:
        app.config.update(config)
        if 'REMEMBER_COOKIE_SECURE' not in config:
            app.config['REMEMBER_COOKIE_SECURE'] = app.config['SESSION_COOKIE_SECURE']

    if 'SQLALCHEMY_ENGINE_OPTIONS' not in (config or {}):
        # Pool e tempos limite (core/banco.py) para a URL que valeu no fim.
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = banco.opcoes_do_engine(
            app.config['SQLALCHEMY_DATABASE_URI'], proc)
    sqlite = _eh_sqlite(app.config['SQLALCHEMY_DATABASE_URI'])
    _garantir_segredo(app, sqlite)
    from facilities.core import cifra
    cifra.configurar_app(app)
    _conferir_limites_compartilhados(app)
    # Antes das extensões: configuração recusada não toca em nada.
    storage = get_storage(app.config['UPLOAD_FOLDER'], local_implicito=sqlite)
    # As fotos arquivadas (facilities/arquivo_fotos/) continuam abrindo: quem lê
    # procura no principal e, se não achar, no destino do arquivo.
    storage = ComArquivo(storage, *arquivo_do_ambiente(storage))
    _atras_de_proxy(app, _saltos_de_proxy())

    db.init_app(app)
    with app.app_context():
        banco.aplicar_limites_das_tarefas(db.engine, proc)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Entre para continuar.'
    login_manager.login_message_category = 'warning'

    app.extensions['facilities_storage'] = storage

    # Avisos para fora só depois do commit; foto de gravação desfeita é
    # apagada (auditoria, Fase 4). Importar registra os ouvintes da sessão.
    from facilities.core import pos_commit

    @app.teardown_request
    def _sobras_do_pos_commit(_erro=None):
        pos_commit.descartar_pendentes(db.session())

    _modelos(app)
    _rotas(app)
    _sessao(app)
    _jinja(app)
    _comandos(app)
    from facilities.core.erros import registrar as registrar_erros
    registrar_erros(app)
    _data_invalida(app)
    return app


def _modelos(app):
    # Importar registra as tabelas na metadata única.
    from facilities.core import models  # noqa: F401
    from facilities.passagem import models as _p  # noqa: F401
    from facilities.chamados import models as _c  # noqa: F401
    from facilities.cadastros import models as _cad  # noqa: F401
    from facilities.rotas import models as _rot  # noqa: F401
    from facilities.preventiva import models as _prev  # noqa: F401
    from facilities.equipes import models as _eq  # noqa: F401
    from facilities.visitas import models as _vis  # noqa: F401
    from facilities.materiais import models as _mat  # noqa: F401
    from facilities.integracao import models as _int  # noqa: F401
    from facilities.portal import models as _por  # noqa: F401
    from facilities.relatorios import models as _rel  # noqa: F401
    from facilities.arquivo_fotos import models as _arq  # noqa: F401


def _rotas(app):
    from facilities.core.admin import bp as admin_bp
    from facilities.core.app_instalavel import bp as app_bp
    from facilities.core.auth import bp as auth_bp
    from facilities.core.rotas import bp as core_bp
    from facilities.passagem.rotas import bp as passagem_bp
    from facilities.chamados.rotas import bp as chamados_bp
    from facilities.cadastros.rotas import bp as cadastros_bp
    from facilities.cadastros.novo_contrato import bp as montagem_bp
    from facilities.cadastros.centros_telas import bp as centros_bp
    from facilities.campo.rotas import bp as campo_bp
    from facilities.rotas.telas import bp as rotas_bp
    from facilities.rotas.publico import bp as publico_bp
    from facilities.preventiva.telas import bp as preventiva_bp
    from facilities.demandas import bp as demandas_bp
    from facilities.equipes.telas import bp as equipes_bp
    from facilities.visitas.telas import bp as visitas_bp
    from facilities.materiais.telas import bp as materiais_bp
    from facilities.paineis.telas import bp as paineis_bp
    from facilities.integracao.api import bp as integracao_api_bp
    from facilities.integracao.telas import bp as integracao_bp
    from facilities.portal.telas import bp as portal_bp, bp_interno as cobrancas_bp
    from facilities.relatorios.telas import bp as relatorios_bp
    from facilities.telas import api as api_v1_bp, bp as telas_bp
    for bp in (core_bp, auth_bp, admin_bp, app_bp, passagem_bp, chamados_bp, cadastros_bp,
               campo_bp, rotas_bp, publico_bp, preventiva_bp, demandas_bp,
               equipes_bp, visitas_bp, materiais_bp, paineis_bp, integracao_api_bp,
               integracao_bp, portal_bp, cobrancas_bp, relatorios_bp, montagem_bp,
               centros_bp, telas_bp, api_v1_bp):
        app.register_blueprint(bp)
    # Os endereços das telas antigas (Fase 6b.2): só levam às novas.
    from facilities.telas import estreia
    estreia.registrar(app)


# As sondas da hospedagem (``/healthz``, ``/readyz``): não carregam a pessoa
# logada (o ``user_loader`` consulta o banco) — com o banco pendurado o
# ``/healthz`` também ficava pendurado (auditoria, Fase 3).
SONDAS = frozenset({'core.healthz', 'core.readyz'})


def _eh_sonda():
    return request.endpoint in SONDAS


def _quer_json():
    """As travas de sessão respondem JSON (e não redirecionam) a quem não
    navega: corpo JSON, envio (não-GET) e toda a API das telas novas."""
    return request.is_json or request.method != 'GET' or request.path.startswith('/api/v1/')


def _ate_a_seguranca(msg, quer_json):
    """A trava da segunda etapa: JSON (com o ``destino``) a quem não navega;
    quem navega vai à tela de segurança, que mostra o aviso ela mesma
    (``/api/v1/conta/seguranca``): a casca não lê os recados da sessão, e um
    recado guardado apareceria depois, noutra tela."""
    from facilities.telas import estreia
    destino = estreia.url_nova('auth.seguranca')
    if quer_json:
        return jsonify({'error': msg, 'destino': destino}), 403
    return redirect(destino)


def _sessao(app):
    from facilities.core.models import User

    @login_manager.user_loader
    def _carregar(ident):
        try:
            uid, _, epoca = str(ident).partition(':')
            u = db.session.get(User, int(uid))
        except (TypeError, ValueError):
            return None
        if u is None or not u.is_active or u.is_deleted:
            return None
        if str(u.session_epoch or 0) != (epoca or '0'):
            return None
        # "Ver como" (teste 360, 26/12/2026): o administrador que entrou no
        # modo passa a ser, neste pedido, a pessoa que ele escolheu ver. Fora
        # do modo (quase sempre), devolve a própria conta.
        from facilities.core import ver_como
        return ver_como.pessoa_da_vez(u)

    @login_manager.unauthorized_handler
    def _sem_login():
        if request.is_json or '/api/' in request.path or request.method != 'GET':
            return jsonify({'error': 'Sessão expirada. Entre de novo.'}), 401
        return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))

    @app.before_request
    def _porta_do_cliente():
        """Fase 9B: a conta de cliente fica no portal — tudo o mais é negado
        por padrão (rota nova do sistema não se abre ao cliente por descuido).
        Portal desligado derruba a sessão; sem a segunda etapa, só a tela de
        segurança."""
        if _eh_sonda():
            return None
        if not current_user.is_authenticated or current_user._effective_role() != 'cliente':
            return None
        from facilities.core import ver_como
        from facilities.core.auth import MSG_CLIENTE_SEM_ACESSO
        from facilities.portal.servico import cliente_ativo, liberado
        quer_json = _quer_json()
        # Teste 360-2: o administrador vendo o portal COMO o cliente ("Ver
        # como", só para ver). Quem entrou foi o administrador — com a senha
        # e a segunda etapa DELE —, então o portal desligado e a segunda etapa
        # do cliente não se cobram aqui (e a sessão do administrador nunca é
        # derrubada por causa da conta do cliente). O resto da porta vale
        # igual: só o portal abre, e os envios ficam bloqueados pelo modo
        # (``ver_como.antes_do_pedido``).
        no_modo = ver_como.estado() is not None
        if not no_modo and (not liberado() or not cliente_ativo(current_user)):
            logout_user()
            session.clear()
            if quer_json:
                return jsonify({'error': MSG_CLIENTE_SEM_ACESSO}), 401
            flash(MSG_CLIENTE_SEM_ACESSO, 'warning')
            return redirect(url_for('auth.login'))
        ep = request.endpoint or ''
        from facilities.telas import estreia
        if no_modo and ep in ver_como._LIVRES:
            return None            # "Voltar ao Administrador", sair, o app instalável
        if not no_modo and not current_user.totp_ativo:
            if ep in _LIVRES_SEM_SEGUNDA_ETAPA:
                return None
            return _ate_a_seguranca(MSG_SEGUNDA_ETAPA_DO_CLIENTE, quer_json)
        if ep.startswith('portal.') or ep in _LIVRES_DO_CLIENTE:
            return None
        # Fase 5: o portal nas telas novas (as páginas, as APIs dele e o
        # ``/api/v1/eu`` da casca) — e só ele; o resto de /novo e /api/v1 não.
        from facilities.telas.portal import ENDPOINTS_DO_CLIENTE
        if ep in ENDPOINTS_DO_CLIENTE:
            return None
        # Fase 6a: a segurança, a troca de senha e os avisos nas telas novas;
        # o Início (o endereço antigo e o novo) leva ao portal.
        from facilities.telas.conta import ENDPOINTS_DO_CLIENTE as DA_CONTA
        if ep in DA_CONTA:
            return None
        if ep == 'core.inicio':
            return redirect(estreia.url_nova('portal.inicio'))
        if ep == 'telas.inicio':
            return redirect('/novo' + url_for('portal.inicio'))
        if quer_json:
            return jsonify({'error': MSG_SO_DA_EQUIPE}), 403
        raise Forbidden(MSG_SO_DA_EQUIPE)

    @app.before_request
    def _segunda_etapa_obrigatoria():
        """Auditoria SEC-001 (decisão do dono, 19/10/2026): quem enxerga
        vários locais (gestão, diretoria e, desde 05/11/2026, o supervisor)
        não usa o sistema só com a senha.
        Até cadastrar o código do aplicativo autenticador, só abre a tela de
        segurança (e trocar a senha, sair). O cliente tem a porta própria."""
        if _eh_sonda():
            return None
        if not current_user.is_authenticated or current_user._effective_role() == 'cliente':
            return None
        from facilities.core import ver_como
        if ver_como.estado():
            # No "Ver como" quem entrou foi o administrador (com a segunda
            # etapa dele); a da pessoa não se cobra nem se mexe por aqui.
            return None
        from facilities.core.auth import exige_segunda_etapa
        if current_user.totp_ativo or not exige_segunda_etapa(current_user):
            return None
        ep = request.endpoint or ''
        if ep in _LIVRES_SEM_SEGUNDA_ETAPA:
            return None
        return _ate_a_seguranca(MSG_SEGUNDA_ETAPA_DA_EQUIPE, _quer_json())

    @app.before_request
    def _troca_obrigatoria():
        if _eh_sonda():
            return None
        from facilities.core import ver_como
        if (current_user.is_authenticated and current_user.must_change_password
                and not ver_como.estado()   # a senha da pessoa não é do administrador
                and request.endpoint not in _LIVRES_NA_TROCA):
            from facilities.telas import estreia
            destino = estreia.url_nova('auth.trocar_senha')
            if _quer_json():
                return jsonify({'error': MSG_TROCAR_A_SENHA, 'destino': destino}), 403
            return redirect(destino)

    @app.before_request
    def _modo_ver_como():
        """As travas do "Ver como" (``core/ver_como.py``): no "só ver" os
        envios não passam; a senha e a segunda etapa da pessoa ficam fora; o
        aviso no celular do aparelho do administrador não muda de dono."""
        if _eh_sonda() or not current_user.is_authenticated:
            return None
        from facilities.core import ver_como
        return ver_como.antes_do_pedido()

    @app.after_request
    def _cabecalhos(resp):
        # Tela e arquivo de quem está logado não ficam no cache do navegador:
        # no celular do posto, compartilhado, o próximo não vê pelo "voltar"
        # nem pelo cache o que o anterior abriu (auditoria SEC-014). A cópia
        # do modo sem sinal é do service worker, que se apaga ao sair.
        ep = request.endpoint or ''
        if _eh_sonda() or g.get('erro_de_banco'):
            # Sem perguntar quem está logado (consulta o banco): sonda e
            # erro de banco nunca vão para o cache, de ninguém.
            resp.headers['Cache-Control'] = 'no-store'
        elif (current_user.is_authenticated and ep != 'static'
                and not ep.startswith('app_instalavel.') and ep != 'campo.manifesto'):
            resp.headers['Cache-Control'] = 'no-store'
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        resp.headers.setdefault('Referrer-Policy', 'same-origin')
        # Câmera e localização só para o próprio sistema (foto da passagem e
        # do chamado; GPS na leitura do QR, 27/10/2026); microfone, ninguém.
        resp.headers.setdefault('Permissions-Policy',
                                'camera=(self), microphone=(), geolocation=(self)')
        # HSTS: depois do primeiro acesso em https o navegador não tenta mais
        # http — onde o cookie "Manter conectado" iria em texto claro. Vai
        # também quando o https termina no proxy (cookie Secure ligado); o
        # navegador ignora o cabeçalho recebido por http, então não prende o
        # desenvolvimento local.
        if request.is_secure or app.config.get('SESSION_COOKIE_SECURE'):
            resp.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
        # CSP (Fase 9A): script só dos arquivos do próprio sistema — nada de
        # <script> embutido nem onclick= (ver static/js/acoes.js). Um texto
        # injetado numa tela não roda. O estilo ainda aceita 'unsafe-inline'
        # (as telas da Passagem têm style= e <style>): o risco é bem menor que
        # o de script e a retirada fica para depois. A fonte Inter vem do
        # Google Fonts.
        resp.headers.setdefault('Content-Security-Policy', CSP)
        return resp


def _hora_local(dt, fmt='%d/%m/%Y %H:%M'):
    """Datetime gravado em UTC → horário de Brasília, formatado."""
    try:
        return tempo.fmt(dt, fmt)
    except Exception:
        try:
            return dt.strftime(fmt)
        except Exception:
            return str(dt)


def _data_invalida(app):
    """Data inválida vinda da tela → 400 com o motivo e o que fazer (JSON para
    a tela nova, página de erro para a navegação). Nenhuma tela troca a data
    errada por "hoje" em silêncio: quem lê datas usa ``tempo.ler_dia`` /
    ``ler_mes`` / ``ler_ano``, e a recusa cai aqui."""
    from facilities.core.erros import _responder
    from facilities.tempo import DataInvalida

    @app.errorhandler(DataInvalida)
    def _recusar(erro):
        return _responder(DataInvalida.codigo, str(erro), titulo='Data inválida')


def _ver_como_modo():
    """O modo "Ver como" para as páginas de Jinja → ``{pessoa, perfil, admin,
    agir, desde, sair}`` ou None (fora do modo, sem login, sem pedido)."""
    from flask import has_request_context, url_for
    if not has_request_context():
        return None
    from facilities.core import ver_como
    modo = ver_como.para_a_casca()
    if not modo:
        return None
    return {'pessoa': modo['pessoa'], 'perfil': modo['perfil'], 'admin': modo['admin'],
            'agir': modo['agir'], 'desde': tempo.fmt(modo['desde'], '%d/%m/%Y às %H:%M'),
            'sair': url_for('api_v1.api_ver_como_sair')}


def _jinja(app):
    # O que as páginas que ficaram no servidor usam (o login, o convite, o
    # erro, o QR público, instalar o aplicativo) — e a casca das telas novas.
    app.jinja_env.filters['hora_local'] = _hora_local
    app.jinja_env.globals['NOME_DO_SISTEMA'] = 'Trino Facilities'
    # Os nomes, as contagens e o "Sem dados" escritos de um jeito só (teste
    # 360, 27/12/2026): o mesmo formatador das telas de React, dos PDFs e
    # dos avisos — ``facilities/nomes.py`` e ``facilities/textos.py``.
    from facilities import nomes as _nomes, textos as _textos
    app.jinja_env.globals.update(juntar_nomes=_nomes.juntar, onde_do_ponto=_nomes.onde,
                                 hierarquia=_nomes.hierarquia,
                                 linhas_da_hierarquia=_nomes.linhas_da_hierarquia,
                                 plural=_textos.plural, palavra=_textos.palavra,
                                 SEM_DADOS=_textos.SEM_DADOS)
    app.jinja_env.filters['sem_repetir'] = _nomes.sem_repetir
    app.jinja_env.filters['ou_sem_dados'] = _textos.ou_sem_dados
    app.jinja_env.filters['dia_relativo'] = tempo.dia_relativo
    # A faixa do "Ver como" nas páginas que ficaram no servidor (a de erro,
    # sobretudo): na tela sem acesso a faixa não pode sumir (testes novos,
    # 27/12/2026). Só leitura — o mesmo dado que a casca recebe em /api/v1/eu.
    app.jinja_env.globals['ver_como_modo'] = _ver_como_modo
    # O nome e o ícone do aplicativo instalado: uma fonte só
    # (``core/app_instalavel.py``), para o manifesto, o iPhone e a página de
    # instalação dizerem a mesma coisa.
    from facilities.core import app_instalavel as _instalavel
    app.jinja_env.globals.update(NOME_DO_APP=_instalavel.NOME_DO_APP,
                                 NOME_CURTO_DO_APP=_instalavel.NOME_CURTO_DO_APP,
                                 ICONE_DO_APP=_instalavel.ICONE_DO_APP,
                                 ICONE_DO_IPHONE=_instalavel.ICONE_DO_IPHONE)
    from facilities.core.menu import montar as menu_do_sistema
    app.jinja_env.globals['menu_do_sistema'] = menu_do_sistema
    # ``url_for`` que já dá a tela nova: os links dessas páginas para o
    # resto do sistema (a marca, o sino, a conta, a barra do aplicativo).
    from facilities.telas.estreia import url_nova
    app.jinja_env.globals['url_nova'] = url_nova


def _comandos(app):
    @app.cli.command('criar-admin')
    @click.option('--email', prompt='E-mail do administrador')
    @click.option('--nome', prompt='Nome')
    def criar_admin(email, nome):
        """Cria (ou reativa) um administrador e mostra uma senha temporária."""
        from facilities.core.admin import _senha_temporaria
        from facilities.core.models import User
        email = email.strip().lower()
        u = User.por_email(email)
        if u is None:
            u = User(email=email, name=nome.strip() or email)
            db.session.add(u)
        u.role = 'master'
        u.is_active = True
        u.is_deleted = False
        senha = _senha_temporaria()
        u.set_password(senha)
        u.must_change_password = True
        db.session.commit()
        click.echo(f'Administrador {u.email} pronto. Senha temporária: {senha}')

    @app.cli.command('admin-inicial')
    def admin_inicial():
        """Primeiro administrador, sem terminal: lido de ``ADMIN_INICIAL_EMAIL``
        (e ``ADMIN_INICIAL_NOME``) a cada subida do site. Só age quando NÃO há
        administrador ativo — com a variável esquecida no painel, não faz nada.
        A senha é temporária (troca obrigatória no primeiro login, e a segunda
        etapa vem logo depois): ``ADMIN_INICIAL_SENHA`` se definida (mínimo de
        8 caracteres), senão uma sorteada, mostrada uma vez no log do deploy."""
        from facilities.core.admin import _senha_temporaria
        from facilities.core.models import User
        email = (os.environ.get('ADMIN_INICIAL_EMAIL') or '').strip().lower()
        if not email:
            return
        if User.query.filter_by(role='master', is_active=True, is_deleted=False).first():
            click.echo('admin-inicial: já existe administrador ativo; nada a fazer.')
            return
        senha = os.environ.get('ADMIN_INICIAL_SENHA') or ''
        informada = len(senha) >= 8
        if senha and not informada:
            click.echo('admin-inicial: ADMIN_INICIAL_SENHA tem menos de 8 caracteres; '
                       'usando uma senha sorteada.')
        if not informada:
            senha = _senha_temporaria()
        u = User.por_email(email)
        if u is None:
            u = User(email=email)
            db.session.add(u)
        u.name = (os.environ.get('ADMIN_INICIAL_NOME') or '').strip() or u.name or email
        u.role = 'master'
        u.is_active, u.is_deleted = True, False
        u.set_password(senha)
        u.must_change_password = True
        u.failed_login_count, u.lockout_until = 0, None
        u.session_epoch = (u.session_epoch or 0) + 1
        db.session.commit()
        if informada:
            click.echo(f'admin-inicial: administrador {u.email} pronto, com a senha de '
                       'ADMIN_INICIAL_SENHA (troca obrigatória no primeiro login).')
        else:
            click.echo(f'admin-inicial: administrador {u.email} pronto. Senha temporária: '
                       f'{senha} (troca obrigatória no primeiro login).')

    @app.cli.group('agendador')
    def agendador():
        """O relógio das rotas: gera as tarefas do dia e fecha as perdidas."""

    @agendador.command('rodar')
    @click.option('--origem', default='comando', show_default=True,
                  type=click.Choice(['comando', 'web']),
                  help='Quem chamou: o serviço agendador (comando) ou o laço do '
                       'servidor do site (web).')
    @click.option('--se-faz-mais-de', 'minutos', default=0, type=int, show_default=True,
                  help='Só roda se a última rodada terminou há mais de N minutos '
                       '(0 = roda sempre).')
    def agendador_rodar(origem, minutos):
        """Uma rodada: tarefas de hoje e amanhã; ordens preventivas e visitas
        da data; turnos encerrados → perdidas.
        Pode rodar quantas vezes quiser: não duplica nada."""
        from facilities.rotas.servico import passou_ha_pouco, resumo_da_rodada, rodar
        if passou_ha_pouco(minutos):
            click.echo(f'A rotina passou há menos de {minutos} min: nada a fazer agora.')
            return
        reg = rodar(origem=origem)
        db.session.commit()
        if reg is None:
            click.echo('Outra rodada já estava em andamento: nada a fazer agora.')
            return
        # A primeira linha é a de sempre (quem lê o log do cron conta com ela).
        click.echo(f'{reg.tarefas_geradas} tarefa(s) gerada(s), '
                   f'{reg.tarefas_perdidas} marcada(s) como perdida(s).')
        click.echo(f'Rodada ({origem}): {resumo_da_rodada(reg)}.')
        if not reg.ok:
            # O resto da rodada valeu; o código de saída avisa o cron.
            click.echo(f'Com erro:\n{reg.erro}', err=True)
            raise SystemExit(1)

    @app.cli.group('anexos')
    def anexos_cli():
        """Os arquivos enviados (fotos, documentos)."""

    @anexos_cli.command('espelhar')
    def anexos_espelhar():
        """Copia para o R2 o que está no disco (UPLOAD_FOLDER) e ainda não
        está lá. Cópia de segurança dos anexos quando STORAGE_BACKEND=local:
        o banco tem o pg_dump; as fotos só tinham o volume."""
        from facilities.object_storage import espelhar_no_r2
        n, ja, erros = espelhar_no_r2(app.config['UPLOAD_FOLDER'])
        click.echo(f'anexos espelhar: {n} arquivo(s) copiado(s), {ja} já estavam no R2, '
                   f'{erros} erro(s).')
        if erros:
            raise SystemExit(1)

    @anexos_cli.command('arquivar')
    def anexos_arquivar():
        """Um passo do arquivo das fotos antigas (o lote que o administrador
        começou na tela "Armazenamento de fotos"). É o mesmo passo da rodada do
        agendador, para rodar no serviço que enxerga as fotos (no Railway com
        volume, o web: ARQUIVO_FOTOS_NO_WEB=1)."""
        from facilities.arquivo_fotos.servico import rodada
        r = rodada()
        db.session.commit()
        if r is None:
            click.echo('anexos arquivar: nenhum lote em andamento que este servidor possa tocar.')
            return
        click.echo(f"anexos arquivar: {r['arquivadas']} foto(s) arquivada(s), "
                   f"{r['removidas']} removida(s) do principal, {r['falhas']} com erro.")

    @app.cli.group('chaves')
    def chaves_cli():
        """A chave que cifra os campos sensíveis do banco (core/cifra.py)."""

    @chaves_cli.command('gerar')
    def chaves_gerar():
        """Mostra uma chave nova para FIELD_ENCRYPTION_KEY (não grava nada)."""
        from facilities.core.cifra import gerar_chave
        click.echo(f'FIELD_ENCRYPTION_KEY={gerar_chave()}')
        click.echo('Guarde uma cópia no cofre offline ANTES de usar: sem ela, os dados '
                   'cifrados não voltam.')

    @chaves_cli.command('girar')
    def chaves_girar():
        """Liga a cifra num banco que já tem dado, ou troca a chave: cifra o
        que está aberto, recifra o resto com a chave principal e refaz os
        índices. Ligar: ponha FIELD_ENCRYPTION_KEY e rode. Trocar: chave nova
        em FIELD_ENCRYPTION_KEY, a antiga em FIELD_ENCRYPTION_OLD_KEYS, rode,
        e só então tire a antiga."""
        from facilities.core import cifra
        from facilities.core.cifra_banco import girar
        if not cifra.ligada():
            click.echo('FIELD_ENCRYPTION_KEY não definida: nada a cifrar.', err=True)
            raise SystemExit(1)
        for tabela, n in girar(db.session).items():
            click.echo(f'{tabela}: {n} linha(s) recifrada(s)')
        db.session.commit()

    @chaves_cli.command('conferir')
    def chaves_conferir():
        """Confere se algum campo sensível ficou sem cifra (sai com erro se sim)."""
        from facilities.core import cifra
        from facilities.core.cifra_banco import em_claro
        if not cifra.ligada():
            click.echo('A cifra está desligada (sem FIELD_ENCRYPTION_KEY): os campos sensíveis '
                       'ficam em texto aberto.', err=True)
        faltando = em_claro(db.session)
        for (tabela, coluna), n in faltando.items():
            click.echo(f'{tabela}.{coluna}: {n} valor(es) sem cifra', err=True)
        if faltando:
            raise SystemExit(1)
        click.echo('Todos os campos sensíveis estão cifrados.')

    @app.cli.group('push')
    def push_cli():
        """Avisos no celular (Web Push)."""

    @push_cli.command('chaves')
    def push_chaves():
        """Gera o par de chaves VAPID para pôr no ambiente."""
        from facilities.core.push import gerar_chaves
        privada, publica = gerar_chaves()
        click.echo(f'VAPID_PRIVATE_KEY={privada}')
        click.echo(f'VAPID_PUBLIC_KEY={publica}')
        click.echo('VAPID_SUBJECT=mailto:seu-email@grupotrino.com.br')

    @app.cli.command('semear-checklists')
    def semear_checklists():
        """Instala na biblioteca os checklists prontos de limpeza (não duplica)."""
        from facilities.rotas.biblioteca_pronta import semear
        criados = semear()
        db.session.commit()
        click.echo(f'{len(criados)} modelo(s) instalado(s)' + (': ' + ', '.join(criados)
                                                              if criados else '.'))

    @app.cli.command('semear-trino-frio')
    def semear_trino_frio():
        """Cadastro de teste da Trino Frio: empresa, cliente, local "Galpão
        Frio" e o plano de limpeza da planilha empacotada (não duplica)."""
        from facilities.rotas.plano_limpeza import semear_trino_frio
        loc, r = semear_trino_frio()
        db.session.commit()
        click.echo(f'Local "{loc.name}" (id {loc.id}): {r["rotas"]} rota(s) criada(s), '
                   f'{r["puladas"]} já existia(m); {r["itens"]} atividade(s); novos: '
                   f'{r["setores"]} setor(es), {r["ambientes"]} bloco(s), {r["pontos"]} '
                   f'ponto(s) com QR, {r["checklists"]} checklist(s).')
        for a in r['avisos']:
            click.echo(f'  ! {a}')

    @app.cli.group('rotas')
    def rotas_cli():
        """Rotas e checklists."""

    @rotas_cli.command('importar-plano')
    @click.argument('arquivo', type=click.Path(exists=True, dir_okay=False))
    @click.option('--local', 'local_id', type=int, required=True, help='Id do local.')
    @click.option('--dry-run', is_flag=True, help='Só mostra a prévia; não grava.')
    @click.option('--substituir', is_flag=True,
                  help='Rota com o mesmo nome já no local: desativa a antiga e cria a nova.')
    def rotas_importar_plano(arquivo, local_id, dry_run, substituir):
        """Lê a planilha "Plano de limpeza e conservação" e cria no local os
        blocos (um QR por bloco), os checklists e as rotas."""
        from facilities.core.models import Client
        from facilities.rotas import plano_limpeza
        from facilities.rotas.servico import RegraDaRota
        loc = db.session.get(Client, local_id)
        if loc is None or loc.is_deleted:
            raise click.ClickException(f'Local {local_id} não encontrado.')
        try:
            previa = plano_limpeza.planejar(plano_limpeza.ler(arquivo), loc)
            click.echo(plano_limpeza.descrever(previa))
            if dry_run:
                click.echo('(--dry-run: nada foi gravado)')
                return
            r = plano_limpeza.aplicar(previa, loc, None, substituir=substituir)
            db.session.commit()
        except RegraDaRota as erro:
            db.session.rollback()
            raise click.ClickException(erro.mensagem)
        click.echo(f'{r["rotas"]} rota(s) criada(s) ({r["substituidas"]} substituída(s)), '
                   f'{r["itens"]} atividade(s); novos: {r["setores"]} setor(es), '
                   f'{r["ambientes"]} bloco(s), {r["pontos"]} ponto(s) com QR, '
                   f'{r["checklists"]} checklist(s) ({r["checklists_atualizados"]} '
                   'reaproveitado(s)).')

    @app.cli.command('semear-modelos')
    @click.option('--contrato', 'contrato_id', type=int, required=True,
                  help='Id do contrato que recebe os modelos prontos.')
    @click.option('--servico', type=click.Choice(['limpeza', 'portaria', 'manutencao']),
                  multiple=True, help='Quais serviços (padrão: os três).')
    def semear_modelos(contrato_id, servico):
        """Cria as áreas e os modelos prontos de passagem de um contrato."""
        from facilities.passagem.modelos_prontos import semear
        criados = semear(contrato_id, servico or None)
        db.session.commit()
        click.echo(f'{len(criados)} modelo(s) criado(s): ' + ', '.join(criados))
