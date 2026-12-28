"""Telas das rotas: a gestão monta e acompanha no SITE; o posto executa no
APLICATIVO (``/app/turno``).

Quem faz o quê:

* Biblioteca de checklists da Trino: o administrador cria e publica; a
  gestão consulta e copia para o local.
* Checklists, rotas e escalas do local: a gestão (gerente, coordenador,
  administrador), nos locais da carteira.
* Acompanhamento do dia e execuções: a gestão, o supervisor e a diretoria.
* Executar: o pessoal do posto (e o supervisor), pelo aplicativo.
"""
import io
import json
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, request,
                   send_file, url_for)
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import Forbidden

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.textos import plural
from facilities.core.acesso import (allowed_client_ids_or_none, clientes_visiveis, id_do_caminho,
                                    require_client)
from facilities.core.models import Client
from facilities.cadastros.models import PontoInspecao
from facilities.rotas import roteiros, servico
from facilities.rotas.models import (MOTIVOS_NAO_REALIZADA, SITUACOES, TIPOS_DE_ITEM,
                                     ChecklistModelo, Execucao, ExecucaoFoto, NaoConformidade,
                                     Rota, RotaEscala, RotaItem, TarefaDia)
from facilities.rotas.servico import RegraDaRota
from facilities.rotas import celular, chegadas, ocorrencias, presenca
from facilities.rotas.models import (MOTIVOS_ATRASO, MOTIVOS_NAO_FEITO, MOTIVOS_TROCA,
                                     OCORRENCIAS_EM_ABERTO, SITUACOES_OCORRENCIA,
                                     TIPOS_OCORRENCIA_PUBLICA, ElogioPublico,
                                     OcorrenciaPublica)

bp = Blueprint('rotas', __name__)

LINHAS_EM_BRANCO = 4
JA_GRAVADO = ('Outra gravação com o mesmo nome entrou agora há pouco. Abra a lista de rotas, '
              'confira e tente de novo.')


def _perfil():
    return current_user._effective_role()


def _pode_montar():
    return current_user.e_gestao()


def _pode_acompanhar():
    return current_user.e_gestao() or _perfil() in ('supervisor', 'visualizador')


def _local(cid, montar=False):
    if not (_pode_montar() if montar else _pode_acompanhar()):
        raise Forbidden('As rotas são montadas e acompanhadas pela gestão.')
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _modelo(mid, montar=False):
    m = db.get_or_404(ChecklistModelo, mid)
    if m.client_id is None:
        if montar and _perfil() != 'master':
            raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
        if not _pode_acompanhar():
            raise Forbidden('Sem acesso aos checklists.')
        return m
    _local(m.client_id, montar=montar)
    return m


def _rota(rid, montar=False):
    r = db.get_or_404(Rota, rid)
    _local(r.client_id, montar=montar)
    return r


def _gravar(funcao, *args, sucesso=None, destino, replanejar=None, alerta=None,
            nos_turnos=None):
    """Grava, deixa o recado e devolve o endereço de volta. A API das telas
    (``telas/rotas.py``) devolve o recado e o endereço em JSON (Fase 3b).
    ``alerta(obj)``: uma frase para conferir (ou None) — o que foi gravado
    vale; o alerta só chama a atenção. ``nos_turnos``: o recado (com
    ``{turnos}``) quando a mudança no modelo foi para outros turnos."""
    try:
        obj = funcao(*args)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    if sucesso:
        flash(sucesso(obj) if callable(sucesso) else sucesso, 'success')
    aviso = alerta(obj) if alerta is not None else None
    if aviso:
        flash(aviso, 'warning')
    if replanejar is not None:
        _replanejar(replanejar)
    if nos_turnos:
        _replanejar_turnos(_turnos_mexidos(obj), nos_turnos)
    return destino


def _turnos_mexidos(linhas):
    """Os outros turnos que a gravação das ``linhas`` (uma ou várias) mudou."""
    linhas = linhas if isinstance(linhas, (list, tuple)) else [linhas]
    return list({t.id: t for i in linhas for t in getattr(i, 'turnos_mexidos', ())}.values())


def _replanejar_turnos(rotas, recado):
    """Os outros turnos mexidos pelo modelo: diz quais são e refaz a agenda de
    cada um."""
    if not rotas:
        return
    flash(recado.format(turnos=roteiros.nomes_dos_turnos(rotas)), 'info')
    for rota in rotas:
        try:
            servico.replanejar(rota)
            db.session.commit()
        except Exception:                   # noqa: BLE001 — a mudança já valeu
            db.session.rollback()
            current_app.logger.exception('replanejar a rota %s falhou', rota.id)
            flash(f'A agenda do turno "{rota.turno}" não pôde ser refeita agora. Abra o turno '
                  'em instantes e salve de novo.', 'warning')


def _replanejar(rota):
    """Depois de mudar a rota pela tela: a agenda de hoje e amanhã é refeita
    (``servico.replanejar``) e a tela diz o que mudou."""
    try:
        removidas, atualizadas, criadas = servico.replanejar(rota)
        db.session.commit()
    except Exception:                       # noqa: BLE001 — a mudança da rota já valeu
        db.session.rollback()
        current_app.logger.exception('replanejar a rota %s falhou', rota.id)
        flash('A rota foi salva, mas a agenda de hoje não pôde ser refeita agora (alguém '
              'pode estar registrando uma tarefa). Abra a rota de novo em instantes e salve '
              'outra vez.', 'warning')
        return
    partes = []
    if removidas:
        partes.append(plural(removidas, 'tarefa que ainda não tinha começado saiu',
                             'tarefas que ainda não tinham começado saíram'))
    if atualizadas:
        partes.append(plural(atualizadas, 'foi ajustada', 'foram ajustadas'))
    if criadas:
        partes.append(plural(criadas, 'nova', 'novas'))
    if partes:
        flash('Agenda de hoje e amanhã refeita: ' + ', '.join(partes) + '. O que já foi '
              'feito ficou como estava.', 'info')
    # Teste 360-3: a rota mexida que fica SEM tarefa hoje diz por quê e quando
    # é a primeira — antes a tela dizia "hoje: 08:00" e nada aparecia no app.
    if rota.is_active and servico.itens_ativos(rota):
        agenda = servico.agenda_de_hoje(rota)
        if not agenda['horas']:
            flash(agenda['texto'], 'warning')


# As telas (React, Fase 3b: ``/novo/rotas/...`` e
# ``/api/v1/rotas/...``) saem destas funções: ``contexto_*`` monta os
# dados da página; ``acao_*`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta.

# ── Início e local ────────────────────────────────────────────────────────


def contexto_inicio():
    if not _pode_acompanhar():
        raise Forbidden('As rotas são acompanhadas pela gestão.')
    return dict(locais=clientes_visiveis(), pode_montar=_pode_montar())


ATUALIZA_A_CADA_S = 60      # as Rotas ao vivo se atualizam sozinhas


