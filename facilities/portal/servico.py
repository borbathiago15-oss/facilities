"""Portal do cliente (Fase 9B): o que o cliente vê e a cobrança.

O que o cliente VÊ (F9-1): os indicadores do local (a mesma nota do painel),
os chamados (situação, prazo, solução e fotos) e as fotos dos checklists.
NÃO vê custo, material, comentário interno nem a trilha do chamado. Quem fez
o checklist aparece pela função; o nome só com o interruptor do cliente
ligado (R5 — depois do aval do jurídico, D25).

Tudo atrás de ``CLIENTE_EXTERNO_LIBERADO`` (padrão desligado): até o jurídico
entregar o Grupo C, a conta de cliente continua sem entrar.
"""
from datetime import datetime, time, timedelta

from flask import current_app

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.core.models import Client
from facilities.portal.models import (ABERTA, EVENTO_ABERTA, EVENTO_CONFIRMADA,
                                      EVENTO_REABERTA, EVENTO_RESPOSTA, FECHADA, RESPONDIDA,
                                      Cobranca, CobrancaEvento)

PERFIL_CLIENTE = 'cliente'
ANTECEDENCIA_MINIMA = timedelta(hours=24)
TITULO_MAX = 200
TEXTO_MAX = 4000
# Até onde o cliente pode marcar a data (evita um prazo para 2099).
PRAZO_MAXIMO = timedelta(days=180)
DIAS_DOS_CHAMADOS = 90
DIAS_DOS_CHECKLISTS = 30
EXECUCOES_NA_TELA = 60
COORDENACAO = 'Coordenação'


