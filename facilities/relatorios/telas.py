"""Telas dos relatórios. Primeiro o do CLIENTE (decisão do dono): a gestão vê
o relatório do mês, troca as fotos se quiser, deixa um recado e LIBERA; o
cliente vê os liberados no portal (``portal.relatorios``). PDF e Excel nos
dois lados."""
import io
from datetime import timedelta

from flask import (Blueprint, abort, flash, send_file, url_for)
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities import tempo
from facilities.extensions import db
from facilities.core.acesso import clientes_visiveis, id_do_caminho, require_client
from facilities.core.models import Client
from facilities.relatorios import cliente as rel
from facilities.relatorios.cliente import RegraDoRelatorio

bp = Blueprint('relatorios', __name__, url_prefix='/relatorios')

PERFIS_QUE_LEEM = ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')


def le_relatorios(user):
    return user._effective_role() in PERFIS_QUE_LEEM


def _so_quem_le():
    if not le_relatorios(current_user):
        raise Forbidden('Os relatórios são da supervisão, da gestão e da diretoria.')


def _local(cid):
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


# ── Fotos: endereço (para a tela) e bytes (para o PDF) ────────────────────

def url_da_foto(f, portal=False):
    if f['tipo'] == 'execucao':
        return url_for('portal.foto_checklist' if portal else 'rotas.foto', fid=f['id'])
    if f['tipo'] == 'chamado':
        return url_for('portal.foto_chamado' if portal else 'chamados.baixar_anexo',
                       anexo_id=f['id'])
    return url_for('portal.foto_visita' if portal else 'visitas.foto', vfid=f['id'])


def carregar_foto(f):
    from facilities.chamados.models import ChamadoAnexo
    from facilities.core.anexos import storage
    from facilities.rotas.models import ExecucaoFoto
    from facilities.visitas.models import VisitaFoto
    modelo = {'execucao': ExecucaoFoto, 'chamado': ChamadoAnexo, 'visita': VisitaFoto}[f['tipo']]
    reg = db.session.get(modelo, f['id'])
    if reg is None:
        return None
    try:
        return storage().load(reg.storage_key)
    except Exception:
        return None


def montar(local, primeiro, liberado=False):
    """Os números, as fotos escolhidas (ou a amostra) e o registro do mês.

    ``liberado=True`` (o portal): a versão que o cliente recebeu, congelada
    na liberação — números, fotos e recado não mudam depois."""
    registro = rel.relatorio_do_mes(local.id, primeiro)
    todas = rel.candidatas(local.id, primeiro)
    versao = rel.congelado(registro) if liberado else None
    if versao is not None:
        d, refs, _recado = versao
        por_ref = {f['ref']: f for f in todas}
        return d, registro, todas, [por_ref[r] for r in refs if r in por_ref], False
    d = rel.dados(local, primeiro)
    fotos, automatica = rel.fotos_do_relatorio(registro, todas)
    return d, registro, todas, fotos, automatica


def recado_do(registro, liberado=False):
    """O recado que vai junto: o congelado (portal) ou o de agora (gestão)."""
    versao = rel.congelado(registro) if liberado else None
    if versao is not None:
        return versao[2]
    return registro.recado if registro else None


def arquivo(local, primeiro, formato, so_liberado=False):
    from facilities.relatorios import arquivos
    d, registro, _todas, fotos, _auto = montar(local, primeiro, liberado=so_liberado)
    if so_liberado and (registro is None or registro.liberado_em is None):
        abort(404)
    nome = f'relatorio-{local.name}-{primeiro.strftime("%Y-%m")}'
    nome = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in nome).lower()
    if formato == 'pdf':
        corpo = arquivos.pdf(d, fotos, carregar_foto, recado_do(registro, so_liberado))
        tipo, ext = 'application/pdf', 'pdf'
    elif formato == 'xlsx':
        corpo = arquivos.excel(d)
        tipo = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        ext = 'xlsx'
    else:
        abort(404)
    # send_file monta o nome em ASCII + filename* (UTF-8): local com "ł" ou
    # "中" no nome não quebra o cabeçalho (auditoria SEC-025).
    return send_file(io.BytesIO(corpo), mimetype=tipo, as_attachment=True,
                     download_name=f'{nome}.{ext}')


