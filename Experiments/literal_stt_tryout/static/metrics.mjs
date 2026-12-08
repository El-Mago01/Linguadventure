export function normalizeWords(text) {
    return text
        .normalize('NFKC')
        .toLocaleLowerCase()
        .replace(/[^\p{L}\p{N}'’]+/gu, ' ')
        .trim()
        .split(/\s+/u)
        .filter(Boolean);
}

export function buildEvaluationPayload(ratings, normalizationFlags, notes = '') {
    const numericRatings = Object.fromEntries(
        Object.entries(ratings).map(([branch, dimensions]) => [
            branch,
            Object.fromEntries(
                Object.entries(dimensions).map(([dimension, rating]) => [dimension, Number(rating)]),
            ),
        ]),
    );
    return {
        schema_version: 2,
        ratings: numericRatings,
        normalization_flags: { ...normalizationFlags },
        notes,
    };
}

export function buildClientTiming(requestStarted, headersReceived, payloadReady) {
    const fetchToHeaders = Math.max(0, Math.round(headersReceived - requestStarted));
    const payloadDecode = Math.max(0, Math.round(payloadReady - headersReceived));
    return {
        schema_version: 1,
        fetch_to_headers_ms: fetchToHeaders,
        payload_decode_ms: payloadDecode,
        round_trip_to_payload_ms: fetchToHeaders + payloadDecode,
    };
}

export function aggregateByLanguage(results) {
    const groups = new Map();
    for (const result of results) {
        if (!groups.has(result.language)) groups.set(result.language, []);
        groups.get(result.language).push(result);
    }
    const average = (values) => {
        const present = values.filter(Number.isFinite);
        if (present.length === 0) return null;
        return Number((present.reduce((sum, value) => sum + value, 0) / present.length).toFixed(1));
    };
    const median = (values) => {
        const present = values.filter(Number.isFinite).sort((left, right) => left - right);
        if (present.length === 0) return null;
        const middle = Math.floor(present.length / 2);
        if (present.length % 2 === 1) return present[middle];
        return Number(((present[middle - 1] + present[middle]) / 2).toFixed(1));
    };
    return Array.from(groups, ([language, entries]) => ({
        language,
        turns: entries.length,
        browser_wer: average(entries.map((entry) => entry.metrics?.browser_wer)),
        local_whisper_wer: average(entries.map((entry) => entry.metrics?.local_whisper_wer)),
        audio_model_wer: average(entries.map((entry) => entry.metrics?.audio_model_wer)),
        browser_transcript_chain_rating: average(
            entries.map((entry) => entry.pipeline_ratings?.browser_transcript_chain),
        ),
        local_whisper_chain_rating: average(
            entries.map((entry) => entry.pipeline_ratings?.local_whisper_chain),
        ),
        audio_transcript_chain_rating: average(
            entries.map((entry) => entry.pipeline_ratings?.audio_transcript_chain),
        ),
        direct_native_rating: average(
            entries.map((entry) => entry.pipeline_ratings?.direct_native),
        ),
        browser_transcript_chain_latency: median(
            entries.map((entry) => entry.pipeline_latency?.browser_transcript_chain),
        ),
        local_whisper_chain_latency: median(
            entries.map((entry) => entry.pipeline_latency?.local_whisper_chain),
        ),
        audio_transcript_chain_latency: median(
            entries.map((entry) => entry.pipeline_latency?.audio_transcript_chain),
        ),
        direct_native_latency: median(
            entries.map((entry) => entry.pipeline_latency?.direct_native),
        ),
        browser_transcript_chain_observed_latency: median(entries.map(
            (entry) => entry.pipeline_latency_details?.browser_transcript_chain?.observed_total,
        )),
        local_whisper_chain_observed_latency: median(entries.map(
            (entry) => entry.pipeline_latency_details?.local_whisper_chain?.observed_total,
        )),
        audio_transcript_chain_observed_latency: median(entries.map(
            (entry) => entry.pipeline_latency_details?.audio_transcript_chain?.observed_total,
        )),
        direct_native_observed_latency: median(entries.map(
            (entry) => entry.pipeline_latency_details?.direct_native?.observed_total,
        )),
        browser_transcript_chain_completed_after: median(entries.map(
            (entry) => entry.pipeline_latency_details?.browser_transcript_chain?.completed_after,
        )),
        local_whisper_chain_completed_after: median(entries.map(
            (entry) => entry.pipeline_latency_details?.local_whisper_chain?.completed_after,
        )),
        audio_transcript_chain_completed_after: median(entries.map(
            (entry) => entry.pipeline_latency_details?.audio_transcript_chain?.completed_after,
        )),
        direct_native_completed_after: median(entries.map(
            (entry) => entry.pipeline_latency_details?.direct_native?.completed_after,
        )),
        server_processing_latency: median(
            entries.map((entry) => entry.timing?.server_processing_ms),
        ),
        browser_round_trip_latency: median(
            entries.map((entry) => entry.timing?.client?.round_trip_to_payload_ms),
        ),
    })).sort((left, right) => left.language.localeCompare(right.language));
}

export function wordErrorRate(reference, hypothesis) {
    return wordErrorStats(reference, hypothesis).wer;
}

export async function utf8Sha256(text) {
    const bytes = new TextEncoder().encode(text);
    const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function wordErrorStats(reference, hypothesis) {
    const expected = normalizeWords(reference);
    const actual = normalizeWords(hypothesis);

    if (expected.length === 0) {
        return {
            wer: actual.length === 0 ? 0 : 100,
            missing: 0,
            added: actual.length,
            changed: 0,
        };
    }

    const matrix = Array.from(
        { length: expected.length + 1 },
        () => Array(actual.length + 1).fill(0),
    );
    for (let row = 0; row <= expected.length; row += 1) matrix[row][0] = row;
    for (let column = 0; column <= actual.length; column += 1) matrix[0][column] = column;

    for (let row = 1; row <= expected.length; row += 1) {
        for (let column = 1; column <= actual.length; column += 1) {
            const substitutionCost = expected[row - 1] === actual[column - 1] ? 0 : 1;
            matrix[row][column] = Math.min(
                matrix[row - 1][column] + 1,
                matrix[row][column - 1] + 1,
                matrix[row - 1][column - 1] + substitutionCost,
            );
        }
    }

    let row = expected.length;
    let column = actual.length;
    let missing = 0;
    let added = 0;
    let changed = 0;

    while (row > 0 || column > 0) {
        if (
            row > 0
            && column > 0
            && expected[row - 1] === actual[column - 1]
            && matrix[row][column] === matrix[row - 1][column - 1]
        ) {
            row -= 1;
            column -= 1;
        } else if (row > 0 && matrix[row][column] === matrix[row - 1][column] + 1) {
            missing += 1;
            row -= 1;
        } else if (column > 0 && matrix[row][column] === matrix[row][column - 1] + 1) {
            added += 1;
            column -= 1;
        } else {
            changed += 1;
            row -= 1;
            column -= 1;
        }
    }

    const totalErrors = missing + added + changed;
    return {
        wer: Number(((totalErrors / expected.length) * 100).toFixed(1)),
        missing,
        added,
        changed,
    };
}
