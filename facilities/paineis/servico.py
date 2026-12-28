"""A nota por local (D50, Q5) e os números do painel. Só leitura.

A nota é a média, com PESOS IGUAIS, dos indicadores do período que têm dado
(Q5, até haver dado real para calibrar):

* **Aderência à rota** — tarefas concluídas no prazo ÷ tarefas que já
  venceram ou foram encerradas (a mesma conta da tela "Hoje" das rotas).
* **Avisos pelo QR no prazo** — avisos do QR público com prazo, abertos no
  período: resolvidos dentro do prazo ÷ (resolvidos + os que já venceram).
  A regra é uma só (``aviso_na_conta``): o painel, o relatório do cliente e
  o portal leem dela.
* **Visitas conformes** — visitas de supervisão com vencimento no período:
  feitas sem não conformidade ÷ (feitas + as que venceram sem ser feitas).
* **Chamados no prazo** — chamados resolvidos no período dentro do prazo ÷
  resolvidos no período QUE TINHAM PRAZO (``chamado_na_conta``). Chamado sem
  prazo não entra — nem em cima, nem embaixo: sem prazo combinado não há
  "no prazo" para medir (antes contava como cumprido e inflava o número).

Indicador sem dado no período sai da média (F8-1) — não conta como zero.
Faixas (F8-1): abaixo de 70 crítica; de 70 a menos de 85 atenção; 85 ou
mais, boa.

Sem nota não é "sem movimento" (teste de estresse, 27/12/2026). A nota só
conta o que já VENCEU ou foi encerrado; a tarefa que ainda vai vencer, o
chamado em aberto, o aviso dentro do prazo e a visita por fazer não entram —
nem para cima, nem para baixo. O local que só tem isso aparecia como "sem
movimento no mês", ao lado do que realmente não teve nada. Agora cada linha
traz o ``movimento`` do período e a ``situacao``: ``com_nota``,
``em_andamento`` (há movimento, nada apurado ainda) ou ``sem_movimento``.

Nota sem base não é nota (teste de estresse 2, 27/12/2026). Com o período
ainda aberto e quase nada apurado, um item só decidia tudo: UMA tarefa
vencida dava aderência 0% e o local aparecia com "0,0 · Crítica". A nota só
é mostrada e classificada com o período FECHADO (aí é o resultado final,
qualquer que seja a base) ou com pelo menos ``BASE_MINIMA`` itens apurados,
somados os indicadores. Sem isso a linha fica ``base_insuficiente``: sem
nota e sem faixa, com o que já foi apurado escrito ao lado
(``nota_parcial`` guarda a conta, só para quem quer conferir).

Estas MESMAS funções alimentam a tela e a API: o número é um só.
"""
from datetime import date, datetime, time, timedelta

from facilities import tempo, textos


FAIXA_CRITICA = 70
FAIXA_BOA = 85
FAIXAS = {'critica': 'Crítica', 'atencao': 'Atenção', 'boa': 'Boa'}
# Quantos itens apurados (somados os indicadores) o período AINDA ABERTO
# precisa ter para a nota aparecer. Abaixo disso um item sozinho move a nota
# em 20 pontos ou mais — e muda a faixa. Período fechado não depende disto.
BASE_MINIMA = 5
# O nome é um só em todas as telas, no PDF e no Excel: "Avisos pelo QR" (o
# mesmo aviso já se chamou "ocorrência" numa tela e "aviso do público" em
# outra). A CHAVE continua ``ocorrencias`` (é contrato da integração).
INDICADORES = {'aderencia': 'Aderência à rota', 'ocorrencias': 'Avisos pelo QR no prazo',
               'visitas': 'Visitas conformes', 'chamados': 'Chamados no prazo'}
# A operação sem cliente ligado: um nome só (o do relatório de SLA).
SEM_CLIENTE = 'Sem cliente ligado'


def faixa(nota):
    if nota is None:
        return None
    if nota < FAIXA_CRITICA:
        return 'critica'
    if nota < FAIXA_BOA:
        return 'atencao'
    return 'boa'


