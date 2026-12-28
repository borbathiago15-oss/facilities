"""Chamados / ordens de serviço: a lista, abrir, o detalhe e as ações.

Formulários comuns (POST + redirect): funcionam no celular do posto sem
depender de JavaScript, e o botão "voltar" não reenvia nada.
"""
import io
import uuid
from datetime import datetime

from flask import (Blueprint, abort, flash, send_file, url_for)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from facilities.extensions import db
from facilities.core.acesso import (ID_MAXIMO, allowed_client_ids_or_none, clientes_visiveis,
                                    module_required)
from facilities.core.anexos import (ANEXO_ASSINATURA, ANEXO_MAX, ANEXO_TIPOS,
                                    foto_leve, imagem_aceitavel, storage)
from facilities.chamados import servico
from facilities.rotas import celular
from facilities.rotas.servico import RegraDaRota
from facilities.chamados.models import (
    CATEGORIAS, FILA_DA_CATEGORIA, FILAS, ORDEM_DA_PRIORIDADE, PRIORIDADES, RESOLVIDO, STATUS,
    STATUS_CONTA_PRAZO, STATUS_EM_ABERTO,
    STATUS_ENCERRADOS, Chamado, ChamadoAnexo)

bp = Blueprint('chamados', __name__, url_prefix='/chamados')
MODULO = 'chamados'

VISOES = {
    'abertos': 'Em aberto',
    'atrasados': 'Atrasados',
    # Teste 360 (27/12/2026): o chamado em aberto sem ninguém que possa
    # atender (nunca atribuído, ou no nome de quem foi desativado ou perdeu a
    # operação) tem a aba dele — e o contador no topo.
    'sem_responsavel': 'Sem responsável',
    'meus': 'Comigo',
    'confirmar': 'Aguardando confirmação',
    'todos': 'Todos',
}
# Só a aba "Todos" é cortada (os mais recentes primeiro). As abas de
# trabalho — em aberto, atrasados, comigo, aguardando confirmação — mostram
# TUDO o que pede ação: cortar antes de ordenar sumia justamente com o
# atrasado antigo, que o cartão do topo continuava contando.
POR_PAGINA = 100
ANEXOS_POR_ENVIO = 6


def _chamado_autorizado(chamado_id, travar=False):
    """O chamado, se esta pessoa pode vê-lo (404/403 senão).

    ``travar``: para ALTERAR — carrega com a trava de linha
    (``servico.chamado_para_alterar``), e o pedido concorrente espera este
    gravar antes de ler o estado.
    """
    if travar:
        ch = servico.chamado_para_alterar(chamado_id)
        if ch is None:
            abort(404)
    else:
        ch = db.get_or_404(Chamado, chamado_id)
    if not servico.pode_ver(current_user, ch):
        abort(403)
    return ch


def _ordem_de_urgencia(agora):
    """O que pede ação primeiro: atrasado, depois a prioridade, depois o
    prazo mais próximo — calculado NO BANCO, para valer sobre a lista inteira
    e não sobre um pedaço já cortado."""
    atrasado = db.case((db.and_(Chamado.status.in_(STATUS_CONTA_PRAZO),
                                Chamado.prazo.isnot(None), Chamado.prazo < agora), 0),
                       else_=1)
    prioridade = db.case(ORDEM_DA_PRIORIDADE, value=Chamado.prioridade, else_=9)
    return (atrasado, prioridade, Chamado.prazo.is_(None), Chamado.prazo, Chamado.id)


# As telas (React, Fase 4a: ``/novo/chamados/...`` e
# ``/api/v1/chamados/...``) saem destas funções: ``contexto_*`` monta os
# dados da página; ``acao_*`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta. As checagens de acesso moram nelas (o
# decorador ``module_required`` fica nas rotas da tela e da API).


