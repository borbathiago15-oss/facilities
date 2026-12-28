"""API das telas novas do portal do cliente e das cobranças vistas pela
equipe (Fase 5 da migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* o portal do cliente: ``/novo/cliente/`` (os locais e a nota do período,
  ``?de=&ate=``), ``/novo/cliente/locais/<id>`` (indicadores, chamados,
  checklists, visitas e os POP/FIT), ``/novo/cliente/chamados/<id>``,
  ``/novo/cliente/relatorios`` e ``/novo/cliente/relatorios/<id>/<AAAA-MM>``
  (o relatório liberado, na versão que o cliente recebeu),
  ``/novo/cliente/cobrancas`` (as duas abas: a cobrança e, com ``?aba=qr``,
  os avisos pelo QR) e ``/novo/cliente/cobrancas/<id>`` (confirmar ou
  reabrir);
* a equipe: ``/novo/cobrancas/`` (as duas abas) e ``/novo/cobrancas/<id>``
  (responder).

Cada página tem a mesma porta da antiga (as checagens moram em
``portal.telas.contexto_*``: só a conta de cliente entra no portal; o local,
o chamado, o relatório e a cobrança de outro cliente dão 404; a equipe vê a
cobrança da carteira). Os dados vêm da MESMA função que monta a tela antiga
e aqui só viram JSON, com as datas, as horas e as notas (``85,3``) já
escritas como a antiga escreve — e só o que a antiga mostra (nada de custo,
comentário interno ou nome de quem é da equipe para o cliente). Os envios
vão para o MESMO caminho da antiga abaixo de ``/api/v1`` e chamam a MESMA
ação (``acao_*``), com o mesmo limite (30 cobranças por hora), o mesmo
recado, a mesma recusa (400) e o endereço de volta já na tela nova. As
fotos, os POP/FIT, o PDF e o Excel continuam servidos pelo servidor (só
links). Sem cópia no aparelho.

A porta do cliente (``facilities/__init__._porta_do_cliente``) deixa a conta
de cliente abrir só estas páginas e estas APIs das telas novas (e o
``/api/v1/eu`` da casca): ``ENDPOINTS_DO_CLIENTE``.
"""
from flask import request, url_for
from flask_login import current_user, login_required

from facilities import de_teste, nomes
from facilities.extensions import db, limiter
from facilities.portal import servico as pts
from facilities.portal import telas as ptl
from facilities.portal.models import ABERTA, FECHADA, RESPONDIDA
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _sem_cache, nova
from facilities.paineis.servico import base_do_indicador
from facilities.telas.relatorios import _um, corpo_do_relatorio, numero


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/cliente/')
@bp.get('/novo/cliente/relatorios')
@bp.get('/novo/cliente/cobrancas')
@login_required
def portal_paginas():
    ptl._so_cliente()
    return _casca()


@bp.get('/novo/cliente/locais/<int:cid>')
@login_required
def portal_local(cid):
    ptl._so_cliente()
    ptl._local(cid)
    return _casca()


@bp.get('/novo/cliente/chamados/<int:chamado_id>')
@login_required
def portal_chamado(chamado_id):
    ptl.contexto_chamado(chamado_id)
    return _casca()


@bp.get('/novo/cliente/relatorios/<int:cid>/<mes>')
@login_required
def portal_relatorio(cid, mes):
    ptl._so_cliente()
    ptl._relatorio_liberado(cid, mes)
    return _casca()


@bp.get('/novo/cliente/cobrancas/<int:cobid>')
@login_required
def portal_cobranca(cobid):
    ptl._so_cliente()
    ptl._cobranca_do_cliente(cobid)
    return _casca()


@bp.get('/novo/cobrancas/')
@login_required
def cobrancas_lista():
    ptl._ve_cobrancas()
    return _casca()


@bp.get('/novo/cobrancas/<int:cobid>')
@login_required
def cobrancas_ver(cobid):
    ptl._ve_cobrancas()
    ptl._cobranca_interna(cobid)
    return _casca()


