// ==========================================
// 泸州大贰 - AI 牌局教官（吃牌 / 出牌 / 爆牌分析与复盘）
// ==========================================

import { charOfFace, compareTuples, faceIndexOf } from './card.js';
import { TIER_TO_POINTS } from './rules.js';
import { AI, getMeldPatterns } from './ai.js';

export const MODES = ['平衡', '快胡', '多赢'];

export const MODE_HELP = {
  '平衡': '听牌时兼顾未见张数与得分；未听牌时优先改善组合。',
  '快胡': '听牌时优先待牌的未见张数，再比较得分。',
  '多赢': '听牌时优先平均胡牌点数，可能要等更少的牌。',
};

export function faceKey(card) {
  return faceIndexOf(card.value, card.isUpper);
}

export function rankChoice(choice, mode) {
  const copies = choice.winningCopies;
  const value = choice.huValue;
  const shape = choice.shapeScore;
  if (mode === '快胡') {
    return [copies > 0, copies, value, shape];
  }
  if (mode === '多赢') {
    return [copies > 0, copies ? value / copies : 0, value, shape];
  }
  return [copies > 0, value, copies, shape];
}

export function orderedChoices(choices, mode = '平衡') {
  return [...choices].sort((a, b) => compareTuples(rankChoice(b, mode), rankChoice(a, mode)));
}

export function waitText(choice, detailed = false) {
  if (!choice.winningCopies) {
    return '尚未听牌：这次出牌后，没有仍有未见张数的直接胡牌待牌。';
  }
  if (detailed) {
    return choice.waitingDetails
      .map(
        ([value, upper, number, xi, tier, points]) =>
          `  ${charOfFace(value, upper)}：未见 ${number} 张 · ${xi} 息 · ${tier} 档` +
          ` · 每家付 ${points} 点，胡牌共得 ${points * 2} 点`
      )
      .join('\n');
  }
  const waits = choice.waitingCards;
  const labels = waits.slice(0, 5).map(([v, u, n]) => `${charOfFace(v, u)}(${n}张)`);
  const suffix = waits.length > 5 ? `等 ${waits.length} 种` : '';
  const points = waits.map((w) => w[3] * 2);
  const minP = Math.min(...points);
  const maxP = Math.max(...points);
  const score = minP === maxP ? String(minP) : `${minP}～${maxP}`;
  return `待牌：${labels.join('、')}${suffix} · 胡牌可得 ${score} 点`;
}