def contexto_index(args):
    contratos = clientes_visiveis()
    cid = args.get('client_id', type=int)
    if cid and cid not in {c.id for c in contratos}:
        abort(403)
    visao = args.get('visao') or 'abertos'
    if visao not in VISOES:
        visao = 'abertos'
    prioridade = args.get('prioridade') or ''
    categoria = args.get('categoria') or ''

    ids = [cid] if cid else allowed_client_ids_or_none()
    agora = datetime.utcnow()
    # A linha da lista mostra contrato, área e responsável: carregados de uma
    # vez, e não um SELECT por chamado.
    q = Chamado.query.options(db.selectinload(Chamado.contrato),
                              db.selectinload(Chamado.area),
                              db.selectinload(Chamado.responsavel))
    if ids is not None:
        q = q.filter(Chamado.client_id.in_(ids or [-1]))
    if visao in ('abertos', 'atrasados', 'sem_responsavel'):
        q = q.filter(Chamado.status.in_(STATUS_EM_ABERTO))
        if visao == 'atrasados':
            # O mesmo critério de ``Chamado.atrasado`` (e do cartão do topo),
            # no SQL: "Aguardando" tem o relógio parado (D8).
            q = q.filter(Chamado.status.in_(STATUS_CONTA_PRAZO),
                         Chamado.prazo.isnot(None), Chamado.prazo < agora)
    elif visao == 'meus':
        q = q.filter(Chamado.status.notin_(('fechado', 'cancelado')),
                     db.or_(Chamado.responsavel_id == current_user.id,
                            Chamado.solicitante_id == current_user.id))
    elif visao == 'confirmar':
        q = q.filter(Chamado.status == RESOLVIDO)
    if prioridade in PRIORIDADES:
        q = q.filter(Chamado.prioridade == prioridade)
    if categoria in CATEGORIAS:
        q = q.filter(Chamado.categoria == categoria)
    cortada = False
    if visao == 'todos':
        chamados = (q.order_by(Chamado.aberto_em.desc(), Chamado.id.desc())
                    .limit(POR_PAGINA + 1).all())
        cortada = len(chamados) > POR_PAGINA
        chamados = chamados[:POR_PAGINA]
    elif visao == 'confirmar':
        chamados = q.order_by(Chamado.aberto_em.desc(), Chamado.id.desc()).all()
    else:
        chamados = q.order_by(*_ordem_de_urgencia(agora)).all()
        if visao == 'sem_responsavel':
            # A mesma régua do contador do topo e do selo da lista
            # (``servico.sem_responsavel``): sem responsável que possa atender.
            chamados = [ch for ch in chamados if servico.sem_responsavel(ch)]
    # Os números do topo SOMAM operações: sem o filtro de uma operação, as de
    # teste e de estresse ficam fora deles (``facilities.de_teste``). Com o
    # filtro, é a tela da própria operação: nada sai.
    return dict(chamados=chamados, cortada=cortada, por_pagina=POR_PAGINA,
                contratos=contratos, client_id=cid, visao=visao, visoes=VISOES,
                prioridade=prioridade, categoria=categoria,
                prioridades=PRIORIDADES, categorias=CATEGORIAS,
                numeros=servico.indicadores(ids, so_reais=not cid), agora=agora,
                pode_abrir=current_user.can_access(MODULO))


def _areas_por_contrato(contratos):
    """As áreas que "Abrir chamado" oferece, por contrato.

    São as áreas da Passagem de Turno (``DiarioArea``) E as áreas do local,
    as que têm QR (``PontoInspecao``: "Banheiro 01", "Recepção"). Só as da
    Passagem apareciam, e o local montado pelo cadastro de áreas e rotas —
    que não tem Passagem — ficava com a caixa "Área" desligada (teste 360-3).
    A área com QR vai como ``ponto:<id>``; o nome que já está na lista da
    Passagem não se repete.
    """
    from facilities import nomes
    from facilities.cadastros.models import PontoInspecao
    from facilities.passagem.models import DiarioArea
    ids = [c.id for c in contratos]
    saida = {}
    for a in (DiarioArea.query.filter(DiarioArea.client_id.in_(ids or [-1]),
                                      DiarioArea.ativo.is_(True))
              .order_by(DiarioArea.nome).all()):
        saida.setdefault(a.client_id, []).append({'id': a.id, 'nome': a.nome})
    for p in (PontoInspecao.query.filter(PontoInspecao.client_id.in_(ids or [-1]),
                                         PontoInspecao.is_active.is_(True))
              .order_by(PontoInspecao.nome, PontoInspecao.id).all()):
        lista = saida.setdefault(p.client_id, [])
        # "O mesmo nome" não liga para maiúscula, acento nem espaço a mais.
        if not any(nomes.mesmo_nome(p.nome, x['nome']) for x in lista):
            lista.append({'id': f'ponto:{p.id}', 'nome': p.nome})
    return saida


