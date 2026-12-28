"""Fase 4B — o QR público, os avisos no celular e a presença.

* ``/q/<código>`` sem login: o formulário de ocorrência do público
  (``cadastros.rotas.qr`` decide quem vê o quê).
* ``/q/<código>/ocorrencia`` (POST, sem login): limitado por endereço e por
  QR, com campo-isca contra robô. Só tipo, texto curto e foto opcional.
* ``/q/<código>/acompanhar/<token>``: a situação, a decisão de quem resolve
  e o recado para quem pediu, sem nome de ninguém.
* ``/app/api/ocorrencias/<id>/<atender|decidir|resolver>`` e a versão do site.
* ``/app/api/push`` (inscrever/sair) e ``/app/api/push/chave``.
* ``/app/api/presenca`` e ``/app/api/presenca/<id>`` (confirmar).
* Bloco do técnico (22/10/2026): o POST da ocorrência aceita ``itens`` (os
  problemas marcados do checklist do ponto) e registra o autor logado.
"""
import io
from datetime import datetime

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template, request,
                   send_file, url_for)
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden, RequestEntityTooLarge

from facilities import tempo
from facilities.extensions import db, limiter
from facilities.core.acesso import allowed_client_ids_or_none, require_client
from facilities.cadastros.models import PontoInspecao
from facilities.rotas import celular, ocorrencias, presenca
from facilities.rotas.models import (DECISAO_VOLTAR, SITUACOES_OCORRENCIA,
                                     TIPO_ITENS_DO_CHECKLIST, TIPO_PEDIDO_DE_LIMPEZA,
                                     TIPOS_OCORRENCIA_PUBLICA, ConfirmacaoPresenca,
                                     OcorrenciaPublica)
from facilities.rotas.servico import PERFIS_QUE_EXECUTAM, RegraDaRota

bp = Blueprint('publico', __name__)


def _ponto_ativo(codigo):
    p = PontoInspecao.query.filter_by(codigo_qr=(codigo or '')[:32]).first()
    if p is None:
        abort(404)
    return p


def pagina_publica(ponto, erro=None, status=200, da_equipe=False, enviado=None):
    """A página do QR (etapa 2): "É aqui?" → os itens do checklist do ponto
    para marcar → foto → enviar. Sem checklist no ponto, a lista de tipos de
    antes continua valendo (o tipo "itens" é só do caminho com checklist).

    ``da_equipe``: quem abriu está logado e veio pelo "Abrir link" (teste
    360-2) — a página é a do visitante, com um recado de que o envio vale.

    ``enviado``: o formulário de um envio recusado — o que a pessoa marcou e
    escreveu volta, e a página abre no passo onde ela estava."""
    tipos = {k: v for k, v in TIPOS_OCORRENCIA_PUBLICA.items() if k != TIPO_ITENS_DO_CHECKLIST}
    marcados = enviado.getlist('itens') if enviado is not None else []
    tipo = enviado.get('tipo', '') if enviado is not None else ''
    texto = enviado.get('texto', '') if enviado is not None else ''
    passo = None
    if enviado is not None:
        if enviado.get('pedido') == TIPO_PEDIDO_DE_LIMPEZA:
            passo = 'escolha'            # o botão "Pedir limpeza" está ali
        elif tipo == 'outro' and not texto.strip():
            passo = 'problema'           # falta escrever: é ali que se conserta
        else:
            passo = 'foto' if (marcados or tipo or texto) else 'problema'
    return render_template('publico/ocorrencia.html', ponto=ponto, tipos=tipos, erro=erro,
                           da_equipe=da_equipe, marcados=marcados, tipo_marcado=tipo,
                           texto=texto, passo=passo,
                           local=ponto.ambiente.setor.local.name if ponto.ambiente else '',
                           itens_reportaveis=ocorrencias.itens_reportaveis(ponto)), status


