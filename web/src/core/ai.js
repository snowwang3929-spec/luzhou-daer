// ==========================================
// 泸州大贰 - 数牌与多性格 AI 决策模块
// ==========================================

import { Card, compareTuples, faceIndexOf } from './card.js';
import {
  SEQUENCE_SCORE,
  TIER_TO_POINTS,
  getGroupXi,
  getRedBonus,
  getSameCardScore,
  isRedValue,
} from './rules.js';

export class PublicState {
  constructor(visibleCounts, bottomCount = 20) {
    this.visibleCounts = visibleCounts; // Uint8Array(20)
    this.bottomCount = bottomCount;
  }

  static fromCards(visibleCards, bottomCount = 20) {
    const counts = new Uint8Array(20);
    const seen = new Set();
    for (const card of visibleCards) {
      if (!seen.has(card)) {
        seen.add(card);
        counts[faceIndexOf(card.value, card.isUpper)]++;
      }
    }
    return new PublicState(counts, bottomCount);
  }

  unseen(value, isUpper) {
    return Math.max(0, 4 - this.visibleCounts[faceIndexOf(value, isUpper)]);
  }
}

export const AI_PERSONALITIES = Object.freeze({
  balanced: Object.freeze({
    key: 'balanced',
    name: '均衡国手',
    badge: '均衡',
    description: '兼顾听牌活张与胡牌点数，进退均衡',
    waitMode: 'balanced',
    xiWeight: 0.7,
    heldKanBonus: 30.0,
    partialWeight: 1.6,
    pairBonus: 0.0,
    redBonusWeight: 0.0,
    chiBias: 0.0,
    zeroXiChiPenalty: 0.0,
    allXiBreakPenalty: 0.0,
    addedXiChiBonus: 0.0,
    baopaiMinCopies: 1,
  }),
  fast: Object.freeze({
    key: 'fast',
    name: '闪电快胡',
    badge: '快胡',
    description: '专抢多面活张听牌，积极吃牌提速截胡',
    waitMode: 'fast',
    xiWeight: 0.45,
    heldKanBonus: 27.0,
    partialWeight: 1.9,
    pairBonus: 0.0,
    redBonusWeight: 0.0,
    chiBias: 3.5,
    zeroXiChiPenalty: 0.0,
    allXiBreakPenalty: 0.0,
    addedXiChiBonus: 0.0,
    baopaiMinCopies: 2,
  }),
  big: Object.freeze({
    key: 'big',
    name: '大牌赌红',
    badge: '大牌',
    description: '死守二七十、暗坎与红字卡点，冲高档大番',
    waitMode: 'big',
    xiWeight: 1.55,
    heldKanBonus: 36.0,
    partialWeight: 1.35,
    pairBonus: 0.0,
    redBonusWeight: 3.2,
    chiBias: -2.0,
    zeroXiChiPenalty: 7.5,
    allXiBreakPenalty: 8.0,
    addedXiChiBonus: 0.65,
    baopaiMinCopies: 1,
  }),
  stealth: Object.freeze({
    key: 'stealth',
    name: '沉稳闷牌',
    badge: '闷牌',
    description: '少吃牌少露底，重暗坎与对子，伺机憋大听',
    waitMode: 'balanced',
    xiWeight: 1.0,
    heldKanBonus: 36.0,
    partialWeight: 1.45,
    pairBonus: 2.5,
    redBonusWeight: 0.0,
    chiBias: -6.5,
    zeroXiChiPenalty: 7.5,
    allXiBreakPenalty: 4.0,
    addedXiChiBonus: 0.2,
    baopaiMinCopies: 3,
  }),
});

export const DEFAULT_PERSONALITY = AI_PERSONALITIES.balanced;

