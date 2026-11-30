// ==========================================
// 泸州大贰 - 实战错题本、16道精选大局观/残局题库、口诀与多步推演引擎
// ==========================================

import { Card, charOfFace, compareTuples, faceIndexOf } from './card.js';
import { getGroupXi } from './rules.js';
import { Player } from './player.js';
import { PublicState } from './ai.js';
import {
  BaopaiCoach,
  ChiCoach,
  DiscardCoach,
  faceKey,
  handPlan,
  orderedChoices,
  rankChoice,
} from './coach.js';
import { GameCore, createSeededRng, shuffleArray } from './game_core.js';

export const TRAINING_CATEGORIES = [
  '全部',
  '大局观',
  '吃牌抉择',
  '何切取舍',
  '记牌避死听',
  '红字卡点',
  '爆牌判断',
];

const MISTAKE_STORAGE_KEY = 'luzhou_daer_mistake_book_v1';

// ================= 序列化与快照辅助 =================
export function encodeCard(card) {
  return [Number(card.value), Boolean(card.isUpper)];
}

export function decodeCard(item) {
  return new Card(Number(item[0]), Boolean(item[1]));
}

export function encodePublicCards(publicCards) {
  return publicCards.map((g) => [g[0], g.slice(1).map(encodeCard)]);
}

export function decodePublicCards(data) {
  return (data || []).map((g) => [g[0], ...g[1].map(decodeCard)]);
}

export function publicStateFromDict(data) {
  const counts = Uint8Array.from((data.visibleCounts || data.visible_counts || []).map((x) => Number(x)));
  const bottom = Number(data.bottomCount ?? data.bottom_count ?? 15);
  return new PublicState(counts, bottom);
}

export function reconstructPlayer(snapshot) {
  const p = new Player(1, true);
  p.receiveCards((snapshot.hand || []).map(decodeCard));
  p.publicCards = decodePublicCards(snapshot.publicCards || snapshot.public_cards || []);
  p.baopai = Boolean(snapshot.baopai);
  p.passedChi = new Set();
  for (const item of snapshot.passedChi || snapshot.passed_chi || []) {
    if (typeof item === 'number') p.passedChi.add(item);
    else p.passedChi.add(faceIndexOf(Number(item[0]), Boolean(item[1])));
  }
  p.sortHand();
  return p;
}

export function snapshotFromPlayer(player, publicState, { kind, targetCard = null, source = '接炮' }) {
  const passed = Array.from(player.passedChi)
    .sort((a, b) => a - b)
    .map((idx) => [(idx >> 1) + 1, (idx & 1) === 1]);
  const snap = {
    kind,
    hand: player.rawCards.map(encodeCard),
    publicCards: encodePublicCards(player.publicCards),
    baopai: Boolean(player.baopai),
    passedChi: passed,
    visibleCounts: Array.from(publicState.visibleCounts),
    bottomCount: Number(publicState.bottomCount),
  };
  if (targetCard !== null) {
    snap.targetCard = encodeCard(targetCard);
    snap.source = source;
  }
  return snap;
}

export function extraVisibleCardsSummary(player, publicState, targetCard = null) {
  const own = new Uint8Array(20);
  for (const c of player.rawCards) own[faceIndexOf(c.value, c.isUpper)]++;
  for (const g of player.publicCards) {
    for (let i = 1; i < g.length; i++) own[faceIndexOf(g[i].value, g[i].isUpper)]++;
  }
  if (targetCard !== null) own[faceIndexOf(targetCard.value, targetCard.isUpper)]++;

  const others = [];
  for (let idx = 0; idx < 20; idx++) {
    const total = publicState.visibleCounts[idx];
    const extra = Math.max(0, total - own[idx]);
    if (extra > 0) {
      const v = (idx >> 1) + 1;
      const u = (idx & 1) === 1;
      others.push({ card: new Card(v, u), extra, remaining: Math.max(0, 4 - total) });
    }
  }
  return others;
}

function nowStamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ================= 错题本持久化（支持 localStorage / 自定义存储） =================
export class MistakeBook {
  constructor(storage = null) {
    this._storage = storage;
    this.items = [];
    this.load();
  }

  _getStore() {
    if (this._storage !== null) return this._storage;
    if (typeof localStorage !== 'undefined') return localStorage;
    return null;
  }

  load() {
    const store = this._getStore();
    if (!store) {
      this.items = [];
      return;
    }
    try {
      const raw = store.getItem(MISTAKE_STORAGE_KEY);
      if (!raw) {
        this.items = [];
        return;
      }
      const parsed = JSON.parse(raw);
      this.items = Array.isArray(parsed) ? parsed : [];
    } catch {
      this.items = [];
    }
  }

  save() {
    const store = this._getStore();
    if (!store) return;
    try {
      store.setItem(MISTAKE_STORAGE_KEY, JSON.stringify(this.items));
    } catch {
      // ignore quota error
    }
  }

  _signature(snapshot, mode) {
    const sortedHand = [...(snapshot.hand || [])]
      .sort((a, b) => a[0] - b[0] || (a[1] ? 1 : 0) - (b[1] ? 1 : 0));
    return JSON.stringify([
      snapshot.kind,
      sortedHand,
      snapshot.publicCards || snapshot.public_cards || [],
      snapshot.visibleCounts || snapshot.visible_counts || [],
      snapshot.targetCard || snapshot.target_card || null,
      mode,
    ]);
  }

  _addItem(item) {
    const sig = this._signature(item.snapshot, item.mode);
    for (const existing of this.items) {
      if (this._signature(existing.snapshot, existing.mode) === sig) {
        existing.mastered = false;
        existing.chosenLabel = item.chosenLabel;
        existing.reason = item.reason;
        existing.timestamp = item.timestamp;
        this.save();
        return existing;
      }
    }
    this.items.unshift(item);
    if (this.items.length > 120) this.items = this.items.slice(0, 120);
    this.save();
    return item;
  }

