"""O aplicativo de campo (Fase 3): o celular de quem está no posto.

Duas portas, um sistema: o aplicativo em ``/app/`` (instalado no celular,
abre direto na tela do posto) e o site de gestão em ``/``. Mesmo login,
mesmo banco, mesma carteira de operações. Encarregado, ASG, técnico e supervisor caem
aqui depois do login; a gestão cai no site — e cada um pode abrir o outro
lado (o site tem o link "Aplicativo de campo"; o aplicativo, o "Site").

O aplicativo LANÇA; consultar, cadastrar e tirar relatório é no site.
"""
from datetime import timedelta

from flask import Blueprint, render_template, send_from_directory, current_app
from flask_login import current_user
from sqlalchemy import or_

from facilities import tempo
from facilities.core.acesso import clientes_visiveis

bp = Blueprint('campo', __name__, url_prefix='/app')

# Quem cai no aplicativo depois do login.
PERFIS_DO_CAMPO = ('encarregado', 'asg', 'tecnico', 'supervisor')


def destino_depois_do_login(user):
    # Cada porta é a tela nova (``/novo/cliente/``, ``/novo/app``, ``/novo/``).
    from facilities.telas.estreia import url_nova
    if user._effective_role() == 'cliente':
        return url_nova('portal.inicio')
    if user._effective_role() in PERFIS_DO_CAMPO:
        return url_nova('campo.inicio')
    return url_nova('core.inicio')


def _hoje_do_posto(locais):
    """O que há para fazer hoje e o que ficou pendente, nas operações da pessoa.

    As tarefas da gestão são as de hoje e as de ontem que ficaram pendentes —
    cada uma leva o dia dela para a tela (que só escreve "hoje" no que é de
    hoje). Os chamados já vêm com o responsável carregado: a tela mostra quem
    resolve, a previsão e o próximo passo de cada um."""
    from sqlalchemy.orm import selectinload
    from facilities.passagem.models import (TAREFA_TURNO_PENDENTE, DiarioPendencia,
                                            DiarioTarefaTurno)
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    ids = [c.id for c in locais] or [-1]
    hoje = tempo.hoje()
    tarefas = (DiarioTarefaTurno.query
               .filter(DiarioTarefaTurno.client_id.in_(ids),
                       DiarioTarefaTurno.status == TAREFA_TURNO_PENDENTE,
                       DiarioTarefaTurno.data_turno >= hoje - timedelta(days=1),
                       DiarioTarefaTurno.data_turno <= hoje)
               .order_by(DiarioTarefaTurno.data_turno, DiarioTarefaTurno.turno).limit(50).all())
    pendencias = (DiarioPendencia.query
                  .filter(DiarioPendencia.client_id.in_(ids), DiarioPendencia.status == 'aberta')
                  .order_by(DiarioPendencia.created_at).limit(50).all())
    chamados_q = Chamado.query.filter(Chamado.client_id.in_(ids),
                                      Chamado.status.in_(STATUS_EM_ABERTO))
    if current_user.e_tecnico():
        chamados_q = chamados_q.filter(or_(Chamado.responsavel_id == current_user.id,
                                           Chamado.responsavel_id.is_(None)))
    chamados = (chamados_q.options(selectinload(Chamado.responsavel))
                .order_by(Chamado.prazo.is_(None), Chamado.prazo).limit(50).all())
    return {'tarefas': tarefas, 'pendencias': pendencias, 'chamados': chamados}


def tarefas_do_turno_de_agora(ids, user, agora_utc=None):
    """As tarefas da rota que a pessoa tem AGORA nas operações ``ids``: as
    dos turnos de hoje (o dia de Brasília) e as do turno de ontem que ainda
    não acabou — o noturno, na madrugada. É o MESMO recorte da tela "Meu
    turno" (``rotas.telas._dados_do_turno``): o cartão do início e a lista
    que abre dele contam as mesmas tarefas (teste 360, 27/12/2026: à 0h30 o
    cartão dizia "Nenhuma tarefa" com o turno da noite em curso)."""
    from datetime import datetime
    from facilities.rotas import servico
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    return [t for t in servico.tarefas_do_dia_operacional(ids, agora_utc, user=user)
            if t.data == hoje or t.fim_do_turno >= agora_utc]


