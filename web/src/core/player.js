// ==========================================
// 泸州大贰 - 玩家状态与出牌/吃/碰/招/隆/胡逻辑
// ==========================================

import { Card, compareTuples, faceIndexOf } from './card.js';
import {
  MIN_HU_XI,
  TIER_TO_POINTS,
  countRedCards,
  getFinalTier,
  getGroupXi,
  getSameCardScore,
  isRedValue,
} from './rules.js';
import {
  bestLiveXiSplit,
  bestLiveXiSplitWithPlan,
  isReady as huIsReady,
} from './hu_check.js';

export class Player {
  constructor(playerId, isHuman = false) {
    this.playerId = playerId;
    this.isHuman = Boolean(isHuman);
    this.rawCards = [];
    this.handMatrix = [];
    this.publicCards = []; // 每项: [kind, ...cards]
    this.baopai = false;
    this.totalScore = 0;
    this.winCount = 0;
    this.passedChi = new Set(); // 存储 faceIndex (0..19)
  }

  receiveCards(cards) {
    this.rawCards = [...cards];
  }

  copyForAnalysis() {
    const copy = new Player(this.playerId, false);
    copy.rawCards = [...this.rawCards];
    copy.handMatrix = this.handMatrix.map((g) => [...g]);
    copy.publicCards = this.publicCards.map((g) => [...g]);
    copy.baopai = this.baopai;
    copy.passedChi = new Set(this.passedChi);
    return copy;
  }

  sortHand() {
    const groups = new Map();
    for (const card of this.rawCards) {
      const key = faceIndexOf(card.value, card.isUpper);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(card);
    }
    this.handMatrix = Array.from(groups.values()).sort(
      (a, b) => a[0].value - b[0].value || (a[0].isUpper ? 1 : 0) - (b[0].isUpper ? 1 : 0)
    );
    const sorted = [];
    for (const col of this.handMatrix) {
      sorted.push(...col);
    }
    this.rawCards = sorted;
  }

  sortHandMatrixOnly() {
    const groups = new Map();
    for (const card of this.rawCards) {
      const key = faceIndexOf(card.value, card.isUpper);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(card);
    }
    this.handMatrix = Array.from(groups.values()).sort(
      (a, b) => a[0].value - b[0].value || (a[0].isUpper ? 1 : 0) - (b[0].isUpper ? 1 : 0)
    );
  }

  addCard(newCard) {
    this.rawCards.push(newCard);
    this.sortHand();
  }

  discardCard(card) {
    const idx = this.rawCards.indexOf(card);
    if (idx === -1) {
      throw new Error('要打出的牌不在手牌中');
    }
    this.rawCards.splice(idx, 1);
    this.addPassedChi(card);
    this.sortHand();
    return card;
  }

  discardWorstCard() {
    if (this.handMatrix.length === 0) return null;

    const singleCards = this.handMatrix.filter((col) => col.length === 1).map((col) => col[0]);
    if (singleCards.length > 0) {
      let worst = singleCards[0];
      let worstVal = this._cardValue(worst);
      for (let i = 1; i < singleCards.length; i++) {
        const val = this._cardValue(singleCards[i]);
        if (val < worstVal) {
          worst = singleCards[i];
          worstVal = val;
        }
      }
      return this.discardCard(worst);
    }

    const pairCols = this.handMatrix.filter((col) => col.length === 2);
    if (pairCols.length > 0) {
      if (this.hasFourGroup() && pairCols.length === 1) {
        const otherCols = this.handMatrix.filter((col) => col !== pairCols[0]);
        if (otherCols.length > 0) {
          let worstCol = otherCols[0];
          let worstVal = this._cardValue(worstCol[0]);
          for (let i = 1; i < otherCols.length; i++) {
            const val = this._cardValue(otherCols[i][0]);
            if (val < worstVal) {
              worstCol = otherCols[i];
              worstVal = val;
            }
          }
          return this.discardCard(worstCol[0]);
        }
      }
      let worstPair = pairCols[0];
      let worstVal = this._cardValue(worstPair[0]);
      for (let i = 1; i < pairCols.length; i++) {
        const val = this._cardValue(pairCols[i][0]);
        if (val < worstVal) {
          worstPair = pairCols[i];
          worstVal = val;
        }
      }
      return this.discardCard(worstPair[0]);
    }

    for (const column of this.handMatrix) {
      if (column.length === 3) {
        for (const other of this.handMatrix) {
          if (other !== column && other.length < 3) {
            return this.discardCard(other[0]);
          }
        }
        let worstCol = this.handMatrix[0];
        let worstVal = this._cardValue(worstCol[0]);
        for (let i = 1; i < this.handMatrix.length; i++) {
          const val = this._cardValue(this.handMatrix[i][0]);
          if (val < worstVal) {
            worstCol = this.handMatrix[i];
            worstVal = val;
          }
        }
        return this.discardCard(worstCol[0]);
      }
    }

    return this.discardCard(this.handMatrix[0][0]);
  }

