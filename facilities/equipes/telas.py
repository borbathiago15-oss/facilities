"""Telas da equipe: a gestão cadastra funcionários, postos e escala no site;
o supervisor lança a presença e a cobertura no aplicativo (``/app/equipe``)."""
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, url_for
from flask_login import current_user
from werkzeug.exceptions import Forbidden

from facilities import tempo, textos
from facilities.extensions import db
from facilities.core.acesso import clientes_visiveis, require_client
from facilities.core.models import Client
from facilities.equipes import servico
from facilities.equipes.models import (SITUACOES_PRESENCA, EscalaTrabalho, Funcionario, Posto,
                                       Presenca)
from facilities.equipes.servico import RegraDaEquipe

bp = Blueprint('equipes', __name__)

DIAS = (('1', 'Seg'), ('2', 'Ter'), ('3', 'Qua'), ('4', 'Qui'), ('5', 'Sex'), ('6', 'Sáb'),
        ('7', 'Dom'))


def _quem_ve():
    return current_user.e_gestao() or current_user._effective_role() in ('supervisor',
                                                                          'visualizador')


def _local(cid, montar=False):
    if not (current_user.e_gestao() if montar else _quem_ve()):
        raise Forbidden('Funcionários, postos e escala são cadastrados pela gestão.')
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _gravar(funcao, *args, destino, sucesso):
    try:
        funcao(*args)
        db.session.commit()
    except RegraDaEquipe as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    flash(sucesso, 'success')
    return destino


# As telas (React, Fase 4b: ``/novo/equipes/locais/<id>`` e
# ``/api/v1/equipes/...``) saem destas funções: ``contexto_*`` monta os
# dados da página; ``acao_*`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta. As checagens de acesso moram nelas.

# ── Site: cadastro ────────────────────────────────────────────────────────


def contexto_local(cid):
    from facilities.rotas.models import Rota
    loc = _local(cid)
    escalas = (EscalaTrabalho.query.filter_by(client_id=loc.id, is_active=True)
               .order_by(EscalaTrabalho.data_inicio).all())
    hoje = tempo.hoje()
    return dict(
        local=loc, hoje=hoje.isoformat(), dias=DIAS,
        funcionarios=Funcionario.query.filter_by(client_id=loc.id)
        .order_by(Funcionario.is_active.desc(), Funcionario.nome).all(),
        # Teste de estresse 4: a equipe é o cadastro MAIS quem está nas rotas
        # do local, uma pessoa por registro e um login por registro.
        equipe=(equipe := servico.equipe_do_local(loc, hoje)),
        # A contagem de pessoas, pela fonte única (``servico.contar_pessoas``
        # usa a mesma conta): o número desta tela é o de Cadastros.
        total_de_pessoas=servico.pessoas_na_equipe(equipe),
        postos=Posto.query.filter_by(client_id=loc.id)
        .order_by(Posto.is_active.desc(), Posto.hora_inicio, Posto.nome).all(),
        escalas=[e for e in escalas if e.data_fim is None or e.data_fim >= hoje],
        hoje_dia=hoje,
        rotas=Rota.query.filter_by(client_id=loc.id, is_active=True).order_by(Rota.nome).all(),
        logins=servico.logins_possiveis(loc.id), pode_montar=current_user.e_gestao())


def acao_criar_funcionario(cid, dados):
    loc = _local(cid, montar=True)
    return _gravar(servico.salvar_funcionario, loc, None, dados, current_user,
                   destino=url_for('equipes.local', cid=loc.id),
                   sucesso='Funcionário cadastrado.')


def acao_editar_funcionario(fid, dados):
    func = db.get_or_404(Funcionario, fid)
    loc = _local(func.client_id, montar=True)
    destino = url_for('equipes.local', cid=loc.id)
    if dados.get('ativo') in ('0', '1'):
        func.is_active = dados.get('ativo') == '1'
        db.session.commit()
        flash('Funcionário reativado.' if func.is_active else
              'Funcionário desligado: sai da escala (o histórico fica).', 'success')
        return destino
    return _gravar(servico.salvar_funcionario, loc, func, dados, current_user,
                   destino=destino, sucesso='Funcionário atualizado.')