export function handPlan(cards, publicState, passedChi) {
  const counts = new Uint8Array(20);
  for (const card of cards) {
    counts[faceIndexOf(card.value, card.isUpper)]++;
  }
  const held = [];
  for (let i = 0; i < 20; i++) {
    if (counts[i] >= 3) {
      held.push(['坎', [i, i, i]]);
      counts[i] -= 3;
    }
  }
  const patterns = getMeldPatterns()
    .filter(([kind]) => kind !== '坎')
    .map(([kind, faces, xi]) => {
      const map = new Map();
      for (const f of faces) map.set(f, (map.get(f) || 0) + 1);
      return [kind, faces, xi, Array.from(map.entries())];
    });

  const memo = new Map();

  function pack(left) {
    let first = -1;
    for (let i = 0; i < 20; i++) {
      if (left[i] > 0) {
        first = i;
        break;
      }
    }
    if (first === -1) {
      return [[0, 0], [], []];
    }
    let key = '';
    for (let i = 0; i < 20; i++) key += left[i];
    const cached = memo.get(key);
    if (cached !== undefined) return cached;

    left[first]--;
    const [s0, g0, sing0] = pack(left);
    left[first]++;
    let best = [s0, g0, [first, ...sing0]];

    for (const [kind, faces, xi, needs] of patterns) {
      if (!faces.includes(first)) continue;
      let ok = true;
      for (const [i, n] of needs) {
        if (left[i] < n) {
          ok = false;
          break;
        }
      }
      if (!ok) continue;
      for (const [i, n] of needs) left[i] -= n;
      const [sc, gr, si] = pack(left);
      for (const [i, n] of needs) left[i] += n;
      const candScore = [sc[0] + 1, sc[1] + xi];
      if (compareTuples(candScore, best[0]) > 0) {
        best = [candScore, [[kind, faces], ...gr], si];
      }
    }
    memo.set(key, best);
    return best;
  }

  const [, groups, singles] = pack(counts);
  const nameOf = (idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1);
  const lines = [...held, ...groups].map(
    ([kind, faces]) => `${kind}：${faces.map(nameOf).join('')}`
  );

  const remaining = new Uint8Array(20);
  for (const s of singles) remaining[s]++;
  for (let i = 0; i < 20; i++) {
    if (remaining[i] >= 2) {
      lines.push(`对子：${nameOf(i)}${nameOf(i)}（可等碰/胡，有招或隆时还要留将）`);
      remaining[i] -= 2;
    }
  }

  const partial = new Map();
  for (const [, faces] of patterns) {
    for (const missing of new Set(faces)) {
      const used = [...faces];
      used.splice(used.indexOf(missing), 1);
      used.sort((a, b) => a - b);
      const number = publicState.unseen((missing >> 1) + 1, (missing & 1) === 1);
      if (number > 0) {
        const key = `${used[0]},${used[1]}`;
        if (!partial.has(key)) partial.set(key, { used, completions: new Map() });
        partial.get(key).completions.set(missing, number);
      }
    }
  }

  while (true) {
    let bestAvail = null;
    for (const { used, completions } of partial.values()) {
      const needMap = new Map();
      for (const u of used) needMap.set(u, (needMap.get(u) || 0) + 1);
      let ok = true;
      for (const [i, n] of needMap.entries()) {
        if (remaining[i] < n) {
          ok = false;
          break;
        }
      }
      if (!ok) continue;
      let sum = 0;
      for (const num of completions.values()) sum += num;
      if (bestAvail === null || sum > bestAvail.sum) {
        bestAvail = { sum, used, completions };
      }
    }
    if (!bestAvail) break;
    const { used, completions } = bestAvail;
    const supplements = Array.from(completions.entries())
      .sort((a, b) => a[0] - b[0])
      .map(([idx, num]) => {
        const blocked = passedChi.has(idx);
        return `${nameOf(idx)}：未见 ${num} 张${blocked ? '，已禁吃' : ''}`;
      });
    lines.push(`搭子：${used.map(nameOf).join('')} → 补 ${supplements.join(' / ')}`);
    for (const idx of used) remaining[idx]--;
  }

  let loose = '';
  for (let i = 0; i < 20; i++) {
    if (remaining[i] > 0) loose += nameOf(i).repeat(remaining[i]);
  }
  if (loose) lines.push(`尚待组合：${loose}`);
  return lines.join('\n') || '手牌已空。';
}

export class DiscardCoach {
  constructor(player, publicState) {
    this.choices = AI.evaluateDiscards(player, publicState);
    this.hand = [...player.rawCards];
    this.publicState = publicState;
    this.passedChi = new Set(player.passedChi);
    this.bottomCount = publicState.bottomCount;
    this._detailCache = new Map();
  }

  recommendation(mode = '平衡') {
    const sorted = orderedChoices(this.choices, mode);
    return sorted.length > 0 ? sorted[0] : null;
  }

  recommendedFaces(mode = '平衡') {
    const best = this.recommendation(mode);
    if (!best) return new Set();
    const bestRank = rankChoice(best, mode);
    const faces = new Set();
    for (const c of this.choices) {
      if (compareTuples(rankChoice(c, mode), bestRank) === 0) {
        faces.add(faceKey(c.card));
      }
    }
    return faces;
  }

