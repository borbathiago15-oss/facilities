"""Rotas ao vivo: o andamento das rotas de HOJE, agora (pedido do dono do
produto, 27/12/2026).

Uma conta só, para o gestor do contrato: por local e por turno, cada rota com
quem a faz (o auxiliar), as paradas feitas, as pendentes, as atrasadas, as
não feitas, o desvio em aberto, o percentual do turno e o que já terminou.

O que já existia e continua valendo — este módulo só junta:

* a situação de cada parada é a de ``servico.situacao`` (a mesma régua do dia
  do local, do app e da nota): "atrasada" é a parada que passou do horário
  mais a tolerância e ninguém fez;
* a tela do dia do local (``rotas.dia``) segue sendo o detalhe, parada por
  parada; e a "Equipe de hoje" do supervisor, a presença.

**Parada** é a tarefa do dia (um ponto com QR num horário da rota).
**Desvio em aberto** é o que saiu do combinado e ainda pede alguém: a parada
dada como não realizada (com o motivo) e o item do checklist que não ficou
bom — enquanto o chamado que nasceu dele não for resolvido (sem chamado,
segue em aberto).

O painel mostra o DIA OPERACIONAL de agora (``rotas.dia_operacional``, teste
de estresse 3): os turnos que começam hoje e o turno que começou ontem e
atravessou a meia-noite (o noturno) — enquanto ele corre e, depois que acaba,
até o fim do dia, como "Encerrado". As paradas da madrugada aconteceram hoje:
antes, o turno saía do painel no minuto em que acabava, e as paradas dele
sumiam do total, das não feitas e do percentual.
"""
from datetime import datetime

from sqlalchemy.orm import selectinload

from facilities import nomes, tempo
from facilities.cadastros.models import PontoInspecao
from facilities.rotas import dia_operacional, servico
from facilities.rotas.models import (
    ENCERRADAS, MOTIVOS_NAO_REALIZADA, NAO_REALIZADA, Execucao, NaoConformidade, TarefaDia,
)
from facilities.textos import plural

FEITAS = dia_operacional.FEITAS
ATRASADAS_NA_LISTA = 5      # as paradas atrasadas que a rota mostra pelo nome
ITENS_DO_DESVIO = 3         # os itens não conformes que o desvio cita

ESTADOS_DA_ROTA = {
    'em_rota': 'Em rota',
    'nao_comecou': 'Não começou',
    'aguardando': 'Ainda não é hora',
    'concluida': 'Terminou',
    'encerrada': 'Encerrada com parada não feita',
}
ESTADOS_DO_TURNO = {
    'em_andamento': 'Em andamento',
    'nao_comecou': 'Ainda não começou',
    'encerrado': 'Encerrado',
}
# Na tela, primeiro quem pede atenção.
_ORDEM_DOS_TURNOS = {'em_andamento': 0, 'nao_comecou': 1, 'encerrado': 2}


def _em_lotes(ids, tamanho=500):
    ids = list(ids)
    for i in range(0, len(ids), tamanho):
        yield ids[i:i + tamanho]


def _hm(instante):
    return tempo.fmt(instante, '%H:%M')


def _quando(instante, agora, vira=False):
    """A hora de uma parada como o painel a entrega: ``{'hora': 'HH:MM'}`` e,
    na madrugada, na virada do dia ou no turno que atravessa a meia-noite,
    também ``'data': 'dd/mm/aaaa'`` (teste de estresse 4: "00:30" sozinho não
    dizia de que dia era). A parada do dia não ganha a chave ``data``."""
    saida = {'hora': _hm(instante)}
    data = tempo.data_se_ambigua(instante, agora, vira)
    if data:
        saida['data'] = data
    return saida


def _periodo(inicio, fim):
    """``"das 22:00 de 27/12/2026 às 06:00 de 28/12/2026"`` para o horário que
    atravessa a meia-noite; ``None`` quando começa e acaba no mesmo dia."""
    if tempo.local(inicio).date() == tempo.local(fim).date():
        return None
    return (f'das {_hm(inicio)} de {tempo.fmt(inicio, "%d/%m/%Y")} '
            f'às {_hm(fim)} de {tempo.fmt(fim, "%d/%m/%Y")}')


def _pct(parte, todo):
    return round(100 * parte / todo) if todo else None


