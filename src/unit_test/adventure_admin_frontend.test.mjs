import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const template = readFileSync(
    new URL('../../templates/admin/adventure_admin.html', import.meta.url),
    'utf8',
);
const templateIds = new Set(
    [...template.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]),
);
const inlineScripts = [...template.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const adminScript = inlineScripts.at(-1)[1];

function makeElement(tag, id, handlers) {
    const classes = new Set();
    const children = [];
    return {
        tag,
        id,
        value: id === 'status-filter' ? 'all' : '',
        textContent: '',
        className: '',
        disabled: false,
        children,
        classList: {
            add(...names) { names.forEach(name => classes.add(name)); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
            toggle(name, force) {
                const enabled = force ?? !classes.has(name);
                if (enabled) classes.add(name);
                else classes.delete(name);
                return enabled;
            },
        },
        addEventListener(type, handler) {
            handlers.set(`${id}:${type}`, handler);
        },
        append(...nodes) { children.push(...nodes); },
        replaceChildren(...nodes) {
            children.splice(0, children.length, ...nodes);
        },
        showModal() {},
        close() {},
    };
}

function visibleText(element) {
    if (!element) return '';
    return [element.textContent, ...element.children.map(visibleText)]
        .filter(Boolean)
        .join(' ');
}

async function loadAdmin() {
    const handlers = new Map();
    const elements = new Map();
    const requests = [];
    const getElement = id => {
        if (!templateIds.has(id)) return null;
        if (!elements.has(id)) {
            elements.set(id, makeElement('div', id, handlers));
        }
        return elements.get(id);
    };
    const adventures = [
        {
            adventure_id: 1,
            title: 'Active Lisbon',
            description: 'An available adventure.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'published',
            version: 2,
            level: 'A2',
            is_active: true,
            scenes: [],
        },
        {
            adventure_id: 2,
            title: 'Inactive Porto',
            description: 'A hidden adventure.',
            language: 'Portuguese',
            target_locale: 'pt-PT',
            status: 'draft',
            version: 1,
            level: 'B1',
            is_active: false,
            scenes: [],
        },
    ];
    const context = vm.createContext({
        console: {log() {}, error() {}},
        alert() {},
        document: {
            getElementById: getElement,
            createElement: tag => makeElement(tag, '', handlers),
        },
        fetch: async (url) => {
            requests.push(url);
            return {
                ok: true,
                status: 200,
                async json() {
                    return url === '/api/content-locales'
                        ? [{code: 'pt-PT', label: 'Portuguese (Portugal)'}]
                        : adventures;
                },
                async text() { return ''; },
            };
        },
    });

    vm.runInContext(adminScript, context);
    await new Promise(resolve => setImmediate(resolve));
    return {getElement, handlers, requests};
}

test('admin counters and row badges use content lifecycle metadata', async () => {
    const page = await loadAdmin();
    const tableText = visibleText(page.getElement('adventure-table-body'));

    assert.equal(page.getElement('active-count')?.textContent, '1');
    assert.equal(page.getElement('inactive-count')?.textContent, '1');
    assert.match(tableText, /Active Lisbon/);
    assert.match(tableText, /Inactive Porto/);
    assert.match(tableText, /Published · v2/);
    assert.match(tableText, /Draft · v1/);
});

test('admin locale selection scopes the server request', async () => {
    const page = await loadAdmin();
    const locale = page.getElement('locale-filter');

    assert.equal(locale?.value, 'pt-PT');
    assert.ok(page.requests.includes('/api/adventures?target_locale=pt-PT'));
});