def contexto_ao_vivo(args, agora=None):
    """Rotas ao vivo (pedido do dono, 27/12/2026): as rotas de HOJE, agora,
    por cliente, local e turno — quem está em rota, as paradas feitas, as
    pendentes, as atrasadas, o desvio em aberto, o percentual do turno e o que
    já terminou (a conta é de ``rotas.ao_vivo``).

    Quem abre é quem já acompanha as rotas (a gestão, o supervisor e o
    visualizador), nos locais da carteira dele. Os filtros: ``cliente`` (a
    contratante; 0 = locais sem cliente ligado), ``local`` e ``turno`` (o
    nome). Um cliente não se mistura com outro: com o cliente escolhido só
    entram os locais dele, e o local de outro cliente (ou de fora da
    carteira) é ignorado — nunca mostrado. Sem cliente e com local, o cliente
    é o do local.

    ``atualizando`` (a tela se atualizando sozinha) só lê: a rede de segurança
    que gera as tarefas de hoje roda quando a tela é aberta."""
    from facilities.equipes.telas import _clientes_dos_locais
    from facilities.rotas import ao_vivo
    if not _pode_acompanhar():
        raise Forbidden('As rotas são acompanhadas pela gestão.')

    def inteiro(nome):
        bruto = str(args.get(nome) or '').strip()
        return int(bruto) if bruto.isdigit() and len(bruto) <= 9 else None

    todos = clientes_visiveis()
    grupos = _clientes_dos_locais(todos)
    cliente, local = inteiro('cliente'), inteiro('local')
    if cliente is not None and cliente not in {cid for cid, _, _ in grupos}:
        cliente = None
    do_cliente = [c for cid, _, ls in grupos for c in ls if cliente in (None, cid)]
    if local is not None and local not in {c.id for c in do_cliente}:
        local = None
    if local is not None and cliente is None:
        cliente = next(cid for cid, _, ls in grupos if any(c.id == local for c in ls))
        do_cliente = [c for cid, _, ls in grupos for c in ls if cid == cliente]
    locais = [c for c in do_cliente if local in (None, c.id)]
    if not args.get('atualizando'):
        servico.garantir_hoje_e_gravar(locais)
    painel = ao_vivo.painel(locais, agora, str(args.get('turno') or ''))
    visiveis = {c.id for c in locais}
    # Teste de estresse 3: o que está atrasado agora em cada local, pela conta
    # única (``facilities.atrasos``) — as paradas E as demandas com o prazo
    # vencido, como o Painel e a Equipe de hoje mostram.
    from facilities import atrasos
    atraso = atrasos.para(current_user, visiveis, painel['agora'])
    return dict(
        painel=painel, cliente=cliente, local=local, atraso=atraso,
        clientes=[(cid, nome) for cid, nome, _ in grupos],
        locais_do_filtro=do_cliente,
        grupos=[(cid, nome, [c for c in ls if c.id in visiveis]) for cid, nome, ls in grupos
                if cliente in (None, cid) and any(c.id in visiveis for c in ls)],
        atualiza_a_cada_s=ATUALIZA_A_CADA_S)


def contexto_local(cid):
    loc = _local(cid)
    modelos = (ChecklistModelo.query.filter_by(client_id=loc.id)
               .order_by(ChecklistModelo.is_active.desc(), ChecklistModelo.nome).all())
    biblioteca = (ChecklistModelo.query.filter(ChecklistModelo.client_id.is_(None),
                                               ChecklistModelo.is_active.is_(True))
                  .order_by(ChecklistModelo.nome).all())
    rotas = Rota.query.filter_by(client_id=loc.id).order_by(Rota.is_active.desc(),
                                                            Rota.hora_inicio).all()
    # Teste de estresse 4: quantas linhas de cada rota ATIVA estão com
    # checklist divergente do ponto (a lista de rotas já avisa).
    from facilities.cadastros import centros
    return dict(local=loc, modelos=modelos,
                divergentes={r.id: len(centros.divergentes_da_rota(r))
                             for r in rotas if r.is_active},
                biblioteca=[b for b in biblioteca if b.versao_atual],
                rotas=rotas, pode_montar=_pode_montar(),
                # Para onde dá para copiar: as outras operações da carteira.
                destinos=([c for c in clientes_visiveis() if c.id != loc.id]
                          if _pode_montar() else []),
                permitidos=allowed_client_ids_or_none(),
                ve_estrutura=_pode_montar() or _perfil() == 'visualizador',
                dias=servico.DIAS_DA_SEMANA)


# ── Rotas prontas da biblioteca ───────────────────────────────────────────

LINHAS_EM_BRANCO_ROTA = 3


def _linhas_do_formulario(form):
    campos = ('setor', 'ambiente', 'checklist_id', 'horarios', 'quantidade',
              'tempo_previsto_min')
    listas = {c: form.getlist(c) for c in campos}
    n = len(listas['ambiente'])
    return [{c: (listas[c][i] if i < len(listas[c]) else '') for c in campos}
            for i in range(n)]


def _rota_pronta(rmid):
    from facilities.rotas.models import RotaModelo
    if not _pode_acompanhar():
        raise Forbidden('Sem acesso à biblioteca.')
    return db.get_or_404(RotaModelo, rmid)


def _checklists_da_biblioteca():
    return [m for m in (ChecklistModelo.query.filter(ChecklistModelo.client_id.is_(None),
                                                     ChecklistModelo.is_active.is_(True))
                        .order_by(ChecklistModelo.nome)) if m.versao_atual]


def contexto_rota_pronta(rmid=None):
    if rmid is None and _perfil() != 'master':
        raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
    m = _rota_pronta(rmid) if rmid else None
    linhas = [{'setor': it.setor, 'ambiente': it.ambiente, 'checklist_id': it.checklist_id,
               'horarios': it.horarios, 'quantidade': it.quantidade,
               'tempo_previsto_min': it.tempo_previsto_min or ''}
              for it in (m.itens if m else [])]
    return dict(modelo=m, linhas=linhas + [{}] * LINHAS_EM_BRANCO_ROTA,
                checklists=_checklists_da_biblioteca(), dias=servico.DIAS_DA_SEMANA,
                pode_montar=_perfil() == 'master')


def acao_salvar_rota_pronta(rmid, dados):
    from facilities.rotas import rotas_prontas
    if _perfil() != 'master':
        raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
    m = _rota_pronta(rmid) if rmid else None
    destino = url_for('rotas.rota_pronta', rmid=rmid) if rmid else url_for('rotas.rota_pronta')
    try:
        m = rotas_prontas.salvar_modelo(m, _com_dias(dados), _linhas_do_formulario(dados))
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return destino
    flash(f'Rota pronta "{m.nome}" salva. As operações que já aplicaram não mudam.', 'success')
    return url_for('rotas.rota_pronta', rmid=m.id)


def acao_ativo_rota_pronta(rmid):
    if _perfil() != 'master':
        raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
    m = _rota_pronta(rmid)
    m.is_active = not m.is_active
    db.session.commit()
    flash('Rota pronta reativada.' if m.is_active else
          'Rota pronta desativada: some da lista de quem aplica. Nada se apaga.', 'success')
    return url_for('rotas.biblioteca')


def contexto_aplicar_rota_pronta(cid, bruto):
    from facilities.rotas import rotas_prontas
    from facilities.rotas.models import RotaModelo
    loc = _local(cid, montar=True)
    opcoes = (RotaModelo.query.filter_by(is_active=True)
              .order_by(RotaModelo.segmento, RotaModelo.nome).all())
    escolhido = next((o for o in opcoes if str(o.id) == bruto), None)
    return dict(local=loc, opcoes=opcoes, modelo=escolhido, dias=servico.DIAS_DA_SEMANA,
                linhas=rotas_prontas.linhas_da_previa(escolhido) if escolhido else [])


def acao_aplicar_rota_pronta(cid, rmid, dados):
    from facilities.rotas import rotas_prontas
    from facilities.rotas.models import RotaModelo
    loc = _local(cid, montar=True)
    m = db.get_or_404(RotaModelo, rmid)
    if not m.is_active:
        abort(404)
    marcadas = set(dados.getlist('incluir'))
    linhas = [ln for i, ln in enumerate(_linhas_do_formulario(dados))
              if str(i) in marcadas]
    try:
        rota, r = rotas_prontas.aplicar(m, loc, _com_dias(dados), linhas, current_user)
        db.session.commit()
        servico.replanejar(rota)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.aplicar_rota_pronta', cid=loc.id, modelo=m.id)
    flash(f'Rota "{rota.nome}" criada com '
          f'{plural(r["itens"], "ponto de checklist", "pontos de checklist")}. Novos nesta '
          f'operação: {plural(r["ambientes"], "ambiente", "ambientes")}, '
          f'{plural(r["pontos"], "ponto com QR", "pontos com QR")} e '
          f'{plural(r["checklists"], "checklist", "checklists")}. Falta a escala: quem faz '
          'esta rota. A confirmação de presença começa desligada.', 'success')
    return url_for('rotas.rota', rid=rota.id)


