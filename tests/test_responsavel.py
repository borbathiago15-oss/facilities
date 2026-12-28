"""Quem resolve para o cliente (regra do dono, 27/12/2026): quem está na rota
da operação no dia/turno; sem ela, o encarregado; sem nenhum dos dois, "Não
atribuído", com o motivo e o que fazer. Gestor, gerente, coordenador e
supervisor nunca entram como responsável por esta regra."""
from datetime import datetime, timedelta

import pytest

from facilities import responsavel, tempo
from tests import fabrica


@pytest.fixture()
def cena(app_module):
    """Shopping Centro com um ponto numa rota que roda todo dia, o dia
    inteiro. Ainda sem ninguém escalado e sem encarregado."""
    from app import db
    from facilities.rotas import servico as s
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        # O banco é um só por sessão: encarregado que outro arquivo de teste
        # deixou ativo nesta operação entraria na regra como "o encarregado".
        from app import User
        from facilities.core import hierarquia
        ids_da_operacao = list(hierarquia.quem_ve_o_local(loc.id))
        for sobra in User.query.filter(User.id.in_(ids_da_operacao), User.role == 'encarregado',
                                       User.is_active.is_(True)):
            sobra.is_active = False
            sobra.clients = []
        m = s.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Lixeiras esvaziadas?', 'tipo': 'sim_nao',
                                           'problema_se': 'nao'}]), {}, None)
        rota = s.salvar_rota(loc, None, {
            'nome': 'Rota do dia', 'turno': 'T', 'hora_inicio': '00:00', 'hora_fim': '23:59',
            'dias_semana': '1234567', 'presencas_por_turno': '0'})
        s.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': m.id,
                                   'horarios': '00:01'})
        ids['rota'] = rota.id
        db.session.commit()
    return ids


def _p(app_module, email, papel, **campos):
    with app_module.app.app_context():
        return fabrica.pessoa(app_module, email, papel, **campos)


def _escalar(app_module, cena, uid, gerar=True, dias='1234567'):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import Rota
    with app_module.app.app_context():
        rota = db.session.get(Rota, cena['rota'])
        s.salvar_escala(rota, {'user_id': uid, 'dias_semana': dias,
                               'data_inicio': tempo.hoje().isoformat()})
        if gerar:
            s.garantir_hoje([cena['local']])
        db.session.commit()


def _ponto(cena):
    from app import db
    from facilities.cadastros.models import PontoInspecao
    return db.session.get(PontoInspecao, cena['ponto'])


def test_pessoa_da_rota_vem_antes_do_encarregado(app_module, cena):
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'],
                         nome='Ana da Rota')
    _p(app_module, 'enc.rsv@trino.com', 'encarregado', locais=['Shopping Centro'],
                   nome='Edu Encarregado')
    _escalar(app_module, cena, asg)
    with app_module.app.app_context():
        r = responsavel.quem_resolve(cena['local'], ponto=_ponto(cena))
        assert (r.user_id, r.papel) == (asg, 'rota')
        assert r.rotulo == 'Ana da Rota (na rota hoje)'
        assert r.atribuido and r.motivo is None and r.acao is None and r.alerta is None
        # Sem dizer o ponto, vale quem está na rota da operação.
        assert responsavel.quem_resolve(cena['local']).user_id == asg


def test_sem_pessoa_da_rota_e_o_encarregado(app_module, cena):
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado',
                         locais=['Shopping Centro'], nome='Edu Encarregado')
    with app_module.app.app_context():
        r = responsavel.quem_resolve(cena['local'], ponto=_ponto(cena))
        assert (r.user_id, r.papel) == (enc, 'encarregado')
        assert r.rotulo == 'Edu Encarregado (encarregado da operação)'
        assert r.para_tela()['regra'] == 'encarregado da operação'


def test_gestor_distante_nunca_e_o_responsavel(app_module, cena):
    """Gerente, coordenador e supervisor ligados à operação NÃO resolvem para
    o cliente: sem pessoa da rota e sem encarregado, fica "Não atribuído"."""
    for email, papel in (('ger.rsv@trino.com', 'gerente'), ('coord.rsv@trino.com', 'pleno'),
                         ('sup.rsv@trino.com', 'supervisor')):
        _p(app_module, email, papel, locais=['Shopping Centro'])
    with app_module.app.app_context():
        r = responsavel.quem_resolve(cena['local'], ponto=_ponto(cena))
        assert not r.atribuido and r.user is None and r.papel is None
        assert r.rotulo == 'Não atribuído'
        assert 'ninguém escalado na rota' in r.motivo and 'encarregado' in r.motivo
        assert 'Escale alguém na rota' in r.acao
        assert r.alerta.startswith('Não atribuído: ')
        tela = r.para_tela()
        assert tela == {'id': None, 'nome': None, 'papel': None, 'regra': None,
                        'rotulo': 'Não atribuído', 'atribuido': False,
                        'motivo': r.motivo, 'acao': r.acao, 'acompanha': None}
    # Com o encarregado, é ele — e não o supervisor nem o gerente.
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado',
                         locais=['Shopping Centro'])
    with app_module.app.app_context():
        assert responsavel.quem_resolve(cena['local']).user_id == enc


