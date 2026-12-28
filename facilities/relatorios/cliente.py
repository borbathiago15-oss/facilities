"""O relatório mensal do cliente: os números do mês, por local.

Pergunta que ele responde: "o serviço que eu pago foi feito, e com prova?".
Por isso: a nota e os indicadores do mês contra o anterior, as rotinas feitas
por ambiente, os chamados e o tempo de atendimento, o que não estava conforme
e o que foi corrigido, os avisos do público, as visitas de supervisão, as
cobranças e uma amostra de fotos.

Fica de fora (F9-1, R5): custo, material, comentário interno e o NOME de
qualquer pessoa da equipe.

Tudo aqui é só leitura e sai das mesmas regras do painel — o PDF, o Excel, a
tela da gestão e o portal mostram os mesmos números.
"""
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from facilities import nomes, tempo, textos
from facilities.extensions import db
from facilities.relatorios.models import RelatorioCliente

FOTOS_MAX = 12
FOTOS_NA_AMOSTRA = 9
CHAMADOS_NA_LISTA = 60
ELOGIOS_NA_LISTA = 8
MESES = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto',
         'setembro', 'outubro', 'novembro', 'dezembro')


class RegraDoRelatorio(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


# ── O mês ─────────────────────────────────────────────────────────────────

def mes_de(bruto, hoje=None):
    """'AAAA-MM' → o primeiro dia; vazio → o mês ATUAL.

    Era o mês passado (o último que pode ser liberado), e quem abria
    "Relatórios" para acompanhar o mês via os números de um mês que já
    tinha acabado (teste 360-3). O mês em andamento abre com a prévia; para
    liberar, a tela aponta o mês que fechou.

    Mês que não é mês ("2026-13", "abc") é RECUSADO com o motivo
    (``tempo.DataInvalida`` → 400): antes virava o mês atual em silêncio, e
    quem pedia um mês recebia os números de outro."""
    hoje = hoje or tempo.hoje()
    return tempo.ler_mes(bruto, 'O mês do relatório', vazio=hoje.replace(day=1))


# A situação do mês: só o que ACABOU é "fechado". O mês de hoje é parcial (os
# números vão até hoje e ainda mudam); o que ainda não começou não tem número.
MES_FECHADO, MES_EM_ABERTO, MES_FUTURO = 'fechado', 'em_aberto', 'futuro'


def situacao_do_mes(primeiro, hoje=None):
    hoje = hoje or tempo.hoje()
    if fim_do_mes(primeiro) < hoje:
        return MES_FECHADO
    return MES_EM_ABERTO if primeiro <= hoje else MES_FUTURO


def periodo_do_mes(primeiro, hoje=None):
    """``{'situacao', 'rotulo', 'texto'}`` do mês, para a tela, o PDF e o
    Excel dizerem a mesma coisa: "Mês fechado" só quando fechou; o mês em
    aberto diz até que dia os números vão ("parcial até hoje (27/12)")."""
    hoje = hoje or tempo.hoje()
    situacao = situacao_do_mes(primeiro, hoje)
    if situacao == MES_FECHADO:
        return {'situacao': situacao, 'rotulo': 'Mês fechado',
                'texto': f'Mês fechado: de {primeiro.strftime("%d/%m")} a '
                         f'{fim_do_mes(primeiro).strftime("%d/%m/%Y")}.'}
    if situacao == MES_EM_ABERTO:
        # "hoje" só quando é mesmo hoje, em Brasília (``tempo.dia_relativo``);
        # relatório apurado em outro dia mostra a data.
        relativo = tempo.dia_relativo(hoje, formato='%d/%m')
        ate = (f'{relativo} ({hoje.strftime("%d/%m")})'
               if relativo != hoje.strftime('%d/%m') else relativo)
        return {'situacao': situacao, 'rotulo': f'Mês em aberto — parcial até {ate}',
                'texto': f'Mês em aberto: os números são parciais, vão até {ate} e ainda '
                         f'mudam. O mês fecha em {fim_do_mes(primeiro).strftime("%d/%m/%Y")}.'}
    return {'situacao': situacao, 'rotulo': 'Mês que ainda não começou',
            'texto': f'{nome_do_mes(primeiro).capitalize()} ainda não começou: o relatório '
                     f'aparece a partir de {primeiro.strftime("%d/%m/%Y")}.'}


def exigir_mes_que_comecou(primeiro, hoje=None):
    """O relatório de um mês que ainda não começou não existe: recusa com o
    motivo, em vez de mostrar uma página de zeros com cara de resultado."""
    if situacao_do_mes(primeiro, hoje) == MES_FUTURO:
        raise tempo.DataInvalida(periodo_do_mes(primeiro, hoje)['texto']
                                 + ' Escolha o mês atual ou um mês anterior.')
    return primeiro


def fim_do_mes(primeiro):
    return (primeiro + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def mes_anterior(primeiro):
    return (primeiro - timedelta(days=1)).replace(day=1)


def nome_do_mes(primeiro):
    return f'{MESES[primeiro.month - 1]} de {primeiro.year}'


def _utc(dia, h=time(0, 0)):
    return tempo.para_utc(dia, h)


# ── Os números ────────────────────────────────────────────────────────────

def _rotinas_por_ambiente(local_id, de, ate, agora):
    from facilities.cadastros.models import Ambiente, PontoInspecao
    from facilities.rotas.models import (CONCLUIDA_COM_ATRASO, CONCLUIDA_NO_PRAZO, ENCERRADAS,
                                         NAO_REALIZADA, PERDIDA, TarefaDia)
    from facilities.rotas.servico import aderencia
    linhas = (db.session.query(TarefaDia, Ambiente.nome)
              .join(PontoInspecao, PontoInspecao.id == TarefaDia.ponto_id)
              .join(Ambiente, Ambiente.id == PontoInspecao.ambiente_id)
              .filter(TarefaDia.client_id == local_id, TarefaDia.data >= de,
                      TarefaDia.data <= ate).all())
    grupos = defaultdict(list)
    for t, amb in linhas:
        grupos[amb].append(t)
    hoje = tempo.local(agora).date()
    saida = []
    for amb in sorted(grupos):
        ts = grupos[amb]
        bom, base, pct = aderencia(ts, agora)
        abertas = [t for t in ts if t.status not in ENCERRADAS]
        a_vencer = [t for t in abertas
                    if agora <= t.previsto_para + timedelta(minutes=t.tolerancia_min)]
        vencidas = len(abertas) - len(a_vencer)
        saida.append({
            'ambiente': amb, 'previstas': len(ts),
            'no_prazo': sum(1 for t in ts if t.status == CONCLUIDA_NO_PRAZO),
            'com_atraso': sum(1 for t in ts if t.status == CONCLUIDA_COM_ATRASO),
            'nao_feitas': sum(1 for t in ts if t.status in (NAO_REALIZADA, PERDIDA)),
            # Teste de estresse: a tarefa em aberto ou já VENCEU (passou do
            # horário e da tolerância: conta contra a aderência) ou é FUTURA
            # (ainda vai vencer: não conta). As duas vinham escondidas na
            # diferença entre "previstas" e as outras colunas.
            'vencidas': vencidas, 'a_vencer': len(a_vencer),
            # Teste de estresse 2: das que ainda vão vencer, as de turnos
            # DEPOIS de hoje. O agendador gera o dia de amanhã na véspera;
            # estas já estão no banco e não são "de hoje".
            'a_vencer_depois': sum(1 for t in a_vencer if t.data > hoje),
            # A base da aderência: o que já venceu ou foi encerrado.
            'apuradas': base,
            'pct': pct})
    return saida


def _projetar_o_mes(local_id, rotinas, hoje, ate):
    """O mês em andamento, linha a linha (teste de estresse 3). A coluna
    "Previstas" mostrava só o que o agendador já gerou — até hoje e o próximo
    dia —, com o nome de quem prevê o mês: no dia 10, um ambiente com 3
    tarefas por dia aparecia com "33 previstas" num mês de 93.

    Cada linha ganha ``programadas`` (o que a programação atual das rotas
    ainda vai gerar até o fim do mês) e ``previstas_no_mes`` (o que já está
    na agenda + isso). O ambiente que só tem tarefa por gerar entra com a
    linha zerada. ``previstas`` não muda de sentido: são as tarefas da
    agenda, a base das outras colunas. Devolve o total das programadas — o
    mesmo número do quadro "Mês em andamento"."""
    from facilities.rotas.servico import ja_geradas, programadas_por_ambiente
    por_ambiente = programadas_por_ambiente(local_id, hoje, ate,
                                            fora=ja_geradas(local_id, hoje, ate))
    total = sum(por_ambiente.values())
    for r in rotinas:
        r['programadas'] = por_ambiente.pop(r['ambiente'], 0)
        r['previstas_no_mes'] = r['previstas'] + r['programadas']
    for ambiente, n in por_ambiente.items():
        rotinas.append({'ambiente': ambiente, 'previstas': 0, 'no_prazo': 0, 'com_atraso': 0,
                        'nao_feitas': 0, 'vencidas': 0, 'a_vencer': 0, 'a_vencer_depois': 0,
                        'apuradas': 0, 'pct': None, 'programadas': n, 'previstas_no_mes': n})
    rotinas.sort(key=lambda r: r['ambiente'])
    return total


# Como a tabela "Rotinas por ambiente" chama a contagem das tarefas — a tela,
# o PDF e o Excel usam os mesmos nomes e a mesma frase (teste de estresse 3).
NOTA_DO_MES_INTEIRO = (
    'Previstas no mês: as tarefas que já estão na agenda mais as que a programação atual '
    'das rotas ainda vai gerar até o último dia do mês — é estimativa, porque a rota pode '
    'mudar até lá. Já na agenda: as tarefas que o sistema já gerou (até hoje e o próximo '
    'dia de trabalho). As outras colunas contam só as que já estão na agenda.')
NOTA_SO_DA_AGENDA = (
    'Já na agenda: as tarefas que o sistema já tinha gerado quando este relatório foi '
    'fechado — não é o mês inteiro. O total previsto para o mês está no quadro '
    '"Mês em andamento".')


def colunas_das_rotinas(d):
    """``{'agenda': rótulo da coluna das tarefas do banco, 'do_mes': tem a
    coluna "Previstas no mês"?, 'nota': a frase que explica (ou None)}``.

    Mês fechado: tudo o que estava previsto já foi gerado — a coluna é
    "Previstas", como sempre. Mês em andamento: a agenda gerada é rotulada
    como agenda, separada do previsto para o mês inteiro. O relatório
    liberado antes disto, com o mês em andamento, não tem a projeção por
    ambiente: fica só com a agenda, já com o nome certo."""
    if not d.get('andamento'):
        return {'agenda': 'Previstas', 'do_mes': False, 'nota': None}
    do_mes = bool(d['rotinas']) and all('previstas_no_mes' in r for r in d['rotinas'])
    return {'agenda': 'Já na agenda', 'do_mes': do_mes,
            'nota': (NOTA_DO_MES_INTEIRO if do_mes
                     else NOTA_SO_DA_AGENDA if d['rotinas'] else None)}


def _pct(bom, base):
    return round(100.0 * bom / base, 1) if base else None


# O que as duas colunas das tarefas em aberto querem dizer — a tela, o PDF e
# o Excel escrevem a mesma frase.
NOTA_DAS_TAREFAS_EM_ABERTO = (
    'Vencidas em aberto: passaram do horário e da tolerância e ainda não foram feitas — '
    'já contam contra a aderência, porque não dá mais para concluir no prazo. '
    'A vencer: ainda estão dentro do horário e não entram na conta.')


def tem_tarefa_em_aberto(d):
    """As colunas "vencidas em aberto" e "a vencer" só aparecem quando há o
    que mostrar: mês em andamento, ou tarefa que ficou em aberto."""
    return bool(d.get('andamento')) or any(
        r.get('vencidas') or r.get('a_vencer') for r in d['rotinas'])


def _br(v, sufixo=''):
    """O número com vírgula decimal; sem valor, "Sem dados" (ausência não é
    zero, nem traço). Zero de verdade aparece: "0,0"."""
    return textos.SEM_DADOS if v is None else f'{v:.1f}'.replace('.', ',') + sufixo


def frases_do_andamento(a):
    """O mês em andamento em frases — as MESMAS na tela, no PDF e no Excel
    (cada um refazendo o texto do seu jeito é como a tela e o anexo passam a
    dizer coisas diferentes). Vazio no mês fechado."""
    if not a:
        return []
    t, ad, nt = a['tarefas'], a['aderencia'], a['nota']
    falta = ('o mês fecha hoje' if not a['dias_restantes'] else
             f"falta {a['dias_restantes']} dia para o mês fechar" if a['dias_restantes'] == 1
             else f"faltam {a['dias_restantes']} dias para o mês fechar")
    frases = [f"Mês em andamento: os números vão até {a['apurado_ate'].strftime('%d/%m')} "
              f"e {falta}. Eles ainda mudam."]
    if not (t['apuradas'] or t['faltam']):
        return frases
    # Teste de estresse 2: o que ainda vai vencer, cada tarefa UMA vez. As de
    # hoje, as que o agendador já gerou para os próximos dias (ele gera o dia
    # seguinte na véspera) e as que ainda não foram geradas. Antes, o dia de
    # amanhã entrava duas vezes: como "de hoje" e como "programada".
    hoje_ = t.get('a_vencer_hoje', t['a_vencer'])
    depois = t.get('a_vencer_depois', 0)
    partes = [f'{hoje_} de hoje']
    if depois:
        partes.append(f'{depois} já na agenda dos próximos dias')
    partes.append(textos.plural(t['programadas'], 'programada', 'programadas')
                  + ' até o fim do mês')
    ainda = ', '.join(partes[:-1]) + ' e ' + partes[-1]
    frase = (f"Tarefas da rota até agora: {t['apuradas']} já venceram ou foram encerradas "
             f"({t['no_prazo']} no prazo; "
             f"{textos.plural(t['vencidas'], 'vencida', 'vencidas')} e ainda em aberto). "
             f"Ainda vão vencer: {ainda}, pela programação atual das rotas.")
    if t.get('total_do_mes') is not None:
        frase += (f" Total previsto para o mês: "
                  f"{textos.plural(t['total_do_mes'], 'tarefa', 'tarefas')} "
                  f"({t['apuradas']} + {t['a_vencer']} + {t['programadas']}), cada uma "
                  f"contada uma vez só.")
    frases.append(frase)
    if a.get('base_pequena'):
        # Teste de estresse 2: com um ou dois itens apurados a projeção diria
        # "nota 0,0 no ritmo de hoje" por causa de UMA tarefa — a mesma nota
        # enganosa que o relatório deixou de mostrar.
        frases.append('Projeção do fechamento: ainda há pouco apurado para medir o ritmo. '
                      f'Ela aparece com pelo menos {a["base_minima"]} itens apurados '
                      '(tarefas vencidas ou encerradas, avisos, visitas e chamados com '
                      'resultado).')
    elif ad['no_ritmo'] is None:
        frases.append('Projeção do fechamento: ainda não há tarefa vencida ou encerrada para '
                      'medir o ritmo. Ela aparece depois da primeira.')
    elif not t['faltam']:
        frases.append('Não há mais tarefa de rota programada até o fim do mês: a aderência '
                      f"fecha em {_br(ad['no_ritmo'], '%')}, salvo mudança na rota.")
    else:
        frases.append(
            f"Projeção do fechamento: aderência à rota de {_br(ad['no_ritmo'], '%')} se o ritmo "
            f"de hoje se mantiver, e de até {_br(ad['melhor'], '%')} se todas as tarefas que "
            f"faltam forem feitas no prazo. Nota do mês: {_br(nt['no_ritmo'])} no ritmo de hoje, "
            f"até {_br(nt['melhor'])} no melhor caso. É estimativa: os outros indicadores "
            f"entram como estão hoje.")
    return frases


def _andamento(local, primeiro, ate, agora, rotinas, nota, programadas=None):
    """O mês que ainda não fechou (teste de estresse): até onde os números
    vão, o que falta vencer e a PROJEÇÃO do fechamento — sem fingir que meio
    mês é o mês. ``None`` no mês fechado (e no que ainda não começou).

    A projeção é da aderência à rota (o indicador que tem programação
    conhecida até o fim do mês) e da nota com ela:

    * no ritmo atual — a aderência de hoje se mantém nas tarefas que faltam;
    * melhor caso — todas as tarefas que faltam são feitas no prazo.
    """
    from facilities.paineis.servico import BASE_INSUFICIENTE, BASE_MINIMA
    from facilities.rotas.servico import ja_geradas, programadas_no_periodo
    hoje = tempo.local(agora).date()
    if not primeiro <= hoje <= ate:
        return None
    apuradas = sum(r['apuradas'] for r in rotinas)
    no_prazo = sum(r['no_prazo'] for r in rotinas)
    a_vencer = sum(r['a_vencer'] for r in rotinas)
    a_vencer_depois = sum(r.get('a_vencer_depois') or 0 for r in rotinas)
    # Teste de estresse 2: a projeção conta só o que AINDA NÃO está no banco.
    # O agendador gera hoje e amanhã (``rotas.servico.rodar``): as tarefas de
    # amanhã já entram em "a vencer", e a projeção começava em amanhã — o dia
    # era contado em dobro. Agora cada (rota, dia) com tarefa gravada fica
    # fora da projeção; o dia que a rotina ainda não gerou (o de hoje, se ela
    # não passou) entra por ela.
    # (``programadas``: o total que ``_projetar_o_mes`` já contou, ambiente a
    # ambiente — a tabela e este quadro saem da mesma conta.)
    if programadas is None:
        programadas = programadas_no_periodo(local.id, hoje, ate,
                                             fora=ja_geradas(local.id, hoje, ate))
    faltam = a_vencer + programadas
    no_ritmo = _pct(no_prazo, apuradas)
    melhor = _pct(no_prazo + faltam, apuradas + faltam)

    def nota_com(aderencia):
        pcts = [aderencia if k == 'aderencia' else i['pct']
                for k, i in nota['indicadores'].items()]
        pcts = [p for p in pcts if p is not None]
        return round(sum(pcts) / len(pcts), 1) if pcts else None
    return {
        'apurado_ate': hoje, 'dias_restantes': (ate - hoje).days,
        # A conta fecha: ``previstas`` (as do banco, a coluna da tabela) =
        # apuradas + a_vencer; ``faltam`` = a_vencer + programadas; e o total
        # do mês = previstas + programadas. ``a_vencer`` = as de hoje + as
        # já geradas para os próximos dias.
        'tarefas': {'apuradas': apuradas, 'no_prazo': no_prazo,
                    'vencidas': sum(r['vencidas'] for r in rotinas),
                    'a_vencer': a_vencer, 'a_vencer_hoje': a_vencer - a_vencer_depois,
                    'a_vencer_depois': a_vencer_depois,
                    'programadas': programadas, 'faltam': faltam,
                    'previstas': apuradas + a_vencer,
                    'total_do_mes': apuradas + a_vencer + programadas},
        'aderencia': {'no_ritmo': no_ritmo, 'melhor': melhor},
        'nota': {'no_ritmo': nota_com(no_ritmo), 'melhor': nota_com(melhor)},
        # Pouco apurado para dar nota (``paineis.servico.BASE_MINIMA``): a
        # projeção também espera a base.
        'base_pequena': nota.get('situacao') == BASE_INSUFICIENTE,
        'base_minima': BASE_MINIMA,
    }


def _horas(segundos):
    return round(segundos / 3600, 1) if segundos is not None else None


# Como o tempo médio de solução é medido — uma definição só, escrita na tela,
# no PDF e no Excel (antes cada lugar podia entender de um jeito).
NOTA_DO_TEMPO_MEDIO = (
    'Tempo médio de solução: da abertura até a solução, sem contar o tempo em que o chamado '
    'ficou em "Aguardando" (peça, terceiro ou resposta de quem pediu).')
# O que entra no "% no prazo" dos chamados.
NOTA_DO_PRAZO_DOS_CHAMADOS = (
    'No prazo: dos chamados resolvidos no mês que tinham prazo, quantos foram resolvidos '
    'dentro dele. Chamado sem prazo não entra na conta.')


def _chamados(local_id, de, ate):
    from facilities.chamados.models import CANCELADO, CATEGORIAS, STATUS, Chamado
    from facilities.paineis.servico import chamado_na_conta
    ini, fim = _utc(de), _utc(ate + timedelta(days=1))
    abertos = (Chamado.query.filter(Chamado.client_id == local_id, Chamado.aberto_em >= ini,
                                    Chamado.aberto_em < fim, Chamado.status != CANCELADO)
               .order_by(Chamado.aberto_em).all())
    resolvidos = Chamado.query.filter(Chamado.client_id == local_id,
                                      Chamado.resolvido_em.isnot(None),
                                      Chamado.resolvido_em >= ini,
                                      Chamado.resolvido_em < fim).all()
    # A regra única (``paineis.servico.chamado_na_conta``): chamado SEM prazo
    # fica fora do numerador e do denominador. Antes contava como "no prazo"
    # e o percentual subia sem ninguém ter cumprido prazo nenhum.
    com_prazo = [c for c in resolvidos if c.prazo is not None]
    no_prazo = [c for c in com_prazo if chamado_na_conta(c.prazo, c.resolvido_em)]
    tempos = [max(0, (c.resolvido_em - c.aberto_em).total_seconds() - (c.pausa_total_seg or 0))
              for c in resolvidos]
    pendentes = Chamado.query.filter(
        Chamado.client_id == local_id, Chamado.aberto_em < fim, Chamado.status != CANCELADO,
        db.or_(Chamado.resolvido_em.is_(None), Chamado.resolvido_em >= fim)).count()
    categorias = Counter(CATEGORIAS.get(c.categoria, c.categoria) for c in abertos)
    # A lista é a MESMA base dos números: os abertos no mês e os resolvidos no
    # mês que vinham de antes (``de_antes``). Antes ela trazia só os abertos —
    # "3 resolvidos" no resumo e nenhum deles na lista quando eram de outro mês.
    ids_dos_abertos = {c.id for c in abertos}
    na_lista = sorted(abertos + [c for c in resolvidos if c.id not in ids_dos_abertos],
                      key=lambda c: c.aberto_em)
    return {
        'abertos': len(abertos), 'resolvidos': len(resolvidos), 'no_prazo': len(no_prazo),
        'resolvidos_com_prazo': len(com_prazo),
        'resolvidos_sem_prazo': len(resolvidos) - len(com_prazo),
        'pct_no_prazo': _pct(len(no_prazo), len(com_prazo)),
        'tempo_medio_h': _horas(sum(tempos) / len(tempos)) if tempos else None,
        'pendentes_no_fim': pendentes,
        'categorias': categorias.most_common(6),
        'lista': [{'numero': c.numero, 'titulo': c.titulo,
                   'categoria': CATEGORIAS.get(c.categoria, c.categoria),
                   'aberto_em': c.aberto_em, 'prazo': c.prazo, 'resolvido_em': c.resolvido_em,
                   'situacao': STATUS.get(c.status, c.status),
                   'de_antes': c.aberto_em < ini,
                   'no_prazo': chamado_na_conta(c.prazo, c.resolvido_em)}
                  for c in na_lista[:CHAMADOS_NA_LISTA]],
        'lista_cortada': len(na_lista) > CHAMADOS_NA_LISTA,
        'lista_total': len(na_lista),
    }


def _nao_conformidades(local_id, de, ate):
    from facilities.chamados.models import FECHADO, RESOLVIDO, Chamado
    from facilities.rotas.models import Execucao, NaoConformidade
    ncs = (NaoConformidade.query.join(Execucao, Execucao.id == NaoConformidade.execucao_id)
           .filter(NaoConformidade.client_id == local_id,
                   Execucao.concluida_em >= _utc(de),
                   Execucao.concluida_em < _utc(ate + timedelta(days=1))).all())
    chamados = {c.id: c for c in Chamado.query.filter(
        Chamado.id.in_([n.chamado_id for n in ncs if n.chamado_id] or [-1]))}
    corrigidas = sum(1 for n in ncs if n.chamado_id and
                     chamados.get(n.chamado_id) is not None and
                     chamados[n.chamado_id].status in (RESOLVIDO, FECHADO))
    return {'total': len(ncs), 'corrigidas': corrigidas,
            'itens': Counter(n.item_texto for n in ncs).most_common(5)}


def _ocorrencias(local_id, de, ate, agora=None):
    """Os avisos pelo QR do mês. O "% no prazo" é a regra ÚNICA do painel
    (``paineis.servico.aviso_na_conta``): cumpridos ÷ (resolvidos com prazo +
    os que venceram sem solução). Antes este relatório contava só os
    resolvidos — o aviso vencido e largado não pesava — e o mesmo relatório
    trazia DOIS percentuais diferentes para a mesma coisa (o do indicador, lá
    em cima, e este)."""
    from facilities.paineis.servico import aviso_na_conta
    from facilities.rotas.models import OCORRENCIA_RESOLVIDA, OcorrenciaPublica
    agora = agora or datetime.utcnow()
    lista = OcorrenciaPublica.query.filter(
        OcorrenciaPublica.client_id == local_id,
        OcorrenciaPublica.criada_em >= _utc(de),
        OcorrenciaPublica.criada_em < _utc(ate + timedelta(days=1))).all()
    resolvidas = [o for o in lista if o.status == OCORRENCIA_RESOLVIDA and o.resolvida_em]
    contas = [aviso_na_conta(o.status, o.prazo, o.resolvida_em, agora) for o in lista]
    medidos = sum(1 for c in contas if c is not None)
    no_prazo = sum(1 for c in contas if c)
    tempos = [(o.resolvida_em - o.criada_em).total_seconds() for o in resolvidas]
    return {'total': len(lista), 'resolvidas': len(resolvidas),
            'medidos': medidos, 'no_prazo': no_prazo,
            'pct_no_prazo': _pct(no_prazo, medidos),
            'tempo_medio_min': (round(sum(tempos) / len(tempos) / 60) if tempos else None)}


def _elogios(local_id, de, ate):
    """Os elogios do público no mês: média de estrelas, quantos, e os
    comentários mais recentes (sem nome de ninguém)."""
    from facilities.rotas.models import ElogioPublico
    lista = (ElogioPublico.query.filter(
        ElogioPublico.client_id == local_id, ElogioPublico.criado_em >= _utc(de),
        ElogioPublico.criado_em < _utc(ate + timedelta(days=1)))
        .order_by(ElogioPublico.criado_em.desc()).all())
    return {'total': len(lista),
            'media': round(sum(e.nota for e in lista) / len(lista), 1) if lista else None,
            'comentarios': [{'quando': e.criado_em, 'nota': e.nota, 'texto': e.texto,
                             'onde': nomes.onde(e.ponto)}
                            for e in lista if e.texto][:ELOGIOS_NA_LISTA],
            # Teste 360-2: os pedidos de limpeza que o público fez pelo mesmo
            # QR, na mesma seção — quantos, quantos a equipe concluiu e em
            # quanto tempo. Relatório liberado antes disto não tem a chave.
            'pedidos_limpeza': _pedidos_de_limpeza(local_id, de, ate)}


def _pedidos_de_limpeza(local_id, de, ate):
    from facilities.rotas.models import (OCORRENCIA_RESOLVIDA, OCORRENCIAS_EM_ABERTO,
                                         TIPO_PEDIDO_DE_LIMPEZA, OcorrenciaPublica)
    lista = OcorrenciaPublica.query.filter(
        OcorrenciaPublica.client_id == local_id,
        OcorrenciaPublica.tipo == TIPO_PEDIDO_DE_LIMPEZA,
        OcorrenciaPublica.criada_em >= _utc(de),
        OcorrenciaPublica.criada_em < _utc(ate + timedelta(days=1))).all()
    concluidos = [o for o in lista if o.status == OCORRENCIA_RESOLVIDA and o.resolvida_em]
    tempos = [(o.resolvida_em - o.criada_em).total_seconds() for o in concluidos]
    return {'total': len(lista), 'concluidos': len(concluidos),
            # Em aberto de verdade: o legado (tirado da fila no saneamento)
            # não é concluído nem aberto.
            'abertos': sum(1 for o in lista if o.status in OCORRENCIAS_EM_ABERTO),
            'tempo_medio_min': round(sum(tempos) / len(tempos) / 60) if tempos else None}


def _visitas(local_id, de, ate):
    from facilities.visitas.models import FEITA, Visita
    lista = Visita.query.filter(Visita.client_id == local_id, Visita.vencimento >= de,
                                Visita.vencimento <= ate).all()
    feitas = [v for v in lista if v.status == FEITA]
    return {'programadas': len(lista), 'feitas': len(feitas),
            'conformes': sum(1 for v in feitas if not v.n_nao_conformes)}


def _cobrancas(local_id, de, ate):
    from facilities.portal.models import (EVENTO_RESPOSTA, FECHADA, Cobranca, CobrancaEvento)
    lista = Cobranca.query.filter(Cobranca.client_id == local_id,
                                  Cobranca.criada_em >= _utc(de),
                                  Cobranca.criada_em < _utc(ate + timedelta(days=1))).all()
    respondidas = no_prazo = 0
    for c in lista:
        r = (CobrancaEvento.query.filter_by(cobranca_id=c.id, tipo=EVENTO_RESPOSTA)
             .order_by(CobrancaEvento.id).first())
        if r is not None:
            respondidas += 1
            prazo = r.prazo or c.prazo
            no_prazo += 1 if prazo is None or r.created_at <= prazo else 0
    return {'abertas': len(lista), 'respondidas': respondidas, 'no_prazo': no_prazo,
            'encerradas': sum(1 for c in lista if c.status == FECHADA)}


def dados(local, primeiro, agora=None):
    """Tudo o que o relatório mostra, num dicionário (tela, PDF e Excel)."""
    from facilities import de_teste
    from facilities.paineis.servico import FAIXAS, INDICADORES, nota_do_local
    agora = agora or datetime.utcnow()
    ate = fim_do_mes(primeiro)
    anterior = mes_anterior(primeiro)
    nota = nota_do_local(local, primeiro, ate, agora)
    nota_ant = nota_do_local(local, anterior, fim_do_mes(anterior), agora)
    variacao = (round(nota['nota'] - nota_ant['nota'], 1)
                if nota['nota'] is not None and nota_ant['nota'] is not None else None)
    rotinas = _rotinas_por_ambiente(local.id, primeiro, ate, agora)
    # Mês em andamento: cada ambiente com o mês inteiro projetado (teste de
    # estresse 3). No mês fechado não há o que projetar.
    hoje = tempo.local(agora).date()
    programadas = (_projetar_o_mes(local.id, rotinas, hoje, ate)
                   if primeiro <= hoje <= ate else None)
    return {
        'local': local, 'cliente': local.contratante.nome if local.contratante else None,
        # Cliente › Contrato › Operação (decisão do dono, 27/12/2026): o
        # contrato da operação, quando há. Relatório liberado antes disto não
        # tem a chave (``cabecalho`` monta com o que houver).
        'contrato': (local.contrato.nome if getattr(local, 'contrato', None) is not None
                     else None),
        'de_teste': de_teste.e_de_teste(local),
        'mes': primeiro, 'ate': ate, 'nome_do_mes': nome_do_mes(primeiro),
        'nota': nota, 'nota_anterior': nota_ant, 'variacao': variacao,
        'faixas': FAIXAS, 'indicadores': INDICADORES,
        'rotinas': rotinas,
        # O mês em andamento: até onde vai a apuração e a projeção do
        # fechamento (``None`` no mês fechado; ausente no relatório liberado
        # antes do teste de estresse).
        'andamento': _andamento(local, primeiro, ate, agora, rotinas, nota, programadas),
        'chamados': _chamados(local.id, primeiro, ate),
        'ncs': _nao_conformidades(local.id, primeiro, ate),
        'ocorrencias': _ocorrencias(local.id, primeiro, ate, agora),
        'elogios': _elogios(local.id, primeiro, ate),
        'visitas': _visitas(local.id, primeiro, ate),
        'cobrancas': _cobrancas(local.id, primeiro, ate),
        'gerado_em': agora,
    }


# ── As frases do relatório ────────────────────────────────────────────────
# A tela, o PDF e o Excel escrevem as MESMAS frases (cada um refazendo o
# texto do seu jeito é como o anexo e a tela passam a dizer coisas
# diferentes). Regras de escrita: plural de verdade (``textos.plural``, nunca
# "(s)"); o que não tem base diz "Sem dados" (nunca traço, nunca zero); e o
# "0 de 0" vira a frase que diz que não havia nada previsto.

def _ou(d, chave, padrao=None):
    """A chave que o relatório liberado ANTES dela existir não tem."""
    v = (d or {}).get(chave)
    return padrao if v is None else v


def frase_da_variacao(variacao):
    """A nota contra a do mês anterior. Só há variação quando os DOIS meses
    têm nota: sem um deles é "Sem dados" (não "0", nem "igual")."""
    if variacao is None:
        return (f'Variação sobre o mês anterior: {textos.SEM_DADOS} '
                '(falta a nota de um dos dois meses para comparar).')
    if variacao == 0:
        return 'Nota igual à do mês anterior.'
    pontos = textos.palavra(abs(variacao), 'ponto', 'pontos')
    return (f"{'+' if variacao > 0 else ''}{_br(variacao)} {pontos} sobre o mês anterior")


def sentido_da_variacao(variacao):
    """``'sobe'``, ``'desce'``, ``'igual'`` ou None (sem comparação): a seta
    que a tela desenha ao lado da variação."""
    if variacao is None:
        return None
    return 'sobe' if variacao > 0 else 'desce' if variacao < 0 else 'igual'


def frase_dos_chamados(d):
    """Os chamados do mês numa frase, com a base de cada número."""
    c = d['chamados']
    fechado = periodo(d)['situacao'] == MES_FECHADO
    partes = [textos.plural(c['abertos'], 'aberto no mês', 'abertos no mês'),
              textos.plural(c['resolvidos'], 'resolvido', 'resolvidos')]
    com_prazo = c.get('resolvidos_com_prazo')
    if c['pct_no_prazo'] is not None:
        base = f" ({c['no_prazo']} de {com_prazo} com prazo)" if com_prazo is not None else ''
        partes.append(f"{_br(c['pct_no_prazo'], '%')} no prazo{base}")
    elif c['resolvidos']:
        partes.append(f'no prazo: {textos.SEM_DADOS} (nenhum dos resolvidos tinha prazo)')
    else:
        partes.append(f'no prazo: {textos.SEM_DADOS} (nenhum resolvido no mês)')
    partes.append(f"tempo médio de solução {_br(c['tempo_medio_h'], ' h')}"
                  if c['tempo_medio_h'] is not None
                  else f'tempo médio de solução: {textos.SEM_DADOS}')
    partes.append(f"{c['pendentes_no_fim']} em aberto "
                  + ('no fim do mês' if fechado else 'até agora'))
    # (Partes de uma frase, não níveis de um lugar: o separador da casa, sem
    # a deduplicação de ``nomes.juntar``.)
    return nomes.SEPARADOR.join(partes) + '.'


def notas_dos_chamados(d):
    """O que os números dos chamados medem — escrito na tela, no PDF e no
    Excel. A lista traz a mesma base dos números."""
    c = d['chamados']
    notas = [NOTA_DO_PRAZO_DOS_CHAMADOS, NOTA_DO_TEMPO_MEDIO]
    if c.get('lista_cortada'):
        total = c.get('lista_total')
        notas.append(
            f'A lista mostra os primeiros {len(c["lista"])} '
            + (f'de {total} chamados' if total else 'chamados')
            + ' do mês; os números acima contam todos.')
    return notas


def frase_das_ncs(n):
    if not n['total']:
        return 'Nenhum item não conforme nos checklists do mês.'
    return (textos.plural(n['total'], 'item não conforme', 'itens não conformes')
            + ' nos checklists; '
            + textos.plural(n['corrigidas'], 'já corrigido por chamado',
                            'já corrigidos por chamado', nenhum='nenhum corrigido por chamado ainda')
            + '.')


ROTULO_DOS_AVISOS = 'Avisos pelo QR'


def frase_dos_avisos(o):
    if not o['total']:
        return 'Nenhum aviso recebido no mês.'
    medidos = o.get('medidos')
    if o['pct_no_prazo'] is not None:
        prazo = f"{_br(o['pct_no_prazo'], '%')} no prazo" + (
            f" ({o['no_prazo']} de {medidos} com resultado)" if medidos is not None else '')
    else:
        prazo = f'no prazo: {textos.SEM_DADOS} (nenhum aviso com prazo teve resultado)'
    tempo_medio = (f"tempo médio até resolver {o['tempo_medio_min']} min"
                   if o['tempo_medio_min'] is not None
                   else f'tempo médio até resolver: {textos.SEM_DADOS}')
    return ', '.join([textos.plural(o['total'], 'recebido', 'recebidos'),
                      textos.plural(o['resolvidas'], 'resolvido', 'resolvidos'),
                      prazo, tempo_medio])


def frase_das_visitas(v):
    """"0 de 0 feitas" não diz nada: sem visita prevista, a frase diz isso."""
    if not v['programadas']:
        return 'Nenhuma visita prevista no mês.'
    return (f"{textos.plural(v['feitas'], 'feita', 'feitas')} de "
            f"{textos.plural(v['programadas'], 'prevista', 'previstas')}; "
            + textos.plural(v['conformes'], 'sem nenhum item não conforme',
                            'sem nenhum item não conforme'))


def frase_das_cobrancas(cb):
    if not cb['abertas']:
        return 'Nenhuma cobrança aberta no mês.'
    return (f"{textos.plural(cb['abertas'], 'aberta', 'abertas')}, "
            f"{textos.plural(cb['respondidas'], 'respondida', 'respondidas')} "
            f"({cb['no_prazo']} no prazo), "
            f"{textos.plural(cb['encerradas'], 'encerrada', 'encerradas')}")


def linhas_do_mes(d):
    """A tabela "Avisos pelo QR, visitas e cobranças": [(o quê, a frase)]."""
    return [(ROTULO_DOS_AVISOS, frase_dos_avisos(d['ocorrencias'])),
            ('Visitas de supervisão', frase_das_visitas(d['visitas'])),
            ('Cobranças do cliente', frase_das_cobrancas(d['cobrancas']))]


def frase_dos_elogios(el):
    """A média de estrelas só existe com avaliação: sem nenhuma é "Sem
    dados" (a média de ninguém não é zero)."""
    if not el or not el.get('total'):
        return f'Média de estrelas: {textos.SEM_DADOS} — nenhuma avaliação pelo QR no mês.'
    return (f"Média {_br(el['media'])} de 5 estrelas em "
            f"{textos.plural(el['total'], 'avaliação', 'avaliações')} pelo QR dos pontos.")


def frase_dos_pedidos_de_limpeza(el):
    """Os pedidos de limpeza do público no mês, numa frase (teste 360-2).
    ``None`` quando o relatório é de antes disto (sem a chave) ou não houve
    pedido nenhum."""
    p = (el or {}).get('pedidos_limpeza')
    if not p or not p.get('total'):
        return None
    tempo_medio = (f' Tempo médio até concluir: {p["tempo_medio_min"]} min.'
                   if p.get('tempo_medio_min') is not None
                   else f' Tempo médio até concluir: {textos.SEM_DADOS} (nenhum concluído).')
    return (f'Pedidos de limpeza pelo QR dos pontos: {p["total"]} no mês — '
            + textos.plural(p['concluidos'], 'concluído pela equipe', 'concluídos pela equipe')
            + f' e {p["abertos"]} em aberto.{tempo_medio}')


def onde_do_elogio(texto):
    """O "onde" do comentário, sem nome repetido — também o do relatório
    liberado antes (o texto congelado é tratado na SAÍDA, o que está gravado
    não muda)."""
    return nomes.juntar(*str(texto or '').split(nomes.SEPARADOR))


# ── O SLA dos avisos pelo QR em palavras ──────────────────────────────────
# De onde vem o prazo (a chave é a de ``rotas.sla``: 'cliente', 'padrao',
# 'sem_prazo'). "Sem prazo" aparece UMA vez, com o motivo e o que fazer —
# a tela escrevia "sem prazo (sem prazo (decisão do cliente))".
ORIGEM_DO_SLA = {'cliente': 'definido para este cliente', 'padrao': 'padrão do sistema',
                 'sem_prazo': 'decisão do cliente'}
MOTIVO_SEM_PRAZO = 'o cliente decidiu não ter prazo para este tipo de aviso'
ACAO_SEM_PRAZO = ('Estes avisos não entram no cumprimento. Para medir, defina o prazo no '
                  'cadastro do cliente (Cadastros › Clientes).')


def sla_em_palavras(minutos, origem):
    """O prazo de uma categoria como a tela e o Excel escrevem →
    ``{'prazo', 'origem', 'sem_prazo', 'motivo', 'acao', 'texto'}``."""
    from facilities.rotas import sla
    de_onde = ORIGEM_DO_SLA.get(origem) or sla.ROTULO_DA_ORIGEM.get(origem, origem)
    if not minutos:
        return {'prazo': 'Sem prazo', 'origem': de_onde, 'sem_prazo': True,
                'motivo': MOTIVO_SEM_PRAZO, 'acao': ACAO_SEM_PRAZO,
                'texto': f'Sem prazo: {MOTIVO_SEM_PRAZO}. {ACAO_SEM_PRAZO}'}
    prazo = sla.em_palavras(minutos)
    return {'prazo': prazo, 'origem': de_onde, 'sem_prazo': False, 'motivo': None,
            'acao': None, 'texto': f'{prazo} ({de_onde})'}


PARCELAS_DO_SLA = (
    ('no_prazo', 'resolvido no prazo', 'resolvidos no prazo'),
    ('fora_do_prazo', 'resolvido fora do prazo', 'resolvidos fora do prazo'),
    ('estourados', 'estourado em aberto', 'estourados em aberto'),
    ('em_aberto_no_prazo', 'em aberto no prazo', 'em aberto no prazo'),
    ('nao_realizados', 'não será realizado', 'não serão realizados'),
    ('sem_prazo', 'sem prazo', 'sem prazo'),
    ('legado', 'legado', 'legados'))


def fechamento_do_sla(conta):
    """A conta dos recebidos por extenso, com plural de verdade: "10
    recebidos = 2 resolvidos no prazo + 1 resolvido fora do prazo + …". As
    parcelas somam sempre os recebidos (as mesmas de ``rotas.sla.PARCELAS``)."""
    return (textos.plural(conta['recebidos'], 'recebido', 'recebidos') + ' = '
            + ' + '.join(textos.plural(conta[chave], um, varios)
                         for chave, um, varios in PARCELAS_DO_SLA))


def medidos_do_sla(conta):
    """"3 de 4 no prazo" — ou, sem aviso com resultado, a frase que diz que
    não há o que medir (nunca "0 de 0")."""
    if not conta['medidos']:
        return 'nada a medir: nenhum aviso com prazo teve resultado no período'
    return f"{conta['no_prazo']} de {conta['medidos']} no prazo"


def cabecalho(d):
    """As linhas "Cliente: …", "Contrato: …", "Operação: …" do topo do
    relatório (tela, PDF e Excel), por ``nomes.linhas_da_hierarquia`` — cada
    nível com o nome dele, sem repetir. Serve ao relatório congelado antigo
    (sem ``contrato``)."""
    return nomes.linhas_da_hierarquia(d.get('cliente'), d.get('contrato'), d['local'].name)


def periodo(d):
    """A situação do mês do relatório NA HORA em que os números foram
    apurados (``gerado_em``): o congelado, liberado com o mês fechado, diz
    "Mês fechado"; a prévia do mês de hoje diz até que dia vai."""
    gerado = d.get('gerado_em')
    hoje = tempo.local(gerado).date() if gerado else tempo.hoje()
    return periodo_do_mes(d['mes'], hoje)


# ── As fotos ──────────────────────────────────────────────────────────────

def candidatas(local_id, primeiro):
    """As fotos do mês que podem ir no relatório, com legenda sem nomes:
    checklists (as de depois primeiro), chamados resolvidos (antes e depois)
    e visitas de supervisão feitas."""
    from facilities.chamados.models import Chamado, ChamadoAnexo
    from facilities.rotas.models import Execucao, ExecucaoFoto
    from facilities.visitas.models import FEITA, Visita, VisitaFoto
    ini, fim = _utc(primeiro), _utc(fim_do_mes(primeiro) + timedelta(days=1))
    fotos = []
    for f, ex in (db.session.query(ExecucaoFoto, Execucao)
                  .join(Execucao, Execucao.id == ExecucaoFoto.execucao_id)
                  .filter(Execucao.client_id == local_id, Execucao.concluida_em >= ini,
                          Execucao.concluida_em < fim)
                  .order_by(Execucao.concluida_em).all()):
        fotos.append({'ref': f'execucao:{f.id}', 'tipo': 'execucao', 'id': f.id,
                      'momento': f.momento, 'grupo': ex.ponto.ambiente.nome,
                      'legenda': nomes.juntar(nomes.onde(ex.ponto), ex.versao.modelo.nome,
                                              tempo.fmt(ex.concluida_em)),
                      'quando': ex.concluida_em})
    for a, ch in (db.session.query(ChamadoAnexo, Chamado)
                  .join(Chamado, Chamado.id == ChamadoAnexo.chamado_id)
                  .filter(Chamado.client_id == local_id, Chamado.resolvido_em.isnot(None),
                          Chamado.resolvido_em >= ini, Chamado.resolvido_em < fim)
                  .order_by(Chamado.resolvido_em).all()):
        if not (a.mime or '').startswith('image/'):
            continue
        fotos.append({'ref': f'chamado:{a.id}', 'tipo': 'chamado', 'id': a.id,
                      'momento': a.momento, 'grupo': ch.numero,
                      'legenda': nomes.juntar(
                          ch.numero, ch.titulo, 'depois' if a.momento == 'depois' else 'antes'),
                      'quando': ch.resolvido_em})
    for f, v in (db.session.query(VisitaFoto, Visita)
                 .join(Visita, Visita.id == VisitaFoto.visita_id)
                 .filter(Visita.client_id == local_id, Visita.status == FEITA,
                         Visita.feita_em >= ini, Visita.feita_em < fim)
                 .order_by(Visita.feita_em).all()):
        fotos.append({'ref': f'visita:{f.id}', 'tipo': 'visita', 'id': f.id,
                      'momento': f.momento, 'grupo': f'visita-{v.id}',
                      'legenda': nomes.juntar('Visita de supervisão', v.programada.nome,
                                              tempo.fmt(v.feita_em)),
                      'quando': v.feita_em})
    return fotos


def amostra_automatica(fotos, n=FOTOS_NA_AMOSTRA):
    """Uma amostra que conta a história do mês: o antes e o depois de até 2
    chamados, uma foto de checklist por ambiente (a de depois, de preferência)
    e até 2 de visitas; depois completa com o resto, espalhado no mês."""
    escolha = []

    def por(tipo):
        return [f for f in fotos if f['tipo'] == tipo]
    chamados = defaultdict(list)
    for f in por('chamado'):
        chamados[f['grupo']].append(f)
    for grupo in list(chamados)[-2:]:
        par = sorted(chamados[grupo], key=lambda f: f['momento'] != 'antes')[:2]
        escolha += par
    vistos = set()
    execs = sorted(por('execucao'), key=lambda f: (f['momento'] != 'depois', f['quando']))
    for f in execs:
        if f['grupo'] not in vistos:
            vistos.add(f['grupo'])
            escolha.append(f)
    escolha += por('visita')[:2]
    resto = [f for f in fotos if f not in escolha]
    if resto and len(escolha) < n:
        passo = max(1, len(resto) // (n - len(escolha)))
        escolha += resto[::passo]
    return escolha[:n]


def relatorio_do_mes(local_id, primeiro, criar=False):
    r = RelatorioCliente.query.filter_by(client_id=local_id, mes=primeiro).first()
    if r is None and criar:
        r = RelatorioCliente(client_id=local_id, mes=primeiro)
        db.session.add(r)
        db.session.flush()
    return r


def fotos_do_relatorio(rel, fotos):
    """As escolhidas pela gestão (as que ainda existem), ou a amostra."""
    escolhidas = json.loads(rel.fotos_json) if rel is not None and rel.fotos_json else None
    if not escolhidas:
        return amostra_automatica(fotos), True
    por_ref = {f['ref']: f for f in fotos}
    return [por_ref[r] for r in escolhidas if r in por_ref], False


def escolher_fotos(local_id, primeiro, refs, user):
    if not user.e_gestao():
        raise RegraDoRelatorio('Quem escolhe as fotos é a gestão da operação.', 403)
    validas = {f['ref'] for f in candidatas(local_id, primeiro)}
    refs = [r for r in dict.fromkeys(refs) if r in validas]
    if len(refs) > FOTOS_MAX:
        raise RegraDoRelatorio(f'No máximo {FOTOS_MAX} fotos no relatório.')
    rel = relatorio_do_mes(local_id, primeiro, criar=True)
    rel.fotos_json = json.dumps(refs) if refs else None
    return rel


def salvar_recado(local_id, primeiro, texto, user):
    if not user.e_gestao():
        raise RegraDoRelatorio('O recado ao cliente é da gestão da operação.', 403)
    rel = relatorio_do_mes(local_id, primeiro, criar=True)
    rel.recado = (texto or '').strip()[:1500] or None
    return rel


def liberar(local_id, primeiro, user, agora=None):
    """O cliente passa a ver o relatório deste mês no portal. Só mês fechado.

    Os números, as fotos e o recado ficam CONGELADOS no que o cliente recebe
    (decisão do dono, 23/10/2026). Liberar de novo troca pela versão de agora."""
    from facilities.core.models import Client
    if not user.e_gestao():
        raise RegraDoRelatorio('Quem libera o relatório para o cliente é a gestão.', 403)
    if fim_do_mes(primeiro) >= tempo.hoje():
        raise RegraDoRelatorio('O mês ainda não acabou: libere a partir do dia 1º do mês '
                               'seguinte.')
    agora = agora or datetime.utcnow()
    rel = relatorio_do_mes(local_id, primeiro, criar=True)
    local = db.session.get(Client, local_id)
    d = dados(local, primeiro, agora)
    fotos, _auto = fotos_do_relatorio(rel, candidatas(local_id, primeiro))
    rel.congelado_json = json.dumps({'dados': _para_json(d),
                                     'fotos': [f['ref'] for f in fotos],
                                     'recado': rel.recado}, ensure_ascii=False)
    rel.liberado_em = agora
    rel.liberado_por = user.id
    return rel


def recolher(local_id, primeiro, user):
    if not user.e_gestao():
        raise RegraDoRelatorio('Só a gestão recolhe um relatório liberado.', 403)
    rel = relatorio_do_mes(local_id, primeiro)
    if rel is not None:
        rel.liberado_em = None
        rel.liberado_por = None
        rel.congelado_json = None
    return rel


def frase_da_liberacao(registro, local):
    """O que a gestão lê depois de liberar: o mês, para quem, quando e por quem.
    Só para as telas da equipe (o cliente nunca vê o nome de quem é dela)."""
    cliente = local.contratante.nome if local.contratante else f'o cliente de {local.name}'
    quem = registro.quem_liberou.name if registro.quem_liberou else 'uma pessoa não registrada'
    quando = tempo.fmt(registro.liberado_em, '%d/%m/%Y às %H:%M')
    return (f'Relatório de {nome_do_mes(registro.mes)} liberado para {cliente} em {quando} '
            f'por {quem}.')


def por_que_o_cliente_nao_ve(local):
    """Liberar não basta para o cliente ver: as frases (motivo e o que fazer)
    do que ainda o impede de abrir o portal. Lista vazia: ele já vê."""
    from facilities.core.models import User
    from facilities.portal import servico as portal
    motivos = []
    if not portal.liberado():
        motivos.append('O portal do cliente está desligado neste sistema: o cliente ainda NÃO '
                       'consegue abrir o relatório. A liberação fica registrada e ele passa a '
                       'ver quando o portal for ligado. Para entregar agora, baixe o PDF.')
    if not local.is_active or local.is_deleted:
        motivos.append('Esta operação está desativada, e o portal só mostra operações ativas. '
                       'Se o serviço continua, reative em Cadastros › Operações.')
    contratante = local.contratante
    if contratante is None:
        motivos.append('Esta operação não está ligada a um cliente, então ninguém vai ver no '
                       'portal. Ligue a operação ao cliente em Cadastros › Operações.')
    elif not contratante.is_active:
        motivos.append(f'O cliente {contratante.nome} está desativado, e as contas dele não '
                       'entram no portal. Se o contrato continua, reative em Cadastros › '
                       'Clientes.')
    elif not User.query.filter_by(cliente_id=contratante.id, role=portal.PERFIL_CLIENTE,
                                  is_active=True, is_deleted=False).first():
        motivos.append(f'{contratante.nome} ainda não tem acesso ao portal: ninguém de lá '
                       'consegue abrir o relatório. Crie o acesso em Pessoas e acessos, com o '
                       'perfil Cliente.')
    return motivos


# ── A versão congelada ────────────────────────────────────────────────────

def _para_json(v):
    """Os dados do relatório num formato que volta igual (datas marcadas; o
    local vira id e nome; tuplas viram listas)."""
    from facilities.core.models import Client
    if isinstance(v, Client):
        return {'__local': True, 'id': v.id, 'name': v.name}
    if isinstance(v, datetime):
        return {'__dt': v.isoformat()}
    if isinstance(v, date):
        return {'__d': v.isoformat()}
    if isinstance(v, dict):
        return {str(k): _para_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_para_json(x) for x in v]
    return v


class _LocalCongelado(dict):
    """O local da versão congelada: ``.id`` e ``.name`` como no objeto."""
    __getattr__ = dict.get


def _de_json(v):
    if isinstance(v, dict):
        if '__dt' in v:
            return datetime.fromisoformat(v['__dt'])
        if '__d' in v:
            return date.fromisoformat(v['__d'])
        if v.get('__local'):
            return _LocalCongelado(id=v['id'], name=v['name'])
        return {k: _de_json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_de_json(x) for x in v]
    return v


def congelado(rel):
    """``(dados, refs das fotos, recado)`` do que o cliente recebeu, ou None
    (relatório liberado antes do congelamento: o portal recalcula)."""
    if rel is None or not rel.congelado_json:
        return None
    bruto = json.loads(rel.congelado_json)
    return _de_json(bruto['dados']), bruto.get('fotos') or [], bruto.get('recado')


def mudancas(rel, atual):
    """O que mudou nos números desde a liberação: [(o quê, antes, agora)].
    Vazio = o cliente vê o mesmo que a tela da gestão."""
    from facilities.paineis.servico import INDICADORES
    versao = congelado(rel)
    if versao is None:
        return []
    antes = versao[0]
    linhas = [('Nota do mês', antes['nota']['nota'], atual['nota']['nota'])]
    for chave, rotulo in INDICADORES.items():
        linhas.append((rotulo, antes['nota']['indicadores'][chave]['pct'],
                       atual['nota']['indicadores'][chave]['pct']))
    linhas += [
        ('Tarefas previstas', sum(r['previstas'] for r in antes['rotinas']),
         sum(r['previstas'] for r in atual['rotinas'])),
        ('Chamados abertos', antes['chamados']['abertos'], atual['chamados']['abertos']),
        ('Chamados resolvidos', antes['chamados']['resolvidos'],
         atual['chamados']['resolvidos']),
        ('Não conformidades', antes['ncs']['total'], atual['ncs']['total']),
        ('Avisos pelo QR', antes['ocorrencias']['total'], atual['ocorrencias']['total']),
        # Relatório liberado antes dos elogios existirem: sem a chave.
        ('Elogios do público', (antes.get('elogios') or {}).get('total'),
         (atual.get('elogios') or {}).get('total')),
        ('Visitas feitas', antes['visitas']['feitas'], atual['visitas']['feitas']),
    ]
    return [(o, a, b) for o, a, b in linhas if a != b]


def liberados(local_ids):
    return (RelatorioCliente.query
            .filter(RelatorioCliente.client_id.in_(list(local_ids) or [-1]),
                    RelatorioCliente.liberado_em.isnot(None))
            .order_by(RelatorioCliente.mes.desc(), RelatorioCliente.client_id).all())