  _cardValue(card) {
    const v = card.value;
    const u = card.isUpper;
    let value = 0;

    for (const dv of [-1, 1, 2]) {
      const nv = v + dv;
      if (nv >= 1 && nv <= 10) {
        if (this.rawCards.some((c) => c.value === nv && c.isUpper === u)) {
          value += 2;
        }
      }
    }
    if (isRedValue(v)) {
      const others = [2, 7, 10].filter((x) => x !== v);
      if (others.some((o) => this.rawCards.some((c) => c.value === o && c.isUpper === u))) {
        value += 2;
      }
    }
    if (this.rawCards.some((c) => c.value === v && c.isUpper !== u)) {
      value += 1;
    }
    if (isRedValue(v)) value += 1;
    if (v >= 4 && v <= 7) value += 1;
    return value;
  }

  removeCard(card) {
    const idx = this.rawCards.indexOf(card);
    if (idx === -1) throw new Error('牌不在手牌中');
    this.rawCards.splice(idx, 1);
    this.sortHand();
  }

  // ================= 招/隆计数 =================
  countZhao() {
    let n = 0;
    for (const g of this.publicCards) if (g[0] === '招牌') n++;
    return n;
  }

  countLong() {
    let n = 0;
    for (const g of this.publicCards) if (g[0] === '隆牌') n++;
    return n;
  }

  hasFourGroup() {
    return this.countZhao() > 0 || this.countLong() > 0;
  }

  // ================= 胡牌判定 =================
  checkHu(targetCard = null) {
    if (targetCard === null) {
      const cards = [...this.rawCards];
      const cnt = new Uint8Array(20);
      for (const c of cards) cnt[faceIndexOf(c.value, c.isUpper)]++;

      let virtualDeadXi = 0;
      const longFaces = new Set();
      for (let i = 0; i < 20; i++) {
        if (cnt[i] === 4) {
          longFaces.add(i);
          const v = (i >> 1) + 1;
          const u = (i & 1) === 1;
          virtualDeadXi += getSameCardScore(u, isRedValue(v), 3);
        }
      }
      const remaining = cards.filter((c) => !longFaces.has(faceIndexOf(c.value, c.isUpper)));
      const needPair = this.hasFourGroup() || longFaces.size > 0;
      const [ok, liveXi] = bestLiveXiSplit(remaining, needPair);
      if (!ok) return [false, 0, 0, null];
      const deadXi = this.calculateDeadXi() + virtualDeadXi;
      const totalXi = deadXi + liveXi;
      return [totalXi >= MIN_HU_XI, totalXi, liveXi, null];
    }

    // 接炮/摸牌胡 - 方案A: 手中有坎时，第4张只能凑成招牌胡（不能拆坎）
    if (this.checkZhao(targetCard)) {
      let removed = 0;
      const remaining = [];
      for (const c of this.rawCards) {
        if (removed < 3 && c.value === targetCard.value && c.isUpper === targetCard.isUpper) {
          removed++;
        } else {
          remaining.push(c);
        }
      }
      const [ok, liveXi] = bestLiveXiSplit(remaining, true);
      if (!ok) return [false, 0, 0, null];
      const zhaoXi = getSameCardScore(targetCard.isUpper, isRedValue(targetCard.value), 2);
      const totalXi = this.calculateDeadXi() + zhaoXi + liveXi;
      return [totalXi >= MIN_HU_XI, totalXi, liveXi, null];
    }

    // 方案B: 直接加入手牌一起拆
    const cards = [...this.rawCards, targetCard];
    const needPair = this.hasFourGroup();
    const [ok, liveXi] = bestLiveXiSplit(cards, needPair, targetCard);
    if (!ok) return [false, 0, 0, null];
    const totalXi = this.calculateDeadXi() + liveXi;
    return [totalXi >= MIN_HU_XI, totalXi, liveXi, null];
  }

