"""Rota modelo e turnos (regra do dono do produto, 28/12/2026).

    Roteiro (o MODELO da operação: áreas com QR, ordem e checklist, uma vez)
      └── Rota = um TURNO: horário, dias, responsável e registros próprios
            └── RotaItem: a área do modelo neste turno, com os horários dele

O que é do modelo (vale para todos os turnos): a área (o ponto com QR), o
checklist, a ordem e o tempo previsto. Incluir, mudar ou tirar isso num turno
muda o modelo e os outros turnos (``refletir_item``, ``ativar_area``).

O que é de cada turno: horários, frequência, dias, escala e tudo o que se
registra (tarefas, leituras, fotos) — continua ligado a ``rota_id``.

**Como o horário é escolhido** nos outros turnos e no turno novo: conta-se a
partir do INÍCIO do turno. 07:00 num turno que começa às 06:00 é "1 hora
depois do começo": no turno das 14:00 vira 15:00. O que cairia depois do fim
do turno fica de fora (sem sobrar nenhum, fica no começo do turno); o que
cairia no intervalo passa para o fim do intervalo. A gestão ajusta em cada
turno.

O commit é sempre de quem chama.
"""
import json
import re
from datetime import datetime, time, timedelta

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.rotas import servico
from facilities.rotas.models import (ChecklistDocumento, ChecklistModelo, Roteiro,
                                     RoteiroItem, Rota, RotaItem)
from facilities.rotas.servico import RegraDaRota

# O que é do MODELO numa linha de rota (igual em todos os turnos).
CAMPOS_DO_MODELO = ('ponto_id', 'modelo_id', 'ordem', 'tempo_previsto_min')

# O nome do turno dentro do nome da rota ("Limpeza - 2º Turno" → "Limpeza"):
# a mesma conta que a migração ``d4a8b2c6e9f1`` fez nas rotas que existiam.
_TURNO_NO_NOME = re.compile(
    r'(?<!\w)(?:(?:[1-4]\s*[ºo°.]?|primeiro|segundo|terceiro)\s*turno|turno\s*[1-4a-c]|'
    r'turno\s+da\s+(?:manh[ãa]|tarde|noite)|manh[ãa]|tarde|noite|noturno|diurno|'
    r'matutino|vespertino)(?!\w)', re.IGNORECASE)


def _limpo(valor):
    """O texto digitado, sem o byte nulo (o Postgres não grava)."""
    return str(valor or '').replace('\x00', '').strip()


def nome_do_modelo(nome, turno):
    limpo = nome or ''
    if turno and turno.strip():
        limpo = re.sub(r'(?<!\w)' + re.escape(turno.strip()) + r'(?!\w)', ' ', limpo,
                       flags=re.IGNORECASE)
    limpo = _TURNO_NO_NOME.sub(' ', limpo)
    limpo = re.sub(r'\(\s*\)', ' ', limpo)
    limpo = re.sub(r'\s+', ' ', limpo).strip(' -–—·|/,:')
    return limpo or (nome or 'Rota').strip()


def _livre(classe, client_id, nome, menos=None):
    """O nome, ou "nome (2)", "nome (3)"... — o primeiro que ainda não existe
    na operação (sem olhar maiúsculas; comparado aqui porque o ``lower()`` do
    SQLite não conhece acento)."""
    usados = {n.lower() for i, n in db.session.query(classe.id, classe.nome)
              .filter(classe.client_id == client_id) if i != menos}
    nome = nome.strip()[:150] or 'Rota'
    saida, n = nome, 2
    while saida.lower() in usados:
        sufixo = f' ({n})'
        saida = nome[:150 - len(sufixo)] + sufixo
        n += 1
    return saida


# ── Os turnos de um modelo ────────────────────────────────────────────────

def turnos(roteiro):
    return (Rota.query.filter(Rota.roteiro_id == roteiro.id)
            .order_by(Rota.hora_inicio, Rota.id).all())


def outros_turnos(rota):
    """Os demais turnos do mesmo modelo (ativos ou não)."""
    if rota.roteiro_id is None:
        return []
    return (Rota.query.filter(Rota.roteiro_id == rota.roteiro_id, Rota.id != rota.id)
            .order_by(Rota.hora_inicio, Rota.id).all())


def nomes_dos_turnos(rotas):
    """"2º Turno e Noite" — como a tela fala dos turnos nos recados."""
    rotulos = [r.turno for r in rotas]
    if len({x.lower() for x in rotulos}) < len(rotulos):
        rotulos = [r.nome for r in rotas]
    if len(rotulos) < 2:
        return ''.join(rotulos)
    return ', '.join(rotulos[:-1]) + ' e ' + rotulos[-1]


