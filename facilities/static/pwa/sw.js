// Service worker do app instalável.
//
// Fase 1: quando a navegação não chega ao servidor, mostra a página "Sem
// conexão" em vez do erro do navegador.
//
// Fase 3: algumas telas funcionam SEM internet — o início, o turno e o
// leitor do aplicativo de campo e a nova passagem de turno. Para isso, e só
// para isso, este arquivo guarda uma cópia delas no aparelho a cada abertura
// com conexão. Tudo o mais continua sem cópia: as outras páginas trazem dado
// de cliente, folha e financeiro, e o celular do galpão é compartilhado.
//
// As telas são as de React (/novo/app…, /novo/passagem-de-turno/turno): a
// cópia é da casca e dos dados que elas buscam (/api/v1/eu, /api/v1/campo/…
// e /api/v1/passagem/turno), no mesmo cache, e cada dado só para a tela que
// o usa. As do campo têm idade máxima; a passagem, não.
//
// Os endereços antigos dessas telas (/app/, /app/turno, /app/ler-qr,
// /passagem-de-turno/turno) não têm mais tela (Fase 6b.2): o servidor só os
// leva às novas. Sem sinal, quem leva é este arquivo — o aplicativo
// instalado antes da troca (e o favorito) continua abrindo.
//
// As cópias guardadas moram num cache à parte (TELAS) e são APAGADAS ao sair
// do sistema e ao abrir a tela de login (static/js/fila-offline.js e
// app-instalavel.js) — quem pega o aparelho depois não abre a tela de quem
// saiu. O que a pessoa escreveu sem sinal não mora aqui: fica na fila do
// aparelho (IndexedDB), é de quem escreveu e só sobe com essa pessoa logada.
//
// CSS, JS, fontes e ícones (/static/) passam a ter cópia também, porque a tela
// guardada precisa deles para abrir sem rede. São públicos e não têm dado de
// ninguém. Com rede, vêm sempre da rede (um deploy aparece na hora); a
// cópia só é usada quando não há conexão.
//
// Trocar VERSAO força o navegador a instalar a versão nova e apagar a antiga.
// v4: identidade nova — ícone e página "Sem conexão" guardados de novo.
// v6: cópia por TELA (a mais recente), com idade máxima e tempo-limite de rede.
// v8: as telas novas do campo (React, /novo/app…) e os dados delas.
// v9: a nova passagem de turno em React (/novo/passagem-de-turno/turno).
// v10: a estreia das telas novas (Fase 6b.1) — sem sinal, o endereço antigo
//      (o do aplicativo instalado) abre a cópia da tela nova quando ela é a
//      mais recente das duas.
// v11: a saída das telas antigas (Fase 6b.2) — só as telas novas têm cópia;
//      as cópias das antigas (e os scripts delas) saem do aparelho, e o
//      endereço antigo, sem sinal, leva sempre à cópia da nova.
// v12: celular compartilhado — "Quem está operando" (/novo/app/operador) e a
//      lista de nomes dela também abrem sem sinal (a troca de turno no galpão).
const VERSAO = 'facilities-app-v12';
const TELAS = 'trino-telas';
const ESTATICOS = 'trino-estaticos-v3';
const OFFLINE = '/static/pwa/offline.html';
const GUARDAR = [OFFLINE, '/static/pwa/icone-192.png'];
// As únicas telas que ganham cópia no aparelho.
// A página é só a casca; o que ela mostra vem dos DADOS_SEM_INTERNET abaixo.
const TELAS_SEM_INTERNET = [
  /^\/novo\/app\/?$/,                    // início do aplicativo de campo
  /^\/novo\/app\/ler-qr\/?$/,            // leitor de QR (não tem dado de ninguém)
  /^\/novo\/app\/turno\/?$/,             // meu turno: tarefas e checklists do dia
  /^\/novo\/app\/operador\/?$/,          // quem está operando o celular compartilhado
  /^\/novo\/passagem-de-turno\/turno\/?$/,   // nova passagem de turno
];
// Os endereços antigos dessas telas: no servidor, só redirecionam para a
// nova (o mesmo caminho abaixo de /novo).
const ENDERECOS_ANTIGOS = [
  /^\/app\/?$/,
  /^\/app\/ler-qr\/?$/,
  /^\/app\/turno\/?$/,
  /^\/passagem-de-turno\/turno\/?$/,
];
// Os scripts das telas antigas, que saíram do sistema: a cópia deles sai do
// aparelho quando esta versão entra.
const ESTATICOS_ANTIGOS = /^\/static\/js\/(chamados_novo|diario_config|diario_dashboard|diario_operacional|diario_ver_turno|leitor-qr|novo-contrato|posicao-local|rotas-turno|tsel)\.js$/;
// Os dados que essas telas buscam (GET). Ganham cópia no mesmo cache das
// telas (TELAS: apagado ao sair e na tela de login), e SÓ quando quem pede é
// uma dessas telas: a mesma chamada vinda de outra tela (a da gestão, por
// exemplo) passa direto, sem cópia.
const DADOS_SEM_INTERNET = [
  /^\/api\/v1\/eu$/,                     // quem está logado (nome, menu)
  /^\/api\/v1\/campo\/(inicio|turno|links|operadores)$/,
  /^\/api\/v1\/passagem\/turno$/,       // a nova passagem (Fase 2a)
];
const TELAS_NOVAS_DO_CAMPO = /^\/novo\/app(\/turno|\/ler-qr|\/operador)?\/?$/;
const TELA_NOVA_DA_PASSAGEM = /^\/novo\/passagem-de-turno\/turno\/?$/;
// Que dado cada tela nova pode ter guardado: o /eu (todas), os do campo (só
// as telas do campo) e o da passagem (só a nova passagem).
function podeGuardar(tela, dado) {
  if (/^\/api\/v1\/eu$/.test(dado)) {
    return TELAS_NOVAS_DO_CAMPO.test(tela) || TELA_NOVA_DA_PASSAGEM.test(tela);
  }
  if (/^\/api\/v1\/campo\//.test(dado)) return TELAS_NOVAS_DO_CAMPO.test(tela);
  if (/^\/api\/v1\/passagem\//.test(dado)) return TELA_NOVA_DA_PASSAGEM.test(tela);
  return false;
}

self.addEventListener('install', (evento) => {
  evento.waitUntil(
    caches.open(VERSAO).then((cache) => cache.addAll(GUARDAR)).then(() => self.skipWaiting()),
  );
});

// Apaga de um cache o que ``sai`` diz que sai (pelo caminho).
function limpar(nome, sai) {
  return caches.open(nome)
    .then((cache) => cache.keys()
      .then((pedidos) => Promise.all(pedidos
        .filter((p) => sai(new URL(p.url).pathname))
        .map((p) => cache.delete(p)))))
    .catch(() => {});
}

self.addEventListener('activate', (evento) => {
  const manter = [VERSAO, TELAS, ESTATICOS];
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => !manter.includes(n)).map((n) => caches.delete(n))))
      // Fase 6b.2: as cópias das telas antigas e dos scripts delas. O resto
      // do cache fica: as telas novas abrem sem sinal logo depois da troca.
      .then(() => limpar(TELAS, (caminho) => ENDERECOS_ANTIGOS.some((re) => re.test(caminho))))
      .then(() => limpar(ESTATICOS, (caminho) => ESTATICOS_ANTIGOS.test(caminho)))
      .then(() => self.clients.claim()),
  );
});

