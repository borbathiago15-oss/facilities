"""Telas do assistente "Nova operação" e dos convites.

Passos: 1. Cliente → 2. Operação (com o contrato dela) → 3. Estrutura e QR →
4. Equipe. Cada passo grava na hora: dá para parar e voltar depois pelo mesmo
endereço (a lista de operações leva de volta ao passo que falta). Concluir a
implantação só com ela completa (``montagem.pendencias_da_implantacao``).

Quem usa: administrador, gerente e coordenador (``montagem.pode_montar``),
sempre dentro da carteira. As regras ficam em ``cadastros/montagem.py``.

``/convite/<token>`` é público: é o link que a pessoa convidada abre para
criar a senha. O banco guarda só o hash do token, a página não passa o
endereço adiante (``Referrer-Policy: same-origin``) e o POST tem limite por IP.
"""
import io

from flask import (Blueprint, abort, flash, redirect, render_template, request, send_file,
                   url_for)
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import Forbidden

from facilities.extensions import db, limiter
from facilities.core.acesso import clientes_visiveis, id_do_caminho, require_client
from facilities.core.models import PERFIS, Client
from facilities.cadastros import montagem, servico
from facilities.cadastros.models import Contratante, Convite, Empresa
from facilities.cadastros.servico import CadastroInvalido
from facilities.textos import plural

bp = Blueprint('montagem', __name__)

# Convidar pessoas para a equipe: 60 por hora, contadas JUNTAS em todas as
# rotas que convidam (``shared_limit`` com o mesmo escopo, como as cobranças
# do portal).
LIMITE_DE_CONVITES = '60 per hour'
ESCOPO_DO_LIMITE_DE_CONVITES = 'montagem-convidar'


def _exigir_montagem():
    if not current_user.is_authenticated or not montagem.pode_montar(current_user):
        raise Forbidden('O assistente "Nova operação" é da gestão (administrador, gerente '
                        'e coordenador).')


def _cliente(ctid):
    _exigir_montagem()
    c = db.get_or_404(Contratante, ctid)
    if c.id not in {x.id for x in montagem.clientes_da_montagem(current_user)}:
        raise Forbidden('Este cliente não é seu.')
    return c


def _local(cid):
    _exigir_montagem()
    loc = db.get_or_404(Client, cid)
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _erro(erro, destino):
    """O recado em vermelho e o endereço de volta. As ações devolvem o
    endereço: a API das telas (``telas/cadastros.py``) devolve o recado e o
    endereço em JSON."""
    db.session.rollback()
    flash(str(erro), 'danger')
    return destino


def _passos(atual, local=None, cliente=None):
    return {'atual': atual, 'local': local, 'cliente': cliente or (local.contratante
                                                                    if local else None)}


# ── Passo 1: cliente ──────────────────────────────────────────────────────


def contexto_inicio():
    """As telas (React, ``/api/v1/cadastros/novo-contrato...``) saem das
    funções ``contexto_*``."""
    _exigir_montagem()
    clientes = montagem.clientes_da_montagem(current_user)
    locais = clientes_visiveis()
    por_cliente = {}
    for loc in locais:
        por_cliente.setdefault(loc.contratante_id, []).append(loc)
    return dict(clientes=clientes, por_cliente=por_cliente, passos=_passos(1),
                pode_criar=montagem.pode_criar_cliente(current_user),
                empresas=Empresa.query.filter_by(is_active=True).order_by(Empresa.nome).all(),
                andamento=montagem.andamento)


def acao_criar_cliente(dados, arquivos):
    _exigir_montagem()
    try:
        cli = montagem.criar_cliente(dados, current_user)
        db.session.flush()
        montagem.salvar_logo(cli, arquivos.get('logo'), current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('montagem.inicio'))
    flash(f'Cliente {cli.nome} cadastrado. Agora a primeira operação dele.', 'success')
    return url_for('montagem.novo_local', ctid=cli.id)


def acao_trocar_logo(ctid, arquivos):
    cli = _cliente(ctid)
    if not montagem.pode_criar_cliente(current_user):
        raise Forbidden('A logo do cliente é trocada pelo gerente ou pelo administrador.')
    try:
        if not montagem.salvar_logo(cli, arquivos.get('logo'), current_user):
            raise CadastroInvalido('Escolha o arquivo da logo.')
        db.session.commit()
    except CadastroInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
    else:
        flash('Logo salva. Ela já sai nas etiquetas de QR deste cliente.', 'success')
    return url_for('montagem.novo_local', ctid=cli.id)


