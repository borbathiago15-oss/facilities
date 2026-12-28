"""API das telas novas do aplicativo de campo: equipe, materiais e visitas
(Fase 1d da migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``, na moldura
do aplicativo de campo (a navegação embaixo, como ``/novo/app``):

* ``/novo/app/equipe?data=AAAA-MM-DD`` (a equipe do dia: veio, faltou,
  atrasou e a cobertura da falta);
* ``/novo/app/materiais`` (o "Usei material" e o "Está faltando material",
  com os últimos pedidos da pessoa);
* ``/novo/app/visitas`` (as visitas de supervisão esperando a pessoa) e
  ``/novo/app/visitas/<id>`` (o checklist da visita, com as fotos reduzidas
  no aparelho por ``foto-leve.js``; a visita feita, com as respostas).

Cada página tem a mesma porta da antiga (as mesmas checagens, que moram nas
funções ``contexto_app_*`` de ``equipes.telas``, ``materiais.telas`` e
``visitas.telas``) e entrega a casca React. Os dados vêm da MESMA função
que monta a tela antiga e aqui só viram JSON, em ``/api/v1/campo/...``, com
as datas e as horas já escritas como a antiga escreve. Os envios vão para
``POST /api/v1/campo/...`` e chamam a MESMA ação da antiga (``acao_app_*`` e
``acao_fazer``): a resposta é o recado (o ``flash`` da antiga) e o endereço
de volta, já na tela nova; a recusa da regra é 400 com a mesma frase. As
fotos vão no próprio ``FormData``, com os mesmos nomes de campo. A foto da
visita (``/app/visitas/fotos/<id>``) e a do pedido continuam servidas pelo
servidor.

Sem internet, como as antigas: estas telas não têm cópia no aparelho (o
service worker não as guarda) e o envio sem sinal não entra na fila — a
tela diz que precisa de sinal, e o que a pessoa preencheu continua na tela.
"""
from flask import request, url_for
from flask_login import login_required

from facilities import atrasos, nomes
from facilities.equipes import servico as eqs
from facilities.equipes import telas as eqt
from facilities.equipes.models import CAUSAS_DE_COBERTURA
from facilities.materiais import telas as mtt
from facilities.materiais.servico import reais
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _sem_cache, nova
from facilities.telas.campo import _links
from facilities.telas.estreia import url_nova
from facilities.visitas import telas as vst


def _hm(t):
    return t.strftime('%H:%M')


def _numero(valor):
    """O número como a tela escreve: sem casa decimal inútil e com VÍRGULA
    ("0", "8", "1,5") — nunca o ``0.0`` do Python."""
    try:
        texto = f'{float(valor):.6f}'.rstrip('0').rstrip('.')
    except (TypeError, ValueError):
        return str(valor)
    return (texto or '0').replace('.', ',')


def _cortado(texto, maximo):
    """O texto longo cortado COM reticências: quem lê sabe que continua."""
    texto = (texto or '').strip()
    return texto if len(texto) <= maximo else texto[:maximo - 1].rstrip() + '…'


# Como a tela escreve a resposta de um item de checklist (o valor gravado é
# o código: ``nao_conforme``).
_RESPOSTAS = {'sim': 'Sim', 'nao': 'Não', 'conforme': 'Conforme',
              'nao_conforme': 'Não conforme', 'na': 'Não se aplica'}
SEM_RESPOSTA = 'Sem resposta'


def _resposta_em_palavras(valor, tipo=None):
    if valor is None or valor == '' or valor == '—':
        return SEM_RESPOSTA
    if isinstance(valor, bool):
        return 'Sim' if valor else 'Não'
    if isinstance(valor, (int, float)):
        return _numero(valor)
    texto = str(valor)
    if texto in _RESPOSTAS:
        return _RESPOSTAS[texto]
    if tipo == 'numero':
        try:
            return _numero(float(texto.replace(',', '.')))
        except ValueError:
            return texto
    return texto


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/app/equipe')
@login_required
def equipes_app():
    eqt._pode_ver_a_equipe()
    return _casca()


@bp.get('/novo/app/materiais')
@login_required
def materiais_app():
    mtt._pode_usar_app()
    return _casca()


@bp.get('/novo/app/visitas')
@login_required
def visitas_app_lista():
    vst.contexto_app_lista()
    return _casca()


@bp.get('/novo/app/visitas/<int:vid>')
@login_required
def visitas_app_ver(vid):
    vst._visita(vid)
    return _casca()


# ── Equipe ────────────────────────────────────────────────────────────────

