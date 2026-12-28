"""API das telas novas dos relatórios do cliente e do painel (Fase 4c da
migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/relatorios/?mes=AAAA-MM`` (um por local: liberado ou não) e
  ``/novo/relatorios/cliente/<id>/<AAAA-MM>`` (o relatório do mês: os
  números, o recado, a escolha das fotos, liberar e recolher);
* ``/novo/painel?de=&ate=`` (a nota de cada local da carteira e o que está
  atrasado agora);
* ``/novo/painel/prejuizo`` (quanto custou cobrir as faltas, por causa e por
  operação; a conta é de ``paineis.prejuizo``).

Cada página tem a mesma porta da antiga (as mesmas checagens, que moram em
``relatorios.telas.contexto_*`` e ``paineis.telas.contexto_painel``) e
entrega a casca React. Os dados vêm da MESMA função que monta a tela antiga
e aqui só viram JSON, com os números (``85,3``, ``85,3%``), as horas e as
datas já escritos como a tela antiga escreve. Os envios do relatório vão
para o MESMO caminho da antiga abaixo de ``/api/v1`` e chamam a MESMA ação
(``acao_agir``): a resposta é o recado e o endereço de volta, já na tela
nova; a recusa da regra é 400 com a mesma frase. O PDF, o Excel e as fotos
continuam servidos pelo servidor (só links). O portal do cliente
(``/cliente/relatorios/...``) continua na tela antiga (Fase 5). Sem cópia no
aparelho (gestão).
"""
from flask import request, url_for
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities import de_teste, nomes, tempo, textos
from facilities.cadastros import montagem
from facilities.materiais.servico import reais
from facilities.paineis import prejuizo as prj
from facilities.paineis import servico as pns
from facilities.paineis import telas as pnt
from facilities.relatorios import cliente as rel
from facilities.relatorios import telas as rlt
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _sem_cache, nova


def numero(v, casas=1, sufixo=''):
    """O número como a tela escreve: vírgula decimal e "Sem dados" quando não
    há valor (ausência não é zero — nem traço, que não diz nada a quem lê).
    Zero de verdade aparece: "0,0"."""
    if v is None:
        return textos.SEM_DADOS
    return (f'%.{casas}f' % v).replace('.', ',') + sufixo


def _um(v):
    """Uma casa, com vírgula ("85,3"); sem valor, "Sem dados"."""
    return numero(v, 1)


def _valor_que_mudou(v):
    """O valor na lista "o que mudou desde a liberação": o número como o
    resto da tela escreve (vírgula decimal — antes saía "85.3", com ponto) e
    "Sem dados" quando não havia."""
    if v is None:
        return textos.SEM_DADOS
    if isinstance(v, float):
        return numero(v, 1)
    return str(v)


# (O nome antigo, usado por quem importa daqui.)
_como_o_jinja = _valor_que_mudou


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/relatorios/')
@login_required
def relatorios_inicio():
    rlt._so_quem_le()
    return _casca()


@bp.get('/novo/relatorios/cliente/<int:cid>/<mes>')
@login_required
def relatorios_cliente(cid, mes):
    rlt._so_quem_le()
    rlt._local(cid)
    return _casca()


@bp.get('/novo/relatorios/cliente/<int:cid>/<mes>/previa')
@login_required
def relatorios_previa(cid, mes):
    rlt._so_quem_le()
    rlt._local(rlt.id_do_caminho(cid))
    return _casca()


@bp.get('/novo/relatorios/sla')
@login_required
def relatorios_sla():
    rlt._so_quem_le()
    return _casca()


@bp.get('/novo/painel')
@login_required
def painel():
    if not pnt.ve_painel(current_user):
        raise Forbidden('O painel é da supervisão, da gestão e da diretoria.')
    return _casca()


@bp.get('/novo/painel/prejuizo')
@login_required
def painel_prejuizo():
    if not pnt.ve_painel(current_user):
        raise Forbidden('O painel é da supervisão, da gestão e da diretoria.')
    return _casca()


# ── Relatórios: os dados ──────────────────────────────────────────────────

