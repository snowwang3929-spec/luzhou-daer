// ==========================================
// 泸州大贰 (老八开) - 异步事件驱动游戏核心引擎
// ==========================================

import { generateDeck } from './card.js';
import { Player } from './player.js';
import { AI, AI_PERSONALITIES, PublicState, resolvePersonality } from './ai.js';
import { TIER_TO_POINTS, getRedBonus } from './rules.js';

export class GameAborted extends Error {
  constructor() {
    super('GameAborted');
    this.name = 'GameAborted';
  }
}

export function createSeededRng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function shuffleArray(arr, rng = Math.random) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export function assignAiPersonalities(humanId, preset = 'random', rng = Math.random) {
  const seats = [1, 2, 3].filter((s) => s !== humanId);
  const result = {};
  if (preset === 'random') {
    const keys = shuffleArray(Object.keys(AI_PERSONALITIES), rng);
    seats.forEach((seat, idx) => {
      result[seat] = keys[idx % keys.length];
    });
  } else {
    const resolved = resolvePersonality(preset).key;
    for (const seat of seats) result[seat] = resolved;
  }
  return result;
}

export class GameCore {
  constructor({
    humanId = 1,
    totalRounds = 3,
    ui = null,
    aiStrategies = null,
    aiPersonalities = null,
    rng = Math.random,
    deckFactory = generateDeck,
  } = {}) {
    this.humanId = humanId;
    this.totalRounds = totalRounds;
    this.players = [
      new Player(1, humanId === 1),
      new Player(2, humanId === 2),
      new Player(3, humanId === 3),
    ];
    this.dealerIndex = 0;
    this.roundNo = 0;
    this.deck = [];
    this.bottomCards = [];
    this.discardPiles = { 1: [], 2: [], 3: [] };
    this.roundLog = [];
    this._lastWinner = null;
    this.ui = ui;
    this._logHandler = null;
    this.rng = rng;
    this.deckFactory = deckFactory;
    this.aiStrategies = { ...(aiStrategies || {}) };
    for (const strategy of Object.values(this.aiStrategies)) {
      if (strategy !== 'counting' && strategy !== 'legacy') {
        throw new Error(`未知 AI 策略: ${strategy}`);
      }
    }
    this.aiPersonalities = {};
    for (const [seat, profile] of Object.entries(aiPersonalities || {})) {
      this.aiPersonalities[Number(seat)] = resolvePersonality(profile).key;
    }
  }

  getAiPersonality(playerId) {
    return resolvePersonality(this.aiPersonalities[playerId] || 'balanced');
  }

  // ================= 每局初始化 =================
  async startNewRound() {
    this.roundNo += 1;
    this.deck = this.deckFactory();
    shuffleArray(this.deck, this.rng);

    for (const p of this.players) {
      p.resetRound();
    }

    this.players[0].receiveCards(this.deck.slice(0, 20));
    this.players[1].receiveCards(this.deck.slice(20, 40));
    this.players[2].receiveCards(this.deck.slice(40, 60));
    this.bottomCards = this.deck.slice(60, 80);
    this.discardPiles = { 1: [], 2: [], 3: [] };

    await this._presentAction('new_round');
    this.log(`=== 第 ${this.roundNo} 局开始（庄家：玩家 ${this.dealerIndex + 1}）===`);
    const aiTags = this.players
      .filter((p) => !p.isHuman)
      .map((p) => `玩家${p.playerId}[${this.getAiPersonality(p.playerId).name}]`);
    if (aiTags.length > 0) {
      this.log(`对手牌风：${aiTags.join(' · ')}`);
    }

    for (const p of this.players) {
      p.sortHand();
      const firstLong = p.actionLong();
      if (firstLong > 0) {
        this.log(`🀄 玩家 ${p.playerId} 开局暗扣 ${firstLong} 组隆牌`);
      }
      let supplemented = 0;
      while (true) {
        const need = Math.max(0, p.countLong() - 1) - supplemented;
        if (need <= 0) break;
        const taken = this.takeFromBottom(need);
        if (taken.length === 0) break;
        for (const c of taken) p.addCard(c);
        supplemented += taken.length;
        this.log(
          `🎴 玩家 ${p.playerId} 开局 ${p.countLong()} 隆，从底牌补 ${taken.length} 张：${taken
            .map((c) => c.char)
            .join('、')}`
        );
        if (!p.actionLong()) break;
      }
    }
  }

