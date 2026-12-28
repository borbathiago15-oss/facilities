"""Confirmação de presença em horário aleatório (D48, Q4).

* Cada rota diz quantas por turno (padrão 0, desligada; a gestão liga) e o prazo para
  responder (padrão 10 min).
* Os horários são sorteados dentro do turno, longe do começo e do fim
  (30 min de folga), para quem está ESCALADO naquele dia. O sorteio usa uma
  semente fixa (rota, dia, pessoa): rodar o agendador de novo dá os mesmos
  horários — não duplica.
* Chegou a hora: aviso no celular e no sino. Respondeu no prazo: confirmada
  (hora do servidor). Passou do prazo: "sem resposta", e o superior direto da
  pessoa (ou o supervisor do local) recebe o alerta.

ATENÇÃO (risco registrado em DECISOES v8): o registro serve à ROTINA, não
ao ponto eletrônico. Validar com RH e jurídico antes do piloto, e constar
no aviso de privacidade aos colaboradores.
"""
import random
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

from facilities import tempo
from facilities.extensions import db
from facilities.rotas.models import (PRESENCA_CONFIRMADA, PRESENCA_NAO_ENVIADA,
                                     PRESENCA_PENDENTE, PRESENCA_SEM_RESPOSTA,
                                     ConfirmacaoPresenca, Rota)

FOLGA = timedelta(minutes=30)