# ── O que as telas escrevem igual às antigas ──────────────────────────────

def _sem_nota(x):
    """Por que o local está sem nota no período (teste de estresse): em
    andamento (há movimento, nada venceu ainda), sem movimento ou — teste de
    estresse 2 — com base pequena demais para dar nota (a mesma régua do
    painel e do relatório: ``paineis.servico.BASE_MINIMA``)."""
    from facilities.paineis.servico import sem_nota
    return sem_nota(x, 'no período')


def _nota(x, faixas):
    """A macro ``nota`` de ``portal/_nota.html``."""
    if x['nota'] is None:
        return None
    return {'texto': f"{_um(x['nota'])} · {faixas[x['faixa']]}", 'faixa': x['faixa']}


def _situacao_da_cobranca(c, agora):
    """A macro ``situacao_cobranca`` de ``portal/_nota.html``."""
    if c.atrasada(agora):
        classe = 'fc-dem fc-dem-atrasada'
    elif c.status == RESPONDIDA:
        classe = 'text-bg-primary'
    elif c.status == FECHADA:
        classe = 'text-bg-light'
    else:
        classe = 'text-bg-warning'
    # "Atrasada": a mesma palavra da cobrança aberta e da tela da equipe
    # (teste de estresse 3 — a lista do cliente dizia "Prazo vencido").
    return {'classe': classe, 'texto': 'Atrasada' if c.atrasada(agora) else c.status_rotulo}


def _cobranca_na_lista(c, agora, memo=None):
    return {'id': c.id, 'numero': c.numero, 'titulo': c.titulo, 'local': c.local.name,
            'prazo': _hora(c.prazo, '%d/%m/%Y'), 'situacao': _situacao_da_cobranca(c, agora),
            # Quem resolve (a função, sem o nome da equipe), para quando e o
            # que acontece agora — toda cobrança mostra os três.
            'acompanhamento': pts.acompanhamento_da_cobranca_para_o_cliente(c, agora, memo),
            'url': nova(url_for('portal.cobranca', cobid=c.id))}


def _abas(rota):
    """As duas abas e os filtros da situação (``portal/_abas_cobrancas.html``)."""
    return {'cobrancas': nova(url_for(rota)), 'qr': nova(url_for(rota, aba='qr'))}


def _decisao_para_o_cliente(o):
    """``{rotulo, quando, recado}`` da decisão sobre o aviso, ou None."""
    from facilities.rotas import ocorrencias
    d = ocorrencias.para_o_cliente(o)['decisao']
    return d and dict(d, quando=_hora(d['quando'], '%d/%m %H:%M'))


