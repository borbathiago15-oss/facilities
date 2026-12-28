"""As regras das rotas e checklists (Fase 4A). As telas só chamam aqui.

Em uma frase cada:

* Checklist: publicar cria a versão seguinte (se algo mudou); a versão
  publicada nunca muda.
* Biblioteca: o modelo da Trino (sem local) é COPIADO para o local; a rota
  só usa modelo do próprio local.
* Rota: do local e do turno, com itens (ponto + modelo + horários fixos e/ou
  frequência) e escala (quem, em que dias).
* Agendador: gera as tarefas de hoje e amanhã — rodar duas vezes não
  duplica — e marca como PERDIDA a tarefa do turno que já acabou.
* Execução: só com o QR do ponto certo; a partir de (horário − tolerância);
  no prazo se começou até (horário + tolerância); obrigatórios respondidos;
  fotos exigidas presentes; o mesmo envio repetido não duplica.
* "Não realizada": motivo obrigatório; pode abrir chamado na hora.

O commit é sempre de quem chama.
"""
import json
import re
import unicodedata
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import NamedTuple

from itsdangerous import BadSignature, URLSafeTimedSerializer
from flask import current_app
from sqlalchemy.exc import IntegrityError

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.textos import palavra, plural
from facilities.core.models import User
from facilities.cadastros.models import PontoInspecao
from facilities.rotas import celular
from facilities.rotas.models import (
    CONCLUIDA_COM_ATRASO, CONCLUIDA_NO_PRAZO, ENCERRADAS, MOTIVOS_ATRASO, MOTIVOS_NAO_FEITO,
    MOTIVOS_NAO_REALIZADA, MOTIVOS_TROCA, NAO_REALIZADA, PERDIDA, PREVISTA, RESPOSTA_NAO_FEITO, TIPOS_DE_ITEM,
    TOLERANCIA_ATRASO_MIN, TOLERANCIA_PADRAO_MIN, AgendadorExecucao, ChecklistModelo, ChecklistVersao, Execucao,
    ExecucaoCorrecao, ExecucaoFoto, NaoConformidade, Rota, RotaEscala, RotaItem, TarefaDia)

DIAS_DA_SEMANA = {'1': 'seg', '2': 'ter', '3': 'qua', '4': 'qui', '5': 'sex', '6': 'sáb',
                  '7': 'dom'}
PERFIS_QUE_EXECUTAM = ('encarregado', 'asg', 'tecnico', 'supervisor', 'pleno', 'gerente',
                       'master')
PERFIS_ESCALAVEIS = ('encarregado', 'asg', 'tecnico', 'supervisor')
ITENS_MAX = 60
FREQUENCIA_MIN, FREQUENCIA_MAX = 15, 12 * 60
VALIDADE_DA_LEITURA = timedelta(hours=14)
# O aparelho pode estar alguns minutos adiantado; mais que isso é relógio errado.
FOLGA_DO_RELOGIO = timedelta(minutes=10)
JANELA_SEM_SINAL = timedelta(days=7)


