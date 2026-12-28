"""As regras da preventiva (Fase 5). O commit é de quem chama.

* Plano: ponto, checklist e equipamento da MESMA operação; intervalo de 1 a
  730 dias; antecedência de 0 a 60 dias; responsável que atende a operação.
* Agendador: chegou a data (vencimento − antecedência), abre a ordem do
  ciclo e empurra o próximo vencimento. Ficou parado e perdeu ciclos? Abre
  UMA ordem (a do ciclo mais antigo em aberto) e pula para o próximo futuro —
  não despeja uma pilha de ordens velhas de uma vez.
* O prazo da ordem é o fim do dia do vencimento (horário de Brasília).
* A ordem nunca nasce "de ninguém" em silêncio (teste 360, 27/12/2026): vale
  o responsável do plano; sem ele (ou se ele não pode mais atender), a regra
  única do chamado — a pessoa da rota, depois o encarregado; sem ninguém, a
  ordem fica na fila da categoria, marcada como não atribuída, e quem
  distribui é avisado.
* Fazer o checklist da preventiva no aplicativo resolve a ordem; a gestão
  confere e fecha, como em qualquer chamado.
* A ordem que passa do prazo sem ser feita ESCALA sozinha (28/12/2026,
  ``escalar_vencidas``, na rodada dos prazos): sem quem atenda, ganha
  responsável pela regra; a gestão é avisada uma vez; a tela diz "Vencida há
  N dias" (``vencida_ha``).
"""
from datetime import datetime, time, timedelta

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.textos import plural
from facilities.preventiva.models import PlanoPreventivo, PreventivaOrdem