export function resolvePersonality(personality) {
  if (personality === null || personality === undefined) {
    return DEFAULT_PERSONALITY;
  }
  if (typeof personality === 'object' && personality.key && AI_PERSONALITIES[personality.key]) {
    return personality;
  }
  if (typeof personality === 'string' && Object.prototype.hasOwnProperty.call(AI_PERSONALITIES, personality)) {
    return AI_PERSONALITIES[personality];
  }
  throw new Error(`未知 AI 性格: ${personality}`);
}

let _cachedPatterns = null;

export function getMeldPatterns() {
  if (_cachedPatterns !== null) return _cachedPatterns;
  const patterns = [];
  for (let value = 1; value <= 10; value++) {
    for (const upper of [false, true]) {
      const index = faceIndexOf(value, upper);
      patterns.push([
        '坎',
        [index, index, index],
        getSameCardScore(upper, isRedValue(value), 1),
      ]);
    }
    const lower = faceIndexOf(value, false);
    const upper = faceIndexOf(value, true);
    patterns.push(['大小搭', [lower, lower, upper], 0]);
    patterns.push(['大小搭', [lower, upper, upper], 0]);
  }
  for (const upper of [false, true]) {
    for (let start = 1; start <= 8; start++) {
      const faces = [
        faceIndexOf(start, upper),
        faceIndexOf(start + 1, upper),
        faceIndexOf(start + 2, upper),
      ];
      const xi = start === 1 ? (upper ? SEQUENCE_SCORE.big_123 : SEQUENCE_SCORE.small_123) : 0;
      patterns.push(['顺子', faces, xi]);
    }
    const faces2710 = [
      faceIndexOf(2, upper),
      faceIndexOf(7, upper),
      faceIndexOf(10, upper),
    ];
    patterns.push([
      '二七十',
      faces2710,
      upper ? SEQUENCE_SCORE.big_2710 : SEQUENCE_SCORE.small_2710,
    ]);
  }
  _cachedPatterns = patterns;
  return _cachedPatterns;
}

export function meldShapeScore(xi, xiWeight = 0.7) {
  return 24.0 + xi * xiWeight;
}

function countRequirements(faces) {
  const map = new Map();
  for (const f of faces) map.set(f, (map.get(f) || 0) + 1);
  return Array.from(map.entries()).sort((a, b) => a[0] - b[0]);
}