def _linha_da_equipe(linha, ve_o_valor):
    e, p = linha['escala'], linha['presenca']
    # O horário com rótulo (teste de estresse 2): "das 06:00 às 14:00".
    # Teste de estresse 4: o funcionário do posto que também está escalado
    # numa rota (pelo login de mesmo nome) aparece UMA vez, e a linha diz a rota.
    na_rota = [r.nome for r in linha.get('tambem_na_rota') or []]
    # A função igual ao nome do posto ("Limpeza · … · Limpeza") não se repete
    # (``nomes.sem_repetir``); o horário e o "também na rota" não são nome de
    # lugar e entram como estão, com o separador único.
    detalhe = nomes.SEPARADOR.join(parte for parte in (
        nomes.juntar(linha['posto_nome']),
        f"das {_hm(linha['inicio'])} às {_hm(linha['fim'])}",
        nomes.sem_repetir(linha['posto_nome'], linha['funcao']),
        'também na rota ' + ', '.join(sorted(set(na_rota))) if na_rota else '') if parte)
    presenca = None
    if p is not None:
        cob = p.cobertura
        presenca = {'id': p.id, 'situacao': p.situacao, 'rotulo': p.situacao_rotulo,
                    'cobertura': None if cob is None else {
                        'funcionario': cob.funcionario.nome, 'motivo': cob.motivo,
                        'causa': cob.causa_rotulo,
                        # O dinheiro só para quem lança a presença.
                        'valor': (reais(cob.custo)
                                  if ve_o_valor and cob.custo is not None else None)}}
    func = linha['funcionario']
    saida = {'escala_id': e.id if e is not None else None,
             'funcionario_id': func.id if func is not None else None,
             'funcionario': linha['nome'], 'detalhe': detalhe, 'presenca': presenca,
             # Uma pessoa = um registro (teste de estresse 4): a mesma pessoa
             # em dois turnos do local vem em linhas seguidas, a segunda com
             # ``continua`` — a tela escreve o nome uma vez só.
             'pessoa': linha.get('pessoa_chave'), 'continua': bool(linha.get('continua'))}
    if e is None:
        # A linha que saiu da rota (teste de estresse): a presença vai pela
        # rota e pelo login de quem está escalado nela.
        pessoa = linha['pessoa']
        saida['da_rota'] = {'rota_id': linha['rota'].id,
                            'user_id': pessoa.id if pessoa is not None else None}
        if pessoa is None:
            # ASG sem acesso próprio: a presença vai pelo cadastro da equipe.
            saida['da_rota']['funcionario_id'] = func.id
    return saida


def _rota_do_dia(r):
    rota = r['rota']
    return {'id': rota.id, 'nome': rota.nome,
            'horario': f'{_hm(rota.hora_inicio)} às {_hm(rota.hora_fim)}',
            'quem': ', '.join(r['pessoas']) or None,
            'total': r['total'], 'feitas': r['feitas'], 'atrasadas': r['atrasadas'],
            'nao_feitas': r['nao_feitas'], 'pendentes': r['pendentes'],
            # O turno que começou ontem e atravessou a meia-noite (o noturno).
            'de_ontem': bool(r.get('de_ontem'))}


def _avisos_do_local(loc, c):
    """Os avisos pelo QR em aberto do local: os dois números de sempre e a
    frase que os explica sem parecer conta em dobro (teste de estresse 4,
    ``atrasos.avisos_em_palavras``). Os fora do prazo são os mesmos que a
    linha "Atrasado agora" já conta — a frase diz, quando a linha os mostra."""
    a = c['avisos'].get(loc.id)
    if not a:
        return a
    no_atraso = (c.get('atraso', {}).get(loc.id) or {}).get('avisos') or 0
    return dict(a, no_prazo=a['abertos'] - a['atrasados'],
                texto=atrasos.avisos_em_palavras(
                    a['abertos'], a['atrasados'],
                    no_atrasado_agora=bool(a['atrasados']) and no_atraso == a['atrasados']))


def _local_da_equipe(loc, c):
    linhas = c['por_local'].get(loc.id, [])
    return {'id': loc.id, 'nome': loc.name,
            'linhas': [_linha_da_equipe(x, c['pode_lancar']) for x in linhas],
            # Quantas PESSOAS estão escaladas no dia (não quantas linhas).
            'pessoas': eqs.pessoas_do_dia(linhas),
            'cobridores': [{'id': chave, 'nome': nome}
                           for chave, nome in c['cobridores'].get(loc.id, [])],
            'rotas': [_rota_do_dia(r) for r in c['rotas'].get(loc.id, [])],
            # Quem é do local e não está na escala do dia: o encarregado sem
            # rota e o contato do cliente (teste de estresse 2).
            'tambem': c['tambem'].get(loc.id, []),
            'avisos': _avisos_do_local(loc, c),
            # O que está atrasado agora no local, pela conta única
            # (``facilities.atrasos``): a mesma do Painel e do Rotas ao vivo.
            'atraso': atrasos.resumo(c.get('atraso', {}).get(loc.id)),
            'url_rotas': (nova(url_for('rotas.dia', cid=loc.id, data=c['dia'].isoformat()))
                          if c['acompanha_rotas'] else None)}