@api.get('/relatorios/')
@login_required
def api_relatorios_inicio():
    c = rlt.contexto_inicio(request.args)
    mes = c['primeiro'].strftime('%Y-%m')
    registros = c['registros']

    def local(loc):
        r = registros.get(loc.id)
        liberado = bool(r and r.liberado_em)
        return {'id': loc.id, 'nome': loc.name,
                'cliente': loc.contratante.nome if loc.contratante else pns.SEM_CLIENTE,
                # O contrato (Cliente › Contrato › Operação), quando há.
                'contrato': (loc.contrato.nome if getattr(loc, 'contrato', None) is not None
                             else None),
                # A operação de teste tem o relatório dela, com o selo.
                'de_teste': de_teste.ROTULO if loc.id in c['de_teste'] else None,
                'liberado': liberado,
                'liberado_em': _hora(r.liberado_em, '%d/%m %H:%M') if liberado else None,
                'url': nova(url_for('relatorios.cliente', cid=loc.id, mes=mes))}
    return _sem_cache({
        'mes': mes, 'nome_do_mes': c['nome_do_mes'].capitalize(),
        'em_andamento': c['em_andamento'], 'nome_do_anterior': c['nome_do_anterior'],
        # O mês fechou, está em aberto ("parcial até hoje (27/12)") ou ainda
        # não começou — a tela só diz "fechado" quando fechou.
        'periodo': c['periodo'],
        'locais': [local(loc) for loc in c['locais']],
        'links': {'anterior': nova(url_for('relatorios.inicio', mes=c['anterior'])),
                  # Não há mês seguinte depois do mês de hoje.
                  'seguinte': (nova(url_for('relatorios.inicio', mes=c['seguinte']))
                               if c['seguinte'] else None)},
    })


def _variacao(v):
    """A frase da variação — a mesma do PDF (``rel.frase_da_variacao``)."""
    return rel.frase_da_variacao(v)


def _situacao_do_chamado(x):
    texto = x['situacao']
    if x['no_prazo']:
        texto += ' · no prazo'
    elif x['no_prazo'] is False:
        texto += ' · fora do prazo'
    return texto


def _pedidos_de_limpeza(p):
    """Os pedidos de limpeza do público como a tela escreve."""
    if not p:
        return None
    return {'total': p['total'], 'concluidos': p['concluidos'], 'abertos': p['abertos'],
            'tempo_medio': numero(p['tempo_medio_min'], 0, ' min')}


def _andamento(a):
    """O mês que ainda não fechou, como a tela escreve (teste de estresse):
    até onde vai a apuração, o que falta vencer e a projeção do fechamento —
    nas mesmas frases do PDF e do Excel (``frases_do_andamento``)."""
    if not a:
        return None
    t, ad, nt = a['tarefas'], a['aderencia'], a['nota']
    return {
        'apurado_ate': a['apurado_ate'].strftime('%d/%m'),
        'dias_restantes': a['dias_restantes'],
        'tarefas': dict(t),
        'aderencia': {'no_ritmo': numero(ad['no_ritmo'], 1, '%'),
                      'melhor': numero(ad['melhor'], 1, '%')},
        'nota': {'no_ritmo': numero(nt['no_ritmo']), 'melhor': numero(nt['melhor'])},
        'frases': rel.frases_do_andamento(a),
    }


