"""Telas da preventiva: a gestão cadastra os planos no site; o técnico faz o
checklist no aplicativo (``/app/turno``, pelo QR do ponto)."""
from flask import Blueprint, abort, flash, url_for
from flask_login import current_user
from werkzeug.exceptions import Forbidden

from facilities import recados, tempo
from facilities.extensions import db
from facilities.core.acesso import id_do_caminho, require_client
from facilities.core.models import Client
from facilities.preventiva import servico
from facilities.preventiva.models import PlanoPreventivo
from facilities.preventiva.servico import RegraDaPreventiva

bp = Blueprint('preventiva', __name__, url_prefix='/preventiva')


def _pode_abrir_agora():
    """O "Abrir agora" é de quem monta e de quem supervisiona (a Diretoria
    só consulta)."""
    return current_user.e_gestao() or current_user._effective_role() == 'supervisor'


def _local(cid, montar=False, abrir=False):
    if abrir:
        if not _pode_abrir_agora():
            raise Forbidden('Abrir a ordem agora é da gestão e da supervisão.')
    else:
        pode = current_user.e_gestao() if montar else (
            current_user.e_gestao() or current_user._effective_role() in ('supervisor',
                                                                            'visualizador'))
        if not pode:
            raise Forbidden('Os planos preventivos são cadastrados pela gestão.')
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


# As telas (React, Fase 4a: ``/novo/preventiva/locais/<id>``
# e ``/api/v1/preventiva/...``) saem destas funções: ``contexto_local``
# monta os dados; ``acao_*`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta.


def contexto_local(cid):
    from facilities.cadastros.models import Equipamento, PontoInspecao
    from facilities.chamados.models import PRIORIDADES
    from facilities.chamados.servico import tecnicos_do_contrato
    from facilities.rotas.models import ChecklistModelo
    from facilities.rotas.servico import situacao_da_rotina
    loc = _local(cid)
    planos = (PlanoPreventivo.query.filter_by(client_id=loc.id)
              .order_by(PlanoPreventivo.is_active.desc(), PlanoPreventivo.proxima_em).all())

    def com_os_dos_planos(modelo, campo, ativos):
        """Os ativos do local e, para o "Editar" de cada plano, o item atual
        dele que foi desativado: sem ele, o seletor caía na primeira opção e
        o "Salvar" mudava o plano de ponto (ou de checklist, ou de
        equipamento). O desativado só aparece no plano que já o usa."""
        usados = {getattr(p, campo) for p in planos} - {None} - {x.id for x in ativos}
        extra = (modelo.query.filter(modelo.client_id == loc.id, modelo.id.in_(usados),
                                     modelo.is_active.isnot(True)).all() if usados else [])
        return sorted(ativos + extra, key=lambda x: x.nome) if extra else ativos

    modelos = [m for m in ChecklistModelo.query.filter_by(client_id=loc.id, is_active=True)
               .order_by(ChecklistModelo.nome) if m.versao_atual]
    return dict(
        local=loc, planos=planos,
        modelos=com_os_dos_planos(ChecklistModelo, 'modelo_id', modelos),
        pontos=com_os_dos_planos(PontoInspecao, 'ponto_id', PontoInspecao.query.filter_by(
            client_id=loc.id, is_active=True).order_by(PontoInspecao.nome).all()),
        equipamentos=com_os_dos_planos(Equipamento, 'equipamento_id', Equipamento.query.filter_by(
            client_id=loc.id, is_active=True).order_by(Equipamento.nome).all()),
        tecnicos=tecnicos_do_contrato(loc.id), prioridades=PRIORIDADES,
        hoje=tempo.hoje().isoformat(), pode_montar=current_user.e_gestao(),
        # Quando a ordem abre, e o "Abrir agora" (teste 360, 26/12/2026).
        dia=tempo.hoje(), rotina=situacao_da_rotina(),
        pode_abrir=_pode_abrir_agora() and bool(loc.is_active))


def _gravar(funcao, *args, destino, sucesso):
    try:
        funcao(*args)
        db.session.commit()
    except RegraDaPreventiva as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    flash(sucesso, 'success')
    return destino