def _ponto_do_pedido(cid, area_id):
    """A área com QR escolhida no formulário (``ponto:<id>``), se for desta
    operação e estiver ativa — é por ela que a regra do responsável começa."""
    from facilities.cadastros.models import PontoInspecao
    bruto = str(area_id or '')
    if not bruto.startswith('ponto:') or not bruto[len('ponto:'):].isdigit():
        return None
    pid = int(bruto[len('ponto:'):])
    ponto = db.session.get(PontoInspecao, pid) if 0 < pid <= ID_MAXIMO else None
    if ponto is None or ponto.client_id != cid or not ponto.is_active:
        return None
    return ponto


def _previsto(cid, area_id=None):
    """O que acontece se a pessoa abrir um chamado nesta operação AGORA — a
    tela mostra antes de salvar: quem recebe o aviso, quem será o responsável
    automático (ou que não haverá, e a fila passa a ser obrigatória) e a
    régua de prazo que vale, com a origem."""
    pessoas, autor_cuida = servico.quem_sera_avisado(cid, current_user)
    quem = servico.responsavel_automatico(cid, ponto=_ponto_do_pedido(cid, area_id))
    return dict(client_id=cid, pessoas=pessoas, autor_cuida=autor_cuida,
                responsavel=quem, regua=servico.regua_para_a_tela(cid))


def contexto_novo(args):
    if not current_user.can_access(MODULO):
        abort(403)
    contratos = clientes_visiveis()
    cid = args.get('client_id', type=int)
    # Um contrato só (ou o que veio escolhido): a lista de quem será avisado
    # já vai com a tela; ao trocar de contrato, a tela pede a do outro.
    escolhido = contratos[0].id if len(contratos) == 1 else (
        cid if cid in {c.id for c in contratos} else None)
    avisados = _previsto(escolhido) if escolhido is not None else None
    return dict(contratos=contratos, areas=_areas_por_contrato(contratos),
                client_id=cid, avisados=avisados,
                prioridades=PRIORIDADES, categorias=CATEGORIAS,
                filas=FILAS, fila_da_categoria=FILA_DA_CATEGORIA)


def acao_criar(f, arquivos):
    # As fotos sobem ANTES do chamado (e da trava do local): o R2 lento não
    # segura os outros chamados do local, e a foto que não subiu não impede
    # o chamado de ser gravado (auditoria, Fase 4).
    lidos = _ler_anexos(arquivos.getlist('arquivo'))
    subidos = _subir_anexos(lidos, 'chamados/novos')
    try:
        ch, criado = servico.abrir_sem_duplicar(
            current_user, f.get('client_id'), f.get('titulo'),
            descricao=f.get('descricao'), local=f.get('local'),
            categoria=f.get('categoria') or 'outro',
            prioridade=f.get('prioridade') or 'media',
            area_id=f.get('area_id') or None, fila=f.get('fila') or None)
        # Celular compartilhado: o chamado sai em nome de quem está operando.
        if criado:
            ch.assumido = celular.resolver(current_user, ch.client_id, f)
    except (servico.RecusaChamado, RegraDaRota) as ex:
        db.session.rollback()               # apaga também as fotos já subidas
        flash(ex.mensagem, 'danger')
        return url_for('chamados.novo', client_id=f.get('client_id') or None)
    # Formulário enviado duas vezes: as fotos já vieram com o primeiro envio.
    if criado:
        _gravar_anexos(ch, subidos, 'antes')
    else:
        _descartar(subidos)
    erro = _mensagem_dos_anexos(lidos, subidos) if criado else None
    db.session.commit()
    resto, categoria = _recado_da_abertura(ch, criado)
    if erro:
        flash(f'Chamado {ch.numero} aberto, mas {erro} {resto}'.strip(), 'warning')
    else:
        flash(f'Chamado {ch.numero} aberto. {resto}'.strip(), categoria)
    return url_for('chamados.ver', chamado_id=ch.id)


