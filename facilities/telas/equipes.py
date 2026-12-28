"""API das telas novas da equipe e das visitas de supervisão (Fase 4b da
migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/equipes/locais/<id>`` (funcionários, postos e a escala em vigor)
  e ``/novo/equipes/locais/<id>/mes?m=AAAA-MM`` (a grade do mês: escala e
  presença);
* ``/novo/visitas/locais/<id>`` (a programação e as visitas recentes).

Cada página tem a mesma porta da antiga (as mesmas checagens, que moram em
``equipes.telas._local`` e ``visitas.telas._local``) e entrega a casca
React. Os dados vêm da MESMA função que monta a tela antiga
(``contexto_*``) e aqui só viram JSON, com as horas e as datas já escritas
como a tela antiga escreve. Os envios vão para o MESMO caminho da antiga
abaixo de ``/api/v1`` e chamam a MESMA ação (``acao_*``): a resposta é o
recado e o endereço de volta, já na tela nova; a recusa da regra é 400 com
a mesma frase. O aplicativo do supervisor (``/app/equipe`` e
``/app/visitas``) tem as telas novas próprias (Fase 1d,
``telas/campo_app.py``). Sem cópia no aparelho (gestão).
"""
from flask import request, url_for
from flask_login import login_required

from facilities.equipes import telas as eqt
from facilities.telas import _casca, api, bp, estado_do_mes
from facilities.telas.cadastros import _dados, _feito, _sem_cache, nova
from facilities.visitas import telas as vst


def _hm(t):
    return t.strftime('%H:%M')


def _data(d):
    return d.strftime('%d/%m/%Y') if d else None


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/equipes/locais/<int:cid>')
@bp.get('/novo/equipes/locais/<int:cid>/mes')
@login_required
def equipes_local(cid):
    eqt._local(cid)
    return _casca()


@bp.get('/novo/visitas/locais/<int:cid>')
@login_required
def visitas_local(cid):
    vst._local(cid)
    return _casca()


# ── Equipe: os dados ──────────────────────────────────────────────────────

def dias_da_escala(e, dias):
    """Os dias da escala, separados por espaço e sem sobra no fim: "Seg Ter
    Qua" (o separador de depois é da tela, não um espaço que sobrava aqui)."""
    return ' '.join(v for k, v in dias if k in e.dias_semana)


def _funcionario(f):
    return {'id': f.id, 'nome': f.nome, 'funcao': f.funcao or '',
            'matricula': f.matricula or '', 'user_id': f.user_id,
            'usa_app': f.usuario is not None, 'ativo': bool(f.is_active)}


# Quem é quem na equipe (regra do dono, 28/12/2026): login é do encarregado
# para cima; o ASG executa e não precisa de acesso próprio.
PAPEIS_DA_EQUIPE = {'asg': 'ASG (executa)', 'encarregado': 'Encarregado',
                    'supervisor': 'Supervisor', 'pleno': 'Coordenador', 'tecnico': 'Técnico'}


def _papel(r):
    """``(papel, rótulo)``: o do login; sem login, o da função escrita no
    cadastro (sem ela, ASG)."""
    login = r['pessoa']
    if login is not None:
        papel = login._effective_role()
        return papel, PAPEIS_DA_EQUIPE.get(papel, login.perfil_rotulo)
    funcao = (r['funcao'] or '').strip().lower()
    papel = next((p for comeco, p in (('encarregad', 'encarregado'), ('supervisor', 'supervisor'),
                                      ('coordenador', 'pleno'))
                  if funcao.startswith(comeco)), 'asg')
    return papel, PAPEIS_DA_EQUIPE[papel]


def _quem_acompanha(client_id, registros):
    """Encarregados, supervisores e coordenadores da operação que não estão na
    equipe (não estão numa rota nem no cadastro): a tela mostra quem são, sem
    somá-los à contagem de pessoas."""
    from facilities.core.hierarquia import quem_ve_o_local
    from facilities.core.models import User
    ids = set(quem_ve_o_local(client_id)) - {r['pessoa'].id for r in registros
                                            if r['pessoa'] is not None}
    if not ids:
        return []
    ordem = ('encarregado', 'supervisor', 'pleno')
    pessoas = User.query.filter(User.id.in_(ids), User.role.in_(ordem),
                                User.is_active.is_(True), User.is_deleted.is_(False))
    return [{'nome': u.name, 'papel': u.role, 'papel_rotulo': PAPEIS_DA_EQUIPE[u.role]}
            for u in sorted(pessoas, key=lambda u: (ordem.index(u.role), u.name.lower()))]