def acao_criar_posto(cid, dados):
    loc = _local(cid, montar=True)
    return _gravar(servico.salvar_posto, loc, None, dados,
                   destino=url_for('equipes.local', cid=loc.id), sucesso='Posto cadastrado.')


def acao_editar_posto(pid, dados):
    posto = db.get_or_404(Posto, pid)
    loc = _local(posto.client_id, montar=True)
    destino = url_for('equipes.local', cid=loc.id)
    if dados.get('ativo') in ('0', '1'):
        posto.is_active = dados.get('ativo') == '1'
        db.session.commit()
        flash('Posto reativado.' if posto.is_active else 'Posto desativado.', 'success')
        return destino
    return _gravar(servico.salvar_posto, loc, posto, dados, destino=destino,
                   sucesso='Posto atualizado.')


def acao_criar_escala(cid, dados):
    loc = _local(cid, montar=True)
    return _gravar(servico.salvar_escala, loc, dados, current_user,
                   destino=url_for('equipes.local', cid=loc.id),
                   sucesso='Escala lançada.')


def acao_encerrar_escala(eid, dados):
    e = db.get_or_404(EscalaTrabalho, eid)
    loc = _local(e.client_id, montar=True)
    try:
        fim = servico._data(dados.get('data_fim'), 'o último dia da escala')
    except RegraDaEquipe as erro:
        flash(erro.mensagem, 'danger')
        return url_for('equipes.local', cid=loc.id)
    servico.encerrar_escala(e, fim)
    db.session.commit()
    flash(f'Escala de {e.funcionario.nome} encerrada em {fim.strftime("%d/%m/%Y")}.', 'success')
    return url_for('equipes.local', cid=loc.id)


def contexto_mes(cid, args):
    loc = _local(cid)
    hoje = tempo.hoje()
    # Mês inválido no endereço é recusado com o motivo (``tempo.DataInvalida``
    # → 400): não vira o mês de hoje em silêncio.
    primeiro = tempo.ler_mes(args.get('m'), 'O mês da conferência', vazio=hoje.replace(day=1))
    anterior = (primeiro - timedelta(days=1)).replace(day=1)
    seguinte = (primeiro + timedelta(days=32)).replace(day=1)
    return dict(local=loc, primeiro=primeiro, hoje=hoje, anterior=anterior.strftime('%Y-%m'),
                seguinte=seguinte.strftime('%Y-%m'),
                grade=servico.mes(loc.id, primeiro.year, primeiro.month))


# ── Aplicativo: presença e cobertura ──────────────────────────────────────
# As telas (React, Fase 1d: ``/novo/app/equipe`` e
# ``/api/v1/campo/equipe...``) saem destas funções: ``contexto_app_equipe``
# monta a página; ``acao_app_*`` faz o envio e devolve o endereço de volta.

def _pode_lancar():
    if current_user._effective_role() not in servico.PERFIS_QUE_LANCAM:
        raise Forbidden('A presença é lançada pelo supervisor ou pela gestão.')


def _pode_ver_a_equipe():
    """A porta da "Equipe de hoje": quem lança a presença e o encarregado,
    que só vê (teste de estresse 2)."""
    if current_user._effective_role() not in servico.PERFIS_QUE_VEEM_A_EQUIPE:
        raise Forbidden('A equipe do dia é vista pelo encarregado, pelo supervisor ou pela '
                        'gestão.')


