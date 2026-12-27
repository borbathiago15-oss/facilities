"""API das telas novas dos relatórios do cliente e do painel (Fase 4c da
migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/relatorios/?mes=AAAA-MM`` (um por local: liberado ou não) e
  ``/novo/relatorios/cliente/<id>/<AAAA-MM>`` (o relatório do mês: os
  números, o recado, a escolha das fotos, liberar e recolher);
* ``/novo/painel?de=&ate=`` (a nota de cada local da carteira e o que está
  atrasado agora).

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

from facilities.paineis import servico as pns
from facilities.paineis import telas as pnt
from facilities.relatorios import cliente as rel
from facilities.relatorios import telas as rlt
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _sem_cache, nova


def numero(v, casas=1, sufixo=''):
    """A macro ``numero`` de ``relatorios/_relatorio.html``: vírgula decimal
    e "—" quando não há valor."""
    if v is None:
        return '—'
    return (f'%.{casas}f' % v).replace('.', ',') + sufixo


def _um(v):
    """O ``'%.1f'|format(v)|replace('.', ',')`` do painel."""
    return ('%.1f' % v).replace('.', ',')


def _como_o_jinja(v):
    """``{{ v if v is not none else '—' }}``: o valor como o Jinja escreve
    (o ``str`` do Python, com ponto decimal)."""
    return '—' if v is None else str(v)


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
                'cliente': loc.contratante.nome if loc.contratante else 'Sem cliente',
                'liberado': liberado,
                'liberado_em': _hora(r.liberado_em, '%d/%m %H:%M') if liberado else None,
                'url': nova(url_for('relatorios.cliente', cid=loc.id, mes=mes))}
    return _sem_cache({
        'mes': mes, 'nome_do_mes': c['nome_do_mes'].capitalize(),
        'em_andamento': c['em_andamento'], 'nome_do_anterior': c['nome_do_anterior'],
        'locais': [local(loc) for loc in c['locais']],
        'links': {'anterior': nova(url_for('relatorios.inicio', mes=c['anterior'])),
                  'seguinte': nova(url_for('relatorios.inicio', mes=c['seguinte']))},
    })


def _variacao(v):
    if v is None:
        return 'sem comparação com o mês anterior'
    if v == 0:
        return 'igual ao mês anterior'
    return f"{'+' if v > 0 else ''}{numero(v)} ponto(s) sobre o mês anterior"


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
    el = d['elogios']
    mov = nota.get('movimento')
    andamento = d.get('andamento')
    return {
        'nota': ({'texto': f"{numero(nota['nota'])} · {d['faixas'][nota['faixa']]}",
                  'faixa': nota['faixa']} if nota['nota'] is not None else None),
        # Sem nota: "sem movimento" só quando não há nada mesmo; com tarefa a
        # vencer, chamado em aberto ou aviso em atendimento, a tela diz isso.
        'sem_nota': notas.sem_nota(nota, 'no mês'),
        'variacao': _variacao(d['variacao']),
        'indicadores': [{'chave': k, 'rotulo': rot,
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
            'lista': [{'numero': x['numero'], 'titulo': x['titulo'], 'categoria': x['categoria'],
                       'aberto_em': _hora(x['aberto_em'], '%d/%m %H:%M'),
                       'resolvido_em': (_hora(x['resolvido_em'], '%d/%m %H:%M')
                                        if x['resolvido_em'] else '—'),
                       'situacao': _situacao_do_chamado(x)} for x in c['lista']],
            'lista_cortada': bool(c['lista_cortada'])},
        'ncs': {'total': d['ncs']['total'], 'corrigidas': d['ncs']['corrigidas'],
                'itens': [[item, vezes] for item, vezes in d['ncs']['itens']]},
        'ocorrencias': {'total': oc['total'], 'resolvidas': oc['resolvidas'],
                        'pct_no_prazo': numero(oc['pct_no_prazo'], 1, '%'),
                        'tempo_medio': numero(oc['tempo_medio_min'], 0, ' min')},
        'visitas': dict(d['visitas']),
        'cobrancas': dict(d['cobrancas']),
        # ``{% if d.elogios %}``: a seção só some quando não há o bloco.
        'elogios': ({'total': el['total'], 'media': numero(el['media'], 1, ''),
                     'comentarios': [{'texto': x['texto'], 'nota': x['nota'],
                                      'estrelas': 'estrelas' if x['nota'] > 1 else 'estrela',
                                      'onde': x['onde'], 'quando': _hora(x['quando'], '%d/%m')}
                                     for x in el['comentarios']],
                     # Teste 360-2: os pedidos de limpeza pelo QR (relatório
                     # liberado antes disto não tem a chave: fica ``None``).
                     'pedidos_limpeza': _pedidos_de_limpeza(el.get('pedidos_limpeza'))}
                    if el else None),
        'fotos': [{'ref': f['ref'], 'legenda': f['legenda'], 'url': url_da_foto(f, portal)}
                  for f in fotos],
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
        'recado': registro.recado if registro and registro.recado else '',
        'pode_gerir': pode_gerir, 'mes_fechado': c['mes_fechado'],
        'mudou': [[o_que, _como_o_jinja(antes), _como_o_jinja(agora)]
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
    from facilities.rotas import sla
    return {'recebidos': x['recebidos'], 'resolvidos': x['resolvidos'],
            'no_prazo': x['no_prazo'], 'fora_do_prazo': x['fora_do_prazo'],
            'estourados': x['estourados'], 'em_aberto_no_prazo': x['em_aberto_no_prazo'],
            'sem_prazo': x['sem_prazo'], 'medidos': x['medidos'],
            # Teste de estresse 3: as parcelas que faltavam na tela para a
            # conta fechar — o legado e, dos sem prazo, quantos ainda esperam
            # alguém — e a conta por extenso.
            'sem_prazo_em_aberto': x['sem_prazo_em_aberto'], 'legado': x['legado'],
            'fora_do_cumprimento': x['fora_do_cumprimento'],
            'fechamento': sla.fechamento(x),
            'pct': numero(x['pct'], 1, '%'),
            'faixa': pns.faixa(x['pct']),
            'tempo_medio': numero(x['tempo_medio_min'], 0, ' min')}


@api.get('/relatorios/sla')
@login_required
def api_relatorios_sla():
    from facilities.rotas import sla
    c = rlt.contexto_sla(request.args)
    de, ate = c['de'], c['ate']
    busca = {'de': de.isoformat(), 'ate': ate.isoformat()}
    return _sem_cache({
        'de': busca['de'], 'ate': busca['ate'],
        'de_br': de.strftime('%d/%m/%Y'), 'ate_br': ate.strftime('%d/%m/%Y'),
        'total': _conta_do_sla(c['total']),
        'clientes': [{
            'cliente_id': cli['cliente_id'], 'cliente': cli['cliente'],
            'total': _conta_do_sla(cli['total']),
            'categorias': [dict(_conta_do_sla(cat), tipo=cat['tipo'], rotulo=cat['rotulo'],
                                sla=sla.em_palavras(cat['sla_min']),
                                origem=sla.ROTULO_DA_ORIGEM[cat['origem']])
                           for cat in cli['categorias']],
            # O SLA de cada categoria para o cliente (todas, com ou sem aviso).
            'sla': [{'tipo': x['tipo'], 'rotulo': x['rotulo'],
                     'prazo': sla.em_palavras(x['minutos']),
                     'origem': sla.ROTULO_DA_ORIGEM[x['origem']]} for x in cli['sla']],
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


@api.get('/painel')
@login_required
def api_painel():
    c = pnt.contexto_painel(request.args)
    atrasadas, elogios, faixas = c['atrasadas'], c['elogios'], c['faixas']

    def linha(x):
        lid = x['local'].id
        e = elogios.get(lid)
        return {
            'local_id': lid, 'local': x['local'].name,
            'nota': (f"{_um(x['nota'])} · {faixas[x['faixa']]}" if x['nota'] is not None
                     else None),
            'faixa': x['faixa'],
            # Sem nota: em andamento (há movimento, nada venceu ainda) ou sem
            # movimento — não o mesmo "sem dado" para os dois.
            'sem_nota': pns.sem_nota(x, 'no período'),
            'indicadores': [({'pct': f"{_um(i['pct'])}%", 'base': f"{i['bom']} de {i['base']}"}
                             if i['pct'] is not None else None)
                            for i in (x['indicadores'][k] for k in c['indicadores'])],
            'elogios': {'media': _um(e[0]), 'total': e[1]} if e else None,
            # O total atrasado agora (demandas e paradas da rota) e as partes
            # dele, pela conta única (``facilities.atrasos``, teste de
            # estresse 3): o número leva às demandas atrasadas; as paradas,
            # ao "Rotas ao vivo" do local.
            'atrasadas': atrasadas.get(lid) or 0,
            'atrasadas_url': nova(url_for('demandas.painel', local=lid, situacao='atrasada')),
            'atraso': _atraso_do_local(c.get('atraso', {}).get(lid), lid),
        }

    def media(resumo):
        return _um(resumo['media']) if resumo['media'] is not None else '—'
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
        'linhas': [linha(x) for x in c['linhas']],
        'grupos': ([{'cliente': g['cliente'], 'media': media(g['resumo']),
                     'linhas': [linha(x) for x in g['linhas']]} for g in c['grupos']]
                   if c['grupos'] else None),
    })
