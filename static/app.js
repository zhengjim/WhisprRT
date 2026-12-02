let socket = null;
let isConnected = false;
let reconnectAttempts = 0;
let reconnectTimer = null;
let disconnectToastShown = false;
let historySearchTimer = null;

const transcriptionDiv = document.getElementById('transcription');
const transcriptStage = document.getElementById('transcriptStage');
const dropOverlay = document.getElementById('dropOverlay');
const transcriptTitle = document.getElementById('transcriptTitle');
const renameSessionBtn = document.getElementById('renameSessionBtn');
const emptyState = document.getElementById('emptyState');
const emptyTitle = document.getElementById('emptyTitle');
const emptyHint = document.getElementById('emptyHint');
const scrollBottomBtn = document.getElementById('scrollBottomBtn');
const transcriptCount = document.getElementById('transcriptCount');
const recordingTime = document.getElementById('recordingTime');
const langToggleBtn = document.getElementById('langToggleBtn');
const langToggleText = document.getElementById('langToggleText');
const connectionDot = document.getElementById('connectionDot');
const connectionText = document.getElementById('connectionText');
const startBtn = document.getElementById('startBtn');
const startBtnText = document.getElementById('startBtnText');
const pauseBtn = document.getElementById('pauseBtn');
const pauseBtnText = document.getElementById('pauseBtnText');
const stopBtn = document.getElementById('stopBtn');
const clearBtn = document.getElementById('clearBtn');
const newRecordingBtn = document.getElementById('newRecordingBtn');
const drawerNewRecordingBtn = document.getElementById('drawerNewRecordingBtn');
const saveBtn = document.getElementById('saveBtn');
const importFileBtn = document.getElementById('importFileBtn');
const mediaFileInput = document.getElementById('mediaFileInput');
const exportFormatSelect = document.getElementById('exportFormat');
const refreshDevicesBtn = document.getElementById('refreshDevicesBtn');
const statusIndicator = document.getElementById('status-indicator');
const statusText = document.getElementById('status-text');
const modelSelect = document.getElementById('modelSelect');
const backendInfo = document.getElementById('backendInfo');
const modelStatusBar = document.getElementById('modelStatusBar');
const modelStatusText = document.getElementById('modelStatusText');
const retryModelBtn = document.getElementById('retryModelBtn');
const languageSelect = document.getElementById('languageSelect');
const showTimestampCheckbox = document.getElementById('showTimestamp');
const deviceSelect = document.getElementById('deviceSelect');
const deviceInfo = document.getElementById('deviceInfo');
const systemDeviceSelect = document.getElementById('systemDeviceSelect');
const systemDeviceInfo = document.getElementById('systemDeviceInfo');
const micMeterFill = document.getElementById('micMeterFill');
const systemMeterFill = document.getElementById('systemMeterFill');
const micLevelHint = document.getElementById('micLevelHint');
const systemLevelHint = document.getElementById('systemLevelHint');
const micToggleSwitch = document.getElementById('micToggleSwitch');
const systemToggleSwitch = document.getElementById('systemToggleSwitch');
const quickMicBtn = document.getElementById('quickMicBtn');
const quickSystemBtn = document.getElementById('quickSystemBtn');
const fileProgressBar = document.getElementById('fileProgressBar');
const fileProgressLabel = document.getElementById('fileProgressLabel');
const fileProgressPercent = document.getElementById('fileProgressPercent');
const fileProgressFill = document.getElementById('fileProgressFill');
const historyDrawer = document.getElementById('historyDrawer');
const historyBackdrop = document.getElementById('historyBackdrop');
const historyList = document.getElementById('historyList');
const historySearchInput = document.getElementById('historySearchInput');
const historyCountBadge = document.getElementById('historyCountBadge');
const appDialogBackdrop = document.getElementById('appDialogBackdrop');
const appDialog = document.getElementById('appDialog');
const appDialogIcon = document.getElementById('appDialogIcon');
const appDialogKicker = document.getElementById('appDialogKicker');
const appDialogTitle = document.getElementById('appDialogTitle');
const appDialogMessage = document.getElementById('appDialogMessage');
const appDialogInput = document.getElementById('appDialogInput');
const appDialogConfirmBtn = document.getElementById('appDialogConfirmBtn');
const helpModalBackdrop = document.getElementById('helpModalBackdrop');
const helpModal = document.getElementById('helpModal');
const hotwordsInput = document.getElementById('hotwordsInput');
const modelCacheDetails = document.getElementById('modelCacheDetails');
const modelCacheTotal = document.getElementById('modelCacheTotal');
const modelCacheList = document.getElementById('modelCacheList');
const summaryBackdrop = document.getElementById('summaryBackdrop');
const summaryDrawer = document.getElementById('summaryDrawer');
const summaryReadyDot = document.getElementById('summaryReadyDot');
const generateSummaryBtn = document.getElementById('generateSummaryBtn');
const generateSummaryText = document.getElementById('generateSummaryText');
const summaryEmpty = document.getElementById('summaryEmpty');
const summaryEmptyHint = document.getElementById('summaryEmptyHint');
const summaryOutputWrap = document.getElementById('summaryOutputWrap');
const summaryOutput = document.getElementById('summaryOutput');
const summaryMetaLabel = document.getElementById('summaryMetaLabel');
const llmConfigDetails = document.getElementById('llmConfigDetails');
const llmApiFormatSelect = document.getElementById('llmApiFormatSelect');
const llmFormatHint = document.getElementById('llmFormatHint');
const llmBaseUrlInput = document.getElementById('llmBaseUrlInput');
const llmModelInput = document.getElementById('llmModelInput');
const llmApiKeyInput = document.getElementById('llmApiKeyInput');
const llmConfigHint = document.getElementById('llmConfigHint');
const clearApiKeyBtn = document.getElementById('clearApiKeyBtn');
const stopSummaryBtn = document.getElementById('stopSummaryBtn');
const detectLlmModelsBtn = document.getElementById('detectLlmModelsBtn');
const detectedLlmModels = document.getElementById('detectedLlmModels');
const transcriptSearchBar = document.getElementById('transcriptSearchBar');
const transcriptSearchInput = document.getElementById('transcriptSearchInput');
const transcriptSearchCount = document.getElementById('transcriptSearchCount');

let isRunning = false;
let isPaused = false;
let isStopping = false;
let isFileTranscribing = false;
let micEnabled = true;
let systemAudioEnabled = false;
let hasSystemDevice = false;
let modelState = 'loading'; // idle | loading | ready | error
let showTimestamp = true;
let elapsedBaseSeconds = 0;
let activeSegmentStartMs = 0;
let recordingTimerInterval = null;
let currentTimestamp = '00:00:00';
let audioDevices = [];
let defaultDeviceId = null;
let transcriptList = [];
let partialText = '';
let currentMode = 'segments';
let autoFollowBottom = true;
let currentSessionId = null;
let currentSessionTitle = '';
let currentSessionSummary = '';
let currentSessionSummaries = {};
let summaryPreset = 'meeting';
const SUMMARY_PRESET_LABELS = { meeting: '会议纪要', brief: '要点速览', polish: '口语润色' };
let isGeneratingSummary = false;
let summaryAbortController = null;
let lastSavedHotwords = '';
let hasSavedLlmApiKey = false;
let transcriptSearchQuery = '';
let transcriptSearchIndex = -1;
let transcriptSearchMarks = [];
let historySessions = [];
let activeDialogResolver = null;
let activeDialogMode = 'confirm';

const customSelectRegistry = new Map();
const STORAGE_KEY = 'whisprrt_transcript_list';
const PREFS_KEY = 'whisprrt_ui_prefs';
const THEME_KEY = 'whisprrt_theme';
const UI_LANG_KEY = 'whisprrt_ui_lang';
let uiLang = 'zh';
let lastBackendInfo = null;
let lastOutputDeviceName = '';
let lastModelCacheItems = null;

function t(key, vars = null) {
    const dictRoot = (typeof window !== 'undefined' && window.WHISPRRT_I18N)
        || (typeof globalThis !== 'undefined' && globalThis.WHISPRRT_I18N)
        || null;
    let text = (dictRoot && dictRoot[uiLang] && dictRoot[uiLang][key])
        || (dictRoot && dictRoot.zh && dictRoot.zh[key])
        || key;
    if (vars && typeof vars === 'object') {
        Object.keys(vars).forEach(k => {
            text = text.replace(new RegExp(`\\{${k}\\}`, 'g'), String(vars[k] ?? ''));
        });
    }
    return text;
}

function getSpeakerLabel(speaker) {
    if (speaker === 'me') return t('speaker.me');
    if (speaker === 'system') return t('speaker.system');
    return '';
}

function getSummaryPresetLabel(preset) {
    if (preset === 'brief') return t('summary.presetBrief');
    if (preset === 'polish') return t('summary.presetPolish');
    return t('summary.presetMeeting');
}

/* ==================== 品牌自定义下拉框组件 ==================== */

function closeAllCustomSelects(exceptSelect = null) {
    customSelectRegistry.forEach((ctrl, selectEl) => {
        if (selectEl !== exceptSelect) {
            ctrl.close();
        }
    });
}

function refreshCustomSelect(selectEl) {
    if (!selectEl) return;
    const ctrl = customSelectRegistry.get(selectEl);
    if (ctrl) ctrl.sync();
}

function refreshAllCustomSelects() {
    customSelectRegistry.forEach(ctrl => ctrl.sync());
}

function enhanceCustomSelect(selectEl) {
    if (!selectEl || customSelectRegistry.has(selectEl)) return;
    if (!selectEl.parentNode || typeof selectEl.parentNode.insertBefore !== 'function') return;

    const wrapper = document.createElement('div');
    const isUpward = selectEl.dataset && selectEl.dataset.upward === 'true';
    const isCompact = typeof selectEl.className === 'string' && selectEl.className.includes('export-select');
    wrapper.className = `cselect${isUpward ? ' cselect-upward' : ''}${isCompact ? ' cselect-compact' : ''}`;

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'cselect-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');

    const labelSpan = document.createElement('span');
    labelSpan.className = 'cselect-label';

    const chevron = document.createElement('span');
    chevron.className = 'cselect-chevron';
    chevron.setAttribute('aria-hidden', 'true');

    trigger.appendChild(labelSpan);
    trigger.appendChild(chevron);

    const menu = document.createElement('div');
    menu.className = 'cselect-menu';
    menu.setAttribute('role', 'listbox');
    menu.hidden = true;

    let isOpen = false;

    const close = () => {
        if (!isOpen) return;
        isOpen = false;
        menu.hidden = true;
        wrapper.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
    };

    const sync = () => {
        const options = Array.from(selectEl.options || []);
        const selectedOpt = options.find(opt => opt.value === selectEl.value) || options[0];
        labelSpan.textContent = selectedOpt ? selectedOpt.textContent : '';
        trigger.disabled = Boolean(selectEl.disabled);
        wrapper.classList.toggle('is-disabled', Boolean(selectEl.disabled));
        if (selectEl.disabled) close();

        menu.innerHTML = '';
        options.forEach(opt => {
            const btn = document.createElement('button');
            btn.type = 'button';
            const selected = opt.value === selectEl.value;
            btn.className = `cselect-option${selected ? ' is-selected' : ''}`;
            btn.setAttribute('role', 'option');
            btn.setAttribute('aria-selected', String(selected));

            const textEl = document.createElement('span');
            textEl.className = 'cselect-option-text';
            textEl.textContent = opt.textContent;

            const check = document.createElement('span');
            check.className = 'cselect-check';
            check.textContent = selected ? '✓' : '';

            btn.appendChild(textEl);
            btn.appendChild(check);
            btn.onclick = (e) => {
                e.stopPropagation();
                if (selectEl.disabled) return;
                const changed = selectEl.value !== opt.value;
                selectEl.value = opt.value;
                close();
                sync();
                if (changed && typeof selectEl.dispatchEvent === 'function' && typeof Event === 'function') {
                    selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                }
            };
            menu.appendChild(btn);
        });
    };

    const open = () => {
        if (selectEl.disabled) return;
        closeAllCustomSelects(selectEl);
        sync();
        isOpen = true;
        menu.hidden = false;
        wrapper.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
    };

    trigger.onclick = (e) => {
        e.stopPropagation();
        if (isOpen) {
            close();
        } else {
            open();
        }
    };

    trigger.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            close();
        } else if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') {
            if (!isOpen) {
                e.preventDefault();
                open();
            }
        }
    });

    selectEl.classList.add('native-select-hidden');
    selectEl.tabIndex = -1;
    selectEl.setAttribute('aria-hidden', 'true');
    selectEl.parentNode.insertBefore(wrapper, selectEl);
    wrapper.appendChild(selectEl);
    wrapper.appendChild(trigger);
    wrapper.appendChild(menu);

    const ctrl = { sync, open, close };
    customSelectRegistry.set(selectEl, ctrl);
    sync();
}