def _pct(bom, base):
    return round(100.0 * bom / base, 1) if base else None


def _utc(dia, h=time(0, 0)):
    return tempo.para_utc(dia, h)


# Cada indicador é calculado para TODOS os locais de uma vez, lendo só as
# colunas da conta (sem montar objetos): o painel de 50 locais com um mês de
# rotas eram 48 mil tarefas carregadas uma a uma. Devolve {local: (bom, base)}.
# ``mov`` (opcional) recebe, na mesma passada, o MOVIMENTO de cada local: o
# que existe no período e ainda não entrou na conta.

MOVIMENTO_VAZIO = {
    'tarefas': 0, 'tarefas_a_vencer': 0, 'tarefas_vencidas': 0,
    'avisos': 0, 'avisos_no_prazo': 0, 'avisos_sem_prazo': 0,
    'visitas': 0, 'visitas_a_fazer': 0,
    'chamados_abertos_no_periodo': 0, 'chamados_em_aberto': 0,
}


def _mov(mov, cid):
    return mov.setdefault(cid, dict(MOVIMENTO_VAZIO)) if mov is not None else None


def _aderencia(ids, de, ate, agora, mov=None):
    from facilities.extensions import db
    from facilities.rotas.models import CONCLUIDA_NO_PRAZO, ENCERRADAS, TarefaDia
    contas = {}
    for cid, status, previsto, tol in db.session.query(
            TarefaDia.client_id, TarefaDia.status, TarefaDia.previsto_para,
            TarefaDia.tolerancia_min).filter(TarefaDia.client_id.in_(ids), TarefaDia.data >= de,
                                             TarefaDia.data <= ate):
        m = _mov(mov, cid)
        if m is not None:
            m['tarefas'] += 1
        # A mesma conta de ``rotas.servico.aderencia``.
        if status in ENCERRADAS or agora > previsto + timedelta(minutes=tol):
            bom, base = contas.get(cid, (0, 0))
            contas[cid] = (bom + (status == CONCLUIDA_NO_PRAZO), base + 1)
            if m is not None and status not in ENCERRADAS:
                m['tarefas_vencidas'] += 1          # venceu e continua em aberto
        elif m is not None:
            m['tarefas_a_vencer'] += 1              # futura: não entra na nota
    return contas


def aviso_na_conta(status, prazo, resolvida_em, agora):
    """A regra ÚNICA de "aviso pelo QR no prazo" → ``True`` (cumpriu),
    ``False`` (não cumpriu) ou ``None`` (fora da conta).

    Fora da conta: o aviso sem prazo, o legado (tirado da fila) e o que ainda
    está em aberto DENTRO do prazo. Entra: o resolvido (no prazo ou não) e o
    que venceu sem solução. O relatório do cliente contava só os resolvidos —
    o aviso vencido e abandonado sumia da conta e o percentual subia; agora
    painel, relatório e portal usam esta função."""
    from facilities.rotas.models import OCORRENCIA_LEGADO, OCORRENCIA_RESOLVIDA
    if prazo is None or status == OCORRENCIA_LEGADO:
        return None
    if status == OCORRENCIA_RESOLVIDA:
        return bool(resolvida_em and resolvida_em <= prazo)
    return False if agora > prazo else None


def chamado_na_conta(prazo, resolvido_em):
    """A regra ÚNICA de "chamado no prazo" → ``True``, ``False`` ou ``None``
    (fora da conta: não resolvido ou SEM prazo — sem prazo não há o que
    cumprir, então não conta nem em cima nem embaixo)."""
    if prazo is None or resolvido_em is None:
        return None
    return resolvido_em <= prazo


