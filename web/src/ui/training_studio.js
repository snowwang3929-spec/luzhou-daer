// ==========================================
// 泸州大贰 - 大局观/残局挑战 & 实战错题本训练室
// ==========================================

import { charOfFace } from '../core/card.js';
import { MODES, faceKey } from '../core/coach.js';
import {
  TRAINING_CATEGORIES,
  advancePuzzleStep,
  buildPuzzleContext,
  evaluatePuzzleAnswer,
  extraVisibleCardsSummary,
  generateRandomPuzzle,
  getCuratedPuzzles,
  puzzleFromMistake,
} from '../core/training.js';
import { buildDefaultColumns } from './table_renderer.js';

export class TrainingStudio {
  constructor(modalEl, { mistakeBook, sound, onMistakeBookChange, onClose } = {}) {
    this.modal = modalEl;
    this.mistakeBook = mistakeBook;
    this.sound = sound;
    this.onMistakeBookChange = onMistakeBookChange;
    this.onClose = onClose;

    this.tab = 'puzzles'; // 'puzzles' | 'mistakes'
    this.category = '全部';
    this.onlyPending = true;
    this.mode = '平衡';
    this.columnView = true;

    this.curatedPuzzles = getCuratedPuzzles();
    this.solvedIds = new Set();
    this.sessionCorrect = 0;
    this.sessionTotal = 0;

    this.currentPuzzle = null;
    this.currentContext = null;
    this.answered = false;
    this.lastResult = null;
    this.lastAnswer = null;
    this.showTip = false;

    this._build();
  }

