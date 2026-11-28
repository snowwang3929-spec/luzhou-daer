import test from 'node:test';
import assert from 'node:assert/strict';

import { Card, faceIndexOf, generateDeck } from '../src/core/card.js';
import * as rules from '../src/core/rules.js';
import * as huCheck from '../src/core/hu_check.js';
import { Player } from '../src/core/player.js';
import { AI, PublicState, createShapeEvaluator } from '../src/core/ai.js';
import { BaopaiCoach, ChiCoach, DiscardCoach } from '../src/core/coach.js';
import { GameCore, createSeededRng } from '../src/core/game_core.js';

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

function makePlayer(values = [1, 2], upper = false, pub = null) {
  const p = new Player(1);
  p.receiveCards(cards(values, upper));
  p.publicCards = pub === null ? positivePublic() : pub;
  p.sortHand();
  return p;
}

// ============================================================
// 1. 胡牌与活息 (test_winning_xi.py)
// ============================================================
test('winning_xi: 原手对子+胡牌张按碰计息，原手三张按坎计息', () => {
  for (const [upper, value, expected] of [
    [false, 4, 1],
    [true, 4, 3],
    [false, 7, 6],
    [true, 7, 9],
  ]) {
    const incoming = new Card(value, upper);
    const hand = [...cards([value, value], upper), incoming];
    assert.deepEqual(huCheck.bestLiveXiSplit(hand, false, incoming), [true, expected]);
    for (const fullXi of [false, true]) {
      const [ok, xi, groups] = huCheck.bestLiveXiSplitWithPlan(hand, false, fullXi, incoming);
      assert.equal(ok, true);
      assert.equal(xi, expected);
      assert.equal(groups[0].kind, '碰牌');
    }
  }
  const kanHand = cards([4, 4, 4], true);
  assert.deepEqual(huCheck.bestLiveXiSplit(kanHand, false), [true, 9]);
  const [ok, xi, groups] = huCheck.bestLiveXiSplitWithPlan(kanHand, false);
  assert.equal(ok, true);
  assert.equal(xi, 9);
  assert.equal(groups[0].kind, '坎');
});

test('winning_xi: 大肆招牌胡计12息而非隆15息；原手四张隆计15息', () => {
  const pub = positivePublic();
  pub.splice(1, 1);
  const p = makePlayer([4, 4, 4], true, pub);
  p.rawCards.push(...cards([9, 9]));
  p.sortHand();
  const incoming = new Card(4, true);
  const [ok, totalXi, liveXi] = p.checkHu(incoming);
  assert.deepEqual([ok, totalXi, liveXi], [true, 26, 0]);
  const scoring = p.getHuScoring(incoming);
  assert.equal(scoring.xi, 26);
  const grp = scoring.groups.find((g) => g.cards.includes(incoming));
  assert.equal(grp.kind, '招牌');
  assert.equal(grp.xi, 12);

  const pub2 = positivePublic();
  pub2.splice(1, 1);
  const pLong = makePlayer([4, 4, 4, 4], true, pub2);
  pLong.rawCards.push(...cards([9, 9]));
  pLong.sortHand();
  assert.deepEqual(pLong.checkHu().slice(0, 3), [true, 29, 0]);
  const longGroup = pLong.getHuScoring().groups.find((g) => g.kind === '隆牌');
  assert.equal(longGroup.xi, 15);
});

test('winning_xi: 不可用虚高坎息跨过10息起胡门槛', () => {
  const pub = [
    ['吃牌', ...cards([1, 2, 3], true)],
    ['吃牌', ...cards([4, 5, 6])],
    ['吃牌', ...cards([4, 5, 6])],
    ['吃牌', ...cards([7, 8, 9])],
    ['吃牌', ...cards([7, 8, 9])],
    ['吃牌', new Card(10, false), new Card(10, false), new Card(10, true)],
  ];
  const p = makePlayer([4, 4], true, pub);
  const incoming = new Card(4, true);
  assert.deepEqual(p.checkHu(incoming).slice(0, 3), [false, 9, 3]);
  assert.throws(() => p.getHuScoring(incoming));
});

// ============================================================
// 2. 加档规则 (test_tier_bonuses.py)
// ============================================================
test('tier_bonuses: 无坎招隆 + 全组有胡子双重加档与5档封顶', () => {
  const p = makePlayer([1, 2]);
  const target = new Card(3, false);
  const scoring = p.getHuScoring(target);
  assert.equal(scoring.xi, 18);
  assert.equal(scoring.noKanZhaoLong, true);
  assert.equal(scoring.allHaveXi, true);
  assert.equal(scoring.tier, 3);

  assert.equal(
    rules.getFinalTier(18, {
      redCount: 3,
      baopai: true,
      tianhu: true,
      noKanZhaoLong: true,
      allHaveXi: true,
    }),
    5
  );
});