@bp.get('/cadastros/clientes/<int:ctid>/logo.png')
@login_required
def logo(ctid):
    """A logo do cliente, para as telas da gestão."""
    cli = db.get_or_404(Contratante, ctid)
    from facilities.core.hierarquia import carteira
    ids = carteira(current_user)
    if current_user._effective_role() == 'cliente':
        if current_user.cliente_id != cli.id:
            abort(404)
    elif ids is not None and not any(loc.id in ids for loc in cli.locais) \
            and cli.id not in {x.id for x in montagem.clientes_da_montagem(current_user)}:
        abort(404)
    dados = montagem.logo_de(cli)
    if not dados:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype='image/png', max_age=300)


# ── Passo 2: local ────────────────────────────────────────────────────────


def contexto_novo_local(ctid):
    cli = _cliente(ctid)
    return dict(cliente=cli, estados=montagem.estados_ativos(), passos=_passos(2, cliente=cli),
                pode_logo=montagem.pode_criar_cliente(current_user))


def acao_criar_local(ctid, dados):
    cli = _cliente(ctid)
    try:
        loc = montagem.criar_local(cli, dados, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('montagem.novo_local', ctid=cli.id))
    flash(f'Operação {loc.name} cadastrada. Agora a estrutura: onde ficam os QR.', 'success')
    return url_for('montagem.estrutura', cid=loc.id)


# ── Passo 3: estrutura e QR ───────────────────────────────────────────────


def contexto_estrutura(cid):
    loc = _local(cid)
    return dict(local=loc, setores=servico.arvore(loc), andamento=montagem.andamento(loc),
                numeros=montagem.numeros_dos_pontos(loc.id), passos=_passos(3, local=loc))


def acao_criar_estrutura(cid, f):
    loc = _local(cid)
    try:
        setor_id = f.get('setor_id') or ''
        if setor_id.isdigit():
            setor = servico.item_do_local('setor', int(setor_id), loc)
        else:
            nome = (f.get('setor_nome') or '').strip()
            existente = next((s for s in servico.arvore(loc)
                              if s.nome.lower() == nome.lower()), None)
            setor = existente or servico.salvar_setor(loc, None, {'nome': nome},
                                                      current_user)
        ambiente = servico.salvar_ambiente(loc, None, {'nome': f.get('ambiente_nome'),
                                                       'setor_id': setor.id}, current_user)
        # O mesmo separador das áreas em lote: um por linha, ou vírgula e
        # ponto e vírgula — antes "Pias, Vasos" virava um ponto só (360-3).
        from facilities.cadastros.centros import separar_nomes
        nomes = separar_nomes(f.get('pontos'))
        if not nomes:
            nomes = [ambiente.nome]
        if len(nomes) > 30:
            raise CadastroInvalido('No máximo 30 pontos por vez.')
        entrada = f.get('entrada') == '1'
        for i, nome in enumerate(nomes):
            dados = {'nome': nome, 'ambiente_id': ambiente.id}
            if entrada and i == 0:
                dados['entrada_do_local'] = '1'
            servico.salvar_ponto(loc, None, dados, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('montagem.estrutura', cid=loc.id))
    quantos = plural(len(nomes), 'ponto com QR cadastrado', 'pontos com QR cadastrados')
    flash(f'{ambiente.nome}: {quantos}.', 'success')
    return url_for('montagem.estrutura', cid=loc.id)


# ── Passo 4: equipe e convites ────────────────────────────────────────────

def contexto_equipe(loc, erro_dados=None):
    perfis = [(p, PERFIS[p]) for p in montagem.perfis_que_convida(current_user)]
    # As pessoas e os locais são os do CLIENTE deste local (teste de
    # estresse): antes vinha a carteira inteira de quem convida, misturando
    # os clientes. Os de outros clientes vão à parte, por cliente.
    return dict(local=loc, perfis=perfis,
                superiores=montagem.superiores_do_local(current_user, loc),
                locais=montagem.locais_do_cliente(current_user, loc),
                outros_locais=montagem.locais_de_outros_clientes(current_user, loc),
                clientes=montagem.clientes_da_montagem(current_user),
                convites=montagem.convites_do_local(loc),
                # O gestor do portal ligado ao local vai em ``do_portal``,
                # como contato do cliente (teste de estresse 2).
                equipe=sorted((u for u in loc.linked_users
                               if u.is_active and not u.is_deleted and u.role != 'cliente'),
                              key=lambda u: u.name),
                # O gestor do portal do cliente deste local (teste de estresse).
                do_portal=montagem.contas_do_portal(loc),
                andamento=montagem.andamento(loc), perfis_nome=PERFIS,
                dados=erro_dados or {}, passos=_passos(4, local=loc))