  recordDiscardMistake(player, publicState, coach, chosenCard, mode = '平衡') {
    const best = coach.recommendation(mode);
    const f = faceKey(chosenCard);
    const chosen = coach.choices.find((c) => faceKey(c.card) === f);
    if (!best || !chosen) return null;
    if (compareTuples(rankChoice(chosen, mode), rankChoice(best, mode)) === 0) return null;

    let tag = null;
    if (best.winningCopies > 0 && chosen.winningCopies === 0) {
      tag = '漏听';
    } else if (best.winningCopies > 0 && chosen.winningCopies > 0) {
      if (mode === '快胡' && best.winningCopies - chosen.winningCopies >= 2) {
        tag = '少听活张';
      } else if (mode === '多赢') {
        const bestAvg = (2 * best.huValue) / best.winningCopies;
        const chosenAvg = (2 * chosen.huValue) / chosen.winningCopies;
        if (bestAvg - chosenAvg >= 3.0) tag = '弃高档选低档';
      } else if (best.huValue - chosen.huValue >= 6) {
        tag = '听牌大亏';
      }
    } else if (best.shapeScore - chosen.shapeScore >= 6.0) {
      tag = '拆牌大亏';
    }
    if (!tag) return null;

    const snapshot = snapshotFromPlayer(player, publicState, { kind: 'discard' });
    return this._addItem({
      id: `m_${Date.now()}_${this.items.length}`,
      timestamp: nowStamp(),
      tag,
      category: '实战错题 · 出牌',
      title: `实战${tag}（${player.rawCards.length}张，曾打 ${chosenCard.char}）`,
      mode,
      chosenLabel: `打 ${chosenCard.char}`,
      bestLabel: `打 ${best.card.char}`,
      reason: coach.review(chosenCard, mode),
      snapshot,
      mastered: false,
      attempts: 0,
    });
  }

  recordChiMistake(player, targetCard, plans, publicState, coach, chosenOption, mode = '平衡', source = '接炮') {
    const best = coach.recommendation(mode);
    if (compareTuples(chosenOption.rating(mode), best.rating(mode)) === 0) return null;

    let tag = null;
    const bestPos = best.position(mode);
    const chosenPos = chosenOption.position(mode);
    if (best.huNow !== null && chosenOption.huNow === null) {
      tag = '吃牌漏胡';
    } else if (chosenPos === null && bestPos !== null) {
      tag = '吃完空手无胡';
    } else if (bestPos && chosenPos) {
      if (bestPos.winningCopies > 0 && chosenPos.winningCopies === 0) {
        tag = chosenOption.plan === null ? '吃牌漏听' : '吃牌拆听';
      } else if (bestPos.winningCopies > 0 && chosenPos.winningCopies > 0) {
        if (bestPos.huValue - chosenPos.huValue >= 6) tag = '吃牌丢档';
      } else if (bestPos.shapeScore - chosenPos.shapeScore >= 6.0) {
        tag = '吃牌负收益';
      }
    }
    if (!tag) return null;

    const snapshot = snapshotFromPlayer(player, publicState, {
      kind: 'chi',
      targetCard,
      source,
    });
    return this._addItem({
      id: `c_${Date.now()}_${this.items.length}`,
      timestamp: nowStamp(),
      tag,
      category: '实战错题 · 吃牌',
      title: `实战${tag}（${targetCard.char}，曾选${chosenOption.title}）`,
      mode,
      chosenLabel: chosenOption.title,
      bestLabel: best.title,
      reason: coach.review(chosenOption, mode),
      snapshot,
      mastered: false,
      attempts: 0,
    });
  }

  addManualSnapshot(snapshot, mode, chosenLabel, bestLabel, reason, tag = '复盘收藏') {
    const kind = snapshot.kind;
    const handN = (snapshot.hand || []).length;
    let category = '实战错题 · 出牌';
    let title = `${tag}（${handN}张，曾${chosenLabel}）`;
    if (kind === 'chi') {
      const t = decodeCard(snapshot.targetCard || snapshot.target_card);
      category = '实战错题 · 吃牌';
      title = `${tag}（${t.char}，曾选${chosenLabel}）`;
    } else if (kind === 'baopai') {
      category = '实战错题 · 爆牌';
      title = `${tag}（开局爆牌，曾选${chosenLabel}）`;
    }
    return this._addItem({
      id: `fav_${Date.now()}_${this.items.length}`,
      timestamp: nowStamp(),
      tag,
      category,
      title,
      mode,
      chosenLabel,
      bestLabel,
      reason,
      snapshot,
      mastered: false,
      attempts: 0,
    });
  }

  pendingCount() {
    return this.items.filter((it) => !it.mastered).length;
  }

  markAttempt(itemId, correct) {
    for (const item of this.items) {
      if (item.id === itemId) {
        item.attempts = Number(item.attempts || 0) + 1;
        if (correct) item.mastered = true;
        this.save();
        return true;
      }
    }
    return false;
  }

  delete(itemId) {
    const before = this.items.length;
    this.items = this.items.filter((it) => it.id !== itemId);
    if (this.items.length !== before) {
      this.save();
      return true;
    }
    return false;
  }

  clearMastered() {
    const before = this.items.length;
    this.items = this.items.filter((it) => !it.mastered);
    if (this.items.length !== before) this.save();
    return before - this.items.length;
  }
}

// ================= 16 道精选大局观 / 残局题库 =================
function makeSnapshot({
  handSpecs,
  publicSpecs = [],
  extraVisibleSpecs = [],
  passedChi = [],
  baopai = false,
  bottomCount = 12,
  kind = 'discard',
  targetSpec = null,
  source = '接炮',
}) {
  const hand = handSpecs.map(([v, u]) => new Card(v, u));
  const publicCards = publicSpecs.map(([gKind, gCards]) => [
    gKind,
    ...gCards.map(([v, u]) => new Card(v, u)),
  ]);
  const target = targetSpec ? new Card(targetSpec[0], targetSpec[1]) : null;
  const extra = extraVisibleSpecs.map(([v, u]) => new Card(v, u));

  const player = new Player(1, true);
  player.receiveCards(hand);
  player.publicCards = publicCards;
  player.baopai = baopai;
  player.passedChi = new Set(passedChi.map(([v, u]) => faceIndexOf(v, u)));
  player.sortHand();

  const visible = [...hand, ...publicCards.flatMap((g) => g.slice(1)), ...extra];
  if (target) visible.push(target);
  const ps = PublicState.fromCards(visible, bottomCount);
  return snapshotFromPlayer(player, ps, { kind, targetCard: target, source });
}