# ── Plano de limpeza do cliente (planilha) ────────────────────────────────


def contexto_importar_plano(cid):
    loc = _local(cid, montar=True)
    return dict(local=loc, previa=None, dias=servico.DIAS_DA_SEMANA)


def acao_importar_plano_previa(cid, arquivos):
    """→ (endereço de volta, None) na recusa; (None, a página da prévia) no
    sucesso: a prévia é a resposta do envio."""
    from facilities.rotas import plano_limpeza
    loc = _local(cid, montar=True)
    try:
        chave, plano = plano_limpeza.guardar_planilha(loc, arquivos.get('arquivo'))
        previa = plano_limpeza.planejar(plano, loc)
    except RegraDaRota as erro:
        flash(erro.mensagem, 'danger')
        return url_for('rotas.importar_plano', cid=loc.id), None
    return None, dict(local=loc, previa=previa, chave=chave, dias=servico.DIAS_DA_SEMANA,
                      ja_existem=plano_limpeza.rotas_que_ja_existem(previa, loc))


def acao_importar_plano_criar(cid, dados):
    from facilities.rotas import plano_limpeza
    loc = _local(cid, montar=True)
    try:
        plano = plano_limpeza.ler_guardada(loc, dados.get('chave'))
        previa = plano_limpeza.planejar(plano, loc)
        inicio = datetime.utcnow()
        resumo = plano_limpeza.aplicar(previa, loc, current_user,
                                       substituir=dados.get('substituir') == '1')
        db.session.commit()
        # As rotas novas começam a valer agora (sem tarefa nascendo atrasada).
        for nova in Rota.query.filter(Rota.client_id == loc.id, Rota.created_at >= inicio):
            servico.replanejar(nova)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.importar_plano', cid=loc.id)
    flash(f'Plano importado: {plural(resumo["rotas"], "rota", "rotas")} com '
          f'{plural(resumo["itens"], "atividade", "atividades")}. Novos nesta operação: '
          f'{plural(resumo["setores"], "setor", "setores")}, '
          f'{plural(resumo["ambientes"], "bloco", "blocos")}, '
          f'{plural(resumo["pontos"], "ponto com QR", "pontos com QR")} e '
          f'{plural(resumo["checklists"], "checklist", "checklists")}. Falta a escala: quem '
          'faz cada rota.', 'success')
    return url_for('rotas.local', cid=loc.id)


# ── Checklists ────────────────────────────────────────────────────────────


def contexto_biblioteca():
    if not _pode_acompanhar():
        raise Forbidden('Sem acesso aos checklists.')
    from facilities.rotas.models import RotaModelo
    modelos = (ChecklistModelo.query.filter(ChecklistModelo.client_id.is_(None))
               .order_by(ChecklistModelo.is_active.desc(), ChecklistModelo.nome).all())
    rotas_prontas = (RotaModelo.query.order_by(RotaModelo.is_active.desc(),
                                               RotaModelo.segmento, RotaModelo.nome).all())
    return dict(modelos=modelos, rotas_prontas=rotas_prontas, pode_montar=_perfil() == 'master')


def acao_instalar_modelos_prontos():
    from facilities.rotas.biblioteca_pronta import semear
    if _perfil() != 'master':
        raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
    criados = semear(current_user)
    db.session.commit()
    flash(f'{plural(len(criados), "modelo instalado", "modelos instalados")}: '
          f'{", ".join(criados)}.' if criados
          else 'Os modelos prontos já estavam na biblioteca.', 'success')
    return url_for('rotas.biblioteca')


def acao_criar_na_biblioteca(dados):
    if _perfil() != 'master':
        raise Forbidden('A biblioteca da Trino é mantida pelo administrador.')
    try:
        m = servico.criar_modelo(None, dados, current_user)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.biblioteca')
    return url_for('rotas.modelo', mid=m.id)


def acao_criar_modelo(cid, dados):
    loc = _local(cid, montar=True)
    try:
        m = servico.criar_modelo(loc.id, dados, current_user)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.local', cid=loc.id)
    return url_for('rotas.modelo', mid=m.id)


def acao_copiar(cid, dados):
    loc = _local(cid, montar=True)
    # O id vem do seletor da tela; vazio, inexistente ou que não é número
    # (envio montado à mão) é "não encontrado", nunca erro do servidor.
    bruto = str(dados.get('modelo_id') or '')
    origem = db.get_or_404(ChecklistModelo, int(bruto) if bruto.isdigit() else 0)
    return _gravar(servico.copiar_da_biblioteca, origem, loc.id, current_user,
                   sucesso=lambda m: f'"{m.nome}" copiado para esta operação. Ajuste o que '
                                     'precisar e publique.',
                   destino=url_for('rotas.local', cid=loc.id))


def contexto_modelo(mid):
    m = _modelo(mid)
    v = m.versao_atual
    itens = servico.itens_da_versao(v) if v else []
    pode = (_perfil() == 'master') if m.client_id is None else _pode_montar()
    return dict(modelo=m, itens=itens, linhas=itens + [{}] * LINHAS_EM_BRANCO,
                tipos=TIPOS_DE_ITEM, pode_montar=pode, documentos=servico.documentos_ativos(m),
                limite_docs=servico.DOCUMENTOS_POR_CHECKLIST)


def _itens_do_formulario(form, arquivos=None, modelo=None):
    campos = ('texto', 'tipo', 'opcoes', 'minimo', 'maximo', 'problema_se', 'mostrar_se',
              'codigo', 'ordem', 'como_fazer', 'foto_ref', 'problema')
    linhas = []
    n = len(form.getlist('texto'))
    for i in range(n):
        linha = {c: (form.getlist(c)[i] if i < len(form.getlist(c)) else '') for c in campos}
        linha['obrigatorio'] = str(i) in form.getlist('obrigatorio')
        linha['exige_foto'] = str(i) in form.getlist('exige_foto')
        if str(i) in form.getlist('tirar_foto_ref'):
            linha['foto_ref'] = ''
        nova = arquivos.get(f'foto_ref_{i}') if arquivos is not None else None
        if nova is not None and nova.filename and modelo is not None \
                and (linha.get('texto') or '').strip():
            linha['foto_ref'] = servico.guardar_referencia(modelo, nova)
        linhas.append(linha)

    def ordem(par):
        i, linha = par
        bruto = str(linha.get('ordem') or '').strip()
        return (int(bruto) if bruto.isdigit() else 1000 + i, i)
    return [linha for _i, linha in sorted(enumerate(linhas), key=ordem)]


def acao_publicar(mid, dados, arquivos):
    m = _modelo(mid, montar=True)
    try:
        itens = servico.normalizar_itens(_itens_do_formulario(dados, arquivos, m), modelo=m)
        v, publicou = servico.publicar(m, itens, dados, current_user)
        m.is_active = True
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.modelo', mid=m.id)
    flash(f'Versão {v.numero} publicada. As tarefas geradas daqui em diante usam esta '
          'versão; o que já foi feito continua com as perguntas da época.' if publicou
          else 'Nada mudou: a versão publicada continua a mesma.', 'success')
    return url_for('rotas.modelo', mid=m.id)


# ── POP / FIT do checklist ────────────────────────────────────────────────


def acao_anexar_documento(mid, arquivos):
    m = _modelo(mid, montar=True)
    return _gravar(servico.anexar_documento, m, arquivos.get('arquivo'), current_user,
                   sucesso=lambda d: f'"{d.nome}" guardado. Quem faz o checklist vê o resumo '
                   'e pode abrir o documento completo.',
                   destino=url_for('rotas.modelo', mid=m.id))


