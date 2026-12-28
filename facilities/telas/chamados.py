"""API das telas novas dos chamados, do painel de demandas e da preventiva
(Fase 4a da migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/chamados/`` (a lista: os números do topo, os filtros e as abas),
  ``/novo/chamados/novo`` (abrir, com as fotos) e ``/novo/chamados/<id>`` (o
  chamado: as ações, o histórico, as fotos e o material usado);
* ``/novo/demandas/`` (tudo que espera alguém, numa fila só);
* ``/novo/preventiva/locais/<id>`` (os planos preventivos do local).

Cada página tem a mesma porta da antiga (os mesmos decoradores e as mesmas
checagens, que moram nas funções ``contexto_*``) e entrega a casca React. Os
dados vêm da MESMA função que monta a tela antiga (``chamados.rotas``,
``demandas`` e ``preventiva.telas``) e aqui só viram JSON, em
``/api/v1/...``, com as horas, as datas e os números já escritos como a tela
antiga escreve. Os envios vão para o MESMO caminho da antiga abaixo de
``/api/v1`` e chamam a MESMA ação (``acao_*``): a resposta é o recado e o
endereço de volta, já na tela nova; a recusa da regra é 400 com a mesma
frase. As fotos do chamado vão no próprio ``FormData``; o arquivo (a foto, o
PDF) continua servido pelo servidor (``/chamados/anexos/<id>``). O "Material
usado" do chamado chama a mesma ação do formulário antigo
(``materiais.telas.acao_consumo``). Sem cópia no aparelho (gestão).
"""
from datetime import datetime

from flask import abort, current_app, flash, request, url_for
from flask_login import current_user, login_required

from facilities import de_teste, nomes
from facilities import demandas as dem
from facilities.chamados import rotas as chr_
from facilities.core.acesso import allowed_client_ids_or_none, module_required
from facilities.preventiva import telas as prv
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _sem_cache, nova
from facilities.telas.estreia import url_nova
from facilities.textos import SEM_DADOS, plural

MODULO = chr_.MODULO

# O que a trilha do chamado escreve depois do nome de quem fez (o
# ``ROTULO_EVENTO`` de templates/chamados/ver.html).
ROTULO_EVENTO = {
    'aberto': 'abriu o chamado', 'atribuido': 'atribuiu', 'prioridade': 'mudou a prioridade',
    'iniciado': 'iniciou o atendimento', 'aguardando': 'pôs em espera',
    'retomado': 'retomou o atendimento', 'resolvido': 'resolveu',
    'fechado': 'confirmou a solução', 'reaberto': 'reabriu', 'cancelado': 'cancelou',
    'comentario': 'comentou', 'lembrete': 'enviou o lembrete de conferir e confirmar',
    # Teste 360 (27/12/2026): a atribuição automática da abertura e o chamado
    # que nasceu sem responsável (o autor é o "Sistema").
    'atribuido_auto': 'escolheu o responsável', 'sem_responsavel': 'não achou responsável',
    # A preventiva que passou do prazo e escalou sozinha.
    'preventiva_vencida': 'avisou que a ordem venceu',
}


def _pares(d):
    return [[k, v] for k, v in d.items()]


def _pode_rodar_a_rotina():
    """O "Rodar a rotina agora" é de quem abre ordem e visita na hora: a
    gestão e a supervisão (a Diretoria só consulta)."""
    return current_user.e_gestao() or current_user._effective_role() == 'supervisor'


def rotina_para_a_tela(r):
    """A situação da rotina automática (``rotas.servico.situacao_da_rotina``)
    como a tela escreve: a hora da última passada em Brasília, quem a chamou,
    o que gerou e — se alguma etapa falhou — o erro (teste 360-2)."""
    from facilities.rotas.servico import ORIGENS_DA_ROTINA
    erro = (r.get('erro') or '').strip()
    return {'a_cada_min': r['a_cada_min'], 'parada': r['parada'],
            'ultima': _hora(r['ultima'], '%d/%m/%Y às %H:%M'),
            'origem': ORIGENS_DA_ROTINA.get(r.get('origem')),
            'ok': r.get('ok'),
            # O erro é da etapa ("preventivas: ValueError: …"): cabe na tela.
            'erro': (erro[:600] + ('…' if len(erro) > 600 else '')) if erro else None,
            'tarefas_geradas': r.get('tarefas_geradas') or 0,
            'pode_rodar': _pode_rodar_a_rotina(),
            # Quem cuida de alguns locais roda só neles (o botão diz).
            'so_os_seus': allowed_client_ids_or_none() is not None,
            'rodar': url_for('api_v1.api_rotina_rodar')}


