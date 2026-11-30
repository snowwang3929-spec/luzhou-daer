import test from 'node:test';
import assert from 'node:assert/strict';

import { Card, faceIndexOf } from '../src/core/card.js';
import { Player } from '../src/core/player.js';
import { AI, AI_PERSONALITIES, PublicState, resolvePersonality } from '../src/core/ai.js';
import { ChiCoach, DiscardCoach } from '../src/core/coach.js';
import { computeCardCounterState } from '../src/core/counter.js';
import { GameCore, assignAiPersonalities, createSeededRng } from '../src/core/game_core.js';
import {
  MistakeBook,
  advancePuzzleStep,
  buildPuzzleContext,
  evaluatePuzzleAnswer,
  generateRandomPuzzle,
  getCuratedPuzzles,
  puzzleFromMistake,
} from '../src/core/training.js';

function cards(values, upper = false) {
  return values.map((v) => new Card(v, upper));
}

function positivePublic() {
  return [
    ['吃牌', ...cards([1, 2, 3], true)],
    ['碰牌', ...cards([4, 4, 4])],
    ['碰牌', ...cards([5, 5, 5])],
    ['碰牌', ...cards([6, 6, 6])],
    ['碰牌', ...cards([8, 8, 8], true)],
    ['碰牌', ...cards([9, 9, 9], true)],
  ];
}

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
  };
}

// ============================================================
// 1. 多性格 AI 测试 (test_personalities.py)
// ============================================================
test('personalities: 快胡 vs 大牌 听牌取舍分化', () => {
  const p = new Player(1);
  p.publicCards = positivePublic();
  p.receiveCards(cards([1, 2, 3]));
  p.sortHand();
  const ps = PublicState.fromCards([...p.rawCards, ...p.publicCards.flatMap((g) => g.slice(1))]);

  const fastPick = AI.selectDiscard(p, ps, 'fast');
  const bigPick = AI.selectDiscard(p, ps, 'big');
  assert.deepEqual([fastPick.value, fastPick.isUpper], [1, false]);
  assert.ok(
    (bigPick.value === 2 && !bigPick.isUpper) || (bigPick.value === 3 && !bigPick.isUpper)
  );
  assert.notEqual(fastPick.value, bigPick.value);
});

test('personalities: 沉稳闷牌拒绝 0 息明吃，闪电快胡积极吃进', () => {
  const p = new Player(1);
  p.publicCards = [
    ['碰牌', ...cards([1, 1, 1], true)],
    ['碰牌', ...cards([9, 9, 9], true)],
  ];
  p.receiveCards([
    new Card(4, false), new Card(5, false),
    new Card(2, true), new Card(7, true),
    new Card(8, false), new Card(8, false),
    new Card(3, true), new Card(5, true),
    new Card(10, false), new Card(1, false),
    new Card(9, false), new Card(4, true),
    new Card(6, true), new Card(10, true),
  ]);
  p.sortHand();
  const target = new Card(6, false);
  const plans = p.checkChiAll(target);
  assert.ok(plans.length > 0);
  const ps = PublicState.fromCards([
    ...p.rawCards,
    ...p.publicCards.flatMap((g) => g.slice(1)),
    target,
  ]);

  assert.notEqual(AI.chooseChiWithState(p, target, plans, ps, 'fast'), null);
  assert.equal(AI.chooseChiWithState(p, target, plans, ps, 'stealth'), null);
});

test('personalities: 爆牌门槛按性格生效 & 随机混搭分配不同性格', () => {
  const p = new Player(1);
  p.publicCards = positivePublic();
  p.receiveCards(cards([1, 2]));
  p.sortHand();
  const ps = PublicState.fromCards(
    [...p.rawCards, ...p.publicCards.flatMap((g) => g.slice(1)), ...cards([3, 3, 3])],
    19
  );
  assert.equal(AI.wantBaopai(p, ps, 'big'), true);
  assert.equal(AI.wantBaopai(p, ps, 'fast'), false);
  assert.equal(AI.wantBaopai(p, ps, 'stealth'), false);
  assert.throws(() => resolvePersonality('nonexistent'));

  const assigned = assignAiPersonalities(1, 'random', createSeededRng(7));
  assert.ok(assigned[2] in AI_PERSONALITIES);
  assert.ok(assigned[3] in AI_PERSONALITIES);
  assert.notEqual(assigned[2], assigned[3]);
});