def _ocorrencias(ids, de, ate, agora, mov=None):
    from facilities.extensions import db
    from facilities.rotas.models import (OCORRENCIA_LEGADO, OCORRENCIA_NAO_REALIZADA,
                                         OCORRENCIAS_EM_ABERTO, OcorrenciaPublica as O)
    contas = {}
    for cid, status, prazo, resolvida in db.session.query(
            O.client_id, O.status, O.prazo, O.resolvida_em).filter(
            O.client_id.in_(ids), O.criada_em >= _utc(de),
            O.criada_em < _utc(ate + timedelta(days=1))):
        m = _mov(mov, cid)
        if m is not None:
            m['avisos'] += 1
        if prazo is None or status == OCORRENCIA_LEGADO:
            # Sem prazo não há o que cobrar: fica fora da conta (como sempre).
            # (O legado — aviso antigo tirado da fila — não espera ninguém.)
            if m is not None and status in OCORRENCIAS_EM_ABERTO:
                m['avisos_sem_prazo'] += 1
            continue
        ok = aviso_na_conta(status, prazo, resolvida, agora)
        if ok is not None:
            bom, base = contas.get(cid, (0, 0))
            contas[cid] = (bom + ok, base + 1)
        elif m is not None and status != OCORRENCIA_NAO_REALIZADA:
            # O respondido como "não será realizado" não está em atendimento.
            m['avisos_no_prazo'] += 1
    return contas


def _visitas(ids, de, ate, agora, mov=None):
    from facilities.extensions import db
    from facilities.visitas.models import FEITA, Visita
    contas = {}
    for cid, status, vencimento, nc in db.session.query(
            Visita.client_id, Visita.status, Visita.vencimento, Visita.n_nao_conformes).filter(
            Visita.client_id.in_(ids), Visita.vencimento >= de, Visita.vencimento <= ate):
        m = _mov(mov, cid)
        if m is not None:
            m['visitas'] += 1
        # O prazo da visita é o fim do dia do vencimento (``visitas.servico.prazo``).
        if status == FEITA or agora > _utc(vencimento, time(23, 59)):
            bom, base = contas.get(cid, (0, 0))
            contas[cid] = (bom + (status == FEITA and not nc), base + 1)
        elif m is not None:
            m['visitas_a_fazer'] += 1
    return contas


def _chamados(ids, de, ate, agora, mov=None):
    from facilities.chamados.models import CANCELADO, Chamado
    from facilities.extensions import db
    contas = {}
    ini, fim = _utc(de), _utc(ate + timedelta(days=1))
    for cid, prazo, resolvido in db.session.query(
            Chamado.client_id, Chamado.prazo, Chamado.resolvido_em).filter(
            Chamado.client_id.in_(ids), Chamado.resolvido_em.isnot(None),
            Chamado.resolvido_em >= ini, Chamado.resolvido_em < fim):
        ok = chamado_na_conta(prazo, resolvido)
        if ok is None:
            continue                # sem prazo: fora da conta (não é "no prazo")
        bom, base = contas.get(cid, (0, 0))
        contas[cid] = (bom + ok, base + 1)
    if mov is not None:
        # Os que não entram na conta acima: abertos no período e os que
        # continuam em aberto (nenhum resolvido para medir o prazo).
        for cid, aberto_em, resolvido in db.session.query(
                Chamado.client_id, Chamado.aberto_em, Chamado.resolvido_em).filter(
                Chamado.client_id.in_(ids), Chamado.status != CANCELADO,
                Chamado.aberto_em < fim,
                db.or_(Chamado.aberto_em >= ini, Chamado.resolvido_em.is_(None))):
            m = _mov(mov, cid)
            if aberto_em >= ini:
                m['chamados_abertos_no_periodo'] += 1
            if resolvido is None:
                m['chamados_em_aberto'] += 1
    return contas


CALCULO = {'aderencia': _aderencia, 'ocorrencias': _ocorrencias, 'visitas': _visitas,
           'chamados': _chamados}

# O texto sob o indicador sem base nenhuma (a nota e o percentual dele dizem
# "Sem dados"; aqui vai o porquê, em minúsculas, para caber sob o número).
SEM_O_QUE_MEDIR = 'nada a medir'

COM_NOTA, EM_ANDAMENTO, SEM_MOVIMENTO = 'com_nota', 'em_andamento', 'sem_movimento'
BASE_INSUFICIENTE = 'base_insuficiente'


