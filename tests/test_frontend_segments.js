const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function loadPage() {
    const i18nScript = fs.readFileSync(path.join(__dirname, '../static/i18n.js'), 'utf8');
    const script = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');
    class Element {
        constructor(tagName = 'div') {
            this.tagName = tagName;
            this.children = [];
            this.style = {};
            this.dataset = {};
            this.attributes = {};
            this.checked = true;
            this.value = '';
            this.hidden = false;
            this.disabled = false;
            this.className = '';
            this.textContent = '';
            this.parent = null;
        }
        set innerHTML(value) { this.children = []; this._innerHTML = value; }
        get innerHTML() { return this._innerHTML || ''; }
        appendChild(child) {
            child.parent = this;
            this.children.push(child);
            return child;
        }
        remove() {
            if (this.parent && Array.isArray(this.parent.children)) {
                const idx = this.parent.children.indexOf(this);
                if (idx >= 0) this.parent.children.splice(idx, 1);
            }
        }
        setAttribute(k, v) { this.attributes[k] = String(v); }
        getAttribute(k) { return this.attributes[k] ?? null; }
        addEventListener() {}
    }
    const elements = new Map();
    const toastContainer = new Element('div');
    toastContainer.className = 'toast-container';
    const documentElement = new Element('html');
    const document = {
        documentElement,
        title: '',
        getElementById(id) {
            if (!elements.has(id)) elements.set(id, new Element());
            return elements.get(id);
        },
        createElement(tag) { return new Element(tag); },
        createTextNode(text) {
            const node = new Element('#text');
            node.textContent = text;
            return node;
        },
        querySelector(sel) {
            if (sel === '.toast-container') return toastContainer;
            return null;
        },
        querySelectorAll() { return []; },
    };
    const store = new Map();
    const context = vm.createContext({
        document,
        window: { addEventListener() {}, location: { protocol: 'http:', host: '127.0.0.1:8000' } },
        console,
        localStorage: {
            setItem(k, v) { store.set(String(k), String(v)); },
            getItem(k) { return store.has(String(k)) ? store.get(String(k)) : null; },
            removeItem(k) { store.delete(String(k)); },
        },
        setTimeout() { return 1; },
        clearTimeout() {},
        clearInterval() {},
        setInterval() { return 1; },
        URL,
    });
    vm.runInContext(i18nScript, context);
    vm.runInContext(script, context);
    return { context, elements, toastContainer, document, store };
}

test('index.html loads app.js and does not depend on bootstrap assets', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.ok(html.includes('/static/app.js'));
    assert.ok(!html.includes('bootstrap-icons.css'));
    assert.ok(!html.includes('bootstrap.min.css'));
});

test('new segments in one utterance update independently', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`handleTranscription({text:'第一句。', timestamp:'00:00:00', utterance:0, segment_id:0});
        handleTranscription({text:'第二', timestamp:'00:00:02', utterance:0, segment_id:1});
        handleTranscription({text:'第二句。', timestamp:'00:00:02', utterance:0, segment_id:1, replace:true});`, context);
    const list = JSON.parse(vm.runInContext('JSON.stringify(transcriptList)', context));
    assert.deepEqual(list.map(item => item.text), ['第一句。', '第二句。']);
    assert.equal(elements.get('transcription').children.length, 2);
});

test('legacy long records are split without inventing timestamps', () => {
    const { context } = loadPage();
    const result = JSON.parse(vm.runInContext(`JSON.stringify(displaySegments([
        {text:'第一句。第二句？第三句', timestamp:'00:00:05', utterance:0}
    ]))`, context));
    assert.deepEqual(result.map(item => item.text), ['第一句。', '第二句？', '第三句']);
    assert.deepEqual(result.map(item => item.timestamp), ['00:00:05', null, null]);
});

test('timestamp switch redraws immediately', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`handleTranscription({text:'你好。', timestamp:'00:00:03', utterance:0, segment_id:0});`, context);
    const transcription = elements.get('transcription');
    assert.equal(transcription.children[0].children.length, 2);
    elements.get('showTimestamp').checked = false;
    vm.runInContext('toggleTimestamp()', context);
    assert.equal(transcription.children[0].children.length, 1);
});

test('unconfirmed text is also readable in segment mode', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`partialText = '第一句。第二句？'; renderTranscription();`, context);
    const entries = elements.get('transcription').children;
    assert.equal(entries.length, 2);
    assert.deepEqual(entries.map(entry => entry.children[0].textContent), ['第一句。', '第二句？']);
});

