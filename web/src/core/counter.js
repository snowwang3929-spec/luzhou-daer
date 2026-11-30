// ==========================================
// 泸州大贰 - 零作弊实战记牌助手计算模块
// ==========================================

import { Card, faceIndexOf } from './card.js';

export function computeCardCounterState(game, player, activeCard = null) {
  const ps = game._aiPublicState(player, activeCard);

  const handCounts = new Uint8Array(20);
  for (const c of player.rawCards) {
    handCounts[faceIndexOf(c.value, c.isUpper)]++;
  }

  const waitingFaces = new Set();
  const waitingSummary = [];
  if (player.rawCards.length > 0) {
    for (const [v, u, rem, xi, tier] of player.getWaitingDetails(ps)) {
      waitingFaces.add(faceIndexOf(v, u));
      waitingSummary.push({ card: new Card(v, u), rem, xi, tier });
    }
  }

  const entries = [];
  const deadCards = [];
  const thinCards = [];
  let totalSeenTable = 0;

  for (const upper of [false, true]) {
    for (let value = 1; value <= 10; value++) {
      const idx = faceIndexOf(value, upper);
      const seen = ps.visibleCounts[idx];
      const unseen = Math.max(0, 4 - seen);
      const inHand = handCounts[idx];
      const onTable = Math.max(0, seen - inHand);
      totalSeenTable += onTable;
      const card = new Card(value, upper);
      const isWait = waitingFaces.has(idx);
      const isBanned = player.passedChi.has(idx);
      if (unseen === 0) deadCards.push(card);
      else if (unseen === 1) thinCards.push(card);
      entries.push({
        card,
        value,
        isUpper: upper,
        seen,
        unseen,
        inHand,
        onTable,
        isWait,
        isBanned,
      });
    }
  }

  return {
    bottomCount: ps.bottomCount,
    totalSeenTable,
    entries,
    deadCards,
    thinCards,
    waitingSummary,
  };
}