def _tarefas(client_ids, agora):
    """As paradas do dia operacional de agora: as dos turnos de hoje e as do
    turno de ontem que atravessou a meia-noite (``dia_operacional.filtro``).

    Só as que contam (N1, ``servico.so_as_que_contam``): a parada de área
    excluída que ainda estava só na agenda não entra no total, nas pendentes,
    nas atrasadas nem no percentual — a mesma régua do dia da operação."""
    return (TarefaDia.query
            .filter(TarefaDia.client_id.in_(list(client_ids) or [-1]))
            .filter(dia_operacional.filtro(agora), servico.so_as_que_contam())
            .options(selectinload(TarefaDia.ponto).selectinload(PontoInspecao.ambiente),
                     selectinload(TarefaDia.rota), selectinload(TarefaDia.pessoa))
            .order_by(TarefaDia.previsto_para, TarefaDia.id).all())


def _execucoes(tarefa_ids):
    """{tarefa: [execuções, da primeira à última]} — em lote, não uma a uma."""
    por_tarefa = {}
    for lote in _em_lotes(tarefa_ids):
        for ex in (Execucao.query.filter(Execucao.tarefa_id.in_(lote))
                   .options(selectinload(Execucao.pessoa))
                   .order_by(Execucao.concluida_em, Execucao.id)):
            por_tarefa.setdefault(ex.tarefa_id, []).append(ex)
    return por_tarefa


def _nao_conformidades(execucao_ids):
    por_execucao = {}
    for lote in _em_lotes(execucao_ids):
        for nc in (NaoConformidade.query.filter(NaoConformidade.execucao_id.in_(lote))
                   .order_by(NaoConformidade.id)):
            por_execucao.setdefault(nc.execucao_id, []).append(nc)
    return por_execucao


def _chamados(ids):
    from facilities.chamados.models import Chamado
    achados = {}
    for lote in _em_lotes({i for i in ids if i}):
        for ch in Chamado.query.filter(Chamado.id.in_(lote)):
            achados[ch.id] = ch
    return achados


def _chamado_do_desvio(chamado):
    """``(o desvio segue em aberto?, os dados do chamado ou None)``. Sem
    chamado, o desvio segue em aberto; com chamado, enquanto ele estiver nas
    mãos da operação (aberto, em atendimento ou aguardando) — resolvido,
    fechado ou cancelado, o desvio sai da conta."""
    from facilities.chamados.models import STATUS, STATUS_EM_ABERTO
    if chamado is None:
        return True, None
    if chamado.status not in STATUS_EM_ABERTO:
        return False, None
    return True, {'id': chamado.id, 'numero': chamado.numero,
                  'situacao': STATUS.get(chamado.status, chamado.status)}


def _desvios_da_parada(t, execucoes, ncs, chamados, agora=None, vira=False):
    """Os desvios em aberto de uma parada (ver o cabeçalho do módulo)."""
    achados = []
    if t.status == NAO_REALIZADA:
        aberto, ch = _chamado_do_desvio(chamados.get(t.chamado_id) if t.chamado_id else None)
        if aberto:
            motivo = MOTIVOS_NAO_REALIZADA.get(t.motivo, t.motivo or 'sem motivo informado')
            achados.append({
                'tipo': 'nao_realizada', 'onde': nomes.onde(t.ponto),
                **_quando(t.encerrada_em or t.previsto_para, agora, vira),
                'texto': 'Parada não realizada: ' + motivo
                         + (f' — {t.motivo_texto}' if t.motivo_texto else ''),
                'chamado': ch})
    for ex in execucoes:
        abertas, ch_do_desvio = [], None
        for nc in ncs.get(ex.id, ()):
            aberto, ch = _chamado_do_desvio(chamados.get(nc.chamado_id)
                                            if nc.chamado_id else None)
            if aberto:
                abertas.append(nc)
                ch_do_desvio = ch_do_desvio or ch
        if not abertas:
            continue
        itens = '; '.join(nc.item_texto for nc in abertas[:ITENS_DO_DESVIO])
        if len(abertas) > ITENS_DO_DESVIO:
            itens += f' e mais {len(abertas) - ITENS_DO_DESVIO}'
        achados.append({
            'tipo': 'nao_conforme', 'onde': nomes.onde(t.ponto),
            **_quando(ex.concluida_em, agora, vira),
            'texto': (plural(len(abertas), 'item', 'itens') + ' do checklist com problema: '
                      if len(abertas) > 1 else 'Item do checklist com problema: ') + itens,
            'chamado': ch_do_desvio})
    return achados


def _conta_vazia():
    return {'total': 0, 'feitas': 0, 'pendentes': 0, 'atrasadas': 0, 'nao_feitas': 0,
            'desvios': 0}


def _somar(alvo, parte):
    for chave in ('total', 'feitas', 'pendentes', 'atrasadas', 'nao_feitas', 'desvios'):
        alvo[chave] += parte[chave]