  // ================= 牌堆操作 =================
  async drawCard(player, silent = false) {
    if (this.bottomCards.length === 0) return null;
    const newCard = this.bottomCards.shift();
    if (!silent) {
      this.log(`→ 玩家 ${player.playerId} 摸底牌：${newCard.char}`);
      await this._presentAction('draw', player, newCard);
    }
    return newCard;
  }

  takeFromBottom(count) {
    const taken = [];
    for (let i = 0; i < count; i++) {
      if (this.bottomCards.length === 0) break;
      taken.push(this.bottomCards.shift());
    }
    return taken;
  }

  // ================= 回合主流程 =================
  async playOneRound() {
    await this.startNewRound();
    const dealer = this.players[this.dealerIndex];

    await this._openingBaopaiPhase();

    this.log(`[庄家] 玩家 ${dealer.playerId} 摸底牌第一张...`);
    const firstCard = await this.drawCard(dealer);
    if (firstCard === null) {
      this.log('底牌为空，流局！');
      return null;
    }

    const result = await this._handleDrawnCard(dealer, firstCard, this.dealerIndex, true);
    if (result === 'win') return this._lastWinner;
    if (result === null) {
      return this._continueLoop((this.dealerIndex + 1) % 3);
    }
    const [, nextIndex] = result;
    if (nextIndex !== null) {
      return this._continueLoop(nextIndex);
    }
    return this._continueLoop((this.dealerIndex + 1) % 3);
  }

  async _openingBaopaiPhase() {
    for (const p of this.players) {
      if (p.isReady() && !p.baopai) {
        if (p.isHuman) {
          if (await this._askBaopai(p)) {
            p.baopai = true;
            this.log(`💣 玩家 ${p.playerId} 爆牌！之后只能胡或招，档位 +1！`);
            await this._presentAction('baopai', p);
          }
        } else {
          if (AI.wantBaopai(p, this._aiPublicState(p), this.getAiPersonality(p.playerId))) {
            p.baopai = true;
            this.log(`💣 AI 玩家 ${p.playerId} 爆牌！档位 +1！`);
            await this._presentAction('baopai', p);
          }
        }
      }
    }
  }

  async _continueLoop(startIndex) {
    let currentIndex = startIndex;
    while (this.bottomCards.length > 0) {
      const currentPlayer = this.players[currentIndex];
      await this.pause(0.45);

      const card = await this.drawCard(currentPlayer);
      if (card === null) {
        this.log('底牌摸光，流局！');
        break;
      }
      await this.pause(0.35);

      const result = await this._handleDrawnCard(currentPlayer, card, currentIndex, false);
      if (result === 'win') return this._lastWinner;
      if (result === null) {
        currentIndex = (currentIndex + 1) % 3;
        continue;
      }
      const [, nextIndex] = result;
      if (nextIndex !== null) {
        currentIndex = nextIndex;
        continue;
      }
      currentIndex = (currentIndex + 1) % 3;
    }
    this.log('=== 本局流局 ===');
    return null;
  }

