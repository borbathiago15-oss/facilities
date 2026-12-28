"""Chegada no local (bloco do técnico, decisões do dono de 22/10/2026).

* O local pode ter UM ponto marcado como ENTRADA (``PontoInspecao.
  entrada_do_local``). Quem está no posto lê esse QR ao chegar: fica a
  ``Chegada`` do dia (pessoa, local, dia local). Ler de novo no mesmo dia
  devolve a mesma, sem duplicar.
* Com entrada cadastrada, nenhum checklist do local é aceito no dia sem a
  chegada (``servico.registrar_execucao``). Local SEM entrada segue como
  antes: sem exigência.
* O QR da entrada não pôde ser lido (etiqueta rasgada, celular sem câmera)?
  A gestão LIBERA a chegada da pessoa no dia (``liberar``), marcada
  ``com_camera=False`` e com quem liberou.
* Celular compartilhado: a chegada é de QUEM está operando o aparelho
  (``assumido``), não da conta aberta nele — uma por pessoa, local e dia. A
  liberação da gestão para a conta do aparelho vale para quem o opera (o ASG
  não tem acesso próprio para ser liberado).
* Presença só com localização (decisão do dono, 27/12/2026): abrir o link do
  QR não registra nada — só o envio explícito (``registrar``), e só com a
  posição do celular válida (``gps.para_confirmar``: latitude e longitude
  reais, dentro do raio da operação). Sem posição, imprecisa ou de fora do
  raio, a chegada NÃO é registrada: a pessoa lê o motivo e o que fazer. O
  caminho sem localização é o que já existia — a gestão libera —, e a tela o
  escreve como "sem localização", nunca como "no local".

O commit é sempre de quem chama.
"""
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

from facilities import tempo
from facilities.extensions import db
from facilities.cadastros.servico import ponto_de_entrada
from facilities.rotas.models import Chegada, TurnoAssumido


def _regra(mensagem, codigo=400, **extra):
    from facilities.rotas.servico import RegraDaRota
    return RegraDaRota(mensagem, codigo, **extra)


def _carteira(user, client_id):
    from facilities.core.acesso import allowed_client_ids_or_none
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and client_id not in permitidos:
        raise _regra('Esta operação não está entre as suas.', 403)


# Quanto antes de o turno começar a chegada já vale para ele (quem chega
# cedo): a de ontem só serve ao turno que virou a noite se foi lida perto dele.
ANTECEDENCIA_DA_CHEGADA = timedelta(hours=3)


def _do_turno_de_ontem(uid, client_ids, agora_utc):
    """``{local: chegada}`` de ONTEM que ainda vale agora (teste de estresse
    3): a do turno que começou ontem e ainda não acabou — o noturno. Quem leu
    o QR da entrada às 21h50 e segue no posto à 1h da manhã já chegou: antes,
    a meia-noite apagava a chegada e o checklist era recusado ("Confirme a
    chegada no local") no meio do turno.

    Só vale a chegada lida a partir de ``ANTECEDENCIA_DA_CHEGADA`` antes do
    começo desse turno: a de ontem de manhã não abre o noturno."""
    from facilities.rotas import dia_operacional
    inicios = dia_operacional.turno_de_ontem_em_curso(client_ids, agora_utc, user_id=uid)
    if not inicios:
        return {}
    ontem = tempo.local(agora_utc).date() - timedelta(days=1)
    return {ch.client_id: ch for ch in Chegada.query.filter(
        Chegada.user_id == uid, Chegada.assumido_id.is_(None),
        Chegada.client_id.in_(list(inicios)), Chegada.data == ontem)
        if ch.chegou_em >= inicios[ch.client_id] - ANTECEDENCIA_DA_CHEGADA}


def _do_operador(assumido, client_id, dia):
    """As chegadas que valem para quem está operando o aparelho, no ``dia``:
    as dela (em qualquer aparelho), a feita no acesso próprio dela, se houver,
    e a liberada pela gestão para a conta do aparelho."""
    mesma = (TurnoAssumido.funcionario_id == assumido.funcionario_id
             if assumido.funcionario_id else TurnoAssumido.pessoa_id == assumido.pessoa_id)
    condicoes = [Chegada.assumido_id.in_(db.select(TurnoAssumido.id).where(mesma)),
                 db.and_(Chegada.assumido_id.is_(None), Chegada.user_id == assumido.user_id,
                         Chegada.liberada_por.isnot(None))]
    pessoa = (assumido.funcionario.usuario if assumido.funcionario is not None
              else assumido.pessoa)
    if pessoa is not None:
        condicoes.append(db.and_(Chegada.assumido_id.is_(None), Chegada.user_id == pessoa.id))
    return (Chegada.query.filter(Chegada.client_id == client_id, Chegada.data == dia,
                                 db.or_(*condicoes))
            .order_by(Chegada.chegou_em, Chegada.id).first())