export function createShapeEvaluator(state, passedChi, personality = null) {
  const p = resolvePersonality(personality);
  const unseen = new Uint8Array(20);
  for (let i = 0; i < 20; i++) {
    unseen[i] = Math.max(0, 4 - state.visibleCounts[i]);
  }

  const full = Array.from({ length: 20 }, () => []);
  const partial = new Map();

  for (const [kind, faces, xi] of getMeldPatterns()) {
    const required = countRequirements(faces);
    const uniqueFaces = new Set(faces);
    for (const first of uniqueFaces) {
      full[first].push([required, xi]);
    }
    for (const missing of uniqueFaces) {
      const used = [...faces];
      used.splice(used.indexOf(missing), 1);
      used.sort((a, b) => a - b);
      const usedKey = `${used[0]},${used[1]}`;
      if (!partial.has(usedKey)) partial.set(usedKey, { used, completions: new Map() });
      const completions = partial.get(usedKey).completions;
      const missingVal = (missing >> 1) + 1;
      const missingUpper = (missing & 1) === 1;
      const completionXi =
        kind === '坎'
          ? getSameCardScore(missingUpper, isRedValue(missingVal), 0)
          : xi;
      const canChi = !passedChi.has(missing);
      let value = unseen[missing] * (1.0 + completionXi * 0.08 * (p.xiWeight / 0.7));
      if (kind !== '坎' && !canChi) {
        value *= 0.2;
      }
      const prev = completions.get(missing) || 0;
      if (value > prev) completions.set(missing, value);
    }
  }

  const pairs = Array.from({ length: 20 }, () => []);
  for (const { used, completions } of partial.values()) {
    let potential = 0;
    for (const v of completions.values()) potential += v;
    if (potential > 0) {
      const required = countRequirements(used);
      const isSamePair = used.length === 2 && used[0] === used[1];
      const bonus = isSamePair ? p.pairBonus : 0.0;
      const score = 6.0 + bonus + Math.min(potential, 8.0) * p.partialWeight;
      const uniqueUsed = new Set(used);
      for (const first of uniqueUsed) {
        pairs[first].push([required, score]);
      }
    }
  }

  const memo = new Map();

  function packKey(counts, needPair) {
    let k = needPair ? '1' : '0';
    for (let i = 0; i < 20; i++) k += counts[i];
    return k;
  }

  function pack(counts, needPair) {
    let first = -1;
    for (let i = 0; i < 20; i++) {
      if (counts[i] > 0) {
        first = i;
        break;
      }
    }
    if (first === -1) {
      return needPair ? -10.0 : 0.0;
    }
    const key = packKey(counts, needPair);
    const cached = memo.get(key);
    if (cached !== undefined) return cached;

    counts[first]--;
    let best = pack(counts, needPair);
    counts[first]++;

    if (needPair && counts[first] >= 2) {
      counts[first] -= 2;
      const cand = 16.0 + p.pairBonus + pack(counts, false);
      if (cand > best) best = cand;
      counts[first] += 2;
    }

    for (const [required, xi] of full[first]) {
      let ok = true;
      for (const [idx, num] of required) {
        if (counts[idx] < num) {
          ok = false;
          break;
        }
      }
      if (ok) {
        for (const [idx, num] of required) counts[idx] -= num;
        const cand = meldShapeScore(xi, p.xiWeight) + pack(counts, needPair);
        for (const [idx, num] of required) counts[idx] += num;
        if (cand > best) best = cand;
      }
    }

    for (const [required, score] of pairs[first]) {
      let ok = true;
      for (const [idx, num] of required) {
        if (counts[idx] < num) {
          ok = false;
          break;
        }
      }
      if (ok) {
        for (const [idx, num] of required) counts[idx] -= num;
        const cand = score + pack(counts, needPair);
        for (const [idx, num] of required) counts[idx] += num;
        if (cand > best) best = cand;
      }
    }

    memo.set(key, best);
    return best;
  }

  return function evaluate(cards, needPair) {
    const counts = new Uint8Array(20);
    for (const card of cards) {
      counts[faceIndexOf(card.value, card.isUpper)]++;
    }
    let heldScore = 0.0;
    for (let index = 0; index < 20; index++) {
      if (counts[index] >= 3) {
        const value = (index >> 1) + 1;
        const upper = (index & 1) === 1;
        const xi = getSameCardScore(upper, isRedValue(value), 1);
        heldScore += p.heldKanBonus + xi * p.xiWeight + unseen[index] * 0.4;
        counts[index] -= 3;
      }
    }
    return heldScore + pack(counts, Boolean(needPair));
  };
}

function positionRankKey(outcome, personality) {
  const copies = outcome.winningCopies;
  const huValue = outcome.huValue;
  const shape = outcome.shapeScore;
  if (personality.waitMode === 'fast') {
    return [copies > 0, copies, huValue, shape];
  }
  if (personality.waitMode === 'big') {
    const avg = copies ? huValue / copies : 0.0;
    return [copies > 0, avg, huValue, copies, shape];
  }
  return [copies > 0, huValue, copies, shape];
}

