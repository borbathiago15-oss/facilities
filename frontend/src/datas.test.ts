import { describe, expect, it } from 'vitest';
import { dataBr, diaDe, diaRelativo, eHoje, hojeEmBrasilia } from './datas';

// 28/12/2026 01:30 UTC = 27/12/2026 22:30 em Brasília.
const AGORA = new Date('2026-12-28T01:30:00Z');

describe('datas relativas (a mesma regra de facilities/tempo.py)', () => {
  it('o hoje é o de Brasília, não o de UTC nem o do aparelho', () => {
    expect(hojeEmBrasilia(AGORA)).toBe('2026-12-27');
    expect(diaDe('2026-12-28T01:30:00Z')).toBe('2026-12-27');
    expect(diaDe('2026-12-27')).toBe('2026-12-27');
  });

  it('só é "hoje" o que é de hoje', () => {
    expect(diaRelativo('2026-12-27', AGORA)).toBe('hoje');
    expect(diaRelativo('2026-12-26', AGORA)).toBe('ontem');
    expect(diaRelativo('2026-12-28', AGORA)).toBe('amanhã');
    expect(diaRelativo('2026-12-20', AGORA)).toBe('20/12/2026');
    expect(diaRelativo('2027-01-02', AGORA)).toBe('02/01/2027');
    expect(diaRelativo('2026-12-28T02:00:00Z', AGORA)).toBe('hoje');
    expect(diaRelativo('2026-12-28T03:00:00Z', AGORA)).toBe('amanhã');
    expect(diaRelativo(null, AGORA)).toBe('');
    expect(diaRelativo('lixo', AGORA)).toBe('');
  });

  it('eHoje e dataBr', () => {
    expect(eHoje('2026-12-27', AGORA)).toBe(true);
    expect(eHoje('2026-12-28', AGORA)).toBe(false);
    expect(eHoje(undefined, AGORA)).toBe(false);
    expect(dataBr('2026-12-27')).toBe('27/12/2026');
  });
});