def tem_movimento(mov):
    return bool(mov) and any(mov.get(k) for k in (
        'tarefas', 'avisos', 'visitas', 'chamados_abertos_no_periodo', 'chamados_em_aberto'))


def _n(n, um, varios):
    return textos.plural(n, um, varios)


def frases_do_movimento(mov):
    """O movimento em palavras, para a linha sem nota: o que existe no período
    e não entrou na conta (não venceu, não foi encerrado ou não tem prazo)."""
    mov = mov or {}
    frases = []
    if mov.get('tarefas_a_vencer'):
        frases.append(_n(mov['tarefas_a_vencer'], 'tarefa da rota a vencer',
                         'tarefas da rota a vencer'))
    if mov.get('chamados_em_aberto'):
        frases.append(_n(mov['chamados_em_aberto'], 'chamado em aberto', 'chamados em aberto'))
    elif mov.get('chamados_abertos_no_periodo'):
        frases.append(_n(mov['chamados_abertos_no_periodo'], 'chamado aberto no período',
                         'chamados abertos no período'))
    em_atendimento = (mov.get('avisos_no_prazo') or 0) + (mov.get('avisos_sem_prazo') or 0)
    if em_atendimento:
        frases.append(_n(em_atendimento, 'aviso pelo QR em atendimento',
                         'avisos pelo QR em atendimento'))
    elif mov.get('avisos'):
        frases.append(_n(mov['avisos'], 'aviso pelo QR, sem prazo definido',
                         'avisos pelo QR, sem prazo definido'))
    if mov.get('visitas_a_fazer'):
        frases.append(_n(mov['visitas_a_fazer'], 'visita de supervisão por fazer',
                         'visitas de supervisão por fazer'))
    return frases


def _no_meio_da_frase(rotulo):
    """O nome do indicador dentro de uma frase: só a primeira letra em
    minúscula ("avisos pelo QR no prazo" — a sigla continua em maiúsculas)."""
    return rotulo[:1].lower() + rotulo[1:]


def sem_nota(linha, periodo='no período'):
    """Por que o local está sem nota — ``None`` quando ele tem.

    ``em_andamento``: há movimento, mas nada venceu nem foi encerrado (não é
    "sem movimento": era o que a tela dizia, teste de estresse). Linha de
    antes disto (relatório congelado, sem ``movimento``): o texto de antes."""
    if linha.get('nota') is not None:
        return None
    if linha.get('situacao') == BASE_INSUFICIENTE:
        # Teste de estresse 2: há item apurado, mas tão pouco que a nota
        # enganaria (1 tarefa vencida = "0,0 · Crítica"). Diz o que há.
        base = linha.get('base') or 0
        apurado = [f"{_no_meio_da_frase(INDICADORES[k])}: {i['bom']} de {i['base']}"
                   for k, i in (linha.get('indicadores') or {}).items() if i.get('base')]
        return {'situacao': BASE_INSUFICIENTE, 'texto': 'sem nota ainda: base pequena',
                'detalhe': (f"Só {_n(base, 'item apurado', 'itens apurados')} {periodo}"
                            + (f" ({'; '.join(apurado)})" if apurado else '')
                            + f". A nota aparece com pelo menos {BASE_MINIMA} itens apurados "
                              'ou quando o período fechar: com tão pouco, um item só '
                              'decidiria a nota.')}
    mov = linha.get('movimento')
    if not tem_movimento(mov):
        # Ausência não é zero: sem nada para medir, a tela diz "Sem dados" e
        # o porquê (não uma nota 0, nem só um traço).
        # (Linha congelada antes de haver ``movimento``: sem o detalhe.)
        return {'situacao': SEM_MOVIMENTO, 'texto': f'{textos.SEM_DADOS}: sem movimento {periodo}',
                'detalhe': '' if mov is None else (
                    f'Nada para medir {periodo}: nenhuma tarefa da rota, aviso pelo QR, '
                    'visita ou chamado. A nota aparece quando houver o que medir.')}
    frases = frases_do_movimento(mov)
    lista = (', '.join(frases[:-1]) + ' e ' + frases[-1]) if len(frases) > 1 else ''.join(frases)
    return {'situacao': EM_ANDAMENTO, 'texto': 'sem nota ainda',
            'detalhe': (f'Há movimento {periodo}' + (f': {lista}' if lista else '')
                        + '. A nota só conta o que já venceu ou foi encerrado.')}