test('empty state and character count follow the transcript', () => {
    const { context, elements } = loadPage();
    vm.runInContext('renderTranscription()', context);
    assert.equal(elements.get('emptyState').hidden, false);
    assert.equal(elements.get('transcriptCount').textContent, '0 字符');
    vm.runInContext(`handleTranscription({text:'你好。', timestamp:'00:00:03', utterance:0, segment_id:0});`, context);
    assert.equal(elements.get('emptyState').hidden, true);
    assert.equal(elements.get('transcriptCount').textContent, '3 字符');
});

test('incremental partial update preserves existing confirmed DOM nodes', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`handleTranscription({text:'已确认内容。', timestamp:'00:00:01', utterance:0, segment_id:0});`, context);
    const transcription = elements.get('transcription');
    const firstNodeRef = transcription.children[0];
    vm.runInContext(`handlePartialTranscription('正在说');`, context);
    assert.strictEqual(transcription.children[0], firstNodeRef);
    assert.equal(transcription.children.length, 2);
    assert.equal(transcription.children[1].children[0].textContent, '正在说');
    vm.runInContext(`handlePartialTranscription('正在说话');`, context);
    assert.strictEqual(transcription.children[0], firstNodeRef);
    assert.equal(transcription.children.length, 2);
    assert.equal(transcription.children[1].children[0].textContent, '正在说话');
});

test('showToast escapes untrusted strings via textContent without innerHTML', () => {
    const { context, toastContainer } = loadPage();
    const payload = '<img src=x onerror=alert(1)>';
    vm.runInContext(`showToast(${JSON.stringify(payload)}, 'error');`, context);
    assert.equal(toastContainer.children.length, 1);
    const toast = toastContainer.children[0];
    assert.equal(toast._innerHTML, undefined);
    const body = toast.children[1];
    assert.equal(body.textContent, payload);
});

test('model status controls start button availability and retry button', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`applyModelStatus({status: 'loading', loading_model: 'small', backend: 'mlx', device: 'metal'});`, context);
    assert.equal(elements.get('startBtn').disabled, true);
    assert.equal(elements.get('retryModelBtn').hidden, true);

    vm.runInContext(`applyModelStatus({status: 'error', model: 'small', error: 'offline', backend: 'mlx', device: 'metal'});`, context);
    assert.equal(elements.get('startBtn').disabled, true);
    assert.equal(elements.get('retryModelBtn').hidden, false);

    vm.runInContext(`applyModelStatus({status: 'ready', model: 'small', backend: 'mlx', device: 'metal'});`, context);
    assert.equal(elements.get('startBtn').disabled, false);
    assert.equal(elements.get('modelStatusBar').hidden, true);
});

test('audio level updates meter widths cleanly', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`isRunning = true; hasSystemDevice = true; systemAudioEnabled = true; updateAudioLevels({mic: 0.65, system: 0.3});`, context);
    assert.equal(elements.get('micMeterFill').style.width, '65%');
    assert.equal(elements.get('systemMeterFill').style.width, '30%');
    assert.equal(elements.get('micLevelHint').textContent, '收音中');
});

test('parseFilenameFromHeader extracts quoted filename or uses fallback', () => {
    const { context } = loadPage();
    assert.equal(
        vm.runInContext(`parseFilenameFromHeader('attachment; filename="whisprrt_20261202.srt"', 'fallback.srt')`, context),
        'whisprrt_20261202.srt'
    );
    assert.equal(
        vm.runInContext(`parseFilenameFromHeader(null, 'fallback.txt')`, context),
        'fallback.txt'
    );
});

test('speaker badge renders for dual-channel transcripts', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`handleTranscription({text:'我来汇报。', timestamp:'00:00:01', utterance:0, segment_id:0, speaker:'me'});
        handleTranscription({text:'好的请讲。', timestamp:'00:00:03', utterance:1, segment_id:1, speaker:'system'});`, context);
    const entries = elements.get('transcription').children;
    assert.equal(entries.length, 2);
    assert.equal(entries[0].children[1].textContent, '我');
    assert.equal(entries[1].children[1].textContent, '对方');
});