@bp.errorhandler(RequestEntityTooLarge)
def _envio_grande_demais(erro):
    """O envio maior que o limite do servidor, nas páginas do QR sem login: a
    própria página diz o motivo e o que fazer. (O corpo não chegou a ser
    lido.) Nos outros endereços deste módulo vale a resposta de sempre."""
    if request.endpoint in ('publico.abrir_ocorrencia', 'publico.elogio'):
        ponto = _ponto_ativo(request.view_args.get('codigo'))
        if request.endpoint == 'publico.abrir_ocorrencia':
            return pagina_publica(ponto, ocorrencias.FOTO_GRANDE, 413)
        return render_template('publico/elogio.html', ponto=ponto,
                               local=ponto.ambiente.setor.local.name if ponto.ambiente else '',
                               erro='O envio ficou grande demais e não foi gravado. Escreva um '
                                    'comentário mais curto e envie de novo.'), 413
    from facilities.core import erros
    return erros._erro_http(erro)


def _chave_do_qr():
    return f'qr:{request.view_args.get("codigo", "")}'


@bp.post('/q/<codigo>/ocorrencia')
@limiter.limit('5 per hour')                          # por endereço de quem envia
@limiter.limit('30 per hour', key_func=_chave_do_qr)  # por QR (um banheiro, muitos visitantes)
@limiter.limit('100 per day', key_func=_chave_do_qr)  # teto do dia por QR (auditoria N-06)
def abrir_ocorrencia(codigo):
    ponto = _ponto_ativo(codigo)
    # Campo-isca: invisível para gente, preenchido por robô.
    if (request.form.get('site') or '').strip():
        return pagina_publica(ponto, 'Não foi possível enviar.', 400)
    # "Pedir limpeza" (teste 360-2): o botão manda ``pedido=limpeza`` e vale
    # sozinho — a pessoa não precisa marcar problema nem escrever.
    tipo = (TIPO_PEDIDO_DE_LIMPEZA if request.form.get('pedido') == TIPO_PEDIDO_DE_LIMPEZA
            else request.form.get('tipo'))
    try:
        oc = ocorrencias.abrir(ponto, tipo, request.form.get('texto'),
                               request.files.get('foto'), itens=request.form.getlist('itens'),
                               autor=current_user)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        return pagina_publica(ponto, erro.mensagem, erro.codigo, enviado=request.form)
    # Armazenamento fora do ar: o aviso entrou sem a foto, e a página diz.
    extra = {'sem_foto': 1} if getattr(oc, 'foto_nao_guardada', False) else {}
    return redirect(url_for('publico.acompanhar', codigo=ponto.codigo_qr, token=oc.token,
                            **extra))


@bp.route('/q/<codigo>/elogio', methods=['GET', 'POST'])
@limiter.limit('5 per hour', methods=['POST'])
@limiter.limit('30 per hour', key_func=_chave_do_qr, methods=['POST'])
@limiter.limit('100 per day', key_func=_chave_do_qr, methods=['POST'])
def elogio(codigo):
    """O elogio de quem passou pelo ponto: 1 a 5 estrelas e um comentário
    opcional. Sem login, sem dado de quem avaliou."""
    ponto = _ponto_ativo(codigo)
    local = ponto.ambiente.setor.local.name if ponto.ambiente else ''
    if request.method == 'GET':
        return render_template('publico/elogio.html', ponto=ponto, local=local)
    if (request.form.get('site') or '').strip():
        return render_template('publico/elogio.html', ponto=ponto, local=local,
                               erro='Não foi possível enviar.'), 400
    try:
        ocorrencias.elogiar(ponto, request.form.get('nota'), request.form.get('texto'),
                            autor=current_user)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        # O que a pessoa já escolheu e escreveu volta com o recado.
        nota = request.form.get('nota', type=int)
        return render_template('publico/elogio.html', ponto=ponto, local=local,
                               erro=erro.mensagem, texto=request.form.get('texto'),
                               nota=nota if nota in (1, 2, 3, 4, 5) else None), erro.codigo
    return render_template('publico/elogio_obrigado.html', ponto=ponto)