@api.post('/rotina/rodar')
@login_required
def api_rotina_rodar():
    """O "Rodar a rotina agora" (teste 360-2): gera as tarefas de rota do dia
    e abre as ordens preventivas e as visitas da data, na hora. Não duplica
    nada (a geração é a de sempre).

    Quem vê TODOS os locais (o administrador, o gestor regional) roda a
    rodada inteira do agendador, que fica no registro com a origem "tela".
    Quem cuida de ALGUNS locais roda só neles: ninguém mexe, por este botão,
    em local que não é seu — a regra de isolamento de sempre."""
    from facilities.extensions import db
    from facilities.rotas import servico as rotina
    if not _pode_rodar_a_rotina():
        abort(403, 'Rodar a rotina agora é da gestão e da supervisão.')
    # Só volta para uma tela do próprio sistema (nunca para fora).
    volta = _dados().get('volta')
    volta = volta.strip() if isinstance(volta, str) else ''
    destino = volta if volta.startswith('/novo/') and '//' not in volta else url_nova('core.inicio')
    permitidos = allowed_client_ids_or_none()
    try:
        if permitidos is None:
            reg = rotina.rodar(origem='tela')
            feito = reg
            resumo = rotina.resumo_da_rodada(reg) if reg is not None else ''
            ok = bool(reg.ok) if reg is not None else False
            erro = (reg.erro or '').strip() if reg is not None else ''
        else:
            feito = rotina.rodar_nos_locais(permitidos)
            resumo = rotina.resumo_dos_locais(feito) if feito is not None else ''
            ok = feito is not None and not feito['erros']
            erro = '\n'.join(feito['erros']) if feito is not None else ''
        if feito is None:
            db.session.rollback()
            flash('Outra rodada da rotina já estava em andamento. Espere um minuto e '
                  'recarregue a tela.', 'info')
            return _feito(destino)
        db.session.commit()
    except Exception:                    # noqa: BLE001 — a tela precisa da frase
        db.session.rollback()
        current_app.logger.exception('rotina: o "Rodar agora" da tela falhou')
        flash('A rotina não rodou: o servidor encontrou um erro ao executar. Tente de novo '
              'em um minuto; se continuar, avise o administrador do sistema.', 'danger')
        return _feito(destino)
    onde = '' if permitidos is None else ' nos seus locais'
    if ok:
        flash(f'Rotina executada agora{onde}: {resumo}.', 'success')
    else:
        flash(f'A rotina rodou{onde}, mas uma etapa falhou — o resto valeu ({resumo}). '
              f'Erro: {erro[:400]}', 'warning')
    return _feito(destino)


def _filtro(nome, *args):
    return current_app.jinja_env.filters[nome](*args)


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/chamados/')
@login_required
@module_required(MODULO)
def chamados_lista():
    chr_.contexto_index(request.args)
    return _casca()


@bp.get('/novo/chamados/novo')
@login_required
@module_required(MODULO)
def chamados_novo():
    chr_.contexto_novo(request.args)
    return _casca()


@bp.get('/novo/chamados/<int:chamado_id>')
@login_required
@module_required(MODULO)
def chamados_ver(chamado_id):
    chr_._chamado_autorizado(chamado_id)
    return _casca()


@bp.get('/novo/demandas/')
@login_required
def demandas_painel():
    dem.exigir_acesso()
    return _casca()


@bp.get('/novo/preventiva/locais/<int:cid>')
@login_required
def preventiva_local(cid):
    prv._local(cid)
    return _casca()


# ── Os selos do chamado (templates/chamados/_selo.html) ───────────────────