def _pessoa_da_equipe(r):
    """Um registro da equipe do local (``equipes.servico.equipe_do_local``):
    uma pessoa, com o cadastro dela (se há), o login e as rotas."""
    f, login, ligar = r['funcionario'], r['pessoa'], r['ligar']
    papel, papel_rotulo = _papel(r)
    return {'chave': r['chave'], 'nome': r['nome'], 'funcao': r['funcao'] or '',
            'papel': papel, 'papel_rotulo': papel_rotulo,
            'origem': r['origem'], 'outro_local': r['outro_local'], 'rotas': r['rotas'],
            # O cadastro só é editável aqui quando é deste local.
            'funcionario': _funcionario(f) if f is not None and r['origem'] == 'cadastro' else None,
            'matricula': (f.matricula or '') if f is not None else '',
            # A mesma regra da contagem de pessoas (``conta_como_pessoa``).
            'ativo': eqt.servico.conta_como_pessoa(r),
            'login': ({'id': login.id, 'nome': login.name, 'email': login.email}
                      if login is not None else None),
            'ligar': ({'id': ligar.id, 'nome': ligar.name, 'email': ligar.email}
                      if ligar is not None else None),
            'repetidos': [_funcionario(x) for x in r['repetidos']]}


@api.get('/equipes/locais/<int:cid>')
@login_required
def api_equipes_local(cid):
    c = eqt.contexto_local(cid)
    loc = c['local']
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name},
        'hoje': c['hoje'], 'dias': [list(x) for x in c['dias']],
        'funcionarios': [_funcionario(f) for f in c['funcionarios']],
        # Teste de estresse 4: a equipe do local, uma pessoa = um registro —
        # o cadastro mais quem está nas rotas, sem repetir pessoa nem login.
        'equipe': [_pessoa_da_equipe(r) for r in c['equipe']],
        # Quantas pessoas ATIVAS há na equipe — a fonte única da contagem
        # (``equipes.servico.contar_pessoas``), a mesma de Cadastros.
        'total_de_pessoas': c['total_de_pessoas'],
        'acompanham': _quem_acompanha(loc.id, c['equipe']),
        'postos': [{'id': p.id, 'nome': p.nome, 'hora_inicio': _hm(p.hora_inicio),
                    'hora_fim': _hm(p.hora_fim), 'rota_id': p.rota_id,
                    'rota': p.rota.nome if p.rota else None, 'ativo': bool(p.is_active)}
                   for p in c['postos']],
        'escalas': [{'id': e.id, 'funcionario': e.funcionario.nome, 'posto': e.posto.nome,
                     'dias': dias_da_escala(e, c['dias']),
                     'data_inicio': _data(e.data_inicio), 'data_fim': _data(e.data_fim),
                     # A escala lançada para começar depois: ainda não está
                     # "em vigor" (a tela escreve "a partir de").
                     'futura': e.data_inicio > c['hoje_dia']}
                    for e in c['escalas']],
        'rotas': [{'id': r.id, 'nome': r.nome} for r in c['rotas']],
        'logins': [{'id': u.id, 'nome': u.name, 'email': u.email} for u in c['logins']],
        'pode_montar': c['pode_montar'],
        'links': {'local': nova(url_for('rotas.local', cid=loc.id)),
                  'mes': nova(url_for('equipes.mes', cid=loc.id)),
                  'visitas': nova(url_for('visitas.local', cid=loc.id))},
    })


def celula_do_mes(c):
    """O que a célula da grade mostra (a mesma letra, a mesma classe e o
    mesmo ``title`` da antiga); ``None`` = célula vazia."""
    p = c['presenca']
    if p is not None:
        if p.situacao == 'faltou' and p.cobertura:
            return {'tipo': 'coberta', 'letra': 'C', 'titulo': (
                f'Faltou; cobriu {p.cobertura.funcionario.nome} ({p.cobertura.motivo})')}
        if p.situacao == 'faltou':
            return {'tipo': 'faltou', 'letra': 'F', 'titulo': 'Faltou'}
        if p.situacao == 'atrasou':
            return {'tipo': 'atrasou', 'letra': 'A', 'titulo': 'Atrasou'}
        return {'tipo': 'veio', 'letra': 'V', 'titulo': 'Veio'}
    if c['pendente']:
        return {'tipo': 'pendente', 'letra': '·', 'titulo': 'Escalado, sem presença lançada'}
    if c['previsto']:
        return {'tipo': 'previsto', 'letra': '○', 'titulo': 'Escalado (dia ainda não chegou)'}
    return None


@api.get('/equipes/locais/<int:cid>/mes')
@login_required
def api_equipes_mes(cid):
    c = eqt.contexto_mes(cid, request.args)
    loc, grade = c['local'], c['grade']
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name},
        'mes': c['primeiro'].strftime('%m/%Y'), 'm': c['primeiro'].strftime('%Y-%m'),
        'anterior': c['anterior'], 'seguinte': c['seguinte'],
        # O estado real do mês: encerrado, em aberto (parcial) ou futuro.
        'estado': estado_do_mes(c['primeiro'], c['hoje']),
        'totais': grade['totais'],
        'dias': [d.day for d in grade['dias']],
        'linhas': [{'funcionario': x['nome'], 'posto': x['posto_nome'],
                    'celulas': [celula_do_mes(cel) for cel in x['celulas']]}
                   for x in grade['linhas']],
        'links': {'equipe': nova(url_for('equipes.local', cid=loc.id))},
    })


# ── Equipe: os envios (a mesma ação das telas antigas) ────────────────────

