import test from 'node:test';
import assert from 'node:assert/strict';

import {
    aggregateByLanguage,
    blindedBranchOrder,
    buildEvaluationPayload,
    normalizeWords,
    utf8Sha256,
    wordErrorRate,
    wordErrorStats,
} from '../static/metrics.mjs';


test('blindedBranchOrder assigns both architectures exactly once', () => {
    assert.deepEqual(blindedBranchOrder(() => 0.1), { A: 'chained', B: 'native' });
    assert.deepEqual(blindedBranchOrder(() => 0.9), { A: 'native', B: 'chained' });
});

test('buildEvaluationPayload converts form rating strings to numbers', () => {
    assert.deepEqual(
        buildEvaluationPayload(
            { A: 'native', B: 'chained' },
            {
                A: { relevance: '5', persona_consistency: '4', voice_naturalness: '3' },
                B: { relevance: '2', persona_consistency: '3', voice_naturalness: '4' },
            },
            { browser: true, dedicated: false, audio_native_diagnostic: true },
            'blind notes',
        ),
        {
            branch_order: { A: 'native', B: 'chained' },
            ratings: {
                A: { relevance: 5, persona_consistency: 4, voice_naturalness: 3 },
                B: { relevance: 2, persona_consistency: 3, voice_naturalness: 4 },
            },
            normalization_flags: { browser: true, dedicated: false, audio_native_diagnostic: true },
            notes: 'blind notes',
        },
    );
});

test('aggregateByLanguage averages STT WER and architecture ratings', () => {
    assert.deepEqual(
        aggregateByLanguage([
            {
                language: 'de-DE',
                metrics: { browser_wer: 20, dedicated_wer: 10, diagnostic_wer: 30 },
                architecture_ratings: { chained: 3, native: 5 },
            },
            {
                language: 'de-DE',
                metrics: { browser_wer: 40, dedicated_wer: 20, diagnostic_wer: 10 },
                architecture_ratings: { chained: 5, native: 3 },
            },
        ]),
        [{
            language: 'de-DE',
            turns: 2,
            browser_wer: 30,
            dedicated_wer: 15,
            diagnostic_wer: 20,
            chained_rating: 4,
            native_rating: 4,
        }],
    );
});


test('normalizeWords ignores case and punctuation but preserves repetition', () => {
    assert.deepEqual(
        normalizeWords('Um, EU eu fui ontem.'),
        ['um', 'eu', 'eu', 'fui', 'ontem'],
    );
});

test('wordErrorRate counts a missing repeated word as an error', () => {
    assert.equal(
        wordErrorRate('Um, eu eu fui ontem.', 'um eu fui ontem'),
        20,
    );
});

test('wordErrorRate handles empty references without dividing by zero', () => {
    assert.equal(wordErrorRate('', ''), 0);
    assert.equal(wordErrorRate('', 'invented words'), 100);
});

test('utf8Sha256 fingerprints the exact untrimmed Unicode transcript', async () => {
    assert.equal(
        await utf8Sha256('  eu, eu fui no café ontem... não hoje 😅  '),
        'eba89f619d701952ad6947150b3a45e040869e855ffce9a65cbaf33592a74c1c',
    );
});

test('wordErrorStats distinguishes missing, added, and changed words', () => {
    assert.deepEqual(wordErrorStats('um eu eu fui', 'um eu fui'), {
        wer: 25,
        missing: 1,
        added: 0,
        changed: 0,
    });
    assert.deepEqual(wordErrorStats('eu fui', 'eu realmente fui'), {
        wer: 50,
        missing: 0,
        added: 1,
        changed: 0,
    });
    assert.deepEqual(wordErrorStats('eu fui', 'eu foi'), {
        wer: 50,
        missing: 0,
        added: 0,
        changed: 1,
    });
});