def _recado_da_abertura(ch, criado):
    """O que a tela diz depois de "Chamado OS-… aberto." → ``(texto, tom)``.

    Diz a VERDADE sobre o responsável (teste 360, 27/12/2026): quem ficou
    com o chamado e por qual regra — ou, em destaque, que ele NÃO foi
    atribuído, em que fila está, por quê e quem foi avisado para atribuir.
    E não promete aviso que não saiu (D3)."""
    from facilities.core.models import User
    quem = getattr(ch, 'atribuicao', None)
    if not criado or quem is None:
        # O mesmo envio chegando de novo: o primeiro já avisou (ou não). A
        # tela só repete com quem o chamado está.
        if servico.sem_responsavel(ch):
            return (f'ATENÇÃO: {servico.alerta_sem_dono(ch).lower()} — está na fila '
                    f'{ch.fila_rotulo}. '
                    'Atribua a alguém da equipe.', 'warning')
        return f'Responsável: {ch.responsavel.name}.', 'success'
    avisados = set(getattr(ch, 'avisados_na_abertura', None) or ())
    autor_cuida = bool(getattr(ch, 'autor_cuida_do_local', False))
    alerta = (' O administrador recebeu um aviso de que este chamado ficou sem destinatário.'
              if getattr(ch, 'administradores_alertados', None) else '')
    if quem.atribuido:
        if quem.user_id == current_user.id:
            texto = f'Responsável: você ({quem.regra}), por atribuição automática.'
        else:
            texto = (f'Responsável: {quem.nome} ({quem.regra}), por atribuição automática'
                     + (', que já recebeu o aviso.' if quem.user_id in avisados else '.'))
        outros = avisados - {quem.user_id}
        if outros:
            texto += ' A gestão da operação foi avisada.'
        elif not autor_cuida:
            # D3: o chamado tem responsável, mas ninguém da gestão ficou
            # sabendo dele — a tela diz isso em tom de atenção, não de "tudo
            # certo" (como já dizia antes de o chamado nascer com responsável).
            if alerta:
                alerta = (' O administrador recebeu um aviso para ligar um gestor ou um '
                          'supervisor à operação.')
            texto += (' Ninguém da gestão foi avisado: não há gestor nem supervisor ligado a '
                      f'esta operação.{alerta}')
            return texto, 'warning'
        return texto, 'success'
    texto = (f'ATENÇÃO: {servico.alerta_sem_dono(ch).lower()} — está na fila {ch.fila_rotulo}. '
             f'Motivo: {quem.motivo}.')
    if avisados:
        nomes_ = sorted(u.name for u in User.query.filter(User.id.in_(avisados)))
        texto += (' A gestão da operação foi avisada para atribuir: '
                  + ', '.join(nomes_[:5]) + ('…' if len(nomes_) > 5 else '') + '.')
    elif autor_cuida:
        # Quem abriu é a gestão (ou a supervisão) da operação e não há mais
        # ninguém para avisar: não é chamado perdido — mas é ele quem atribui.
        texto += (' Ninguém mais foi avisado: você é a única pessoa da gestão ou da supervisão '
                  'ligada a esta operação. Atribua o chamado a alguém da equipe.')
    else:
        # D3: a tela não promete o que não aconteceu. O chamado fica salvo.
        texto += (' E ninguém foi avisado: nenhum gestor está ligado a esta operação. Avise a '
                  'gestão por telefone ou mensagem e peça ao administrador para ligar um gestor '
                  f'à operação.{alerta}')
    return texto, 'warning'


def contexto_avisados(args):
    """Quem será avisado — e quem será o responsável automático — se a
    pessoa abrir um chamado na operação escolhida (teste 360, 26/12/2026): a
    tela mostra ANTES de salvar. A mesma porta do formulário: quem abre
    chamado, e só nas operações dela. ``area_id``: a área com QR escolhida
    (``ponto:<id>``), que entra na regra do responsável."""
    if not current_user.can_access(MODULO):
        abort(403)
    from facilities.core.models import Client
    cid = args.get('client_id', type=int)
    # Número que não cabe na coluna é local que não existe (nunca erro 500).
    contrato = db.session.get(Client, cid) if cid and 0 < cid <= ID_MAXIMO else None
    if (contrato is None or not contrato.is_active or contrato.is_deleted
            or not servico._na_carteira(current_user, cid)):
        abort(404)
    return _previsto(cid, args.get('area_id'))


def contexto_ver(chamado_id):
    ch = _chamado_autorizado(chamado_id)
    acoes = servico.acoes_disponiveis(current_user, ch)
    tecnicos = servico.tecnicos_do_contrato(ch.client_id) if 'atribuir' in acoes else []
    from facilities.materiais import servico as materiais
    from facilities.materiais.models import Material
    pode_consumir = (servico.pode_agir(current_user, ch) and ch.status not in ('fechado', 'cancelado')
                     and current_user._effective_role() in materiais.PERFIS_QUE_CONSOMEM)
    return dict(ch=ch, acoes=acoes, tecnicos=tecnicos,
                consumos=materiais.consumos_do_chamado(ch.id),
                ve_custo=materiais.ve_custo(current_user),
                materiais=Material.query.filter_by(is_active=True)
                .order_by(Material.nome).all() if pode_consumir else [],
                prioridades=PRIORIDADES, status=STATUS, agora=datetime.utcnow(),
                pode_anexar=servico.pode_agir(current_user, ch)
                and ch.status not in ('fechado', 'cancelado'))


