"""As regras das visitas de supervisão (Fase 6, D56). O commit é de quem chama.

* Programação: checklist publicado DO LOCAL, a cada 1 a 365 dias, com um
  supervisor (ou vazio: qualquer supervisor ou gestor do local).
* Fotos (Fase 10): a visita obedece ao que o checklist pede (antes, depois,
  por item) e aceita até 5 fotos livres. Com não conformidade, as fotos vão
  para o chamado como foto de "antes" (o problema).
* Agendador: chegou a data, abre a visita e avisa quem faz (sino e celular).
  Ficou parado e perdeu datas? Abre UMA e pula para a próxima futura.
* Feita a visita, o que vier não conforme abre UM chamado (F6-3), com os
  itens na descrição; ele avisa a gestão e entra no painel de demandas.
"""
import json
from datetime import datetime, time, timedelta

from facilities import tempo, textos
from facilities.extensions import db
from facilities.core.models import PERFIS_DE_GESTAO, User
from facilities.visitas.models import (FEITA, PERDIDA, PREVISTA, Visita, VisitaFoto,
                                       VisitaProgramada)

PERFIS_QUE_VISITAM = ('supervisor',) + tuple(PERFIS_DE_GESTAO)


class RegraDaVisita(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def _id(dados, campo):
    bruto = str(dados.get(campo) or '').strip()
    return int(bruto) if bruto.isdigit() else 0


FOTOS_LIVRES = 5
FOTOS_POR_CAMPO = 5


def supervisores_do_local(local_id):
    """Quem pode fazer a visita: supervisores e gestores que atendem a operação."""
    from facilities.core.hierarquia import carteira
    pessoas = (User.query.filter(User.is_active.is_(True), User.is_deleted.is_(False),
                                 User.role.in_(PERFIS_QUE_VISITAM))
               .order_by(User.name).all())
    saida = []
    for p in pessoas:
        c = carteira(p)
        if c is None or local_id in c:
            saida.append(p)
    return saida


def salvar_programada(local, prog, dados, autor):
    from facilities.rotas.models import ChecklistModelo
    nome = (dados.get('nome') or '').strip()[:150]
    if not nome:
        raise RegraDaVisita('Dê um nome à visita (ex.: Visita semanal de qualidade).')
    modelo = db.session.get(ChecklistModelo, _id(dados, 'modelo_id'))
    if modelo is None or modelo.client_id != local.id or not modelo.is_active \
            or modelo.versao_atual is None:
        raise RegraDaVisita('Escolha um checklist publicado desta operação.')
    bruto = str(dados.get('intervalo_dias') or '').strip()
    if not bruto.isdigit() or not 1 <= int(bruto) <= 365:
        raise RegraDaVisita('A cada quantos dias: de 1 a 365.')
    try:
        proxima = datetime.strptime(str(dados.get('proxima_em') or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        # Data vazia ou que não é data: recusada com o motivo (não vira hoje).
        raise RegraDaVisita('Informe a data da próxima visita: escolha o dia no calendário.')
    sup = _id(dados, 'supervisor_id') or None
    if sup and sup not in {u.id for u in supervisores_do_local(local.id)}:
        raise RegraDaVisita('O supervisor escolhido não atende esta operação.')
    prog = prog or VisitaProgramada(client_id=local.id, criado_por=autor.id)
    prog.nome, prog.modelo_id, prog.intervalo_dias = nome, modelo.id, int(bruto)
    prog.proxima_em, prog.supervisor_id = proxima, sup
    if prog.id is None:
        db.session.add(prog)
    db.session.flush()
    return prog


# ── Quem faz a visita (e recebe o aviso dela) ─────────────────────────────

SEM_SUPERVISOR = 'Sem supervisor'


def quem_faz(client_id, supervisor_id=None):
    """Quem faz a visita e recebe o aviso dela → ``(ids, papel)``. A regra,
    num lugar só (o aviso e a tela leem daqui):

    * ``'escolhido'`` — o supervisor escolhido na programação;
    * ``'supervisores'`` — ninguém escolhido: todos os supervisores que
      atendem a operação;
    * ``'gestao'`` — a operação não tem supervisor: a gestão dela;
    * ``None`` — nem supervisor nem gestão: ninguém (``ids`` vazio)."""
    if supervisor_id:
        return {supervisor_id}, 'escolhido'
    sups = {u.id for u in supervisores_do_local(client_id)
            if u._effective_role() == 'supervisor'}
    if sups:
        return sups, 'supervisores'
    from facilities.chamados.servico import gestores_do_contrato
    gestao = set(gestores_do_contrato(client_id))
    return gestao, ('gestao' if gestao else None)


def situacao_de_quem_faz(client_id, supervisor_id=None):
    """Quem faz a visita, COMO A TELA DIZ (teste 360, 27/12/2026: a
    programação sem supervisor aparecia em branco, ou como "qualquer
    supervisor" numa operação que não tem nenhum).

    → ``{'papel', 'nomes', 'texto', 'sem_supervisor', 'alerta', 'acao'}``.
    ``sem_supervisor``: não há supervisor para fazer esta visita — a tela
    mostra o alerta "Sem supervisor" com o motivo (``alerta``) e o que fazer
    (``acao``), nunca um campo vazio."""
    ids, papel = quem_faz(client_id, supervisor_id)
    aptos = {u.id: u for u in supervisores_do_local(client_id)}
    if papel == 'escolhido':
        pessoa = aptos.get(supervisor_id)
        if pessoa is not None:
            return {'papel': papel, 'nomes': [pessoa.name], 'texto': pessoa.name,
                    'sem_supervisor': False, 'alerta': None, 'acao': None}
        saiu = db.session.get(User, supervisor_id)
        nome = saiu.name if saiu is not None else 'A pessoa escolhida'
        return {'papel': None, 'nomes': [], 'texto': SEM_SUPERVISOR, 'sem_supervisor': True,
                'alerta': (f'{nome} foi desligado(a) ou não atende mais esta operação: a visita '
                           'abre na data, mas ninguém recebe o aviso'),
                'acao': 'Edite a programação e escolha quem faz a visita.'}
    nomes_ = sorted(u.name for u in User.query.filter(User.id.in_(list(ids) or [-1])))
    if papel == 'supervisores':
        return {'papel': papel, 'nomes': nomes_, 'sem_supervisor': False, 'alerta': None,
                'acao': None,
                'texto': (f'qualquer supervisor da operação ({", ".join(nomes_)})'
                          if len(nomes_) > 1 else nomes_[0])}
    if papel == 'gestao':
        return {'papel': papel, 'nomes': nomes_, 'texto': SEM_SUPERVISOR, 'sem_supervisor': True,
                'alerta': ('esta operação não tem supervisor ativo: o aviso da visita vai para '
                           f'a gestão da operação ({", ".join(nomes_)})'),
                'acao': ('Ligue um supervisor a esta operação em Pessoas e acessos, ou escolha '
                         'na programação quem da gestão faz a visita.')}
    return {'papel': None, 'nomes': [], 'texto': SEM_SUPERVISOR, 'sem_supervisor': True,
            'alerta': ('esta operação não tem supervisor nem gestão ativa: a visita abre na '
                       'data, mas ninguém recebe o aviso'),
            'acao': 'Ligue um supervisor ou um gestor a esta operação em Pessoas e acessos.'}


def _avisar_quem_faz(visita):
    from facilities.core import push
    from facilities.core.rotas import avisar
    quem, _papel = quem_faz(visita.client_id, visita.supervisor_id)
    titulo = f'Visita de supervisão: {visita.programada.nome}'
    texto = f'{visita.local.name} · até {visita.vencimento.strftime("%d/%m")}.'
    link = f'/app/visitas/{visita.id}'
    quem = avisar(quem, titulo, texto, link, tipo='visita', client_id=visita.client_id)
    push.avisar_ao_gravar(quem, titulo, texto, link, marca=f'visita-{visita.id}')
    return quem


def _abrir(prog, vencimento, agora_utc):
    """Abre a visita do vencimento e avisa quem faz. Devolve a visita, com
    ``avisados`` (quem recebeu o aviso)."""
    v = Visita(programada_id=prog.id, client_id=prog.client_id, vencimento=vencimento,
               supervisor_id=prog.supervisor_id, status=PREVISTA, criada_em=agora_utc)
    db.session.add(v)
    db.session.flush()
    v.avisados = _avisar_quem_faz(v)
    return v


def visita_da_proxima_data(prog):
    """A visita já aberta para a próxima data da programação (pelo "Abrir
    agora": a rotina, quando abre, já empurra a data), ou ``None``."""
    return Visita.query.filter_by(programada_id=prog.id, vencimento=prog.proxima_em).first()


def abrir_agora(prog, agora_utc=None):
    """O "Abrir agora" (teste 360, 26/12/2026): abre JÁ a visita da próxima
    data, sem esperar a rotina — para testar a programação ou para a
    supervisão adiantar a visita. Devolve ``(visita, abriu)``.

    Não quebra a rotina: a próxima data NÃO é empurrada aqui. Na data, a
    rotina encontra esta visita já aberta (uma visita por data), não abre
    outra e só agenda a seguinte. Clicar de novo não duplica."""
    agora_utc = agora_utc or datetime.utcnow()
    if not prog.is_active:
        raise RegraDaVisita('Esta programação está desativada: reative para abrir a visita.')
    if prog.local is None or not prog.local.is_active or prog.local.is_deleted:
        raise RegraDaVisita('A operação desta programação está desativada.')
    v = visita_da_proxima_data(prog)
    if v is not None:
        return v, False
    return _abrir(prog, prog.proxima_em, agora_utc), True


def gerar_visitas(hoje=None, agora_utc=None, client_ids=None):
    """Abre as visitas que chegaram na data. Devolve quantas abriu.
    ``client_ids`` = só as programações desses locais (o "Rodar a rotina
    agora" de quem cuida de alguns locais); ``None`` = todas (a rotina)."""
    agora_utc = agora_utc or datetime.utcnow()
    hoje = hoje or tempo.local(agora_utc).date()
    abertas = 0
    programadas = VisitaProgramada.query.filter(VisitaProgramada.is_active.is_(True),
                                                VisitaProgramada.proxima_em <= hoje)
    if client_ids is not None:
        programadas = programadas.filter(
            VisitaProgramada.client_id.in_(list(client_ids) or [-1]))
    for prog in programadas.all():
        if prog.local is None or not prog.local.is_active or prog.local.is_deleted:
            continue
        venc = prog.proxima_em
        if Visita.query.filter_by(programada_id=prog.id, vencimento=venc).first() is None:
            _abrir(prog, venc, agora_utc)
            abertas += 1
        while prog.proxima_em <= hoje:
            prog.proxima_em += timedelta(days=prog.intervalo_dias)
    return abertas


def prazo(visita):
    """Fim do dia do vencimento, em Brasília (UTC)."""
    return tempo.para_utc(visita.vencimento, time(23, 59))


# Quanto tempo depois do vencimento a visita ainda pode ser feita (o
# supervisor que foi um dia depois ainda registra); passou disso, fecha.
FOLGA_DA_VISITA = timedelta(days=2)


def fechar_vencidas(agora_utc=None):
    """A parte do agendador: visita não feita, vencida há mais que a folga,
    vira PERDIDA (antes ficava "a fazer" para sempre)."""
    agora_utc = agora_utc or datetime.utcnow()
    limite = tempo.local(agora_utc - FOLGA_DA_VISITA).date()
    n = 0
    for v in Visita.query.filter(Visita.status == PREVISTA, Visita.vencimento < limite).all():
        if agora_utc > prazo(v) + FOLGA_DA_VISITA:
            v.status = PERDIDA
            n += 1
    return n


def pode_fazer(user, visita):
    from facilities.core.acesso import allowed_client_ids_or_none
    if user._effective_role() not in PERFIS_QUE_VISITAM:
        return False
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and visita.client_id not in permitidos:
        return False
    return visita.supervisor_id in (None, user.id) or user.e_gestao()


def abertas(client_ids, user=None):
    q = Visita.query.filter(Visita.client_id.in_(list(client_ids) or [-1]),
                            Visita.status == PREVISTA).order_by(Visita.vencimento)
    lista = q.all()
    if user is not None:
        lista = [v for v in lista if pode_fazer(user, v)]
    return lista


def _ler_fotos(fotos):
    """Confere TODAS as fotos antes de gravar qualquer coisa → {campo: [(dados, ext, mime)]}."""
    from facilities.rotas.servico import RegraDaRota, ler_imagem
    lidas = {}
    for campo, arquivos in (fotos or {}).items():
        limite = FOTOS_LIVRES if campo == 'livre' else FOTOS_POR_CAMPO
        arquivos = [a for a in arquivos if a and getattr(a, 'filename', '')]
        if campo == 'livre' and len(arquivos) > FOTOS_LIVRES:
            raise RegraDaVisita(f'No máximo {FOTOS_LIVRES} fotos livres por visita.')
        try:
            lidas[campo] = [ler_imagem(a) for a in arquivos[:limite]]
        except RegraDaRota as erro:
            raise RegraDaVisita(erro.mensagem)
    return {k: v for k, v in lidas.items() if v}


def _subir_fotos(visita_id, lidas):
    """Sobe as fotos ANTES de gravar a visita (auditoria, Fase 4), com a
    conexão devolvida ao pool. Desfeita a gravação, os arquivos são apagados
    (``core.anexos.subir``). → [(momento, item, mime, tamanho, chave)]."""
    import uuid
    from facilities.core import pos_commit
    from facilities.core.anexos import FalhaNoArmazenamento, subir
    subidas = []
    pos_commit.soltar_conexao()
    for campo, lista in lidas.items():
        if campo in ('antes', 'depois', 'livre'):
            momento, item = campo, None
        elif campo.startswith('item:'):
            momento, item = 'item', campo.split(':', 1)[1][:60]
        else:
            continue
        for dados, ext, mime in lista:
            chave = f'visitas/{visita_id}/{uuid.uuid4().hex}.{ext}'
            try:
                subir(chave, dados, mime)
            except FalhaNoArmazenamento:
                raise RegraDaVisita('Não deu para guardar as fotos agora (o armazenamento de '
                                    'arquivos não respondeu). A visita não foi registrada: '
                                    'tente de novo daqui a pouco.', 503)
            subidas.append((momento, item, mime, len(dados), chave))
    return subidas


def _guardar_fotos(visita, subidas):
    gravadas = []
    for momento, item, mime, tamanho, chave in subidas:
        f = VisitaFoto(visita_id=visita.id, momento=momento, item_codigo=item, mime=mime,
                       tamanho=tamanho, storage_key=chave)
        db.session.add(f)
        gravadas.append(f)
    db.session.flush()
    return gravadas


def _fotos_no_chamado(chamado, fotos, user):
    """As fotos da visita viram fotos de "antes" do chamado (o mesmo arquivo)."""
    from facilities.chamados.models import ChamadoAnexo
    for f in fotos:
        ext = f.storage_key.rsplit('.', 1)[-1]
        db.session.add(ChamadoAnexo(chamado_id=chamado.id, nome=f'visita-{f.id}.{ext}',
                                    mime=f.mime, tamanho=f.tamanho, storage_key=f.storage_key,
                                    momento='antes', uploaded_by=user.id))


def registrar(user, visita, respostas, observacao='', agora_utc=None, fotos=None):
    """``fotos``: {'antes': [arq], 'depois': [arq], 'item:<código>': [arq], 'livre': [arq]}."""
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ORIGEM_VISITA
    from facilities.rotas.servico import RegraDaRota, conferir_respostas, itens_da_versao
    agora_utc = agora_utc or datetime.utcnow()
    if not pode_fazer(user, visita):
        raise RegraDaVisita('Esta visita é de outro supervisor ou de outra operação.', 403)
    if visita.status != PREVISTA:
        quem = visita.quem_fez.name if visita.quem_fez else 'outra pessoa'
        raise RegraDaVisita(f'Esta visita já foi registrada por {quem}.', 409)
    versao = visita.programada.modelo.versao_atual
    if versao is None:
        raise RegraDaVisita('O checklist da visita não está publicado. Avise a gestão.', 409)
    lidas = _ler_fotos(fotos)
    itens = itens_da_versao(versao)
    por_item = {k.split(':', 1)[1]: v for k, v in lidas.items() if k.startswith('item:')}
    try:
        limpas, ncs = conferir_respostas(itens, respostas or {}, por_item)
    except RegraDaRota as erro:
        raise RegraDaVisita(erro.mensagem)
    if versao.exige_foto_antes and not lidas.get('antes'):
        raise RegraDaVisita('Tire a foto de ANTES.')
    if versao.exige_foto_depois and not lidas.get('depois'):
        raise RegraDaVisita('Tire a foto de DEPOIS.')
    subidas = _subir_fotos(visita.id, lidas) if lidas else []
    visita.status = FEITA
    visita.feita_por, visita.feita_em = user.id, agora_utc
    visita.versao_id = versao.id
    visita.respostas_json = json.dumps(limpas, ensure_ascii=False)
    visita.observacao = (observacao or '').strip()[:2000] or None
    visita.n_nao_conformes = len(ncs)
    gravadas = _guardar_fotos(visita, subidas)
    if ncs:
        lista = '; '.join(f'"{i["texto"]}": {limpas.get(i["codigo"], "—")}' for i in ncs)
        ch = chamados.abrir(
            user, visita.client_id,
            f'Visita de supervisão: '
            f'{textos.plural(len(ncs), "não conformidade", "não conformidades")} — '
            f'{visita.programada.nome}'[:200],
            descricao=(f'Visita de {user.name} em {tempo.fmt(agora_utc)}. '
                       f'Não conforme: {lista}.'
                       + (f' Observação: {visita.observacao}' if visita.observacao else '')),
            origem=ORIGEM_VISITA, origem_id=visita.id)
        visita.chamado_id = ch.id
        # Para a tela dizer a verdade: quem foi avisado do chamado (ou que
        # ninguém foi, e o alerta subiu para os administradores).
        visita.chamado_avisou = bool(getattr(ch, 'avisados_na_abertura', None))
        visita.chamado_com_quem_abriu = bool(getattr(ch, 'autor_cuida_do_local', False))
        db.session.flush()
        _fotos_no_chamado(ch, gravadas, user)
    db.session.flush()
    return visita


def respostas_de(visita):
    try:
        return json.loads(visita.respostas_json or '{}')
    except ValueError:
        return {}