def _rota(rota, dia, tarefas, execucoes, ncs, chamados, agora):
    """Uma rota no turno: a conta das paradas, quem faz, onde está e o estado."""
    conta = _conta_vazia()
    feitas_por = []                 # quem executou alguma parada (na ordem)
    ultima, proxima, terminou, comecou, devida = None, None, None, False, False
    atrasadas, desvios, escalados = [], [], []
    # Teste de estresse 4: o turno desta rota atravessa a meia-noite? Então
    # toda hora dela sai com a data (``_quando``).
    inicio_do_turno = tempo.para_utc(dia, rota.hora_inicio)
    fim_do_turno = max(t.fim_do_turno for t in tarefas)
    vira = tempo.local(fim_do_turno).date() != dia
    for t in tarefas:
        conta['total'] += 1
        if t.pessoa is not None and t.pessoa.name not in escalados:
            escalados.append(t.pessoa.name)
        execs = execucoes.get(t.id, ())
        for ex in execs:
            if ex.pessoa is not None and ex.pessoa.name not in feitas_por:
                feitas_por.append(ex.pessoa.name)
            if ultima is None or ex.concluida_em > ultima[0]:
                ultima = (ex.concluida_em, t)
        # Quem passou no ponto e deu a parada como não realizada também está
        # em rota (a parada que o turno perdeu sozinho não conta).
        comecou = comecou or bool(execs) or t.status == NAO_REALIZADA
        # A situação da parada é a de ``dia_operacional.estado`` — a mesma
        # conta da Equipe de hoje e do Painel.
        situacao = dia_operacional.estado(t, agora)
        conta[dia_operacional.CHAVE[situacao]] += 1
        if situacao in (dia_operacional.ATRASADA, dia_operacional.PENDENTE):
            if situacao == dia_operacional.ATRASADA:
                atrasadas.append(t)
            # A hora da parada já chegou (atrasada ou ainda dentro da tolerância).
            devida = devida or agora >= t.previsto_para
            if proxima is None:
                proxima = t
        if t.status in ENCERRADAS:
            fim = t.encerrada_em or (execs[-1].concluida_em if execs else None)
            if fim is not None and (terminou is None or fim > terminou):
                terminou = fim
        desvios.extend(_desvios_da_parada(t, execs, ncs, chamados, agora, vira))
    conta['desvios'] = len(desvios)
    em_aberto = conta['pendentes'] + conta['atrasadas']
    if not em_aberto:
        estado = 'concluida' if conta['feitas'] == conta['total'] else 'encerrada'
    elif comecou:
        estado = 'em_rota'
    elif devida:
        # Já tem parada na hora (ou atrasada) e ninguém passou em nenhuma.
        estado = 'nao_comecou'
    else:
        estado = 'aguardando'
    auxiliar = ', '.join(escalados) or None
    return dict(
        conta, id=rota.id, nome=rota.nome,
        horario=f'das {rota.hora_inicio.strftime("%H:%M")} às {rota.hora_fim.strftime("%H:%M")}',
        # O horário com as duas datas, quando a rota vira a noite.
        periodo=_periodo(inicio_do_turno, fim_do_turno) if vira else None,
        auxiliar=auxiliar,
        # Quem fez parada desta rota sem ser o escalado (cobriu, ajudou).
        tambem=[nome for nome in feitas_por if nome not in escalados],
        estado=estado, estado_rotulo=ESTADOS_DA_ROTA[estado],
        pct=_pct(conta['feitas'], conta['total']),
        ultima=({'onde': nomes.onde(ultima[1].ponto), **_quando(ultima[0], agora, vira)}
                if ultima else None),
        proxima=({'onde': nomes.onde(proxima.ponto), **_quando(proxima.previsto_para, agora, vira),
                  'atrasada': servico.situacao(proxima, agora) == 'atrasada'}
                 if proxima is not None else None),
        terminou=_hm(terminou) if (not em_aberto and terminou is not None) else None,
        # A data de quando terminou, na madrugada ou na virada (estresse 4).
        terminou_data=(tempo.data_se_ambigua(terminou, agora, vira)
                       if (not em_aberto and terminou is not None) else None),
        atrasadas_lista=[{'onde': nomes.onde(t.ponto), **_quando(t.previsto_para, agora, vira)}
                         for t in atrasadas[:ATRASADAS_NA_LISTA]],
        atrasadas_mais=max(0, len(atrasadas) - ATRASADAS_NA_LISTA),
        desvios_lista=desvios,
        _inicio=inicio_do_turno,
        _fim=fim_do_turno)