export function getCuratedPuzzles() {
  const basePublic = [
    ['吃牌', [[1, true], [2, true], [3, true]]],
    ['碰牌', [[4, false], [4, false], [4, false]]],
    ['碰牌', [[5, false], [5, false], [5, false]]],
    ['碰牌', [[6, false], [6, false], [6, false]]],
    ['碰牌', [[8, true], [8, true], [8, true]]],
    ['碰牌', [[9, true], [9, true], [9, true]]],
  ];

  return [
    {
      puzzleId: 'macro_18_size_vs_seq',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 1 · 18张满手：顺子与大小搭交错怎么拆？',
      prompt: '仅 1 组明碰，手握 18 张牌！里面同时交织了「一二三」「二七十」、暗坎和「大小搭（五伍/六陆）」，打哪张能立刻最优进听？',
      tip: '提示：先锁定高息骨架（暗坎、二七十、一二三），再看顺子与大小搭谁占用了公共牌，切忌盲目拆核心进张！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, false], [2, false], [3, false],
          [2, true], [7, true], [10, true],
          [4, true], [4, true], [4, true],
          [5, false], [5, true], [6, false], [6, true],
          [7, false], [8, false], [9, false],
          [8, true], [10, false],
        ],
        publicSpecs: [['碰牌', [[1, true], [1, true], [1, true]]]],
        extraVisibleSpecs: [[5, false], [5, true], [8, true], [8, true]],
        bottomCount: 15,
      }),
    },
    {
      puzzleId: 'macro_18_kan_2710_fork',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 2 · 18张中盘：拆孤张还是拆重复搭子？',
      prompt: '18 张手牌包含两坎暗牌、多组顺子搭与大小搭，场上已有不少废牌。整体统筹全手牌，打哪张进张面最宽？',
      tip: '提示：注意大小搭（同数字不同大小）和顺子搭的重叠关系，还要结合场上废牌看看哪些搭子已经变薄。',
      snapshot: makeSnapshot({
        handSpecs: [
          [2, false], [2, false], [2, false],
          [9, true], [9, true], [9, true],
          [1, true], [2, true], [3, true],
          [4, false], [5, false], [6, false],
          [5, true], [6, true], [7, true],
          [3, false], [3, false], [8, false],
        ],
        publicSpecs: [['碰牌', [[10, true], [10, true], [10, true]]]],
        extraVisibleSpecs: [[7, false], [9, false], [3, false]],
        bottomCount: 14,
      }),
    },
    {
      puzzleId: 'macro_16_keep_pair_after_zhao',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 3 · 招牌后 17 张：留将与拆大小搭',
      prompt: '你已经招了一组「肆」（胡牌必须留一对将！），手里 17 张牌里顺子、二七十、对子、大小搭混在一起，打哪张既保将牌又听最多好牌？',
      tip: '提示：有招/隆后绝对不能拆掉唯一将牌；对比留不同对子作将时，剩余面子能组成的活张数与息数！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, false], [2, false], [3, false],
          [2, true], [7, true], [10, true],
          [5, false], [6, false], [7, false],
          [8, false], [8, false],
          [9, true], [9, true],
          [6, true], [6, true], [6, false],
          [3, true],
        ],
        publicSpecs: [['招牌', [[4, true], [4, true], [4, true], [4, true]]]],
        extraVisibleSpecs: [[9, true], [9, true], [6, true], [1, true]],
        bottomCount: 13,
      }),
    },
    {
      puzzleId: 'macro_15_red_and_mixed',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 4 · 15张统筹：大小搭 + 二七十 + 红字卡点',
      prompt: '2 组明牌 + 15 张手牌，手里红字较多，且「二/七/十」与「大小搭」多路纠缠。这一手打错一步就会少 1~2 档！',
      tip: '提示：数清楚全手+明牌的红字数（记住 1/3/4/5/≥10 加档，2/6/7/8/9 不加档），同时兼顾听牌活张！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, true], [2, true], [3, true],
          [2, false], [7, false], [10, false],
          [5, true], [5, true], [5, false],
          [6, false], [7, true], [8, false],
          [8, true], [9, true], [10, true],
        ],
        publicSpecs: [
          ['碰牌', [[4, false], [4, false], [4, false]]],
          ['吃牌', [[1, false], [2, false], [3, false]]],
        ],
        extraVisibleSpecs: [[7, false], [6, true], [9, false]],
        bottomCount: 12,
      }),
    },
    {
      puzzleId: 'macro_15_multi_wait_route',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 5 · 15张复合牌型：多面听牌路线抉择',
      prompt: '手牌 15 张连成一片（四五六七八 + 大小搭 + 暗坎），至少有 4 种不同的拆牌听牌路线，哪种打法综合期望最高？',
      tip: '提示：把 15 张手牌拆成 5 组看——有些牌能同时兼容顺子和大小搭，打出边缘废张往往能开出 3~4 面大听口！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, true], [1, true], [1, true],
          [4, false], [5, false], [6, false],
          [5, false], [6, false], [7, false],
          [6, true], [7, true], [8, true],
          [8, false], [9, false], [9, true],
        ],
        publicSpecs: [
          ['碰牌', [[2, true], [2, true], [2, true]]],
          ['碰牌', [[3, false], [3, false], [3, false]]],
        ],
        extraVisibleSpecs: [[4, false], [4, false], [7, false], [10, false]],
        bottomCount: 11,
      }),
    },
    {
      puzzleId: 'macro_12_passed_chi_trap',
      category: '大局观',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '大局观 6 · 12张中盘：带「过吃禁吃」限制的路线规划',
      prompt: '12 张手牌正处于一向听关键期，但你本局已经「禁吃」了小三和肆！哪些搭子其实已经被锁死，该优先拆掉？',
      tip: '提示：被禁吃的牌不能吃进成顺子（但仍可胡），所以单靠禁吃牌补齐的搭子价值大跌，应转向活搭！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, false], [2, false],
          [3, true], [5, true],
          [2, true], [7, true], [10, true],
          [6, false], [7, false], [8, false],
          [8, true], [9, true],
        ],
        publicSpecs: [
          ['碰牌', [[4, false], [4, false], [4, false]]],
          ['碰牌', [[5, false], [5, false], [5, false]]],
          ['碰牌', [[1, true], [1, true], [1, true]]],
        ],
        passedChi: [[3, false], [4, true]],
        extraVisibleSpecs: [[3, false], [4, true], [7, true]],
        bottomCount: 13,
      }),
    },
    {
      puzzleId: 'macro_chi_14_multi_plan',
      category: '吃牌抉择',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '复杂吃牌 1 · 14张多吃法（顺子/大小搭/比牌/不吃）',
      prompt: '手里 14 张牌，上家打出「六」，你同时可以用顺子吃、大小搭吃，还可能触发比牌！哪种吃法（或不吃）大局最好？',
      tip: '提示：比较每种吃法吃完打出一张后的整体手牌结构——警惕把原本成型的顺子或高息搭子吃散！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, false], [2, false], [3, false],
          [2, true], [7, true], [10, true],
          [4, false], [5, false], [7, false], [8, false],
          [6, true], [6, true],
          [9, false], [9, true],
        ],
        publicSpecs: [
          ['碰牌', [[1, true], [1, true], [1, true]]],
          ['碰牌', [[4, true], [4, true], [4, true]]],
        ],
        kind: 'chi',
        targetSpec: [6, false],
        source: '接炮',
        extraVisibleSpecs: [[3, false], [9, false], [9, true]],
        bottomCount: 12,
      }),
    },
    {
      puzzleId: 'macro_chi_14_bi_tradeoff',
      category: '吃牌抉择',
      difficulty: '大局观',
      defaultMode: '平衡',
      stepNo: 1,
      title: '复杂吃牌 2 · 14张手里已有「二」，吃「二」必触发比牌！',
      prompt: '上家打出小「二」，你手里本身还有一张小「二」，吃牌就会触发「强制比牌」一口气亮出 6 张牌！值不值得吃？',
      tip: '提示：手里有「一二三」+「二七十」双重机会时，触发比牌反而可能一次把 3 息 + 6 息全部落袋为安！',
      snapshot: makeSnapshot({
        handSpecs: [
          [1, false], [2, false], [3, false],
          [7, false], [10, false],
          [4, true], [5, true], [6, true],
          [8, false], [9, false],
          [8, true], [8, true],
          [5, false], [9, true],
        ],
        publicSpecs: [
          ['碰牌', [[1, true], [1, true], [1, true]]],
          ['碰牌', [[3, true], [3, true], [3, true]]],
        ],
        kind: 'chi',
        targetSpec: [2, false],
        source: '接炮',
        extraVisibleSpecs: [[7, false], [10, false]],
        bottomCount: 13,
      }),
    },
    {
      puzzleId: 'curated_chi_decline_keep_xi',
      category: '吃牌抉择',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '吃牌抉择 3 · 诱人的顺子吃不吃？',
      prompt: '上家打出「四」，你可以用「二、三」吃成二三四，但手里已有「一、二、三、七、十」正在听小二！',
      tip: '提示：吃掉「四」会拆掉 1-2-3 的 3 息，还因为多出一组 0 息明吃而丢掉「每组有胡子 +1 档」。',
      snapshot: makeSnapshot({
        handSpecs: [[1, false], [2, false], [3, false], [7, false], [10, false]],
        publicSpecs: basePublic.slice(0, -1),
        kind: 'chi',
        targetSpec: [4, false],
        source: '接炮',
        bottomCount: 9,
      }),
    },
    {
      puzzleId: 'curated_chi_accept_tenpai',
      category: '吃牌抉择',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '吃牌抉择 4 · 关键一吃立刻进听',
      prompt: '上家打出「三」，手牌「一、二、五、六、玖」，现在还没听牌，吃还是不吃？',
      tip: '提示：吃成一二三不仅白捡 3 息，还能甩掉孤张「玖」立刻两面听「四 / 七」！',
      snapshot: makeSnapshot({
        handSpecs: [[1, false], [2, false], [5, false], [6, false], [9, true]],
        publicSpecs: basePublic.slice(0, -1),
        kind: 'chi',
        targetSpec: [3, false],
        source: '接炮',
        bottomCount: 12,
      }),
    },
    {
      puzzleId: 'curated_heqie_all_xi',
      category: '何切取舍',
      difficulty: '基础',
      defaultMode: '平衡',
      stepNo: 1,
      title: '收官何切 1 · 护「全组有胡子」冲高档',
      prompt: '明牌 6 组全有胡子（15 息），手牌「一、二、四」，打哪张能同时拿到高息与「每组有胡子」加档？',
      tip: '提示：留意 1-2-3 有 3 息，而 2-3-4 为 0 息；每组都有胡子能额外 +1 档！',
      snapshot: makeSnapshot({
        handSpecs: [[1, false], [2, false], [4, false]],
        publicSpecs: basePublic,
        bottomCount: 11,
      }),
    },
    {
      puzzleId: 'curated_heqie_2710',
      category: '何切取舍',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '何切取舍 2 · 留「二七十」还是留普通顺子？',
      prompt: '手牌「贰、柒、捌、玖、拾、陆」，已有 5 组明牌，打哪张听牌收益最高？',
      tip: '提示：大字「贰柒拾」独占 9 息且带红字加成，优先保住二七十框架！',
      snapshot: makeSnapshot({
        handSpecs: [[2, true], [7, true], [8, true], [9, true], [10, true], [6, true]],
        publicSpecs: basePublic.slice(0, -1),
        bottomCount: 10,
      }),
    },
    {
      puzzleId: 'curated_red_bonus_cut',
      category: '红字卡点',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '红字卡点 · 精准卡「1红加档」翻倍收益',
      prompt: '老八开中红字数 ∈ {1, 3, 4, 5, ≥10} 加 1 档，2 张红字却不加档！手牌「五、六、七」，怎么打？',
      tip: '提示：目前明牌已有 1 张红字(贰)，打掉小七可把最终红字卡在 1 张，而留小七会落入 2 红尴尬区。',
      snapshot: makeSnapshot({
        handSpecs: [[5, false], [6, false], [7, false]],
        publicSpecs: basePublic,
        bottomCount: 12,
      }),
    },
    {
      puzzleId: 'curated_counting_dead_wait',
      category: '记牌避死听',
      difficulty: '基础',
      defaultMode: '平衡',
      stepNo: 1,
      title: '记牌避死听 1 · 识破绝张死听，果断改听活牌',
      prompt: '手牌「一、二、三」，看似打三听一二三或打一听二三四，但仔细看场上已亮出的牌！',
      tip: '提示：场上已经露出了 3 张小三，加上你手里这张共 4 张——小三已经绝张了！',
      snapshot: makeSnapshot({
        handSpecs: [[1, false], [2, false], [3, false]],
        publicSpecs: [
          ['吃牌', [[1, true], [2, true], [3, true]]],
          ['碰牌', [[3, false], [3, false], [3, false]]],
          ['碰牌', [[5, false], [5, false], [5, false]]],
          ['碰牌', [[6, false], [6, false], [6, false]]],
          ['碰牌', [[8, true], [8, true], [8, true]]],
          ['碰牌', [[9, true], [9, true], [9, true]]],
        ],
        bottomCount: 10,
      }),
    },
    {
      puzzleId: 'curated_counting_discards',
      category: '记牌避死听',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '记牌避死听 2 · 紧盯废牌堆避开枯井',
      prompt: '手牌「四、五、六」，场上废牌已经扔出了 3 张「三」和 2 张「六」，打四还是打六？',
      tip: '提示：数清两边待牌的未见张数——打六听「三(剩1)、六(剩1)」仅 2 张，打四听「四(剩3)、七(剩4)」足足 7 张！',
      snapshot: makeSnapshot({
        handSpecs: [[4, false], [5, false], [6, false]],
        publicSpecs: [
          ['碰牌', [[2, true], [2, true], [2, true]]],
          ['碰牌', [[7, true], [7, true], [7, true]]],
          ['碰牌', [[8, false], [8, false], [8, false]]],
          ['碰牌', [[9, false], [9, false], [9, false]]],
          ['碰牌', [[8, true], [8, true], [8, true]]],
          ['碰牌', [[9, true], [9, true], [9, true]]],
        ],
        extraVisibleSpecs: [[3, false], [3, false], [3, false], [6, false], [6, false]],
        bottomCount: 8,
      }),
    },
    {
      puzzleId: 'curated_baopai_value',
      category: '爆牌判断',
      difficulty: '进阶',
      defaultMode: '平衡',
      stepNo: 1,
      title: '爆牌判断 · 20张开局听牌，要不要爆牌？',
      prompt: '手牌已满足起胡息且听「三」（未见 4 张），当前胡牌 3 档，爆牌可升 4 档（每家 8 点 → 14 点）。',
      tip: '提示：活张充足且未达 5 档封顶时，爆牌 +1 档收益非常可观！',
      snapshot: makeSnapshot({
        handSpecs: [[1, false], [2, false]],
        publicSpecs: basePublic,
        kind: 'baopai',
        bottomCount: 19,
      }),
    },
  ];
}