// A página pede para apagar as telas guardadas (ao sair do sistema).
self.addEventListener('message', (evento) => {
  if (evento.data && evento.data.tipo === 'apagar-telas') {
    evento.waitUntil(caches.delete(TELAS));
  }
});

function eTelaSemInternet(url) {
  return url.origin === self.location.origin
    && TELAS_SEM_INTERNET.some((re) => re.test(url.pathname));
}

function eEnderecoAntigo(url) {
  return url.origin === self.location.origin
    && ENDERECOS_ANTIGOS.some((re) => re.test(url.pathname));
}

// Rede primeiro; com resposta boa, guarda a cópia. Sem rede, a cópia; sem
// cópia, a página "Sem conexão". Só guarda 200 de verdade da própria tela —
// nunca o login para onde uma sessão vencida redirecionaria.
//
// A cópia é UMA por tela (o caminho, sem o ?ponto=…): é sempre a da última
// vez que a tela abriu com rede — antes valia qualquer cópia antiga com outro
// endereço, até de dias atrás. As telas do turno não usam cópia com mais de
// IDADE_MAXIMA (a lista de ontem enganaria quem está no posto). Sinal fraco
// não prende a tela: depois de ESPERA_DA_REDE, vale a cópia.
const IDADE_MAXIMA_MS = 20 * 60 * 60 * 1000;
const ESPERA_DA_REDE_MS = 8000;
const COM_IDADE_MAXIMA = [/^\/novo\/app\/?$/, /^\/novo\/app\/turno\/?$/,
  /^\/api\/v1\/campo\/(inicio|turno)$/];