function initAllCustomSelects() {
    [deviceSelect, systemDeviceSelect, modelSelect, languageSelect, exportFormatSelect, llmApiFormatSelect]
        .forEach(enhanceCustomSelect);
}

function isEditableTarget(target) {
    if (!target) return false;
    const tag = String(target.tagName || '').toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
    return Boolean(target.isContentEditable);
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
    document.addEventListener('click', () => closeAllCustomSelects());
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeAllCustomSelects();
            if (appDialog && !appDialog.hidden) {
                closeAppDialog(null);
                return;
            }
            if (helpModal && !helpModal.hidden) {
                closeHelpModal();
                return;
            }
            if (historyDrawer && !historyDrawer.hidden) {
                closeHistoryDrawer();
                return;
            }
            if (summaryDrawer && !summaryDrawer.hidden) {
                closeSummaryDrawer();
                return;
            }
            if (transcriptSearchBar && !transcriptSearchBar.hidden) {
                closeTranscriptSearch();
            }
            return;
        }

        const keyLower = String(e.key || '').toLowerCase();
        if ((e.metaKey || e.ctrlKey) && keyLower === 'k') {
            e.preventDefault();
            toggleTranscriptSearch();
            return;
        }

        if (isEditableTarget(e.target)) return;
        if ((appDialog && !appDialog.hidden) || (helpModal && !helpModal.hidden)) return;

        if (e.altKey && !e.ctrlKey && !e.metaKey) {
            if (keyLower === 'm') {
                e.preventDefault();
                toggleAudioSource('mic');
            } else if (keyLower === 's') {
                e.preventDefault();
                toggleAudioSource('system');
            } else if (keyLower === 'a') {
                e.preventDefault();
                if (summaryDrawer && !summaryDrawer.hidden) closeSummaryDrawer();
                else openSummaryDrawer();
            } else if (keyLower === 'h') {
                e.preventDefault();
                if (historyDrawer && !historyDrawer.hidden) closeHistoryDrawer();
                else openHistoryDrawer();
            } else if (keyLower === 'r') {
                e.preventDefault();
                toggleRecordOrPauseShortcut();
            }
            return;
        }

        if (e.key === ' ' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) {
            const tag = String((e.target && e.target.tagName) || '').toUpperCase();
            if (tag !== 'BUTTON' && tag !== 'A') {
                e.preventDefault();
                toggleRecordOrPauseShortcut();
            }
        }
    });
}

/* ==================== 品牌自定义模态对话框（替代 prompt / confirm） ==================== */

function openAppDialog({
    mode = 'confirm',
    kicker = 'CONFIRM',
    title = '确认操作',
    message = '',
    defaultValue = '',
    placeholder = '',
    confirmText = '确定',
    danger = false,
}) {
    return new Promise((resolve) => {
        if (!appDialog || !appDialogBackdrop) {
            resolve(null);
            return;
        }
        activeDialogResolver = resolve;
        activeDialogMode = mode;

        if (appDialogKicker) appDialogKicker.textContent = kicker;
        if (appDialogTitle) appDialogTitle.textContent = title;
        if (appDialogMessage) {
            appDialogMessage.textContent = message;
            appDialogMessage.hidden = !message;
        }
        if (appDialogIcon) {
            appDialogIcon.className = `modal-icon${danger ? ' modal-icon-danger' : ''}`;
        }
        if (appDialogConfirmBtn) {
            appDialogConfirmBtn.textContent = confirmText;
            appDialogConfirmBtn.className = `button ${danger ? 'button-danger' : 'button-primary'}`;
        }
        if (appDialogInput) {
            if (mode === 'prompt') {
                appDialogInput.hidden = false;
                appDialogInput.value = defaultValue || '';
                appDialogInput.placeholder = placeholder || '';
            } else {
                appDialogInput.hidden = true;
                appDialogInput.value = '';
            }
        }

        appDialogBackdrop.hidden = false;
        appDialog.hidden = false;

        if (mode === 'prompt' && appDialogInput) {
            setTimeout(() => {
                if (typeof appDialogInput.focus === 'function') appDialogInput.focus();
                if (typeof appDialogInput.select === 'function') appDialogInput.select();
            }, 30);
        } else if (appDialogConfirmBtn && typeof appDialogConfirmBtn.focus === 'function') {
            setTimeout(() => appDialogConfirmBtn.focus(), 30);
        }
    });
}

function closeAppDialog(result = null) {
    if (appDialogBackdrop) appDialogBackdrop.hidden = true;
    if (appDialog) appDialog.hidden = true;
    const resolver = activeDialogResolver;
    activeDialogResolver = null;
    if (resolver) resolver(result);
}

function confirmAppDialog() {
    if (activeDialogMode === 'prompt') {
        const val = appDialogInput ? appDialogInput.value.trim() : '';
        if (!val) {
            showToast('标题不能为空', 'info');
            return;
        }
        closeAppDialog(val);
    } else {
        closeAppDialog(true);
    }
}

if (appDialogInput && typeof appDialogInput.addEventListener === 'function') {
    appDialogInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            confirmAppDialog();
        }
    });
}

function openHelpModal() {
    if (helpModalBackdrop) helpModalBackdrop.hidden = false;
    if (helpModal) helpModal.hidden = false;
}

function closeHelpModal() {
    if (helpModalBackdrop) helpModalBackdrop.hidden = true;
    if (helpModal) helpModal.hidden = true;
}

/* ==================== 通用工具函数 ==================== */

function formatDuration(totalSeconds) {
    const secs = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const hours = Math.floor(secs / 3600).toString().padStart(2, '0');
    const minutes = Math.floor((secs % 3600) / 60).toString().padStart(2, '0');
    const seconds = (secs % 60).toString().padStart(2, '0');
    return `${hours}:${minutes}:${seconds}`;
}

function updateSessionHeader(sessionId, sessionTitle) {
    if (sessionId !== undefined) currentSessionId = sessionId;
    if (sessionTitle !== undefined) currentSessionTitle = sessionTitle || '';
    if (transcriptTitle) {
        transcriptTitle.textContent = currentSessionTitle || t('transcript.defaultTitle');
    }
    if (renameSessionBtn) {
        renameSessionBtn.hidden = currentSessionId === null || currentSessionId === undefined;
    }
}

function loadPreferences() {
    try {
        const raw = localStorage.getItem(PREFS_KEY);
        if (!raw) return;
        const prefs = JSON.parse(raw);
        if (typeof prefs.showTimestamp === 'boolean') {
            showTimestamp = prefs.showTimestamp;
            if (showTimestampCheckbox) showTimestampCheckbox.checked = showTimestamp;
        }
        if (prefs.displayMode === 'segments' || prefs.displayMode === 'transcript') {
            currentMode = prefs.displayMode;
            const radio = document.getElementById(currentMode === 'transcript' ? 'transcriptMode' : 'segmentsMode');
            if (radio) radio.checked = true;
        }
        if (prefs.exportFormat && exportFormatSelect) {
            exportFormatSelect.value = prefs.exportFormat;
            refreshCustomSelect(exportFormatSelect);
        }
    } catch (error) {
        console.error('读取界面偏好失败:', error);
    }
}

function savePreferences() {
    try {
        localStorage.setItem(PREFS_KEY, JSON.stringify({
            showTimestamp,
            displayMode: currentMode,
            exportFormat: exportFormatSelect ? exportFormatSelect.value : 'txt',
        }));
    } catch (error) {
        console.error('保存界面偏好失败:', error);
    }
}

function loadTranscriptFromStorage() {
    try {
        const stored = localStorage.getItem(STORAGE_KEY);
        if (stored) {
            transcriptList = JSON.parse(stored);
            renderTranscription();
        }
    } catch (error) {
        console.error('从本地存储加载转写记录失败:', error);
        transcriptList = [];
        showToast('恢复转写记录失败，将重新开始', 'error');
    }
}

function saveTranscriptToStorage() {
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(transcriptList));
    } catch (error) {
        console.error('保存转写记录到本地存储失败:', error);
    }
}

function clearTranscriptFromStorage() {
    try {
        localStorage.removeItem(STORAGE_KEY);
    } catch (error) {
        console.error('清除本地存储的转写记录失败:', error);
    }
}

function isNearBottom() {
    if (!transcriptionDiv || typeof transcriptionDiv.scrollHeight !== 'number' || typeof transcriptionDiv.clientHeight !== 'number') {
        return true;
    }
    const distance = transcriptionDiv.scrollHeight - transcriptionDiv.scrollTop - transcriptionDiv.clientHeight;
    return distance <= 48;
}

function updateScrollBottomButton() {
    if (!scrollBottomBtn) return;
    scrollBottomBtn.hidden = autoFollowBottom || (transcriptList.length === 0 && !partialText);
}

function scrollToBottom(force = false) {
    if (force) {
        autoFollowBottom = true;
    }
    if (autoFollowBottom && transcriptionDiv) {
        transcriptionDiv.scrollTop = transcriptionDiv.scrollHeight;
    }
    updateScrollBottomButton();
}

if (transcriptionDiv && typeof transcriptionDiv.addEventListener === 'function') {
    transcriptionDiv.addEventListener('scroll', () => {
        autoFollowBottom = isNearBottom();
        updateScrollBottomButton();
    });
}

function syncControlsState() {
    const modelReady = modelState === 'ready';
    const modelLoading = modelState === 'loading';
    const busy = isRunning || isStopping || isFileTranscribing;

    if (startBtn) {
        startBtn.disabled = busy || !modelReady;
    }
    if (startBtnText) {
        if (modelLoading) {
            startBtnText.textContent = t('action.loadingModel');
        } else if (modelState === 'error') {
            startBtnText.textContent = t('action.modelNotReady');
        } else {
            startBtnText.textContent = t('action.start');
        }
    }
    if (pauseBtn) {
        pauseBtn.hidden = !isRunning;
        pauseBtn.disabled = !isRunning || isStopping;
        pauseBtn.className = isPaused ? 'button button-resume' : 'button button-pause';
    }
    if (pauseBtnText) {
        pauseBtnText.textContent = isPaused ? t('action.resume') : t('action.pause');
    }
    if (stopBtn) stopBtn.disabled = !isRunning || isStopping;
    if (importFileBtn) importFileBtn.disabled = busy || !modelReady;
    if (modelSelect) modelSelect.disabled = busy || modelLoading;
    if (deviceSelect) deviceSelect.disabled = busy;
    if (systemDeviceSelect) systemDeviceSelect.disabled = busy;
    if (refreshDevicesBtn) refreshDevicesBtn.disabled = busy;
    if (clearBtn) clearBtn.disabled = busy;
    if (newRecordingBtn) newRecordingBtn.disabled = busy;
    if (drawerNewRecordingBtn) drawerNewRecordingBtn.disabled = busy;
    if (saveBtn) saveBtn.disabled = busy;
    if (exportFormatSelect) exportFormatSelect.disabled = busy;
    refreshAllCustomSelects();
}

function applyModelStatus(data) {
    if (!data) return;
    if (data.backend && data.device) {
        updateBackendInfo(data);
    }
    if (data.model && modelSelect && data.status !== 'loading') {
        modelSelect.value = data.model;
    }
    if (data.status) {
        modelState = data.status;
    }

    if (modelStatusBar && modelStatusText && retryModelBtn) {
        if (modelState === 'loading') {
            const target = data.loading_model || data.model || '';
            modelStatusBar.hidden = false;
            modelStatusBar.className = 'model-status-bar is-loading';
            modelStatusText.textContent = `正在准备模型 ${target}（首次使用可能需要下载）...`;
            retryModelBtn.hidden = true;
            if (!isRunning && !isFileTranscribing) {
                statusIndicator.className = 'status-indicator status-loading';
                statusText.textContent = `正在加载模型 ${target}...`;
            }
        } else if (modelState === 'error') {
            modelStatusBar.hidden = false;
            modelStatusBar.className = 'model-status-bar is-error';
            modelStatusText.textContent = data.error || '模型加载失败，请检查网络或本地缓存后重试。';
            retryModelBtn.hidden = false;
            if (!isRunning && !isFileTranscribing) {
                statusIndicator.className = 'status-indicator status-error';
                statusText.textContent = '模型加载失败';
            }
        } else if (modelState === 'ready') {
            modelStatusBar.hidden = true;
            retryModelBtn.hidden = true;
            if (!isRunning && !isFileTranscribing) {
                statusIndicator.className = 'status-indicator status-inactive';
                statusText.textContent = '准备就绪';
            }
        }
    }
    syncControlsState();
}