  // ================= 摸牌后处理 =================
  async _handleDrawnCard(player, drawnCard, currentIndex, tianhu = false) {
    // 1. 摸牌者先胡
    if (player.checkHu(drawnCard)[0]) {
      const accepted =
        tianhu ||
        (player.isHuman
          ? await this._askHuSelf(player, drawnCard)
          : AI.wantHu(player, drawnCard));
      if (accepted) {
        await this._settleWin(player, drawnCard, tianhu);
        this._lastWinner = player.playerId;
        return 'win';
      }
    }

    // 2. 其他玩家胡、招、碰
    const priorityResult = await this._checkPriorityInterrupt(drawnCard, currentIndex, 0);
    if (priorityResult === 'win') return 'win';
    if (priorityResult !== null) return [null, priorityResult];

    // 3. 摸牌者自己招牌（强制；爆牌也可招）
    if (player.checkZhao(drawnCard)) {
      player.actionZhao(drawnCard);
      this.log(`🌪️ 玩家 ${player.playerId} 招牌：${drawnCard.char}`);
      await this._presentAction('zhao', player, drawnCard);
      if (player.shouldDiscardAfterZhao()) {
        const d = await this._doDiscard(player);
        if (d) {
          this.log(`← 玩家 ${player.playerId} 招牌后打出：${d.char}`);
          const sub = await this._broadcastInterrupt(d, currentIndex, 0, true);
          if (sub === 'win') return 'win';
          return [d, sub];
        }
        if (await this._checkFullMingHu(player, '招牌')) return 'win';
        return [d, null];
      } else {
        if (!player.baopai) {
          this.log(
            `（玩家 ${player.playerId} 已有 ${player.countZhao() + player.countLong()} 组四张，本次招牌不用打牌）`
          );
        }
        if (await this._checkFullMingHu(player, '招牌')) return 'win';
        return null;
      }
    }

    // 3b. 摸牌者自碰（强制；爆牌不能碰）
    if (!player.baopai && player.checkPeng(drawnCard)) {
      player.actionPeng(drawnCard);
      this.log(`✨ 玩家 ${player.playerId} 碰牌：${drawnCard.char}`);
      await this._presentAction('peng', player, drawnCard);
      const d = await this._doDiscard(player);
      if (d) {
        this.log(`← 玩家 ${player.playerId} 碰完打出：${d.char}`);
        const sub = await this._broadcastInterrupt(d, currentIndex, 0, true);
        if (sub === 'win') return 'win';
        return [d, sub];
      }
      if (await this._checkFullMingHu(player, '碰牌')) return 'win';
      return [d, null];
    }

    // 4. 自吃（可选；爆牌不能吃）
    const chiPlans = player.baopai ? [] : player.checkChiAll(drawnCard);
    if (chiPlans.length > 0) {
      const chosenPlan = player.isHuman
        ? await this._askChiPlan(player, drawnCard, chiPlans, '自摸')
        : this._chooseAiChi(player, drawnCard, chiPlans);

      if (chosenPlan !== null) {
        player.actionChi(drawnCard, chosenPlan);
        this.log(`🥢 玩家 ${player.playerId} 吃牌：${drawnCard.char}`);
        await this._presentAction('chi', player, drawnCard);
        const d = await this._doDiscard(player);
        if (d) {
          this.log(`← 玩家 ${player.playerId} 吃完打出：${d.char}`);
          const sub = await this._broadcastInterrupt(d, currentIndex, 0, true);
          if (sub === 'win') return 'win';
          return [d, sub];
        }
        if (await this._checkFullMingHu(player, '吃牌')) return 'win';
        return [d, null];
      } else {
        player.addPassedChi(drawnCard);
        this.log(`🚫 玩家 ${player.playerId} 过吃 ${drawnCard.char}，本局不可再吃`);
        await this._presentAction('pass', player, drawnCard);
        this.log(`← 玩家 ${player.playerId} 丢掉摸的牌：${drawnCard.char}`);
        const sub = await this._broadcastInterrupt(drawnCard, currentIndex, 0, false);
        if (sub === 'win') return 'win';
        return [drawnCard, sub];
      }
    }

    // 5. 丢出底牌，仅检查下家吃
    this.log(`← 玩家 ${player.playerId} 丢掉摸的牌：${drawnCard.char}`);
    const sub = await this._broadcastInterrupt(drawnCard, currentIndex, 0, false);
    if (sub === 'win') return 'win';
    return [drawnCard, sub];
  }