def acao_mudar_documento(did, acao):
    from facilities.rotas.models import ChecklistDocumento
    doc = db.get_or_404(ChecklistDocumento, did)
    m = _modelo(doc.modelo_id, montar=True)
    if not doc.is_active or acao not in ('cliente', 'interno', 'retirar') \
            or (acao == 'cliente' and m.client_id is None):
        abort(404)
    if acao == 'retirar':
        # Sai de uso, mas o registro e o arquivo ficam (nada se perde).
        doc.is_active = False
        msg = f'"{doc.nome}" retirado do checklist.'
    else:
        doc.visivel_cliente = acao == 'cliente'
        msg = (f'"{doc.nome}" agora aparece no portal do cliente.' if doc.visivel_cliente
               else f'"{doc.nome}" voltou a ser só da equipe.')
    db.session.commit()
    flash(msg, 'success')
    return url_for('rotas.modelo', mid=m.id)


def enviar_documento(doc):
    """Entrega o POP/FIT para baixar (nunca abre no navegador como página)."""
    from facilities.core.anexos import storage
    try:
        dados = storage().load(doc.storage_key)
    except Exception:
        abort(404)
    resp = send_file(io.BytesIO(dados), mimetype=doc.mime or 'application/octet-stream',
                     as_attachment=True, download_name=doc.nome)
    return resp


@bp.get('/rotas/documentos/<int:did>')
@login_required
def documento(did):
    """O documento completo. Quem executa o checklist (pelo aplicativo) também
    abre: a regra é a da carteira do local; o da biblioteca é da Trino."""
    from facilities.rotas.models import ChecklistDocumento
    doc = db.get_or_404(ChecklistDocumento, did)
    if not doc.is_active:
        abort(404)
    if doc.modelo.client_id is not None:
        require_client(doc.modelo.client_id)
    return enviar_documento(doc)


# ── Feriados do local ─────────────────────────────────────────────────────


def contexto_feriados(cid, bruto):
    from facilities.rotas import feriados as fer
    loc = _local(cid)
    # N4: o ano que não é ano é recusado com o motivo (400) — não vira o ano
    # de hoje em silêncio; sem ano no endereço, o de hoje.
    ano = tempo.ler_ano(bruto, 'O ano dos feriados', vazio=tempo.hoje().year)
    rotas_param = (Rota.query.filter_by(client_id=loc.id, is_active=True,
                                        funciona_em_feriado=False).order_by(Rota.nome).all())
    return dict(local=loc, ano=ano, lista=fer.do_ano(loc.id, ano), hoje=tempo.hoje(),
                rotas_param=rotas_param, pode_montar=_pode_montar())


def acao_criar_feriado(cid, dados):
    from facilities.rotas import feriados as fer
    loc = _local(cid, montar=True)
    try:
        f = fer.cadastrar(loc, dados, current_user)
        db.session.commit()
    except fer.FeriadoInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
        return url_for('rotas.feriados', cid=loc.id)
    flash(f'{f.nome} ({f.data.strftime("%d/%m/%Y")}) cadastrado. As rotas que não funcionam em '
          'feriado não geram tarefa nesse dia.', 'success')
    _replanejar_local(loc)
    return url_for('rotas.feriados', cid=loc.id, ano=f.data.year)


def acao_remover_feriado(cid, fid):
    from facilities.rotas import feriados as fer
    loc = _local(cid, montar=True)
    try:
        f = fer.remover(loc, fid)
        ano = f.data.year
        db.session.commit()
    except fer.FeriadoInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
        return url_for('rotas.feriados', cid=loc.id)
    flash('Feriado removido.', 'success')
    _replanejar_local(loc)
    return url_for('rotas.feriados', cid=loc.id, ano=ano)


def _replanejar_local(loc):
    """Feriado novo (ou tirado) hoje ou amanhã muda a agenda já gerada."""
    for r in Rota.query.filter_by(client_id=loc.id, funciona_em_feriado=False):
        servico.replanejar(r)
    db.session.commit()


# ── Rotas, itens e escala ─────────────────────────────────────────────────


def acao_criar_rota(cid, dados):
    loc = _local(cid, montar=True)
    try:
        r = servico.salvar_rota(loc, None, _com_dias(dados))
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.local', cid=loc.id)
    servico.replanejar(r)
    db.session.commit()
    flash('Rota criada. Agora inclua as atividades (ponto, checklist e horários) e escale '
          'quem executa.', 'success')
    return url_for('rotas.rota', rid=r.id)


def _com_dias(form):
    dados = form.to_dict()
    dados['dias_semana'] = ''.join(form.getlist('dias_semana'))
    return dados


# ── Rota modelo: mais um turno, e a cópia para outra operação ────────────


def acao_criar_turno(rid, dados):
    """"Incluir turno": as mesmas áreas, QR e checklists; horário, responsável
    e registros próprios."""
    r = _rota(id_do_caminho(rid), montar=True)
    volta = url_for('rotas.local', cid=r.client_id)
    try:
        nova = roteiros.novo_turno(r, _com_dias(dados))
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return volta
    except IntegrityError:
        db.session.rollback()
        flash(JA_GRAVADO, 'danger')
        return volta
    areas = len(servico.itens_ativos(nova))
    flash(f'Turno "{nova.turno}" incluído com {plural(areas, "atividade", "atividades")} da '
          'mesma rota (nenhuma área ou QR novo). Confira os horários e diga quem faz em "Quem '
          'executa".', 'success')
    _replanejar(nova)
    return url_for('rotas.rota', rid=nova.id)


def acao_copiar_rota(rid, dados):
    """"Copiar para outra operação": exige montar rotas NAS DUAS operações."""
    r = _rota(id_do_caminho(rid), montar=True)
    volta = url_for('rotas.local', cid=r.client_id)
    bruto = str(dados.get('destino_id') or '').strip()
    if not bruto:
        flash('Escolha a operação de destino.', 'danger')
        return volta
    # Id que não é número ou não cabe na coluna é operação que não existe.
    destino = _local(id_do_caminho(int(bruto) if bruto.isascii() and bruto.isdigit()
                                   and len(bruto) <= 9 else 0), montar=True)
    try:
        _modelo_novo, novas, resumo = roteiros.copiar_para_operacao(r, destino, current_user)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return volta
    except IntegrityError:
        db.session.rollback()
        flash(JA_GRAVADO, 'danger')
        return volta
    for nova in novas:
        try:
            servico.replanejar(nova)
            db.session.commit()
        except Exception:                   # noqa: BLE001 — a cópia já valeu
            db.session.rollback()
            current_app.logger.exception('replanejar a rota %s falhou', nova.id)
    flash(f'Rota copiada para {destino.name}: {plural(len(novas), "turno", "turnos")} e '
          f'{plural(resumo["areas"], "área", "áreas")}. '
          f'{plural(resumo["reaproveitadas"], "área já existia", "áreas já existiam")} lá; '
          f'{plural(resumo["pontos"], "ponto com QR novo", "pontos com QR novos")} para imprimir '
          f'e {plural(resumo["checklists"], "checklist copiado", "checklists copiados")}. '
          'Falta dizer quem faz cada turno.', 'success')
    if resumo['sem_anexo']:
        flash('As fotos de referência e os POP/FIT que são só da operação de origem não foram '
              'copiados. Anexe os desta operação no checklist.', 'warning')
    return url_for('rotas.local', cid=destino.id)