def _avisos(c, rota, interno):
    from datetime import datetime
    situacoes = c['situacoes']
    agora, memo = datetime.utcnow(), {}

    def aviso(o):
        # Onde, do geral para o específico e sem nome repetido
        # (``nomes.onde``: "Armazém 1 · Banheiro 01", não "Banheiro · Banheiro").
        onde = nomes.onde(o.ponto, com_operacao=True)
        x = {'id': o.id, 'status': o.status, 'situacao': situacoes[o.status], 'titulo': o.titulo,
             'onde': onde, 'texto': o.texto or None,
             'quando': _hora(o.criada_em, '%d/%m %H:%M'),
             # O aviso em aberto: quem resolve, para quando e o próximo passo
             # (``None`` no que já teve desfecho).
             'acompanhamento': pts.acompanhamento_do_aviso(o, agora, memo,
                                                           para_o_cliente=not interno),
             # O público mandou foto junto? (a contagem é a do registro)
             'tem_foto': bool(o.foto_key)}
        if interno:
            x.update(atrasada=bool(c['atrasada'](o)),
                     responsavel=o.responsavel.name if o.responsavel else None,
                     # A foto pelo endereço que a equipe já usa (a mesma
                     # checagem de carteira de ``publico.foto_da_ocorrencia``).
                     foto=(url_for('publico.foto_da_ocorrencia', oid=o.id)
                           if o.foto_key else None),
                     url=nova(url_for('rotas.dia', cid=o.client_id,
                                      data=_hora(o.criada_em, '%Y-%m-%d'))))
        else:
            # O cliente vê quando foi resolvido e o que a equipe escreveu; não
            # vê quem ficou com a tarefa (o nome é da equipe).
            # (O aviso encerrado como legado não foi "resolvido": a situação
            # e a anotação dizem o que houve — teste de estresse 2.)
            x.update(resolvido=(_hora(o.resolvida_em, '%d/%m %H:%M')
                                if o.resolvida_em and o.status == 'resolvida' else None),
                     resolucao=o.resolucao or None,
                     # A foto de quem avisou, pelo endereço do portal (a mesma
                     # porta da foto do chamado: só quem é cliente da operação).
                     foto=(url_for('portal.foto_aviso', oid=o.id) if o.foto_key else None),
                     # A decisão de quem resolve e o recado, como quem pediu
                     # também lê na página de acompanhamento (uma regra só).
                     decisao=_decisao_para_o_cliente(o))
        return x
    return {
        'aba': 'qr', 'situacao': c['situacao'],
        'filtros': ([['Todos', nova(url_for(rota, aba='qr')), not c['situacao']]]
                    + [[v, nova(url_for(rota, aba='qr', situacao=k)), c['situacao'] == k]
                       for k, v in situacoes.items()]),
        'avisos': [aviso(o) for o in c['avisos']],
        # A lista vazia diz por quê (o filtro, ou nenhum aviso recebido).
        'vazio': (None if c['avisos'] else pts.avisos_vazios(c['situacao'], situacoes)),
        'abas': _abas(rota),
    }


def _evento(e, autor):
    return {'id': e.id, 'quando': _hora(e.created_at), 'autor': autor(e),
            'tipo': e.tipo_rotulo,
            'prazo': (_hora(e.prazo, '%d/%m/%Y')
                      if e.tipo in ('aberta', 'reaberta') and e.prazo else None),
            'texto': e.texto or None}


# ── Portal do cliente: os dados ───────────────────────────────────────────

@api.get('/cliente/')
@login_required
def api_portal_inicio():
    c = ptl.contexto_inicio()
    de, ate, agora = c['de'], c['ate'], c['agora']
    memo = {}
    return _sem_cache({
        'de': de.isoformat(), 'ate': ate.isoformat(),
        'de_br': de.strftime('%d/%m/%Y'), 'ate_br': ate.strftime('%d/%m/%Y'),
        'cobrancas': [_cobranca_na_lista(x, agora, memo) for x in c['cobrancas']],
        'linhas': [{'id': x['local'].id, 'nome': x['local'].name,
                    # A operação de teste aparece (é do cliente), com o selo.
                    'de_teste': de_teste.ROTULO if de_teste.e_de_teste(x['local']) else None,
                    'nota': _nota(x, c['faixas']),
                    'sem_nota': _sem_nota(x),
                    'abertos': c['abertos'].get(x['local'].id, 0),
                    'avisos_qr': c['avisos'].get(x['local'].id, 0),
                    # Quantos estão atrasados agora (os chamados e as
                    # cobranças do cliente), pela conta única do sistema.
                    'atrasados': (c['atraso'].get(x['local'].id) or {}).get('total', 0),
                    'atrasados_texto': (c['atraso'].get(x['local'].id) or {}).get('texto', ''),
                    'url': nova(url_for('portal.local', cid=x['local'].id, de=de.isoformat(),
                                        ate=ate.isoformat()))} for x in c['linhas']],
        'links': {'cobrancas': nova(url_for('portal.cobrancas'))},
    })


