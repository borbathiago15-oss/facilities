"""O "Ver como" (teste 360 de 26/12/2026, item 6).

O administrador vê o sistema como outra pessoa da equipe (supervisor,
encarregado/ASG, técnico, coordenador, gerente, diretoria) SEM senha
temporária: a senha, a segunda etapa e as sessões da pessoa não são tocadas.

Como funciona:

* Quem está logado continua sendo o administrador. A marca do modo fica na
  sessão DELE (``session['ver_como']``) e, a cada pedido, quem carrega a
  sessão (``facilities/__init__.py``, ``_carregar``) entrega a PESSOA como
  ``current_user`` — o menu, as telas, os locais e as permissões passam a ser
  os dela, pelas mesmas regras de sempre. Nenhuma regra de acesso muda.
* Cada entrada grava uma linha em ``ver_como_registros`` (quem, como quem,
  com que perfil, de quando a quando, como terminou, se podia enviar e
  quantos envios fez). A lista aparece em Administração → Pessoas.
* Dois jeitos de entrar: "só ver" (os envios ficam bloqueados) e "ver e
  testar envios" (o que for enviado fica gravado em nome da pessoa — é o que
  a senha temporária fazia, agora com registro).
* Em qualquer dos dois, a conta da PESSOA não se mexe por aqui: trocar a
  senha e a segunda etapa ficam fora do modo, e o aviso no celular
  (Web Push) do aparelho do administrador não passa para a pessoa.
* Outro administrador fica fora: administrador não assume administrador.
* O CLIENTE (portal) entra desde o teste 360-2, SOMENTE PARA VER: o
  administrador abre o portal como a conta do cliente e confere o que ela
  enxerga (locais, chamados, relatórios, cobranças). Nada se envia em nome
  do cliente — não existe "ver e testar envios" para ele. Vale mesmo com o
  portal ainda desligado para o login dos clientes
  (``CLIENTE_EXTERNO_LIBERADO``): quem entrou foi o administrador, e a regra
  do login do cliente não muda.
"""
from datetime import datetime

from flask import current_app, g, jsonify, request, session

from facilities.core.models import PERFIS, User, VerComoRegistro
from facilities.extensions import db

CHAVE = 'ver_como'

# Quem pode ser visto: a equipe e (teste 360-2) o cliente. Fora o
# administrador.
PERFIS_QUE_PODEM_SER_VISTOS = ('visualizador', 'gerente', 'pleno', 'supervisor',
                               'encarregado', 'asg', 'tecnico', 'cliente')
# Perfis em que o modo é SÓ PARA VER: o pedido de "ver e testar envios" não
# vale para eles (``iniciar`` grava "só ver").
PERFIS_SO_PARA_VER = ('cliente',)

# Como o modo terminou (``VerComoRegistro.motivo_fim``).
MOTIVOS = {
    'voltou': 'Voltou ao Administrador',
    'saiu': 'Saiu do sistema',
    'trocou': 'Passou a ver como outra pessoa',
    'pessoa': 'A pessoa foi desativada ou mudou de perfil',
    'sessao': 'A sessão do administrador mudou',
}

MSG_SO_VER = ('Modo "Ver como", só para ver: nada foi enviado. Para testar um envio, volte ao '
              'Administrador e entre de novo em "Ver e testar envios".')
MSG_SO_VER_CLIENTE = ('Modo "Ver como" de cliente: é só para ver. Nada foi enviado em nome do '
                      'cliente.')
MSG_CONTA_DA_PESSOA = ('No modo "Ver como" a senha e a segunda etapa da pessoa não aparecem nem '
                       'mudam. Volte ao Administrador.')

# O que continua valendo no modo, em qualquer dos dois jeitos: sair dele, sair
# do sistema e o que não é de ninguém (arquivos, sondas, o app instalável).
_LIVRES = frozenset({'api_v1.api_ver_como_sair', 'auth.logout', 'static', 'core.healthz',
                     'app_instalavel.service_worker', 'app_instalavel.manifesto',
                     'app_instalavel.versao', 'app_instalavel.sessao', 'campo.manifesto'})

