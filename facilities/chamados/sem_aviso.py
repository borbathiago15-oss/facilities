"""O aviso FIXO do sino: demanda aberta que não chega a ninguém (teste 360-2).

O problema: uma operação sem gestor nem supervisor ativo ligado a ela. O
chamado abre, a ordem preventiva nasce, o público pede limpeza pelo QR, a
visita vence — e nenhum aviso sai, porque não há a quem avisar. Desde o
teste 360 o administrador recebe um aviso comum quando isso acontece com um
chamado; mas aviso comum se lê uma vez e some, e o chamado continuava sem
dono.

Aqui o alerta é calculado NA HORA, a partir do que está aberto (nada é
gravado): enquanto houver demanda aberta numa operação sem ninguém para ser
avisado, o administrador vê o alerta no alto dos Avisos e no número do sino.
Ele só some quando a causa some — alguém passa a cuidar da operação, ou a
demanda ganha responsável/é encerrada. "Marcar todos como lidos" não o
apaga.

O mesmo vale para a COBRANÇA DO CLIENTE e para o PEDIDO DE INSUMO (teste
360, 27/12/2026): os dois vão só para a gestão (coordenador e gerente — o
supervisor não recebe). Numa operação sem gestor ativo, a cobrança do
cliente e o pedido da equipe ficavam abertos sem que ninguém soubesse — e
sem alerta nenhum. Agora entram no mesmo alerta, com a ação que corrige:
ligar um coordenador ou um gerente à operação.

A ação que corrige fica no próprio alerta: ligar um gestor ou um supervisor
à operação (``ligar``). A pessoa ligada passa a receber os avisos dela e é
avisada do que já estava aberto.
"""
from flask import current_app, g, has_request_context

from facilities.core.models import Client, User
from facilities.extensions import db
from facilities.textos import plural

# Quem pode ser ligado ao local para passar a receber os avisos dele: a
# gestão (coordenador, gerente) e o supervisor — os mesmos que o "Novo
# chamado" avisa (``avisados_de_chamado_novo``).
PERFIS_QUE_CUIDAM = ('pleno', 'gerente', 'supervisor')
# Quantos chamados o alerta lista por local (o resto vira "e mais N").
CHAMADOS_NO_ALERTA = 5


class RegraDoAlerta(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def ve_o_alerta(user):
    """O alerta é do administrador: é quem liga as pessoas aos locais."""
    return user._effective_role() == 'master'


def _ha_quem_avisar(client_id, memo):
    """O local tem gestor ou supervisor ATIVO que receberia o aviso?"""
    from facilities.chamados.servico import _quem_recebe, avisados_de_chamado_novo
    if client_id not in memo:
        memo[client_id] = bool(_quem_recebe(avisados_de_chamado_novo(client_id), client_id))
    return memo[client_id]


def _locais_com_algo_aberto():
    """Os locais com chamado, aviso do público ou visita EM ABERTO — três
    consultas curtas. É o primeiro corte: o número do sino é calculado em
    toda tela do administrador, e na maioria dos locais há quem avisar."""
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO, OcorrenciaPublica
    from facilities.visitas.models import PREVISTA, Visita
    consultas = (
        db.session.query(Chamado.client_id).filter(Chamado.status.in_(STATUS_EM_ABERTO)),
        db.session.query(OcorrenciaPublica.client_id).filter(
            OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO)),
        db.session.query(Visita.client_id).filter(Visita.status == PREVISTA),
    )
    return {cid for q in consultas for (cid,) in q.distinct() if cid}


def _recebem(user_ids, client_id):
    """De ``user_ids``, quem recebe um aviso desta operação HOJE: ativo, não
    excluído e com a operação na carteira — a régua de ``core.rotas.avisar``,
    que é quem entrega a cobrança e o pedido de insumo."""
    from facilities.core.hierarquia import carteira
    ids = {u for u in (user_ids or ()) if u}
    if not ids:
        return []
    saida = []
    for u in User.query.filter(User.id.in_(ids), User.is_active.is_(True),
                               User.is_deleted.is_(False)):
        cart = carteira(u)
        if cart is None or client_id in cart:
            saida.append(u)
    return saida


def _ha_quem_receba_cobranca(client_id, memo):
    """A cobrança do cliente desta operação chega a alguém? (os gestores da
    operação e o gerente do cliente — ``portal.servico.coordenacao_do_local``)"""
    from facilities.portal.servico import coordenacao_do_local
    chave = ('cobranca', client_id)
    if chave not in memo:
        memo[chave] = bool(_recebem(coordenacao_do_local(client_id), client_id))
    return memo[chave]


def _ha_quem_receba_pedido(client_id, memo):
    """O pedido de insumo desta operação chega a alguém? (os gestores da
    operação — a mesma conta de ``materiais.servico.pedir``)"""
    from facilities.chamados.servico import gestores_do_contrato
    chave = ('pedido', client_id)
    if chave not in memo:
        memo[chave] = bool(_recebem(gestores_do_contrato(client_id), client_id))
    return memo[chave]