  summary(mode = '平衡') {
    const best = this.recommendation(mode);
    if (!best) return ['当前没有需要分析的出牌。', ''];
    const bestRank = rankChoice(best, mode);
    const tied = this.choices
      .filter((c) => compareTuples(rankChoice(c, mode), bestRank) === 0)
      .map((c) => c.card.char);
    let title = `建议打 ${best.card.char}`;
    if (tied.length > 1) {
      title += `（${tied.slice(0, 3).join('、')}${tied.length > 3 ? '等' : ''}均可）`;
    }
    const detail = best.winningCopies
      ? waitText(best)
      : '暂无有效待牌：优先保留成组牌、对子和可补搭子；点“分析 / 复盘”查看整理示例。';
    return [title, detail];
  }

  review(card, mode = '平衡') {
    const best = this.recommendation(mode);
    const f = faceKey(card);
    const chosen = this.choices.find((c) => faceKey(c.card) === f) || null;
    if (!best || !chosen) return '这次出牌没有可用分析。';
    const prefix = `你打 ${card.char} · ${mode}：`;
    if (compareTuples(rankChoice(chosen, mode), rankChoice(best, mode)) === 0) {
      return prefix + '符合建议。' + waitText(chosen);
    }
    if (best.winningCopies && !chosen.winningCopies) {
      return prefix + `这次没有听牌；打 ${best.card.char} 可听牌，待牌未见共 ${best.winningCopies} 张。`;
    }
    if (chosen.winningCopies) {
      const cAvg = ((2 * chosen.huValue) / chosen.winningCopies).toFixed(1);
      const bAvg = ((2 * best.huValue) / best.winningCopies).toFixed(1);
      return (
        prefix +
        `另一种取舍。待牌未见 ${chosen.winningCopies} 张，平均可得 ${cAvg} 点；` +
        `建议打 ${best.card.char}：${best.winningCopies} 张、平均 ${bAvg} 点。`
      );
    }
    return prefix + `尚未听牌。打 ${best.card.char} 的组合评分更高，可在分析里对比整理示例。`;
  }

  details(mode = '平衡') {
    if (this._detailCache.has(mode)) return this._detailCache.get(mode);
    const best = this.recommendation(mode);
    if (!best) return '当前没有出牌建议。';
    const bestRank = rankChoice(best, mode);
    const lines = [
      `出牌目标：${mode}`,
      MODE_HELP[mode],
      `底牌还有 ${this.bottomCount} 张。未见牌可能在底牌或对手手中。`,
      '档位和点数按当前明牌及假设胡牌计算，未包含以后吃、招、爆牌等变化。',
      '这是数牌与组合策略的建议；尚未听牌时，三种目标都按组合潜力比较。',
      '',
    ];
    for (const choice of orderedChoices(this.choices, mode)) {
      const card = choice.card;
      const marker = compareTuples(rankChoice(choice, mode), bestRank) === 0 ? '（建议）' : '';
      lines.push(`打 ${card.char}${marker}`);
      lines.push(waitText(choice, true));
      if (choice.winningCopies) {
        const avg = ((2 * choice.huValue) / choice.winningCopies).toFixed(1);
        lines.push(
          `  待牌未见共 ${choice.winningCopies} 张；按未见张数加权，平均胡牌得 ${avg} 点（不是实际胜率）。`
        );
      } else {
        const remaining = [...this.hand];
        const idx = remaining.indexOf(card);
        if (idx !== -1) remaining.splice(idx, 1);
        const passed = new Set(this.passedChi);
        passed.add(faceKey(card));
        lines.push('  一种整理示例（并非唯一胡牌路线）：');
        lines.push(handPlan(remaining, this.publicState, passed));
        lines.push('  补齐搭子仅表示成组，不保证息数已足够胡牌；禁吃的牌能胡仍可胡。');
      }
      lines.push('  打出此牌后，同字同大小的牌本局不能再吃；能胡仍可胡。\n');
    }
    const text = lines.join('\n');
    this._detailCache.set(mode, text);
    return text;
  }
}

export class ChiOption {
  constructor(title, plan, description, positions, addedXi = 0, huNow = null) {
    this.title = title;
    this.plan = plan;
    this.description = description;
    this.positions = positions;
    this.addedXi = addedXi;
    this.huNow = huNow;
  }

