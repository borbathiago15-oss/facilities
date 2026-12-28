"""API das telas novas do aplicativo de campo (Fase 1 da migração para React).

* ``/api/v1/campo/inicio``: o que o início do aplicativo mostra, com os mesmos
  dados e as mesmas regras da tela antiga (``campo.rotas.contexto_inicio``);
* ``/api/v1/campo/turno``: o "Meu turno", o MESMO JSON que a tela antiga leva
  embutido (``rotas.telas._dados_do_turno``);
* ``/api/v1/campo/links``: os endereços da moldura (o leitor de QR não tem
  outro dado).

Os endereços do turno, do leitor de QR, da equipe, dos materiais, das
visitas (Fase 1d) e da passagem de turno apontam para as telas novas
(``/novo/app/...``, ``/novo/passagem-de-turno/...``): quem
está nelas continua nelas. Os demais, para as telas
de sempre, até cada uma ser migrada. As ações continuam nas APIs do
aplicativo que já existem (``/app/api/...``).
"""
from datetime import datetime

from flask import jsonify, request, url_for
from flask_login import current_user, login_required

from facilities import nomes, tempo
from facilities.telas import api
from facilities.telas.estreia import url_nova


def _hora(dt, fmt):
    return tempo.fmt(dt, fmt) if dt else None


def _nova(caminho, **params):
    """O endereço da tela nova (``/novo/app/...``) que substitui a antiga."""
    return url_for('telas.casca', caminho=caminho, **params)


def _passagem(caminho, **params):
    """A passagem de turno nas telas novas (Fase 2a)."""
    from facilities.telas.passagem import nova
    return nova(caminho, **params)


def _da_passagem(client_id, ancora=''):
    """Para onde leva um item da passagem (a tarefa da gestão, a pendência):
    quem lança o turno vai à tela do turno; quem só lê (a diretoria) vai ao
    painel da passagem da operação — a tela do turno não abre para ela, e o
    link daria "sem acesso"."""
    u = current_user
    if not u.can_access('diario_operacional') and u.can_view('diario_operacional'):
        return url_nova('diario_operacional.index', client_id=client_id)
    return _passagem('turno', client_id=client_id) + ancora


def _chamados(url):
    """Os chamados nas telas novas (Fase 4a)."""
    from facilities.telas.cadastros import nova
    return nova(url)


def _links():
    u = current_user
    return {
        'ler_qr': _nova('app/ler-qr'),
        'site': url_nova('core.inicio'),
        'instalar': url_for('campo.instalar'),
        'passagem': _passagem('turno') if u.can_access('diario_operacional') else None,
        'chamados': _chamados(url_for('chamados.index')) if u.can_view('chamados') else None,
    }


def _turno(itens):
    saida = []
    for item in itens:
        local, entrada, chegada, n = item['local'], item['entrada'], item['chegada'], item['tarefas']
        if entrada and not chegada:
            situacao, url = 'sem_chegada', _nova('app/ler-qr')
        else:
            situacao = 'chegou' if chegada else 'sem_entrada'
            url = _nova('app/turno', local=local.id)
        saida.append({
            'local_id': local.id,
            'local': local.name,
            'situacao': situacao,
            'entrada': entrada.nome if entrada else None,
            'chegou_as': _hora(chegada.chegou_em, '%H:%M') if chegada else None,
            # O dia (de Brasília) da chegada: a lida ANTES da meia-noite (o
            # turno da noite) é de ontem, e a tela escreve "ontem às 22:05".
            'chegou_dia': (tempo.local(chegada.chegou_em).date().isoformat()
                           if chegada else None),
            'tarefas': n['total'],
            'abertas': n['abertas'],
            # Quantas das tarefas são do turno que começou ONTEM e ainda
            # corre: com elas, a tela não escreve "hoje".
            'de_ontem': n.get('de_ontem', 0),
            'url': url,
            # O endereço do turno, para o cartão de quem assumiu o aparelho e
            # já chegou (o da conta pode não ter chegado).
            'url_turno': _nova('app/turno', local=local.id),
        })
        # Celular compartilhado: o turno de cada rota e de cada operador.
        for chave in ('por_rota', 'chegadas_operadores', 'posto'):
            if chave in item:
                saida[-1][chave] = item[chave]
    return saida


def _aberto_as(criada_em):
    """Quando o aviso chegou, por extenso: "aberto às 10:15" (hoje) ou
    "aberto em 20/12 às 10:15" — o aviso antigo não parece de hoje."""
    quando = tempo.local(criada_em)
    if quando.date() == tempo.hoje():
        return f'aberto às {quando:%H:%M}'
    return f'aberto em {quando:%d/%m} às {quando:%H:%M}'


def _acompanhamentos(chamados):
    """Responsável, previsão e próximo passo de cada chamado da lista — a
    MESMA conta da tela de chamados (``chamados.servico.
    acompanhamento_do_chamado``, sobre ``facilities.responsavel``: quem
    resolve é quem está na rota ou o encarregado; nada fica "de ninguém" em
    silêncio). O ``memo`` faz a regra ser consultada uma vez por operação, e
    não uma por chamado: a tela inicial do celular não pode custar uma
    consulta a cada linha."""
    from facilities.chamados import servico as chamados_servico
    agora, memo = datetime.utcnow(), {}
    return {ch.id: chamados_servico.acompanhamento_do_chamado(ch, agora, memo)
            for ch in chamados}