function chaveDaTela(url) {
  return url.origin + url.pathname;
}

function guardadaEm(copia) {
  return Number(copia.headers.get('x-guardada-em') || 0);
}

// O endereço antigo de uma tela (o do aplicativo instalado antes da Fase
// 6b.2, um favorito): o servidor o leva à tela nova, no mesmo caminho abaixo
// de /novo. Sem sinal, esta função faz o mesmo quando a tela nova tem cópia
// no aparelho — com a mesma busca; quem decide se a cópia ainda vale (a
// idade) é a própria tela nova, ao abrir. Devolve a resposta que leva à
// nova, ou nada.
async function paraACopiaDaNova(url, cache) {
  const nova = '/novo' + url.pathname.replace(/\/$/, '');
  for (const caminho of [nova, nova + '/']) {
    if (await cache.match(url.origin + caminho)) {
      return Response.redirect(url.origin + caminho + url.search, 302);
    }
  }
  return null;
}

function comLimite(promessa, ms) {
  return new Promise((ok, erro) => {
    const t = setTimeout(() => erro(new Error('rede lenta')), ms);
    promessa.then((r) => { clearTimeout(t); ok(r); }, (e) => { clearTimeout(t); erro(e); });
  });
}

// ``semCopia``: o que responder sem rede e sem cópia boa — a página "Sem
// conexão" para as telas; para os dados, a falha de rede de sempre (a tela
// mostra "Sem conexão com o servidor").
const PAGINA_SEM_CONEXAO = () => caches.match(OFFLINE, { cacheName: VERSAO });

async function telaSemInternet(pedido, semCopia = PAGINA_SEM_CONEXAO) {
  const url = new URL(pedido.url);
  const rede = fetch(pedido);
  try {
    const resposta = await comLimite(rede, ESPERA_DA_REDE_MS);
    if (resposta.ok && !resposta.redirected && resposta.type === 'basic') {
      const corpo = await resposta.clone().blob();
      const cabecalhos = new Headers(resposta.headers);
      cabecalhos.set('x-guardada-em', String(Date.now()));
      const cache = await caches.open(TELAS);
      await cache.put(chaveDaTela(url), new Response(corpo, {
        status: resposta.status, statusText: resposta.statusText, headers: cabecalhos }));
    }
    return resposta;
  } catch (e) {
    const cache = await caches.open(TELAS);
    const guardada = await cache.match(chaveDaTela(url));
    const idade = guardada ? Date.now() - guardadaEm(guardada) : 0;
    const velha = COM_IDADE_MAXIMA.some((re) => re.test(url.pathname)) && idade > IDADE_MAXIMA_MS;
    if (guardada && !velha) return guardada;
    // Rede só lenta (não caída) e sem cópia boa: espera a rede mesmo.
    try { return await rede; } catch (e2) { return semCopia(); }
  }
}

