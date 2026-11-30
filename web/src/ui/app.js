// ==========================================
// 泸州大贰 - 网页/PWA 主控制器（触控 + 多性格AI + 记牌器 + 复盘仪 + 训练室）
// ==========================================

import { charOfFace, compareTuples } from '../core/card.js';
import { AI_PERSONALITIES } from '../core/ai.js';
import { BaopaiCoach, ChiCoach, DiscardCoach, faceKey } from '../core/coach.js';
import { computeCardCounterState } from '../core/counter.js';
import { GameAborted, GameCore, assignAiPersonalities } from '../core/game_core.js';
import { MistakeBook, snapshotFromPlayer } from '../core/training.js';
import { CardCounterPanel } from './counter_panel.js';
import { ReviewStudio } from './review_studio.js';
import { SoundEngine } from './sound.js';
import { COLORS, TableRenderer, buildDefaultColumns } from './table_renderer.js';
import { TrainingStudio } from './training_studio.js';

const STORAGE_KEY = 'luzhou_daer_cfg_v2';

const DEFAULT_CFG = {
  totalRounds: 3,
  humanId: 1,
  aiStrategy: 'counting',
  aiPersonality: 'random',
  speed: 1,
  coachEnabled: true,
  soundEnabled: true,
};

const PERSONA_DESCS = {
  random: '两位 AI 随机分配不同牌风（如快胡 + 大牌），最贴近真实牌桌',
  ...Object.fromEntries(
    Object.values(AI_PERSONALITIES).map((p) => [p.key, `${p.name}：${p.description}`])
  ),
};

function loadConfig() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY) || localStorage.getItem('luzhou_daer_cfg_v1');
    if (raw) return { ...DEFAULT_CFG, ...JSON.parse(raw) };
  } catch {
    // ignore
  }
  return { ...DEFAULT_CFG };
}

function saveConfig(cfg) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(cfg));
  } catch {
    // ignore
  }
}

class WebGameUI {
  constructor() {
    this.cfg = loadConfig();
    this.sound = new SoundEngine(this.cfg.soundEnabled);
    this.mistakeBook = new MistakeBook();
    this.canvas = document.getElementById('table-canvas');
    this.renderer = new TableRenderer(this.canvas);

    this.game = null;
    this.gameStarted = false;
    this._abortToken = 0;
    this._pendingResolve = null;
    this._pendingReject = null;
    this._pauseTimer = null;
    this._pauseReject = null;

    // 牌桌交互状态
    this.waiting = false;
    this.discardMode = false;
    this.currentButtons = [];
    this.selectedCardIdx = null;
    this.handCards = [];
    this.columns = [];
    this.columnsInitialized = false;
    this.drag = null;

    this.activePlayerId = null;
    this.lastAction = null;
    this.lastDrawnCard = null;
    this.stamp = null;
    this.promptText = '点击“开始对战”发牌';
    this.showdownReport = null;

    // 教官与日志状态
    this.coachEnabled = this.cfg.coachEnabled;
    this.coachMode = '平衡';
    this.coachActive = false;
    this.coachFaces = new Set();
    this.discardCoach = null;
    this.chiCoach = null;
    this.baopaiCoach = null;
    this.coachReviews = [];
    this.logLines = [];

    this._cacheDom();
    this._registerServiceWorker();
    // 若浏览器仍缓存了旧版 index.html 导致新版按钮缺失，自动强制刷新一次拿到新版壳页
    if (!this.el.btnCounter || !this.el.btnTraining || !this.el.btnReview) {
      if (!sessionStorage.getItem('daer_shell_reloaded')) {
        sessionStorage.setItem('daer_shell_reloaded', '1');
        window.location.reload();
      }
      return;
    }
    sessionStorage.removeItem('daer_shell_reloaded');
    this._initModules();
    this._bindEvents();
    this._initSetupModal();

    this._initIdleGame();
    this.render();
  }

  _ensureMount(id, className, parent) {
    let node = document.getElementById(id);
    if (!node) {
      node = document.createElement('div');
      node.id = id;
      node.className = className;
      (parent || document.body).appendChild(node);
    }
    return node;
  }

  _cacheDom() {
    const tableWrap = document.getElementById('table-wrap') || document.body;
    this.el = {
      counterPanel: this._ensureMount('counter-panel', 'counter-panel hidden', tableWrap),
      chiOverlay: document.getElementById('chi-overlay'),
      chiStrip: document.getElementById('chi-strip'),
      showdownOverlay: document.getElementById('showdown-overlay'),
      btnShowdownDetail: document.getElementById('btn-showdown-detail'),
      btnShowdownReview: document.getElementById('btn-showdown-review'),
      btnShowdownNext: document.getElementById('btn-showdown-next'),
      badgePlayer: document.getElementById('badge-player'),
      statScore: document.getElementById('stat-score'),
      statHand: document.getElementById('stat-hand'),
      statReady: document.getElementById('stat-ready'),
      statBanned: document.getElementById('stat-banned'),
      btnSort: document.getElementById('btn-sort'),
      btnUnstack: document.getElementById('btn-unstack'),
      btnCounter: document.getElementById('btn-counter'),
      btnReview: document.getElementById('btn-review'),
      btnTraining: document.getElementById('btn-training'),
      btnCoach: document.getElementById('btn-coach'),
      btnLog: document.getElementById('btn-log'),
      btnSound: document.getElementById('btn-sound'),
      btnFullscreen: document.getElementById('btn-fullscreen'),
      btnSetup: document.getElementById('btn-setup'),
      drawerCoach: document.getElementById('drawer-coach'),
      btnOpenVisualReview: document.getElementById('btn-open-visual-review'),
      btnCloseCoach: document.getElementById('btn-close-coach'),
      chkCoachHighlight: document.getElementById('chk-coach-highlight'),
      coachTitle: document.getElementById('coach-title'),
      coachDetail: document.getElementById('coach-detail'),
      coachFullDetails: document.getElementById('coach-full-details'),
      coachReviewCount: document.getElementById('coach-review-count'),
      coachReviews: document.getElementById('coach-reviews'),
      drawerLog: document.getElementById('drawer-log'),
      btnCloseLog: document.getElementById('btn-close-log'),
      logContent: document.getElementById('log-content'),
      modalSetup: document.getElementById('modal-setup'),
      setupPersonaDesc: document.getElementById('setup-persona-desc'),
      setupCoach: document.getElementById('setup-coach'),
      setupSound: document.getElementById('setup-sound'),
      btnSetupTraining: document.getElementById('btn-setup-training'),
      btnSetupCancel: document.getElementById('btn-setup-cancel'),
      btnSetupStart: document.getElementById('btn-setup-start'),
      modalSummary: document.getElementById('modal-summary'),
      summaryTitle: document.getElementById('summary-title'),
      summaryBody: document.getElementById('summary-body'),
      summaryFooter: document.getElementById('summary-footer'),
      btnSummaryClose: document.getElementById('btn-summary-close'),
      modalReview: this._ensureMount('modal-review', 'modal-backdrop hidden', document.body),
      modalTraining: this._ensureMount('modal-training', 'modal-backdrop hidden', document.body),
      btnEnterLandscape: document.getElementById('btn-enter-landscape'),
      btnSkipPortrait: document.getElementById('btn-skip-portrait'),
      updateToast: document.getElementById('update-toast'),
    };
  }

