// ==========================================
// 泸州大贰 - 胡牌判定与活息计算核心算法
// ==========================================

import { faceIndexOf } from './card.js';
import {
  MIN_HU_XI,
  SEQUENCE_SCORE,
  getGroupXi,
  getSameCardScore,
  isRedValue,
} from './rules.js';

function sequenceXi(startValue, isUpper) {
  if (startValue === 1) {
    return isUpper ? SEQUENCE_SCORE.big_123 : SEQUENCE_SCORE.small_123;
  }
  return 0;
}

function kanXi(value, isUpper) {
  return getSameCardScore(isUpper, isRedValue(value), 1);
}

function countsOf(cards) {
  const counts = new Uint8Array(20);
  for (const c of cards) {
    counts[faceIndexOf(c.value, c.isUpper)]++;
  }
  return counts;
}

function winningTripletFace(handCards, counts, winningCard) {
  if (!winningCard || !handCards.includes(winningCard)) {
    return -1;
  }
  const idx = faceIndexOf(winningCard.value, winningCard.isUpper);
  return counts[idx] === 3 ? idx : -1;
}

function tripletXi(idx, winningFace) {
  const value = (idx >> 1) + 1;
  const isUpper = (idx & 1) === 1;
  if (idx === winningFace) {
    return getSameCardScore(isUpper, isRedValue(value), 0);
  }
  return kanXi(value, isUpper);
}

function firstNonZero(counts) {
  for (let i = 0; i < 20; i++) {
    if (counts[i] > 0) return i;
  }
  return -1;
}

function stateKey(counts, stillNeedPair) {
  let key = stillNeedPair ? '1' : '0';
  for (let i = 0; i < 20; i++) {
    key += counts[i];
  }
  return key;
}

function iterOptions(firstIdx, counts, stillNeedPair, winningFace) {
  const options = [];
  const n = counts[firstIdx];
  const v = (firstIdx >> 1) + 1;
  const u = (firstIdx & 1) === 1;

  if (stillNeedPair && n >= 2) {
    options.push(['将', [firstIdx, firstIdx], 0, false]);
  }
  if (n >= 3) {
    const kind = firstIdx === winningFace ? '碰牌' : '坎';
    options.push([kind, [firstIdx, firstIdx, firstIdx], tripletXi(firstIdx, winningFace), stillNeedPair]);
  }
  if (v <= 8 && counts[firstIdx + 2] > 0 && counts[firstIdx + 4] > 0) {
    options.push(['顺子', [firstIdx, firstIdx + 2, firstIdx + 4], sequenceXi(v, u), stillNeedPair]);
  }
  if (v === 2) {
    const idx7 = faceIndexOf(7, u);
    const idx10 = faceIndexOf(10, u);
    if (counts[idx7] > 0 && counts[idx10] > 0) {
      const xi = u ? SEQUENCE_SCORE.big_2710 : SEQUENCE_SCORE.small_2710;
      options.push(['二七十', [firstIdx, idx7, idx10], xi, stillNeedPair]);
    }
  }
  const oppIdx = firstIdx ^ 1;
  const oppN = counts[oppIdx];
  if (oppN > 0) {
    if (n >= 2 && oppN >= 1) {
      options.push(['大小搭', [firstIdx, firstIdx, oppIdx], 0, stillNeedPair]);
    }
    if (n >= 1 && oppN >= 2) {
      options.push(['大小搭', [firstIdx, oppIdx, oppIdx], 0, stillNeedPair]);
    }
  }
  return options;
}

function extractLockedKans(counts, winningFaceIdx) {
  // 手中原有 3 张完全相同的牌构成暗坎，胡牌拆牌时绝不可拆开
  const lockedFaces = [];
  let lockedXi = 0;
  for (let i = 0; i < 20; i++) {
    const preCount = counts[i] - (i === winningFaceIdx ? 1 : 0);
    if (preCount === 3) {
      counts[i] -= 3;
      const v = (i >> 1) + 1;
      const u = (i & 1) === 1;
      const xi = kanXi(v, u);
      lockedFaces.push([i, xi]);
      lockedXi += xi;
    }
  }
  return [lockedFaces, lockedXi];
}

export function bestLiveXiSplit(handCards, needPair, winningCard = null) {
  if (handCards.length % 3 !== (needPair ? 2 : 0)) {
    return [false, 0];
  }
  const counts = countsOf(handCards);
  const winningFace = winningTripletFace(handCards, counts, winningCard);
  const winIdx =
    winningCard && handCards.includes(winningCard)
      ? faceIndexOf(winningCard.value, winningCard.isUpper)
      : -1;
  const [, lockedXi] = extractLockedKans(counts, winIdx);
  const memo = new Map();

  function dfs(cnt, stillNeedPair) {
    const first = firstNonZero(cnt);
    if (first === -1) {
      return [!stillNeedPair, 0];
    }
    const key = stateKey(cnt, stillNeedPair);
    const cached = memo.get(key);
    if (cached !== undefined) return cached;

    let bestOk = false;
    let bestXi = 0;
    const options = iterOptions(first, cnt, stillNeedPair, winningFace);
    for (const [, faces, groupXi, nextNeedPair] of options) {
      for (const f of faces) cnt[f]--;
      const [ok, xi] = dfs(cnt, nextNeedPair);
      for (const f of faces) cnt[f]++;
      if (ok && (!bestOk || xi + groupXi > bestXi)) {
        bestOk = true;
        bestXi = xi + groupXi;
      }
    }
    const res = [bestOk, bestXi];
    memo.set(key, res);
    return res;
  }

  const [ok, xi] = dfs(counts, Boolean(needPair));
  return ok ? [true, xi + lockedXi] : [false, 0];
}

