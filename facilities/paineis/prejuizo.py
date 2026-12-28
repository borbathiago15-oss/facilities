"""O painel "Prejuízo e causa": quanto custou cobrir as faltas, por causa e
por operação, do número até o lançamento que o gerou. Só leitura.

As regras do dinheiro, num lugar só (a tela e a planilha leem daqui):

* o valor de uma cobertura é o **informado** no lançamento; sem ele, o valor
  de referência da operação, marcado como **estimado**; sem os dois, a
  cobertura fica **sem valor** — contada à parte, nunca somada como zero;
* a estimativa é calculada na hora, pela referência que a operação tem
  AGORA: mudar a referência muda as estimativas passadas; o valor informado
  não muda;
* sem presença lançada no período é "Sem dados" (não se sabe se alguém
  faltou); com presença lançada e nenhuma cobertura, o custo é R$ 0,00;
* saída de material ("perda ou devolução") é um bloco à parte e NÃO entra no
  custo do absenteísmo.

Quem vê e quais operações entram são decididos por quem chama
(``paineis.telas``): as mesmas do painel.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from facilities import nomes, tempo, textos
from facilities.equipes.models import (ATRASOU, CAUSAS_DE_COBERTURA, FALTOU, Cobertura, Presenca)
from facilities.extensions import db
from facilities.materiais.models import SAIDA, MovimentoEstoque, fmt_qtd
from facilities.materiais.servico import reais
from facilities.paineis import servico

INFORMADO, ESTIMADO, SEM_VALOR, SEM_COBERTURA = 'informado', 'estimado', 'sem_valor', 'sem_cobertura'
ORIGENS = {INFORMADO: 'Informado no lançamento',
           ESTIMADO: 'Estimado (referência da operação)',
           SEM_VALOR: 'Sem valor', SEM_COBERTURA: 'Falta sem cobertura'}
CAUSA_NAO_INFORMADA = 'nao_informada'
ROTULO_SEM_CAUSA = 'Causa não informada'
ZERO = Decimal('0.00')


def rotulo_da_causa(codigo):
    if codigo == CAUSA_NAO_INFORMADA:
        return ROTULO_SEM_CAUSA
    return CAUSAS_DE_COBERTURA.get(codigo, codigo)


def valor_da_cobertura(cobertura, referencia):
    """``(valor, origem)`` de uma cobertura. A referência zerada ou vazia não
    estima nada; o zero INFORMADO é um valor (não houve custo extra)."""
    if cobertura.custo is not None:
        return Decimal(cobertura.custo), INFORMADO
    if referencia is not None and referencia > 0:
        return Decimal(referencia), ESTIMADO
    return None, SEM_VALOR


# ── A leitura do banco ────────────────────────────────────────────────────

def _faltas(locais, de, ate):
    """Cada falta lançada no período, com a cobertura e o valor dela."""
    from facilities.core.models import User
    por_id = {loc.id: loc for loc in locais}
    if not por_id:
        return []
    presencas = (Presenca.query
                 .options(joinedload(Presenca.funcionario), joinedload(Presenca.posto),
                          joinedload(Presenca.cobertura).joinedload(Cobertura.funcionario))
                 .filter(Presenca.client_id.in_(por_id), Presenca.data >= de,
                         Presenca.data <= ate, Presenca.situacao == FALTOU)
                 .all())
    autores = {p.cobertura.registrada_por if p.cobertura else p.registrada_por
               for p in presencas}
    pessoas = dict(db.session.query(User.id, User.name).filter(User.id.in_(autores))) \
        if autores else {}
    saida = []
    for p in presencas:
        loc, c = por_id[p.client_id], p.cobertura
        valor, origem = valor_da_cobertura(c, loc.valor_cobertura) if c else (None, SEM_COBERTURA)
        saida.append({
            'presenca_id': p.id, 'data': p.data, 'local_id': loc.id,
            'operacao': nomes.hierarquia(loc), 'posto': p.posto.nome,
            'faltou': p.funcionario.nome,
            'cobriu': c.funcionario.nome if c else None,
            'causa': (c.causa or CAUSA_NAO_INFORMADA) if c else None,
            'motivo': c.motivo if c else None,
            'observacao': p.observacao,
            'valor': valor, 'origem': origem,
            'registrado_por': pessoas.get(c.registrada_por if c else p.registrada_por),
            'registrado_em': c.registrada_em if c else p.registrada_em,
        })
    saida.sort(key=lambda x: (-x['data'].toordinal(), x['operacao'], x['posto'], x['faltou']))
    return saida


def _presencas(ids, de, ate):
    """``[(operação, dia, situação, quantas)]`` — o que foi LANÇADO."""
    if not ids:
        return []
    return (db.session.query(Presenca.client_id, Presenca.data, Presenca.situacao,
                             func.count())
            .filter(Presenca.client_id.in_(ids), Presenca.data >= de, Presenca.data <= ate)
            .group_by(Presenca.client_id, Presenca.data, Presenca.situacao).all())


# ── A conta ───────────────────────────────────────────────────────────────

def conta(faltas, presencas):
    """O resumo de um recorte (o total, um período, uma operação)."""
    r = {'presencas': sum(n for *_, n in presencas),
         'dias_lancados': len({dia for _cid, dia, _s, _n in presencas}),
         'atrasos': sum(n for _cid, _dia, s, n in presencas if s == ATRASOU),
         'faltas': len(faltas), 'cobertas': 0, 'sem_cobertura': 0,
         'informado': ZERO, 'n_informado': 0, 'estimado': ZERO, 'n_estimado': 0,
         'sem_valor': 0}
    for x in faltas:
        if x['origem'] == SEM_COBERTURA:
            r['sem_cobertura'] += 1
            continue
        r['cobertas'] += 1
        if x['origem'] == SEM_VALOR:
            r['sem_valor'] += 1
        else:
            r[x['origem']] += x['valor']
            r['n_' + x['origem']] += 1
    if not r['presencas']:
        r['estado'], r['total'] = 'sem_dados', None
    elif not r['cobertas']:
        r['estado'], r['total'] = 'zero', ZERO
    elif not r['n_informado'] + r['n_estimado']:
        r['estado'], r['total'] = 'sem_valor', None
    else:
        r['estado'], r['total'] = 'valor', r['informado'] + r['estimado']
    return r


def texto_do_total(r):
    if r['estado'] == 'sem_dados':
        return textos.SEM_DADOS
    if r['estado'] == 'sem_valor':
        return 'Sem valor informado'
    return reais(r['total'])


def comparar(atual, anterior):
    """O custo deste período contra o anterior, em palavras. Comparar com o
    que não se sabe não é subir nem cair."""
    for r, quando in ((atual, 'neste período'), (anterior, 'no período anterior')):
        if r['total'] is None:
            motivo = ('nenhuma presença foi lançada' if r['estado'] == 'sem_dados'
                      else 'há coberturas e nenhuma tem valor')
            return {'sentido': None, 'texto': f'Sem dados para comparar: {quando} {motivo}.'}
    v = atual['total'] - anterior['total']
    if not v:
        texto, sentido = f'Igual ao período anterior ({reais(anterior["total"])}).', servico.IGUAL
    else:
        sentido = servico.SOBE if v > 0 else servico.DESCE
        pct = ''
        if anterior['total'] > 0:
            pct = f' ({"+" if v > 0 else "-"}{abs(v) / anterior["total"] * 100:.0f}%)'
        texto = (f'{reais(abs(v))} {"a mais" if v > 0 else "a menos"} que no período anterior, '
                 f'que somou {reais(anterior["total"])}{pct}.')
    if atual['sem_valor'] or anterior['sem_valor']:
        texto += ' Comparação incompleta: há coberturas sem valor.'
    return {'sentido': sentido, 'texto': texto}


def _causas(faltas):
    """Só o que foi coberto tem causa. Da causa mais cara para a mais barata."""
    grupos = {}
    for x in faltas:
        if x['origem'] != SEM_COBERTURA:
            grupos.setdefault(x['causa'], []).append(x)
    total = sum((x['valor'] for g in grupos.values() for x in g if x['valor'] is not None), ZERO)
    saida = []
    for codigo, itens in grupos.items():
        com_valor = [x['valor'] for x in itens if x['valor'] is not None]
        soma = sum(com_valor, ZERO) if com_valor else None
        saida.append({
            'codigo': codigo, 'rotulo': rotulo_da_causa(codigo), 'coberturas': len(itens),
            'total': soma,
            'informado': sum((x['valor'] for x in itens if x['origem'] == INFORMADO), ZERO),
            'estimado': sum((x['valor'] for x in itens if x['origem'] == ESTIMADO), ZERO),
            'sem_valor': len(itens) - len(com_valor),
            'parte': int((soma * 100 / total).to_integral_value()) if soma and total else None})
    saida.sort(key=lambda g: (-(g['total'] if g['total'] is not None else Decimal(-1)),
                              -g['coberturas'], g['rotulo']))
    return saida


def _operacoes(locais, faltas, presencas):
    """As linhas por operação, agrupadas por Cliente › Contrato."""
    das_faltas, das_presencas = {}, {}
    for x in faltas:
        das_faltas.setdefault(x['local_id'], []).append(x)
    for linha in presencas:
        das_presencas.setdefault(linha[0], []).append(linha)
    grupos = {}
    for loc in locais:
        cliente, contrato, _op = nomes.partes_da_operacao(loc)
        nome = nomes.juntar(cliente, contrato) or servico.SEM_CLIENTE
        grupos.setdefault(nome, []).append(loc)
    saida = []
    for nome, do_grupo in sorted(grupos.items()):
        linhas = [dict(conta(das_faltas.get(loc.id, []), das_presencas.get(loc.id, [])),
                       local=loc) for loc in do_grupo]
        linhas.sort(key=lambda x: (-(x['total'] if x['total'] is not None else Decimal(-1)),
                                   x['local'].name))
        saida.append({
            'grupo': nome, 'linhas': linhas,
            'resumo': conta([x for loc in do_grupo for x in das_faltas.get(loc.id, [])],
                            [x for loc in do_grupo for x in das_presencas.get(loc.id, [])])})
    return saida


def _serie(faltas, presencas, de, ate):
    """O custo em pedaços do período (dia, semana ou mês, como no painel).
    Dia que ainda não chegou não entra."""
    hoje = tempo.hoje()
    passo = servico.passo_do_periodo(de, ate)
    saida = []
    for a, b in servico.baldes(de, ate, passo):
        if a > hoje:
            continue
        r = conta([x for x in faltas if a <= x['data'] <= b],
                  [x for x in presencas if a <= x[1] <= b])
        rotulo = a.strftime('%d/%m') if a == b else f'{a.strftime("%d/%m")} a {b.strftime("%d/%m")}'
        saida.append(dict(r, rotulo=rotulo, de=a, ate=b))
    return servico.PASSOS[passo], saida


def _material(locais, de, ate):
    """As saídas de estoque do período (perda ou devolução: o registro não
    separa uma da outra). Valor só onde havia preço no dia."""
    por_id = {loc.id: loc for loc in locais}
    movimentos = (MovimentoEstoque.query
                  .options(joinedload(MovimentoEstoque.material),
                           joinedload(MovimentoEstoque.pessoa),
                           joinedload(MovimentoEstoque.assumido))
                  .filter(MovimentoEstoque.client_id.in_(por_id), MovimentoEstoque.tipo == SAIDA,
                          MovimentoEstoque.data >= de, MovimentoEstoque.data <= ate)
                  .order_by(MovimentoEstoque.data.desc(), MovimentoEstoque.id.desc()).all()
                  ) if por_id else []
    linhas = [{'id': m.id, 'data': m.data, 'local_id': m.client_id,
               'operacao': nomes.hierarquia(por_id[m.client_id]), 'material': m.material.nome,
               'quantidade': f'{fmt_qtd(abs(m.quantidade)).replace(".", ",")} {m.material.unidade}',
               'valor': None if m.valor is None else Decimal(m.valor),
               'motivo': m.motivo, 'registrado_por': m.pessoa_nome}
              for m in movimentos]
    com_valor = [x['valor'] for x in linhas if x['valor'] is not None]
    return {'linhas': linhas, 'saidas': len(linhas), 'sem_preco': len(linhas) - len(com_valor),
            'total': sum(com_valor, ZERO) if com_valor else None}


def calcular(locais, de, ate):
    """Tudo o que o painel mostra para as operações ``locais`` no período."""
    ids = [loc.id for loc in locais]
    ant_de, ant_ate = servico.periodo_anterior(de, ate)
    faltas = _faltas(locais, de, ate)
    presencas = _presencas(ids, de, ate)
    destaque = conta(faltas, presencas)
    anterior = conta(_faltas(locais, ant_de, ant_ate), _presencas(ids, ant_de, ant_ate))
    operacoes = _operacoes(locais, faltas, presencas)
    com_presenca = {linha[0] for linha in presencas}
    passo, serie = _serie(faltas, presencas, de, ate)
    return {'destaque': destaque, 'anterior': anterior,
            'ant_de': ant_de, 'ant_ate': ant_ate,
            'comparacao': comparar(destaque, anterior),
            'passo': passo, 'serie': serie, 'causas': _causas(faltas), 'operacoes': operacoes,
            'registros': faltas, 'material': _material(locais, de, ate),
            'sem_presenca': [loc for loc in locais if loc.id not in com_presenca],
            'sem_causa': sum(1 for x in faltas if x['causa'] == CAUSA_NAO_INFORMADA)}


def incompleto(dados):
    """Por que o total está incompleto — a lista vazia quer dizer que não está."""
    motivos = []
    d = dados['destaque']
    if d['sem_valor']:
        motivos.append(textos.plural(d['sem_valor'], 'cobertura sem valor',
                                     'coberturas sem valor'))
    if d['presencas'] and dados['sem_presenca']:
        motivos.append(textos.plural(len(dados['sem_presenca']),
                                     'operação sem presença lançada',
                                     'operações sem presença lançada'))
    return motivos
