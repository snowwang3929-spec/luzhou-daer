// ==========================================
// 泸州大贰 - 高清横屏自适应牌桌 Canvas 渲染器
// ==========================================

import { faceKey } from '../core/coach.js';

export const COLORS = {
  felt: '#73333d',
  feltLight: '#853d49',
  feltDark: '#5c252e',
  rail: '#b27c40',
  railHi: '#d7a762',
  railDark: '#6d451e',
  room: '#233c42',
  roomDark: '#182c31',
  panel: '#3f1c23',
  panelDeep: '#2f1419',
  gold: '#f0c869',
  text: '#f7f1e3',
  muted: '#c9b3b7',
  accent: '#e29a3b',
  danger: '#c84337',
  jade: '#2ab58d',
  teal: '#3fd1c2',
  card: '#f6efe0',
  cardLifted: '#fffaf0',
  cardClaim: '#d7d0c3',
  cardEdge: '#cbbba0',
  cardBack: '#a72330',
  redInk: '#c6281c',
  ink: '#1a1a1a',
};

const CARD_FONT_FAMILY =
  '"STKaiti", "KaiTi", "Kaiti SC", "DFKai-SB", "BiauKai", "Noto Serif SC", "Songti SC", Georgia, serif';
const UI_FONT_FAMILY =
  '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", system-ui, -apple-system, sans-serif';

const SHORT_KIND = {
  '吃牌': '吃',
  '比牌': '比',
  '碰牌': '碰',
  '招牌': '招',
  '隆牌': '隆',
};

