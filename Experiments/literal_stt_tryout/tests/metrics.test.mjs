import test from 'node:test';
import assert from 'node:assert/strict';

import {
    aggregateByLanguage,
    buildClientTiming,
    buildEvaluationPayload,
    normalizeWords,
    utf8Sha256,
    wordErrorRate,
    wordErrorStats,
} from '../static/metrics.mjs';


test('buildClientTiming separates response wait from payload decoding', () => {
    assert.deepEqual(buildClientTiming(100, 1350, 1365), {
        schema_version: 1,
        fetch_to_headers_ms: 1250,
        payload_decode_ms: 15,
        round_trip_to_payload_ms: 1265,
    });
});


test('buildEvaluationPayload creates a labeled v2 payload and converts ratings to numbers', () => {
    assert.deepEqual(
        buildEvaluationPayload(
            {
                local_whisper_chain: {
                    relevance: '5', persona_consistency: '4', voice_naturalness: '3', mistake_tolerance: '2',
                },
                direct_native: {
                    relevance: '2', persona_consistency: '3', voice_naturalness: '4', mistake_tolerance: '5',
                },
            },
            { browser: true, local_whisper: false, audio_model: true },
            'labeled notes',
        ),
        {
            schema_version: 2,
            ratings: {
                local_whisper_chain: {
                    relevance: 5, persona_consistency: 4, voice_naturalness: 3, mistake_tolerance: 2,
                },
                direct_native: {
                    relevance: 2, persona_consistency: 3, voice_naturalness: 4, mistake_tolerance: 5,
                },
            },
            normalization_flags: { browser: true, local_whisper: false, audio_model: true },
            notes: 'labeled notes',
        },
    );
});

test('aggregateByLanguage compares STT WER, ratings, and median warm latency', () => {
    assert.deepEqual(
        aggregateByLanguage([
            {
                language: 'de-DE',
                metrics: { browser_wer: 20, local_whisper_wer: 10, audio_model_wer: 30 },
                pipeline_ratings: {
                    browser_transcript_chain: 2,
                    local_whisper_chain: 3,
                    audio_transcript_chain: 4,
                    direct_native: 5,
                },
                pipeline_latency: {
                    browser_transcript_chain: 500,
                    local_whisper_chain: 900,
                    audio_transcript_chain: 700,
                    direct_native: 400,
                },
                pipeline_latency_details: {
                    browser_transcript_chain: { observed_total: 500, completed_after: 500 },
                    local_whisper_chain: { observed_total: 1000, completed_after: 1000 },
                    audio_transcript_chain: { observed_total: 700, completed_after: 1700 },
                    direct_native: { observed_total: 400, completed_after: 2100 },
                },
                timing: {
                    server_processing_ms: 2200,
                    client: { round_trip_to_payload_ms: 2250 },
                },
            },
            {
                language: 'de-DE',
                metrics: { browser_wer: 40, local_whisper_wer: 20, audio_model_wer: 10 },
                pipeline_ratings: {
                    browser_transcript_chain: 4,
                    local_whisper_chain: 5,
                    audio_transcript_chain: 2,
                    direct_native: 3,
                },
                pipeline_latency: {
                    browser_transcript_chain: 700,
                    local_whisper_chain: 1100,
                    audio_transcript_chain: 900,
                    direct_native: 600,
                },
                pipeline_latency_details: {
                    browser_transcript_chain: { observed_total: 700, completed_after: 700 },
                    local_whisper_chain: { observed_total: 1200, completed_after: 1200 },
                    audio_transcript_chain: { observed_total: 900, completed_after: 2100 },
                    direct_native: { observed_total: 600, completed_after: 2700 },
                },
                timing: {
                    server_processing_ms: 2800,
                    client: { round_trip_to_payload_ms: 2900 },
                },
            },
        ]),
        [{
            language: 'de-DE',
            turns: 2,
            browser_wer: 30,
            local_whisper_wer: 15,
            audio_model_wer: 20,
            browser_transcript_chain_rating: 3,
            local_whisper_chain_rating: 4,
            audio_transcript_chain_rating: 3,
            direct_native_rating: 4,
            browser_transcript_chain_latency: 600,
            local_whisper_chain_latency: 1000,
            audio_transcript_chain_latency: 800,
            direct_native_latency: 500,
            browser_transcript_chain_observed_latency: 600,
            local_whisper_chain_observed_latency: 1100,
            audio_transcript_chain_observed_latency: 800,
            direct_native_observed_latency: 500,
            browser_transcript_chain_completed_after: 600,
            local_whisper_chain_completed_after: 1100,
            audio_transcript_chain_completed_after: 1900,
            direct_native_completed_after: 2400,
            server_processing_latency: 2500,
            browser_round_trip_latency: 2575,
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