export function puzzleFromMistake(item) {
  const snap = item.snapshot;
  const kind = snap.kind;
  const chosenLabel = item.chosenLabel || item.chosen_label || '';
  let prompt;
  if (kind === 'chi') {
    const t = decodeCard(snap.targetCard || snap.target_card);
    prompt = `【实战错题重练】上次面对「${t.char}」你选了「${chosenLabel}」（${item.tag}），这次怎么选？`;
  } else if (kind === 'baopai') {
    prompt = `【实战错题重练】上次开局爆牌你选了「${chosenLabel}」（${item.tag}），这次怎么选？`;
  } else {
    prompt = `【实战错题重练】上次这手你选了「${chosenLabel}」（${item.tag}），这次重新判断打哪张！`;
  }
  return {
    puzzleId: item.id,
    category: item.category || '实战错题',
    difficulty: '实战',
    title: item.title,
    prompt,
    tip: `记录时间：${item.timestamp || ''} · 复盘目标：${item.mode || '平衡'}`,
    snapshot: snap,
    defaultMode: item.mode || '平衡',
    sourceMistakeId: item.id,
    previousWrong: chosenLabel,
    stepNo: 1,
  };
}

export function puzzleFromReviewRecord(record, mode = null) {
  const snap = record.snapshot;
  const kind = snap.kind;
  const step = record.step || 1;
  const chosenLabel = record.label || '';
  const useMode = mode || record.mode || '平衡';
  let prompt;
  if (kind === 'chi') {
    const t = decodeCard(snap.targetCard || snap.target_card);
    prompt = `【实战第 ${step} 步重演】当时面对「${t.char}」你选了「${chosenLabel}」，现在重新试试别的吃法或过牌！`;
  } else if (kind === 'baopai') {
    prompt = `【实战第 ${step} 步重演】当时开局听牌你选了「${chosenLabel}」，现在重新权衡是否爆牌。`;
  } else {
    prompt = `【实战第 ${step} 步重演】当时手牌 ${(snap.hand || []).length} 张，你选了「${chosenLabel}」，现在重新打一张并可继续往后推演！`;
  }
  return {
    puzzleId: `review_step_${step}_${(snap.hand || []).length}`,
    category: '实战复盘',
    difficulty: '实战',
    title: `实战第 ${step} 步重推演 · ${record.action || ''}`,
    prompt,
    tip: `原实战选择：${chosenLabel} · 复盘目标：${useMode}`,
    snapshot: snap,
    defaultMode: useMode,
    previousWrong: chosenLabel,
    stepNo: 1,
  };
}