def _cobrancas_e_pedidos_abertos():
    """``({operação: nº de cobranças abertas}, {operação: nº de pedidos de
    insumo abertos})`` — duas consultas curtas, agrupadas."""
    from sqlalchemy import func
    from facilities.materiais.models import PEDIDO_ABERTO, PedidoInsumo
    from facilities.portal.models import ABERTA, Cobranca
    cobrancas = dict(db.session.query(Cobranca.client_id, func.count(Cobranca.id))
                     .filter(Cobranca.status == ABERTA).group_by(Cobranca.client_id).all())
    pedidos = dict(db.session.query(PedidoInsumo.client_id, func.count(PedidoInsumo.id))
                   .filter(PedidoInsumo.status == PEDIDO_ABERTO)
                   .group_by(PedidoInsumo.client_id).all())
    return cobrancas, pedidos


def _vazio():
    return {'chamados': [], 'avisos': 0, 'visitas': 0, 'cobrancas': 0, 'insumos': 0}


def _abertos_sem_dono(client_ids):
    """``{operação: {'chamados': [...], 'avisos': n, 'visitas': n,
    'cobrancas': 0, 'insumos': 0}}`` — o que está aberto nas operações
    pedidas SEM responsável que possa atender. (A cobrança e o pedido de
    insumo entram em ``pendencias``: a régua deles é outra.)"""
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    from facilities.chamados.servico import responsavel_ativo
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO, OcorrenciaPublica
    from facilities.visitas.models import PREVISTA, Visita
    client_ids = list(client_ids)
    por_local = {}
    if not client_ids:
        return por_local

    def do_local(cid):
        return por_local.setdefault(cid, _vazio())

    ativos = {}

    def pode_atender(user_id, cid):
        chave = (user_id, cid)
        if chave not in ativos:
            ativos[chave] = responsavel_ativo(user_id, cid)
        return ativos[chave]

    for ch in (Chamado.query.filter(Chamado.status.in_(STATUS_EM_ABERTO),
                                    Chamado.client_id.in_(client_ids))
               .order_by(Chamado.id).all()):
        if not pode_atender(ch.responsavel_id, ch.client_id):
            do_local(ch.client_id)['chamados'].append(ch)
    for oc in OcorrenciaPublica.query.filter(
            OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO),
            OcorrenciaPublica.client_id.in_(client_ids)).all():
        if not pode_atender(oc.atendida_por or oc.responsavel_id, oc.client_id):
            do_local(oc.client_id)['avisos'] += 1
    for v in Visita.query.filter(Visita.status == PREVISTA,
                                 Visita.client_id.in_(client_ids)).all():
        if not pode_atender(v.supervisor_id, v.client_id):
            do_local(v.client_id)['visitas'] += 1
    return por_local


def _sem_destinatario(client_ids, memo, cobrancas=None, pedidos=None):
    """O que está aberto e não chega a ninguém nas operações pedidas, já com
    a cobrança do cliente e o pedido de insumo: ``{operação: {...}}``.

    Duas réguas, porque os avisos são de quem são:

    * chamado, aviso do público e visita: a operação sem gestor NEM
      supervisor ativo, e a demanda sem responsável que possa atender;
    * cobrança do cliente e pedido de insumo: a operação sem GESTOR ativo
      (eles não vão ao supervisor)."""
    client_ids = list(client_ids)
    if cobrancas is None or pedidos is None:
        cobrancas, pedidos = _cobrancas_e_pedidos_abertos()
    por_local = _abertos_sem_dono([cid for cid in client_ids if not _ha_quem_avisar(cid, memo)])
    for cid in client_ids:
        if cobrancas.get(cid) and not _ha_quem_receba_cobranca(cid, memo):
            por_local.setdefault(cid, _vazio())['cobrancas'] = cobrancas[cid]
        if pedidos.get(cid) and not _ha_quem_receba_pedido(cid, memo):
            por_local.setdefault(cid, _vazio())['insumos'] = pedidos[cid]
    return por_local


def pendencias(user):
    """Os alertas fixos de ``user`` (lista vazia para quem não é
    administrador): um por OPERAÇÃO com demanda aberta que não chega a
    ninguém, com o que está aberto nela.

    A ordem das contas é a do custo: primeiro as operações com algo aberto
    (barato), depois quais delas não têm a quem avisar (algumas consultas por
    operação) e só para ESTAS — o caso raro — a lista do que está aberto."""
    if not ve_o_alerta(user):
        return []
    cobrancas, pedidos = _cobrancas_e_pedidos_abertos()
    com_algo = _locais_com_algo_aberto() | set(cobrancas) | set(pedidos)
    if not com_algo:
        return []
    memo = {}
    locais = {c.id: c for c in Client.query.filter(Client.id.in_(list(com_algo)),
                                                   Client.is_deleted.is_(False),
                                                   Client.is_active.is_(True))}
    alertas = [{'local': locais[cid], **aberto}
               for cid, aberto in _sem_destinatario(locais, memo, cobrancas, pedidos).items()]
    alertas.sort(key=lambda a: (a['local'].name or '').lower())
    return alertas