export function bestLiveXiSplitWithPlan(
  handCards,
  needPair,
  requireAllXi = false,
  winningCard = null
) {
  if (handCards.length % 3 !== (needPair ? 2 : 0)) {
    return [false, 0, []];
  }
  const counts = countsOf(handCards);
  const winningFace = winningTripletFace(handCards, counts, winningCard);
  const winIdx =
    winningCard && handCards.includes(winningCard)
      ? faceIndexOf(winningCard.value, winningCard.isUpper)
      : -1;
  const [lockedFaces, lockedXi] = extractLockedKans(counts, winIdx);
  const memo = new Map();

  function dfs(cnt, stillNeedPair) {
    const first = firstNonZero(cnt);
    if (first === -1) {
      return [!stillNeedPair, 0, []];
    }
    const key = stateKey(cnt, stillNeedPair);
    const cached = memo.get(key);
    if (cached !== undefined) return cached;

    let best = [false, 0, []];
    const options = iterOptions(first, cnt, stillNeedPair, winningFace);
    for (const [kind, faces, groupXi, nextNeedPair] of options) {
      if (requireAllXi && groupXi === 0 && kind !== '将') {
        continue;
      }
      for (const f of faces) cnt[f]--;
      const [ok, xi, groups] = dfs(cnt, nextNeedPair);
      for (const f of faces) cnt[f]++;
      if (ok && (!best[0] || xi + groupXi > best[1])) {
        best = [true, xi + groupXi, [[kind, faces, groupXi], ...groups]];
      }
    }
    memo.set(key, best);
    return best;
  }

  const [ok, xi, faceGroups] = dfs(counts, Boolean(needPair));
  if (!ok) return [false, 0, []];

  const available = Array.from({ length: 20 }, () => []);
  for (const card of handCards) {
    available[faceIndexOf(card.value, card.isUpper)].push(card);
  }
  const lockedGroups = lockedFaces.map(([f, groupXi]) => ({
    kind: '坎',
    cards: [available[f].pop(), available[f].pop(), available[f].pop()],
    xi: groupXi,
  }));
  const solvedGroups = faceGroups.map(([kind, faces, groupXi]) => ({
    kind,
    cards: faces.map((f) => available[f].pop()),
    xi: groupXi,
  }));
  return [true, xi + lockedXi, [...lockedGroups, ...solvedGroups]];
}

export function needPairOf(publicGroups) {
  for (const group of publicGroups) {
    if (group[0] === '招牌' || group[0] === '隆牌') {
      return true;
    }
  }
  return false;
}

class CardStub {
  constructor(value, isUpper) {
    this.value = value;
    this.isUpper = isUpper;
  }
}

export function isReady(handCards, publicGroups) {
  let deadXi = 0;
  for (const group of publicGroups) {
    deadXi += getGroupXi(group[0], group.slice(1));
  }
  const needPair = needPairOf(publicGroups);
  const handCounts = countsOf(handCards);
  const knownCounts = new Uint8Array(handCounts);
  for (const group of publicGroups) {
    for (let i = 1; i < group.length; i++) {
      const c = group[i];
      knownCounts[faceIndexOf(c.value, c.isUpper)]++;
    }
  }

  for (let v = 1; v <= 10; v++) {
    for (const u of [false, true]) {
      const idx = faceIndexOf(v, u);
      if (knownCounts[idx] >= 4) continue;
      const stub = new CardStub(v, u);
      // 1) 手中有坎(3张)，第4张只能凑成招牌胡（不可拆坎或当单张吃顺）
      if (handCounts[idx] === 3) {
        let removed = 0;
        const remaining = [];
        for (const c of handCards) {
          if (removed < 3 && c.value === v && c.isUpper === u) {
            removed++;
          } else {
            remaining.push(c);
          }
        }
        const [ok, liveXi] = bestLiveXiSplit(remaining, true);
        if (ok) {
          const zhaoXi = getSameCardScore(u, isRedValue(v), 2);
          if (deadXi + zhaoXi + liveXi >= MIN_HU_XI) {
            return true;
          }
        }
        continue;
      }
      // 2) 待牌直接加入手牌拆分（原有对子 + 待牌按碰计息）
      const [ok, liveXi] = bestLiveXiSplit([...handCards, stub], needPair, stub);
      if (ok && deadXi + liveXi >= MIN_HU_XI) {
        return true;
      }
    }
  }
  return false;
}