  _build() {
    this.modal.innerHTML = `
      <div class="studio-card training-card">
        <div class="studio-header">
          <div class="studio-title-wrap">
            <span class="modal-title">大局观残局挑战 & 实战错题本</span>
            <span id="tr-stats" class="studio-subtitle">本次答对 0/0</span>
          </div>
          <div class="studio-header-actions">
            <div class="studio-modes" id="tr-modes">
              ${MODES.map((m) => `<button class="mode-chip" data-mode="${m}">${m}</button>`).join('')}
            </div>
            <button id="tr-toggle-layout" class="pill-btn" style="font-size:11px;">竖列/平铺</button>
            <button id="tr-close" class="pill-btn">返回牌桌</button>
          </div>
        </div>

        <div class="tr-topbar">
          <div class="tr-tabs">
            <button id="tr-tab-puzzles" class="pill-btn active">精选大局观/残局 (16)</button>
            <button id="tr-tab-mistakes" class="pill-btn">实战错题本 (0)</button>
          </div>
          <div class="tr-random-btns">
            <button class="pill-btn" data-rand="macro">随机抽大局观</button>
            <button class="pill-btn" data-rand="chi">随机抽吃牌</button>
            <button class="pill-btn" data-rand="endgame">随机抽残局</button>
          </div>
        </div>

        <div class="tr-layout">
          <div class="tr-sidebar">
            <div id="tr-filter-bar" class="tr-filter-bar"></div>
            <div id="tr-list" class="tr-list"></div>
          </div>
          <div class="tr-main" id="tr-main"></div>
        </div>
      </div>
    `;

    this.el = {
      stats: this.modal.querySelector('#tr-stats'),
      modes: this.modal.querySelector('#tr-modes'),
      toggleLayout: this.modal.querySelector('#tr-toggle-layout'),
      close: this.modal.querySelector('#tr-close'),
      tabPuzzles: this.modal.querySelector('#tr-tab-puzzles'),
      tabMistakes: this.modal.querySelector('#tr-tab-mistakes'),
      filterBar: this.modal.querySelector('#tr-filter-bar'),
      list: this.modal.querySelector('#tr-list'),
      main: this.modal.querySelector('#tr-main'),
    };

    this.el.modes.querySelectorAll('.mode-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.mode = btn.dataset.mode;
        this._syncModeChips();
        if (this.currentPuzzle) {
          this.answered = false;
          this.lastResult = null;
          this.lastAnswer = null;
          this._renderPuzzle();
        }
      });
    });

    this.el.toggleLayout.addEventListener('click', () => {
      this.columnView = !this.columnView;
      this._renderPuzzle();
    });
    this.el.close.addEventListener('click', () => this.close());
    this.el.tabPuzzles.addEventListener('click', () => this._switchTab('puzzles'));
    this.el.tabMistakes.addEventListener('click', () => this._switchTab('mistakes'));

    this.modal.querySelectorAll('[data-rand]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const stage = btn.dataset.rand;
        const orig = btn.textContent;
        btn.disabled = true;
        btn.textContent = '抽题中...';
        try {
          const puzzle = await generateRandomPuzzle({ stage });
          this._loadPuzzle(puzzle);
        } finally {
          btn.disabled = false;
          btn.textContent = orig;
        }
      });
    });

    this._syncModeChips();
  }

  _syncModeChips() {
    this.el.modes.querySelectorAll('.mode-chip').forEach((b) =>
      b.classList.toggle('active', b.dataset.mode === this.mode)
    );
  }

  open({ initialTab = 'puzzles', customPuzzle = null } = {}) {
    this.modal.classList.remove('hidden');
    this._updateTabBadges();
    this._switchTab(initialTab);
    if (customPuzzle) {
      this._loadPuzzle(customPuzzle);
    }
  }

  close() {
    this.modal.classList.add('hidden');
    if (this.onClose) this.onClose();
  }

  _updateTabBadges() {
    const pending = this.mistakeBook ? this.mistakeBook.pendingCount() : 0;
    const total = this.mistakeBook ? this.mistakeBook.items.length : 0;
    this.el.tabMistakes.textContent = `实战错题本 (${pending}/${total})`;
    this.el.stats.textContent = `本次答对 ${this.sessionCorrect}/${this.sessionTotal}`;
  }

  _switchTab(tab) {
    this.tab = tab;
    this.el.tabPuzzles.classList.toggle('active', tab === 'puzzles');
    this.el.tabMistakes.classList.toggle('active', tab === 'mistakes');
    this._renderSidebar();

    if (tab === 'puzzles') {
      const list = this._filteredPuzzles();
      if (list.length > 0 && (!this.currentPuzzle || !list.some((p) => p.puzzleId === this.currentPuzzle.puzzleId))) {
        this._loadPuzzle(list[0]);
      }
    } else {
      const items = this._filteredMistakes();
      if (items.length > 0) {
        this._loadPuzzle(puzzleFromMistake(items[0]));
      } else {
        this.currentPuzzle = null;
        this.currentContext = null;
        this._renderPuzzle();
      }
    }
  }

  _filteredPuzzles() {
    if (this.category === '全部') return this.curatedPuzzles;
    return this.curatedPuzzles.filter((p) => p.category === this.category);
  }

  _filteredMistakes() {
    if (!this.mistakeBook) return [];
    return this.onlyPending
      ? this.mistakeBook.items.filter((it) => !it.mastered)
      : this.mistakeBook.items;
  }

  _renderSidebar() {
    this._updateTabBadges();
    if (this.tab === 'puzzles') {
      this.el.filterBar.innerHTML = TRAINING_CATEGORIES.map(
        (cat) =>
          `<button class="cat-chip${cat === this.category ? ' active' : ''}" data-cat="${cat}">${cat}</button>`
      ).join('');
      this.el.filterBar.querySelectorAll('.cat-chip').forEach((btn) => {
        btn.addEventListener('click', () => {
          this.category = btn.dataset.cat;
          this._renderSidebar();
          const list = this._filteredPuzzles();
          if (list.length > 0) this._loadPuzzle(list[0]);
        });
      });

      const list = this._filteredPuzzles();
      this.el.list.innerHTML = list
        .map((p) => {
          const active = this.currentPuzzle && this.currentPuzzle.puzzleId === p.puzzleId ? ' active' : '';
          const solved = this.solvedIds.has(p.puzzleId) ? '✅ ' : '';
          return `<div class="tr-list-item${active}" data-pid="${p.puzzleId}">
            <div class="tr-item-tag">${p.difficulty} · ${p.category}</div>
            <div class="tr-item-title">${solved}${p.title}</div>
          </div>`;
        })
        .join('');
      this.el.list.querySelectorAll('.tr-list-item').forEach((el) => {
        el.addEventListener('click', () => {
          const p = list.find((item) => item.puzzleId === el.dataset.pid);
          if (p) this._loadPuzzle(p);
        });
      });
    } else {
      this.el.filterBar.innerHTML = `
        <label class="studio-check">
          <input id="tr-only-pending" type="checkbox" ${this.onlyPending ? 'checked' : ''} /> 只看待攻克
        </label>
        <button id="tr-clear-mastered" class="pill-btn" style="font-size:11px; padding:3px 7px;">清理已掌握</button>
      `;
      this.el.filterBar.querySelector('#tr-only-pending').addEventListener('change', (e) => {
        this.onlyPending = e.target.checked;
        this._renderSidebar();
      });
      this.el.filterBar.querySelector('#tr-clear-mastered').addEventListener('click', () => {
        if (this.mistakeBook) {
          this.mistakeBook.clearMastered();
          this._renderSidebar();
          if (this.onMistakeBookChange) this.onMistakeBookChange();
        }
      });

      const items = this._filteredMistakes();
      if (!items.length) {
        this.el.list.innerHTML =
          '<div style="padding:14px 8px; font-size:12px; color:var(--muted);">暂无待重练的实战错题！实战中出现较大偏离或在复盘中手动收藏的局面会自动出现在这里。</div>';
        return;
      }
      this.el.list.innerHTML = items
        .map((it) => {
          const active = this.currentPuzzle && this.currentPuzzle.puzzleId === it.id ? ' active' : '';
          const status = it.mastered ? '✅已掌握' : `待攻克(${it.attempts || 0}次)`;
          return `<div class="tr-list-item${active}" data-mid="${it.id}">
            <div class="tr-item-tag" style="display:flex; justify-content:space-between;">
              <span>${it.tag} · ${status}</span>
              <span class="tr-del-btn" data-del="${it.id}" title="删除">✕</span>
            </div>
            <div class="tr-item-title">${it.title}</div>
          </div>`;
        })
        .join('');

      this.el.list.querySelectorAll('.tr-list-item').forEach((el) => {
        el.addEventListener('click', (e) => {
          if (e.target.dataset.del) {
            e.stopPropagation();
            this.mistakeBook.delete(e.target.dataset.del);
            this._renderSidebar();
            if (this.onMistakeBookChange) this.onMistakeBookChange();
            return;
          }
          const it = items.find((x) => x.id === el.dataset.mid);
          if (it) this._loadPuzzle(puzzleFromMistake(it));
        });
      });
    }
  }

  _loadPuzzle(puzzle) {
    this.currentPuzzle = puzzle;
    this.mode = puzzle.defaultMode || '平衡';
    this._syncModeChips();
    this.currentContext = buildPuzzleContext(puzzle);
    this.answered = false;
    this.lastResult = null;
    this.lastAnswer = null;
    this.showTip = false;
    this._renderSidebar();
    this._renderPuzzle();
  }

  _submitAnswer(answer) {
    if (!this.currentPuzzle || this.answered) return;
    const res = evaluatePuzzleAnswer(this.currentPuzzle, answer, this.mode);
    this.answered = true;
    this.lastResult = res;
    this.lastAnswer = answer;
    this.sessionTotal += 1;
    if (res.correct) {
      this.sessionCorrect += 1;
      this.solvedIds.add(this.currentPuzzle.puzzleId);
      if (this.sound) this.sound.play('peng');
    } else if (this.sound) {
      this.sound.play('pass');
    }

    if (this.currentPuzzle.sourceMistakeId && this.mistakeBook) {
      this.mistakeBook.markAttempt(this.currentPuzzle.sourceMistakeId, res.correct);
      if (this.onMistakeBookChange) this.onMistakeBookChange();
    }
    this._renderSidebar();
    this._renderPuzzle();
  }

  _renderPuzzle() {
    if (!this.currentPuzzle || !this.currentContext) {
      this.el.main.innerHTML =
        '<div class="studio-empty">请选择一道题目，或点击上方「随机抽大局观 / 吃牌 / 残局」开始训练！</div>';
      return;
    }

    const puz = this.currentPuzzle;
    const { player, ps, coach, target } = this.currentContext;
    const kind = puz.snapshot.kind;

    const bestFaces =
      this.answered && kind === 'discard' ? coach.recommendedFaces(this.mode) : new Set();
    const chosenFace =
      this.answered && kind === 'discard' && this.lastAnswer ? faceKey(this.lastAnswer) : -1;

    const cols = this.columnView ? buildDefaultColumns(player.rawCards) : player.rawCards.map((c) => [c]);
    const clickable = kind === 'discard' && !this.answered;
    const handHtml = cols
      .map(
        (col) => `
        <div class="studio-col">
          ${col
            .map((c) => {
              const fk = faceKey(c);
              const classes = ['studio-tile'];
              if (c.isRed) classes.push('red');
              if (clickable) classes.push('clickable');
              if (bestFaces.has(fk)) classes.push('best');
              if (fk === chosenFace) classes.push(this.lastResult?.correct ? 'chosen-ok' : 'chosen-err');
              return `<button class="${classes.join(' ')}" data-v="${c.value}" data-u="${c.isUpper ? 1 : 0}" ${
                clickable ? '' : 'disabled'
              }>${c.char}</button>`;
            })
            .join('')}
        </div>`
      )
      .join('');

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

    const extras = extraVisibleCardsSummary(player, ps, target);
    const extraHtml = extras.length
      ? extras
          .map(
            (e) =>
              `<span class="extra-chip${e.remaining === 0 ? ' dead' : ''}">${e.card.char}×${e.extra}(剩${e.remaining})</span>`
          )
          .join('')
      : '<span style="font-size:11px; color:var(--muted);">无其他场上公开废牌</span>';

    const bannedFaces = Array.from(player.passedChi)
      .sort((a, b) => a - b)
      .map((idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1))
      .join('');

    // 作答控件（吃牌 / 爆牌）
    let actionArea = '';
    if (kind === 'discard') {
      actionArea = clickable
        ? '<div class="tr-hint-line">👆 直接点击上方手牌中的任意一张，作为你的出牌答案</div>'
        : '';
    } else if (kind === 'chi') {
      actionArea = `
        <div class="tr-action-row">
          ${coach.options
            .map((opt, idx) => {
              let extraCls = '';
              if (this.answered) {
                if (opt === this.lastAnswer) extraCls = this.lastResult.correct ? ' jade' : ' danger';
                else if (opt === coach.recommendation(this.mode)) extraCls = ' accent';
              }
              return `<button class="pill-btn tr-choice-btn${extraCls}" data-chi="${idx}" ${
                this.answered ? 'disabled' : ''
              }><b>${opt.title}</b><br/><span style="font-size:11px; opacity:0.9;">${opt.description}${
                opt.plan !== null && opt.addedXi > 0 ? ` (+${opt.addedXi}息)` : ''
              }</span></button>`;
            })
            .join('')}
        </div>`;
    } else if (kind === 'baopai') {
      actionArea = `
        <div class="tr-action-row">
          <button class="pill-btn accent" data-bao="1" ${this.answered ? 'disabled' : ''}>爆牌（档位 +1，锁死吃碰）</button>
          <button class="pill-btn" data-bao="0" ${this.answered ? 'disabled' : ''}>不爆牌（保留调整空间）</button>
        </div>`;
    }

    // 结果反馈区
    let resultHtml = '';
    if (this.answered && this.lastResult) {
      const r = this.lastResult;
      const canContinue = kind !== 'baopai';
      resultHtml = `
        <div class="studio-status-banner ${r.correct ? 'ok' : 'err'}" style="margin-top:10px;">
          <span>${r.headline}</span>
          <div style="display:flex; gap:6px;">
            <button id="tr-retry" class="pill-btn" style="font-size:11px;">重做本题</button>
            ${
              canContinue
                ? `<button id="tr-advance" class="pill-btn accent" style="font-size:11px;">继续往后推演 →</button>`
                : ''
            }
          </div>
        </div>
        <div class="studio-proverb" style="margin-top:8px;">
          <div class="proverb-motto">💡 【${r.proverb.tag}】${r.proverb.motto}</div>
          <div class="proverb-note">${r.proverb.note}</div>
        </div>
        <div class="coach-box" style="margin-top:8px;">
          <pre class="coach-detail-pre">${r.explanation}</pre>
        </div>
        <details style="margin-top:6px;">
          <summary style="cursor:pointer; font-size:12px; color:var(--teal); font-weight:700;">展开完整待牌与拆牌明细</summary>
          <pre class="coach-detail-pre" style="margin-top:6px;">${r.fullAnalysis}</pre>
        </details>
      `;
    }

    this.el.main.innerHTML = `
      <div class="tr-puzzle-head">
        <div>
          <div class="tr-puzzle-title">${puz.title}</div>
          <div class="tr-puzzle-prompt">${puz.prompt}</div>
        </div>
        <button id="tr-btn-tip" class="pill-btn" style="flex-shrink:0; font-size:11px;">${
          this.showTip ? '隐藏提示' : '查看提示'
        }</button>
      </div>
      ${this.showTip ? `<div class="tr-tip-box">${puz.tip}</div>` : ''}

      <div class="studio-board" style="margin-top:8px;">
        <div class="studio-board-meta">
          <span>手牌 ${player.rawCards.length} 张 · 底牌剩 ${ps.bottomCount} 张 · 死息 ${player.calculateDeadXi()} · 暗坎 ${player.calculateHandKanXi()} · 红字 ${player.countRedAll()}</span>
          ${target ? `<span class="target-pill">目标牌：<b>${target.char}</b></span>` : ''}
          ${bannedFaces ? `<span class="stat-banned">禁吃：${bannedFaces}</span>` : ''}
        </div>
        <div class="studio-hand">${handHtml}</div>
        <div class="studio-section-label">明牌副露</div>
        <div class="group-list" style="margin:4px 0 8px;">${pubHtml}</div>
        <div class="studio-section-label">场上其他公开牌</div>
        <div class="extra-list">${extraHtml}</div>
      </div>

      ${actionArea}
      ${resultHtml}
    `;

    // 绑定事件
    this.el.main.querySelector('#tr-btn-tip').addEventListener('click', () => {
      this.showTip = !this.showTip;
      this._renderPuzzle();
    });

    if (clickable) {
      this.el.main.querySelectorAll('.studio-tile.clickable').forEach((btn) => {
        btn.addEventListener('click', () => {
          const v = Number(btn.dataset.v);
          const u = btn.dataset.u === '1';
          const card = player.rawCards.find((c) => c.value === v && c.isUpper === u);
          if (card) this._submitAnswer(card);
        });
      });
    }

    this.el.main.querySelectorAll('[data-chi]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const opt = coach.options[Number(btn.dataset.chi)];
        if (opt) this._submitAnswer(opt);
      });
    });

    this.el.main.querySelectorAll('[data-bao]').forEach((btn) => {
      btn.addEventListener('click', () => {
        this._submitAnswer(btn.dataset.bao === '1');
      });
    });

    const retryBtn = this.el.main.querySelector('#tr-retry');
    if (retryBtn) {
      retryBtn.addEventListener('click', () => {
        this.answered = false;
        this.lastResult = null;
        this.lastAnswer = null;
        this._renderPuzzle();
      });
    }

    const advBtn = this.el.main.querySelector('#tr-advance');
    if (advBtn) {
      advBtn.addEventListener('click', () => {
        const nextStep = advancePuzzleStep(this.currentPuzzle, this.lastAnswer, this.mode);
        if (nextStep) {
          this._loadPuzzle(nextStep);
        } else {
          advBtn.textContent = '本局已推演至终局';
          advBtn.disabled = true;
        }
      });
    }
  }
}