test('pause and resume update pause button visibility and label', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`updateStatus(true, false, 0);`, context);
    assert.equal(elements.get('pauseBtn').hidden, false);
    assert.equal(elements.get('pauseBtnText').textContent, '暂停');

    vm.runInContext(`updateStatus(true, true, 12);`, context);
    assert.equal(elements.get('pauseBtnText').textContent, '继续');
    assert.equal(elements.get('recordingTime').textContent, '00:00:12');

    vm.runInContext(`updateStatus(false, false);`, context);
    assert.equal(elements.get('pauseBtn').hidden, true);
});

test('file progress bar updates across decoding, transcribing, and done stages', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`handleFileProgress({stage:'decoding', percent:5, filename:'demo.mp3'});`, context);
    assert.equal(elements.get('fileProgressBar').hidden, false);
    assert.equal(elements.get('fileProgressFill').style.width, '5%');

    vm.runInContext(`handleFileProgress({stage:'transcribing', percent:60, filename:'demo.mp3'});`, context);
    assert.equal(elements.get('fileProgressPercent').textContent, '60%');

    vm.runInContext(`handleFileProgress({stage:'done', percent:100, filename:'demo.mp3'});`, context);
    assert.equal(elements.get('fileProgressPercent').textContent, '100%');
});

test('history drawer renders items safely via textContent', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`historySessions = [{id: 1, title: '<script>alert(1)</script>', source: 'file', preview: '测试内容', char_count: 4, duration_seconds: 10, updated_at: '2026-12-02T15:00:00'}]; renderHistoryList();`, context);
    const list = elements.get('historyList');
    assert.equal(list.children.length, 1);
    const titleNode = list.children[0].children[0].children[0].children[0];
    assert.equal(titleNode.textContent, '<script>alert(1)</script>');
    assert.equal(list.children[0]._innerHTML, undefined);
});

test('audio source switches sync right panel, quick buttons, and muted live status', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`isRunning = true; applyAudioSourcesState({has_system_device: true, mic_enabled: false, system_enabled: false});`, context);
    assert.equal(elements.get('micToggleSwitch').checked, false);
    assert.equal(elements.get('systemToggleSwitch').checked, false);
    assert.equal(elements.get('quickMicBtn').className.includes('is-muted'), true);
    assert.equal(elements.get('status-text').textContent, '所有音频源已静音');

    vm.runInContext(`applyAudioSourcesState({has_system_device: true, mic_enabled: false, system_enabled: true});`, context);
    assert.equal(elements.get('systemToggleSwitch').checked, true);
    assert.equal(elements.get('quickSystemBtn').className.includes('is-system'), true);
    assert.equal(elements.get('status-text').textContent, '正在转写...');
});

test('index.html includes brand favicon, help modal, custom dialog, and no bottom help-card', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /rel="icon"[^>]*href="\/static\/favicon\.svg"/);
    assert.match(html, /id="helpModal"/);
    assert.match(html, /id="appDialog"/);
    assert.doesNotMatch(html, /class="help-card"/);
});

test('custom modal dialog resolves prompt and confirm without native window dialogs', async () => {
    const { context, elements } = loadPage();
    const promptPromise = vm.runInContext(
        `openAppDialog({mode: 'prompt', title: '重命名记录', defaultValue: '旧标题', confirmText: '保存名称'});`,
        context
    );
    assert.equal(elements.get('appDialog').hidden, false);
    assert.equal(elements.get('appDialogInput').value, '旧标题');
    elements.get('appDialogInput').value = '新会议纪要';
    vm.runInContext(`confirmAppDialog();`, context);
    assert.equal(await promptPromise, '新会议纪要');
    assert.equal(elements.get('appDialog').hidden, true);

    const confirmPromise = vm.runInContext(
        `openAppDialog({mode: 'confirm', title: '确认删除记录', danger: true});`,
        context
    );
    assert.equal(elements.get('appDialogInput').hidden, true);
    vm.runInContext(`confirmAppDialog();`, context);
    assert.equal(await confirmPromise, true);
});

test('showToast deduplicates repeated messages cleanly', () => {
    const { context, toastContainer } = loadPage();
    vm.runInContext(`showToast('重复提示', 'info'); showToast('重复提示', 'info');`, context);
    assert.equal(toastContainer.children.length, 1);
});