def corpo_do_relatorio(d, fotos, url_da_foto, portal):
    """O corpo do relatório (a macro ``corpo`` de ``_relatorio.html``), com
    os números já escritos como ela escreve."""
    notas = pns
    nota = d['nota']
    c, oc = d['chamados'], d['ocorrencias']
    # Relatório liberado antes dos elogios existirem não tem a chave.
    el = d.get('elogios')
    mov = nota.get('movimento')
    andamento = d.get('andamento')
    return {
        'nota': ({'texto': f"{numero(nota['nota'])} · {d['faixas'][nota['faixa']]}",
                  'faixa': nota['faixa']} if nota['nota'] is not None else None),
        # Sem nota: "sem movimento" só quando não há nada mesmo; com tarefa a
        # vencer, chamado em aberto ou aviso em atendimento, a tela diz isso.
        'sem_nota': notas.sem_nota(nota, 'no mês'),
        'variacao': _variacao(d['variacao']),
        # A seta da variação: só quando os dois meses têm nota.
        'variacao_sentido': rel.sentido_da_variacao(d['variacao']),
        # O topo: Cliente › Contrato › Operação, cada nível com o nome dele,
        # e a situação do mês ("Mês fechado" só quando fechou).
        'cabecalho': [[rotulo, nome] for rotulo, nome in rel.cabecalho(d)],
        'periodo': rel.periodo(d),
        'de_teste': de_teste.ROTULO if d.get('de_teste') else None,
        # O nome do indicador é o de hoje (um só em todo o sistema), também
        # no relatório liberado antes da troca do nome.
        'indicadores': [{'chave': k, 'rotulo': pns.INDICADORES.get(k, rot),
                         'pct': numero(nota['indicadores'][k]['pct'], 1, '%'),
                         'base': notas.base_do_indicador(k, nota['indicadores'][k], mov)}
                        for k, rot in d['indicadores'].items()],
        # ``vencidas`` e ``a_vencer``: as tarefas em aberto, separadas (teste
        # de estresse). Relatório liberado antes disto não tem as chaves.
        'rotinas': [{'ambiente': r['ambiente'], 'previstas': r['previstas'],
                     'no_prazo': r['no_prazo'], 'com_atraso': r['com_atraso'],
                     'nao_feitas': r['nao_feitas'],
                     'vencidas': r.get('vencidas') or 0, 'a_vencer': r.get('a_vencer') or 0,
                     # Mês em andamento (teste de estresse 3): o mês inteiro
                     # projetado; ausente (None) no mês fechado.
                     'previstas_no_mes': r.get('previstas_no_mes'),
                     'pct': numero(r['pct'], 1, '%')}
                    for r in d['rotinas']],
        # Como a tabela chama a contagem: "Previstas" no mês fechado; no mês
        # em andamento, "Já na agenda" e, à parte, "Previstas no mês".
        'rotinas_colunas': rel.colunas_das_rotinas(d),
        # As colunas das tarefas em aberto só aparecem quando há o que mostrar
        # (mês em andamento, ou tarefa que ficou em aberto).
        'rotinas_em_aberto': rel.tem_tarefa_em_aberto(d),
        'rotinas_nota': rel.NOTA_DAS_TAREFAS_EM_ABERTO,
        'andamento': _andamento(andamento),
        'chamados': {
            'abertos': c['abertos'], 'resolvidos': c['resolvidos'],
            'pct_no_prazo': numero(c['pct_no_prazo'], 1, '%'),
            'tempo_medio': numero(c['tempo_medio_h'], 1, ' h'),
            'pendentes_no_fim': c['pendentes_no_fim'],
            # A frase do resumo e o que os números medem — as mesmas do PDF e
            # do Excel (``rel.frase_dos_chamados``, ``rel.notas_dos_chamados``).
            'resumo': rel.frase_dos_chamados(d),
            'notas': rel.notas_dos_chamados(d),
            'lista': [{'numero': x['numero'], 'titulo': x['titulo'], 'categoria': x['categoria'],
                       'aberto_em': _hora(x['aberto_em'], '%d/%m %H:%M'),
                       # Resolvido no mês, aberto antes dele (a lista traz a
                       # mesma base dos números).
                       'de_antes': bool(x.get('de_antes')),
                       'resolvido_em': (_hora(x['resolvido_em'], '%d/%m %H:%M')
                                        if x['resolvido_em'] else 'Em aberto'),
                       'situacao': _situacao_do_chamado(x)} for x in c['lista']],
            'lista_cortada': bool(c['lista_cortada'])},
        'ncs': {'total': d['ncs']['total'], 'corrigidas': d['ncs']['corrigidas'],
                'resumo': rel.frase_das_ncs(d['ncs']),
                'itens': [[item, vezes] for item, vezes in d['ncs']['itens']]},
        'ocorrencias': {'total': oc['total'], 'resolvidas': oc['resolvidas'],
                        'pct_no_prazo': numero(oc['pct_no_prazo'], 1, '%'),
                        'tempo_medio': numero(oc['tempo_medio_min'], 0, ' min')},
        'visitas': dict(d['visitas']),
        'cobrancas': dict(d['cobrancas']),
        # A tabela "Avisos pelo QR, visitas e cobranças", já em frases (as
        # mesmas do PDF): sem "0 de 0", sem "(s)".
        'linhas_do_mes': [[o_que, frase] for o_que, frase in rel.linhas_do_mes(d)],
        # ``{% if d.elogios %}``: a seção só some quando não há o bloco.
        'elogios': ({'total': el['total'], 'media': numero(el['media'], 1, ''),
                     'resumo': rel.frase_dos_elogios(el),
                     'pedidos_limpeza_resumo': rel.frase_dos_pedidos_de_limpeza(el),
                     'comentarios': [{'texto': x['texto'], 'nota': x['nota'],
                                      'estrelas': 'estrelas' if x['nota'] > 1 else 'estrela',
                                      'onde': rel.onde_do_elogio(x['onde']),
                                      'quando': _hora(x['quando'], '%d/%m')}
                                     for x in el['comentarios']],
                     # Teste 360-2: os pedidos de limpeza pelo QR (relatório
                     # liberado antes disto não tem a chave: fica ``None``).
                     'pedidos_limpeza': _pedidos_de_limpeza(el.get('pedidos_limpeza'))}
                    if el else None),
        'fotos': [{'ref': f['ref'], 'legenda': f['legenda'], 'url': url_da_foto(f, portal)}
                  for f in fotos],
        # Quantas fotos o relatório TEM (as linhas acima — não uma conta à parte).
        'fotos_total': len(fotos),
    }