function roundedRectPath(ctx, x, y, w, h, r) {
  const rad = Math.max(1, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.lineTo(x + w - rad, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h - rad);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  ctx.lineTo(x + rad, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
  ctx.lineTo(x, y + rad);
  ctx.quadraticCurveTo(x, y, x + rad, y);
  ctx.closePath();
}

function fillStrokeRounded(ctx, x, y, w, h, r, fill, stroke = null, lineWidth = 1) {
  roundedRectPath(ctx, x, y, w, h, r);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke && lineWidth > 0) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
}

export function buildDefaultColumns(cards) {
  const pool = [...cards];
  const byFace = new Map();
  for (const card of pool) {
    const k = faceKey(card);
    if (!byFace.has(k)) byFace.set(k, []);
    byFace.get(k).push(card);
  }

  const cols = [];
  const used = new Set();
  const takeGroup = (group) => {
    cols.push(group);
    for (const c of group) used.add(c);
  };

  const sortedFaces = Array.from(byFace.keys()).sort((a, b) => a - b);

  // 1. 坎与4张
  for (const k of sortedFaces) {
    const group = byFace.get(k).filter((c) => !used.has(c));
    if (group.length >= 3) takeGroup(group.slice(0, 4));
  }
  // 2. 对子
  for (const k of sortedFaces) {
    const group = byFace.get(k).filter((c) => !used.has(c));
    if (group.length === 2) takeGroup(group);
  }
  // 3. 自然二七十、一二三
  const findSingle = (v, u) =>
    pool.find((c) => !used.has(c) && c.value === v && c.isUpper === u) || null;
  for (const u of [false, true]) {
    for (const triad of [
      [2, 7, 10],
      [1, 2, 3],
    ]) {
      const found = triad.map((v) => findSingle(v, u));
      if (found.every(Boolean)) takeGroup(found);
    }
  }
  // 4. 同数大小写合列
  const remByVal = new Map();
  for (const c of pool) {
    if (!used.has(c)) {
      if (!remByVal.has(c.value)) remByVal.set(c.value, []);
      remByVal.get(c.value).push(c);
    }
  }
  for (const v of Array.from(remByVal.keys()).sort((a, b) => a - b)) {
    const g = remByVal.get(v).sort((a, b) => (a.isUpper ? 1 : 0) - (b.isUpper ? 1 : 0));
    if (g.length >= 2) takeGroup(g.slice(0, 3));
  }
  // 5. 剩余单张同大小写相邻合列
  const leftovers = pool
    .filter((c) => !used.has(c))
    .sort((a, b) => (a.isUpper ? 1 : 0) - (b.isUpper ? 1 : 0) || a.value - b.value);

  let i = 0;
  while (i < leftovers.length) {
    if (
      i + 2 < leftovers.length &&
      leftovers[i].isUpper === leftovers[i + 1].isUpper &&
      leftovers[i + 1].isUpper === leftovers[i + 2].isUpper &&
      leftovers[i + 1].value === leftovers[i].value + 1 &&
      leftovers[i + 2].value === leftovers[i].value + 2
    ) {
      takeGroup(leftovers.slice(i, i + 3));
      i += 3;
    } else if (
      i + 1 < leftovers.length &&
      leftovers[i].isUpper === leftovers[i + 1].isUpper &&
      leftovers[i + 1].value - leftovers[i].value <= 2
    ) {
      takeGroup(leftovers.slice(i, i + 2));
      i += 2;
    } else {
      takeGroup([leftovers[i]]);
      i += 1;
    }
  }

  // 控制最大列数，保证手机横屏牌面宽大易点
  while (cols.length > 11) {
    const singles = [];
    for (let idx = 0; idx < cols.length; idx++) {
      if (cols[idx].length === 1) singles.push(idx);
    }
    if (singles.length < 2) break;
    cols[singles[0]].push(...cols[singles[1]]);
    cols.splice(singles[1], 1);
  }
  return cols;
}

export class TableRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.scale = 1;
    this.vw = 1360;
    this.vh = 760;
    this.cssW = 1360;
    this.cssH = 760;

    // 交互命中区（虚拟坐标系）
    this.cardBounds = []; // { idx, colIdx, x1, y1, x2, y2, card }
    this.colBounds = []; // { colIdx, x1, y1, x2, y2 }
    this.actionHitboxes = []; // { x1, y1, x2, y2, id, cb }
    this.handTopY = 440;
    this.handRect = [300, 440, 1060, 740];
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const cssW = Math.max(320, rect.width);
    const cssH = Math.max(200, rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, 3);

    this.cssW = cssW;
    this.cssH = cssH;

    // 自适应虚拟坐标空间：高度基准 760，宽度随横屏比例自然铺满
    const baseH = 760;
    const minW = 1140;
    const scaleH = cssH / baseH;
    const scaleW = cssW / minW;
    this.scale = Math.min(scaleH, scaleW);
    this.vw = cssW / this.scale;
    this.vh = cssH / this.scale;

    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
      this.canvas.width = targetW;
      this.canvas.height = targetH;
    }
    this.ctx.setTransform(dpr * this.scale, 0, 0, dpr * this.scale, 0, 0);
  }

  clientToVirtual(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: (clientX - rect.left) / this.scale,
      y: (clientY - rect.top) / this.scale,
    };
  }

  virtualYToCss(vy) {
    return vy * this.scale;
  }

  findActionAt(vx, vy) {
    for (const box of this.actionHitboxes) {
      if (vx >= box.x1 && vx <= box.x2 && vy >= box.y1 && vy <= box.y2) {
        return box;
      }
    }
    return null;
  }

  findCardAt(vx, vy) {
    for (let i = this.cardBounds.length - 1; i >= 0; i--) {
      const b = this.cardBounds[i];
      if (vx >= b.x1 && vx <= b.x2 && vy >= b.y1 && vy <= b.y2) {
        return b;
      }
    }
    return null;
  }

  findColAt(vx, vy) {
    for (const b of this.colBounds) {
      if (vx >= b.x1 - 8 && vx <= b.x2 + 8 && vy >= b.y1 - 36 && vy <= b.y2 + 16) {
        return b.colIdx;
      }
    }
    return null;
  }

  render(state) {
    this.resize();
    const ctx = this.ctx;
    const W = this.vw;
    const H = this.vh;

    this.cardBounds = [];
    this.colBounds = [];
    this.actionHitboxes = [];

    ctx.clearRect(0, 0, W, H);
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'center';

    // 1. 顶部背景房间与废牌托盘
    const topBarH = 54;
    ctx.fillStyle = COLORS.room;
    ctx.fillRect(0, 0, W, topBarH + 22);
    ctx.fillStyle = COLORS.roomDark;
    ctx.fillRect(0, 0, W, 6);

    const trayW = Math.min(280, Math.floor(W * 0.23));
    this._drawTopDiscardTray(
      ctx,
      W * 0.5 - trayW - 22,
      6,
      trayW,
      42,
      state.leftPlayer,
      state.game.discardPiles[state.leftPlayer.playerId] || [],
      '上家废牌'
    );
    this._drawTopDiscardTray(
      ctx,
      W * 0.5 + 22,
      6,
      trayW,
      42,
      state.rightPlayer,
      state.game.discardPiles[state.rightPlayer.playerId] || [],
      '下家废牌'
    );

    // 2. 暖金木框 + 酒红绒布桌面
    const padX = 16;
    const tableTop = topBarH;
    fillStrokeRounded(ctx, padX - 8, tableTop, W - padX * 2 + 16, H - tableTop + 14, 24, COLORS.railDark, COLORS.railHi, 2);
    fillStrokeRounded(ctx, padX - 2, tableTop + 6, W - padX * 2 + 4, H - tableTop + 12, 20, COLORS.rail, COLORS.railHi, 1);

    const feltGrad = ctx.createRadialGradient(W / 2, tableTop + (H - tableTop) * 0.38, 60, W / 2, H * 0.55, W * 0.65);
    feltGrad.addColorStop(0, COLORS.feltLight);
    feltGrad.addColorStop(0.55, COLORS.felt);
    feltGrad.addColorStop(1, COLORS.feltDark);
    fillStrokeRounded(ctx, padX + 12, tableTop + 18, W - padX * 2 - 24, H - tableTop - 8, 14, feltGrad, COLORS.feltDark, 3);
    fillStrokeRounded(ctx, padX + 22, tableTop + 28, W - padX * 2 - 44, H - tableTop - 36, 10, null, 'rgba(215,167,98,0.18)', 1.5);

    // 桌面淡水印
    ctx.fillStyle = 'rgba(72, 22, 31, 0.45)';
    ctx.font = `bold 82px ${CARD_FONT_FAMILY}`;
    ctx.fillText('大贰', W / 2, tableTop + 142);

    // 3. 底牌堆 + 局数胶囊
    const topCard = state.lastAction && state.lastAction.action === 'draw' ? state.lastAction.card : null;
    this._drawDeckCenter(ctx, W / 2, tableTop + 62, state.game.bottomCards.length, topCard);

    const dealer = state.game.players[state.game.dealerIndex];
    const pillText = `第 ${Math.max(1, state.game.roundNo)}/${state.game.totalRounds} 局  ·  底牌 ${state.game.bottomCards.length}  ·  庄: 玩家${dealer.playerId}`;
    const pillW = 310;
    fillStrokeRounded(ctx, W / 2 - pillW / 2, tableTop + 122, pillW, 28, 14, 'rgba(74, 26, 35, 0.92)', '#9b525e', 1.2);
    ctx.fillStyle = COLORS.gold;
    ctx.font = `bold 14px ${UI_FONT_FAMILY}`;
    ctx.fillText(pillText, W / 2, tableTop + 136);

    // 提示条
    if (state.promptText) {
      ctx.font = `600 14px ${UI_FONT_FAMILY}`;
      const textW = ctx.measureText(state.promptText).width;
      const hintW = Math.min(W * 0.62, Math.max(260, textW + 40));
      fillStrokeRounded(ctx, W / 2 - hintW / 2, tableTop + 158, hintW, 30, 15, 'rgba(58, 20, 28, 0.9)', '#884350', 1);
      ctx.fillStyle = COLORS.text;
      ctx.fillText(state.promptText, W / 2, tableTop + 173);
    }

    // 4. 左右 AI 座位与副露（及局末亮牌）
    this._drawAiSeat(ctx, state.leftPlayer, 'left', W, tableTop, state);
    this._drawAiSeat(ctx, state.rightPlayer, 'right', W, tableTop, state);

    // 5. 我的手牌（先计算手牌高度，供活动牌与按钮定位）
    this._drawHumanPublicMelds(ctx, W, H, state);
    this._drawHumanDiscards(ctx, W, H, state);
    this._drawHandColumns(ctx, W, H, state);

    // 6. 活跃摸牌 / 打出大字牌
    this._drawActiveTableCard(ctx, W, H, tableTop, state);

    // 7. 局末摊开剩余底牌
    if (state.showdownReport) {
      this._drawShowdownBottomCards(ctx, W, tableTop, state.showdownReport);
    }

    // 8. 吃碰招隆爆胡 书法印章
    if (state.stamp) {
      this._drawActionStamp(ctx, W, tableTop, state.stamp);
    }

    // 9. 右侧悬浮圆润书法操作按钮（胡/爆/过/出）
    this._drawActionButtons(ctx, W, H, state);

    // 10. 拖拽进行中的虚线出牌区、目标列高亮与浮空牌
    if (state.drag && state.drag.started) {
      this._drawDragOverlay(ctx, W, state);
    }
  }

  _drawTopDiscardTray(ctx, x, y, w, h, player, pile, title) {
    fillStrokeRounded(ctx, x, y, w, h, 8, '#1c3237', '#3c5e66', 1);
    if (!pile.length) {
      ctx.fillStyle = '#85a3aa';
      ctx.font = `12px ${UI_FONT_FAMILY}`;
      ctx.fillText(`${title} · 0`, x + w / 2, y + h / 2);
      return;
    }
    const size = 28;
    const gap = 3;
    const maxShow = Math.max(1, Math.floor((w - 14) / (size + gap)));
    const visible = pile.slice(-maxShow);
    let cx = x + 8;
    const cy = y + (h - size) / 2;
    visible.forEach((card, i) => {
      const isLast = i === visible.length - 1;
      this._drawMiniTile(ctx, cx, cy, size, card, false, isLast ? COLORS.gold : '#b8a68a', isLast ? 2 : 1);
      cx += size + gap;
    });
  }

  _drawDeckCenter(ctx, cx, cy, bottomCount, topCard) {
    const vw = 44;
    const vh = 92;
    const x0 = cx - vw / 2;
    const y0 = cy - vh / 2;
    ctx.fillStyle = '#3c161d';
    ctx.fillRect(x0 + 2, y0 + 3, vw, vh);
    fillStrokeRounded(ctx, x0, y0, vw, vh, 4, COLORS.card, '#cbbba0', 1);
    if (topCard) {
      ctx.fillStyle = topCard.isRed ? COLORS.redInk : COLORS.ink;
      ctx.font = `bold 24px ${CARD_FONT_FAMILY}`;
      ctx.fillText(topCard.char, cx, y0 + 18);
      ctx.fillText(topCard.char, cx, y0 + vh - 18);
    } else {
      ctx.fillStyle = '#9d8d76';
      ctx.font = `bold 20px ${CARD_FONT_FAMILY}`;
      ctx.fillText('大', cx, y0 + 18);
      ctx.fillText('贰', cx, y0 + vh - 18);
    }

    // 横压红花牌背
    const hw = 98;
    const hh = 32;
    const hx = cx - hw / 2;
    const hy = cy - hh / 2;
    ctx.fillStyle = '#3c161d';
    ctx.fillRect(hx + 2, hy + 3, hw, hh);
    fillStrokeRounded(ctx, hx, hy, hw, hh, 4, '#f7f1e3', '#cbbba0', 1);
    fillStrokeRounded(ctx, hx + 3, hy + 3, hw - 6, hh - 6, 3, COLORS.cardBack, '#e3a87b', 1);

    ctx.strokeStyle = 'rgba(240, 182, 160, 0.75)';
    ctx.lineWidth = 1;
    for (let dx = 14; dx < hw - 10; dx += 15) {
      ctx.beginPath();
      ctx.arc(hx + dx, cy, 3.2, 0, Math.PI * 2);
      ctx.stroke();
    }
  }

  _drawAiSeat(ctx, player, side, W, tableTop, state) {
    const isLeft = side === 'left';
    const boxW = 114;
    const boxH = 88;
    const x = isLeft ? 34 : W - 34 - boxW;
    const y = tableTop + 26;
    const active = player.playerId === state.activePlayerId;
    const isDealer = state.game.players[state.game.dealerIndex].playerId === player.playerId;

    fillStrokeRounded(
      ctx,
      x,
      y,
      boxW,
      boxH,
      11,
      COLORS.panel,
      active ? COLORS.gold : '#8f515b',
      active ? 3 : 1.2
    );

    const ax = x + boxW / 2;
    const ay = y + 24;
    ctx.beginPath();
    ctx.arc(ax, ay, 16, 0, Math.PI * 2);
    ctx.fillStyle = active ? '#914452' : '#5c2731';
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = active ? COLORS.gold : '#a8707a';
    ctx.stroke();

    ctx.fillStyle = COLORS.text;
    ctx.font = `bold 13px ${UI_FONT_FAMILY}`;
    ctx.fillText(`P${player.playerId}`, ax, ay);

    const role = isLeft ? '上家' : '下家';
    const persona =
      typeof state.game.getAiPersonality === 'function'
        ? state.game.getAiPersonality(player.playerId)
        : null;
    const badgeTag = persona ? `·${persona.badge}` : '';
    ctx.font = `bold 12px ${UI_FONT_FAMILY}`;
    ctx.fillText(`${role}${badgeTag} · P${player.playerId}`, ax, y + 52);

    const scoreStr = `${player.totalScore >= 0 ? '+' : ''}${player.totalScore}点 · ${player.rawCards.length}张`;
    ctx.fillStyle = player.totalScore > 0 ? COLORS.gold : COLORS.muted;
    ctx.font = `12px ${UI_FONT_FAMILY}`;
    ctx.fillText(scoreStr, ax, y + 71);

    if (isDealer) {
      const bx = isLeft ? x + boxW - 5 : x + 5;
      ctx.beginPath();
      ctx.arc(bx, y + 3, 12, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.accent;
      ctx.fill();
      ctx.strokeStyle = '#fff2c6';
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.fillStyle = COLORS.ink;
      ctx.font = `bold 12px ${UI_FONT_FAMILY}`;
      ctx.fillText('庄', bx, y + 3);
    }

    if (player.baopai) {
      const bx = isLeft ? x + 5 : x + boxW - 5;
      ctx.beginPath();
      ctx.arc(bx, y + 3, 12, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.danger;
      ctx.fill();
      ctx.strokeStyle = '#ffd0cc';
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.fillStyle = '#fff';
      ctx.font = `bold 12px ${UI_FONT_FAMILY}`;
      ctx.fillText('爆', bx, y + 3);
    }

    const deadXi = player.calculateDeadXi();
    const xiY = y + boxH + 19;
    let xiText = `${deadXi} 息`;
    if (state.showdownReport) {
      const scoreInfo = (state.showdownReport.scores || []).find(
        (s) => s.playerId === player.playerId
      );
      if (scoreInfo) {
        const d = scoreInfo.roundScore;
        xiText += d ? ` ${d > 0 ? '+' : ''}${d}` : ' ±0';
      }
    }
    ctx.fillStyle = COLORS.gold;
    ctx.font = `bold 15px ${UI_FONT_FAMILY}`;
    ctx.fillText(xiText, ax, xiY);

    // 竖列紧凑副露
    const tile = 30;
    const colGap = 4;
    const rowGap = 2;
    const startY = xiY + 22;
    const pubCount = player.publicCards.length;
    player.publicCards.forEach((group, gIdx) => {
      const kind = group[0];
      const cards = group.slice(1);
      const colX = isLeft
        ? 42 + gIdx * (tile + colGap)
        : W - 42 - tile - gIdx * (tile + colGap);
      ctx.fillStyle = COLORS.muted;
      ctx.font = `11px ${UI_FONT_FAMILY}`;
      ctx.fillText(SHORT_KIND[kind] || '', colX + tile / 2, startY - 9);
      cards.forEach((card, rIdx) => {
        const claimed =
          (kind === '吃牌' || kind === '碰牌' || kind === '招牌') && rIdx === cards.length - 1;
        this._drawMiniTile(ctx, colX, startY + rIdx * (tile + rowGap), tile, card, claimed);
      });
    });

    // 局末亮牌
    if (state.showdownReport) {
      this._drawAiShowdownHand(ctx, player, isLeft, W, startY, pubCount, tile, colGap, rowGap, state.showdownReport);
    }
  }

  _drawAiShowdownHand(ctx, player, isLeft, W, startY, pubCount, tile, colGap, rowGap, report) {
    const settlement = report.settlement;
    const isWinner = settlement && settlement.winner === player.playerId;
    const winningCard = isWinner ? settlement.winningCard : null;

    const cards = [...player.rawCards];
    if (winningCard && !cards.includes(winningCard)) {
      const inPublic = player.publicCards.some((g) => g.slice(1).includes(winningCard));
      if (!inPublic) cards.push(winningCard);
    }
    if (!cards.length) return;

    const cols = [];
    if (isWinner && settlement.groups) {
      const pubSet = new Set(player.publicCards.flatMap((g) => g.slice(1)));
      for (const grp of settlement.groups) {
        const gCards = grp.cards.filter((x) => !pubSet.has(x));
        if (gCards.length) cols.push(gCards);
      }
    }
    if (!cols.length) {
      const ordered = [...cards].sort(
        (a, b) => a.value - b.value || (a.isUpper ? 1 : 0) - (b.isUpper ? 1 : 0)
      );
      for (let i = 0; i < ordered.length; i += 3) {
        cols.push(ordered.slice(i, i + 3));
      }
    }

    const offsetCols = pubCount + (pubCount ? 1 : 0);
    const baseX = isLeft
      ? 42 + offsetCols * (tile + colGap)
      : W - 42 - tile - offsetCols * (tile + colGap);

    ctx.save();
    ctx.textAlign = isLeft ? 'left' : 'right';
    ctx.fillStyle = isWinner ? COLORS.gold : COLORS.teal;
    ctx.font = `bold 12px ${UI_FONT_FAMILY}`;
    ctx.fillText(
      `${isWinner ? '胡牌暗牌' : '亮牌'}(${cards.length}张)`,
      isLeft ? baseX : baseX + tile,
      startY - 12
    );
    ctx.restore();

    cols.forEach((col, colI) => {
      const colX = isLeft
        ? baseX + colI * (tile + colGap)
        : baseX - colI * (tile + colGap);
      if (isLeft && colX + tile > W * 0.46) return;
      if (!isLeft && colX < W * 0.54) return;
      col.forEach((card, rI) => {
        const isWin = winningCard && card === winningCard;
        this._drawMiniTile(
          ctx,
          colX,
          startY + rI * (tile + rowGap),
          tile,
          card,
          false,
          isWin ? COLORS.gold : '#b8a68a',
          isWin ? 2.2 : 1
        );
      });
    });
  }

  _drawShowdownBottomCards(ctx, W, tableTop, report) {
    const rem = report.remainingBottom || [];
    const yTitle = tableTop + 206;
    if (!rem.length) {
      ctx.fillStyle = COLORS.muted;
      ctx.font = `13px ${UI_FONT_FAMILY}`;
      ctx.fillText('底牌已全部摸完（0 张）', W / 2, yTitle);
      return;
    }
    ctx.fillStyle = COLORS.gold;
    ctx.font = `bold 13px ${UI_FONT_FAMILY}`;
    ctx.fillText(`剩余底牌摊开（${rem.length} 张）`, W / 2, yTitle);

    const tile = 28;
    const gap = 3;
    const maxPerRow = Math.min(10, Math.max(5, Math.floor((W * 0.36) / (tile + gap))));
    for (let r = 0; r < 3; r++) {
      const row = rem.slice(r * maxPerRow, (r + 1) * maxPerRow);
      if (!row.length) break;
      const rowW = row.length * tile + (row.length - 1) * gap;
      const rx = W / 2 - rowW / 2;
      const ry = yTitle + 14 + r * (tile + gap);
      row.forEach((card, idx) => {
        this._drawMiniTile(ctx, rx + idx * (tile + gap), ry, tile, card);
      });
    }
  }

  _drawActiveTableCard(ctx, W, H, tableTop, state) {
    if (state.showdownReport || !state.lastAction) return;
    const { action, playerId, card } = state.lastAction;
    if (!card || (action !== 'draw' && action !== 'discard')) return;

    const isDraw = action === 'draw';
    const isAutoDrop = action === 'discard' && card === state.lastDrawnCard;
    const badge = isDraw ? '摸到' : isAutoDrop ? '丢出' : '打出';
    const outline = isDraw ? COLORS.gold : '#e89454';
    const cw = isDraw ? 60 : 54;
    const ch = isDraw ? 128 : 114;
    const yShift = isDraw ? 0 : 14;

    if (playerId === state.leftPlayer.playerId) {
      this._drawTallActiveCard(ctx, 174, tableTop + 44 + yShift, cw, ch, card, badge, outline);
    } else if (playerId === state.rightPlayer.playerId) {
      this._drawTallActiveCard(ctx, W - 174 - cw, tableTop + 44 + yShift, cw, ch, card, badge, outline);
    } else {
      let cardY = tableTop + 206 + yShift;
      let cardX = W / 2 - cw / 2;
      if (state.chiOverlayVisible) {
        cardX = Math.max(190, W * 0.25 - cw / 2);
        cardY = Math.min(cardY, this.handTopY - ch - 20);
      }
      this._drawTallActiveCard(ctx, cardX, cardY, cw, ch, card, `你 · ${badge}`, outline);
    }
  }

  _drawHumanPublicMelds(ctx, W, H, state) {
    const human = state.humanPlayer;
    const deadXi = human.calculateDeadXi();
    const kanXi = human.calculateHandKanXi();
    const baseY = H - 20;
    const startX = 42;

    ctx.save();
    ctx.textAlign = 'left';
    if (!human.publicCards.length) {
      ctx.fillStyle = '#d3a5ad';
      ctx.font = `bold 14px ${UI_FONT_FAMILY}`;
      ctx.fillText(`明息 ${deadXi} · 暗坎 ${kanXi}`, startX, baseY - 24);
      ctx.restore();
      return;
    }

    const tile = 32;
    const colGap = 4;
    const rowGap = 2;
    const maxRows = Math.max(...human.publicCards.map((g) => g.length - 1));
    const topY = baseY - maxRows * (tile + rowGap);
    ctx.fillStyle = COLORS.gold;
    ctx.font = `bold 15px ${UI_FONT_FAMILY}`;
    ctx.fillText(`${deadXi} 息${kanXi ? ` (+暗坎${kanXi})` : ''}`, startX, topY - 22);
    ctx.restore();

    human.publicCards.forEach((group, gIdx) => {
      const kind = group[0];
      const cards = group.slice(1);
      const colX = startX + gIdx * (tile + colGap);
      const colTop = baseY - cards.length * (tile + rowGap);
      ctx.fillStyle = COLORS.muted;
      ctx.font = `11px ${UI_FONT_FAMILY}`;
      ctx.fillText(SHORT_KIND[kind] || '', colX + tile / 2, colTop - 9);
      cards.forEach((card, rIdx) => {
        const claimed =
          (kind === '吃牌' || kind === '碰牌' || kind === '招牌') && rIdx === cards.length - 1;
        this._drawMiniTile(ctx, colX, colTop + rIdx * (tile + rowGap), tile, card, claimed);
      });
    });
  }

  _drawHumanDiscards(ctx, W, H, state) {
    const pile = state.game.discardPiles[state.humanPlayer.playerId] || [];
    if (!pile.length) return;
    const tile = 30;
    const gap = 3;
    const maxRows = 5;
    const rightX = W - 42 - tile;
    const baseY = H - 20 - tile;
    const recent = pile.slice(-15);
    recent.forEach((card, idx) => {
      const col = Math.floor(idx / maxRows);
      const row = idx % maxRows;
      const x = rightX - col * (tile + gap);
      const y = baseY - row * (tile + gap);
      const isLast = idx === recent.length - 1;
      this._drawMiniTile(ctx, x, y, tile, card, false, isLast ? COLORS.gold : '#b8a68a', isLast ? 2 : 1);
    });
  }

  _drawHandColumns(ctx, W, H, state) {
    const cols = state.columns;
    if (!cols || cols.length === 0) {
      ctx.fillStyle = COLORS.muted;
      ctx.font = `16px ${UI_FONT_FAMILY}`;
      ctx.fillText('手牌为空', W / 2, H - 76);
      this.handTopY = H - 140;
      this.handRect = [W / 2 - 120, H - 140, W / 2 + 120, H - 20];
      return;
    }

    const numCols = cols.length;
    const maxHandW = Math.max(540, W - 440);
    const gap = 5;
    const cardW = Math.min(76, Math.max(48, Math.floor((maxHandW - Math.max(0, numCols - 1) * gap) / numCols)));
    const stepY = Math.max(54, Math.min(68, Math.floor(cardW * 0.94)));
    const bottomH = Math.max(68, Math.min(86, Math.floor(cardW * 1.18)));

    const totalW = numCols * cardW + Math.max(0, numCols - 1) * gap;
    const startX = (W - totalW) / 2;
    const baselineY = H - 18;

    const maxColCards = Math.max(...cols.map((c) => c.length));
    const maxColH = bottomH + Math.max(0, maxColCards - 1) * stepY;
    this.handTopY = baselineY - maxColH;
    this.handRect = [startX, this.handTopY, startX + totalW, baselineY];

    if (state.discardMode && !state.chiOverlayVisible && state.selectedCardIdx === null) {
      const cueX = Math.min(W - 120, startX + totalW + 96);
      const cueY = baselineY - 108;
      ctx.fillStyle = 'rgba(240, 200, 105, 0.85)';
      ctx.font = `bold 14px ${UI_FONT_FAMILY}`;
      ctx.fillText('↑ 上滑即可出牌', cueX, cueY - 10);
      ctx.fillStyle = COLORS.muted;
      ctx.font = `12px ${UI_FONT_FAMILY}`;
      ctx.fillText('或轻点两次打出', cueX, cueY + 12);
    }

    cols.forEach((col, colIdx) => {
      const cx = startX + colIdx * (cardW + gap);
      const n = col.length;
      const colTop = baselineY - bottomH - (n - 1) * stepY;
      this.colBounds.push({ colIdx, x1: cx, y1: colTop, x2: cx + cardW, y2: baselineY });

      col.forEach((card, k) => {
        const idx = state.handCards.indexOf(card);
        const isBottom = k === n - 1;
        const h = isBottom ? bottomH : stepY + 6;
        let y = colTop + k * stepY;
        const lifted = idx === state.selectedCardIdx;
        if (lifted) y -= 12;

        // 正在拖拽这张牌时原位半透明
        const isDraggingThis = state.drag && state.drag.started && state.drag.idx === idx;
        ctx.save();
        if (isDraggingThis) ctx.globalAlpha = 0.28;

        let outline = COLORS.cardEdge;
        let ow = 1.2;
        if (state.coachEnabled && state.coachActive && state.coachFaces.has(faceKey(card))) {
          outline = COLORS.teal;
          ow = 3.2;
        }
        if (lifted) {
          outline = COLORS.gold;
          ow = 3.5;
        }

        this._drawHandTile(ctx, cx, y, cardW, h, card, outline, ow, isBottom, lifted);
        ctx.restore();

        this.cardBounds.push({
          idx,
          colIdx,
          card,
          x1: cx,
          y1: y,
          x2: cx + cardW,
          y2: y + (isBottom ? bottomH : stepY),
        });
      });
    });
  }

  _drawActionStamp(ctx, W, tableTop, stamp) {
    const { text, color, side } = stamp;
    let sx = W / 2;
    let sy = tableTop + 230;
    if (side === 'left') {
      sx = 265;
      sy = tableTop + 150;
    } else if (side === 'right') {
      sx = W - 265;
      sy = tableTop + 150;
    } else if (side === 'bottom') {
      sx = W / 2;
      sy = Math.max(tableTop + 210, this.handTopY - 52);
    }
    ctx.save();
    ctx.font = `bold 64px ${CARD_FONT_FAMILY}`;
    ctx.fillStyle = '#2c0e13';
    for (const [dx, dy] of [
      [-2, 3],
      [2, 3],
      [0, 4],
    ]) {
      ctx.fillText(text, sx + dx, sy + dy);
    }
    ctx.fillStyle = color;
    ctx.fillText(text, sx, sy);
    ctx.restore();
  }

  _drawActionButtons(ctx, W, H, state) {
    const specs = [];
    if (
      state.discardMode &&
      state.selectedCardIdx !== null &&
      state.selectedCardIdx >= 0 &&
      state.selectedCardIdx < state.handCards.length
    ) {
      const card = state.handCards[state.selectedCardIdx];
      specs.push({
        id: 'discard',
        glyph: '出',
        bg: COLORS.accent,
        fg: COLORS.ink,
        sub: `打出${card.char}`,
        payload: card,
      });
    } else {
      const styles = {
        hu: { glyph: '胡', bg: COLORS.danger, fg: '#fff5dc', sub: '胡牌' },
        baopai: { glyph: '爆', bg: COLORS.accent, fg: COLORS.ink, sub: '爆牌+1档' },
        pass: { glyph: '过', bg: '#2c2225', fg: '#e8dedf', sub: '跳过' },
      };
      for (const name of state.currentButtons) {
        if (styles[name]) {
          specs.push({ id: name, ...styles[name], payload: null });
        }
      }
    }
    if (!specs.length) return;

    const r = 42;
    const gap = 22;
    const handRight = this.handRect[2];
    const startX = Math.min(
      W - 108 - (specs.length - 1) * (r * 2 + gap),
      Math.max(handRight + 68, W * 0.72)
    );
    const cy = H - 114;

    specs.forEach((spec, i) => {
      const cx = startX + i * (r * 2 + gap);
      // 投影
      ctx.beginPath();
      ctx.arc(cx + 2, cy + 4, r, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(42, 12, 18, 0.7)';
      ctx.fill();

      // 圆形按钮
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fillStyle = spec.bg;
      ctx.fill();
      ctx.lineWidth = 2.6;
      ctx.strokeStyle = COLORS.gold;
      ctx.stroke();

      ctx.fillStyle = spec.fg;
      ctx.font = `bold 36px ${CARD_FONT_FAMILY}`;
      ctx.fillText(spec.glyph, cx, cy - 1);

      ctx.fillStyle = COLORS.gold;
      ctx.font = `bold 13px ${UI_FONT_FAMILY}`;
      ctx.fillText(spec.sub, cx, cy + r + 17);

      this.actionHitboxes.push({
        id: spec.id,
        payload: spec.payload,
        x1: cx - r - 6,
        y1: cy - r - 6,
        x2: cx + r + 6,
        y2: cy + r + 6,
      });
    });
  }

  _drawDragOverlay(ctx, W, state) {
    const { drag } = state;
    const card = state.handCards[drag.idx];
    if (!card) return;

    const throwY = this.handTopY - 34;
    const inThrowZone = state.discardMode && drag.cy < throwY;

    if (state.discardMode) {
      ctx.save();
      ctx.setLineDash([10, 7]);
      ctx.strokeStyle = inThrowZone ? COLORS.gold : 'rgba(200, 130, 140, 0.7)';
      ctx.lineWidth = inThrowZone ? 3 : 1.8;
      ctx.beginPath();
      ctx.moveTo(150, throwY);
      ctx.lineTo(W - 150, throwY);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = inThrowZone ? COLORS.gold : COLORS.muted;
      ctx.font = `bold 16px ${UI_FONT_FAMILY}`;
      ctx.fillText(
        inThrowZone ? `松手打出「${card.char}」` : '向上拖过虚线即可出牌',
        W / 2,
        throwY - 18
      );
    }

    if (!inThrowZone) {
      const targetCol = this.findColAt(drag.cx, drag.cy);
      if (targetCol !== null) {
        const colBox = this.colBounds.find((b) => b.colIdx === targetCol);
        if (colBox) {
          ctx.save();
          ctx.setLineDash([6, 4]);
          ctx.strokeStyle = COLORS.gold;
          ctx.lineWidth = 2.5;
          ctx.strokeRect(
            colBox.x1 - 3,
            colBox.y1 - 3,
            colBox.x2 - colBox.x1 + 6,
            colBox.y2 - colBox.y1 + 6
          );
          ctx.restore();
        }
      }
    }

    const w = 72;
    const h = 86;
    const gx = drag.cx - w / 2;
    const gy = drag.cy - h / 2 - 14;
    this._drawHandTile(
      ctx,
      gx,
      gy,
      w,
      h,
      card,
      inThrowZone ? COLORS.gold : COLORS.accent,
      3.5,
      true,
      true
    );
  }

  _drawHandTile(ctx, x, y, w, h, card, outline, outlineWidth, isBottom, lifted) {
    // 投影
    fillStrokeRounded(ctx, x + 2, y + 3, w, h, 6, 'rgba(54, 18, 25, 0.65)');
    // 牌身
    fillStrokeRounded(
      ctx,
      x,
      y,
      w,
      h,
      6,
      lifted ? COLORS.cardLifted : COLORS.card,
      outline || COLORS.cardEdge,
      outlineWidth || 1.2
    );
    // 细内框
    if (w >= 44) {
      fillStrokeRounded(ctx, x + 3, y + 3, w - 6, h - 6, 4, null, '#eadfca', 1);
    }
    ctx.fillStyle = card.isRed ? COLORS.redInk : COLORS.ink;
    const fontSize = Math.max(24, Math.min(44, Math.round(w * 0.62)));
    ctx.font = `bold ${fontSize}px ${CARD_FONT_FAMILY}`;
    ctx.fillText(card.char, x + w / 2, y + h * (isBottom ? 0.45 : 0.47));

    if (isBottom && h >= 64) {
      ctx.fillStyle = '#c5b296';
      ctx.font = `10px ${UI_FONT_FAMILY}`;
      ctx.fillText('· • ·', x + w / 2, y + h - 9);
    }
  }

  _drawMiniTile(ctx, x, y, size, card, claimed = false, outline = '#bba98d', outlineWidth = 1) {
    ctx.fillStyle = 'rgba(52, 18, 24, 0.65)';
    ctx.fillRect(x + 1.5, y + 1.5, size, size);
    fillStrokeRounded(
      ctx,
      x,
      y,
      size,
      size,
      3.5,
      claimed ? COLORS.cardClaim : COLORS.card,
      outline,
      outlineWidth
    );
    ctx.fillStyle = card.isRed ? COLORS.redInk : COLORS.ink;
    const fontSize = Math.max(14, Math.round(size * 0.68));
    ctx.font = `bold ${fontSize}px ${CARD_FONT_FAMILY}`;
    ctx.fillText(card.char, x + size / 2, y + size / 2 + 1);
  }

  _drawTallActiveCard(ctx, x, y, w, h, card, badge, outline) {
    const border = outline || COLORS.gold;
    fillStrokeRounded(ctx, x + 3, y + 5, w, h, 7, 'rgba(46, 15, 20, 0.72)');
    fillStrokeRounded(ctx, x, y, w, h, 7, '#fbf6ea', border, 3);
    fillStrokeRounded(ctx, x + 4, y + 4, w - 8, h - 8, 5, null, '#e2d4b8', 1);

    ctx.fillStyle = card.isRed ? COLORS.redInk : COLORS.ink;
    const fontSize = Math.max(24, Math.round(w * 0.58));
    ctx.font = `bold ${fontSize}px ${CARD_FONT_FAMILY}`;
    ctx.fillText(card.char, x + w / 2, y + h * 0.28);

    ctx.strokeStyle = '#e5d8bf';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x + 8, y + h * 0.5);
    ctx.lineTo(x + w - 8, y + h * 0.5);
    ctx.stroke();

    ctx.fillText(card.char, x + w / 2, y + h * 0.72);

    if (badge) {
      ctx.fillStyle = border;
      ctx.font = `bold 13px ${UI_FONT_FAMILY}`;
      ctx.fillText(badge, x + w / 2, y - 14);
    }
  }
}
