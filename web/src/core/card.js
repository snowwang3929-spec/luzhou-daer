// ==========================================
// 泸州大贰 (老八开) - 字牌定义与牌堆生成
// ==========================================

export const LOWER_CHARS = {
  1: '一', 2: '二', 3: '三', 4: '四', 5: '五',
  6: '六', 7: '七', 8: '八', 9: '九', 10: '十',
};

export const UPPER_CHARS = {
  1: '壹', 2: '贰', 3: '叁', 4: '肆', 5: '伍',
  6: '陆', 7: '柒', 8: '捌', 9: '玖', 10: '拾',
};

let _nextCardId = 1;

export function faceIndexOf(value, isUpper) {
  return (value - 1) * 2 + (isUpper ? 1 : 0);
}

export function faceFromIndex(index) {
  return { value: (index >> 1) + 1, isUpper: (index & 1) === 1 };
}

export function charOfFace(value, isUpper) {
  return (isUpper ? UPPER_CHARS : LOWER_CHARS)[value];
}

export class Card {
  constructor(value, isUpper) {
    this.id = _nextCardId++;
    this.value = value;
    this.isUpper = Boolean(isUpper);
    this.isRed = value === 2 || value === 7 || value === 10;
  }

  get faceIndex() {
    return (this.value - 1) * 2 + (this.isUpper ? 1 : 0);
  }

  get char() {
    return (this.isUpper ? UPPER_CHARS : LOWER_CHARS)[this.value];
  }

  toString() {
    return `${this.isRed ? '🔴' : '⚫'}${this.char}`;
  }
}

export function generateDeck() {
  const deck = [];
  for (let value = 1; value <= 10; value++) {
    for (const isUpper of [false, true]) {
      for (let copy = 0; copy < 4; copy++) {
        deck.push(new Card(value, isUpper));
      }
    }
  }
  return deck;
}

export function compareTuples(a, b) {
  const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i++) {
    const va = typeof a[i] === 'boolean' ? (a[i] ? 1 : 0) : a[i];
    const vb = typeof b[i] === 'boolean' ? (b[i] ? 1 : 0) : b[i];
    if (va !== vb) {
      return va > vb ? 1 : -1;
    }
  }
  if (a.length !== b.length) {
    return a.length > b.length ? 1 : -1;
  }
  return 0;
}