@api.get('/relatorios/cliente/<int:cid>/<mes>')
@login_required
def api_relatorios_cliente(cid, mes):
    c = rlt.contexto_cliente(cid, mes)
    d, registro, mes = c['d'], c['registro'], c['mes']
    loc = d['local']
    liberado = bool(registro and registro.liberado_em)
    pode_gerir = c['pode_gerir']
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name}, 'cliente': d['cliente'],
        'mes': mes, 'nome_do_mes': d['nome_do_mes'].capitalize(),
        'liberado_em': _hora(registro.liberado_em) if liberado else None,
        # A confirmação que fica na tela (quem liberou o quê, para quem) e o
        # que ainda impede o cliente de abrir, com o que fazer.
        'liberacao': {'texto': rel.frase_da_liberacao(registro, loc),
                      'impedimentos': rel.por_que_o_cliente_nao_ve(loc)}
        if liberado else None,
        'recado': registro.recado if registro and registro.recado else '',
        'pode_gerir': pode_gerir, 'mes_fechado': c['mes_fechado'],
        'mudou': [[o_que, _valor_que_mudou(antes), _valor_que_mudou(agora)]
                  for o_que, antes, agora in c['mudou']],
        'corpo': corpo_do_relatorio(d, c['fotos'], c['url_da_foto'], c['portal']),
        # A escolha das fotos é da gestão: quem só lê não recebe a lista.
        'escolha': ({'todas': [{'ref': f['ref'], 'legenda': f['legenda'],
                                'url': c['url_da_foto'](f, False),
                                'escolhida': f['ref'] in c['escolhidas']} for f in c['todas']],
                     'automatica': c['automatica'], 'fotos_max': c['fotos_max']}
                    if pode_gerir else None),
        'links': {'inicio': nova(url_for('relatorios.inicio', mes=mes)),
                  # A prévia "como o cliente vê" (teste 360): só leitura.
                  'previa': url_for('telas.relatorios_previa', cid=loc.id, mes=mes),
                  # O PDF e o Excel continuam servidos pelo servidor.
                  'pdf': url_for('relatorios.baixar', cid=loc.id, mes=mes, formato='pdf'),
                  'xlsx': url_for('relatorios.baixar', cid=loc.id, mes=mes, formato='xlsx')},
    })


@api.get('/relatorios/cliente/<int:cid>/<mes>/previa')
@login_required
def api_relatorios_previa(cid, mes):
    """A prévia do relatório como o cliente vê: o MESMO corpo e o mesmo
    recado que o portal entrega (``api_portal_relatorio``), sem nada da
    gestão. Só leitura — abrir a prévia não libera nem muda nada."""
    c = rlt.contexto_previa(cid, mes, request.args.get('versao'))
    d, mes, registro = c['d'], c['mes'], c['registro']
    loc = d['local']
    congelada = c['versao'] == 'liberada'

    def previa(versao):
        return url_for('telas.relatorios_previa', cid=loc.id, mes=mes, versao=versao)

    def arquivo(formato):
        return url_for('relatorios.baixar', cid=loc.id, mes=mes, formato=formato,
                       versao='liberada' if congelada else None)
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name}, 'cliente': d['cliente'], 'mes': mes,
        'nome_do_mes': d['nome_do_mes'].capitalize(),
        'recado': c['recado'] or '',
        # As fotos pelos endereços da equipe (quem vê a prévia é da equipe).
        'corpo': corpo_do_relatorio(d, c['fotos'], c['url_da_foto'], False),
        'previa': {'versao': c['versao'], 'liberado': c['liberado'],
                   'liberado_em': _hora(registro.liberado_em) if c['liberado'] else None,
                   'mes_fechado': c['mes_fechado'], 'pode_gerir': c['pode_gerir']},
        'links': {'relatorio': nova(url_for('relatorios.cliente', cid=loc.id, mes=mes)),
                  'atual': previa('atual'), 'liberada': previa('liberada'),
                  'pdf': arquivo('pdf'), 'xlsx': arquivo('xlsx')},
    })


# ── O cumprimento do SLA dos avisos pelo QR (teste de estresse) ───────────

def _pode_sanear():
    from facilities.rotas import saneamento
    return saneamento.pode_sanear(current_user)


def _conta_do_sla(x):
    return {'recebidos': x['recebidos'], 'resolvidos': x['resolvidos'],
            'no_prazo': x['no_prazo'], 'fora_do_prazo': x['fora_do_prazo'],
            'estourados': x['estourados'], 'em_aberto_no_prazo': x['em_aberto_no_prazo'],
            'sem_prazo': x['sem_prazo'], 'medidos': x['medidos'],
            # "Não será realizado neste momento" (parcela própria: a conta fecha).
            'nao_realizados': x['nao_realizados'],
            'nao_realizados_fora': x['nao_realizados_fora'],
            # Teste de estresse 3: as parcelas que faltavam na tela para a
            # conta fechar — o legado e, dos sem prazo, quantos ainda esperam
            # alguém — e a conta por extenso.
            'sem_prazo_em_aberto': x['sem_prazo_em_aberto'], 'legado': x['legado'],
            'fora_do_cumprimento': x['fora_do_cumprimento'],
            # A conta por extenso, com plural de verdade (sem "(s)").
            'fechamento': rel.fechamento_do_sla(x),
            # "3 de 4 no prazo" — ou a frase de que não há o que medir (não "0 de 0").
            'medidos_texto': rel.medidos_do_sla(x),
            'pct': numero(x['pct'], 1, '%'),
            'faixa': pns.faixa(x['pct']),
            'tempo_medio': numero(x['tempo_medio_min'], 0, ' min')}