# A conta da pessoa (senha e segunda etapa): fora do modo. A leitura da tela
# de segurança também — ela sorteia e grava o segredo pendente da pessoa.
_DA_CONTA_DA_PESSOA = frozenset({'api_v1.api_seguranca', 'api_v1.api_seguranca_codigo_novo',
                                 'api_v1.api_ativar_codigo', 'api_v1.api_desativar_codigo',
                                 'api_v1.api_trocar_senha_dados', 'api_v1.api_trocar_senha'})

# O aviso no celular é do APARELHO: no modo, o navegador do administrador
# não passa a receber os avisos da pessoa (nem perde os dele).
_DO_APARELHO = frozenset({'publico.push_inscrever', 'publico.push_sair'})


def pode_ser_vista(admin, pessoa):
    """``None`` se o administrador pode ver como ``pessoa``; senão, o motivo."""
    if pessoa is None or pessoa.is_deleted:
        return 'Pessoa não encontrada.'
    if pessoa.id == admin.id:
        return 'Esta é a sua própria conta.'
    if not pessoa.is_active:
        return f'{pessoa.name} está desativada. Ative a pessoa antes de ver como ela.'
    if pessoa._effective_role() not in PERFIS_QUE_PODEM_SER_VISTOS:
        return 'O "Ver como" não vale para outro administrador.'
    if pessoa._effective_role() == 'cliente':
        # O portal mostra os locais do CLIENTE da conta: sem cliente ativo
        # não há o que ver.
        from facilities.portal.servico import cliente_ativo
        if not cliente_ativo(pessoa):
            return (f'A conta de {pessoa.name} não está ligada a um cliente ativo. Ative o '
                    'cliente (em Clientes) ou ligue a conta a um cliente antes de ver como ela.')
    return None


def so_para_ver(pessoa):
    """O modo, para esta pessoa, é somente leitura? (o cliente)"""
    return pessoa._effective_role() in PERFIS_SO_PARA_VER


def _fechar(registro, motivo, agora=None):
    if registro is not None and registro.encerrado_em is None:
        registro.encerrado_em = agora or datetime.utcnow()
        registro.motivo_fim = motivo


def iniciar(admin, pessoa, agir=False):
    """Entra no modo: fecha o que o administrador tinha aberto, grava o
    registro e marca a sessão. Quem chama já conferiu ``pode_ser_vista``."""
    agora = datetime.utcnow()
    for aberto in VerComoRegistro.query.filter_by(admin_id=admin.id, encerrado_em=None).all():
        _fechar(aberto, 'trocou', agora)
    r = VerComoRegistro(admin_id=admin.id, pessoa_id=pessoa.id,
                        perfil=pessoa._effective_role(), iniciado_em=agora,
                        # O cliente é só para ver, peça o que pedir.
                        pode_agir=bool(agir) and not so_para_ver(pessoa), envios=0)
    db.session.add(r)
    db.session.commit()
    session[CHAVE] = {'admin': admin.id, 'epoca': admin.session_epoch or 0,
                      'pessoa': pessoa.id, 'registro': r.id}
    current_app.logger.info('ver_como: %s (id %s) entrou como %s (id %s, %s), %s — registro %s',
                            admin.email, admin.id, pessoa.email, pessoa.id, r.perfil,
                            'ver e testar envios' if r.pode_agir else 'só ver', r.id)
    return r