def _dia_pedido(bruto):
    """O dia pedido na "Equipe do dia" (``?data=AAAA-MM-DD``). Sem data, hoje.
    Data que não é data, ou fora do que a tela mostra (de 7 dias atrás até
    hoje), é RECUSADA com o motivo e o que fazer (``tempo.DataInvalida`` →
    400): antes virava "hoje" em silêncio, e quem pedia o dia 20 lançava a
    presença no dia de hoje sem saber."""
    hoje = tempo.hoje()
    dia = tempo.ler_dia(bruto, 'O dia da equipe', vazio=hoje)
    primeiro = hoje - timedelta(days=servico.DIAS_PARA_TRAS)
    if not primeiro <= dia <= hoje:
        raise tempo.DataInvalida(
            f'O dia {dia.strftime("%d/%m/%Y")} está fora do que esta tela mostra: de '
            f'{primeiro.strftime("%d/%m/%Y")} até hoje ({hoje.strftime("%d/%m/%Y")}). '
            'Escolha um dia dentro desse intervalo e tente de novo.')
    return dia


def _clientes_dos_locais(locais):
    """Os locais agrupados pelo CLIENTE (a contratante), em ordem de nome:
    ``[(id do cliente ou 0, nome, [locais])]``; os locais sem cliente ligado
    ficam juntos, por último."""
    grupos = {}
    for c in locais:
        ct = c.contratante
        chave = (ct.id, ct.nome) if ct is not None else (0, 'Sem cliente ligado')
        grupos.setdefault(chave, []).append(c)
    return [(cid, nome, grupos[(cid, nome)])
            for cid, nome in sorted(grupos, key=lambda k: (k[0] == 0, k[1].lower()))]


def _rotas_do_dia_por_local(client_ids, dia, agora=None):
    """O andamento das rotas do dia, por local e por rota: quantas paradas,
    quantas feitas, quantas atrasadas (venceram sem execução) — o resumo da
    tela do supervisor.

    Teste de estresse 3: HOJE é o dia operacional de agora
    (``rotas.dia_operacional``) — entra o turno que começou ontem e
    atravessou a meia-noite (o noturno), que a tela não via. A situação de
    cada parada é a de ``dia_operacional.estado``: o mesmo número de
    atrasadas do Rotas ao vivo e do Painel."""
    from facilities.rotas import dia_operacional
    from facilities.rotas import servico as rotas
    agora = agora or datetime.utcnow()
    hoje = tempo.local(agora).date()
    tarefas = (rotas.tarefas_do_dia_operacional(client_ids, agora) if dia == hoje
               else rotas.tarefas_do_dia(client_ids, dia))
    por_local = {}
    for t in tarefas:
        r = por_local.setdefault(t.client_id, {}).setdefault((t.rota_id, t.data), dict(
            dia_operacional.conta_vazia(), rota=t.rota, pessoas=[],
            # O turno que começou na véspera do dia olhado (o noturno).
            de_ontem=t.data < dia))
        dia_operacional.somar(r, t, agora)
        if t.escalado_nome and t.escalado_nome not in r['pessoas']:
            r['pessoas'].append(t.escalado_nome)
    return {cid: sorted(rs.values(), key=lambda x: (not x['de_ontem'], x['rota'].hora_inicio,
                                                    x['rota'].nome))
            for cid, rs in por_local.items()}


