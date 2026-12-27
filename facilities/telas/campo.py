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
from flask import jsonify, url_for
from flask_login import current_user, login_required

from facilities import tempo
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
    painel da passagem do contrato — a tela do turno não abre para ela, e o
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
            'tarefas': n['total'],
            'abertas': n['abertas'],
            'url': url,
        })
    return saida


def _aberto_as(criada_em):
    """Quando o aviso chegou, por extenso: "aberto às 10:15" (hoje) ou
    "aberto em 20/12 às 10:15" — o aviso antigo não parece de hoje."""
    quando = tempo.local(criada_em)
    if quando.date() == tempo.hoje():
        return f'aberto às {quando:%H:%M}'
    return f'aberto em {quando:%d/%m} às {quando:%H:%M}'


@api.get('/campo/inicio')
@login_required
def campo_inicio():
    from facilities.campo.rotas import contexto_inicio
    c = contexto_inicio()
    u = current_user
    passagem = u.can_access('diario_operacional')
    ve_chamados = u.can_view('chamados')
    resp = jsonify({
        'hoje': tempo.fmt(tempo.agora(), '%d/%m/%Y'),
        'tem_locais': bool(c['locais']),
        'turno': _turno(c['turno_por_local']),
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
            'hora': _hora(o.criada_em, '%H:%M'),
            # O horário dito por extenso (teste de estresse 2: "Porta · 10:15"
            # não dizia o que era o 10:15 — nem de que dia).
            'aberto': _aberto_as(o.criada_em),
            'texto': o.texto or '',
            'sua': o.responsavel_id == u.id,
            'url': _nova('app/turno', ponto=o.ponto.codigo_qr),
        } for o in c['ocorrencias']],
        'tarefas': [{
            'id': t.id, 'titulo': t.titulo, 'turno': t.turno,
            'data': t.data_turno.strftime('%d/%m'),
            'url': _da_passagem(t.client_id),
        } for t in c['tarefas']],
        'pendencias': [{
            'id': p.id, 'titulo': p.titulo, 'desde': _hora(p.created_at, '%d/%m'),
            'url': _da_passagem(p.client_id, f'#pendencia-{p.id}'),
        } for p in c['pendencias']],
        'chamados': ([{
            'id': ch.id, 'titulo': ch.titulo, 'prazo': _hora(ch.prazo, '%d/%m %H:%M'),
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
    """O "Meu turno": os locais (entrada e chegada de hoje), as tarefas, os
    checklists, os pontos pelo QR, as preventivas e os avisos do público —
    a mesma função (e as mesmas checagens de acesso) da tela antiga."""
    from facilities.core.acesso import clientes_visiveis
    from facilities.rotas.telas import _dados_do_turno
    resp = jsonify({'dados': _dados_do_turno(clientes_visiveis()), 'links': _links()})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.get('/campo/links')
@login_required
def campo_links():
    resp = jsonify(_links())
    resp.headers['Cache-Control'] = 'no-store'
    return resp