function syncAudioSourceUI() {
    const effectiveSystem = hasSystemDevice && systemAudioEnabled;

    if (micToggleSwitch) {
        micToggleSwitch.checked = micEnabled;
        micToggleSwitch.disabled = false;
    }
    if (systemToggleSwitch) {
        systemToggleSwitch.checked = effectiveSystem;
        systemToggleSwitch.disabled = !hasSystemDevice;
    }
    if (quickMicBtn) {
        quickMicBtn.className = `quick-source-btn ${micEnabled ? 'is-on' : 'is-muted'}`;
        if (typeof quickMicBtn.setAttribute === 'function') {
            quickMicBtn.setAttribute('aria-pressed', String(micEnabled));
        }
        quickMicBtn.title = micEnabled ? '麦克风已开启（点击随时静音）' : '麦克风已静音（点击随时开启）';
    }
    if (quickSystemBtn) {
        quickSystemBtn.disabled = !hasSystemDevice;
        quickSystemBtn.className = `quick-source-btn ${!hasSystemDevice ? 'is-off' : effectiveSystem ? 'is-on is-system' : 'is-muted'}`;
        if (typeof quickSystemBtn.setAttribute === 'function') {
            quickSystemBtn.setAttribute('aria-pressed', String(effectiveSystem));
        }
        quickSystemBtn.title = !hasSystemDevice
            ? '请先在右侧「电脑音频」选择回环设备'
            : effectiveSystem
                ? '电脑音频已开启（点击随时静音）'
                : '电脑音频已静音（点击随时开启）';
    }
    if (micLevelHint && !micEnabled) {
        micLevelHint.textContent = t('settings.levelMuted');
        if (micMeterFill) micMeterFill.style.width = '0%';
    } else if (micLevelHint && !isRunning) {
        micLevelHint.textContent = t('settings.levelIdle');
    }
    if (systemLevelHint) {
        if (!hasSystemDevice) {
            systemLevelHint.textContent = t('settings.levelNotSelected');
        } else if (!systemAudioEnabled) {
            systemLevelHint.textContent = t('settings.levelMuted');
            if (systemMeterFill) systemMeterFill.style.width = '0%';
        } else if (!isRunning) {
            systemLevelHint.textContent = t('settings.levelEnabled');
        }
    }
    if (isRunning && !isPaused && !isStopping) {
        if (!micEnabled && !effectiveSystem) {
            statusIndicator.className = 'status-indicator status-loading';
            statusText.textContent = t('status.allMuted');
        } else {
            statusIndicator.className = 'status-indicator status-active';
            statusText.textContent = t('status.transcribing');
        }
    }
}

function applyAudioSourcesState(data) {
    if (!data) return;
    if (typeof data.has_system_device === 'boolean') {
        hasSystemDevice = data.has_system_device;
    }
    if (typeof data.mic_enabled === 'boolean') {
        micEnabled = data.mic_enabled;
    }
    if (typeof data.system_enabled === 'boolean') {
        systemAudioEnabled = data.system_enabled;
    }
    syncAudioSourceUI();
}

function toggleAudioSource(source, explicitValue) {
    if (source === 'system' && !hasSystemDevice) {
        showToast('请先在右侧「电脑音频」选择回环设备', 'info');
        syncAudioSourceUI();
        return;
    }
    const nextMic = source === 'mic'
        ? (typeof explicitValue === 'boolean' ? explicitValue : !micEnabled)
        : undefined;
    const nextSys = source === 'system'
        ? (typeof explicitValue === 'boolean' ? explicitValue : !systemAudioEnabled)
        : undefined;

    if (nextMic !== undefined) micEnabled = nextMic;
    if (nextSys !== undefined) systemAudioEnabled = nextSys;
    syncAudioSourceUI();

    const body = {};
    if (nextMic !== undefined) body.mic_enabled = nextMic;
    if (nextSys !== undefined) body.system_enabled = nextSys;

    fetch('/audio_sources', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                applyAudioSourcesState(data);
            } else {
                applyAudioSourcesState(data);
                showToast(data.message || '切换音频源失败', 'error');
            }
        })
        .catch(error => {
            showToast('切换音频源失败: ' + error, 'error');
        });
}

function updateAudioLevels(data) {
    const mic = micEnabled ? Math.max(0, Math.min(1, Number(data && data.mic) || 0)) : 0;
    const effectiveSystem = hasSystemDevice && systemAudioEnabled;
    const sys = effectiveSystem ? Math.max(0, Math.min(1, Number(data && data.system) || 0)) : 0;
    if (micMeterFill) {
        micMeterFill.style.width = `${Math.round(mic * 100)}%`;
    }
    if (systemMeterFill) {
        systemMeterFill.style.width = `${Math.round(sys * 100)}%`;
    }
    if (micLevelHint) {
        if (!micEnabled) {
            micLevelHint.textContent = t('settings.levelMuted');
        } else if (!isRunning) {
            micLevelHint.textContent = t('settings.levelIdle');
        } else if (isPaused) {
            micLevelHint.textContent = t('settings.levelPaused');
        } else if (mic >= 0.08) {
            micLevelHint.textContent = t('settings.levelActive');
        } else {
            micLevelHint.textContent = t('settings.levelSilent');
        }
    }
    if (systemLevelHint) {
        if (!hasSystemDevice) {
            systemLevelHint.textContent = t('settings.levelNotSelected');
        } else if (!systemAudioEnabled) {
            systemLevelHint.textContent = t('settings.levelMuted');
        } else if (!isRunning) {
            systemLevelHint.textContent = t('settings.levelEnabled');
        } else if (isPaused) {
            systemLevelHint.textContent = t('settings.levelPaused');
        } else if (sys >= 0.08) {
            systemLevelHint.textContent = t('settings.levelActive');
        } else {
            systemLevelHint.textContent = t('settings.levelSilent');
        }
    }
}

function handleFileProgress(data) {
    if (!data || !fileProgressBar) return;
    const stage = data.stage;
    const pct = Math.max(0, Math.min(100, Number(data.percent) || 0));
    if (stage === 'decoding' || stage === 'transcribing') {
        isFileTranscribing = true;
        fileProgressBar.hidden = false;
        const label = stage === 'decoding' ? '正在解码音视频' : '正在本地转写';
        if (fileProgressLabel) fileProgressLabel.textContent = `${label}：${data.filename || ''}`;
        if (fileProgressPercent) fileProgressPercent.textContent = `${pct}%`;
        if (fileProgressFill) fileProgressFill.style.width = `${pct}%`;
        statusIndicator.className = 'status-indicator status-loading';
        statusText.textContent = `${label} (${pct}%)...`;
        syncControlsState();
    } else if (stage === 'done') {
        isFileTranscribing = false;
        if (fileProgressPercent) fileProgressPercent.textContent = '100%';
        if (fileProgressFill) fileProgressFill.style.width = '100%';
        setTimeout(() => {
            if (!isFileTranscribing && fileProgressBar) fileProgressBar.hidden = true;
        }, 1200);
        statusIndicator.className = 'status-indicator status-inactive';
        statusText.textContent = '文件转写完成';
        syncControlsState();
    } else if (stage === 'error') {
        isFileTranscribing = false;
        fileProgressBar.hidden = true;
        statusIndicator.className = 'status-indicator status-error';
        statusText.textContent = '文件转写失败';
        syncControlsState();
    }
}

function connectWebSocket() {
    if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
    }
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    socket = new WebSocket(wsUrl);

    socket.onopen = function() {
        isConnected = true;
        reconnectAttempts = 0;
        disconnectToastShown = false;
        connectionText.textContent = t('conn.connected');
        connectionDot.className = 'connection-dot connected';
        loadAudioDevices();
        loadHistorySessions();
    };

    socket.onmessage = function(event) {
        const data = JSON.parse(event.data);
        switch (data.event) {
            case 'transcription':
                handleTranscription(data.data);
                break;
            case 'transcription_partial':
                handlePartialTranscription(data.data.text || '');
                break;
            case 'transcript_snapshot':
                transcriptList = data.data.transcript || [];
                partialText = data.data.partial || '';
                updateSessionHeader(data.data.session_id, data.data.session_title);
                setCurrentSummaries(data.data.summaries, data.data.summary || '', true);
                saveTranscriptToStorage();
                renderTranscription();
                break;
            case 'status':
                handleStatus(data.data);
                break;
            case 'model_status':
                applyModelStatus(data.data);
                break;
            case 'file_progress':
                handleFileProgress(data.data);
                break;
            case 'sessions_updated':
                loadHistorySessions();
                break;
            case 'backend':
                updateBackendInfo(data.data);
                showToast('推理设备已切换为 CPU', 'info');
                break;
            case 'timestamp_setting':
                handleTimestampSetting(data.data);
                break;
            case 'error':
                showToast(data.data.message, 'error');
                break;
            case 'audio_level':
                updateAudioLevels(data.data);
                break;
            case 'audio_sources':
                applyAudioSourcesState(data.data);
                break;
            case 'notice':
                showToast(data.data.message, 'info');
                break;
            case 'clear':
                transcriptList = [];
                partialText = '';
                updateSessionHeader(null, '');
                setCurrentSummary('');
                renderTranscription();
                break;
            default:
                console.log('收到未知类型的消息:', data);
        }
    };

    socket.onclose = function() {
        isConnected = false;
        connectionText.textContent = t('conn.disconnected');
        connectionDot.className = 'connection-dot';
        updateAudioLevels({ mic: 0, system: 0 });

        if (!disconnectToastShown) {
            disconnectToastShown = true;
            showToast('与本地服务的连接已断开，正在自动重连...', 'info');
        }
        const delay = Math.min(10000, Math.round(1500 * Math.pow(1.6, reconnectAttempts)));
        reconnectAttempts += 1;
        reconnectTimer = setTimeout(() => {
            if (!isConnected) {
                connectWebSocket();
            }
        }, delay);
    };

    socket.onerror = function(error) {
        console.error('WebSocket 错误:', error);
    };
}

function applyAudioDevicesData(data) {
    if (data.status === 'error') {
        showToast(data.message, 'error');
        deviceInfo.textContent = '获取音频设备失败';
        return;
    }

    audioDevices = data.devices || [];
    defaultDeviceId = data.default;

    deviceSelect.innerHTML = '';
    systemDeviceSelect.innerHTML = '';

    const offOption = document.createElement('option');
    offOption.value = 'off';
    if (typeof offOption.setAttribute === 'function') {
        offOption.setAttribute('data-i18n', 'settings.systemOff');
    }
    offOption.textContent = t('settings.systemOff');
    systemDeviceSelect.appendChild(offOption);

    audioDevices.forEach(device => {
        const option = document.createElement('option');
        option.value = device.id;
        option.textContent = device.name;
        if (device.virtual) {
            systemDeviceSelect.appendChild(option);
        } else {
            if (device.id === defaultDeviceId || device.default) {
                option.textContent += ` (${t('settings.defaultBadge')})`;
            }
            deviceSelect.appendChild(option);
        }
    });

    if (data.microphone !== null && data.microphone !== undefined) {
        deviceSelect.value = String(data.microphone);
    }
    if (data.system === null || data.system === undefined) {
        systemDeviceSelect.value = 'off';
        hasSystemDevice = false;
    } else {
        systemDeviceSelect.value = String(data.system);
        hasSystemDevice = true;
    }

    if (typeof data.mic_enabled === 'boolean') {
        micEnabled = data.mic_enabled;
    }
    if (typeof data.system_audio_enabled === 'boolean') {
        systemAudioEnabled = data.system_audio_enabled;
    } else {
        systemAudioEnabled = hasSystemDevice;
    }

    updateDeviceInfo();
    updateSystemDeviceInfo(data.output_name || '');
    refreshCustomSelect(deviceSelect);
    refreshCustomSelect(systemDeviceSelect);
    syncAudioSourceUI();
}

function loadAudioDevices() {
    fetch('/audio_devices')
        .then(response => response.json())
        .then(applyAudioDevicesData)
        .catch(error => {
            console.error('获取音频设备失败:', error);
            showToast('获取音频设备失败，请稍后重试', 'error');
            deviceInfo.textContent = '获取音频设备失败';
        });
}

function refreshAudioDevices() {
    if (isRunning) {
        showToast('请先停止转写再刷新音频设备', 'info');
        return;
    }
    fetch('/refresh_audio_devices', { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            applyAudioDevicesData(data);
            if (data.status !== 'error') {
                showToast('音频设备列表已刷新', 'success');
            }
        })
        .catch(error => {
            showToast('刷新设备失败: ' + error, 'error');
        });
}

function updateDeviceInfo() {
    const selectedDeviceId = deviceSelect.value;

    if (selectedDeviceId === 'default') {
        deviceInfo.textContent = t('settings.defaultDeviceInfo');
        return;
    }

    const selectedDevice = audioDevices.find(device => device.id.toString() === selectedDeviceId);
    if (selectedDevice) {
        deviceInfo.textContent = t('settings.channels', { name: selectedDevice.name, channels: selectedDevice.channels });
        if (selectedDevice.id === defaultDeviceId || selectedDevice.default) {
            const space = document.createTextNode(' ');
            const badge = document.createElement('span');
            badge.className = 'device-default-badge';
            badge.textContent = t('settings.defaultBadge');
            deviceInfo.appendChild(space);
            deviceInfo.appendChild(badge);
        }
    } else if (audioDevices.length) {
        deviceInfo.textContent = uiLang === 'en' ? 'Unknown device' : '未知设备';
    }
}