  isReady() {
    return huIsReady(this.rawCards, this.publicCards);
  }

  getWaitingDetails(publicState = null) {
    const known = new Uint8Array(20);
    for (const c of this.rawCards) known[faceIndexOf(c.value, c.isUpper)]++;
    for (const group of this.publicCards) {
      for (let i = 1; i < group.length; i++) {
        const c = group[i];
        known[faceIndexOf(c.value, c.isUpper)]++;
      }
    }
    const waits = [];
    for (let value = 1; value <= 10; value++) {
      for (const upper of [false, true]) {
        const remaining =
          publicState !== null
            ? publicState.unseen(value, upper)
            : Math.max(0, 4 - known[faceIndexOf(value, upper)]);
        if (remaining <= 0) continue;
        const target = new Card(value, upper);
        if (!this.checkHu(target)[0]) continue;
        const scoring = this.getHuScoring(target);
        const points = TIER_TO_POINTS[scoring.tier];
        waits.push([value, upper, remaining, scoring.xi, scoring.tier, points]);
      }
    }
    return waits;
  }

  getHuScoring(targetCard = null, tianhu = false) {
    const counts = new Uint8Array(20);
    for (const c of this.rawCards) counts[faceIndexOf(c.value, c.isUpper)]++;
    let hasHeldKan = false;
    for (let i = 0; i < 20; i++) {
      if (counts[i] >= 3) {
        hasHeldKan = true;
        break;
      }
    }

    const publicGroups = this.publicCards.map((g) => ({
      kind: g[0],
      cards: g.slice(1),
      xi: getGroupXi(g[0], g.slice(1)),
    }));

    const contexts = [];
    if (targetCard === null) {
      const longFaces = [];
      for (let i = 0; i < 20; i++) {
        if (counts[i] === 4) longFaces.push(i);
      }
      const longSet = new Set(longFaces);
      const fixedGroups = [...publicGroups];
      for (const faceIdx of longFaces) {
        const cards = this.rawCards.filter((c) => faceIndexOf(c.value, c.isUpper) === faceIdx);
        fixedGroups.push({ kind: '隆牌', cards, xi: getGroupXi('隆牌', cards) });
      }
      const remaining = this.rawCards.filter((c) => !longSet.has(faceIndexOf(c.value, c.isUpper)));
      contexts.push([remaining, this.hasFourGroup() || longFaces.length > 0, fixedGroups]);
    } else {
      if (this.checkZhao(targetCard)) {
        const same = this.rawCards
          .filter((c) => c.value === targetCard.value && c.isUpper === targetCard.isUpper)
          .slice(0, 3);
        const removed = new Set(same);
        const remaining = this.rawCards.filter((c) => !removed.has(c));
        const cards = [...same, targetCard];
        const group = { kind: '招牌', cards, xi: getGroupXi('招牌', cards) };
        contexts.push([remaining, true, [...publicGroups, group]]);
      } else {
        contexts.push([[...this.rawCards, targetCard], this.hasFourGroup(), publicGroups]);
      }
    }

    const redCount = this.countRedAll(targetCard);
    const candidates = [];

    for (const [hand, needPair, fixedGroups] of contexts) {
      let deadXi = 0;
      for (const g of fixedGroups) deadXi += g.xi;
      const noKanZhaoLong =
        !hasHeldKan && !fixedGroups.some((g) => g.kind === '招牌' || g.kind === '隆牌');
      const fixedAllXi = fixedGroups.every((g) => g.xi > 0);

      for (const requireAllXi of [false, true]) {
        if (requireAllXi && !fixedAllXi) continue;
        const [ok, liveXi, groups] = bestLiveXiSplitWithPlan(
          hand,
          needPair,
          requireAllXi,
          targetCard
        );
        if (!ok || deadXi + liveXi < MIN_HU_XI) continue;
        const allHaveXi =
          fixedAllXi && groups.every((g) => g.xi > 0 || g.kind === '将');
        const xi = deadXi + liveXi;
        const tier = getFinalTier(xi, {
          redCount,
          baopai: this.baopai,
          tianhu,
          noKanZhaoLong,
          allHaveXi,
        });
        candidates.push({
          xi,
          liveXi,
          tier,
          noKanZhaoLong,
          allHaveXi,
          groups: [...fixedGroups, ...groups],
        });
      }
    }

    if (candidates.length === 0) {
      throw new Error('当前牌型不能胡牌，无法计算档位');
    }
    let best = candidates[0];
    let bestKey = [best.tier, best.xi, best.allHaveXi];
    for (let i = 1; i < candidates.length; i++) {
      const c = candidates[i];
      const key = [c.tier, c.xi, c.allHaveXi];
      if (compareTuples(key, bestKey) > 0) {
        best = c;
        bestKey = key;
      }
    }
    return best;
  }