class RegraDaPreventiva(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def _int(dados, campo, minimo, maximo, rotulo, padrao=None):
    bruto = str(dados.get(campo) if dados.get(campo) not in (None, '') else
                ('' if padrao is None else padrao)).strip()
    if not bruto.isdigit() or not minimo <= int(bruto) <= maximo:
        raise RegraDaPreventiva(f'{rotulo}: de {minimo} a {maximo}.')
    return int(bruto)


def _id(dados, campo):
    bruto = str(dados.get(campo) or '').strip()
    return int(bruto) if bruto.isdigit() else 0


def salvar_plano(local, plano, dados, autor):
    from facilities.cadastros.models import Equipamento, PontoInspecao
    from facilities.chamados.models import PRIORIDADES
    from facilities.chamados.servico import tecnicos_do_contrato
    from facilities.rotas.models import ChecklistModelo
    nome = (dados.get('nome') or '').strip()[:150]
    if not nome:
        raise RegraDaPreventiva('Dê um nome ao plano (ex.: Limpeza do filtro do ar).')
    # Desativado só vale quando é o que o plano já usa (o "Editar" mostra o
    # item atual do plano mesmo desativado; salvar sem mexer não o recusa).
    ponto = db.session.get(PontoInspecao, _id(dados, 'ponto_id'))
    if ponto is None or ponto.client_id != local.id or not (
            ponto.is_active or (plano is not None and plano.ponto_id == ponto.id)):
        raise RegraDaPreventiva('Escolha um ponto ativo desta operação (onde o técnico lê o QR).')
    eq = None
    if str(dados.get('equipamento_id') or '').isdigit():
        eq = db.session.get(Equipamento, int(dados['equipamento_id']))
        if eq is None or eq.client_id != local.id:
            raise RegraDaPreventiva('Escolha um equipamento desta operação.')
    modelo = db.session.get(ChecklistModelo, _id(dados, 'modelo_id'))
    if modelo is None or modelo.client_id != local.id or modelo.versao_atual is None or not (
            modelo.is_active or (plano is not None and plano.modelo_id == modelo.id)):
        raise RegraDaPreventiva('Escolha um checklist publicado desta operação.')
    intervalo = _int(dados, 'intervalo_dias', 1, 730, 'Intervalo em dias')
    antecedencia = _int(dados, 'antecedencia_dias', 0, 60, 'Antecedência em dias', 0)
    if antecedencia >= intervalo:
        raise RegraDaPreventiva('A antecedência precisa ser menor que o intervalo.')
    # N4: a data inválida é recusada com o motivo (``tempo.ler_dia``) — nunca
    # trocada por outra em silêncio. Em branco, pede a data.
    try:
        proxima = tempo.ler_dia(dados.get('proxima_em'), 'A data do próximo vencimento')
    except tempo.DataInvalida as erro:
        raise RegraDaPreventiva(str(erro))
    if proxima is None:
        raise RegraDaPreventiva('Informe a data do próximo vencimento.')
    prioridade = dados.get('prioridade') or 'media'
    if prioridade not in PRIORIDADES:
        raise RegraDaPreventiva('Prioridade inválida.')
    resp = None
    if str(dados.get('responsavel_id') or '').isdigit():
        resp = int(dados['responsavel_id'])
        candidatos = {u.id for u in tecnicos_do_contrato(local.id)}
        # O responsável que o plano JÁ tem e que não atende mais (desativado,
        # perdeu a operação) não trava o "Salvar" de outro campo: a tela o
        # mostra como inativo e a ordem segue a regra de quem resolve.
        ja_era = plano is not None and plano.responsavel_id == resp
        # N9: sem ninguém disponível, a recusa diz o motivo e o que fazer.
        if not candidatos and not ja_era:
            raise RegraDaPreventiva(MSG_SEM_QUEM_ATENDA)
        if resp not in candidatos and not ja_era:
            raise RegraDaPreventiva('O responsável precisa atender esta operação.')
    plano = plano or PlanoPreventivo(client_id=local.id, criado_por=autor.id)
    plano.nome, plano.ponto_id, plano.modelo_id = nome, ponto.id, modelo.id
    plano.equipamento_id = eq.id if eq else None
    plano.intervalo_dias, plano.antecedencia_dias = intervalo, antecedencia
    plano.proxima_em, plano.prioridade, plano.responsavel_id = proxima, prioridade, resp
    if plano.id is None:
        db.session.add(plano)
    db.session.flush()
    return plano


def _prazo_do_vencimento(dia):
    return tempo.para_utc(dia, time(23, 59))


# N9: escolher o responsável do plano sem ninguém disponível.
MSG_SEM_QUEM_ATENDA = (
    'Não há ninguém disponível para ser o responsável do plano: nenhuma pessoa ativa está '
    'ligada a esta operação. Ligue alguém à operação em Pessoas e acessos — ou salve o plano '
    'sem responsável: a ordem vai para quem estiver na rota no dia, ou para o encarregado.')


def quando_vence(vencimento, hoje=None):
    """"vence hoje", "vence amanhã", "vence em 21/10/2026" — e, para a data
    que já passou, "venceu ontem" / "venceu em 15/07/2026" (a rotina que ficou
    parada abre a ordem de um ciclo já vencido: dizer "vence em" de uma data
    passada era mentira)."""
    hoje = hoje or tempo.hoje()
    dia = tempo.dia_relativo(vencimento, hoje)
    verbo = 'venceu' if vencimento < hoje else 'vence'
    return f'{verbo} {dia}' if dia in ('hoje', 'ontem', 'amanhã') else f'{verbo} em {dia}'


def _abrir_ordem(plano, vencimento, agora_utc, por=None):
    """``por``: quem pediu o "Abrir agora" (fica na trilha do chamado);
    ``None`` = a rotina automática."""
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ABERTO, ORIGEM_PREVENTIVA, Chamado
    ciclo = PreventivaOrdem(plano_id=plano.id, vencimento=vencimento, criada_em=agora_utc)
    db.session.add(ciclo)
    db.session.flush()
    # Onde é, sem repetir nome (o ambiente com o mesmo nome do ponto saía
    # "Banheiro 01 · Banheiro 01").
    onde = nomes.onde(plano.ponto)
    # O responsável do plano prevalece. Foi desativado (ou saiu da operação),
    # ou o plano não tem responsável? Vale a regra única do chamado: a pessoa
    # da rota, depois o encarregado; sem ninguém, a ordem nasce NÃO
    # ATRIBUÍDA, na fila da categoria, e quem distribui é avisado. O plano
    # fica como está (D7): a gestão troca o responsável nele quando puder.
    do_plano = chamados.responsavel_ativo(plano.responsavel_id, plano.client_id)
    quem = None if do_plano else chamados.responsavel_automatico(
        plano.client_id, ponto=plano.ponto, agora=agora_utc)
    resp = plano.responsavel_id if do_plano else quem.user_id
    categoria = 'equipamento' if plano.equipamento_id else 'outro'
    hoje = tempo.local(agora_utc).date()
    ch = Chamado(client_id=plano.client_id,
                 titulo=f'Preventiva: {plano.nome}'[:200],
                 descricao=(f'Plano preventivo "{plano.nome}", a cada '
                            f'{plural(plano.intervalo_dias, "dia", "dias")}. Vencimento '
                            f'{vencimento.strftime("%d/%m/%Y")}. Faça o '
                            f'checklist "{plano.modelo.nome}" lendo o QR do ponto.'),
                 local=onde[:200], categoria=categoria,
                 fila=chamados.fila_do_chamado(None, categoria),
                 prioridade=plano.prioridade, status=ABERTO, solicitante_id=plano.criado_por,
                 responsavel_id=resp, prazo=_prazo_do_vencimento(vencimento),
                 origem=ORIGEM_PREVENTIVA, origem_id=ciclo.id, aberto_em=agora_utc)
    db.session.add(ch)
    db.session.flush()
    ciclo.chamado_id = ch.id
    chamados._evento(ch, 'aberto', por, 'Aberto pelo plano preventivo.' if por is None else
                     'Aberto pelo plano preventivo com o "Abrir agora", sem esperar a rotina '
                     'automática.')
    resumo = nomes.juntar(nomes.hierarquia(plano.local), onde, quando_vence(vencimento, hoje))
    if do_plano:
        chamados._evento(ch, 'atribuido_auto', None,
                         f'Atribuído a {plano.responsavel.name}, responsável do plano preventivo.')
        avisados = chamados._avisar({resp}, ch, f'Preventiva: {plano.nome}',
                                    f'{resumo}. A ordem está com você, pelo plano preventivo.')
        chamados.urgente_no_celular(ch, plano.local, avisados)
    else:
        if plano.responsavel_id:
            resumo += ('. O responsável do plano não pode mais atender esta operação: troque o '
                       'responsável no plano')
        avisados, _cuidam = chamados._trilha_e_avisos_da_abertura(
            ch, plano.local, quem, resumo=resumo)
    # A ordem nasceu e não há quem da GESTÃO fique sabendo (nenhum gestor nem
    # supervisor ligado à operação): o administrador recebe o alerta (teste
    # 360, 26/12/2026), mesmo que o responsável tenha recebido o dele — como
    # no chamado aberto à mão. (A ordem de rotina com responsável no plano não
    # avisa a gestão que existe: por isso a conta é de quem receberia.)
    ch.atribuicao = quem
    ch.avisados_na_abertura = avisados
    ch.sem_gestao = not chamados._quem_recebe(
        chamados.avisados_de_chamado_novo(plano.client_id), plano.client_id)
    if ch.sem_gestao:
        porque = {} if avisados else {
            'porque': 'a ordem ficou sem responsável e não há gestor nem supervisor ativo '
                      'ligado a esta operação'}
        chamados.alertar_sem_gestao(
            ch, plano.local, avisados,
            f'{plano.responsavel.name} (responsável do plano)' if do_plano
            else chamados._texto_do_responsavel(quem), **porque)
    return ch


# ── A ordem vencida escala sozinha ──────────────────────────────────────

# O passo da trilha que marca "já escalei este vencimento" (um por prazo: se o
# prazo andar para frente — reaberta, em espera — e vencer de novo, escala de
# novo).
EVENTO_VENCIDA = 'preventiva_vencida'


def vencida_ha(ch, agora_utc=None):
    """"Vencida há 3 dias" (ou "Vencida hoje") para a ordem preventiva que
    passou do prazo sem ser feita, com o relógio andando; ``None`` para as
    outras."""
    from facilities.chamados.models import ORIGEM_PREVENTIVA
    agora_utc = agora_utc or datetime.utcnow()
    if ch is None or ch.origem != ORIGEM_PREVENTIVA or not ch.atrasado(agora_utc):
        return None
    dias = (tempo.local(agora_utc).date() - tempo.local(ch.prazo).date()).days
    return f'Vencida há {plural(dias, "dia", "dias")}' if dias > 0 else 'Vencida hoje'


def escalar_vencidas(agora_utc=None):
    """A parte do agendador (chamada por ``chamados.servico.avisar_prazos``):
    cada ordem preventiva vencida e não feita é escalada UMA vez — inclusive a
    que já nasceu vencida ou venceu com a rotina parada. Devolve quantas."""
    from facilities.chamados.models import (ORIGEM_PREVENTIVA, STATUS_CONTA_PRAZO, Chamado,
                                            ChamadoEvento)
    agora_utc = agora_utc or datetime.utcnow()
    vencidas = (Chamado.query.filter(Chamado.origem == ORIGEM_PREVENTIVA,
                                     Chamado.status.in_(STATUS_CONTA_PRAZO),
                                     Chamado.prazo.isnot(None), Chamado.prazo < agora_utc)
                .order_by(Chamado.id).all())
    n = 0
    for ch in vencidas:
        operacao = ch.contrato
        if operacao is None or not operacao.is_active or operacao.is_deleted:
            continue
        ja = ChamadoEvento.query.filter(ChamadoEvento.chamado_id == ch.id,
                                        ChamadoEvento.tipo == EVENTO_VENCIDA,
                                        ChamadoEvento.created_at >= ch.prazo).first()
        if ja is None:
            n += _escalar(ch, agora_utc)
    return n


def _escalar(ch, agora_utc):
    """Responsável pela regra (se não há quem atenda), aviso à gestão e ao
    responsável, e a marca na trilha. Sem NINGUÉM para receber, o
    administrador é alertado (uma vez) e a próxima rodada tenta de novo."""
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ChamadoEvento
    from facilities.core import push
    ciclo = ordem_do_chamado(ch)
    plano = ciclo.plano if ciclo is not None else None
    if not chamados.responsavel_ativo(ch.responsavel_id, ch.client_id):
        quem = chamados.responsavel_automatico(
            ch.client_id, ponto=plano.ponto if plano else None, agora=agora_utc)
        if quem.atribuido:
            ch.responsavel = quem.user
            ch.responsavel_id = quem.user_id
            chamados._evento(ch, 'atribuido_auto', None,
                             f'Atribuído automaticamente a {quem.nome} ({quem.regra}): a '
                             'preventiva venceu sem ninguém para atender.')
    atraso = vencida_ha(ch, agora_utc)
    tem_dono = not chamados.sem_responsavel(ch)
    gestao = chamados.avisados_de_chamado_novo(ch.client_id)
    situacao = (f'Responsável: {ch.responsavel.name}.' if tem_dono else
                f'{chamados.alerta_sem_dono(ch)} — fila {chamados.fila_de(ch)[1]}: atribua a '
                'alguém da equipe.')
    resumo = nomes.juntar(nomes.hierarquia(ch.contrato), chamados.onde_do_chamado(ch))
    avisados = chamados._avisar(
        gestao | ({ch.responsavel_id} if tem_dono else set()), ch,
        f'Preventiva vencida: {plano.nome if plano else ch.titulo}',
        f'{resumo}. {atraso}: o prazo era {tempo.fmt(ch.prazo, "%d/%m %H:%M")} e o checklist '
        f'não foi feito. {situacao}')
    if not avisados & gestao:
        chamados.alertar_administradores(
            ch, ch.contrato, assunto='Preventiva vencida sem gestão avisada', uma_vez=True,
            o_que='venceu sem o checklist feito e a gestão não recebeu o aviso',
            porque='não há gestor nem supervisor ativo ligado a esta operação')
    if not avisados:
        return 0
    push.avisar_ao_gravar(avisados, f'Preventiva vencida: {ch.numero}', ch.titulo,
                          f'/chamados/{ch.id}', marca=f'prazo-{ch.id}')
    nomes_ = sorted(u.name for u in chamados._quem_recebe(avisados, ch.client_id))
    db.session.add(ChamadoEvento(
        chamado=ch, tipo=EVENTO_VENCIDA, created_at=agora_utc,
        texto=f'{atraso}: o checklist não foi feito no prazo. Avisados: {", ".join(nomes_)}.'))
    ch.aviso_vencido_em = agora_utc
    ch.aviso_vencendo_em = ch.aviso_vencendo_em or agora_utc
    return 1


def abre_em(plano):
    """O dia em que a rotina abre a ordem do próximo ciclo: o vencimento
    menos a antecedência (a mesma conta de ``gerar_ordens``)."""
    return plano.proxima_em - timedelta(days=plano.antecedencia_dias)


def ciclo_do_proximo_vencimento(plano):
    """O ciclo já aberto para o próximo vencimento do plano (pelo "Abrir
    agora": a rotina, quando abre, já empurra o vencimento), ou ``None``."""
    return PreventivaOrdem.query.filter_by(plano_id=plano.id,
                                           vencimento=plano.proxima_em).first()


def abrir_agora(plano, autor, agora_utc=None):
    """O "Abrir agora" (teste 360, 26/12/2026): abre JÁ a ordem do próximo
    vencimento, sem esperar a data — para testar o plano ou para a supervisão
    adiantar o serviço. Devolve ``(chamado, abriu)``.

    Não quebra a rotina: o vencimento do plano NÃO é empurrado aqui. Na data,
    a rotina encontra este ciclo já aberto (a regra de um ciclo por
    vencimento), não abre outro e só agenda o seguinte. Clicar de novo não
    duplica: devolve a ordem que já existe (``abriu=False``)."""
    agora_utc = agora_utc or datetime.utcnow()
    if not plano.is_active:
        raise RegraDaPreventiva('Este plano está desativado: reative o plano para abrir a ordem.')
    if plano.local is None or not plano.local.is_active or plano.local.is_deleted:
        raise RegraDaPreventiva('A operação deste plano está desativada.')
    ciclo = ciclo_do_proximo_vencimento(plano)
    if ciclo is not None:
        return ciclo.chamado, False
    return _abrir_ordem(plano, plano.proxima_em, agora_utc, por=autor), True


def gerar_ordens(hoje=None, agora_utc=None, client_ids=None):
    """Abre as ordens que chegaram na data. Devolve quantas abriu.
    ``client_ids`` = só os planos desses locais (o "Rodar a rotina agora" de
    quem cuida de alguns locais); ``None`` = todos (a rotina)."""
    agora_utc = agora_utc or datetime.utcnow()
    hoje = hoje or tempo.local(agora_utc).date()
    abertas = 0
    planos = PlanoPreventivo.query.filter(PlanoPreventivo.is_active.is_(True))
    if client_ids is not None:
        planos = planos.filter(PlanoPreventivo.client_id.in_(list(client_ids) or [-1]))
    for plano in planos.all():
        if plano.local is None or not plano.local.is_active or plano.local.is_deleted:
            continue
        if abre_em(plano) > hoje:
            continue
        vencimento = plano.proxima_em
        if PreventivaOrdem.query.filter_by(plano_id=plano.id, vencimento=vencimento).first() \
                is None:
            _abrir_ordem(plano, vencimento, agora_utc)
            abertas += 1
        # Próximo vencimento: o primeiro que ainda não chegou na data.
        while plano.proxima_em - timedelta(days=plano.antecedencia_dias) <= hoje:
            plano.proxima_em += timedelta(days=plano.intervalo_dias)
    return abertas


def ordem_do_chamado(ch):
    from facilities.chamados.models import ORIGEM_PREVENTIVA
    if ch is None or ch.origem != ORIGEM_PREVENTIVA or not ch.origem_id:
        return None
    return db.session.get(PreventivaOrdem, ch.origem_id)


def resolver_pela_execucao(ch, user, execucao, agora_utc):
    """O checklist da preventiva foi feito: a ordem fica resolvida (a gestão
    confere e fecha)."""
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import RESOLVIDO
    chamados._retomar_relogio(ch, agora_utc)
    ch.status = RESOLVIDO
    ch.resolvido_em = agora_utc
    ch.motivo_espera = None
    ch.iniciado_em = ch.iniciado_em or execucao.iniciada_em
    if ch.responsavel_id is None:
        ch.responsavel_id = user.id
    ch.solucao = (f'Checklist da preventiva feito por {user.name} '
                  f'({tempo.fmt(execucao.concluida_em)}).'
                  + (' ' + plural(execucao.n_nao_conformes, 'item não conforme',
                                  'itens não conformes') + '.'
                     if execucao.n_nao_conformes else ''))
    chamados._evento(ch, 'resolvido', user, ch.solucao)
    chamados._avisar([ch.solicitante_id], ch, f'Preventiva feita: {ch.titulo}',
                     'Confira o checklist e feche a ordem.', exceto=user.id)