# ── Concluir a implantação: só completa ───────────────────────────────────

def pendencias_para_a_tela(loc):
    """O que falta para concluir a implantação (``montagem.pendencias_da_
    implantacao`` — a mesma lista da recusa), com o caminho de cada item: o
    endereço e o nome do botão. Sem endereço quando quem está logado não é
    quem resolve (o gerente do cliente é escolhido pelo administrador)."""
    from facilities.telas.estreia import url_nova
    e_admin = current_user._effective_role() == 'master'
    caminhos = {
        'gerente': ((url_nova('cadastros.clientes') if loc.contratante is not None
                     else url_nova('admin.contratos')) if e_admin else None,
                    'Abrir o cadastro do cliente' if loc.contratante is not None
                    else 'Abrir Operações'),
        'gestor': (url_nova('montagem.equipe', cid=loc.id), 'Abrir a equipe desta operação'),
        'escala': (url_nova('centros.centro', cid=loc.id) + '?aba=rotas',
                   'Abrir as rotas desta operação'),
    }
    saida = []
    for f in montagem.pendencias_da_implantacao(loc):
        url, rotulo = caminhos[f['chave']]
        saida.append({**f, 'link': url, 'rotulo_do_link': rotulo if url else None})
    return saida


def acao_concluir(cid):
    """Conclui a implantação da operação. Com pendência, a recusa é a lista
    do que falta (a mesma da tela) e a pessoa volta ao passo "Equipe"."""
    loc = _local(id_do_caminho(cid))
    try:
        montagem.concluir_implantacao(loc, current_user)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, url_for('montagem.equipe', cid=loc.id))
    flash(f'Implantação de {loc.name} concluída: a operação tem gerente, gestor e escala.',
          'success')
    return url_for('rotas.local', cid=loc.id)


def _pessoa_da_equipe(uid):
    from facilities.core.models import User
    pessoa = db.session.get(User, uid)
    if pessoa is None or pessoa.is_deleted:
        abort(404)
    return pessoa


def acao_alterar_locais(cid, uid, dados):
    """A gestão muda os locais de quem já trabalha no local (teste 360,
    26/12/2026): os locais marcados, dentro da carteira de quem altera."""
    loc = _local(id_do_caminho(cid))
    destino = url_for('montagem.equipe', cid=loc.id)
    pessoa = _pessoa_da_equipe(uid)
    getlist = getattr(dados, 'getlist', None)
    ids = getlist('locais') if getlist else (dados.get('locais') or [])
    try:
        frase = montagem.alterar_locais(current_user, pessoa, ids)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, destino)
    flash(frase, 'success')
    return destino


def acao_incluir_no_local(cid, dados):
    """Inclui no local quem já tem acesso ao sistema, pelo e-mail."""
    loc = _local(id_do_caminho(cid))
    destino = url_for('montagem.equipe', cid=loc.id)
    try:
        frase = montagem.incluir_no_local(current_user, dados.get('email'), loc)
        db.session.commit()
    except CadastroInvalido as erro:
        return _erro(erro, destino)
    flash(frase, 'success')
    return destino


def contexto_convite_criado(convite, token, local=None, enviado=None):
    link = url_for('montagem.aceitar', token=token, _external=True)
    return dict(convite=convite, link=link, local=local, enviado=enviado,
                whatsapp=montagem.link_whatsapp(convite, link),
                email=montagem.link_email(convite, link),
                perfil=PERFIS.get(convite.role, convite.role),
                locais=montagem.locais_do_convite(convite),
                passos=_passos(4, local=local) if local else None)


