"""Telas do cadastro simplificado: Cliente › Centro de custo › Áreas › Rotas
(decisões do dono, 27/10/2026). As regras ficam em ``cadastros/centros.py``.

Quem usa: administrador, gerente e coordenador (``montagem.pode_montar``),
dentro da carteira. Por baixo são os mesmos locais, pontos e rotas da tela
completa: o que se faz aqui aparece lá, e vice-versa.
"""
from flask import Blueprint, abort, flash, url_for
from flask_login import current_user
from werkzeug.exceptions import Forbidden

from facilities import tempo
from facilities.extensions import db
from facilities.core.acesso import require_client
from facilities.core.models import Client
from facilities.cadastros import centros, montagem
from facilities.cadastros.models import Contratante, PontoInspecao
from facilities.cadastros.servico import CadastroInvalido
from facilities.textos import plural

bp = Blueprint('centros', __name__)


def _exigir():
    if not montagem.pode_montar(current_user):
        raise Forbidden('O cadastro de clientes, áreas e rotas é da gestão (administrador, '
                        'gerente e coordenador).')


def _cliente(ctid):
    _exigir()
    c = db.get_or_404(Contratante, ctid)
    if c.id not in {x.id for x in montagem.clientes_da_montagem(current_user)}:
        raise Forbidden('Este cliente não é seu.')
    return c


def _centro(cid):
    _exigir()
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _rota(loc, rid):
    from facilities.rotas.models import Rota
    r = db.get_or_404(Rota, rid)
    if r.client_id != loc.id:
        abort(404)
    return r


def _erro(erro, destino):
    """O recado em vermelho e o endereço de volta. Cada ação devolve o
    endereço: a API das telas (``telas/cadastros.py``) devolve o recado e o
    endereço em JSON."""
    db.session.rollback()
    flash(getattr(erro, 'mensagem', None) or str(erro), 'danger')
    return destino


def _regras():
    from facilities.rotas.servico import RegraDaRota
    return (CadastroInvalido, RegraDaRota)


# ── Clientes e centros de custo ───────────────────────────────────────────


def contexto_clientes():
    """As telas (React, ``/api/v1/cadastros/centros/...``) saem das funções
    ``contexto_*``."""
    _exigir()
    lista = montagem.clientes_da_montagem(current_user)
    return dict(clientes=lista, centros={c.id: centros.centros_do_cliente(c) for c in lista},
                pode_criar=montagem.pode_criar_cliente(current_user))


def contexto_cliente(ctid):
    c = _cliente(ctid)
    lista = centros.centros_do_cliente(c)
    return dict(cliente=c, centros=lista,
                resumo={x.id: centros.resumo_do_centro(x) for x in lista},
                estados=montagem.estados_ativos())


def acao_criar_centro(ctid, dados):
    c = _cliente(ctid)
    try:
        loc = montagem.criar_local(c, dados, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('centros.cliente', ctid=c.id))
    flash(f'Operação "{loc.name}" criada. Agora cadastre as áreas.', 'success')
    return url_for('centros.centro', cid=loc.id)


# ── O centro de custo: áreas e rotas ──────────────────────────────────────


def contexto_centro(cid, aba):
    from facilities.rotas.models import Rota
    loc = _centro(cid)
    # Os modelos da biblioteca que a área pode usar (teste de estresse 2). Se
    # a biblioteca ainda não estava instalada, ela é semeada aqui — e gravada,
    # para o modelo escolhido existir quando a troca chegar.
    if centros.instalar_biblioteca(current_user):
        db.session.commit()
        loc = _centro(cid)
    biblioteca = centros.modelos_da_biblioteca(loc)
    areas = centros.areas(loc)
    return dict(local=loc, aba=aba,
                areas=areas,
                numeros=montagem.numeros_dos_pontos(loc.id),
                checklists=centros.checklists_do_centro(loc),
                biblioteca=biblioteca,
                situacoes={p.id: centros.situacao_do_checklist(p) for p in areas},
                sla=_sla_do_cliente(loc),
                raio=_raio(loc),
                rotas=Rota.query.filter_by(client_id=loc.id)
                .order_by(Rota.is_active.desc(), Rota.hora_inicio, Rota.nome).all())


def acao_criar_areas(cid, dados):
    loc = _centro(cid)
    try:
        novas = centros.criar_areas(loc, dados.get('areas'), current_user)
        db.session.commit()
    except _regras() as erro:
        return _erro(erro, url_for('centros.centro', cid=loc.id))
    quantas = plural(len(novas), 'área cadastrada, com o seu QR e o seu checklist',
                     'áreas cadastradas, cada uma com o seu QR e o seu checklist')
    flash(f'{quantas}.', 'success')
    return url_for('centros.centro', cid=loc.id)


def acao_trocar_checklist(cid, pid, dados):
    loc = _centro(cid)
    ponto = db.get_or_404(PontoInspecao, pid)
    try:
        m, mudadas = centros.trocar_checklist(loc, ponto, dados.get('checklist_id'),
                                              current_user)
        db.session.commit()
    except _regras() as erro:
        return _erro(erro, url_for('centros.centro', cid=loc.id))
    # Teste de estresse 2: a troca também acerta a rota já montada.
    passaram = plural(mudadas, 'linha de rota desta área passou',
                      'linhas de rota desta área passaram')
    nas_rotas = (f'{passaram} para ele; as tarefas que '
                 'ainda não começaram já saem com o checklist novo.' if mudadas else
                 'Vale para as linhas de rota desta área daqui em diante.')
    flash(f'{ponto.nome}: checklist "{m.nome}". {nas_rotas}', 'success')
    return url_for('centros.centro', cid=loc.id)