function updateSystemDeviceInfo(outputName) {
    if (outputName !== undefined) lastOutputDeviceName = outputName || '';
    if (systemDeviceSelect.value === 'off') {
        systemDeviceInfo.textContent = t('settings.systemOnlyMic');
        return;
    }
    const output = lastOutputDeviceName ? t('settings.systemOutputPrefix', { name: lastOutputDeviceName }) : '';
    systemDeviceInfo.textContent = t('settings.systemDualDesc', { output });
}

function selectDevice() {
    const deviceId = deviceSelect.value;

    if (isRunning) {
        showToast('请先停止转写再切换音频设备', 'info');
        loadAudioDevices();
        return;
    }

    fetch('/select_device', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_id: deviceId })
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                showToast(data.message, 'success');
                updateDeviceInfo();
            } else {
                showToast(data.message, 'error');
                loadAudioDevices();
            }
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
            loadAudioDevices();
        });
}

function selectSystemDevice() {
    const deviceId = systemDeviceSelect.value;
    if (isRunning) {
        showToast('请先停止转写再切换电脑音频', 'info');
        loadAudioDevices();
        return;
    }
    fetch('/select_system_device', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_id: deviceId })
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                showToast(data.message, 'success');
                loadAudioDevices();
            } else {
                showToast(data.message, 'error');
                loadAudioDevices();
            }
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
            loadAudioDevices();
        });
}

/* ==================== 历史记录抽屉 ==================== */

function openHistoryDrawer() {
    if (historyBackdrop) historyBackdrop.hidden = false;
    if (historyDrawer) historyDrawer.hidden = false;
    loadHistorySessions(historySearchInput ? historySearchInput.value : '');
}

function closeHistoryDrawer() {
    if (historyBackdrop) historyBackdrop.hidden = true;
    if (historyDrawer) historyDrawer.hidden = true;
}

function onHistorySearchInput() {
    if (historySearchTimer) clearTimeout(historySearchTimer);
    historySearchTimer = setTimeout(() => {
        loadHistorySessions(historySearchInput ? historySearchInput.value : '');
    }, 200);
}

function loadHistorySessions(query = '') {
    const url = query ? `/sessions?q=${encodeURIComponent(query)}` : '/sessions';
    fetch(url)
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'success') return;
            historySessions = data.sessions || [];
            if (historyCountBadge && !query) {
                historyCountBadge.textContent = String(historySessions.length);
                historyCountBadge.hidden = historySessions.length === 0;
            }
            renderHistoryList();
        })
        .catch(error => {
            console.error('加载历史记录失败:', error);
        });
}

function renderHistoryList() {
    if (!historyList) return;
    historyList.innerHTML = '';
    if (!historySessions.length) {
        const empty = document.createElement('div');
        empty.className = 'history-empty';
        empty.textContent = (historySearchInput && historySearchInput.value.trim())
            ? t('history.emptyMatch')
            : t('history.empty');
        historyList.appendChild(empty);
        return;
    }

    historySessions.forEach(session => {
        const card = document.createElement('div');
        card.className = `history-item${session.id === currentSessionId ? ' is-active' : ''}`;

        const main = document.createElement('button');
        main.type = 'button';
        main.className = 'history-item-main';
        main.onclick = () => selectHistorySession(session.id);

        const top = document.createElement('div');
        top.className = 'history-item-top';

        const titleEl = document.createElement('strong');
        titleEl.className = 'history-item-title';
        titleEl.textContent = session.title;

        const tags = document.createElement('div');
        tags.className = 'history-tags';

        const hasSummary = Boolean(session.has_summary || (session.summary && String(session.summary).trim()));
        if (hasSummary) {
            const summaryTag = document.createElement('span');
            summaryTag.className = 'history-summary-tag';
            summaryTag.textContent = t('history.tagSummary');
            tags.appendChild(summaryTag);
        }

        const tag = document.createElement('span');
        tag.className = `history-source-tag${session.source === 'file' ? ' is-file' : ''}`;
        tag.textContent = session.source === 'file' ? t('history.tagFile') : t('history.tagRecording');
        tags.appendChild(tag);

        top.appendChild(titleEl);
        top.appendChild(tags);

        const preview = document.createElement('p');
        preview.className = 'history-item-preview';
        preview.textContent = session.preview || t('history.noPreview');

        const meta = document.createElement('div');
        meta.className = 'history-item-meta';
        const timeText = (session.updated_at || session.created_at || '').replace('T', ' ').slice(0, 16);
        meta.textContent = t('history.meta', {
            time: timeText,
            count: session.char_count || 0,
            duration: formatDuration(session.duration_seconds || 0),
        });

        main.appendChild(top);
        main.appendChild(preview);
        main.appendChild(meta);

        const actions = document.createElement('div');
        actions.className = 'history-item-actions';

        const renameBtn = document.createElement('button');
        renameBtn.type = 'button';
        renameBtn.className = 'mini-action';
        renameBtn.textContent = t('history.rename');
        renameBtn.onclick = (e) => {
            e.stopPropagation();
            promptRenameSession(session.id, session.title);
        };

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'mini-action mini-action-danger';
        delBtn.textContent = t('history.delete');
        delBtn.onclick = (e) => {
            e.stopPropagation();
            deleteHistorySession(session.id, session.title);
        };

        actions.appendChild(renameBtn);
        actions.appendChild(delBtn);

        card.appendChild(main);
        card.appendChild(actions);
        historyList.appendChild(card);
    });
}

function selectHistorySession(sessionId) {
    if (isRunning || isFileTranscribing) {
        showToast('请先停止当前转写再切换历史记录', 'info');
        return;
    }
    fetch(`/sessions/${sessionId}/load`, { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'success') {
                showToast(data.message || '加载失败', 'error');
                return;
            }
            const session = data.session;
            transcriptList = session.segments || [];
            partialText = '';
            updateSessionHeader(session.id, session.title);
            setCurrentSummaries(session.summaries, session.summary || '', true);
            recordingTime.textContent = formatDuration(session.duration_seconds || 0);
            saveTranscriptToStorage();
            renderTranscription();
            renderHistoryList();
            closeHistoryDrawer();
            showToast(`已载入：${session.title}`, 'success');
        })
        .catch(error => {
            showToast('加载记录失败: ' + error, 'error');
        });
}

function promptRenameCurrentSession() {
    if (currentSessionId === null || currentSessionId === undefined) return;
    promptRenameSession(currentSessionId, currentSessionTitle);
}