# O que conta como FOTO de conclusão (um PDF ou uma planilha não mostram o
# serviço feito).
EXTENSOES_DE_FOTO = ('png', 'jpg', 'jpeg', 'webp')


def acao_executar(chamado_id, dados, arquivos):
    """A ação do chamado (``dados['acao']``): faz, deixa o recado e devolve o
    endereço de volta (o do chamado)."""
    arquivos = [a for a in arquivos.getlist('arquivo') if a and a.filename]
    lidos = subidos = None
    if arquivos:
        # As fotos sobem ANTES da trava da linha do chamado (auditoria, Fase 4).
        _chamado_autorizado(chamado_id)
        lidos = _ler_anexos(arquivos)
        subidos = _subir_anexos(lidos, f'chamados/{chamado_id}')
    ch = _chamado_autorizado(chamado_id, travar=True)
    nome = dados.get('acao') or ''
    # Teste 360-2: a foto de conclusão é obrigatória onde o cliente pediu (por
    # tipo de chamado ou por área). Sem ela, o "resolver" não grava nada — e a
    # tela diz o que falta. Só quando a ação está de fato disponível: o pedido
    # repetido (duplo clique) e a ação fora de hora seguem a regra de sempre.
    if nome == 'resolver' and 'resolver' in servico.acoes_disponiveis(current_user, ch):
        motivo = servico.foto_de_conclusao_exigida(ch)
        if motivo and not any(ext in EXTENSOES_DE_FOTO for _n, ext, _t, _c in subidos or ()):
            db.session.rollback()           # apaga também o que já subiu
            flash(servico.msg_falta_a_foto(motivo), 'danger')
            return url_for('chamados.ver', chamado_id=ch.id)
    try:
        feito = servico.executar(current_user, ch, nome, dados)
    except servico.RecusaChamado as ex:
        db.session.rollback()               # apaga também as fotos já subidas
        flash(ex.mensagem, 'danger')
        return url_for('chamados.ver', chamado_id=ch.id)
    erro = None
    # Anexo só entra em chamado que continua vivo depois da ação (o
    # "resolver" leva a foto do serviço feito). Fechado ou cancelado não
    # recebe arquivo — a mesma regra da rota /anexos, que um POST montado
    # com acao=cancelar contornava. Pedido repetido não grava a foto de novo.
    if arquivos and feito.gravou:
        if ch.status in STATUS_ENCERRADOS:
            _descartar(subidos)
            erro = 'os arquivos não foram guardados: o chamado está encerrado.'
        else:
            momento = 'depois' if nome == 'resolver' else 'antes'
            _gravar_anexos(ch, subidos, momento)
            erro = _mensagem_dos_anexos(lidos, subidos)
    elif arquivos:
        _descartar(subidos)
    db.session.commit()
    flash(feito.mensagem, feito.categoria)
    if erro:
        flash(erro[:1].upper() + erro[1:], 'warning')
    return url_for('chamados.ver', chamado_id=ch.id)


# ── Anexos ───────────────────────────────────────────────────────────────

class _Lidos:
    """Os arquivos do envio já conferidos: os aceitos (nome, ext, dados) e
    os recusados (nomes)."""

    def __init__(self, aceitos, recusados, demais):
        self.aceitos, self.recusados, self.demais = aceitos, recusados, demais


def _ler_anexos(arquivos):
    """Confere e reduz as fotos/PDFs enviados — sem banco e sem armazenamento.

    Extensão E assinatura conferidas (``facilities.core.anexos``). O que não
    passa vira aviso — o chamado não deixa de existir porque uma foto veio
    num formato estranho.
    """
    arquivos = [a for a in (arquivos or []) if a and a.filename]
    aceitos, recusados = [], []
    for arq in arquivos[:ANEXOS_POR_ENVIO]:
        nome = secure_filename(arq.filename) or 'arquivo'
        ext = nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''
        dados = arq.read(ANEXO_MAX + 1)
        assinaturas = ANEXO_ASSINATURA.get(ext)
        if (ext not in ANEXO_TIPOS or len(dados) > ANEXO_MAX or not dados
                or (assinaturas and not any(dados.startswith(a) for a in assinaturas))
                or not imagem_aceitavel(dados, ext)):
            recusados.append(arq.filename)
            continue
        aceitos.append((nome, ext, foto_leve(dados, ext)))
    return _Lidos(aceitos, recusados, len(arquivos) > ANEXOS_POR_ENVIO)