class RegraDaRota(ValueError):
    """Recusa com mensagem pronta para a tela; ``codigo`` é o HTTP.

    ``codigo_app`` é a marca que o aplicativo lê para agir (ex.: 'sem_chegada'
    manda ler o QR da entrada; 'motivo_atraso' abre a pergunta do motivo) e
    ``extra`` leva os números da mensagem (duração, previsto). A API devolve
    ``{'error', 'motivo', 'extra'}``."""

    def __init__(self, mensagem, codigo=400, codigo_app=None, extra=None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo
        self.codigo_app = codigo_app
        self.extra = extra or {}

    def como_json(self):
        corpo = {'error': self.mensagem}
        if self.codigo_app:
            corpo['motivo'] = self.codigo_app
        if self.extra:
            corpo['extra'] = self.extra
        return corpo


# ── Checklist ─────────────────────────────────────────────────────────────

def _slug(texto):
    s = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    s = re.sub(r'[^a-zA-Z0-9]+', '_', s).strip('_').lower()
    return s[:50] or 'item'


def _numero(bruto):
    if bruto in (None, ''):
        return None
    try:
        return float(str(bruto).replace(',', '.'))
    except ValueError:
        raise RegraDaRota(f'"{bruto}" não é um número.')


COMO_FAZER_MAX = 400
PROBLEMA_MAX = 120
MATERIAIS_MAX = 2000
OBSERVACOES_MAX = 4000
TEMPO_PREVISTO_MIN, TEMPO_PREVISTO_MAX = 1, 480
CHAVE_DA_REFERENCIA = re.compile(r'^checklists/\d+/ref/[0-9a-f]{32}\.(jpg|png|webp)$')


def guardar_referencia(modelo, arquivo):
    """A foto de referência de um item (como deve ficar) → a chave guardada."""
    from facilities.core.anexos import storage
    dados, ext, mime = ler_imagem(arquivo)
    chave = f'checklists/{modelo.id}/ref/{uuid.uuid4().hex}.{ext}'
    storage().save(chave, dados, mime)
    return chave


def normalizar_itens(brutos, modelo=None):
    """Os itens do formulário → a lista que vai para a versão (ou erro).

    Com ``modelo``, a foto de referência só vale se a chave for deste
    checklist (ou do modelo da biblioteca de onde ele foi copiado): a chave
    de outro local, conhecida por quem já teve acesso a ele, não é aceita
    (auditoria SEC-019)."""
    donos = None
    if modelo is not None:
        donos = {str(modelo.id)} | ({str(modelo.origem_id)} if modelo.origem_id else set())
    itens, codigos = [], set()
    for b in brutos:
        texto = (b.get('texto') or '').strip()[:300]
        if not texto:
            continue
        tipo = b.get('tipo') or 'sim_nao'
        if tipo not in TIPOS_DE_ITEM:
            raise RegraDaRota(f'Tipo de pergunta desconhecido em "{texto}".')
        codigo = (b.get('codigo') or '').strip() or _slug(texto)
        base, n = codigo, 2
        while codigo in codigos:
            codigo = f'{base}_{n}'
            n += 1
        codigos.add(codigo)
        item = {'codigo': codigo, 'texto': texto, 'tipo': tipo,
                'obrigatorio': bool(b.get('obrigatorio')),
                'exige_foto': bool(b.get('exige_foto'))}
        # "Como fazer" e a foto de referência (como deve ficar): o que o ASG
        # vê no celular embaixo da pergunta. Ficam no JSON da versão — não
        # precisam de coluna — e a versão publicada não muda depois.
        como = (b.get('como_fazer') or '').strip()[:COMO_FAZER_MAX]
        if como:
            item['como_fazer'] = como
        # O problema que o público marca no QR quando este item falha
        # ("Papel reposto?" → "Falta papel"). Sem ele, a pergunta prefixada.
        problema = (b.get('problema') or '').strip()[:PROBLEMA_MAX]
        if problema:
            item['problema'] = problema
        ref = (b.get('foto_ref') or '').strip()
        if ref and CHAVE_DA_REFERENCIA.match(ref) and (
                donos is None or ref.split('/')[1] in donos):
            item['foto_ref'] = ref
        if tipo == 'escolha':
            brutas = b.get('opcoes') or ''
            if isinstance(brutas, (list, tuple)):     # item já normalizado (cópia, nova versão)
                brutas = ';'.join(brutas)
            opcoes = [o.strip()[:80] for o in re.split(r'[;\n]', brutas) if o.strip()]
            if len(opcoes) < 2:
                raise RegraDaRota(f'"{texto}": escreva pelo menos duas opções, separadas '
                                  'por ponto e vírgula.')
            item['opcoes'] = opcoes
        if tipo == 'numero':
            mn, mx = _numero(b.get('minimo')), _numero(b.get('maximo'))
            if mn is not None and mx is not None and mn > mx:
                raise RegraDaRota(f'"{texto}": o mínimo é maior que o máximo.')
            item['minimo'], item['maximo'] = mn, mx
        if tipo == 'sim_nao':
            problema = b.get('problema_se') or ''
            item['problema_se'] = problema if problema in ('sim', 'nao') else ''
        se = b.get('mostrar_se') or ''
        if isinstance(se, dict):
            se = f"{se.get('codigo', '')}={se.get('valor', '')}"
        se = se.strip()
        if se:
            # "codigo=valor": a pergunta só aparece quando a outra tem esse valor.
            alvo, _, valor = se.partition('=')
            alvo = alvo.strip()
            if alvo not in codigos - {codigo}:
                raise RegraDaRota(f'"{texto}": a condição precisa citar uma pergunta '
                                  'anterior (pelo código dela).')
            item['mostrar_se'] = {'codigo': alvo, 'valor': valor.strip()}
        itens.append(item)
    if not itens:
        raise RegraDaRota('O checklist precisa de pelo menos uma pergunta.')
    if len(itens) > ITENS_MAX:
        raise RegraDaRota(f'No máximo {ITENS_MAX} perguntas por checklist.')
    return itens


def criar_modelo(client_id, dados, autor):
    nome = (dados.get('nome') or '').strip()[:150]
    if not nome:
        raise RegraDaRota('Dê um nome ao checklist (ex.: Limpeza de banheiro).')
    q = ChecklistModelo.query.filter(db.func.lower(ChecklistModelo.nome) == nome.lower())
    q = q.filter(ChecklistModelo.client_id.is_(None) if client_id is None
                 else ChecklistModelo.client_id == client_id)
    if q.first() is not None:
        raise RegraDaRota('Já existe um checklist com este nome aqui.')
    m = ChecklistModelo(client_id=client_id, nome=nome,
                        descricao=(dados.get('descricao') or '').strip() or None)
    db.session.add(m)
    db.session.flush()
    return m


def publicar(modelo, itens, dados, autor):
    """Publica a versão seguinte se algo mudou; devolve (versão, publicou?)."""
    antes = bool(dados.get('exige_foto_antes'))
    depois = bool(dados.get('exige_foto_depois'))
    modelo.exige_foto_antes, modelo.exige_foto_depois = antes, depois
    if 'descricao' in dados:
        modelo.descricao = (dados.get('descricao') or '').strip() or None
    atual = modelo.versao_atual
    novo_json = json.dumps(itens, ensure_ascii=False, sort_keys=True)
    # Material usado e EPI (plano de limpeza): ficam na versão. Fora do
    # formulário (chave ausente), continuam os da versão atual.
    materiais = ((dados.get('materiais') or '').strip()[:MATERIAIS_MAX] or None) \
        if 'materiais' in dados else (atual.materiais if atual else None)
    epi = ((dados.get('epi') or '').strip()[:MATERIAIS_MAX] or None) \
        if 'epi' in dados else (atual.epi if atual else None)
    if atual is not None and atual.itens_json == novo_json \
            and atual.exige_foto_antes == antes and atual.exige_foto_depois == depois \
            and atual.materiais == materiais and atual.epi == epi:
        return atual, False
    v = ChecklistVersao(modelo_id=modelo.id, numero=(atual.numero + 1) if atual else 1,
                        itens_json=novo_json, exige_foto_antes=antes,
                        exige_foto_depois=depois, materiais=materiais, epi=epi,
                        publicada_por=getattr(autor, 'id', None))
    db.session.add(v)
    db.session.flush()
    db.session.refresh(modelo)
    return v, True


# ── POP / FIT do checklist ────────────────────────────────────────────────

DOCUMENTOS_POR_CHECKLIST = 10


def anexar_documento(modelo, arquivo, autor):
    """Guarda o POP/FIT (PDF, Excel, Word ou imagem — extensão E assinatura
    conferidas, a mesma regra dos anexos da casa)."""
    from facilities.core.anexos import (ANEXO_ASSINATURA, ANEXO_MAX, ANEXO_TIPOS,
                                        imagem_aceitavel, subir)
    from facilities.rotas.models import ChecklistDocumento
    if arquivo is None or not getattr(arquivo, 'filename', ''):
        raise RegraDaRota('Escolha o arquivo do POP ou da FIT.')
    if len(documentos_ativos(modelo)) >= DOCUMENTOS_POR_CHECKLIST:
        raise RegraDaRota(f'No máximo {DOCUMENTOS_POR_CHECKLIST} documentos por checklist. '
                          'Retire um antigo antes.')
    nome = arquivo.filename.replace('\\', '/').rsplit('/', 1)[-1].strip()[:200] or 'documento'
    ext = nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''
    dados = arquivo.read(ANEXO_MAX + 1)
    assinaturas = ANEXO_ASSINATURA.get(ext)
    if ext not in ANEXO_TIPOS or ext == 'csv' or not dados or len(dados) > ANEXO_MAX \
            or (assinaturas and not any(dados.startswith(a) for a in assinaturas)) \
            or not imagem_aceitavel(dados, ext):
        raise RegraDaRota('Envie o POP/FIT em PDF, Excel, Word ou imagem (até 25 MB).')
    chave = f'checklists/{modelo.id}/docs/{uuid.uuid4().hex}.{ext}'
    # Gravação desfeita → o arquivo é apagado (sem órfão no armazenamento).
    subir(chave, dados, ANEXO_TIPOS[ext])
    doc = ChecklistDocumento(modelo_id=modelo.id, nome=nome, mime=ANEXO_TIPOS[ext],
                             tamanho=len(dados), storage_key=chave,
                             enviado_por=autor.id if autor else None)
    db.session.add(doc)
    db.session.flush()
    return doc


def documentos_ativos(modelo):
    from facilities.rotas.models import ChecklistDocumento
    return (ChecklistDocumento.query.filter_by(modelo_id=modelo.id, is_active=True)
            .order_by(ChecklistDocumento.id).all())


def copiar_da_biblioteca(origem, client_id, autor):
    if origem.client_id is not None or origem.versao_atual is None:
        raise RegraDaRota('Escolha um checklist publicado da biblioteca.')
    existe = ChecklistModelo.query.filter_by(client_id=client_id, origem_id=origem.id).first()
    if existe is not None:
        raise RegraDaRota(f'Esta operação já tem uma cópia: "{existe.nome}".')
    nome = origem.nome
    if ChecklistModelo.query.filter(ChecklistModelo.client_id == client_id,
                                    db.func.lower(ChecklistModelo.nome) == nome.lower()).first():
        nome = f'{nome} (cópia)'[:150]
    m = ChecklistModelo(client_id=client_id, nome=nome, descricao=origem.descricao,
                        origem_id=origem.id)
    db.session.add(m)
    db.session.flush()
    # O POP/FIT da biblioteca vai junto (o mesmo arquivo; interno ao copiar).
    from facilities.rotas.models import ChecklistDocumento
    for doc in documentos_ativos(origem):
        db.session.add(ChecklistDocumento(modelo_id=m.id, nome=doc.nome, mime=doc.mime,
                                          tamanho=doc.tamanho, storage_key=doc.storage_key,
                                          enviado_por=autor.id if autor else None))
    v = origem.versao_atual
    publicar(m, json.loads(v.itens_json), {'exige_foto_antes': v.exige_foto_antes,
                                           'exige_foto_depois': v.exige_foto_depois,
                                           'materiais': v.materiais, 'epi': v.epi}, autor)
    return m


def itens_da_versao(versao):
    return json.loads(versao.itens_json or '[]')


def dados_da_versao(versao):
    """O que a tela do técnico mostra além das perguntas: o material usado e
    o EPI da versão (vazios quando o checklist não os tem)."""
    return {'materiais': versao.materiais or '', 'epi': versao.epi or ''}


# ── Rotas ─────────────────────────────────────────────────────────────────

def _hora(bruto, rotulo):
    try:
        h, m = str(bruto or '').strip().split(':')[:2]
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise RegraDaRota(f'{rotulo}: use o formato 07:00.')


def _dias(bruto):
    dias = ''.join(sorted({d for d in str(bruto or '') if d in DIAS_DA_SEMANA}))
    if not dias:
        raise RegraDaRota('Escolha pelo menos um dia da semana.')
    return dias


def salvar_rota(local, rota, dados, roteiro=None):
    """Cria ou muda um TURNO. A rota nova nasce com o modelo dela
    (``rotas/roteiros.py``); com ``roteiro``, entra como mais um turno dele."""
    from facilities.rotas import roteiros
    nome = (dados.get('nome') or '').strip()[:150]
    turno = (dados.get('turno') or '').strip()[:50]
    if not nome or not turno:
        raise RegraDaRota('Informe o nome da rota e o turno.')
    outra = Rota.query.filter(Rota.client_id == local.id,
                              db.func.lower(Rota.nome) == nome.lower()).first()
    if outra is not None and (rota is None or outra.id != rota.id):
        raise RegraDaRota('Já existe uma rota com este nome nesta operação.')
    inicio = _hora(dados.get('hora_inicio'), 'Início do turno')
    fim = _hora(dados.get('hora_fim'), 'Fim do turno')
    if inicio == fim:
        raise RegraDaRota('O turno precisa ter duração (início e fim iguais).')
    # Campo ausente ou vazio: a rota que já existe fica com a dela; a nova,
    # com o padrão. "0" é zero mesmo (teste de estresse 2: ``or 15`` trocava
    # o zero por 15 e a edição sem o campo voltava a tolerância ao padrão).
    bruta = dados.get('tolerancia_min')
    try:
        tolerancia = (int(bruta) if str(bruta if bruta is not None else '').strip() != ''
                      else (rota.tolerancia_min if rota is not None
                            else TOLERANCIA_PADRAO_MIN))
    except (ValueError, TypeError):
        raise RegraDaRota('Tolerância em minutos, só o número.')
    if not 0 <= tolerancia <= 240:
        raise RegraDaRota('A tolerância vai de 0 a 240 minutos.')
    try:
        presencas = int(dados.get('presencas_por_turno') if dados.get('presencas_por_turno')
                        not in (None, '') else (rota.presencas_por_turno if rota else 2))
        prazo_presenca = int(dados.get('presenca_prazo_min') or
                             (rota.presenca_prazo_min if rota else 10))
    except ValueError:
        raise RegraDaRota('Confirmação de presença: use só números.')
    if not 0 <= presencas <= 6 or not 5 <= prazo_presenca <= 60:
        raise RegraDaRota('Confirmação de presença: de 0 a 6 por turno, com 5 a 60 minutos '
                          'para responder.')
    intervalo = _intervalo(dados, inicio, fim, rota)
    antes = (rota.nome, rota.turno) if rota is not None else None
    rota = rota or Rota(client_id=local.id)
    # Feriado: só mexe quando o formulário trouxe a opção (a marca escondida
    # ``feriado_no_form``): rota pronta e planilha não desligam sem querer.
    if dados.get('feriado_no_form'):
        rota.funciona_em_feriado = bool(dados.get('funciona_em_feriado'))
    rota.nome, rota.turno = nome, turno
    rota.hora_inicio, rota.hora_fim = inicio, fim
    rota.tolerancia_min = tolerancia
    rota.presencas_por_turno, rota.presenca_prazo_min = presencas, prazo_presenca
    rota.dias_semana = _dias(dados.get('dias_semana'))
    rota.intervalo_inicio, rota.intervalo_fim = intervalo
    if 'observacoes' in dados:
        rota.observacoes = (dados.get('observacoes') or '').strip()[:OBSERVACOES_MAX] or None
    if rota.id is None:
        if roteiro is not None:
            rota.roteiro = roteiro
        db.session.add(rota)
    db.session.flush()
    roteiros.garantir_roteiro(rota)
    if antes is not None and antes != (rota.nome, rota.turno):
        roteiros.acompanhar_nome(rota)
    return rota


def _intervalo(dados, inicio, fim, rota):
    """O intervalo do turno (ex.: almoço) → (início, fim) ou (None, None).

    Os dois juntos, dentro do turno, com duração. Fora do formulário (chaves
    ausentes), continua o da rota."""
    if 'intervalo_inicio' not in dados and 'intervalo_fim' not in dados:
        return (rota.intervalo_inicio, rota.intervalo_fim) if rota else (None, None)
    bi, bf = str(dados.get('intervalo_inicio') or '').strip(), \
        str(dados.get('intervalo_fim') or '').strip()
    if not bi and not bf:
        return None, None
    if not bi or not bf:
        raise RegraDaRota('Intervalo: informe o início e o fim (ex.: 11:00 e 12:00), ou '
                          'deixe os dois vazios.')
    ii, ff = _hora(bi, 'Início do intervalo'), _hora(bf, 'Fim do intervalo')
    if ii == ff:
        raise RegraDaRota('O intervalo precisa ter duração (início e fim iguais).')
    janela_ini = datetime.combine(tempo.hoje(), inicio)
    janela_fim = datetime.combine(tempo.hoje(), fim)
    if janela_fim <= janela_ini:
        janela_fim += timedelta(days=1)
    mi, mf = _dentro_da_janela(ii, janela_ini), _dentro_da_janela(ff, janela_ini)
    if mf <= mi:
        mf += timedelta(days=1)
    if not (janela_ini <= mi and mf <= janela_fim):
        raise RegraDaRota(f'O intervalo ({bi} às {bf}) precisa caber no turno '
                          f'({inicio.strftime("%H:%M")} às {fim.strftime("%H:%M")}).')
    return ii, ff


def _dentro_da_janela(hora, ini):
    """A hora (sem data) → o instante no turno que começa em ``ini``: se cai
    antes do início, é do dia seguinte (turno que vira a noite)."""
    m = datetime.combine(ini.date(), hora)
    if m < ini:
        m += timedelta(days=1)
    return m


def minutos_no_turno(rota, hora):
    """Quantos minutos depois do INÍCIO do turno cai ``hora`` (um ``time`` ou
    'HH:MM'). É a ordem dos horários de uma rota (teste de estresse 3): no
    turno que vira a noite, a madrugada vem DEPOIS das horas da noite — das
    22h às 6h, a 1h é depois das 23h, e não a primeira do dia."""
    if isinstance(hora, str):
        hora = datetime.strptime(hora.strip(), '%H:%M').time()
    return ((hora.hour * 60 + hora.minute)
            - (rota.hora_inicio.hour * 60 + rota.hora_inicio.minute)) % (24 * 60)


def _janela(rota, dia):
    """Início e fim do turno que COMEÇA em ``dia`` (horas locais, sem fuso)."""
    ini = datetime.combine(dia, rota.hora_inicio)
    fim = datetime.combine(dia, rota.hora_fim)
    if fim <= ini:
        fim += timedelta(days=1)
    return ini, fim


def _janela_do_intervalo(rota, ini):
    """O intervalo do turno que começa em ``ini`` → (início, fim) ou None."""
    if rota.intervalo_inicio is None or rota.intervalo_fim is None:
        return None
    mi = _dentro_da_janela(rota.intervalo_inicio, ini)
    mf = _dentro_da_janela(rota.intervalo_fim, ini)
    if mf <= mi:
        mf += timedelta(days=1)
    return mi, mf


def _horarios_fixos(bruto):
    out = set()
    for pedaco in re.split(r'[,;\s]+', bruto or ''):
        if pedaco:
            out.add(_hora(pedaco, f'Horário "{pedaco}"'))
    return sorted(out)


def _dias_do_item(bruto, rota):
    """Os dias do item: vazio = todos os da rota (None); informado, só dias
    em que a rota roda."""
    dias = ''.join(sorted({d for d in str(bruto or '') if d in DIAS_DA_SEMANA}))
    if not dias or dias == rota.dias_semana:
        return None
    fora = [DIAS_DA_SEMANA[d] for d in dias if d not in rota.dias_semana]
    if fora:
        raise RegraDaRota(f'A rota não roda em {", ".join(fora)}: '
                          f'{"tire esse dia" if len(fora) == 1 else "tire esses dias"} da '
                          'atividade ou inclua na rota.')
    return dias


_NOME_DO_DIA = {v: k for k, v in DIAS_DA_SEMANA.items()}
_NOME_DO_DIA.update({'sab': '6', 'sabado': '6', 'sábado': '6', 'domingo': '7', 'segunda': '1',
                     'terca': '2', 'terça': '2', 'quarta': '3', 'quinta': '4', 'sexta': '5'})


def _horarios_por_dia(bruto):
    """Horários diferentes num dia → {dia: [time]}. Aceita o JSON guardado
    ({"6": "07:00, 09:30"}) ou o texto do formulário, uma linha por dia
    ("sáb: 07:00, 09:30" ou "6: 07:00")."""
    if not bruto:
        return {}
    if isinstance(bruto, dict):
        pares = bruto.items()
    else:
        texto = str(bruto).strip()
        if texto.startswith('{'):
            try:
                pares = json.loads(texto).items()
            except (ValueError, AttributeError):
                raise RegraDaRota('Horários por dia ilegíveis.')
        else:
            pares = []
            for linha in re.split(r'[;\n]+', texto):
                if not linha.strip():
                    continue
                dia, sep, horas = linha.partition(':')
                if not sep or ':' not in horas:
                    raise RegraDaRota('Horários por dia: uma linha por dia, no formato '
                                      '"sáb: 07:00, 09:30".')
                pares.append((dia, horas))
    saida = {}
    for dia, horas in pares:
        d = _NOME_DO_DIA.get(str(dia).strip().lower(), str(dia).strip())
        if d not in DIAS_DA_SEMANA:
            raise RegraDaRota(f'Horários por dia: "{dia}" não é um dia da semana.')
        hs = _horarios_fixos(str(horas))
        if hs:
            saida[d] = hs
    return saida


def _tempo_previsto(bruto):
    """Minutos previstos para o checklist no ponto: vazio = sem controle;
    informado, de 1 a 480."""
    bruto = str(bruto if bruto is not None else '').strip()
    if not bruto:
        return None
    if not bruto.isascii() or not bruto.isdigit() \
            or not TEMPO_PREVISTO_MIN <= int(bruto) <= TEMPO_PREVISTO_MAX:
        raise RegraDaRota(f'Tempo previsto em minutos, de {TEMPO_PREVISTO_MIN} a '
                          f'{TEMPO_PREVISTO_MAX} (ex.: 30).')
    return int(bruto)


# O valor do campo "Checklist" que pede o checklist de cada ponto (o que a
# área já tem; sem ele, o que o nome, o ambiente ou o setor pedem).
CHECKLIST_AUTOMATICO = 'auto'


def _checklist_do_ponto(ponto, autor):
    """O checklist do próprio ponto, pelo cadastro de áreas
    (``centros.checklist_da_area``): o que a área tem ou, sem nenhum, o que o
    nome, o ambiente ou o setor dela pedem."""
    from facilities.cadastros import centros
    from facilities.cadastros.servico import CadastroInvalido
    try:
        return centros.checklist_da_area(ponto, autor)
    except CadastroInvalido as erro:
        raise RegraDaRota(str(erro)) from erro


def salvar_item(rota, item, dados, autor=None):
    """``modelo_id`` = ``CHECKLIST_AUTOMATICO``: o checklist é o do ponto
    (teste de estresse 3 — vários pontos de ambientes diferentes entravam
    todos com o checklist escolhido para o primeiro)."""
    from facilities.cadastros.models import PontoInspecao
    ponto = db.session.get(PontoInspecao, int(dados.get('ponto_id') or 0))
    if ponto is None or ponto.client_id != rota.client_id or not ponto.is_active:
        raise RegraDaRota('Escolha um ponto ativo desta operação.')
    if str(dados.get('modelo_id') or '').strip() == CHECKLIST_AUTOMATICO:
        modelo = _checklist_do_ponto(ponto, autor)
    else:
        modelo = db.session.get(ChecklistModelo, int(dados.get('modelo_id') or 0))
    if modelo is None or modelo.client_id != rota.client_id or not modelo.is_active:
        raise RegraDaRota('Escolha um checklist desta operação (copie da biblioteca, se '
                          'precisar).')
    if modelo.versao_atual is None:
        raise RegraDaRota('Publique o checklist antes de usá-lo numa rota.')
    fixos = _horarios_fixos(dados.get('horarios'))
    freq = dados.get('frequencia_min')
    freq = int(freq) if str(freq or '').strip().isdigit() else None
    if freq is not None and not FREQUENCIA_MIN <= freq <= FREQUENCIA_MAX:
        raise RegraDaRota(f'A frequência vai de {FREQUENCIA_MIN} minutos a '
                          f'{FREQUENCIA_MAX // 60} horas.')
    if not fixos and not freq:
        raise RegraDaRota('Diga os horários (ex.: 07:00, 09:00) ou a frequência '
                          '(ex.: a cada 60 minutos).')
    tempo_previsto = _tempo_previsto(dados.get('tempo_previsto_min'))
    ini, fim = _janela(rota, tempo.hoje())
    por_dia = _horarios_por_dia(dados.get('horarios_por_dia'))
    for h in fixos + [h for hs in por_dia.values() for h in hs]:
        momento = _dentro_da_janela(h, ini)
        if not ini <= momento <= fim:
            raise RegraDaRota(f'{h.strftime("%H:%M")} está fora do turno '
                              f'({rota.hora_inicio.strftime("%H:%M")} às '
                              f'{rota.hora_fim.strftime("%H:%M")}).')
    dias = _dias_do_item(dados.get('dias_semana'), rota)
    for d in por_dia:
        if d not in (dias or rota.dias_semana):
            raise RegraDaRota(f'Horários de {DIAS_DA_SEMANA[d]}: a atividade não acontece '
                              'nesse dia.')
    from facilities.rotas import roteiros
    antes = ({c: getattr(item, c) for c in roteiros.CAMPOS_DO_MODELO}
             if item is not None else None)
    item = item or RotaItem(rota_id=rota.id)
    item.ponto_id, item.modelo_id = ponto.id, modelo.id
    # Na ordem do turno, não a do relógio: no noturno, 23:00 antes de 01:00.
    item.horarios = ', '.join(h.strftime('%H:%M') for h in sorted(
        fixos, key=lambda h: minutos_no_turno(rota, h))) or None
    item.frequencia_min = freq
    item.tempo_previsto_min = tempo_previsto
    item.dias_semana = dias
    item.horarios_por_dia = json.dumps(
        {d: ', '.join(h.strftime('%H:%M') for h in hs) for d, hs in sorted(por_dia.items())},
        ensure_ascii=False) if por_dia else None
    item.ordem = int(dados.get('ordem') or 0) if str(dados.get('ordem') or '').isdigit() \
        else (item.ordem or len(rota.itens) + 1)
    if item.id is None:
        # Pela relação: a lista ``rota.itens`` já carregada nesta sessão passa
        # a ter o item (o agendador rodando na mesma operação o enxerga).
        rota.itens.append(item)
    db.session.flush()
    # A área, o checklist, a ordem e o tempo previsto são do modelo: os outros
    # turnos acompanham. Quem chama refaz a agenda de ``turnos_mexidos``.
    item.turnos_mexidos = roteiros.refletir_item(rota, item, antes)
    return item


def salvar_itens_em_lote(rota, ponto_ids, dados, autor=None):
    """Vários pontos de uma vez, com os mesmos horários e o mesmo checklist
    (ex.: os 10 banheiros da rota de limpeza) — ou, com o checklist
    "automático", cada ponto com o seu. Tudo ou nada: um ponto inválido
    recusa o lote inteiro, dizendo qual."""
    ids = []
    for bruto in ponto_ids:
        bruto = str(bruto).strip()
        if bruto.isdigit() and int(bruto) not in ids:
            ids.append(int(bruto))
    if not ids:
        raise RegraDaRota('Marque pelo menos um ponto.')
    proxima = max([i.ordem or 0 for i in rota.itens] or [0]) + 1
    base = str(dados.get('ordem') or '').strip()
    inicio = int(base) if base.isdigit() else proxima
    itens = []
    for n, pid in enumerate(ids):
        linha = {k: dados.get(k) for k in ('modelo_id', 'horarios', 'frequencia_min',
                                           'tempo_previsto_min', 'dias_semana',
                                           'horarios_por_dia')}
        linha['ponto_id'] = pid
        linha['ordem'] = str(inicio + n)
        itens.append(salvar_item(rota, None, linha, autor))
    return itens


def recado_da_inclusao(itens, automatico=False):
    """O recado de "+ Incluir pontos na rota", com a contagem do que ENTROU
    (teste de estresse 3: contava os ids recebidos — o mesmo ponto marcado
    duas vezes virava "2 pontos incluídos" com um só na rota)."""
    n = len(itens)
    checklists = sorted({i.modelo.nome for i in itens})
    if n == 1:
        return (f'Atividade incluída na rota, com o checklist "{checklists[0]}".'
                if automatico else 'Atividade incluída na rota.')
    if automatico or len(checklists) > 1:
        return (f'{n} pontos incluídos na rota, com os mesmos horários e cada um com o '
                f'checklist do seu ponto ({", ".join(checklists)}).')
    return f'{n} pontos incluídos na rota, com o mesmo checklist e os mesmos horários.'


def pessoas_escalaveis(local_id):
    """Quem pode ser escalado no local: as pessoas do posto que têm o local na
    carteira (``hierarquia.carteira``), contadas de baixo para cima por
    ``hierarquia.quem_ve_o_local``: quem está ligado ao local, quem está
    acima dele na cadeia e o volante com "todos os locais" sob a gestão do
    local (R1, 05/11/2026: "todos" do piso não é o grupo inteiro)."""
    from facilities.core.hierarquia import quem_ve_o_local
    veem = quem_ve_o_local(local_id)
    if not veem:
        return []
    return (User.query.filter(User.is_active.is_(True), User.is_deleted.is_(False),
                              User.role.in_(PERFIS_ESCALAVEIS), User.id.in_(veem))
            .order_by(User.name).all())


class Pessoa(NamedTuple):
    """Quem pode ser escalado numa rota (e assumir o celular do armazém).
    ``id``: o valor do seletor — o login ou, para quem não tem acesso próprio
    (ASG), ``"f<funcionário>"``. ``chave``: a mesma pessoa, de um jeito só."""
    id: object
    name: str
    perfil_rotulo: str
    user_id: object
    funcionario_id: object
    chave: str


def pessoas_do_local(local_id):
    """As pessoas da operação, com ou sem acesso próprio (regra do dono,
    28/12/2026: ASG não precisa de login): o cadastro de equipe ativo dela
    mais quem tem login e pode ser escalado nela (``pessoas_escalaveis``).
    Uma pessoa aparece uma vez; o cadastro ligado à gestão não entra."""
    from facilities.equipes.models import Funcionario
    from facilities.equipes.servico import mesmo_nome
    logins = {u.id: u for u in pessoas_escalaveis(local_id)}
    nomes_dos_logins = {mesmo_nome(u.name) for u in logins.values()}
    saida, com_cadastro = [], set()
    for f in (Funcionario.query.filter_by(client_id=local_id, is_active=True)
              .order_by(Funcionario.id)):
        u = f.usuario
        if u is not None and (not u.is_active or u.is_deleted):
            u = None
        if u is not None and u._effective_role() not in PERFIS_ESCALAVEIS:
            continue
        if u is None and mesmo_nome(f.nome) in nomes_dos_logins:
            continue                    # é a pessoa do login, ainda sem ligar
        if u is not None:
            com_cadastro.add(u.id)
        saida.append(Pessoa(u.id if u else f'f{f.id}', u.name if u else f.nome,
                            u.perfil_rotulo if u else (f.funcao or 'Sem função informada'),
                            u.id if u else None, f.id, f'f{f.id}'))
    saida += [Pessoa(u.id, u.name, u.perfil_rotulo, u.id, None, f'u{u.id}')
              for u in logins.values() if u.id not in com_cadastro]
    return sorted(saida, key=lambda p: ((p.name or '').lower(), p.chave))


# N9 (27/12/2026): escalar (ou trocar o escalado) sem ninguém disponível não
# vira seletor vazio nem troca calada — a tela e o servidor dizem o motivo e
# o que fazer, com a mesma frase.
SEM_QUEM_ESCALAR = ('Não há ninguém disponível para escalar nesta operação. Cadastre o '
                    'nome em Equipe (ASG não precisa de login) ou, para quem usa o '
                    'aplicativo, ligue a pessoa à operação em Pessoas e acessos, e volte '
                    'para escalar.')


def salvar_escala(rota, dados):
    disponiveis = pessoas_do_local(rota.client_id)
    if not disponiveis:
        raise RegraDaRota(SEM_QUEM_ESCALAR, 409)
    escolhida = str(dados.get('user_id') or '').strip()
    pessoa = next((p for p in disponiveis if escolhida in (str(p.id), p.chave)), None)
    if pessoa is None:
        raise RegraDaRota('Escolha uma pessoa ativa desta operação (encarregado, ASG, técnico '
                          'ou supervisor).')
    try:
        inicio = tempo.ler_dia(dados.get('data_inicio'), 'O começo da escala',
                               vazio=tempo.hoje())
        fim = tempo.ler_dia(dados.get('data_fim'), 'O fim da escala')
    except tempo.DataInvalida as erro:
        raise RegraDaRota(str(erro))
    if fim is not None and fim < inicio:
        raise RegraDaRota(f'O fim da escala ({fim.strftime("%d/%m/%Y")}) é antes do começo '
                          f'({inicio.strftime("%d/%m/%Y")}). Acerte as datas e salve de novo.')
    e = RotaEscala(user_id=pessoa.user_id, funcionario_id=pessoa.funcionario_id,
                   dias_semana=_dias(dados.get('dias_semana')),
                   data_inicio=inicio, data_fim=fim)
    rota.escalas.append(e)
    db.session.flush()
    return e


def escalado_quem(rota, dia):
    """``(user_id, funcionario_id)`` de quem está escalado na rota em ``dia``,
    ou None. Sem acesso próprio (ASG), ``user_id`` é None."""
    dia_semana = str(dia.isoweekday())
    for e in rota.escalas:
        if (e.is_active and dia_semana in e.dias_semana and e.data_inicio <= dia
                and (e.data_fim is None or dia <= e.data_fim)):
            quem = e.quem
            if quem is not None:
                return quem
    return None


def escalado(rota, dia):
    """O login de quem está escalado (None se ninguém, ou se é ASG sem
    acesso próprio — ``escalado_quem``)."""
    quem = escalado_quem(rota, dia)
    return quem[0] if quem else None


# ── A área excluída não conta (N1, 27/12/2026) ────────────────────────────
# O defeito de origem: a rota seguia contando a área (o ponto com QR) que a
# gestão tinha excluído — na contagem de atividades, no "X de Y", no previsto
# e no percentual do dia. A regra, uma só para as rotas:
#
# * a área desativada (sozinha, ou junto com o ambiente ou o setor dela: a
#   exclusão desce em cascata até o ponto) não é atividade da rota
#   (``itens_ativos``) nem gera tarefa (``_previstas``);
# * a tarefa dela que ainda estava só na agenda (prevista, sem registro) sai
#   da conta na hora (``so_as_que_contam``) e sai da agenda na próxima
#   passada da rotina (``tirar_da_agenda_as_de_area_excluida``): nunca vira
#   "atrasada" nem "não feita";
# * o que já tinha registro (feita, dada como não realizada, ou fechada como
#   não feita enquanto a área existia) é história e fica como está.

def area_ativa(ponto):
    """A área (o ponto com QR) está em uso?"""
    return ponto is not None and bool(ponto.is_active)


def itens_ativos(rota):
    """As atividades da rota que contam: a linha ativa, de área ativa."""
    return [i for i in rota.itens if i.is_active and area_ativa(i.ponto)]


def so_as_que_contam():
    """Condição (SQLAlchemy) das tarefas que entram nas contas do dia: fora
    fica a que ainda está só na agenda (prevista) de uma área excluída."""
    return db.or_(TarefaDia.status != PREVISTA,
                  TarefaDia.ponto.has(PontoInspecao.is_active.is_(True)))


def conta(tarefa):
    """A mesma regra de ``so_as_que_contam`` para uma tarefa já carregada."""
    return tarefa.status != PREVISTA or area_ativa(tarefa.ponto)


def tirar_da_agenda_as_de_area_excluida(client_ids=None):
    """Tira da agenda a tarefa em aberto (prevista, sem registro nenhum) de
    área que foi excluída. Como no ``replanejar``: ela ainda não existia de
    fato — era só a agenda. Devolve quantas saíram; o commit é de quem chama."""
    q = (TarefaDia.query.join(PontoInspecao, PontoInspecao.id == TarefaDia.ponto_id)
         .filter(TarefaDia.status == PREVISTA, PontoInspecao.is_active.is_(False))
         .filter(~TarefaDia.execucoes.any()))
    if client_ids is not None:
        q = q.filter(TarefaDia.client_id.in_(list(client_ids) or [-1]))
    fora = q.all()
    for t in fora:
        db.session.delete(t)
    if fora:
        db.session.flush()
    return len(fora)


# ── Agendador ─────────────────────────────────────────────────────────────

def horarios_do_item(rota, item, dia):
    """Os instantes (horas locais) em que o item acontece no turno de ``dia``.

    Respeita os dias do item (``dias_semana``), os horários próprios do dia
    (``horarios_por_dia``, que nesse dia substituem ``horarios``) e o
    intervalo da rota (nada cai dentro dele)."""
    dia_semana = str(dia.isoweekday())
    if item.dias_semana and dia_semana not in item.dias_semana:
        return []
    ini, fim = _janela(rota, dia)
    por_dia = item.horarios_por_dia_dict
    fixos = _horarios_fixos(por_dia[dia_semana]) if dia_semana in por_dia \
        else _horarios_fixos(item.horarios)
    momentos = set()
    for h in fixos:
        m = _dentro_da_janela(h, ini)
        if ini <= m <= fim:
            momentos.add(m)
    if item.frequencia_min:
        m = ini
        while m < fim:
            momentos.add(m)
            m += timedelta(minutes=item.frequencia_min)
    intervalo = _janela_do_intervalo(rota, ini)
    if intervalo:
        momentos = {m for m in momentos if not intervalo[0] <= m < intervalo[1]}
    return sorted(momentos)


NOMES_DOS_DIAS = {'1': 'segunda-feira', '2': 'terça-feira', '3': 'quarta-feira',
                  '4': 'quinta-feira', '5': 'sexta-feira', '6': 'sábado', '7': 'domingo'}
# Até quantos dias à frente a tela procura o próximo dia da rota.
DIAS_A_FRENTE = 14


def _vira_a_noite(rota, dia):
    """O turno da rota que começa em ``dia`` acaba no dia seguinte?"""
    ini, fim = _janela(rota, dia)
    return fim.date() != ini.date()


def por_que_nao_roda(rota, dia, em_feriado=None):
    """Por que a rota NÃO roda em ``dia`` — ou None quando roda. É a régua do
    agendador (``_rotas_do_dia``) dita em palavras: a rota desativada, o dia
    da semana que não é dela, o feriado da operação.

    ``em_feriado``: os dias de feriado da operação já lidos (a tela que olha
    vários dias lê uma vez); sem isso, consulta o dia."""
    from facilities.rotas import feriados
    if not rota.is_active:
        return 'a rota está desativada'
    dia_semana = str(dia.isoweekday())
    if dia_semana not in (rota.dias_semana or ''):
        return f'{NOMES_DOS_DIAS[dia_semana]} não é dia desta rota'
    if not rota.funciona_em_feriado:
        feriado = (dia in em_feriado) if em_feriado is not None else \
            rota.client_id in feriados.locais_em_feriado({rota.client_id}, dia)
        if feriado:
            return 'feriado'
    return None


def _por_que_o_item_nao_roda(item):
    """Por que a atividade não gera tarefa em dia nenhum — ou None."""
    if not item.is_active:
        return 'a atividade está desativada'
    if not area_ativa(item.ponto):
        return 'a área foi desativada'
    if item.modelo is None or not item.modelo.is_active:
        return 'o checklist está desativado'
    if item.modelo.versao_atual is None:
        return 'o checklist ainda não foi publicado'
    return None


def hoje_dos_itens(rota, agora_utc=None):
    """O que a linha de cada atividade diz sobre HOJE (teste 360, 27/12/2026).

    O defeito: a tela escrevia "hoje: 07:00, 09:00" lendo só os horários do
    item — também no dia que não é da rota, no feriado, com a rota
    desativada e com a área excluída. "Hoje" passa a ser só o que a agenda
    gera de verdade hoje (a mesma régua do agendador); fora disso, a linha
    diz por que não roda hoje e qual é o próximo dia.

    → ``{item.id: {'roda_hoje': bool, 'horas': ['07:00', …], 'motivo': frase
    ou None, 'proxima': 'seg 29/12 às 07:00' ou None, 'texto': a frase
    pronta}}``. As horas do turno que atravessa a meia-noite e as da
    madrugada vêm com a data (``tempo.hora_com_data``)."""
    from facilities.rotas import feriados
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    ate = hoje + timedelta(days=DIAS_A_FRENTE)
    em_feriado = (set() if rota.funciona_em_feriado
                  else feriados.dias_de_feriado(rota.client_id, hoje, ate))
    da_rota = por_que_nao_roda(rota, hoje, em_feriado)
    previstos = {}
    if da_rota is None:
        for item, _versao, previsto, _tolerancia in _previstas(rota, hoje):
            previstos.setdefault(item.id, []).append(previsto)
    vira = _vira_a_noite(rota, hoje)
    saida = {}
    for item in rota.itens:
        do_item = _por_que_o_item_nao_roda(item)
        horas = [tempo.hora_com_data(p, agora_utc, vira=vira)
                 for p in sorted(previstos.get(item.id, ()))] if do_item is None else []
        motivo = proxima = None
        if not horas:
            dia_semana = str(hoje.isoweekday())
            if do_item is not None:
                motivo = do_item
            elif da_rota is not None:
                motivo = da_rota
            elif item.dias_semana and dia_semana not in item.dias_semana:
                motivo = f'{NOMES_DOS_DIAS[dia_semana]} não é dia desta atividade'
            elif horarios_do_item(rota, item, hoje):
                motivo = 'os horários de hoje já tinham passado quando a rota mudou'
            else:
                motivo = 'sem horário hoje'
            if do_item is None and rota.is_active:
                proxima = _proximo_dia_do_item(rota, item, hoje, em_feriado)
        if horas:
            texto = 'hoje: ' + ', '.join(horas)
        else:
            texto = f'não roda hoje ({motivo})' + (f' · próxima: {proxima}' if proxima else '')
        saida[item.id] = {'roda_hoje': bool(horas), 'horas': horas, 'motivo': motivo,
                          'proxima': proxima, 'texto': texto}
    return saida


def _proximo_dia_do_item(rota, item, hoje, em_feriado):
    """"amanhã (28/12) às 07:00" / "seg 29/12 às 07:00": o próximo dia, depois
    de hoje, em que a rota roda e a atividade tem horário. None se não há
    nos próximos ``DIAS_A_FRENTE`` dias."""
    for n in range(1, DIAS_A_FRENTE + 1):
        dia = hoje + timedelta(days=n)
        if por_que_nao_roda(rota, dia, em_feriado) is not None:
            continue
        momentos = horarios_do_item(rota, item, dia)
        if momentos:
            primeiro = momentos[0]
            data = primeiro.strftime('%d/%m')
            # "amanhã" sai de ``tempo.dia_relativo``; outro dia, o dia da semana.
            relativo = tempo.dia_relativo(primeiro.date(), hoje, '%d/%m')
            quando = (f'{DIAS_DA_SEMANA[str(primeiro.isoweekday())]} {data}'
                      if relativo == data else f'{relativo} ({data})')
            return f'{quando} às {primeiro.strftime("%H:%M")}'
    return None


def _rotas_ativas(client_ids=None, rota_ids=None):
    """As rotas ativas (de local ativo), com tudo o que a geração lê carregado
    de uma vez."""
    from sqlalchemy.orm import selectinload
    from facilities.core.models import Client
    q = (Rota.query.join(Client, Client.id == Rota.client_id)
         .filter(Rota.is_active.is_(True), Client.is_active.is_(True),
                 Client.is_deleted.is_(False))
         .options(selectinload(Rota.itens).selectinload(RotaItem.modelo)
                  .selectinload(ChecklistModelo.versoes),
                  selectinload(Rota.itens).selectinload(RotaItem.ponto),
                  selectinload(Rota.escalas).selectinload(RotaEscala.pessoa),
                  selectinload(Rota.escalas).selectinload(RotaEscala.funcionario)))
    if client_ids is not None:
        q = q.filter(Rota.client_id.in_(list(client_ids) or [-1]))
    if rota_ids is not None:
        q = q.filter(Rota.id.in_(list(rota_ids) or [-1]))
    return q.all()


def _rotas_do_dia(dia, client_ids=None, rota_ids=None):
    """As rotas ativas que trabalham em ``dia``, com tudo o que a geração lê,
    carregado de uma vez; as de local em feriado ficam de fora quando a rota
    não funciona em feriado."""
    from facilities.rotas import feriados
    dia_semana = str(dia.isoweekday())
    rotas = [r for r in _rotas_ativas(client_ids, rota_ids) if dia_semana in r.dias_semana]
    em_feriado = feriados.locais_em_feriado({r.client_id for r in rotas}, dia)
    return [r for r in rotas if r.funciona_em_feriado or r.client_id not in em_feriado]


def ja_geradas(client_id, de, ate):
    """Os pares ``(rota, dia)`` do local que JÁ têm tarefa gravada de ``de`` a
    ``ate``. O agendador gera o dia de hoje e o de AMANHÃ (``rodar``): quem
    projeta o que falta precisa saber o que já está no banco, para não contar
    o mesmo dia duas vezes (teste de estresse 2)."""
    if de > ate:
        return set()
    return {(rota_id, dia) for rota_id, dia in db.session.query(
        TarefaDia.rota_id, TarefaDia.data).filter(
        TarefaDia.client_id == client_id, TarefaDia.data >= de,
        TarefaDia.data <= ate).distinct()}


def programadas_por_ambiente(client_id, de, ate, fora=None):
    """``{nome do ambiente: quantas tarefas}`` que as rotas ativas do local
    pedem de ``de`` a ``ate``, pela programação de HOJE (dias da semana,
    feriados, horários de cada atividade) — a mesma conta do agendador, sem
    gravar nada. É a projeção do relatório do mês em andamento (teste de
    estresse): estimativa, porque a gestão pode mudar a rota até lá.

    ``fora``: os pares ``(rota, dia)`` que não entram — os que já têm tarefa
    gravada (``ja_geradas``). Sem isso, o dia de amanhã, que o agendador já
    gerou, era contado duas vezes: nas tarefas do banco e na programação.

    Por ambiente (teste de estresse 3): a tabela "Rotinas por ambiente" do
    relatório projeta o mês inteiro em cada linha, com a mesma conta do total."""
    from facilities.rotas import feriados
    if de > ate:
        return {}
    rotas = _rotas_ativas([client_id])
    if not rotas:
        return {}
    fora = fora or ()
    em_feriado = feriados.dias_de_feriado(client_id, de, ate)
    conta, dia = {}, de
    while dia <= ate:
        dia_semana = str(dia.isoweekday())
        for r in rotas:
            if (r.id, dia) in fora:
                continue
            if dia_semana in r.dias_semana and (r.funciona_em_feriado or dia not in em_feriado):
                for item, _versao, _previsto, _tolerancia in _previstas(r, dia):
                    nome = item.ponto.ambiente.nome
                    conta[nome] = conta.get(nome, 0) + 1
        dia += timedelta(days=1)
    return conta


def programadas_no_periodo(client_id, de, ate, fora=None):
    """Quantas tarefas as rotas ativas do local pedem de ``de`` a ``ate`` — o
    total de ``programadas_por_ambiente`` (a mesma conta, uma fonte só)."""
    return sum(programadas_por_ambiente(client_id, de, ate, fora).values())


def _previstas(rota, dia):
    """[(item, versão, previsto em UTC, tolerância em minutos)] que a rota
    pede no turno de ``dia``.

    Horário que já tinha acabado (com a tolerância) quando a gestão mudou a
    rota não entra: a tarefa nasceria atrasada sem ninguém ter falhado.

    Teste 360-3: a rota (ou a atividade) que começa a valer no MEIO do turno,
    com todos os horários daquele turno já vencidos, não deixa o dia vazio —
    a atividade entra uma vez, no último horário que passou, e pode ser feita
    até o fim do turno (a tolerância dela vai até lá: não nasce atrasada).
    Com o turno já encerrado, não entra nada: começa no próximo dia da rota
    (``agenda_de_hoje`` diz isso na tela)."""
    saida = []
    _ini, fim = _janela(rota, dia)
    fim_utc = tempo.para_utc(fim.date(), fim.time())
    for item in rota.itens:
        versao = item.modelo.versao_atual if item.modelo else None
        if (not item.is_active or versao is None or not item.modelo.is_active
                or not area_ativa(item.ponto)):
            continue
        vencidos, entrou = [], False
        for m in horarios_do_item(rota, item, dia):
            previsto = tempo.para_utc(m.date(), m.time())
            if rota.vale_a_partir and \
                    previsto + timedelta(minutes=rota.tolerancia_min) < rota.vale_a_partir:
                vencidos.append(previsto)
                continue
            saida.append((item, versao, previsto, rota.tolerancia_min))
            entrou = True
        if not entrou and vencidos and rota.vale_a_partir < fim_utc:
            previsto = max(vencidos)
            ate_o_fim = int((fim_utc - previsto).total_seconds() // 60)
            saida.append((item, versao, previsto, max(rota.tolerancia_min, ate_o_fim)))
    return saida


def gerar(dia, client_ids=None, agora_utc=None, erros=None, rota_ids=None):
    """Cria as tarefas do turno que começa em ``dia``. Devolve quantas criou.

    Roda no agendador E nas telas do turno (``garantir_hoje``), então carrega
    tudo de uma vez: as rotas com itens, checklists, pontos e escalas, as
    coberturas do dia e as tarefas que já existem. O custo é um punhado de
    consultas, não uma por item (eram 8 mil para um gerente com 50 locais).

    Uma rota com problema não derruba as outras: o erro dela vai para
    ``erros`` (quando a lista é passada) e a geração segue."""
    from facilities.equipes.servico import substitutos_do_dia
    from facilities.rotas import presenca
    rotas = _rotas_do_dia(dia, client_ids, rota_ids)
    if not rotas:
        return 0
    ids = [r.id for r in rotas]
    existentes = set(db.session.query(TarefaDia.rota_item_id, TarefaDia.previsto_para)
                     .filter(TarefaDia.rota_id.in_(ids), TarefaDia.data == dia))
    pedidos = presenca.pedidos_do_dia(ids, dia)
    cobertos = substitutos_do_dia(ids, dia)
    criadas = 0
    for rota in rotas:
        try:
            with db.session.begin_nested():
                criadas += _gerar_rota(rota, dia, agora_utc, existentes, pedidos, cobertos)
        except Exception as erro:          # noqa: BLE001 — a rota quebrada fica registrada
            if erros is None:
                raise
            current_app.logger.exception('rota %s: geração falhou', rota.id)
            erros.append(f'rota {rota.id} ({rota.nome}): {type(erro).__name__}: {erro}')
    return criadas


def _pessoa_do_dia(rota, dia, cobertos):
    """``(user_id, funcionario_id)`` das tarefas do dia."""
    from facilities.equipes.servico import chave_do_escalado
    quem = escalado_quem(rota, dia)
    if quem is None:
        return None, None
    # Fase 6: faltou e alguém cobriu? A tarefa nasce com quem cobriu.
    return cobertos.get((rota.id, chave_do_escalado(*quem)), quem)


def _gerar_rota(rota, dia, agora_utc, existentes, pedidos, cobertos):
    from facilities.rotas import presenca
    _ini, fim = _janela(rota, dia)
    fim_utc = tempo.para_utc(fim.date(), fim.time())
    pessoa, funcionario = _pessoa_do_dia(rota, dia, cobertos)
    presenca.gerar(rota, dia, pessoa, agora_utc,
                   existentes=pedidos.get((rota.id, pessoa), set()))
    criadas = 0
    # A "de hoje" de quem começou no meio do turno (teste 360-3) só nasce com
    # o turno ainda aberto, e só para a atividade que não tem tarefa nenhuma
    # neste turno (feita, perdida ou em aberto).
    com_tarefa = {iid for iid, _previsto in existentes}
    turno_acabou = (agora_utc or datetime.utcnow()) >= fim_utc
    for item, versao, previsto, tolerancia in _previstas(rota, dia):
        if (item.id, previsto) in existentes:
            continue
        if tolerancia > rota.tolerancia_min and (turno_acabou or item.id in com_tarefa):
            continue
        t = TarefaDia(rota_id=rota.id, rota_item_id=item.id, client_id=rota.client_id,
                      ponto_id=item.ponto_id, versao_id=versao.id, user_id=pessoa,
                      funcionario_id=funcionario, data=dia, previsto_para=previsto, fim_do_turno=fim_utc,
                      tolerancia_min=tolerancia, status=PREVISTA)
        try:
            with db.session.begin_nested():
                db.session.add(t)
            criadas += 1
            existentes.add((item.id, previsto))
        except IntegrityError:
            # Outra rodada ao mesmo tempo já criou este horário.
            pass
    return criadas


def replanejar(rota, agora_utc=None):
    """A gestão mudou a rota (horário, dias, item, checklist, escala, ativa
    ou não): refaz as tarefas que AINDA NÃO começaram.

    * Tarefa já feita, encerrada ou com o prazo (horário + tolerância) já
      vencido: fica como está.
    * Tarefa em aberto que a rota não pede mais (item tirado, horário mudado,
      rota desativada, feriado): sai. Ela ainda não existia de fato — é só a
      agenda — e não tem registro nenhum ligado a ela.
    * Tarefa em aberto que continua: ganha a pessoa, o checklist, o ponto, a
      tolerância e o fim do turno de agora (o aviso volta a valer).
    * O que faltar é gerado (hoje e amanhã, como o agendador).

    Devolve (removidas, atualizadas, criadas). O commit é de quem chama."""
    from facilities.equipes.servico import substitutos_do_dia
    agora_utc = agora_utc or datetime.utcnow()
    rota.vale_a_partir = agora_utc
    db.session.flush()
    hoje = tempo.local(agora_utc).date()
    removidas = atualizadas = 0
    for dia in (hoje - timedelta(days=1), hoje, hoje + timedelta(days=1)):
        ativas = {r.id: r for r in _rotas_do_dia(dia, rota_ids=[rota.id])}
        r = ativas.get(rota.id)
        pedidas, pessoa, funcionario, fim_utc = {}, None, None, None
        if r is not None:
            pessoa, funcionario = _pessoa_do_dia(r, dia, substitutos_do_dia([r.id], dia))
            _ini, fim = _janela(r, dia)
            fim_utc = tempo.para_utc(fim.date(), fim.time())
            pedidas = {(it.id, prev): (it, v, tol) for it, v, prev, tol in _previstas(r, dia)}
        abertas = (TarefaDia.query.filter(TarefaDia.rota_id == rota.id, TarefaDia.data == dia,
                                          TarefaDia.status == PREVISTA)
                   .filter(~TarefaDia.execucoes.any()).all())
        for t in abertas:
            if t.previsto_para + timedelta(minutes=t.tolerancia_min) <= agora_utc:
                continue                     # o prazo dela já acabou: fica como está
            alvo = pedidas.get((t.rota_item_id, t.previsto_para))
            if alvo is None:
                db.session.delete(t)
                removidas += 1
                continue
            item, versao, tolerancia = alvo
            novo = {'user_id': pessoa, 'funcionario_id': funcionario,
                    'versao_id': versao.id, 'ponto_id': item.ponto_id,
                    'tolerancia_min': tolerancia, 'fim_do_turno': fim_utc}
            if any(getattr(t, k) != v for k, v in novo.items()):
                if (t.user_id, t.funcionario_id) != (pessoa, funcionario):
                    t.avisada_em = None
                for k, v in novo.items():
                    setattr(t, k, v)
                atualizadas += 1
    db.session.flush()
    criadas = gerar(hoje, [rota.client_id], agora_utc) + \
        gerar(hoje + timedelta(days=1), [rota.client_id], agora_utc)
    # Teste de estresse 3: a rota do noturno mexida na madrugada. O turno em
    # curso começou ONTEM — sem isto, o que faltava dele só nascia quando
    # alguém abria uma tela do dia (``garantir_hoje``), e a rota recém-criada
    # ficava sem tarefa até a noite seguinte.
    ontem = hoje - timedelta(days=1)
    em_curso = _rotas_do_dia(ontem, rota_ids=[rota.id])
    if em_curso and _fim_do_turno(em_curso[0], ontem) > agora_utc:
        criadas += gerar(ontem, [rota.client_id], agora_utc, rota_ids=[rota.id])
    return removidas, atualizadas, criadas


def _fim_do_turno(rota, dia):
    """Quando acaba (UTC) o turno da rota que começa em ``dia``."""
    _ini, fim = _janela(rota, dia)
    return tempo.para_utc(fim.date(), fim.time())


def agenda_de_hoje(rota, agora_utc=None):
    """Para a tela da rota dizer QUANDO as tarefas aparecem (teste 360-3):
    as de hoje que já estão na agenda e, sem nenhuma, POR QUÊ e quando é a
    primeira. Só lê.

    → ``{'horas': ['08:00', …], 'pessoa': nome ou None, 'motivo': frase ou
    None, 'primeira': 'amanhã, 27/12, às 08:00' ou None, 'em_curso': as horas
    do turno que começou ontem, 'tem_hoje': a rota ATIVA tem tarefa na agenda
    de hoje?, 'texto': a frase inteira}``.

    Teste 360 (27/12/2026): a rota desativada não diz "Hoje: N tarefas na
    agenda" (o que sobrou é o que já tinha registro); a tarefa de área
    excluída não entra na conta; e a hora do turno que atravessa a meia-noite
    sai com a data (``tempo.hora_com_data``) — "23:00, 03:00" não dizia de
    que dia era cada uma."""
    from facilities.rotas import dia_operacional
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    do_dia = (TarefaDia.query.filter(TarefaDia.rota_id == rota.id, so_as_que_contam(),
                                     dia_operacional.filtro(agora_utc, so_em_curso=True))
              .order_by(TarefaDia.previsto_para).all())
    de_hoje = [t for t in do_dia if t.data == hoje]
    # Teste de estresse 3: o turno que começou ONTEM e ainda corre (o noturno
    # na madrugada). As tarefas dele são do dia em que o turno começou — a
    # tela dizia "hoje não há tarefa" com a equipe no meio da rota.
    de_ontem = [t for t in do_dia if t.data < hoje]
    em_curso = [tempo.fmt(t.previsto_para, '%H:%M') for t in de_ontem]
    horas = [tempo.fmt(t.previsto_para, '%H:%M') for t in de_hoje]
    vira = _vira_a_noite(rota, hoje)

    def escritas(tarefas, vira_):
        lista = [tempo.hora_com_data(t.previsto_para, agora_utc, vira=vira_)
                 for t in tarefas[:12]]
        return ', '.join(lista) + ('…' if len(tarefas) > 12 else '')

    pessoas = sorted({t.escalado_nome for t in de_hoje} - {''})
    saida = {'horas': horas, 'pessoa': ', '.join(pessoas) or None, 'motivo': None,
             'primeira': None, 'em_curso': em_curso,
             'tem_hoje': bool(horas) and bool(rota.is_active)}
    antes = ''
    if de_ontem:
        antes = ('Turno em curso, que começou ontem: '
                 f'{plural(len(de_ontem), "tarefa", "tarefas")} na agenda — '
                 f'{escritas(de_ontem, True)}. ')
    if not rota.is_active:
        # A rota desativada não tem "tarefas de hoje": o que ficou é o que já
        # tinha registro ou horário vencido quando ela foi desativada.
        saida['motivo'] = 'a rota está desativada'
        ficou = ''
        if de_hoje:
            n = len(de_hoje)
            ficou = (' ' + palavra(
                n, 'A tarefa de hoje que já tinha horário vencido ou registro continua',
                'As tarefas de hoje que já tinham horário vencido ou registro continuam')
                + f' no acompanhamento do dia ({escritas(de_hoje, vira)}).')
        saida['texto'] = antes + ('A rota está desativada: não entra tarefa nova na agenda.'
                                  + ficou)
        return saida
    if horas:
        para = f' para {saida["pessoa"]}' if pessoas else \
            ' para toda a equipe da operação (ninguém escalado hoje)'
        saida['texto'] = antes + (f'Hoje: {plural(len(horas), "tarefa", "tarefas")} na '
                                  f'agenda{para} — {escritas(de_hoje, vira)}.')
        return saida
    if not itens_ativos(rota):
        saida['motivo'] = 'a rota ainda não tem atividade'
    else:
        _ini, fim = _janela(rota, hoje)
        da_rota = por_que_nao_roda(rota, hoje)
        if da_rota == 'feriado':
            saida['motivo'] = 'hoje é feriado nesta operação e a rota não funciona em feriado'
        elif da_rota is not None:
            saida['motivo'] = (f'hoje ({DIAS_DA_SEMANA[str(hoje.isoweekday())]}) não é dia '
                               'desta rota')
        elif tempo.para_utc(fim.date(), fim.time()) <= agora_utc:
            saida['motivo'] = (f'o turno de hoje ({rota.hora_inicio.strftime("%H:%M")} às '
                               f'{rota.hora_fim.strftime("%H:%M")}) já terminou')
        else:
            saida['motivo'] = 'nenhuma atividade tem horário hoje'
        for n in range(1, 9):
            dia = hoje + timedelta(days=n)
            if not _rotas_do_dia(dia, rota_ids=[rota.id]):
                continue
            previstos = sorted(p for _i, _v, p, _t in _previstas(rota, dia))
            if previstos:
                # A data é a do HORÁRIO (a primeira tarefa do noturno pode
                # cair depois da meia-noite), não a do começo do turno.
                primeiro = tempo.local(previstos[0])
                data = primeiro.strftime('%d/%m')
                relativo = tempo.dia_relativo(primeiro.date(), hoje, '%d/%m')
                quando = (DIAS_DA_SEMANA[str(primeiro.isoweekday())] if relativo == data
                          else relativo)
                saida['primeira'] = f'{quando}, {data}, às {primeiro.strftime("%H:%M")}'
                break
    saida['texto'] = antes + (
        f'{"No turno que começa hoje" if antes else "Hoje"} não há tarefa desta rota: '
        f'{saida["motivo"]}.' + (
            f' A primeira é {saida["primeira"]}.' if saida['primeira'] else ''))
    return saida


def fechar_perdidas(agora_utc):
    """Turno terminado sem nada registrado → PERDIDA. E fica no sino
    (decisão do dono, 23/10/2026): um aviso por pessoa, rota e dia — não um por
    tarefa — para quem estava escalado e para o superior dele (sem superior,
    o gestor responsável pelo local)."""
    # N1: a tarefa de área excluída que ainda estava só na agenda sai dela —
    # ninguém deixou de fazer o que não existe mais.
    tirar_da_agenda_as_de_area_excluida()
    q = TarefaDia.query.filter(TarefaDia.status == PREVISTA,
                               TarefaDia.fim_do_turno < agora_utc)
    grupos = {}
    for t in q.all():
        t.status = PERDIDA
        t.encerrada_em = agora_utc
        grupos.setdefault((t.user_id, t.rota_id, t.data, t.funcionario_id), []).append(t)
    for (user_id, _rota_id, dia, _func), tarefas in grupos.items():
        _avisar_perdidas(user_id, tarefas[0].rota, dia, len(tarefas),
                         tarefas[0].escalado_nome)
    return sum(len(v) for v in grupos.values())


def _avisar_perdidas(user_id, rota, dia, n, escalado_sem_login=''):
    from facilities.core.models import Notification
    titulo = (f'{n} tarefas não feitas — {rota.nome}' if n > 1
              else f'Tarefa não feita — {rota.nome}')[:150]
    texto = (f'{dia.strftime("%d/%m/%Y")}, {rota.local.name}: o turno acabou sem o registro '
             f'{palavra(n, "desta tarefa", "destas tarefas")}.')
    pessoa = db.session.get(User, user_id) if user_id else None
    if pessoa is not None and pessoa.is_active and not pessoa.is_deleted:
        db.session.add(Notification(user_id=pessoa.id, notification_type='tarefa_perdida',
                                    title=titulo, message=texto, link='/app/'))
    chefe = pessoa.superior if pessoa is not None else None
    if chefe is None or not chefe.is_active or chefe.is_deleted:
        chefe = rota.local.responsavel
    if chefe is not None and chefe.is_active and not chefe.is_deleted and \
            (pessoa is None or chefe.id != pessoa.id):
        quem = pessoa.name if pessoa is not None else (
            escalado_sem_login or 'sem ninguém escalado')
        db.session.add(Notification(
            user_id=chefe.id, notification_type='tarefa_perdida', title=titulo,
            message=f'{texto} Escala: {quem}.',
            link=f'/rotas/locais/{rota.client_id}/dia?data={dia.isoformat()}'))


def avisar_tarefas(agora_utc):
    """Chegou a hora: aviso no celular de quem está escalado (uma vez só)."""
    from facilities.core import push
    n = 0
    for t in TarefaDia.query.filter(TarefaDia.status == PREVISTA, TarefaDia.avisada_em.is_(None),
                                    TarefaDia.previsto_para <= agora_utc + timedelta(minutes=2),
                                    TarefaDia.user_id.isnot(None), so_as_que_contam()).all():
        if agora_utc > t.previsto_para + timedelta(minutes=t.tolerancia_min):
            t.avisada_em = agora_utc            # passou: não avisa atrasado
            continue
        # O lugar escrito uma vez só ("Banheiro" no ambiente "Banheiro" não
        # se repete): ``nomes.onde``.
        push.avisar_ao_gravar(
            [t.user_id], f'{tempo.hora_com_data(t.previsto_para, agora_utc)} — '
                         f'{nomes.onde(t.ponto)}'[:150],
            f'{t.versao.modelo.nome}. Leia o QR do local.',
            f'/app/turno?ponto={t.ponto.codigo_qr}', marca=f'tarefa-{t.id}')
        t.avisada_em = agora_utc
        n += 1
    return n


# Chave da trava do agendador no Postgres (pg_advisory_xact_lock): um
# número qualquer, fixo, só deste uso.
TRAVA_DO_AGENDADOR = 7_314_202_610


def _outra_rodada_em_andamento():
    """Duas rodadas ao mesmo tempo (relógio atrasado + comando manual, ou um
    deploy no meio) mandariam o mesmo aviso duas vezes e esbarrariam nas
    regras de unicidade. No Postgres, só uma passa; a trava cai no commit.
    No SQLite (testes, desenvolvimento) não há concorrência."""
    bind = db.session.get_bind()
    if bind.dialect.name != 'postgresql':
        return False
    from sqlalchemy import text
    return not db.session.execute(text('SELECT pg_try_advisory_xact_lock(:k)'),
                                  {'k': TRAVA_DO_AGENDADOR}).scalar()


def rodar(origem='comando', agora_utc=None):
    """Uma rodada: hoje e amanhã gerados; avisos da hora (tarefas e presença);
    perdidas e presenças vencidas fechadas. Fica registrada.

    Devolve ``None`` se outra rodada já está em andamento (não faz nada).

    Cada etapa roda separada (ponto de salvamento próprio): se uma falha, ela
    é desfeita, o erro fica no registro (``ok=False``, ``erro``) e as OUTRAS
    seguem — antes, um erro numa rota ou num aviso parava a geração de todos
    os locais. Uma rota com problema também não para as outras rotas."""
    agora_utc = agora_utc or datetime.utcnow()
    if _outra_rodada_em_andamento():
        return None
    hoje = tempo.local(agora_utc).date()
    reg = AgendadorExecucao(origem=origem, iniciada_em=datetime.utcnow(), ok=False)
    db.session.add(reg)
    db.session.flush()
    from facilities.chamados.servico import avisar_prazos, lembrar_confirmacao
    from facilities.arquivo_fotos import servico as arquivo_fotos
    from facilities.core import retencao
    from facilities.preventiva.servico import gerar_ordens
    from facilities.rotas import presenca, sla
    from facilities.visitas.servico import fechar_vencidas, gerar_visitas
    erros = []

    def _gerar():
        reg.tarefas_geradas = (gerar(hoje, agora_utc=agora_utc, erros=erros)
                               + gerar(hoje + timedelta(days=1), agora_utc=agora_utc,
                                       erros=erros))

    def _perdidas():
        reg.tarefas_perdidas = fechar_perdidas(agora_utc)

    # Quantas ordens e visitas ESTA rodada abriu: só para quem a chamou dizer
    # (o comando e o "Rodar agora" da tela) — não são colunas do registro.
    reg.ordens_abertas = reg.visitas_abertas = 0

    def _preventivas():
        reg.ordens_abertas = gerar_ordens(hoje, agora_utc) or 0

    def _visitas():
        reg.visitas_abertas = gerar_visitas(hoje, agora_utc) or 0

    etapas = (
        ('tarefas', _gerar),
        ('preventivas', _preventivas),
        ('visitas', _visitas),
        ('visitas vencidas', lambda: fechar_vencidas(agora_utc)),
        ('avisos das tarefas', lambda: avisar_tarefas(agora_utc)),
        ('presença', lambda: presenca.avisar_e_fechar(agora_utc)),
        ('prazos dos chamados', lambda: avisar_prazos(agora_utc)),
        # O aviso do público pelo QR que passou do SLA e continua em aberto.
        ('SLA dos avisos do QR', lambda: sla.avisar_estouros(agora_utc)),
        ('confirmação dos chamados', lambda: lembrar_confirmacao(agora_utc)),
        ('tarefas perdidas', _perdidas),
        ('retenção', lambda: retencao.aplicar(agora_utc)),
        # O lote que o administrador começou na tela "Armazenamento de fotos".
        ('arquivo das fotos', lambda: arquivo_fotos.rodada(agora_utc)),
    )
    for nome, etapa in etapas:
        try:
            with db.session.begin_nested():
                etapa()
        except Exception as erro:          # noqa: BLE001 — registrada e a rodada segue
            current_app.logger.exception('agendador: etapa %s falhou', nome)
            erros.append(f'{nome}: {type(erro).__name__}: {erro}')
    reg.ok = not erros
    reg.erro = '\n'.join(erros)[:2000] or None
    reg.concluida_em = datetime.utcnow()
    return reg


def rodar_nos_locais(client_ids, agora_utc=None):
    """O "Rodar a rotina agora" de quem cuida de ALGUNS locais (teste 360-2):
    faz, só nos locais dela, o que a pessoa espera ver na tela — as tarefas
    de rota de hoje e de amanhã, as ordens preventivas e as visitas da data.

    Não é a rodada do agendador: não mexe em local de mais ninguém, não
    manda os avisos da hora nem fecha as perdidas (isso é da rotina de
    verdade) e não fica no registro — a "última passada" da tela continua
    sendo a da rotina automática. A mesma trava da rodada vale aqui.

    → ``None`` se uma rodada está em andamento; senão
    ``{'tarefas': n, 'ordens': n, 'visitas': n, 'erros': [...]}``. Cada etapa
    roda separada: a que falha é desfeita e entra em ``erros``."""
    from facilities.preventiva.servico import gerar_ordens
    from facilities.visitas.servico import gerar_visitas
    agora_utc = agora_utc or datetime.utcnow()
    if _outra_rodada_em_andamento():
        return None
    hoje = tempo.local(agora_utc).date()
    ids = sorted(set(client_ids or ()))
    feito = {'tarefas': 0, 'ordens': 0, 'visitas': 0, 'erros': []}
    if not ids:
        return feito
    erros = feito['erros']

    def _tarefas():
        return (gerar(hoje, ids, agora_utc=agora_utc, erros=erros)
                + gerar(hoje + timedelta(days=1), ids, agora_utc=agora_utc, erros=erros))

    etapas = (('tarefas', _tarefas),
              ('ordens', lambda: gerar_ordens(hoje, agora_utc, client_ids=ids) or 0),
              ('visitas', lambda: gerar_visitas(hoje, agora_utc, client_ids=ids) or 0))
    nomes = {'tarefas': 'tarefas', 'ordens': 'preventivas', 'visitas': 'visitas'}
    for chave, etapa in etapas:
        try:
            with db.session.begin_nested():
                feito[chave] = etapa()
        except Exception as erro:          # noqa: BLE001 — registrada e o resto segue
            current_app.logger.exception('rotina nos locais: etapa %s falhou', nomes[chave])
            erros.append(f'{nomes[chave]}: {type(erro).__name__}: {erro}')
    return feito


def resumo_dos_locais(feito):
    """O que o "Rodar a rotina agora" fez nos locais da pessoa, numa frase."""
    def n(q, um, varios):
        return f'{q} {um if q == 1 else varios}'
    return (f'{n(feito["tarefas"], "tarefa de rota gerada", "tarefas de rota geradas")}, '
            f'{n(feito["ordens"], "ordem preventiva aberta", "ordens preventivas abertas")} e '
            f'{n(feito["visitas"], "visita aberta", "visitas abertas")}')


# De quanto em quanto tempo a rotina passa (railway/agendador.json: */5) e a
# partir de quanto tempo sem passar a tela avisa que ela está parada.
INTERVALO_DA_ROTINA_MIN = 5
ROTINA_PARADA_APOS = timedelta(minutes=30)


# Quem chamou a rodada (``AgendadorExecucao.origem``), como a tela escreve.
ORIGENS_DA_ROTINA = {
    'comando': 'pelo serviço agendador',
    'web': 'pelo servidor do sistema',
    'tela': 'pelo botão "Rodar a rotina agora"',
}


def situacao_da_rotina(agora_utc=None):
    """Para as telas dizerem QUANDO as ordens e as visitas abrem (teste 360,
    26/12/2026): de quanto em quanto tempo a rotina passa, quando passou pela
    última vez e se está parada (nunca passou, ou não passa há mais de meia
    hora — aí nada abre sozinho e a tela manda usar o "Abrir agora").

    Teste 360-2: a última passada vem com QUEM a chamou, quantas tarefas de
    rota gerou e, se alguma etapa falhou, o erro — para a tela mostrar por
    que nada abriu, e não só que "está parada"."""
    agora_utc = agora_utc or datetime.utcnow()
    ultima = (AgendadorExecucao.query.filter(AgendadorExecucao.concluida_em.isnot(None))
              .order_by(AgendadorExecucao.concluida_em.desc()).first())
    quando = ultima.concluida_em if ultima else None
    return {'a_cada_min': INTERVALO_DA_ROTINA_MIN, 'ultima': quando,
            'parada': quando is None or agora_utc - quando > ROTINA_PARADA_APOS,
            'origem': ultima.origem if ultima else None,
            'ok': bool(ultima.ok) if ultima else None,
            'erro': (ultima.erro or None) if ultima else None,
            'tarefas_geradas': (ultima.tarefas_geradas or 0) if ultima else 0}


def passou_ha_pouco(minutos, agora_utc=None):
    """A rotina concluiu uma rodada há menos de ``minutos``? É o que deixa o
    laço do servidor do site (``docker-entrypoint.sh``) e o serviço agendador
    conviverem: quem chega logo depois do outro não repete o trabalho."""
    if not minutos or minutos <= 0:
        return False
    ultima = situacao_da_rotina(agora_utc)['ultima']
    agora_utc = agora_utc or datetime.utcnow()
    return ultima is not None and agora_utc - ultima < timedelta(minutes=minutos)


def resumo_da_rodada(reg):
    """O que a rodada fez, numa frase (o comando e o "Rodar agora")."""
    def n(q, um, varios):
        return f'{q} {um if q == 1 else varios}'
    return (f'{n(reg.tarefas_geradas or 0, "tarefa de rota gerada", "tarefas de rota geradas")}, '
            f'{n(getattr(reg, "ordens_abertas", 0), "ordem preventiva aberta", "ordens preventivas abertas")}, '
            f'{n(getattr(reg, "visitas_abertas", 0), "visita aberta", "visitas abertas")} e '
            f'{n(reg.tarefas_perdidas or 0, "tarefa marcada como perdida", "tarefas marcadas como perdidas")}')


def garantir_hoje(client_ids):
    """Gera (se faltar) as tarefas de hoje dos locais pedidos — a rede de
    segurança para quando o agendador ainda não rodou: abrir "Meu turno"
    nunca mostra uma lista vazia por falta de rodada."""
    if not client_ids:
        return 0
    tirar_da_agenda_as_de_area_excluida(client_ids)       # N1: área excluída não conta
    hoje = tempo.hoje()
    return gerar(hoje, client_ids) + gerar(hoje - timedelta(days=1), client_ids)


def garantir_hoje_e_gravar(locais):
    """``garantir_hoje`` + commit, para as telas. O commit expira os objetos
    da sessão: os locais da tela são relidos numa consulta só (sem isso, cada
    ``local.id`` depois do commit vira uma consulta)."""
    from facilities.core.models import Client
    ids = [c.id for c in locais]
    if not ids:
        return 0
    n = garantir_hoje(ids)
    db.session.commit()
    Client.query.filter(Client.id.in_(ids)).all()
    return n


# ── Situação e acompanhamento ─────────────────────────────────────────────

def situacao(tarefa, agora_utc=None):
    if tarefa.status in ENCERRADAS:
        return tarefa.status
    agora_utc = agora_utc or datetime.utcnow()
    tol = timedelta(minutes=tarefa.tolerancia_min)
    if agora_utc < tarefa.previsto_para - tol:
        return 'prevista'
    if agora_utc <= tarefa.previsto_para + tol:
        return 'no_horario'
    return 'atrasada'


def aderencia(tarefas, agora_utc=None):
    """Concluídas no prazo ÷ previstas que já venceram (ou foram encerradas).

    Devolve (no_prazo, base, percentual ou None)."""
    agora_utc = agora_utc or datetime.utcnow()
    base = [t for t in tarefas if t.status in ENCERRADAS
            or agora_utc > t.previsto_para + timedelta(minutes=t.tolerancia_min)]
    no_prazo = sum(1 for t in base if t.status == CONCLUIDA_NO_PRAZO)
    return no_prazo, len(base), (round(100 * no_prazo / len(base), 1) if base else None)


def _tarefas_das_telas(client_ids, condicao, user=None):
    from sqlalchemy.orm import selectinload
    from facilities.cadastros.models import Ambiente
    q = TarefaDia.query.filter(TarefaDia.client_id.in_(list(client_ids) or [-1]),
                               condicao, so_as_que_contam()).options(
        # As telas do turno leem tudo isto de cada tarefa: em lote, não uma a uma.
        selectinload(TarefaDia.ponto).selectinload(PontoInspecao.ambiente)
        .selectinload(Ambiente.setor),
        selectinload(TarefaDia.rota).selectinload(Rota.local),
        selectinload(TarefaDia.item), selectinload(TarefaDia.pessoa),
        selectinload(TarefaDia.funcionario),
        selectinload(TarefaDia.versao).selectinload(ChecklistVersao.modelo))
    if user is not None:
        q = q.filter(db.or_(TarefaDia.user_id == user.id, TarefaDia.user_id.is_(None)))
    return q.order_by(TarefaDia.previsto_para, TarefaDia.id).all()


def tarefas_do_dia(client_ids, dia, user=None):
    """As tarefas dos turnos que COMEÇAM em ``dia`` (o noturno inteiro fica no
    dia em que começa, com a madrugada do dia seguinte)."""
    return _tarefas_das_telas(client_ids, TarefaDia.data == dia, user)


def tarefas_do_dia_operacional(client_ids, agora_utc=None, user=None):
    """As tarefas do dia operacional de agora (``rotas.dia_operacional``): as
    dos turnos de hoje e as do turno de ontem que atravessou a meia-noite —
    o recorte de "hoje" do Rotas ao vivo, da Equipe de hoje e do Painel."""
    from facilities.rotas import dia_operacional
    return _tarefas_das_telas(client_ids, dia_operacional.filtro(agora_utc), user)


def turno_de_hoje(user, client_id, agora_utc=None, operando=False):
    """O turno de hoje da pessoa NUM local (o do QR lido): as tarefas de hoje
    dela (e as sem dono) com o tempo previsto e as fotos exigidas, o QR da
    entrada do local (se houver) e se a chegada de hoje já foi registrada.
    Inclui as do turno de ontem ainda em aberto (turno que vira a noite).

    Gera as tarefas de hoje se o agendador ainda não rodou; o commit é de
    quem chama."""
    from facilities.core.acesso import allowed_client_ids_or_none
    from facilities.core.models import Client
    from facilities.rotas import chegadas
    agora_utc = agora_utc or datetime.utcnow()
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and client_id not in permitidos:
        raise RegraDaRota('Esta operação não está entre as suas.', 403)
    local = db.session.get(Client, client_id)
    if local is None or local.is_deleted:
        raise RegraDaRota('Operação não encontrada.', 404)
    garantir_hoje([client_id])
    hoje = tempo.local(agora_utc).date()
    tarefas = [t for d in (hoje - timedelta(days=1), hoje)
               for t in tarefas_do_dia([client_id], d, user=None if operando else user)
               if t.data == hoje or t.fim_do_turno >= agora_utc]
    entrada = chegadas.ponto_de_entrada(client_id)
    chegada = chegadas.de_hoje(user, client_id, agora_utc)

    def tarefa_json(t):
        itens = itens_da_versao(t.versao)
        return {
            'id': t.id, 'ponto': t.ponto.codigo_qr, 'ponto_nome': t.ponto.nome,
            'ambiente': t.ponto.ambiente.nome, 'rota': t.rota.nome,
            'hora': tempo.fmt(t.previsto_para, '%H:%M'),
            'previsto': t.previsto_para.isoformat() + 'Z', 'tolerancia': t.tolerancia_min,
            'fim_turno': t.fim_do_turno.isoformat() + 'Z', 'versao': t.versao_id,
            'checklist': t.versao.modelo.nome,
            'minha': t.user_id == user.id, 'escalado': t.escalado_nome,
            'status': t.status, 'situacao': situacao(t, agora_utc),
            'tempo_previsto_min': t.item.tempo_previsto_min if t.item else None,
            'materiais': t.versao.materiais or '', 'epi': t.versao.epi or '',
            'exige_foto': bool(t.versao.exige_foto_antes or t.versao.exige_foto_depois
                               or any(i.get('exige_foto') for i in itens)),
            'foto_antes': t.versao.exige_foto_antes, 'foto_depois': t.versao.exige_foto_depois,
            'itens_com_foto': [i['codigo'] for i in itens if i.get('exige_foto')],
        }
    return {
        'local': {'id': local.id, 'nome': local.name},
        'data': hoje.isoformat(),
        'agora': agora_utc.isoformat() + 'Z',
        'entrada': entrada.codigo_qr if entrada else None,
        'entrada_nome': entrada.nome if entrada else None,
        'chegada': ({'id': chegada.id, 'hora': tempo.fmt(chegada.chegou_em, '%H:%M'),
                     'com_camera': chegada.com_camera} if chegada else None),
        'chegadas_operadores': chegadas.dos_operadores(user, [client_id], agora_utc)
        .get(client_id, {}),
        'exige_chegada': entrada is not None,
        'tarefas': [tarefa_json(t) for t in tarefas],
        'motivos_atraso': MOTIVOS_ATRASO,
        'motivos_nao_feito': MOTIVOS_NAO_FEITO,
        'tolerancia_atraso_min': TOLERANCIA_ATRASO_MIN,
    }


# ── Leitura do QR (o horário do servidor) ─────────────────────────────────

def _assinador():
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='leitura-qr')


def registrar_leitura(user, ponto, agora_utc=None):
    """O QR foi lido COM sinal: o servidor carimba a hora e devolve um selo
    assinado, que a execução traz de volta (o aparelho não escolhe a hora)."""
    agora_utc = agora_utc or datetime.utcnow()
    return _assinador().dumps({'p': ponto.id, 'u': user.id, 't': agora_utc.isoformat()})


def _hora_da_leitura(selo, user, ponto):
    if not selo:
        return None
    try:
        dados = _assinador().loads(selo, max_age=int(VALIDADE_DA_LEITURA.total_seconds()))
    except BadSignature:
        return None
    if dados.get('p') != ponto.id or dados.get('u') != user.id:
        return None
    try:
        return datetime.fromisoformat(dados['t'])
    except (KeyError, ValueError):
        return None


def _hora_do_aparelho(bruto, agora_utc):
    """ISO do aparelho → UTC ingênuo, conferido contra o relógio do servidor."""
    try:
        dt = datetime.fromisoformat(str(bruto).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        raise RegraDaRota('Horário do aparelho inválido. Confira a data e a hora do celular.')
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    if dt > agora_utc + FOLGA_DO_RELOGIO or dt < agora_utc - JANELA_SEM_SINAL:
        raise RegraDaRota('O horário do celular não confere com o do sistema. Acerte a data '
                          'e a hora do aparelho e envie de novo.', 409)
    return dt


# ── Execução ──────────────────────────────────────────────────────────────

def _visivel(item, respostas):
    se = item.get('mostrar_se')
    if not se:
        return True
    return str(respostas.get(se['codigo'], '')).strip().lower() == se['valor'].strip().lower()


def _motivo_nao_feito(item, bruto):
    """O motivo de um item 'nao_feito' → {'motivo', 'texto', 'material_id'}."""
    bruto = bruto if isinstance(bruto, dict) else {'motivo': bruto}
    motivo = str(bruto.get('motivo') or '').strip()
    if motivo not in MOTIVOS_NAO_FEITO:
        raise RegraDaRota(f'"{item["texto"]}": diga por que não foi feito.',
                          codigo_app='motivo_nao_feito', extra={'item': item['codigo']})
    texto = str(bruto.get('texto') or '').strip()[:300]
    if motivo == 'outro' and not texto:
        raise RegraDaRota(f'"{item["texto"]}": conte em poucas palavras por que não foi feito.',
                          codigo_app='motivo_nao_feito', extra={'item': item['codigo']})
    mat = str(bruto.get('material_id') or '').strip()
    return {'motivo': motivo, 'texto': texto or None,
            'material_id': int(mat) if mat.isascii() and mat.isdigit() else None}


def conferir_respostas(itens, respostas, fotos_por_item, motivos=None):
    """Valida as respostas; devolve (respostas limpas, não conformidades).

    Um item pode vir como ``'nao_feito'``: ele conta como respondido (vale
    para o obrigatório), vira não conformidade e, com ``motivos`` informado
    (``{código: {'motivo', 'texto', 'material_id'}}``), exige o motivo; o
    item devolvido leva ``item['nao_feito']`` com ele. ``motivos=None`` é a
    correção pela gestão, que só revalida o que já foi registrado."""
    limpas, ncs = {}, []
    for item in itens:
        cod = item['codigo']
        if not _visivel(item, respostas):
            continue
        bruto = respostas.get(cod)
        valor = '' if bruto is None else str(bruto).strip()[:300]
        if not valor:
            if item.get('obrigatorio'):
                raise RegraDaRota(f'Responda: "{item["texto"]}".')
            continue
        if valor == RESPOSTA_NAO_FEITO:
            limpas[cod] = valor
            nao_feito = dict(item)
            if motivos is not None:
                nao_feito['nao_feito'] = _motivo_nao_feito(item, motivos.get(cod))
            ncs.append(nao_feito)
            continue
        tipo = item['tipo']
        problema = False
        if tipo == 'sim_nao':
            if valor not in ('sim', 'nao'):
                raise RegraDaRota(f'"{item["texto"]}": responda sim ou não.')
            problema = item.get('problema_se') == valor
        elif tipo == 'conforme':
            if valor not in ('conforme', 'nao_conforme'):
                raise RegraDaRota(f'"{item["texto"]}": conforme ou não conforme.')
            problema = valor == 'nao_conforme'
        elif tipo == 'numero':
            n = _numero(valor)
            mn, mx = item.get('minimo'), item.get('maximo')
            problema = (mn is not None and n < mn) or (mx is not None and n > mx)
        elif tipo == 'escolha':
            if valor not in item.get('opcoes', []):
                raise RegraDaRota(f'"{item["texto"]}": escolha uma das opções.')
        elif tipo == 'data_hora':
            try:
                datetime.fromisoformat(valor)
            except ValueError:
                raise RegraDaRota(f'"{item["texto"]}": data e hora inválidas.')
        if item.get('exige_foto') and not fotos_por_item.get(cod):
            raise RegraDaRota(f'Tire a foto pedida em "{item["texto"]}".')
        limpas[cod] = valor
        if problema:
            ncs.append(item)
    return limpas, ncs


def fora_do_tempo(previsto_min, duracao_min):
    """A execução passou do previsto (mais a tolerância)? Regra pura."""
    if previsto_min is None or duracao_min is None:
        return False
    return duracao_min > previsto_min + TOLERANCIA_ATRASO_MIN


def _motivo_do_atraso(dados, previsto, duracao):
    """→ (motivo, texto) a gravar; exige o motivo quando passou do tempo."""
    motivo = str(dados.get('motivo_atraso') or '').strip() or None
    texto = str(dados.get('motivo_atraso_texto') or '').strip()[:300] or None
    if motivo is not None and motivo not in MOTIVOS_ATRASO:
        raise RegraDaRota('Escolha o motivo do atraso na lista.', codigo_app='motivo_atraso',
                          extra={'duracao_min': duracao, 'previsto_min': previsto})
    if fora_do_tempo(previsto, duracao):
        if motivo is None or (motivo == 'outro' and not texto):
            raise RegraDaRota(
                f'Esta limpeza levou {duracao} min; o previsto era {previsto} min. Diga o '
                'que aconteceu.', 422, codigo_app='motivo_atraso',
                extra={'duracao_min': duracao, 'previsto_min': previsto})
    return motivo, texto if motivo else None


def _motivo_da_troca(dados):
    """→ (motivo, texto) da troca de área, ou (None, None) sem troca."""
    motivo = str(dados.get('motivo_troca') or '').strip() or None
    texto = str(dados.get('motivo_troca_texto') or '').strip()[:300] or None
    if motivo is None:
        return None, None
    if motivo not in MOTIVOS_TROCA:
        raise RegraDaRota('Escolha na lista por que você foi a esta área agora.',
                          codigo_app='motivo_troca')
    if motivo == 'outro' and not texto:
        raise RegraDaRota('Conte em poucas palavras por que você foi a esta área agora.',
                          codigo_app='motivo_troca')
    return motivo, texto


def ler_imagem(arquivo):
    """Lê e confere a foto (extensão E assinatura, tamanho) → (dados, ext, mime).

    Também usada pela visita de supervisão (Fase 10)."""
    from facilities.core.anexos import (ANEXO_ASSINATURA, ANEXO_MAX, ANEXO_TIPOS,
                                        foto_leve, imagem_aceitavel)
    nome = (getattr(arquivo, 'filename', '') or 'foto.jpg').lower()
    ext = nome.rsplit('.', 1)[-1] if '.' in nome else 'jpg'
    ext = 'jpg' if ext == 'jpeg' else ext
    dados = arquivo.read(ANEXO_MAX + 1)
    if ext not in ('jpg', 'png', 'webp') or not dados or len(dados) > ANEXO_MAX or \
            not any(dados.startswith(a) for a in ANEXO_ASSINATURA[ext]) or \
            not imagem_aceitavel(dados, ext):
        raise RegraDaRota('Uma das fotos não é imagem (ou é grande demais). Tire de novo.')
    return foto_leve(dados, ext), ext, ANEXO_TIPOS[ext]


def _ler_fotos_da_execucao(fotos):
    """Confere e reduz as fotos do envio, sem banco nem armazenamento.
    → ([(momento, item, dados, ext, mime)], recusa ou None). A recusa só é
    dita depois das outras conferências (a ordem das mensagens de sempre)."""
    lidas = []
    try:
        for chave, arquivos in fotos.items():
            for arq in arquivos[:5]:
                if chave in ('antes', 'depois'):
                    lidas.append((chave, None) + ler_imagem(arq))
                elif chave.startswith('item:'):
                    lidas.append(('item', chave.split(':', 1)[1]) + ler_imagem(arq))
    except RegraDaRota as recusa:
        return [], recusa
    return lidas, None


def _subir_fotos_da_execucao(lidas):
    """Sobe as fotos ANTES da trava da tarefa e da gravação (auditoria, Fase
    4): o R2 lento não segura a tarefa nem a conexão. Desfeita a gravação,
    os arquivos são apagados (``core.anexos.subir``). Armazenamento fora do
    ar: 503 — nada é gravado e a fila do aparelho tenta de novo sozinha."""
    from facilities.core import pos_commit
    from facilities.core.anexos import FalhaNoArmazenamento, subir
    if not lidas:
        return []
    pos_commit.soltar_conexao()
    subidas = []
    for momento, item, dados, ext, mime in lidas:
        chave = f'execucoes/novas/{uuid.uuid4().hex}.{ext}'
        try:
            subir(chave, dados, mime)
        except FalhaNoArmazenamento:
            raise RegraDaRota('Não deu para guardar as fotos agora (o armazenamento de arquivos '
                              'não respondeu). Nada se perdeu: o envio fica guardado no aparelho '
                              'e sobe sozinho daqui a pouco — ou tente de novo.', 503)
        subidas.append((momento, item, mime, len(dados), chave))
    return subidas


def registrar_execucao(user, dados, fotos, agora_utc=None):
    """Grava a execução de uma tarefa (ou atividade extra). → (execucao, nova?)

    ``dados``: envio_id, ponto (código do QR), tarefa_id ou modelo_id (extra),
    respostas {código: valor | 'nao_feito'}, motivos {código: {'motivo',
    'texto', 'material_id'}} dos itens não feitos, selo_leitura (com sinal)
    ou os horários do aparelho (lido_em, concluida_em) com sem_sinal,
    observacao, motivo_atraso e motivo_atraso_texto (quando levou mais que o
    previsto do item da rota).
    ``fotos``: {'antes': [arq], 'depois': [arq], 'item:<codigo>': [arq]}.

    Recusas que o aplicativo trata pela marca (``RegraDaRota.codigo_app``):
    'sem_chegada' (409: o local tem QR de entrada e a pessoa não o leu hoje),
    'motivo_atraso' (422: passou do tempo previsto sem dizer o motivo) e
    'motivo_nao_feito' (400: item não feito sem motivo).
    """
    from facilities.core.acesso import allowed_client_ids_or_none
    from facilities.rotas import chegadas
    agora_utc = agora_utc or datetime.utcnow()
    envio = str(dados.get('envio_id') or '').strip()[:64]
    if len(envio) < 8:
        raise RegraDaRota('Envio sem identificação. Recarregue a tela.')
    ja = Execucao.query.filter_by(envio_id=envio).first()
    if ja is not None:
        if ja.user_id != user.id:
            raise RegraDaRota('Este envio pertence a outra pessoa.', 409)
        return ja, False
    if not user.can_access('diario_operacional') or user._effective_role() \
            not in PERFIS_QUE_EXECUTAM:
        raise RegraDaRota('Seu perfil não executa checklist.', 403)
    ponto = PontoInspecao.query.filter_by(codigo_qr=str(dados.get('ponto') or '')).first()
    if ponto is None:
        raise RegraDaRota('QR não reconhecido. Leia a etiqueta do local de novo.', 404)
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and ponto.client_id not in permitidos:
        raise RegraDaRota('Esta operação não está entre as suas.', 403)
    if not ponto.is_active:
        raise RegraDaRota('Este ponto foi desativado. Avise a gestão.', 409)
    # Celular compartilhado: a quem este registro é atribuído.
    assumido = celular.resolver(user, ponto.client_id, dados)
    fotos_lidas, recusa_da_foto = _ler_fotos_da_execucao(fotos)
    fotos_subidas = [] if recusa_da_foto else _subir_fotos_da_execucao(fotos_lidas)

    tarefa = None
    chamado = None
    if dados.get('chamado_id'):
        # Fase 5: o checklist da preventiva, no ponto do plano.
        from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
        from facilities.chamados.servico import pode_agir
        from facilities.preventiva.servico import ordem_do_chamado
        bruto = str(dados.get('chamado_id')).strip()
        chamado = db.session.get(Chamado, int(bruto)) if bruto.isdigit() else None
        ordem = ordem_do_chamado(chamado)
        if ordem is None or chamado.client_id != ponto.client_id:
            raise RegraDaRota('Ordem de serviço preventiva não encontrada.', 404)
        if not pode_agir(user, chamado):
            raise RegraDaRota('Você não pode atender esta ordem de serviço.', 403)
        if ordem.plano.ponto_id != ponto.id:
            raise RegraDaRota(f'Este QR é de outro ponto. A preventiva é em '
                              f'"{ordem.plano.ponto.nome}".', 409)
        if chamado.status not in STATUS_EM_ABERTO:
            raise RegraDaRota(f'A ordem {chamado.numero} já foi resolvida.', 409)
        # Como na atividade extra: vale a versão que a pessoa viu na tela,
        # se ainda for do checklist do plano (ela pode ter ficado sem sinal).
        from facilities.rotas.models import ChecklistVersao
        versao = ordem.plano.modelo.versao_atual
        vista = str(dados.get('versao_id') or '').strip()
        if vista.isdigit():
            v = db.session.get(ChecklistVersao, int(vista))
            if v is not None and v.modelo_id == ordem.plano.modelo_id:
                versao = v
        if versao is None:
            raise RegraDaRota('O checklist desta preventiva não está publicado. Avise a gestão.',
                              409)
    elif dados.get('tarefa_id'):
        bruto = str(dados.get('tarefa_id')).strip()
        # Trava a tarefa até o commit: duas pessoas no mesmo ponto não
        # registram a MESMA tarefa (a segunda vê "já registrada").
        tarefa = (db.session.execute(db.select(TarefaDia).where(TarefaDia.id == int(bruto))
                                     .with_for_update()).scalar_one_or_none()
                  if bruto.isdigit() else None)
        if tarefa is None or tarefa.client_id != ponto.client_id:
            raise RegraDaRota('Tarefa não encontrada.', 404)
        if tarefa.ponto_id != ponto.id:
            raise RegraDaRota(f'Este QR é de outro ponto. A tarefa é em '
                              f'"{tarefa.ponto.nome}".', 409)
        versao = tarefa.versao
    else:
        # Atividade extra (D53): um checklist do local, na versão em vigor. O
        # aplicativo manda a versão que tinha na tela; se ela ficou velha
        # enquanto estava sem sinal, vale a que ele mostrou à pessoa.
        from facilities.rotas.models import ChecklistVersao
        versao = None
        if str(dados.get('versao_id') or '').strip().isdigit():
            versao = db.session.get(ChecklistVersao, int(dados['versao_id']))
            modelo = versao.modelo if versao else None
        else:
            modelo = db.session.get(ChecklistModelo, int(dados['modelo_id']) if str(dados.get('modelo_id') or '').strip().isdigit() else 0)
            versao = modelo.versao_atual if modelo else None
        if modelo is None or versao is None or modelo.client_id != ponto.client_id \
                or not modelo.is_active:
            raise RegraDaRota('Escolha um checklist desta operação.')

    # Os horários: o selo do servidor (com sinal) ou o aparelho (sem sinal).
    sem_sinal = bool(dados.get('sem_sinal'))
    lido = _hora_da_leitura(dados.get('selo_leitura'), user, ponto)
    if lido is None:
        lido = _hora_do_aparelho(dados.get('lido_em'), agora_utc)
        sem_sinal = True
    if sem_sinal and dados.get('concluida_em'):
        concluida = max(lido, _hora_do_aparelho(dados.get('concluida_em'), agora_utc))
    else:
        concluida = agora_utc
    # Chegada no local: com QR de entrada cadastrado, o checklist do dia só
    # entra depois de a pessoa ter lido a entrada (no dia local da leitura).
    if chegadas.exige_chegada(ponto.client_id) and not ponto.entrada_do_local \
            and chegadas.de_hoje(user, ponto.client_id, lido, assumido) is None:
        raise RegraDaRota('Confirme a chegada no local: leia o QR da entrada.', 409,
                          codigo_app='sem_chegada')
    # Tempo: do QR lido à conclusão, contra o previsto do item da rota.
    duracao = max(0, int((concluida - lido).total_seconds() // 60))
    previsto = tarefa.item.tempo_previsto_min if tarefa is not None and tarefa.item else None
    motivo_atraso, motivo_atraso_texto = _motivo_do_atraso(dados, previsto, duracao)
    motivo_troca, motivo_troca_texto = _motivo_da_troca(dados)
    virou_extra = None
    if tarefa is not None:
        tol = timedelta(minutes=tarefa.tolerancia_min)
        # Adiantar uma área da rota (27/10/2026): antes da janela do horário,
        # só com o motivo da troca; a tarefa fica concluída (no prazo).
        if lido < tarefa.previsto_para - tol and motivo_troca is None:
            raise RegraDaRota(
                'Ainda não chegou o horário desta tarefa (a partir das '
                f'{tempo.fmt(tarefa.previsto_para - tol, "%H:%M")}). Para adiantar, diga o '
                'motivo.', 422, codigo_app='motivo_troca')
        # O trabalho FOI feito: se a tarefa já tinha dono ou o turno acabou
        # (comum quando o envio ficou guardado sem sinal), vira atividade extra
        # em vez de ser recusado — antes a fila só oferecia "descartar".
        if tarefa.status in (CONCLUIDA_NO_PRAZO, CONCLUIDA_COM_ATRASO, NAO_REALIZADA):
            quem = tarefa.execucoes[0].autor_nome if tarefa.execucoes else 'outra pessoa'
            virou_extra = f'a tarefa já tinha sido registrada por {quem}'
        elif lido > tarefa.fim_do_turno:
            virou_extra = 'o turno da tarefa já tinha terminado'
        if virou_extra:
            tarefa = None

    itens = itens_da_versao(versao)
    fotos_por_item = {k.split(':', 1)[1]: v for k, v in fotos.items()
                      if k.startswith('item:') and v}
    respostas = dados.get('respostas') or {}
    motivos = dados.get('motivos') or {}
    if not isinstance(respostas, dict) or not isinstance(motivos, dict):
        raise RegraDaRota('Respostas inválidas.')
    limpas, ncs = conferir_respostas(itens, respostas, fotos_por_item, motivos=motivos)
    if versao.exige_foto_antes and not fotos.get('antes'):
        raise RegraDaRota('Tire a foto de ANTES.')
    if versao.exige_foto_depois and not fotos.get('depois'):
        raise RegraDaRota('Tire a foto de DEPOIS.')

    ex = Execucao(tarefa_id=tarefa.id if tarefa else None, client_id=ponto.client_id,
                  chamado_id=chamado.id if chamado else None,
                  ponto_id=ponto.id, versao_id=versao.id, user_id=user.id,
                  assumido=assumido,
                  extra=tarefa is None and chamado is None,
                  lido_em=lido, iniciada_em=lido, concluida_em=concluida,
                  sem_sinal=sem_sinal, recebida_em=agora_utc,
                  respostas_json=json.dumps(limpas, ensure_ascii=False),
                  observacao=((f'[Registrada como atividade extra: {virou_extra}.] '
                               if virou_extra else '')
                              + (dados.get('observacao') or '').strip())[:2000] or None,
                  envio_id=envio, n_nao_conformes=len(ncs),
                  motivo_atraso=motivo_atraso, motivo_atraso_texto=motivo_atraso_texto,
                  motivo_troca=motivo_troca if chamado is None else None,
                  motivo_troca_texto=motivo_troca_texto if chamado is None else None)
    ex.virou_extra = virou_extra
    # GPS na leitura do QR (27/10/2026): aceita sempre; fora do local, marca
    # e avisa a supervisão (uma vez por pessoa e dia).
    from facilities.core.models import Client
    from facilities.rotas import gps
    local = db.session.get(Client, ponto.client_id)
    if gps.gravar(ex, local, dados.get('gps')) == gps.FORA:
        gps.avisar_fora(user, local, nomes.onde(ponto), agora_utc)
    db.session.add(ex)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        ja = Execucao.query.filter_by(envio_id=envio).first()
        if ja is not None and ja.user_id == user.id:
            return ja, False
        raise RegraDaRota('Envio repetido.', 409)
    if recusa_da_foto is not None:
        raise recusa_da_foto
    for momento, item, mime, tamanho, chave in fotos_subidas:
        db.session.add(ExecucaoFoto(execucao_id=ex.id, momento=momento, item_codigo=item,
                                    mime=mime, tamanho=tamanho, storage_key=chave))
    novas_ncs = []
    for item in ncs:
        nc = NaoConformidade(execucao_id=ex.id, client_id=ex.client_id,
                             item_codigo=item['codigo'], item_texto=item['texto'],
                             resposta=_resposta_da_nc(item, limpas))
        db.session.add(nc)
        novas_ncs.append(nc)
    pedidos = _pedidos_dos_nao_feitos(user, ex, ncs)
    if novas_ncs:
        _chamado_das_ncs(ex, novas_ncs, user, categoria=_categoria_das_ncs(ncs),
                         pedidos=pedidos)
    ex.pedidos_de_insumo = pedidos
    if chamado is not None:
        from facilities.preventiva.servico import resolver_pela_execucao
        resolver_pela_execucao(chamado, user, ex, agora_utc)
    if tarefa is not None:
        tarefa.status = (CONCLUIDA_NO_PRAZO if lido <= tarefa.previsto_para + tol
                         else CONCLUIDA_COM_ATRASO)
        tarefa.encerrada_em = concluida
        tarefa.encerrada_por = user.id
    return ex, True


def marcar_nao_realizada(tarefa, user, motivo, texto='', abrir_chamado=False,
                         operando=None):
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ORIGEM_TAREFA_ROTA
    from facilities.core.acesso import allowed_client_ids_or_none
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and tarefa.client_id not in permitidos:
        raise RegraDaRota('Esta operação não está entre as suas.', 403)
    if user._effective_role() not in PERFIS_QUE_EXECUTAM:
        raise RegraDaRota('Seu perfil não registra tarefa.', 403)
    if tarefa.status not in (PREVISTA, PERDIDA):
        raise RegraDaRota('Esta tarefa já foi registrada.', 409)
    if motivo not in MOTIVOS_NAO_REALIZADA:
        raise RegraDaRota('Escolha o motivo.')
    texto = (texto or '').strip()[:300]
    if motivo == 'outro' and not texto:
        raise RegraDaRota('Diga em poucas palavras o que aconteceu.')
    # Celular compartilhado: a tarefa não tem coluna própria para o operador;
    # o nome vai escrito junto do motivo.
    assumido = celular.resolver(user, tarefa.client_id, operando)
    tarefa.status = NAO_REALIZADA
    nota = texto
    if assumido is not None:
        marca = f'(registrado por {assumido.nome})'
        nota = f'{texto[:299 - len(marca)]} {marca}'.strip()
    tarefa.motivo, tarefa.motivo_texto = motivo, nota or None
    tarefa.encerrada_em = datetime.utcnow()
    tarefa.encerrada_por = user.id
    if abrir_chamado:
        ch = chamados.abrir(
            user, tarefa.client_id,
            f'{tarefa.ponto.nome}: {MOTIVOS_NAO_REALIZADA[motivo].lower()}'[:200],
            descricao=(f'Tarefa da rota "{tarefa.rota.nome}" das '
                       f'{tempo.fmt(tarefa.previsto_para, "%H:%M")} não realizada. {texto}'),
            local=nomes.onde(tarefa.ponto)[:200],
            categoria='limpeza' if motivo != 'equipamento' else 'equipamento',
            origem=ORIGEM_TAREFA_ROTA, origem_id=tarefa.id)
        if assumido is not None:
            ch.assumido = assumido
        tarefa.chamado_id = ch.id
    return tarefa


def _resposta_da_nc(item, limpas):
    """O que fica gravado na não conformidade: a resposta, ou 'Não feito:
    <motivo> — <texto>' para o item que não foi feito."""
    nf = item.get('nao_feito')
    if not nf:
        return limpas.get(item['codigo'])
    texto = f'Não feito: {MOTIVOS_NAO_FEITO[nf["motivo"]].lower()}'
    if nf.get('texto'):
        texto = f'{texto} — {nf["texto"]}'
    return texto[:300]


def _categoria_das_ncs(ncs):
    """Algum item não feito por equipamento → o chamado é de equipamento."""
    if any((it.get('nao_feito') or {}).get('motivo') == 'equipamento' for it in ncs):
        return 'equipamento'
    return 'outro'


def _pedidos_dos_nao_feitos(user, ex, ncs):
    """Item não feito por 'faltou_material' com o material escolhido → pedido
    de insumo para o local (``materiais.servico.pedir`` já não duplica). O
    mesmo material em dois itens vira um pedido só. → [PedidoInsumo]"""
    from facilities.materiais import servico as materiais
    pedidos, vistos = [], set()
    for it in ncs:
        nf = it.get('nao_feito') or {}
        if nf.get('motivo') != 'faltou_material' or not nf.get('material_id') \
                or nf['material_id'] in vistos:
            continue
        vistos.add(nf['material_id'])
        texto = f'{nomes.onde(ex.ponto)}: "{it["texto"]}" não feito'
        try:
            pedidos.append(materiais.pedir(
                user, ex.ponto.ambiente.setor.local,
                {'material_id': nf['material_id'], 'texto': texto[:300]}, agora_utc=ex.recebida_em,
                assumido=ex.assumido))
        except materiais.RegraDoMaterial as erro:
            raise RegraDaRota(f'"{it["texto"]}": {erro.mensagem}', erro.codigo)
    return pedidos


def _chamado_das_ncs(ex, ncs, user, categoria='outro', pedidos=()):
    """Decisão do dono (18/10/2026, ajustada em 22/10/2026): item com problema
    no checklist da rota ABRE chamado na hora — UM por execução, com os itens
    (não conformes e não feitos) na descrição e as fotos da execução (como a
    visita de supervisão).

    O chamado nasce ligado à EXECUÇÃO (origem 'execucao', origem_id = a
    execução; o índice de origem viva impede duplicar) e todas as não
    conformidades da execução apontam para ele."""
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ORIGEM_EXECUCAO, Chamado, ChamadoAnexo
    db.session.flush()
    lista = '\n'.join(f'- {nc.item_texto}: {nc.resposta or "—"}' for nc in ncs)
    descricao = (f'Checklist "{ex.versao.modelo.nome}" feito por {ex.autor_nome} em '
                 f'{tempo.fmt(ex.concluida_em)}.\n'
                 f'{plural(len(ncs), "item com problema", "itens com problema")}:\n{lista}')
    if ex.observacao:
        descricao += f'\nObservação: {ex.observacao}'
    if ex.motivo_atraso:
        descricao += (f'\nLevou {ex.duracao_min} min: '
                      f'{MOTIVOS_ATRASO[ex.motivo_atraso].lower()}'
                      + (f' — {ex.motivo_atraso_texto}' if ex.motivo_atraso_texto else '') + '.')
    for p in pedidos:
        descricao += f'\nPedido de insumo aberto: {p.resumo}.'
    try:
        with db.session.begin_nested():
            ch = chamados.abrir(
                user, ex.client_id,
                (f'{ex.ponto.nome}: '
                 f'{plural(len(ncs), "item com problema", "itens com problema")}')[:200],
                descricao=descricao,
                local=nomes.onde(ex.ponto)[:200],
                categoria=categoria, origem=ORIGEM_EXECUCAO, origem_id=ex.id)
            if ex.assumido is not None:
                ch.assumido = ex.assumido
    except chamados.RecusaChamado:
        # Perfil sem chamados (não deveria acontecer no campo): as não
        # conformidades ficam registradas e a gestão abre pela execução.
        return None
    except IntegrityError:
        ch = (Chamado.query.filter(Chamado.origem == ORIGEM_EXECUCAO, Chamado.origem_id == ex.id,
                                   Chamado.status != 'cancelado').first())
        if ch is None:
            raise
    for nc in ncs:
        nc.chamado_id = ch.id
    for f in ex.fotos:
        ext = f.storage_key.rsplit('.', 1)[-1]
        db.session.add(ChamadoAnexo(chamado_id=ch.id, nome=f'checklist-{f.id}.{ext}', mime=f.mime,
                                    tamanho=f.tamanho, storage_key=f.storage_key,
                                    momento='antes', uploaded_by=user.id))
    return ch


def abrir_chamado_da_nc(nc, user):
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import ORIGEM_NAO_CONFORMIDADE
    if nc.chamado_id:
        return nc.chamado_id
    ex = nc.execucao
    ch = chamados.abrir(
        user, nc.client_id, f'{ex.ponto.nome}: {nc.item_texto}'[:200],
        descricao=f'Não conformidade no checklist: "{nc.item_texto}" — resposta: '
                  f'{nc.resposta or "—"}.',
        local=nomes.onde(ex.ponto)[:200],
        origem=ORIGEM_NAO_CONFORMIDADE, origem_id=nc.id)
    nc.chamado_id = ch.id
    return ch.id


def corrigir(execucao, user, motivo, respostas_novas):
    if not user.e_gestao():
        raise RegraDaRota('Só a gestão corrige uma execução.', 403)
    motivo = (motivo or '').strip()
    if len(motivo) < 5:
        raise RegraDaRota('Diga o motivo da correção.')
    itens = itens_da_versao(execucao.versao)
    atuais = respostas_vigentes(execucao)
    combinadas = dict(atuais)
    combinadas.update({k: v for k, v in (respostas_novas or {}).items()
                       if k in {i['codigo'] for i in itens}})
    fotos = {i['codigo']: [True] for i in itens}      # as fotos já estão na execução
    limpas, _ncs = conferir_respostas(itens, combinadas, fotos)
    if limpas == atuais:
        raise RegraDaRota('Nada mudou.')
    db.session.add(ExecucaoCorrecao(execucao_id=execucao.id, motivo=motivo[:500],
                                    respostas_antes_json=json.dumps(atuais, ensure_ascii=False),
                                    respostas_depois_json=json.dumps(limpas, ensure_ascii=False),
                                    user_id=user.id))


def respostas_vigentes(execucao):
    """As respostas valendo agora: as originais, ou as da última correção."""
    if execucao.correcoes:
        return json.loads(execucao.correcoes[-1].respostas_depois_json)
    return json.loads(execucao.respostas_json or '{}')