class RegraDaCobranca(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def liberado(app=None):
    return bool((app or current_app).config.get('CLIENTE_EXTERNO_LIBERADO'))


def cliente_ativo(user):
    """A conta de cliente aponta para um cliente (contratante) ATIVO. Cliente
    desativado (contrato encerrado) derruba o acesso ao portal na hora: na
    próxima tela, a sessão cai; no login, a resposta é a de senha errada."""
    from facilities.cadastros.models import Contratante
    if not user.cliente_id:
        return False
    c = db.session.get(Contratante, user.cliente_id)
    return c is not None and bool(c.is_active)


def e_cliente(user):
    return user._effective_role() == PERFIL_CLIENTE


def locais_do_cliente(user):
    """Os locais ATIVOS do cliente (contratante) da conta — a carteira dele."""
    if not user.cliente_id:
        return []
    return (Client.query.filter(Client.contratante_id == user.cliente_id,
                                Client.is_active.is_(True), Client.is_deleted.is_(False))
            .order_by(Client.name).all())


# ── O prazo que o cliente escolhe ─────────────────────────────────────────

def prazo_minimo(agora=None):
    """A primeira data que o cliente pode escolher (o fim dela fica ≥ 24 h)."""
    agora = agora or datetime.utcnow()
    dia = tempo.local(agora + ANTECEDENCIA_MINIMA).date()
    if tempo.para_utc(dia, time(23, 59)) < agora + ANTECEDENCIA_MINIMA:
        dia += timedelta(days=1)
    return dia


def prazo_escolhido(bruto, agora=None):
    """``AAAA-MM-DD`` → o fim daquele dia em Brasília, em UTC."""
    agora = agora or datetime.utcnow()
    try:
        dia = datetime.strptime((bruto or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        raise RegraDaCobranca('Escolha a data em que quer a resposta.')
    minimo = prazo_minimo(agora)
    if dia < minimo:
        raise RegraDaCobranca('A coordenação precisa de pelo menos 24 horas: escolha uma data '
                              f'a partir de {minimo.strftime("%d/%m/%Y")}.')
    if dia > tempo.local(agora + PRAZO_MAXIMO).date():
        raise RegraDaCobranca('Escolha uma data dentro dos próximos 6 meses.')
    return tempo.para_utc(dia, time(23, 59))


def _texto(form, campo, maximo, obrigatorio):
    valor = (form.get(campo) or '').strip()
    if obrigatorio and not valor:
        raise RegraDaCobranca(obrigatorio)
    if len(valor) > maximo:
        raise RegraDaCobranca(f'Texto longo demais (até {maximo} caracteres).')
    return valor


# ── Quem responde ─────────────────────────────────────────────────────────

def coordenacao_do_local(client_id):
    """Quem recebe a cobrança: os gestores do contrato (a mesma conta dos
    avisos de chamado) e o gerente responsável pelo cliente."""
    from facilities.chamados.servico import gestores_do_contrato
    ids = set(gestores_do_contrato(client_id))
    loc = db.session.get(Client, client_id)
    ger = loc.contratante.gerente if loc is not None and loc.contratante else None
    if ger is not None and ger.is_active and not ger.is_deleted and ger.role == 'gerente':
        ids.add(ger.id)
    return ids


def pode_responder(user, cob):
    """A gestão e, desde 05/11/2026 (regra B do dono), o supervisor da operação
    respondem a cobrança — sempre dentro da carteira."""
    from facilities.core.acesso import allowed_client_ids_or_none
    if not (user.e_gestao() or user.e_supervisor()):
        return False
    ids = allowed_client_ids_or_none(user)
    return ids is None or cob.client_id in ids


def _avisar_coordenacao(cob, titulo, texto):
    from facilities.core import push
    from facilities.core.rotas import avisar
    ids = coordenacao_do_local(cob.client_id)
    link = f'/cobrancas/{cob.id}'
    ids = avisar(ids, f'{cob.numero} · {titulo}', texto, link=link, tipo='cobranca',
                 client_id=cob.client_id)
    push.avisar_ao_gravar(ids, f'{titulo} — {cob.local.name}', cob.titulo, link=link,
                          marca=f'cobranca-{cob.id}')
    return ids


# O alerta ao administrador de que a cobrança ficou sem ninguém avisado.
TIPO_SEM_AVISO = 'cobranca_sem_aviso'


def alertar_administradores(cob, o_que='foi aberta pelo cliente'):
    """A cobrança que não achou NINGUÉM para avisar (nenhum gestor, supervisor
    nem gerente ativo ligado à operação): os administradores ativos ficam
    sabendo, no sino — é quem pode ligar alguém à operação. O mesmo desenho
    de ``chamados.servico.alertar_administradores`` (teste 360, 26/12/2026).

    Antes a cobrança era gravada, a tela dizia ao cliente "enviada à
    coordenação" e ninguém da equipe ficava sabendo. Devolve os ids avisados."""
    from facilities.core.models import Notification, User
    admins = User.query.filter(User.role == 'master', User.is_active.is_(True),
                               User.is_deleted.is_(False)).all()
    avisados = set()
    for a in admins:
        db.session.add(Notification(
            user_id=a.id, notification_type=TIPO_SEM_AVISO,
            title=f'{cob.numero} · Cobrança do cliente sem ninguém avisado'[:150],
            message=(f'{nomes.hierarquia(cob.local)}: a cobrança "{cob.titulo}" {o_que} e '
                     'ninguém recebeu o aviso, porque não há gestor, supervisor nem gerente '
                     f'ativo ligado a esta operação. O cliente espera a resposta até '
                     f'{tempo.fmt(cob.prazo, "%d/%m/%Y")}. Abra a cobrança para responder e '
                     'ligue um gestor ou um supervisor à operação em Pessoas e acessos.'),
            link=f'/cobrancas/{cob.id}', status='unread'))
        avisados.add(a.id)
    return avisados


def _avisar_quem_responde(cob, titulo, texto, o_que):
    """Avisa a coordenação da operação; se não houver NINGUÉM para avisar,
    alerta os administradores. Marca na cobrança (só na memória deste pedido:
    ``sem_destinatario``) para a tela dizer a verdade ao cliente."""
    avisados = _avisar_coordenacao(cob, titulo, texto)
    cob.sem_destinatario = not avisados
    if not avisados:
        alertar_administradores(cob, o_que)
    return avisados


def tem_quem_responda(cob, memo=None):
    """Há alguém da equipe ligado à operação para receber e responder a
    cobrança AGORA? (A mesma lista de quem é avisado.) ``memo``: um dicionário
    da tela que monta uma lista, para consultar cada operação uma vez só."""
    chave = ('responde', cob.client_id)
    if memo is not None and chave in memo:
        return memo[chave]
    valor = bool(coordenacao_do_local(cob.client_id))
    if memo is not None:
        memo[chave] = valor
    return valor


def _avisar_cliente(cob, titulo, texto):
    from facilities.core.rotas import avisar
    autor = cob.autor
    if autor is None or not autor.is_active or autor.is_deleted:
        return set()
    return avisar({autor.id}, f'{cob.numero} · {titulo}', texto,
                  link=f'/cliente/cobrancas/{cob.id}', tipo='cobranca', client_id=cob.client_id)


def _evento(cob, tipo, autor, texto=None, agora=None):
    db.session.add(CobrancaEvento(cobranca=cob, tipo=tipo, texto=texto or None,
                                  prazo=cob.prazo, autor_id=autor.id,
                                  created_at=agora or datetime.utcnow()))


def _travar(cob):
    """Uma resposta (ou confirmação) por vez: dois cliques não gravam duas."""
    return db.session.execute(db.select(Cobranca).where(Cobranca.id == cob.id)
                              .with_for_update().execution_options(populate_existing=True)
                              ).scalar_one()


# ── O ciclo ───────────────────────────────────────────────────────────────

def abrir(user, form, agora=None):
    agora = agora or datetime.utcnow()
    if not e_cliente(user):
        raise RegraDaCobranca('A cobrança é aberta pelo cliente.', 403)
    try:
        cid = int(form.get('client_id') or 0)
    except (TypeError, ValueError):
        cid = 0
    loc = next((c for c in locais_do_cliente(user) if c.id == cid), None)
    if loc is None:
        raise RegraDaCobranca('Escolha uma das suas operações.')
    titulo = _texto(form, 'titulo', TITULO_MAX, 'Diga em poucas palavras o que está cobrando.')
    texto = _texto(form, 'texto', TEXTO_MAX, 'Descreva o que precisa ser feito.')
    cob = Cobranca(client_id=loc.id, titulo=titulo, texto=texto, autor_id=user.id,
                   prazo=prazo_escolhido(form.get('prazo'), agora), status=ABERTA,
                   criada_em=agora)
    cob.local = loc
    db.session.add(cob)
    db.session.flush()
    _evento(cob, EVENTO_ABERTA, user, texto, agora)
    _avisar_quem_responde(
        cob, 'Cobrança do cliente',
        f'{user.name} pediu: {titulo}. Prazo: {tempo.fmt(cob.prazo, "%d/%m/%Y")}.',
        'foi aberta pelo cliente')
    return cob


def responder(user, cob, form, agora=None):
    agora = agora or datetime.utcnow()
    if not pode_responder(user, cob):
        raise RegraDaCobranca(
            'Quem responde a cobrança é a coordenação ou a supervisão da operação.', 403)
    cob = _travar(cob)
    if cob.status != ABERTA:
        raise RegraDaCobranca('Esta cobrança já foi respondida. Espere o cliente confirmar '
                              'ou reabrir.', 409)
    texto = _texto(form, 'texto', TEXTO_MAX, 'Escreva a resposta para o cliente.')
    cob.status = RESPONDIDA
    cob.respondida_em = agora
    _evento(cob, EVENTO_RESPOSTA, user, texto, agora)
    _avisar_cliente(cob, 'A coordenação respondeu',
                    'Veja a resposta e confirme se ficou bom, ou reabra.')
    return cob


def _do_cliente(user, cob):
    if not e_cliente(user) or cob.client_id not in {c.id for c in locais_do_cliente(user)}:
        raise RegraDaCobranca('Só o cliente encerra ou reabre a cobrança.', 403)


def confirmar(user, cob, form, agora=None):
    agora = agora or datetime.utcnow()
    _do_cliente(user, cob)
    cob = _travar(cob)
    if cob.status != RESPONDIDA:
        raise RegraDaCobranca('Só dá para confirmar depois da resposta da coordenação.', 409)
    cob.status = FECHADA
    cob.fechada_em = agora
    _evento(cob, EVENTO_CONFIRMADA, user, _texto(form, 'texto', TEXTO_MAX, None), agora)
    _avisar_coordenacao(cob, 'Cliente confirmou', f'{cob.titulo}: encerrada pelo cliente.')
    return cob


def reabrir(user, cob, form, agora=None):
    agora = agora or datetime.utcnow()
    _do_cliente(user, cob)
    cob = _travar(cob)
    if cob.status != RESPONDIDA:
        raise RegraDaCobranca('Só dá para reabrir depois da resposta da coordenação.', 409)
    texto = _texto(form, 'texto', TEXTO_MAX, 'Diga o que ainda não ficou bom.')
    cob.prazo = prazo_escolhido(form.get('prazo'), agora)
    cob.status = ABERTA
    cob.respondida_em = None
    cob.reaberturas = (cob.reaberturas or 0) + 1
    _evento(cob, EVENTO_REABERTA, user, texto, agora)
    _avisar_quem_responde(cob, 'Cliente reabriu',
                          f'{cob.titulo}: não ficou bom. Novo prazo: '
                          f'{tempo.fmt(cob.prazo, "%d/%m/%Y")}.',
                          'foi reaberta pelo cliente')
    return cob


def em_aberto(client_ids):
    """As cobranças que esperam a coordenação (a fila de Demandas)."""
    q = Cobranca.query.filter(Cobranca.status == ABERTA)
    if client_ids is not None:
        q = q.filter(Cobranca.client_id.in_(client_ids or [-1]))
    return q.order_by(Cobranca.prazo).all()


def autor_para_o_cliente(evento):
    """O cliente vê o nome de quem é do cliente; da nossa equipe, "Coordenação"."""
    a = evento.autor
    if a is not None and a._effective_role() == PERFIL_CLIENTE:
        return a.name
    return COORDENACAO


# ── O que o cliente vê ────────────────────────────────────────────────────

def chamados_do_local(client_id, agora=None):
    """Os em aberto e os abertos nos últimos 90 dias."""
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    agora = agora or datetime.utcnow()
    corte = agora - timedelta(days=DIAS_DOS_CHAMADOS)
    return (Chamado.query.filter(Chamado.client_id == client_id,
                                 db.or_(Chamado.status.in_(STATUS_EM_ABERTO),
                                        Chamado.aberto_em >= corte))
            .order_by(Chamado.aberto_em.desc()).limit(200).all())


def fotos_do_chamado(ch):
    """Só imagem: PDF anexado pode ser orçamento ou nota (custo)."""
    return [a for a in ch.anexos if (a.mime or '').startswith('image/')]


def execucoes_do_local(client_id, agora=None):
    from facilities.rotas.models import Execucao
    agora = agora or datetime.utcnow()
    corte = agora - timedelta(days=DIAS_DOS_CHECKLISTS)
    return (Execucao.query.filter(Execucao.client_id == client_id,
                                  Execucao.concluida_em >= corte)
            .order_by(Execucao.concluida_em.desc()).limit(EXECUCOES_NA_TELA).all())


def visitas_do_local(client_id, agora=None):
    """Fase 10: as visitas de supervisão FEITAS nos últimos 30 dias."""
    from facilities.visitas.models import FEITA, Visita
    agora = agora or datetime.utcnow()
    corte = agora - timedelta(days=DIAS_DOS_CHECKLISTS)
    return (Visita.query.filter(Visita.client_id == client_id, Visita.status == FEITA,
                                Visita.feita_em >= corte)
            .order_by(Visita.feita_em.desc()).limit(EXECUCOES_NA_TELA).all())


def quem_fez(registro, local):
    """R5: a função; o nome só com o interruptor do cliente ligado. Serve à
    execução do checklist (``pessoa``) e à visita (``quem_fez``)."""
    c = local.contratante
    mostrar_nome = c is not None and c.mostrar_nome_executor
    # Celular compartilhado: fez quem estava operando, não a conta do aparelho.
    assumido = getattr(registro, 'assumido', None)
    if assumido is not None:
        if mostrar_nome:
            return assumido.nome
        if assumido.funcionario is not None:
            return assumido.funcionario.funcao or 'Equipe da operação'
        return assumido.pessoa.perfil_rotulo
    pessoa = getattr(registro, 'pessoa', None) or getattr(registro, 'quem_fez', None)
    if pessoa is None:
        return 'Equipe da operação'
    return pessoa.name if mostrar_nome else pessoa.perfil_rotulo


def local_do_cliente(user, cid):
    return next((c for c in locais_do_cliente(user) if c.id == cid), None)


def cobrancas_do_cliente(user):
    ids = [c.id for c in locais_do_cliente(user)] or [-1]
    return (Cobranca.query.filter(Cobranca.client_id.in_(ids))
            .order_by(Cobranca.status != RESPONDIDA, Cobranca.status == FECHADA,
                      Cobranca.criada_em.desc()).limit(200).all())


# ── Responsável, previsão e próximo passo (teste de persona, 27/12/2026) ──
# Toda cobrança e todo chamado que a tela mostra diz quem resolve, para
# quando e o que acontece agora (``facilities.responsavel`` — a REGRA DO
# DONO: quem resolve para o cliente é quem está na rota ou o encarregado).
# A equipe vê o nome; o cliente vê a função (R5: o nome de quem é da equipe
# só com o interruptor do cliente ligado).

EQUIPE = 'Equipe da operação'


def _previsao_cumprida(texto):
    """A "previsão" do item que já teve o desfecho: o que houve e quando
    (no formato de ``responsavel.previsao``; não é prazo vencido)."""
    return {'quando': None, 'texto': texto, 'tem': True, 'vencida': False,
            'motivo': None, 'acao': None}


def _quem_resolve(client_id, agora, memo=None, pessoa=None, ponto=None):
    """``responsavel.exibir`` com a memória da tela (uma consulta por
    operação/pessoa/ponto, e não uma por linha da lista)."""
    from facilities import responsavel
    chave = ('quem', client_id, getattr(pessoa, 'id', None), getattr(ponto, 'id', None))
    if memo is not None and chave in memo:
        return dict(memo[chave])
    quem = responsavel.exibir(pessoa, client_id, agora, ponto)
    if memo is not None:
        memo[chave] = quem
    return dict(quem)


def acompanhamento_da_cobranca(cob, agora=None, memo=None):
    """Para a EQUIPE: quem resolve, o prazo que o cliente escolheu e o que
    falta fazer. Sem ninguém para receber a cobrança, o próximo passo é
    ligar alguém à operação (os administradores já foram avisados)."""
    from facilities import responsavel
    agora = agora or datetime.utcnow()
    prazo = tempo.fmt(cob.prazo, '%d/%m/%Y')
    if cob.status == FECHADA:
        passo = 'Nada a fazer: o cliente confirmou e encerrou a cobrança.'
    elif cob.status == RESPONDIDA:
        passo = 'Aguardar o cliente confirmar que ficou bom ou reabrir a cobrança.'
    elif not tem_quem_responda(cob, memo):
        passo = ('Ligar um gestor ou um supervisor a esta operação (Pessoas e acessos) para '
                 'responder: hoje ninguém recebe o aviso desta cobrança. Os administradores '
                 'foram avisados.')
    elif cob.atrasada(agora):
        passo = f'Responder ao cliente agora: o prazo que ele escolheu ({prazo}) já passou.'
    else:
        passo = f'Responder ao cliente até {prazo} (a coordenação ou o supervisor da operação).'
    # (O mesmo formato de ``responsavel.acompanhamento``. O próximo passo da
    # cobrança é o de cima também quando não há quem resolva na rota: a
    # resposta é da coordenação, não de quem está na rota.)
    dados = {'responsavel': _quem_resolve(cob.client_id, agora, memo),
             'previsao': responsavel.previsao(cob.prazo, agora), 'proximo_passo': passo}
    if cob.status == FECHADA:
        dados['previsao'] = _previsao_cumprida(
            'Encerrada pelo cliente em ' + tempo.fmt(cob.fechada_em, '%d/%m/%Y'))
    elif cob.status == RESPONDIDA:
        dados['previsao'] = _previsao_cumprida(
            'Respondida em ' + tempo.fmt(cob.respondida_em, '%d/%m/%Y')
            + f' (o prazo era {prazo})')
    return dados


def _sem_nome_da_equipe(quem, local, sem_ninguem):
    """O responsável como o CLIENTE vê: a função no lugar do nome (salvo o
    interruptor do cliente), sem id e sem a instrução interna da equipe."""
    quem = dict(quem, id=None, acompanha=None)
    c = local.contratante if local is not None else None
    if quem.get('atribuido'):
        if not (c is not None and c.mostrar_nome_executor):
            quem.update(nome=EQUIPE, rotulo=EQUIPE)
    else:
        quem.update(motivo=sem_ninguem[0], acao=sem_ninguem[1])
    return quem


def acompanhamento_da_cobranca_para_o_cliente(cob, agora=None, memo=None):
    """Para o CLIENTE: a mesma informação, na língua dele e sem o nome de
    quem é da equipe. Sem ninguém ligado à operação para responder, a tela
    diz a verdade: a cobrança está registrada e a administração foi avisada."""
    agora = agora or datetime.utcnow()
    dados = acompanhamento_da_cobranca(cob, agora, memo)
    prazo = tempo.fmt(cob.prazo, '%d/%m/%Y')
    respondem = tem_quem_responda(cob, memo)
    if cob.status == FECHADA:
        passo = 'Nada a fazer: você confirmou e encerrou esta cobrança.'
    elif cob.status == RESPONDIDA:
        passo = 'Leia a resposta e confirme que ficou bom, ou reabra com uma data nova.'
    elif not respondem:
        passo = ('Sua cobrança está registrada. Ainda não há uma pessoa da equipe ligada a '
                 'esta operação para responder: a administração da Trino foi avisada e vai '
                 'acionar a equipe responsável.')
    elif cob.atrasada(agora):
        passo = (f'A resposta está atrasada: o prazo que você escolheu ({prazo}) passou. '
                 'A equipe vê esta cobrança como atrasada.')
    else:
        passo = f'A equipe responde até {prazo}. Você recebe o aviso aqui no portal.'
    dados['proximo_passo'] = passo
    dados['responsavel'] = _sem_nome_da_equipe(
        dados['responsavel'], cob.local,
        ('ainda não há uma pessoa da equipe ligada a esta operação',
         'A administração da Trino foi avisada e vai acionar a equipe responsável.'))
    if not dados['previsao']['tem']:
        dados['previsao'] = dict(dados['previsao'], acao=None)
    return dados


def acompanhamento_do_chamado_para_o_cliente(ch, local, agora=None, memo=None):
    """O chamado como o cliente acompanha: quem resolve (a função), o prazo
    e o que acontece agora. Sem prazo combinado, diz isso e o que o cliente
    pode fazer (abrir uma cobrança com a data que quer)."""
    from facilities import responsavel
    from facilities.chamados.models import (AGUARDANDO, CANCELADO, EM_ATENDIMENTO, FECHADO,
                                            RESOLVIDO)
    agora = agora or datetime.utcnow()
    passos = {
        EM_ATENDIMENTO: 'A equipe está atendendo o chamado.',
        AGUARDANDO: 'O atendimento está parado, aguardando peça, terceiro ou uma resposta.',
        RESOLVIDO: 'A equipe resolveu; quem abriu o chamado confirma se ficou bom.',
        FECHADO: 'Nada a fazer: o chamado foi encerrado.',
        CANCELADO: 'Nada a fazer: o chamado foi cancelado.',
    }
    passo = passos.get(ch.status, 'A equipe vai atender o chamado.')
    if ch.status == AGUARDANDO and ch.motivo_espera:
        passo = f'O atendimento está parado, aguardando: {ch.motivo_espera}.'
    if ch.atrasado(agora):
        passo = 'O chamado passou do prazo e continua em atendimento. ' + passo
    dados = {'responsavel': _quem_resolve(ch.client_id, agora, memo, pessoa=ch.responsavel),
             'previsao': responsavel.previsao(
                 ch.prazo, agora, 'este chamado não tem prazo combinado',
                 'Se precisar de uma data, abra uma cobrança com o prazo que você quer.'),
             'proximo_passo': passo}
    encerrado = ch.status in (RESOLVIDO, FECHADO, CANCELADO)
    if encerrado or dados['responsavel']['atribuido']:
        dados['proximo_passo'] = passo
    else:
        dados['proximo_passo'] = ('Ainda não há uma pessoa da equipe definida para este chamado: '
                                  'a gestão da operação vai definir quem atende.')
    dados['responsavel'] = _sem_nome_da_equipe(
        dados['responsavel'], local,
        ('ainda não há uma pessoa da equipe definida para este chamado',
         'A gestão da operação vai definir quem atende. Se for urgente, abra uma cobrança.'))
    if ch.resolvido_em:
        dados['previsao'] = _previsao_cumprida(
            'Resolvido em ' + tempo.fmt(ch.resolvido_em, '%d/%m/%Y %H:%M'))
    elif ch.status == CANCELADO:
        dados['previsao'] = _previsao_cumprida('Chamado cancelado')
    return dados


# ── A lista vazia diz por quê (e o que fazer) ─────────────────────────────

def lista_vazia_da_equipe(status, rotulos, client_ids):
    """Por que a lista de cobranças da equipe está vazia → ``{'motivo',
    'acao'}``. ``client_ids``: a carteira de quem olha (None = todas)."""
    if status:
        return {'motivo': f'Nenhuma cobrança na situação "{rotulos.get(status, status)}".',
                'acao': 'Escolha "Todas" para ver as cobranças das outras situações.'}
    if client_ids is not None and not client_ids:
        return {'motivo': 'Você não está ligado a nenhuma operação, por isso não há cobrança '
                          'para mostrar.',
                'acao': 'Peça a um administrador para ligar você às operações em Pessoas e '
                        'acessos.'}
    if not liberado():
        return {'motivo': 'O portal do cliente ainda não está ligado: sem ele, nenhum cliente '
                          'consegue abrir cobrança.',
                'acao': 'As cobranças aparecem aqui quando o portal for liberado para os '
                        'clientes.'}
    return {'motivo': 'Nenhum cliente abriu cobrança nas suas operações.',
            'acao': 'Quando um cliente abrir uma cobrança pelo portal, ela aparece aqui com o '
                    'prazo que ele escolheu.'}


def lista_vazia_do_cliente(locais):
    if not locais:
        return {'motivo': 'Sua conta ainda não está ligada a nenhuma operação.',
                'acao': 'Fale com a equipe da Trino para ligar a sua conta às operações do '
                        'seu contrato.'}
    return {'motivo': 'Você ainda não abriu nenhuma cobrança.',
            'acao': 'Use "Abrir uma cobrança" para pedir algo à equipe com a data em que quer a '
                    'resposta.'}


def avisos_vazios(situacao, situacoes):
    if situacao:
        return {'motivo': f'Nenhum aviso pelo QR na situação "{situacoes.get(situacao, situacao)}".',
                'acao': 'Escolha "Todos" para ver os avisos das outras situações.'}
    return {'motivo': 'Nenhum aviso pelo QR nas suas operações.',
            'acao': 'Os avisos aparecem aqui quando alguém lê o QR de um ponto e avisa um '
                    'problema.'}


def acompanhamento_do_aviso(o, agora=None, memo=None, para_o_cliente=False):
    """O aviso pelo QR EM ABERTO: quem resolve (quem ficou com ele; senão,
    quem está na rota do ponto ou o encarregado), o prazo e o próximo passo.
    ``None`` para o aviso que já teve desfecho (não há o que acompanhar)."""
    from facilities import responsavel
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO
    if o.status not in OCORRENCIAS_EM_ABERTO:
        return None
    agora = agora or datetime.utcnow()
    quem = _quem_resolve(o.client_id, agora, memo, pessoa=o.responsavel, ponto=o.ponto)
    atrasado = bool(o.prazo and agora > o.prazo)
    if not quem['atribuido']:
        passo = 'Atribuir um responsável: ' + (quem.get('acao') or '')
    elif atrasado:
        passo = 'Atender agora: o prazo do aviso já passou.'
    else:
        passo = 'Ir ao ponto, resolver e registrar o que foi feito.'
    dados = {'responsavel': quem,
             'previsao': responsavel.previsao(
                 o.prazo, agora, 'o cliente não tem prazo definido para este tipo de aviso',
                 'Defina o prazo no cadastro do cliente (Cadastros › Clientes) ou dê um prazo '
                 'ao aviso em Demandas.'),
             'proximo_passo': passo}
    if para_o_cliente:
        local = getattr(getattr(getattr(o.ponto, 'ambiente', None), 'setor', None), 'local', None)
        dados['responsavel'] = _sem_nome_da_equipe(
            quem, local, ('ainda não há uma pessoa da equipe definida para este aviso',
                          'A gestão da operação vai definir quem atende.'))
        dados['proximo_passo'] = ('A equipe vai ao ponto resolver.' if quem['atribuido']
                                  else 'A gestão da operação vai definir quem atende o aviso.')
        if not dados['previsao']['tem']:
            dados['previsao'] = dict(dados['previsao'],
                                     motivo='este tipo de aviso não tem prazo combinado',
                                     acao='Se precisar de uma data, abra uma cobrança.')
    return dados