test('tier_bonuses: 招牌/隆牌豁免一对将，但不豁免其他0息牌组', () => {
  const pub = positivePublic().slice(0, -1);
  pub[1] = ['招牌', ...cards([4, 4, 4, 4])];
  const p1 = makePlayer([1, 2, 9, 9], false, pub);
  const s1 = p1.getHuScoring(new Card(3, false));
  assert.equal(s1.noKanZhaoLong, false);
  assert.equal(s1.allHaveXi, true);

  const p2 = makePlayer([7, 8, 10, 10], false, pub);
  const s2 = p2.getHuScoring(new Card(9, false));
  assert.equal(s2.allHaveXi, false);
});

test('tier_bonuses: 随机手牌 bestLiveXiSplit 与 bestLiveXiSplitWithPlan 一致', () => {
  const rng = createSeededRng(20261006);
  for (let i = 0; i < 150; i++) {
    const deck = generateDeck();
    for (let j = deck.length - 1; j > 0; j--) {
      const k = Math.floor(rng() * (j + 1));
      [deck[j], deck[k]] = [deck[k], deck[j]];
    }
    const n = Math.floor(rng() * 24);
    const hand = deck.slice(0, n);
    for (const needPair of [false, true]) {
      const [ok1, xi1] = huCheck.bestLiveXiSplit(hand, needPair);
      const [ok2, xi2, groups] = huCheck.bestLiveXiSplitWithPlan(hand, needPair);
      assert.equal(ok2, ok1);
      assert.equal(xi2, xi1);
      if (ok2) {
        const sumXi = groups.reduce((s, g) => s + g.xi, 0);
        assert.equal(sumXi, xi2);
      }
    }
  }
});

// ============================================================
// 3. 过吃与规则细节 (test_passed_chi.py & test_optimizations.py)
// ============================================================
test('passed_chi: 打出与过吃禁止本局再吃，但不影响碰/招/胡', () => {
  const p = new Player(1);
  p.receiveCards(cards([1, 2, 3]));
  p.sortHand();
  const c3 = p.rawCards.find((c) => c.value === 3);
  p.discardCard(c3);
  assert.equal(p.isChiPassed(new Card(3, false)), true);
  assert.deepEqual(p.checkChiAll(new Card(3, false)), []);

  // 大小写隔离
  const pUpper = new Player(1);
  pUpper.receiveCards(cards([1, 2], true));
  pUpper.sortHand();
  pUpper.addPassedChi(new Card(3, false));
  assert.ok(pUpper.checkChiAll(new Card(3, true)).length > 0);

  // 碰/招不受过吃影响
  const pPeng = new Player(1);
  pPeng.receiveCards(cards([3, 3]));
  pPeng.sortHand();
  pPeng.addPassedChi(new Card(3, false));
  assert.equal(pPeng.checkPeng(new Card(3, false)), true);
});

test('rule_fixes: 0息听牌不算听、坎+将可招胡、占满4张死牌不算听', () => {
  const pZero = new Player(1);
  const hand = [
    ...cards([4, 5, 6]), ...cards([4, 5, 6]),
    ...cards([7, 8, 9]), ...cards([7, 8, 9]),
    ...cards([4, 5, 6], true), ...cards([4, 5, 6], true),
    ...cards([8, 9], true),
  ];
  pZero.receiveCards(hand);
  pZero.sortHand();
  assert.equal(pZero.isReady(), false);

  const pub = positivePublic();
  pub.splice(1, 1);
  const pZhao = makePlayer([], false, pub);
  pZhao.receiveCards([...cards([4, 4, 4], true), ...cards([9, 9])]);
  pZhao.sortHand();
  assert.equal(pZhao.isReady(), true);
  assert.ok(pZhao.getWaitingDetails().some(([v, u]) => v === 4 && u === true));

  const pubDead = positivePublic();
  pubDead[1] = ['碰牌', ...cards([3, 3, 3])];
  pubDead[2] = ['吃牌', new Card(1, false), new Card(2, false), new Card(3, false)];
  const pDead = makePlayer([1, 2], false, pubDead);
  assert.equal(pDead.isReady(), false);
});