def contexto_app_equipe(data, cliente=None):
    """A tela única do supervisor (teste de estresse, 27/12/2026): por
    CLIENTE, cada local com a equipe do dia (a escala de posto e quem está
    escalado nas rotas), o andamento das rotas e os avisos do público em
    aberto. ``cliente`` (id da contratante; 0 = sem cliente) mostra um só."""
    from facilities.rotas import ocorrencias
    from facilities.rotas import servico as rotas
    # O encarregado abre a mesma tela, só para ver, nos locais da carteira
    # dele — os dele e os de quem responde a ele (teste de estresse 2).
    _pode_ver_a_equipe()
    dia = _dia_pedido(data)
    todos = clientes_visiveis()
    if dia == tempo.hoje():
        # A rede de segurança das telas do dia: se o agendador ainda não
        # rodou, as tarefas de hoje nascem aqui (o resumo das rotas não fica
        # vazio por falta de rodada).
        rotas.garantir_hoje_e_gravar(todos)
    grupos = _clientes_dos_locais(todos)
    try:
        escolhido = int(cliente) if cliente not in (None, '') else None
    except (TypeError, ValueError):
        escolhido = None
    if escolhido is not None and escolhido not in {cid for cid, _, _ in grupos}:
        escolhido = None
    locais = [c for cid, _, ls in grupos for c in ls if escolhido in (None, cid)]
    ids = [c.id for c in locais]
    linhas = servico.escalados_do_dia(ids, dia)
    por_local = {}
    for linha in linhas:
        por_local.setdefault(linha['client_id'], []).append(linha)
    agora = datetime.utcnow()
    rotas_por_local = _rotas_do_dia_por_local(ids, dia, agora)
    avisos, atraso = {}, {}
    hoje = tempo.hoje()
    if dia == hoje:
        for o in ocorrencias.abertas(ids):
            a = avisos.setdefault(o.client_id, {'abertos': 0, 'atrasados': 0})
            a['abertos'] += 1
            if ocorrencias.atrasada(o, agora):
                a['atrasados'] += 1
        # Teste de estresse 3: o que está atrasado agora no local, pela conta
        # única (``facilities.atrasos``) — a do Painel e do Rotas ao vivo.
        from facilities import atrasos
        atraso = atrasos.para(current_user, ids, agora)
    cobridores = {c.id: servico.cobridores(c.id) for c in locais if c.id in por_local}
    # N9: a falta sem ninguém disponível para cobrir (``quem_pode_cobrir``) —
    # {id da presença: True}; a tela bloqueia a cobertura com o motivo.
    sem_quem_cubra = {linha['presenca'].id: True for linha in linhas
                      if linha['presenca'] is not None and linha['presenca'].situacao == 'faltou'
                      and linha['presenca'].cobertura is None
                      and not servico.quem_pode_cobrir(linha['presenca'])}
    # Quem é do local e não está na escala do dia: o encarregado sem rota e
    # o contato do cliente (teste de estresse 2).
    tambem = servico.tambem_do_local(locais, linhas)
    com_algo = set(por_local) | set(rotas_por_local) | set(avisos) | set(tambem) | set(atraso)
    return dict(dia=dia, hoje=hoje,
                ontem=(dia - timedelta(days=1)).isoformat(),
                amanha=(dia + timedelta(days=1)).isoformat() if dia < hoje else None,
                clientes=[(cid, nome, [c for c in ls if c.id in com_algo],
                           [c for c in ls if c.id not in com_algo])
                          for cid, nome, ls in grupos if escolhido in (None, cid)],
                todos_os_clientes=[(cid, nome) for cid, nome, _ in grupos],
                cliente=escolhido,
                locais=[c for c in locais if c.id in por_local],
                por_local=por_local, rotas=rotas_por_local, avisos=avisos, atraso=atraso,
                tambem=tambem,
                pode_lancar=current_user._effective_role() in servico.PERFIS_QUE_LANCAM,
                acompanha_rotas=_acompanha_rotas(),
                cobridores=cobridores, sem_quem_cubra=sem_quem_cubra,
                aviso_sem_quem_cubra=servico.MSG_SEM_QUEM_CUBRA,
                situacoes=SITUACOES_PRESENCA)


def _acompanha_rotas():
    """Quem lança a presença também abre o dia das rotas no site? (O link
    só aparece para quem a tela de lá atende.)"""
    from facilities.rotas.telas import _pode_acompanhar
    return _pode_acompanhar()


def _volta_da_equipe(dia, dados, ancora=''):
    """O endereço de volta da tela do supervisor, no mesmo cliente escolhido."""
    cliente = str(dados.get('cliente') or '').strip()
    return url_for('equipes.app_equipe', data=dia.isoformat(),
                   cliente=cliente if cliente.isdigit() else None) + ancora


def acao_app_presenca(dados, data):
    _pode_lancar()
    dia = _dia_pedido(data)
    if servico._id(dados, 'rota_id') and not servico._id(dados, 'escala_id'):
        return _presenca_da_rota(dados, dia)
    e = db.session.get(EscalaTrabalho, servico._id(dados, 'escala_id'))
    if e is None:
        abort(404)
    require_client(e.client_id)
    try:
        p = servico.registrar_presenca(current_user, e, dia, dados.get('situacao'),
                                       dados.get('observacao'))
        db.session.commit()
    except RegraDaEquipe as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    else:
        flash(*_recado_da_presenca(e.funcionario.nome, p))
    return _volta_da_equipe(dia, dados, f'#escala-{e.id}')