@api.get('/campo/equipe')
@login_required
def api_equipes_app():
    c = eqt.contexto_app_equipe(request.args.get('data'), request.args.get('cliente'))
    cliente = c['cliente']

    def do_dia(data):
        return nova(url_for('equipes.app_equipe', data=data, cliente=cliente))
    clientes = [{'id': cid, 'nome': nome,
                 'locais': [_local_da_equipe(loc, c) for loc in com_algo],
                 'sem_nada': [loc.name for loc in sem_nada]}
                for cid, nome, com_algo, sem_nada in c['clientes']]
    return _sem_cache({
        'dia': c['dia'].strftime('%d/%m/%Y'), 'data': c['dia'].isoformat(),
        'e_hoje': c['dia'] == c['hoje'],
        # O encarregado vê a equipe; quem lança a presença é o supervisor ou
        # a gestão (teste de estresse 2).
        'pode_lancar': c['pode_lancar'],
        'ontem': do_dia(c['ontem']),
        'amanha': do_dia(c['amanha']) if c['amanha'] else None,
        'situacoes': [[k, v] for k, v in c['situacoes'].items()],
        # A lista da causa da falta coberta (opcional no formulário).
        'causas': [[k, v] for k, v in CAUSAS_DE_COBERTURA.items()],
        # A tela única do supervisor, por cliente (teste de estresse).
        'cliente': cliente,
        'filtro': ([{'id': None, 'nome': 'Todos os clientes',
                     'url': nova(url_for('equipes.app_equipe', data=c['dia'].isoformat()))}]
                   + [{'id': cid, 'nome': nome,
                       'url': nova(url_for('equipes.app_equipe', data=c['dia'].isoformat(),
                                           cliente=cid))}
                      for cid, nome in c['todos_os_clientes']]
                   if len(c['todos_os_clientes']) > 1 else []),
        'clientes': clientes,
        'url_avisos': url_nova('campo.inicio'),
        # A lista de antes (só os locais com equipe no dia), para quem já lia.
        'locais': [_local_da_equipe(loc, c) for loc in c['locais']],
        'links': _links(),
    })


@api.post('/campo/equipe/presenca')
@login_required
def api_equipes_app_presenca():
    dados = _dados()
    return _feito(eqt.acao_app_presenca(dados, dados.get('data') or request.args.get('data')))


@api.post('/campo/equipe/presencas/<int:prid>/cobertura')
@login_required
def api_equipes_app_cobertura(prid):
    return _feito(eqt.acao_app_cobertura(prid, _dados()))


# ── Materiais ─────────────────────────────────────────────────────────────

@api.get('/campo/materiais')
@login_required
def api_materiais_app():
    c = mtt.contexto_app()
    return _sem_cache({
        'locais': [{'id': x.id, 'nome': x.name} for x in c['locais']],
        'materiais': [{'id': m.id, 'nome': m.nome, 'unidade': m.unidade} for m in c['materiais']],
        # O título longo é cortado com reticências (antes parava no meio da
        # palavra); a operação e a rota de mesmo nome não se repetem.
        'chamados': [{'id': ch.id,
                      'rotulo': nomes.SEPARADOR.join((ch.numero, _cortado(ch.titulo, 50)))}
                     for ch in c['chamados']],
        'rotas': [{'id': r.id, 'rotulo': nomes.juntar(r.local.name, r.nome)}
                  for r in c['rotas']],
        # No celular compartilhado os pedidos são de várias pessoas: cada um
        # diz de quem é.
        'meus': [{'id': p.id, 'resumo': p.resumo,
                  'detalhe': nomes.SEPARADOR.join(x for x in (
                      p.local.name, _hora(p.criado_em, '%d/%m %H:%M'), p.situacao_rotulo,
                      f'pedido por {p.assumido.nome}' if p.assumido else None) if x)}
                 for p in c['meus']],
        'links': _links(),
    })