test('v0.4 hotwords, model cache list, and AI summary drawer render safely', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /id="hotwordsInput"/);
    assert.match(html, /id="modelCacheDetails"/);
    assert.match(html, /id="summaryDrawer"/);

    const { context, elements } = loadPage();
    vm.runInContext(`applyUserSettings({hotwords: 'WhisprRT, Ollama', llm: {base_url: 'http://127.0.0.1:11434/v1', model: 'qwen2.5:7b', has_api_key: true, preset: 'brief'}});`, context);
    assert.equal(elements.get('hotwordsInput').value, 'WhisprRT, Ollama');
    assert.equal(elements.get('llmBaseUrlInput').value, 'http://127.0.0.1:11434/v1');
    assert.equal(elements.get('clearApiKeyBtn').hidden, false);

    vm.runInContext(`renderModelCacheList([{model: 'small', cached: true, active: true, size_bytes: 1024, size_human: '1.0 KB'}, {model: 'tiny', cached: true, active: false, size_bytes: 2048, size_human: '2.0 KB'}]);`, context);
    assert.equal(elements.get('modelCacheList').children.length, 2);
    assert.equal(elements.get('modelCacheTotal').textContent, '已占 3.0 KB');
    // 活跃模型不渲染清理按钮，非活跃已缓存模型渲染清理按钮
    assert.equal(elements.get('modelCacheList').children[0].children.length, 1);
    assert.equal(elements.get('modelCacheList').children[1].children.length, 2);

    vm.runInContext(`setCurrentSummary('## 要点\\n<script>alert(1)</script>');`, context);
    assert.equal(elements.get('summaryReadyDot').hidden, false);
    assert.equal(elements.get('summaryEmpty').hidden, true);
    assert.equal(elements.get('summaryOutputWrap').hidden, false);
    assert.equal(elements.get('summaryOutput').textContent, '## 要点\n<script>alert(1)</script>');
    assert.equal(elements.get('summaryOutput')._innerHTML, undefined);
});

test('v0.5 dark theme toggle, in-transcript highlighted search, and model chips work safely', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /id="themeToggleBtn"/);
    assert.match(html, /id="transcriptSearchBar"/);
    assert.match(html, /id="detectLlmModelsBtn"/);
    assert.match(html, /class="shortcuts-strip"/);

    const { context, elements } = loadPage();
    // 主题切换写入 documentElement data-theme 与 localStorage
    const attrs = {};
    context.document.documentElement = {
        setAttribute(k, v) { attrs[k] = v; },
        getAttribute(k) { return attrs[k] || 'light'; },
    };
    vm.runInContext(`toggleTheme();`, context);
    assert.equal(attrs['data-theme'], 'dark');
    assert.equal(context.localStorage.getItem('whisprrt_theme'), 'dark');
    vm.runInContext(`toggleTheme();`, context);
    assert.equal(attrs['data-theme'], 'light');

    // 正文内安全高亮检索与导航计数
    vm.runInContext(`
        handleTranscription({text: '讨论 WhisprRT 架构与 <img onerror=1>', timestamp: '00:00:01', utterance: 0, segment_id: 0});
        handleTranscription({text: '第二段再次提到 whisprrt 计划', timestamp: '00:00:05', utterance: 1, segment_id: 1});
    `, context);
    elements.get('transcriptSearchInput').value = 'whisprrt';
    vm.runInContext(`onTranscriptSearchInput();`, context);
    assert.equal(elements.get('transcriptSearchCount').textContent, '1 / 2');
    vm.runInContext(`navigateTranscriptSearch(1);`, context);
    assert.equal(elements.get('transcriptSearchCount').textContent, '2 / 2');
    vm.runInContext(`closeTranscriptSearch();`, context);
    assert.equal(elements.get('transcriptSearchBar').hidden, true);
    assert.equal(elements.get('transcriptSearchCount').textContent, '0 / 0');

    // 探测本机模型列表芯片安全渲染与点击选中
    vm.runInContext(`renderDetectedLlmModels(['qwen2.5:7b', '<script>x</script>']);`, context);
    const chipBox = elements.get('detectedLlmModels');
    assert.equal(chipBox.hidden, false);
    assert.equal(chipBox.children.length, 2);
    assert.equal(chipBox.children[1].textContent, '<script>x</script>');
    chipBox.children[0].onclick();
    assert.equal(elements.get('llmModelInput').value, 'qwen2.5:7b');
});