def _recado_da_presenca(nome, presenca):
    """O recado do lançamento → ``(texto, categoria)``. A falta SEM cobertura
    não sai como sucesso mudo (teste 360): as tarefas da rota do posto
    continuam no nome de quem faltou até alguém registrar a cobertura, e o
    recado diz isso, em tom de aviso."""
    texto = f'{nome}: {presenca.situacao_rotulo.lower()}.'
    if presenca.situacao != 'faltou' or presenca.cobertura is not None:
        return texto, 'success'
    if not servico.quem_pode_cobrir(presenca):
        return f'{texto} {servico.MSG_SEM_QUEM_CUBRA}', 'warning'
    if presenca.posto is not None and presenca.posto.rota_id:
        return (f'{texto} Falta sem cobertura: as tarefas da rota de '
                f'{tempo.dia_relativo(presenca.data)} continuam no nome de {nome} até alguém '
                'cobrir. Registre quem cobriu.', 'warning')
    return f'{texto} Falta sem cobertura: registre quem cobriu, se alguém cobriu.', 'warning'


def _presenca_da_rota(dados, dia):
    """A presença de quem está escalado na rota, sem escala de posto (teste
    de estresse): a linha da equipe do dia que saiu da rota."""
    from facilities.core.models import User
    from facilities.rotas.models import Rota
    rota = db.session.get(Rota, servico._id(dados, 'rota_id'))
    uid = servico._id(dados, 'user_id')
    # O ASG sem acesso próprio vai pelo cadastro da equipe.
    fid = servico._id(dados, 'funcionario_id')
    pessoa = (db.session.get(User, uid) if uid
              else db.session.get(Funcionario, fid) if 0 < fid < 2 ** 31 else None)
    if rota is None or pessoa is None:
        abort(404)
    require_client(rota.client_id)
    try:
        p = servico.registrar_presenca_da_rota(current_user, rota, pessoa, dia,
                                               dados.get('situacao'), dados.get('observacao'))
        db.session.commit()
    except RegraDaEquipe as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    else:
        flash(*_recado_da_presenca(pessoa.name if uid else pessoa.nome, p))
    return _volta_da_equipe(dia, dados, f'#rota-{rota.id}-{uid or f"f{pessoa.id}"}')


def acao_app_cobertura(prid, dados):
    _pode_lancar()
    p = db.get_or_404(Presenca, prid)
    require_client(p.client_id)
    try:
        # Quem cobre pode ser alguém do campo ainda sem cadastro de
        # funcionário (a equipe que saiu das rotas): o cadastro nasce aqui.
        dados = {**dados, 'funcionario_id': servico.funcionario_que_cobre(
            dados, p.client_id, current_user)}
        c, passadas = servico.registrar_cobertura(current_user, p, dados)
        db.session.commit()
    except RegraDaEquipe as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    else:
        extra, tom = '', 'success'
        if passadas:
            tarefas = textos.plural(passadas, 'tarefa da rota', 'tarefas da rota')
            if c.funcionario.user_id:
                extra = (f' {tarefas} {textos.palavra(passadas, "passou", "passaram")} para '
                         f'{c.funcionario.nome}.')
            else:
                # Sem acesso próprio, não há aviso no celular: é aviso, não
                # sucesso mudo.
                extra, tom = (f' {tarefas} {textos.palavra(passadas, "passou", "passaram")} '
                              f'para {c.funcionario.nome}, que não usa o aplicativo: não recebe '
                              'aviso no celular. Avise a equipe.'), 'warning'
        flash(f'Cobertura registrada: {c.funcionario.nome}.{extra}', tom)
    return _volta_da_equipe(p.data, dados)