async function promptRenameSession(sessionId, oldTitle) {
    const next = await openAppDialog({
        mode: 'prompt',
        kicker: 'RENAME RECORD',
        title: '重命名记录',
        message: '为这条转写记录起一个便于搜索的名称：',
        defaultValue: oldTitle || '',
        placeholder: '例如：产品周会纪要',
        confirmText: '保存名称',
        danger: false,
    });
    if (!next || next === oldTitle) return;
    fetch(`/sessions/${sessionId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: next }),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                if (sessionId === currentSessionId) {
                    updateSessionHeader(sessionId, data.title);
                }
                loadHistorySessions(historySearchInput ? historySearchInput.value : '');
                showToast('标题已更新', 'success');
            } else {
                showToast(data.message || '重命名失败', 'error');
            }
        })
        .catch(error => showToast('重命名失败: ' + error, 'error'));
}

async function deleteHistorySession(sessionId, title) {
    const confirmed = await openAppDialog({
        mode: 'confirm',
        kicker: 'DELETE RECORD',
        title: '确认删除记录',
        message: `确定要永久删除「${title}」吗？删除后将无法恢复。`,
        confirmText: '确认删除',
        danger: true,
    });
    if (!confirmed) return;
    fetch(`/sessions/${sessionId}`, { method: 'DELETE' })
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'success') {
                showToast(data.message || '删除失败', 'error');
                return;
            }
            if (sessionId === currentSessionId) {
                transcriptList = [];
                partialText = '';
                updateSessionHeader(null, '');
                setCurrentSummary('');
                clearTranscriptFromStorage();
                renderTranscription();
            }
            loadHistorySessions(historySearchInput ? historySearchInput.value : '');
            showToast('记录已删除', 'info');
        })
        .catch(error => showToast('删除失败: ' + error, 'error'));
}

/* ==================== 音视频文件导入与拖拽转写 ==================== */

function triggerFileImport() {
    if (isRunning || isFileTranscribing) {
        showToast('请先等待当前转写完成', 'info');
        return;
    }
    if (modelState !== 'ready') {
        showToast('模型尚未就绪，请等待模型加载完成', 'info');
        return;
    }
    if (mediaFileInput) {
        mediaFileInput.value = '';
        mediaFileInput.click();
    }
}

function handleFileInputChange(event) {
    const file = event && event.target && event.target.files && event.target.files[0];
    if (file) {
        uploadMediaFileForTranscription(file);
    }
}

function uploadMediaFileForTranscription(file) {
    if (!file) return;
    if (isRunning || isFileTranscribing) {
        showToast('请先停止当前实时转写，再导入文件', 'info');
        return;
    }
    if (modelState !== 'ready') {
        showToast('模型正在准备中，请稍候完成后再导入文件', 'info');
        return;
    }
    handleFileProgress({ stage: 'decoding', percent: 5, filename: file.name });
    fetch(`/transcribe_file?filename=${encodeURIComponent(file.name)}`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/octet-stream',
            'X-File-Name': encodeURIComponent(file.name),
        },
        body: file,
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                updateSessionHeader(data.session_id, data.session_title);
                recordingTime.textContent = formatDuration(data.duration_seconds || 0);
                loadHistorySessions();
                showToast(data.message || '文件转写完成', 'success');
            } else {
                handleFileProgress({ stage: 'error', percent: 0, filename: file.name });
                showToast(data.message || '文件转写失败', 'error');
            }
        })
        .catch(error => {
            handleFileProgress({ stage: 'error', percent: 0, filename: file.name });
            showToast('上传转写失败: ' + error, 'error');
        });
}

if (transcriptStage && typeof transcriptStage.addEventListener === 'function') {
    let dragDepth = 0;
    transcriptStage.addEventListener('dragenter', (e) => {
        e.preventDefault();
        dragDepth += 1;
        if (dropOverlay && !isRunning && !isFileTranscribing) dropOverlay.hidden = false;
    });
    transcriptStage.addEventListener('dragover', (e) => {
        e.preventDefault();
    });
    transcriptStage.addEventListener('dragleave', (e) => {
        e.preventDefault();
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0 && dropOverlay) dropOverlay.hidden = true;
    });
    transcriptStage.addEventListener('drop', (e) => {
        e.preventDefault();
        dragDepth = 0;
        if (dropOverlay) dropOverlay.hidden = true;
        const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) uploadMediaFileForTranscription(file);
    });
}

/* ==================== 在线校对（编辑分段文本） ==================== */

function startInlineSegmentEdit(segmentId, textSpan) {
    if (isRunning || isFileTranscribing || segmentId === undefined || segmentId === null) {
        return;
    }
    const item = transcriptList.find(entry => entry.segment_id === segmentId);
    if (!item || !textSpan || !textSpan.parentNode) return;

    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'segment-inline-input';
    input.value = item.text;
    input.setAttribute('aria-label', '编辑转写段落');

    let finished = false;
    const finish = (commit) => {
        if (finished) return;
        finished = true;
        const nextText = input.value.trim();
        if (commit && nextText && nextText !== item.text) {
            saveEditedSegment(segmentId, nextText, textSpan, input);
        } else {
            textSpan.textContent = item.text;
            if (input.parentNode) input.parentNode.replaceChild(textSpan, input);
        }
    };

    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            finish(true);
        } else if (e.key === 'Escape') {
            e.preventDefault();
            finish(false);
        }
    });
    input.addEventListener('blur', () => finish(true));

    textSpan.parentNode.replaceChild(input, textSpan);
    input.focus();
    input.select();
}

function saveEditedSegment(segmentId, nextText, textSpan, inputEl) {
    const endpoint = currentSessionId !== null && currentSessionId !== undefined
        ? `/sessions/${currentSessionId}/segments/${segmentId}`
        : `/segments/${segmentId}`;
    fetch(endpoint, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: nextText }),
    })
        .then(response => response.json())
        .then(data => {
            const item = transcriptList.find(entry => entry.segment_id === segmentId);
            if (data.status === 'success' && item) {
                item.text = data.text;
                textSpan.textContent = data.text;
                saveTranscriptToStorage();
                updateTranscriptCounters();
                showToast('已保存修改', 'success');
            } else {
                showToast(data.message || '保存修改失败', 'error');
            }
        })
        .catch(error => {
            showToast('保存修改失败: ' + error, 'error');
        })
        .finally(() => {
            if (inputEl && inputEl.parentNode) {
                inputEl.parentNode.replaceChild(textSpan, inputEl);
            }
        });
}

/* ==================== 页面初始化与渲染 ==================== */

window.addEventListener('load', function() {
    initAllCustomSelects();
    initUiLanguage();
    loadPreferences();
    loadUserSettings();
    loadTranscriptFromStorage();
    connectWebSocket();
});

function createSegmentElement(item, isPartial = false) {
    const entry = document.createElement('div');
    entry.className = isPartial ? 'transcript-entry transcript-partial' : 'transcript-entry';
    if (!isPartial && item.segment_id !== undefined) {
        entry.dataset = entry.dataset || {};
        entry.dataset.segmentId = String(item.segment_id);
    }
    if (!isPartial && showTimestamp && item.timestamp) {
        const timestamp = document.createElement('span');
        timestamp.className = 'timestamp';
        timestamp.textContent = `[${item.timestamp}]`;
        entry.appendChild(timestamp);
    }
    const speakerLabel = getSpeakerLabel(item.speaker);
    if (!isPartial && item.speaker && speakerLabel) {
        const badge = document.createElement('span');
        badge.className = `speaker-badge speaker-${item.speaker}`;
        badge.textContent = speakerLabel;
        entry.appendChild(badge);
    }
    const text = document.createElement('span');
    text.className = isPartial ? 'transcript-text' : 'transcript-text is-editable';
    if (!isPartial && transcriptSearchQuery) {
        appendHighlightedText(text, item.text, transcriptSearchQuery);
    } else {
        text.textContent = item.text;
    }
    if (!isPartial && item.segment_id !== undefined) {
        text.title = '点击在线修改文字';
        text.onclick = () => startInlineSegmentEdit(item.segment_id, text);
    }
    entry.appendChild(text);
    return entry;
}

function updateTranscriptCounters() {
    const combinedText = transcriptList.map(item => item.text).join('') + partialText;
    transcriptCount.textContent = t('transcript.chars', { count: Array.from(combinedText).length });
    emptyState.hidden = combinedText.length > 0;
}

function removePartialNodes() {
    if (!transcriptionDiv || !transcriptionDiv.children) return;
    const children = transcriptionDiv.children;
    for (let i = children.length - 1; i >= 0; i -= 1) {
        const node = children[i];
        if (node && typeof node.className === 'string' && node.className.includes('transcript-partial')) {
            if (typeof node.remove === 'function') {
                node.remove();
            } else if (Array.isArray(children)) {
                children.splice(i, 1);
            }
        }
    }
}

function appendPartialNodes() {
    if (!partialText) return;
    const pending = currentMode === 'segments'
        ? displaySegments([{ text: partialText }])
        : [{ text: partialText }];
    pending.forEach(item => {
        transcriptionDiv.appendChild(createSegmentElement(item, true));
    });
}

function handlePartialTranscription(text) {
    partialText = text || '';
    updateTranscriptCounters();
    removePartialNodes();
    appendPartialNodes();
    scrollToBottom();
}

function handleTranscription(data) {
    const item = {
        text: data.text,
        timestamp: data.timestamp,
        start_seconds: data.start_seconds,
        end_seconds: data.end_seconds,
        speaker: data.speaker || '',
        utterance: data.utterance,
        segment_id: data.segment_id
    };
    const isReplace = Boolean(
        data.replace && transcriptList.length &&
        (data.segment_id !== undefined
            ? transcriptList[transcriptList.length - 1].segment_id === data.segment_id
            : transcriptList[transcriptList.length - 1].utterance === data.utterance)
    );
    const prevSpeaker = isReplace ? (transcriptList[transcriptList.length - 1].speaker || '') : '';
    if (isReplace) {
        transcriptList[transcriptList.length - 1] = item;
    } else {
        transcriptList.push(item);
    }
    saveTranscriptToStorage();

    if (!transcriptSearchQuery && currentMode === 'segments' && item.segment_id !== undefined && transcriptionDiv && transcriptionDiv.children) {
        removePartialNodes();
        const existingCount = transcriptionDiv.children.length;
        if (isReplace && existingCount === transcriptList.length && prevSpeaker === item.speaker) {
            const lastNode = transcriptionDiv.children[existingCount - 1];
            const textNodes = lastNode && lastNode.children ? lastNode.children : [];
            const textSpan = textNodes[textNodes.length - 1];
            if (textSpan) {
                textSpan.textContent = item.text;
                appendPartialNodes();
                updateTranscriptCounters();
                scrollToBottom();
                return;
            }
        } else if (!isReplace && existingCount === transcriptList.length - 1) {
            transcriptionDiv.appendChild(createSegmentElement(item, false));
            appendPartialNodes();
            updateTranscriptCounters();
            scrollToBottom();
            return;
        }
    }
    renderTranscription();
}

function handleStatus(data) {
    if (data.status === 'started' || data.status === 'already_started') {
        if (data.session_id !== undefined) updateSessionHeader(data.session_id, data.session_title);
        updateStatus(true, false, 0);
    } else if (data.status === 'paused') {
        updateStatus(true, true, data.elapsed_seconds);
    } else if (data.status === 'resumed') {
        updateStatus(true, false, data.elapsed_seconds);
    } else if (data.status === 'stopped' || data.status === 'already_stopped') {
        if (data.session_id !== undefined) updateSessionHeader(data.session_id, data.session_title);
        updateStatus(false, false);
    } else if (data.status === 'connected') {
        if (data.model) {
            modelSelect.value = data.model;
            refreshCustomSelect(modelSelect);
        }
        applyModelStatus({
            status: data.model_status || 'ready',
            model: data.model,
            loading_model: data.loading_model,
            backend: data.backend,
            device: data.device,
            error: data.model_error,
        });
        if (data.language) {
            languageSelect.value = data.language;
            refreshCustomSelect(languageSelect);
        }
        if (typeof data.mic_enabled === 'boolean') {
            micEnabled = data.mic_enabled;
        }
        if (typeof data.system_audio_enabled === 'boolean') {
            systemAudioEnabled = data.system_audio_enabled;
        }
        if (data.session_id !== undefined) {
            updateSessionHeader(data.session_id, data.session_title);
        }
        if (data.running) {
            updateStatus(true, Boolean(data.paused), data.elapsed_seconds || 0);
            if (data.stopping) showStopping();
        }
        syncAudioSourceUI();
    } else if (data.status === 'stopping') {
        showStopping();
    } else if (data.status === 'failed') {
        updateStatus(false, false);
        statusText.textContent = '转写中断';
    }
}

function handleTimestampSetting(data) {
    showTimestamp = data.show_timestamp;
    showTimestampCheckbox.checked = showTimestamp;
    savePreferences();
    renderTranscription();
}

function startRecordingTimer() {
    if (recordingTimerInterval) {
        clearInterval(recordingTimerInterval);
    }
    activeSegmentStartMs = Date.now();
    recordingTimerInterval = setInterval(() => {
        const elapsed = elapsedBaseSeconds + (Date.now() - activeSegmentStartMs) / 1000;
        currentTimestamp = formatDuration(elapsed);
        recordingTime.textContent = currentTimestamp;
    }, 1000);
}

function stopRecordingTimer() {
    if (recordingTimerInterval) {
        clearInterval(recordingTimerInterval);
        recordingTimerInterval = null;
    }
}

/**
 * 顶部居中轻胶囊 Toast 通知（严格使用 textContent 防 XSS，且自动去重）
 */
function showToast(message, type = 'info') {
    const toastContainer = document.querySelector('.toast-container');
    if (!toastContainer) return;

    const text = String(message ?? '');
    // 去重：避免网络抖动时相同提示反复堆叠
    const existing = Array.from(toastContainer.children || []).find(
        node => node && node.dataset && node.dataset.toastText === text
    );
    if (existing && typeof existing.remove === 'function') {
        existing.remove();
    }
    while ((toastContainer.children || []).length >= 3) {
        const first = toastContainer.children[0];
        if (first && typeof first.remove === 'function') first.remove();
        else break;
    }

    const toast = document.createElement('div');
    const variant = type === 'error' ? 'danger' : type === 'success' ? 'success' : 'info';
    toast.className = `toast show bg-${variant}`;
    toast.dataset = toast.dataset || {};
    toast.dataset.toastText = text;

    const dot = document.createElement('span');
    dot.className = 'toast-dot';

    const body = document.createElement('div');
    body.className = 'toast-body';
    body.textContent = text;

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn-close';
    closeBtn.setAttribute('aria-label', '关闭提示');
    closeBtn.onclick = () => toast.remove();

    toast.appendChild(dot);
    toast.appendChild(body);
    toast.appendChild(closeBtn);
    toastContainer.appendChild(toast);

    setTimeout(() => {
        if (typeof toast.remove === 'function') {
            toast.remove();
        }
    }, 4200);
}

function updateStatus(running, paused = false, elapsedSeconds = null) {
    isRunning = running;
    isPaused = running && paused;
    isStopping = false;

    if (elapsedSeconds !== null && elapsedSeconds !== undefined) {
        elapsedBaseSeconds = Number(elapsedSeconds) || 0;
        recordingTime.textContent = formatDuration(elapsedBaseSeconds);
    }

    if (running && isPaused) {
        emptyTitle.textContent = '已暂停聆听';
        emptyHint.textContent = '点击「继续」将无缝续写到当前记录。';
        statusIndicator.className = 'status-indicator status-loading';
        statusText.textContent = '已暂停';
        stopRecordingTimer();
        updateAudioLevels({ mic: 0, system: 0 });
    } else if (running) {
        emptyTitle.textContent = '正在聆听';
        emptyHint.textContent = '请开始说话，识别到的文字会显示在这里。';
        statusIndicator.className = 'status-indicator status-active';
        statusText.textContent = '正在转写...';
        startRecordingTimer();
    } else {
        emptyTitle.textContent = '想说什么，就从这里开始';
        emptyHint.textContent = '点击下方按钮开始实时转写，或直接拖入音视频文件离线转写。';
        statusIndicator.className = `status-indicator ${modelState === 'loading' ? 'status-loading' : modelState === 'error' ? 'status-error' : 'status-inactive'}`;
        statusText.textContent = modelState === 'loading' ? '正在加载模型...' : modelState === 'error' ? '模型加载失败' : '准备就绪';
        stopRecordingTimer();
        updateAudioLevels({ mic: 0, system: 0 });
    }
    syncControlsState();
    syncAudioSourceUI();
}

function showStopping() {
    isStopping = true;
    statusText.textContent = '正在完成最后一段...';
    syncControlsState();
}

function startListening() {
    if (modelState !== 'ready') {
        showToast('模型正在准备中，请稍候完成后再开始转写', 'info');
        return;
    }
    fetch('/start', { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'started') {
                transcriptList = [];
                partialText = '';
                autoFollowBottom = true;
                updateSessionHeader(data.session_id, data.session_title);
                setCurrentSummary('');
                saveTranscriptToStorage();
                renderTranscription();
                updateStatus(true, false, 0);
                showToast('语音转写已开始', 'success');
            } else if (data.status === 'already_started') {
                showToast('语音转写已经在运行中', 'info');
            } else {
                showToast('启动失败: ' + (data.message || '未知错误'), 'error');
            }
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
        });
}

function togglePause() {
    if (!isRunning || isStopping) return;
    const endpoint = isPaused ? '/resume' : '/pause';
    fetch(endpoint, { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'paused') {
                updateStatus(true, true, data.elapsed_seconds);
                showToast('已暂停录音，当前句已自动确认', 'info');
            } else if (data.status === 'resumed') {
                updateStatus(true, false, data.elapsed_seconds);
                showToast('已继续录音', 'success');
            } else if (data.status === 'error') {
                showToast(data.message, 'error');
            }
        })
        .catch(error => {
            showToast('操作失败: ' + error, 'error');
        });
}

function stopListening() {
    showStopping();
    fetch('/stop', { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'already_stopped') updateStatus(false, false);
        })
        .catch(error => {
            updateStatus(true, isPaused);
            showToast('请求错误: ' + error, 'error');
        });
}

function createNewRecording() {
    if (isRunning || isStopping || isFileTranscribing) {
        showToast(t('toast.stopFirst'), 'info');
        return;
    }
    closeHistoryDrawer();
    closeSummaryDrawer();
    if (transcriptList.length === 0 && !partialText && (currentSessionId === null || currentSessionId === undefined)) {
        showToast('当前已是空白录音，点击「开始转写」即可录音', 'info');
        return;
    }
    fetch('/clear', { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'cleared') {
                showToast(data.message || '新建录音失败', 'error');
                return;
            }
            transcriptList = [];
            partialText = '';
            updateSessionHeader(null, '');
            setCurrentSummary('');
            recordingTime.textContent = '00:00:00';
            clearTranscriptFromStorage();
            renderTranscription();
            renderHistoryList();
            showToast('已新建空白录音（原记录已保留在历史记录中）', 'success');
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
        });
}

function clearTranscript() {
    fetch('/clear', { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'cleared') {
                showToast(data.message || '清空失败', 'error');
                return;
            }
            transcriptList = [];
            partialText = '';
            updateSessionHeader(null, '');
            setCurrentSummary('');
            recordingTime.textContent = '00:00:00';
            clearTranscriptFromStorage();
            renderTranscription();
            showToast('已清空当前画布（历史记录不受影响）', 'info');
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
        });
}

function parseFilenameFromHeader(headerValue, fallback) {
    if (!headerValue) return fallback;
    const match = headerValue.match(/filename="?([^";]+)"?/i);
    return match ? match[1] : fallback;
}

function saveText() {
    if (transcriptList.length === 0 && transcriptionDiv.textContent.trim() === '') {
        showToast('没有可保存的内容', 'info');
        return;
    }

    const fmt = exportFormatSelect ? exportFormatSelect.value : 'txt';
    savePreferences();

    const params = new URLSearchParams({ format: fmt });
    if (currentSessionId !== null && currentSessionId !== undefined) {
        params.set('session_id', String(currentSessionId));
    }

    fetch(`/save?${params.toString()}`)
        .then(response => {
            if (response.ok) {
                const filename = parseFilenameFromHeader(
                    response.headers && response.headers.get('Content-Disposition'),
                    `whisprrt_transcript.${fmt}`
                );
                return response.blob().then(blob => ({ blob, filename }));
            }
            return response.json().then(data => {
                throw new Error(data.message || '保存失败');
            });
        })
        .then(({ blob, filename }) => {
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = filename;
            link.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
            showToast(`已导出 ${filename}`, 'success');
        })
        .catch(error => {
            showToast('保存失败: ' + error.message, 'error');
        });
}

function copyTranscript() {
    const entries = transcriptionDiv.querySelectorAll('.transcript-entry');

    if (entries.length === 0) {
        showToast('没有可复制的内容', 'info');
        return;
    }

    let text = '';
    entries.forEach(entry => {
        const timestampEl = entry.querySelector('.timestamp');
        const speakerEl = entry.querySelector('.speaker-badge');
        const textEl = entry.querySelector('.transcript-text');
        if (!textEl) return;
        const parts = [];
        if (timestampEl) parts.push(timestampEl.textContent);
        if (speakerEl) parts.push(`[${speakerEl.textContent}]`);
        parts.push(textEl.textContent);
        text += `${parts.join(' ')}\n`;
    });

    if (text.trim() === '') {
        showToast('没有可复制的内容', 'info');
        return;
    }

    const fallbackCopy = () => {
        const tempElement = document.createElement('textarea');
        tempElement.value = text;
        tempElement.style.position = 'fixed';
        tempElement.style.opacity = '0';
        document.body.appendChild(tempElement);
        tempElement.select();
        document.execCommand('copy');
        document.body.removeChild(tempElement);
        showToast('文本已复制到剪贴板', 'success');
    };

    if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(text)
            .then(() => showToast('文本已复制到剪贴板', 'success'))
            .catch(fallbackCopy);
    } else {
        fallbackCopy();
    }
}

function requestModelLoad(model) {
    applyModelStatus({ status: 'loading', loading_model: model, model });
    fetch('/change_model', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model })
    })
        .then(response => response.json())
        .then(data => {
            applyModelStatus({
                status: data.status === 'success' ? 'ready' : (data.error ? 'error' : modelState),
                model: data.model || data.current || model,
                loading_model: data.loading_model,
                backend: data.backend,
                device: data.device,
                error: data.status === 'success' ? null : (data.error || data.message),
            });
            if (data.status === 'success') {
                showToast(data.message, 'success');
                if (modelCacheDetails && modelCacheDetails.open) {
                    loadModelCache();
                }
            } else {
                if (data.current) {
                    modelSelect.value = data.current;
                    refreshCustomSelect(modelSelect);
                }
                showToast(data.message, 'error');
            }
        })
        .catch(error => {
            applyModelStatus({ status: 'error', error: String(error), model });
            showToast('请求错误: ' + error, 'error');
        });
}

function changeModel() {
    if (isRunning || isFileTranscribing) {
        showToast('请先停止转写再切换模型', 'info');
        return;
    }
    requestModelLoad(modelSelect.value);
}

function retryLoadModel() {
    if (isRunning || isFileTranscribing) return;
    requestModelLoad(modelSelect.value);
}

function updateBackendInfo(data) {
    if (!data || !data.backend || !data.device) return;
    lastBackendInfo = { backend: data.backend, device: data.device };
    const device = { metal: 'Apple GPU (Metal)', cuda: 'NVIDIA GPU (CUDA)', cpu: 'CPU' }[data.device] || data.device;
    backendInfo.textContent = t('settings.backendDevice', { device, backend: data.backend });
}

function changeLanguage() {
    const language = languageSelect.value;

    fetch('/change_language', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ language })
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                showToast(data.message, 'success');
            } else {
                showToast(data.message, 'error');
            }
        })
        .catch(error => {
            showToast('请求错误: ' + error, 'error');
        });
}

function toggleTimestamp() {
    showTimestamp = showTimestampCheckbox.checked;
    savePreferences();
    renderTranscription();
}

document.querySelectorAll('input[name="displayMode"]').forEach(radio => {
    radio.addEventListener('change', (e) => {
        currentMode = e.target.value;
        savePreferences();
        renderTranscription();
    });
});

if (exportFormatSelect && typeof exportFormatSelect.addEventListener === 'function') {
    exportFormatSelect.addEventListener('change', savePreferences);
}

function displaySegments(items) {
    return items.flatMap(item => {
        if (item.segment_id !== undefined) return [item];
        const sentences = item.text.match(/[^。！？!?]*[。！？!?]+[”’」』》）)\]]*|[^。！？!?]+$/gu) || [item.text];
        const parts = [];
        for (const sentence of sentences) {
            const chars = Array.from(sentence.trim());
            for (let i = 0; i < chars.length; i += 120) {
                parts.push(chars.slice(i, i + 120).join(''));
            }
        }
        return parts.map((text, i) => ({ ...item, text, timestamp: i === 0 ? item.timestamp : null }));
    });
}

function renderTranscription() {
    transcriptionDiv.innerHTML = '';
    transcriptSearchMarks = [];
    updateTranscriptCounters();

    if (currentMode === 'transcript') {
        if (transcriptList.length > 0) {
            const entry = document.createElement('div');
            entry.className = 'transcript-entry';
            if (showTimestamp) {
                const timestamp = document.createElement('span');
                timestamp.className = 'timestamp';
                timestamp.textContent = `[${transcriptList[0].timestamp}]`;
                entry.appendChild(timestamp);
            }
            const text = document.createElement('span');
            text.className = 'transcript-text';
            const joined = transcriptList.map(item => item.text).join(' ');
            if (transcriptSearchQuery) {
                appendHighlightedText(text, joined, transcriptSearchQuery);
            } else {
                text.textContent = joined;
            }
            entry.appendChild(text);
            transcriptionDiv.appendChild(entry);
        }
    } else {
        displaySegments(transcriptList).forEach(item => {
            transcriptionDiv.appendChild(createSegmentElement(item, false));
        });
    }

    appendPartialNodes();
    if (transcriptSearchQuery) {
        syncTranscriptSearchHighlight(false);
    } else {
        updateTranscriptSearchCountUI();
        scrollToBottom();
    }
}

/* ==================== 热词设置、模型缓存与 AI 会议纪要 ==================== */

function getSelectedLlmApiFormat() {
    const val = llmApiFormatSelect ? (llmApiFormatSelect.value || '').trim() : '';
    return val === 'anthropic-messages' ? 'anthropic-messages' : 'openai-chat';
}

function syncLlmFormatUI() {
    const fmt = getSelectedLlmApiFormat();
    const isAnthropic = fmt === 'anthropic-messages';
    if (llmFormatHint) {
        llmFormatHint.textContent = isAnthropic
            ? t('summary.formatHintAnthropic')
            : t('summary.formatHintOpenAI');
    }
    if (llmBaseUrlInput) {
        llmBaseUrlInput.placeholder = isAnthropic
            ? 'https://api.anthropic.com/v1'
            : 'http://127.0.0.1:11434/v1';
    }
    if (llmModelInput) {
        llmModelInput.placeholder = isAnthropic
            ? 'claude-sonnet-4-5'
            : 'qwen2.5:7b';
    }
    refreshCustomSelect(llmApiFormatSelect);
}

function onLlmApiFormatChange() {
    syncLlmFormatUI();
}

function applyUserSettings(settings) {
    if (!settings) return;
    if (typeof settings.hotwords === 'string') {
        lastSavedHotwords = settings.hotwords;
        if (hotwordsInput) hotwordsInput.value = settings.hotwords;
    }
    const llm = settings.llm || {};
    if (llmApiFormatSelect) {
        llmApiFormatSelect.value = llm.api_format === 'anthropic-messages'
            ? 'anthropic-messages'
            : 'openai-chat';
        syncLlmFormatUI();
    }
    if (llmBaseUrlInput && llm.base_url) {
        llmBaseUrlInput.value = llm.base_url;
    }
    if (llmModelInput && llm.model) {
        llmModelInput.value = llm.model;
    }
    hasSavedLlmApiKey = Boolean(llm.has_api_key);
    if (llmApiKeyInput) {
        llmApiKeyInput.value = '';
        llmApiKeyInput.placeholder = hasSavedLlmApiKey
            ? '已保存密钥（留空保持不变）'
            : '留空则无需密钥';
    }
    if (clearApiKeyBtn) {
        clearApiKeyBtn.hidden = !hasSavedLlmApiKey;
    }
    if (llm.preset) {
        selectSummaryPreset(llm.preset, false);
    }
    if (llmConfigHint) {
        const protoLabel = llm.api_format === 'anthropic-messages' ? 'Anthropic' : 'OpenAI';
        llmConfigHint.textContent = llm.model ? `${protoLabel} · ${llm.model}` : protoLabel;
    }
}

function loadUserSettings() {
    if (typeof fetch !== 'function') return;
    fetch('/settings')
        .then(response => response.json())
        .then(data => {
            if (data && data.status === 'success' && data.settings) {
                applyUserSettings(data.settings);
            }
        })
        .catch(error => {
            console.error('加载用户设置失败:', error);
        });
}

function saveHotwords() {
    if (!hotwordsInput) return;
    const raw = hotwordsInput.value.trim();
    if (raw === lastSavedHotwords) return;
    fetch('/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ hotwords: raw }),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success' && data.settings) {
                applyUserSettings(data.settings);
                showToast(
                    data.settings.hotwords ? '专业词表已保存，下次转写自动生效' : '已清空专业词表',
                    'success'
                );
            } else {
                showToast(data.message || '保存专业词失败', 'error');
            }
        })
        .catch(error => showToast('保存专业词失败: ' + error, 'error'));
}

function onModelCacheToggle() {
    if (modelCacheDetails && modelCacheDetails.open) {
        loadModelCache();
    }
}

function loadModelCache() {
    if (!modelCacheList) return;
    modelCacheList.innerHTML = '';
    const loading = document.createElement('div');
    loading.className = 'device-info';
    loading.textContent = '正在扫描本机模型缓存...';
    modelCacheList.appendChild(loading);

    fetch('/models/cache')
        .then(response => response.json())
        .then(data => {
            if (!data || data.status !== 'success') {
                throw new Error((data && data.message) || '扫描失败');
            }
            renderModelCacheList(data.items || []);
        })
        .catch(error => {
            modelCacheList.innerHTML = '';
            const err = document.createElement('div');
            err.className = 'device-info';
            err.textContent = '无法读取缓存状态: ' + error;
            modelCacheList.appendChild(err);
        });
}

function formatBytesHuman(bytes) {
    const num = Number(bytes) || 0;
    if (num <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let size = num;
    let idx = 0;
    while (size >= 1024 && idx < units.length - 1) {
        size /= 1024;
        idx += 1;
    }
    return idx === 0 ? `${Math.round(size)} B` : `${size.toFixed(1)} ${units[idx]}`;
}

function renderModelCacheList(items) {
    lastModelCacheItems = items;
    if (!modelCacheList) return;
    modelCacheList.innerHTML = '';
    const totalBytes = items.reduce((acc, item) => acc + (Number(item.size_bytes) || 0), 0);
    if (modelCacheTotal) {
        modelCacheTotal.textContent = totalBytes > 0
            ? t('cache.used', { size: formatBytesHuman(totalBytes) })
            : t('cache.empty');
    }
    if (!items.length) {
        const empty = document.createElement('div');
        empty.className = 'device-info';
        empty.textContent = t('cache.none');
        modelCacheList.appendChild(empty);
        return;
    }

    items.forEach(item => {
        const row = document.createElement('div');
        row.className = 'cache-item';

        const main = document.createElement('div');
        main.className = 'cache-item-main';

        const nameRow = document.createElement('span');
        nameRow.className = 'cache-item-name';
        nameRow.textContent = item.model;
        if (item.active) {
            const badge = document.createElement('span');
            badge.className = 'cache-badge-active';
            badge.textContent = t('cache.inUse');
            nameRow.appendChild(badge);
        }

        const sizeEl = document.createElement('span');
        sizeEl.className = 'cache-item-size';
        sizeEl.textContent = item.cached ? t('cache.cached', { size: item.size_human }) : t('cache.notDownloaded');

        main.appendChild(nameRow);
        main.appendChild(sizeEl);
        row.appendChild(main);

        if (item.cached && !item.active) {
            const cleanBtn = document.createElement('button');
            cleanBtn.type = 'button';
            cleanBtn.className = 'mini-action mini-action-danger';
            cleanBtn.textContent = t('cache.clean');
            cleanBtn.onclick = () => deleteModelCache(item.model, item.size_human);
            row.appendChild(cleanBtn);
        }
        modelCacheList.appendChild(row);
    });
}

async function deleteModelCache(modelName, sizeHuman) {
    const confirmed = await openAppDialog({
        mode: 'confirm',
        kicker: 'CLEAN MODEL CACHE',
        title: `清理 ${modelName} 缓存`,
        message: `确定删除本地模型「${modelName}」缓存（约 ${sizeHuman}）吗？下次选用时将重新下载。`,
        confirmText: '确认清理',
        danger: true,
    });
    if (!confirmed) return;

    fetch(`/models/cache/${encodeURIComponent(modelName)}`, { method: 'DELETE' })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                showToast(data.message || '缓存已清理', 'success');
                loadModelCache();
            } else {
                showToast(data.message || '清理失败', 'error');
            }
        })
        .catch(error => showToast('清理缓存失败: ' + error, 'error'));
}

function renderCurrentSummaryView(metaText) {
    const activeText = (currentSessionSummaries[summaryPreset] || '').trim();
    currentSessionSummary = activeText;
    const anySummary = Object.values(currentSessionSummaries).some(v => typeof v === 'string' && v.trim().length > 0);
    const hasActive = activeText.length > 0;

    if (summaryReadyDot) {
        summaryReadyDot.hidden = !anySummary;
    }
    if (typeof document !== 'undefined' && typeof document.querySelectorAll === 'function') {
        document.querySelectorAll('.preset-dot').forEach(dot => {
            const key = dot.dataset && dot.dataset.presetDot;
            const hasKey = Boolean(key && currentSessionSummaries[key] && String(currentSessionSummaries[key]).trim());
            dot.hidden = !hasKey;
        });
    }
    if (summaryEmpty) {
        summaryEmpty.hidden = hasActive;
    }
    if (summaryEmptyHint && !hasActive) {
        const currentLabel = getSummaryPresetLabel(summaryPreset);
        if (anySummary) {
            const sep = uiLang === 'en' ? ', ' : '、';
            const readyLabels = Object.keys(currentSessionSummaries)
                .filter(k => currentSessionSummaries[k] && String(currentSessionSummaries[k]).trim())
                .map(k => (uiLang === 'en' ? `"${getSummaryPresetLabel(k)}"` : `「${getSummaryPresetLabel(k)}」`))
                .join(sep);
            summaryEmptyHint.textContent = t('summary.emptyOtherSaved', { current: currentLabel, ready: readyLabels });
        } else {
            summaryEmptyHint.textContent = t('summary.emptyDefault');
        }
    }
    if (summaryOutputWrap) {
        summaryOutputWrap.hidden = !hasActive;
    }
    if (summaryOutput) {
        summaryOutput.textContent = activeText;
    }
    if (generateSummaryText && !isGeneratingSummary) {
        generateSummaryText.textContent = hasActive ? t('summary.regenerate') : t('summary.generate');
    }
    if (summaryMetaLabel && metaText) {
        summaryMetaLabel.textContent = metaText;
    } else if (summaryMetaLabel) {
        const label = getSummaryPresetLabel(summaryPreset);
        summaryMetaLabel.textContent = currentSessionId !== null && currentSessionId !== undefined
            ? t('summary.metaSaved', { label })
            : t('summary.metaCanvas', { label });
    }
}

function setCurrentSummaries(summariesMap, legacySummary = '', autoSwitchPreset = false) {
    const next = {};
    if (summariesMap && typeof summariesMap === 'object') {
        ['meeting', 'brief', 'polish'].forEach(key => {
            const val = summariesMap[key];
            if (typeof val === 'string' && val.trim()) {
                next[key] = val.trim();
            }
        });
    }
    if (Object.keys(next).length === 0 && typeof legacySummary === 'string' && legacySummary.trim()) {
        next.meeting = legacySummary.trim();
    }
    currentSessionSummaries = next;

    if (autoSwitchPreset && !next[summaryPreset]) {
        const firstReady = ['meeting', 'brief', 'polish'].find(k => Boolean(next[k]));
        if (firstReady) {
            selectSummaryPreset(firstReady, false);
            return;
        }
    }
    renderCurrentSummaryView();
}

function setCurrentSummary(summary, metaText, preset = null) {
    const clean = typeof summary === 'string' ? summary : '';
    if (!clean.trim() && !preset) {
        currentSessionSummaries = {};
        renderCurrentSummaryView(metaText);
        return;
    }
    const target = preset || summaryPreset;
    if (clean.trim()) {
        currentSessionSummaries[target] = clean;
    } else {
        delete currentSessionSummaries[target];
    }
    renderCurrentSummaryView(metaText);
}

function openSummaryDrawer() {
    if (historyDrawer && !historyDrawer.hidden) closeHistoryDrawer();
    if (summaryBackdrop) summaryBackdrop.hidden = false;
    if (summaryDrawer) summaryDrawer.hidden = false;
    renderCurrentSummaryView();
}

function closeSummaryDrawer() {
    if (summaryBackdrop) summaryBackdrop.hidden = true;
    if (summaryDrawer) summaryDrawer.hidden = true;
}

function selectSummaryPreset(preset, persist = true) {
    if (!['meeting', 'brief', 'polish'].includes(preset)) return;
    summaryPreset = preset;
    if (typeof document !== 'undefined' && typeof document.querySelectorAll === 'function') {
        document.querySelectorAll('.summary-preset-btn').forEach(btn => {
            const active = btn.dataset && btn.dataset.preset === preset;
            if (btn.classList && typeof btn.classList.toggle === 'function') {
                btn.classList.toggle('is-active', active);
            }
        });
    }
    renderCurrentSummaryView();
    if (persist && typeof fetch === 'function') {
        fetch('/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ llm: { preset } }),
        }).catch(() => {});
    }
}

function applyLlmQuickPreset(kind) {
    if (kind === 'ollama') {
        if (llmApiFormatSelect) llmApiFormatSelect.value = 'openai-chat';
        syncLlmFormatUI();
        if (llmBaseUrlInput) llmBaseUrlInput.value = 'http://127.0.0.1:11434/v1';
        if (llmModelInput) llmModelInput.value = 'qwen2.5:7b';
        showToast('已填入 Ollama 默认地址（OpenAI 兼容），可按需修改模型名并保存', 'info');
    } else if (kind === 'lmstudio') {
        if (llmApiFormatSelect) llmApiFormatSelect.value = 'openai-chat';
        syncLlmFormatUI();
        if (llmBaseUrlInput) llmBaseUrlInput.value = 'http://127.0.0.1:1234/v1';
        if (llmModelInput) llmModelInput.value = 'qwen2.5-7b-instruct';
        showToast('已填入 LM Studio 默认地址（OpenAI 兼容），请确认模型名后保存', 'info');
    } else if (kind === 'anthropic') {
        if (llmApiFormatSelect) llmApiFormatSelect.value = 'anthropic-messages';
        syncLlmFormatUI();
        if (llmBaseUrlInput) llmBaseUrlInput.value = 'https://api.anthropic.com/v1';
        if (llmModelInput) llmModelInput.value = 'claude-sonnet-4-5';
        showToast('已切换为 Anthropic Messages 格式，可填入官方或第三方网关地址及 Key 后保存', 'info');
    }
}

function collapseLlmConfig() {
    closeAllCustomSelects();
    if (llmConfigDetails) {
        llmConfigDetails.open = false;
    }
}

function saveLlmSettings() {
    const base_url = llmBaseUrlInput ? llmBaseUrlInput.value.trim() : '';
    const api_format = getSelectedLlmApiFormat();
    const model = llmModelInput ? llmModelInput.value.trim() : '';
    const api_key = llmApiKeyInput ? llmApiKeyInput.value.trim() : '';
    const payload = { base_url, api_format, model, preset: summaryPreset };
    if (api_key) {
        payload.api_key = api_key;
    }

    fetch('/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ llm: payload }),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success' && data.settings) {
                applyUserSettings(data.settings);
                collapseLlmConfig();
                showToast('AI 网关接口配置已保存', 'success');
            } else {
                showToast(data.message || '保存配置失败', 'error');
            }
        })
        .catch(error => showToast('保存配置失败: ' + error, 'error'));
}

function clearLlmApiKey() {
    fetch('/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ llm: { clear_api_key: true } }),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success' && data.settings) {
                applyUserSettings(data.settings);
                showToast('已清除保存的 API Key', 'info');
            } else {
                showToast(data.message || '清除失败', 'error');
            }
        })
        .catch(error => showToast('清除失败: ' + error, 'error'));
}

function generateMeetingSummary() {
    if (isGeneratingSummary) return;
    if (!transcriptList.length) {
        showToast('当前还没有转写内容，请先录音或载入历史记录', 'info');
        return;
    }

    isGeneratingSummary = true;
    const targetPreset = summaryPreset;
    const targetPresetLabel = SUMMARY_PRESET_LABELS[targetPreset] || '纪要';
    collapseLlmConfig();
    if (generateSummaryBtn) generateSummaryBtn.disabled = true;
    if (generateSummaryText) generateSummaryText.textContent = '生成中...';
    if (stopSummaryBtn) stopSummaryBtn.hidden = false;

    const body = {
        preset: targetPreset,
        api_format: getSelectedLlmApiFormat(),
    };
    if (currentSessionId !== null && currentSessionId !== undefined) {
        body.session_id = currentSessionId;
    }
    if (llmBaseUrlInput && llmBaseUrlInput.value.trim()) {
        body.base_url = llmBaseUrlInput.value.trim();
    }
    if (llmModelInput && llmModelInput.value.trim()) {
        body.model = llmModelInput.value.trim();
    }
    if (llmApiKeyInput && llmApiKeyInput.value.trim()) {
        body.api_key = llmApiKeyInput.value.trim();
    }

    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    summaryAbortController = controller;

    const finishGeneration = () => {
        isGeneratingSummary = false;
        summaryAbortController = null;
        if (generateSummaryBtn) generateSummaryBtn.disabled = false;
        if (stopSummaryBtn) stopSummaryBtn.hidden = true;
        renderCurrentSummaryView();
    };

    const runFallbackGenerate = () => fetch('/summary/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller ? controller.signal : undefined,
    })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                const label = `${targetPresetLabel} · 由 ${data.model || 'AI 网关'} 生成${data.session_id ? ' · 已自动保存' : ''}`;
                if (data.summaries && typeof data.summaries === 'object') {
                    Object.assign(currentSessionSummaries, data.summaries);
                }
                setCurrentSummary(data.summary || '', label, targetPreset);
                loadHistorySessions(historySearchInput ? historySearchInput.value : '');
                showToast(`${targetPresetLabel}已生成`, 'success');
            } else {
                showToast(data.message || '生成纪要失败', 'error');
            }
        });

    fetch('/summary/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller ? controller.signal : undefined,
    })
        .then(async response => {
            const contentType = (response.headers && response.headers.get('Content-Type')) || '';
            if (!response.ok || contentType.includes('application/json')) {
                const errData = await response.json().catch(() => ({}));
                showToast(errData.message || '生成纪要失败', 'error');
                return;
            }
            if (!response.body || typeof response.body.getReader !== 'function') {
                await runFallbackGenerate();
                return;
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let buffer = '';
            let assembled = '';
            setCurrentSummary('', `正在实时生成${targetPresetLabel}...`, targetPreset);
            if (summaryPreset === targetPreset) {
                if (summaryEmpty) summaryEmpty.hidden = true;
                if (summaryOutputWrap) summaryOutputWrap.hidden = false;
            }

            while (true) {
                const { value, done } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const parts = buffer.split('\n\n');
                buffer = parts.pop() || '';
                for (const block of parts) {
                    const lines = block.split('\n');
                    let eventName = 'message';
                    let dataLine = '';
                    for (const line of lines) {
                        if (line.startsWith('event:')) eventName = line.slice(6).trim();
                        else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
                    }
                    if (!dataLine) continue;
                    let parsed = null;
                    try { parsed = JSON.parse(dataLine); } catch { continue; }

                    if (eventName === 'delta' && parsed.delta) {
                        assembled += parsed.delta;
                        setCurrentSummary(assembled, `正在实时生成${targetPresetLabel}...`, targetPreset);
                        if (summaryOutput && summaryPreset === targetPreset) {
                            summaryOutput.scrollTop = summaryOutput.scrollHeight;
                        }
                    } else if (eventName === 'done') {
                        const finalText = (parsed.summary || assembled).trim();
                        const label = `${targetPresetLabel} · 由 ${parsed.model || 'AI 网关'} 生成${parsed.session_id ? ' · 已自动保存' : ''}`;
                        if (parsed.summaries && typeof parsed.summaries === 'object') {
                            Object.assign(currentSessionSummaries, parsed.summaries);
                        }
                        setCurrentSummary(finalText, label, targetPreset);
                        loadHistorySessions(historySearchInput ? historySearchInput.value : '');
                        showToast(`${targetPresetLabel}已生成`, 'success');
                    } else if (eventName === 'error') {
                        showToast(parsed.message || '生成纪要失败', 'error');
                    }
                }
            }
        })
        .catch(error => {
            if (error && error.name === 'AbortError') {
                showToast('已停止生成纪要', 'info');
                return;
            }
            showToast('生成纪要请求失败: ' + error, 'error');
        })
        .finally(finishGeneration);
}

function abortMeetingSummary() {
    if (summaryAbortController) {
        summaryAbortController.abort();
    }
}

function renderDetectedLlmModels(models) {
    if (!detectedLlmModels) return;
    detectedLlmModels.innerHTML = '';
    if (!models || !models.length) {
        detectedLlmModels.hidden = true;
        return;
    }
    detectedLlmModels.hidden = false;
    const currentModel = llmModelInput ? llmModelInput.value.trim() : '';
    models.forEach(name => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = `model-chip${name === currentModel ? ' is-selected' : ''}`;
        chip.textContent = name;
        chip.onclick = () => {
            if (llmModelInput) llmModelInput.value = name;
            renderDetectedLlmModels(models);
            showToast(`已选中模型：${name}，点击「保存接口配置」生效`, 'info');
        };
        detectedLlmModels.appendChild(chip);
    });
}

function detectLocalLlmModels() {
    if (detectLlmModelsBtn) detectLlmModelsBtn.disabled = true;
    const payload = {
        api_format: getSelectedLlmApiFormat(),
    };
    if (llmBaseUrlInput && llmBaseUrlInput.value.trim()) {
        payload.base_url = llmBaseUrlInput.value.trim();
    }
    if (llmApiKeyInput && llmApiKeyInput.value.trim()) {
        payload.api_key = llmApiKeyInput.value.trim();
    }
    fetch('/summary/models', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(response => response.json())
        .then(data => {
            if (data.status !== 'success') {
                showToast(data.message || '探测可用模型失败', 'error');
                return;
            }
            const models = data.models || [];
            renderDetectedLlmModels(models);
            if (models.length) {
                if (llmModelInput && !llmModelInput.value.trim()) {
                    llmModelInput.value = models[0];
                }
                showToast(`已发现 ${models.length} 个可用模型`, 'success');
            } else {
                showToast('网关已连通，但未返回模型列表（可手动填写模型名称）', 'info');
            }
        })
        .catch(error => showToast('探测失败: ' + error, 'error'))
        .finally(() => {
            if (detectLlmModelsBtn) detectLlmModelsBtn.disabled = false;
        });
}

/* ==================== 界面多语言切换（CN / EN） ==================== */

function applyUiLanguage(lang, persist = true) {
    uiLang = lang === 'en' ? 'en' : 'zh';
    if (typeof document !== 'undefined') {
        if (document.documentElement) {
            document.documentElement.lang = uiLang === 'en' ? 'en' : 'zh-CN';
        }
        document.title = t('page.title');
        if (typeof document.querySelectorAll === 'function') {
            document.querySelectorAll('[data-i18n]').forEach(el => {
                const key = el.getAttribute('data-i18n');
                if (key) el.textContent = t(key);
            });
            document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
                const key = el.getAttribute('data-i18n-placeholder');
                if (key) el.placeholder = t(key);
            });
            document.querySelectorAll('[data-i18n-title]').forEach(el => {
                const key = el.getAttribute('data-i18n-title');
                if (key) el.title = t(key);
            });
        }
    }

    if (langToggleText) {
        langToggleText.textContent = uiLang === 'en' ? '中文' : 'EN';
    }
    if (langToggleBtn) {
        langToggleBtn.title = t('topbar.langTitle');
        langToggleBtn.setAttribute('aria-label', t('topbar.langTitle'));
    }

    if (connectionText) {
        connectionText.textContent = isConnected ? t('conn.connected') : t('conn.disconnected');
    }

    if (statusText && !isRunning && !isFileTranscribing && !isStopping && modelState !== 'loading') {
        statusText.textContent = modelState === 'error' ? t('status.modelError') : t('status.ready');
    } else if (statusText && isRunning && isPaused) {
        statusText.textContent = t('status.paused');
    }

    updateSessionHeader();
    syncControlsState();
    syncAudioSourceUI();
    syncLlmFormatUI();
    updateDeviceInfo();
    updateSystemDeviceInfo();
    if (lastBackendInfo) {
        updateBackendInfo(lastBackendInfo);
    }
    updateTranscriptCounters();
    renderTranscription();
    renderHistoryList();
    renderCurrentSummaryView();
    if (lastModelCacheItems) {
        renderModelCacheList(lastModelCacheItems);
    }
    if (typeof customSelectRegistry !== 'undefined') {
        customSelectRegistry.forEach((_entry, selectEl) => refreshCustomSelect(selectEl));
    }

    if (persist) {
        try { localStorage.setItem(UI_LANG_KEY, uiLang); } catch {}
    }
    return uiLang;
}

function initUiLanguage() {
    let saved = 'zh';
    try {
        const stored = localStorage.getItem(UI_LANG_KEY);
        if (stored === 'en' || stored === 'zh') {
            saved = stored;
        }
    } catch {}
    return applyUiLanguage(saved, false);
}

function toggleUiLanguage() {
    const next = applyUiLanguage(uiLang === 'en' ? 'zh' : 'en', true);
    showToast(t('toast.langSwitched'), 'info');
    return next;
}

/* ==================== 主题切换、正文内查找与快捷键 ==================== */

function applyTheme(theme, persist = true) {
    const next = theme === 'dark' ? 'dark' : 'light';
    if (typeof document !== 'undefined' && document.documentElement && typeof document.documentElement.setAttribute === 'function') {
        document.documentElement.setAttribute('data-theme', next);
    }
    if (typeof document !== 'undefined' && typeof document.querySelector === 'function') {
        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta && typeof meta.setAttribute === 'function') {
            meta.setAttribute('content', next === 'dark' ? '#101019' : '#f7f7fa');
        }
    }
    if (persist) {
        try { localStorage.setItem(THEME_KEY, next); } catch {}
    }
    return next;
}

function toggleTheme() {
    const current = (typeof document !== 'undefined' && document.documentElement && typeof document.documentElement.getAttribute === 'function')
        ? document.documentElement.getAttribute('data-theme')
        : 'light';
    const next = applyTheme(current === 'dark' ? 'light' : 'dark', true);
    showToast(next === 'dark' ? t('toast.themeDark') : t('toast.themeLight'), 'info');
}

function appendHighlightedText(container, rawText, query) {
    const source = String(rawText || '');
    const needle = String(query || '').trim();
    if (!needle) {
        container.textContent = source;
        return;
    }
    const lowerSource = source.toLowerCase();
    const lowerNeedle = needle.toLowerCase();
    let offset = 0;
    let foundIndex = lowerSource.indexOf(lowerNeedle, offset);
    if (foundIndex === -1) {
        container.textContent = source;
        return;
    }
    while (foundIndex !== -1) {
        if (foundIndex > offset) {
            const plain = document.createElement('span');
            plain.textContent = source.slice(offset, foundIndex);
            container.appendChild(plain);
        }
        const mark = document.createElement('mark');
        mark.className = 'search-mark';
        mark.textContent = source.slice(foundIndex, foundIndex + needle.length);
        container.appendChild(mark);
        transcriptSearchMarks.push(mark);
        offset = foundIndex + needle.length;
        foundIndex = lowerSource.indexOf(lowerNeedle, offset);
    }
    if (offset < source.length) {
        const tail = document.createElement('span');
        tail.textContent = source.slice(offset);
        container.appendChild(tail);
    }
}

function updateTranscriptSearchCountUI() {
    if (!transcriptSearchCount) return;
    const total = transcriptSearchMarks.length;
    if (!total) {
        transcriptSearchCount.textContent = '0 / 0';
        return;
    }
    const displayIdx = Math.max(0, Math.min(total - 1, transcriptSearchIndex)) + 1;
    transcriptSearchCount.textContent = `${displayIdx} / ${total}`;
}

function syncTranscriptSearchHighlight(shouldScroll = true) {
    const total = transcriptSearchMarks.length;
    if (!total) {
        transcriptSearchIndex = -1;
        updateTranscriptSearchCountUI();
        return;
    }
    if (transcriptSearchIndex < 0 || transcriptSearchIndex >= total) {
        transcriptSearchIndex = 0;
    }
    transcriptSearchMarks.forEach((mark, idx) => {
        mark.className = idx === transcriptSearchIndex ? 'search-mark is-current' : 'search-mark';
    });
    updateTranscriptSearchCountUI();
    const active = transcriptSearchMarks[transcriptSearchIndex];
    if (shouldScroll && active && typeof active.scrollIntoView === 'function') {
        active.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

function openTranscriptSearch() {
    if (transcriptSearchBar) transcriptSearchBar.hidden = false;
    if (transcriptSearchInput && typeof transcriptSearchInput.focus === 'function') {
        transcriptSearchInput.focus();
        if (typeof transcriptSearchInput.select === 'function') {
            transcriptSearchInput.select();
        }
    }
}

function closeTranscriptSearch() {
    if (transcriptSearchBar) transcriptSearchBar.hidden = true;
    transcriptSearchQuery = '';
    transcriptSearchIndex = -1;
    transcriptSearchMarks = [];
    if (transcriptSearchInput) transcriptSearchInput.value = '';
    updateTranscriptSearchCountUI();
    renderTranscription();
}

function toggleTranscriptSearch() {
    if (transcriptSearchBar && !transcriptSearchBar.hidden) {
        closeTranscriptSearch();
    } else {
        openTranscriptSearch();
    }
}

function onTranscriptSearchInput() {
    transcriptSearchQuery = transcriptSearchInput ? transcriptSearchInput.value.trim() : '';
    transcriptSearchIndex = 0;
    renderTranscription();
    if (transcriptSearchQuery) {
        syncTranscriptSearchHighlight(true);
    }
}

function navigateTranscriptSearch(delta) {
    const total = transcriptSearchMarks.length;
    if (!total) return;
    transcriptSearchIndex = (transcriptSearchIndex + delta + total) % total;
    syncTranscriptSearchHighlight(true);
}

function handleTranscriptSearchKeydown(event) {
    if (!event) return;
    if (event.key === 'Enter') {
        event.preventDefault();
        navigateTranscriptSearch(event.shiftKey ? -1 : 1);
    } else if (event.key === 'Escape') {
        event.preventDefault();
        closeTranscriptSearch();
    }
}

function toggleRecordOrPauseShortcut() {
    if (isFileTranscribing || isStopping) return;
    if (isRunning) {
        togglePause();
    } else if (modelState === 'ready') {
        startListening();
    }
}

function copySummaryText() {
    const text = currentSessionSummary.trim();
    if (!text) {
        showToast('暂无可复制的纪要内容', 'info');
        return;
    }
    const fallback = () => {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        showToast('纪要已复制到剪贴板', 'success');
    };
    if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(text)
            .then(() => showToast('纪要已复制到剪贴板', 'success'))
            .catch(fallback);
    } else {
        fallback();
    }
}

function downloadSummaryMarkdown() {
    const text = currentSessionSummary.trim();
    if (!text) {
        showToast('暂无可导出的纪要内容', 'info');
        return;
    }
    const title = (currentSessionTitle || 'whisprrt_summary').replace(/[\\/:*?"<>|]/g, '_');
    const presetName = SUMMARY_PRESET_LABELS[summaryPreset] || '纪要';
    const blob = new Blob([text + '\n'], { type: 'text/markdown;charset=utf-8' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${title}_${presetName}.md`;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    document.body.removeChild(a);
    showToast('已导出纪要 Markdown', 'success');
}
