// ==========================================
// 泸州大贰 - 数牌 AI 决策模块
// ==========================================

import { Card, compareTuples, faceIndexOf } from './card.js';
import {
  SEQUENCE_SCORE,
  TIER_TO_POINTS,
  getGroupXi,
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

export function meldShapeScore(xi) {
  return 24.0 + xi * 0.7;
}

function countRequirements(faces) {
  const map = new Map();
  for (const f of faces) map.set(f, (map.get(f) || 0) + 1);
  return Array.from(map.entries()).sort((a, b) => a[0] - b[0]);
}

export function createShapeEvaluator(state, passedChi) {
  const unseen = new Uint8Array(20);
  for (let i = 0; i < 20; i++) {
    unseen[i] = Math.max(0, 4 - state.visibleCounts[i]);
  }

  const full = Array.from({ length: 20 }, () => []);
  const partial = new Map(); // key "a,b" -> Map(missing -> value)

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
      let value = unseen[missing] * (1.0 + completionXi * 0.08);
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
      const score = 6.0 + Math.min(potential, 8.0) * 1.6;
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
      const cand = 16.0 + pack(counts, false);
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
        const cand = meldShapeScore(xi) + pack(counts, needPair);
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
        heldScore += 30.0 + xi * 0.7 + unseen[index] * 0.4;
        counts[index] -= 3;
      }
    }
    return heldScore + pack(counts, Boolean(needPair));
  };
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

  wantBaopai(player, publicState = null) {
    if (publicState !== null) {
      return player.getWaitingDetails(publicState).length > 0;
    }
    return player.isReady();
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

  evaluateChiOptions(player, targetCard, chiPlans, publicState) {
    const passed = player.copyForAnalysis();
    passed.addPassedChi(targetCard);
    const passPosition = AI.evaluatePosition(passed, publicState);
    const options = [
      {
        plan: null,
        positions: [passPosition],
        addedXi: 0,
        huNow: null,
      },
    ];
    for (const plan of chiPlans) {
      const simulated = player.copyForAnalysis();
      simulated.actionChi(targetCard, plan);
      const newGroups = simulated.publicCards.slice(player.publicCards.length);
      const groupXi = newGroups.map((g) => getGroupXi(g[0], g.slice(1)));
      const positions = AI.evaluateDiscards(simulated, publicState);
      let fixedShape = 0;
      for (const xi of groupXi) fixedShape += meldShapeScore(xi);
      for (const choice of positions) {
        choice.shapeScore += fixedShape;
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

  chooseChiWithState(player, targetCard, chiPlans, publicState) {
    if (player.baopai || !chiPlans || chiPlans.length === 0) return null;
    const options = AI.evaluateChiOptions(player, targetCard, chiPlans, publicState);

    const posKey = (c) => [c.winningCopies > 0, c.huValue, c.winningCopies, c.shapeScore];
    const optionRating = (option) => {
      if (option.huNow !== null) {
        return [2, option.huNow.tier, option.huNow.xi];
      }
      if (option.positions.length === 0) {
        return [0];
      }
      let bestPos = option.positions[0];
      let bestPosKey = posKey(bestPos);
      for (let i = 1; i < option.positions.length; i++) {
        const k = posKey(option.positions[i]);
        if (compareTuples(k, bestPosKey) > 0) {
          bestPos = option.positions[i];
          bestPosKey = k;
        }
      }
      return [
        1,
        bestPos.winningCopies > 0,
        bestPos.huValue,
        bestPos.winningCopies,
        bestPos.shapeScore,
        option.plan === null,
      ];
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

  evaluatePosition(player, publicState) {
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
    const shape = createShapeEvaluator(publicState, player.passedChi);
    return {
      waitingCards: waits,
      waitingDetails: waitDetails,
      winningCopies: copies,
      huValue,
      shapeScore: shape(player.rawCards, player.hasFourGroup()),
    };
  },

  evaluateDiscards(player, publicState = null) {
    if (player.baopai || player.rawCards.length === 0) return [];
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
      const outcome = AI.evaluatePosition(simulated, state);
      const copies = outcome.winningCopies;
      outcome.card = card;
      outcome.rank = [
        copies > 0,
        outcome.huValue,
        copies,
        outcome.shapeScore,
        -player._cardValue(card),
      ];
      candidates.push(outcome);
    }
    return candidates;
  },

  selectDiscard(player, publicState = null) {
    const candidates = AI.evaluateDiscards(player, publicState);
    if (candidates.length === 0) return null;
    let best = candidates[0];
    for (let i = 1; i < candidates.length; i++) {
      if (compareTuples(candidates[i].rank, best.rank) > 0) {
        best = candidates[i];
      }
    }
    return best.card;
  },

  chooseDiscard(player, publicState = null) {
    const card = AI.selectDiscard(player, publicState);
    return card !== null ? player.discardCard(card) : null;
  },
};
