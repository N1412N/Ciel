
  

/* ==========================================================================
   CIEL INFINITE STUDIO — CLIENT APPLICATION LOGIC
   Seamless management of Chat, Agent Tools, IDE, Primitive Art, Tasks,
   Diffusion, Memory, and Voice Engine.
   ========================================================================== */

(function () {
  'use strict';

  // --- Global Application State ---
  const state = {
    activeView: 'chat',
    isMiniMode: false,
    attachedImage: null,
    continuousVoice: false,
    followupTimer: null,
    memories: [],
    currentChatId: 'chat_' + Date.now(),
    messages: [],
    models: [],
    selectedModel: 'ciel-auto',
    agentMode: true,
    assistantMode: localStorage.getItem('ciel_assistant_mode') || 'executive',
    handsfreeDirectAction: localStorage.getItem('ciel_handsfree_direct') !== 'false',
    ttsEnabled: false,
    wakeActive: false,
    isListening: false,
    currentAudio: null,
    isGenerating: false,

    tasks: []
  };

  let abortController = null;
  let permPollTimer = null;
  let sysPollTimer = null;
  let wakePollTimer = null;

  // --- DOM Elements Helper ---
  const $ = (id) => document.getElementById(id);
  const $$ = (sel) => document.querySelectorAll(sel);

// ==========================================
  // AUTONOMOUS ACTION HUD
  // ==========================================
  let actionHudTimer = null;

  function showActionHUD(toolName, detail, step, maxSteps) {
    const hud = $('autonomous-action-hud');
    if (!hud) return;
    const tag = $('hud-tool-tag');
    const text = $('hud-detail-text');
    const label = $('hud-status-label');
    if (tag) tag.textContent = toolName || 'run_command';
    if (text) {
      const clean = typeof detail === 'string' ? detail : JSON.stringify(detail);
      text.textContent = clean ? clean.slice(0, 120) : 'Executing tool on workstation...';
    }
    if (label) {
      if (step && maxSteps) {
        label.textContent = `EXECUTING TOOL (STEP ${step}/${maxSteps})`;
      } else {
        label.textContent = 'EXECUTING TOOL';
      }
    }
    hud.style.display = 'flex';

    if (actionHudTimer) clearTimeout(actionHudTimer);
    actionHudTimer = setTimeout(() => {
      hideActionHUD();
    }, 6000);
  }

  function hideActionHUD() {
    const hud = $('autonomous-action-hud');
    if (hud) hud.style.display = 'none';
    if (actionHudTimer) { clearTimeout(actionHudTimer); actionHudTimer = null; }
  }

  // ==========================================
  // BRAIN & NEURAL CORE SETTINGS CONTROLLER
  // ==========================================
  let activeBrainTab = 'groq';

  async function loadBrainConfig() {
    try {
      const res = await fetch('/api/brain/config');
      if (!res.ok) return;
      const data = await res.json();
      if (data.status === 'success' && data.config) {
        const cfg = data.config;
        const topLabel = $('topbar-brain-label');
        if (topLabel) {
          const prov = cfg.active_provider || 'auto';
          let labelText = 'Local Ollama';
          if (prov === 'groq' || (prov === 'auto' && cfg.has_groq)) {
            labelText = 'Groq 70B';
          } else if (prov === 'gemini' || (prov === 'auto' && cfg.has_gemini)) {
            const gm = (cfg.gemini_model || 'gemini-2.5-flash').replace('gemini-', 'Gemini ').replace('-flash', ' Flash').replace('-pro', ' Pro');
            labelText = gm;
          } else if (prov === 'openai' || (prov === 'auto' && cfg.has_openai)) {
            labelText = cfg.openai_model || 'OpenAI Core';
          }
          topLabel.textContent = labelText;
          const summaryEl = $('settings-brain-summary');
          if (summaryEl) {
            summaryEl.textContent = `Active Intelligence Core: ${labelText} (Fallback to Ollama: ${cfg.fallback_to_ollama !== false ? 'Enabled' : 'Disabled'}).`;
          }
        }

        // Populate modal inputs
        if ($('brain-groq-key') && cfg.groq_api_key) $('brain-groq-key').value = cfg.groq_api_key;
        if ($('brain-groq-model') && cfg.groq_model) $('brain-groq-model').value = cfg.groq_model;
        if ($('brain-gemini-key') && cfg.gemini_api_key) $('brain-gemini-key').value = cfg.gemini_api_key;
        if ($('brain-gemini-model') && cfg.gemini_model) $('brain-gemini-model').value = cfg.gemini_model;
        if ($('brain-openai-base') && cfg.openai_base_url) $('brain-openai-base').value = cfg.openai_base_url;
        if ($('brain-openai-key') && cfg.openai_api_key) $('brain-openai-key').value = cfg.openai_api_key;
        if ($('brain-openai-model') && cfg.openai_model) $('brain-openai-model').value = cfg.openai_model;
        if ($('brain-ollama-model') && cfg.ollama_model) $('brain-ollama-model').value = cfg.ollama_model;
        if ($('brain-fallback-ollama')) $('brain-fallback-ollama').checked = (cfg.fallback_to_ollama !== false);

        // Select initial tab
        if (cfg.active_provider && cfg.active_provider !== 'auto') {
          switchBrainTab(cfg.active_provider);
        } else if (cfg.has_groq) {
          switchBrainTab('groq');
        } else {
          switchBrainTab('groq');
        }
      }
    } catch (e) {
      console.warn('[BrainSettings] Error loading config:', e);
    }
  }

  function switchBrainTab(tabName) {
    activeBrainTab = tabName;
    document.querySelectorAll('.brain-tab').forEach(b => {
      b.classList.toggle('active', b.dataset.tab === tabName);
    });
    document.querySelectorAll('.brain-tab-panel').forEach(p => {
      p.classList.toggle('active', p.id === 'tab-panel-' + tabName);
    });
  }

  async function saveBrainConfig() {
    const payload = {
      active_provider: activeBrainTab,
      groq_api_key: ($('brain-groq-key') ? $('brain-groq-key').value : '').trim(),
      groq_model: $('brain-groq-model') ? $('brain-groq-model').value : 'llama-3.3-70b-versatile',
      gemini_api_key: ($('brain-gemini-key') ? $('brain-gemini-key').value : '').trim(),
      gemini_model: $('brain-gemini-model') ? $('brain-gemini-model').value : 'gemini-2.5-flash',
      openai_base_url: ($('brain-openai-base') ? $('brain-openai-base').value : 'https://api.openai.com/v1').trim(),
      openai_api_key: ($('brain-openai-key') ? $('brain-openai-key').value : '').trim(),
      openai_model: ($('brain-openai-model') ? $('brain-openai-model').value : 'gpt-4o-mini').trim(),
      ollama_model: $('brain-ollama-model') ? $('brain-ollama-model').value : 'qwen2.5:7b',
      fallback_to_ollama: $('brain-fallback-ollama') ? $('brain-fallback-ollama').checked : true
    };

    try {
      const res = await fetch('/api/brain/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.status === 'success') {
        showToast('Neural Brain Core updated & activated!', 'success');
        const modal = $('brain-modal');
        if (modal) modal.classList.remove('active');
        loadBrainConfig();
      } else {
        showToast('Failed to save settings: ' + (data.message || 'Error'), 'error');
      }
    } catch (e) {
      showToast('Save error: ' + e.message, 'error');
    }
  }

  async function testBrainConnection() {
    const resultBox = $('brain-test-result');
    if (!resultBox) return;
    resultBox.style.display = 'block';
    resultBox.className = 'brain-test-result';
    resultBox.innerHTML = '<i class="fas fa-circle-notch fa-spin"></i> Testing neural connection...';

    let apiKey = '';
    let model = '';
    let baseUrl = '';

    if (activeBrainTab === 'groq') {
      apiKey = ($('brain-groq-key') ? $('brain-groq-key').value : '').trim();
      model = $('brain-groq-model') ? $('brain-groq-model').value : 'llama-3.3-70b-versatile';
    } else if (activeBrainTab === 'gemini') {
      apiKey = ($('brain-gemini-key') ? $('brain-gemini-key').value : '').trim();
      model = $('brain-gemini-model') ? $('brain-gemini-model').value : 'gemini-2.5-flash';
    } else if (activeBrainTab === 'openai') {
      apiKey = ($('brain-openai-key') ? $('brain-openai-key').value : '').trim();
      model = ($('brain-openai-model') ? $('brain-openai-model').value : '').trim();
      baseUrl = ($('brain-openai-base') ? $('brain-openai-base').value : '').trim();
    }

    try {
      const res = await fetch('/api/brain/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: activeBrainTab,
          api_key: apiKey,
          model: model,
          base_url: baseUrl
        })
      });
      const data = await res.json();
      if (data.status === 'ok') {
        resultBox.className = 'brain-test-result ok';
        resultBox.innerHTML = `<i class="fas fa-check-circle"></i> <strong>Online</strong> (${data.latency_ms || 120}ms): ${escapeHtml(data.message || 'Connected successfully')}`;
      } else {
        resultBox.className = 'brain-test-result error';
        resultBox.innerHTML = `<i class="fas fa-times-circle"></i> <strong>Failed</strong>: ${escapeHtml(data.message || 'Connection failed')}`;
      }
    } catch (e) {
      resultBox.className = 'brain-test-result error';
      resultBox.innerHTML = `<i class="fas fa-times-circle"></i> <strong>Error</strong>: ${escapeHtml(e.message)}`;
    }
  }

  function initBrainSettingsUI() {
    const btnOpen = $('btn-brain-settings');
    const modal = $('brain-modal');
    const btnClose = $('btn-close-brain-modal');
    const btnSave = $('btn-save-brain');
    const btnTest = $('btn-test-brain');
    const btnDismissHud = $('btn-dismiss-hud');

    if (btnOpen && modal) {
      btnOpen.addEventListener('click', () => {
        modal.classList.add('active');
        const resBox = $('brain-test-result');
        if (resBox) resBox.style.display = 'none';
      });
    }

    if (btnClose && modal) {
      btnClose.addEventListener('click', () => {
        modal.classList.remove('active');
      });
    }

    document.querySelectorAll('.brain-tab').forEach(btn => {
      btn.addEventListener('click', () => {
        switchBrainTab(btn.dataset.tab);
      });
    });

    if (btnSave) btnSave.addEventListener('click', saveBrainConfig);
    if (btnTest) btnTest.addEventListener('click', testBrainConnection);
    if (btnDismissHud) btnDismissHud.addEventListener('click', hideActionHUD);

    // Toggle password visibility
    const toggleGroq = $('btn-toggle-groq-key');
    if (toggleGroq) {
      toggleGroq.addEventListener('click', () => {
        const inp = $('brain-groq-key');
        if (inp) inp.type = inp.type === 'password' ? 'text' : 'password';
      });
    }
    const toggleGemini = $('btn-toggle-gemini-key');
    if (toggleGemini) {
      toggleGemini.addEventListener('click', () => {
        const inp = $('brain-gemini-key');
        if (inp) inp.type = inp.type === 'password' ? 'text' : 'password';
      });
    }

    loadBrainConfig();
  }

  // --- Toast Notifications ---
  function showToast(message, type = 'info', duration = 3500) {
    const container = $('toast-container');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const iconMap = {
      success: 'fa-check-circle',
      error: 'fa-exclamation-triangle',
      info: 'fa-info-circle',
      warning: 'fa-bell'
    };
    toast.innerHTML = `<i class="fas ${iconMap[type] || 'fa-info-circle'}"></i> <span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateX(100%)';
      setTimeout(() => toast.remove(), 300);
    }, duration);
  }

  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // --- Sound Effects ---
  
  // --- Universal Image & File Downloader ---
  async function triggerDownload(urlOrBlobOrSvg, filename, options = {}) {
    let blobUrl = null;
    let cleanupNeeded = false;

    try {
      if (urlOrBlobOrSvg instanceof Blob) {
        blobUrl = URL.createObjectURL(urlOrBlobOrSvg);
        cleanupNeeded = true;
      } else if (typeof urlOrBlobOrSvg === 'string' && urlOrBlobOrSvg.trim().startsWith('<svg')) {
        const blob = new Blob([urlOrBlobOrSvg], { type: 'image/svg+xml;charset=utf-8' });
        blobUrl = URL.createObjectURL(blob);
        cleanupNeeded = true;
      } else if (typeof urlOrBlobOrSvg === 'string' && urlOrBlobOrSvg.startsWith('data:')) {
        const res = await fetch(urlOrBlobOrSvg);
        const blob = await res.blob();
        blobUrl = URL.createObjectURL(blob);
        cleanupNeeded = true;
      } else if (typeof urlOrBlobOrSvg === 'string' && urlOrBlobOrSvg.length > 0) {
        try {
          const fetchUrl = urlOrBlobOrSvg.includes('?') ? `${urlOrBlobOrSvg}&download=1` : `${urlOrBlobOrSvg}?download=1`;
          const res = await fetch(fetchUrl);
          if (res.ok) {
            const blob = await res.blob();
            blobUrl = URL.createObjectURL(blob);
            cleanupNeeded = true;
          } else {
            blobUrl = urlOrBlobOrSvg;
          }
        } catch (e) {
          blobUrl = urlOrBlobOrSvg;
        }
      }

      // Trigger browser anchor download
      if (blobUrl) {
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = filename || 'download.png';
        a.target = '_blank';
        a.style.display = 'none';
        document.body.appendChild(a);
        a.click();
        setTimeout(() => {
          if (a.parentNode) a.parentNode.removeChild(a);
          if (cleanupNeeded && blobUrl.startsWith('blob:')) {
            URL.revokeObjectURL(blobUrl);
          }
        }, 2000);
      }

      // Simultaneously trigger backend disk saving for desktop app
      if (options.serverSync !== false) {
        fetch('/api/save-image-to-downloads', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            filename: options.filename || (typeof urlOrBlobOrSvg === 'string' && !urlOrBlobOrSvg.startsWith('data:') && !urlOrBlobOrSvg.startsWith('<svg') ? urlOrBlobOrSvg : ''),
            image_url: typeof urlOrBlobOrSvg === 'string' && !urlOrBlobOrSvg.startsWith('data:') && !urlOrBlobOrSvg.startsWith('<svg') ? urlOrBlobOrSvg : '',
            image_b64: options.image_b64 || (typeof urlOrBlobOrSvg === 'string' && urlOrBlobOrSvg.startsWith('data:') ? urlOrBlobOrSvg : ''),
            svg_content: options.svg_content || (typeof urlOrBlobOrSvg === 'string' && urlOrBlobOrSvg.trim().startsWith('<svg') ? urlOrBlobOrSvg : ''),
            target_name: filename
          })
        }).then(r => r.json()).then(data => {
          if (data.status === 'success') {
            showToast(`Saved to Downloads: ${filename}`, 'success');
          } else {
            showToast(`Downloaded: ${filename}`, 'success');
          }
        }).catch(() => {
          showToast(`Downloaded: ${filename}`, 'success');
        });
      } else {
        showToast(`Downloaded: ${filename}`, 'success');
      }
    } catch (err) {
      console.error('Download error:', err);
      showToast('Download error: ' + err.message, 'error');
    }
  }

  function playAudioChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(587.33, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.15);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.25);
    } catch (e) {}
  }

  // --- Living Core State Engine (Jakub Antalik Thinking Orbs) ---
  let mainThinkingOrb = null;
  let miniThinkingOrb = null;
  const pickerOrbInstances = [];

  const CORE_STATE_MAP = {
    idle: { state: 'breathing', tint: { r: 56, g: 189, b: 248 } },
    breathing: { state: 'breathing', tint: { r: 56, g: 189, b: 248 } },
    listening: { state: 'listening', tint: { r: 52, g: 211, b: 153 } },
    thinking: { state: 'composing', tint: { r: 14, g: 165, b: 233 } },
    composing: { state: 'composing', tint: { r: 14, g: 165, b: 233 } },
    searching: { state: 'searching', tint: { r: 251, g: 191, b: 36 } },
    solving: { state: 'solving', tint: { r: 168, g: 85, b: 247 } },
    shaping: { state: 'shaping', tint: { r: 244, g: 63, b: 94 } },
    working: { state: 'working', tint: { r: 99, g: 102, b: 241 } },
    connecting: { state: 'connecting', tint: { r: 20, g: 184, b: 166 } },
    weaving: { state: 'weaving', tint: { r: 59, g: 130, b: 246 } },
    offline: { state: 'breathing', tint: { r: 100, g: 116, b: 139 } }
  };

  function setCoreState(newState, customTint = null) {
    const config = CORE_STATE_MAP[newState] || { state: newState, tint: customTint || { r: 56, g: 189, b: 248 } };
    const orb = $('ciel-core-wrapper');
    if (orb) {
      orb.className = orb.className.replace(/\bstate-\w+\b/g, '').trim();
      orb.classList.add(`state-${config.state}`);
    }

    if (mainThinkingOrb) {
      mainThinkingOrb.setState(config.state);
      mainThinkingOrb.setTint(customTint || config.tint);
    }
    if (miniThinkingOrb) {
      miniThinkingOrb.setState(config.state);
      miniThinkingOrb.setTint(customTint || config.tint);
    }
    const miniBadge = $('mini-state-badge');
    if (miniBadge) {
      miniBadge.textContent = config.state;
      if (config.tint) {
        miniBadge.style.color = `rgb(${config.tint.r}, ${config.tint.g}, ${config.tint.b})`;
        miniBadge.style.borderColor = `rgba(${config.tint.r}, ${config.tint.g}, ${config.tint.b}, 0.4)`;
      }
    }

    updateOrbStateUI(config.state);
  }

  function updateOrbStateUI(stateName) {
    const info = (window.THINKING_ORB_STATES || []).find(s => s.id === stateName) || {
      label: stateName.charAt(0).toUpperCase() + stateName.slice(1),
      desc: 'Cognitive Core Active',
      tint: { r: 56, g: 189, b: 248 }
    };

    if ($('hud-orb-mode')) $('hud-orb-mode').textContent = info.label;
    if ($('hud-orb-pulse') && info.tint) {
      const rgb = `rgb(${info.tint.r}, ${info.tint.g}, ${info.tint.b})`;
      $('hud-orb-pulse').style.background = rgb;
      $('hud-orb-pulse').style.boxShadow = `0 0 8px ${rgb}`;
    }
    if ($('ciel-orb-dot')) $('ciel-orb-dot').title = `Cognitive State: ${info.label}`;
    if ($('ciel-core-wrapper')) $('ciel-core-wrapper').title = `Ciel Living Core · ${info.label} (${info.desc})`;
  }

  
  function initMiniThinkingOrb() {
    const canvas = $('ciel-mini-core-canvas');
    if (!canvas || typeof ThinkingOrb === 'undefined') return;
    try {
      miniThinkingOrb = new ThinkingOrb(canvas, {
        size: 72,
        state: 'breathing',
        dark: true,
        tint: { r: 56, g: 189, b: 248 }
      });
    } catch (e) {
      console.warn('[MiniThinkingOrb Init Error]', e);
    }
  }

  function renderMiniMessage(msg) {
    const miniFeed = $('mini-chat-feed');
    if (!miniFeed) return null;
    const role = msg.role === 'user' ? 'user' : 'assistant';
    const miniRow = document.createElement('div');
    miniRow.className = `mini-msg ${role}`;
    miniRow.id = `mini-msg-${msg.id || Date.now()}`;
    const bubble = document.createElement('div');
    bubble.className = 'mini-msg-bubble';
    bubble.textContent = msg.content || (msg.role === 'user' ? '' : 'Thinking...');
    miniRow.appendChild(bubble);
    miniFeed.appendChild(miniRow);
    miniFeed.scrollTop = miniFeed.scrollHeight;
    return miniRow;
  }

  async function toggleMiniMode(forceState = null) {
    if (typeof forceState === 'boolean') {
      state.isMiniMode = forceState;
    } else {
      state.isMiniMode = !state.isMiniMode;
    }

    document.body.classList.toggle('mini-mode', state.isMiniMode);

    const toggleBtn = $('btn-toggle-mini-mode');
    if (toggleBtn) {
      if (state.isMiniMode) {
        toggleBtn.innerHTML = `<i class="fas fa-expand-alt"></i><span class="rail-label">Full Studio</span>`;
        toggleBtn.title = "Expand to Full Studio Workstation (Alt+M)";
      } else {
        toggleBtn.innerHTML = `<i class="fas fa-compress-alt"></i><span class="rail-label">Mini Orb</span>`;
        toggleBtn.title = "Switch to Mini Floating Orb Companion (Alt+M)";
      }
    }

    // Call backend PyWebView window resizer if native desktop
    const targetMode = state.isMiniMode ? 'mini' : 'full';
    try {
      await fetch('/api/system/window_mode', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: targetMode })
      });
    } catch (e) {}

    showToast(state.isMiniMode ? 'Switched to Mini Floating Orb' : 'Switched to Full Studio Workstation', 'info');
  }

  
  // ─── SCREEN SNIPPING & MULTIMODAL VISION SUITE ───
  async function captureScreenSnip() {
    showToast('Capturing workstation screen...', 'info');
    try {
      const res = await fetch('/api/vision/capture', { method: 'POST' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      if (data.status === 'success' && data.image_b64) {
        state.attachedImage = data.image_b64;
        const bar = $('composer-attachment-bar');
        const thumb = $('attachment-thumb');
        if (bar && thumb) {
          thumb.src = data.thumbnail_b64 || data.image_b64;
          bar.style.display = 'flex';
        }
        showToast('Screen snip attached! Ask a question or press Enter.', 'success');
        const input = $('chat-input');
        if (input) {
          if (!input.value.trim()) {
            input.placeholder = "Ask Ciel about this screenshot, or press Enter to analyze...";
          }
          input.focus();
        }
      } else {
        showToast(data.message || 'Capture failed', 'error');
      }
    } catch (e) {
      showToast('Screen capture error: ' + e.message, 'error');
    }
  }

  function removeAttachment() {
    state.attachedImage = null;
    const bar = $('composer-attachment-bar');
    if (bar) bar.style.display = 'none';
    const input = $('chat-input');
    if (input) {
      input.placeholder = "Message Ciel, or type / for quick commands... (Shift+Enter for newline)";
    }
  }

  // ─── CONTINUOUS VOICE CONVERSATION SUITE ───
  let followupAbortController = null;

  function initContinuousVoice() {
    const saved = localStorage.getItem('ciel_continuous_voice');
    state.continuousVoice = (saved === 'true');
    const btn = $('btn-toggle-continuous');
    if (btn) btn.classList.toggle('active', state.continuousVoice);
  }

  function toggleContinuousVoice() {
    state.continuousVoice = !state.continuousVoice;
    localStorage.setItem('ciel_continuous_voice', state.continuousVoice ? 'true' : 'false');
    const btn = $('btn-toggle-continuous');
    if (btn) btn.classList.toggle('active', state.continuousVoice);
    if (!state.continuousVoice) {
      cancelVoiceFollowupWindow(true);
    }
    showToast(state.continuousVoice ? 'Continuous Conversation ON (Auto Follow-Up Listening)' : 'Continuous Conversation OFF', 'info');
  }

  async function startVoiceFollowupWindow() {
    if ((!state.continuousVoice && !state.wakeActive) || state.isListening || state.isGenerating || isConfirmingCommand) return;
    cancelVoiceFollowupWindow(false);

    const strip = $('voice-followup-strip');
    const secSpan = $('followup-timer-sec');
    if (strip) strip.style.display = 'flex';
    state.isListening = true;
    setCoreState('listening');

    let secondsLeft = 6;
    if (secSpan) secSpan.textContent = secondsLeft;

    state.followupTimer = setInterval(() => {
      secondsLeft -= 1;
      if (secSpan && secondsLeft >= 0) secSpan.textContent = secondsLeft;
      if (secondsLeft <= 0 && state.followupTimer) {
        clearInterval(state.followupTimer);
        state.followupTimer = null;
      }
    }, 1000);

    followupAbortController = new AbortController();
    try {
      const res = await fetch('/api/voice/listen_once', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ timeout_sec: 6.0 }),
        signal: followupAbortController.signal
      });
      if (!res.ok) return;
      const data = await res.json();
      const spoken = (data.transcript || '').trim();
      if (spoken && spoken.length >= 2) {
        cancelVoiceFollowupWindow(false);
        playAudioChime();
        const input = $('chat-input');
        if (input) input.value = spoken;
        showToast(`Follow-up: "${spoken}"`, 'success');
        sendChatMessage(spoken);
      }
    } catch (e) {
      // Aborted or network error — exit quietly
    } finally {
      state.isListening = false;
      followupAbortController = null;
      cancelVoiceFollowupWindow(false);
    }
  }

  function cancelVoiceFollowupWindow(abortBackend = true) {
    if (state.followupTimer) {
      clearInterval(state.followupTimer);
      state.followupTimer = null;
    }
    if (abortBackend && followupAbortController) {
      try { followupAbortController.abort(); } catch (e) {}
      followupAbortController = null;
      fetch('/api/voice/listen_cancel', { method: 'POST' }).catch(() => {});
      state.isListening = false;
    }
    const strip = $('voice-followup-strip');
    if (strip) strip.style.display = 'none';
    if (!state.isListening && !state.isGenerating) {
      setCoreState('breathing');
    }
  }

  // ─── PERSISTENT LONG-TERM MEMORY SUITE (UNIFIED MODAL + VAULT VIEW) ───
  function renderMemoryGrid(filterText = '') {
    const grid = $('memory-grid');
    if (!grid) return;
    const q = (filterText || '').trim().toLowerCase();
    const list = (state.memories || []).filter((item) => {
      if (!q) return true;
      const text = typeof item === 'string' ? item : (item.fact || item.text || '');
      const cat = (item && item.category) ? item.category : '';
      return text.toLowerCase().includes(q) || cat.toLowerCase().includes(q);
    });
    grid.innerHTML = '';
    if (!list.length) {
      grid.innerHTML = `<div class="text-muted" style="grid-column: 1/-1; padding: 40px; text-align: center;">${q ? 'No matching memories found.' : 'No stored memories yet.'}</div>`;
      return;
    }
    list.forEach((item, idx) => {
      const card = document.createElement('div');
      card.className = 'memory-card';
      const text = typeof item === 'string' ? item : (item.fact || item.text || JSON.stringify(item));
      const cat = (item && item.category) ? item.category.toUpperCase() : 'GENERAL';
      const id = item.id !== undefined ? item.id : idx;
      card.innerHTML = `
        <div class="memory-text">${escapeHtml(text)}</div>
        <div class="memory-meta">
          <span>[${escapeHtml(cat)}] Fact #${idx + 1}</span>
          <button class="memory-del-btn" data-id="${id}"><i class="fas fa-trash-alt"></i></button>
        </div>
      `;
      card.querySelector('.memory-del-btn').addEventListener('click', () => window.deleteMemoryFact(id));
      grid.appendChild(card);
    });
  }

  async function loadMemories() {
    try {
      const res = await fetch('/api/memory');
      if (!res.ok) return;
      const data = await res.json();
      const list = Array.isArray(data) ? data : (data.memories || []);
      state.memories = list;

      const badge = $('memory-count-badge');
      if (badge) badge.textContent = list.length;

      renderMemoriesList();
      const q = $('memory-search-input') ? $('memory-search-input').value : '';
      renderMemoryGrid(q);
    } catch (e) {
      console.warn('[Memory] Load error:', e);
    }
  }

  function renderMemoriesList() {
    const container = $('memory-list-scroll');
    if (!container) return;
    if (!state.memories.length) {
      container.innerHTML = '<div class="text-muted" style="text-align: center; padding: 20px; font-size: 12px;">No stored memories yet. Ciel learns facts automatically as you talk or when you save them above.</div>';
      return;
    }
    container.innerHTML = state.memories.map(m => `
      <div class="memory-card" id="mem-card-${m.id}">
        <div class="memory-card-body">
          <span class="memory-cat-badge">${escapeHtml(m.category || 'general')}</span>
          <span class="memory-fact-text">${escapeHtml(m.fact || '')}</span>
          <span style="font-size: 9px; color: var(--text-muted);">${escapeHtml(m.created_at || '')}</span>
        </div>
        <button class="memory-delete-btn" onclick="deleteMemoryFact('${m.id}')" title="Delete memory">
          <i class="fas fa-trash-alt"></i>
        </button>
      </div>
    `).join('');
  }

  window.deleteMemoryFact = async function(id) {
    try {
      const res = await fetch('/api/memory/' + id, { method: 'DELETE' });
      if (res.ok) {
        showToast('Memory forgotten', 'info');
        loadMemories();
      }
    } catch (e) {
      showToast('Failed to delete memory', 'error');
    }
  };

  async function addMemoryFact() {
    const modalInput = $('memory-input-fact');
    const vaultInput = $('memory-add-input');
    const select = $('memory-select-cat');
    const modalVal = (modalInput ? modalInput.value : '').trim();
    const vaultVal = (vaultInput ? vaultInput.value : '').trim();
    const fact = modalVal || vaultVal;
    const category = select ? select.value : 'general';
    if (!fact) return;

    try {
      const res = await fetch('/api/memory', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fact, category })
      });
      if (res.ok) {
        if (modalInput && modalVal) modalInput.value = '';
        if (vaultInput && vaultVal) vaultInput.value = '';
        showToast('Fact committed to persistent memory', 'success');
        loadMemories();
      }
    } catch (e) {
      showToast('Failed to save memory: ' + e, 'error');
    }
  }

  function initThinkingOrb() {
    const canvas = $('ciel-core-canvas');
    if (!canvas || typeof ThinkingOrb === 'undefined') return;
    try {
      mainThinkingOrb = new ThinkingOrb(canvas, {
        size: 44,
        state: 'breathing',
        dark: true,
        tint: { r: 56, g: 189, b: 248 }
      });
      updateOrbStateUI('breathing');
    } catch (e) {
      console.warn('[ThinkingOrb Init Error]', e);
    }
  }

  function openOrbPickerModal() {
    const modal = $('orb-picker-modal');
    const grid = $('orb-picker-grid');
    if (!modal || !grid) return;

    modal.classList.add('active');
    grid.innerHTML = '';

    // Clean up past preview orb instances
    while (pickerOrbInstances.length) {
      const o = pickerOrbInstances.pop();
      try { o.destroy(); } catch (e) {}
    }

    const states = window.THINKING_ORB_STATES || [];
    const currentState = mainThinkingOrb ? mainThinkingOrb.state : 'breathing';

    states.forEach(s => {
      const item = document.createElement('div');
      item.className = `orb-picker-item ${s.id === currentState ? 'active' : ''}`;
      item.innerHTML = `
        <canvas class="orb-preview-canvas" width="44" height="44"></canvas>
        <div class="orb-picker-name">
          <i class="fas ${s.icon}" style="color: rgb(${s.tint.r}, ${s.tint.g}, ${s.tint.b});"></i>
          <span>${s.label}</span>
        </div>
        <div class="orb-picker-desc">${s.desc}</div>
      `;

      const previewCanvas = item.querySelector('.orb-preview-canvas');
      if (typeof ThinkingOrb !== 'undefined') {
        const previewOrb = new ThinkingOrb(previewCanvas, {
          size: 44,
          state: s.id,
          dark: true,
          tint: s.tint
        });
        pickerOrbInstances.push(previewOrb);
      }

      item.addEventListener('click', () => {
        setCoreState(s.id, s.tint);
        showToast(`Engaged Core State: ${s.label} — ${s.desc}`, 'success');
        modal.classList.remove('active');
      });

      grid.appendChild(item);
    });
  }

  // --- View Switching ---
  function switchView(viewName) {
    state.activeView = viewName;
    $$('.view-panel').forEach(p => p.classList.remove('active'));
    $$('.rail-btn').forEach(b => b.classList.remove('active'));

    const panel = $(`view-${viewName}`);
    const btn = $(`nav-${viewName}`);
    if (panel) panel.classList.add('active');
    if (btn) btn.classList.add('active');

    // Breadcrumb Update
    const titles = {
      chat: { title: 'Personal Automation Chat', icon: 'fa-comment-dots' },
      tasks: { title: 'Autonomous Tasks', icon: 'fa-bolt' },
      automations: { title: 'Automations & Canva Workflows', icon: 'fa-wand-magic-sparkles' },
      memory: { title: 'Knowledge Vault', icon: 'fa-brain' },
      settings: { title: 'System HUD & Settings', icon: 'fa-sliders-h' }
    };
    const info = titles[viewName] || { title: 'Workspace', icon: 'fa-layer-group' };
    $('breadcrumb-icon').className = `fas ${info.icon}`;
    $('breadcrumb-title').textContent = info.title;

    // View specific hooks
    if (viewName === 'chat') updateWelcomeHeroVisibility();
    if (viewName === 'tasks') loadTasks();
    if (viewName === 'automations') {
      loadAutomations();
      loadSchedules();
      loadConnectorsStatus();
    }
    if (viewName === 'memory') loadMemories();
    if (viewName === 'settings') {
      loadSettingsInfo();
      loadBrainConfig();
    }

    // Living Core state morphing per workstation view
    if (!state.isGenerating && !state.isListening) {
      const viewStateMap = {
        chat: 'breathing',
        tasks: 'working',
        automations: 'shaping',
        memory: 'connecting',
        settings: 'weaving'
      };
      if (viewStateMap[viewName]) {
        setCoreState(viewStateMap[viewName]);
      }
    }
  }

  // --- Model Routing & Fetching ---
  async function loadModels() {
    try {
      const res = await fetch('/api/tags');
      if (!res.ok) throw new Error('Models fetch failed');
      const data = await res.json();
      const models = data.models || [];
      state.models = models;

      const sel = $('model-select');
      if (sel) {
        sel.innerHTML = '';

        const autoOpt = document.createElement('option');
        autoOpt.value = 'ciel-auto';
        autoOpt.textContent = 'Auto Router';
        sel.appendChild(autoOpt);

        models.forEach(m => {
          if (m.name === 'ciel-auto') return;
          const opt = document.createElement('option');
          opt.value = m.name;
          opt.textContent = m.name;
          sel.appendChild(opt);
        });

        sel.value = state.selectedModel;
      }
      if ($('ollama-badge')) $('ollama-badge').classList.remove('offline');
      if ($('ollama-status-text')) $('ollama-status-text').textContent = 'Ollama Online';
    } catch (err) {
      console.warn('Ollama offline:', err);
      if ($('ollama-badge')) $('ollama-badge').classList.add('offline');
      if ($('ollama-status-text')) $('ollama-status-text').textContent = 'Ollama Offline';
    }
  }

  // --- Telemetry Polling ---
  async function pollSysinfo() {
    try {
      const res = await fetch('/api/sysinfo');
      if (res.ok) {
        const data = await res.json();
        const cpu = Math.round(data.cpu_percent || 0);
        const ram = Math.round(data.ram_percent || 0);

        if ($('hud-cpu-val')) $('hud-cpu-val').textContent = `${cpu}%`;
        if ($('hud-cpu-bar')) $('hud-cpu-bar').style.width = `${cpu}%`;
        if ($('hud-ram-val')) $('hud-ram-val').textContent = `${ram}%`;
        if ($('hud-ram-bar')) $('hud-ram-bar').style.width = `${ram}%`;

        if ($('settings-cpu-val')) $('settings-cpu-val').textContent = `${cpu}%`;
        if ($('settings-ram-val')) $('settings-ram-val').textContent = `${ram}%`;
      }
      checkWakeState();
    } catch (e) {}
  }

  function updateWelcomeHeroVisibility() {
    const hero = $('chat-welcome-hero');
    const feed = $('chat-feed');
    const hasMessages = (state.messages || []).length > 0;
    if (hero) hero.style.display = hasMessages ? 'none' : 'flex';
    if (feed) feed.style.display = hasMessages ? 'flex' : 'none';
  }

  function scrollChatToBottom() {
    const stage = document.querySelector('.chat-scroll-stage');
    if (stage) stage.scrollTop = stage.scrollHeight;
    const feed = $('chat-feed');
    if (feed) feed.scrollTop = feed.scrollHeight;
  }

  // --- Markdown Safe Parser Fallback ---
  function renderMarkdownSafely(text) {
    if (!text) return '';
    try {
      if (typeof marked !== 'undefined' && marked.parse) {
        return marked.parse(text);
      }
    } catch (e) {
      console.warn('[Markdown parse error, falling back to escapeHtml]', e);
    }
    return escapeHtml(text);
  }

  // --- CHAT WORKSPACE LOGIC ---
  function renderMessage(msg) {
    const feed = $('chat-feed');
    const row = document.createElement('div');
    row.className = `msg-row ${msg.role}`;
    row.id = `msg-${msg.id || Date.now()}`;

    const avatarHtml = msg.role === 'user' 
      ? `<div class="msg-avatar user"><i class="fas fa-user"></i></div>`
      : `<div class="msg-avatar ciel"><img src="/static/favicon.png?v=8.0" alt="Ciel"></div>`;

    let imgHtml = '';
    if (msg.image) {
      imgHtml = `<img src="${msg.image}" alt="Attached Screen Snippet" style="max-width: 280px; max-height: 180px; object-fit: contain; border-radius: 8px; margin-bottom: 8px; border: 1px solid rgba(56, 189, 248, 0.4); display: block;" />`;
    }
    const formattedContent = imgHtml + renderMarkdownSafely(msg.content || '');

    let toolCallsHtml = '';
    if (msg.toolCalls && msg.toolCalls.length) {
      toolCallsHtml = msg.toolCalls.map(tc => `
        <div class="tool-call-card">
          <div class="tool-call-header">
            <span><i class="fas fa-terminal"></i> ${escapeHtml(tc.name || 'Tool Execution')}</span>
            <span class="badge-success">Executed</span>
          </div>
          ${tc.args ? `<div class="tool-call-args">${escapeHtml(typeof tc.args === 'object' ? JSON.stringify(tc.args, null, 2) : tc.args)}</div>` : ''}
          ${tc.result ? `<div class="tool-call-result">→ ${escapeHtml(String(tc.result))}</div>` : ''}
        </div>
      `).join('');
    }

    row.innerHTML = `
      ${avatarHtml}
      <div class="msg-bubble">
        <div class="msg-body">${formattedContent}</div>
        <div class="tool-calls-container">${toolCallsHtml}</div>
        <div class="msg-actions">
          <button class="msg-action-btn btn-copy" title="Copy text"><i class="far fa-copy"></i></button>
          ${msg.role === 'ciel' ? `<button class="msg-action-btn btn-speak" title="Speak message"><i class="fas fa-volume-up"></i></button>` : ''}
        </div>
      </div>
    `;

    // Hook buttons
    row.querySelector('.btn-copy').addEventListener('click', () => {
      navigator.clipboard.writeText(msg.content);
      showToast('Copied to clipboard', 'success');
    });

    const speakBtn = row.querySelector('.btn-speak');
    if (speakBtn) {
      speakBtn.addEventListener('click', () => speakText(msg.content));
    }

    // Enhance code blocks with Run & Send to IDE
    enhanceCodeBlocks(row);

    feed.appendChild(row);
    updateWelcomeHeroVisibility();
    scrollChatToBottom();
    renderMiniMessage(msg);
    return row;
  }

  function enhanceCodeBlocks(container) {
    container.querySelectorAll('pre code').forEach((block) => {
      hljs.highlightElement(block);
      const pre = block.parentElement;
      if (pre.parentElement && pre.parentElement.classList.contains('code-block-wrapper')) return;

      const wrapper = document.createElement('div');
      wrapper.className = 'code-block-wrapper';
      
      const lang = block.className.replace('hljs', '').replace('language-', '').trim() || 'code';
      const header = document.createElement('div');
      header.className = 'code-header';
      header.innerHTML = `
        <span><i class="fas fa-code"></i> ${lang}</span>
        <div class="code-actions">
          <button class="code-btn btn-code-copy"><i class="far fa-copy"></i> Copy</button>
        </div>
      `;

      pre.parentNode.insertBefore(wrapper, pre);
      wrapper.appendChild(header);
      wrapper.appendChild(pre);

      header.querySelector('.btn-code-copy').addEventListener('click', () => {
        navigator.clipboard.writeText(block.innerText);
        showToast('Code copied!', 'success');
      });
    });
  }

  async function sendChatMessage(promptText = null) {
    const input = $('chat-input');
    let text = (promptText || input.value).trim();
    if (!text || state.isGenerating) return;
    hideSlashCmdPopup();

    // Handle /remember <fact> directly
    if (/^\/remember\s+/i.test(text)) {
      const fact = text.replace(/^\/remember\s+/i, '').trim();
      input.value = '';
      input.style.height = 'auto';
      if (fact) {
        try {
          const res = await fetch('/api/memory', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ fact, category: 'preference' })
          });
          if (res.ok) {
            showToast('Saved to Ciel Memory', 'success');
            if (typeof loadMemories === 'function') loadMemories();
          } else {
            showToast('Failed to save memory', 'error');
          }
        } catch (e) {
          showToast('Memory save error', 'error');
        }
      }
      return;
    }

    // Expand slash-command shortcuts
    if (/^\/canva\s+/i.test(text)) {
      const topic = text.replace(/^\/canva\s+/i, '').trim();
      text = `Create a Canva presentation about ${topic}`;
    } else if (/^\/automate\s+/i.test(text)) {
      const goal = text.replace(/^\/automate\s+/i, '').trim();
      text = `Automate this workflow for me: ${goal}`;
    } else {
      const slashExpansions = {
        '/brief': 'Summarize my active tasks and check workstation system telemetry.',
        '/screen': 'Take a screenshot of my screen and summarize what I am currently working on.',
        '/focus': 'enable focus mode',
        '/gmail': 'check my gmail inbox',
        '/calendar': 'check my google calendar for today'
      };
      const lowerCmd = text.toLowerCase();
      if (lowerCmd.startsWith('/gdoc ')) {
        text = `Create a Google Doc with these notes: ${text.slice(6).trim()}`;
      } else if (slashExpansions[lowerCmd]) {
        text = slashExpansions[lowerCmd];
      }
    }

    input.value = '';
    input.style.height = 'auto';

    // Add user message to UI (with optional screen snip attachment)
    const attachedImg = state.attachedImage;
    const userMsg = { id: Date.now(), role: 'user', content: text, image: attachedImg };
    state.messages.push(userMsg);
    renderMessage(userMsg);
    removeAttachment();

    // Prepare Ciel response placeholder
    const cielMsgId = Date.now() + 1;
    const cielMsg = { id: cielMsgId, role: 'ciel', content: '', toolCalls: [] };
    state.messages.push(cielMsg);
    const cielRow = renderMessage(cielMsg);
    const msgBody = cielRow.querySelector('.msg-body');
    const toolContainer = cielRow.querySelector('.tool-calls-container');
    if (msgBody) {
      msgBody.innerHTML = '<span class="ciel-thinking-dots">Analyzing<span class="dot">.</span><span class="dot">.</span><span class="dot">.</span></span>';
    }

    // UI state adjustments with Border Beam (Libraries.dev)
    state.isGenerating = true;
    setCoreState('composing');
    const compGlass = $('composer-glass');
    if (compGlass) compGlass.classList.add('beam-active');
    $('btn-send-chat').style.display = 'none';
    $('btn-stop-chat').style.display = 'flex';

    abortController = new AbortController();

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream'
        },
        body: JSON.stringify({
          messages: state.messages.filter(m => !m.wasAborted && (m.role !== 'ciel' || (m.content && m.content.trim()))).map(m => ({ role: m.role === 'ciel' ? 'assistant' : 'user', content: m.content })), 
          images: attachedImg ? [attachedImg] : [],
          model: state.selectedModel,
          agent_mode: state.agentMode,
          assistant_mode: state.assistantMode,
          voice_mode: Boolean(state.ttsEnabled || state.wakeActive || state.continuousVoice)
        }),
        signal: abortController.signal
      });

      if (!response.ok) {
        throw new Error(`Server returned status ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop(); // keep partial chunk

        for (const line of lines) {
          let trimmed = line.trim();
          if (!trimmed || trimmed.startsWith(':')) continue; // skip comments / keepalives

          if (trimmed.startsWith('data:')) {
            trimmed = trimmed.slice(5).trim();
          }

          if (!trimmed || trimmed === '[DONE]') continue;

          try {
            const data = JSON.parse(trimmed);

            // Handle content token
            if (data.content) {
              cielMsg.content += data.content;
              msgBody.innerHTML = renderMarkdownSafely(cielMsg.content);
              scrollChatToBottom();
              const miniMsgRow = $('mini-msg-' + cielMsgId);
              if (miniMsgRow) {
                const miniBubble = miniMsgRow.querySelector('.mini-msg-bubble');
                if (miniBubble) {
                  miniBubble.textContent = cielMsg.content;
                  const miniFeed = $('mini-chat-feed');
                  if (miniFeed) miniFeed.scrollTop = miniFeed.scrollHeight;
                }
              }
            }

            // Handle tool execution result
            if (data.tool_result) {
              setCoreState('solving');
              const tName = data.tool_name || 'Subsystem Tool';
              const tArgs = data.tool_args ? (typeof data.tool_args === 'string' ? data.tool_args : JSON.stringify(data.tool_args)) : '';
              cielMsg.toolCalls.push({ name: tName, args: tArgs, result: data.tool_result });
              toolContainer.innerHTML += `
                <div class="tool-call-card has-border-beam beam-active">
                  <div class="border-beam-glow"></div>
                  <div class="tool-call-header">
                    <span><i class="fas fa-terminal"></i> ${escapeHtml(tName)}</span>
                    <span class="badge-success">Executed</span>
                  </div>
                  ${tArgs ? `<div class="tool-call-args" style="font-size: 11px; color: #94a3b8; font-family: monospace; margin: 4px 0;">${escapeHtml(tArgs)}</div>` : ''}
                  <div class="tool-call-result">→ ${escapeHtml(String(data.tool_result))}</div>
                </div>
              `;
              showActionHUD(tName, data.tool_result, data.step, data.max_steps);
            }

            // Handle routed model announcement
            if (data.routed_model) {
              showToast(`Task routed to: ${data.routed_model}`, 'info');
            }

          } catch (e) {
            // raw token text fallback if plain text
            cielMsg.content += trimmed;
            msgBody.innerHTML = renderMarkdownSafely(cielMsg.content);
          }
        }
      }

      // Format code blocks
      enhanceCodeBlocks(cielRow);

      // Auto speak if TTS is toggled on OR talk toggle is active
      if ((state.ttsEnabled || state.wakeActive) && cielMsg.content) {
        speakText(cielMsg.content);
      }

      // Save chat session
      saveCurrentChatSession();

    } catch (err) {
      if (err.name === 'AbortError') {
        cielMsg.wasAborted = true;
        userMsg.wasAborted = true;
        cielMsg.content = cielMsg.content ? (cielMsg.content + ' \n\n*[Generation stopped]*') : '*[Generation cancelled by Master]*';
        msgBody.innerHTML = renderMarkdownSafely(cielMsg.content);
        // Prune both the cancelled user question and assistant placeholder from state.messages
        // so Ollama will never receive the cancelled question on the next turn!
        const cIdx = state.messages.indexOf(cielMsg);
        if (cIdx !== -1) state.messages.splice(cIdx, 1);
        const uIdx = state.messages.indexOf(userMsg);
        if (uIdx !== -1) state.messages.splice(uIdx, 1);
      } else {
        cielMsg.content += `

⚠️ **Error**: ${err.message}`;
        msgBody.innerHTML = renderMarkdownSafely(cielMsg.content);
        showToast('Chat error: ' + err.message, 'error');
      }
    } finally {
      state.isGenerating = false;
      setCoreState('breathing');
      const compGlass = $('composer-glass');
      if (compGlass) compGlass.classList.remove('beam-active');
      $('btn-send-chat').style.display = 'flex';
      $('btn-stop-chat').style.display = 'none';
      abortController = null;
    }
  }

  async function stopGeneration() {
    if (abortController) {
      abortController.abort();
    }
    try {
      fetch('/api/chat/abort', { method: 'POST' }).catch(() => {});
    } catch (e) {}
  }

  async function saveCurrentChatSession() {
    try {
      const firstUser = state.messages.find(m => m.role === 'user');
      const title = (firstUser?.content || state.messages[0]?.content || 'New Conversation').slice(0, 42);
      await fetch(`/api/chats/${state.currentChatId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          id: state.currentChatId,
          messages: state.messages,
          title
        })
      });
      loadSidebarChats();
    } catch (e) {}
  }

  async function loadSidebarChats() {
    const listEl = $('sidebar-chats-list');
    if (!listEl) return;
    try {
      const res = await fetch('/api/chats');
      if (!res.ok) return;
      const data = await res.json();
      const chats = (data.chats || []).slice(0, 15);
      listEl.innerHTML = '';
      if (!chats.length) {
        listEl.innerHTML = '<div class="sidebar-chats-empty">No saved conversations yet</div>';
        return;
      }
      chats.forEach(c => {
        const item = document.createElement('div');
        item.className = `sidebar-chat-item ${c.id === state.currentChatId ? 'active' : ''}`;
        item.title = c.title || c.id;
        item.innerHTML = `
          <span class="sidebar-chat-title">${escapeHtml(c.title || 'New Conversation')}</span>
          <button class="sidebar-chat-del" type="button" title="Delete conversation"><i class="fas fa-trash-alt"></i></button>
        `;
        item.addEventListener('click', (e) => {
          if (e.target.closest('.sidebar-chat-del')) return;
          loadChatSession(c.id);
          switchView('chat');
        });
        item.querySelector('.sidebar-chat-del').addEventListener('click', async (e) => {
          e.stopPropagation();
          if (confirm('Delete this conversation?')) {
            await fetch(`/api/chats/${c.id}`, { method: 'DELETE' });
            showToast('Conversation deleted', 'info');
            if (c.id === state.currentChatId) createNewChat(true);
            loadSidebarChats();
          }
        });
        listEl.appendChild(item);
      });
    } catch (e) {}
  }

  async function createNewChat(silent = false) {
    state.currentChatId = 'chat_' + Date.now();
    state.messages = [];
    if ($('chat-feed')) $('chat-feed').innerHTML = '';
    updateWelcomeHeroVisibility();
    loadSidebarChats();
    if (!silent) showToast('Started new conversation', 'info');
  }

  // --- CHAT HISTORY MODAL ---
  async function openChatHistory() {
    const modal = $('history-modal');
    const container = $('history-list-container');
    container.innerHTML = '<div style="padding: 20px; text-align: center;"><i class="fas fa-spinner fa-spin"></i> Loading conversations...</div>';
    modal.classList.add('active');

    try {
      const res = await fetch('/api/chats');
      const data = await res.json();
      const chats = data.chats || [];
      container.innerHTML = '';

      if (!chats.length) {
        container.innerHTML = '<div class="text-muted" style="padding: 30px; text-align: center;">No saved conversations found.</div>';
        return;
      }

      chats.forEach(c => {
        const item = document.createElement('div');
        item.className = `history-item ${c.id === state.currentChatId ? 'active' : ''}`;
        item.innerHTML = `
          <div>
            <div class="history-title">${escapeHtml(c.title || c.id)}</div>
            <div class="history-meta">${c.message_count || 0} messages · ${c.updated_at ? c.updated_at.slice(0, 16).replace('T', ' ') : ''}</div>
          </div>
          <button class="ide-action-btn btn-del-chat" style="color: var(--rose);" data-id="${c.id}"><i class="fas fa-trash-alt"></i></button>
        `;

        item.addEventListener('click', (e) => {
          if (e.target.closest('.btn-del-chat')) return;
          loadChatSession(c.id);
          modal.classList.remove('active');
        });

        item.querySelector('.btn-del-chat').addEventListener('click', async (e) => {
          e.stopPropagation();
          if (confirm('Delete this conversation?')) {
            await fetch(`/api/chats/${c.id}`, { method: 'DELETE' });
            showToast('Conversation deleted', 'info');
            if (c.id === state.currentChatId) createNewChat(true);
            openChatHistory();
            loadSidebarChats();
          }
        });

        container.appendChild(item);
      });
    } catch (e) {
      container.innerHTML = `<div style="color: var(--rose); padding: 20px;">Failed to load history: ${e}</div>`;
    }
  }

  async function loadChatSession(chatId) {
    try {
      const res = await fetch(`/api/chats/${chatId}`);
      const data = await res.json();
      const chatObj = (data && data.chat) ? data.chat : data;
      const msgs = chatObj && Array.isArray(chatObj.messages) ? chatObj.messages : null;
      if (msgs) {
        state.currentChatId = chatId;
        state.messages = msgs.map((m, idx) => ({
          ...m,
          id: m.id || (Date.now() + idx),
          role: (m.role === 'assistant' || m.role === 'ciel') ? 'ciel' : 'user'
        }));
        $('chat-feed').innerHTML = '';
        const miniFeed = $('mini-chat-feed');
        if (miniFeed) miniFeed.innerHTML = '';
        state.messages.forEach(m => renderMessage(m));
        updateWelcomeHeroVisibility();
        loadSidebarChats();
        showToast('Loaded conversation: ' + (chatObj.title || chatId), 'success');
      } else {
        showToast('Conversation could not be found', 'warning');
      }
    } catch (e) {
      showToast('Failed to load conversation: ' + e, 'error');
    }
  }

  // --- TTS & AUDIO SPEECH ---
  let ttsRequestSeq = 0;

  function extractSpeakableSummary(rawText, maxChars = 360) {
    let cleanText = (rawText || '')
      .replace(/```tool[\s\S]*?```/gi, '')
      .replace(/\{[\s\S]*?"tool"[\s\S]*?\}/gi, '')
      .replace(/```[\s\S]*?```/g, ' Code block generated. ')
      .replace(/\[(?:Report|Notice|Analysis|Executive Summary|MANAS CIEL[^\]]*)\]:?/gi, '')
      .replace(/[#*`_~><|]/g, '')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/\s+/g, ' ')
      .trim();
    if (!cleanText) return '';
    if (cleanText.length <= maxChars) return cleanText;

    // Truncate cleanly on sentence boundaries instead of chopping mid-word
    const sentences = cleanText.split(/(?<=[.!?])\s+/);
    let acc = '';
    for (const s of sentences) {
      if ((acc + ' ' + s).trim().length <= maxChars) {
        acc = (acc + ' ' + s).trim();
      } else {
        break;
      }
    }
    return acc || (cleanText.slice(0, maxChars).replace(/\s+\S*$/, '') + '.');
  }

  async function speakText(text, force = false, options = {}) {
    if (!text || (!force && !state.ttsEnabled && !state.wakeActive)) return;
    const mySeq = ++ttsRequestSeq;
    try {
      // Cancel any active follow-up listen window while Ciel prepares to speak
      cancelVoiceFollowupWindow(true);

      if (state.currentAudio) {
        try { state.currentAudio.pause(); } catch(e) {}
        state.currentAudio = null;
      }
      const cleanText = extractSpeakableSummary(text, force ? 200 : 360);
      if (!cleanText) return;

      // Pause background wake engine during TTS synthesis & playback to prevent speaker self-echo
      if (state.wakeActive) {
        fetch('/api/voice/pause_wake', { method: 'POST' }).catch(() => {});
      }

      const res = await fetch('/api/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: cleanText })
      });
      const data = await res.json();

      // Discard if a newer TTS request superseded this one while synthesizing
      if (mySeq !== ttsRequestSeq) return;

      if (data.status === 'success' && data.audio_url && (force || state.ttsEnabled || state.wakeActive)) {
        const audio = new Audio(data.audio_url);
        state.currentAudio = audio;
        const onSpeechDone = () => {
          if (state.currentAudio === audio) state.currentAudio = null;
          if (options.skipFollowup || isConfirmingCommand) {
            if (state.wakeActive && !isConfirmingCommand) {
              fetch('/api/voice/resume_wake', { method: 'POST' }).catch(() => {});
            }
            return;
          }
          if (state.continuousVoice || state.wakeActive) {
            startVoiceFollowupWindow();
          } else if (state.wakeActive) {
            fetch('/api/voice/resume_wake', { method: 'POST' }).catch(() => {});
          }
        };
        audio.onended = onSpeechDone;
        audio.onerror = onSpeechDone;
        audio.play().catch(e => {
          console.warn('Audio play prevented:', e);
          onSpeechDone();
        });
      } else if (state.wakeActive) {
        fetch('/api/voice/resume_wake', { method: 'POST' }).catch(() => {});
      }
    } catch (e) {
      console.warn('TTS error:', e);
      if (state.wakeActive) {
        fetch('/api/voice/resume_wake', { method: 'POST' }).catch(() => {});
      }
    }
  }

  function initTts() {
    const saved = localStorage.getItem('ciel_tts_enabled');
    state.ttsEnabled = (saved === 'true');
    const btn = $('btn-toggle-tts');
    if (btn) btn.classList.toggle('active', state.ttsEnabled);
    const miniBtn = $('btn-mini-tts');
    if (miniBtn) miniBtn.classList.toggle('active', state.ttsEnabled);
  }

  function toggleTts() {
    state.ttsEnabled = !state.ttsEnabled;
    localStorage.setItem('ciel_tts_enabled', state.ttsEnabled ? 'true' : 'false');
    const btn = $('btn-toggle-tts');
    if (btn) btn.classList.toggle('active', state.ttsEnabled);
    if (!state.ttsEnabled && state.currentAudio) {
      try { state.currentAudio.pause(); state.currentAudio = null; } catch(e) {}
    }
    showToast(state.ttsEnabled ? 'Voice Responses ON' : 'Voice Responses Muted', 'info');
  }


  // =========================================================================
  // VOICE COMMAND CONFIRMATION FLOW
  // =========================================================================
  let pendingConfirmationCommand = null;
  let isConfirmingCommand = false;
  let confirmListenAbort = null;

  function closeConfirmationModal() {
    isConfirmingCommand = false;
    if (confirmListenAbort) {
      try { confirmListenAbort.abort(); } catch(e) {}
      confirmListenAbort = null;
    }
    const modal = $('command-confirm-modal');
    if (modal) modal.classList.remove('active');
  }

  function promptCommandConfirmation(command) {
    if (!command || !command.trim()) return;
    const cleanCmd = command.trim();
    pendingConfirmationCommand = cleanCmd;
    isConfirmingCommand = true;

    const modal = $('command-confirm-modal');
    const textEl = $('confirm-command-text');
    const subText = $('confirm-status-subtext');
    if (textEl) textEl.textContent = `"${cleanCmd}"`;
    if (subText) subText.innerHTML = '<i class="fas fa-microphone-lines" style="animation: pulseRec 1.2s infinite;"></i> <span>Listening for "Yes" to execute, or "No" if incorrect...</span>';
    if (modal) modal.classList.add('active');

    // Ciel verbally asks to confirm
    speakText(`Did you say: "${cleanCmd}"? Please confirm: say yes to execute, or say no if incorrect.`, true);

    // Automatically listen for confirmation answer after question finishes
    setTimeout(() => {
      if (isConfirmingCommand) {
        listenForConfirmationAnswer();
      }
    }, 2800);
  }

  async function listenForConfirmationAnswer() {
    if (!isConfirmingCommand) return;
    confirmListenAbort = new AbortController();

    try {
      const res = await fetch('/api/voice/listen_once', { 
        method: 'POST',
        signal: confirmListenAbort.signal 
      });
      if (!res.ok) return;
      const data = await res.json();
      if (!isConfirmingCommand) return;

      const answer = (data.transcript || '').toLowerCase().trim();
      const subText = $('confirm-status-subtext');

      if (!answer) {
        if (subText) subText.innerHTML = '<span>No response heard. Please say "Yes" or "No", or click below.</span>';
        return;
      }

      const positiveWords = ['yes', 'yeah', 'yep', 'correct', 'confirm', 'do it', 'right', 'sure', 'proceed', 'go ahead', 'okay', 'ok', 'execute', 'yup', 'aye'];
      const negativeWords = ['no', 'nope', 'wrong', 'not right', 'incorrect', 'cancel', 'stop', 'negative', 'false', 'nah', 'not that'];

      const isPositive = positiveWords.some(w => answer.includes(w));
      const isNegative = negativeWords.some(w => answer.includes(w));

      if (isPositive && !isNegative) {
        handleConfirmedCommand();
      } else if (isNegative) {
        handleRejectedCommand();
      } else {
        if (subText) subText.innerHTML = `<span>Heard "${answer}". Please say "Yes" to execute or "No" to re-prompt.</span>`;
        speakText(`I heard "${answer}". Is that a yes or a no, Master?`, true);
        setTimeout(() => {
          if (isConfirmingCommand) listenForConfirmationAnswer();
        }, 2200);
      }
    } catch (e) {
      if (e.name !== 'AbortError') console.warn('Confirmation listen error:', e);
    }
  }

  function handleConfirmedCommand() {
    const cmd = pendingConfirmationCommand;
    closeConfirmationModal();
    if (cmd) {
      playAudioChime();
      $('chat-input').value = cmd;
      sendChatMessage(cmd);
      showToast(`Executing confirmed command: "${cmd}"`, 'success');
    }
  }

  function handleRejectedCommand() {
    closeConfirmationModal();
    speakText('Understood. What is the correct command, Master?', true);
    showToast('Command cancelled. Please speak the correct command...', 'info');

    // Wait for question to finish speaking, then open mic to capture the correct command
    setTimeout(async () => {
      try {
        const res = await fetch('/api/voice/listen_once', { method: 'POST' });
        if (res.ok) {
          const data = await res.json();
          const newCmd = (data.transcript || '').trim();
          if (newCmd && newCmd.length >= 2) {
            promptCommandConfirmation(newCmd);
          } else {
            showToast('No speech detected', 'info');
            speakText('I did not catch that, Master. Whenever you are ready, please ask again.', true);
          }
        }
      } catch (e) {
        console.warn('Re-listen error:', e);
      }
    }, 2600);
  }


  // --- VOICE CAPTURE (MIC) WITH VOICE GLOW ---
  let listenAbortController = null;

  async function triggerVoiceInput() {
    // Stop any playing TTS audio so user can barge in immediately
    if (state.currentAudio) {
      try { state.currentAudio.pause(); } catch (e) {}
      state.currentAudio = null;
    }

    // Toggle behavior: If already listening (either manual mic or follow-up window), clicking again stops immediately
    if (state.isListening) {
      cancelVoiceFollowupWindow(true);
      if (listenAbortController) {
        try { listenAbortController.abort(); } catch(e) {}
        listenAbortController = null;
      }
      fetch('/api/voice/listen_cancel', { method: 'POST' }).catch(() => {});
      state.isListening = false;
      setCoreState('breathing');
      const voiceGlow = $('voice-glow-beam');
      if (voiceGlow) voiceGlow.classList.remove('active');
      const voiceModal = $('voice-modal');
      if (voiceModal) voiceModal.classList.remove('active');
      const micBtn = $('btn-mic');
      if (micBtn) micBtn.classList.remove('recording');
      const compMicBtn = $('btn-composer-mic');
      if (compMicBtn) compMicBtn.classList.remove('recording');
      const miniMicBtn = $('btn-mini-mic');
      if (miniMicBtn) miniMicBtn.classList.remove('recording');
      const miniWave = $('mini-wave-bars');
      if (miniWave) miniWave.classList.remove('active');
      showToast('Voice listening stopped', 'info');
      if (state.wakeActive) {
        fetch('/api/voice/resume_wake', { method: 'POST' }).catch(() => {});
      }
      return;
    }

    state.isListening = true;
    setCoreState('listening');
    listenAbortController = new AbortController();

    const voiceGlow = $('voice-glow-beam');
    if (voiceGlow) voiceGlow.classList.add('active');
    const voiceModal = $('voice-modal');
    if (voiceModal) voiceModal.classList.add('active');

    const micBtn = $('btn-mic');
    if (micBtn) micBtn.classList.add('recording');
    const compMicBtn = $('btn-composer-mic');
    if (compMicBtn) compMicBtn.classList.add('recording');
    const miniMicBtn = $('btn-mini-mic');
    if (miniMicBtn) miniMicBtn.classList.add('recording');
    const miniWave = $('mini-wave-bars');
    if (miniWave) miniWave.classList.add('active');

    try {
      const res = await fetch('/api/voice/listen_once', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ timeout_sec: 4.5 }),
        signal: listenAbortController.signal
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      if (data.status === 'success' && data.transcript) {
        const spoken = data.transcript.trim();
        $('chat-input').value = spoken;
        $('chat-input').focus();
        playAudioChime();
        if (state.handsfreeDirectAction !== false) {
          showToast(`Heard: "${spoken}"`, 'success');
          sendChatMessage(spoken);
        } else {
          showToast(`Heard: "${spoken}"`, 'success');
          promptCommandConfirmation(spoken);
        }
      } else {
        showToast('No speech detected', 'info');
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        showToast('Voice capture: ' + err.message, 'error');
      }
    } finally {
      state.isListening = false;
      listenAbortController = null;
      if (!state.isGenerating) setCoreState('breathing');
      if (voiceGlow) voiceGlow.classList.remove('active');
      if (voiceModal) voiceModal.classList.remove('active');
      if (micBtn) micBtn.classList.remove('recording');
      if (compMicBtn) compMicBtn.classList.remove('recording');
      const miniMicBtnFin = $('btn-mini-mic');
      if (miniMicBtnFin) miniMicBtnFin.classList.remove('recording');
      const miniWaveFin = $('mini-wave-bars');
      if (miniWaveFin) miniWaveFin.classList.remove('active');
    }
  }

  // --- WAKE WORD CONTROLLER & POLLER ---
  let isTogglingWake = false;
  let lastWakeToggleTime = 0;
  let pendingWakeTarget = null;

  function updateWakeUI(active) {
    state.wakeActive = !!active;
    const btn = $('btn-toggle-wake');
    if (btn) {
      btn.classList.toggle('active', state.wakeActive);
      btn.title = state.wakeActive 
        ? "Wake Word 'Hey Ciel': ACTIVE (Click to Pause)" 
        : "Wake Word 'Hey Ciel': PAUSED (Click to Activate)";
    }
    const miniWakeBtn = $('btn-mini-wake');
    if (miniWakeBtn) {
      miniWakeBtn.classList.toggle('active', state.wakeActive);
      miniWakeBtn.title = state.wakeActive
        ? "Wake Word 'Hey Ciel': ACTIVE (Click to Pause)"
        : "Wake Word 'Hey Ciel': PAUSED (Click to Activate)";
    }
  }

  async function checkWakeState() {
    try {
      const res = await fetch('/api/voice/wake_status');
      if (res.ok) {
        const data = await res.json();
        // Don't override if user recently clicked toggle (< 4.0s)
        if (Date.now() - lastWakeToggleTime > 4000) {
          updateWakeUI(data.wake_active);
          if (data.wake_active && !wakePollTimer) {
            wakePollTimer = setInterval(pollWakeWord, 1000);
          } else if (!data.wake_active && wakePollTimer) {
            clearInterval(wakePollTimer);
            wakePollTimer = null;
          }
        }
      }
    } catch(e) {}
  }

  async function pollWakeWord() {
    if (!state.wakeActive) {
      if (wakePollTimer) { clearInterval(wakePollTimer); wakePollTimer = null; }
      return;
    }
    try {
      const res = await fetch('/api/voice/wake_poll');
      if (!res.ok) return;
      const data = await res.json();
      
      // Update UI if changed from external source (e.g. System Tray menu) and user didn't just click (< 4.0s)
      if (typeof data.wake_active === 'boolean' && Date.now() - lastWakeToggleTime > 4000) {
        if (data.wake_active !== state.wakeActive) {
          updateWakeUI(data.wake_active);
          localStorage.setItem('ciel_wake_enabled', data.wake_active ? 'true' : 'false');
          if (!data.wake_active && wakePollTimer) {
            clearInterval(wakePollTimer);
            wakePollTimer = null;
            return;
          }
        }
      }

      if (state.wakeActive && data.status === 'event' && data.event) {
        if (document.hidden || !document.hasFocus()) {
          fetch('/api/system/summon', { method: 'POST' }).catch(() => {});
        }
        const directive = (data.event.directive || '').trim();
        if (directive && directive.length >= 2) {
          playAudioChime();
          if (state.handsfreeDirectAction !== false) {
            showToast(`[Hands-Free] "${directive}"`, 'success');
            const input = $('chat-input');
            if (input) input.value = directive;
            sendChatMessage(directive);
          } else {
            showToast(`Wake directive: "${directive}"`, 'info');
            promptCommandConfirmation(directive);
          }
        } else {
          playAudioChime();
          showToast('Yes, Master? Listening...', 'info');
          triggerVoiceInput();
        }
      }
    } catch(e) {}
  }

  async function toggleWakeWord() {
    const target = !state.wakeActive;
    lastWakeToggleTime = Date.now();

    // 1. Instant optimistic UI feedback — unifies Wake Word + TTS + Continuous Follow-Up
    updateWakeUI(target);
    localStorage.setItem('ciel_wake_enabled', target ? 'true' : 'false');
    if (target) {
      state.ttsEnabled = true;
      state.continuousVoice = true;
      localStorage.setItem('ciel_tts_enabled', 'true');
      localStorage.setItem('ciel_continuous_voice', 'true');
      const ttsBtn = $('btn-toggle-tts');
      if (ttsBtn) ttsBtn.classList.add('active');
      const miniTtsBtn = $('btn-mini-tts');
      if (miniTtsBtn) miniTtsBtn.classList.add('active');
      const contBtn = $('btn-toggle-continuous');
      if (contBtn) contBtn.classList.add('active');
      speakText('Voice conversation active. I am listening, Master.', true, { skipFollowup: true });
    } else {
      cancelVoiceFollowupWindow(true);
      speakText('Voice paused.', true, { skipFollowup: true });
    }
    showToast(target ? 'Wake word "Hey Ciel" Active' : 'Wake word paused', target ? 'success' : 'info');

    // 2. Manage polling timer immediately
    if (target) {
      if (!wakePollTimer) wakePollTimer = setInterval(pollWakeWord, 1000);
    } else {
      if (wakePollTimer) { clearInterval(wakePollTimer); wakePollTimer = null; }
    }

    // 3. Queue network synchronization to prevent concurrent HTTP races
    if (isTogglingWake) {
      pendingWakeTarget = target;
      return;
    }

    isTogglingWake = true;
    try {
      let desired = target;
      while (true) {
        const res = await fetch('/api/voice/wake_toggle', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enable: desired })
        });
        const data = await res.json();
        if (typeof data.wake_active === 'boolean') {
          if (pendingWakeTarget === null) {
            updateWakeUI(data.wake_active);
            localStorage.setItem('ciel_wake_enabled', data.wake_active ? 'true' : 'false');
          }
        }
        if (pendingWakeTarget !== null) {
          desired = pendingWakeTarget;
          pendingWakeTarget = null;
        } else {
          break;
        }
      }
    } catch (e) {
      updateWakeUI(!target);
      localStorage.setItem('ciel_wake_enabled', (!target) ? 'true' : 'false');
      showToast('Wake toggle network error', 'error');
    } finally {
      isTogglingWake = false;
    }
  }

  // --- TASKS CENTER LOGIC ---
  let taskPollTimer = null;

  function formatTaskOutput(val) {
    if (val == null) return '';
    if (typeof val === 'string') return val.trim();
    if (typeof val === 'object') {
      const picked = val.final_output || val.result || val.message || val.summary;
      if (typeof picked === 'string' && picked.trim()) return picked.trim();
      try {
        return JSON.stringify(val, null, 2);
      } catch (e) {
        return String(val);
      }
    }
    return String(val);
  }

  function scheduleTaskPoll(shouldPoll) {
    if (taskPollTimer) {
      clearTimeout(taskPollTimer);
      taskPollTimer = null;
    }
    if (shouldPoll) {
      taskPollTimer = setTimeout(() => {
        loadTasks();
      }, 2500);
    }
  }

  async function loadTasks() {
    try {
      const res = await fetch('/api/tasks');
      const data = await res.json();
      const tasks = data.tasks || [];
      state.tasks = tasks;

      const grid = $('tasks-grid');
      if (!grid) return;
      grid.innerHTML = '';

      if (!tasks.length) {
        grid.innerHTML = '<div class="text-muted" style="grid-column: 1/-1; padding: 40px; text-align: center;">No active background tasks.</div>';
        if ($('task-badge')) $('task-badge').style.display = 'none';
        scheduleTaskPoll(state.activeView === 'tasks');
        return;
      }

      const activeCount = tasks.filter(t => t.status === 'running' || t.status === 'queued').length;
      if ($('task-badge')) {
        if (activeCount > 0) {
          $('task-badge').textContent = activeCount;
          $('task-badge').style.display = 'block';
        } else {
          $('task-badge').style.display = 'none';
        }
      }

      tasks.forEach(task => {
        const card = document.createElement('div');
        card.className = 'task-card';
        const statusMsg = task.progress_message || task.message || task.task_type || task.id;
        const resultText = task.error ? `Error: ${task.error}` : formatTaskOutput(task.result);
        const resultHtml = resultText
          ? `<div class="task-result-box" style="margin-top:8px;padding:8px 10px;border-radius:8px;background:rgba(15,23,42,0.65);border:1px solid ${task.error ? 'rgba(248,113,113,0.35)' : 'rgba(56,189,248,0.18)'};font-size:11.5px;max-height:140px;overflow-y:auto;white-space:pre-wrap;color:${task.error ? '#fca5a5' : 'var(--text-secondary)'};">${escapeHtml(resultText.slice(0, 1200))}</div>`
          : '';
        const isActive = task.status === 'running' || task.status === 'queued';
        card.innerHTML = `
          <div class="task-card-header">
            <span class="task-type-badge">${escapeHtml(task.task_type || 'task')}</span>
            <span class="task-status-pill ${escapeHtml(task.status)}">${escapeHtml(task.status)}</span>
          </div>
          <div class="task-msg-preview">${escapeHtml(statusMsg)}</div>
          <div class="task-progress-bar">
            <div class="task-progress-fill" style="width: ${task.progress || 0}%"></div>
          </div>
          ${resultHtml}
          <div class="task-card-footer">
            <span>Progress: ${task.progress || 0}%${task.duration_seconds != null ? ` · ${task.duration_seconds}s` : ''}</span>
            ${isActive ? `<button class="btn-cancel-task" data-id="${escapeHtml(task.id)}"><i class="fas fa-stop"></i> Cancel</button>` : ''}
          </div>
        `;

        const cancelBtn = card.querySelector('.btn-cancel-task');
        if (cancelBtn) {
          cancelBtn.addEventListener('click', async (e) => {
            e.stopPropagation();
            await fetch(`/api/tasks/${task.id}/cancel`, { method: 'POST' });
            showToast('Cancelled task ' + task.id, 'info');
            loadTasks();
          });
        }

        grid.appendChild(card);
      });

      scheduleTaskPoll(activeCount > 0 || state.activeView === 'tasks');
    } catch (e) {
      console.warn('Error loading tasks:', e);
    }
  }

  // --- AUTOMATION WORKFLOWS, PIPELINES, SCHEDULER & CONNECTORS ---
  async function loadAutomations() {
    const grid = $('automations-grid');
    const schedSel = $('sched-automation-select');
    if (!grid && !schedSel) return;
    try {
      const res = await fetch('/api/automations');
      const data = await res.json();
      const items = data.automations || [];
      if (schedSel) {
        schedSel.innerHTML = items.map(a => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.name)}</option>`).join('');
      }
      if (grid) {
        grid.innerHTML = items.map(a => {
          const stepLabel = Array.isArray(a.steps) && a.steps.length
            ? (a.steps.length === 1 ? '1 STEP' : `${a.steps.length} STEPS`)
            : '';
          const stepBadge = stepLabel
            ? `<span class="badge-ready" style="font-size:10px;">${stepLabel}</span>` : '';
          return `
          <div class="task-card">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:6px;">
              <span style="font-weight:700; color:#fff;"><i class="fas ${escapeHtml(a.icon || 'fa-robot')}" style="color:var(--cyan); margin-right:6px;"></i>${escapeHtml(a.name)}</span>
              <div style="display:flex; align-items:center; gap:4px; flex-shrink:0;"><span class="badge-ready" style="font-size:10px;">${escapeHtml((a.category || 'custom').toUpperCase())}</span>${stepBadge}</div>
            </div>
            <p style="font-size:12px; color:var(--text-muted); margin-bottom:12px;">${escapeHtml(a.description || a.prompt)}</p>
            <div style="display:flex; gap:8px;">
              <button class="ide-action-btn primary btn-run-auto" data-prompt="${escapeHtml(a.prompt)}" data-id="${escapeHtml(a.id)}" data-has-steps="${Array.isArray(a.steps) && a.steps.length ? '1' : '0'}">
                <i class="fas fa-play"></i> Run
              </button>
              ${!a.builtin ? `<button class="ide-action-btn btn-del-auto" data-id="${escapeHtml(a.id)}"><i class="fas fa-trash"></i></button>` : ''}
            </div>
          </div>`;
        }).join('');

        grid.querySelectorAll('.btn-run-auto').forEach(btn => {
          btn.addEventListener('click', async () => {
            let p = btn.dataset.prompt || '';
            let topic = ($('canva-topic-input')?.value || '').trim();
            if (p.includes('{topic}')) {
              topic = topic || prompt('Presentation topic:');
              if (!topic) return;
              p = p.replace('{topic}', topic);
            }
            if (btn.dataset.hasSteps === '1') {
              const r = await fetch(`/api/automations/${encodeURIComponent(btn.dataset.id)}/run`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ topic })
              });
              const d = await r.json();
              if (r.ok) {
                showToast(d.message || 'Pipeline started in background!', 'success');
                switchView('tasks');
                return;
              }
            }
            switchView('chat');
            sendChatMessage(p);
          });
        });

        grid.querySelectorAll('.btn-del-auto').forEach(btn => {
          btn.addEventListener('click', async () => {
            await fetch(`/api/automations/${encodeURIComponent(btn.dataset.id)}`, { method: 'DELETE' });
            loadAutomations();
          });
        });
      }
    } catch (e) {
      console.warn('Automations load error:', e);
    }
  }

  async function saveNewAutomation() {
    const name = ($('new-auto-name')?.value || '').trim();
    const promptText = ($('new-auto-prompt')?.value || '').trim();
    const stepsRaw = ($('new-auto-steps')?.value || '').trim();
    const steps = stepsRaw ? stepsRaw.split('\n').map(s => s.trim()).filter(Boolean) : undefined;
    if (!name || (!promptText && (!steps || !steps.length))) {
      showToast('Enter a routine name and action prompt or pipeline steps.', 'warning');
      return;
    }
    const res = await fetch('/api/automations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, prompt: promptText, steps, category: steps && steps.length > 1 ? 'pipeline' : 'custom' })
    });
    if (res.ok) {
      if ($('new-auto-name')) $('new-auto-name').value = '';
      if ($('new-auto-prompt')) $('new-auto-prompt').value = '';
      if ($('new-auto-steps')) $('new-auto-steps').value = '';
      showToast('Automation routine saved!', 'success');
      loadAutomations();
    } else {
      showToast('Failed to save routine.', 'error');
    }
  }

  async function previewCanvaOutline() {
    const topic = ($('canva-topic-input')?.value || '').trim();
    const box = $('canva-outline-preview');
    if (!topic) {
      showToast('Enter a presentation topic first.', 'warning');
      return;
    }
    const num_slides = Number($('canva-slides-input')?.value || 8);
    const style = ($('canva-style-input')?.value || '').trim();
    if (box) {
      box.style.display = 'block';
      box.textContent = 'Planning slide outline locally...';
    }
    try {
      const res = await fetch('/api/canva/outline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic, num_slides, style })
      });
      const data = await res.json();
      if (box && data.outline) {
        box.textContent = data.outline.formatted || JSON.stringify(data.outline.slides, null, 2);
      }
    } catch (e) {
      if (box) box.textContent = 'Could not preview outline: ' + e;
    }
  }

  async function runCanvaBuilder() {
    const topic = ($('canva-topic-input')?.value || '').trim();
    if (!topic) {
      showToast('Enter a presentation topic first.', 'warning');
      return;
    }
    const num_slides = Number($('canva-slides-input')?.value || 8);
    const style = ($('canva-style-input')?.value || '').trim();
    try {
      const res = await fetch('/api/canva/presentation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic, num_slides, style })
      });
      const data = await res.json();
      if (res.ok) {
        showToast(data.message || 'Canva hybrid builder started!', 'success');
        switchView('tasks');
        return;
      }
    } catch (_) {}
    const styleNote = style ? ` with a ${style} style` : '';
    switchView('chat');
    sendChatMessage(`Create a Canva presentation about ${topic} with ${num_slides} slides${styleNote}`);
  }

  async function loadSchedules() {
    const list = $('schedules-list');
    if (!list) return;
    try {
      const res = await fetch('/api/schedules');
      const data = await res.json();
      const items = data.schedules || [];
      if (!items.length) {
        list.innerHTML = '<div style="font-size:11px; color:var(--text-muted);">No scheduled routines yet.</div>';
        return;
      }
      list.innerHTML = items.map(s => {
        const when = s.frequency === 'interval' ? `Every ${s.interval_minutes}m` : `${s.frequency} @ ${s.time_of_day}`;
        return `
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:6px 8px; background:rgba(255,255,255,0.04); border-radius:6px; font-size:12px;">
          <div>
            <strong>${escapeHtml(s.automation_name)}</strong>
            <span style="color:var(--text-muted); margin-left:6px;">${escapeHtml(when)} · ${escapeHtml(s.last_status || 'never')}</span>
          </div>
          <div style="display:flex; gap:4px;">
            <button class="ide-action-btn btn-toggle-sched" data-id="${escapeHtml(s.id)}">${s.enabled ? 'Pause' : 'Resume'}</button>
            <button class="ide-action-btn btn-del-sched" data-id="${escapeHtml(s.id)}"><i class="fas fa-trash"></i></button>
          </div>
        </div>`;
      }).join('');
      list.querySelectorAll('.btn-toggle-sched').forEach(btn => {
        btn.addEventListener('click', async () => {
          await fetch(`/api/schedules/${encodeURIComponent(btn.dataset.id)}/toggle`, { method: 'POST' });
          loadSchedules();
        });
      });
      list.querySelectorAll('.btn-del-sched').forEach(btn => {
        btn.addEventListener('click', async () => {
          await fetch(`/api/schedules/${encodeURIComponent(btn.dataset.id)}`, { method: 'DELETE' });
          loadSchedules();
        });
      });
    } catch (e) {
      console.warn('Schedules load error:', e);
    }
  }

  async function addScheduleItem() {
    const automation_id = $('sched-automation-select')?.value;
    if (!automation_id) return;
    const frequency = $('sched-frequency')?.value || 'daily';
    const time_of_day = $('sched-time')?.value || '08:30';
    const interval_minutes = Number($('sched-interval')?.value || 60);
    const topic = ($('sched-topic')?.value || '').trim();
    const res = await fetch('/api/schedules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ automation_id, frequency, time_of_day, interval_minutes, topic })
    });
    if (res.ok) {
      showToast('Schedule added!', 'success');
      if ($('sched-topic')) $('sched-topic').value = '';
      loadSchedules();
    } else {
      showToast('Could not create schedule.', 'error');
    }
  }

  async function loadConnectorsStatus() {
    const el = $('connectors-status-line');
    if (!el) return;
    try {
      const res = await fetch('/api/connectors/status');
      const data = await res.json();
      const browserLabel = data.browser_executable ? `${data.browser_executable}${data.live_cdp_attached ? ' (CDP attached)' : ' (persistent profile)'}` : 'No Chromium browser found';
      el.textContent = `Browser: ${browserLabel} | Local .ics calendars: ${data.local_ics_count || 0}`;
    } catch (_) {
      el.textContent = 'Connectors ready (Brave/Chrome session + local .ics).';
    }
  }

  // --- MEMORY VAULT CLEAR LOGIC ---

  async function clearAllMemories() {
    if (!confirm('Are you sure you want to clear all stored memories?')) return;
    try {
      await fetch('/api/memory/clear', { method: 'POST' });
      showToast('All memories cleared', 'info');
      loadMemories();
    } catch (e) {
      showToast('Failed to clear memories: ' + e, 'error');
    }
  }

  // --- SETTINGS VIEW LOGIC & JARVIS AUTHORITY AUDIT ---
  const SLASH_COMMANDS = [
    { cmd: '/canva ', desc: 'Build a Canva presentation in Brave/Chrome', autoSend: false },
    { cmd: '/gmail', desc: 'Triage unread Gmail inbox messages', autoSend: true },
    { cmd: '/calendar', desc: 'Check today\'s Google Calendar & .ics agenda', autoSend: true },
    { cmd: '/gdoc ', desc: 'Create a Google Doc from your notes', autoSend: false },
    { cmd: '/automate ', desc: 'Run any multi-step web/desktop automation', autoSend: false },
    { cmd: '/focus', desc: 'Launch Focus Mode workspace shortcuts', autoSend: true },
    { cmd: '/brief', desc: 'Active tasks & system briefing', autoSend: true },
    { cmd: '/screen', desc: 'Capture screen & summarize context', autoSend: true },
    { cmd: '/remember ', desc: 'Save a fact or preference to memory', autoSend: false }
  ];

  function hideSlashCmdPopup() {
    const popup = $('slash-cmd-popup');
    if (popup) popup.style.display = 'none';
  }

  function applySlashCommandItem(item, allowAutoSend = true) {
    if (!item) return;
    const cmd = item.dataset.cmd || '';
    const autoSend = allowAutoSend && item.dataset.auto === '1';
    const input = $('chat-input');
    input.value = cmd;
    hideSlashCmdPopup();
    if (autoSend) {
      sendChatMessage();
    } else {
      input.focus();
    }
  }

  function moveSlashCmdSelection(delta) {
    const popup = $('slash-cmd-popup');
    if (!popup || popup.style.display === 'none') return;
    const items = Array.from(popup.querySelectorAll('.slash-cmd-item'));
    if (!items.length) return;
    const curIdx = Math.max(0, items.findIndex(el => el.classList.contains('active')));
    items[curIdx].classList.remove('active');
    const nextIdx = (curIdx + delta + items.length) % items.length;
    items[nextIdx].classList.add('active');
  }

  function updateSlashCmdPopup(val) {
    const popup = $('slash-cmd-popup');
    if (!popup) return;
    if (!val.startsWith('/') || val.includes('\n')) {
      popup.style.display = 'none';
      return;
    }
    const query = val.toLowerCase();
    const matches = SLASH_COMMANDS.filter(c => c.cmd.toLowerCase().startsWith(query));
    if (!matches.length) {
      popup.style.display = 'none';
      return;
    }
    popup.innerHTML = matches.map((c, idx) => `
      <div class="slash-cmd-item${idx === 0 ? ' active' : ''}" data-cmd="${escapeHtml(c.cmd)}" data-auto="${c.autoSend ? '1' : '0'}">
        <span class="slash-cmd-name">${escapeHtml(c.cmd.trim())}</span>
        <span class="slash-cmd-desc">${escapeHtml(c.desc)}</span>
      </div>
    `).join('');
    popup.style.display = 'block';
    popup.querySelectorAll('.slash-cmd-item').forEach(item => {
      item.addEventListener('mousedown', (e) => {
        e.preventDefault();
        applySlashCommandItem(item, true);
      });
    });
  }

  async function loadPersonalProfile() {
    try {
      const res = await fetch('/api/profile');
      if (!res.ok) return;
      const data = await res.json();
      const p = data.profile || {};
      if ($('profile-user-name')) $('profile-user-name').value = p.user_name || 'Master';
      if ($('profile-preferred-browser')) $('profile-preferred-browser').value = p.preferred_browser || 'Brave';
      if ($('profile-default-mode')) $('profile-default-mode').value = p.default_mode || 'executive';
      if ($('profile-response-style')) $('profile-response-style').value = p.response_style || 'concise';
      if ($('profile-custom-instructions')) $('profile-custom-instructions').value = p.custom_instructions || '';
      if (!localStorage.getItem('ciel_assistant_mode') && p.default_mode) {
        state.assistantMode = p.default_mode;
      }
      if ($('assistant-mode-select')) {
        $('assistant-mode-select').value = state.assistantMode || 'executive';
      }
    } catch (e) {
      console.warn('Profile load failed:', e);
    }
  }

  async function savePersonalProfile() {
    const statusEl = $('profile-save-status');
    const payload = {
      user_name: ($('profile-user-name')?.value || '').trim() || 'Master',
      preferred_browser: ($('profile-preferred-browser')?.value || '').trim() || 'Brave',
      default_mode: $('profile-default-mode')?.value || 'executive',
      response_style: $('profile-response-style')?.value || 'concise',
      custom_instructions: ($('profile-custom-instructions')?.value || '').trim()
    };
    try {
      const res = await fetch('/api/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        state.assistantMode = payload.default_mode;
        localStorage.setItem('ciel_assistant_mode', payload.default_mode);
        if ($('assistant-mode-select')) $('assistant-mode-select').value = payload.default_mode;
        if (statusEl) {
          statusEl.textContent = 'Saved!';
          setTimeout(() => { statusEl.textContent = ''; }, 2500);
        }
        showToast('Personal profile saved', 'success');
      } else {
        showToast('Failed to save profile', 'error');
      }
    } catch (e) {
      showToast('Error saving profile', 'error');
    }
  }

  async function loadSettingsInfo() {
    try {
      const res = await fetch('/api/version');
      const data = await res.json();
      if ($('settings-version')) $('settings-version').textContent = data.version || '5.4.0';
    } catch (e) {}
    loadPersonalProfile();
    loadAuthorityAuditLog();
  }

  async function loadAuthorityAuditLog() {
    const container = $('audit-log-container');
    if (!container) return;
    try {
      const res = await fetch('/api/authority/audit');
      const data = await res.json();
      const logs = data.audit_log || [];
      if (!logs.length) {
        container.innerHTML = '<div style="color: var(--text-muted); font-size: 12px; padding: 12px; text-align: center;">No tool actions recorded in this session.</div>';
        return;
      }
      container.innerHTML = logs.map(e => `
        <div style="display: flex; align-items: center; justify-content: space-between; padding: 6px 10px; border-bottom: 1px solid rgba(255,255,255,0.05); font-family: var(--font-mono); font-size: 11px;">
          <div style="display: flex; align-items: center; gap: 8px;">
            <span style="color: ${e.status === 'EXECUTED' ? 'var(--emerald)' : e.status === 'DENIED' ? 'var(--rose)' : 'var(--amber)'}; font-weight: 700;">[${escapeHtml(e.status)}]</span>
            <span style="color: var(--cyan); font-weight: 600;">${escapeHtml(e.tool)}</span>
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(e.description || '')}</span>
          </div>
          <div style="display: flex; align-items: center; gap: 10px; color: var(--text-muted);">
            <span>${e.duration_ms || 0}ms</span>
            <span>${escapeHtml(e.timestamp ? e.timestamp.slice(11) : '')}</span>
          </div>
        </div>
      `).join('');
    } catch (e) {
      console.warn('Audit load failed:', e);
    }
  }

  async function startOllamaServer() {
    showToast('Starting Ollama daemon...', 'info');
    try {
      const res = await fetch('/api/ollama/start', { method: 'POST' });
      const data = await res.json();
      showToast(data.message || 'Ollama started', 'success');
      setTimeout(loadModels, 2500);
    } catch (e) {
      showToast('Could not start Ollama: ' + e, 'error');
    }
  }

  async function purgeLoadedModels() {
    showToast('Unloading models from memory...', 'info');
    try {
      const res = await fetch('/api/models/purge', { method: 'POST' });
      const data = await res.json();
      showToast(data.message || 'Models purged from VRAM', 'success');
    } catch (e) {
      showToast('Purge error: ' + e, 'error');
    }
  }

  async function resetPermissionScopes() {
    try {
      await fetch('/api/permission/reset_scopes', { method: 'POST' });
      showToast('Permission scopes reset successfully', 'success');
    } catch (e) {
      showToast('Reset failed: ' + e, 'error');
    }
  }

  // --- PERMISSION POLICIES & POPUP ---
  let lastPermPoll = 0;
  async function pollPermissions() {
    const now = Date.now();
    if (!state.isGenerating && now - lastPermPoll < 6000) return;
    lastPermPoll = now;
    try {
      const res = await fetch('/api/permission/pending');
      if (res.ok) {
        const data = await res.json();
        if (data.status === 'pending' && (data.action || data.tool)) {
          showPermissionModal(data);
        }
      }
    } catch (e) {}
  }

  function showPermissionModal(perm) {
    const modal = $('perm-modal');
    $('perm-tool-name').textContent = perm.tool || perm.action || 'Unknown Action';
    $('perm-details-text').textContent = perm.description || perm.target || JSON.stringify(perm.params || {});
    modal.classList.add('active');

    $('perm-btn-deny').onclick = async () => {
      await fetch('/api/permission/respond', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: perm.id, allowed: false })
      });
      modal.classList.remove('active');
    };

    $('perm-btn-allow-once').onclick = async () => {
      await fetch('/api/permission/respond', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: perm.id, allowed: true, scope: 'once' })
      });
      modal.classList.remove('active');
    };

    $('perm-btn-allow-session').onclick = async () => {
      await fetch('/api/permission/respond', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: perm.id, allowed: 'allow_read_all', scope: 'session' })
      });
      modal.classList.remove('active');
    };
  }

  // --- INITIALIZATION ---
  function initApp() {
    // Navigation Rail Buttons & Alt+1..7 Shortcuts
    $$('.rail-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const view = btn.dataset.view;
        if (view) switchView(view);
      });
    });

    const altViewMap = {
      '1': 'chat',
      '2': 'tasks',
      '3': 'automations',
      '4': 'memory',
      '5': 'settings'
    };
    window.addEventListener('keydown', (e) => {
      if (e.altKey && altViewMap[e.key]) {
        e.preventDefault();
        switchView(altViewMap[e.key]);
      }
    });

    // Chat Composer
    $('btn-send-chat').addEventListener('click', () => sendChatMessage());
    $('btn-stop-chat').addEventListener('click', stopGeneration);
    $('btn-composer-mic').addEventListener('click', triggerVoiceInput);

    $('chat-input').addEventListener('keydown', (e) => {
      const popup = $('slash-cmd-popup');
      const popupOpen = popup && popup.style.display !== 'none';
      if (popupOpen) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          moveSlashCmdSelection(1);
          return;
        }
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          moveSlashCmdSelection(-1);
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          hideSlashCmdPopup();
          return;
        }
        if (e.key === 'Tab') {
          const activeItem = popup.querySelector('.slash-cmd-item.active');
          if (activeItem) {
            e.preventDefault();
            applySlashCommandItem(activeItem, false);
            return;
          }
        }
        if (e.key === 'Enter' && !e.shiftKey) {
          const activeItem = popup.querySelector('.slash-cmd-item.active');
          if (activeItem) {
            e.preventDefault();
            applySlashCommandItem(activeItem, true);
            return;
          }
        }
      }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendChatMessage();
      }
    });

    const chatInput = $('chat-input');
    chatInput.addEventListener('input', () => {
      if (followupAbortController) cancelVoiceFollowupWindow(true);
      chatInput.style.height = 'auto';
      chatInput.style.height = Math.min(chatInput.scrollHeight, 180) + 'px';
      updateSlashCmdPopup(chatInput.value);
    });

    // Sidebar Collapse Persistence
    const isCollapsed = localStorage.getItem('ciel_sidebar_collapsed') === 'true';
    document.body.classList.toggle('sidebar-collapsed', isCollapsed);
    if ($('btn-toggle-sidebar')) {
      $('btn-toggle-sidebar').addEventListener('click', () => {
        const nextCollapsed = !document.body.classList.contains('sidebar-collapsed');
        document.body.classList.toggle('sidebar-collapsed', nextCollapsed);
        localStorage.setItem('ciel_sidebar_collapsed', nextCollapsed ? 'true' : 'false');
      });
    }

    // Starter Prompts & Welcome Hero Cards
    $$('.starter-pill').forEach(pill => {
      pill.addEventListener('click', () => {
        const prompt = pill.dataset.prompt;
        if (prompt) {
          if (state.activeView !== 'chat') switchView('chat');
          $('chat-input').value = prompt;
          sendChatMessage();
        }
      });
    });

    // Slash Command Trigger Button
    if ($('btn-slash-trigger')) {
      $('btn-slash-trigger').addEventListener('click', () => {
        const input = $('chat-input');
        if (!input) return;
        if (!input.value.startsWith('/')) {
          input.value = '/';
        }
        input.focus();
        updateSlashCmdPopup(input.value);
      });
    }

    // Automations Sub-Tab Switcher
    $$('.subtab-btn[data-auto-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        const target = btn.dataset.autoTab;
        $$('.subtab-btn[data-auto-tab]').forEach(b => b.classList.toggle('active', b === btn));
        $$('#view-automations .subtab-panel').forEach(panel => {
          panel.classList.toggle('active', panel.id === 'auto-tab-' + target);
        });
      });
    });

    // Agent Toggle
    if ($('agent-mode-toggle')) {
      $('agent-mode-toggle').addEventListener('click', () => {
        state.agentMode = !state.agentMode;
        const toggle = $('agent-mode-toggle');
        const lbl = $('agent-mode-label');
        toggle.classList.toggle('active', state.agentMode);
        if (lbl) lbl.textContent = state.agentMode ? 'Agent: ON' : 'Agent: OFF';
        showToast(state.agentMode ? 'Autonomous Agent Tools Enabled' : 'Agent Tools Disabled', 'info');
      });
    }

    // Assistant Mode Selector & Personal Profile
    const modeSelect = $('assistant-mode-select');
    if (modeSelect) {
      modeSelect.value = state.assistantMode || 'executive';
      modeSelect.addEventListener('change', () => {
        state.assistantMode = modeSelect.value;
        localStorage.setItem('ciel_assistant_mode', state.assistantMode);
        showToast(`Assistant Mode: ${state.assistantMode}`, 'info');
      });
    }
    if ($('btn-save-profile')) {
      $('btn-save-profile').addEventListener('click', savePersonalProfile);
    }
    loadPersonalProfile();

    // Topbar Voice Controls
    if ($('btn-mic')) $('btn-mic').addEventListener('click', triggerVoiceInput);
    if ($('confirm-btn-yes')) $('confirm-btn-yes').addEventListener('click', handleConfirmedCommand);
    if ($('confirm-btn-wrong')) $('confirm-btn-wrong').addEventListener('click', handleRejectedCommand);
    if ($('btn-toggle-wake')) $('btn-toggle-wake').addEventListener('click', toggleWakeWord);
    if ($('btn-toggle-tts')) $('btn-toggle-tts').addEventListener('click', toggleTts);

    // Initial Voice States & Listeners
    initTts();
    checkWakeState();
    const voiceModal = $('voice-modal');
    if (voiceModal) {
      voiceModal.addEventListener('click', (e) => {
        if (e.target === voiceModal) voiceModal.classList.remove('active');
      });
    }

    // Chat History & New Chat
    if ($('btn-history-chats')) $('btn-history-chats').addEventListener('click', openChatHistory);
    if ($('btn-close-history')) $('btn-close-history').addEventListener('click', () => $('history-modal').classList.remove('active'));
    if ($('history-modal')) {
      $('history-modal').addEventListener('click', (e) => {
        if (e.target === $('history-modal')) $('history-modal').classList.remove('active');
      });
    }
    if ($('btn-new-chat')) {
      $('btn-new-chat').addEventListener('click', () => {
        createNewChat(false);
        if (state.activeView !== 'chat') switchView('chat');
      });
    }

    // Settings Brain Button Shortcut
    if ($('btn-open-brain-from-settings')) {
      $('btn-open-brain-from-settings').addEventListener('click', () => {
        const modal = $('brain-modal');
        if (modal) {
          modal.classList.add('active');
          const resBox = $('brain-test-result');
          if (resBox) resBox.style.display = 'none';
        }
      });
    }

    // Memory Search & Enter Submit
    if ($('memory-search-input')) {
      $('memory-search-input').addEventListener('input', (e) => {
        renderMemoryGrid(e.target.value);
      });
    }
    if ($('memory-add-input')) {
      $('memory-add-input').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          addMemoryFact();
        }
      });
    }

    // Global Escape Key Closes Active Modals
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        ['brain-modal', 'history-modal', 'orb-picker-modal', 'memory-modal', 'voice-modal'].forEach(id => {
          const el = $(id);
          if (el) el.classList.remove('active');
        });
      }
    });

    // Shutdown Button
    $('btn-shutdown').addEventListener('click', async () => {
      if (confirm('Shutdown Ciel backend and exit?')) {
        await fetch('/api/system/shutdown', { method: 'POST' });
        showToast('Ciel is shutting down...', 'warning');
      }
    });

    // Ollama badge start
    $('ollama-badge').addEventListener('click', () => {
      startOllamaServer();
    });

    // Model Selector
    $('model-select').addEventListener('change', (e) => {
      state.selectedModel = e.target.value;
      showToast('Switched model to: ' + state.selectedModel, 'info');
    });

    // Tasks Center
    $('btn-refresh-tasks').addEventListener('click', loadTasks);



    // Memory buttons
    $('btn-add-memory').addEventListener('click', addMemoryFact);
    $('btn-clear-memories').addEventListener('click', clearAllMemories);

    // Settings buttons
    $('btn-start-ollama-settings').addEventListener('click', startOllamaServer);
    $('btn-purge-models').addEventListener('click', purgeLoadedModels);
    $('btn-reset-permissions').addEventListener('click', resetPermissionScopes);

    // Automations, Canva, Scheduler & Connector hooks
    if ($('btn-preview-canva-outline')) $('btn-preview-canva-outline').addEventListener('click', previewCanvaOutline);
    if ($('btn-run-canva-auto')) $('btn-run-canva-auto').addEventListener('click', runCanvaBuilder);
    if ($('btn-save-automation')) $('btn-save-automation').addEventListener('click', saveNewAutomation);
    if ($('btn-refresh-automations')) $('btn-refresh-automations').addEventListener('click', () => {
      loadAutomations();
      loadSchedules();
      loadConnectorsStatus();
    });
    if ($('btn-add-schedule')) $('btn-add-schedule').addEventListener('click', addScheduleItem);
    if ($('btn-quick-gmail')) $('btn-quick-gmail').addEventListener('click', () => { switchView('chat'); sendChatMessage('check my gmail inbox'); });
    if ($('btn-quick-calendar')) $('btn-quick-calendar').addEventListener('click', () => { switchView('chat'); sendChatMessage('check my google calendar for today'); });
    if ($('btn-quick-gdoc')) $('btn-quick-gdoc').addEventListener('click', () => {
      const title = prompt('Google Doc Title:');
      if (!title) return;
      const body = prompt('Notes / Content for the doc:') || title;
      switchView('chat');
      sendChatMessage(`Create a Google Doc titled "${title}" with content: ${body}`);
    });
    loadAutomations();
    loadSchedules();
    loadConnectorsStatus();

    // Start background pollers
    loadModels();
    pollSysinfo();
    sysPollTimer = setInterval(pollSysinfo, 4000);
    permPollTimer = setInterval(pollPermissions, 1500);

    // Initialize Thinking Orbs & Interactive Core
    initThinkingOrb();
    if ($('ciel-core-wrapper')) $('ciel-core-wrapper').addEventListener('click', openOrbPickerModal);
    if ($('hud-orb-chip')) $('hud-orb-chip').addEventListener('click', openOrbPickerModal);
    if ($('btn-close-orb-picker')) $('btn-close-orb-picker').addEventListener('click', () => $('orb-picker-modal').classList.remove('active'));

    // JARVIS Companion HUD & Authority Audit hooks
    if ($('btn-launch-companion')) {
      $('btn-launch-companion').addEventListener('click', async () => {
        showToast('Launching Ciel Floating Companion Sidecar...', 'info');
        try {
          const res = await fetch('/api/system/launch_companion', { method: 'POST' });
          const data = await res.json();
          showToast(data.message || 'Companion HUD summoned', 'success');
        } catch (e) {
          showToast('Failed to launch companion: ' + e, 'error');
        }
      });
    }

    if ($('btn-refresh-audit')) {
      $('btn-refresh-audit').addEventListener('click', () => {
        loadAuthorityAuditLog();
        showToast('Audit trail refreshed', 'info');
      });
    }
    if ($('orb-picker-modal')) {
      $('orb-picker-modal').addEventListener('click', (e) => {
        if (e.target === $('orb-picker-modal')) $('orb-picker-modal').classList.remove('active');
      });
    }

    // Mini Floating Orb Companion Controls
    initMiniThinkingOrb();

    // Extended Features Hookup
    initContinuousVoice();
    loadMemories();

    if ($('btn-snip-screen')) $('btn-snip-screen').addEventListener('click', captureScreenSnip);
    if ($('btn-mini-snip')) $('btn-mini-snip').addEventListener('click', captureScreenSnip);
    if ($('btn-remove-attachment')) $('btn-remove-attachment').addEventListener('click', removeAttachment);

    if ($('btn-toggle-continuous')) $('btn-toggle-continuous').addEventListener('click', toggleContinuousVoice);
    if ($('btn-cancel-followup')) $('btn-cancel-followup').addEventListener('click', cancelVoiceFollowupWindow);

    if ($('btn-open-memory')) $('btn-open-memory').addEventListener('click', () => {
      loadMemories();
      const modal = $('memory-modal');
      if (modal) modal.classList.add('active');
    });
    if ($('btn-close-memory')) $('btn-close-memory').addEventListener('click', () => {
      const modal = $('memory-modal');
      if (modal) modal.classList.remove('active');
    });
    if ($('btn-save-memory-fact')) $('btn-save-memory-fact').addEventListener('click', addMemoryFact);
    if ($('memory-input-fact')) {
      $('memory-input-fact').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          addMemoryFact();
        }
      });
    }
    if ($('memory-modal')) {
      $('memory-modal').addEventListener('click', (e) => {
        if (e.target === $('memory-modal')) $('memory-modal').classList.remove('active');
      });
    }

    if ($('btn-toggle-mini-mode')) {
      $('btn-toggle-mini-mode').addEventListener('click', () => toggleMiniMode());
    }
    if ($('btn-mini-expand')) {
      $('btn-mini-expand').addEventListener('click', () => toggleMiniMode(false));
    }
    if ($('btn-mini-mic')) {
      $('btn-mini-mic').addEventListener('click', triggerVoiceInput);
    }
    if ($('btn-mini-wake')) {
      $('btn-mini-wake').addEventListener('click', toggleWakeWord);
    }
    if ($('btn-mini-tts')) {
      $('btn-mini-tts').addEventListener('click', toggleTts);
    }
    if ($('btn-mini-send')) {
      $('btn-mini-send').addEventListener('click', () => {
        const input = $('mini-chat-input');
        const text = (input ? input.value : '').trim();
        if (text) {
          input.value = '';
          sendChatMessage(text);
        }
      });
    }
    if ($('mini-chat-input')) {
      $('mini-chat-input').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          const text = e.target.value.trim();
          if (text) {
            e.target.value = '';
            sendChatMessage(text);
          }
        }
      });
    }
    document.querySelectorAll('.mini-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const cmd = chip.dataset.cmd;
        if (cmd) sendChatMessage(cmd);
      });
    });
    const orbStatesCycle = ['breathing', 'solving', 'listening', 'composing', 'pulsing', 'orbiting', 'quantum'];
    let orbCycleIdx = 0;
    if ($('mini-core-stage')) {
      $('mini-core-stage').addEventListener('click', () => {
        orbCycleIdx = (orbCycleIdx + 1) % orbStatesCycle.length;
        setCoreState(orbStatesCycle[orbCycleIdx]);
      });
    }

    // Alt+M Global Hotkey for Mini Mode Toggle
    window.addEventListener('keydown', (e) => {
      if (e.altKey && e.key.toLowerCase() === 'm') {
        e.preventDefault();
        toggleMiniMode();
      }
    });

    // Companion URL Query Parameter Auto-Summon
    const companionQuery = new URLSearchParams(window.location.search);
    if (companionQuery.get('mode') === 'companion' || companionQuery.get('mode') === 'mini') {
      toggleMiniMode(true);
    }

    // Initialize Neural Brain Core settings UI & Action HUD
    initBrainSettingsUI();
    const brainModal = $('brain-modal');
    if (brainModal) {
      brainModal.addEventListener('click', (e) => {
        if (e.target === brainModal) brainModal.classList.remove('active');
      });
    }

    // Initial state: load sidebar history, background task badge & show welcome hero if empty
    loadSidebarChats();
    loadTasks();
    if (!$('chat-feed').children.length) {
      createNewChat(true);
    }
  }

  // Launch when DOM is ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
  } else {
    initApp();
  }
})();