def test_escala_da_rota_vale_antes_de_as_tarefas_nascerem(app_module, cena):
    """Escalado na rota que roda hoje, com as tarefas do dia ainda não
    geradas: é a pessoa da rota."""
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'])
    _escalar(app_module, cena, asg, gerar=False)
    with app_module.app.app_context():
        from facilities.rotas.models import TarefaDia
        assert TarefaDia.query.filter_by(client_id=cena['local']).count() == 0
        r = responsavel.quem_resolve(cena['local'])
        assert (r.user_id, r.papel) == (asg, 'rota')


def test_escala_de_outro_dia_da_semana_nao_conta(app_module, cena):
    """Escalado só num dia da semana que NÃO é hoje: não está na rota hoje —
    cai no encarregado."""
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'])
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado',
                         locais=['Shopping Centro'])
    amanha = str((tempo.hoje() + timedelta(days=1)).isoweekday())
    _escalar(app_module, cena, asg, gerar=False, dias=amanha)
    with app_module.app.app_context():
        r = responsavel.quem_resolve(cena['local'])
        assert (r.user_id, r.papel) == (enc, 'encarregado')


def test_pessoa_desativada_nao_e_responsavel(app_module, cena):
    from app import User, db
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'])
    _escalar(app_module, cena, asg)
    with app_module.app.app_context():
        db.session.get(User, asg).is_active = False
        db.session.commit()
        assert not responsavel.quem_resolve(cena['local'], ponto=_ponto(cena)).atribuido


def test_filtro_de_quem_chama_pula_quem_nao_serve(app_module, cena):
    """O chamado só aceita como responsável quem ``serve``: a pessoa da rota
    que não serve é pulada e a regra segue para o encarregado."""
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'])
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado',
                         locais=['Shopping Centro'])
    _escalar(app_module, cena, asg)
    with app_module.app.app_context():
        r = responsavel.quem_resolve(cena['local'], serve=lambda u: u.role != 'asg')
        assert (r.user_id, r.papel) == (enc, 'encarregado')
        assert not responsavel.quem_resolve(cena['local'], serve=lambda u: False).atribuido


def test_operacao_de_outro_lugar_nao_empresta_ninguem(app_module, cena):
    """Encarregado e escala de OUTRA operação não respondem por esta."""
    _p(app_module, 'enc.outra@trino.com', 'encarregado', locais=['Hospital Norte'])
    with app_module.app.app_context():
        assert not responsavel.quem_resolve(cena['local']).atribuido
        assert not responsavel.quem_resolve(None).atribuido


def test_exibir_mostra_o_atribuido_e_cai_na_regra_sem_ele(app_module, cena):
    """A tela mostra quem já está gravado como responsável (a atribuição
    feita por uma pessoa vale); sem ele, a regra; sem ninguém, o alerta."""
    from app import User, db
    tec = _p(app_module, 'tec.rsv@trino.com', 'tecnico', locais=['Shopping Centro'],
                         nome='Téo Técnico')
    with app_module.app.app_context():
        tela = responsavel.exibir(db.session.get(User, tec), cena['local'])
        assert tela['id'] == tec and tela['papel'] == 'atribuido' and tela['atribuido']
        assert tela['rotulo'] == 'Téo Técnico'
        sem = responsavel.exibir(None, cena['local'])
        assert not sem['atribuido'] and sem['rotulo'] == 'Não atribuído'
        assert sem['motivo'] and sem['acao']
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado',
                         locais=['Shopping Centro'])
    with app_module.app.app_context():
        # O atribuído que foi desativado não aparece como responsável.
        u = db.session.get(User, tec)
        u.is_active = False
        db.session.commit()
        tela = responsavel.exibir(u, cena['local'])
        assert tela['id'] == enc and tela['papel'] == 'encarregado'


def test_instante_informado_decide_o_dia(app_module, cena):
    """``agora_utc`` de outro dia não enxerga a tarefa de hoje — mas a escala
    da rota (sem data de fim) continua valendo no dia seguinte."""
    asg = _p(app_module, 'asg.rsv@trino.com', 'asg', locais=['Shopping Centro'])
    _escalar(app_module, cena, asg)
    with app_module.app.app_context():
        depois = datetime.utcnow() + timedelta(days=1)
        assert responsavel.quem_resolve(cena['local'], agora_utc=depois).user_id == asg
        mes_passado = datetime.utcnow() - timedelta(days=30)
        assert not responsavel.quem_resolve(cena['local'], agora_utc=mes_passado).atribuido