  position(mode) {
    if (!this.positions || this.positions.length === 0) return null;
    let best = this.positions[0];
    let bestRank = rankChoice(best, mode);
    for (let i = 1; i < this.positions.length; i++) {
      const r = rankChoice(this.positions[i], mode);
      if (compareTuples(r, bestRank) > 0) {
        best = this.positions[i];
        bestRank = r;
      }
    }
    return best;
  }

  rating(mode) {
    if (this.huNow !== null) {
      return [2, this.huNow.tier, this.huNow.xi];
    }
    const pos = this.position(mode);
    if (pos === null) return [0];
    return [1, ...rankChoice(pos, mode)];
  }

  summary(mode) {
    if (this.huNow !== null) {
      return `吃完直接全明牌胡 · ${this.huNow.xi} 息 · ${this.huNow.tier} 档`;
    }
    const pos = this.position(mode);
    if (pos === null) return '吃完手牌为空，不能全明牌胡';
    const step = this.plan !== null ? `建议打 ${pos.card.char}` : '保留手牌';
    if (!pos.winningCopies) {
      return `${step} · 暂无有效待牌`;
    }
    const waits = pos.waitingDetails;
    let names = waits.slice(0, 3).map(([v, u]) => charOfFace(v, u)).join('、');
    if (waits.length > 3) names += `等${waits.length}种`;
    const tiers = waits.map((w) => w[4]);
    const low = Math.min(...tiers);
    const high = Math.max(...tiers);
    const tier = low === high ? String(low) : `${low}～${high}`;
    return `${step} · 听 ${names}\n未见共 ${pos.winningCopies} 张 · ${tier} 档`;
  }
}

export class ChiCoach {
  constructor(player, target, plans, publicState) {
    this.target = target;
    const evaluated = AI.evaluateChiOptions(player, target, plans, publicState);
    this.options = [
      new ChiOption('不吃', null, `本局不可再吃${target.char}，仍可胡`, evaluated[0].positions),
    ];
    for (let i = 0; i < plans.length; i++) {
      const plan = plans[i];
      const item = evaluated[i + 1];
      const used = plan[0].map((c) => c.char).join('、');
      let desc = `用${used}吃${target.char}`;
      if (plan.length > 1) {
        desc += ' · 比' + plan[1].map((c) => c.char).join('、');
      }
      this.options.push(
        new ChiOption(`吃法 ${i + 1}`, plan, desc, item.positions, item.addedXi, item.huNow)
      );
    }
  }

  recommendation(mode) {
    let best = this.options[0];
    let bestR = best.rating(mode);
    for (let i = 1; i < this.options.length; i++) {
      const r = this.options[i].rating(mode);
      if (compareTuples(r, bestR) > 0) {
        best = this.options[i];
        bestR = r;
      }
    }
    return best;
  }

  review(chosen, mode) {
    const best = this.recommendation(mode);
    const prefix = `你选${chosen.title} · ${mode}`;
    if (compareTuples(chosen.rating(mode), best.rating(mode)) === 0) {
      return `${prefix} · 符合建议`;
    }
    if (chosen.huNow !== null) {
      return `${prefix} · 可直接胡，${best.title}的结算更高`;
    }
    if (best.huNow !== null) {
      return `${prefix} · ${best.title}可以直接全明牌胡`;
    }
    const pos = chosen.position(mode);
    if (pos === null) {
      return `${prefix} · 吃完手牌为空，建议${best.title}`;
    }
    const bestPos = best.position(mode);
    if (!pos.winningCopies && bestPos.winningCopies) {
      return `${prefix} · 暂无有效待牌，${best.title}可以听牌`;
    }
    if (pos.winningCopies) {
      const cCount = pos.winningCopies;
      const bCount = bestPos.winningCopies;
      const cPts = ((2 * pos.huValue) / cCount).toFixed(1);
      const bPts = ((2 * bestPos.huValue) / bCount).toFixed(1);
      return `${prefix} · 未见 ${cCount} 张、平均 ${cPts} 点。${best.title}未见 ${bCount} 张、平均 ${bPts} 点。`;
    }
    return `${prefix} · 暂无有效待牌，${best.title}的组合潜力更好`;
  }