def _turno(nome, dia, rotas, agora, hoje):
    """Um turno de um local: as rotas dele, a conta e o quanto já passou."""
    inicio = min(r['_inicio'] for r in rotas)
    fim = max(r['_fim'] for r in rotas)
    conta = _conta_vazia()
    for r in rotas:
        _somar(conta, r)
    if agora < inicio:
        estado = 'nao_comecou'
    elif agora <= fim:
        estado = 'em_andamento'
    else:
        estado = 'encerrado'
    duracao = (fim - inicio).total_seconds()
    passou = min(max((agora - inicio).total_seconds(), 0), duracao) if duracao > 0 else 0
    return dict(
        conta, nome=nome, horario=f'das {_hm(inicio)} às {_hm(fim)}',
        # Teste de estresse 4: o turno que atravessa a meia-noite diz as duas
        # datas ("das 22:00 de 27/12/2026 às 06:00 de 28/12/2026").
        periodo=_periodo(inicio, fim),
        de_ontem=dia < hoje,
        estado=estado, estado_rotulo=ESTADOS_DO_TURNO[estado],
        pct=_pct(conta['feitas'], conta['total']),
        # Quanto do horário do turno já passou: lado a lado com o feito, diz
        # se a rota está adiantada ou ficando para trás.
        tempo_pct=_pct(passou, duracao),
        em_rota=sum(1 for r in rotas if r['estado'] == 'em_rota'),
        rotas_concluidas=sum(1 for r in rotas if r['estado'] in ('concluida', 'encerrada')),
        rotas=[{k: v for k, v in r.items() if not k.startswith('_')}
               for r in sorted(rotas, key=lambda r: (r['_inicio'], r['nome'].lower()))],
        _inicio=inicio)


def painel(locais, agora=None, turno=None):
    """O painel dos ``locais`` (já filtrados pela carteira e pelo cliente):

    ``{'resumo': {...}, 'locais': {id do local: {...}}, 'turnos': [nomes]}``.

    ``turno`` (o nome, como está na rota) mostra um turno só; os nomes
    devolvidos em ``turnos`` são os de todos os turnos do dia destes locais.
    """
    agora = agora or datetime.utcnow()
    hoje = tempo.local(agora).date()
    tarefas = _tarefas([c.id for c in locais], agora)
    primeiros = {}
    grupos = {}                 # (local, dia, turno) → {rota: [tarefas]}
    for t in tarefas:
        nome = (t.rota.turno or '').strip() or 'Sem turno'
        # A ordem do filtro é a do relógio (a hora em que o turno começa), e
        # não muda porque o noturno de ontem ainda está no painel.
        inicio = t.rota.hora_inicio
        if nome not in primeiros or inicio < primeiros[nome]:
            primeiros[nome] = inicio
        grupos.setdefault((t.client_id, t.data, nome), {}).setdefault(t.rota_id, []).append(t)
    nomes = sorted(primeiros, key=lambda n: (primeiros[n], n.lower()))
    pedido = (turno or '').strip().lower()
    escolhido = next((n for n in nomes if n.lower() == pedido), None) if pedido else None
    if escolhido is not None:
        grupos = {chave: g for chave, g in grupos.items() if chave[2] == escolhido}
        tarefas = [t for g in grupos.values() for ts in g.values() for t in ts]
    execucoes = _execucoes([t.id for t in tarefas])
    ncs = _nao_conformidades([ex.id for lista in execucoes.values() for ex in lista])
    chamados = _chamados([t.chamado_id for t in tarefas]
                         + [nc.chamado_id for lista in ncs.values() for nc in lista])
    por_local = {}
    for (client_id, dia, nome), rotas in grupos.items():
        linhas = [_rota(ts[0].rota, dia, ts, execucoes, ncs, chamados, agora)
                  for ts in rotas.values()]
        por_local.setdefault(client_id, []).append(_turno(nome, dia, linhas, agora, hoje))
    resumo = dict(_conta_vazia(), em_rota=0, rotas=0, rotas_concluidas=0)
    saida = {}
    for client_id, turnos in por_local.items():
        turnos.sort(key=lambda x: (_ORDEM_DOS_TURNOS[x['estado']], x['_inicio'], x['nome'].lower()))
        conta = _conta_vazia()
        for x in turnos:
            _somar(conta, x)
            resumo['em_rota'] += x['em_rota']
            resumo['rotas'] += len(x['rotas'])
            resumo['rotas_concluidas'] += x['rotas_concluidas']
        _somar(resumo, conta)
        saida[client_id] = dict(
            conta, pct=_pct(conta['feitas'], conta['total']),
            turnos=[{k: v for k, v in x.items() if not k.startswith('_')} for x in turnos])
    resumo['pct'] = _pct(resumo['feitas'], resumo['total'])
    return {'resumo': resumo, 'locais': saida, 'turnos': nomes, 'turno': escolhido,
            'agora': agora, 'hoje': hoje}