def contexto_rota(rid):
    r = _rota(rid)
    pontos = (PontoInspecao.query.filter_by(client_id=r.client_id, is_active=True)
              .order_by(PontoInspecao.nome).all())
    modelos = (ChecklistModelo.query.filter_by(client_id=r.client_id, is_active=True)
               .order_by(ChecklistModelo.nome).all())
    # Teste de estresse 3: o checklist que cada ponto já tem e o modelo que
    # ele pede (pelo nome, pelo ambiente ou pelo setor) — para a inclusão
    # "automática" e para o alerta de checklist que não combina.
    from facilities.cadastros import centros
    return dict(rota=r, pontos=pontos, modelos=[m for m in modelos if m.versao_atual],
                do_ponto={p.id: centros.para_a_rota(p) for p in pontos},
                # Teste de estresse 4: a linha (ativa) com checklist LEGADO,
                # diferente do que o ponto pede — a tela marca e deixa acertar.
                divergencias={it.id: centros.divergencia_da_linha(it)
                              for it in r.itens if it.is_active},
                origem_do_modelo=centros.modelo_de_origem, curto=centros._curto,
                automatico=servico.CHECKLIST_AUTOMATICO,
                pessoas=servico.pessoas_do_local(r.client_id),
                pode_montar=_pode_montar(), dias=servico.DIAS_DA_SEMANA,
                # N9: sem ninguém para escalar, a tela diz por quê e o que fazer.
                sem_quem_escalar=servico.SEM_QUEM_ESCALAR,
                hoje=tempo.hoje().isoformat(), agenda=servico.agenda_de_hoje(r),
                # Teste 360: "hoje" só quando a rota roda hoje (dia da semana,
                # feriado, rota e área ativas) — ``servico.hoje_dos_itens``.
                hoje_dos_itens=servico.hoje_dos_itens(r))


def acao_editar_rota(rid, dados):
    r = _rota(rid, montar=True)
    return _gravar(servico.salvar_rota, r.local, r, _com_dias(dados),
                   sucesso='Rota atualizada. Vale a partir de agora.',
                   destino=url_for('rotas.rota', rid=r.id), replanejar=r)


def acao_ativo_rota(rid, dados):
    r = _rota(rid, montar=True)
    r.is_active = dados.get('ativo') == '1'
    db.session.commit()
    if roteiros.outros_turnos(r):
        flash('Turno reativado.' if r.is_active else
              'Turno desativado: não gera mais tarefas (o histórico fica). Os outros turnos '
              'continuam como estão.', 'success')
    else:
        flash('Rota reativada.' if r.is_active else
              'Rota desativada: não gera mais tarefas (o histórico fica).', 'success')
    _replanejar(r)
    return url_for('rotas.rota', rid=r.id)


def acao_criar_item(rid, dados):
    """"+ Incluir pontos na rota" (teste de estresse 3): com o checklist
    "automático", cada ponto entra com o checklist DELE (o da área; sem
    nenhum, o que o nome, o ambiente ou o setor pedem); com um checklist
    escolhido à mão, a tela alerta os pontos em que ele não combina. O recado
    conta o que entrou de fato."""
    from facilities.cadastros import centros
    r = _rota(rid, montar=True)
    ids = dados.getlist('ponto_id')
    campos = _com_dias(dados)
    automatico = str(campos.get('modelo_id') or '').strip() == servico.CHECKLIST_AUTOMATICO

    def incluir():
        if len(ids) > 1:
            return servico.salvar_itens_em_lote(r, ids, campos, current_user)
        return [servico.salvar_item(r, None, campos, current_user)]
    return _gravar(incluir,
                   sucesso=lambda itens: servico.recado_da_inclusao(itens, automatico),
                   alerta=centros.alerta_da_inclusao,
                   destino=url_for('rotas.rota', rid=r.id), replanejar=r,
                   nos_turnos='Entrou também nos turnos {turnos}, com os mesmos horários '
                              'contados a partir do início de cada turno. Confira em cada um.')


def acao_editar_item(rid, iid, dados):
    from facilities.cadastros import centros
    r = _rota(rid, montar=True)
    it = db.get_or_404(RotaItem, iid)
    if it.rota_id != r.id:
        abort(404)
    if dados.get('ativo') in ('0', '1'):
        ativo = dados.get('ativo') == '1'
        mexidos = roteiros.ativar_area(r, it, ativo)
        db.session.commit()
        flash('Atividade reativada.' if ativo else 'Atividade tirada da rota.', 'success')
        _replanejar(r)
        _replanejar_turnos(mexidos, 'Voltou também nos turnos {turnos}.' if ativo else
                           'Saiu também dos turnos {turnos}: a área é do modelo da rota. O que '
                           'já foi feito continua no histórico.')
        return url_for('rotas.rota', rid=r.id)
    return _gravar(servico.salvar_item, r, it, _com_dias(dados), current_user,
                   alerta=lambda item: centros.alerta_da_inclusao([item]),
                   sucesso='Atividade atualizada.', destino=url_for('rotas.rota', rid=r.id),
                   replanejar=r,
                   nos_turnos='Área, checklist, ordem e tempo previsto são do modelo: mudaram '
                              'também nos turnos {turnos}. Os horários deles ficaram como estavam.')


def _recado_do_acerto(acertadas, outras, recusas):
    """Os recados do acerto de checklist (teste de estresse 4): o que mudou e
    o que ficou como estava, com o porquê."""
    if acertadas:
        flash(plural(acertadas, 'linha passou', 'linhas passaram')
              + ' para o checklist que o ponto pede. As tarefas que ainda não começaram já '
              'saem com ele; o que já foi feito ficou como estava.'
              + (' ' + plural(outras, 'linha de outra rota da operação, da mesma área, mudou',
                              'linhas de outras rotas da operação, da mesma área, mudaram')
                 + ' junto.' if outras else ''), 'success')
    for frase in recusas[:5]:
        flash(frase, 'warning')
    if len(recusas) > 5:
        flash('E mais ' + plural(len(recusas) - 5, 'linha que não pôde ser acertada',
                                 'linhas que não puderam ser acertadas') + '.', 'warning')


def acao_acertar_checklist(rid, iid=None):
    """Teste de estresse 4: a gestão passa a linha de rota com checklist
    divergente (``iid``) — ou todas as da rota — para o checklist que o ponto
    pede. Só a gestão, só no local dela (a mesma porta de mexer na rota)."""
    from facilities.cadastros import centros
    from facilities.cadastros.servico import CadastroInvalido
    # Id que não cabe na coluna é registro que não existe: 404, nunca 500.
    r = _rota(id_do_caminho(rid), montar=True)
    destino = url_for('rotas.rota', rid=r.id)
    try:
        if iid is not None:
            it = db.get_or_404(RotaItem, id_do_caminho(iid))
            if it.rota_id != r.id:
                abort(404)
            _m, outras = centros.acertar_linha(it, current_user)
            acertadas, recusas = 1, []
        else:
            acertadas, outras, recusas = centros.acertar_rota(r, current_user)
            if not acertadas and not recusas:
                flash('Nenhuma linha desta rota está com checklist divergente.', 'info')
                return destino
        db.session.commit()
    except (CadastroInvalido, RegraDaRota) as erro:
        db.session.rollback()
        flash(getattr(erro, 'mensagem', None) or str(erro), 'danger')
        return destino
    _recado_do_acerto(acertadas, outras, recusas)
    if acertadas:
        _replanejar(r)
        _replanejar_turnos(_turnos_mexidos(list(r.itens)),
                           'O checklist é do modelo: mudou também nos turnos {turnos}.')
    return destino


def acao_criar_escala(rid, dados):
    r = _rota(rid, montar=True)
    return _gravar(servico.salvar_escala, r, _com_dias(dados),
                   sucesso=lambda e: f'{e.nome} entrou na escala desta rota.',
                   destino=url_for('rotas.rota', rid=r.id), replanejar=r)


def acao_encerrar_escala(rid, eid):
    r = _rota(rid, montar=True)
    e = db.get_or_404(RotaEscala, eid)
    if e.rota_id != r.id:
        abort(404)
    e.is_active = False
    db.session.commit()
    flash(f'Escala de {e.nome} encerrada. O que ela já fez continua com o nome dela; '
          'as tarefas que ainda não começaram passam para a escala atual.', 'success')
    _replanejar(r)
    return url_for('rotas.rota', rid=r.id)


# ── Acompanhamento ────────────────────────────────────────────────────────