  // ================= 打牌与 AI 观测 =================
  _chooseAiChi(player, targetCard, chiPlans) {
    if ((this.aiStrategies[player.playerId] || 'counting') === 'legacy') {
      return AI.wantChi(player) ? AI.chooseChiPlan(chiPlans, targetCard) : null;
    }
    return AI.chooseChiWithState(
      player,
      targetCard,
      chiPlans,
      this._aiPublicState(player, targetCard),
      this.getAiPersonality(player.playerId)
    );
  }

  async _doDiscard(player) {
    if (player.rawCards.length === 0) return null;
    if (player.isHuman) {
      return await this._askDiscard(player);
    }
    if ((this.aiStrategies[player.playerId] || 'counting') === 'legacy') {
      return player.discardWorstCard();
    }
    return AI.chooseDiscard(
      player,
      this._aiPublicState(player),
      this.getAiPersonality(player.playerId)
    );
  }

  _aiPublicState(player, visibleCard = null) {
    const visible = [...player.rawCards];
    for (const current of this.players) {
      for (const group of current.publicCards) {
        for (let i = 1; i < group.length; i++) visible.push(group[i]);
      }
    }
    for (const pile of Object.values(this.discardPiles)) {
      for (const card of pile) visible.push(card);
    }
    if (visibleCard !== null) visible.push(visibleCard);
    return PublicState.fromCards(visible, this.bottomCards.length);
  }

  async _checkFullMingHu(player, actionName) {
    if (player.rawCards.length === 0) {
      const [ok] = player.checkHu();
      if (ok) {
        this.log(`🎉 玩家 ${player.playerId} 全明牌胡牌！`);
        await this._settleWin(player, null, false);
        this._lastWinner = player.playerId;
      } else {
        this.log(`⚠️ 玩家 ${player.playerId} ${actionName}后手牌为空且无法胡牌，本局流局`);
        this._lastWinner = null;
      }
      return true;
    }
    return false;
  }

  // ================= 外部中断广播 =================
  async _checkPriorityInterrupt(discarded, currentIndex, depth = 0) {
    if (depth > 10) return null;

    // 优先级0: 接炮胡（按座次下家优先）
    for (const offset of [1, 2]) {
      const i = (currentIndex + offset) % 3;
      const other = this.players[i];
      if (other.checkHu(discarded)[0]) {
        const accepted = other.isHuman
          ? await this._askHuOther(other, discarded)
          : AI.wantHu(other, discarded);
        if (accepted) {
          await this._settleWin(other, discarded, false);
          this._lastWinner = other.playerId;
          return 'win';
        }
      }
    }

    // 优先级1: 招牌（强制；爆牌也可招）
    for (const offset of [1, 2]) {
      const i = (currentIndex + offset) % 3;
      const other = this.players[i];
      if (other.checkZhao(discarded)) {
        other.actionZhao(discarded);
        this.log(`🌪️ 玩家 ${other.playerId} 招牌：${discarded.char}`);
        await this._presentAction('zhao', other, discarded);
        await this.pause(0.4);
        if (other.shouldDiscardAfterZhao()) {
          const d = await this._doDiscard(other);
          if (d) {
            this.log(`← 玩家 ${other.playerId} 招牌后打出：${d.char}`);
            const sub = await this._broadcastInterrupt(d, i, depth + 1, true);
            if (sub === 'win') return 'win';
            if (sub !== null) return sub;
          } else {
            if (await this._checkFullMingHu(other, '招牌')) return 'win';
          }
        } else {
          this.log(`（玩家 ${other.playerId} 第 ${other.countZhao()} 招，不用打牌）`);
        }
        return (i + 1) % 3;
      }
    }

    // 优先级2: 碰牌（强制；爆牌不能碰）
    for (const offset of [1, 2]) {
      const i = (currentIndex + offset) % 3;
      const other = this.players[i];
      if (other.baopai) continue;
      if (other.checkPeng(discarded)) {
        other.actionPeng(discarded);
        this.log(`✨ 玩家 ${other.playerId} 碰牌：${discarded.char}`);
        await this._presentAction('peng', other, discarded);
        await this.pause(0.4);
        const d = await this._doDiscard(other);
        if (d) {
          this.log(`← 玩家 ${other.playerId} 碰完打出：${d.char}`);
          const sub = await this._broadcastInterrupt(d, i, depth + 1, true);
          if (sub === 'win') return 'win';
          if (sub !== null) return sub;
        } else {
          if (await this._checkFullMingHu(other, '碰牌')) return 'win';
        }
        return (i + 1) % 3;
      }
    }

    return null;
  }