  _initModules() {
    this.counterPanel = new CardCounterPanel(this.el.counterPanel, {
      onClose: () => this._updateToolbarState(),
    });
    this.trainingStudio = new TrainingStudio(this.el.modalTraining, {
      mistakeBook: this.mistakeBook,
      sound: this.sound,
      onMistakeBookChange: () => this._updateToolbarState(),
      onClose: () => this._updateToolbarState(),
    });
    this.reviewStudio = new ReviewStudio(this.el.modalReview, {
      mistakeBook: this.mistakeBook,
      onReplayStep: (puzzle) => {
        this.trainingStudio.open({ initialTab: 'puzzles', customPuzzle: puzzle });
      },
      onBookmarkChange: () => this._updateToolbarState(),
      onClose: () => this._updateToolbarState(),
    });
  }

  get humanIndex() {
    const idx = this.game.players.findIndex((p) => p.isHuman);
    return idx >= 0 ? idx : 0;
  }

  get humanPlayer() {
    return this.game.players[this.humanIndex];
  }

  get rightPlayer() {
    return this.game.players[(this.humanIndex + 1) % 3];
  }

  get leftPlayer() {
    return this.game.players[(this.humanIndex + 2) % 3];
  }

  _initIdleGame() {
    this.game = new GameCore({
      humanId: this.cfg.humanId,
      totalRounds: this.cfg.totalRounds,
      ui: this,
      aiPersonalities: assignAiPersonalities(this.cfg.humanId, this.cfg.aiPersonality),
    });
  }