export async function generateRandomPuzzle({ kindFilter = null, stage = 'macro', seed = null } = {}) {
  const rng = seed !== null && seed !== undefined ? createSeededRng(seed) : Math.random;
  const candidates = [];
  const effectiveKind = stage === 'chi' ? 'chi' : kindFilter;

  const handMatchesStage = (n) => {
    if (stage === 'macro') return n >= 11;
    if (stage === 'endgame') return n >= 3 && n <= 10;
    return n >= 3;
  };

  for (let trial = 0; trial < 20; trial++) {
    if (candidates.length >= 3) break;
    const game = new GameCore({
      humanId: 0,
      totalRounds: 1,
      rng: createSeededRng(Math.floor(rng() * 1e7) + trial * 97),
    });
    const origDiscard = game._doDiscard.bind(game);
    const origChi = game._chooseAiChi.bind(game);

    game._doDiscard = async (player) => {
      const n = player.rawCards.length;
      if ((effectiveKind === null || effectiveKind === 'discard') && handMatchesStage(n)) {
        const ps = game._aiPublicState(player);
        const coach = new DiscardCoach(player, ps);
        const sorted = orderedChoices(coach.choices, '平衡');
        if (sorted.length >= 3) {
          const [top, second] = sorted;
          const interesting =
            (top.winningCopies > 0 && second.winningCopies === 0) ||
            (top.winningCopies > 0 && top.huValue - second.huValue >= 6) ||
            (top.winningCopies === 0 && top.shapeScore - second.shapeScore >= 5.0);
          if (interesting) {
            const snap = snapshotFromPlayer(player, ps, { kind: 'discard' });
            const tag =
              n >= 11
                ? top.winningCopies > 0
                  ? '大局观 · 听牌冲刺'
                  : '大局观 · 整体理牌'
                : '残局收官';
            candidates.push({
              puzzleId: `rand_d_${Math.floor(rng() * 900000) + 1000}`,
              category: n >= 11 ? '大局观' : '何切取舍',
              difficulty: n >= 11 ? '大局观' : '进阶',
              defaultMode: '平衡',
              stepNo: 1,
              title: `实战抽题（${n}张）· ${tag}`,
              prompt: `真实牌局实况：你当前手牌 ${n} 张、副露 ${player.publicCards.length} 组、底牌剩 ${ps.bottomCount} 张，打哪张大局最优？`,
              tip: '提示：先在心里把顺子、大小搭、暗坎与二七十归类，再结合场上已亮出的牌判断舍谁！',
              snapshot: snap,
            });
          }
        }
      }
      return await origDiscard(player);
    };

    game._chooseAiChi = (player, targetCard, chiPlans) => {
      const n = player.rawCards.length;
      if (
        (effectiveKind === null || effectiveKind === 'chi') &&
        chiPlans.length > 0 &&
        (stage !== 'endgame' || n <= 10)
      ) {
        const ps = game._aiPublicState(player, targetCard);
        const coach = new ChiCoach(player, targetCard, chiPlans, ps);
        const rated = [...coach.options].sort((a, b) =>
          compareTuples(b.rating('平衡'), a.rating('平衡'))
        );
        if (rated.length >= 2) {
          const [top, second] = rated;
          const tp = top.position('平衡');
          const sp = second.position('平衡');
          const interesting =
            chiPlans.length >= 2 ||
            (top.huNow !== null && second.huNow === null) ||
            (tp && sp && tp.winningCopies > 0 && sp.winningCopies === 0) ||
            (tp && sp && tp.winningCopies > 0 && tp.huValue - sp.huValue >= 6) ||
            (tp && sp && tp.shapeScore - sp.shapeScore >= 5.0);
          if (interesting) {
            const snap = snapshotFromPlayer(player, ps, {
              kind: 'chi',
              targetCard,
              source: '接炮',
            });
            candidates.push({
              puzzleId: `rand_c_${Math.floor(rng() * 900000) + 1000}`,
              category: '吃牌抉择',
              difficulty: n >= 11 ? '大局观' : '进阶',
              defaultMode: '平衡',
              stepNo: 1,
              title: `实战抽题（${n}张）· 面对「${targetCard.char}」怎么选？`,
              prompt: `真实牌局实况：手牌 ${n} 张，场上亮出「${targetCard.char}」（底牌剩 ${ps.bottomCount} 张），选哪种吃法还是直接不吃？`,
              tip: '提示：对比吃牌后的剩余手牌骨架、听牌活张、新增息数与过吃禁吃代价。',
              snapshot: snap,
            });
          }
        }
      }
      return origChi(player, targetCard, chiPlans);
    };

    await game.playOneRound();
  }

  if (candidates.length > 0) {
    return candidates[Math.floor(rng() * candidates.length)];
  }
  const curated = getCuratedPuzzles();
  const pool = stage === 'macro' ? curated.filter((p) => p.difficulty === '大局观') : curated;
  return pool[Math.floor(rng() * pool.length)];
}