@api.get('/cliente/locais/<int:cid>')
@login_required
def api_portal_local(cid):
    c = ptl.contexto_local(cid)
    loc, nota, agora, quem_fez = c['local'], c['nota'], c['agora'], c['quem_fez']

    def indicador(k, rotulo):
        i = nota['indicadores'][k]
        return {'chave': k, 'rotulo': rotulo,
                'pct': numero(i['pct'], 1, '%'),
                'base': base_do_indicador(k, i, nota.get('movimento'))}

    memo = {}

    def chamado(ch):
        if ch.resolvido_em:
            quando = 'resolvido ' + _hora(ch.resolvido_em, '%d/%m %H:%M')
        elif ch.prazo:
            quando = 'prazo ' + _hora(ch.prazo, '%d/%m %H:%M')
        else:
            quando = 'sem prazo combinado'
        atrasado = ch.atrasado(agora)
        fotos = c['fotos'][ch.id]
        return {'id': ch.id, 'numero': ch.numero, 'titulo': ch.titulo,
                'situacao': 'Atrasado' if atrasado else ch.status_rotulo, 'atrasado': atrasado,
                # A contagem é a das fotos que a lista traz (``fotos_lista``):
                # as mesmas linhas, pelos endereços do portal que já existem.
                'fotos': len(fotos), 'quando': quando,
                'fotos_lista': [_foto_do_chamado(a) for a in fotos],
                # O chamado em aberto: quem resolve, para quando, o que
                # acontece agora (o resolvido já diz quando foi).
                'acompanhamento': (pts.acompanhamento_do_chamado_para_o_cliente(
                    ch, loc, agora, memo) if ch.em_aberto else None),
                'url': nova(url_for('portal.chamado', chamado_id=ch.id))}

    def execucao(ex):
        return {'id': ex.id, 'onde': nomes.onde(ex.ponto),
                'detalhe': nomes.juntar(ex.versao.modelo.nome, _hora(ex.concluida_em),
                                        quem_fez(ex, loc)),
                'nao_conformes': ex.n_nao_conformes or 0,
                'fotos': [{'id': f.id, 'url': url_for('portal.foto_checklist', fid=f.id),
                           'alt': f'Foto {f.momento} do checklist'} for f in ex.fotos]}

    def visita(v):
        return {'id': v.id, 'nome': v.programada.nome,
                'detalhe': nomes.juntar(_hora(v.feita_em), quem_fez(v, loc)),
                'nao_conformes': v.n_nao_conformes or 0,
                'fotos': [{'id': f.id, 'url': url_for('portal.foto_visita', vfid=f.id),
                           'alt': 'Foto da visita de supervisão'} for f in v.fotos]}
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name},
        # Cliente › Contrato › Operação, cada nível com o nome dele.
        'cabecalho': [[r, n] for r, n in nomes.linhas_da_hierarquia(
            *nomes.partes_da_operacao(loc))],
        'de_teste': de_teste.ROTULO if de_teste.e_de_teste(loc) else None,
        'de': c['de'].isoformat(), 'ate': c['ate'].isoformat(),
        'de_br': c['de'].strftime('%d/%m/%Y'), 'ate_br': c['ate'].strftime('%d/%m/%Y'),
        'nota': _nota(nota, c['faixas']),
        'sem_nota': _sem_nota(nota),
        'indicadores': [indicador(k, v) for k, v in c['indicadores'].items()],
        'chamados': [chamado(ch) for ch in c['chamados']],
        'execucoes': [execucao(ex) for ex in c['execucoes']],
        'visitas': [visita(v) for v in c['visitas']],
        # Os POP/FIT continuam servidos pelo servidor (o link de baixar).
        'documentos': [{'id': d.id, 'modelo': d.modelo.nome, 'nome': d.nome,
                        'url': url_for('portal.documento', did=d.id)} for d in c['documentos']],
        'links': {'inicio': nova(url_for('portal.inicio')),
                  'cobrar': nova(url_for('portal.cobrancas', local=loc.id))},
    })