def acao_marcar_posicao(cid, dados):
    from facilities.rotas import gps
    loc = _centro(cid)
    try:
        gps.marcar_posicao(loc, dados, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('centros.centro', cid=loc.id))
    flash(f'Posição de {loc.name} marcada. Leitura de QR a mais de {gps.raio_do_local(loc)} m '
          'daqui fica marcada "fora do local" e avisa o supervisor.', 'success')
    return url_for('centros.centro', cid=loc.id)


def acao_valor_cobertura(cid, dados):
    """O valor de referência de uma cobertura (painel "Prejuízo e causa")."""
    from facilities.cadastros import servico
    loc = _centro(cid)
    try:
        if 'valor_cobertura' not in dados:
            raise CadastroInvalido('Informe o valor de referência, ou deixe o campo vazio '
                                   'para ficar sem referência.')
        servico.salvar_valor_de_cobertura(loc, dados, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('centros.centro', cid=loc.id))
    flash(f'Valor de referência de {loc.name} salvo. O painel "Prejuízo e causa" já o usa.'
          if loc.valor_cobertura else
          f'{loc.name} ficou sem valor de referência: cobertura sem custo informado aparece '
          'como "sem valor".', 'success')
    return url_for('centros.centro', cid=loc.id)


def acao_criar_rota(cid, form):
    from facilities.rotas import servico as rotas
    loc = _centro(cid)
    dados = form.to_dict()
    dados['dias_semana'] = ''.join(form.getlist('dias_semana'))
    try:
        r = rotas.salvar_rota(loc, None, dados)
        db.session.commit()
    except _regras() as erro:
        return _erro(erro, url_for('centros.centro', cid=loc.id, aba='rotas'))
    flash(f'Rota "{r.nome}" criada. Agora digite os horários e as áreas.', 'success')
    return url_for('centros.rota', cid=loc.id, rid=r.id)


def contexto_rota(cid, rid):
    from facilities.rotas import servico as rotas
    loc = _centro(cid)
    r = _rota(loc, rid)
    return dict(local=loc, rota=r,
                linhas=centros.linhas_da_rota(r), areas=centros.areas(loc),
                pessoas=rotas.pessoas_do_local(loc.id),
                dias=rotas.DIAS_DA_SEMANA, hoje=tempo.hoje().isoformat(),
                vazias=range(8))


def _raio(loc):
    from facilities.rotas import gps
    return gps.raio_do_local(loc)


def _sla_do_cliente(loc):
    """O prazo (SLA) dos avisos do público pelo QR neste cliente, por
    categoria — é o que vale para as áreas da rota. A criação simples da rota
    mostra a tolerância e este prazo (teste de estresse 2)."""
    from facilities.rotas import sla
    return [{'tipo': x['tipo'], 'rotulo': x['rotulo'], 'prazo': sla.em_palavras(x['minutos']),
             'origem': sla.ROTULO_DA_ORIGEM[x['origem']]}
            for x in sla.tabela_do_cliente(loc.contratante)]


def _replanejar(r):
    from facilities.rotas.telas import _replanejar as refazer
    refazer(r)


def _replanejar_turnos(rotas, recado):
    from facilities.rotas.telas import _replanejar_turnos as refazer
    refazer(rotas, recado)


def acao_adicionar_linhas(cid, rid, form):
    loc = _centro(cid)
    r = _rota(loc, rid)
    linhas = list(zip(form.getlist('hora'), form.getlist('area')))
    try:
        conta = centros.adicionar_linhas(r, linhas, current_user)
        db.session.commit()
    except _regras() as erro:
        return _erro(erro, url_for('centros.rota', cid=loc.id, rid=r.id))
    # Teste de estresse 3: o recado conta o que entrou de fato (o horário que
    # a área já tinha não é repetido — e o recado dizia "incluídos" mesmo assim).
    flash(centros.recado_das_linhas(conta), 'success' if conta['incluidos'] else 'info')
    if conta['incluidos']:
        _replanejar(r)
    _replanejar_turnos(conta.get('turnos'), 'A área nova entrou também nos turnos {turnos}, com o '
                       'horário contado a partir do início de cada um. Confira em cada turno.')
    return url_for('centros.rota', cid=loc.id, rid=r.id)


def acao_remover_linha(cid, rid, iid, dados):
    from facilities.rotas.models import RotaItem
    loc = _centro(cid)
    r = _rota(loc, rid)
    item = db.get_or_404(RotaItem, iid)
    try:
        mexidos = centros.remover_horario(r, item, (dados.get('hora') or '').strip())
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('centros.rota', cid=loc.id, rid=r.id))
    flash('Horário tirado da rota (o que já foi feito continua no histórico).', 'success')
    _replanejar(r)
    _replanejar_turnos(mexidos, 'Era o último horário da área: ela saiu também dos turnos '
                       '{turnos}.')
    return url_for('centros.rota', cid=loc.id, rid=r.id)


def acao_escalar(cid, rid, form):
    from facilities.rotas import servico as rotas
    loc = _centro(cid)
    r = _rota(loc, rid)
    dados = form.to_dict()
    dados['dias_semana'] = ''.join(form.getlist('dias_semana')) or r.dias_semana
    try:
        e = rotas.salvar_escala(r, dados)
        db.session.commit()
    except _regras() as erro:
        return _erro(erro, url_for('centros.rota', cid=loc.id, rid=r.id))
    flash(f'{e.nome} faz esta rota.', 'success')
    _replanejar(r)
    return url_for('centros.rota', cid=loc.id, rid=r.id)
