// ==========================================
// 泸州大贰 - 可视化局后复盘仪（时间轴 + 手牌还原 + 口诀 + 一键重推演）
// ==========================================

import { charOfFace, compareTuples } from '../core/card.js';
import { MODES, faceKey } from '../core/coach.js';
import {
  decodeCard,
  extraVisibleCardsSummary,
  formatTopChiLines,
  formatTopDiscardLines,
  pickProverb,
  publicStateFromDict,
  puzzleFromReviewRecord,
  reconstructPlayer,
} from '../core/training.js';
import { buildDefaultColumns } from './table_renderer.js';

export function isRecordOptimal(record, mode) {
  const kind = record.snapshot.kind;
  const coach = record.coach;
  const chosen = record.chosen;
  if (kind === 'discard') {
    return coach.recommendedFaces(mode).has(faceKey(chosen));
  }
  if (kind === 'chi') {
    const best = coach.recommendation(mode);
    return compareTuples(chosen.rating(mode), best.rating(mode)) === 0;
  }
  if (kind === 'baopai') {
    return Boolean(chosen) === coach.recommendBaopai();
  }
  return true;
}

export function recordBestLabel(record, mode) {
  const kind = record.snapshot.kind;
  const coach = record.coach;
  if (kind === 'discard') {
    const recFaces = Array.from(coach.recommendedFaces(mode)).sort((a, b) => a - b);
    if (!recFaces.length) return '';
    return '打 ' + recFaces.map((idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1)).join('/');
  }
  if (kind === 'chi') return coach.recommendation(mode).title;
  if (kind === 'baopai') return coach.recommendBaopai() ? '爆牌' : '不爆牌';
  return '';
}

export function recordChosenLabel(record) {
  const kind = record.snapshot.kind;
  const chosen = record.chosen;
  if (kind === 'discard') return `打 ${chosen.char}`;
  if (kind === 'chi') return chosen.title;
  if (kind === 'baopai') return chosen ? '爆牌' : '不爆牌';
  return record.label || '';
}

export class ReviewStudio {
  constructor(modalEl, { mistakeBook, onReplayStep, onBookmarkChange, onClose } = {}) {
    this.modal = modalEl;
    this.mistakeBook = mistakeBook;
    this.onReplayStep = onReplayStep;
    this.onBookmarkChange = onBookmarkChange;
    this.onClose = onClose;

    this.records = [];
    this.mode = '平衡';
    this.onlyMistakes = false;
    this.columnView = true;
    this.visibleIndices = [];
    this.currentPos = 0;

    this._build();
  }