  details(mode) {
    const best = this.recommendation(mode);
    const lines = [
      `吃 ${this.target.char} · 目标 ${mode}`,
      MODE_HELP[mode],
      '未见牌可能在底牌或对手手中。吃牌方案按建议出牌后的牌型估算。',
      '点评中的平均胡牌点数按各待牌的未见张数加权。',
      '',
    ];
    for (const option of this.options) {
      const marker = option === best ? '（建议）' : '';
      lines.push(`${option.title}${marker} · ${option.description}`);
      lines.push(option.summary(mode));
      const pos = option.position(mode);
      if (option.plan !== null) {
        lines.push(`  吃牌和比牌新增明牌息数 ${option.addedXi} 息`);
      }
      if (option.huNow !== null) {
        const pts = TIER_TO_POINTS[option.huNow.tier];
        lines.push(`  每家付 ${pts} 点，胡牌共得 ${pts * 2} 点`);
      }
      if (pos !== null && pos.winningCopies) {
        lines.push(waitText(pos, true));
      }
      lines.push('');
    }
    return lines.join('\n');
  }
}

export class BaopaiCoach {
  constructor(player, publicState) {
    this.bottomCount = publicState.bottomCount;
    this.normalWaits = player.getWaitingDetails(publicState);
    const simulated = player.copyForAnalysis();
    simulated.baopai = true;
    this.baopaiWaits = simulated.getWaitingDetails(publicState);
    this.totalCopies = this.normalWaits.reduce((sum, w) => sum + w[2], 0);
    this.normalAvg = this.totalCopies
      ? (2 * this.normalWaits.reduce((s, w) => s + w[2] * w[5], 0)) / this.totalCopies
      : 0.0;
    this.baopaiAvg = this.totalCopies
      ? (2 * this.baopaiWaits.reduce((s, w) => s + w[2] * w[5], 0)) / this.totalCopies
      : 0.0;
  }

  recommendBaopai() {
    return this.totalCopies > 0 && this.baopaiAvg > this.normalAvg;
  }

  summary() {
    if (!this.totalCopies) {
      return [
        '不建议爆牌（待牌已无未见张）',
        '当前听牌的牌面已全部可见，爆牌会锁死吃碰且难以胡牌。',
      ];
    }
    let names = this.normalWaits
      .slice(0, 4)
      .map(([v, u, n]) => `${charOfFace(v, u)}(${n}张)`)
      .join('、');
    if (this.normalWaits.length > 4) names += `等${this.normalWaits.length}种`;
    const title =
      this.baopaiAvg > this.normalAvg
        ? `建议爆牌（平均得点 ${this.normalAvg.toFixed(1)} → ${this.baopaiAvg.toFixed(1)}）`
        : '可不爆牌（当前待牌已达 5 档封顶）';
    const detail = `开局已听：${names}，未见共 ${this.totalCopies} 张；爆牌后只能胡/招。`;
    return [title, detail];
  }

  details() {
    const [title, detail] = this.summary();
    const lines = [
      `开局爆牌分析 · ${title}`,
      detail,
      `底牌还有 ${this.bottomCount} 张。爆牌后本局不能吃、碰或改听，但胡牌档位 +1（封顶 5 档）。`,
      '',
    ];
    for (let i = 0; i < this.normalWaits.length; i++) {
      const [v, u, n, xi, t0, p0] = this.normalWaits[i];
      const [, , , , t1, p1] = this.baopaiWaits[i];
      lines.push(
        `  待牌 ${charOfFace(v, u)}：未见 ${n} 张 · ${xi} 息 · ` +
          `不爆 ${t0} 档（共得 ${p0 * 2} 点）→ 爆牌 ${t1} 档（共得 ${p1 * 2} 点）`
      );
    }
    if (this.normalWaits.length === 0) {
      lines.push('  当前没有仍有未见张数的待牌。');
    }
    return lines.join('\n');
  }
}