  // ================= 事件绑定 =================
  _bindEvents() {
    window.addEventListener('resize', () => this.render());
    window.addEventListener('orientationchange', () => setTimeout(() => this.render(), 120));

    const unlockOnce = () => {
      this.sound.unlock();
      window.removeEventListener('pointerdown', unlockOnce);
    };
    window.addEventListener('pointerdown', unlockOnce, { passive: true });

    this.canvas.addEventListener('pointerdown', (e) => this._onPointerDown(e));
    this.canvas.addEventListener('pointermove', (e) => this._onPointerMove(e));
    this.canvas.addEventListener('pointerup', (e) => this._onPointerUp(e));
    this.canvas.addEventListener('pointercancel', () => this._onPointerCancel());
    this.canvas.addEventListener('dblclick', (e) => this._onDoubleClick(e));

    this.el.btnSort.addEventListener('click', () => this.autoSortHand());
    this.el.btnUnstack.addEventListener('click', () => this.unstackHand());
    this.el.btnCounter.addEventListener('click', () => this._toggleCardCounter());
    this.el.btnReview.addEventListener('click', () => this._openReviewStudio());
    this.el.btnOpenVisualReview.addEventListener('click', () => {
      this._closeDrawers();
      this._openReviewStudio();
    });
    this.el.btnTraining.addEventListener('click', () => {
      const tab = this.mistakeBook.pendingCount() > 0 ? 'mistakes' : 'puzzles';
      this.trainingStudio.open({ initialTab: tab });
    });
    this.el.btnCoach.addEventListener('click', () => this._toggleDrawer('coach'));
    this.el.btnCloseCoach.addEventListener('click', () => this._closeDrawers());
    this.el.btnLog.addEventListener('click', () => this._toggleDrawer('log'));
    this.el.btnCloseLog.addEventListener('click', () => this._closeDrawers());
    this.el.btnSound.addEventListener('click', () => this._toggleSound());
    this.el.btnFullscreen.addEventListener('click', () => this._toggleFullscreenLandscape());
    this.el.btnSetup.addEventListener('click', () => this._openSetupModal(true));

    document.querySelectorAll('#drawer-coach .mode-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.coachMode = btn.dataset.mode;
        document.querySelectorAll('#drawer-coach .mode-chip').forEach((b) =>
          b.classList.toggle('active', b.dataset.mode === this.coachMode)
        );
        this._refreshCoachViews();
      });
    });

    this.el.chkCoachHighlight.checked = this.coachEnabled;
    this.el.chkCoachHighlight.addEventListener('change', () => {
      this.coachEnabled = this.el.chkCoachHighlight.checked;
      this.cfg.coachEnabled = this.coachEnabled;
      saveConfig(this.cfg);
      this._updateToolbarState();
      this._refreshCoachViews();
      this.render();
    });

    this.el.btnEnterLandscape.addEventListener('click', async () => {
      await this._toggleFullscreenLandscape(true);
    });
    this.el.btnSkipPortrait.addEventListener('click', () => {
      document.body.classList.add('allow-portrait');
      this.render();
    });

    this.el.btnSummaryClose.addEventListener('click', () => {
      this.el.modalSummary.classList.add('hidden');
    });

    window.addEventListener('keydown', (e) => {
      if (
        !this.el.modalSetup.classList.contains('hidden') ||
        !this.el.modalReview.classList.contains('hidden') ||
        !this.el.modalTraining.classList.contains('hidden')
      ) {
        return;
      }
      if (e.key === 'Enter' || e.key === ' ') {
        if (!this.waiting) return;
        if (this.discardMode && this.selectedCardIdx !== null) {
          const card = this.handCards[this.selectedCardIdx];
          if (card) this._confirmDiscard(card);
        } else if (this.currentButtons.includes('hu')) {
          this._resolveWait(['hu', null]);
        } else if (this.currentButtons.includes('baopai')) {
          this._resolveWait(['baopai', null]);
        }
      } else if (e.key === 'Escape') {
        if (!this.el.modalSummary.classList.contains('hidden')) {
          this.el.modalSummary.classList.add('hidden');
          return;
        }
        if (this.discardMode && this.selectedCardIdx !== null) {
          this.selectedCardIdx = null;
          this.render();
        } else if (this.currentButtons.includes('pass')) {
          this._resolveWait(['pass', null]);
        } else if (this.chiCoach) {
          this._resolveWait(this.chiCoach.options[0]);
        }
      }
    });

    this._updateToolbarState();
  }

  _initSetupModal() {
    const syncOptionButtons = () => {
      const map = {
        totalRounds: String(this.cfg.totalRounds),
        humanId: String(this.cfg.humanId),
        aiStrategy: String(this.cfg.aiStrategy),
        aiPersonality: String(this.cfg.aiPersonality || 'random'),
        speed: String(Number(this.cfg.speed)),
      };
      document.querySelectorAll('.setting-options[data-group]').forEach((group) => {
        const key = group.dataset.group;
        group.querySelectorAll('.opt-btn').forEach((btn) => {
          const match =
            key === 'speed'
              ? Number(btn.dataset.val) === Number(this.cfg.speed)
              : btn.dataset.val === map[key];
          btn.classList.toggle('selected', match);
        });
      });
      this.el.setupPersonaDesc.textContent =
        PERSONA_DESCS[this.cfg.aiPersonality] || PERSONA_DESCS.random;
      this.el.setupCoach.checked = this.cfg.coachEnabled;
      this.el.setupSound.checked = this.cfg.soundEnabled;
    };

    document.querySelectorAll('.setting-options[data-group]').forEach((group) => {
      const key = group.dataset.group;
      group.querySelectorAll('.opt-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          const v = btn.dataset.val;
          if (key === 'totalRounds' || key === 'humanId') this.cfg[key] = Number(v);
          else if (key === 'speed') this.cfg[key] = parseFloat(v);
          else this.cfg[key] = v;
          syncOptionButtons();
        });
      });
    });

    syncOptionButtons();

    this.el.btnSetupTraining.addEventListener('click', () => {
      this.el.modalSetup.classList.add('hidden');
      this.trainingStudio.open({
        initialTab: this.mistakeBook.pendingCount() > 0 ? 'mistakes' : 'puzzles',
      });
    });

    this.el.btnSetupCancel.addEventListener('click', () => {
      this.el.modalSetup.classList.add('hidden');
    });

    this.el.btnSetupStart.addEventListener('click', () => {
      this.cfg.coachEnabled = this.el.setupCoach.checked;
      this.cfg.soundEnabled = this.el.setupSound.checked;
      saveConfig(this.cfg);
      this.coachEnabled = this.cfg.coachEnabled;
      this.el.chkCoachHighlight.checked = this.coachEnabled;
      this.sound.enabled = this.cfg.soundEnabled;
      this.sound.unlock();
      this._updateToolbarState();
      this.el.modalSetup.classList.add('hidden');
      this.startMatch();
    });
  }

  _openSetupModal(allowCancel = false) {
    this.el.btnSetupCancel.classList.toggle('hidden', !allowCancel || !this.gameStarted);
    this.el.modalSetup.classList.remove('hidden');
  }

  _toggleCardCounter() {
    this.counterPanel.toggle();
    if (this.counterPanel.visible) {
      this._syncCardCounter();
    }
    this._updateToolbarState();
  }

  _syncCardCounter() {
    if (!this.counterPanel.visible || !this.game) return;
    const activeCard =
      this.lastAction &&
      (this.lastAction.action === 'draw' || this.lastAction.action === 'discard')
        ? this.lastAction.card
        : null;
    const state = computeCardCounterState(this.game, this.humanPlayer, activeCard);
    this.counterPanel.update(state);
  }

  _openReviewStudio() {
    this.reviewStudio.open(this.coachReviews, this.coachMode);
  }

  async _toggleFullscreenLandscape(forceEnter = false) {
    try {
      if (!document.fullscreenElement || forceEnter) {
        if (document.documentElement.requestFullscreen) {
          await document.documentElement.requestFullscreen();
        }
        if (screen.orientation && screen.orientation.lock) {
          await screen.orientation.lock('landscape').catch(() => {});
        }
      } else if (document.exitFullscreen) {
        await document.exitFullscreen();
      }
    } catch {
      // ignore
    }
    this.render();
  }

  _toggleDrawer(which) {
    const isCoach = which === 'coach';
    const target = isCoach ? this.el.drawerCoach : this.el.drawerLog;
    const other = isCoach ? this.el.drawerLog : this.el.drawerCoach;
    other.classList.add('hidden');
    target.classList.toggle('hidden');
    this._updateToolbarState();
    if (!target.classList.contains('hidden') && !isCoach) {
      this.el.logContent.parentElement.scrollTop = this.el.logContent.parentElement.scrollHeight;
    }
  }

  _closeDrawers() {
    this.el.drawerCoach.classList.add('hidden');
    this.el.drawerLog.classList.add('hidden');
    this._updateToolbarState();
  }

  _toggleSound() {
    this.sound.enabled = !this.sound.enabled;
    this.cfg.soundEnabled = this.sound.enabled;
    saveConfig(this.cfg);
    if (this.sound.enabled) {
      this.sound.unlock();
      this.sound.play('select');
    }
    this._updateToolbarState();
  }

  _updateToolbarState() {
    const coachOpen = !this.el.drawerCoach.classList.contains('hidden');
    const logOpen = !this.el.drawerLog.classList.contains('hidden');
    const counterOpen = this.counterPanel.visible;

    this.el.btnCoach.classList.toggle('active', coachOpen || this.coachEnabled);
    this.el.btnCoach.textContent = coachOpen ? '教官(开)' : 'AI 教官';
    this.el.btnLog.classList.toggle('active', logOpen);
    this.el.btnCounter.classList.toggle('active', counterOpen);
    this.el.btnCounter.textContent = counterOpen ? '记牌器(开)' : '记牌器';
    this.el.btnSound.textContent = this.sound.enabled ? '音效:开' : '音效:关';

    const totalSteps = this.coachReviews.length;
    const errSteps = this.coachReviews.filter((r) => !r.correct).length;
    if (errSteps > 0) {
      this.el.btnReview.textContent = `复盘(❗${errSteps})`;
      this.el.btnReview.style.color = '#ff9b8f';
    } else if (totalSteps > 0) {
      this.el.btnReview.textContent = `复盘(${totalSteps})`;
      this.el.btnReview.style.color = 'var(--teal)';
    } else {
      this.el.btnReview.textContent = '本局复盘';
      this.el.btnReview.style.color = 'var(--teal)';
    }

    const pending = this.mistakeBook.pendingCount();
    this.el.btnTraining.textContent = pending > 0 ? `残局/错题(${pending})` : '残局/错题';
  }

  // ================= 比赛启动与中止 =================
  _abortRunningGame() {
    this._abortToken++;
    if (this._pauseTimer !== null) {
      clearTimeout(this._pauseTimer);
      this._pauseTimer = null;
    }
    if (this._pauseReject) {
      const rej = this._pauseReject;
      this._pauseReject = null;
      rej(new GameAborted());
    }
    if (this._pendingReject) {
      const rej = this._pendingReject;
      this._pendingReject = null;
      this._pendingResolve = null;
      rej(new GameAborted());
    }
    this.waiting = false;
    this.discardMode = false;
    this.currentButtons = [];
    this.el.chiOverlay.classList.add('hidden');
    this.el.showdownOverlay.classList.add('hidden');
    this.el.modalSummary.classList.add('hidden');
  }

  async startMatch() {
    this._abortRunningGame();
    const myToken = this._abortToken;
    this.gameStarted = true;

    const aiStrategies = {};
    for (const seat of [1, 2, 3]) {
      if (seat !== this.cfg.humanId) aiStrategies[seat] = this.cfg.aiStrategy;
    }
    const aiPersonalities = assignAiPersonalities(
      this.cfg.humanId,
      this.cfg.aiPersonality || 'random'
    );
    this.game = new GameCore({
      humanId: this.cfg.humanId,
      totalRounds: this.cfg.totalRounds,
      ui: this,
      aiStrategies,
      aiPersonalities,
    });
    this.game._logHandler = (msg) => this.appendLog(msg);

    this.logLines = [];
    this.el.logContent.textContent = '';
    this._resetCoach();
    this.columns = [];
    this.columnsInitialized = false;
    this.activePlayerId = null;
    this.lastAction = null;
    this.lastDrawnCard = null;
    this.showdownReport = null;
    this.stamp = null;
    this.promptText = '准备发牌...';
    this.render();

    try {
      await this.game.run();
      if (myToken !== this._abortToken) return;
      this._showFinalMatchSummary();
    } catch (err) {
      if (err instanceof GameAborted) return;
      console.error(err);
      this.appendLog(`❌ 发生异常: ${err.message}`);
    }
  }

  // ================= 手牌列管理 =================
  _syncColumns() {
    const hand = [...this.humanPlayer.rawCards];
    this.handCards = hand;
    if (hand.length === 0) {
      this.columns = [];
      this.columnsInitialized = false;
      return;
    }
    if (!this.columnsInitialized || this.columns.length === 0) {
      this.columns = buildDefaultColumns(hand);
      this.columnsInitialized = true;
      return;
    }
    const handSet = new Set(hand);
    const cleaned = [];
    const present = new Set();
    for (const col of this.columns) {
      const valid = col.filter((c) => handSet.has(c));
      if (valid.length > 0) {
        cleaned.push(valid);
        for (const c of valid) present.add(c);
      }
    }
    for (const card of hand) {
      if (!present.has(card)) {
        let placed = false;
        for (const col of cleaned) {
          if (col.length < 4 && col[0].value === card.value && col[0].isUpper === card.isUpper) {
            col.unshift(card);
            placed = true;
            break;
          }
        }
        if (!placed) cleaned.push([card]);
        present.add(card);
      }
    }
    this.columns = cleaned;
  }

  autoSortHand() {
    this.humanPlayer.sortHand();
    this.selectedCardIdx = null;
    this.columns = buildDefaultColumns(this.humanPlayer.rawCards);
    this.columnsInitialized = true;
    this.sound.play('select');
    this.render();
  }

  unstackHand() {
    this.selectedCardIdx = null;
    this.columns = this.humanPlayer.rawCards.map((c) => [c]);
    this.columnsInitialized = true;
    this.sound.play('select');
    this.render();
  }

  _moveCardInColumns(card, targetCol, dropX) {
    const srcIdx = this.columns.findIndex((col) => col.includes(card));
    if (srcIdx === -1) return;

    if (targetCol !== null && targetCol >= 0 && targetCol < this.columns.length) {
      if (targetCol === srcIdx) return;
      const dest = this.columns[targetCol];
      if (dest.length >= 4) {
        this.appendLog('⚠️ 一列最多叠 4 张牌');
        return;
      }
      this.columns[srcIdx].splice(this.columns[srcIdx].indexOf(card), 1);
      dest.unshift(card);
      if (this.columns[srcIdx].length === 0) this.columns.splice(srcIdx, 1);
      return;
    }

    if (this.columns[srcIdx].length === 1) {
      const [col] = this.columns.splice(srcIdx, 1);
      if (dropX < this.renderer.handRect[0]) this.columns.unshift(col);
      else this.columns.push(col);
      return;
    }

    this.columns[srcIdx].splice(this.columns[srcIdx].indexOf(card), 1);
    if (dropX < this.renderer.handRect[0]) this.columns.unshift([card]);
    else this.columns.push([card]);
  }

  _expandColumn(colIdx) {
    if (colIdx >= 0 && colIdx < this.columns.length && this.columns[colIdx].length > 1) {
      const [cards] = this.columns.splice(colIdx, 1);
      cards.forEach((card, offset) => {
        this.columns.splice(colIdx + offset, 0, [card]);
      });
      this.selectedCardIdx = null;
      this.render();
    }
  }

  // ================= 触控与鼠标交互 =================
  _onPointerDown(e) {
    if (e.button && e.button !== 0) return;
    this.sound.unlock();
    const pt = this.renderer.clientToVirtual(e.clientX, e.clientY);

    const actionBox = this.renderer.findActionAt(pt.x, pt.y);
    if (actionBox) {
      if (actionBox.id === 'discard') {
        this._confirmDiscard(actionBox.payload);
      } else {
        this._resolveWait([actionBox.id, null]);
      }
      return;
    }

    const hit = this.renderer.findCardAt(pt.x, pt.y);
    if (!hit) {
      if (this.selectedCardIdx !== null) {
        this.selectedCardIdx = null;
        this.render();
      }
      return;
    }

    this.canvas.setPointerCapture(e.pointerId);
    this.drag = {
      pointerId: e.pointerId,
      idx: hit.idx,
      colIdx: hit.colIdx,
      startX: e.clientX,
      startY: e.clientY,
      cx: pt.x,
      cy: pt.y,
      started: false,
    };
  }

  _onPointerMove(e) {
    if (!this.drag || e.pointerId !== this.drag.pointerId) return;
    const dx = e.clientX - this.drag.startX;
    const dy = e.clientY - this.drag.startY;
    if (!this.drag.started && Math.hypot(dx, dy) < 8) return;
    this.drag.started = true;
    const pt = this.renderer.clientToVirtual(e.clientX, e.clientY);
    this.drag.cx = pt.x;
    this.drag.cy = pt.y;
    this.render();
  }

  _onPointerUp(e) {
    if (!this.drag || e.pointerId !== this.drag.pointerId) return;
    const drag = this.drag;
    this.drag = null;
    try {
      this.canvas.releasePointerCapture(e.pointerId);
    } catch {
      // ignore
    }

    if (drag.idx >= this.handCards.length) {
      this.render();
      return;
    }
    const card = this.handCards[drag.idx];
    const pt = this.renderer.clientToVirtual(e.clientX, e.clientY);

    if (drag.started) {
      if (this.discardMode && pt.y < this.renderer.handTopY - 34) {
        this._confirmDiscard(card);
        return;
      }
      const targetCol = this.renderer.findColAt(pt.x, pt.y);
      this._moveCardInColumns(card, targetCol, pt.x);
      this.render();
      return;
    }

    if (this.discardMode) {
      if (this.selectedCardIdx === drag.idx) {
        this._confirmDiscard(card);
      } else {
        this.selectedCardIdx = drag.idx;
        this.sound.play('select');
        this.promptText = `已选中「${card.char}」· 再点一次、点右侧“出”或上滑即可打出`;
        this.render();
      }
    } else {
      this.selectedCardIdx = this.selectedCardIdx === drag.idx ? null : drag.idx;
      if (this.selectedCardIdx !== null) this.sound.play('select');
      this.render();
    }
  }

  _onPointerCancel() {
    if (this.drag) {
      this.drag = null;
      this.render();
    }
  }

  _onDoubleClick(e) {
    if (this.discardMode) return;
    const pt = this.renderer.clientToVirtual(e.clientX, e.clientY);
    const hit = this.renderer.findCardAt(pt.x, pt.y);
    if (hit) this._expandColumn(hit.colIdx);
  }

  _confirmDiscard(card) {
    this.drag = null;
    this._resolveWait(['discard', card]);
  }

  // ================= GameCore UI 接口实现 =================
  pause(seconds) {
    const ms = Math.max(0, Math.round(seconds * 1000 * this.cfg.speed));
    if (ms === 0) return Promise.resolve();
    return new Promise((resolve, reject) => {
      this._pauseReject = reject;
      this._pauseTimer = setTimeout(() => {
        this._pauseTimer = null;
        this._pauseReject = null;
        resolve();
      }, ms);
    });
  }

  _waitForResult(prompt, buttons = []) {
    this.waiting = true;
    this.currentButtons = [...buttons];
    this.promptText = prompt;
    this.appendLog(`▶ ${prompt}`);
    this.render();

    return new Promise((resolve, reject) => {
      this._pendingResolve = (val) => {
        this.waiting = false;
        this.currentButtons = [];
        this._pendingResolve = null;
        this._pendingReject = null;
        this.render();
        resolve(val);
      };
      this._pendingReject = reject;
    });
  }

  _resolveWait(val) {
    if (this.waiting && this._pendingResolve) {
      this._pendingResolve(val);
    }
  }

  _playerSide(playerId) {
    if (playerId === this.leftPlayer.playerId) return 'left';
    if (playerId === this.rightPlayer.playerId) return 'right';
    return 'bottom';
  }

  async showGameEvent(action, player = null, card = null) {
    if (action === 'discard_done') {
      this.render();
      return;
    }

    if (action === 'new_round') {
      this._resetCoach();
      this.columns = [];
      this.columnsInitialized = false;
      this.activePlayerId = null;
      this.lastAction = null;
      this.lastDrawnCard = null;
      this.showdownReport = null;
      this.stamp = null;
      this.selectedCardIdx = null;
      this.promptText = `第 ${this.game.roundNo} 局开始 · 正在发牌`;
      this.el.showdownOverlay.classList.add('hidden');
      this.render();
      return;
    }

    this.sound.play(action);
    const names = {
      draw: '摸到',
      discard: '打出',
      chi: '吃牌',
      peng: '碰牌',
      zhao: '招牌',
      long: '隆牌',
      pass: '不吃',
      hu: '胡牌',
      baopai: '爆牌',
    };
    const stamps = {
      chi: ['吃', COLORS.jade],
      peng: ['碰', COLORS.gold],
      zhao: ['招', '#f7a436'],
      long: ['隆', '#ff9f43'],
      baopai: ['爆', COLORS.accent],
      hu: ['胡', '#ff5e4d'],
    };

    const isAutoDrop = action === 'discard' && card === this.lastDrawnCard;
    if (action === 'draw') this.lastDrawnCard = card;
    if (player) this.activePlayerId = player.playerId;
    this.lastAction = { action, playerId: player ? player.playerId : null, card };

    if (stamps[action] && player) {
      this.stamp = { text: stamps[action][0], color: stamps[action][1], side: this._playerSide(player.playerId) };
    } else {
      this.stamp = null;
    }

    const who = player
      ? player.isHuman
        ? '你'
        : `AI 玩家 ${player.playerId}[${this.game.getAiPersonality(player.playerId).badge}]`
      : '';
    let detail = names[action] || action;
    if (isAutoDrop && card) detail = `无可操作，自动丢出「${card.char}」`;
    else if (card) detail = `${detail}「${card.char}」`;
    this.promptText = `${who} · ${detail}`;
    this.render();

    if (player) {
      let waitSec = 0.7;
      if (!player.isHuman) waitSec = 0.85;
      else if (action === 'draw') waitSec = 0.95;
      else if (isAutoDrop) waitSec = 0.65;
      else if (action === 'discard') waitSec = 0.4;
      else waitSec = 0.55;
      await this.pause(waitSec);
    }
  }

  async askBaopai(player) {
    const publicState = this.game._aiPublicState(player);
    const snapshot = snapshotFromPlayer(player, publicState, { kind: 'baopai' });
    const coach = new BaopaiCoach(player, publicState);
    this.baopaiCoach = coach;
    this._refreshCoachViews();
    this.render();

    let result;
    try {
      result = await this._waitForResult(
        '开局已听牌！是否爆牌？（爆牌档位 +1，之后只能胡/招）',
        ['baopai', 'pass']
      );
    } finally {
      this.baopaiCoach = null;
    }
    const chose = result[0] === 'baopai';
    const rec = coach.recommendBaopai();
    const correct = chose === rec;
    const review =
      (chose ? '你选爆牌 · ' : '你选不爆牌 · ') +
      (correct ? '符合建议。' : rec ? '建议爆牌可提高档位。' : '不爆牌更稳妥。');
    this._addCoachReview({
      action: '开局爆牌',
      kind: 'baopai',
      label: chose ? '爆牌' : '不爆牌',
      chosen: chose,
      correct,
      review,
      coach,
      mode: this.coachMode,
      snapshot,
    });
    return chose;
  }

  async askHuSelf() {
    this.render();
    const res = await this._waitForResult('自摸胡牌！是否胡牌？', ['hu', 'pass']);
    return res[0] === 'hu';
  }

  async askHuOther(player, discarded) {
    this.lastAction = {
      action: 'discard',
      playerId: this.activePlayerId || player.playerId,
      card: discarded,
    };
    this.render();
    const res = await this._waitForResult(`可以接炮胡「${discarded.char}」！是否胡牌？`, [
      'hu',
      'pass',
    ]);
    return res[0] === 'hu';
  }

  async askChiPlan(player, target, chiPlans, source = '自摸') {
    this.lastAction = {
      action: source === '自摸' ? 'draw' : 'discard',
      playerId: source === '自摸' ? player.playerId : this.leftPlayer.playerId,
      card: target,
    };
    const publicState = this.game._aiPublicState(player, target);
    const snapshot = snapshotFromPlayer(player, publicState, {
      kind: 'chi',
      targetCard: target,
      source,
    });
    const coach = new ChiCoach(player, target, chiPlans, publicState);
    this.chiCoach = coach;
    this._renderChiOverlay();
    this._refreshCoachViews();

    let chosen;
    try {
      const origin = source === '自摸' ? '你摸到' : '上家亮出';
      chosen = await this._waitForResult(`${origin}「${target.char}」，请选择吃法或不吃`, []);
    } finally {
      this.chiCoach = null;
      this.el.chiOverlay.classList.add('hidden');
    }

    const best = coach.recommendation(this.coachMode);
    const correct = compareTuples(chosen.rating(this.coachMode), best.rating(this.coachMode)) === 0;
    const review = coach.review(chosen, this.coachMode);
    const mistake = this.mistakeBook.recordChiMistake(
      player,
      target,
      chiPlans,
      publicState,
      coach,
      chosen,
      this.coachMode,
      source
    );
    if (mistake) {
      this.appendLog(`📝 已自动收录实战错题：${mistake.title}`);
    }
    this._addCoachReview({
      action: '吃牌',
      kind: 'chi',
      label: chosen.title,
      chosen,
      correct,
      review,
      coach,
      mode: this.coachMode,
      snapshot,
    });
    return chosen.plan;
  }

  async askDiscard(player) {
    this.discardMode = true;
    this.selectedCardIdx = null;
    const publicState = this.game._aiPublicState(player);
    const snapshot = snapshotFromPlayer(player, publicState, { kind: 'discard' });
    this.discardCoach = new DiscardCoach(player, publicState);
    this.coachActive = true;
    this._refreshCoachViews();
    this.render();

    const result = await this._waitForResult('轮到你出牌：向上拖出牌面，或轻点两次打出', []);
    this.discardMode = false;
    this.coachActive = false;
    this.coachFaces = new Set();
    this.selectedCardIdx = null;

    if (result[0] === 'discard') {
      const card = result[1];
      const recFaces = this.discardCoach.recommendedFaces(this.coachMode);
      const correct = recFaces.has(faceKey(card));
      const review = this.discardCoach.review(card, this.coachMode);
      const mistake = this.mistakeBook.recordDiscardMistake(
        player,
        publicState,
        this.discardCoach,
        card,
        this.coachMode
      );
      if (mistake) {
        this.appendLog(`📝 已自动收录实战错题：${mistake.title}`);
      }
      this._addCoachReview({
        action: '出牌',
        kind: 'discard',
        label: `打 ${card.char}`,
        chosen: card,
        correct,
        review,
        coach: this.discardCoach,
        mode: this.coachMode,
        snapshot,
      });
      player.discardCard(card);
      this.render();
      return card;
    }
    return null;
  }

  async showRoundSummary(report) {
    this.showdownReport = report;
    const s = report.settlement;
    if (s) {
      this.promptText = `第 ${report.round} 局结束 · 玩家 ${s.winner} ${s.huType} · ${s.tier}档 ${s.xi}息 · 每家付 ${s.points} 点（已全员亮牌）`;
    } else {
      this.promptText = `第 ${report.round} 局流局 · 得分不变（已全员亮牌供核对）`;
    }
    this.render();

    const errSteps = this.coachReviews.filter((r) => !r.correct).length;
    this.el.btnShowdownReview.textContent =
      errSteps > 0
        ? `可视化复盘 (❗${errSteps})`
        : `可视化复盘 (${this.coachReviews.length})`;
    this.el.btnShowdownNext.textContent = report.isFinal ? '查看总成绩' : '开始下一局';
    this.el.showdownOverlay.classList.remove('hidden');
    this._positionOverlayAboveHand(this.el.showdownOverlay);

    return new Promise((resolve, reject) => {
      this._pendingReject = reject;
      const done = () => {
        this._pendingReject = null;
        this.el.showdownOverlay.classList.add('hidden');
        this.el.modalSummary.classList.add('hidden');
        this.showdownReport = null;
        resolve();
      };

      this.el.btnShowdownNext.onclick = done;
      this.el.btnShowdownReview.onclick = () => this._openReviewStudio();
      this.el.btnShowdownDetail.onclick = () => {
        this._openRoundSummaryModal(report, done);
      };
    });
  }

  // ================= 吃牌浮条 & 结算弹窗渲染 =================
  _positionOverlayAboveHand(el) {
    const cssHandTop = this.renderer.virtualYToCss(this.renderer.handTopY);
    const wrapH = this.canvas.getBoundingClientRect().height;
    const bottomOffset = Math.max(12, wrapH - cssHandTop + 10);
    el.style.bottom = `${Math.min(bottomOffset, wrapH - 96)}px`;
  }

  _renderChiOverlay() {
    if (!this.chiCoach) return;
    const best = this.chiCoach.recommendation(this.coachMode);
    this.el.chiStrip.innerHTML = '';

    for (const option of this.chiCoach.options) {
      const rec = this.coachEnabled && option === best;
      const card = document.createElement('div');
      card.className = 'chi-card' + (option.plan === null ? ' pass' : '') + (rec ? ' recommended' : '');

      const btn = document.createElement('div');
      btn.className = 'chi-card-btn';
      btn.textContent = option.title + (rec ? ' · 推荐' : '');

      const desc = document.createElement('div');
      desc.className = 'chi-card-desc';
      desc.textContent =
        option.description + (option.plan !== null && option.addedXi > 0 ? ` · +${option.addedXi}息` : '');

      card.append(btn, desc);
      if (this.coachEnabled) {
        const prev = document.createElement('div');
        prev.className = 'chi-card-preview';
        prev.textContent = option.summary(this.coachMode).replace(/\n/g, ' · ');
        card.append(prev);
      }

      card.addEventListener('click', () => {
        this.sound.play('select');
        this._resolveWait(option);
      });
      this.el.chiStrip.append(card);
    }

    this.el.chiOverlay.classList.remove('hidden');
    this.render();
    this._positionOverlayAboveHand(this.el.chiOverlay);
  }

  _openRoundSummaryModal(report, onProceed) {
    const s = report.settlement;
    this.el.summaryTitle.textContent = s
      ? `第 ${report.round}/${report.totalRounds} 局 · 玩家 ${s.winner} ${s.huType}`
      : `第 ${report.round}/${report.totalRounds} 局 · 流局`;

    let html = '';
    if (s) {
      const bonusHtml = s.bonuses.length
        ? `<div style="margin-top:6px; color:var(--gold); font-size:13px;">加档：${s.bonuses.join('、')}</div>`
        : '';
      html += `
        <div style="background:var(--panel); border-radius:9px; padding:10px 12px; margin-bottom:10px;">
          <div style="font-size:15px; font-weight:700; color:var(--gold);">
            ${s.tier} 档 · 总息 ${s.xi}（死息 ${s.deadXi} + 活息 ${s.liveXi}）· 红字 ${s.redCount}
          </div>
          <div style="margin-top:4px; font-size:13px;">
            两家各付 <b>${s.points}</b> 点，胡牌者共收 <b>+${s.points * 2}</b> 点
          </div>
          ${bonusHtml}
        </div>
        <div style="font-size:12px; color:var(--muted);">胡牌牌型分解：</div>
        <div class="group-list">
          ${s.groups
            .map(
              (g) => `
            <div class="meld-group">
              <div class="meld-group-title">${g.kind}${g.xi > 0 ? ` · ${g.xi}息` : ''}</div>
              <div class="meld-tiles">
                ${g.cards
                  .map(
                    (c) =>
                      `<span class="dom-tile${c.isRed ? ' red' : ''}${
                        s.winningCard && c === s.winningCard ? ' win' : ''
                      }">${c.char}</span>`
                  )
                  .join('')}
              </div>
            </div>`
            )
            .join('')}
        </div>
      `;
    } else {
      html += `<div style="padding:10px 0; color:var(--muted);">底牌摸完，无人胡牌，下局由玩家 ${report.nextDealer} 坐庄。</div>`;
    }

    html += `
      <table class="score-table">
        <thead><tr><th>玩家</th><th>本局</th><th>累计积分</th><th>胡牌次数</th></tr></thead>
        <tbody>
          ${report.scores
            .map((row) => {
              const cls = row.roundScore > 0 ? 'score-pos' : row.roundScore < 0 ? 'score-neg' : '';
              const delta = row.roundScore > 0 ? `+${row.roundScore}` : `${row.roundScore}`;
              const tag = row.isHuman
                ? '（你）'
                : row.personalityBadge
                ? ` [${row.personalityBadge}]`
                : '';
              return `<tr>
                <td>玩家 ${row.playerId}${tag}</td>
                <td class="${cls}">${delta}</td>
                <td><b>${row.totalScore}</b></td>
                <td>${row.winCount}</td>
              </tr>`;
            })
            .join('')}
        </tbody>
      </table>
    `;

    this.el.summaryBody.innerHTML = html;
    this.el.summaryFooter.innerHTML = `
      <button id="btn-open-coach-review" class="pill-btn">可视化局后复盘 (${this.coachReviews.length})</button>
      <button id="btn-modal-next" class="pill-btn jade">${report.isFinal ? '查看总成绩' : '开始下一局'}</button>
    `;
    document.getElementById('btn-open-coach-review').onclick = () => {
      this.el.modalSummary.classList.add('hidden');
      this._openReviewStudio();
    };
    document.getElementById('btn-modal-next').onclick = onProceed;

    this.el.btnSummaryClose.classList.remove('hidden');
    this.el.modalSummary.classList.remove('hidden');
  }

  _showFinalMatchSummary() {
    const ranked = [...this.game.players].sort((a, b) => b.totalScore - a.totalScore);
    const champ = ranked[0];
    this.el.summaryTitle.textContent = `🏆 比赛结束 · 冠军：玩家 ${champ.playerId}${champ.isHuman ? '（你）' : ''}`;
    this.el.summaryBody.innerHTML = `
      <div style="text-align:center; padding:8px 0 12px; color:var(--gold); font-size:15px; font-weight:700;">
        共完成 ${this.game.totalRounds} 局对战
      </div>
      <table class="score-table">
        <thead><tr><th>排名</th><th>玩家</th><th>总积分</th><th>胡牌次数</th></tr></thead>
        <tbody>
          ${ranked
            .map((p, i) => {
              const tag = p.isHuman ? '（你）' : ` [${this.game.getAiPersonality(p.playerId).badge}]`;
              return `<tr>
                <td>#${i + 1}</td>
                <td>玩家 ${p.playerId}${tag}</td>
                <td class="${p.totalScore > 0 ? 'score-pos' : p.totalScore < 0 ? 'score-neg' : ''}">${p.totalScore}</td>
                <td>${p.winCount}</td>
              </tr>`;
            })
            .join('')}
        </tbody>
      </table>
    `;
    this.el.summaryFooter.innerHTML = `
      <button id="btn-final-training" class="pill-btn" style="color:var(--gold);">残局/错题</button>
      <button id="btn-final-setup" class="pill-btn">修改设置</button>
      <button id="btn-final-again" class="pill-btn accent">再来一轮</button>
    `;
    document.getElementById('btn-final-training').onclick = () => {
      this.el.modalSummary.classList.add('hidden');
      this.trainingStudio.open({
        initialTab: this.mistakeBook.pendingCount() > 0 ? 'mistakes' : 'puzzles',
      });
    };
    document.getElementById('btn-final-setup').onclick = () => {
      this.el.modalSummary.classList.add('hidden');
      this._openSetupModal(false);
    };
    document.getElementById('btn-final-again').onclick = () => {
      this.el.modalSummary.classList.add('hidden');
      this.startMatch();
    };
    this.el.btnSummaryClose.classList.add('hidden');
    this.el.modalSummary.classList.remove('hidden');
  }

  // ================= AI 教官面板更新 =================
  _resetCoach() {
    this.discardCoach = null;
    this.chiCoach = null;
    this.baopaiCoach = null;
    this.coachActive = false;
    this.coachFaces = new Set();
    this.coachReviews = [];
    this.el.coachTitle.textContent = '轮到你吃牌、出牌或爆牌时，我会给出建议';
    this.el.coachDetail.textContent = '开启“标出推荐牌”后，建议打出的牌会用青色边框标出。';
    this.el.coachFullDetails.textContent = '等待操作...';
    this.el.coachReviewCount.textContent = '0';
    this.el.coachReviews.innerHTML = '<div style="font-size:12px; color:var(--muted);">本局尚无点评。</div>';
    this._updateToolbarState();
  }

  _refreshCoachViews() {
    if (this.baopaiCoach) {
      const [title, detail] = this.baopaiCoach.summary();
      this.el.coachTitle.textContent = title;
      this.el.coachDetail.textContent = detail;
      this.el.coachFullDetails.textContent = this.baopaiCoach.details();
    } else if (this.chiCoach) {
      const best = this.chiCoach.recommendation(this.coachMode);
      this.el.coachTitle.textContent = `建议${best.plan !== null ? '选' : ''}${best.title} · ${this.coachMode}`;
      this.el.coachDetail.textContent = best.summary(this.coachMode);
      this.el.coachFullDetails.textContent = this.chiCoach.details(this.coachMode);
      this._renderChiOverlay();
    } else if (this.coachActive && this.discardCoach) {
      const [title, detail] = this.discardCoach.summary(this.coachMode);
      this.el.coachTitle.textContent = title;
      this.el.coachDetail.textContent = detail;
      this.el.coachFullDetails.textContent = this.discardCoach.details(this.coachMode);
      this.coachFaces = this.discardCoach.recommendedFaces(this.coachMode);
      this.render();
    }
  }

  _addCoachReview(entry) {
    const rec = { step: this.coachReviews.length + 1, ...entry };
    this.coachReviews.push(rec);
    this.el.coachTitle.textContent = `本次${rec.action}点评`;
    this.el.coachDetail.textContent = rec.review;
    this.el.coachReviewCount.textContent = String(this.coachReviews.length);
    this._updateToolbarState();

    this.el.coachReviews.innerHTML = '';
    for (let i = this.coachReviews.length - 1; i >= 0; i--) {
      const item = this.coachReviews[i];
      const detailsEl = document.createElement('details');
      detailsEl.className = 'review-item';
      const sum = document.createElement('summary');
      sum.textContent = `#${item.step} ${item.action} ${item.correct ? '✓' : '✗'} · ${item.review}`;
      const pre = document.createElement('pre');
      pre.className = 'coach-detail-pre';
      pre.style.marginTop = '6px';
      pre.textContent = item.coach.details(item.mode);
      detailsEl.append(sum, pre);
      this.el.coachReviews.append(detailsEl);
    }
  }

  appendLog(msg) {
    if (!msg) return;
    this.logLines.push(msg);
    if (this.logLines.length > 350) this.logLines = this.logLines.slice(-260);
    this.el.logContent.textContent = this.logLines.join('\n');
    if (!this.el.drawerLog.classList.contains('hidden')) {
      this.el.logContent.parentElement.scrollTop = this.el.logContent.parentElement.scrollHeight;
    }
  }

  // ================= 主渲染 =================
  _refreshBottomStats() {
    const human = this.humanPlayer;
    this.el.badgePlayer.textContent = `你 · 玩家 ${human.playerId}${human.baopai ? ' [爆]' : ''}`;
    this.el.statScore.textContent = human.totalScore
      ? `${human.totalScore > 0 ? '+' : ''}${human.totalScore} 点`
      : '0 点';

    const deadXi = human.calculateDeadXi();
    const kanXi = human.calculateHandKanXi();
    const redCount = human.countRedAll();
    this.el.statHand.textContent = `死息 ${deadXi} · 暗坎 ${kanXi} · 红字 ${redCount}`;

    if (!this.discardMode && human.rawCards.length > 0 && this.gameStarted) {
      const waits = human.getWaitingDetails(this.game._aiPublicState(human));
      if (waits.length > 0) {
        const labels = waits.slice(0, 5).map(([v, u, n]) => `${charOfFace(v, u)}(${n})`);
        const suffix = waits.length > 5 ? `等${waits.length}种` : '';
        this.el.statReady.textContent = `听: ${labels.join('、')}${suffix}`;
      } else {
        this.el.statReady.textContent = '';
      }
    } else {
      this.el.statReady.textContent = '';
    }

    if (human.passedChi.size > 0) {
      const faces = Array.from(human.passedChi).sort((a, b) => a - b);
      const names = faces.map((idx) => charOfFace((idx >> 1) + 1, (idx & 1) === 1)).join('');
      this.el.statBanned.textContent = `禁吃:${names}`;
    } else {
      this.el.statBanned.textContent = '';
    }
  }

  render() {
    this._syncColumns();
    this._refreshBottomStats();
    this._syncCardCounter();
    this.renderer.render({
      game: this.game,
      humanPlayer: this.humanPlayer,
      leftPlayer: this.leftPlayer,
      rightPlayer: this.rightPlayer,
      handCards: this.handCards,
      columns: this.columns,
      selectedCardIdx: this.selectedCardIdx,
      discardMode: this.discardMode,
      currentButtons: this.currentButtons,
      activePlayerId: this.activePlayerId,
      lastAction: this.lastAction,
      lastDrawnCard: this.lastDrawnCard,
      stamp: this.stamp,
      promptText: this.promptText,
      showdownReport: this.showdownReport,
      coachEnabled: this.coachEnabled,
      coachActive: this.coachActive,
      coachFaces: this.coachFaces,
      drag: this.drag,
      chiOverlayVisible: !this.el.chiOverlay.classList.contains('hidden'),
    });
    if (!this.el.chiOverlay.classList.contains('hidden')) {
      this._positionOverlayAboveHand(this.el.chiOverlay);
    }
    if (!this.el.showdownOverlay.classList.contains('hidden')) {
      this._positionOverlayAboveHand(this.el.showdownOverlay);
    }
  }

  // ================= PWA Service Worker 注册与自动更新提醒 =================
  _registerServiceWorker() {
    if (!('serviceWorker' in navigator)) return;
    window.addEventListener('load', async () => {
      try {
        const reg = await navigator.serviceWorker.register('./sw.js');
        const showUpdate = (worker) => {
          this.el.updateToast.classList.remove('hidden');
          this.el.updateToast.onclick = () => {
            worker.postMessage({ type: 'SKIP_WAITING' });
          };
        };
        if (reg.waiting) showUpdate(reg.waiting);
        reg.addEventListener('updatefound', () => {
          const nw = reg.installing;
          if (!nw) return;
          nw.addEventListener('statechange', () => {
            if (nw.state === 'installed' && navigator.serviceWorker.controller) {
              showUpdate(nw);
            }
          });
        });
        let refreshing = false;
        navigator.serviceWorker.addEventListener('controllerchange', () => {
          if (!refreshing) {
            refreshing = true;
            window.location.reload();
          }
        });
      } catch {
        // ignore
      }
    });
  }
}

new WebGameUI();