def _do_operador_agora(assumido, client_id, agora_utc):
    """``de_hoje`` de quem opera o aparelho, com a mesma régua do turno que
    virou a noite."""
    dia = tempo.local(agora_utc).date()
    chegada = _do_operador(assumido, client_id, dia)
    if chegada is not None:
        return chegada
    from facilities.rotas import dia_operacional
    inicio = dia_operacional.turno_de_ontem_em_curso([client_id], agora_utc).get(client_id)
    if inicio is None:
        return None
    chegada = _do_operador(assumido, client_id, dia - timedelta(days=1))
    if chegada is not None and chegada.chegou_em >= inicio - ANTECEDENCIA_DA_CHEGADA:
        return chegada
    return None


def dos_operadores(conta, client_ids, agora_utc=None):
    """``{local: {chave da pessoa: {'id', 'hora', 'dia', 'com_camera'}}}`` para quem
    assumiu este aparelho de ontem para cá — o aplicativo mostra a chegada de
    quem está operando, não a da conta."""
    agora_utc = agora_utc or datetime.utcnow()
    saida, vistos = {}, set()
    for a in (TurnoAssumido.query.filter(
            TurnoAssumido.user_id == conta.id,
            TurnoAssumido.client_id.in_(list(client_ids) or [-1]),
            TurnoAssumido.assumido_em >= agora_utc - timedelta(days=3))
            .order_by(TurnoAssumido.id.desc())):
        chave = f'f{a.funcionario_id}' if a.funcionario_id else f'u{a.pessoa_id}'
        if (a.client_id, chave) in vistos:
            continue
        vistos.add((a.client_id, chave))
        c = _do_operador_agora(a, a.client_id, agora_utc)
        if c is not None:
            saida.setdefault(a.client_id, {})[chave] = {
                'id': c.id, 'hora': tempo.fmt(c.chegou_em, '%H:%M'), 'com_camera': c.com_camera,
                'dia': tempo.local(c.chegou_em).date().isoformat()}
    return saida


def de_hoje(user, client_id, agora_utc=None, assumido=None):
    """A chegada da pessoa neste local que vale AGORA (ou None): a do dia
    LOCAL de ``agora_utc`` ou, no turno que virou a noite, a de ontem
    (``_do_turno_de_ontem``). ``assumido``: quem está operando o aparelho."""
    agora_utc = agora_utc or datetime.utcnow()
    if assumido is not None:
        return _do_operador_agora(assumido, client_id, agora_utc)
    dia = tempo.local(agora_utc).date()
    chegada = no_dia(user, client_id, dia)
    if chegada is None:
        uid = user if isinstance(user, int) else user.id
        chegada = _do_turno_de_ontem(uid, [client_id], agora_utc).get(client_id)
    return chegada


def dos_locais(user, client_ids, agora_utc=None):
    """Para a tela com vários locais: ``({local: ponto de entrada},
    {local: chegada de hoje da pessoa})`` em poucas consultas. A chegada de
    hoje é a que vale agora (``de_hoje``)."""
    from facilities.cadastros.models import PontoInspecao
    agora_utc = agora_utc or datetime.utcnow()
    ids = list(client_ids) or [-1]
    entradas = {}
    for p in (PontoInspecao.query.filter(PontoInspecao.client_id.in_(ids),
                                         PontoInspecao.entrada_do_local.is_(True),
                                         PontoInspecao.is_active.is_(True))
              .order_by(PontoInspecao.id)):
        entradas.setdefault(p.client_id, p)      # o mesmo de ``ponto_de_entrada``
    dia = tempo.local(agora_utc).date()
    uid = user if isinstance(user, int) else user.id
    hoje = {ch.client_id: ch for ch in Chegada.query.filter(
        Chegada.user_id == uid, Chegada.assumido_id.is_(None),
        Chegada.client_id.in_(ids), Chegada.data == dia)}
    faltam = [cid for cid in ids if cid not in hoje]     # a mesma régua de ``de_hoje``
    if faltam:
        hoje.update(_do_turno_de_ontem(uid, faltam, agora_utc))
    return entradas, hoje


def no_dia(user, client_id, dia):
    uid = user if isinstance(user, int) else user.id
    return Chegada.query.filter_by(user_id=uid, client_id=client_id, data=dia,
                                   assumido_id=None).first()


def exige_chegada(client_id):
    """O local tem ponto de entrada ativo? Então o checklist exige a chegada."""
    return ponto_de_entrada(client_id) is not None


def _gravar(user_id, ponto, dia, chegou_em, com_camera, liberada_por=None, assumido=None):
    """Insere a chegada do dia; se já existe (ou outra leitura entrou ao
    mesmo tempo), devolve a existente. → (chegada, nova)"""
    def existente():
        if assumido is not None:
            return _do_operador(assumido, ponto.client_id, dia)
        return no_dia(user_id, ponto.client_id, dia)

    ja = existente()
    if ja is not None:
        return ja, False
    c = Chegada(user_id=user_id, client_id=ponto.client_id, ponto_id=ponto.id, data=dia,
                chegou_em=chegou_em, com_camera=com_camera, liberada_por=liberada_por,
                assumido=assumido)
    try:
        with db.session.begin_nested():
            db.session.add(c)
    except IntegrityError:
        ja = existente()
        if ja is None:
            raise
        return ja, False
    return c, True