def base_do_indicador(chave, indicador, mov=None):
    """O texto sob cada indicador: "8 de 10" quando há o que medir; sem base,
    o que existe e ainda não entrou na conta — e só "sem movimento" quando
    não há nada mesmo (teste de estresse). ``mov`` ausente (relatório
    congelado antes disto): o texto de antes."""
    if indicador.get('base'):
        return f"{indicador['bom']} de {indicador['base']}"
    mov = mov or {}
    if chave == 'aderencia' and mov.get('tarefas_a_vencer'):
        return _n(mov['tarefas_a_vencer'], 'tarefa a vencer', 'tarefas a vencer')
    if chave == 'ocorrencias' and mov.get('avisos'):
        if mov.get('avisos_no_prazo'):
            return _n(mov['avisos_no_prazo'], 'aviso dentro do prazo', 'avisos dentro do prazo')
        return _n(mov['avisos'], 'aviso, sem prazo definido', 'avisos, sem prazo definido')
    if chave == 'visitas' and mov.get('visitas_a_fazer'):
        return _n(mov['visitas_a_fazer'], 'visita por fazer, no prazo',
                  'visitas por fazer, no prazo')
    if chave == 'chamados' and mov.get('chamados_em_aberto'):
        return _n(mov['chamados_em_aberto'], 'em aberto, nenhum resolvido',
                  'em aberto, nenhum resolvido')
    if chave == 'chamados' and mov.get('chamados_abertos_no_periodo'):
        return 'nenhum resolvido com prazo'
    return SEM_O_QUE_MEDIR


def _linha(local, contas, mov=None, fechado=True):
    """A linha do local. ``fechado``: o período já acabou (a nota é o
    resultado final); aberto, a nota só aparece com ``BASE_MINIMA`` itens."""
    indicadores = {}
    for chave in CALCULO:
        bom, base = contas[chave].get(local.id, (0, 0))
        indicadores[chave] = {'bom': bom, 'base': base, 'pct': _pct(bom, base)}
    validos = [i['pct'] for i in indicadores.values() if i['pct'] is not None]
    parcial = round(sum(validos) / len(validos), 1) if validos else None
    base = sum(i['base'] for i in indicadores.values())
    nota = parcial if fechado or base >= BASE_MINIMA else None
    movimento = dict((mov or {}).get(local.id) or MOVIMENTO_VAZIO)
    situacao = (COM_NOTA if nota is not None
                else BASE_INSUFICIENTE if parcial is not None
                else EM_ANDAMENTO if tem_movimento(movimento) else SEM_MOVIMENTO)
    return {'local': local, 'indicadores': indicadores, 'nota': nota, 'faixa': faixa(nota),
            'movimento': movimento, 'situacao': situacao,
            # Quantos itens entraram na conta e a conta sem a régua da base
            # (igual a ``nota`` quando ela aparece).
            'base': base, 'nota_parcial': parcial}


def nota_do_local(local, de, ate, agora=None):
    return notas([local], de, ate, agora)[0]


def notas(locais, de, ate, agora=None):
    agora = agora or datetime.utcnow()
    if not locais:
        return []
    ids = [loc.id for loc in locais]
    mov = {}
    contas = {chave: conta(ids, de, ate, agora, mov) for chave, conta in CALCULO.items()}
    # Período fechado: o último dia já passou (em Brasília).
    fechado = ate < tempo.local(agora).date()
    linhas = [_linha(loc, contas, mov, fechado) for loc in locais]
    return sorted(linhas, key=lambda x: (x['nota'] is None, x['nota'] if x['nota'] is not None
                                         else 0, x['local'].name))