export function buildPuzzleContext(puzzle) {
  const snap = puzzle.snapshot;
  const player = reconstructPlayer(snap);
  const ps = publicStateFromDict(snap);
  const kind = snap.kind;
  const targetRaw = snap.targetCard || snap.target_card || null;
  const target = targetRaw ? decodeCard(targetRaw) : null;

  let coach;
  if (kind === 'discard') {
    coach = new DiscardCoach(player, ps);
  } else if (kind === 'chi') {
    const plans = player.checkChiAll(target);
    coach = new ChiCoach(player, target, plans, ps);
  } else if (kind === 'baopai') {
    coach = new BaopaiCoach(player, ps);
  } else {
    throw new Error(`未知残局类型: ${kind}`);
  }
  return { player, ps, coach, target };
}

export function advancePuzzleStep(puzzle, chosenAnswer, mode = '平衡', seed = null) {
  const { player, ps, target } = buildPuzzleContext(puzzle);
  const kind = puzzle.snapshot.kind;
  const counts = Array.from(ps.visibleCounts);
  let bottomLeft = ps.bottomCount;
  const stepNo = puzzle.stepNo || 1;
  const baseTitle = puzzle.title.split(' · ')[0];

  if (kind === 'discard') {
    const card = player.rawCards.find((c) => faceKey(c) === faceKey(chosenAnswer));
    if (!card) return null;
    player.discardCard(card);
  } else if (kind === 'chi') {
    if (chosenAnswer.plan === null) {
      player.addPassedChi(target);
    } else {
      player.actionChi(target, chosenAnswer.plan);
      if (player.rawCards.length >= 2) {
        const nextPs = new PublicState(Uint8Array.from(counts), bottomLeft);
        const snap = snapshotFromPlayer(player, nextPs, { kind: 'discard' });
        return {
          puzzleId: `${puzzle.puzzleId}_step${stepNo + 1}`,
          category: puzzle.category,
          difficulty: puzzle.difficulty,
          title: `${baseTitle} · 第 ${stepNo + 1} 步（吃完出牌）`,
          prompt: `你刚才选择了「${chosenAnswer.title}」，现在轮到你打出一张手牌，怎么打延续大局？`,
          tip: '提示：结合刚亮出的副露与手牌剩余结构，选择最顺畅的出牌。',
          snapshot: snap,
          defaultMode: mode,
          stepNo: stepNo + 1,
        };
      }
      return null;
    }
  } else {
    return null;
  }

  const rng = seed !== null && seed !== undefined ? createSeededRng(seed) : Math.random;
  const unseenPool = [];
  for (let idx = 0; idx < 20; idx++) {
    const rem = Math.max(0, 4 - counts[idx]);
    const v = (idx >> 1) + 1;
    const u = (idx & 1) === 1;
    for (let k = 0; k < rem; k++) unseenPool.push([v, u]);
  }
  if (unseenPool.length === 0 || bottomLeft <= 1 || player.rawCards.length < 3) return null;

  shuffleArray(unseenPool, rng);
  const simDrops = Math.min(2, Math.max(0, unseenPool.length - 3));
  for (let i = 0; i < simDrops; i++) {
    const [dv, du] = unseenPool.pop();
    counts[faceIndexOf(dv, du)] += 1;
    bottomLeft = Math.max(1, bottomLeft - 1);
  }

  shuffleArray(unseenPool, rng);
  for (const [v, u] of unseenPool) {
    const incoming = new Card(v, u);
    if (player.checkHu(incoming)[0]) continue;
    if (!player.baopai && player.checkPeng(incoming)) {
      counts[faceIndexOf(v, u)] += 1;
      bottomLeft = Math.max(1, bottomLeft - 1);
      player.actionPeng(incoming);
      if (player.rawCards.length >= 2) {
        const nextPs = new PublicState(Uint8Array.from(counts), bottomLeft);
        const snap = snapshotFromPlayer(player, nextPs, { kind: 'discard' });
        return {
          puzzleId: `${puzzle.puzzleId}_step${stepNo + 1}`,
          category: puzzle.category,
          difficulty: puzzle.difficulty,
          title: `${baseTitle} · 第 ${stepNo + 1} 步（碰「${incoming.char}」后出牌）`,
          prompt: `推进到下一巡：场上来了一张「${incoming.char}」触发了强制碰牌！碰完后你现在手牌 ${player.rawCards.length} 张，打哪张？`,
          tip: '提示：碰牌后手牌变短、明息增加，重新审视剩余搭子与听牌路线！',
          snapshot: snap,
          defaultMode: mode,
          stepNo: stepNo + 1,
        };
      }
    }
    if (!player.baopai && player.checkChiAll(incoming).length > 0) {
      counts[faceIndexOf(v, u)] += 1;
      bottomLeft = Math.max(1, bottomLeft - 1);
      const nextPs = new PublicState(Uint8Array.from(counts), bottomLeft);
      const snap = snapshotFromPlayer(player, nextPs, {
        kind: 'chi',
        targetCard: incoming,
        source: '接炮',
      });
      return {
        puzzleId: `${puzzle.puzzleId}_step${stepNo + 1}`,
        category: puzzle.category,
        difficulty: puzzle.difficulty,
        title: `${baseTitle} · 第 ${stepNo + 1} 步（来牌「${incoming.char}」）`,
        prompt: `推进到下一巡：上家打出「${incoming.char}」（底牌剩 ${bottomLeft} 张），延续你的大局思路，吃还是不吃？`,
        tip: '提示：结合刚才打出的牌（已禁吃）和当前整体手牌结构决定是否吃牌。',
        snapshot: snap,
        defaultMode: mode,
        stepNo: stepNo + 1,
      };
    }
  }
  return null;
}