test('AI gateway settings support anthropic-messages protocol format and quick presets', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /id="llmApiFormatSelect"/);
    assert.match(html, /value="anthropic-messages"/);

    const { context, elements } = loadPage();
    vm.runInContext(`applyUserSettings({
        llm: {
            base_url: 'https://gateway.example.com/v1',
            api_format: 'anthropic-messages',
            model: 'claude-sonnet-4-5',
            has_api_key: true,
            preset: 'meeting'
        }
    });`, context);
    assert.equal(elements.get('llmApiFormatSelect').value, 'anthropic-messages');
    assert.equal(elements.get('llmConfigHint').textContent, 'Anthropic · claude-sonnet-4-5');
    assert.match(elements.get('llmFormatHint').textContent, /\/v1\/messages/);

    vm.runInContext(`applyLlmQuickPreset('ollama');`, context);
    assert.equal(elements.get('llmApiFormatSelect').value, 'openai-chat');
    assert.equal(elements.get('llmBaseUrlInput').value, 'http://127.0.0.1:11434/v1');

    vm.runInContext(`applyLlmQuickPreset('anthropic');`, context);
    assert.equal(elements.get('llmApiFormatSelect').value, 'anthropic-messages');
    assert.equal(elements.get('llmBaseUrlInput').value, 'https://api.anthropic.com/v1');
    assert.equal(elements.get('llmModelInput').value, 'claude-sonnet-4-5');
});

test('history drawer shows AI summary badge and new recording button resets workspace safely', async () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /id="newRecordingBtn"/);
    assert.match(html, /id="drawerNewRecordingBtn"/);

    const { context, elements } = loadPage();
    vm.runInContext(`historySessions = [{id: 7, title: '评审会', source: 'live', preview: '内容', char_count: 10, duration_seconds: 30, has_summary: true, updated_at: '2026-12-02T17:00:00'}]; renderHistoryList();`, context);
    const topRow = elements.get('historyList').children[0].children[0].children[0];
    const tags = topRow.children[1].children;
    assert.equal(tags.length, 2);
    assert.equal(tags[0].textContent, 'AI 纪要');
    assert.equal(tags[1].textContent, '录音');

    let calledClear = false;
    context.fetch = () => {
        calledClear = true;
        return Promise.resolve({ json: () => Promise.resolve({ status: 'cleared' }) });
    };
    vm.runInContext(`
        currentSessionId = 7;
        currentSessionTitle = '评审会';
        transcriptList = [{text: '旧内容', timestamp: '00:00:01', segment_id: 0}];
        setCurrentSummary('旧纪要');
        createNewRecording();
    `, context);
    await new Promise(resolve => setTimeout(resolve, 20));
    assert.equal(calledClear, true);
    assert.equal(elements.get('transcriptTitle').textContent, '转写内容');
    assert.equal(elements.get('summaryReadyDot').hidden, true);
    assert.equal(elements.get('recordingTime').textContent, '00:00:00');
});

test('saving AI gateway config auto-collapses the config panel and exposes collapse controls', async () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    assert.match(html, /id="collapseLlmConfigBtn"/);
    assert.match(html, /class="icon icon-xs details-chevron"/);

    const { context, elements } = loadPage();
    elements.get('llmConfigDetails').open = true;
    elements.get('llmBaseUrlInput').value = 'https://gateway.example.com/v1';
    elements.get('llmModelInput').value = 'claude-sonnet-4-5';
    context.fetch = () => Promise.resolve({
        json: () => Promise.resolve({
            status: 'success',
            settings: {
                llm: {
                    base_url: 'https://gateway.example.com/v1',
                    api_format: 'anthropic-messages',
                    model: 'claude-sonnet-4-5',
                    has_api_key: true,
                    preset: 'meeting',
                },
            },
        }),
    });
    vm.runInContext(`saveLlmSettings();`, context);
    await new Promise(resolve => setTimeout(resolve, 20));
    assert.equal(elements.get('llmConfigDetails').open, false);
});

test('app.css enforces global [hidden] hiding and readable dark-mode hover styles', () => {
    const css = fs.readFileSync(path.join(__dirname, '../static/app.css'), 'utf8');
    assert.match(css, /\[hidden\]\s*\{\s*display:\s*none\s*!important;\s*\}/);
    assert.match(css, /:root\[data-theme="dark"\]\s+\.transcript-text\.is-editable:hover/);
    assert.match(css, /:root\[data-theme="dark"\]\s+\.segment-inline-input/);
});