def _enviar_por_email(convite, token):
    from facilities.core import correio
    if not correio.configurado():
        return None
    from facilities.core import pos_commit
    link = url_for('montagem.aceitar', token=token, _external=True)
    para, texto = convite.email, montagem.texto_do_convite(convite, link)
    # O convite já está gravado: a conexão volta ao pool enquanto o servidor
    # de e-mail responde (ou não — SMTP_TIMEOUT).
    pos_commit.soltar_conexao()
    return correio.enviar(para, 'Seu acesso ao Trino Facilities', texto)


def gravar_convite(dados):
    """Grava o convite e tenta o e-mail: ``(convite, token, enviado)``. A
    recusa (``CadastroInvalido``) sai com a sessão já desfeita."""
    try:
        convite, token = montagem.criar_convite(current_user, dados)
        db.session.commit()
    except CadastroInvalido:
        db.session.rollback()
        raise
    return convite, token, _enviar_por_email(convite, token)


def contexto_convites():
    _exigir_montagem()
    return dict(convites=montagem.convites_visiveis(current_user),
                perfis_nome=PERFIS, locais_do=montagem.locais_do_convite,
                encarregados=montagem.encarregados_autorizaveis(current_user),
                permissao_passagem=montagem.PERMISSAO_PASSAGEM)


# ── Quem configura a passagem (R10): a gestão autoriza o encarregado ───────


def acao_autorizar_passagem(uid, autorizar):
    """Concede ou retira "Configurar a passagem" de um encarregado da
    carteira de quem está logado. A mesma regra nas duas telas."""
    from facilities.core.models import User
    _exigir_montagem()
    # Id que não cabe na coluna (``/convites/pessoas/99999999999999999999``)
    # é 404, não 500.
    pessoa = db.session.get(User, uid) if 0 < uid < 2 ** 31 else None
    if pessoa is None or not montagem.pode_autorizar_passagem(current_user, pessoa):
        abort(404)
    try:
        frase = montagem.autorizar_passagem(current_user, pessoa, autorizar)
        db.session.commit()
        flash(frase, 'success')
    except CadastroInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
    return url_for('montagem.convites')


def _convite(conv_id):
    _exigir_montagem()
    c = db.get_or_404(Convite, conv_id)
    if current_user._effective_role() != 'master' and c.criado_por_id != current_user.id:
        abort(404)
    return c


def acao_cancelar_convite(conv_id):
    c = _convite(conv_id)
    try:
        montagem.cancelar(c, current_user)
        db.session.commit()
        flash(f'Convite de {c.nome} cancelado: o link não abre mais.', 'success')
    except CadastroInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
    return url_for('montagem.convites')


def gravar_novo_link(c):
    """Link novo para o convite e o e-mail: ``(token, enviado)``."""
    try:
        token = montagem.renovar(c, current_user)
        db.session.commit()
    except CadastroInvalido:
        db.session.rollback()
        raise
    return token, _enviar_por_email(c, token)


# ── O link do convite (público) ───────────────────────────────────────────

@bp.get('/convite/<token>')
def aceitar(token):
    c = montagem.convite_pelo_token(token)
    if c is None:
        return render_template('core/convite_aceitar.html', convite=None), 404
    return render_template('core/convite_aceitar.html', convite=c,
                           perfil=PERFIS.get(c.role, c.role),
                           locais=montagem.locais_do_convite(c))


@bp.post('/convite/<token>')
@limiter.limit('10 per hour')
def aceitar_enviar(token):
    try:
        u = montagem.aceitar(token, request.form.get('senha') or '',
                             request.form.get('confirma') or '')
        db.session.commit()
    except IntegrityError:
        # Dois envios ao mesmo tempo (clique duplo): o primeiro criou a conta.
        db.session.rollback()
        flash('A sua conta já foi criada. Entre com o e-mail e a senha.', 'info')
        return redirect(url_for('auth.login'))
    except CadastroInvalido as erro:
        db.session.rollback()
        c = montagem.convite_pelo_token(token)
        flash(str(erro), 'danger')
        if c is None:
            return render_template('core/convite_aceitar.html', convite=None), 404
        return render_template('core/convite_aceitar.html', convite=c,
                               perfil=PERFIS.get(c.role, c.role),
                               locais=montagem.locais_do_convite(c)), 400
    flash(f'Conta criada, {u.name.split(" ")[0]}. Entre com o seu e-mail e a senha que '
          'acabou de criar.', 'success')
    return redirect(url_for('auth.login', email=u.email))