def _turno_por_local(locais):
    """Um cartão por operação (etapa 2 do bloco do técnico): ela tem QR de
    entrada? A pessoa já chegou hoje (hora)? Quantas tarefas da rota ela tem
    lá agora (``tarefas_do_turno_de_agora``)? A lista do turno só abre depois
    de escolher a operação. → ``(cartões, tarefas)``."""
    from facilities.rotas import chegadas, servico
    ids = [c.id for c in locais]
    servico.garantir_hoje_e_gravar(locais)
    hoje = tempo.hoje()
    tarefas = tarefas_do_turno_de_agora(ids, current_user)
    por_local = {}
    for t in tarefas:
        n = por_local.setdefault(t.client_id, {'total': 0, 'abertas': 0, 'de_ontem': 0})
        n['total'] += 1
        n['abertas'] += t.status == 'prevista'
        n['de_ontem'] += t.data < hoje
    entradas, de_hoje = chegadas.dos_locais(current_user, ids)
    saida = []
    for c in locais:
        entrada = entradas.get(c.id)
        chegada = de_hoje.get(c.id)
        saida.append({'local': c, 'entrada': entrada, 'chegada': chegada,
                      'tarefas': por_local.get(c.id, {'total': 0, 'abertas': 0, 'de_ontem': 0})})
    if current_user._effective_role() in servico.PERFIS_QUE_EXECUTAM:
        _do_celular_compartilhado(saida, ids, hoje)
    return saida, tarefas


def _do_celular_compartilhado(cartoes, ids, hoje):
    """O que cada cartão precisa para mostrar o turno de QUEM assumiu o
    aparelho, também sem sinal: as contagens de cada rota/turno (todas as
    tarefas, não as da conta), a chegada de cada operador e, para as contas do
    aplicativo, o endereço e o supervisor da operação."""
    from facilities import nomes
    from facilities.campo import meu_dia
    from facilities.rotas import chegadas
    por_rota = {}
    for t in tarefas_do_turno_de_agora(ids, None):
        n = por_rota.setdefault(t.client_id, {}).setdefault(
            t.rota_id, {'total': 0, 'abertas': 0, 'de_ontem': 0})
        n['total'] += 1
        n['abertas'] += t.status == 'prevista'
        n['de_ontem'] += t.data < hoje
    operadores = chegadas.dos_operadores(current_user, ids)
    for item in cartoes:
        local = item['local']
        item['por_rota'] = por_rota.get(local.id, {})
        item['chegadas_operadores'] = operadores.get(local.id, {})
        if current_user._effective_role() in PERFIS_DO_CAMPO:
            supervisor = meu_dia._supervisor(local, current_user)
            item['posto'] = {'onde': nomes.hierarquia(local), 'supervisor': supervisor,
                             'endereco': meu_dia._endereco(local, supervisor['tem'])}


def contexto_inicio():
    """Tudo o que o início do aplicativo mostra (a tela em React,
    ``/api/v1/campo/inicio``)."""
    from facilities.campo import meu_dia
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import TIPOS_OCORRENCIA_PUBLICA
    from facilities.equipes.servico import PERFIS_QUE_LANCAM, PERFIS_QUE_VEEM_A_EQUIPE
    from facilities.materiais.servico import PERFIS_QUE_CONSOMEM
    from facilities.visitas import servico as visitas
    locais = clientes_visiveis()
    lanca = current_user._effective_role() in PERFIS_QUE_LANCAM
    turno_por_local, tarefas_da_rota = _turno_por_local(locais)
    return dict(locais=locais, **_hoje_do_posto(locais),
                turno_por_local=turno_por_local,
                # O horário de hoje, o endereço e o supervisor de quem está
                # no posto (``campo/meu_dia.py``).
                meu_dia=meu_dia.montar(current_user, locais, tarefas_da_rota),
                lanca_presenca=lanca,
                # O encarregado vê a equipe do dia, sem lançar a presença
                # (teste de estresse 2).
                ve_a_equipe=current_user._effective_role() in PERFIS_QUE_VEEM_A_EQUIPE,
                usa_material=current_user._effective_role() in PERFIS_QUE_CONSOMEM,
                visitas_abertas=len(visitas.abertas([c.id for c in locais],
                                                    current_user)) if lanca else 0,
                ocorrencias=ocorrencias.abertas([c.id for c in locais]),
                tipos_ocorrencia=TIPOS_OCORRENCIA_PUBLICA)


@bp.get('/instalar')
def instalar():
    return render_template('campo/instalar.html')


@bp.get('/manifest.webmanifest')
def manifesto():
    import os
    resp = send_from_directory(os.path.join(current_app.static_folder, 'pwa'),
                               'manifest-campo.webmanifest',
                               mimetype='application/manifest+json', max_age=0)
    resp.headers['Cache-Control'] = 'no-cache'
    return resp
