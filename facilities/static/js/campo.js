// Aplicativo de campo: o aviso "Sem sinal", o pedido de presença e o botão
// de avisos no celular.
//
// Sem sinal o aplicativo continua funcionando: a passagem e o turno abrem da
// cópia guardada e o que a pessoa lança fica na fila do aparelho
// (fila-offline.js), que sobe sozinha quando o sinal volta.
(function () {
  var selo = document.getElementById('fc-app-rede');
  if (selo) {
    var atualizar = function () { selo.hidden = navigator.onLine !== false; };
    window.addEventListener('online', atualizar);
    window.addEventListener('offline', atualizar);
    atualizar();
  }

  // ── Presença (D48): pergunta ao servidor a cada minuto com a tela à vista.
  // O aviso no celular também chega, mas quem está com o app aberto vê aqui.
  //
  // A regra da confirmação (27/12/2026, a mesma da tela em React,
  // frontend/src/campo/gps.ts): abrir a tela não confirma nada; só o toque em
  // "Confirmar presença" confirma, e só com a localização VÁLIDA do celular
  // naquele instante. Sem localização, a faixa diz o motivo e o que fazer, e
  // nada é enviado como confirmado.
  var PRECISAO_MAXIMA_M = 500;
  function obterGps() {
    return new Promise(function (ok) {
      if (!navigator.geolocation) { ok({erro: 'indisponivel'}); return; }
      var feito = false;
      var limite = setTimeout(function () { if (!feito) { feito = true; ok({erro: 'sem_resposta'}); } }, 10000);
      navigator.geolocation.getCurrentPosition(function (pos) {
        if (feito) return;
        feito = true; clearTimeout(limite);
        ok({lat: pos.coords.latitude, lng: pos.coords.longitude,
            precisao: Math.round(pos.coords.accuracy || 0)});
      }, function (e) {
        if (feito) return;
        feito = true; clearTimeout(limite);
        ok({erro: e && e.code === 1 ? 'negado' : 'indisponivel'});
      }, {enableHighAccuracy: true, timeout: 9000, maximumAge: 60000});
    });
  }
  // Por que não há localização válida, e o que fazer; com ela, null.
  function semLocalizacao(g) {
    if (g && !g.erro && typeof g.lat === 'number' && typeof g.lng === 'number') {
      if (!(g.precisao > PRECISAO_MAXIMA_M)) return null;
      return 'A localização do celular está imprecisa (erro de cerca de ' + g.precisao + ' m). ' +
        'Vá para perto de uma porta, janela ou área aberta e toque em "Tentar de novo".';
    }
    if (g && g.erro === 'negado') {
      return 'O celular não deixou o aplicativo ver a localização. Permita a localização para ' +
        'este site nas configurações e toque em "Tentar de novo".';
    }
    if (g && g.erro === 'sem_resposta') {
      return 'O celular não respondeu com a localização a tempo. Vá para perto de uma porta, ' +
        'janela ou área aberta e toque em "Tentar de novo".';
    }
    return 'O celular não informou a localização. Ligue a localização (GPS) e toque em "Tentar de novo".';
  }
  var faixa = document.getElementById('fc-presenca');
  function perguntar() {
    if (!faixa || document.hidden || navigator.onLine === false) return;
    fetch('/app/api/presenca', {credentials: 'same-origin'})
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (x) { mostrar(x && x.pedido); })
      .catch(function () {});
  }
  function mostrar(p) {
    while (faixa.firstChild) faixa.removeChild(faixa.firstChild);
    faixa.hidden = !p;
    if (!p) return;
    var texto = document.createElement('div');
    texto.className = 'fw-semibold mb-2';
    var pedido = 'Confirme que você está no posto (até ' + p.ate + '). O aplicativo confere a ' +
      'localização do celular neste momento.';
    texto.textContent = pedido;
    var botao = document.createElement('button');
    botao.type = 'button';
    botao.className = 'btn btn-light btn-lg w-100 fw-bold';
    botao.textContent = 'Confirmar presença';
    botao.addEventListener('click', function () {
      botao.disabled = true;
      botao.textContent = 'Conferindo a localização…';
      obterGps().then(function (gps) {
        var falta = semLocalizacao(gps);
        if (falta) {
          // Sem localização válida, nada é enviado: o motivo e o que fazer.
          botao.disabled = false;
          botao.textContent = 'Tentar de novo';
          texto.textContent = 'Presença NÃO confirmada: sem localização. ' + falta +
            ' Se não der até ' + p.ate + ', avise o supervisor: ele lança a sua presença na Equipe de hoje.';
          return;
        }
        return fetch('/app/api/presenca/' + p.id, {method: 'POST', credentials: 'same-origin',
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({gps: gps})})
          .then(function (r) { return r.json().then(function (x) { return {ok: r.ok, x: x}; }); })
          .then(function (res) {
            while (faixa.firstChild) faixa.removeChild(faixa.firstChild);
            var ok = document.createElement('div');
            ok.className = 'fw-semibold';
            ok.textContent = res.ok ? res.x.mensagem : (res.x.error || 'Não foi possível confirmar.');
            faixa.appendChild(ok);
            setTimeout(perguntar, 4000);
          }, function () {
            botao.disabled = false;
            botao.textContent = 'Confirmar presença';
            texto.textContent = 'Sem sinal: a confirmação precisa de internet. Tente de novo.';
          });
      });
    });
    faixa.appendChild(texto);
    faixa.appendChild(botao);
  }
  if (faixa) {
    perguntar();
    setInterval(perguntar, 60000);
    document.addEventListener('visibilitychange', perguntar);
  }

  // ── Avisos no celular (Web Push) ─────────────────────────────────────
  var botaoAvisos = document.getElementById('fc-ativar-avisos');
  if (!botaoAvisos) return;
  var suporta = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  var estado = document.getElementById('fc-avisos-estado');
  function dizer(t) { if (estado) estado.textContent = t; }
  function deBase64(s) {
    var pad = '='.repeat((4 - s.length % 4) % 4);
    var bruto = atob((s + pad).replace(/-/g, '+').replace(/_/g, '/'));
    var out = new Uint8Array(bruto.length);
    for (var i = 0; i < bruto.length; i++) out[i] = bruto.charCodeAt(i);
    return out;
  }
  function inscrever(chave) {
    return navigator.serviceWorker.ready.then(function (reg) {
      return reg.pushManager.getSubscription().then(function (atual) {
        return atual || reg.pushManager.subscribe({userVisibleOnly: true,
                                                   applicationServerKey: deBase64(chave)});
      });
    }).then(function (insc) {
      return fetch('/app/api/push', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify(insc.toJSON())});
    });
  }
  if (!suporta) {
    botaoAvisos.hidden = true;
    dizer('Este navegador não recebe avisos. No iPhone, instale o aplicativo na Tela de Início primeiro.');
    return;
  }
  fetch('/app/api/push/chave', {credentials: 'same-origin'})
    .then(function (r) { return r.json(); })
    .then(function (x) {
      if (!x.chave) { botaoAvisos.hidden = true; dizer('Os avisos no celular ainda não foram ligados no sistema.'); return; }
      // Já autorizado neste aparelho: renova a inscrição em nome de quem está
      // logado (celular compartilhado: o aviso vai para quem está usando).
      if (Notification.permission === 'granted') {
        botaoAvisos.hidden = true;
        dizer('Avisos ligados neste celular.');
        inscrever(x.chave).catch(function () {});
        return;
      }
      if (Notification.permission === 'denied') {
        botaoAvisos.hidden = true;
        dizer('Os avisos estão bloqueados nas configurações do navegador para este site.');
        return;
      }
      botaoAvisos.addEventListener('click', function () {
        Notification.requestPermission().then(function (p) {
          if (p !== 'granted') { dizer('Sem permissão, o aplicativo não consegue avisar.'); return; }
          return inscrever(x.chave).then(function () {
            botaoAvisos.hidden = true;
            dizer('Pronto: você vai receber os avisos da rota e da presença.');
          });
        }).catch(function () { dizer('Não foi possível ligar os avisos. Tente de novo.'); });
      });
    }).catch(function () {});
})();