def responsaveis(rota, hoje=None):
    """Quem está escalado neste turno (hoje ou daqui em diante):
    ``[{'nome', 'dias_semana', 'desde'}]``; ``desde`` só quando ainda não
    começou. Lista vazia = sem responsável."""
    hoje = hoje or tempo.hoje()
    saida = []
    for e in rota.escalas:
        if not e.is_active or (e.data_fim is not None and e.data_fim < hoje):
            continue
        if e.pessoa is not None:
            if not e.pessoa.is_active or e.pessoa.is_deleted:
                continue
            nome = e.pessoa.name
        elif e.funcionario is not None:
            nome = e.funcionario.nome
        else:
            continue
        saida.append({'nome': nome, 'dias_semana': e.dias_semana or '',
                      'desde': (tempo.dia_relativo(e.data_inicio, hoje, '%d/%m')
                                if e.data_inicio > hoje else None)})
    return saida


# ── Modelo e turnos sempre coerentes ──────────────────────────────────────

def _ligar_itens(rota, roteiro):
    """Toda linha em uso do turno aponta para uma área do modelo: a que ainda
    não aponta ganha a área igual (mesmo ponto e checklist) ou uma nova."""
    soltos = [i for i in rota.itens if i.is_active and i.roteiro_item_id is None]
    if not soltos:
        return
    usadas = {i.roteiro_item_id for i in rota.itens if i.roteiro_item_id is not None}
    areas = RoteiroItem.query.filter_by(roteiro_id=roteiro.id, is_active=True).all()
    for item in sorted(soltos, key=lambda i: (i.ordem or 0, i.id or 0)):
        area = next((a for a in areas if a.id not in usadas and a.ponto_id == item.ponto_id
                     and a.modelo_id == item.modelo_id), None)
        if area is None:
            area = RoteiroItem(roteiro_id=roteiro.id, ponto_id=item.ponto_id,
                               modelo_id=item.modelo_id, ordem=item.ordem or 0,
                               tempo_previsto_min=item.tempo_previsto_min)
            db.session.add(area)
            db.session.flush()
        usadas.add(area.id)
        item.roteiro_item_id = area.id
    db.session.flush()


def garantir_roteiro(rota):
    """O modelo do turno; a rota que ainda não tem um ganha o dela."""
    roteiro = db.session.get(Roteiro, rota.roteiro_id) if rota.roteiro_id else None
    if roteiro is None:
        roteiro = Roteiro(client_id=rota.client_id, nome=_livre(
            Roteiro, rota.client_id, nome_do_modelo(rota.nome, rota.turno)))
        db.session.add(roteiro)
        db.session.flush()
        rota.roteiro = roteiro
        db.session.flush()
    _ligar_itens(rota, roteiro)
    return roteiro


def acompanhar_nome(rota):
    """A rota de um turno só mudou de nome: o modelo acompanha."""
    roteiro = db.session.get(Roteiro, rota.roteiro_id) if rota.roteiro_id else None
    if roteiro is None or outros_turnos(rota):
        return
    roteiro.nome = _livre(Roteiro, roteiro.client_id, nome_do_modelo(rota.nome, rota.turno),
                          menos=roteiro.id)
    db.session.flush()


def aposentar(rota, sufixo):
    """A rota foi substituída (planilha): sem outro turno em uso, o modelo dela
    libera o nome para o modelo novo."""
    roteiro = db.session.get(Roteiro, rota.roteiro_id) if rota.roteiro_id else None
    if roteiro is None or any(t.is_active for t in outros_turnos(rota)):
        return
    roteiro.nome = _livre(Roteiro, roteiro.client_id,
                          f'{roteiro.nome[:110]} ({sufixo})', menos=roteiro.id)
    db.session.flush()


# ── O horário contado a partir do início do turno ─────────────────────────

def _duracao(rota):
    return servico.minutos_no_turno(rota, rota.hora_fim) or 24 * 60