@api.post('/equipes/locais/<int:cid>/funcionarios')
@login_required
def api_equipes_criar_funcionario(cid):
    return _feito(eqt.acao_criar_funcionario(cid, _dados()))


@api.post('/equipes/funcionarios/<int:fid>')
@login_required
def api_equipes_editar_funcionario(fid):
    return _feito(eqt.acao_editar_funcionario(fid, _dados()))


@api.post('/equipes/locais/<int:cid>/postos')
@login_required
def api_equipes_criar_posto(cid):
    return _feito(eqt.acao_criar_posto(cid, _dados()))


@api.post('/equipes/postos/<int:pid>')
@login_required
def api_equipes_editar_posto(pid):
    return _feito(eqt.acao_editar_posto(pid, _dados()))


@api.post('/equipes/locais/<int:cid>/escalas')
@login_required
def api_equipes_criar_escala(cid):
    return _feito(eqt.acao_criar_escala(cid, _dados()))


@api.post('/equipes/escalas/<int:eid>/encerrar')
@login_required
def api_equipes_encerrar_escala(eid):
    return _feito(eqt.acao_encerrar_escala(eid, _dados()))


# ── Visitas: os dados e os envios ─────────────────────────────────────────

@api.get('/visitas/locais/<int:cid>')
@login_required
def api_visitas_local(cid):
    from facilities.telas.chamados import rotina_para_a_tela
    c = vst.contexto_local(cid)
    loc = c['local']

    def abertura(p):
        """Quando a visita da próxima data abre (teste 360): já aberta (pelo
        "Abrir agora"), hoje (na próxima passada da rotina) ou no dia."""
        v = vst.servico.visita_da_proxima_data(p)
        return {
            'abre': 'aberta' if v is not None else (
                'hoje' if p.proxima_em <= c['dia'] else 'depois'),
            'visita_aberta': ({'url': nova(url_for('visitas.ver', vid=v.id)),
                               'situacao_rotulo': v.situacao_rotulo}
                              if v is not None else None),
            'pode_abrir_agora': bool(c['pode_abrir'] and p.is_active and v is None),
        }

    def quem(p):
        """Quem faz a visita, como a tela diz: o nome, "qualquer supervisor
        da operação (…)" ou o alerta "Sem supervisor" com o motivo e a ação
        (``visitas.servico.situacao_de_quem_faz``) — nunca em branco."""
        q = vst.servico.situacao_de_quem_faz(loc.id, p.supervisor_id)
        return {'texto': q['texto'], 'sem_supervisor': q['sem_supervisor'],
                'alerta': q['alerta'], 'acao': q['acao'], 'nomes': q['nomes']}
    # Sem ninguém escolhido: quem a operação tem para fazer a visita.
    padrao = vst.servico.situacao_de_quem_faz(loc.id, None)
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name},
        'modelos': [{'id': m.id, 'nome': m.nome} for m in c['modelos']],
        'programadas': [{'id': p.id, 'nome': p.nome, 'ativo': bool(p.is_active),
                         'modelo_id': p.modelo_id, 'modelo': p.modelo.nome,
                         'intervalo_dias': p.intervalo_dias,
                         'proxima_em': _data(p.proxima_em),
                         'proxima_em_iso': p.proxima_em.isoformat(),
                         'supervisor_id': p.supervisor_id,
                         'supervisor': p.supervisor.name if p.supervisor else None,
                         'quem_faz': quem(p),
                         **abertura(p)}
                        for p in c['programadas']],
        'recentes': [{'id': v.id, 'nome': v.programada.nome, 'vencimento': _data(v.vencimento),
                      'quem_fez': v.quem_fez.name if v.quem_fez else None,
                      'status': v.status, 'situacao_rotulo': v.situacao_rotulo,
                      'n_nao_conformes': v.n_nao_conformes or 0,
                      # A visita em si é do aplicativo do supervisor (Fase 1d).
                      'url': nova(url_for('visitas.ver', vid=v.id))} for v in c['recentes']],
        'supervisores': [{'id': s.id, 'nome': s.name, 'perfil': s.perfil_rotulo}
                         for s in c['supervisores']],
        # A operação sem supervisor ativo: a tela avisa, com o motivo e a ação.
        'sem_supervisor': ({'alerta': padrao['alerta'], 'acao': padrao['acao']}
                           if padrao['sem_supervisor'] else None),
        'hoje': c['hoje'], 'pode_montar': c['pode_montar'], 'pode_abrir': c['pode_abrir'],
        'rotina': rotina_para_a_tela(c['rotina']),
        'links': {'checklists': nova(url_for('rotas.local', cid=loc.id))},
    })


@api.post('/visitas/locais/<int:cid>')
@login_required
def api_visitas_criar(cid):
    return _feito(vst.acao_criar(cid, _dados()))


@api.post('/visitas/programadas/<int:pid>')
@login_required
def api_visitas_editar(pid):
    return _feito(vst.acao_editar(pid, _dados()))


@api.post('/visitas/programadas/<int:pid>/abrir-agora')
@login_required
def api_visitas_abrir_agora(pid):
    return _feito(vst.acao_abrir_agora(pid))