@api.get('/campo/inicio')
@login_required
def campo_inicio():
    from facilities.campo.rotas import contexto_inicio
    c = contexto_inicio()
    u = current_user
    passagem = u.can_access('diario_operacional')
    ve_chamados = u.can_view('chamados')
    agora = tempo.agora()
    acompanhamentos = _acompanhamentos(c['chamados']) if ve_chamados else {}
    resp = jsonify({
        'hoje': tempo.fmt(agora, '%d/%m/%Y'),
        # O dia (de Brasília) e o instante em que estes dados saíram: a tela
        # só escreve "hoje" enquanto este dia for o de hoje — a cópia
        # guardada no aparelho, aberta amanhã sem sinal, diz de quando é.
        'data': agora.date().isoformat(),
        'agora': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
        'tem_locais': bool(c['locais']),
        'turno': _turno(c['turno_por_local']),
        # Quem está no posto lê aqui o horário de hoje, o endereço da
        # operação e quem é o supervisor (``campo/meu_dia.py``); None para
        # os outros perfis.
        'meu_dia': c['meu_dia'],
        'material': _nova('app/materiais') if c['usa_material'] else None,
        'equipe': _nova('app/equipe') if c['ve_a_equipe'] else None,
        # Quem só vê a equipe (o encarregado) lê "Equipe de hoje"; quem lança
        # a presença lê o botão de sempre.
        'equipe_so_ver': bool(c['ve_a_equipe'] and not c['lanca_presenca']),
        'visitas': ({'url': _nova('app/visitas'), 'abertas': c['visitas_abertas']}
                    if c['lanca_presenca'] else None),
        'ocorrencias': [{
            'id': o.id,
            'local': o.ponto.ambiente.setor.local.name,
            'ambiente': o.ponto.ambiente.nome,
            'titulo': o.titulo,
            'ponto': o.ponto.nome,
            # Onde é, numa linha e sem repetir nome (``nomes.onde``): no
            # cadastro simplificado a área e o ponto têm o mesmo nome.
            'onde': nomes.onde(o.ponto, com_operacao=True),
            'hora': _hora(o.criada_em, '%H:%M'),
            # O horário dito por extenso (teste de estresse 2: "Porta · 10:15"
            # não dizia o que era o 10:15 — nem de que dia).
            'aberto': _aberto_as(o.criada_em),
            'texto': o.texto or '',
            'sua': o.responsavel_id == u.id,
            'responsavel_id': o.responsavel_id,
            'url': _nova('app/turno', ponto=o.ponto.codigo_qr),
        } for o in c['ocorrencias']],
        'tarefas': [{
            'id': t.id, 'titulo': t.titulo, 'turno': t.turno,
            'data': t.data_turno.strftime('%d/%m'),
            # O dia do turno da tarefa: a lista traz as de hoje e as de ontem
            # que ficaram pendentes, e cada uma diz de que dia é.
            'dia': t.data_turno.isoformat(),
            'quando': tempo.dia_relativo(t.data_turno),
            'url': _da_passagem(t.client_id),
        } for t in c['tarefas']],
        'pendencias': [{
            'id': p.id, 'titulo': p.titulo, 'desde': _hora(p.created_at, '%d/%m'),
            'url': _da_passagem(p.client_id, f'#pendencia-{p.id}'),
        } for p in c['pendencias']],
        'chamados': ([{
            'id': ch.id, 'titulo': ch.titulo, 'prazo': _hora(ch.prazo, '%d/%m %H:%M'),
            'numero': ch.numero,
            # Quem resolve, a previsão e o próximo passo — nenhum em branco.
            'acompanhamento': acompanhamentos[ch.id],
            'url': _chamados(url_for('chamados.ver', chamado_id=ch.id)),
        } for ch in c['chamados']] if ve_chamados else None),
        'passagem': ([{'nome': loc.name,
                       'url': _passagem('turno', client_id=loc.id)}
                      for loc in c['locais']] if passagem else None),
        'links': _links(),
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.get('/campo/turno')
@login_required
def campo_turno():
    """O "Meu turno": as operações (entrada e chegada de hoje), as tarefas,
    os checklists, os pontos pelo QR, as preventivas e os avisos do público —
    a mesma função (e as mesmas checagens de acesso) da tela antiga."""
    from facilities.core.acesso import clientes_visiveis
    from facilities.rotas.telas import _dados_do_turno
    resp = jsonify({'dados': _dados_do_turno(clientes_visiveis()), 'links': _links()})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.get('/campo/operadores')
@login_required
def campo_operadores():
    """Celular compartilhado: quem pode assumir o aparelho e em qual rota, nas
    operações da conta aberta nele (a tela "Quem está operando")."""
    from facilities.core.acesso import clientes_visiveis
    from facilities.rotas import celular
    resp = jsonify(celular.opcoes(current_user, clientes_visiveis()))
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.post('/campo/operador')
@login_required
def campo_assumir():
    """Alguém assumiu o aparelho (troca de operador, sem sair do aplicativo).
    Só diz a QUEM os próximos registros são atribuídos: quem autoriza continua
    sendo a conta aberta."""
    from facilities.extensions import db
    from facilities.rotas import celular
    from facilities.rotas.servico import RegraDaRota
    dados = request.get_json(silent=True)
    try:
        if isinstance(dados, dict) and dados.get('encerrar') not in (None, ''):
            celular.encerrar(current_user, dados.get('encerrar'))
            db.session.commit()
            return jsonify({'operador': None})
        linha = celular.assumir(current_user, dados)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        return jsonify(erro.como_json()), erro.codigo
    return jsonify({'operador': celular.como_json(linha)}), 201


@api.get('/campo/links')
@login_required
def campo_links():
    resp = jsonify(_links())
    resp.headers['Cache-Control'] = 'no-store'
    return resp