def acao_criar(cid, dados):
    loc = _local(cid, montar=True)
    return _gravar(servico.salvar_plano, loc, None, dados, current_user,
                   destino=url_for('preventiva.local', cid=loc.id),
                   sucesso='Plano preventivo cadastrado. A ordem de serviço abre sozinha '
                           'na data.')


def acao_editar(pid, dados):
    plano = db.get_or_404(PlanoPreventivo, pid)
    loc = _local(plano.client_id, montar=True)
    if dados.get('ativo') in ('0', '1'):
        plano.is_active = dados.get('ativo') == '1'
        db.session.commit()
        flash('Plano reativado.' if plano.is_active else
              'Plano desativado: não abre mais ordens (o histórico fica).', 'success')
        return url_for('preventiva.local', cid=loc.id)
    return _gravar(servico.salvar_plano, loc, plano, dados, current_user,
                   destino=url_for('preventiva.local', cid=loc.id),
                   sucesso='Plano atualizado. Vale para os próximos ciclos.')


def _nomes(ids):
    from facilities.core.models import User
    return sorted(u.name for u in User.query.filter(User.id.in_(list(ids) or [-1])))


def acao_abrir_agora(pid):
    """O "Abrir agora" do plano: a ordem do próximo vencimento abre já, com o
    mesmo aviso da rotina. A rotina segue igual (``servico.abrir_agora``)."""
    from sqlalchemy.exc import IntegrityError
    plano = db.get_or_404(PlanoPreventivo, id_do_caminho(pid))
    loc = _local(plano.client_id, abrir=True)
    destino = url_for('preventiva.local', cid=loc.id)
    vencimento = plano.proxima_em.strftime('%d/%m/%Y')
    try:
        ch, abriu = servico.abrir_agora(plano, current_user)
        avisados = _nomes(getattr(ch, 'avisados_na_abertura', None) or ()) if abriu else []
        numero = ch.numero if ch is not None else None
        db.session.commit()
    except RegraDaPreventiva as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    except IntegrityError:
        # Dois cliques juntos (ou a rotina na mesma hora): a regra de um ciclo
        # por vencimento recusou o segundo — a ordem já está aberta.
        db.session.rollback()
        flash(f'A ordem do vencimento {vencimento} já está aberta.', 'info')
        return destino
    # Teste 360-2: o recado leva o botão para abrir a ordem — a pessoa não
    # precisa procurar na lista a ordem que acabou de nascer.
    if ch is not None:
        recados.ligar(url_for('chamados.ver', chamado_id=ch.id),
                      f'Abrir a ordem {numero}' if numero else 'Abrir a ordem')
    if not abriu:
        flash(f'A ordem do vencimento {vencimento} já está aberta'
              + (f': {numero}.' if numero else '.')
              + ' Para abrir outra, mude a data do próximo vencimento no plano.', 'info')
        return destino
    from facilities.chamados import servico as chamados
    quem = (f'Aviso enviado a: {", ".join(avisados)}.' if avisados else
            'Ninguém foi avisado: a ordem ficou sem responsável e não há gestor nem supervisor '
            'ligado à operação. O administrador recebeu um alerta.')
    if avisados and getattr(ch, 'sem_gestao', False):
        quem += (' Ninguém da gestão foi avisado: não há gestor nem supervisor ligado à '
                 'operação. O administrador recebeu um alerta.')
    # A verdade sobre o responsável: com quem a ordem ficou — ou que não foi
    # atribuída, e em que fila espera.
    if chamados.sem_responsavel(ch):
        # O urgente sem dono leva o nome do alerta dele.
        alerta = (f'{chamados.ALERTA_URGENTE_SEM_DONO.lower()} (ordem não atribuída)'
                  if ch.prioridade == chamados.URGENTE else 'ordem não atribuída')
        quem = (f'ATENÇÃO: {alerta} — está na fila {chamados.fila_de(ch)[1]}, porque '
                'o plano está sem responsável ativo e não há ninguém na rota hoje nem '
                f'encarregado ligado à operação. Atribua a ordem a alguém da equipe. {quem}')
    else:
        quem = f'Responsável: {ch.responsavel.name}. {quem}'
    flash(f'Ordem {numero} aberta agora, com vencimento em {vencimento}. {quem} '
          'A rotina automática continua igual: na data, ela encontra esta ordem já aberta '
          'e só agenda o ciclo seguinte.', 'success')
    return destino