# ── Gestão ────────────────────────────────────────────────────────────────

# As telas (React, Fase 4c: ``/novo/relatorios/...`` e
# ``/api/v1/relatorios/...``) saem destas funções: ``contexto_*`` monta os
# dados da página; ``acao_agir`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta. As checagens de acesso moram nelas.


def contexto_inicio(args):
    from facilities import de_teste
    _so_quem_le()
    primeiro = rel.mes_de(args.get('mes'))
    periodo = rel.periodo_do_mes(primeiro)
    # O mês que ainda não começou não tem relatório: a lista fica vazia e a
    # tela diz por quê (antes abria uma lista igual à de um mês de verdade,
    # e cada relatório vinha com zeros).
    futuro = periodo['situacao'] == rel.MES_FUTURO
    locais = [] if futuro else clientes_visiveis()
    proximo = rel.fim_do_mes(primeiro) + timedelta(days=1)
    registros = {r.client_id: r for r in rel.RelatorioCliente.query.filter(
        rel.RelatorioCliente.client_id.in_([c.id for c in locais] or [-1]),
        rel.RelatorioCliente.mes == primeiro)}
    return dict(locais=locais, primeiro=primeiro, registros=registros,
                nome_do_mes=rel.nome_do_mes(primeiro), periodo=periodo,
                # A operação de teste continua tendo o relatório DELA (é a
                # tela da própria operação), com o selo de teste na lista.
                de_teste={c.id for c in locais if de_teste.e_de_teste(c)},
                # O mês que ainda não acabou não pode ser liberado: a tela diz
                # isso e aponta o mês que fechou.
                em_andamento=rel.fim_do_mes(primeiro) >= tempo.hoje(),
                nome_do_anterior=rel.nome_do_mes(rel.mes_anterior(primeiro)),
                anterior=rel.mes_anterior(primeiro).strftime('%Y-%m'),
                # Não há "mês seguinte" depois do mês de hoje.
                seguinte=(proximo.strftime('%Y-%m')
                          if rel.situacao_do_mes(proximo) != rel.MES_FUTURO else None))


def contexto_cliente(cid, mes):
    _so_quem_le()
    loc = _local(cid)
    primeiro = rel.exigir_mes_que_comecou(rel.mes_de(mes))
    d, registro, todas, fotos, automatica = montar(loc, primeiro)
    escolhidas = {f['ref'] for f in fotos}
    mudou = rel.mudancas(registro, d) if registro and registro.liberado_em else []
    return dict(d=d, registro=registro, todas=todas, fotos=fotos, automatica=automatica,
                escolhidas=escolhidas, url_da_foto=url_da_foto, portal=False,
                mes=primeiro.strftime('%Y-%m'), pode_gerir=current_user.e_gestao(),
                fotos_max=rel.FOTOS_MAX, mes_fechado=rel.fim_do_mes(primeiro) < tempo.hoje(),
                mudou=mudou)


def contexto_previa(cid, mes, versao=None):
    """A PRÉVIA do relatório como o cliente vê (teste 360, 26/12/2026). Só
    leitura: não libera, não congela e não grava nada — vale também para o
    mês que ainda não acabou (que não pode ser liberado).

    ``versao``: ``'liberada'`` = a que o cliente tem hoje no portal (a
    congelada na liberação); ``'atual'`` = como ficaria se liberasse agora.
    Sem versão pedida (ou pedindo a liberada sem haver uma): a liberada, se
    o mês está liberado; senão a atual."""
    _so_quem_le()
    loc = _local(id_do_caminho(cid))
    primeiro = rel.exigir_mes_que_comecou(rel.mes_de(mes))
    registro = rel.relatorio_do_mes(loc.id, primeiro)
    liberado = bool(registro and registro.liberado_em)
    if versao not in ('liberada', 'atual') or (versao == 'liberada' and not liberado):
        versao = 'liberada' if liberado else 'atual'
    congelada = versao == 'liberada'
    d, registro, _todas, fotos, _auto = montar(loc, primeiro, liberado=congelada)
    return dict(d=d, registro=registro, fotos=fotos, versao=versao, liberado=liberado,
                recado=recado_do(registro, liberado=congelada), url_da_foto=url_da_foto,
                mes=primeiro.strftime('%Y-%m'), pode_gerir=current_user.e_gestao(),
                mes_fechado=rel.fim_do_mes(primeiro) < tempo.hoje())