@api.get('/relatorios/sla')
@login_required
def api_relatorios_sla():
    c = rlt.contexto_sla(request.args)

    def prazo(minutos, origem):
        # "Sem prazo" UMA vez, com o motivo e o que fazer; com prazo, o prazo
        # e de onde ele vem (``rel.sla_em_palavras``).
        return rel.sla_em_palavras(minutos, origem)
    de, ate = c['de'], c['ate']
    busca = {'de': de.isoformat(), 'ate': ate.isoformat()}
    return _sem_cache({
        'de': busca['de'], 'ate': busca['ate'],
        'de_br': de.strftime('%d/%m/%Y'), 'ate_br': ate.strftime('%d/%m/%Y'),
        # Operações de teste que ficaram fora da conta (a tela avisa).
        'de_teste_fora': c.get('de_teste_fora', 0),
        'total': _conta_do_sla(c['total']),
        'clientes': [{
            'cliente_id': cli['cliente_id'], 'cliente': cli['cliente'],
            'total': _conta_do_sla(cli['total']),
            'categorias': [dict(_conta_do_sla(cat), tipo=cat['tipo'], rotulo=cat['rotulo'],
                                sla=prazo(cat['sla_min'], cat['origem'])['prazo'],
                                origem=prazo(cat['sla_min'], cat['origem'])['origem'],
                                # A conta 'sem_prazo' da categoria é um NÚMERO: a marca de
                                # "esta categoria não tem SLA" vai com outro nome.
                                sla_sem_prazo=prazo(cat['sla_min'], cat['origem'])['sem_prazo'])
                           for cat in cli['categorias']],
            # O SLA de cada categoria para o cliente (todas, com ou sem aviso).
            'sla': [dict(tipo=x['tipo'], rotulo=x['rotulo'],
                         **{k: v for k, v in prazo(x['minutos'], x['origem']).items()
                            if k in ('prazo', 'origem', 'sem_prazo', 'motivo', 'acao')})
                    for x in cli['sla']],
        } for cli in c['clientes']],
        'links': {'xlsx': url_for('relatorios.baixar_sla', **busca),
                  'relatorios': nova(url_for('relatorios.inicio')),
                  'painel': url_for('telas.painel'),
                  # Onde se dá prazo e responsável ao aviso que ficou sem (o
                  # saneamento, em Demandas) — só para quem pode sanear.
                  'sanear': (nova(url_for('demandas.painel', tipo='publico'))
                             if _pode_sanear() else None),
                  # Onde o SLA de cada cliente é definido (tela do administrador).
                  'clientes': ('/novo/cadastros/clientes'
                               if current_user._effective_role() == 'master' else None)},
    })


# ── Relatórios: os envios (a mesma ação da tela antiga) ───────────────────

@api.post('/relatorios/cliente/<int:cid>/<mes>/<acao>')
@login_required
def api_relatorios_agir(cid, mes, acao):
    return _feito(rlt.acao_agir(cid, mes, acao, _dados()))


# ── Painel ────────────────────────────────────────────────────────────────

def _atraso_do_local(conta, lid):
    """As partes do "atrasado agora" de um local do Painel. O link para o
    "Rotas ao vivo" só vai para quem pode abri-lo (quem acompanha as rotas)."""
    from facilities.rotas.telas import _pode_acompanhar
    from facilities import atrasos
    if not conta:
        return None
    return dict(atrasos.resumo(conta),
                url_demandas=(nova(url_for('demandas.painel', local=lid, situacao='atrasada'))
                              if conta['demandas'] else None),
                url_paradas=(nova(url_for('rotas.ao_vivo', local=lid))
                             if conta['paradas'] and _pode_acompanhar() else None))


def _ponto_da_tendencia(v, sufixo=''):
    """Um pedaço da série: o número e o texto dele, com a mesma unidade do
    valor do período ("50,0%"); sem dado, ``None`` e "Sem dados"."""
    return {'valor': v, 'texto': numero(v, 1, sufixo)}