@bp.get('/q/<codigo>/acompanhar/<token>')
def acompanhar(codigo, token):
    oc = OcorrenciaPublica.query.filter_by(token=(token or '')[:40]).first()
    if oc is None or oc.ponto.codigo_qr != codigo:
        abort(404)
    return render_template('publico/acompanhar.html', oc=oc, tipos=TIPOS_OCORRENCIA_PUBLICA,
                           situacoes=SITUACOES_OCORRENCIA,
                           atrasada=ocorrencias.atrasada(oc),
                           pedido_de_limpeza=oc.tipo == TIPO_PEDIDO_DE_LIMPEZA,
                           historico=ocorrencias.historico(oc, com_nomes=False),
                           resposta=ocorrencias.para_o_cliente(oc),
                           decisao_voltar=oc.decisao == DECISAO_VOLTAR)


# ── A equipe e a gestão atendem ───────────────────────────────────────────

def _ocorrencia_da_carteira(oid):
    oc = db.get_or_404(OcorrenciaPublica, oid)
    permitidos = allowed_client_ids_or_none()
    if permitidos is not None and oc.client_id not in permitidos:
        raise Forbidden('Esta ocorrência é de uma operação que não está entre as suas.')
    if current_user._effective_role() not in PERFIS_QUE_EXECUTAM:
        raise Forbidden('Seu perfil não atende ocorrências.')
    return oc


def _do_envio(nome):
    """Um campo do envio (formulário ou JSON). Corpo que não é um objeto, ou
    valor que não é texto, não vale — e não vira erro 500."""
    valor = request.values.get(nome)
    if valor is None:
        corpo = request.get_json(silent=True)
        valor = corpo.get(nome) if isinstance(corpo, dict) else None
    return valor if isinstance(valor, str) else None


def _operando(client_id):
    """Celular compartilhado: quem estava com o aparelho (ou None: a conta)."""
    corpo = request.get_json(silent=True)
    return celular.resolver(current_user, client_id,
                            corpo if isinstance(corpo, dict) else request.values)


def _agir(oc, acao):
    """A ação de quem atende; devolve o recado para a tela."""
    if acao not in ('atender', 'decidir', 'resolver'):
        abort(404)
    assumido = _operando(oc.client_id)
    if acao == 'atender':
        ocorrencias.atender(oc, current_user, assumido=assumido)
        return 'Ocorrência em atendimento.'
    if acao == 'decidir':
        ocorrencias.decidir(oc, current_user, _do_envio('decisao'), _do_envio('recado'),
                            assumido=assumido)
        return ('Pedido marcado para voltar para limpar. Quem pediu vê isso no acompanhamento.'
                if oc.decisao == DECISAO_VOLTAR else
                'Pedido respondido: não será realizado neste momento. Quem pediu vê o motivo no '
                'acompanhamento.')
    ocorrencias.resolver(oc, current_user, _do_envio('resolucao'), assumido=assumido)
    return 'Ocorrência resolvida.'


@bp.post('/app/api/ocorrencias/<int:oid>/<acao>')
@login_required
def api_ocorrencia(oid, acao):
    oc = _ocorrencia_da_carteira(oid)
    try:
        _agir(oc, acao)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        return jsonify(erro.como_json()), erro.codigo
    return jsonify({'ok': True, 'status': oc.status,
                    'situacao': SITUACOES_OCORRENCIA[oc.status]})


def _dia_valido(bruto):
    """O dia (AAAA-MM-DD) da página de onde veio o envio, ou None quando o
    envio não diz o dia. O que veio e não é data é recusado com o motivo
    (``tempo.DataInvalida``, 400): a tela não volta para "hoje" em silêncio."""
    dia = tempo.ler_dia(bruto, 'A data da página')
    return dia.isoformat() if dia else None