def acao_agir(cid, mes, acao, dados):
    _so_quem_le()
    loc = _local(cid)
    primeiro = rel.exigir_mes_que_comecou(rel.mes_de(mes))
    destino = url_for('relatorios.cliente', cid=loc.id, mes=primeiro.strftime('%Y-%m'))
    passos = {
        'fotos': (lambda: rel.escolher_fotos(loc.id, primeiro, dados.getlist('foto'),
                                             current_user), 'Fotos do relatório salvas.'),
        'amostra': (lambda: rel.escolher_fotos(loc.id, primeiro, [], current_user),
                    'Voltou para a amostra automática de fotos.'),
        'recado': (lambda: rel.salvar_recado(loc.id, primeiro, dados.get('recado'),
                                             current_user), 'Recado salvo.'),
        'liberar': (lambda: rel.liberar(loc.id, primeiro, current_user), None),
        'recolher': (lambda: rel.recolher(loc.id, primeiro, current_user),
                     'Relatório retirado do cliente: ele deixa de ver até você liberar de novo.'),
    }
    if acao not in passos:
        abort(404)
    fazer, ok = passos[acao]
    try:
        feito = fazer()
        db.session.commit()
    except RegraDoRelatorio as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    if acao != 'liberar':
        flash(ok, 'success')
        return destino
    # A confirmação diz o que foi liberado, para quem, quando e por quem. Se o
    # cliente ainda não consegue abrir, a tela não promete que ele já vê.
    impedimentos = rel.por_que_o_cliente_nao_ve(loc)
    flash(rel.frase_da_liberacao(feito, loc), 'success')
    for motivo in impedimentos:
        flash(motivo, 'warning')
    return destino


# ── O cumprimento do SLA dos avisos pelo QR (teste de estresse) ───────────

def contexto_sla(args):
    """Por cliente e categoria, no período (o mesmo ``?de=&ate=`` do painel),
    dos locais da carteira de quem olha."""
    from facilities import de_teste
    from facilities.paineis.servico import ler_periodo
    from facilities.rotas import sla
    _so_quem_le()
    de, ate = ler_periodo(args, maximo_dias=366)
    # Operação de teste ou de estresse fica fora do cumprimento do SLA (a
    # conta SOMA a carteira): a tela e o Excel dizem quantas ficaram de fora.
    visiveis = clientes_visiveis()
    locais = [c for c in visiveis if not de_teste.e_de_teste(c)]
    return dict(de=de, ate=ate, de_teste_fora=len(visiveis) - len(locais),
                **sla.cumprimento(locais, de, ate))


@bp.get('/sla/arquivo.xlsx')
@login_required
def baixar_sla():
    from flask import request
    from facilities.relatorios import arquivos
    c = contexto_sla(request.args)
    nome = f"sla-avisos-qr-{c['de'].isoformat()}-a-{c['ate'].isoformat()}.xlsx"
    return send_file(io.BytesIO(arquivos.excel_do_sla(c)), as_attachment=True,
                     download_name=nome,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@bp.get('/cliente/<int:cid>/<mes>/arquivo.<formato>')
@login_required
def baixar(cid, mes, formato):
    from flask import request
    _so_quem_le()
    # ``?versao=liberada`` (a prévia "como o cliente vê hoje"): o arquivo da
    # versão congelada na liberação, o mesmo que o cliente baixa no portal.
    return arquivo(_local(cid), rel.exigir_mes_que_comecou(rel.mes_de(mes)), formato,
                   so_liberado=request.args.get('versao') == 'liberada')