  _build() {
    this.modal.innerHTML = `
      <div class="studio-card">
        <div class="studio-header">
          <div class="studio-title-wrap">
            <span class="modal-title">可视化局后复盘</span>
            <span id="rv-summary" class="studio-subtitle"></span>
          </div>
          <div class="studio-header-actions">
            <div class="studio-modes" id="rv-modes">
              ${MODES.map((m) => `<button class="mode-chip" data-mode="${m}">${m}</button>`).join('')}
            </div>
            <label class="studio-check">
              <input id="rv-only-mistakes" type="checkbox" /> 只看分歧步
            </label>
            <button id="rv-toggle-layout" class="pill-btn" style="font-size:11px;">竖列/平铺</button>
            <button id="rv-close" class="pill-btn">返回牌桌</button>
          </div>
        </div>
        <div class="studio-timeline" id="rv-timeline"></div>
        <div class="studio-body" id="rv-body"></div>
        <div class="studio-footer">
          <div style="display:flex; gap:6px;">
            <button id="rv-prev" class="pill-btn">← 上一步</button>
            <button id="rv-next" class="pill-btn">下一步 →</button>
          </div>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button id="rv-bookmark" class="pill-btn">收藏到错题本</button>
            <button id="rv-replay" class="pill-btn accent">从这一手重推演</button>
          </div>
        </div>
      </div>
    `;

    this.el = {
      summary: this.modal.querySelector('#rv-summary'),
      modes: this.modal.querySelector('#rv-modes'),
      onlyMistakes: this.modal.querySelector('#rv-only-mistakes'),
      toggleLayout: this.modal.querySelector('#rv-toggle-layout'),
      close: this.modal.querySelector('#rv-close'),
      timeline: this.modal.querySelector('#rv-timeline'),
      body: this.modal.querySelector('#rv-body'),
      prev: this.modal.querySelector('#rv-prev'),
      next: this.modal.querySelector('#rv-next'),
      bookmark: this.modal.querySelector('#rv-bookmark'),
      replay: this.modal.querySelector('#rv-replay'),
    };

    this.el.modes.querySelectorAll('.mode-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.mode = btn.dataset.mode;
        this._refresh(false);
      });
    });
    this.el.onlyMistakes.addEventListener('change', () => {
      this.onlyMistakes = this.el.onlyMistakes.checked;
      this._refresh(false);
    });
    this.el.toggleLayout.addEventListener('click', () => {
      this.columnView = !this.columnView;
      this._renderCurrent();
    });
    this.el.close.addEventListener('click', () => this.close());
    this.el.prev.addEventListener('click', () => this._stepBy(-1));
    this.el.next.addEventListener('click', () => this._stepBy(1));
    this.el.bookmark.addEventListener('click', () => this._bookmarkCurrent());
    this.el.replay.addEventListener('click', () => this._replayCurrent());
  }

  open(records, initialMode = '平衡') {
    this.records = [...(records || [])];
    this.mode = MODES.includes(initialMode) ? initialMode : '平衡';
    this.onlyMistakes = false;
    this.el.onlyMistakes.checked = false;
    this._refresh(true);
    this.modal.classList.remove('hidden');
  }

  close() {
    this.modal.classList.add('hidden');
    if (this.onClose) this.onClose();
  }

  _currentRecord() {
    if (!this.visibleIndices.length) return null;
    const idx = this.visibleIndices[Math.min(this.currentPos, this.visibleIndices.length - 1)];
    return this.records[idx] || null;
  }

  _stepBy(delta) {
    if (!this.visibleIndices.length) return;
    this.currentPos = (this.currentPos + delta + this.visibleIndices.length) % this.visibleIndices.length;
    this._renderTimeline();
    this._renderCurrent();
  }

  _refresh(preferFirstMistake = false) {
    this.el.modes.querySelectorAll('.mode-chip').forEach((b) =>
      b.classList.toggle('active', b.dataset.mode === this.mode)
    );

    const total = this.records.length;
    let optimalCount = 0;
    const mistakeIndices = [];
    this.records.forEach((rec, i) => {
      if (isRecordOptimal(rec, this.mode)) optimalCount++;
      else mistakeIndices.push(i);
    });

    if (total === 0) {
      this.el.summary.textContent = '本局暂无可复盘决策';
    } else {
      const pct = Math.round((optimalCount / total) * 100);
      this.el.summary.textContent = `共 ${total} 步 · 吻合率 ${pct}% · ${mistakeIndices.length} 处分歧`;
    }

    this.visibleIndices = this.onlyMistakes ? mistakeIndices : this.records.map((_, i) => i);
    if (preferFirstMistake && mistakeIndices.length > 0 && !this.onlyMistakes) {
      this.currentPos = mistakeIndices[0];
    } else if (this.currentPos >= this.visibleIndices.length) {
      this.currentPos = 0;
    }

    this._renderTimeline();
    this._renderCurrent();
  }

  _renderTimeline() {
    if (!this.visibleIndices.length) {
      this.el.timeline.innerHTML = '<span style="font-size:12px; color:var(--muted);">当前筛选下暂无步骤</span>';
      return;
    }
    this.el.timeline.innerHTML = this.visibleIndices
      .map((recIdx, pos) => {
        const rec = this.records[recIdx];
        const ok = isRecordOptimal(rec, this.mode);
        const active = pos === this.currentPos ? ' active' : '';
        const cls = ok ? 'ok' : 'err';
        return `<button class="tl-chip ${cls}${active}" data-pos="${pos}">
          #${rec.step} ${rec.action} ${ok ? '✓' : '✗'}
        </button>`;
      })
      .join('');

    this.el.timeline.querySelectorAll('.tl-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.currentPos = Number(btn.dataset.pos);
        this._renderTimeline();
        this._renderCurrent();
      });
    });
  }

  _renderCurrent() {
    const rec = this._currentRecord();
    const hasRec = Boolean(rec);
    this.el.prev.disabled = !hasRec || this.visibleIndices.length <= 1;
    this.el.next.disabled = !hasRec || this.visibleIndices.length <= 1;
    this.el.bookmark.disabled = !hasRec;
    this.el.replay.disabled = !hasRec;

    if (!rec) {
      this.el.body.innerHTML = `<div class="studio-empty">${
        this.records.length === 0
          ? '本局还没有需要复盘的出牌、吃牌或爆牌决策，先打几手再来查看！'
          : '太棒了！本局在当前目标下没有任何失误或分歧步。'
      }</div>`;
      return;
    }

    const snap = rec.snapshot;
    const player = reconstructPlayer(snap);
    const ps = publicStateFromDict(snap);
    const kind = snap.kind;
    const targetRaw = snap.targetCard || snap.target_card || null;
    const target = targetRaw ? decodeCard(targetRaw) : null;
    const ok = isRecordOptimal(rec, this.mode);
    const chosenLabel = recordChosenLabel(rec);
    const bestLabel = recordBestLabel(rec, this.mode);
    const proverb = pickProverb(player, ps, kind, rec.coach, rec.chosen, this.mode);

    const bestFaces = kind === 'discard' ? rec.coach.recommendedFaces(this.mode) : new Set();
    const chosenFace = kind === 'discard' && rec.chosen ? faceKey(rec.chosen) : -1;

    // 1. 牌桌还原（明牌 + 手牌 + 目标牌 + 场上其他可见牌）
    const pubHtml = player.publicCards.length
      ? player.publicCards
          .map(
            (g) => `
          <div class="meld-group">
            <div class="meld-group-title">${g[0]}</div>
            <div class="meld-tiles">
              ${g
                .slice(1)
                .map((c) => `<span class="dom-tile${c.isRed ? ' red' : ''}">${c.char}</span>`)
                .join('')}
            </div>
          </div>`
          )
          .join('')
      : '<span style="font-size:12px; color:var(--muted);">无明牌</span>';

    const cols = this.columnView ? buildDefaultColumns(player.rawCards) : player.rawCards.map((c) => [c]);
    const handHtml = cols
      .map(
        (col) => `
        <div class="studio-col">
          ${col
            .map((c) => {
              const fk = faceKey(c);
              const classes = ['studio-tile'];
              if (c.isRed) classes.push('red');
              if (bestFaces.has(fk)) classes.push('best');
              if (fk === chosenFace) classes.push(ok ? 'chosen-ok' : 'chosen-err');
              return `<div class="${classes.join(' ')}">${c.char}</div>`;
            })
            .join('')}
        </div>`
      )
      .join('');

    const extras = extraVisibleCardsSummary(player, ps, target);
    const extraHtml = extras.length
      ? extras
          .map(
            (e) =>
              `<span class="extra-chip${e.remaining === 0 ? ' dead' : ''}">${e.card.char}×${e.extra}(剩${e.remaining})</span>`
          )
          .join('')
      : '<span style="font-size:11px; color:var(--muted);">场上暂无其他公开废牌/明牌</span>';

    const bannedFaces = Array.from(player.passedChi)
      .sort((a, b) => a - b)
      .map((idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1))
      .join('');

    let topCompare = '';
    if (kind === 'discard') {
      topCompare = formatTopDiscardLines(player, ps, rec.coach, rec.chosen, this.mode);
    } else if (kind === 'chi') {
      topCompare = formatTopChiLines(rec.coach, rec.chosen, this.mode);
    } else {
      const [t, d] = rec.coach.summary();
      topCompare = `${t}\n${d}`;
    }

    this.el.body.innerHTML = `
      <div class="studio-status-banner ${ok ? 'ok' : 'err'}">
        <span><b>第 ${rec.step} 步 · ${rec.action}</b>：你选了「${chosenLabel}」</span>
        <span>${ok ? '✅ 与最优解一致' : `💡 最优建议：${bestLabel}`}</span>
      </div>

      <div class="studio-proverb">
        <div class="proverb-motto">💡 【${proverb.tag}】${proverb.motto}</div>
        <div class="proverb-note">${proverb.note}</div>
      </div>

      <div class="studio-board">
        <div class="studio-board-meta">
          <span>手牌 ${player.rawCards.length} 张 · 底牌剩 ${ps.bottomCount} 张 · 死息 ${player.calculateDeadXi()} · 暗坎 ${player.calculateHandKanXi()}</span>
          ${target ? `<span class="target-pill">目标牌：<b>${target.char}</b>（${snap.source || '接炮'}）</span>` : ''}
          ${bannedFaces ? `<span class="stat-banned">禁吃：${bannedFaces}</span>` : ''}
        </div>
        <div class="studio-section-label">当时手牌（青框=最优建议，红框=分歧选择）</div>
        <div class="studio-hand">${handHtml}</div>
        <div class="studio-section-label">当时明牌副露</div>
        <div class="group-list" style="margin:4px 0 8px;">${pubHtml}</div>
        <div class="studio-section-label">当时场上其他公开牌</div>
        <div class="extra-list">${extraHtml}</div>
      </div>

      <div class="coach-box" style="margin-top:10px;">
        <pre class="coach-detail-pre">${topCompare}</pre>
      </div>

      <details style="margin-top:8px;">
        <summary style="cursor:pointer; font-size:12px; color:var(--teal); font-weight:700;">展开完整待牌与拆牌明细</summary>
        <pre class="coach-detail-pre" style="margin-top:6px;">${rec.coach.details(this.mode)}</pre>
      </details>
    `;
  }

  _bookmarkCurrent() {
    const rec = this._currentRecord();
    if (!rec || !this.mistakeBook) return;
    this.mistakeBook.addManualSnapshot(
      rec.snapshot,
      this.mode,
      recordChosenLabel(rec),
      recordBestLabel(rec, this.mode),
      rec.review || '',
      '复盘收藏'
    );
    this.el.bookmark.textContent = '✓ 已收藏到错题本';
    setTimeout(() => {
      this.el.bookmark.textContent = '收藏到错题本';
    }, 1500);
    if (this.onBookmarkChange) this.onBookmarkChange();
  }

  _replayCurrent() {
    const rec = this._currentRecord();
    if (!rec) return;
    const puzzle = puzzleFromReviewRecord(rec, this.mode);
    this.close();
    if (this.onReplayStep) this.onReplayStep(puzzle);
  }
}
