// O nome canônico de um lugar: os MESMOS casos que `tests/test_nomes.py` roda
// no servidor (`nomes.casos.json`).
import { describe, expect, it } from 'vitest';
import casos from './nomes.casos.json';
import { chave, juntar, mesmoNome, segmentos, semRepetir } from './nomes';
import { SEM_DADOS, ouSemDados, palavra, plural } from './textos';

describe('nomes: a regra é a mesma do servidor', () => {
  it.each(casos.juntar)('juntar: $caso', (c) => {
    expect(juntar(...(c.partes as (string | null)[]))).toBe(c.esperado);
  });

  it.each(casos.sem_repetir)('semRepetir: $caso', (c) => {
    expect(semRepetir(c.titulo, ...c.partes)).toBe(c.esperado);
  });

  it.each(casos.mesmo_nome)('mesmoNome: $a = $b', (c) => {
    expect(mesmoNome(c.a, c.b)).toBe(c.esperado);
  });

  it('compara sem ligar para caixa, acento, espaço e pontuação', () => {
    expect(chave('  Recepção — 2º  Andar ')).toBe('recepcao 2º andar');
    expect(chave(null)).toBe('');
  });

  it('o separador nunca sai colado nem sobrando', () => {
    expect(juntar('Copa·Pia', 'Mesa')).toBe('Copa · Pia · Mesa');
    expect(segmentos('', undefined, false, 'Copa')).toEqual(['Copa']);
  });
});

describe('textos: plural e ausência de dado', () => {
  it('escreve a contagem no número certo', () => {
    expect(plural(1, 'aviso', 'avisos')).toBe('1 aviso');
    expect(plural(3, 'aviso', 'avisos')).toBe('3 avisos');
    expect(plural(0, 'aviso', 'avisos')).toBe('0 avisos');
    expect(plural(0, 'aviso', 'avisos', 'nenhum aviso')).toBe('nenhum aviso');
    expect(palavra(1, 'operação', 'operações')).toBe('operação');
    expect(palavra(2, 'operação', 'operações')).toBe('operações');
  });

  it('ausência é "Sem dados"; zero medido aparece', () => {
    expect(SEM_DADOS).toBe('Sem dados');
    expect(ouSemDados(null)).toBe('Sem dados');
    expect(ouSemDados(undefined)).toBe('Sem dados');
    expect(ouSemDados('—')).toBe('Sem dados');
    expect(ouSemDados(0)).toBe('0');
    expect(ouSemDados('0,0', ' h')).toBe('0,0 h');
  });
});