def contexto_dia(cid, bruto):
    loc = _local(cid)
    # N4: a data que não é data é recusada com o motivo (400) — a tela não
    # mostra o dia de hoje no lugar do dia pedido. Sem data no endereço, hoje.
    d = tempo.ler_dia(bruto, 'A data do acompanhamento', vazio=tempo.hoje())
    if d == tempo.hoje():
        servico.garantir_hoje([loc.id])
        db.session.commit()
    tarefas = servico.tarefas_do_dia([loc.id], d)
    agora = datetime.utcnow()
    no_prazo, base, pct = servico.aderencia(tarefas, agora)
    extras = (Execucao.query.filter(Execucao.client_id == loc.id, Execucao.extra.is_(True))
              .filter(Execucao.concluida_em >= tempo.para_utc(d, datetime.min.time()))
              .order_by(Execucao.concluida_em).all())
    extras = [e for e in extras if tempo.local(e.concluida_em).date() == d]
    inicio_do_dia = tempo.para_utc(d, datetime.min.time())
    # Os avisos do dia e os que continuam em aberto (de qualquer dia). O
    # recorte é feito na consulta: antes vinham só os 200 mais novos da
    # operação e o filtro era depois — o aviso antigo em aberto sumia da tela
    # quando havia mais de 200 depois dele.
    ocors = (OcorrenciaPublica.query.filter(
        OcorrenciaPublica.client_id == loc.id,
        db.or_(OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO),
               db.and_(OcorrenciaPublica.criada_em >= inicio_do_dia,
                       OcorrenciaPublica.criada_em < inicio_do_dia + timedelta(days=1))))
        .order_by(OcorrenciaPublica.criada_em.desc()).all())
    elogios = (ElogioPublico.query.filter(ElogioPublico.client_id == loc.id,
                                          ElogioPublico.criado_em >= inicio_do_dia,
                                          ElogioPublico.criado_em < inicio_do_dia
                                          + timedelta(days=1))
               .order_by(ElogioPublico.criado_em.desc()).all())
    return dict(local=loc, data=d, tarefas=tarefas, agora=agora,
                situacao=servico.situacao, situacoes=SITUACOES,
                motivos=MOTIVOS_NAO_REALIZADA, extras=extras,
                aderencia={'no_prazo': no_prazo, 'base': base, 'pct': pct},
                ocorrencias=ocors, tipos_ocorrencia=TIPOS_OCORRENCIA_PUBLICA,
                elogios=elogios, motivos_troca=MOTIVOS_TROCA,
                situacoes_ocorrencia=SITUACOES_OCORRENCIA,
                atrasada=ocorrencias.atrasada,
                presencas=presenca.da_rota_no_dia(loc.id, d),
                chegadas=chegadas.do_dia(loc.id, d),
                entrada=chegadas.ponto_de_entrada(loc.id),
                pode_atender=_perfil() in servico.PERFIS_QUE_EXECUTAM)


@bp.post('/rotas/locais/<int:cid>/chegadas')
@login_required
def liberar_chegada(cid):
    """A gestão libera a chegada de alguém no dia (o QR da entrada não pôde
    ser lido). Formulário: ``user_id`` e ``data`` (opcional, hoje)."""
    loc = _local(cid, montar=True)
    dados = request.form if request.form else (request.get_json(silent=True) or {})
    from facilities.telas.estreia import url_nova
    try:
        uid = int(str(dados.get('user_id') or '').strip() or 0)
    except ValueError:
        uid = 0
    # N4: gravação com data inválida é recusa, com o motivo — antes a data
    # errada virava "hoje" e a chegada era liberada no dia errado.
    try:
        dia = tempo.ler_dia(dados.get('data'), 'A data da chegada')
    except tempo.DataInvalida as erro:
        flash(str(erro), 'danger')
        return redirect(url_nova('rotas.dia', cid=loc.id))
    destino = url_nova('rotas.dia', cid=loc.id, data=dia.isoformat() if dia else None)
    try:
        c, nova = chegadas.liberar(current_user, uid, loc, dia)
        db.session.commit()
    except RegraDaRota as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return redirect(destino)
    flash(f'Chegada de {c.pessoa.name} liberada para {c.data.strftime("%d/%m/%Y")}.' if nova
          else f'{c.pessoa.name} já tinha chegada registrada em {c.data.strftime("%d/%m/%Y")}.',
          'success')
    return redirect(destino)


def _execucao(eid):
    ex = db.get_or_404(Execucao, eid)
    permitidos = allowed_client_ids_or_none()
    if permitidos is not None and ex.client_id not in permitidos:
        raise Forbidden('Esta execução é de uma operação que não está entre as suas.')
    if not (_pode_acompanhar() or ex.user_id == current_user.id):
        raise Forbidden('Sem acesso a esta execução.')
    return ex


def contexto_execucao(eid):
    ex = _execucao(eid)
    return dict(ex=ex, itens=servico.itens_da_versao(ex.versao),
                respostas=servico.respostas_vigentes(ex),
                originais=json.loads(ex.respostas_json or '{}'),
                pode_corrigir=current_user.e_gestao(), motivos_troca=MOTIVOS_TROCA)


def acao_corrigir(eid, dados):
    ex = _execucao(eid)
    novas = {k[len('r_'):]: v for k, v in dados.items() if k.startswith('r_')}
    return _gravar(servico.corrigir, ex, current_user, dados.get('motivo'), novas,
                   sucesso='Correção registrada. A resposta original continua na trilha.',
                   destino=url_for('rotas.execucao', eid=ex.id))


def acao_chamado_da_nc(nid):
    nc = db.get_or_404(NaoConformidade, nid)
    ex = _execucao(nc.execucao_id)
    from facilities.chamados.servico import RecusaChamado
    try:
        servico.abrir_chamado_da_nc(nc, current_user)
        db.session.commit()
    except RecusaChamado as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
        return url_for('rotas.execucao', eid=ex.id)
    return url_for('chamados.ver', chamado_id=nc.chamado_id)


@bp.get('/rotas/fotos/<int:fid>')
@login_required
def foto(fid):
    from facilities.core.anexos import storage
    f = db.get_or_404(ExecucaoFoto, fid)
    _execucao(f.execucao_id)
    try:
        dados = storage().load(f.storage_key)
    except Exception:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype=f.mime or 'image/jpeg')


# O agendador por HTTP (``POST /rotas/agendador``) foi desligado (decisão do
# dono, 05/11/2026, R9): a rodada roda só pelo comando
# ``flask --app facilities agendador rodar`` (o Cron do Railway). Uma rota
# aberta à internet, sem CSRF e sem limite, ligada por uma variável de
# ambiente, era risco sem uso.


# ── Aplicativo: o turno de quem está no posto ─────────────────────────────