def pessoa_da_vez(admin):
    """Para quem carrega a sessão: a pessoa assumida, se o administrador está
    no modo e tudo ainda vale; senão o próprio ``admin`` (e a marca que não
    vale mais sai da sessão, com o registro fechado)."""
    marca = session.get(CHAVE)
    if not marca:
        return admin
    try:
        do_admin = (marca['admin'], marca['epoca']) == (admin.id, admin.session_epoch or 0)
        registro = db.session.get(VerComoRegistro, int(marca['registro']))
        pessoa = db.session.get(User, int(marca['pessoa']))
    except (KeyError, TypeError, ValueError):
        session.pop(CHAVE, None)
        return admin
    motivo = None
    if (not do_admin or admin._effective_role() != 'master' or registro is None
            or registro.encerrado_em is not None
            or (registro.admin_id, registro.pessoa_id) != (admin.id, marca['pessoa'])):
        motivo = 'sessao'
    elif pode_ser_vista(admin, pessoa) is not None or pessoa._effective_role() != registro.perfil:
        motivo = 'pessoa'
    if motivo:
        session.pop(CHAVE, None)
        if registro is not None and registro.admin_id == admin.id:
            _fechar(registro, motivo)
            db.session.commit()
        return admin
    g.ver_como = {'admin': admin, 'registro': registro}
    return pessoa


def estado():
    """``{'admin', 'registro'}`` quando este pedido está no modo; senão None."""
    return g.get('ver_como')


def quem_esta_logado(current_user):
    """A conta que de fato entrou: no modo, o administrador."""
    e = estado()
    return e['admin'] if e else current_user._get_current_object()


def encerrar(motivo):
    """Sai do modo (se estava nele). Não faz commit: quem chama fecha."""
    e = estado()
    session.pop(CHAVE, None)
    if not e:
        return None
    _fechar(e['registro'], motivo)
    current_app.logger.info('ver_como: registro %s encerrado (%s), %s envio(s)',
                            e['registro'].id, motivo, e['registro'].envios)
    return e['registro']


def esquecer_marca():
    """Um login novo nunca começa dentro do modo de uma sessão anterior: a
    marca sai e o registro dela fecha. Não faz commit: quem chama fecha."""
    marca = session.pop(CHAVE, None)
    if not isinstance(marca, dict):
        return
    try:
        registro = db.session.get(VerComoRegistro, int(marca['registro']))
    except (KeyError, TypeError, ValueError):
        return
    _fechar(registro, 'sessao')


def antes_do_pedido():
    """As travas do modo (``before_request``): devolve a resposta quando o
    pedido não segue; ``None`` deixa passar."""
    e = estado()
    if not e:
        return None
    ep = request.endpoint or ''
    if ep in _LIVRES:
        return None
    if ep in _DO_APARELHO:
        return jsonify({'ok': True})
    if ep in _DA_CONTA_DA_PESSOA:
        return jsonify({'error': MSG_CONTA_DA_PESSOA}), 403
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return None
    registro = e['registro']
    if registro.perfil in PERFIS_SO_PARA_VER:
        # Nem com o registro adulterado: como cliente nada se envia.
        return jsonify({'error': MSG_SO_VER_CLIENTE}), 403
    if not registro.pode_agir:
        return jsonify({'error': MSG_SO_VER}), 403
    # O envio vale, em nome da pessoa: fica contado no registro (gravado já,
    # para não depender do que a ação fizer com a transação) e no log.
    VerComoRegistro.query.filter_by(id=registro.id).update(
        {VerComoRegistro.envios: VerComoRegistro.envios + 1})
    db.session.commit()
    current_app.logger.info('ver_como: registro %s, envio em nome de id %s: %s %s',
                            registro.id, registro.pessoa_id, request.method, request.path)
    return None


def para_a_casca():
    """O que a faixa do modo mostra em toda tela (``/api/v1/eu``)."""
    e = estado()
    if not e:
        return None
    r = e['registro']
    return {'pessoa': r.pessoa.name, 'perfil': PERFIS.get(r.perfil, r.perfil),
            'admin': e['admin'].name, 'agir': bool(r.pode_agir), 'desde': r.iniciado_em}


def rotulo_do_perfil(perfil):
    return PERFIS.get(perfil, perfil)


def ultimos(limite=30):
    """Os registros mais recentes, para a lista da auditoria."""
    return (VerComoRegistro.query.order_by(VerComoRegistro.iniciado_em.desc(),
                                           VerComoRegistro.id.desc()).limit(limite).all())