// Com rede, o servidor redireciona (a resposta passa como veio). Sem rede
// (ou com a rede presa), a cópia da tela nova, se houver.
async function enderecoAntigo(pedido) {
  const url = new URL(pedido.url);
  const rede = fetch(pedido);
  try {
    return await comLimite(rede, ESPERA_DA_REDE_MS);
  } catch (e) {
    const nova = await paraACopiaDaNova(url, await caches.open(TELAS));
    if (nova) return nova;
    try { return await rede; } catch (e2) { return PAGINA_SEM_CONEXAO(); }
  }
}

function eDadoSemInternet(url) {
  return DADOS_SEM_INTERNET.some((re) => re.test(url.pathname));
}

// Um dado dessas telas: com cópia só se quem pede é a tela que usa aquele
// dado (``podeGuardar``); qualquer outra tela recebe a rede, como sempre.
async function dadoSemInternet(evento) {
  const cliente = evento.clientId ? await self.clients.get(evento.clientId) : null;
  const daTela = cliente && podeGuardar(new URL(cliente.url).pathname,
    new URL(evento.request.url).pathname);
  if (!daTela) return fetch(evento.request);
  return telaSemInternet(evento.request, () => Response.error());
}

// Rede primeiro (o cache HTTP do navegador continua valendo, então é rápido
// e um deploy aparece na hora); a cópia só entra quando não há rede.
async function estatico(pedido) {
  const cache = await caches.open(ESTATICOS);
  try {
    const resposta = await fetch(pedido);
    if (resposta.ok && resposta.type === 'basic') {
      await cache.put(pedido, resposta.clone());
    }
    return resposta;
  } catch (e) {
    const guardado = await cache.match(pedido);
    if (guardado) return guardado;
    throw e;
  }
}

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  if (pedido.method !== 'GET') return;          // envios são da página e da fila
  const url = new URL(pedido.url);
  if (url.origin !== self.location.origin) return;
  // Os arquivos da própria página "Sem conexão" saem do aparelho.
  if (GUARDAR.includes(url.pathname)) {
    evento.respondWith(
      caches.match(pedido, { cacheName: VERSAO }).then((guardado) => guardado || fetch(pedido)),
    );
    return;
  }
  if (pedido.mode === 'navigate') {
    if (eTelaSemInternet(url)) {
      evento.respondWith(telaSemInternet(pedido));
      return;
    }
    if (eEnderecoAntigo(url)) {
      evento.respondWith(enderecoAntigo(pedido));
      return;
    }
    evento.respondWith(
      fetch(pedido).catch(() => caches.match(OFFLINE, { cacheName: VERSAO })),
    );
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    evento.respondWith(estatico(pedido));
    return;
  }
  if (eDadoSemInternet(url)) {
    evento.respondWith(dadoSemInternet(evento));
  }
  // Chamadas de API e o resto: do navegador, como sempre foi.
});

// ── Avisos no celular (Web Push, Fase 4B) ──────────────────────────────
// O servidor manda {titulo, texto, link, marca}. A "marca" faz o aviso novo
// da mesma coisa substituir o anterior em vez de empilhar.
self.addEventListener('push', (evento) => {
  let d = {};
  try { d = evento.data ? evento.data.json() : {}; } catch (e) { d = {}; }
  const titulo = d.titulo || 'Trino Facilities';
  evento.waitUntil(self.registration.showNotification(titulo, {
    body: d.texto || '',
    tag: d.marca || undefined,
    renotify: !!d.marca,
    icon: '/static/pwa/icone-192.png',
    badge: '/static/pwa/icone-192.png',
    data: { link: d.link || '/novo/app' },
  }));
});

// Tocar no aviso abre (ou traz para a frente) o aplicativo no link do aviso.
// Só caminho interno: um link que não começa com "/" vira o início do app.
self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  let link = (evento.notification.data && evento.notification.data.link) || '/novo/app';
  if (typeof link !== 'string' || !link.startsWith('/') || link.startsWith('//')) link = '/novo/app';
  evento.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    .then((janelas) => {
      for (const j of janelas) {
        if (new URL(j.url).origin === self.location.origin && 'focus' in j) {
          return j.navigate(link).then((w) => (w || j).focus());
        }
      }
      return self.clients.openWindow(link);
    }));
});