  async _broadcastInterrupt(discarded, currentIndex, depth = 0, checkPriority = true) {
    this.players[currentIndex].addPassedChi(discarded);
    if (depth > 10) {
      await this._recordDiscard(discarded, this.players[currentIndex]);
      return null;
    }
    await this._presentAction('discard', this.players[currentIndex], discarded);
    if (checkPriority) {
      const result = await this._checkPriorityInterrupt(discarded, currentIndex, depth);
      if (result !== null) return result;
    }

    const nextIndex = (currentIndex + 1) % 3;
    const nextPlayer = this.players[nextIndex];
    if (nextPlayer.baopai) {
      await this._recordDiscard(discarded, this.players[currentIndex]);
      return null;
    }
    const chiPlans = nextPlayer.checkChiAll(discarded);
    if (chiPlans.length > 0) {
      const chosenPlan = nextPlayer.isHuman
        ? await this._askChiPlan(nextPlayer, discarded, chiPlans, '接炮')
        : this._chooseAiChi(nextPlayer, discarded, chiPlans);

      if (chosenPlan !== null) {
        nextPlayer.actionChi(discarded, chosenPlan);
        this.log(`🥢 玩家 ${nextPlayer.playerId} 吃牌：${discarded.char}`);
        await this._presentAction('chi', nextPlayer, discarded);
        await this.pause(0.4);
        const d = await this._doDiscard(nextPlayer);
        if (d) {
          this.log(`← 玩家 ${nextPlayer.playerId} 吃完打出：${d.char}`);
          const sub = await this._broadcastInterrupt(d, nextIndex, depth + 1, true);
          if (sub === 'win') return 'win';
          if (sub !== null) return sub;
        } else {
          if (await this._checkFullMingHu(nextPlayer, '吃牌')) return 'win';
        }
        return (nextIndex + 1) % 3;
      } else {
        nextPlayer.addPassedChi(discarded);
        await this._presentAction('pass', nextPlayer, discarded);
        this.log(`🚫 玩家 ${nextPlayer.playerId} 过吃 ${discarded.char}，本局不可再吃`);
      }
    }

    nextPlayer.addPassedChi(discarded);
    await this._recordDiscard(discarded, this.players[currentIndex]);
    return null;
  }

  async _recordDiscard(card, player) {
    if (card === null) return;
    for (const pile of Object.values(this.discardPiles)) {
      if (pile.includes(card)) return;
    }
    this.discardPiles[player.playerId].push(card);
    await this._presentAction('discard_done', player, card);
  }

  // ================= 结算 =================
  async _settleWin(winner, targetCard, tianhu) {
    const scoring = winner.getHuScoring(targetCard, tianhu);
    const { xi, liveXi, tier } = scoring;
    const redCount = winner.countRedAll(targetCard);
    const points = TIER_TO_POINTS[tier];
    const bonuses = [];
    if (getRedBonus(redCount)) bonuses.push('红字 +1档');
    if (winner.baopai) bonuses.push('爆牌 +1档');
    if (tianhu) bonuses.push('天胡 +1档');
    if (scoring.noKanZhaoLong) bonuses.push('无坎、招、隆 +1档');
    if (scoring.allHaveXi) bonuses.push('每组有胡子 +1档');

    winner.totalScore += points * 2;
    for (const p of this.players) {
      if (p.playerId !== winner.playerId) {
        p.totalScore -= points;
      }
    }
    winner.winCount += 1;
    await this._presentAction('hu', winner, targetCard);

    const huType = tianhu ? '天胡' : targetCard === null ? '自摸' : '接炮';
    this.log(
      `🎉 玩家 ${winner.playerId} ${huType}胡牌！总息 ${xi}（死息 ${xi - liveXi} + 活息 ${liveXi}）· 红字 ${redCount} · ${tier} 档 · 每家付 ${points} 点`
    );

    this.roundLog.push({
      round: this.roundNo,
      winner: winner.playerId,
      huType,
      xi,
      deadXi: xi - liveXi,
      liveXi,
      redCount,
      tier,
      points,
      bonuses,
      winningCard: targetCard,
      groups: scoring.groups.map((g) => ({
        kind: g.kind,
        xi: g.xi,
        cards: [...g.cards],
      })),
    });

    this.dealerIndex = winner.playerId - 1;
  }