def _tendencia(t, indicadores):
    """A tendência do painel como a tela desenha: para a nota e cada
    indicador, o valor do período, o do período anterior, a variação (com o
    sentido da seta) e a série. Sem dado é ``valor`` None e ``texto`` "Sem
    dados" — a tela não desenha barra no zero; a variação só vem quando os
    dois períodos têm valor."""
    if not t:
        return None
    rotulos = dict({'nota': 'Nota média'}, **indicadores)
    curto = '%d/%m'

    def balde(x, sufixo):
        rotulo = (x['de'].strftime(curto) if x['de'] == x['ate']
                  else f"{x['de'].strftime(curto)} a {x['ate'].strftime(curto)}")
        return dict(_ponto_da_tendencia(x['valor'], sufixo), rotulo=rotulo)

    def item(chave, i):
        sufixo = '' if chave == 'nota' else '%'
        unidade = ('ponto', 'pontos') if chave == 'nota' else ('ponto percentual',
                                                               'pontos percentuais')
        v = i['variacao']
        if v is None:
            falta = ('os dois períodos não têm número'
                     if i['atual'] is None and i['anterior'] is None
                     else 'este período não tem número' if i['atual'] is None
                     else 'o período anterior não tem número')
            variacao = f'{textos.SEM_DADOS} para comparar: {falta}.'
        elif v == 0:
            variacao = 'Igual ao período anterior.'
        else:
            variacao = (f"{'+' if v > 0 else ''}{numero(v, 1)} "
                        f"{textos.palavra(abs(v), *unidade)} sobre o período anterior")
        return {'chave': chave, 'rotulo': rotulos[chave],
                'atual': numero(i['atual'], 1, sufixo if i['atual'] is not None else ''),
                'anterior': numero(i['anterior'], 1, sufixo if i['anterior'] is not None else ''),
                'tem_atual': i['atual'] is not None, 'tem_anterior': i['anterior'] is not None,
                'variacao': variacao, 'sentido': i['sentido'],
                'serie': [balde(x, sufixo) for x in i['serie']]}
    ant = t['anterior']
    return {'passo': pns.PASSOS[t['passo']],
            'anterior': f"{ant['de'].strftime('%d/%m/%Y')} a {ant['ate'].strftime('%d/%m/%Y')}",
            'itens': [item(chave, i) for chave, i in t['itens'].items()]}


def _acompanhamento_do_atraso(lid):
    """Quem resolve o que está atrasado na operação, a previsão e o próximo
    passo (``facilities.responsavel``: quem está na rota ou o encarregado).
    A linha do painel soma vários itens — a previsão de cada um está na
    lista; aqui vai o motivo e onde ver."""
    from facilities import responsavel
    return responsavel.acompanhamento(
        None, lid, None, 'Abrir os itens atrasados e cobrar o andamento de cada um.',
        motivo_sem_prazo='estes itens já passaram do prazo de cada um',
        acao_sem_prazo='Abra a lista para ver o prazo e o responsável de cada item.')


@api.get('/painel')
@login_required
def api_painel():
    c = pnt.contexto_painel(request.args)
    atrasadas, elogios, faixas = c['atrasadas'], c['elogios'], c['faixas']

    def linha(x):
        lid = x['local'].id
        e = elogios.get(lid)
        atraso = _atraso_do_local(c.get('atraso', {}).get(lid), lid)
        if atraso:
            atraso['acompanhamento'] = _acompanhamento_do_atraso(lid)
        return {
            'local_id': lid, 'local': x['local'].name,
            'nota': (f"{_um(x['nota'])} · {faixas[x['faixa']]}" if x['nota'] is not None
                     else None),
            'faixa': x['faixa'],
            # Sem nota: em andamento (há movimento, nada venceu ainda) ou sem
            # movimento ("Sem dados") — não o mesmo texto para os dois.
            'sem_nota': pns.sem_nota(x, 'no período'),
            'indicadores': [({'pct': f"{_um(i['pct'])}%", 'base': f"{i['bom']} de {i['base']}"}
                             if i['pct'] is not None else None)
                            for i in (x['indicadores'][k] for k in c['indicadores'])],
            # A média de estrelas só de quem TEM avaliação no período: sem
            # nenhuma, ``None`` (a tela escreve "Sem dados", não zero).
            'elogios': {'media': _um(e[0]), 'total': e[1]} if e and e[1] else None,
            # O total atrasado agora (demandas e paradas da rota) e as partes
            # dele, pela conta única (``facilities.atrasos``, teste de
            # estresse 3): o número leva às demandas atrasadas; as paradas,
            # ao "Rotas ao vivo" do local.
            'atrasadas': atrasadas.get(lid) or 0,
            'atrasadas_url': nova(url_for('demandas.painel', local=lid, situacao='atrasada')),
            'atraso': atraso,
        }

    def media(resumo):
        return _um(resumo['media'])
    resumo = c['resumo']
    return _sem_cache({
        'de': c['de'].isoformat(), 'ate': c['ate'].isoformat(),
        'de_br': c['de'].strftime('%d/%m/%Y'), 'ate_br': c['ate'].strftime('%d/%m/%Y'),
        'faixa_critica': c['faixa_critica'], 'faixa_boa': c['faixa_boa'],
        'indicadores': list(c['indicadores'].values()),
        'resumo': {'media': media(resumo),
                   'faixas': [[v, resumo['faixas'][k]] for k, v in faixas.items()],
                   'sem_dado': resumo['sem_dado'],
                   'em_andamento': resumo.get('em_andamento', 0),
                   'base_insuficiente': resumo.get('base_insuficiente', 0)},
        'base_minima': pns.BASE_MINIMA,
        # A evolução no período e contra o período anterior (visão executiva).
        'tendencia': _tendencia(c.get('tendencia'), c['indicadores']),
        # Operações de teste ou de estresse que ficaram fora do painel.
        'de_teste_fora': c.get('de_teste_fora', 0),
        'linhas': [linha(x) for x in c['linhas']],
        'grupos': ([{'cliente': g['cliente'], 'media': media(g['resumo']),
                     'linhas': [linha(x) for x in g['linhas']]} for g in c['grupos']]
                   if c['grupos'] else None),
    })