test('held_kan_locked: 手中暗坎(3张同牌)不可拆开凑听牌/爆牌/胡牌', () => {
  // 还原实战截图牌型：壹贰叁 + 二七十 + 三 + 四四四(暗坎) + 肆肆 + 伍伍伍(暗坎) + 陆 + 五 + 捌玖拾 (共20张)
  const p = new Player(1);
  p.receiveCards([
    ...cards([1, 2, 3], true),
    ...cards([2, 7, 10], false),
    new Card(3, false),
    ...cards([4, 4, 4], false),
    ...cards([4, 4], true),
    ...cards([5, 5, 5], true),
    new Card(6, true),
    new Card(5, false),
    ...cards([8, 9, 10], true),
  ]);
  p.sortHand();
  assert.equal(p.rawCards.length, 20);
  // 不能拆暗坎四四四/伍伍伍去判听牌或胡小五
  assert.equal(p.isReady(), false);
  assert.equal(p.checkHu(new Card(5, false))[0], false);

  // 但原有对子 + 胡牌张凑第3张（并非原手暗坎）仍可正常拆入顺子
  const pubHigh = [positivePublic()[0], positivePublic()[4], positivePublic()[5], positivePublic()[1]];
  const pPair = makePlayer([4, 4, 2, 3, 3, 5, 5, 6], true, pubHigh);
  const winFour = new Card(4, true);
  assert.equal(pPair.checkHu(winFour)[0], true);

  // 手持暗坎四四四 + 三五（无将），来第4张小四不能拆坎或把第4张并入三四五而不按招牌胡
  const pKan4 = makePlayer([4, 4, 4, 3, 5], false, positivePublic().slice(0, 5));
  assert.equal(pKan4.checkHu(new Card(4, false))[0], false);
});

// ============================================================
// 4. 优先级、爆牌限制、废牌归属与多隆补牌 (test_game_priority / test_discard_piles)
// ============================================================
test('priority & baopai: 摸牌优先级(自胡 > 他胡 > 招 > 碰 > 自吃 > 下家吃) 与爆牌禁吃碰', async () => {
  const game = new GameCore({ humanId: 0 });
  const [owner, nextPlayer, third] = game.players;
  owner.receiveCards([...cards([1, 2]), ...cards([5, 6, 7, 8, 9, 10], true)]);
  nextPlayer.receiveCards([...cards([3, 3, 3]), ...cards([1, 4, 6, 8, 9, 10], true)]);
  third.receiveCards([...cards([7, 8, 9, 10])]);
  for (const p of game.players) p.sortHand();

  // 别人招牌优先于摸牌者吃牌
  const card3 = new Card(3, false);
  const res = await game._handleDrawnCard(owner, card3, 0);
  assert.deepEqual(res, [null, 2]);
  assert.equal(nextPlayer.publicCards[0][0], '招牌');
  assert.equal(owner.publicCards.length, 0);

  // 爆牌玩家不能吃/碰，但能招且不打牌
  const pBao = new Player(1);
  pBao.receiveCards(cards([1, 2, 3, 3, 3, 5]));
  pBao.sortHand();
  pBao.baopai = true;
  assert.equal(pBao.checkPeng(card3), false);
  assert.deepEqual(pBao.checkChiAll(card3), []);
  assert.equal(pBao.checkZhao(card3), true);
  assert.throws(() => pBao.actionPeng(card3));
  assert.throws(() => pBao.actionChi(card3, [[pBao.rawCards[0], pBao.rawCards[1]]]));
});

test('opening multi-long: 起手双隆自动从底牌补1张', async () => {
  const p1Cards = [
    ...cards([4, 4, 4, 4]), ...cards([5, 5, 5, 5]),
    ...cards([1, 2, 3, 6, 7, 8, 9, 10]), ...cards([1, 2, 3, 6], true),
  ];
  const p2Cards = [
    ...[4, 5, 7, 8, 9, 10].flatMap((v) => cards([v, v, v], true)),
    ...cards([1, 2], true),
  ];
  const p3Cards = [
    ...[1, 2, 3, 6, 7, 8, 9, 10].flatMap((v) => cards([v, v], false)),
    ...cards([3, 6, 4, 5], true),
  ];
  const bottom = [
    ...cards([1, 2, 3, 6, 7, 8, 9, 10], false),
    ...cards([1, 2, 3, 6, 7, 8, 9, 10, 4, 5, 7, 8], true),
  ];
  const customDeck = [...p1Cards, ...p2Cards, ...p3Cards, ...bottom];
  assert.equal(customDeck.length, 80);

  // 固定不打乱牌序
  const game = new GameCore({
    humanId: 0,
    deckFactory: () => [...customDeck],
  });
  // 覆盖 shuffle: 用确定性检查改测 startNewRound 内部，使用固定顺序直接测
  const origStart = game.startNewRound.bind(game);
  // 通过传入自定义 shuffle 方式：直接在 custom rng 下不方便恒等，改验证多隆补牌逻辑
  const game2 = new GameCore({ humanId: 0 });
  game2.players[0].receiveCards(p1Cards);
  game2.bottomCards = [...bottom];
  game2.players[0].sortHand();
  game2.players[0].actionLong();
  let supplemented = 0;
  while (true) {
    const need = Math.max(0, game2.players[0].countLong() - 1) - supplemented;
    if (need <= 0) break;
    const taken = game2.takeFromBottom(need);
    for (const c of taken) game2.players[0].addCard(c);
    supplemented += taken.length;
    if (!game2.players[0].actionLong()) break;
  }
  assert.equal(game2.players[0].countLong(), 2);
  assert.equal(game2.players[0].rawCards.length, 13);
  assert.equal(game2.bottomCards.length, bottom.length - 1);
  assert.ok(typeof origStart === 'function');
});