@api.post('/campo/materiais/consumo')
@login_required
def api_materiais_app_consumo():
    return _feito(mtt.acao_app_consumo(_dados()))


@api.post('/campo/materiais/pedido')
@login_required
def api_materiais_app_pedido():
    return _feito(mtt.acao_app_pedido(_dados(), request.files))


# ── Visitas de supervisão ─────────────────────────────────────────────────

@api.get('/campo/visitas')
@login_required
def api_visitas_app_lista():
    c = vst.contexto_app_lista()
    hoje = c['hoje']
    return _sem_cache({
        'visitas': [{'id': v.id, 'nome': v.programada.nome, 'local': v.local.name,
                     'ate': v.vencimento.strftime('%d/%m'),
                     # O dia do vencimento, para a tela escrever "hoje",
                     # "ontem" ou a data pela regra única.
                     'ate_dia': v.vencimento.isoformat(),
                     # O selo: "Atrasada" (venceu) ou "Hoje" (vence hoje).
                     'selo': ('atrasada' if v.vencimento < hoje
                              else 'hoje' if v.vencimento == hoje else None),
                     'url': nova(url_for('visitas.ver', vid=v.id))} for v in c['visitas']],
        'links': _links(),
    })


def _item_da_visita(it, textos):
    se = it.get('mostrar_se')
    return {
        'codigo': it['codigo'], 'texto': it['texto'], 'tipo': it['tipo'],
        'obrigatorio': bool(it.get('obrigatorio')),
        # A frase da antiga: Responda só se "<texto da pergunta>" for "<valor>".
        'mostrar_se': ({'codigo': se['codigo'], 'valor': se['valor'],
                        'texto': textos.get(se['codigo'], se['codigo'])} if se else None),
        # O "Aceitável: de 0 até 8" (e "de 1,5 até 3"): o número como se
        # escreve em português, não o ``0.0`` do Python.
        'minimo': None if it.get('minimo') is None else _numero(it['minimo']),
        'maximo': None if it.get('maximo') is None else _numero(it['maximo']),
        'opcoes': list(it.get('opcoes') or []), 'exige_foto': bool(it.get('exige_foto')),
    }


@api.get('/campo/visitas/<int:vid>')
@login_required
def api_visitas_app_ver(vid):
    c = vst.contexto_app_visita(vid)
    v, versao, textos, respostas = c['v'], c['versao'], c['textos'], c['respostas']
    feita = v.status == 'feita'
    return _sem_cache({
        'visita': {
            'id': v.id, 'nome': v.programada.nome, 'local': v.local.name,
            'status': v.status, 'situacao_rotulo': v.situacao_rotulo,
            'ate': v.vencimento.strftime('%d/%m/%Y') if v.status == 'prevista' else None,
            'quem_fez': (v.quem_fez.name if v.quem_fez else '—') if feita else None,
            'feita_em': _hora(v.feita_em) if feita else None,
            'n_nao_conformes': v.n_nao_conformes or 0,
            'chamado': ({'numero': v.chamado.numero, 'status_rotulo': v.chamado.status_rotulo,
                         'url': nova(url_for('chamados.ver', chamado_id=v.chamado.id))}
                        if feita and v.chamado else None),
            'observacao': (v.observacao or '') if feita else '',
            'supervisor': v.supervisor.name if v.supervisor else None,
        },
        'fotos': ([{'id': f.id, 'url': url_for('visitas.foto', vfid=f.id),
                    'alt': f'Foto {f.momento_rotulo.lower()}',
                    'legenda': (textos.get(f.item_codigo, f.momento_rotulo)
                                if f.momento == 'item' else f.momento_rotulo)}
                   for f in v.fotos] if feita else []),
        'respostas': ([{'codigo': it['codigo'], 'texto': it['texto'],
                        'valor': respostas.get(it['codigo'], '—'),
                        # A resposta em palavras: "Não conforme", não o
                        # código ``nao_conforme``; sem resposta, diz isso.
                        'valor_rotulo': _resposta_em_palavras(
                            respostas.get(it['codigo']), it.get('tipo'))}
                       for it in c['itens']]
                      if feita else []),
        'itens': [_item_da_visita(it, textos) for it in c['itens']] if c['pode_fazer'] else [],
        'exige_foto_antes': bool(versao and versao.exige_foto_antes),
        'exige_foto_depois': bool(versao and versao.exige_foto_depois),
        'pode_fazer': c['pode_fazer'],
        'links': _links(),
    })


@api.post('/campo/visitas/<int:vid>')
@login_required
def api_visitas_app_fazer(vid):
    return _feito(vst.acao_fazer(vid, _dados(), request.files))