def selo_do_prazo(ch, agora):
    """O selo do prazo, com o texto que a tela antiga escreve (``selo.prazo``).

    Em "Aguardando" o relógio do prazo está parado (D8): o selo diz isso, e
    não "atrasado há" nem "vence em" — como a borda vermelha da lista e os
    contadores (``Chamado.atrasado``). O chamado em aberto SEM prazo ganha o
    selo "sem prazo" (o detalhe diz o motivo e o que fazer): antes não
    aparecia nada, e não dava para saber se faltava o prazo ou a tela."""
    if ch.status in ('fechado', 'cancelado'):
        return None
    if ch.status == 'resolvido':
        return {'tipo': 'ok', 'perto': False,
                'texto': 'resolvido ' + _filtro('hora_local', ch.resolvido_em, '%d/%m %H:%M')}
    if not ch.prazo:
        return {'tipo': 'sem_prazo', 'perto': False, 'texto': 'sem prazo'}
    if ch.status == 'aguardando':
        return {'tipo': 'parado', 'perto': False, 'texto': 'prazo parado'}
    if agora > ch.prazo:
        # A ordem preventiva diz "Vencida há N dias" (na lista e no detalhe).
        vencida = prv.servico.vencida_ha(ch, agora)
        if vencida:
            return {'tipo': 'atrasado', 'perto': False, 'texto': vencida}
        h = int((agora - ch.prazo).total_seconds() // 3600)
        if h < 24:
            quanto = f"{h if h > 0 else 'menos de 1'}h"
        else:
            quanto = plural(h // 24, 'dia', 'dias')
        return {'tipo': 'atrasado', 'perto': False, 'texto': f'atrasado há {quanto}'}
    h = int((ch.prazo - agora).total_seconds() // 3600)
    if h < 24:
        quando = f"em {h if h > 0 else 'menos de 1'}h"
    else:
        quando = _filtro('hora_local', ch.prazo, '%d/%m %H:%M')
    return {'tipo': 'vence', 'perto': h < 4, 'texto': f'vence {quando}'}


def _resumo(ch, agora, memo=None):
    """O chamado como a lista e o detalhe escrevem. As chaves antigas ficam
    (``contrato``, ``area``, ``local``, ``responsavel``); as novas trazem o
    que a tela escreve sem montar nada à mão:

    * ``operacao`` — Cliente · Contrato · Operação, sem repetir nome;
    * ``onde`` — o "Onde?" gravado, passado pela regra única na saída;
    * ``linha`` — a linha de baixo da lista (operação, área, onde, categoria);
    * ``fila``/``fila_rotulo`` e ``sem_responsavel`` — o chamado em aberto
      sem ninguém que possa atender, e em que fila ele espera;
    * ``responsavel_inativo`` — o nome gravado que não pode mais atender;
    * ``acompanhamento`` — responsável, previsão e próximo passo (N6);
    * ``de_teste`` — a operação é de teste (fora dos indicadores)."""
    servico = chr_.servico
    fila, fila_rotulo = servico.fila_de(ch)
    acomp = servico.acompanhamento_do_chamado(ch, agora, memo)
    sem_dono = servico.sem_responsavel(ch)
    onde = servico.onde_do_chamado(ch)
    area = ch.area.nome if ch.area else None
    operacao = nomes.hierarquia(ch.contrato)
    return {
        'id': ch.id, 'numero': ch.numero, 'titulo': ch.titulo,
        'prioridade': ch.prioridade, 'prioridade_rotulo': ch.prioridade_rotulo,
        'status': ch.status, 'status_rotulo': ch.status_rotulo,
        'prazo_selo': selo_do_prazo(ch, agora), 'atrasado': ch.atrasado(agora),
        'contrato': ch.contrato.name, 'area': area,
        'local': ch.local or '', 'categoria_rotulo': ch.categoria_rotulo,
        'responsavel': ch.responsavel.name if ch.responsavel else None,
        'operacao': operacao, 'onde': onde,
        'linha': nomes.juntar(operacao, area, onde, ch.categoria_rotulo),
        'fila': fila, 'fila_rotulo': fila_rotulo, 'sem_responsavel': sem_dono,
        'responsavel_inativo': (ch.responsavel.name
                                if sem_dono and ch.responsavel is not None else None),
        'acompanhamento': acomp,
        'de_teste': de_teste.ROTULO if de_teste.e_de_teste(ch.contrato) else None,
    }


def numeros_escritos(n):
    """Os números do topo, escritos como a tela antiga escreve. O que não
    tem base (nenhum chamado resolvido COM prazo no período; nenhum resolvido)
    sai "Sem dados" — nunca "—", que não diz se faltou dado ou se a tela
    falhou, nem 0%, que é uma medida."""
    pct = n['pct_no_prazo']
    horas = n['horas_medias']
    if horas is None:
        tempo_medio = SEM_DADOS
    elif horas < 1:
        tempo_medio = 'menos de 1h'
    elif horas < 48:
        tempo_medio = '%.0fh' % horas
    else:
        tempo_medio = ('%.1f' % (horas / 24)).replace('.', ',') + ' dias'
    sem_prazo = n.get('resolvidos_sem_prazo') or 0
    de_teste_abertos = n.get('de_teste_em_aberto') or 0
    return {
        'em_aberto': n['em_aberto'], 'atrasados': n['atrasados'],
        'aguardando_confirmacao': n['aguardando_confirmacao'], 'dias': n['dias'],
        'pct_no_prazo': SEM_DADOS if pct is None else ('%.1f' % pct).replace('.', ',') + '%',
        'tempo_medio': tempo_medio,
        'sem_responsavel': n.get('sem_responsavel', 0),
        # De onde sai o percentual: só o resolvido que TINHA prazo é medido.
        'base_no_prazo': (
            (plural(n.get('resolvidos_com_prazo') or 0, 'chamado resolvido com prazo',
                    'chamados resolvidos com prazo',
                    'nenhum chamado resolvido com prazo no período')
             + (f"; {plural(sem_prazo, 'resolvido sem prazo fica', 'resolvidos sem prazo ficam')}"
                ' fora da conta' if sem_prazo else ''))),
        # N5: o que ficou fora dos números por ser de operação de teste.
        'de_teste': (f"{plural(de_teste_abertos, 'chamado em aberto', 'chamados em aberto')} de "
                     'operações de teste não entram nestes números (aparecem na lista com o '
                     f'selo "{de_teste.ROTULO}").' if de_teste_abertos else None),
    }


# ── Chamados: os dados ────────────────────────────────────────────────────

@api.get('/chamados/')
@login_required
@module_required(MODULO)
def api_chamados_lista():
    c = chr_.contexto_index(request.args)
    agora = c['agora']
    memo = {}
    return _sem_cache({
        'chamados': [_resumo(ch, agora, memo) for ch in c['chamados']],
        'cortada': c['cortada'], 'por_pagina': c['por_pagina'],
        'contratos': [_operacao(x) for x in c['contratos']],
        'client_id': c['client_id'], 'visao': c['visao'], 'visoes': _pares(c['visoes']),
        'prioridade': c['prioridade'], 'categoria': c['categoria'],
        'prioridades': _pares(c['prioridades']), 'categorias': _pares(c['categorias']),
        # Teste de estresse 2: o cartão "em aberto" conta só CHAMADOS; os
        # avisos do público pelo QR em aberto ganham o cartão deles (o número
        # não depende da visão nem dos filtros da lista, como os outros).
        'numeros': {**numeros_escritos(c['numeros']),
                    **avisos_do_qr_em_numeros(c['contratos'], c['client_id'], agora)},
        'pode_abrir': c['pode_abrir'],
        'avisos_do_qr': ([] if c['prioridade'] or c['categoria'] else
                         avisos_do_qr(c['contratos'], c['client_id'], agora, c['visao'])),
    })


def _operacao(x):
    """Uma operação nas listas de escolha: o nome dela e, em ``rotulo``, com
    o cliente e o contrato na frente (Cliente · Contrato · Operação)."""
    return {'id': x.id, 'nome': x.name, 'rotulo': nomes.hierarquia(x)}


def avisos_do_qr_em_numeros(contratos, client_id, agora):
    """Quantos avisos do público pelo QR estão em aberto nos locais de quem
    olha (ou no local do filtro) e quantos passaram do prazo — o cartão do
    topo de Chamados."""
    from facilities.rotas import ocorrencias
    ids = [client_id] if client_id else [x.id for x in contratos]
    abertos = ocorrencias.abertas(ids)
    return {'avisos_qr': len(abertos),
            'avisos_qr_atrasados': sum(1 for o in abertos if ocorrencias.atrasada(o, agora))}


def avisos_do_qr(contratos, client_id, agora, visao='abertos'):
    """Os avisos do público pelo QR EM ABERTO nos locais de quem olha (ou só
    no local do filtro), para a lista de Chamados (teste de estresse): o
    aviso do QR é uma demanda como o chamado, e quem procurava em Chamados
    não achava — ele só aparecia no dia da rota e no aplicativo do campo.

    O aviso continua sendo atendido onde sempre foi (o link leva lá): não
    vira um chamado paralelo, para não contar duas vezes nos indicadores.
    Segue a visão da lista: "Atrasados" = só os que passaram do prazo; "Meus"
    = os que estão com quem olha; "Para confirmar" não tem aviso (ele não
    pede confirmação). Com filtro de prioridade ou categoria a lista é só de
    chamados (o aviso não tem nem uma nem outra)."""
    if visao == 'confirmar':
        return []
    from facilities import responsavel, tempo
    from facilities.campo.rotas import PERFIS_DO_CAMPO
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import SITUACOES_OCORRENCIA
    ids = [client_id] if client_id else [x.id for x in contratos]
    do_campo = current_user._effective_role() in PERFIS_DO_CAMPO
    saida = []
    for o in ocorrencias.abertas(ids):
        ponto = o.ponto
        dono = o.quem_atendeu or o.responsavel
        if visao == 'atrasados' and not ocorrencias.atrasada(o, agora):
            continue
        if visao == 'meus' and current_user.id not in (o.atendida_por, o.responsavel_id):
            continue
        saida.append({
            'id': o.id, 'titulo': o.titulo,
            'onde': nomes.onde(ponto, com_operacao=True),
            'situacao': SITUACOES_OCORRENCIA[o.status],
            'quando': tempo.fmt(o.criada_em, '%d/%m %H:%M'),
            'prazo': tempo.fmt(o.prazo, '%d/%m %H:%M') if o.prazo else None,
            'atrasada': ocorrencias.atrasada(o, agora),
            'responsavel': dono.name if dono else None,
            # N6: responsável (a regra do dono), previsão e próximo passo.
            'acompanhamento': responsavel.acompanhamento(
                dono, o.client_id, o.prazo,
                'Atender no ponto e marcar o aviso como resolvido.', ponto=ponto,
                agora_utc=agora,
                motivo_sem_prazo='este tipo de aviso está sem prazo de atendimento para o cliente',
                acao_sem_prazo='Defina o prazo em Cadastros › Clientes › Prazos, ou dê prazo e '
                               'responsável aos avisos sem prazo em Demandas.'),
            # O encarregado e o técnico atendem pelo aplicativo, no ponto; a
            # gestão e a supervisão, pela tela do dia do local.
            'url': nova(f'/app/turno?ponto={ponto.codigo_qr}' if do_campo
                        else f'/rotas/locais/{o.client_id}/dia'),
        })
    saida.sort(key=lambda a: (not a['atrasada'], a['prazo'] is None, a['id']))
    return saida


@api.get('/chamados/novo')
@login_required
@module_required(MODULO)
def api_chamados_novo():
    c = chr_.contexto_novo(request.args)
    return _sem_cache({
        'contratos': [_operacao(x) for x in c['contratos']],
        'areas': {str(k): v for k, v in c['areas'].items()},
        'client_id': c['client_id'],
        'avisados': _avisados(c['avisados']) if c['avisados'] else None,
        'prioridades': _pares(c['prioridades']), 'categorias': _pares(c['categorias']),
        # A fila de atendimento (obrigatória quando a operação não tem quem
        # receba o chamado sozinho) e a que cada categoria sugere.
        'filas': _pares(c['filas']), 'fila_da_categoria': c['fila_da_categoria'],
    })


def _avisados(c):
    """O que a tela mostra ANTES de salvar um chamado numa operação: quem
    será avisado (os nomes e o perfil; sem ninguém, se é porque só quem está
    abrindo cuida dela), quem será o RESPONSÁVEL AUTOMÁTICO e por qual regra
    — ou que não haverá, com o motivo (aí a fila é obrigatória) — e a régua
    de prazo que vale nesta operação, com a origem."""
    quem = c['responsavel']
    return {'client_id': c['client_id'],
            'pessoas': [{'nome': u.name, 'perfil': u.perfil_rotulo} for u in c['pessoas']
                        if u.id != quem.user_id],
            'so_voce': bool(c['autor_cuida']) and not c['pessoas'],
            'responsavel': {**quem.para_tela(), 'e_voce': quem.user_id == current_user.id},
            'regua': c['regua']}


@api.get('/chamados/avisados')
@login_required
@module_required(MODULO)
def api_chamados_avisados():
    return _sem_cache(_avisados(chr_.contexto_avisados(request.args)))


def _pausa(seg):
    """Quanto o chamado ficou parado, como a tela escreve. Menos de um
    minuto não vira "0 h 0 min"."""
    horas, minutos = seg // 3600, (seg % 3600) // 60
    if not horas and not minutos:
        quanto = 'menos de 1 min'
    elif not horas:
        quanto = f'{minutos} min'
    else:
        quanto = f'{horas} h' + (f' {minutos} min' if minutos else '')
    return f'{quanto} aguardando (somado ao prazo)'


@api.get('/chamados/<int:chamado_id>')
@login_required
@module_required(MODULO)
def api_chamados_ver(chamado_id):
    from facilities.materiais import servico as materiais
    from facilities.materiais.models import fmt_qtd
    c = chr_.contexto_ver(chamado_id)
    ch, agora, ve_custo = c['ch'], c['agora'], c['ve_custo']

    def consumo(x):
        mov = x.movimento
        return {'quantidade': fmt_qtd(-mov.quantidade), 'unidade': mov.material.unidade,
                'material': mov.material.nome, 'pessoa': mov.pessoa.name,
                'quando': _hora(mov.criado_em, '%d/%m %H:%M'),
                'valor': ((materiais.reais(mov.valor) if mov.valor is not None else 'sem preço')
                          if ve_custo else None)}
    return _sem_cache({
        'chamado': {
            **_resumo(ch, agora),
            'client_id': ch.client_id,
            'solicitante': ch.solicitante.name, 'aberto_em': _hora(ch.aberto_em),
            'responsavel_id': ch.responsavel_id,
            # Sem prazo: a tela diz "Sem prazo", e ``acompanhamento.previsao``
            # traz o motivo e o que fazer (nunca um "—" mudo).
            'prazo': _hora(ch.prazo) if ch.prazo else 'Sem prazo',
            'origem': ch.origem,
            'visita': (nova(url_for('visitas.ver', vid=ch.origem_id))
                       if ch.origem == 'visita' else None),
            'pausa': _pausa(ch.pausa_total_seg) if ch.pausa_total_seg else None,
            'descricao': ch.descricao or '', 'motivo_espera': ch.motivo_espera or '',
            'solucao': ch.solucao or '',
            # Teste 360-2: por que este chamado só se conclui com a foto do
            # serviço feito (a regra do cliente, por tipo ou por área) — ou
            # ``None``: foto opcional.
            'foto_de_conclusao': chr_.servico.foto_de_conclusao_exigida(ch),
        },
        'acoes': c['acoes'],
        'tecnicos': [{'id': t.id, 'nome': t.name, 'perfil': t.perfil_rotulo}
                     for t in c['tecnicos']],
        # N9: sem ninguém para receber o chamado, a tela bloqueia a troca e
        # diz por quê — a mesma frase da recusa do servidor.
        'sem_tecnicos': (chr_.servico.MSG_NINGUEM_PARA_ATRIBUIR
                         if 'atribuir' in c['acoes'] and not c['tecnicos'] else None),
        'prioridades': _pares(c['prioridades']),
        'eventos': [{'tipo': e.tipo, 'autor': e.autor.name if e.autor else 'Sistema',
                     'rotulo': ROTULO_EVENTO.get(e.tipo, e.tipo), 'quando': _hora(e.created_at),
                     'texto': e.texto or ''} for e in ch.eventos],
        'anexos': [{'id': a.id, 'nome': a.nome, 'momento': a.momento,
                    'imagem': (a.mime or '').startswith('image/'),
                    'url': url_for('chamados.baixar_anexo', anexo_id=a.id)} for a in ch.anexos],
        'pode_anexar': c['pode_anexar'],
        'consumos': [consumo(x) for x in c['consumos']],
        've_custo': ve_custo,
        'materiais': [{'id': m.id, 'nome': m.nome, 'unidade': m.unidade} for m in c['materiais']],
    })


# ── Chamados: os envios (a mesma ação das telas antigas) ──────────────────

@api.post('/chamados/')
@login_required
@module_required(MODULO)
def api_chamados_criar():
    return _feito(chr_.acao_criar(_dados(), request.files))


@api.post('/chamados/<int:chamado_id>/acao')
@login_required
@module_required(MODULO)
def api_chamados_acao(chamado_id):
    return _feito(chr_.acao_executar(chamado_id, _dados(), request.files))


@api.post('/chamados/<int:chamado_id>/anexos')
@login_required
@module_required(MODULO)
def api_chamados_anexar(chamado_id):
    return _feito(chr_.acao_anexar(chamado_id, _dados(), request.files))


@api.post('/materiais/locais/<int:cid>/consumo')
@login_required
def api_materiais_consumo(cid):
    from facilities.materiais.telas import acao_consumo
    return _feito(acao_consumo(cid, _dados()))


# ── Demandas: os dados ────────────────────────────────────────────────────

def _saneamento_das_demandas(s):
    if s is None:
        return None
    return {'total': s['total'], 'antigos': s['antigos'], 'legados': s['legados'],
            'mais_antigo': _hora(s['mais_antigo'], '%d/%m/%Y') if s['mais_antigo'] else None,
            'dias_para_legado': s['dias_para_legado'],
            'prazo_padrao_dias': s['prazo_padrao_dias'],
            'prazo_maximo_dias': s['prazo_maximo_dias']}


@api.post('/demandas/avisos-antigos')
@login_required
def api_demandas_sanear():
    """A ação em massa sobre os avisos do QR sem prazo e sem responsável:
    dar prazo e responsável, marcar como legado ou reabrir os legados."""
    return _feito(dem.acao_sanear(_dados()))


@api.get('/demandas/')
@login_required
def api_demandas_painel():
    c = dem.contexto_painel(request.args)
    tipos, situacoes = c['tipos'], c['situacoes']
    # As mesmas regras do menu (``core/menu.py``): a rotina dos locais e a
    # estrutura com os QR.
    papel = current_user._effective_role()
    ve_rotina = current_user.e_gestao() or papel in ('supervisor', 'visualizador')
    ve_estrutura = current_user.e_gestao() or papel == 'visualizador'
    fora = c.get('fora_por_teste') or 0
    return _sem_cache({
        'itens': [{'tipo': i['tipo'], 'tipo_rotulo': tipos[i['tipo']],
                   'situacao': i['situacao'], 'situacao_rotulo': situacoes[i['situacao']],
                   'numero': i['numero'] or '', 'titulo': i['titulo'], 'local': i['local'],
                   'estado': i['estado'], 'responsavel': i['responsavel'] or '',
                   'prazo': _hora(i['prazo'], '%d/%m %H:%M') if i['prazo'] else None,
                   # Cliente · Contrato · Operação, sem repetir nome.
                   'operacao': i.get('operacao') or i['local'],
                   # O chamado em aberto sem ninguém que possa atender, e a
                   # fila em que ele espera.
                   'sem_responsavel': bool(i.get('sem_responsavel')),
                   'fila_rotulo': i.get('fila_rotulo'),
                   # O urgente sem dono tem alerta próprio; a preventiva
                   # vencida diz há quantos dias.
                   'urgente': bool(i.get('urgente')), 'vencida': i.get('vencida'),
                   # N6: responsável, previsão e próximo passo — sempre.
                   'acompanhamento': i.get('acompanhamento'),
                   # O pedido de insumo: quem PEDIU (não é o responsável).
                   'pedido_por': i.get('pedido_por'),
                   # N5: demanda de operação de teste (fora dos cartões).
                   'de_teste': i.get('de_teste'),
                   # O andamento do aviso do público (o pedido de limpeza fica
                   # aberto até a equipe concluir): cada passo com a hora.
                   'historico': [f"{_hora(h['quando'], '%d/%m %H:%M')} — {h['texto']}"
                                 for h in i.get('historico') or ()],
                   'link': nova(i['link'])} for i in c['itens']],
        'locais': [_operacao(x) for x in c['locais']],
        'local': c['cid'], 'tipo': c['tipo'], 'situacao': c['situacao'],
        'tipos': _pares(tipos), 'situacoes': _pares(situacoes),
        'contagem': c['contagem'],
        # N5: quantas demandas de operações de teste ficaram fora dos cartões.
        'fora_por_teste': (
            f"{plural(fora, 'demanda de operação de teste não entra', 'demandas de operações de teste não entram')}"
            f' nos cartões acima ({"aparece" if fora == 1 else "aparecem"} na lista com o selo '
            f'"{de_teste.ROTULO}").' if fora else None),
        # Teste de estresse 2: os avisos do QR sem prazo e sem responsável, e
        # a ação em massa sobre eles (``None`` = este perfil não faz).
        'saneamento': _saneamento_das_demandas(c['saneamento']),
        'links': {
            'cobrancas': url_nova('cobrancas.lista'),
            # "Nova demanda" (teste 360, 26/12/2026): a demanda que se cria à
            # mão é o chamado — o botão leva ao formulário dele, já no local
            # do filtro. Só para quem abre chamado (a Diretoria só lê).
            'novo_chamado': (url_for('telas.chamados_novo', client_id=c['cid'])
                             if current_user.can_access(chr_.MODULO) else None),
            # De onde vêm as outras: os atalhos que este perfil abre.
            'rotina': url_nova('rotas.inicio') if ve_rotina else None,
            'estrutura': url_nova('cadastros.inicio') if ve_estrutura else None,
            'app': url_nova('campo.inicio'),
        },
    })


# ── Preventiva: os dados e os envios ──────────────────────────────────────

@api.get('/preventiva/locais/<int:cid>')
@login_required
def api_preventiva_local(cid):
    from facilities import responsavel
    c = prv.contexto_local(cid)
    loc, prioridades = c['local'], c['prioridades']
    hoje = c['dia']
    atende = {t.id for t in c['tecnicos']}

    def abertura(p):
        """Quando a ordem do próximo vencimento abre (teste 360): já aberta
        (pelo "Abrir agora"), HOJE (na próxima passada da rotina), ATRASADA
        (a data de abrir já passou e a rotina ainda não abriu — antes saía
        "hoje" para uma data passada) ou no dia."""
        ciclo = prv.servico.ciclo_do_proximo_vencimento(p)
        dia = prv.servico.abre_em(p)
        ch = ciclo.chamado if ciclo is not None else None
        if ciclo is not None:
            abre = 'aberta'
        elif dia == hoje:
            abre = 'hoje'
        else:
            abre = 'atrasada' if dia < hoje else 'depois'
        return {
            'abre_em': dia.strftime('%d/%m/%Y'),
            'abre': abre,
            'ordem_aberta': ({'numero': ch.numero,
                              'url': nova(url_for('chamados.ver', chamado_id=ch.id))}
                             if ch is not None else None),
            'pode_abrir_agora': bool(c['pode_abrir'] and p.is_active and ciclo is None),
        }

    agora = datetime.utcnow()

    def ciclo(x):
        ch = x.chamado
        quando = prv.servico.quando_vence(x.vencimento, hoje)
        # A ordem vencida e não feita: há quantos dias, quem resolve, a
        # previsão e o próximo passo.
        atraso = prv.servico.vencida_ha(ch, agora)
        return {'vencimento': x.vencimento.strftime('%d/%m/%Y'),
                'atraso': atraso,
                'acompanhamento': (chr_.servico.acompanhamento_do_chamado(ch, agora)
                                   if atraso else None),
                # "Venceu em …" só para a data que passou; a do futuro "Vence".
                'quando': quando[0].upper() + quando[1:],
                'vencido': x.vencimento < hoje,
                'chamado': ({'url': nova(url_for('chamados.ver', chamado_id=ch.id)),
                             'numero': ch.numero, 'status_rotulo': ch.status_rotulo}
                            if ch else None)}

    def plano(p):
        ativo = p.responsavel_id in atende
        return {
            'id': p.id, 'nome': p.nome, 'ativo': bool(p.is_active),
            # Onde é, sem repetir nome (ambiente e ponto com o mesmo nome).
            'ponto_id': p.ponto_id, 'ponto': nomes.onde(p.ponto),
            'equipamento_id': p.equipamento_id,
            'equipamento': p.equipamento.nome if p.equipamento else None,
            'modelo_id': p.modelo_id, 'modelo': p.modelo.nome,
            'intervalo_dias': p.intervalo_dias, 'antecedencia_dias': p.antecedencia_dias,
            'proxima_em': p.proxima_em.strftime('%d/%m/%Y'),
            'proxima_em_iso': p.proxima_em.isoformat(),
            'proxima_vencida': p.proxima_em < hoje,
            'prioridade': p.prioridade, 'prioridade_rotulo': prioridades[p.prioridade],
            'responsavel_id': p.responsavel_id,
            'responsavel': p.responsavel.name if p.responsavel else None,
            # O responsável gravado que não atende mais esta operação
            # (desativado, perdeu a operação): a tela diz "inativo" e NÃO o
            # troca por outro em silêncio no formulário.
            'responsavel_inativo': bool(p.responsavel_id) and not ativo,
            # Quem recebe a próxima ordem, pela regra única: o responsável do
            # plano; sem ele, a pessoa da rota ou o encarregado; sem ninguém,
            # "Não atribuído" com o motivo e o que fazer.
            'quem_recebe': responsavel.exibir(p.responsavel if ativo else None, loc.id,
                                              ponto=p.ponto),
            # Os três últimos e toda ordem vencida mais antiga que eles.
            'ciclos': [ciclo(x) for i, x in enumerate(p.ciclos)
                       if i < 3 or prv.servico.vencida_ha(x.chamado, agora)],
            **abertura(p),
        }
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name, 'rotulo': nomes.hierarquia(loc),
                  'de_teste': de_teste.ROTULO if de_teste.e_de_teste(loc) else None},
        'planos': [plano(p) for p in c['planos']],
        # Com o item desativado que um plano ainda usa (só no "Editar" dele).
        'modelos': [{'id': m.id, 'nome': m.nome, 'ativo': bool(m.is_active)} for m in c['modelos']],
        'pontos': [{'id': p.id, 'rotulo': nomes.onde(p), 'ativo': bool(p.is_active)}
                   for p in c['pontos']],
        'equipamentos': [{'id': e.id, 'nome': e.nome, 'ativo': bool(e.is_active)}
                         for e in c['equipamentos']],
        'tecnicos': [{'id': t.id, 'nome': t.name, 'perfil': t.perfil_rotulo}
                     for t in c['tecnicos']],
        # N9: sem ninguém para ser o responsável, a tela diz por quê.
        'sem_tecnicos': None if c['tecnicos'] else prv.servico.MSG_SEM_QUEM_ATENDA,
        'prioridades': _pares(prioridades), 'hoje': c['hoje'],
        'pode_montar': c['pode_montar'], 'pode_abrir': c['pode_abrir'],
        'rotina': rotina_para_a_tela(c['rotina']),
        'links': {'pontos': nova(url_for('cadastros.local', cid=loc.id)),
                  'checklists': nova(url_for('rotas.local', cid=loc.id))},
    })


@api.post('/preventiva/locais/<int:cid>')
@login_required
def api_preventiva_criar(cid):
    return _feito(prv.acao_criar(cid, _dados()))


@api.post('/preventiva/<int:pid>')
@login_required
def api_preventiva_editar(pid):
    return _feito(prv.acao_editar(pid, _dados()))


@api.post('/preventiva/<int:pid>/abrir-agora')
@login_required
def api_preventiva_abrir_agora(pid):
    return _feito(prv.acao_abrir_agora(pid))