def horarios_sorteados(rota, dia, user_id):
    """Os instantes (horas locais) dos pedidos do turno de ``dia``."""
    from facilities.rotas.servico import _janela
    n = rota.presencas_por_turno or 0
    if n <= 0:
        return []
    ini, fim = _janela(rota, dia)
    prazo = timedelta(minutes=rota.presenca_prazo_min or 10)
    de, ate = ini + FOLGA, fim - FOLGA - prazo
    if ate <= de:
        return []
    sorteio = random.Random(f'{rota.id}:{dia.isoformat()}:{user_id}')
    minutos = int((ate - de).total_seconds() // 60)
    # Divide o turno em n faixas e sorteia um minuto em cada: os pedidos não
    # caem todos juntos.
    faixa = max(1, minutos // n)
    return [de + timedelta(minutes=i * faixa + sorteio.randrange(faixa)) for i in range(n)]


def pedidos_do_dia(rota_ids, dia):
    """{(rota_id, user_id): {pedido_em, ...}} do dia, numa consulta só (o
    agendador gera muitas rotas de uma vez)."""
    saida = {}
    if not rota_ids:
        return saida
    for rota_id, user_id, pedido in db.session.query(
            ConfirmacaoPresenca.rota_id, ConfirmacaoPresenca.user_id,
            ConfirmacaoPresenca.pedido_em).filter(
            ConfirmacaoPresenca.rota_id.in_(list(rota_ids)), ConfirmacaoPresenca.data == dia):
        saida.setdefault((rota_id, user_id), set()).add(pedido)
    return saida


def gerar(rota, dia, user_id, agora_utc=None, existentes=None):
    """Cria os pedidos do dia. Horário que JÁ PASSOU não vira pedido (rota
    criada ou cobertura lançada no meio do turno): ninguém pode responder a um
    pedido que nunca chegou."""
    if not user_id:
        return 0
    horarios = horarios_sorteados(rota, dia, user_id)
    if not horarios:
        return 0      # rota sem confirmação de presença: nem consulta o banco
    agora_utc = agora_utc or datetime.utcnow()
    criados = 0
    if existentes is None:
        existentes = {c.pedido_em for c in ConfirmacaoPresenca.query.filter_by(
            rota_id=rota.id, user_id=user_id, data=dia)}
    prazo = timedelta(minutes=rota.presenca_prazo_min or 10)
    for m in horarios:
        pedido = tempo.para_utc(m.date(), m.time())
        if pedido in existentes or pedido < agora_utc:
            continue
        # Como nas tarefas: a geração também roda nas telas (GET), e dois
        # acessos na virada do dia disputam o mesmo horário sorteado.
        try:
            with db.session.begin_nested():
                db.session.add(ConfirmacaoPresenca(rota_id=rota.id, client_id=rota.client_id,
                                                   user_id=user_id, data=dia, pedido_em=pedido,
                                                   prazo_ate=pedido + prazo))
            criados += 1
        except IntegrityError:
            pass
    return criados


def _quem_alertar(c):
    """O superior direto; sem ele, os supervisores (e coordenadores) do local."""
    from facilities.core.hierarquia import carteira
    from facilities.core.models import User
    if c.pessoa and c.pessoa.superior_id and c.pessoa.superior.is_active:
        return [c.pessoa.superior_id]
    ids = []
    for u in User.query.filter(User.role.in_(('supervisor', 'pleno')), User.is_active.is_(True),
                               User.is_deleted.is_(False)):
        cart = carteira(u)
        if cart is not None and c.client_id in cart:
            ids.append(u.id)
    return ids


def avisar_e_fechar(agora_utc):
    """A parte do agendador: avisa o que chegou a hora; fecha o que venceu."""
    from facilities.core import push
    from facilities.core.rotas import avisar as avisar_no_sino
    avisados = fechados = 0
    for c in ConfirmacaoPresenca.query.filter(
            ConfirmacaoPresenca.status == PRESENCA_PENDENTE,
            ConfirmacaoPresenca.avisado_em.is_(None),
            ConfirmacaoPresenca.pedido_em <= agora_utc,
            ConfirmacaoPresenca.prazo_ate >= agora_utc).all():
        link = f'/app/?presenca={c.id}'
        quem = avisar_no_sino([c.user_id], 'Confirme que você está no posto',
                              f'Toque para confirmar até {tempo.fmt(c.prazo_ate, "%H:%M")}.',
                              link, tipo='presenca', client_id=c.client_id)
        push.avisar_ao_gravar(quem, 'Confirme que você está no posto',
                              f'Toque para confirmar até {tempo.fmt(c.prazo_ate, "%H:%M")}.', link,
                              marca=f'presenca-{c.id}')
        c.avisado_em = agora_utc
        avisados += 1
    for c in ConfirmacaoPresenca.query.filter(
            ConfirmacaoPresenca.status == PRESENCA_PENDENTE,
            ConfirmacaoPresenca.prazo_ate < agora_utc).all():
        if c.avisado_em is None:
            # O agendador atrasou e o pedido nunca saiu: não há falta de
            # resposta de ninguém (risco trabalhista — análise de 18/10/2026).
            c.status = PRESENCA_NAO_ENVIADA
            fechados += 1
            continue
        c.status = PRESENCA_SEM_RESPOSTA
        if not c.supervisor_avisado:
            quem = _quem_alertar(c)
            texto = (f'{c.pessoa.name} não confirmou a presença das '
                     f'{tempo.fmt(c.pedido_em, "%H:%M")} ({c.rota.nome}).')
            quem = avisar_no_sino(quem, 'Presença sem resposta', texto,
                                  f'/rotas/locais/{c.client_id}/dia', tipo='presenca',
                                  client_id=c.client_id)
            push.avisar_ao_gravar(quem, 'Presença sem resposta', texto,
                                  f'/rotas/locais/{c.client_id}/dia', marca=f'sem-resposta-{c.id}')
            c.supervisor_avisado = True
        fechados += 1
    return avisados, fechados


def pendente_de(user, agora_utc=None):
    """O pedido em aberto da pessoa agora (ou None)."""
    agora_utc = agora_utc or datetime.utcnow()
    return (ConfirmacaoPresenca.query
            .filter(ConfirmacaoPresenca.user_id == user.id,
                    ConfirmacaoPresenca.status == PRESENCA_PENDENTE,
                    ConfirmacaoPresenca.pedido_em <= agora_utc,
                    ConfirmacaoPresenca.prazo_ate >= agora_utc)
            .order_by(ConfirmacaoPresenca.pedido_em).first())


def confirmar(c, user, agora_utc=None, gps_bruto=None, assumido=None):
    """Confirma com a hora do SERVIDOR. Fora do prazo, fica registrado que
    respondeu tarde, mas continua "sem resposta".

    Presença só com localização (decisão do dono, 27/12/2026): a resposta só
    é registrada com a posição válida do celular (``gps.para_confirmar``:
    latitude e longitude reais, dentro do raio da operação). Sem posição,
    imprecisa ou de fora do raio, nada é gravado e a recusa (409,
    ``motivo='sem_localizacao'``) diz o motivo e o que fazer. A situação da
    posição aceita fica em ``c.localizacao`` (só nesta resposta: a tabela
    não tem coluna para ela)."""
    from facilities.core.models import Client
    from facilities.rotas import gps
    from facilities.rotas.servico import RegraDaRota
    agora_utc = agora_utc or datetime.utcnow()
    if c.user_id != user.id:
        raise RegraDaRota('Este pedido é de outra pessoa.', 403)
    if c.status == PRESENCA_CONFIRMADA:
        return c
    if agora_utc < c.pedido_em:
        raise RegraDaRota('Ainda não há pedido de presença agora.', 409)
    situacao, _dist, _prec, recusa = gps.para_confirmar(
        db.session.get(Client, c.client_id), gps_bruto, 'A presença')
    if recusa:
        raise RegraDaRota(recusa['texto'], 409, codigo_app='sem_localizacao',
                          extra={'gps': recusa['gps']})
    c.localizacao = situacao
    c.respondida_em = agora_utc
    c.assumido = assumido          # celular compartilhado: quem estava com ele
    if agora_utc <= c.prazo_ate and c.status == PRESENCA_PENDENTE:
        c.status = PRESENCA_CONFIRMADA
    return c


def da_rota_no_dia(client_id, dia):
    return (ConfirmacaoPresenca.query
            .filter(ConfirmacaoPresenca.client_id == client_id, ConfirmacaoPresenca.data == dia)
            .join(Rota).order_by(ConfirmacaoPresenca.pedido_em).all())
