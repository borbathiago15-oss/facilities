"""Telas das visitas: a gestão programa no site; o supervisor faz a visita no
aplicativo (``/app/visitas``)."""
import io

from flask import (Blueprint, abort, flash, send_file, url_for)
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities import recados, tempo, textos
from facilities.extensions import db
from facilities.core.acesso import clientes_visiveis, id_do_caminho, require_client
from facilities.core.models import Client
from facilities.visitas import servico
from facilities.visitas.models import PREVISTA, Visita, VisitaFoto, VisitaProgramada
from facilities.visitas.servico import RegraDaVisita

bp = Blueprint('visitas', __name__)


def _pode_abrir_agora():
    """O "Abrir agora" é de quem programa e de quem supervisiona (a
    Diretoria só consulta)."""
    return current_user.e_gestao() or current_user._effective_role() == 'supervisor'


def _local(cid, montar=False, abrir=False):
    if abrir:
        if not _pode_abrir_agora():
            raise Forbidden('Abrir a visita agora é da gestão e da supervisão.')
    else:
        pode = current_user.e_gestao() if montar else (
            current_user.e_gestao() or current_user._effective_role() in ('supervisor',
                                                                            'visualizador'))
        if not pode:
            raise Forbidden('As visitas de supervisão são programadas pela gestão.')
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _gravar(funcao, *args, destino, sucesso):
    """``sucesso``: a frase, ou uma função que recebe o que foi gravado e
    devolve ``(frase, categoria)`` — o recado de quem programou a visita diz
    quem vai ser avisado (ou que não há ninguém)."""
    try:
        feito = funcao(*args)
        db.session.commit()
    except RegraDaVisita as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    flash(*(sucesso(feito) if callable(sucesso) else (sucesso, 'success')))
    return destino


def _recado_da_programacao(comeco):
    """O recado de quem criou ou editou a programação: quem recebe o aviso
    na data — ou, sem supervisor, o alerta com o motivo e o que fazer (a
    programação gravada não sai como sucesso mudo)."""
    def recado(prog):
        quem = servico.situacao_de_quem_faz(prog.client_id, prog.supervisor_id)
        if quem['sem_supervisor']:
            return (f'{comeco} Atenção — {servico.SEM_SUPERVISOR.lower()}: {quem["alerta"]}. '
                    f'{quem["acao"]}', 'warning')
        return f'{comeco} Ela abre sozinha na data e avisa {quem["texto"]}.', 'success'
    return recado


# As telas (React, Fase 4b: ``/novo/visitas/locais/<id>`` e
# ``/api/v1/visitas/...``) saem destas funções: ``contexto_local`` monta
# os dados; ``acao_*`` faz o envio (a regra, o commit e o recado) e devolve
# o endereço de volta.


def contexto_local(cid):
    from facilities.rotas.models import ChecklistModelo
    from facilities.rotas.servico import situacao_da_rotina
    loc = _local(cid)
    modelos = [m for m in ChecklistModelo.query.filter_by(client_id=loc.id, is_active=True)
               .order_by(ChecklistModelo.nome)
               if m.versao_atual]
    return dict(
        local=loc, modelos=modelos,
        programadas=VisitaProgramada.query.filter_by(client_id=loc.id)
        .order_by(VisitaProgramada.is_active.desc(), VisitaProgramada.proxima_em).all(),
        recentes=Visita.query.filter_by(client_id=loc.id)
        .order_by(Visita.vencimento.desc()).limit(30).all(),
        supervisores=servico.supervisores_do_local(loc.id), hoje=tempo.hoje().isoformat(),
        pode_montar=current_user.e_gestao(),
        # Quando a visita abre, e o "Abrir agora" (teste 360, 26/12/2026).
        dia=tempo.hoje(), rotina=situacao_da_rotina(),
        pode_abrir=_pode_abrir_agora() and bool(loc.is_active))


def acao_criar(cid, dados):
    loc = _local(cid, montar=True)
    return _gravar(servico.salvar_programada, loc, None, dados, current_user,
                   destino=url_for('visitas.local', cid=loc.id),
                   sucesso=_recado_da_programacao('Visita programada.'))


def acao_editar(pid, dados):
    prog = db.get_or_404(VisitaProgramada, pid)
    loc = _local(prog.client_id, montar=True)
    destino = url_for('visitas.local', cid=loc.id)
    if dados.get('ativo') in ('0', '1'):
        prog.is_active = dados.get('ativo') == '1'
        db.session.commit()
        flash('Programação reativada.' if prog.is_active else
              'Programação desativada: não abre mais visitas (o histórico fica).', 'success')
        return destino
    return _gravar(servico.salvar_programada, loc, prog, dados, current_user,
                   destino=destino, sucesso=_recado_da_programacao('Programação atualizada.'))