test('personalities: 混搭性格完整对局牌张守恒', async () => {
  for (const seed of [101, 202, 303]) {
    const game = new GameCore({
      humanId: 0,
      totalRounds: 1,
      aiPersonalities: { 1: 'fast', 2: 'big', 3: 'stealth' },
      rng: createSeededRng(seed),
    });
    assert.equal(game.getAiPersonality(1).key, 'fast');
    assert.equal(game.getAiPersonality(2).key, 'big');
    assert.equal(game.getAiPersonality(3).key, 'stealth');
    await game.playOneRound();
    const total =
      game.bottomCards.length +
      game.players.reduce(
        (s, p) => s + p.rawCards.length + p.publicCards.reduce((gs, g) => gs + g.length - 1, 0),
        0
      ) +
      Object.values(game.discardPiles).reduce((s, pile) => s + pile.length, 0);
    assert.ok(total === 79 || total === 80);
  }
});

// ============================================================
// 2. 实战记牌助手零作弊测试 (test_card_counter.py)
// ============================================================
test('card_counter: 准确统计手牌/桌面/绝张/禁吃/听口，且绝不偷看对手暗牌', () => {
  const game = new GameCore({ humanId: 1, totalRounds: 1 });
  const [p1, p2, p3] = game.players;
  p1.publicCards = positivePublic();
  p1.receiveCards(cards([1, 2]));
  p1.addPassedChi(new Card(7, false));

  game.discardPiles[2] = [new Card(4, false), new Card(3, false)];
  game.discardPiles[3] = [new Card(3, false)];
  game.bottomCards = cards([10, 10, 10, 10]);
  p2.receiveCards(cards([3, 3]));
  p3.receiveCards(cards([7, 7, 7]));

  const state = computeCardCounterState(game, p1);
  const byFace = new Map(state.entries.map((e) => [faceIndexOf(e.value, e.isUpper), e]));

  const e4 = byFace.get(faceIndexOf(4, false));
  assert.equal(e4.unseen, 0);
  assert.equal(e4.onTable, 4);
  assert.ok(state.deadCards.some((c) => c.value === 4 && !c.isUpper));

  const e3 = byFace.get(faceIndexOf(3, false));
  assert.equal(e3.unseen, 2);
  assert.equal(e3.isWait, true);

  const e7 = byFace.get(faceIndexOf(7, false));
  assert.equal(e7.isBanned, true);
  assert.equal(e7.unseen, 4);

  // 改动对手暗牌与底牌内容绝不影响记牌器
  p2.receiveCards(cards([1, 2, 5, 6], true));
  game.bottomCards = cards([1, 1, 1, 1]);
  const state2 = computeCardCounterState(game, p1);
  assert.deepEqual(
    state.entries.map((e) => [e.seen, e.unseen, e.inHand, e.onTable]),
    state2.entries.map((e) => [e.seen, e.unseen, e.inHand, e.onTable])
  );
});

