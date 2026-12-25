"""Servidor descartável para os testes de navegador (SQLite temporário).

    python e2e/servidor.py <porta> <arquivo.db> [--sem-semear]

``--sem-semear``: sobe de novo sobre um banco já semeado (o teste que
derruba o servidor para simular a falta de sinal, ``servidor['religar']``).

Semeia um local com estrutura, um ponto com QR conhecido (``QR_DO_TESTE``),
um modelo de passagem simples e as pessoas: o administrador, a Ana e a
Mariana (encarregadas do mesmo local, para o teste do celular compartilhado),
o Caio, a Sueli e, desde a Fase 9B, o cliente do local (portal ligado).
"""
import json
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

QR_DO_TESTE = 'QRdoTesteE2E0000000001'
# Bloco do técnico (etapa 2): um segundo local da Ana, COM QR de entrada.
QR_ENTRADA = 'QRentradaE2E0000000002'
QR_COPA = 'QRcopaE2E00000000000003'
QR_REFEITORIO = 'QRrefeitorioE2E00000004'
# Troca de área (27/10/2026): um terceiro local, só do Tito.
QR_RECEPCAO = 'QRrecepcaoE2E0000000005'
QR_SALA = 'QRsalaE2E000000000000006'
SENHA = 'senha12345'
# A chave da cifra dos campos (core/cifra.py), só do e2e.
CHAVE_CAMPOS = 'ZTJlLWNoYXZlLWRvcy1jYW1wb3MtY2lmcmFkb3MtMzI='


def indice_email(email):
    """O índice cego do e-mail neste banco: o SQL cru do teste procura por ele
    (a coluna ``email`` está cifrada)."""
    from facilities.core import cifra
    return cifra._indice_com(CHAVE_CAMPOS, cifra.normalizar_email(email))