  // ================= 交互与日志 =================
  async _presentAction(action, player = null, card = null) {
    if (this.ui && typeof this.ui.showGameEvent === 'function') {
      await this.ui.showGameEvent(action, player, card);
    }
  }

  log(msg = '') {
    if (this._logHandler) {
      this._logHandler(msg);
    }
  }

  async pause(seconds) {
    if (this.ui && typeof this.ui.pause === 'function') {
      await this.ui.pause(seconds);
    }
  }

  async _askBaopai(player) {
    if (this.ui && typeof this.ui.askBaopai === 'function') {
      return await this.ui.askBaopai(player);
    }
    return false;
  }

  async _askHuSelf(player, drawnCard) {
    if (this.ui && typeof this.ui.askHuSelf === 'function') {
      return await this.ui.askHuSelf(player, drawnCard);
    }
    return true;
  }

  async _askHuOther(player, discarded) {
    if (this.ui && typeof this.ui.askHuOther === 'function') {
      return await this.ui.askHuOther(player, discarded);
    }
    return true;
  }

  async _askChiPlan(player, target, chiPlans, source = '自摸') {
    if (this.ui && typeof this.ui.askChiPlan === 'function') {
      return await this.ui.askChiPlan(player, target, chiPlans, source);
    }
    return null;
  }

  async _askDiscard(player) {
    if (this.ui && typeof this.ui.askDiscard === 'function') {
      return await this.ui.askDiscard(player);
    }
    return player.discardWorstCard();
  }

  // ================= 多局运行 =================
  async run() {
    this.log(`泸州大贰（老八开）· 共 ${this.totalRounds} 局 · 你是玩家 ${this.humanId}`);
    for (let r = 0; r < this.totalRounds; r++) {
      const prevScores = {};
      for (const p of this.players) prevScores[p.playerId] = p.totalScore;
      const winner = await this.playOneRound();
      if (winner === null) {
        this.dealerIndex = (this.dealerIndex + 1) % 3;
      }
      if (this.ui && typeof this.ui.showRoundSummary === 'function') {
        const lastEntry = this.roundLog[this.roundLog.length - 1];
        const settlement =
          lastEntry && lastEntry.round === this.roundNo ? { ...lastEntry } : null;
        await this.ui.showRoundSummary({
          round: this.roundNo,
          totalRounds: this.totalRounds,
          winner,
          settlement,
          nextDealer: this.dealerIndex + 1,
          isFinal: this.roundNo >= this.totalRounds,
          remainingBottom: [...this.bottomCards],
          hands: Object.fromEntries(this.players.map((p) => [p.playerId, [...p.rawCards]])),
          publics: Object.fromEntries(
            this.players.map((p) => [p.playerId, p.publicCards.map((g) => [...g])])
          ),
          scores: this.players.map((p) => ({
            playerId: p.playerId,
            isHuman: p.isHuman,
            personalityBadge: p.isHuman ? '' : this.getAiPersonality(p.playerId).badge,
            roundScore: p.totalScore - prevScores[p.playerId],
            totalScore: p.totalScore,
            winCount: p.winCount,
          })),
        });
      }
    }
  }
}
