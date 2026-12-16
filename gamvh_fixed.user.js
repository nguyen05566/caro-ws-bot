// ==UserScript==
// @name         gamevh Caro Auto-Bot (1000xu, embryo caro6 + JS)
// @namespace    gamevh.caro.bot
// @version        2.4.1
// @description  Auto tạo bàn caro 20xu + tự chơi (alpha-beta JS thuần, KHÔNG WASM, fallback heuristic) trên gamevh.net — hook WS, dùng session thật
// @author       you
// @match        https://gamevh.net/*
// @match        https://*.gamevh.net/*
// @run-at       document-start
// @grant        none
// ==/UserScript==

(() => {
  'use strict';

  // ======================= CẤU HÌNH =======================
  const CFG = {
    betIdDefault: 4,          // 0=20xu, 1=40, 2=100, 3=200, 4=400, 5=1000, 6=2000
    moveDelayMin: 1200,       // ms trễ nước đi
    moveDelayMax: 2800,
    retryDelay: 1200,         // ms thử lại sau nước bị từ chối
    readyDelay: 3000,         // ms — chờ 3s rồi gửi SET_READY (vào bàn / sau GAMEOVER)
    rematchTimeout: 30000,    // ms — không start lại → rời bàn, tạo bàn mới
    createRetry: 10000,
    createIdle: 6000,
    staleTableMs: 600000,      // ms — bàn trôi mà không có đối thủ thì reload lấy bàn mới
    autoScale: false,          // false = cược cố định (đang đặt 4000xu)
    engineBridge: true,        // xin nước từ engine ngoài (embryo) qua runner
    bridgeTimeout: 20000,      // ms — hết hạn request embryo → fallback engine JS
  };

  const CMD = {
    PONG: 300, PING: 301, LEAVE_PLACE: 401, ENTER_CHILD_PLACE: 402,
    GET_TABLE_DATA_EX: 433,
    CREATE_RULE: 405, PLAYER_ENTERED: 406, PLAYER_EXITED: 407, KICK_PLAYER: 410,
    LIST_TABLE: 412, LIST_BET_AMT: 413, TABLE_DATA: 415,
    START_MATCH: 417, GAMEOVER: 418, ENTER_STATE: 419, SET_TURN: 420,
    SET_PLAYER_STATUS: 421, BALANCE_CHANGED: 431, SET_READY: 434,
    PLAY: 502, MOVE: 529,
  };

  const EMPTY = -1, CIRCLE = 0, CROSS = 1;
  const symName = (s) => s === CIRCLE ? 'O' : s === CROSS ? 'X' : '?';

  // Engine alpha-beta JS thuần (gomoku.js) — KHÔNG cần WASM
  /* AI_JS_START */
/* Gomoku alpha-beta engine cho gamevh Caro (15x19) — port JS thuần từ gomoku.c.
 * Không cần WASM. Board: 0 = trống, 1 = bên đi, 2 = đối thủ.
 * Luật Caro: đúng 5 liên tiếp mới thắng, OXXXXO không thắng, quá 5 không thắng,
 * mép bàn coi như bị chặn. */
function GomokuEngine() {
  'use strict';

  const W = 15, H = 19, N = W * H;
  const WINSCORE = 10000000;
  /* Giá trị cửa sổ 5 theo đầu mở */
  const W5 = 1000000, W4_OPEN = 300000, W4_HALF = 15000, W3_OPEN = 12000, W3_HALF = 900,
    W2_OPEN = 250, W2_HALF = 120, W1_OPEN = 20, W1_HALF = 10;
  const DX = [1, 0, 1, 1], DY = [0, 1, 1, -1];
  const MW = 800, MAXNEAR = 24, MAXPLY = 16, KROOT = 16, KSEARCH = 12;

  const board = new Uint8Array(N);
  const nearc = new Uint8Array(N);
  const cnt = new Int32Array(2 * MW);
  const wprev = new Int32Array(MW), wnext = new Int32Array(MW);
  const wcells = new Int32Array(MW * 5);
  const cellw = new Int32Array(N * MAXNEAR);
  const cellwn = new Uint8Array(N);
  const endw = new Int32Array(N * 8);
  const endwn = new Uint8Array(N);
  const score = new Int32Array(2);
  const mvPool = new Int32Array(MAXPLY * KROOT);
  const gaPool = new Int32Array(MAXPLY * KROOT);

  let nwin = 0, nodesLeft = 0, aborted = false, deadline = 0;

  function addwin(x, y, dx, dy) {
    const idx = nwin++;
    for (let k = 0; k < 5; k++) {
      const c = (y + k * dy) * W + (x + k * dx);
      wcells[idx * 5 + k] = c;
      cellw[c * MAXNEAR + cellwn[c]++] = idx;
    }
    const bx = x - dx, by = y - dy;
    const ax = x + 5 * dx, ay = y + 5 * dy;
    wprev[idx] = (bx >= 0 && bx < W && by >= 0 && by < H) ? by * W + bx : -1;
    wnext[idx] = (ax >= 0 && ax < W && ay >= 0 && ay < H) ? ay * W + ax : -1;
    if (wprev[idx] >= 0 && endwn[wprev[idx]] < 8) endw[wprev[idx] * 8 + endwn[wprev[idx]]++] = idx;
    if (wnext[idx] >= 0 && endwn[wnext[idx]] < 8) endw[wnext[idx] * 8 + endwn[wnext[idx]]++] = idx;
  }

  let built = false;
  function buildWindows() {
    for (let y = 0; y < H; y++) for (let x = 0; x + 4 < W; x++) addwin(x, y, 1, 0);
    for (let x = 0; x < W; x++) for (let y = 0; y + 4 < H; y++) addwin(x, y, 0, 1);
    for (let y = 0; y + 4 < H; y++) for (let x = 0; x + 4 < W; x++) addwin(x, y, 1, 1);
    for (let y = 0; y + 4 < H; y++) for (let x = 4; x < W; x++) addwin(x, y, -1, 1);
    built = true;
  }

  function bumpNear(c, delta) {
    const x = c % W, y = (c / W) | 0;
    for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
      if (dx === 0 && dy === 0) continue;
      const nx = x + dx, ny = y + dy;
      if (nx < 0 || nx >= W || ny < 0 || ny >= H) continue;
      nearc[ny * W + nx] += delta;
    }
  }

  /* Giá trị cửa sổ w với n quân của pi trong cửa sổ + số đầu mở */
  function wvalN(w, pi, n) {
    if (cnt[(1 - pi) * MW + w]) return 0;
    const b = wprev[w], a = wnext[w];
    const bv = b >= 0 ? board[b] : 0;
    const av = a >= 0 ? board[a] : 0;
    const bfree = b >= 0 && bv === 0, afree = a >= 0 && av === 0;
    if (n === 5) {
      if ((b >= 0 && bv === pi + 1) || (a >= 0 && av === pi + 1)) return 0;
      if (!bfree && !afree) return 0;
      return W5;
    }
    if (b >= 0 && bv === pi + 1 && a >= 0 && av === pi + 1) return 0;
    const free = (bfree ? 1 : 0) + (afree ? 1 : 0);
    switch (n) {
      case 4: return free >= 2 ? W4_OPEN : free === 1 ? W4_HALF : 0;
      case 3: return free >= 2 ? W3_OPEN : free === 1 ? W3_HALF : 0;
      case 2: return free >= 2 ? W2_OPEN : free === 1 ? W2_HALF : 0;
      case 1: return free >= 2 ? W1_OPEN : free === 1 ? W1_HALF : 0;
    }
    return 0;
  }
  function wval(w, pi) { return wvalN(w, pi, cnt[pi * MW + w]); }

  function gainBoth(c, pi, oi) {
    let ga = 0, gd = 0;
    const wn = cellwn[c], base = c * MAXNEAR;
    for (let k = 0; k < wn; k++) {
      const w = cellw[base + k];
      if (!cnt[oi * MW + w]) {
        const o = cnt[pi * MW + w];
        ga += wvalN(w, pi, o + 1) - wvalN(w, pi, o);
      }
      if (!cnt[pi * MW + w]) {
        const o = cnt[oi * MW + w];
        gd += wvalN(w, oi, o + 1) - wvalN(w, oi, o);
      }
    }
    return ga + ((gd * 9) / 10 | 0);
  }

  function place(c, p) {
    const pi = p - 1;
    const en = endwn[c], eb = c * 8, wn = cellwn[c], wb = c * MAXNEAR;
    for (let k = 0; k < en; k++) { const w = endw[eb + k]; score[0] -= wval(w, 0); score[1] -= wval(w, 1); }
    for (let k = 0; k < wn; k++) { const w = cellw[wb + k]; score[0] -= wval(w, 0); score[1] -= wval(w, 1); }
    board[c] = p;
    for (let k = 0; k < wn; k++) cnt[pi * MW + cellw[wb + k]]++;
    bumpNear(c, 1);
    for (let k = 0; k < wn; k++) { const w = cellw[wb + k]; score[0] += wval(w, 0); score[1] += wval(w, 1); }
    for (let k = 0; k < en; k++) { const w = endw[eb + k]; score[0] += wval(w, 0); score[1] += wval(w, 1); }
  }

  function unplace(c, p) {
    const pi = p - 1;
    const en = endwn[c], eb = c * 8, wn = cellwn[c], wb = c * MAXNEAR;
    for (let k = 0; k < en; k++) { const w = endw[eb + k]; score[0] -= wval(w, 0); score[1] -= wval(w, 1); }
    for (let k = 0; k < wn; k++) { const w = cellw[wb + k]; score[0] -= wval(w, 0); score[1] -= wval(w, 1); }
    for (let k = 0; k < wn; k++) cnt[pi * MW + cellw[wb + k]]--;
    board[c] = 0;
    bumpNear(c, -1);
    for (let k = 0; k < wn; k++) { const w = cellw[wb + k]; score[0] += wval(w, 0); score[1] += wval(w, 1); }
    for (let k = 0; k < en; k++) { const w = endw[eb + k]; score[0] += wval(w, 0); score[1] += wval(w, 1); }
  }

  /* Luật Caro: thắng khi đúng 5 quân liên tiếp, không bị chặn cả 2 đầu. */
  function winAt(c, p) {
    const x = c % W, y = (c / W) | 0;
    for (let d = 0; d < 4; d++) {
      let sx = x, sy = y, ex = x, ey = y;
      while (sx - DX[d] >= 0 && sx - DX[d] < W && sy - DY[d] >= 0 && sy - DY[d] < H &&
        board[(sy - DY[d]) * W + (sx - DX[d])] === p) { sx -= DX[d]; sy -= DY[d]; }
      while (ex + DX[d] >= 0 && ex + DX[d] < W && ey + DY[d] >= 0 && ey + DY[d] < H &&
        board[(ey + DY[d]) * W + (ex + DX[d])] === p) { ex += DX[d]; ey += DY[d]; }
      let len = 0;
      for (let cx = sx, cy = sy; ; cx += DX[d], cy += DY[d]) {
        len++;
        if (cx === ex && cy === ey) break;
      }
      if (len !== 5) continue;
      const bx = sx - DX[d], by = sy - DY[d];
      const ax = ex + DX[d], ay = ey + DY[d];
      const blockedB = bx >= 0 && bx < W && by >= 0 && by < H && board[by * W + bx] !== 0;
      const blockedA = ax >= 0 && ax < W && ay >= 0 && ay < H && board[ay * W + ax] !== 0;
      if (!blockedB || !blockedA) return 1;
    }
    return 0;
  }

  function evaluate(p) {
    const pi = p - 1, oi = 1 - pi;
    return score[pi] - ((score[oi] * 13 / 10) | 0);
  }

  /* genmoves: ghi vào pool theo ply, chọn top-limit theo gain */
  function genmoves(p, ply, limit) {
    const moves = ply * KROOT, gains = ply * KROOT;
    const pi = p - 1, oi = 1 - pi;
    let n = 0;
    for (let c = 0; c < N; c++) {
      if (!nearc[c] || board[c]) continue;
      const g = gainBoth(c, pi, oi);
      let j = n < limit ? n : limit - 1;
      while (j > 0 && g > gaPool[gains + j - 1]) {
        gaPool[gains + j] = gaPool[gains + j - 1];
        mvPool[moves + j] = mvPool[moves + j - 1];
        j--;
      }
      gaPool[gains + j] = g; mvPool[moves + j] = c;
      if (n < limit) n++;
    }
    return n;
  }

  function search(depth, alpha, beta, p, ply) {
    if (--nodesLeft <= 0) { aborted = true; return 0; }
    if ((nodesLeft & 63) === 0 && Date.now() >= deadline) { aborted = true; return 0; }
    if (depth <= 0) return evaluate(p);
    const base = ply * KROOT;
    const n = genmoves(p, ply, KSEARCH);
    if (!n) return evaluate(p);
    let best = -WINSCORE;
    for (let i = 0; i < n; i++) {
      const c = mvPool[base + i];
      place(c, p);
      let sc;
      if (winAt(c, p)) sc = WINSCORE - ply;
      else sc = -search(depth - 1, -beta, -alpha, 3 - p, ply + 1);
      unplace(c, p);
      if (aborted) return 0;
      if (sc > best) best = sc;
      if (best > alpha) alpha = best;
      if (alpha >= beta) break;
    }
    return best;
  }

  function best(my, maxDepth, maxNodes, timeMs) {
    const any = nearcSome();
    if (!any) return 9 * W + 7;

    /* Ưu tiên chiến thuật: nước thắng ngay → đi; đối thủ thắng ngay → chặn */
    for (let k = 0; k < 2; k++) {
      const p = k === 0 ? my : 3 - my;
      const n = genmoves(p, 0, KROOT);
      for (let i = 0; i < n; i++) {
        const c = mvPool[i];
        place(c, p);
        const win = winAt(c, p);
        unplace(c, p);
        if (win) return c;
      }
    }

    deadline = Date.now() + (timeMs || 3000);
    let result = -1, resultScore = -WINSCORE * 2;
    for (let depth = 2; depth <= maxDepth; depth += 2) {
      nodesLeft = maxNodes;
      aborted = false;
      const n = genmoves(my, 0, KROOT);
      if (!n) break;
      if (result >= 0) {
        for (let i = 0; i < n; i++) if (mvPool[i] === result) {
          const mc = mvPool[i], mg = gaPool[i];
          for (let j = i; j > 0; j--) { mvPool[j] = mvPool[j - 1]; gaPool[j] = gaPool[j - 1]; }
          mvPool[0] = mc; gaPool[0] = mg;
          break;
        }
      }
      let alpha = -WINSCORE * 2, local = -1, localScore = -WINSCORE * 2;
      for (let i = 0; i < n; i++) {
        const c = mvPool[i];
        place(c, my);
        const sc = winAt(c, my) ? WINSCORE - 1
          : -search(depth - 1, -WINSCORE * 2, -alpha, 3 - my, 1);
        unplace(c, my);
        if (aborted) break;
        if (sc > localScore) { localScore = sc; local = c; }
        if (sc > alpha) alpha = sc;
      }
      if (!aborted && local >= 0) { result = local; resultScore = localScore; }
      if (resultScore >= WINSCORE - 20 || nodesLeft <= 0 || aborted) break;
    }
    return result;
  }

  function nearcSome() {
    for (let c = 0; c < N; c++) if (board[c]) return true;
    return false;
  }

  function init() {
    if (!built) buildWindows();
    cnt.fill(0);
    nearc.fill(0);
    score[0] = score[1] = 0;
    for (let c = 0; c < N; c++) if (board[c]) {
      const pi = board[c] - 1, wn = cellwn[c], base = c * MAXNEAR;
      for (let k = 0; k < wn; k++) cnt[pi * MW + cellw[base + k]]++;
      bumpNear(c, 1);
    }
    for (let w = 0; w < nwin; w++) {
      score[0] += wval(w, 0);
      score[1] += wval(w, 1);
    }
  }

  function setBoard(u8) {
    for (let c = 0; c < N; c++) board[c] = u8[c];
  }

  return {
    W, H, N,
    setBoard, init, best, winAt,
    board,
  };
}

(function (root) {
  if (typeof module === 'object' && module.exports) module.exports = GomokuEngine;
  else root.GomokuEngine = GomokuEngine;
})(typeof self !== 'undefined' ? self : this);
  /* AI_JS_END */
  let AI = null;

  // ======================= TRẠNG THÁI =======================
  const S = {
    on: false,
    ws: null,
    betId: CFG.betIdDefault,
    atTable: false,
    creating: false,
    playing: false,
    pendingMove: false,
    readySent: false,
    w: 15, h: 19,
    grid: [], history: [],
    mySymbol: null,          // học từ echo MOVE của nước tôi được chấp nhận
    mySid: null,             // học từ SET_TURN lúc gửi nước được chấp nhận
    turnSid: null,           // sid của lượt hiện tại
    probeSid: null,          // sid lúc gửi nước chờ echo
    blockUntilMove: false,
    movedThisTurn: false,     // đã đi trong lượt hiện tại (chống double-move)
    forceMove: false,        // retry một lần sau khi nước bị từ chối
    balance: 0, balanceAtGo: null,
    wld: [0, 0, 0], wagered: 0,
    turnTimer: null, readyTimer: null, createTimer: null, pingTimer: null,
    lastCreate: 0, lastGoAt: 0,
    enabledAt: 0,
    lastWsUrl: null,
    gameNo: 0,                 // tăng mỗi START_MATCH — engine ngoài reset theo này
    reqSeq: 0, bridgeReq: null, bridgeTimer: null,
    myLastSent: null,        // [x,y] nước tôi vừa gửi (chưa echo)
    myLastSym: undefined,    // symbol đã gán tạm cho nước vừa gửi
    mySentOk: false,         // nước vừa gửi đã được server trả status=0 chưa
    bannedCell: null,        // ô bị chối — bỏ qua khi retry
    rejectStreak: 0,       // số nước bị từ chối liên tiếp → backoff
  };

  // ======================= UI =======================
  const ui = {};
  function buildUI() {
    if (ui.root || !document.documentElement) return;
    const st = document.createElement('div');
    st.id = 'gvbot-root';
    st.innerHTML = `
<div style="all:initial;position:fixed;top:8px;right:8px;z-index:999999;font-family:Arial,sans-serif;">
  <div id="gvbot-panel" style="display:none;width:255px;background:rgba(20,25,35,.95);color:#dde;
       border:1px solid #456;border-radius:8px;padding:8px;font-size:12px;box-shadow:0 2px 12px #0008;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
      <b style="color:#8f8">CARO BOT v2.0 (JS)</b>
      <span id="gvbot-hide" style="cursor:pointer;color:#89a">—to</span>
    </div>
    <div style="margin:4px 0;">
      <label>Cược:
        <select id="gvbot-bet" style="background:#223;color:#dde;border:1px solid #456;border-radius:4px;">
          <option value="0">20 xu</option><option value="1">40 xu</option>
          <option value="2">100 xu</option><option value="3">200 xu</option>
          <option value="4">400 xu</option><option value="5">1,000 xu</option>
          <option value="6">2,000 xu</option>
        </select>
      </label>
      <button id="gvbot-toggle" style="float:right;background:#a33;color:#fff;border:0;
        border-radius:4px;padding:2px 10px;cursor:pointer;font-weight:bold;">BẬT</button>
    </div>
    <div style="margin:2px 0;"><button id="gvbot-leave" style="background:#345;color:#ccd;
        border:1px solid #567;border-radius:4px;padding:1px 8px;cursor:pointer;font-size:11px;">Rời bàn (thủ công)</button></div>
    <div id="gvbot-status" style="color:#fd5;min-height:14px;">Chưa kết nối WS</div>
    <div id="gvbot-stats" style="color:#abc;"></div>
    <div id="gvbot-log" style="margin-top:4px;max-height:120px;overflow-y:auto;color:#9ab;
         font-size:10px;line-height:1.35;white-space:pre-wrap;"></div>
  </div>
  <div id="gvbot-fab" style="background:#a33;color:#fff;border-radius:50%;width:38px;height:38px;
       display:flex;align-items:center;justify-content:center;cursor:pointer;font-weight:bold;
       box-shadow:0 2px 8px #0008;font-size:11px;border:2px solid #fff3;">BOT</div>
</div>`;
    document.documentElement.appendChild(st);
    ui.panel = st.querySelector('#gvbot-panel');
    ui.fab = st.querySelector('#gvbot-fab');
    ui.status = st.querySelector('#gvbot-status');
    ui.stats = st.querySelector('#gvbot-stats');
    ui.log = st.querySelector('#gvbot-log');
    ui.bet = st.querySelector('#gvbot-bet');
    ui.toggle = st.querySelector('#gvbot-toggle');
    st.querySelector('#gvbot-hide').onclick = () => { ui.panel.style.display = 'none'; ui.fab.style.display = 'flex'; };
    ui.fab.onclick = () => { ui.panel.style.display = 'block'; ui.fab.style.display = 'none'; };
    ui.bet.value = String(S.betId);
    ui.bet.onchange = () => { S.betId = parseInt(ui.bet.value, 10) || 0; };
    ui.toggle.onclick = () => setOn(!S.on);
    st.querySelector('#gvbot-leave').onclick = () => {
      S.atTable = false; S.playing = false; S.readySent = false;
      S.mySymbol = null; S.mySid = null; S.myLastSent = null; S.mySentOk = false; S.creating = false;
      clearInterval(S.readyLoop);
      send(frameLeave(), 'LEAVE (thủ công)');
      log('Đã gửi LEAVE — nếu tạo bàn không được, reload trang');
    };
  }
  function setOn(v) {
    S.on = v;
    if (ui.toggle) {
      ui.toggle.textContent = v ? 'TẮT' : 'BẬT';
      ui.toggle.style.background = v ? '#a33' : '#2a4';
    }
    log(v ? '▶ BOT BẬT' : '⏸ BOT TẮT');
    if (v) { S.enabledAt = Date.now(); scheduleCreate(S.balance > 0 ? CFG.createIdle : 12000); }   // chờ BALANCE_CHANGED về trước
    else {
      clearTimeout(S.createTimer); clearTimeout(S.turnTimer);
      clearTimeout(S.readyTimer);
      clearInterval(S.readyLoop);
      S.creating = false; S.pendingMove = false;
    }
  }
  function log(msg) {
    console.log('[GVBOT]', msg);
    (window.__gvHist = window.__gvHist || []).push(new Date().toTimeString().slice(0, 8) + ' ' + msg);
    if (window.__gvHist.length > 4000) window.__gvHist.shift();
    if (ui.log) {
      const t = new Date().toTimeString().slice(0, 8);
      ui.log.textContent = (`${t} ${msg}\n` + ui.log.textContent).split('\n').slice(0, 40).join('\n');
    }
  }
  function status(msg) { if (ui.status) ui.status.textContent = msg; }
  function stats() {
    if (ui.stats) ui.stats.textContent =
      `Balance: ${S.balance.toLocaleString('vi-VN')} xu | W/L/D: ${S.wld[0]}/${S.wld[1]}/${S.wld[2]}`;
  }

  // ======================= BINARY CODEC =======================
  class BR {
    constructor(d) { this.d = new DataView(d); this.u8a = new Uint8Array(d); this.pos = 0; }
    rem() { return this.d.byteLength - this.pos; }
    u8() { return this.d.getUint8(this.pos++); }
    i8() { return this.d.getInt8(this.pos++); }
    i16() { const v = this.d.getInt16(this.pos); this.pos += 2; return v; }
    u16() { const v = this.d.getUint16(this.pos); this.pos += 2; return v; }
    i32() { const v = this.d.getInt32(this.pos); this.pos += 4; return v; }
    i64() {
      const hi = this.d.getInt32(this.pos), lo = this.d.getUint32(this.pos + 4);
      this.pos += 8; return hi * 4294967296 + lo;
    }
    ra() { const n = this.u8(); const s = String.fromCharCode(...this.u8a.subarray(this.pos, this.pos + n)); this.pos += n; return s; }
    ru() { const n = this.u16(); let s = ''; for (let i = 0; i < n; i++) { s += String.fromCharCode(this.d.getUint16(this.pos)); this.pos += 2; } return s; }
    rb() { const r = this.u8a.subarray(this.pos); this.pos = this.d.byteLength; return r; }
  }
  const u16b = (v) => [(v >> 8) & 255, v & 255];
  function frameReady() { return new Uint8Array(u16b(CMD.SET_READY)); }
  function frameLeave() { return new Uint8Array([...u16b(CMD.LEAVE_PLACE), 0, 0]); }
  // ENTER_PLACE (401): ascii("Lobby.caro.0") + utf16("") + i8(1)
  function frameEnterPlace() {
    const place = 'Lobby.caro.0';
    const p = [...u16b(CMD.LEAVE_PLACE),
      place.length, ...Array.from(place).map(c => c.charCodeAt(0) & 255),
      0, 0, 1];
    return new Uint8Array(p);
  }
  function frameCreate(betId) {
    const p = [...u16b(CMD.CREATE_RULE), betId & 255, 2];
    for (const [k, v] of [['formattedName', 'Bàn Caro Việt'], ['password', '']]) {
      p.push(k.length, ...Array.from(k).map(c => c.charCodeAt(0) & 255));
      const e = []; for (const c of v) { const cp = c.codePointAt(0); e.push((cp >> 8) & 255, cp & 255); }
      p.push((v.length >> 8) & 255, v.length & 255, ...e);
    }
    return new Uint8Array(p);
  }
  function framePlay(pos) { return new Uint8Array([...u16b(CMD.PLAY), (pos >> 8) & 255, pos & 255]); }
  // GET_TABLE_DATA_EX (433): u16 cmd + ascii("") — trả slot/symbol/lượt/balance/bàn
  function frameGetTable() { return new Uint8Array([...u16b(CMD.GET_TABLE_DATA_EX), 0]); }
  function framePing() { return new Uint8Array(u16b(CMD.PING)); }
  function framePong() { return new Uint8Array(u16b(CMD.PONG)); }

  // ======================= BÀN CỜ =======================
  function resizeBoard(w, h) {
    S.w = w; S.h = h;
    S.grid = Array.from({ length: h }, () => new Array(w).fill(EMPTY));
    S.history = [];
  }
  function loadRLE(bytes) {
    let pos = 0;
    for (let i = 0; i < bytes.length && pos < S.w * S.h; i++) {
      const v = bytes[i];
      if (v > 127) pos += 256 - v;
      else {
        const y = Math.floor(pos / S.w), x = pos % S.w;
        if (y < S.h && x < S.w) { S.grid[y][x] = v; S.history.push([x, y, v]); }
        pos++;
      }
    }
  }
  function inBounds(x, y) { return x >= 0 && y >= 0 && x < S.w && y < S.h; }
  function myTurnNow() {
    if (!S.playing) return false;
    if (S.mySid === null) return false;          // chưa biết slot (chờ TABLE_DATA) → KHÔNG tự đi
    return S.turnSid === S.mySid;               // SET_TURN grant đúng slot mình → đến lượt ta
  }

  // ======================= ENGINE JS THUẦN =======================
  function initAI() {
    if (AI) return;
    try {
      AI = GomokuEngine();
      log('✓ Engine alpha-beta JS thuần sẵn sàng (không WASM)');
    } catch (e) { log('✗ JS init: ' + e.message + ' — dùng heuristic'); }
  }

  function jsBest() {
    if (!AI || S.w !== 15 || S.h !== 19) return null;
    try {
      const bd = new Uint8Array(S.w * S.h);
      const sym = S.mySymbol === null ? CIRCLE : S.mySymbol;
      for (let y = 0; y < S.h; y++) for (let x = 0; x < S.w; x++) {
        const v = S.grid[y][x];
        if (v !== EMPTY) bd[y * S.w + x] = v === sym ? 1 : 2;
      }
      if (S.bannedCell && inBounds(S.bannedCell[0], S.bannedCell[1]))
        bd[S.bannedCell[1] * S.w + S.bannedCell[0]] = 2;
      AI.setBoard(bd);
      AI.init();
      const budget = S.history.length < 24 ? 120000 : 70000;
      const t0 = Date.now();
      const pos = AI.best(1, 6, budget, 3000);
      log('engine ' + (Date.now() - t0) + 'ms');
      if (pos < 0 || pos >= S.w * S.h || bd[pos] !== 0) return null;
      return [pos % S.w, Math.floor(pos / S.w)];
    } catch (e) { log('✗ JS best: ' + e.message); return null; }
  }

  // ======================= HEURISTIC AI =======================
  const DIRS = [[1, 0], [0, 1], [1, 1], [1, -1]];
  const PATTERNS = {
    '5,0': 0, '5,1': 1e7, '5,2': 1e7,
    '4,2': 1e6, '4,1': 1e5, '4,0': 0,
    '3,2': 5e4, '3,1': 5e3, '3,0': 0,
    '2,2': 2e3, '2,1': 400, '2,0': 0,
    '1,2': 100, '1,1': 25, '1,0': 0,
  };
  function lineInfo(x, y, dx, dy, sym) {
    let cnt = 1, openEnds = 0;
    for (const sign of [1, -1]) {
      let i = 1;
      while (true) {
        const xx = x + dx * i * sign, yy = y + dy * i * sign;
        if (!inBounds(xx, yy)) break;
        const v = S.grid[yy][xx];
        if (v === sym) { cnt++; i++; }
        else { if (v === EMPTY) openEnds++; break; }
      }
    }
    return [cnt, openEnds];
  }
  function cellScore(x, y, sym) {
    let total = 0;
    for (const [dx, dy] of DIRS) {
      const [cnt, oe] = lineInfo(x, y, dx, dy, sym);
      total += PATTERNS[Math.min(cnt, 5) + ',' + oe] || 0;
    }
    return total;
  }
  function candidates() {
    const cand = new Set();
    for (const [sx, sy] of S.history) {
      for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) {
        const x = sx + dx, y = sy + dy;
        if (inBounds(x, y) && S.grid[y][x] === EMPTY) cand.add(x + ',' + y);
      }
    }
    if (!cand.size) {
      const cx = Math.floor(S.w / 2), cy = Math.floor(S.h / 2);
      for (let r = 0; r <= 3 && !cand.size; r++)
        for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) {
          const x = cx + dx, y = cy + dy;
          if (inBounds(x, y) && S.grid[y][x] === EMPTY) cand.add(x + ',' + y);
        }
    }
    const list = [...cand].map(s => s.split(',').map(Number));
    if (S.bannedCell && list.length > 1) {
      const filtered = list.filter(([x, y]) => x !== S.bannedCell[0] || y !== S.bannedCell[1]);
      if (filtered.length) return filtered;
    }
    return list;
  }
  function bestMove() {
    const cands = candidates();
    if (!cands.length) return null;
    const sym = S.mySymbol === null ? CIRCLE : S.mySymbol;
    const opp = sym === CIRCLE ? CROSS : CIRCLE;
    for (const [x, y] of cands) for (const [dx, dy] of DIRS) {
      const [cnt, oe] = lineInfo(x, y, dx, dy, sym);
      if (cnt === 5 && oe > 0) return [x, y];
    }
    const blocks = [];
    for (const [x, y] of cands) for (const [dx, dy] of DIRS) {
      const [cnt, oe] = lineInfo(x, y, dx, dy, opp);
      if (cnt === 5 && oe > 0) { blocks.push([x, y]); break; }
    }
    if (blocks.length) {
      let best = blocks[0], bs = -1;
      for (const [x, y] of blocks) { const s = cellScore(x, y, sym); if (s > bs) { bs = s; best = [x, y]; } }
      return best;
    }
    let best = null, bestScore = -1;
    for (const [x, y] of cands) {
      const atk = cellScore(x, y, sym), dfn = cellScore(x, y, opp);
      let score = atk + dfn * 0.9;
      if (atk >= 1e6) score += 5e6;
      score -= (Math.abs(x - S.w / 2) + Math.abs(y - S.h / 2)) * 0.5;
      score += Math.random();
      if (score > bestScore) { bestScore = score; best = [x, y]; }
    }
    return best || cands[0];
  }

  // ======================= GỬI + ĐI NƯỚC =======================
  function send(bytes, label) {
    if (!S.ws || S.ws.readyState !== 1) { log('✗ WS chưa mở'); return; }
    try { S.ws.send(bytes.buffer); if (label) log('↑ ' + label); } catch (e) { log('✗ send: ' + e.message); }
  }

  function scheduleMove(delayMs) {
    S.pendingMove = true;
    clearTimeout(S.turnTimer);
    S.turnTimer = setTimeout(doMove, delayMs);
  }

  /* Đếm dãy liên tiếp qua ô (x,y) nếu đặt sym vào đó + số đầu mở.
   Luật caro: đúng 5 liên tiếp, không bị chặn cả 2 đầu (mép bàn tính là chặn). */
  function lineInfoAt(x, y, dx, dy, sym) {
    let cnt = 1, openEnds = 0;
    for (const s of [1, -1]) {
      let i = 1;
      while (true) {
        const xx = x + dx * i * s, yy = y + dy * i * s;
        if (!inBounds(xx, yy)) break;
        const v = S.grid[yy][xx];
        if (v === sym) { cnt++; i++; }
        else { if (v === EMPTY) openEnds++; break; }
      }
    }
    return [cnt, openEnds];
  }
  function winsIfPlaced(x, y, sym) {
    for (const [dx, dy] of DIRS) {
      const [cnt, oe] = lineInfoAt(x, y, dx, dy, sym);
      if (cnt === 5 && oe > 0) return true;
      if (cnt > 5) return false;   // quá 5 → không thắng
    }
    return false;
  }
  /* Lớp phòng thủ cuối: trước khi gọi engine, quét nước thắng/thua trong 1 nước. */
  function tacticalGuard() {
    const mySym = S.mySymbol === null ? CIRCLE : S.mySymbol;
    const oppSym = mySym === CIRCLE ? CROSS : CIRCLE;
    const cands = candidates();
    for (const [x, y] of cands) if (winsIfPlaced(x, y, mySym)) return [x, y];   // thắng ngay
    for (const [x, y] of cands) if (winsIfPlaced(x, y, oppSym)) return [x, y]; // chặn nước thắng (OXXX X)
    return null;
  }

  function doMove() {
    S.pendingMove = false;
    const force = S.forceMove;
    S.forceMove = false;
    if (!S.on || !S.playing || S.blockUntilMove || (!force && !myTurnNow())) return;
    // Bridge embryo (runner ngoài trình duyệt tính nước); nếu runner không trả
    // trong bridgeTimeout hoặc trả lỗi → tự fallback engine JS nội bộ.
    if (CFG.engineBridge && !S.bannedCell && S.mySymbol !== null) { askBridge(); return; }
    computeAndSend();
  }

  // ---- BRIDGE EMBRYO (runner poll request → trả lời qua __gvBotBridgeAnswer) ----
  function askBridge() {
    S.reqSeq = (S.reqSeq || 0) + 1;
    S.bridgeReq = {
      reqId: S.reqSeq, gameNo: S.gameNo || 0,
      history: S.history.map(h => h.slice()),
      mySymbol: S.mySymbol,
    };
    clearTimeout(S.bridgeTimer);
    S.bridgeTimer = setTimeout(() => {
      if (S.bridgeReq) { log('⏱ embryo không trả lời → engine JS'); resolveBridge(null); }
    }, CFG.bridgeTimeout);
    log('⇄ xin nước embryo (req' + S.reqSeq + ', ' + S.bridgeReq.history.length + ' quân)');
  }
  function cancelBridge() {
    if (S.bridgeReq) log('✕ huỷ request embryo (hết ván/đổi trạng thái)');
    S.bridgeReq = null;
    clearTimeout(S.bridgeTimer);
  }
  function resolveBridge(mv) {
    S.bridgeReq = null;
    clearTimeout(S.bridgeTimer);
    try {
      if (mv && S.on && S.playing && !S.blockUntilMove &&
          inBounds(mv[0], mv[1]) && S.grid[mv[1]][mv[0]] === EMPTY) {
        commitMove(mv, 'embryo');
        return true;
      }
    } catch (e) { log('✗ resolveBridge: ' + e.message); }
    computeAndSend();
    return false;
  }
  function computeAndSend() {
    try {
      const mv = tacticalGuard() || jsBest() || bestMove();
      if (mv) commitMove(mv, 'js');
    } catch (e) { log('✗ doMove: ' + e.message); }
  }
  function commitMove(mv, tag) {
    const [x, y] = mv;
    if (x === undefined || !inBounds(x, y) || S.grid[y][x] !== EMPTY) return;
    const pos = y * S.w + x;
    const sym = S.mySymbol === null ? CIRCLE : S.mySymbol;
    S.grid[y][x] = sym;
    S.history.push([x, y, sym]);
    S.myLastSent = [x, y];
    S.myLastSym = sym;
    S.mySentOk = false;
    S.probeSid = S.turnSid;
    S.blockUntilMove = true;   // chờ echo/từ chối mới được đi nước tiếp
    S.movedThisTurn = true;
    log('● nước [' + tag + '] (' + x + ',' + y + ')');
    send(framePlay(pos), `PLAY (${x},${y}) ${symName(sym)}`);
  }

  function undoMyLastSent() {
    if (!S.myLastSent) return;
    const [x, y] = S.myLastSent;
    const sym = S.myLastSym === undefined ? S.mySymbol : S.myLastSym;
    if (inBounds(x, y) && S.grid[y][x] === sym) {
      S.grid[y][x] = EMPTY;
      const i = S.history.findIndex(h => h[0] === x && h[1] === y);
      if (i >= 0) S.history.splice(i, 1);
    }
    S.myLastSent = null;
    S.myLastSym = undefined;
    S.mySentOk = false;
    S.blockUntilMove = false;
  }

  // ======================= TẠO / RỜI BÀN =======================
  function scheduleCreate(delay) {
    if (!S.on) return;
    clearTimeout(S.createTimer);
    S.createTimer = setTimeout(tryCreate, delay || 500);
  }
  function desiredBetId(bal) {
    const ladder = [20, 40, 100, 200, 400, 1000, 2000, 4000];
    if (bal >= 100) return 2;                            // đủ xu → cược 100xu
    const cap = Math.max(20, Math.floor(bal / 5));        // sắp cạn → hạ theo 20% số dư
    let id = 0;
    for (let i = 0; i < ladder.length; i++) if (ladder[i] <= cap) id = i;
    return id;
  }
  function tryCreate() {
    if (!S.on || S.atTable || S.creating || !S.ws || S.ws.readyState !== 1) return;
    const ladder = [20, 40, 100, 200, 400, 1000, 2000, 4000];
    let betId = CFG.autoScale ? desiredBetId(S.balance) : S.betId;
    if (S.balance > 0 && S.balance < (ladder[betId] || 20)) {
      log('⚠ Balance ' + S.balance.toLocaleString('vi-VN') + ' không đủ cược ' + betLabel(betId));
      scheduleCreate(CFG.createRetry);
      return;
    }
    S.creating = true;
    S.lastCreate = Date.now();
    S.tableBetId = betId;
    send(frameCreate(betId), 'CREATE_RULE bet=' + betLabel(betId));
    setTimeout(() => { if (S.creating) { S.creating = false; scheduleCreate(CFG.createRetry); } }, 12000);
  }
  function keepReadyLoop() {
    // ở lại bàn, lặp SET_READY để bảng hiện 'Sẵn sàng' trong lobby
    clearInterval(S.readyLoop);
    S.readyLoop = setInterval(() => {
      if (S.on && S.atTable && !S.playing && !S.pendingMove) {
        S.readySent = true;
        send(frameReady(), 'SET_READY (loop)');
      }
      // bàn trôi quá lâu mà không có đối thủ → reload để lấy bàn mới (tránh nghían cục whole session)
      if (S.on && S.atTable && !S.playing && !S.creating && S.lastCreate &&
          Date.now() - S.lastCreate > CFG.staleTableMs) {
        log('↻ Bàn trôi >' + (CFG.staleTableMs / 60000) + 'p không có đối thủ → reload lấy bàn mới');
        clearInterval(S.readyLoop); clearTimeout(S.readyTimer);
        S.atTable = false; S.playing = false; S.readySent = false;
        location.reload();
      }
    }, 20000);
  }
  function scheduleReady(label) {
    clearTimeout(S.readyTimer);
    S.readyTimer = setTimeout(() => {
      if (S.on && S.atTable && !S.playing) {
        S.readySent = true;
        send(frameReady(), 'SET_READY (' + label + ')');
        keepReadyLoop();
      }
    }, CFG.readyDelay);
  }
  function betLabel(id) {
    const ladder = [20, 40, 100, 200, 400, 1000, 2000, 4000];
    return (ladder[id] !== undefined ? ladder[id] : 'id' + id) + 'xu';
  }

  // ======================= XỬ LÝ FRAME =======================
  function handleFrame(hex) {
    const buf = new Uint8Array(hex.length / 2);
    for (let i = 0; i < buf.length; i++) buf[i] = parseInt(hex.substr(i * 2, 2), 16);
    if (buf.length < 2) return;
    const br = new BR(buf.buffer);
    const cmd = br.u16();
    switch (cmd) {
      case CMD.CREATE_RULE: {
        if (br.rem() < 1) break;
        const st = br.i8();
        if (st === 0) {
          S.creating = false; S.atTable = true; S.readySent = false;
          S.mySymbol = null; S.playing = false;
          log('✓ Bàn đã tạo (' + betLabel(S.betId) + ') — chờ đối thủ');
          status('Đã tạo bàn — chờ đối thủ...');
          send(frameGetTable(), 'GET_TABLE (sau tạo bàn)');
          scheduleReady('vào bàn');
        } else {
          S.creating = false;
          let msg = '';
          try { if (br.rem() >= 2) msg = br.ru(); } catch (e) {}
          log('✗ Tạo bàn lỗi ' + st + (msg ? ': ' + msg : ''));
          if (st === -1 && /NotInRoom/i.test(msg)) send(frameEnterPlace(), 'ENTER_PLACE (retry vào room)');
          scheduleCreate(CFG.createRetry);
        }
        break;
      }
      case CMD.SET_TURN: {
        if (br.rem() < 5) break;
        const sid = br.i8();
        if (sid === -2) {
          // đếm ngược pre-game → sẵn sàng
          if (S.atTable && !S.readySent && S.on) {
            S.readySent = true;
            send(frameReady(), 'SET_READY');
          }
        } else if (S.playing) {
          S.turnSid = sid;
          // SET_TURN sid = người ĐẾN lượt (grant). Server TỰ đặt quân đầu tiên
          // của người đi trước ở tâm bàn → chỉ đi khi grant ĐÚNG slot của mình.
          if (S.mySid === null) {
            // chưa biết slot → xin TABLE_DATA, tuyệt đối không mò nước
            if (Date.now() - (S.lastTableReq || 0) > 2000) {
              S.lastTableReq = Date.now();
              send(frameGetTable(), 'GET_TABLE (chưa biết slot)');
            }
            break;
          }
          if (sid !== -1 && sid === S.mySid && !S.pendingMove &&
              !S.blockUntilMove && !S.movedThisTurn && myTurnNow())
            scheduleMove(300 + Math.random() * 500);
        }
        break;
      }
      case CMD.START_MATCH: {
        try {
          const pc = br.u8();
          for (let i = 0; i < pc; i++) { br.i8(); br.i32(); }
          const w = br.u8(), h = br.u8();
          resizeBoard(w, h);
          br.i16();
          loadRLE(br.rb());
          S.playing = true; S.readySent = false; S.pendingMove = false;
          S.atTable = true; S.creating = false;        // đang trong ván → không tạo bàn nữa
          S.rejectStreak = 0;
          clearTimeout(S.echoTimer);
          S.myLastSent = null; S.myLastSym = undefined; S.mySentOk = false; S.bannedCell = null;
          S.movedThisTurn = false; S.forceMove = false;
          S.mySymbol = null; S.mySid = null; S.turnSid = null; S.probeSid = null;
          S.gameNo = (S.gameNo || 0) + 1;
          cancelBridge();
          S.blockUntilMove = false;
          S.balanceAtGo = S.balance;
          log('▶ START ' + w + 'x' + h + ' — xin TABLE_DATA để biết slot/symbol/lượt...');
          status('Ván bắt đầu');
          send(frameGetTable(), 'GET_TABLE (sau START)');
        } catch (e) { log('✗ START parse: ' + e.message); }
        break;
      }
      case CMD.MOVE: {
        if (br.rem() < 3) break;
        const pos = br.i16(), sym = br.i8();
        const y = Math.floor(pos / S.w), x = pos % S.w;
        if (!inBounds(x, y)) break;
        // echo của ta = đúng ô ta vừa gửi (không cần mySentOk — server hay trả status -1 rồi vẫn chấp nhận)
        const isMyEcho = S.myLastSent && S.myLastSent[0] === x && S.myLastSent[1] === y;
        log('MOVE (' + x + ',' + y + ') ' + symName(sym) + (isMyEcho ? ' [echo của ta]' : ''));
        if (S.grid[y][x] === EMPTY) { S.grid[y][x] = sym; S.history.push([x, y, sym]); }
        else if (S.grid[y][x] !== sym) { S.grid[y][x] = sym; }
        if (isMyEcho) S.movedThisTurn = true;
        if (isMyEcho) {
          const oldSym = S.mySymbol;
          clearTimeout(S.echoTimer);       // echo tới → huỷ watchdog từ chối
          S.mySentOk = true;
          S.rejectStreak = 0;              // nước được chấp nhận → reset backoff
          S.mySymbol = sym;
          if (S.mySid === null && S.probeSid !== null) {
            S.mySid = S.probeSid;
            log('✓ Tôi là sid=' + S.mySid + ', quân ' + symName(sym));
          } else if (oldSym !== null && oldSym !== sym) log('✓ Symbol ván này: ' + symName(sym));
          S.myLastSent = null; S.myLastSym = undefined; S.mySentOk = false; S.bannedCell = null;
        } else {
          S.movedThisTurn = false;   // đối thủ vừa đi → lượt mới
        }
        S.blockUntilMove = false;
        break;
      }
      case CMD.PLAY: {
        if (br.rem() >= 1) {
          const st = br.i8();
          if (st === 0 && S.myLastSent) { S.mySentOk = true; return; }
          // status != 0 KHÔNG chắc là từ chối: server vẫn echo nước ~vài giây sau.
          // → chỉ log, KHÔNG undo. Watchdog 5s: không thấy echo thì mới coi là thật sự bị từ chối.
          log('PLAY status=' + st + ' (chờ echo xác nhận)');
          if (S.myLastSent) {
            clearTimeout(S.echoTimer);
            S.echoTimer = setTimeout(() => {
              if (!S.myLastSent || S.mySentOk) return;      // đã có echo → bình thường
              log('✗ Không có echo sau 5s — nước (' + S.myLastSent + ') thật sự bị từ chối → thử chỗ khác');
              S.bannedCell = S.myLastSent ? S.myLastSent.slice() : null;
              undoMyLastSent();
              S.pendingMove = false;
              S.forceMove = true;
              S.rejectStreak = (S.rejectStreak || 0) + 1;
              const backoff = Math.min(6000, CFG.retryDelay * Math.pow(1.5, S.rejectStreak - 1));
              scheduleMove(S.mySid === null ? backoff * 2 : backoff);
            }, 5000);
          }
        }
        break;
      }
      case CMD.GAMEOVER: {
        S.playing = false; S.pendingMove = false; S.myLastSent = null; S.mySentOk = false;
        cancelBridge();
        clearTimeout(S.turnTimer);
        clearTimeout(S.echoTimer);
        const entries = [];
        try {
          const cnt = br.u8();
          for (let i = 0; i < cnt; i++) {
            const sid = br.i8(), res = br.i8(), amt = br.i64();
            entries.push({ sid, res, amt });
          }
        } catch (e) { log('✗ GAMEOVER parse: ' + e.message); }
        let msg = '';
        try { if (br.rem() >= 2) msg = br.ru(); } catch (e) {}
        const delta = S.balanceAtGo !== null ? S.balance - S.balanceAtGo : null;
        S.balanceAtGo = null;

        let mine = entries.find(e => S.mySid !== null && e.sid === S.mySid);
        if (!mine && entries.length) {
          if (/thua/i.test(msg)) mine = entries.find(e => e.amt < 0) || entries.find(e => [2, 4, 12].includes(e.res));
          else if (/thắng|thang/i.test(msg)) mine = entries.find(e => e.amt > 0) || entries.find(e => [1, 11].includes(e.res));
          if (mine && S.mySid === null) S.mySid = mine.sid;
        }
        const amt = mine ? mine.amt : delta;
        // ưu tiên text của server: "bạn đã thua" / "bạn đã chiến thắng" / "đối thủ đầu hàng"
        const loseMsg = /đã thua|bị trừ/i.test(msg);
        const winMsg = /chiến thắng|chúc mừng|đối thủ đã đầu hàng/i.test(msg);
        const win = winMsg ? true : (loseMsg ? false : (mine ? (amt > 0 || [1, 11].includes(mine.res)) : (delta !== null && delta > 0)));
        const lose = loseMsg ? true : (winMsg ? false : (mine ? (amt < 0 || [2, 4, 12].includes(mine.res)) : (delta !== null && delta < 0)));
        if (win) { S.wld[0]++; log('✓✓ THẮNG ' + (amt > 0 ? '+' : '') + Number(amt).toLocaleString('vi-VN') + ' xu'); }
        else if (lose) { S.wld[1]++; log('✗ THUA ' + Number(amt).toLocaleString('vi-VN') + ' xu'); }
        else { S.wld[2]++; log('= Hòa / không rõ (sid=' + S.mySid + ', amt=' + amt + ')'); }
        if (msg) log('  ' + msg);
        stats();
        S.lastGoAt = Date.now();
        status('Hết ván — mời ván mới...');
        if (S.on && S.atTable) {
          // nâng cược: bàn hiện tại thấp hơn mức số dư cho phép → rời bàn, tạo bàn mới
          const want = CFG.autoScale ? desiredBetId(S.balance) : S.betId;
          const cur = S.tableBetId == null ? 0 : S.tableBetId;
          if (want > cur) {
            log(`↗ Nâng cược: rời bàn ${betLabel(cur)} → tạo bàn ${betLabel(want)} (balance ${S.balance.toLocaleString('vi-VN')})`);
            S.atTable = false; S.playing = false; S.readySent = false;
            S.mySymbol = null; S.mySid = null; S.myLastSent = null; S.mySentOk = false; S.bannedCell = null;
            S.movedThisTurn = false; S.rejectStreak = 0;
            clearInterval(S.readyLoop); clearTimeout(S.readyTimer);
            send(frameLeave(), 'LEAVE (nâng cược)');
            // LEAVE làm hỏng place-state WS → reload trang để lấy session mới (runner sẽ bật lại bot)
            setTimeout(() => { try { location.reload(); } catch (e) {} }, 2500);
          } else {
            scheduleReady('sau GAMEOVER');
          }
        }
        break;
      }
      case CMD.BALANCE_CHANGED: {
        // flag=-1/0: balance của mình; flag=1: của đối thủ → bỏ qua
        if (br.rem() >= 9) {
          const flag = br.i8(), val = br.i64();
          if (flag === -1 || flag === 0) { S.balance = val; stats(); try { localStorage.setItem('gvBotBalance', String(val)); } catch (e) {} }
        }
        break;
      }
      case CMD.LIST_BET_AMT: {
        try {
          if (br.rem() >= 2) {
            const n = br.u16();
            const bets = [];
            for (let i = 0; i < n && br.rem() >= 4; i++) bets.push(br.i32());
            if (bets.length) log('Bet ladder: ' + bets.map((v, i) => v + '(id' + i + ')').join(', '));
          }
        } catch (e) {}
        break;
      }
      case CMD.GET_TABLE_DATA_EX: {
        // Parse như ws_bot_ck2.py: status, seats, slot, is_playing, players, cur turn, moves, board RLE
        try {
          if (br.i8() !== 0) break;                     // không ở trong bàn
          const seatCount = br.u8();
          for (let i = 0; i < seatCount; i++) {
            br.u8(); br.ra(); br.u8();
            const child = br.u8();
            for (let j = 0; j < child; j++) { br.u8(); br.ra(); br.ru(); br.u8(); br.u8(); }
          }
          br.u8();
          const slot = br.i8();
          const playing = br.u8() === 1;
          S.playing = playing; // dong bo trang thai that tu server (fix ket van do 407 reset)
          const pc = br.u8();
          for (let i = 0; i < pc; i++) {
            const sid = br.i8();
            br.i64();                                    // pid
            br.ru();                                     // name
            br.u16(); br.ra(); br.i8();
            const v1 = br.i64(); br.i64(); br.i64();     // v1 = balance thật của entry mình
            br.u8(); br.u8();
            if (sid === slot && v1 > 0) { S.balance = v1; stats(); }
          }
          const cur = br.i8();
          br.i16(); br.i16(); br.u8();
          const mc = br.u8();
          for (let i = 0; i < mc; i++) { br.i8(); br.i32(); }
          const w = br.u8(), h = br.u8();
          if (S.playing && (w !== S.w || h !== S.h)) resizeBoard(w, h);
          br.i16();
          const rle = br.rb();
          // Bàn từ server: chỉ nạp khi ta đang lag sau server (rejoin) — tránh ghi đè nước chưa echo
          if (S.playing && mc > S.history.length) {
            resizeBoard(w, h);
            loadRLE(rle);
            log('⟳ Đồng bộ bàn từ server (' + mc + ' nước)');
          }
          S.mySid = slot;
          S.turnSid = cur;
          // slot 0 = O, slot 1 = X (chuẩn gamevh) — echo MOVE sẽ xác nhận/correct lại sau
          if (S.mySymbol === null) {
            S.mySymbol = slot === 0 ? CIRCLE : CROSS;
            log('✓ TABLE_DATA: slot=' + slot + ' → quân ' + symName(S.mySymbol) + ' | lượt=slot' + cur + ' | playing=' + playing);
          }
          // Nếu 433 tới sau grant lượt mình mà ta chưa đi → đi bù
          if (S.playing && S.on && S.mySid !== null && cur === S.mySid &&
              !S.pendingMove && !S.blockUntilMove && !S.movedThisTurn && myTurnNow())
            scheduleMove(400 + Math.random() * 400);
        } catch (e) { log('✗ TABLE parse: ' + e.message); }
        break;
      }
      case CMD.PLAYER_EXITED: {
        // 407 còn được server broadcast khi người khác/khán giả rời bàn khác — KHÔNG reset
        // playing/slot/bridge: ván đang đánh vẫn tiếp tục phía server (đã gây thua hết giờ
        // hàng loạt ở bàn 2000xu). Chỉ xin TABLE_DATA để đồng bộ trạng thái thật; khi
        // không đang đánh thật thì mới SET_READY chờ người mới.
        if (S.atTable && S.on) {
          log('PLAYER_EXITED (co the broadcast) — xin TABLE_DATA xac nhan trang thai');
          send(frameGetTable(), 'GET_TABLE (sau PLAYER_EXITED)');
          if (!S.playing) scheduleReady('chờ người mới');
        }
        break;
      }
      case CMD.KICK_PLAYER: {
        log('✗ Bị kick — thử SET_READY lại');
        S.playing = false; S.readySent = false;
        break;
      }
      case CMD.PLAYER_ENTERED: {
        // đối thủ vào bàn → xin TABLE_DATA biết trước slot/symbol của mình
        if (S.atTable && !S.playing) send(frameGetTable(), 'GET_TABLE (đối thủ vào)');
        break;
      }
    }
  }

  // ======================= WEBSOCKET HOOK =======================
  const OrigWS = window.WebSocket;
  function HookedWS(url, protocols) {
    const ws = protocols !== undefined ? new OrigWS(url, protocols) : new OrigWS(url);
    const isGame = /gameServer|gamevh|game8/i.test(String(url));
    ws.addEventListener('open', () => {
      if (!isGame) return;
      S.ws = ws;
      S.lastCreate = Date.now();   // chờ room vào xong (createIdle) mới cho phép CREATE_RULE — tránh NotInRoom
      log('● WS connect: ' + url);
      send(frameEnterPlace(), 'ENTER_PLACE Lobby.caro.0');   // đảm bảo vào room sau reload
      status('WS kết nối — bấm BẬT để auto');
      clearInterval(S.pingTimer);
      S.pingTimer = setInterval(() => {
        if (S.ws && S.ws.readyState === 1) send(framePing(), 'PING (keepalive)');
      }, 15000);
    });
    ws.addEventListener('close', () => {
      if (S.ws === ws) {
        S.ws = null; S.atTable = false; S.playing = false; S.creating = false;
        clearTimeout(S.readyTimer);
        clearInterval(S.pingTimer);
        log('○ WS đóng');
        status('Mất kết nối WS');
      }
    });
    ws.addEventListener('message', (e) => {
      if (!isGame) return;
      if (S.lastWsUrl !== ws.url) {
        S.lastWsUrl = ws.url;
        log('● WS frames from: ' + ws.url);
      }
      const d = e.data;
      if (d instanceof ArrayBuffer) {
        const bytes = new Uint8Array(d);
        const cmd = (bytes[0] << 8) | bytes[1];
        if (cmd === CMD.PING) { send(framePong(), 'PONG (reply ping)'); return; }
        handleFrame(bufToHex(bytes));
        return;
      }
      if (typeof d === 'string') return;
      if (d instanceof Blob) d.arrayBuffer().then(ab => handleFrame(bufToHex(new Uint8Array(ab)))).catch(() => {});
    });
    if (isGame) window.__gvBotWS = ws;
    return ws;
  }
  HookedWS.prototype = OrigWS.prototype;
  HookedWS.OPEN = OrigWS.OPEN; HookedWS.CLOSED = OrigWS.CLOSED;
  HookedWS.CLOSING = OrigWS.CLOSING; HookedWS.CONNECTING = OrigWS.CONNECTING;
  window.WebSocket = HookedWS;

  function bufToHex(u8) {
    let s = '';
    for (let i = 0; i < u8.length; i++) s += u8[i].toString(16).padStart(2, '0');
    return s;
  }

  // ======================= KHỞI ĐỘNG =======================
  function boot() {
    buildUI();
    try { const saved = parseInt(localStorage.getItem('gvBotBalance') || '0', 10); if (saved > 0) S.balance = saved; } catch (e) {}
    window.__gvBotEnable = () => setOn(true);     // API cho runner bật bot sau reload
    window.__gvBotStatus = () => ({ on: S.on, balance: S.balance, table: S.tableBetId });
    // Bridge engine ngoài: runner poll request rồi trả lời nước đi
    window.__gvBotBridgePoll = () => S.bridgeReq || null;
    window.__gvBotBridgeAnswer = (reqId, x, y) => {
      if (!S.bridgeReq || S.bridgeReq.reqId !== reqId) return false;
      log('⇅ embryo trả (' + x + ',' + y + ')');
      return resolveBridge(x == null || x < 0 ? null : [x, y]);
    };
    initAI();
    log('Userscript v2.4.1-fix — bridge embryo caro6 (runner) + fallback JS; fix PLAYER_EXITED/433 playing sync');
    setInterval(() => {
      if (S.on && !S.atTable && !S.creating && Date.now() - S.lastCreate > CFG.createIdle) {
        if (S.balance === 0 && Date.now() - (S.enabledAt || 0) < 15000) return;   // chờ BALANCE_CHANGED (tối đa 15s)
        tryCreate();
      }
    }, 2000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
