// ==========================================
// 泸州大贰 - 2×10 实战记牌助手浮层
// ==========================================

export class CardCounterPanel {
  constructor(rootEl, { onClose } = {}) {
    this.root = rootEl;
    this.onClose = onClose;
    this.visible = false;
    this._state = null;
    this._build();
  }

  _build() {
    this.root.innerHTML = `
      <div class="counter-header">
        <div class="counter-title-group">
          <span class="counter-title">实战记牌助手</span>
          <span id="counter-meta" class="counter-meta">底牌 20 · 已见 0</span>
        </div>
        <button id="btn-counter-close" class="pill-btn" style="padding: 3px 9px; font-size: 11px;">收起</button>
      </div>
      <div id="counter-summary" class="counter-summary"></div>
      <div id="counter-grid" class="counter-grid"></div>
    `;
    this.metaEl = this.root.querySelector('#counter-meta');
    this.summaryEl = this.root.querySelector('#counter-summary');
    this.gridEl = this.root.querySelector('#counter-grid');
    this.root.querySelector('#btn-counter-close').addEventListener('click', () => {
      this.hide();
      if (this.onClose) this.onClose();
    });
  }

  show() {
    this.visible = true;
    this.root.classList.remove('hidden');
  }

  hide() {
    this.visible = false;
    this.root.classList.add('hidden');
  }

  toggle() {
    if (this.visible) this.hide();
    else this.show();
    return this.visible;
  }

  update(state) {
    this._state = state;
    if (!state) return;

    this.metaEl.textContent = `底牌 ${state.bottomCount} · 桌见 ${state.totalSeenTable} · 绝张 ${state.deadCards.length}`;

    const parts = [];
    if (state.waitingSummary.length > 0) {
      const waitStr = state.waitingSummary
        .slice(0, 5)
        .map((w) => `${w.card.char}(${w.rem}张/${w.tier}档)`)
        .join('、');
      parts.push(`<span class="counter-pill wait">听口：${waitStr}</span>`);
    }
    if (state.deadCards.length > 0) {
      const deadStr = state.deadCards.map((c) => c.char).join('');
      parts.push(`<span class="counter-pill dead">绝张：${deadStr}</span>`);
    }
    if (state.thinCards.length > 0) {
      const thinStr = state.thinCards.slice(0, 8).map((c) => c.char).join('');
      parts.push(`<span class="counter-pill thin">仅剩1张：${thinStr}${state.thinCards.length > 8 ? '…' : ''}</span>`);
    }
    this.summaryEl.innerHTML =
      parts.length > 0
        ? parts.join('')
        : '<span style="font-size:11px; color:var(--muted);">仅统计自己手牌与桌面公开牌，绝不偷看对手暗牌。</span>';

    this.gridEl.innerHTML = state.entries
      .map((e) => {
        const cls = ['counter-cell'];
        if (e.unseen === 0) cls.push('is-dead');
        else if (e.unseen === 1) cls.push('is-thin');
        if (e.isWait) cls.push('is-wait');
        if (e.isBanned) cls.push('is-banned');
        const charCls = e.card.isRed ? 'cc-char red' : 'cc-char';
        const remText = e.unseen === 0 ? '绝' : String(e.unseen);
        const badges = [];
        if (e.isWait) badges.push('<span class="cc-tag wait">听</span>');
        if (e.isBanned) badges.push('<span class="cc-tag ban">禁</span>');
        return `
          <div class="${cls.join(' ')}" title="手牌${e.inHand}张 / 桌面${e.onTable}张 / 未见${e.unseen}张">
            ${badges.join('')}
            <div class="${charCls}">${e.card.char}</div>
            <div class="cc-rem">${remText}</div>
            <div class="cc-sub">手${e.inHand}桌${e.onTable}</div>
          </div>
        `;
      })
      .join('');
  }
}
