import { describe, expect, it } from 'vitest';
import { inicioDoOperador } from './inicioOperador';
import type { Operador } from './operador';
import type { InicioDoCampo } from './tipos';

const posto = {
  onde: 'GL › Armazém 1',
  endereco: { tem: true, texto: 'Rua das Docas, 10', acao: null },
  supervisor: { tem: true, nomes: ['Sara'], texto: 'Sara', motivo: null, acao: null },
};

const DADOS: InicioDoCampo = {
  hoje: '31/10/2026', data: '2026-10-31', tem_locais: true, material: null, equipe: null, visitas: null,
  tarefas: [], pendencias: [], chamados: [], passagem: null, meu_dia: null,
  links: { ler_qr: '/novo/app/ler-qr', site: '/', instalar: '/app/instalar', passagem: null, chamados: null },
  ocorrencias: [
    { id: 1, local: 'Armazém 1', ambiente: 'A', titulo: 't', ponto: 'P', hora: '10:00', texto: '', sua: true,
      url: '/x', responsavel_id: 50 },
  ],
  turno: [
    // A conta do aparelho já chegou e vê 9 tarefas; quem assumiu, não.
    { local_id: 1, local: 'Armazém 1', situacao: 'chegou', entrada: 'Portaria', chegou_as: '05:50',
      chegou_dia: '2026-10-31', tarefas: 9, abertas: 4, url: '/novo/app/turno?local=1',
      url_turno: '/novo/app/turno?local=1', posto,
      por_rota: { 11: { total: 3, abertas: 2, de_ontem: 0 }, 12: { total: 6, abertas: 2, de_ontem: 0 } },
      chegadas_operadores: { f5: { hora: '14:02', dia: '2026-10-31' } } },
    { local_id: 2, local: 'Armazém 2', situacao: 'sem_entrada', entrada: null, chegou_as: null, tarefas: 1,
      abertas: 1, url: '/novo/app/turno?local=2' },
  ],
};

const op = (x: Partial<Operador> = {}): Operador => ({
  id: 3, local_id: 1, local: 'Armazém 1', chave: 'f4', nome: 'Joana Prado', user_id: null, funcionario_id: 4,
  rota_id: 11, rota: 'Limpeza', turno: '2º Turno', inicio: '14:00', fim: '22:00', em: '2026-10-31T17:00:00Z', ...x,
});

describe('o início de quem assumiu o celular', () => {
  it('sem ninguém escolhido (ou operação fora da cópia), a tela é a da conta', () => {
    expect(inicioDoOperador(DADOS, null, '2026-10-31').dados).toBe(DADOS);
    expect(inicioDoOperador(DADOS, op({ local_id: 99 }), '2026-10-31').dados).toBe(DADOS);
  });

  it('conta só a rota dele e não herda a chegada de outro', () => {
    const { dados, ocultas } = inicioDoOperador(DADOS, op(), '2026-10-31');
    expect(ocultas).toBe(1);
    expect(dados.turno).toHaveLength(1);
    expect(dados.turno[0]).toMatchObject({ tarefas: 3, abertas: 2, situacao: 'sem_chegada', chegou_as: null,
                                           url: '/novo/app/ler-qr' });
    expect(dados.ocorrencias[0].sua).toBe(false);
    expect(dados.meu_dia?.operacoes[0].horarios[0]).toMatchObject({ rotulo: 'Limpeza', turno: '2º Turno',
                                                                  inicio: '14:00', fim: '22:00' });
    expect(dados.meu_dia?.operacoes[0].endereco.texto).toBe('Rua das Docas, 10');
  });

  it('quem já chegou vê a chegada dele', () => {
    const { dados } = inicioDoOperador(DADOS, op({ chave: 'f5', rota_id: 12 }), '2026-10-31');
    expect(dados.turno[0]).toMatchObject({ tarefas: 6, situacao: 'chegou', chegou_as: '14:02',
                                           url: '/novo/app/turno?local=1' });
  });

  it('rota sem tarefa não empresta a contagem das outras', () => {
    const { dados } = inicioDoOperador(DADOS, op({ rota_id: 77 }), '2026-10-31');
    expect(dados.turno[0]).toMatchObject({ tarefas: 0, abertas: 0 });
  });
});