class _Subidos(list):
    """Os arquivos que o armazenamento guardou; ``falhou``: algum não foi."""
    falhou = False


def _subir_anexos(lidos, pasta):
    """Sobe os arquivos aceitos ANTES de gravar as linhas (e antes de travar
    o chamado ou o local), com a conexão do banco devolvida ao pool. Presos
    à gravação seguinte: desfeita, eles são apagados (``core.anexos.subir``)."""
    from facilities.core import pos_commit
    from facilities.core.anexos import FalhaNoArmazenamento, subir
    subidos = _Subidos()
    if not lidos.aceitos:
        return subidos
    pos_commit.soltar_conexao()
    for nome, ext, dados in lidos.aceitos:
        chave = f'{pasta}/{uuid.uuid4().hex}.{ext}'
        try:
            subir(chave, dados, ANEXO_TIPOS[ext])
        except FalhaNoArmazenamento:
            subidos.falhou = True
            continue
        subidos.append((nome, ext, len(dados), chave))
    return subidos


def _gravar_anexos(ch, subidos, momento):
    for nome, ext, tamanho, chave in subidos or ():
        db.session.add(ChamadoAnexo(chamado=ch, nome=nome[:200], mime=ANEXO_TIPOS[ext],
                                    tamanho=tamanho, storage_key=chave, momento=momento,
                                    uploaded_by=current_user.id))


def _descartar(subidos):
    from facilities.core.anexos import descartar
    for _nome, _ext, _tamanho, chave in subidos or ():
        descartar(chave)


def _mensagem_dos_anexos(lidos, subidos):
    """O aviso do que não entrou (ou None)."""
    if subidos is not None and subidos.falhou:
        return ('a foto não foi guardada: o armazenamento de arquivos não respondeu. '
                'O resto ficou salvo; anexe a foto de novo pelo chamado daqui a pouco.')
    if lidos.recusados:
        return ('arquivo recusado (formato, tamanho ou conteúdo não confere): '
                + ', '.join(lidos.recusados[:3]) + '.')
    if lidos.demais:
        return f'só os {ANEXOS_POR_ENVIO} primeiros arquivos foram considerados.'
    return None


def acao_anexar(chamado_id, dados, arquivos):
    # Travado como as ações: a foto que chega junto com um cancelamento só
    # confere o status depois que o cancelamento gravou.
    ch = _chamado_autorizado(chamado_id)
    if not servico.pode_agir(current_user, ch) or ch.status in STATUS_ENCERRADOS:
        abort(403)
    momento = 'depois' if dados.get('momento') == 'depois' else 'antes'
    arquivos = [a for a in arquivos.getlist('arquivo') if a and a.filename]
    if not arquivos:
        flash('Escolha ao menos um arquivo.', 'warning')
        return url_for('chamados.ver', chamado_id=ch.id)
    # Sobe antes de travar a linha (auditoria, Fase 4); depois confere de
    # novo, com a trava: o cancelamento que chegou junto já gravou.
    lidos = _ler_anexos(arquivos)
    subidos = _subir_anexos(lidos, f'chamados/{chamado_id}')
    ch = _chamado_autorizado(chamado_id, travar=True)
    if not servico.pode_agir(current_user, ch) or ch.status in STATUS_ENCERRADOS:
        _descartar(subidos)
        abort(403)
    _gravar_anexos(ch, subidos, momento)
    erro = _mensagem_dos_anexos(lidos, subidos)
    db.session.commit()
    flash(erro or 'Arquivo anexado.', 'warning' if erro else 'success')
    return url_for('chamados.ver', chamado_id=ch.id)


@bp.get('/anexos/<int:anexo_id>')
@login_required
@module_required(MODULO)
def baixar_anexo(anexo_id):
    a = db.get_or_404(ChamadoAnexo, anexo_id)
    _chamado_autorizado(a.chamado_id)
    try:
        dados = storage().load(a.storage_key)
    except Exception:
        abort(404)
    # Só imagem abre na própria página (é a miniatura do chamado). PDF vai
    # como download, como na Passagem: aberto inline, ele roda na mesma origem
    # do sistema, e o arquivo veio de qualquer pessoa que abre chamado.
    inline = (a.mime or '').startswith('image/')
    return send_file(io.BytesIO(dados), mimetype=a.mime or 'application/octet-stream',
                     as_attachment=not inline, download_name=a.nome)
