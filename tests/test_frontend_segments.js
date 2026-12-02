const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function loadPage() {
    const html = fs.readFileSync(path.join(__dirname, '../templates/index.html'), 'utf8');
    const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];
    class Element {
        constructor() { this.children = []; this.style = {}; this.checked = true; this.value = ''; }
        set innerHTML(value) { this.children = []; this._innerHTML = value; }
        get innerHTML() { return this._innerHTML || ''; }
        appendChild(child) { this.children.push(child); }
        addEventListener() {}
    }
    const elements = new Map();
    const document = {
        getElementById(id) { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); },
        createElement() { return new Element(); },
        querySelectorAll() { return []; },
    };
    const context = vm.createContext({document, window: {addEventListener() {}}, console,
        localStorage: {setItem() {}, getItem() { return null; }, removeItem() {}},
        setTimeout() {}, clearInterval() {}, setInterval() {}, URL});
    vm.runInContext(script, context);
    return {context, elements};
}

test('new segments in one utterance update independently', () => {
    const {context, elements} = loadPage();
    vm.runInContext(`handleTranscription({text:'第一句。', timestamp:'00:00:00', utterance:0, segment_id:0});
        handleTranscription({text:'第二', timestamp:'00:00:02', utterance:0, segment_id:1});
        handleTranscription({text:'第二句。', timestamp:'00:00:02', utterance:0, segment_id:1, replace:true});`, context);
    const list = JSON.parse(vm.runInContext('JSON.stringify(transcriptList)', context));
    assert.deepEqual(list.map(item => item.text), ['第一句。', '第二句。']);
    assert.equal(elements.get('transcription').children.length, 2);
});

test('legacy long records are split without inventing timestamps', () => {
    const {context} = loadPage();
    const result = JSON.parse(vm.runInContext(`JSON.stringify(displaySegments([
        {text:'第一句。第二句？第三句', timestamp:'00:00:05', utterance:0}
    ]))`, context));
    assert.deepEqual(result.map(item => item.text), ['第一句。', '第二句？', '第三句']);
    assert.deepEqual(result.map(item => item.timestamp), ['00:00:05', null, null]);
});

test('timestamp switch redraws immediately', () => {
    const {context, elements} = loadPage();
    vm.runInContext(`handleTranscription({text:'你好。', timestamp:'00:00:03', utterance:0, segment_id:0});`, context);
    const transcription = elements.get('transcription');
    assert.equal(transcription.children[0].children.length, 2);
    elements.get('showTimestamp').checked = false;
    vm.runInContext('toggleTimestamp()', context);
    assert.equal(transcription.children[0].children.length, 1);
});

test('unconfirmed text is also readable in segment mode', () => {
    const {context, elements} = loadPage();
    vm.runInContext(`partialText = '第一句。第二句？'; renderTranscription();`, context);
    const entries = elements.get('transcription').children;
    assert.equal(entries.length, 2);
    assert.deepEqual(entries.map(entry => entry.children[0].textContent), ['第一句。', '第二句？']);
});

test('empty state and character count follow the transcript', () => {
    const {context, elements} = loadPage();
    vm.runInContext('renderTranscription()', context);
    assert.equal(elements.get('emptyState').hidden, false);
    assert.equal(elements.get('transcriptCount').textContent, '0 字符');
    vm.runInContext(`handleTranscription({text:'你好。', timestamp:'00:00:03', utterance:0, segment_id:0});`, context);
    assert.equal(elements.get('emptyState').hidden, true);
    assert.equal(elements.get('transcriptCount').textContent, '3 字符');
});