def _somar(hora, minutos):
    total = (hora.hour * 60 + hora.minute + minutos) % (24 * 60)
    return time(total // 60, total % 60)


def deslocar(hora, base, alvo, respeitar_intervalo=True):
    """``hora`` do turno ``base`` no turno ``alvo``, contada do início; None
    quando não cabe no turno."""
    depois = servico.minutos_no_turno(base, hora)
    if depois > _duracao(alvo):
        return None
    if respeitar_intervalo and alvo.intervalo_inicio and alvo.intervalo_fim:
        ini = servico.minutos_no_turno(alvo, alvo.intervalo_inicio)
        fim = servico.minutos_no_turno(alvo, alvo.intervalo_fim)
        if ini <= depois < fim:
            if fim > _duracao(alvo):
                return None
            depois = fim
    return _somar(alvo.hora_inicio, depois)


def _horas_no_turno(texto, base, alvo):
    horas = set()
    for pedaco in re.split(r'[,;\s]+', texto or ''):
        try:
            hora = datetime.strptime(pedaco, '%H:%M').time()
        except ValueError:
            continue
        nova = deslocar(hora, base, alvo)
        if nova is not None:
            horas.add(nova)
    return ', '.join(h.strftime('%H:%M') for h in sorted(
        horas, key=lambda h: servico.minutos_no_turno(alvo, h)))


def _linha_no_turno(alvo, origem, base, area_id):
    """A linha do turno ``alvo`` para a área que ``origem`` (linha do turno
    ``base``) faz."""
    dias = ''.join(d for d in (origem.dias_semana or '') if d in alvo.dias_semana)
    if not dias or dias == alvo.dias_semana:
        dias = None
    por_dia = {}
    for dia, texto in origem.horarios_por_dia_dict.items():
        horas = _horas_no_turno(texto, base, alvo) if dia in (dias or alvo.dias_semana) else ''
        if horas:
            por_dia[dia] = horas
    horarios = _horas_no_turno(origem.horarios, base, alvo) or None
    if horarios is None and not origem.frequencia_min:
        horarios = alvo.hora_inicio.strftime('%H:%M')
    return RotaItem(rota_id=alvo.id, roteiro_item_id=area_id, ponto_id=origem.ponto_id,
                    modelo_id=origem.modelo_id, ordem=origem.ordem,
                    tempo_previsto_min=origem.tempo_previsto_min, horarios=horarios,
                    frequencia_min=origem.frequencia_min, dias_semana=dias,
                    horarios_por_dia=(json.dumps(por_dia, ensure_ascii=False, sort_keys=True)
                                      if por_dia else None), is_active=True)


def refletir_item(rota, item, antes=None):
    """A linha ``item`` do turno ``rota`` foi incluída ou mudada: o modelo e os
    outros turnos acompanham. ``antes``: os ``CAMPOS_DO_MODELO`` de antes da
    mudança (None na inclusão). Só vai para os outros o que de fato mudou —
    os horários deles ficam como estão. → os outros turnos que mudaram."""
    if item.roteiro_item_id is None and not item.is_active:
        return []
    roteiro = garantir_roteiro(rota)
    area = db.session.get(RoteiroItem, item.roteiro_item_id)
    if area is None:
        return []
    mudou = {c: getattr(item, c) for c in CAMPOS_DO_MODELO
             if antes is not None and getattr(item, c) != antes[c]}
    for campo, valor in mudou.items():
        setattr(area, campo, valor)
    if item.is_active:
        area.is_active = True
    mexidos = []
    for outro in outros_turnos(rota):
        _ligar_itens(outro, roteiro)
        dele = [i for i in outro.itens if i.roteiro_item_id == area.id]
        if not dele:
            if item.is_active:
                outro.itens.append(_linha_no_turno(outro, item, rota, area.id))
                mexidos.append(outro)
            continue
        alterado = False
        for linha in dele:
            for campo, valor in mudou.items():
                if getattr(linha, campo) != valor:
                    setattr(linha, campo, valor)
                    alterado = True
            if item.is_active and not linha.is_active:
                linha.is_active = True
                alterado = True
        if alterado:
            mexidos.append(outro)
    db.session.flush()
    return mexidos


def ativar_area(rota, item, ativo):
    """Tirar a área da rota (ou voltar com ela): vale para o modelo e todos os
    turnos. Nada se apaga. → os outros turnos que mudaram."""
    if ativo:
        item.is_active = True
        db.session.flush()
        return refletir_item(rota, item)
    garantir_roteiro(rota)
    item.is_active = False
    area = (db.session.get(RoteiroItem, item.roteiro_item_id)
            if item.roteiro_item_id else None)
    mexidos = []
    if area is not None:
        area.is_active = False
        for outro in outros_turnos(rota):
            linhas = [i for i in outro.itens if i.roteiro_item_id == area.id and i.is_active]
            for linha in linhas:
                linha.is_active = False
            if linhas:
                mexidos.append(outro)
    db.session.flush()
    return mexidos


def acompanhar_checklist(ponto, anterior_id, novo_id):
    """A área trocou de checklist e as linhas das rotas passaram para o novo
    (``centros.trocar_checklist``): o modelo acompanha. A área do modelo com
    linha que ficou no antigo continua como está."""
    for area in RoteiroItem.query.filter_by(ponto_id=ponto.id, modelo_id=anterior_id):
        ficou = RotaItem.query.filter_by(roteiro_item_id=area.id, modelo_id=anterior_id,
                                         is_active=True).first()
        if ficou is None:
            area.modelo_id = novo_id
    db.session.flush()


# ── Turno novo ────────────────────────────────────────────────────────────

def _areas_em_uso(roteiro):
    return (RoteiroItem.query.filter_by(roteiro_id=roteiro.id, is_active=True)
            .order_by(RoteiroItem.ordem, RoteiroItem.id).all())


def _linha_de(area, preferido, lista):
    """(turno, linha) de onde sair os horários da área: o turno escolhido ou,
    se ele não a tem, o primeiro que tiver."""
    for turno in [preferido] + [t for t in lista if t.id != preferido.id]:
        linha = next((i for i in turno.itens
                      if i.roteiro_item_id == area.id and i.is_active), None)
        if linha is not None:
            return turno, linha
    return None, None


def novo_turno(rota, dados):
    """Mais um turno da rota modelo de ``rota``: mesmas áreas, QR e checklists
    (nada é recadastrado); horários contados a partir do início, tirados do
    turno ``turno_base_id`` (ou de ``rota``). Sem escala. → o turno novo."""
    roteiro = garantir_roteiro(rota)
    lista = turnos(roteiro)
    for t in lista:
        _ligar_itens(t, roteiro)
    pedido = _limpo(dados.get('turno_base_id'))
    base = rota if not pedido else next((t for t in lista if str(t.id) == pedido), None)
    if base is None:
        raise RegraDaRota('Escolha um turno desta rota para copiar os horários.')
    turno = _limpo(dados.get('turno'))[:50]
    if not turno:
        raise RegraDaRota('Informe o nome do turno (ex.: Tarde ou 2º Turno).')
    inicio = servico._hora(dados.get('hora_inicio'), 'Início do turno')
    fim = servico._hora(dados.get('hora_fim'), 'Fim do turno')
    dias = servico._dias(dados.get('dias_semana'))
    for t in lista:
        if (t.is_active and t.turno.lower() == turno.lower() and t.hora_inicio == inicio
                and t.hora_fim == fim and set(t.dias_semana) & set(dias)):
            raise RegraDaRota(f'Esta rota já tem o turno "{t.turno}" nesse horário.')
    nome = _limpo(dados.get('nome'))[:150] or _livre(
        Rota, rota.client_id, f'{roteiro.nome[:96]} - {turno}')
    # O intervalo (almoço) também conta a partir do início; o que não cabe
    # no turno novo fica sem.
    molde = Rota(hora_inicio=inicio, hora_fim=fim)
    intervalo = [deslocar(h, base, molde, respeitar_intervalo=False) if h else None
                 for h in (base.intervalo_inicio, base.intervalo_fim)]
    if None in intervalo or intervalo[0] == intervalo[1]:
        intervalo = [None, None]
    nova = servico.salvar_rota(base.local, None, {
        'nome': nome, 'turno': turno, 'hora_inicio': inicio.strftime('%H:%M'),
        'hora_fim': fim.strftime('%H:%M'), 'dias_semana': dias,
        'tolerancia_min': base.tolerancia_min,
        'presencas_por_turno': str(base.presencas_por_turno),
        'presenca_prazo_min': base.presenca_prazo_min,
        'intervalo_inicio': intervalo[0].strftime('%H:%M') if intervalo[0] else '',
        'intervalo_fim': intervalo[1].strftime('%H:%M') if intervalo[1] else '',
        'observacoes': base.observacoes or ''}, roteiro=roteiro)
    nova.funciona_em_feriado = base.funciona_em_feriado
    for area in _areas_em_uso(roteiro):
        origem_turno, origem = _linha_de(area, base, lista)
        if origem is not None:
            nova.itens.append(_linha_no_turno(nova, origem, origem_turno, area.id))
    db.session.flush()
    return nova


# ── Copiar para outra operação ────────────────────────────────────────────

def _ponto_igual(destino, ambiente, origem, autor):
    """O ponto de mesmo nome no ambiente do destino, ou um novo (com QR novo).
    → (ponto, criado?)."""
    from facilities.cadastros import servico as cad
    from facilities.cadastros.models import PontoInspecao
    pontos = (PontoInspecao.query.filter_by(ambiente_id=ambiente.id)
              .order_by(PontoInspecao.is_active.desc(), PontoInspecao.id).all())
    achado = next((p for p in pontos if nomes.mesmo_nome(p.nome, origem.nome)), None)
    if achado is not None:
        if not achado.is_active:
            raise RegraDaRota(f'A área "{achado.nome}" está desativada na operação de destino. '
                              'Reative-a lá antes de copiar.')
        return achado, False
    novo = cad.salvar_ponto(destino, None, {'nome': origem.nome, 'ambiente_id': ambiente.id,
                                            'descricao': origem.descricao or ''}, autor)
    db.session.flush()
    return novo, True


def _perguntas(itens):
    return [{k: v for k, v in i.items() if k != 'foto_ref'} for i in itens]


def _checklist_no_destino(destino, origem, autor):
    """O checklist do destino IGUAL ao da origem (mesmas perguntas e mesmas
    exigências), ou uma cópia nova. Nada do destino é alterado. Foto de
    referência e POP/FIT que são só da operação de origem não vão junto; os da
    biblioteca da Trino vão. → (checklist, criado?, deixou anexo para trás?)."""
    versao = origem.versao_atual
    if versao is None:
        raise RegraDaRota(f'Publique o checklist "{origem.nome}" antes de copiar a rota.')
    itens = servico.itens_da_versao(versao)
    parecidos = [ChecklistModelo.nome == origem.nome]
    if origem.origem_id:
        parecidos.append(ChecklistModelo.origem_id == origem.origem_id)
    for m in (ChecklistModelo.query.filter(ChecklistModelo.client_id == destino.id,
                                           ChecklistModelo.is_active.is_(True),
                                           db.or_(*parecidos)).order_by(ChecklistModelo.id)):
        v = m.versao_atual
        if (v is not None and _perguntas(servico.itens_da_versao(v)) == _perguntas(itens)
                and (v.exige_foto_antes, v.exige_foto_depois, v.materiais, v.epi)
                == (versao.exige_foto_antes, versao.exige_foto_depois, versao.materiais,
                    versao.epi)):
            return m, False, False
    deixou = False
    da_biblioteca = str(origem.origem_id or '')
    copiados = []
    for item in itens:
        item = dict(item)
        ref = item.get('foto_ref')
        if ref and ref.split('/')[1] != da_biblioteca:
            del item['foto_ref']
            deixou = True
        copiados.append(item)
    ja_tem_copia = origem.origem_id and ChecklistModelo.query.filter_by(
        client_id=destino.id, origem_id=origem.origem_id).first() is not None
    novo = ChecklistModelo(client_id=destino.id, descricao=origem.descricao,
                           nome=_livre(ChecklistModelo, destino.id, origem.nome),
                           origem_id=None if ja_tem_copia else origem.origem_id)
    db.session.add(novo)
    db.session.flush()
    chaves_da_biblioteca = {d.storage_key for d in ChecklistDocumento.query.filter_by(
        modelo_id=origem.origem_id, is_active=True)} if origem.origem_id else set()
    for doc in servico.documentos_ativos(origem):
        if doc.storage_key not in chaves_da_biblioteca:
            deixou = True
            continue
        db.session.add(ChecklistDocumento(modelo_id=novo.id, nome=doc.nome, mime=doc.mime,
                                          tamanho=doc.tamanho, storage_key=doc.storage_key,
                                          enviado_por=autor.id if autor else None))
    servico.publicar(novo, copiados, {'exige_foto_antes': versao.exige_foto_antes,
                                      'exige_foto_depois': versao.exige_foto_depois,
                                      'materiais': versao.materiais, 'epi': versao.epi}, autor)
    return novo, True, deixou


def copiar_para_operacao(rota, destino, autor):
    """O modelo de ``rota`` e os turnos em uso, como rota NOVA em ``destino``:
    mesma estrutura, ordem e horários; as áreas do destino quando são as
    mesmas (setor, ambiente e ponto), as que faltam criadas com QR novo. Sem
    escala, leituras ou histórico. Quem chama confere o acesso às duas
    operações; o commit é dele. → (modelo novo, turnos novos, resumo)."""
    from facilities.cadastros.servico import CadastroInvalido, registrar
    from facilities.rotas.rotas_prontas import _ambiente, _setor
    if destino.id == rota.client_id:
        raise RegraDaRota('Escolha outra operação. Para outro turno nesta mesma operação, use '
                          '"Incluir turno".')
    if not destino.is_active:
        raise RegraDaRota('A operação de destino está desativada.')
    origem = garantir_roteiro(rota)
    lista = turnos(origem)
    for t in lista:
        _ligar_itens(t, origem)
    em_uso = [t for t in lista if t.is_active]
    if not em_uso:
        raise RegraDaRota('Reative pelo menos um turno desta rota antes de copiar.')
    resumo = {'setores': 0, 'ambientes': 0, 'pontos': 0, 'checklists': 0, 'areas': 0,
              'reaproveitadas': 0, 'sem_anexo': False}
    novo = Roteiro(client_id=destino.id, origem_id=origem.id,
                   nome=_livre(Roteiro, destino.id, origem.nome),
                   observacoes=origem.observacoes)
    db.session.add(novo)
    db.session.flush()
    correspondencia = {}                 # área da origem → (área nova, ponto, checklist)
    checklists = {}
    try:
        for area in _areas_em_uso(origem):
            ponto = area.ponto
            if not ponto.is_active:
                continue                 # a área excluída na origem não vai
            amb_origem = ponto.ambiente
            setor, criado = _setor(destino, amb_origem.setor.nome, autor)
            resumo['setores'] += criado
            ambiente, criado = _ambiente(destino, setor, amb_origem.nome, autor)
            resumo['ambientes'] += criado
            alvo, criado = _ponto_igual(destino, ambiente, ponto, autor)
            resumo['pontos'] += criado
            resumo['reaproveitadas'] += not criado
            resumo['areas'] += 1
            if area.modelo_id not in checklists:
                m, novo_ck, deixou = _checklist_no_destino(destino, area.modelo, autor)
                checklists[area.modelo_id] = m
                resumo['checklists'] += novo_ck
                resumo['sem_anexo'] = resumo['sem_anexo'] or deixou
            checklist = checklists[area.modelo_id]
            if criado:
                alvo.checklist_id = checklist.id
            copia = RoteiroItem(roteiro_id=novo.id, ponto_id=alvo.id, modelo_id=checklist.id,
                                ordem=area.ordem, tempo_previsto_min=area.tempo_previsto_min)
            db.session.add(copia)
            db.session.flush()
            correspondencia[area.id] = (copia.id, alvo.id, checklist.id)
    except CadastroInvalido as erro:
        raise RegraDaRota(str(erro)) from erro
    novas = []
    for t in em_uso:
        nova = servico.salvar_rota(destino, None, {
            'nome': _livre(Rota, destino.id, t.nome), 'turno': t.turno,
            'hora_inicio': t.hora_inicio.strftime('%H:%M'),
            'hora_fim': t.hora_fim.strftime('%H:%M'), 'dias_semana': t.dias_semana,
            'tolerancia_min': t.tolerancia_min,
            # A presença aleatória começa desligada na operação nova (D48).
            'presencas_por_turno': '0', 'presenca_prazo_min': t.presenca_prazo_min,
            'intervalo_inicio': t.intervalo_inicio.strftime('%H:%M') if t.intervalo_inicio else '',
            'intervalo_fim': t.intervalo_fim.strftime('%H:%M') if t.intervalo_fim else '',
            'observacoes': t.observacoes or ''}, roteiro=novo)
        nova.funciona_em_feriado = t.funciona_em_feriado
        for area_id, (copia_id, ponto_id, checklist_id) in correspondencia.items():
            area = db.session.get(RoteiroItem, area_id)
            origem_turno, linha = _linha_de(area, t, lista)
            if linha is None:
                continue
            item = _linha_no_turno(nova, linha, origem_turno, copia_id)
            if origem_turno.id == t.id:
                # O mesmo turno: os horários são os de lá, sem conta nenhuma.
                item.horarios, item.dias_semana = linha.horarios, linha.dias_semana
                item.horarios_por_dia = linha.horarios_por_dia
            item.ponto_id, item.modelo_id = ponto_id, checklist_id
            nova.itens.append(item)
        db.session.flush()
        registrar('rota', nova, 'copiada', None, autor, client_id=destino.id)
        novas.append(nova)
    db.session.flush()
    return novo, novas, resumo