# O que a recusa por falta de localização diz depois do motivo: o caminho
# que já existe, com o nome que ele tem na tela da gestão.
SE_NAO_DER = (' Se não der, peça ao seu supervisor para liberar a sua chegada: ela fica '
              'registrada como "sem localização".')
SEM_LOCALIZACAO = 'sem_localizacao'       # a marca que o aplicativo lê na recusa


def registrar(user, ponto, agora_utc=None, com_camera=True, gps_bruto=None,
              assumido=None):
    """A pessoa confirmou a chegada pelo QR da entrada. → (chegada, nova)

    ``agora_utc`` é a hora da leitura (o selo do servidor, quando houver);
    ``gps_bruto``, a posição do celular naquele instante (``rotas.gps``).

    Só registra com a posição válida (``gps.para_confirmar``). Sem ela, a
    recusa (409, ``motivo='sem_localizacao'``) leva o motivo, o que fazer e,
    em ``extra['gps']``, qual foi o caso: 'sem_gps', 'impreciso' ou 'fora'.
    Quem já chegou hoje e lê de novo recebe a mesma chegada: nada novo é
    registrado, então nada é conferido de novo.
    """
    from facilities.rotas.servico import PERFIS_QUE_EXECUTAM
    agora_utc = agora_utc or datetime.utcnow()
    if ponto is None or not ponto.is_active:
        raise _regra('QR não reconhecido. Leia a etiqueta da entrada de novo.', 404)
    if not ponto.entrada_do_local:
        raise _regra('Este QR não é o da entrada. Leia a etiqueta da entrada para '
                     'confirmar a chegada.', 409, codigo_app='nao_e_entrada')
    _carteira(user, ponto.client_id)
    if user._effective_role() not in PERFIS_QUE_EXECUTAM:
        raise _regra('Seu perfil não registra chegada.', 403)
    dia = tempo.local(agora_utc).date()
    ja = (_do_operador(assumido, ponto.client_id, dia) if assumido is not None
          else no_dia(user.id, ponto.client_id, dia))
    if ja is not None:
        return ja, False
    from facilities.core.models import Client
    from facilities.rotas import gps
    local = db.session.get(Client, ponto.client_id)
    situacao, dist, prec, recusa = gps.para_confirmar(local, gps_bruto, 'A chegada')
    if recusa:
        raise _regra(recusa['texto'] + SE_NAO_DER, 409, codigo_app=SEM_LOCALIZACAO,
                     extra={'gps': recusa['gps']})
    c, nova = _gravar(user.id, ponto, dia, agora_utc, bool(com_camera), assumido=assumido)
    if nova:
        c.gps_situacao, c.gps_distancia_m, c.gps_precisao_m = situacao, dist, prec
    return c, nova


def avisar_tentativa_de_fora(user, ponto, agora_utc=None):
    """A chegada recusada porque o celular estava FORA do raio: quem
    supervisiona a operação fica sabendo (um aviso por pessoa e dia, a mesma
    regra de ``gps.avisar_fora``). É chamada por quem recebeu a recusa, depois
    de desfazer a transação — o aviso não pode sumir junto com ela."""
    from facilities import nomes
    from facilities.core.models import Client
    from facilities.rotas import gps
    local = db.session.get(Client, ponto.client_id)
    return gps.avisar_fora(user, local, f'chegada não confirmada ({nomes.onde(ponto)})',
                           agora_utc)


def liberar(gestor, user, local, dia=None, agora_utc=None):
    """A gestão libera a chegada de ``user`` em ``local`` no ``dia`` (padrão
    hoje) sem a leitura do QR. → (chegada, nova)"""
    from facilities.core.models import User
    agora_utc = agora_utc or datetime.utcnow()
    if not gestor.e_gestao():
        raise _regra('Só a gestão libera a chegada.', 403)
    _carteira(gestor, local.id)
    if isinstance(user, int):
        user = db.session.get(User, user)
    if user is None or not user.is_active or user.is_deleted:
        raise _regra('Escolha uma pessoa ativa.')
    try:
        _carteira(user, local.id)
    except Exception:
        raise _regra('Esta pessoa não trabalha nesta operação.')
    ponto = ponto_de_entrada(local.id)
    if ponto is None:
        raise _regra('Esta operação não tem ponto de entrada: a chegada não é exigida aqui.', 409)
    dia = dia or tempo.local(agora_utc).date()
    return _gravar(user.id, ponto, dia, agora_utc, False, liberada_por=gestor.id)


def do_dia(client_id, dia):
    """As chegadas do local no dia (para a tela da gestão)."""
    return (Chegada.query.filter_by(client_id=client_id, data=dia)
            .order_by(Chegada.chegou_em).all())