def montar(caminho_db, semear=True):
    os.environ.update(DATABASE_URL=f'sqlite:///{caminho_db}', SECRET_KEY='e2e',
                      SESSION_COOKIE_SECURE='0', RATELIMIT_ENABLED='0',
                      MFA_OBRIGATORIO_GESTAO='0',
                      STORAGE_BACKEND='local', UPLOAD_FOLDER=tempfile.mkdtemp(),
                      # O arquivo das fotos antigas numa pasta ao lado (mesmo disco).
                      ARQUIVO_FOTOS_PASTA=tempfile.mkdtemp(),
                      CLIENTE_EXTERNO_LIBERADO='1',
                      FIELD_ENCRYPTION_KEY=CHAVE_CAMPOS)
    # A estreia das telas novas (Fase 6b.1) desligada, salvo se quem sobe o
    # servidor pedir (a fixture ``servidor_na_estreia``): os testes rodam nas
    # telas antigas e nas novas, cada uma no seu endereço.
    os.environ.setdefault('TELAS_NOVAS_PADRAO', '0')
    from facilities import create_app
    from facilities.extensions import db
    app = create_app()
    if not semear:
        return app
    with app.app_context():
        db.create_all()
        from facilities.core.models import Client, User
        from facilities.cadastros.models import UFS, Estado, PontoInspecao
        from facilities.cadastros import servico
        from facilities.passagem.models import DiarioArea, DiarioConfiguracao
        for s, n in UFS:
            db.session.add(Estado(sigla=s, nome=n, is_active=(s == 'BA')))
        local = Client(name='GL Armazém 1', cost_center='GL-01', is_active=True)
        db.session.add(local)
        pessoas = {}
        for email, nome, papel in (('admin@e2e.test', 'Administrador', 'master'),
                                   ('ana@e2e.test', 'Ana Souza', 'encarregado'),
                                   ('mariana@e2e.test', 'Mariana Lima', 'encarregado'),
                                   ('caio@e2e.test', 'Caio Técnico', 'tecnico'),
                                   ('sueli@e2e.test', 'Sueli Supervisora', 'supervisor')):
            u = User(name=nome, email=email, role=papel)
            u.set_password(SENHA)
            db.session.add(u)
            pessoas[email] = u
        db.session.flush()
        for email in ('ana@e2e.test', 'mariana@e2e.test', 'caio@e2e.test', 'sueli@e2e.test'):
            pessoas[email].clients = [local]
        admin = pessoas['admin@e2e.test']
        setor = servico.salvar_setor(local, None, {'nome': 'Administrativo'}, admin)
        amb = servico.salvar_ambiente(local, None, {'nome': 'Banheiro masculino 2º andar',
                                                    'setor_id': setor.id}, admin)
        db.session.add(PontoInspecao(ambiente_id=amb.id, client_id=local.id,
                                     nome='Porta do banheiro', codigo_qr=QR_DO_TESTE))
        area = DiarioArea(client_id=local.id, nome='Limpeza', ativo=True, created_by=admin.id)
        db.session.add(area)
        db.session.flush()
        db.session.add(DiarioConfiguracao(
            client_id=local.id, area_id=area.id, nome='Limpeza — rotina',
            turnos_json=json.dumps([{'nome': '1º Turno'}, {'nome': '2º Turno'},
                                    {'nome': '3º Turno'}]),
            campos_json='[]',
            atividades_json=json.dumps([{'nome': 'Banheiros limpos', 'codigo': 'banheiros',
                                         'obrigatorio': False}]),
            tipos_ocorrencia_json='[]', ativo=True, created_by=admin.id))
        # Fase 4A: a rota da Ana — o banheiro AGORA (para o teste não depender
        # da hora em que roda), com uma pergunta e foto de depois.
        from facilities import tempo
        from facilities.rotas import servico as rotas
        m = rotas.criar_modelo(local.id, {'nome': 'Limpeza de banheiro',
                                          'descricao': 'Repor papel, limpar e secar o piso.'},
                               admin)
        rotas.publicar(m, rotas.normalizar_itens([
            {'texto': 'Papel higiênico reposto?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao', 'como_fazer': 'Deixe 2 rolos em cada cabine.'}]),
            {'exige_foto_depois': '1'}, admin)
        # O POP completo do banheiro, guardado no checklist.
        import io

        class _Pop(io.BytesIO):
            filename = 'POP Banheiro.pdf'
        rotas.anexar_documento(m, _Pop(b'%PDF-1.4 POP do banheiro'), admin)
        rota = rotas.salvar_rota(local, None, {
            'nome': 'Limpeza 2º andar', 'turno': '1º Turno', 'hora_inicio': '00:00',
            'hora_fim': '23:59', 'tolerancia_min': '240', 'dias_semana': '1234567'})
        ponto = PontoInspecao.query.filter_by(codigo_qr=QR_DO_TESTE).one()
        rotas.salvar_item(rota, None, {'ponto_id': ponto.id, 'modelo_id': m.id,
                                       'horarios': tempo.agora().strftime('%H:%M')})
        rotas.salvar_escala(rota, {'user_id': pessoas['ana@e2e.test'].id,
                                   'dias_semana': '1234567',
                                   'data_inicio': tempo.hoje().isoformat()})
        # Fase 5: a preventiva do Caio no mesmo ponto, com a ordem já aberta.
        from facilities.preventiva import servico as preventiva
        filtro = rotas.criar_modelo(local.id, {'nome': 'Limpeza do filtro'}, admin)
        rotas.publicar(filtro, rotas.normalizar_itens([
            {'texto': 'Filtro lavado?', 'tipo': 'sim_nao', 'obrigatorio': True}]), {}, admin)
        preventiva.salvar_plano(local, None, {
            'nome': 'Filtro do secador', 'ponto_id': ponto.id, 'modelo_id': filtro.id,
            'intervalo_dias': '30', 'proxima_em': tempo.hoje().isoformat(),
            'responsavel_id': pessoas['caio@e2e.test'].id}, admin)
        db.session.flush()
        preventiva.gerar_ordens(tempo.hoje())
        # Fase 6: a equipe do posto (Ana com login, Mariana sem) e a visita de
        # supervisão de hoje da Sueli.
        from facilities.equipes import servico as equipes
        from facilities.visitas import servico as visitas
        ana = equipes.salvar_funcionario(local, None, {
            'nome': 'Ana Souza', 'funcao': 'ASG', 'user_id': pessoas['ana@e2e.test'].id}, admin)
        equipes.salvar_funcionario(local, None, {'nome': 'Mariana Lima', 'funcao': 'ASG'}, admin)
        posto = equipes.salvar_posto(local, None, {'nome': 'Limpeza 2º andar — manhã',
                                                   'hora_inicio': '00:00', 'hora_fim': '23:59',
                                                   'rota_id': rota.id})
        equipes.salvar_escala(local, {'funcionario_id': ana.id, 'posto_id': posto.id,
                                      'dias_semana': '1234567'}, admin)
        qualidade = rotas.criar_modelo(local.id, {'nome': 'Visita de qualidade'}, admin)
        rotas.publicar(qualidade, rotas.normalizar_itens([
            {'texto': 'Uniforme completo?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao'}]), {}, admin)
        visitas.salvar_programada(local, None, {
            'nome': 'Visita semanal', 'modelo_id': qualidade.id, 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat(),
            'supervisor_id': pessoas['sueli@e2e.test'].id}, admin)
        db.session.flush()
        visitas.gerar_visitas(tempo.hoje())
        # Fase 7: detergente no estoque do local.
        from facilities.materiais import servico as materiais
        det = materiais.salvar_material(None, {'nome': 'Detergente neutro', 'unidade': 'L',
                                               'preco_unitario': '12,90'})
        materiais.movimentar(admin, local, {'material_id': det.id, 'quantidade': '10'},
                             'entrada')
        # Bloco do técnico (etapa 2): o "GL Armazém 2" exige a chegada pelo QR
        # da Portaria; a copa (agora, 1 min previsto, foto antes/depois e um
        # item com foto) e o refeitório (daqui a 30 min) são da Ana.
        from datetime import timedelta
        local2 = Client(name='GL Armazém 2', cost_center='GL-02', is_active=True)
        db.session.add(local2)
        db.session.flush()
        for email in ('ana@e2e.test', 'sueli@e2e.test'):
            pessoas[email].clients = [local, local2]
        setor2 = servico.salvar_setor(local2, None, {'nome': 'Operação'}, admin)
        amb2 = servico.salvar_ambiente(local2, None, {'nome': 'Térreo', 'setor_id': setor2.id},
                                       admin)
        db.session.add(PontoInspecao(ambiente_id=amb2.id, client_id=local2.id, nome='Portaria',
                                     codigo_qr=QR_ENTRADA, entrada_do_local=True))
        copa = PontoInspecao(ambiente_id=amb2.id, client_id=local2.id, nome='Copa',
                             codigo_qr=QR_COPA)
        refeitorio = PontoInspecao(ambiente_id=amb2.id, client_id=local2.id, nome='Refeitório',
                                   codigo_qr=QR_REFEITORIO)
        db.session.add_all([copa, refeitorio])
        db.session.flush()
        mc = rotas.criar_modelo(local2.id, {'nome': 'Limpeza da copa'}, admin)
        rotas.publicar(mc, rotas.normalizar_itens([
            {'texto': 'Pia limpa?', 'tipo': 'sim_nao', 'obrigatorio': True, 'problema_se': 'nao',
             'como_fazer': 'Esponja macia e detergente neutro.', 'problema': 'Pia suja'},
            {'texto': 'Lixo retirado?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao', 'exige_foto': True, 'problema': 'Lixeira cheia'}]),
            {'exige_foto_antes': '1', 'exige_foto_depois': '1'}, admin)
        rota2 = rotas.salvar_rota(local2, None, {
            'nome': 'Limpeza do térreo', 'turno': '1º Turno', 'hora_inicio': '00:00',
            'hora_fim': '23:59', 'tolerancia_min': '240', 'dias_semana': '1234567'})
        rotas.salvar_item(rota2, None, {'ponto_id': copa.id, 'modelo_id': mc.id,
                                        'horarios': tempo.agora().strftime('%H:%M'),
                                        'tempo_previsto_min': '1'})
        rotas.salvar_item(rota2, None, {'ponto_id': refeitorio.id, 'modelo_id': mc.id,
                                        'horarios': (tempo.agora() + timedelta(minutes=30))
                                        .strftime('%H:%M'), 'tempo_previsto_min': '10'})
        rotas.salvar_escala(rota2, {'user_id': pessoas['ana@e2e.test'].id,
                                    'dias_semana': '1234567',
                                    'data_inicio': tempo.hoje().isoformat()})
        materiais.movimentar(admin, local2, {'material_id': det.id, 'quantidade': '4'},
                             'entrada')
        # Fase 9B: o cliente do local (Grupo GL), ainda sem a segunda etapa.
        emp = servico.salvar_empresa(None, {'nome': 'Trino Serviços'}, admin)
        gl = servico.salvar_contratante(None, {'nome': 'Grupo GL', 'empresa_id': emp.id}, admin)
        servico.vincular_local(local, {'contratante_id': gl.id,
                                       'estado_id': Estado.query.filter_by(sigla='BA').one().id},
                               admin)
        # Novo contrato: o gerente responsável pelo Grupo GL.
        ger = User(name='Gustavo Gerente', email='gerente@e2e.test', role='gerente')
        ger.set_password(SENHA)
        db.session.add(ger)
        db.session.flush()
        gl.gerente_id = ger.id
        cli = User(name='Cláudia do Cliente', email='cliente@e2e.test', role='cliente',
                   cliente_id=gl.id)
        cli.set_password(SENHA)
        db.session.add(cli)
        # Troca de área (27/10/2026): o Tito, no "GL Armazém 3", tem a
        # recepção daqui a duas horas (para adiantar) e a sala de reunião,
        # que é de uma rota de outro dia (fora da rota hoje, com escopo).
        local3 = Client(name='GL Armazém 3', cost_center='GL-03', is_active=True)
        db.session.add(local3)
        tito = User(name='Tito Técnico', email='tito@e2e.test', role='encarregado')
        tito.set_password(SENHA)
        db.session.add(tito)
        db.session.flush()
        tito.clients = [local3]
        setor3 = servico.salvar_setor(local3, None, {'nome': 'Operação'}, admin)
        amb3 = servico.salvar_ambiente(local3, None, {'nome': 'Administrativo',
                                                      'setor_id': setor3.id}, admin)
        recepcao = PontoInspecao(ambiente_id=amb3.id, client_id=local3.id, nome='Recepção',
                                 codigo_qr=QR_RECEPCAO)
        sala = PontoInspecao(ambiente_id=amb3.id, client_id=local3.id, nome='Sala de reunião',
                             codigo_qr=QR_SALA)
        db.session.add_all([recepcao, sala])
        db.session.flush()
        mr = rotas.criar_modelo(local3.id, {'nome': 'Limpeza da recepção'}, admin)
        rotas.publicar(mr, rotas.normalizar_itens([
            {'texto': 'Balcão limpo?', 'tipo': 'sim_nao', 'obrigatorio': True}]), {}, admin)
        ms = rotas.criar_modelo(local3.id, {'nome': 'Limpeza da sala'}, admin)
        rotas.publicar(ms, rotas.normalizar_itens([
            {'texto': 'Mesa limpa?', 'tipo': 'sim_nao', 'obrigatorio': True}]), {}, admin)
        daqui_a_2h = min(tempo.agora() + timedelta(hours=2),
                         tempo.agora().replace(hour=23, minute=50))
        rota3 = rotas.salvar_rota(local3, None, {
            'nome': 'Rota do administrativo', 'turno': '1º Turno', 'hora_inicio': '00:00',
            'hora_fim': '23:59', 'tolerancia_min': '15', 'dias_semana': '1234567'})
        rotas.salvar_item(rota3, None, {'ponto_id': recepcao.id, 'modelo_id': mr.id,
                                        'horarios': daqui_a_2h.strftime('%H:%M')})
        rotas.salvar_escala(rota3, {'user_id': tito.id, 'dias_semana': '1234567',
                                    'data_inicio': tempo.hoje().isoformat()})
        outro_dia = str((tempo.hoje().isoweekday() + 2) % 7 + 1)
        rota4 = rotas.salvar_rota(local3, None, {
            'nome': 'Rota da sala', 'turno': '1º Turno', 'hora_inicio': '00:00',
            'hora_fim': '23:59', 'tolerancia_min': '15', 'dias_semana': outro_dia})
        rotas.salvar_item(rota4, None, {'ponto_id': sala.id, 'modelo_id': ms.id,
                                        'horarios': '10:00'})
        db.session.commit()
    return app


if __name__ == '__main__':
    porta, arquivo = int(sys.argv[1]), sys.argv[2]
    montar(arquivo, semear='--sem-semear' not in sys.argv).run(host='127.0.0.1', port=porta, use_reloader=False)
