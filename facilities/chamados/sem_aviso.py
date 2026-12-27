"""O aviso FIXO do sino: demanda aberta que não chega a ninguém (teste 360-2).

O problema: um local sem gestor nem supervisor ativo ligado a ele. O chamado
abre, a ordem preventiva nasce, o público pede limpeza pelo QR, a visita
vence — e nenhum aviso sai, porque não há a quem avisar. Desde o teste 360
o administrador recebe um aviso comum quando isso acontece com um chamado;
mas aviso comum se lê uma vez e some, e o chamado continuava sem dono.

Aqui o alerta é calculado NA HORA, a partir do que está aberto (nada é
gravado): enquanto houver demanda aberta num local sem ninguém para ser
avisado, o administrador vê o alerta no alto dos Avisos e no número do sino.
Ele só some quando a causa some — alguém passa a cuidar do local, ou a
demanda ganha responsável/é encerrada. "Marcar todos como lidos" não o
apaga.

A ação que corrige fica no próprio alerta: ligar um gestor ou um supervisor
ao local (``ligar``). A pessoa ligada passa a receber os avisos do local e é
avisada do que já estava aberto.
"""
from flask import current_app, g, has_request_context

from facilities.core.models import Client, User
from facilities.extensions import db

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


def _abertos_sem_dono(client_ids):
    """``{local: {'chamados': [...], 'avisos': n, 'visitas': n}}`` — o que
    está aberto nos locais pedidos SEM responsável que possa atender."""
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    from facilities.chamados.servico import responsavel_ativo
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO, OcorrenciaPublica
    from facilities.visitas.models import PREVISTA, Visita
    client_ids = list(client_ids)
    por_local = {}
    if not client_ids:
        return por_local

    def do_local(cid):
        return por_local.setdefault(cid, {'chamados': [], 'avisos': 0, 'visitas': 0})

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


def pendencias(user):
    """Os alertas fixos de ``user`` (lista vazia para quem não é
    administrador): um por LOCAL sem ninguém para ser avisado, com o que
    está aberto nele.

    A ordem das contas é a do custo: primeiro os locais com algo aberto
    (barato), depois quais deles não têm a quem avisar (algumas consultas por
    local) e só para ESTES — o caso raro — a lista do que está aberto."""
    if not ve_o_alerta(user):
        return []
    com_algo = _locais_com_algo_aberto()
    if not com_algo:
        return []
    memo = {}
    locais = {c.id: c for c in Client.query.filter(Client.id.in_(list(com_algo)),
                                                   Client.is_deleted.is_(False),
                                                   Client.is_active.is_(True))
              if not _ha_quem_avisar(c.id, memo)}
    alertas = [{'local': locais[cid], 'chamados': aberto['chamados'],
                'avisos': aberto['avisos'], 'visitas': aberto['visitas']}
               for cid, aberto in _abertos_sem_dono(locais).items()]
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
    def n(q, um, varios):
        return f'{q} {um if q == 1 else varios}'
    partes = []
    if alerta['chamados']:
        partes.append(n(len(alerta['chamados']), 'chamado em aberto', 'chamados em aberto'))
    if alerta['avisos']:
        partes.append(n(alerta['avisos'], 'aviso do público (QR)', 'avisos do público (QR)'))
    if alerta['visitas']:
        partes.append(n(alerta['visitas'], 'visita de supervisão', 'visitas de supervisão'))
    lista = ', '.join(partes[:-1]) + (' e ' if len(partes) > 1 else '') + partes[-1]
    return (f'{lista} sem ninguém avisado: este local não tem gestor nem supervisor ativo '
            f'ligado a ele, e o que está aberto não tem responsável que possa atender.')


def ligar(admin, client_id, user_id):
    """A ação do alerta: liga a pessoa ao local (ela passa a receber os
    avisos dele) e a avisa do que já estava aberto. Devolve ``(local,
    pessoa, ja_estava)``. O commit é de quem chama."""
    from facilities.core.rotas import avisar
    if not ve_o_alerta(admin):
        raise RegraDoAlerta('Ligar pessoas aos locais é do administrador.', 403)
    local = db.session.get(Client, client_id) if client_id else None
    if local is None or local.is_deleted:
        raise RegraDoAlerta('Local não encontrado.', 404)
    pessoa = db.session.get(User, user_id) if user_id else None
    if (pessoa is None or pessoa.is_deleted or not pessoa.is_active
            or pessoa.role not in PERFIS_QUE_CUIDAM):
        raise RegraDoAlerta('Escolha um gestor (coordenador ou gerente) ou um supervisor '
                            'ativo para cuidar deste local.')
    ja_estava = local in pessoa.clients
    if not ja_estava:
        pessoa.clients.append(local)
        db.session.flush()
        # A carteira fica guardada por pedido (``hierarquia.carteira``): a que
        # foi calculada antes do vínculo já não vale.
        if has_request_context():
            g.pop('_carteiras', None)
    abertos = (_abertos_sem_dono([local.id]).get(local.id)
               or {'chamados': [], 'avisos': 0, 'visitas': 0})
    total = len(abertos['chamados']) + abertos['avisos'] + abertos['visitas']
    if total:
        avisar([pessoa.id], f'{local.name}: você passou a cuidar deste local',
               f'{admin.name} ligou você a {local.name}. Há {total} demanda(s) em aberto que '
               'ainda não tinham ninguém avisado. Abra as Demandas do local para dar '
               'andamento.', f'/demandas/?local={local.id}', tipo='local_sem_aviso',
               client_id=local.id)
    # Só os números no registro do servidor (sem nome nem e-mail).
    current_app.logger.info('sem_aviso: a pessoa %s ligou a pessoa %s ao local %s',
                            admin.id, pessoa.id, local.id)
    return local, pessoa, ja_estava