  // ================= 息数计算 =================
  calculateDeadXi() {
    let total = 0;
    for (const g of this.publicCards) {
      total += getGroupXi(g[0], g.slice(1));
    }
    return total;
  }

  calculateHandKanXi() {
    let total = 0;
    for (const col of this.handMatrix) {
      if (col.length === 3) {
        const sample = col[0];
        total += getSameCardScore(sample.isUpper, isRedValue(sample.value), 1);
      }
    }
    return total;
  }

  calculateCurrentXi() {
    return this.calculateDeadXi() + this.calculateHandKanXi();
  }

  countRedAll(targetCard = null) {
    const allCards = [...this.rawCards];
    if (targetCard !== null) allCards.push(targetCard);
    for (const g of this.publicCards) {
      for (let i = 1; i < g.length; i++) allCards.push(g[i]);
    }
    return countRedCards(allCards);
  }

  // ================= 碰牌 =================
  checkPeng(targetCard) {
    if (this.baopai) return false;
    for (const col of this.handMatrix) {
      if (col.length >= 2 && col[0].value === targetCard.value && col[0].isUpper === targetCard.isUpper) {
        return true;
      }
    }
    return false;
  }

  actionPeng(targetCard) {
    if (this.baopai) {
      throw new Error('爆牌后不能碰牌，只能胡牌或招牌');
    }
    const same = this.rawCards.filter(
      (c) => c.value === targetCard.value && c.isUpper === targetCard.isUpper
    );
    const used = same.length >= 3 ? same.slice(0, 3) : [...same.slice(0, 2), targetCard];
    for (const c of used) {
      const idx = this.rawCards.indexOf(c);
      if (idx !== -1) this.rawCards.splice(idx, 1);
    }
    this.publicCards.push(['碰牌', ...used]);
    this.sortHand();
  }