def _dados_do_turno(locais):
    """Tudo que a tela "Meu turno" precisa, também SEM internet: as tarefas
    de hoje, os checklists delas e os pontos (pelo código do QR)."""
    ids = [c.id for c in locais]
    servico.garantir_hoje_e_gravar(locais)
    hoje = tempo.hoje()
    tarefas = []
    for d in (hoje - timedelta(days=1), hoje):
        tarefas += servico.tarefas_do_dia(ids, d)
    agora = datetime.utcnow()
    vivas = [t for t in tarefas if t.fim_do_turno >= agora or t.data == hoje]
    versoes, pontos = {}, {}
    for t in vivas:
        versoes[t.versao_id] = t.versao
    from sqlalchemy.orm import selectinload
    from facilities.cadastros.models import Ambiente, Setor
    for p in (PontoInspecao.query.filter(PontoInspecao.client_id.in_(ids or [-1]),
                                         PontoInspecao.is_active.is_(True))
              .options(selectinload(PontoInspecao.ambiente).selectinload(Ambiente.setor)
                       .selectinload(Setor.local))):
        pontos[p.codigo_qr] = p
    modelos = (ChecklistModelo.query.filter(ChecklistModelo.client_id.in_(ids or [-1]),
                                            ChecklistModelo.is_active.is_(True))
               .options(selectinload(ChecklistModelo.versoes)).all())
    extras_do_local = {}
    for m in modelos:
        if m.versao_atual:
            extras_do_local.setdefault(m.client_id, []).append(m.versao_atual.id)
    for m in modelos:
        if m.versao_atual:
            versoes[m.versao_atual.id] = m.versao_atual
    # O escopo de cada área (27/10/2026): os checklists das rotas que passam
    # pelo ponto. Na área fora da rota, é o que abre (em vez da lista inteira
    # dos checklists do local).
    vigente = {m.id: m.versao_atual.id for m in modelos if m.versao_atual}
    # O checklist da própria área (cadastro simplificado) vem primeiro.
    escopo = {p.id: [vigente[p.checklist_id]] for p in pontos.values()
              if p.checklist_id in vigente}
    for pid, mid in (db.session.query(RotaItem.ponto_id, RotaItem.modelo_id)
                     .join(Rota, Rota.id == RotaItem.rota_id)
                     .filter(Rota.client_id.in_(ids or [-1]), Rota.is_active.is_(True),
                             RotaItem.is_active.is_(True))
                     .order_by(RotaItem.rota_id, RotaItem.ordem)):
        vid = vigente.get(mid)
        if vid and vid not in escopo.setdefault(pid, []):
            escopo[pid].append(vid)

    # Fase 5: as ordens preventivas em aberto que a pessoa pode atender.
    from facilities.chamados.models import ORIGEM_PREVENTIVA, STATUS_EM_ABERTO, Chamado
    from facilities.chamados.servico import pode_agir
    from facilities.preventiva.servico import ordem_do_chamado
    preventivas = []
    for ch in (Chamado.query.filter(Chamado.client_id.in_(ids or [-1]),
                                    Chamado.origem == ORIGEM_PREVENTIVA,
                                    Chamado.status.in_(STATUS_EM_ABERTO))
               .order_by(Chamado.prazo)):
        ordem = ordem_do_chamado(ch)
        versao = ordem.plano.modelo.versao_atual if ordem else None
        if versao is None or not pode_agir(current_user, ch):
            continue
        versoes[versao.id] = versao
        preventivas.append({
            'id': ch.id, 'numero': ch.numero, 'titulo': ordem.plano.nome,
            'ponto': ordem.plano.ponto.codigo_qr, 'ponto_nome': ordem.plano.ponto.nome,
            'ambiente': ordem.plano.ponto.ambiente.nome, 'versao': versao.id,
            'vence': ordem.vencimento.strftime('%d/%m'),
            'atrasada': ch.atrasado(agora), 'minha': ch.responsavel_id == current_user.id,
            'responsavel_id': ch.responsavel_id})

    # Os documentos de todos os checklists que vão na tela, numa consulta só.
    from facilities.rotas.models import ChecklistDocumento
    ids_modelos = {v.modelo_id for v in versoes.values()}
    docs = {}
    for d in (ChecklistDocumento.query.filter(ChecklistDocumento.modelo_id.in_(ids_modelos or
                                                                                 [-1]),
                                              ChecklistDocumento.is_active.is_(True))
              .order_by(ChecklistDocumento.id)):
        docs.setdefault(d.modelo_id, []).append(d)

    def v_json(v):
        return {'id': v.id, 'modelo': v.modelo.nome, 'numero': v.numero,
                'procedimento': v.modelo.descricao or '', 'itens': _itens_com_referencia(v),
                'materiais': v.materiais or '', 'epi': v.epi or '',
                'documentos': [{'nome': d.nome, 'url': url_for('rotas.documento', did=d.id)}
                               for d in docs.get(v.modelo_id, [])],
                'foto_antes': v.exige_foto_antes, 'foto_depois': v.exige_foto_depois}
    return {
        'usuario': current_user.id,
        'agora': agora.isoformat() + 'Z',
        'tarefas': [{
            'id': t.id, 'ponto': t.ponto.codigo_qr, 'ponto_nome': t.ponto.nome,
            'ambiente': t.ponto.ambiente.nome, 'local': t.rota.local.name,
            'local_id': t.client_id,
            'rota': t.rota.nome, 'hora': tempo.fmt(t.previsto_para, '%H:%M'),
            'previsto': t.previsto_para.isoformat() + 'Z', 'tolerancia': t.tolerancia_min,
            'fim_turno': t.fim_do_turno.isoformat() + 'Z', 'versao': t.versao_id,
            'minha': t.user_id == current_user.id, 'escalado': t.escalado_nome,
            # Para o celular compartilhado saber, mesmo sem sinal, o que é da
            # pessoa e da rota que assumiram o aparelho.
            'rota_id': t.rota_id, 'user_id': t.user_id, 'funcionario_id': t.funcionario_id,
            'status': t.status, 'situacao': servico.situacao(t, agora),
            'tempo_previsto_min': t.item.tempo_previsto_min if t.item else None,
        } for t in vivas],
        'versoes': {str(k): v_json(v) for k, v in versoes.items()},
        'pontos': {codigo: {'id': p.id, 'nome': p.nome, 'ambiente': p.ambiente.nome,
                            'descricao': p.descricao or '', 'local': p.ambiente.setor.local.name,
                            'local_id': p.client_id, 'entrada': bool(p.entrada_do_local),
                            'extras': extras_do_local.get(p.client_id, []),
                            'escopo': escopo.get(p.id, [])}
                   for codigo, p in pontos.items()},
        'preventivas': preventivas,
        'motivos': MOTIVOS_NAO_REALIZADA,
        'motivos_atraso': MOTIVOS_ATRASO,
        'motivos_nao_feito': MOTIVOS_NAO_FEITO,
        # O JSON da tela sai com as chaves em ordem alfabética; os botões
        # seguem a ordem do vocabulário (o "Outro" por último).
        'motivos_atraso_ordem': list(MOTIVOS_ATRASO),
        'motivos_nao_feito_ordem': list(MOTIVOS_NAO_FEITO),
        'motivos_troca': MOTIVOS_TROCA,
        'motivos_troca_ordem': list(MOTIVOS_TROCA),
        'tolerancia_atraso_min': servico.TOLERANCIA_ATRASO_MIN,
        # Etapa 2: um cartão por local da carteira — o QR da entrada (quando o
        # local tem) e a chegada de hoje (hora), para o app abrir o turno certo.
        'locais': _locais_json(locais),
        'situacoes': SITUACOES,
        # Fase 4B: o que o público avisou pelo QR e ainda não foi resolvido.
        'ocorrencias': [{
            'id': o.id, 'ponto': o.ponto.codigo_qr, 'ponto_nome': o.ponto.nome,
            'ambiente': o.ponto.ambiente.nome, 'tipo': o.titulo,
            'minha': o.responsavel_id == current_user.id,
            'responsavel_id': o.responsavel_id,
            'responsavel': o.responsavel.name if o.responsavel else '',
            'texto': o.texto or '', 'hora': tempo.fmt(o.criada_em, '%H:%M'),
            'status': o.status, 'prazo': tempo.fmt(o.prazo, '%H:%M') if o.prazo else '',
            'atrasada': ocorrencias.atrasada(o, agora),
        } for o in ocorrencias.abertas(ids)],
    }


def _locais_json(locais):
    """Um cartão por local. A entrada e a chegada de hoje de todos os locais
    saem em duas consultas (o gerente tem dezenas de locais)."""
    entradas, chegadas_hoje = chegadas.dos_locais(current_user, [c.id for c in locais])
    operadores = chegadas.dos_operadores(current_user, [c.id for c in locais])
    saida = []
    for c in locais:
        entrada = entradas.get(c.id)
        chegada = chegadas_hoje.get(c.id)
        saida.append({'id': c.id, 'nome': c.name,
                      'entrada': entrada.codigo_qr if entrada else None,
                      'entrada_nome': entrada.nome if entrada else None,
                      'chegada': ({'id': chegada.id, 'hora': tempo.fmt(chegada.chegou_em, '%H:%M')}
                                  if chegada else None)})
        # Celular compartilhado: só quando alguém chegou em nome próprio.
        if operadores.get(c.id):
            saida[-1]['chegadas_operadores'] = operadores[c.id]
    return saida