def acao_ocorrencia_no_site(oid, acao, dia=None):
    """O envio do acompanhamento do dia: a tela
    (``/api/v1/rotas/ocorrencias/...``, Fase 3b) recebe o recado e o endereço
    em JSON."""
    oc = _ocorrencia_da_carteira(oid)
    # O dia é lido ANTES de gravar: envio com data inválida é recusado inteiro.
    dia = _dia_valido(dia)
    try:
        recado = _agir(oc, acao)
        db.session.commit()
        flash(recado, 'success')
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    # Volta para o dia que a pessoa estava vendo (a ocorrência em aberto aparece
    # em todos os dias); sem dia, o de hoje, como antes.
    return url_for('rotas.dia', cid=oc.client_id, **({'data': dia} if dia else {}))


@bp.get('/rotas/ocorrencias/<int:oid>/foto')
@login_required
def foto_da_ocorrencia(oid):
    from facilities.core.anexos import storage
    oc = db.get_or_404(OcorrenciaPublica, oid)
    require_client(oc.client_id)
    if not oc.foto_key:
        abort(404)
    try:
        dados = storage().load(oc.foto_key)
    except Exception:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype=oc.foto_mime or 'image/jpeg')


# ── Avisos no celular (Web Push) ──────────────────────────────────────────

@bp.get('/app/api/push/chave')
@login_required
def push_chave():
    from facilities.core import push
    return jsonify({'chave': push.chave_publica() if push.ligado() else None})


@bp.post('/app/api/push')
@login_required
def push_inscrever():
    from facilities.core import push
    try:
        push.inscrever(current_user, request.get_json(silent=True) or {},
                       request.headers.get('User-Agent', ''))
        db.session.commit()
    except ValueError as erro:
        db.session.rollback()
        return jsonify({'error': str(erro)}), 400
    return jsonify({'ok': True})


@bp.delete('/app/api/push')
@login_required
def push_sair():
    from facilities.core.models import PushInscricao
    endpoint = str((request.get_json(silent=True) or {}).get('endpoint') or '')
    PushInscricao.query.filter_by(endpoint=endpoint, user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({'ok': True})


# ── Presença ──────────────────────────────────────────────────────────────

@bp.get('/app/api/presenca')
@login_required
def presenca_agora():
    c = presenca.pendente_de(current_user)
    if c is None:
        return jsonify({'pedido': None})
    return jsonify({'pedido': {'id': c.id, 'rota': c.rota.nome, 'local_id': c.client_id,
                               'ate': tempo.fmt(c.prazo_ate, '%H:%M')}})


@bp.post('/app/api/presenca/<int:pid>')
@login_required
def presenca_confirmar(pid):
    """O "Estou no posto": ``{'gps': {'lat', 'lng', 'precisao'}}`` (ou
    ``{'gps': {'erro': 'negado' | 'indisponivel'}}``). Só confirma com a
    posição válida do celular; sem ela, a recusa diz o motivo e o que fazer
    (``presenca.confirmar``)."""
    from facilities.rotas import gps
    c = db.get_or_404(ConfirmacaoPresenca, pid)
    dados = request.get_json(silent=True)
    dados = dados if isinstance(dados, dict) else {}
    try:
        presenca.confirmar(c, current_user, gps_bruto=dados.get('gps'),
                           assumido=celular.resolver(current_user, c.client_id, dados))
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        return jsonify(erro.como_json()), erro.codigo
    mensagem = ('Presença confirmada.' if c.status == 'confirmada' else
                'O prazo já tinha passado: a resposta ficou registrada como tardia.')
    localizacao = getattr(c, 'localizacao', None)
    if localizacao == gps.SEM_REFERENCIA:
        mensagem += (' A operação ainda não tem a posição marcada: a distância não foi '
                     'conferida.')
    return jsonify({'ok': True, 'status': c.status, 'mensagem': mensagem,
                    'localizacao': localizacao})