// ============================================================
// 3. 16 道精选残局/大局观题库、口诀、随机抽题、多步推演与错题本 (test_training.py)
// ============================================================
test('training: 16 道精选专题题全部可解且最优解与大贰口诀一致', () => {
  const list = getCuratedPuzzles();
  assert.equal(list.length, 16);
  const byId = Object.fromEntries(list.map((p) => [p.puzzleId, p]));

  const macroIds = list.filter((p) => p.puzzleId.startsWith('macro_')).map((p) => p.puzzleId);
  assert.ok(macroIds.length >= 8);
  for (const pid of macroIds) {
    const p = byId[pid];
    const { player, coach } = buildPuzzleContext(p);
    assert.ok(player.rawCards.length >= 12, pid);
    if (p.snapshot.kind === 'discard') {
      const best = coach.recommendation('平衡').card;
      const res = evaluatePuzzleAnswer(p, best, '平衡');
      assert.equal(res.correct, true, pid);
      assert.ok(res.explanation.includes('Top 3 大局对比'));
      assert.ok(res.explanation.includes('大局骨架'));
    } else {
      const best = coach.recommendation('平衡');
      const res = evaluatePuzzleAnswer(p, best, '平衡');
      assert.equal(res.correct, true, pid);
      assert.ok(res.explanation.includes('吃牌方案对比'));
      assert.ok(coach.options.length >= 3, pid);
    }
  }

  // 专项题精确答案与口诀
  assert.equal(evaluatePuzzleAnswer(byId.curated_heqie_all_xi, new Card(4, false)).correct, true);
  assert.equal(evaluatePuzzleAnswer(byId.curated_heqie_all_xi, new Card(1, false)).correct, false);

  const deadWrong = evaluatePuzzleAnswer(byId.curated_counting_dead_wait, new Card(3, false));
  assert.equal(deadWrong.correct, false);
  assert.equal(deadWrong.proverb.tag, '记牌口诀');
  assert.equal(evaluatePuzzleAnswer(byId.curated_counting_dead_wait, new Card(1, false)).correct, true);

  const redWrong = evaluatePuzzleAnswer(byId.curated_red_bonus_cut, new Card(5, false));
  assert.equal(redWrong.proverb.tag, '红字口诀');
  assert.equal(evaluatePuzzleAnswer(byId.curated_red_bonus_cut, new Card(7, false)).correct, true);

  assert.equal(evaluatePuzzleAnswer(byId.curated_counting_discards, new Card(4, false)).correct, true);
  assert.equal(evaluatePuzzleAnswer(byId.curated_counting_discards, new Card(6, false)).correct, false);

  const baoOk = evaluatePuzzleAnswer(byId.curated_baopai_value, true);
  assert.equal(baoOk.correct, true);
  assert.equal(baoOk.proverb.tag, '爆牌口诀');
  assert.equal(evaluatePuzzleAnswer(byId.curated_baopai_value, false).correct, false);
});

test('training: 随机大局观抽题 & 连续多步推演 & 错题本记录重练', async () => {
  const randPuz = await generateRandomPuzzle({ stage: 'macro', seed: 2026 });
  const ctx = buildPuzzleContext(randPuz);
  assert.ok(ctx.player.rawCards.length >= 11);

  const p0 = getCuratedPuzzles()[0];
  const { coach: c0 } = buildPuzzleContext(p0);
  const step2 = advancePuzzleStep(p0, c0.recommendation('平衡').card, '平衡', 42);
  assert.notEqual(step2, null);
  assert.equal(step2.stepNo, 2);

  // 错题本持久化、重载、重练掌握
  const store = createMemoryStorage();
  const book = new MistakeBook(store);
  const p = new Player(1, true);
  p.publicCards = positivePublic();
  p.receiveCards(cards([1, 2, 4]));
  p.sortHand();
  const ps = PublicState.fromCards([...p.rawCards, ...p.publicCards.flatMap((g) => g.slice(1))]);
  const dc = new DiscardCoach(p, ps);

  assert.equal(book.recordDiscardMistake(p, ps, dc, new Card(4, false), '平衡'), null);
  const rec = book.recordDiscardMistake(p, ps, dc, new Card(2, false), '平衡');
  assert.notEqual(rec, null);
  assert.equal(rec.tag, '漏听');
  assert.equal(book.pendingCount(), 1);

  const reloaded = new MistakeBook(store);
  assert.equal(reloaded.pendingCount(), 1);
  const mPuz = puzzleFromMistake(reloaded.items[0]);
  assert.equal(evaluatePuzzleAnswer(mPuz, new Card(4, false), '平衡').correct, true);
  reloaded.markAttempt(mPuz.sourceMistakeId, true);
  assert.equal(reloaded.pendingCount(), 0);
  assert.equal(reloaded.clearMastered(), 1);

  // 吃牌错题记录与还原
  const pChi = new Player(1, true);
  pChi.publicCards = positivePublic().slice(0, -1);
  pChi.receiveCards([...cards([1, 2, 5, 6]), new Card(9, true)]);
  pChi.sortHand();
  const target = new Card(3, false);
  const plans = pChi.checkChiAll(target);
  const psChi = PublicState.fromCards([
    ...pChi.rawCards,
    ...pChi.publicCards.flatMap((g) => g.slice(1)),
    target,
  ]);
  const cc = new ChiCoach(pChi, target, plans, psChi);
  const chiRec = book.recordChiMistake(pChi, target, plans, psChi, cc, cc.options[0], '平衡');
  assert.notEqual(chiRec, null);
  assert.equal(chiRec.tag, '吃牌漏听');
});