# ── Prejuízo e causa: os dados ────────────────────────────────────────────

# Quantos lançamentos a tela recebe; a planilha leva todos.
MAXIMO_NA_TELA = 500


def _resumo_do_prejuizo(r):
    return {'total_texto': prj.texto_do_total(r), 'estado': r['estado'],
            'valor': None if r['total'] is None else float(r['total']),
            'informado': reais(r['informado']), 'estimado': reais(r['estimado']),
            'n_informado': r['n_informado'], 'n_estimado': r['n_estimado'],
            'sem_valor': r['sem_valor'], 'faltas': r['faltas'], 'cobertas': r['cobertas'],
            'sem_cobertura': r['sem_cobertura'], 'atrasos': r['atrasos'],
            'presencas': r['presencas'], 'dias_lancados': r['dias_lancados']}


def _url_do_mes(local_id, dia):
    return nova(url_for('equipes.mes', cid=local_id, m=dia.strftime('%Y-%m')))


def _registro_do_prejuizo(x):
    return {'id': x['presenca_id'], 'data': x['data'].strftime('%d/%m/%Y'),
            'local_id': x['local_id'], 'operacao': x['operacao'], 'posto': x['posto'],
            'faltou': x['faltou'], 'cobriu': x['cobriu'], 'causa': x['causa'],
            'causa_rotulo': prj.rotulo_da_causa(x['causa']) if x['causa'] else None,
            'motivo': x['motivo'], 'observacao': x['observacao'],
            'valor_texto': None if x['valor'] is None else reais(x['valor']),
            'origem': x['origem'], 'origem_rotulo': prj.ORIGENS[x['origem']],
            'registrado_por': x['registrado_por'],
            'registrado_em': tempo.fmt(x['registrado_em'], '%d/%m/%Y %H:%M'),
            'url': _url_do_mes(x['local_id'], x['data'])}


def _lacunas(c, pode_cadastrar):
    """Onde falta dado, por que falta e o que fazer."""
    saida = []
    d, material = c['destaque'], c['material']
    sem = c['sem_presenca']
    if sem:
        quais = ', '.join(loc.name for loc in sem[:5])
        if len(sem) > 5:
            quais += f' e mais {len(sem) - 5}'
        saida.append({
            'chave': 'sem_presenca',
            'texto': f"{textos.plural(len(sem), 'operação', 'operações')} sem nenhuma presença "
                     f'lançada no período ({quais}). O custo ali é “Sem dados”, não é zero.',
            'fazer': 'O supervisor lança quem veio, quem faltou e quem cobriu em “Equipe do '
                     'dia”, no aplicativo.'})
    if d['sem_valor']:
        saida.append({
            'chave': 'sem_valor',
            'texto': f"{textos.plural(d['sem_valor'], 'cobertura sem valor', 'coberturas sem valor')}: "
                     'ficaram fora da soma, e o total está incompleto.',
            'fazer': ('Informe o valor de referência de uma cobertura na operação (na tabela '
                      '“Por operação”). A estimativa passa a valer na hora, também para este '
                      'período.' if pode_cadastrar else
                      'Peça à gestão para informar o valor de referência de uma cobertura na '
                      'operação.')})
    if c['sem_causa']:
        saida.append({
            'chave': 'sem_causa',
            'texto': f"{textos.plural(c['sem_causa'], 'cobertura sem causa informada', 'coberturas sem causa informada')} "
                     '(lançadas antes do campo existir, ou sem escolher).',
            'fazer': 'Nos próximos lançamentos, o supervisor escolhe a causa. O motivo escrito '
                     'continua na lista de lançamentos.'})
    if material['sem_preco']:
        saida.append({
            'chave': 'sem_preco',
            'texto': f"{textos.plural(material['sem_preco'], 'saída de material sem preço', 'saídas de material sem preço')}: "
                     'o valor delas não entrou no bloco de material.',
            'fazer': 'Cadastre o preço no catálogo de materiais. Ele vale para os próximos '
                     'lançamentos.'})
    return saida


