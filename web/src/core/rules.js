// ==========================================
// 泸州大贰 - 计分与档次规则配置表
// ==========================================

export const MIN_HU_XI = 10;

export const SEQUENCE_SCORE = {
  small_123: 3,
  big_123: 6,
  small_2710: 6,
  big_2710: 9,
  normal_seq: 0,
};

// 结构：[碰, 坎, 招, 隆] 的息数
export function getSameCardScore(isUpper, isRed, kindIdx) {
  if (!isUpper && !isRed) return [1, 6, 9, 12][kindIdx];
  if (isUpper && !isRed) return [3, 9, 12, 15][kindIdx];
  if (!isUpper && isRed) return [6, 9, 12, 15][kindIdx];
  return [9, 12, 15, 18][kindIdx];
}

export function isRedValue(value) {
  return value === 2 || value === 7 || value === 10;
}

export function getBaseTier(xi) {
  if (xi === 10) return 2;
  if (xi >= 11 && xi < 20) return 1;
  if (xi >= 20 && xi <= 26) return 2;
  if (xi >= 27 && xi <= 30) return 3;
  if (xi >= 31 && xi <= 32) return 4;
  if (xi >= 33) return 5;
  return 0;
}

export const BONUS_RED_COUNTS = new Set([1, 3, 4, 5]);

export const TIER_TO_POINTS = {
  1: 4,
  2: 5,
  3: 8,
  4: 14,
  5: 26,
};

export const MAX_TIER = 5;

export function countRedCards(allCards) {
  let count = 0;
  for (const c of allCards) {
    if (isRedValue(c.value)) count++;
  }
  return count;
}

export function getRedBonus(redCount) {
  if (BONUS_RED_COUNTS.has(redCount) || redCount >= 10) {
    return 1;
  }
  return 0;
}

const SAME_KIND_INDEX = {
  '碰牌': 0,
  '坎': 1,
  '招牌': 2,
  '隆牌': 3,
};

export function getGroupXi(kind, cards) {
  if (!cards || cards.length === 0) return 0;
  const sample = cards[0];
  if (kind === '吃牌' || kind === '比牌' || kind === '顺子' || kind === '二七十') {
    if (!cards.every((c) => c.isUpper === sample.isUpper)) return 0;
    const values = cards.map((c) => c.value).sort((a, b) => a - b);
    if (values.length === 3 && values[0] === 1 && values[1] === 2 && values[2] === 3) {
      return sample.isUpper ? SEQUENCE_SCORE.big_123 : SEQUENCE_SCORE.small_123;
    }
    if (values.length === 3 && values[0] === 2 && values[1] === 7 && values[2] === 10) {
      return sample.isUpper ? SEQUENCE_SCORE.big_2710 : SEQUENCE_SCORE.small_2710;
    }
    return 0;
  }
  if (Object.prototype.hasOwnProperty.call(SAME_KIND_INDEX, kind)) {
    return getSameCardScore(sample.isUpper, isRedValue(sample.value), SAME_KIND_INDEX[kind]);
  }
  return 0;
}

export function getFinalTier(
  xi,
  {
    redCount = 0,
    baopai = false,
    tianhu = false,
    noKanZhaoLong = false,
    allHaveXi = false,
  } = {}
) {
  let tier = getBaseTier(xi);
  tier += getRedBonus(redCount);
  if (baopai) tier += 1;
  if (tianhu) tier += 1;
  if (noKanZhaoLong) tier += 1;
  if (allHaveXi) tier += 1;
  return Math.min(tier, MAX_TIER);
}