def _foto_do_chamado(a):
    """A foto do chamado pelo endereço do portal (``portal.foto_chamado``: a
    checagem de que o chamado é de uma operação do cliente mora lá)."""
    return {'id': a.id, 'url': url_for('portal.foto_chamado', anexo_id=a.id),
            'alt': 'Foto ' + ('do serviço feito' if a.momento == 'depois' else 'do problema'),
            'legenda': 'Depois' if a.momento == 'depois' else 'Antes'}


@api.get('/cliente/chamados/<int:chamado_id>')
@login_required
def api_portal_chamado(chamado_id):
    from facilities.chamados.servico import onde_do_chamado
    c = ptl.contexto_chamado(chamado_id)
    ch, loc = c['ch'], c['local']
    return _sem_cache({
        'id': ch.id, 'numero': ch.numero, 'titulo': ch.titulo,
        'situacao': 'Atrasado' if ch.atrasado(c['agora']) else ch.status_rotulo,
        # O "Onde?" gravado, sem nome repetido (a regra única, na saída).
        'categoria': ch.categoria_rotulo, 'onde': onde_do_chamado(ch) or None,
        'aberto_em': _hora(ch.aberto_em),
        'prazo': _hora(ch.prazo) if ch.prazo else 'Sem prazo combinado',
        'aguardando': ch.status == 'aguardando',
        'resolvido_em': _hora(ch.resolvido_em) if ch.resolvido_em else None,
        'solucao': ch.solucao or None,
        # Quem resolve (a função), para quando e o que acontece agora.
        'acompanhamento': pts.acompanhamento_do_chamado_para_o_cliente(ch, loc, c['agora']),
        # Só as fotos (o PDF anexado pode ser orçamento: custo).
        'fotos': [_foto_do_chamado(a) for a in c['fotos']],
        'local': {'id': loc.id, 'nome': loc.name},
        'links': {'inicio': nova(url_for('portal.inicio')),
                  'local': nova(url_for('portal.local', cid=loc.id)),
                  'cobrar': nova(url_for('portal.cobrancas', local=loc.id))},
    })


@api.get('/cliente/relatorios')
@login_required
def api_portal_relatorios():
    c = ptl.contexto_relatorios()
    return _sem_cache({'relatorios': [{
        'id': r.id, 'mes': c['nome_do_mes'](r.mes).capitalize(), 'local': r.local.name,
        'url': nova(url_for('portal.relatorio', cid=r.client_id, mes=r.mes.strftime('%Y-%m'))),
        'pdf': url_for('portal.relatorio_arquivo', cid=r.client_id,
                       mes=r.mes.strftime('%Y-%m'), formato='pdf')}
        for r in c['relatorios']]})


@api.get('/cliente/relatorios/<int:cid>/<mes>')
@login_required
def api_portal_relatorio(cid, mes):
    c = ptl.contexto_relatorio(cid, mes)
    d, mes = c['d'], c['mes']
    loc = d['local']
    # Só o corpo que o cliente recebeu (congelado na liberação) e o recado
    # dele: nada da gestão (a escolha das fotos, o "mudou", liberar).
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name}, 'mes': mes,
        'nome_do_mes': d['nome_do_mes'].capitalize(),
        'recado': c['recado'] or '',
        'corpo': corpo_do_relatorio(d, c['fotos'], c['url_da_foto'], c['portal']),
        'links': {'inicio': nova(url_for('portal.relatorios')),
                  'pdf': url_for('portal.relatorio_arquivo', cid=loc.id, mes=mes, formato='pdf'),
                  'xlsx': url_for('portal.relatorio_arquivo', cid=loc.id, mes=mes,
                                  formato='xlsx')},
    })