  // ================= 隆牌 =================
  actionLong() {
    let longCount = 0;
    for (const col of [...this.handMatrix]) {
      if (col.length === 4) {
        const extracted = col.slice(0, 4);
        for (const c of extracted) {
          const idx = this.rawCards.indexOf(c);
          if (idx !== -1) this.rawCards.splice(idx, 1);
        }
        this.publicCards.push(['隆牌', ...extracted]);
        longCount++;
      }
    }
    if (longCount > 0) this.sortHand();
    return longCount;
  }

  checkSelfLong() {
    if (this.baopai) return false;
    return this.handMatrix.some((col) => col.length === 4);
  }

  checkSelfLongWith(newCard) {
    return !this.baopai && this.checkZhao(newCard);
  }

  actionSelfLongWith(newCard) {
    if (this.baopai) {
      throw new Error('爆牌后不能隆牌，只能胡牌或招牌');
    }
    const same = this.rawCards.filter(
      (c) => c.value === newCard.value && c.isUpper === newCard.isUpper
    );
    const used = [...same.slice(0, 3), newCard];
    for (const c of same.slice(0, 3)) {
      const idx = this.rawCards.indexOf(c);
      if (idx !== -1) this.rawCards.splice(idx, 1);
    }
    this.publicCards.push(['隆牌', ...used]);
    this.sortHand();
  }

  actionSelfLong() {
    if (this.baopai) {
      throw new Error('爆牌后不能隆牌，只能胡牌或招牌');
    }
    for (const col of [...this.handMatrix]) {
      if (col.length === 4) {
        const extracted = col.slice(0, 4);
        for (const c of extracted) {
          const idx = this.rawCards.indexOf(c);
          if (idx !== -1) this.rawCards.splice(idx, 1);
        }
        this.publicCards.push(['隆牌', ...extracted]);
        this.sortHand();
        return true;
      }
    }
    return false;
  }

  // ================= 招牌 =================
  checkZhao(targetCard) {
    for (const col of this.handMatrix) {
      if (col.length === 3 && col[0].value === targetCard.value && col[0].isUpper === targetCard.isUpper) {
        return true;
      }
    }
    return false;
  }

  actionZhao(targetCard) {
    const same = this.rawCards.filter(
      (c) => c.value === targetCard.value && c.isUpper === targetCard.isUpper
    );
    const used = [...same.slice(0, 3), targetCard];
    for (const c of same.slice(0, 3)) {
      const idx = this.rawCards.indexOf(c);
      if (idx !== -1) this.rawCards.splice(idx, 1);
    }
    this.publicCards.push(['招牌', ...used]);
    this.sortHand();
  }

  shouldDiscardAfterZhao() {
    if (this.baopai) return false;
    return this.countZhao() + this.countLong() === 1;
  }

  // ================= 吃牌 =================
  addPassedChi(targetCard) {
    this.passedChi.add(faceIndexOf(targetCard.value, targetCard.isUpper));
  }

  isChiPassed(targetCard) {
    return this.passedChi.has(faceIndexOf(targetCard.value, targetCard.isUpper));
  }