def _itens_com_referencia(versao):
    """Os itens da versão com o endereço da foto de referência (quando há)."""
    itens = []
    for it in servico.itens_da_versao(versao):
        it = dict(it)
        if it.get('foto_ref'):
            it['foto_ref_url'] = url_for('rotas.referencia', vid=versao.id, codigo=it['codigo'])
        it.pop('foto_ref', None)
        itens.append(it)
    return itens


@bp.get('/rotas/referencias/<int:vid>/<codigo>')
@login_required
def referencia(vid, codigo):
    """A foto de "como deve ficar" de um item do checklist. A da biblioteca
    da Trino é genérica (sem dado de cliente); a do local segue a carteira."""
    from facilities.core.anexos import storage
    from facilities.rotas.models import ChecklistVersao
    v = db.get_or_404(ChecklistVersao, vid)
    if v.modelo.client_id is not None:
        require_client(v.modelo.client_id)
    chave = next((it.get('foto_ref') for it in servico.itens_da_versao(v)
                  if it.get('codigo') == codigo), None)
    if not chave:
        abort(404)
    try:
        dados = storage().load(chave)
    except Exception:
        abort(404)
    ext = chave.rsplit('.', 1)[-1]
    tipo = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}.get(ext, 'image/jpeg')
    resp = send_file(io.BytesIO(dados), mimetype=tipo)
    return resp


def _api_erro(erro):
    db.session.rollback()
    return jsonify(erro.como_json()), erro.codigo


@bp.post('/app/api/chegada')
@login_required
def api_chegada():
    """A pessoa confirmou a chegada pelo QR da ENTRADA: registra a chegada do
    dia (idempotente). ``{'ponto': <QR>, 'selo_leitura': <opcional>, 'gps':
    {'lat', 'lng', 'precisao'} | {'erro': 'negado' | 'indisponivel'}}``.

    Só registra com a posição válida do celular (``chegadas.registrar``); sem
    ela, 409 com ``motivo='sem_localizacao'``, o motivo e o que fazer."""
    dados = request.get_json(silent=True) or {}
    ponto = PontoInspecao.query.filter_by(codigo_qr=str(dados.get('ponto') or '')[:32]).first()
    if ponto is None:
        return jsonify({'error': 'QR não reconhecido.'}), 404
    require_client(ponto.client_id)
    lido = servico._hora_da_leitura(dados.get('selo_leitura'), current_user, ponto)
    quando = lido or datetime.utcnow()
    try:
        c, nova = chegadas.registrar(current_user, ponto, quando,
                                     com_camera=dados.get('com_camera', True),
                                     gps_bruto=dados.get('gps'),
                                     assumido=celular.resolver(current_user, ponto.client_id,
                                                               dados))
        db.session.commit()
    except RegraDaRota as erro:
        resposta = _api_erro(erro)
        if erro.extra.get('gps') == 'fora':
            # A tentativa de fora do raio não registra a chegada, mas quem
            # supervisiona a operação fica sabendo (um aviso por pessoa e dia).
            chegadas.avisar_tentativa_de_fora(current_user, ponto, quando)
            db.session.commit()
        return resposta
    return jsonify({'ok': True, 'nova': nova,
                    'chegada': {'id': c.id, 'local': c.client_id, 'data': c.data.isoformat(),
                                'hora': tempo.fmt(c.chegou_em, '%H:%M'),
                                'com_camera': c.com_camera}}), 201 if nova else 200


@bp.get('/app/api/turno')
@login_required
def api_turno():
    """O turno de hoje da pessoa no local ``?local=<id>`` (o do QR lido)."""
    bruto = str(request.args.get('local') or request.args.get('client_id') or '').strip()
    if not bruto.isdigit():
        return jsonify({'error': 'Escolha a operação.'}), 400
    try:
        # ``operando``: o celular compartilhado, com alguém escolhido — vêm as
        # tarefas de todos, para a tela saber quais são da rota assumida.
        dados = servico.turno_de_hoje(current_user, int(bruto),
                                      operando=request.args.get('operando') == '1')
        db.session.commit()
    except RegraDaRota as erro:
        return _api_erro(erro)
    return jsonify(dados)


@bp.get('/app/api/materiais')
@login_required
def api_materiais():
    """O catálogo de materiais para o "Faltou material" de um item
    (``?local=<id>``): [{id, nome}], primeiro os que o local já tem em
    estoque, depois os demais do catálogo."""
    from facilities.materiais import servico as materiais
    from facilities.materiais.models import Material
    bruto = str(request.args.get('local') or '').strip()
    if not bruto.isdigit():
        return jsonify({'error': 'Escolha a operação.'}), 400
    require_client(int(bruto))
    import unicodedata
    no_local = set(materiais.saldos(int(bruto)))
    todos = Material.query.filter_by(is_active=True).all()

    def chave(m):            # sem acento: "Água" fica perto de "Agua", não no fim
        nome = unicodedata.normalize('NFKD', m.nome).encode('ascii', 'ignore').decode().lower()
        return (m.id not in no_local, nome)
    return jsonify([{'id': m.id, 'nome': m.nome, 'unidade': m.unidade, 'no_local': m.id in no_local}
                    for m in sorted(todos, key=chave)])


@bp.post('/app/api/leitura')
@login_required
def api_leitura():
    """O QR lido COM sinal: devolve o selo com a hora do servidor."""
    dados = request.get_json(silent=True) or {}
    ponto = PontoInspecao.query.filter_by(codigo_qr=str(dados.get('ponto') or '')).first()
    if ponto is None:
        return jsonify({'error': 'QR não reconhecido.'}), 404
    require_client(ponto.client_id)
    return jsonify({'selo': servico.registrar_leitura(current_user, ponto),
                    'hora': tempo.fmt(datetime.utcnow(), '%H:%M')})


@bp.post('/app/api/execucoes')
@login_required
def api_execucao():
    """A execução: ``corpo`` (JSON) e as fotos (antes, depois, item:<código>)."""
    try:
        dados = json.loads(request.form.get('corpo') or '{}')
    except ValueError:
        return jsonify({'error': 'Envio ilegível. Tente de novo.'}), 400
    fotos = {}
    for chave in request.files:
        fotos[chave] = [f for f in request.files.getlist(chave) if f and f.filename]
    try:
        ex, nova = servico.registrar_execucao(current_user, dados, fotos)
        db.session.commit()
    except RegraDaRota as erro:
        return _api_erro(erro)
    t = ex.tarefa
    return jsonify({'id': ex.id, 'nova': nova, 'status': t.status if t else 'extra',
                    'duracao_min': ex.duracao_min, 'motivo_atraso': ex.motivo_atraso,
                    'pedidos_insumo': [p.id for p in getattr(ex, 'pedidos_de_insumo', ())],
                    'situacao': SITUACOES.get(t.status) if t else (
                        'Preventiva feita — a ordem ficou resolvida' if ex.chamado_id
                        else f'Registrada como atividade extra ({ex.virou_extra})'
                        if getattr(ex, 'virou_extra', None) else 'Atividade extra'),
                    'nao_conformes': ex.n_nao_conformes}), 201 if nova else 200


@bp.post('/app/api/tarefas/<int:tid>/nao-realizada')
@login_required
def api_nao_realizada(tid):
    t = db.get_or_404(TarefaDia, tid)
    dados = request.get_json(silent=True) or {}
    from facilities.chamados.servico import RecusaChamado
    try:
        servico.marcar_nao_realizada(t, current_user, dados.get('motivo'), dados.get('texto'),
                                     abrir_chamado=bool(dados.get('abrir_chamado')),
                                     operando=dados)
        db.session.commit()
    except RegraDaRota as erro:
        return _api_erro(erro)
    except RecusaChamado as erro:
        db.session.rollback()
        return jsonify({'error': erro.mensagem}), 400
    return jsonify({'ok': True, 'chamado_id': t.chamado_id})