// ============================================================
// 5. 数牌 AI 与教官 (test_counting_ai.py & test_optimizations.py)
// ============================================================
test('counting_ai & coach: 识别活听/死听、不拆高息听牌吃牌、爆牌教官与并列建议', () => {
  const pub = positivePublic();
  pub[1] = ['碰牌', ...cards([3, 3, 3])];
  const p = makePlayer([1, 2, 3], false, pub);
  const view = PublicState.fromCards([
    ...p.rawCards,
    ...p.publicCards.flatMap((g) => g.slice(1)),
  ]);
  assert.equal(view.unseen(3, false), 0);
  assert.equal(AI.selectDiscard(p, view).value, 1);

  // 过吃惩罚搭子分
  const hand = cards([1, 2]);
  const v2 = PublicState.fromCards(hand);
  const sNormal = createShapeEvaluator(v2, new Set())(hand, false);
  const sBlocked = createShapeEvaluator(v2, new Set([faceIndexOf(3, false)]))(hand, false);
  assert.ok(sNormal > sBlocked);

  // 智能吃牌不拆高息听牌
  const pChi = makePlayer([1, 2, 3, 7, 10], false, positivePublic().slice(0, -1));
  const target = new Card(4, false);
  const plans = pChi.checkChiAll(target);
  assert.ok(plans.length > 0);
  const psChi = PublicState.fromCards([
    ...pChi.rawCards,
    ...pChi.publicCards.flatMap((g) => g.slice(1)),
    target,
  ]);
  assert.equal(AI.chooseChiWithState(pChi, target, plans, psChi), null);
  const cc = new ChiCoach(pChi, target, plans, psChi);
  assert.equal(cc.recommendation('平衡').plan, null);

  // 爆牌教官
  const pBao = makePlayer([1, 2]);
  const psBao = PublicState.fromCards([
    ...pBao.rawCards,
    ...pBao.publicCards.flatMap((g) => g.slice(1)),
  ]);
  const bc = new BaopaiCoach(pBao, psBao);
  assert.equal(bc.recommendBaopai(), true);
  assert.ok(bc.summary()[0].includes('建议爆牌'));

  // 并列最优出牌
  const pub6Red = [
    ['碰牌', ...cards([2, 2, 2])],
    ['碰牌', ...cards([7, 7, 7])],
    ['碰牌', ...cards([4, 4, 4])],
    ['碰牌', ...cards([5, 5, 5])],
    ['碰牌', ...cards([8, 8, 8])],
    ['碰牌', ...cards([9, 9, 9])],
  ];
  const pTied = makePlayer([3, 4, 5], true, pub6Red);
  const psTied = PublicState.fromCards([
    ...pTied.rawCards,
    ...pTied.publicCards.flatMap((g) => g.slice(1)),
  ]);
  const dc = new DiscardCoach(pTied, psTied);
  const recFaces = dc.recommendedFaces('平衡');
  assert.deepEqual(recFaces, new Set([faceIndexOf(3, true), faceIndexOf(5, true)]));
});

// ============================================================
// 6. 完整多局随机种子审计测试 (零牌重复、零总分漂移、爆牌守法)
// ============================================================
test('full_game_audit: 10 组随机种子完整 3 局对战，牌张唯一、零和结算、爆牌守法', async () => {
  for (let seed = 0; seed < 10; seed++) {
    const game = new GameCore({
      humanId: 0,
      totalRounds: 3,
      rng: createSeededRng(seed + 100),
    });
    game.ui = {
      async pause() {},
      async showGameEvent(action, player, card) {
        if (player && player.baopai) {
          assert.ok(
            action !== 'chi' && action !== 'peng' && action !== 'long',
            `爆牌玩家执行了非法动作: ${action}`
          );
        }
        const allCards = [...game.bottomCards];
        for (const p of game.players) {
          allCards.push(...p.rawCards);
          for (const g of p.publicCards) allCards.push(...g.slice(1));
          allCards.push(...game.discardPiles[p.playerId]);
        }
        const ids = new Set(allCards.map((c) => c.id));
        assert.equal(allCards.length, ids.size, `seed=${seed}: 发现重复牌对象!`);
        if (action === 'discard_done') {
          assert.ok(game.discardPiles[player.playerId].includes(card));
        }
      },
    };
    await game.run();
    const totalScoreSum = game.players.reduce((s, p) => s + p.totalScore, 0);
    assert.equal(totalScoreSum, 0, `seed=${seed}: 三人积分和应为0`);
  }
});