  checkChiAll(targetCard) {
    if (this.baopai) return [];
    if (this.isChiPassed(targetCard)) return [];

    const flatHand = [];
    const kanSet = new Set();
    for (const col of this.handMatrix) {
      for (const c of col) flatHand.push(c);
      if (col.length === 3) {
        for (const c of col) kanSet.add(c);
      }
    }

    function getChiPairs(handList, tCard, banned) {
      const pairs = [];
      const v = tCard.value;
      const u = tCard.isUpper;

      const findC = (val, isUp) =>
        handList.filter((c) => c.value === val && c.isUpper === isUp && !banned.has(c));

      // 模式 1: 顺子
      const patterns = [
        [v + 1, v + 2],
        [v - 1, v + 1],
        [v - 1, v - 2],
      ];
      for (const [p1, p2] of patterns) {
        const c1 = findC(p1, u);
        const c2 = findC(p2, u);
        if (c1.length > 0 && c2.length > 0) {
          pairs.push([c1[0], c2[0]]);
        }
      }

      // 模式 2: 二七十
      if (isRedValue(v)) {
        const needed = [2, 7, 10].filter((x) => x !== v);
        const c1 = findC(needed[0], u);
        const c2 = findC(needed[1], u);
        if (c1.length > 0 && c2.length > 0) {
          pairs.push([c1[0], c2[0]]);
        }
      }

      // 模式 3: 大小搭
      const oppCards = findC(v, !u);
      const sameCards = findC(v, u);
      if (oppCards.length >= 2) {
        pairs.push([oppCards[0], oppCards[1]]);
      }
      if (sameCards.length >= 1 && oppCards.length >= 1) {
        pairs.push([sameCards[0], oppCards[0]]);
      }
      return pairs;
    }

    const possibleChiPairs = getChiPairs(flatHand, targetCard, kanSet);
    const validPlans = [];

    for (const pair of possibleChiPairs) {
      const tempHand = [...flatHand];
      tempHand.splice(tempHand.indexOf(pair[0]), 1);
      tempHand.splice(tempHand.indexOf(pair[1]), 1);

      const leftovers = tempHand.filter(
        (c) => c.value === targetCard.value && c.isUpper === targetCard.isUpper
      );

      if (leftovers.length === 0) {
        validPlans.push([pair]);
      } else {
        const tHand = leftovers[0];
        const tempHandForBi = [...tempHand];
        tempHandForBi.splice(tempHandForBi.indexOf(tHand), 1);

        const biPairs = getChiPairs(tempHandForBi, tHand, kanSet);
        for (const biPair of biPairs) {
          validPlans.push([pair, [tHand, biPair[0], biPair[1]]]);
        }
      }
    }
    return validPlans;
  }

  checkChi(targetCard) {
    const plans = this.checkChiAll(targetCard);
    return plans.length > 0 ? plans[0] : null;
  }

  actionChi(targetCard, groupedUsedCards) {
    if (this.baopai) {
      throw new Error('爆牌后不能吃牌，只能胡牌或招牌');
    }
    if (this.isChiPassed(targetCard)) {
      throw new Error('这张牌已打出或过吃，本局不能再吃，但仍可胡牌');
    }
    const chiCards = groupedUsedCards[0];
    for (const c of chiCards) {
      const idx = this.rawCards.indexOf(c);
      if (idx === -1) throw new Error('吃牌所需手牌缺失');
      this.rawCards.splice(idx, 1);
    }
    const chiGroup = [...chiCards, targetCard];
    this.publicCards.push(['吃牌', ...chiGroup]);

    if (groupedUsedCards.length > 1) {
      const biCards = groupedUsedCards[1];
      for (const c of biCards) {
        const idx = this.rawCards.indexOf(c);
        if (idx === -1) throw new Error('比牌所需手牌缺失');
        this.rawCards.splice(idx, 1);
      }
      this.publicCards.push(['比牌', ...biCards]);
    }

    this.sortHand();
  }

  handSize() {
    return this.rawCards.length;
  }

  pickCardByIndex(groupIndex, cardIndex = 0) {
    if (groupIndex >= 0 && groupIndex < this.handMatrix.length) {
      const col = this.handMatrix[groupIndex];
      if (cardIndex >= 0 && cardIndex < col.length) {
        return col[cardIndex];
      }
    }
    return null;
  }

  discardByIndex(groupIndex, cardIndex = 0) {
    const card = this.pickCardByIndex(groupIndex, cardIndex);
    if (card === null) return null;
    return this.discardCard(card);
  }

  resetRound() {
    this.rawCards = [];
    this.handMatrix = [];
    this.publicCards = [];
    this.baopai = false;
    this.passedChi = new Set();
  }
}
