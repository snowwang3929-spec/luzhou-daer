// ==========================================
// 泸州大贰 - 网页/PWA 主控制器（触控交互 + 游戏桥接 + 教官/结算）
// ==========================================

import { charOfFace } from '../core/card.js';
import { BaopaiCoach, ChiCoach, DiscardCoach } from '../core/coach.js';
import { GameAborted, GameCore } from '../core/game_core.js';
import { SoundEngine } from './sound.js';
import { COLORS, TableRenderer, buildDefaultColumns } from './table_renderer.js';

const STORAGE_KEY = 'luzhou_daer_cfg_v1';

const DEFAULT_CFG = {
  totalRounds: 3,
  humanId: 1,
  aiStrategy: 'counting',
  speed: 1.0,
  coachEnabled: true,
  soundEnabled: true,
};

function loadConfig() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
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
    this._bindEvents();
    this._initSetupModal();
    this._registerServiceWorker();

    // 先初始化一局占位状态用于背景预览
    this._initIdleGame();
    this.render();
  }

  _cacheDom() {
    this.el = {
      chiOverlay: document.getElementById('chi-overlay'),
      chiStrip: document.getElementById('chi-strip'),
      showdownOverlay: document.getElementById('showdown-overlay'),
      btnShowdownDetail: document.getElementById('btn-showdown-detail'),
      btnShowdownNext: document.getElementById('btn-showdown-next'),
      badgePlayer: document.getElementById('badge-player'),
      statScore: document.getElementById('stat-score'),
      statHand: document.getElementById('stat-hand'),
      statReady: document.getElementById('stat-ready'),
      statBanned: document.getElementById('stat-banned'),
      btnSort: document.getElementById('btn-sort'),
      btnUnstack: document.getElementById('btn-unstack'),
      btnCoach: document.getElementById('btn-coach'),
      btnLog: document.getElementById('btn-log'),
      btnSound: document.getElementById('btn-sound'),
      btnFullscreen: document.getElementById('btn-fullscreen'),
      btnSetup: document.getElementById('btn-setup'),
      drawerCoach: document.getElementById('drawer-coach'),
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
      setupCoach: document.getElementById('setup-coach'),
      setupSound: document.getElementById('setup-sound'),
      btnSetupCancel: document.getElementById('btn-setup-cancel'),
      btnSetupStart: document.getElementById('btn-setup-start'),
      modalSummary: document.getElementById('modal-summary'),
      summaryTitle: document.getElementById('summary-title'),
      summaryBody: document.getElementById('summary-body'),
      summaryFooter: document.getElementById('summary-footer'),
      btnSummaryClose: document.getElementById('btn-summary-close'),
      btnEnterLandscape: document.getElementById('btn-enter-landscape'),
      btnSkipPortrait: document.getElementById('btn-skip-portrait'),
      updateToast: document.getElementById('update-toast'),
    };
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
    });
  }

  // ================= 事件绑定 =================
  _bindEvents() {
    window.addEventListener('resize', () => this.render());
    window.addEventListener('orientationchange', () => setTimeout(() => this.render(), 120));

    // 解锁移动端音频
    const unlockOnce = () => {
      this.sound.unlock();
      window.removeEventListener('pointerdown', unlockOnce);
    };
    window.addEventListener('pointerdown', unlockOnce, { passive: true });

    // Canvas 统一 Pointer Events（完美兼容手指触控 + 鼠标）
    this.canvas.addEventListener('pointerdown', (e) => this._onPointerDown(e));
    this.canvas.addEventListener('pointermove', (e) => this._onPointerMove(e));
    this.canvas.addEventListener('pointerup', (e) => this._onPointerUp(e));
    this.canvas.addEventListener('pointercancel', () => this._onPointerCancel());
    this.canvas.addEventListener('dblclick', (e) => this._onDoubleClick(e));

    // 底部工具栏
    this.el.btnSort.addEventListener('click', () => this.autoSortHand());
    this.el.btnUnstack.addEventListener('click', () => this.unstackHand());
    this.el.btnCoach.addEventListener('click', () => this._toggleDrawer('coach'));
    this.el.btnCloseCoach.addEventListener('click', () => this._closeDrawers());
    this.el.btnLog.addEventListener('click', () => this._toggleDrawer('log'));
    this.el.btnCloseLog.addEventListener('click', () => this._closeDrawers());
    this.el.btnSound.addEventListener('click', () => this._toggleSound());
    this.el.btnFullscreen.addEventListener('click', () => this._toggleFullscreenLandscape());
    this.el.btnSetup.addEventListener('click', () => this._openSetupModal(true));

    // 教官模式与高亮开关
    document.querySelectorAll('.mode-chip').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.coachMode = btn.dataset.mode;
        document.querySelectorAll('.mode-chip').forEach((b) =>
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

    // 竖屏提示按钮
    this.el.btnEnterLandscape.addEventListener('click', async () => {
      await this._toggleFullscreenLandscape(true);
    });
    this.el.btnSkipPortrait.addEventListener('click', () => {
      document.body.classList.add('allow-portrait');
      this.render();
    });

    // 结算弹窗关闭回到牌桌查看亮牌
    this.el.btnSummaryClose.addEventListener('click', () => {
      this.el.modalSummary.classList.add('hidden');
    });

    // 键盘快捷键（电脑端兼顾）
    window.addEventListener('keydown', (e) => {
      if (!this.el.modalSetup.classList.contains('hidden')) return;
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
        speed: String(this.cfg.speed),
      };
      document.querySelectorAll('.setting-options[data-group]').forEach((group) => {
        const key = group.dataset.group;
        group.querySelectorAll('.opt-btn').forEach((btn) => {
          btn.classList.toggle('selected', btn.dataset.val === map[key]);
        });
      });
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
      // 部分浏览器限制全屏/旋转锁，忽略即可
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
    this.el.btnCoach.classList.toggle('active', coachOpen || this.coachEnabled);
    this.el.btnCoach.textContent = coachOpen ? '教官(开)' : 'AI 教官';
    this.el.btnLog.classList.toggle('active', logOpen);
    this.el.btnSound.textContent = this.sound.enabled ? '音效:开' : '音效:关';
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
    this.game = new GameCore({
      humanId: this.cfg.humanId,
      totalRounds: this.cfg.totalRounds,
      ui: this,
      aiStrategies,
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

    // 1. 悬浮动作按钮（胡/爆/过/出）
    const actionBox = this.renderer.findActionAt(pt.x, pt.y);
    if (actionBox) {
      if (actionBox.id === 'discard') {
        this._confirmDiscard(actionBox.payload);
      } else {
        this._resolveWait([actionBox.id, null]);
      }
      return;
    }

    // 2. 命中手牌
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

    // 轻点逻辑：出牌模式下点一次选中、再点一次打出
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

    const who = player ? (player.isHuman ? '你' : `AI 玩家 ${player.playerId}`) : '';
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
    const review =
      (chose ? '你选爆牌 · ' : '你选不爆牌 · ') +
      (chose === rec ? '符合建议。' : rec ? '建议爆牌可提高档位。' : '不爆牌更稳妥。');
    this._addCoachReview('开局爆牌', review, coach, this.coachMode);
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

    const review = coach.review(chosen, this.coachMode);
    this._addCoachReview('吃牌', review, coach, this.coachMode);
    return chosen.plan;
  }

  async askDiscard(player) {
    this.discardMode = true;
    this.selectedCardIdx = null;
    this.discardCoach = new DiscardCoach(player, this.game._aiPublicState(player));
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
      const review = this.discardCoach.review(card, this.coachMode);
      this._addCoachReview('出牌', review, this.discardCoach, this.coachMode);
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

    this.el.btnShowdownDetail.textContent = `结算明细 / 复盘 (${this.coachReviews.length})`;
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
              return `<tr>
                <td>玩家 ${row.playerId}${row.isHuman ? '（你）' : ''}</td>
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
      <button id="btn-open-coach-review" class="pill-btn">打开教官复盘 (${this.coachReviews.length})</button>
      <button id="btn-modal-next" class="pill-btn jade">${report.isFinal ? '查看总成绩' : '开始下一局'}</button>
    `;
    document.getElementById('btn-open-coach-review').onclick = () => {
      this.el.modalSummary.classList.add('hidden');
      this.el.drawerCoach.classList.remove('hidden');
      this._updateToolbarState();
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
            .map(
              (p, i) => `<tr>
                <td>#${i + 1}</td>
                <td>玩家 ${p.playerId}${p.isHuman ? '（你）' : ''}</td>
                <td class="${p.totalScore > 0 ? 'score-pos' : p.totalScore < 0 ? 'score-neg' : ''}">${p.totalScore}</td>
                <td>${p.winCount}</td>
              </tr>`
            )
            .join('')}
        </tbody>
      </table>
    `;
    this.el.summaryFooter.innerHTML = `
      <button id="btn-final-setup" class="pill-btn">修改设置</button>
      <button id="btn-final-again" class="pill-btn accent">再来一轮</button>
    `;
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

  _addCoachReview(action, review, coach, mode) {
    this.coachReviews.push({ action, review, coach, mode });
    this.el.coachTitle.textContent = `本次${action}点评`;
    this.el.coachDetail.textContent = review;
    this.el.coachReviewCount.textContent = String(this.coachReviews.length);

    this.el.coachReviews.innerHTML = '';
    for (let i = this.coachReviews.length - 1; i >= 0; i--) {
      const rec = this.coachReviews[i];
      const detailsEl = document.createElement('details');
      detailsEl.className = 'review-item';
      const sum = document.createElement('summary');
      sum.textContent = `#${i + 1} ${rec.action} · ${rec.review}`;
      const pre = document.createElement('pre');
      pre.className = 'coach-detail-pre';
      pre.style.marginTop = '6px';
      pre.textContent = rec.coach.details(rec.mode);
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
        // file:// 或非 HTTPS 环境下忽略
      }
    });
  }
}

new WebGameUI();