def resumo(linhas):
    com_nota = [x['nota'] for x in linhas if x['nota'] is not None]
    return {'media': round(sum(com_nota) / len(com_nota), 1) if com_nota else None,
            'faixas': {k: sum(1 for x in linhas if x['faixa'] == k) for k in FAIXAS},
            'sem_dado': sum(1 for x in linhas if x['nota'] is None),
            # Dos sem nota: os que têm movimento em andamento (não é "sem dado")
            # e os que já têm item apurado, mas pouco para dar nota.
            'em_andamento': sum(1 for x in linhas if x.get('situacao') == EM_ANDAMENTO),
            'base_insuficiente': sum(1 for x in linhas
                                     if x.get('situacao') == BASE_INSUFICIENTE)}


def por_cliente(linhas):
    """Agrupa as linhas por cliente (contratante) — a vista do gerente e da diretoria."""
    grupos = {}
    for x in linhas:
        c = x['local'].contratante
        nome = c.nome if c is not None else SEM_CLIENTE
        grupos.setdefault(nome, []).append(x)
    return [{'cliente': k, 'linhas': v, 'resumo': resumo(v)}
            for k, v in sorted(grupos.items())]


def periodo_padrao(hoje=None):
    """Os últimos 30 dias, até hoje."""
    hoje = hoje or tempo.hoje()
    return hoje - timedelta(days=29), hoje


def ler_periodo(args, maximo_dias=None):
    """O período que a tela pediu (``de`` e ``ate``, AAAA-MM-DD) → (de, ate).

    Sem nada, os últimos 30 dias. Data que não é data e período invertido são
    RECUSADOS com o motivo (``tempo.DataInvalida`` → 400): antes a data errada
    virava o padrão e o período invertido era trocado, em silêncio — e a
    pessoa lia números de outro período achando que eram do que pediu.
    ``maximo_dias``: período maior que o que a tela aguenta também é recusado
    (antes o começo era cortado sem aviso)."""
    de_p, ate_p = periodo_padrao()
    de = tempo.ler_dia(args.get('de'), 'A data inicial', vazio=None)
    ate = tempo.ler_dia(args.get('ate'), 'A data final', vazio=None)
    if de is None and ate is None:
        de, ate = de_p, ate_p
    elif de is None:
        # Só o fim: os 30 dias que terminam nele.
        de = ate - timedelta(days=29)
    elif ate is None:
        # Só o começo: até hoje (ou, se o começo é futuro, só aquele dia).
        ate = max(ate_p, de)
    tempo.exigir_periodo(de, ate)
    if maximo_dias and (ate - de).days + 1 > maximo_dias:
        raise tempo.DataInvalida(
            f'O período de {de.strftime("%d/%m/%Y")} a {ate.strftime("%d/%m/%Y")} tem '
            f'{(ate - de).days + 1} dias, e esta tela mostra no máximo {maximo_dias}. '
            'Escolha um período menor e tente de novo.')
    return de, ate


# ── A tendência (visão executiva, teste de persona 27/12/2026) ────────────
# Um número só não diz se a operação está melhorando ou piorando. A tendência
# traz, para a nota e para cada indicador da carteira: o valor do período, o
# do período ANTERIOR (o mesmo tamanho, logo antes), a variação entre os dois
# e a série dentro do período (por dia, semana ou mês, conforme o tamanho).
#
# Ausência não é zero: balde sem nada apurado tem ``valor`` None (a tela
# escreve "Sem dados" e NÃO desenha barra no zero), e a variação só existe
# quando os DOIS períodos têm valor.

PASSO_DIA, PASSO_SEMANA, PASSO_MES = 'dia', 'semana', 'mes'
PASSOS = {PASSO_DIA: 'por dia', PASSO_SEMANA: 'por semana', PASSO_MES: 'por mês'}
# Até 14 baldes na tela: 14 dias por dia; até 14 semanas por semana; daí, mês.
DIAS_POR_DIA = 14
DIAS_POR_SEMANA = 98
SOBE, DESCE, IGUAL = 'sobe', 'desce', 'igual'


def passo_do_periodo(de, ate):
    dias = (ate - de).days + 1
    if dias <= DIAS_POR_DIA:
        return PASSO_DIA
    return PASSO_SEMANA if dias <= DIAS_POR_SEMANA else PASSO_MES


