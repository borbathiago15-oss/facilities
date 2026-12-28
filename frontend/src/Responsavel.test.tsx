import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { LinhasDoAcompanhamento, PrevisaoDoItem, Responsavel, type Acompanhamento } from './Responsavel';

const daRota = { id: 7, nome: 'Ana Souza', papel: 'rota', regra: 'na rota hoje', rotulo: 'Ana Souza (na rota hoje)', atribuido: true, motivo: null, acao: null };
const ninguem = {
  id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
  motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela',
  acao: 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).',
};
const comPrazo = { quando: '2026-12-27T17:00:00', texto: 'hoje às 14:00', tem: true, vencida: false, motivo: null, acao: null };
const semPrazo = { quando: null, texto: 'Sem previsão', tem: false, vencida: false, motivo: 'não há prazo definido para este item', acao: 'Defina o prazo de atendimento do cliente.' };

describe('responsável, previsão e próximo passo', () => {
  it('mostra quem resolve e por que é essa pessoa', () => {
    render(<Responsavel quem={daRota} />);
    expect(screen.getByTestId('responsavel').textContent).toBe('Ana Souza (na rota hoje)');
  });

  it('sem responsável, o alerta traz o motivo e o que fazer', () => {
    render(<Responsavel quem={ninguem} />);
    const alerta = screen.getByTestId('responsavel-nao-atribuido');
    expect(alerta.textContent).toContain('Não atribuído');
    expect(alerta.textContent).toContain('Motivo: não há ninguém escalado na rota');
    expect(alerta.textContent).toContain('Escale alguém na rota');
  });

  it('item no nome da gestão: mostra quem resolve e quem acompanha', () => {
    const { unmount } = render(<Responsavel quem={{ ...daRota, acompanha: { id: 3, nome: 'Gil Gerente', perfil: 'Gerente' } }} />);
    expect(screen.getByTestId('responsavel').textContent).toBe('Ana Souza (na rota hoje)Acompanha: Gil Gerente (Gerente)');
    unmount();
    render(<Responsavel quem={{ ...ninguem, acompanha: { id: 3, nome: 'Gil Gerente', perfil: 'Gerente' } }} />);
    expect(screen.getByTestId('responsavel-nao-atribuido').textContent).toContain('Está com a gestão: Gil Gerente (Gerente)');
  });

  it('previsão vencida avisa; sem previsão diz o motivo e a ação', () => {
    const { unmount } = render(<PrevisaoDoItem previsao={{ ...comPrazo, texto: 'ontem às 09:30', vencida: true }} />);
    expect(screen.getByTestId('previsao').textContent).toBe('ontem às 09:30 (vencida)');
    unmount();
    render(<PrevisaoDoItem previsao={semPrazo} />);
    expect(screen.getByTestId('sem-previsao').textContent).toContain('Sem previsão');
    expect(screen.getByTestId('sem-previsao').textContent).toContain('Defina o prazo de atendimento do cliente.');
  });

  it('as três linhas aparecem sempre, nenhuma em branco', () => {
    const dados: Acompanhamento = { responsavel: ninguem, previsao: semPrazo, proximo_passo: 'Atribuir um responsável: Escale alguém na rota.' };
    render(<LinhasDoAcompanhamento dados={dados} />);
    const bloco = screen.getByTestId('acompanhamento');
    expect(bloco.textContent).toContain('Responsável');
    expect(bloco.textContent).toContain('Previsão');
    expect(bloco.textContent).toContain('Próximo passo');
    expect(screen.getByTestId('proximo-passo').textContent).toBe('Atribuir um responsável: Escale alguém na rota.');
  });
});
