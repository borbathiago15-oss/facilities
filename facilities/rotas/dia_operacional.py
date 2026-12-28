"""O dia operacional das rotas e a conta das paradas (teste de estresse 3,
27/12/2026).

**Dia operacional** não é o dia do calendário. O turno noturno começa num dia
e a madrugada dele cai no dia seguinte: a tarefa (``TarefaDia``) fica gravada
no dia em que o turno COMEÇA (``data``), e o horário de cada parada
(``previsto_para``) no dia em que ela acontece de verdade.

O defeito era cada tela recortar "hoje" do seu jeito:

* o painel "Rotas ao vivo" tirava o turno de ontem no minuto em que ele
  acabava — as paradas da madrugada (que aconteceram HOJE) sumiam do total,
  das não feitas e do percentual;
* a "Equipe de hoje" e a chegada no local olhavam só o dia do calendário: à
  meia-noite e meia, o noturno em curso não existia para elas.

A régua, uma só, para todas as telas:

* **o dia operacional de agora** são os turnos que começam hoje, mais o turno
  que começou ontem e atravessou a meia-noite — enquanto ele corre e, depois
  que acaba, até o fim do dia (``filtro``);
* **o turno em curso** que começou ontem é o que ainda não acabou
  (``filtro(..., so_em_curso=True)``): é dele a chegada lida antes da
  meia-noite e é ele que a equipe de hoje está fazendo agora;
* **a situação de uma parada** é uma de quatro (``estado``): feita, não
  feita, atrasada (passou do horário mais a tolerância e ninguém fez) ou
  pendente (ainda no horário). "Atrasada" é a de ``servico.situacao`` — a
  mesma do aplicativo e da nota.

Só leitura; nenhuma coluna nova.
"""
from datetime import datetime, time, timedelta

from facilities import tempo
from facilities.extensions import db
from facilities.rotas.models import (CONCLUIDA_COM_ATRASO, CONCLUIDA_NO_PRAZO, ENCERRADAS,
                                     PREVISTA, TarefaDia)

FEITAS = (CONCLUIDA_NO_PRAZO, CONCLUIDA_COM_ATRASO)
FEITA, NAO_FEITA, ATRASADA, PENDENTE = 'feita', 'nao_feita', 'atrasada', 'pendente'


def hoje_e_ontem(agora=None):
    hoje = tempo.local(agora or datetime.utcnow()).date()
    return hoje, hoje - timedelta(days=1)


def filtro(agora=None, so_em_curso=False):
    """A condição (SQLAlchemy) das tarefas do dia operacional de ``agora``:
    as dos turnos que começam hoje e as do turno que começou ontem e
    atravessou a meia-noite. ``so_em_curso``: do turno de ontem, só o que
    ainda não acabou (o que está acontecendo agora)."""
    agora = agora or datetime.utcnow()
    hoje, ontem = hoje_e_ontem(agora)
    corte = agora if so_em_curso else tempo.para_utc(hoje, time(0, 0))
    return db.or_(TarefaDia.data == hoje,
                  db.and_(TarefaDia.data == ontem, TarefaDia.fim_do_turno > corte))


def turno_de_ontem_em_curso(client_ids, agora=None, user_id=None):
    """``{local: quando começou}`` (UTC) para os locais, dentre ``client_ids``,
    com turno que começou ONTEM e ainda não acabou — o noturno na madrugada.
    Com mais de um, o que começou primeiro. ``user_id``: só os turnos em que
    a pessoa está escalada ou que são de todo o pessoal (ninguém escalado)."""
    from facilities.rotas.models import Rota
    agora = agora or datetime.utcnow()
    _hoje, ontem = hoje_e_ontem(agora)
    ids = list(client_ids)
    if not ids:
        return {}
    q = (db.session.query(TarefaDia.client_id, Rota.hora_inicio)
         .join(Rota, Rota.id == TarefaDia.rota_id)
         .filter(TarefaDia.client_id.in_(ids), TarefaDia.data == ontem,
                 TarefaDia.fim_do_turno > agora))
    if user_id is not None:
        q = q.filter(db.or_(TarefaDia.user_id == user_id, TarefaDia.user_id.is_(None)))
    inicios = {}
    for cid, hora in q.distinct():
        inicio = tempo.para_utc(ontem, hora)
        if cid not in inicios or inicio < inicios[cid]:
            inicios[cid] = inicio
    return inicios


def estado(tarefa, agora=None):
    """A situação da parada, a mesma em todas as telas: ``feita`` (no prazo
    ou com atraso), ``nao_feita`` (dada como não realizada, ou o turno acabou
    sem ela), ``atrasada`` (passou do horário mais a tolerância e ninguém
    fez) ou ``pendente`` (ainda no horário)."""
    from facilities.rotas import servico
    if tarefa.status in FEITAS:
        return FEITA
    if tarefa.status in ENCERRADAS:
        return NAO_FEITA
    return ATRASADA if servico.situacao(tarefa, agora) == 'atrasada' else PENDENTE


def conta_vazia():
    return {'total': 0, 'feitas': 0, 'pendentes': 0, 'atrasadas': 0, 'nao_feitas': 0}


CHAVE = {FEITA: 'feitas', NAO_FEITA: 'nao_feitas', ATRASADA: 'atrasadas', PENDENTE: 'pendentes'}


def somar(conta, tarefa, agora=None):
    """Soma a parada na conta e devolve a situação dela (``estado``)."""
    e = estado(tarefa, agora)
    conta['total'] += 1
    conta[CHAVE[e]] += 1
    return e


def paradas_atrasadas(client_ids, agora=None):
    """``{local: quantas paradas atrasadas agora}`` no dia operacional — a
    parada em aberto que passou do horário mais a tolerância. É o número de
    "atrasadas" do painel Rotas ao vivo, da Equipe de hoje e do Painel.

    A parada de área excluída não conta (N1, ``servico.so_as_que_contam``):
    ninguém está atrasado no que não existe mais."""
    from facilities.rotas import servico
    agora = agora or datetime.utcnow()
    ids = list(client_ids)
    if not ids:
        return {}
    contas = {}
    for cid, previsto, tolerancia in db.session.query(
            TarefaDia.client_id, TarefaDia.previsto_para, TarefaDia.tolerancia_min).filter(
            TarefaDia.client_id.in_(ids), TarefaDia.status == PREVISTA, filtro(agora),
            TarefaDia.previsto_para < agora, servico.so_as_que_contam()):
        if agora > previsto + timedelta(minutes=tolerancia or 0):
            contas[cid] = contas.get(cid, 0) + 1
    return contas