def quantos(user):
    """Quantos alertas fixos entram no número do sino. Um erro aqui nunca
    derruba a tela (o número é enfeite perto do resto): fica em zero e vai
    para o log."""
    try:
        return len(pendencias(user))
    except Exception:                    # noqa: BLE001
        db.session.rollback()
        current_app.logger.exception('sem_aviso: a contagem do alerta fixo falhou')
        return 0


def quem_pode_cuidar():
    """As pessoas que o administrador pode ligar ao local, em ordem de nome."""
    return (User.query.filter(User.is_active.is_(True), User.is_deleted.is_(False),
                              User.role.in_(PERFIS_QUE_CUIDAM))
            .order_by(User.name).all())


def frase(alerta):
    """O alerta em palavras: o que está aberto e por que ninguém soube."""
    partes = []
    if alerta['chamados']:
        partes.append(plural(len(alerta['chamados']), 'chamado em aberto', 'chamados em aberto'))
    if alerta['avisos']:
        partes.append(plural(alerta['avisos'], 'aviso do público (QR)', 'avisos do público (QR)'))
    if alerta['visitas']:
        partes.append(plural(alerta['visitas'], 'visita de supervisão', 'visitas de supervisão'))
    da_gestao = []
    if alerta.get('cobrancas'):
        da_gestao.append(plural(alerta['cobrancas'], 'cobrança do cliente',
                                'cobranças do cliente'))
    if alerta.get('insumos'):
        da_gestao.append(plural(alerta['insumos'], 'pedido de insumo', 'pedidos de insumo'))
    tudo = partes + da_gestao
    lista = ', '.join(tudo[:-1]) + (' e ' if len(tudo) > 1 else '') + tudo[-1]
    so_gestao = ('a cobrança do cliente e o pedido de insumo vão só para a gestão (o supervisor '
                 'não recebe). Ligue um coordenador ou um gerente à operação')
    if not partes:
        # Só cobrança/pedido: a operação pode até ter supervisor — falta gestor.
        return (f'{lista} sem ninguém avisado: esta operação não tem gestor (coordenador ou '
                f'gerente) ativo ligado a ela, e {so_gestao}.')
    return (f'{lista} sem ninguém avisado: esta operação não tem gestor nem supervisor ativo '
            'ligado a ela, e o que está aberto não tem responsável que possa atender.'
            + (f' Atenção: {so_gestao}.' if da_gestao else ''))


def ligar(admin, client_id, user_id):
    """A ação do alerta: liga a pessoa ao local (ela passa a receber os
    avisos dele) e a avisa do que já estava aberto. Devolve ``(local,
    pessoa, ja_estava)``. O commit é de quem chama."""
    from facilities.core.rotas import avisar
    if not ve_o_alerta(admin):
        raise RegraDoAlerta('Ligar pessoas às operações é do administrador.', 403)
    local = db.session.get(Client, client_id) if client_id else None
    if local is None or local.is_deleted:
        raise RegraDoAlerta('Operação não encontrada.', 404)
    pessoa = db.session.get(User, user_id) if user_id else None
    if (pessoa is None or pessoa.is_deleted or not pessoa.is_active
            or pessoa.role not in PERFIS_QUE_CUIDAM):
        raise RegraDoAlerta('Escolha um gestor (coordenador ou gerente) ou um supervisor '
                            'ativo para cuidar desta operação.')
    ja_estava = local in pessoa.clients
    if not ja_estava:
        pessoa.clients.append(local)
        db.session.flush()
        # A carteira fica guardada por pedido (``hierarquia.carteira``): a que
        # foi calculada antes do vínculo já não vale.
        if has_request_context():
            g.pop('_carteiras', None)
    # O que estava aberto sem dono — e, para quem é da gestão, as cobranças do
    # cliente e os pedidos de insumo que esperavam (só a gestão os recebe).
    abertos = _abertos_sem_dono([local.id]).get(local.id) or _vazio()
    total = len(abertos['chamados']) + abertos['avisos'] + abertos['visitas']
    if pessoa.role in ('pleno', 'gerente'):
        cobrancas, pedidos = _cobrancas_e_pedidos_abertos()
        total += cobrancas.get(local.id, 0) + pedidos.get(local.id, 0)
    if total:
        avisar([pessoa.id], f'{local.name}: você passou a cuidar desta operação',
               f'{admin.name} ligou você a {local.name}. Há '
               + plural(total, 'demanda em aberto que ainda não tinha',
                        'demandas em aberto que ainda não tinham')
               + ' ninguém avisado. Abra as Demandas da operação para dar andamento.',
               f'/demandas/?local={local.id}', tipo='local_sem_aviso',
               client_id=local.id)
    # Só os números no registro do servidor (sem nome nem e-mail).
    current_app.logger.info('sem_aviso: a pessoa %s ligou a pessoa %s ao local %s',
                            admin.id, pessoa.id, local.id)
    return local, pessoa, ja_estava