@api.get('/painel/prejuizo')
@login_required
def api_painel_prejuizo():
    c = pnt.contexto_prejuizo(request.args)
    de, ate = c['de'], c['ate']
    pode_cadastrar = montagem.pode_montar(current_user)
    busca = {'de': de.isoformat(), 'ate': ate.isoformat()}
    for campo in ('contrato', 'local'):
        if c[campo] is not None:
            busca[campo] = c[campo]

    def operacao(x):
        loc = x['local']
        return dict(_resumo_do_prejuizo(x), id=loc.id, operacao=loc.name,
                    referencia=reais(loc.valor_cobertura) if loc.valor_cobertura else None,
                    url_referencia=nova(url_for('centros.centro', cid=loc.id))
                    if pode_cadastrar else None,
                    url_mes=_url_do_mes(loc.id, min(ate, tempo.hoje())))
    material = c['material']
    if not material['saidas']:
        total_do_material = 'Nenhuma saída registrada'
    elif material['total'] is None:
        total_do_material = 'Sem preço cadastrado'
    else:
        total_do_material = reais(material['total'])
    return _sem_cache({
        'de': busca['de'], 'ate': busca['ate'],
        'de_br': de.strftime('%d/%m/%Y'), 'ate_br': ate.strftime('%d/%m/%Y'),
        'contrato': c['contrato'], 'local': c['local'],
        'opcoes': {
            'contratos': [{'id': i, 'nome': n}
                          for i, n in sorted(c['contratos'].items(), key=lambda x: x[1])],
            'operacoes': sorted(({'id': loc.id, 'nome': nomes.hierarquia(loc),
                                  'contrato_id': loc.contrato_id} for loc in c['carteira']),
                                key=lambda x: x['nome'])},
        'de_teste_fora': c['de_teste_fora'],
        'operacoes_no_filtro': len(c['locais']),
        'destaque': _resumo_do_prejuizo(c['destaque']),
        'incompleto': prj.incompleto(c),
        'comparacao': dict(c['comparacao'],
                           periodo=f"{c['ant_de']:%d/%m/%Y} a {c['ant_ate']:%d/%m/%Y}",
                           anterior=_resumo_do_prejuizo(c['anterior'])),
        'passo': c['passo'],
        'serie': [dict(_resumo_do_prejuizo(x), rotulo=x['rotulo']) for x in c['serie']],
        'causas': [{'codigo': g['codigo'], 'rotulo': g['rotulo'], 'coberturas': g['coberturas'],
                    'total_texto': reais(g['total']) if g['total'] is not None
                    else 'Sem valor informado',
                    'valor': None if g['total'] is None else float(g['total']),
                    'informado': reais(g['informado']), 'estimado': reais(g['estimado']),
                    'sem_valor': g['sem_valor'], 'parte': g['parte']} for g in c['causas']],
        'grupos': [{'grupo': g['grupo'], 'resumo': _resumo_do_prejuizo(g['resumo']),
                    'linhas': [operacao(x) for x in g['linhas']]} for g in c['operacoes']],
        'registros': [_registro_do_prejuizo(x) for x in c['registros'][:MAXIMO_NA_TELA]],
        'total_de_registros': len(c['registros']),
        'material': {
            'total_texto': total_do_material, 'saidas': material['saidas'],
            'sem_preco': material['sem_preco'],
            'linhas': [{'id': x['id'], 'data': x['data'].strftime('%d/%m/%Y'),
                        'operacao': x['operacao'], 'material': x['material'],
                        'quantidade': x['quantidade'],
                        'valor_texto': None if x['valor'] is None else reais(x['valor']),
                        'motivo': x['motivo'], 'registrado_por': x['registrado_por'],
                        'url': nova(url_for('materiais.mes', cid=x['local_id'],
                                            m=x['data'].strftime('%Y-%m')))}
                       for x in material['linhas'][:MAXIMO_NA_TELA]]},
        'lacunas': _lacunas(c, pode_cadastrar),
        'planilha': url_for('paineis.baixar_prejuizo', **busca),
    })