export function formatTopDiscardLines(player, ps, coach, chosenCard, mode) {
  const ranked = orderedChoices(coach.choices, mode);
  const lines = [`【${mode}目标 · Top 3 大局对比】`];
  ranked.slice(0, 3).forEach((c, i) => {
    const card = c.card;
    let mark = i === 0 ? ' ★最优' : '';
    if (chosenCard && faceKey(card) === faceKey(chosenCard)) mark += ' [你选]';
    if (c.winningCopies) {
      const avg = ((2 * c.huValue) / c.winningCopies).toFixed(1);
      const waits = c.waitingCards
        .slice(0, 4)
        .map(([v, u, n]) => `${charOfFace(v, u)}(${n})`)
        .join('、');
      lines.push(`  ${i + 1}. 打「${card.char}」${mark}：已听 ${waits}（共${c.winningCopies}张，均得 ${avg} 点）`);
    } else {
      lines.push(`  ${i + 1}. 打「${card.char}」${mark}：未听，整体牌型潜力分 ${c.shapeScore.toFixed(1)}`);
    }
  });
  if (ranked.length > 0) {
    const bestCard = ranked[0].card;
    const rem = [...player.rawCards];
    const idx = rem.findIndex((x) => faceKey(x) === faceKey(bestCard));
    if (idx !== -1) rem.splice(idx, 1);
    const passed = new Set(player.passedChi);
    passed.add(faceKey(bestCard));
    const planText = handPlan(rem, ps, passed);
    const compactPlan = planText
      .split('\n')
      .map((s) => s.trim())
      .filter(Boolean)
      .join(' | ');
    lines.push(`【打「${bestCard.char}」后的大局骨架】${compactPlan}`);
  }
  return lines.join('\n');
}

export function formatTopChiLines(coach, chosenOption, mode) {
  const ranked = [...coach.options].sort((a, b) => compareTuples(b.rating(mode), a.rating(mode)));
  const lines = [`【${mode}目标 · 吃牌方案对比】`];
  ranked.slice(0, 3).forEach((opt, i) => {
    let mark = i === 0 ? ' ★最优' : '';
    if (opt === chosenOption) mark += ' [你选]';
    const summary = opt.summary(mode).replace(/\n/g, ' · ');
    lines.push(`  ${i + 1}. ${opt.title}（${opt.description}）${mark} → ${summary}`);
  });
  return lines.join('\n');
}

function hasDeadWaitAfterDiscard(player, ps, discardCard) {
  const zeroFaces = [];
  for (let idx = 0; idx < 20; idx++) {
    if (ps.visibleCounts[idx] >= 4) zeroFaces.push([(idx >> 1) + 1, (idx & 1) === 1]);
  }
  if (zeroFaces.length === 0) return false;
  const sim = player.copyForAnalysis();
  const idx = sim.rawCards.findIndex((c) => faceKey(c) === faceKey(discardCard));
  if (idx === -1) return false;
  sim.rawCards.splice(idx, 1);
  for (const [v, u] of zeroFaces) {
    if (sim.checkHu(new Card(v, u))[0]) return true;
  }
  return false;
}