def test_previsao_com_prazo_sem_prazo_e_vencida():
    agora = datetime(2026, 12, 27, 15, 0)          # 12:00 em Brasília
    hoje_as_14 = responsavel.previsao(datetime(2026, 12, 27, 17, 0), agora)
    assert hoje_as_14 == {'quando': '2026-12-27T17:00:00', 'texto': 'hoje às 14:00',
                          'tem': True, 'vencida': False, 'motivo': None, 'acao': None}
    ontem = responsavel.previsao(datetime(2026, 12, 26, 12, 30), agora)
    assert ontem['texto'] == 'ontem às 09:30' and ontem['vencida']
    outro_dia = responsavel.previsao(datetime(2027, 1, 5, 12, 0), agora)
    assert outro_dia['texto'] == '05/01/2027 às 09:00' and not outro_dia['vencida']
    sem = responsavel.previsao(None, agora)
    assert sem['texto'] == 'Sem previsão' and not sem['tem'] and sem['quando'] is None
    assert sem['motivo'] and sem['acao']
    proprio = responsavel.previsao(None, agora, motivo='a categoria não tem prazo',
                                   acao='Defina o prazo da categoria.')
    assert (proprio['motivo'], proprio['acao']) == ('a categoria não tem prazo',
                                                    'Defina o prazo da categoria.')


def test_acompanhamento_nunca_fica_em_branco(app_module, cena):
    """Responsável, previsão e próximo passo: sem responsável, o próximo
    passo é atribuir; com responsável e sem frase, a tela diz que aguarda."""
    with app_module.app.app_context():
        vazio = responsavel.acompanhamento(None, cena['local'], None, '')
        assert not vazio['responsavel']['atribuido']
        assert vazio['previsao']['texto'] == 'Sem previsão'
        assert vazio['proximo_passo'].startswith('Atribuir um responsável: ')
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado', locais=['Shopping Centro'],
             nome='Edu Encarregado')
    with app_module.app.app_context():
        prazo = datetime.utcnow() + timedelta(hours=2)
        a = responsavel.acompanhamento(None, cena['local'], prazo, '  Trocar a lâmpada  ')
        assert a['responsavel']['id'] == enc and a['responsavel']['papel'] == 'encarregado'
        assert a['previsao']['tem'] and not a['previsao']['vencida']
        assert a['proximo_passo'] == 'Trocar a lâmpada'
        sem_frase = responsavel.acompanhamento(None, cena['local'], prazo, None)
        assert sem_frase['proximo_passo'] == 'Aguardando o responsável informar o andamento.'


def test_arquivo_vazio_nao_e_guardado(app_module):
    """Foto de 0 KB não sobe nem vira linha: a recusa é a mesma em todo
    envio que passa por ``anexos.subir``."""
    from facilities.core import anexos
    with app_module.app.app_context():
        with pytest.raises(anexos.ArquivoVazio, match='0 KB'):
            anexos.subir('teste/vazio.jpg', b'', 'image/jpeg')
        with pytest.raises(anexos.FalhaNoArmazenamento):
            anexos.exigir_conteudo(None)
        assert anexos.exigir_conteudo(b'x') == b'x'


def test_item_no_nome_da_gestao_mostra_quem_resolve(app_module, cena):
    """Chamado/cobrança no nome do gerente: a tela mostra a pessoa da rota ou
    o encarregado, e o gerente como quem acompanha; sem ninguém para
    resolver, "Não atribuído" (com quem está). O supervisor atribuído fica."""
    from app import User, db
    ger = _p(app_module, 'gil.rsv@trino.com', 'gerente', locais=['Shopping Centro'],
             nome='Gil Gerente')
    sup = _p(app_module, 'sara.rsv@trino.com', 'supervisor', locais=['Shopping Centro'],
             nome='Sara Supervisora')
    with app_module.app.app_context():
        sem = responsavel.exibir(db.session.get(User, ger), cena['local'])
        assert not sem['atribuido'] and sem['rotulo'] == 'Não atribuído'
        assert sem['acompanha']['id'] == ger and sem['acompanha']['nome'] == 'Gil Gerente'
        fica = responsavel.exibir(db.session.get(User, sup), cena['local'])
        assert fica['id'] == sup and fica['papel'] == 'atribuido' and fica['acompanha'] is None
    enc = _p(app_module, 'enc.rsv@trino.com', 'encarregado', locais=['Shopping Centro'])
    with app_module.app.app_context():
        tela = responsavel.exibir(db.session.get(User, ger), cena['local'])
        assert tela['id'] == enc and tela['papel'] == 'encarregado' and tela['atribuido']
        assert tela['acompanha']['id'] == ger