def acao_abrir_agora(pid):
    """O "Abrir agora" da programação: a visita da próxima data abre já, com
    o mesmo aviso da rotina. A rotina segue igual (``servico.abrir_agora``)."""
    from sqlalchemy.exc import IntegrityError
    from facilities.core.models import User
    prog = db.get_or_404(VisitaProgramada, id_do_caminho(pid))
    loc = _local(prog.client_id, abrir=True)
    destino = url_for('visitas.local', cid=loc.id)
    data = prog.proxima_em.strftime('%d/%m/%Y')
    try:
        v, abriu = servico.abrir_agora(prog)
        avisados = (sorted(u.name for u in User.query.filter(
            User.id.in_(list(getattr(v, 'avisados', None) or ()) or [-1]))) if abriu else [])
        db.session.commit()
    except RegraDaVisita as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    except IntegrityError:
        # Dois cliques juntos (ou a rotina na mesma hora): a regra de uma
        # visita por data recusou o segundo — a visita já está aberta.
        db.session.rollback()
        flash(f'A visita de {data} já está aberta.', 'info')
        return destino
    # Teste 360-2: o recado leva o botão para abrir a visita.
    if v is not None:
        recados.ligar(url_for('visitas.ver', vid=v.id), 'Abrir a visita')
    if not abriu:
        flash(f'A visita de {data} já foi aberta (veja em "Visitas recentes"). Para abrir '
              'outra, mude a data da próxima visita na programação.', 'info')
        return destino
    quem = (f'Aviso enviado a: {", ".join(avisados)}.' if avisados else
            'Ninguém foi avisado: não há supervisor nem gestor ativo ligado a esta operação. '
            'Ligue alguém em Pessoas e acessos, ou faça a visita você mesmo pelo botão.')
    flash(f'Visita "{prog.nome}" aberta agora, para fazer até {data}. {quem} '
          'A rotina automática continua igual: na data, ela encontra esta visita já aberta '
          'e só agenda a seguinte.', 'success' if avisados else 'warning')
    return destino


# ── Aplicativo ────────────────────────────────────────────────────────────
# As telas (React, Fase 1d: ``/novo/app/visitas...`` e
# ``/api/v1/campo/visitas...``) saem destas funções: ``contexto_app_*``
# monta a página; ``acao_fazer`` registra a visita e devolve o endereço de
# volta.


def contexto_app_lista():
    if current_user._effective_role() not in servico.PERFIS_QUE_VISITAM:
        raise Forbidden('As visitas de supervisão são feitas pelo supervisor ou pela gestão.')
    locais = clientes_visiveis()
    return dict(visitas=servico.abertas([c.id for c in locais], current_user),
                hoje=tempo.hoje())


def _visita(vid):
    v = db.get_or_404(Visita, vid)
    require_client(v.client_id)
    if not (current_user._effective_role() in servico.PERFIS_QUE_VISITAM
            or current_user._effective_role() == 'visualizador'):
        raise Forbidden('Sem acesso às visitas de supervisão.')
    return v


def contexto_app_visita(vid):
    from facilities.rotas.servico import itens_da_versao
    v = _visita(vid)
    versao = v.versao if v.status != PREVISTA else v.programada.modelo.versao_atual
    itens = itens_da_versao(versao) if versao else []
    return dict(v=v, itens=itens, versao=versao,
                textos={i['codigo']: i['texto'] for i in itens},
                respostas=servico.respostas_de(v),
                pode_fazer=v.status == PREVISTA and servico.pode_fazer(current_user, v),
                hoje=tempo.hoje())


def acao_fazer(vid, dados, arquivos):
    v = _visita(vid)
    respostas = {k[2:]: val for k, val in dados.items() if k.startswith('r_')}
    # Fase 10: f_antes, f_depois, f_livre e f_item:<código> (o que o checklist pede).
    fotos = {k[2:]: arquivos.getlist(k) for k in arquivos if k.startswith('f_')}
    try:
        servico.registrar(current_user, v, respostas, dados.get('observacao'),
                          fotos=fotos)
        db.session.commit()
    except RegraDaVisita as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('visitas.ver', vid=v.id)
    if v.chamado_id:
        itens = textos.plural(v.n_nao_conformes, 'item não conforme', 'itens não conformes')
        # Só diz "a gestão foi avisada" quando alguém recebeu o aviso.
        if getattr(v, 'chamado_avisou', True):
            aviso = 'foi aberto e a gestão foi avisada.'
        elif getattr(v, 'chamado_com_quem_abriu', False):
            aviso = ('foi aberto. Ninguém mais foi avisado: quem cuida desta operação é você — '
                     'o chamado está na sua fila.')
        else:
            aviso = ('foi aberto, mas ninguém da gestão recebeu o aviso: esta operação não tem '
                     'gestão ativa. Os administradores foram alertados.')
        flash(f'Visita registrada. {itens}: o chamado {v.chamado.numero} {aviso}', 'warning')
    else:
        flash('Visita registrada. Tudo conforme.', 'success')
    return url_for('visitas.ver', vid=v.id)


@bp.get('/app/visitas/fotos/<int:vfid>')
@login_required
def foto(vfid):
    from facilities.core.anexos import storage
    f = db.get_or_404(VisitaFoto, vfid)
    _visita(f.visita_id)
    try:
        dados = storage().load(f.storage_key)
    except Exception:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype=f.mime or 'image/jpeg')