export function pickProverb(player, ps, kind, coach, chosen = null, mode = '平衡') {
  const make = (tag, motto, note) => ({ tag, motto, note });

  if (kind === 'baopai') {
    if (coach.totalCopies === 0) {
      return make('爆牌口诀', '听口已绝莫盲爆，留活路比锁手高', '当前待牌在场上已无未见张，爆牌会锁死吃碰改听，反而不划算。');
    }
    if (coach.recommendBaopai()) {
      return make('爆牌口诀', '开局听活未封顶，果断爆牌多一档', '开局即听且活张充足、尚未到 5 档封顶时，爆牌白赚 1 档收益非常可观。');
    }
    return make('爆牌口诀', '五档封顶不必爆，留手防变最稳妥', '当前待牌已经达到 5 档封顶，爆牌无法再加点，不爆反而保留调整空间。');
  }

  const allPubXi =
    player.publicCards.length > 0 &&
    player.publicCards.every((g) => getGroupXi(g[0], g.slice(1)) > 0);

  if (kind === 'discard') {
    const ranked = orderedChoices(coach.choices, mode);
    if (!ranked.length) {
      return make('大局口诀', '先定暗坎与二七十，再留两面大小搭', '稳住核心高息骨架，再理顺剩余搭子。');
    }
    const best = ranked[0];
    const chosenC = chosen ? coach.choices.find((c) => faceKey(c.card) === faceKey(chosen)) : null;
    const comp = chosenC && chosenC !== best ? chosenC : ranked[1] || null;

    if (best.winningCopies > 0) {
      if (comp && comp.winningCopies === 0 && hasDeadWaitAfterDiscard(player, ps, comp.card)) {
        return make('记牌口诀', '三张已亮莫死等，绝张变废早换听', '场上已亮满 4 张的牌绝不会再摸到，别守着绝张死听，果断转听活牌。');
      }
      if (comp && comp.winningCopies > 0 && best.winningCopies - comp.winningCopies >= 2) {
        return make(
          '记牌口诀',
          '两头听口先数废，避开枯井听活水',
          `打「${best.card.char}」听 ${best.winningCopies} 张活牌，比打「${comp.card.char}」（${comp.winningCopies} 张）活水多得多。`
        );
      }
    }

    if (player.hasFourGroup()) {
      return make('留将口诀', '一招一隆须留将，唯一对子莫轻拆', '招过或隆过牌后胡牌必须配一对将牌，切忌把唯一对子拆散导致断胡路。');
    }

    if (best.winningCopies > 0 && comp && comp.winningCopies > 0) {
      const bestAvg = (2 * best.huValue) / best.winningCopies;
      const compAvg = (2 * comp.huValue) / comp.winningCopies;
      if (bestAvg > compAvg + 0.5 && best.card.isRed !== comp.card.isRed) {
        const redAll = player.countRedAll();
        if ([2, 3, 4, 5, 6, 10].includes(redAll)) {
          return make(
            '红字口诀',
            '红字一三四五加，二红尴尬十红狂',
            `老八开中 1/3/4/5/≥10 红加 1 档、2 红与 6~9 红不加档；当前手+明牌共 ${redAll} 红，舍红留黑差一整档！`
          );
        }
      }
    }

    if (allPubXi && best.winningCopies > 0) {
      const bestTiers = best.waitingDetails.map((w) => w[4]);
      const compTiers = comp && comp.winningCopies ? comp.waitingDetails.map((w) => w[4]) : [];
      if (compTiers.length && Math.max(...bestTiers) > Math.max(...compTiers)) {
        return make('满胡口诀', '明牌全息别破格，保住有息多一档', '你已有明牌每组都带息，收官继续凑一二三/二七十或碰坎，能白赚「每组有胡子 +1 档」。');
      }
    }

    if (player.passedChi.size > 0 && best.winningCopies === 0) {
      return make('过吃口诀', '打出过吃永禁吃，留作胡口仍有效', '已禁吃的牌不能再吃进成顺，依赖它的搭子价值大跌，优先拆禁吃死搭、转留活搭。');
    }

    const handFaces = new Set(player.rawCards.map(faceKey));
    const has2710 = [false, true].some((u) =>
      [2, 7, 10].every((v) => handFaces.has(faceIndexOf(v, u)))
    );
    if (has2710 && ![2, 7, 10].includes(best.card.value) && comp && [2, 7, 10].includes(comp.card.value)) {
      return make('息数口诀', '先保暗坎二七十，再看顺子大小搭', '二七十（小6/大9息）与暗坎是凑够 10 息起胡与冲高档的命脉，优先保住别轻易拆散。');
    }

    if (best.winningCopies > 0 && chosenC && chosenC.winningCopies === 0) {
      return make('听牌口诀', '能听先听莫贪散，活张在手胡得快', `这手打「${best.card.char}」已可直接听 ${best.winningCopies} 张活牌，先确保进听再挑高档。`);
    }

    if (player.rawCards.length >= 11) {
      return make('大局口诀', '先定暗坎与二七十，再留两面大小搭', '中前盘牌多时先锁定暗坎与高息三张，优先甩孤张边缘牌，少拆兼顾顺子和大小搭的联络张。');
    }
    return make('收官口诀', '宁留两面活进张，不守边卡独一张', '中后盘进张机会有限，保留两面听或带息好搭，果断舍弃低效孤张。');
  }

  if (kind === 'chi') {
    const best = coach.recommendation(mode);
    if (best.huNow !== null) {
      return make('吃牌口诀', '明吃成胡别犹豫，落袋为安最实在', '这手吃完即可直接全明牌胡，第一时间落袋为安，绝不要误点过牌。');
    }
    if (best.plan === null && allPubXi && coach.options.some((o) => o.plan !== null && o.addedXi === 0)) {
      return make('满胡口诀', '明吃零息毁满胡，保住有息多一档', '你已有明牌全都有息，若吃进一组 0 息普通顺子，会直接丢掉「每组有胡子 +1 档」。');
    }
    if (best.plan !== null && best.plan.length > 1) {
      return make('比牌口诀', '手中有牌吃必比，顺带落息反赚番', '手里已有同面牌时吃牌会触发比牌；若能顺势把一二三或二七十一起落袋，反而大赚息数。');
    }
    if (best.plan !== null && best.addedXi >= 3) {
      return make('息数口诀', '二七十与一二三，有息明吃优先落', `这手吃进直接新增 ${best.addedXi} 息，既稳凑 10 息起胡底线，又加快整体进听。`);
    }
    if (best.plan === null) {
      return make('吃牌口诀', '无息散吃慎出手，莫把好搭吃成孤', '普通顺子 0 息且会暴露手牌；吃不进听或会拆散原有好骨架时，宁可过吃保形。');
    }
    const bestPos = best.position(mode);
    if (bestPos && bestPos.winningCopies > 0) {
      return make('吃牌口诀', '一吃进听莫迟疑，先手听牌占大机', `吃完后立刻听 ${bestPos.winningCopies} 张活牌，抢先听牌往往比贪大牌更容易胡出。`);
    }
    return make('吃牌口诀', '吃牌先看后一手，牌型变顺才出手', '吃牌后要立刻打出一张，务必先想好吃完打哪张、剩余手牌是否更通顺。');
  }

  return make('大局口诀', '先定暗坎与二七十，再留两面大小搭', '统筹全局再做取舍。');
}

export function evaluatePuzzleAnswer(puzzle, answer, mode = '平衡') {
  const { player, ps, coach } = buildPuzzleContext(puzzle);
  const kind = puzzle.snapshot.kind;
  const proverb = pickProverb(player, ps, kind, coach, answer, mode);

  if (kind === 'discard') {
    const best = coach.recommendation(mode);
    const recFaces = coach.recommendedFaces(mode);
    const correct = recFaces.has(faceKey(answer));
    const bestNames = Array.from(recFaces)
      .sort((a, b) => a - b)
      .map((idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1))
      .join(' / ');
    const topText = formatTopDiscardLines(player, ps, coach, answer, mode);
    return {
      correct,
      headline: correct
        ? `✅ 答对了！打「${answer.char}」正是 ${mode} 目标下的最优大局解。`
        : `❌ 这手建议打「${bestNames}」（你选了打「${answer.char}」）`,
      explanation: `${coach.review(answer, mode)}\n${topText}`,
      fullAnalysis: coach.details(mode),
      bestLabel: best ? `打 ${bestNames}` : '',
      bestAnswer: best ? best.card : null,
      proverb,
    };
  }

  if (kind === 'chi') {
    const best = coach.recommendation(mode);
    const bestRating = best.rating(mode);
    const correct = compareTuples(answer.rating(mode), bestRating) === 0;
    const tied = coach.options
      .filter((o) => compareTuples(o.rating(mode), bestRating) === 0)
      .map((o) => o.title);
    const bestNames = tied.join(' / ');
    const topText = formatTopChiLines(coach, answer, mode);
    return {
      correct,
      headline: correct
        ? `✅ 答对了！选「${answer.title}」正是 ${mode} 目标下的最优解。`
        : `❌ 这手建议选「${bestNames}」（你选了「${answer.title}」）`,
      explanation: `${coach.review(answer, mode)}\n${topText}`,
      fullAnalysis: coach.details(mode),
      bestLabel: bestNames,
      bestAnswer: best,
      proverb,
    };
  }

  if (kind === 'baopai') {
    const rec = coach.recommendBaopai();
    const correct = Boolean(answer) === rec;
    const bestLabel = rec ? '爆牌' : '不爆牌';
    const chosenLabel = answer ? '爆牌' : '不爆牌';
    const [title, detail] = coach.summary();
    return {
      correct,
      headline: correct
        ? `✅ 判断准确！「${chosenLabel}」是最优选择。`
        : `❌ 这手建议「${bestLabel}」（你选了「${chosenLabel}」）`,
      explanation: `${title}。${detail}`,
      fullAnalysis: coach.details(mode),
      bestLabel,
      bestAnswer: rec,
      proverb,
    };
  }

  throw new Error(`未知残局类型: ${kind}`);
}