test('AI summary presets store and display meeting, brief, and polish independently without overwriting', () => {
    const { context, elements } = loadPage();
    vm.runInContext(`
        selectSummaryPreset('brief', false);
        setCurrentSummary('- 要点 A\\n- 要点 B', '要点速览已保存', 'brief');
        selectSummaryPreset('meeting', false);
    `, context);
    // 切到未生成的会议纪要 Tab 应展示空态，且要点速览内容未被抹掉
    assert.equal(elements.get('summaryEmpty').hidden, false);
    assert.equal(elements.get('summaryOutputWrap').hidden, true);
    assert.equal(elements.get('summaryReadyDot').hidden, false);

    vm.runInContext(`
        setCurrentSummary('## 完整会议纪要', '会议纪要已保存', 'meeting');
        selectSummaryPreset('brief', false);
    `, context);
    // 切回要点速览 Tab，原先生成的要点速览依然完整保留
    assert.equal(elements.get('summaryEmpty').hidden, true);
    assert.equal(elements.get('summaryOutput').textContent, '- 要点 A\n- 要点 B');

    vm.runInContext(`selectSummaryPreset('meeting', false);`, context);
    assert.equal(elements.get('summaryOutput').textContent, '## 完整会议纪要');
});

test('i18n dictionary covers all HTML and JS keys symmetrically in zh and en', () => {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    const js = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');
    const i18nJs = fs.readFileSync(path.join(__dirname, '../static/i18n.js'), 'utf8');
    assert.ok(html.includes('/static/i18n.js'));
    assert.ok(html.includes('id="langToggleBtn"'));

    const sandbox = { window: {} };
    vm.runInNewContext(i18nJs, sandbox);
    const dict = sandbox.window.WHISPRRT_I18N;
    assert.ok(dict && dict.zh && dict.en);
    assert.deepEqual(Object.keys(dict.zh).sort(), Object.keys(dict.en).sort());

    const used = new Set();
    for (const m of html.matchAll(/data-i18n(?:-(?:placeholder|title))?="([^"]+)"/g)) used.add(m[1]);
    for (const m of js.matchAll(/\bt\(\s*['"]([^'"]+)['"]/g)) used.add(m[1]);
    for (const key of used) {
        assert.ok(key in dict.zh, `Missing zh translation for key: ${key}`);
        assert.ok(key in dict.en, `Missing en translation for key: ${key}`);
    }
});

test('toggleUiLanguage switches CN/EN dynamically, persists preference, and updates UI labels', () => {
    const { context, elements, document, store } = loadPage();
    vm.runInContext(`
        applyModelStatus({status:'ready', model:'small', backend:'faster-whisper', device:'cpu'});
        handleTranscription({text:'Hello', timestamp:'00:00:01', utterance:0, segment_id:0, speaker:'me'});
        handleTranscription({text:'World', timestamp:'00:00:02', utterance:0, segment_id:1, speaker:'system'});
        toggleUiLanguage();
    `, context);

    assert.equal(store.get('whisprrt_ui_lang'), 'en');
    assert.equal(document.documentElement.lang, 'en');
    assert.equal(elements.get('langToggleText').textContent, '中文');
    assert.equal(elements.get('startBtnText').textContent, 'Start');
    assert.equal(elements.get('transcriptCount').textContent, '10 chars');
    assert.equal(elements.get('transcriptTitle').textContent, 'Transcript');

    const entries = elements.get('transcription').children;
    assert.equal(entries[0].children.find(c => c.className.includes('speaker-me')).textContent, 'Me');
    assert.equal(entries[1].children.find(c => c.className.includes('speaker-system')).textContent, 'Other');

    // 切换回简体中文
    vm.runInContext(`toggleUiLanguage();`, context);
    assert.equal(store.get('whisprrt_ui_lang'), 'zh');
    assert.equal(document.documentElement.lang, 'zh-CN');
    assert.equal(elements.get('langToggleText').textContent, 'EN');
    assert.equal(elements.get('startBtnText').textContent, '开始转写');
    assert.equal(elements.get('transcriptCount').textContent, '10 字符');
    const zhEntries = elements.get('transcription').children;
    assert.equal(zhEntries[0].children.find(c => c.className.includes('speaker-me')).textContent, '我');
    assert.equal(zhEntries[1].children.find(c => c.className.includes('speaker-system')).textContent, '对方');
});