@api.get('/cliente/cobrancas')
@login_required
def api_portal_cobrancas():
    c = ptl.contexto_cobrancas(request.args)
    if c['aba'] == 'qr':
        return _sem_cache(_avisos(c, 'portal.cobrancas', interno=False))
    agora = c['agora']
    escolhido = c['local_escolhido']
    memo = {}
    return _sem_cache({
        'aba': 'cobrancas',
        'locais': [{'id': x.id, 'nome': x.name} for x in c['locais']],
        'cobrancas': [_cobranca_na_lista(x, agora, memo) for x in c['cobrancas']],
        # A lista vazia diz por quê (e o que fazer).
        'vazio': None if c['cobrancas'] else pts.lista_vazia_do_cliente(c['locais']),
        'minimo': c['minimo'].isoformat(), 'minimo_br': c['minimo'].strftime('%d/%m/%Y'),
        'local_escolhido': escolhido,
        'abrir_aberto': bool(not c['cobrancas'] or escolhido),
        'abas': _abas('portal.cobrancas'),
    })


@api.get('/cliente/cobrancas/<int:cobid>')
@login_required
def api_portal_cobranca(cobid):
    c = ptl.contexto_cobranca(cobid)
    cob = c['cob']
    return _sem_cache({
        'id': cob.id, 'numero': cob.numero, 'titulo': cob.titulo, 'local': cob.local.name,
        'situacao': _situacao_da_cobranca(cob, c['agora']),
        'prazo': _hora(cob.prazo, '%d/%m/%Y'),
        'respondida': c['respondida'], 'aberta': cob.status == ABERTA,
        # Aberta e sem ninguém da equipe ligado à operação para responder: a
        # tela não diz "a coordenação foi avisada" (não foi; o administrador,
        # sim).
        'sem_quem_responda': cob.status == ABERTA and not pts.tem_quem_responda(cob),
        'acompanhamento': pts.acompanhamento_da_cobranca_para_o_cliente(cob, c['agora']),
        'minimo': c['minimo'].isoformat(), 'minimo_br': c['minimo'].strftime('%d/%m/%Y'),
        # O nome de quem é da equipe sai como "Coordenação" (autor_para_o_cliente).
        'eventos': [_evento(e, c['autor']) for e in cob.eventos],
        'links': {'cobrancas': nova(url_for('portal.cobrancas'))},
    })


# ── Portal do cliente: os envios (a mesma ação da tela antiga) ────────────

@api.post('/cliente/cobrancas')
@login_required
@limiter.shared_limit(ptl.LIMITE_DE_COBRANCAS, scope=ptl.ESCOPO_DO_LIMITE_DE_COBRANCAS)
def api_portal_abrir_cobranca():
    return _feito(ptl.acao_abrir_cobranca(_dados()))


@api.post('/cliente/cobrancas/<int:cobid>/<acao>')
@login_required
def api_portal_acao_cobranca(cobid, acao):
    return _feito(ptl.acao_na_cobranca(cobid, acao, _dados()))


# ── A cobrança vista pela equipe ──────────────────────────────────────────

def _situacao_interna(c, agora):
    """O selo da lista da equipe (``portal/interno_lista.html``)."""
    if c.atrasada(agora):
        classe = 'fc-dem fc-dem-atrasada'
    elif c.status == ABERTA:
        classe = 'text-bg-warning'
    else:
        classe = 'text-bg-light'
    return {'classe': classe, 'texto': 'Atrasada' if c.atrasada(agora) else c.status_rotulo}


def _contas_para_a_previa():
    """As contas de cliente que o administrador pode abrir no "Ver como",
    que é só leitura: a mesma regra e o mesmo envio da tela de Pessoas
    (``core/ver_como.py``); aqui é só o atalho."""
    from facilities.cadastros.models import Contratante
    from facilities.core import ver_como
    from facilities.core.models import User
    admin = current_user._get_current_object()
    contas = []
    for u in User.query.filter_by(role=pts.PERFIL_CLIENTE, is_active=True, is_deleted=False):
        if ver_como.pode_ser_vista(admin, u) is None:
            contas.append({'id': u.id, 'nome': u.name,
                           'cliente': db.session.get(Contratante, u.cliente_id).nome,
                           'url': url_for('api_v1.api_ver_como_entrar', uid=u.id)})
    return sorted(contas, key=lambda x: (x['cliente'], x['nome']))