def baldes(de, ate, passo=None):
    """O período cortado em pedaços seguidos → ``[(de, ate), …]``, cobrindo
    tudo, sem sobra e sem buraco. A semana é de 7 dias a contar do começo do
    período; o mês é o do calendário (o primeiro e o último podem ser
    parciais)."""
    passo = passo or passo_do_periodo(de, ate)
    pedacos, ini = [], de
    while ini <= ate:
        if passo == PASSO_DIA:
            fim = ini
        elif passo == PASSO_SEMANA:
            fim = ini + timedelta(days=6)
        else:
            proximo = date(ini.year + (ini.month == 12), ini.month % 12 + 1, 1)
            fim = proximo - timedelta(days=1)
        fim = min(fim, ate)
        pedacos.append((ini, fim))
        ini = fim + timedelta(days=1)
    return pedacos


def periodo_anterior(de, ate):
    """O período do MESMO tamanho, logo antes de ``de``."""
    dias = (ate - de).days + 1
    return de - timedelta(days=dias), de - timedelta(days=1)


def variacao(atual, anterior):
    """A variação entre dois períodos → ``{'variacao', 'sentido'}``.

    Só existe quando os DOIS têm valor: comparar com "Sem dados" não é subir
    nem cair (``variacao`` e ``sentido`` ficam None — nunca 0)."""
    if atual is None or anterior is None:
        return {'variacao': None, 'sentido': None}
    v = round(atual - anterior, 1)
    return {'variacao': v, 'sentido': SOBE if v > 0 else DESCE if v < 0 else IGUAL}


def _valores(locais, de, ate, agora):
    """A nota média e o percentual de cada indicador da carteira no período
    → ``{'nota': 83.2 ou None, 'aderencia': …}``. As MESMAS contas do painel
    (``CALCULO``, ``_linha``, ``resumo``): o número é um só."""
    ids = [loc.id for loc in locais]
    contas = {chave: conta(ids, de, ate, agora) for chave, conta in CALCULO.items()}
    fechado = ate < tempo.local(agora).date()
    valores = {'nota': resumo([_linha(loc, contas, None, fechado) for loc in locais])['media']}
    for chave in CALCULO:
        bom = sum(b for b, _ in contas[chave].values())
        base = sum(n for _, n in contas[chave].values())
        valores[chave] = _pct(bom, base)
    return valores


ITENS_DA_TENDENCIA = ('nota',) + tuple(INDICADORES)


def tendencia(locais, de, ate, agora=None):
    """A evolução da carteira no período e contra o período anterior.

    Devolve ``{'passo', 'anterior': {'de', 'ate'}, 'itens': {chave: {'atual',
    'anterior', 'variacao', 'sentido', 'serie': [{'de', 'ate', 'valor'}]}}}``
    para ``nota`` e cada indicador. Sem operação na carteira os valores são
    todos None ("Sem dados"). Dia que ainda não chegou não entra na série."""
    agora = agora or datetime.utcnow()
    hoje = tempo.local(agora).date()
    passo = passo_do_periodo(de, ate)
    ant_de, ant_ate = periodo_anterior(de, ate)
    vazio = {k: None for k in ITENS_DA_TENDENCIA}
    atual = _valores(locais, de, ate, agora) if locais else vazio
    anterior = _valores(locais, ant_de, ant_ate, agora) if locais else vazio
    pedacos = [(a, b) for a, b in baldes(de, ate, passo) if a <= hoje]
    por_balde = [(a, b, _valores(locais, a, b, agora) if locais else vazio) for a, b in pedacos]
    itens = {}
    for chave in ITENS_DA_TENDENCIA:
        itens[chave] = dict(variacao(atual[chave], anterior[chave]),
                            atual=atual[chave], anterior=anterior[chave],
                            serie=[{'de': a, 'ate': b, 'valor': v[chave]}
                                   for a, b, v in por_balde])
    return {'passo': passo, 'anterior': {'de': ant_de, 'ate': ant_ate}, 'itens': itens}