export const AI = {
  _handSafeAfter(player, actionCost) {
    const remaining = player.rawCards.length - actionCost;
    if (remaining <= 0) return false;
    return player.hasFourGroup() ? remaining >= 5 : remaining >= 3;
  },

  wantHu(player, targetCard = null) {
    return player.checkHu(targetCard)[0];
  },

  wantBaopai(player, publicState = null, personality = null) {
    const p = resolvePersonality(personality);
    if (publicState === null) {
      return player.isReady();
    }
    const normalWaits = player.getWaitingDetails(publicState);
    const totalCopies = normalWaits.reduce((s, w) => s + w[2], 0);
    if (totalCopies < p.baopaiMinCopies) {
      return false;
    }
    const sim = player.copyForAnalysis();
    sim.baopai = true;
    const baoWaits = sim.getWaitingDetails(publicState);
    const normalVal = normalWaits.reduce((s, w) => s + w[2] * w[5], 0);
    const baoVal = baoWaits.reduce((s, w) => s + w[2] * w[5], 0);
    return baoVal > normalVal;
  },

  wantPeng(player) {
    return !player.baopai && AI._handSafeAfter(player, 3);
  },

  wantZhao(player) {
    let cost = 3;
    if (!player.baopai && player.countZhao() + player.countLong() === 0) {
      cost = 4;
    }
    return AI._handSafeAfter(player, cost);
  },

  wantChi(player) {
    return !player.baopai && AI._handSafeAfter(player, 3);
  },

  chooseChi(player, targetCard) {
    const plans = player.checkChiAll(targetCard);
    if (plans.length === 0) return null;
    return AI.chooseChiPlan(plans, targetCard);
  },

  chooseChiPlan(chiPlans, targetCard = null) {
    if (!chiPlans || chiPlans.length === 0) return null;
    const planScore = (plan) => {
      const chiCards = targetCard !== null ? [...plan[0], targetCard] : [...plan[0]];
      let xi = chiCards.length === 3 ? getGroupXi('吃牌', chiCards) : 0;
      if (plan.length > 1) {
        xi += getGroupXi('比牌', plan[1]);
      }
      return [xi, -plan.length];
    };
    let best = chiPlans[0];
    let bestScore = planScore(best);
    for (let i = 1; i < chiPlans.length; i++) {
      const s = planScore(chiPlans[i]);
      if (compareTuples(s, bestScore) > 0) {
        best = chiPlans[i];
        bestScore = s;
      }
    }
    return best;
  },

  evaluateChiOptions(player, targetCard, chiPlans, publicState, personality = null) {
    const p = resolvePersonality(personality);
    const passed = player.copyForAnalysis();
    passed.addPassedChi(targetCard);
    const passPosition = AI.evaluatePosition(passed, publicState, p);
    const options = [
      {
        plan: null,
        positions: [passPosition],
        addedXi: 0,
        huNow: null,
      },
    ];
    const allPubXi =
      player.publicCards.length > 0 &&
      player.publicCards.every((g) => getGroupXi(g[0], g.slice(1)) > 0);

    for (const plan of chiPlans) {
      const simulated = player.copyForAnalysis();
      simulated.actionChi(targetCard, plan);
      const newGroups = simulated.publicCards.slice(player.publicCards.length);
      const groupXi = newGroups.map((g) => getGroupXi(g[0], g.slice(1)));
      const positions = AI.evaluateDiscards(simulated, publicState, p);
      let fixedShape = 0;
      for (const xi of groupXi) fixedShape += meldShapeScore(xi, p.xiWeight);
      let chiAdj = p.chiBias + groupXi.reduce((a, b) => a + b, 0) * p.addedXiChiBonus;
      const zeroXiGroups = groupXi.filter((xi) => xi === 0).length;
      if (zeroXiGroups > 0) {
        chiAdj -= p.zeroXiChiPenalty * zeroXiGroups;
        if (allPubXi) {
          chiAdj -= p.allXiBreakPenalty;
        }
      }
      for (const choice of positions) {
        choice.shapeScore += fixedShape + chiAdj;
      }
      let huNow = null;
      if (simulated.rawCards.length === 0 && simulated.checkHu()[0]) {
        huNow = simulated.getHuScoring();
      }
      options.push({
        plan,
        positions,
        addedXi: groupXi.reduce((a, b) => a + b, 0),
        huNow,
      });
    }
    return options;
  },

  chooseChiWithState(player, targetCard, chiPlans, publicState, personality = null) {
    if (player.baopai || !chiPlans || chiPlans.length === 0) return null;
    const p = resolvePersonality(personality);
    const options = AI.evaluateChiOptions(player, targetCard, chiPlans, publicState, p);

    const optionRating = (option) => {
      if (option.huNow !== null) {
        return [2, option.huNow.tier, option.huNow.xi];
      }
      if (option.positions.length === 0) {
        return [0];
      }
      let bestPos = option.positions[0];
      let bestPosKey = positionRankKey(bestPos, p);
      for (let i = 1; i < option.positions.length; i++) {
        const k = positionRankKey(option.positions[i], p);
        if (compareTuples(k, bestPosKey) > 0) {
          bestPos = option.positions[i];
          bestPosKey = k;
        }
      }
      return [1, ...bestPosKey, option.plan === null];
    };

    let best = options[0];
    let bestRating = optionRating(best);
    for (let i = 1; i < options.length; i++) {
      const r = optionRating(options[i]);
      if (compareTuples(r, bestRating) > 0) {
        best = options[i];
        bestRating = r;
      }
    }
    return best.plan;
  },

  evaluatePosition(player, publicState, personality = null) {
    const p = resolvePersonality(personality);
    const waits = [];
    const waitDetails = [];
    let copies = 0;
    let huValue = 0;
    for (let value = 1; value <= 10; value++) {
      for (const upper of [false, true]) {
        const remaining = publicState.unseen(value, upper);
        if (remaining <= 0) continue;
        const target = new Card(value, upper);
        if (!player.checkHu(target)[0]) continue;
        const scoring = player.getHuScoring(target);
        const points = TIER_TO_POINTS[scoring.tier];
        waits.push([value, upper, remaining, points]);
        waitDetails.push([value, upper, remaining, scoring.xi, scoring.tier, points]);
        copies += remaining;
        huValue += remaining * points;
      }
    }
    const shape = createShapeEvaluator(publicState, player.passedChi, p);
    let shapeScore = shape(player.rawCards, player.hasFourGroup());
    if (p.redBonusWeight > 0.0) {
      const redTotal = player.countRedAll();
      if (getRedBonus(redTotal) > 0) {
        shapeScore += p.redBonusWeight;
      } else if (redTotal === 2) {
        shapeScore -= p.redBonusWeight * 0.6;
      }
    }
    return {
      waitingCards: waits,
      waitingDetails: waitDetails,
      winningCopies: copies,
      huValue,
      shapeScore,
    };
  },

  evaluateDiscards(player, publicState = null, personality = null) {
    if (player.baopai || player.rawCards.length === 0) return [];
    const p = resolvePersonality(personality);
    let state = publicState;
    if (state === null) {
      const visible = [...player.rawCards];
      for (const group of player.publicCards) {
        for (let i = 1; i < group.length; i++) visible.push(group[i]);
      }
      state = PublicState.fromCards(visible);
    }
    const candidates = [];
    const visited = new Set();
    for (const card of player.rawCards) {
      const fIdx = faceIndexOf(card.value, card.isUpper);
      if (visited.has(fIdx)) continue;
      visited.add(fIdx);
      const simulated = player.copyForAnalysis();
      simulated.discardCard(card);
      const outcome = AI.evaluatePosition(simulated, state, p);
      outcome.card = card;
      outcome.rank = [...positionRankKey(outcome, p), -player._cardValue(card)];
      candidates.push(outcome);
    }
    return candidates;
  },

  selectDiscard(player, publicState = null, personality = null) {
    const candidates = AI.evaluateDiscards(player, publicState, personality);
    if (candidates.length === 0) return null;
    let best = candidates[0];
    for (let i = 1; i < candidates.length; i++) {
      if (compareTuples(candidates[i].rank, best.rank) > 0) {
        best = candidates[i];
      }
    }
    return best.card;
  },

  chooseDiscard(player, publicState = null, personality = null) {
    const card = AI.selectDiscard(player, publicState, personality);
    return card !== null ? player.discardCard(card) : null;
  },
};