@api.get('/cobrancas/')
@login_required
def api_cobrancas_lista():
    c = ptl.contexto_lista(request.args)
    if c['aba'] == 'qr':
        return _sem_cache(_avisos(c, 'cobrancas.lista', interno=True))
    agora, status = c['agora'], c['status']
    memo = {}
    # Só o administrador: conferir o portal como o cliente vê (prévia).
    previa = ({'previa_do_portal': _contas_para_a_previa()}
              if current_user._effective_role() == 'master' else {})
    return _sem_cache({
        **previa,
        'aba': 'cobrancas', 'status': status,
        # Por que a lista está vazia (filtro, carteira, portal desligado…).
        'vazio': c.get('vazio'),
        'filtros': ([['Todas', nova(url_for('cobrancas.lista')), not status]]
                    + [[v, nova(url_for('cobrancas.lista', status=k)), status == k]
                       for k, v in c['rotulos'].items()]),
        'itens': [{'id': x.id, 'numero': x.numero, 'titulo': x.titulo,
                   'local': x.local.name, 'autor': x.autor.name,
                   'prazo': _hora(x.prazo, '%d/%m/%Y'),
                   'situacao': _situacao_interna(x, agora),
                   # Responsável, previsão e próximo passo de cada cobrança
                   # (``facilities.responsavel``: quem está na rota ou o
                   # encarregado) — e, sem ninguém para responder, o alerta.
                   'acompanhamento': pts.acompanhamento_da_cobranca(x, agora, memo),
                   'sem_quem_responda': (x.status == ABERTA
                                         and not pts.tem_quem_responda(x, memo)),
                   'url': nova(url_for('cobrancas.ver', cobid=x.id))} for x in c['itens']],
        'abas': _abas('cobrancas.lista'),
    })


@api.get('/cobrancas/<int:cobid>')
@login_required
def api_cobrancas_ver(cobid):
    c = ptl.contexto_ver(cobid)
    cob = c['cob']
    return _sem_cache({
        'id': cob.id, 'numero': cob.numero, 'titulo': cob.titulo, 'local': cob.local.name,
        'autor': cob.autor.name,
        'situacao': 'Atrasada' if cob.atrasada(c['agora']) else cob.status_rotulo,
        'prazo': _hora(cob.prazo, '%d/%m/%Y'), 'reaberturas': cob.reaberturas or 0,
        'status': cob.status, 'pode_responder': bool(c['pode_responder']),
        'acompanhamento': pts.acompanhamento_da_cobranca(cob, c['agora']),
        'sem_quem_responda': cob.status == ABERTA and not pts.tem_quem_responda(cob),
        'eventos': [_evento(e, lambda ev: ev.autor.name) for e in cob.eventos],
        'links': {'lista': nova(url_for('cobrancas.lista'))},
    })


@api.post('/cobrancas/<int:cobid>/responder')
@login_required
def api_cobrancas_responder(cobid):
    return _feito(ptl.acao_responder(cobid, _dados()))


# A porta do cliente: o que a conta de cliente abre nas telas novas (as
# páginas e as APIs do portal acima e o ``/eu`` da casca). O resto das
# telas novas continua fechado para ela.
ENDPOINTS_DO_CLIENTE = frozenset(
    {'api_v1.eu'}
    | {f'telas.{n}' for n in ('portal_paginas', 'portal_local', 'portal_chamado',
                              'portal_relatorio', 'portal_cobranca')}
    | {f'api_v1.{n}' for n in ('api_portal_inicio', 'api_portal_local', 'api_portal_chamado',
                               'api_portal_relatorios', 'api_portal_relatorio',
                               'api_portal_cobrancas', 'api_portal_cobranca',
                               'api_portal_abrir_cobranca', 'api_portal_acao_cobranca')})
