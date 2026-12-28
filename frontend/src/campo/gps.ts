// A localização do celular na chegada e na confirmação de presença (teste de
// persona, 27/12/2026). A regra do dono, a mesma do servidor de rotas:
//
// * ABRIR a tela, o link do aviso ou ler o QR não registra nada: só o toque
//   em "Confirmar" registra;
// * e só com a localização VÁLIDA (o celular respondeu, com erro de até
//   PRECISAO_MAXIMA_M) a chegada ou a presença é dada como localizada;
// * sem localização — negada, desligada, sem resposta ou imprecisa — a tela
//   mostra o MOTIVO e o que fazer; nunca escreve "localizado".
//
// Não há rastreio: a posição é lida só no instante do toque.

export type Gps = { lat?: number; lng?: number; precisao?: number; erro?: string };

/** O erro que o celular informa conta a favor da pessoa só até aqui (o mesmo
 *  número de `rotas/gps.py`, FOLGA_MAX_M): acima disto, a posição não diz se
 *  a pessoa está na operação. */
export const PRECISAO_MAXIMA_M = 500;

/** A posição do celular AGORA. Nunca trava a tela: sem resposta em 10 s,
 *  sem permissão ou sem GPS, devolve o motivo em `erro`. */
export function obterGps(): Promise<Gps> {
  if (typeof navigator === 'undefined' || !navigator.geolocation) return Promise.resolve({ erro: 'indisponivel' });
  return new Promise((ok) => {
    let feito = false;
    const limite = setTimeout(() => { if (!feito) { feito = true; ok({ erro: 'sem_resposta' }); } }, 10000);
    navigator.geolocation.getCurrentPosition((pos) => {
      if (feito) return;
      feito = true; clearTimeout(limite);
      ok({ lat: pos.coords.latitude, lng: pos.coords.longitude, precisao: Math.round(pos.coords.accuracy || 0) });
    }, (e) => {
      if (feito) return;
      feito = true; clearTimeout(limite);
      ok({ erro: e && e.code === 1 ? 'negado' : 'indisponivel' });
    }, { enableHighAccuracy: true, timeout: 9000, maximumAge: 60000 });
  });
}

/** A leitura serve para dizer ONDE a pessoa está? Tem latitude e longitude
 *  de verdade e o erro informado não passa de PRECISAO_MAXIMA_M. */
export function gpsValido(g: Gps | null | undefined): boolean {
  if (!g || g.erro) return false;
  if (typeof g.lat !== 'number' || typeof g.lng !== 'number') return false;
  if (!Number.isFinite(g.lat) || !Number.isFinite(g.lng)) return false;
  if (Math.abs(g.lat) > 90 || Math.abs(g.lng) > 180) return false;
  return !(typeof g.precisao === 'number' && g.precisao > PRECISAO_MAXIMA_M);
}

/** Por que não há localização válida, e o que a pessoa faz agora — para a
 *  tela dizer as duas coisas. Com a leitura válida, devolve null. */
export function semLocalizacao(g: Gps | null | undefined): { motivo: string; acao: string } | null {
  if (gpsValido(g)) return null;
  const erro = g?.erro;
  if (erro === 'negado') {
    return {
      motivo: 'O celular não deixou o aplicativo ver a localização (a permissão está negada).',
      acao: 'Abra as configurações do navegador ou do aplicativo, permita a localização para este site e toque em “Tentar de novo”.',
    };
  }
  if (erro === 'sem_resposta') {
    return {
      motivo: 'O celular não respondeu com a localização a tempo.',
      acao: 'Vá para perto de uma porta, janela ou área aberta, confira se a localização (GPS) está ligada e toque em “Tentar de novo”.',
    };
  }
  if (!erro && g && typeof g.precisao === 'number' && g.precisao > PRECISAO_MAXIMA_M) {
    return {
      motivo: `A localização do celular está imprecisa (erro de cerca de ${g.precisao} m).`,
      acao: 'Vá para perto de uma porta, janela ou área aberta, espere alguns segundos e toque em “Tentar de novo”.',
    };
  }
  return {
    motivo: 'O celular não informou a localização (o GPS está desligado ou não existe neste aparelho).',
    acao: 'Ligue a localização (GPS) do celular e toque em “Tentar de novo”.',
  };
}

/** O que vai ao servidor quando NÃO há localização válida: só o motivo —
 *  nunca uma coordenada imprecisa passando por posição. */
export function gpsSemLocalizacao(g: Gps | null | undefined): Gps {
  if (g && !g.erro && typeof g.precisao === 'number' && g.precisao > PRECISAO_MAXIMA_M) {
    return { erro: 'impreciso', precisao: g.precisao };
  }
  return { erro: g?.erro || 'indisponivel' };
}
