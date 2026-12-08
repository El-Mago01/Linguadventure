import {
    aggregateByLanguage,
    buildClientTiming,
    buildEvaluationPayload,
    utf8Sha256,
    wordErrorStats,
} from './metrics.mjs';

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

const elements = {
    supportBadge: document.querySelector('#support-badge'),
    language: document.querySelector('#language'),
    testCase: document.querySelector('#test-case'),
    testCaseReference: document.querySelector('#test-case-reference'),
    manualReference: document.querySelector('#manual-reference'),
    languageCatalog: document.querySelector('#language-catalog'),
    recordButton: document.querySelector('#record-button'),
    recordLabel: document.querySelector('#record-label'),
    recordHelp: document.querySelector('#record-help'),
    recordTimer: document.querySelector('#record-timer'),
    finalTranscript: document.querySelector('#final-transcript'),
    provisionalTranscriptRow: document.querySelector('#provisional-transcript-row'),
    interimTranscript: document.querySelector('#interim-transcript'),
    captureActions: document.querySelector('#capture-actions'),
    submitTurn: document.querySelector('#submit-turn'),
    discardTurn: document.querySelector('#discard-turn'),
    statusMessage: document.querySelector('#status-message'),
    resultsSection: document.querySelector('#results-section'),
    turnResults: document.querySelector('#turn-results'),
    resultTemplate: document.querySelector('#result-template'),
    sessionShortId: document.querySelector('#session-short-id'),
    turnCount: document.querySelector('#turn-count'),
    deleteSession: document.querySelector('#delete-session'),
    sessionTotals: document.querySelector('#session-totals'),
    savedSessions: document.querySelector('#saved-sessions'),
    resetAllSessions: document.querySelector('#reset-all-sessions'),
    characterPrompt: document.querySelector('#character-prompt'),
    summaryBody: document.querySelector('#summary-body'),
    exportJson: document.querySelector('#export-json'),
    exportCsv: document.querySelector('#export-csv'),
};

const languageCatalog = JSON.parse(elements.languageCatalog.textContent);

function updateLanguagePrompts() {
    const language = languageCatalog[elements.language.value];
    if (!language) return;
    elements.characterPrompt.textContent = `“${language.persona_greeting}”`;
    const reference = language.test_cases[elements.testCase.value] || '';
    elements.testCaseReference.textContent = reference;
    elements.manualReference.value = reference;
}

const restoredSessionId = sessionStorage.getItem('literal-stt-session');
let sessionId = restoredSessionId || crypto.randomUUID();
let turnNumber = restoredSessionId
    ? Number.parseInt(sessionStorage.getItem('literal-stt-next-turn') || '1', 10)
    : 1;
if (!Number.isInteger(turnNumber) || turnNumber < 1) turnNumber = 1;
let mediaStream = null;
let mediaRecorder = null;
let recognition = null;
let isRecording = false;
let recordedAt = null;
let recordedLanguage = null;
let recordedTestCase = null;
let recordedBlob = null;
let timerStartedAt = 0;
let timerInterval = null;
let browserTranscript = '';
let browserAlternatives = [];
let browserConfidence = 0;
let recognitionError = null;
const audioObjectUrls = [];
const savedResults = [];

sessionStorage.setItem('literal-stt-session', sessionId);
sessionStorage.setItem('literal-stt-next-turn', String(turnNumber));
elements.sessionShortId.textContent = sessionId.slice(0, 8);
if (turnNumber > 1) {
    elements.turnCount.textContent = `${turnNumber - 1} saved ${turnNumber === 2 ? 'turn' : 'turns'}`;
}

function updateSupportBadge() {
    const canRecord = Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);
    if (!canRecord) {
        elements.supportBadge.textContent = 'Audio recording unavailable';
        elements.supportBadge.classList.add('text-red-200');
        elements.recordButton.disabled = true;
        return;
    }
    if (!SpeechRecognition) {
        elements.supportBadge.textContent = 'Backend STT only · browser STT unsupported';
        elements.supportBadge.classList.add('text-amber-200');
        return;
    }
    elements.supportBadge.textContent = 'Browser + backend STT ready';
    elements.supportBadge.classList.add('text-teal-200');
}

function showStatus(message, kind = 'info') {
    const styles = {
        info: ['border', 'border-indigo-300/20', 'bg-indigo-300/10', 'text-indigo-100'],
        success: ['border', 'border-teal-300/20', 'bg-teal-300/10', 'text-teal-100'],
        error: ['border', 'border-red-300/20', 'bg-red-300/10', 'text-red-100'],
    };
    elements.statusMessage.className = 'mt-4 rounded-xl p-4 text-sm';
    elements.statusMessage.classList.add(...styles[kind]);
    elements.statusMessage.textContent = message;
    elements.statusMessage.classList.remove('hidden');
}

function hideStatus() {
    elements.statusMessage.classList.add('hidden');
}

function chooseRecorderOptions() {
    const candidates = [
        'audio/webm;codecs=opus',
        'audio/ogg;codecs=opus',
        'audio/mp4',
    ];
    const supported = candidates.find((type) => MediaRecorder.isTypeSupported(type));
    return supported ? { mimeType: supported } : {};
}

function fileExtension(mimeType) {
    if (mimeType.includes('ogg')) return 'ogg';
    if (mimeType.includes('mp4')) return 'm4a';
    if (mimeType.includes('wav')) return 'wav';
    return 'webm';
}

function joinRecognitionSegments(existing, next) {
    if (!existing) return next;
    if (!next) return existing;
    if (/\s$/.test(existing) || /^\s/.test(next)) return `${existing}${next}`;
    return `${existing} ${next}`;
}

function resetCapture() {
    recordedBlob = null;
    browserTranscript = '';
    browserAlternatives = [];
    browserConfidence = 0;
    recognitionError = null;
    elements.finalTranscript.textContent = 'Waiting for speech…';
    elements.interimTranscript.textContent = 'Listening…';
    elements.provisionalTranscriptRow.classList.add('hidden');
    elements.captureActions.classList.add('hidden');
    elements.captureActions.classList.remove('flex');
    elements.recordButton.disabled = false;
    elements.language.disabled = false;
    elements.testCase.disabled = false;
    hideStatus();
}

function updateTimer() {
    const elapsedSeconds = Math.floor((Date.now() - timerStartedAt) / 1000);
    const minutes = String(Math.floor(elapsedSeconds / 60)).padStart(2, '0');
    const seconds = String(elapsedSeconds % 60).padStart(2, '0');
    elements.recordTimer.textContent = `${minutes}:${seconds}`;
}

function startBrowserRecognition() {
    if (!SpeechRecognition) return;

    elements.interimTranscript.textContent = 'Listening…';
    recognition = new SpeechRecognition();
    recognition.lang = recordedLanguage;
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 5;
    const transcriptBeforeRecognition = browserTranscript;
    const finalSegments = [];
    let restartAfterEnd = true;

    recognition.onresult = (event) => {
        const interimSegments = [];
        for (let index = event.resultIndex; index < event.results.length; index += 1) {
            const result = event.results[index];
            const top = result[0];
            if (result.isFinal) {
                finalSegments[index] = top.transcript;
                browserConfidence = Number.isFinite(top.confidence) ? top.confidence : 0;
                for (let alternativeIndex = 0; alternativeIndex < result.length; alternativeIndex += 1) {
                    browserAlternatives.push({
                        result_index: index,
                        transcript: result[alternativeIndex].transcript,
                        confidence: Number.isFinite(result[alternativeIndex].confidence)
                            ? result[alternativeIndex].confidence
                            : 0,
                    });
                }
            } else {
                interimSegments.push(top.transcript);
            }
        }
        const currentFinalTranscript = finalSegments
            .filter((segment) => segment !== undefined)
            .join('');
        browserTranscript = joinRecognitionSegments(transcriptBeforeRecognition, currentFinalTranscript);
        elements.finalTranscript.textContent = browserTranscript || 'Waiting for finalized speech…';
        elements.interimTranscript.textContent = interimSegments.join('') || 'Listening…';
    };

    recognition.onerror = (event) => {
        if (!['aborted', 'no-speech'].includes(event.error)) restartAfterEnd = false;
        if (event.error !== 'aborted') {
            recognitionError = event.error;
            elements.interimTranscript.textContent = `Browser recognition: ${event.error}. Audio is still being recorded.`;
        }
    };

    recognition.onend = () => {
        if (isRecording && restartAfterEnd) startBrowserRecognition();
    };

    try {
        recognition.start();
    } catch (error) {
        recognitionError = error.message;
    }
}

async function startRecording() {
    hideStatus();
    resetCapture();
    try {
        mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true,
            },
        });
        const chunks = [];
        mediaRecorder = new MediaRecorder(mediaStream, chooseRecorderOptions());
        mediaRecorder.ondataavailable = (event) => {
            if (event.data.size > 0) chunks.push(event.data);
        };
        mediaRecorder.onstop = () => {
            recordedBlob = new Blob(chunks, { type: mediaRecorder.mimeType || chunks[0]?.type || 'audio/webm' });
            mediaStream.getTracks().forEach((track) => track.stop());
            mediaStream = null;
            elements.provisionalTranscriptRow.classList.add('hidden');
            elements.captureActions.classList.remove('hidden');
            elements.captureActions.classList.add('flex');
            elements.recordButton.disabled = true;
            if (browserTranscript) {
                elements.finalTranscript.textContent = browserTranscript;
            } else {
                elements.finalTranscript.textContent = 'No finalized browser transcript. The backend can still transcribe this recording.';
            }
        };

        recordedAt = new Date().toISOString();
        recordedLanguage = elements.language.value;
        recordedTestCase = elements.testCase.value;
        isRecording = true;
        mediaRecorder.start(250);
        startBrowserRecognition();
        timerStartedAt = Date.now();
        updateTimer();
        timerInterval = window.setInterval(updateTimer, 250);
        elements.language.disabled = true;
        elements.testCase.disabled = true;
        elements.recordButton.classList.add('is-recording');
        elements.recordButton.setAttribute('aria-label', 'Stop recording');
        elements.recordLabel.textContent = 'Listening… tap to stop';
        elements.recordHelp.textContent = 'Speak naturally. Preserve the selected wording and pronunciation.';
        elements.finalTranscript.textContent = SpeechRecognition
            ? 'Waiting for finalized speech…'
            : 'Browser recognition unavailable. Recording for backend transcription…';
        elements.provisionalTranscriptRow.classList.toggle('hidden', !SpeechRecognition);
        elements.interimTranscript.textContent = 'Listening…';
    } catch (error) {
        showStatus(`Microphone could not start: ${error.message}`, 'error');
        resetRecordingUi();
    }
}

function resetRecordingUi() {
    isRecording = false;
    window.clearInterval(timerInterval);
    timerInterval = null;
    elements.recordButton.classList.remove('is-recording');
    elements.recordButton.setAttribute('aria-label', 'Start recording');
    elements.recordLabel.textContent = 'Tap to speak';
    elements.recordHelp.textContent = 'One utterance per turn · tap again to stop';
}

function stopRecording() {
    if (!isRecording) return;
    resetRecordingUi();
    if (recognition) {
        try {
            recognition.stop();
        } catch (_error) {
            // Recognition may already have ended after a pause.
        }
    }
    if (mediaRecorder?.state !== 'inactive') mediaRecorder.stop();
}

async function parseResponse(response) {
    const payload = await response.json().catch(() => ({ error: `HTTP ${response.status}` }));
    if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    return payload;
}

function artifactUrl(turnId, filename) {
    return `/api/sessions/${encodeURIComponent(sessionId)}/artifacts/${encodeURIComponent(filename)}`;
}

function mean(values) {
    return values.reduce((sum, value) => sum + Number(value), 0) / values.length;
}

function renderSummary() {
    const rows = aggregateByLanguage(savedResults);
    elements.summaryBody.replaceChildren(...rows.map((row) => {
        const tableRow = document.createElement('tr');
        tableRow.className = 'border-t border-white/5';
        const format = (value, suffix = '') => value === null ? '—' : `${value}${suffix}`;
        [
            row.language,
            row.turns,
            format(row.browser_wer, '%'),
            format(row.local_whisper_wer, '%'),
            format(row.audio_model_wer, '%'),
            format(row.browser_transcript_chain_rating),
            format(row.local_whisper_chain_rating),
            format(row.audio_transcript_chain_rating),
            format(row.direct_native_rating),
            format(row.browser_transcript_chain_latency),
            format(row.local_whisper_chain_latency),
            format(row.audio_transcript_chain_latency),
            format(row.direct_native_latency),
            format(row.browser_transcript_chain_observed_latency),
            format(row.local_whisper_chain_observed_latency),
            format(row.audio_transcript_chain_observed_latency),
            format(row.direct_native_observed_latency),
            format(row.browser_transcript_chain_completed_after),
            format(row.local_whisper_chain_completed_after),
            format(row.audio_transcript_chain_completed_after),
            format(row.direct_native_completed_after),
            format(row.server_processing_latency),
            format(row.browser_round_trip_latency),
        ].forEach((value) => {
            const cell = document.createElement('td');
            cell.className = 'p-2';
            cell.textContent = value;
            tableRow.append(cell);
        });
        return tableRow;
    }));
}

function configureComparison(card, payload, resultRecord) {
    if (!payload.comparison?.pipelines) return;
    const panel = card.querySelector('.comparison-panel');
    panel.classList.remove('hidden');
    const pipelineNames = [
        'browser_transcript_chain',
        'local_whisper_chain',
        'audio_transcript_chain',
        'direct_native',
    ];
    const pipelineLabels = {
        browser_transcript_chain: 'Browser Transcript Response Path',
        local_whisper_chain: 'Local Whisper Response Path',
        audio_transcript_chain: 'Audio-Model Transcript Response Path',
        direct_native: 'Direct Audio Response Path',
    };
    const timing = payload.timing || {};
    resultRecord.timing = timing;
    panel.querySelector('.server-processing-latency').textContent = (
        `${timing.server_processing_ms ?? 0} ms`
    );
    panel.querySelector('.browser-round-trip-latency').textContent = timing.client
        ? `${timing.client.round_trip_to_payload_ms} ms`
        : 'Measuring…';
    panel.querySelector('.execution-order').textContent = `Execution: ${(
        payload.comparison.execution_order || pipelineNames
    ).map((name) => pipelineLabels[name]).join(' → ')}`;
    resultRecord.pipeline_latency = {};
    resultRecord.pipeline_latency_details = {};
    let successfulPipelines = 0;
    for (const name of pipelineNames) {
        const pipeline = payload.comparison.pipelines[name] || { status: 'error' };
        const section = card.querySelector(`.pipeline-${name}`);
        if (pipeline.status === 'ok') {
            successfulPipelines += 1;
            section.querySelector('.pipeline-audio').src = artifactUrl(
                payload.turn_id,
                pipeline.persona_audio,
            );
            section.querySelector('.pipeline-text').textContent = (
                pipeline.persona_text || '[No text reply]'
            );
            const latency = pipeline.latency_ms || {};
            const warmTotal = latency.warm_total ?? latency.observed_total ?? 0;
            resultRecord.pipeline_latency[name] = warmTotal;
            resultRecord.pipeline_latency_details[name] = { ...latency };
            const row = panel.querySelector(`.latency-row-${name}`);
            row.querySelector('.latency-observed').textContent = `${latency.observed_total ?? 0} ms`;
            row.querySelector('.latency-warm').textContent = `${warmTotal} ms`;
            row.querySelector('.latency-completed').textContent = `${latency.completed_after ?? 0} ms`;
            row.querySelector('.latency-stages').textContent = name === 'direct_native'
                ? `pre ${latency.preprocessing ?? 0} · model ${latency.model ?? 0} ms`
                : name === 'browser_transcript_chain'
                    ? `STT ready pre-submit · persona ${latency.persona ?? 0} · TTS ${latency.tts ?? 0} ms`
                    : `pre ${latency.preprocessing ?? 0} · STT ${latency.transcription ?? 0} · persona ${latency.persona ?? 0} · TTS ${latency.tts ?? 0} ms`;
            const latencyDetails = [
                `warm ${warmTotal} ms`,
                `observed ${latency.observed_total ?? warmTotal} ms`,
                `pre ${latency.preprocessing ?? 0}`,
                `STT ${latency.transcription ?? 0}`,
                `persona ${latency.persona ?? 0}`,
                `TTS ${latency.tts ?? 0}`,
            ];
            if (pipeline.persona_audio_transcript) {
                const copyWer = wordErrorStats(
                    pipeline.persona_text,
                    pipeline.persona_audio_transcript,
                ).wer;
                resultRecord.metrics[`${name}_tts_wer`] = copyWer;
                latencyDetails.push(`TTS copy WER ${copyWer}%`);
            }
            if (pipeline.timing_note) latencyDetails.push(pipeline.timing_note);
            section.querySelector('.pipeline-latency').textContent = latencyDetails.join(' · ');
        } else {
            const latency = pipeline.latency_ms || {};
            resultRecord.pipeline_latency_details[name] = { ...latency };
            const row = panel.querySelector(`.latency-row-${name}`);
            row.querySelector('.latency-observed').textContent = latency.attempted_total === undefined
                ? 'Failed'
                : `${latency.attempted_total} ms to failure`;
            row.querySelector('.latency-completed').textContent = latency.completed_after === undefined
                ? '—'
                : `${latency.completed_after} ms`;
            row.querySelector('.latency-stages').textContent = pipeline.message || 'Pipeline failed';
            section.querySelector('.pipeline-text').textContent = (
                `[Unavailable: ${pipeline.message || 'pipeline failed'}]`
            );
            section.querySelector('.pipeline-audio').classList.add('hidden');
            section.querySelectorAll('select').forEach((select) => { select.disabled = true; });
        }
    }

    const button = panel.querySelector('.save-evaluation');
    button.disabled = successfulPipelines === 0;
    button.addEventListener('click', async () => {
        const ratings = {};
        for (const name of pipelineNames) {
            if (payload.comparison.pipelines[name]?.status !== 'ok') continue;
            ratings[name] = {};
            card.querySelectorAll(`.pipeline-${name} select`).forEach((select) => {
                ratings[name][select.dataset.dimension] = select.value;
            });
        }
        if (Object.values(ratings).some(
            (pipeline) => Object.values(pipeline).some((value) => !value),
        )) {
            panel.querySelector('.evaluation-status').textContent = (
                'Choose all four ratings for each available pipeline first.'
            );
            return;
        }
        const evaluation = buildEvaluationPayload(
            ratings,
            {
                browser: panel.querySelector('.normalization-browser').checked,
                local_whisper: panel.querySelector('.normalization-local-whisper').checked,
                audio_model: panel.querySelector('.normalization-audio-model').checked,
            },
            panel.querySelector('.evaluation-notes').value,
        );
        button.disabled = true;
        try {
            const response = await fetch(
                `/api/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(payload.turn_id)}/evaluation`,
                { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(evaluation) },
            );
            await parseResponse(response);
            panel.querySelector('.evaluation-status').textContent = 'Ratings saved.';
            resultRecord.evaluation = evaluation;
            resultRecord.pipeline_ratings = {};
            for (const [name, pipelineRatings] of Object.entries(evaluation.ratings)) {
                resultRecord.pipeline_ratings[name] = mean(Object.values(pipelineRatings));
            }
            renderSummary();
        } catch (error) {
            button.disabled = false;
            panel.querySelector('.evaluation-status').textContent = `Could not save: ${error.message}`;
        }
    });
}

async function persistClientTiming(turnId, clientTiming, card, resultRecord) {
    const status = card.querySelector('.timing-persistence-status');
    status.textContent = 'Saving browser timing…';
    try {
        const response = await fetch(
            `/api/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(turnId)}/timing`,
            {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    schema_version: clientTiming.schema_version,
                    fetch_to_headers_ms: clientTiming.fetch_to_headers_ms,
                    payload_decode_ms: clientTiming.payload_decode_ms,
                }),
            },
        );
        const stored = (await parseResponse(response)).client_timing;
        resultRecord.timing.client = stored;
        resultRecord.outputs.timing.client = stored;
        card.querySelector('.browser-round-trip-latency').textContent = (
            `${stored.round_trip_to_payload_ms} ms`
        );
        status.textContent = 'Browser timing saved.';
        renderSummary();
    } catch (error) {
        status.textContent = `Timing not saved: ${error.message}`;
    }
}

function addResultCard(payload, audioBlob, localChecksum) {
    const card = elements.resultTemplate.content.firstElementChild.cloneNode(true);
    card.querySelector('.turn-number').textContent = String(turnNumber);
    card.querySelector('.turn-meta').textContent = `${payload.language} · ${new Date(payload.recorded_at).toLocaleString()}`;

    const audioUrl = URL.createObjectURL(audioBlob);
    audioObjectUrls.push(audioUrl);
    card.querySelector('.turn-audio').src = audioUrl;

    card.querySelector('.browser-result').textContent = payload.browser_transcript || '[No browser transcript]';
    const confidence = Math.round((payload.browser_confidence || 0) * 100);
    card.querySelector('.browser-detail').textContent = `${confidence}% confidence · ${payload.browser_alternatives.length} alternative(s) · live before submission`;

    const localWhisper = payload.comparison?.transcripts?.local_whisper || {
        status: payload.provider.status,
        text: payload.provider.transcript,
        message: payload.provider.message,
        model: payload.provider.model,
        latency_ms: payload.provider.latency_ms,
    };
    const providerResult = card.querySelector('.provider-result');
    const providerDetail = card.querySelector('.provider-detail');
    const localLatency = typeof localWhisper.latency_ms === 'object'
        ? localWhisper.latency_ms.total
        : localWhisper.latency_ms;
    if (localWhisper.status === 'ok') {
        providerResult.textContent = localWhisper.text || '[Empty local Whisper transcript]';
        providerDetail.textContent = `${localLatency ?? 0} ms · ${localWhisper.model || 'local Whisper'}`;
    } else {
        providerResult.textContent = '[Local Whisper transcription unavailable]';
        providerResult.classList.add('text-red-200');
        providerDetail.textContent = `${localLatency ?? 0} ms · ${localWhisper.message || 'transcription failed'}`;
    }

    const diagnostic = payload.comparison?.transcripts?.audio_model;
    const diagnosticResult = card.querySelector('.diagnostic-result');
    const diagnosticDetail = card.querySelector('.diagnostic-detail');
    const diagnosticLatency = typeof diagnostic?.latency_ms === 'object'
        ? diagnostic.latency_ms.total
        : diagnostic?.latency_ms;
    if (diagnostic?.status === 'ok') {
        diagnosticResult.textContent = diagnostic.text || '[Empty audio-model transcript]';
        diagnosticDetail.textContent = `${diagnosticLatency ?? 0} ms · ${diagnostic.model || 'audio model'}`;
    } else {
        diagnosticResult.textContent = '[Audio-model transcript unavailable]';
        diagnosticDetail.textContent = diagnostic?.message || 'Comparison pipeline not configured';
    }

    const reference = card.querySelector('.manual-reference');
    const metrics = card.querySelector('.metrics');
    const errorDetails = card.querySelector('.error-details');
    const browserWer = card.querySelector('.browser-wer');
    const providerWer = card.querySelector('.provider-wer');
    const diagnosticWer = card.querySelector('.diagnostic-wer');
    const browserErrors = card.querySelector('.browser-errors');
    const providerErrors = card.querySelector('.provider-errors');
    const diagnosticErrors = card.querySelector('.diagnostic-errors');
    const transportStatus = card.querySelector('.transport-status');
    const transportMatches = payload.browser_transcript === browserTranscript
        && payload.browser_utf8_sha256 === localChecksum;
    transportStatus.textContent = transportMatches ? 'Exact match' : 'Mismatch';
    transportStatus.classList.add(transportMatches ? 'text-teal-200' : 'text-red-200');

    const resultRecord = {
        session_id: payload.session_id,
        turn_id: payload.turn_id,
        language: payload.language,
        test_case_id: payload.test_case_id,
        manual_reference: payload.manual_reference,
        outputs: payload,
        timing: payload.timing || {},
        metrics: {},
    };
    const updateMetrics = () => {
        if (!reference.value) {
            metrics.classList.add('hidden');
            errorDetails.classList.add('hidden');
            return;
        }
        const browserStats = wordErrorStats(reference.value, payload.browser_transcript);
        browserWer.textContent = `${browserStats.wer}%`;
        resultRecord.metrics.browser_wer = browserStats.wer;
        browserErrors.textContent = `Browser: ${browserStats.missing} missing · ${browserStats.added} added · ${browserStats.changed} changed`;
        if (localWhisper.status === 'ok') {
            const providerStats = wordErrorStats(reference.value, localWhisper.text);
            providerWer.textContent = `${providerStats.wer}%`;
            resultRecord.metrics.local_whisper_wer = providerStats.wer;
            providerErrors.textContent = `Local Whisper: ${providerStats.missing} missing · ${providerStats.added} added · ${providerStats.changed} changed`;
        } else {
            providerWer.textContent = 'N/A';
            providerErrors.textContent = 'Local Whisper: transcription unavailable';
        }
        if (diagnostic?.status === 'ok') {
            const diagnosticStats = wordErrorStats(reference.value, diagnostic.text);
            diagnosticWer.textContent = `${diagnosticStats.wer}%`;
            diagnosticErrors.textContent = `Audio model: ${diagnosticStats.missing} missing · ${diagnosticStats.added} added · ${diagnosticStats.changed} changed`;
            resultRecord.metrics.audio_model_wer = diagnosticStats.wer;
        } else {
            diagnosticWer.textContent = 'N/A';
            diagnosticErrors.textContent = 'Audio model: transcript unavailable';
        }
        metrics.classList.remove('hidden');
        errorDetails.classList.remove('hidden');
    };
    reference.value = payload.manual_reference || '';
    updateMetrics();
    savedResults.push(resultRecord);
    configureComparison(card, payload, resultRecord);
    renderSummary();

    elements.turnResults.prepend(card);
    elements.resultsSection.classList.remove('hidden');
    return { card, resultRecord };
}

async function submitTurn() {
    if (!recordedBlob) return;
    const manualReference = elements.manualReference.value.trim();
    if (!manualReference) {
        showStatus('Enter the literal words you spoke before running the comparison.', 'error');
        return;
    }
    elements.submitTurn.disabled = true;
    elements.discardTurn.disabled = true;
    showStatus('Saving audio and asking the backend to transcribe it…', 'info');

    try {
        const localChecksum = await utf8Sha256(browserTranscript);
        const form = new FormData();
        form.append('session_id', sessionId);
        form.append('turn_id', `turn-${turnNumber}`);
        form.append('language', recordedLanguage);
        form.append('test_case_id', recordedTestCase);
        form.append('manual_reference', manualReference);
        form.append('browser_transcript', browserTranscript);
        form.append('browser_alternatives', JSON.stringify(browserAlternatives));
        form.append('browser_confidence', String(browserConfidence));
        form.append('recorded_at', recordedAt);
        form.append('audio', recordedBlob, `turn-${turnNumber}.${fileExtension(recordedBlob.type)}`);

        const requestStarted = performance.now();
        const response = await fetch('/api/turns', { method: 'POST', body: form });
        const headersReceived = performance.now();
        const payload = await parseResponse(response);
        const payloadReady = performance.now();
        const clientTiming = buildClientTiming(
            requestStarted,
            headersReceived,
            payloadReady,
        );
        payload.timing ||= {};
        payload.timing.client = clientTiming;
        const rendered = addResultCard(payload, recordedBlob, localChecksum);
        void persistClientTiming(
            payload.turn_id,
            clientTiming,
            rendered.card,
            rendered.resultRecord,
        );

        turnNumber += 1;
        sessionStorage.setItem('literal-stt-next-turn', String(turnNumber));
        elements.turnCount.textContent = `${turnNumber - 1} ${turnNumber === 2 ? 'turn' : 'turns'}`;
        void refreshSessions();
        updateLanguagePrompts();
        showStatus(
            payload.provider.status === 'ok'
                ? 'Turn saved. Compare and rate each available labeled pipeline.'
                : 'Turn and audio saved. Local Whisper failed; the other audio paths may still be available below.',
            payload.provider.status === 'ok' ? 'success' : 'error',
        );
        recordedBlob = null;
        elements.captureActions.classList.add('hidden');
        elements.captureActions.classList.remove('flex');
        elements.recordButton.disabled = false;
        elements.language.disabled = false;
        elements.testCase.disabled = false;
        elements.finalTranscript.textContent = 'Waiting for speech…';
        elements.interimTranscript.textContent = 'Listening…';
        elements.provisionalTranscriptRow.classList.add('hidden');
    } catch (error) {
        showStatus(`Could not save this turn: ${error.message}`, 'error');
    } finally {
        elements.submitTurn.disabled = false;
        elements.discardTurn.disabled = false;
    }
}

function downloadExport(format) {
    const aggregates = aggregateByLanguage(savedResults);
    let body;
    let type;
    if (format === 'json') {
        body = JSON.stringify({ results: savedResults, aggregates }, null, 2);
        type = 'application/json';
    } else {
        const keys = [
            'language', 'turns', 'browser_wer', 'local_whisper_wer', 'audio_model_wer',
            'browser_transcript_chain_rating', 'local_whisper_chain_rating',
            'audio_transcript_chain_rating', 'direct_native_rating',
            'browser_transcript_chain_latency', 'local_whisper_chain_latency',
            'audio_transcript_chain_latency', 'direct_native_latency',
            'browser_transcript_chain_observed_latency', 'local_whisper_chain_observed_latency',
            'audio_transcript_chain_observed_latency', 'direct_native_observed_latency',
            'browser_transcript_chain_completed_after', 'local_whisper_chain_completed_after',
            'audio_transcript_chain_completed_after', 'direct_native_completed_after',
            'server_processing_latency', 'browser_round_trip_latency',
        ];
        body = [keys.join(','), ...aggregates.map((row) => keys.map((key) => row[key] ?? '').join(','))].join('\n');
        type = 'text/csv';
    }
    const url = URL.createObjectURL(new Blob([body], { type }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `literal-stt-results.${format}`;
    link.click();
    URL.revokeObjectURL(url);
}

function clearVisibleSessionResults() {
    audioObjectUrls.splice(0).forEach((url) => URL.revokeObjectURL(url));
    savedResults.splice(0);
    renderSummary();
    elements.turnResults.replaceChildren();
    elements.resultsSection.classList.add('hidden');
}

function activateSession(id, nextTurnNumber) {
    clearVisibleSessionResults();
    sessionId = id;
    turnNumber = nextTurnNumber;
    sessionStorage.setItem('literal-stt-session', sessionId);
    sessionStorage.setItem('literal-stt-next-turn', String(turnNumber));
    elements.sessionShortId.textContent = sessionId.slice(0, 8);
    const savedTurns = Math.max(0, turnNumber - 1);
    elements.turnCount.textContent = `${savedTurns} saved ${savedTurns === 1 ? 'turn' : 'turns'}`;
    updateLanguagePrompts();
    resetCapture();
}

async function refreshSessions() {
    try {
        const payload = await parseResponse(await fetch('/api/sessions'));
        elements.sessionTotals.textContent = `${payload.session_count} sessions · ${payload.turn_count} turns`;
        if (payload.sessions.length === 0) {
            elements.savedSessions.textContent = 'No measurements saved yet.';
            return;
        }
        const rows = payload.sessions.map((summary) => {
            const row = document.createElement('div');
            row.className = 'rounded-xl bg-slate-900/80 p-3';
            const title = document.createElement('p');
            title.className = 'font-mono text-xs text-slate-200';
            title.textContent = `${summary.session_id.slice(0, 8)} · ${summary.turn_count} turns`;
            const detail = document.createElement('p');
            detail.className = 'mt-1 text-xs text-slate-500';
            const date = summary.last_recorded_at
                ? new Date(summary.last_recorded_at).toLocaleString()
                : 'No completed turn timestamp';
            detail.textContent = `${summary.languages.join(', ') || 'No language'} · ${date}`;
            const controls = document.createElement('div');
            controls.className = 'mt-2 flex gap-2';
            const resume = document.createElement('button');
            resume.type = 'button';
            resume.className = 'rounded-lg border border-white/10 px-2 py-1 text-xs';
            resume.textContent = summary.session_id === sessionId ? 'Current' : 'Resume';
            resume.disabled = summary.session_id === sessionId;
            resume.addEventListener('click', () => {
                activateSession(summary.session_id, summary.next_turn_number);
                showStatus('Previous session selected. New turns will continue its numbering.', 'success');
                void refreshSessions();
            });
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'rounded-lg border border-red-300/20 px-2 py-1 text-xs text-red-200';
            remove.textContent = 'Delete';
            remove.addEventListener('click', async () => {
                if (!window.confirm(`Delete session ${summary.session_id.slice(0, 8)} and all of its measurements?`)) return;
                try {
                    await parseResponse(await fetch(`/api/sessions/${encodeURIComponent(summary.session_id)}`, { method: 'DELETE' }));
                    if (summary.session_id === sessionId) activateSession(crypto.randomUUID(), 1);
                    await refreshSessions();
                    showStatus('Saved session deleted.', 'success');
                } catch (error) {
                    showStatus(`Could not delete the saved session: ${error.message}`, 'error');
                }
            });
            controls.append(resume, remove);
            row.append(title, detail, controls);
            return row;
        });
        elements.savedSessions.replaceChildren(...rows);
    } catch (error) {
        elements.sessionTotals.textContent = 'Unavailable';
        elements.savedSessions.textContent = `Could not load sessions: ${error.message}`;
    }
}

async function resetAllSessions() {
    const confirmed = window.confirm(
        'Reset all measurements? This permanently deletes every saved analysis session, including audio, JSON, ratings, and timing data.',
    );
    if (!confirmed) return;
    elements.resetAllSessions.disabled = true;
    try {
        const payload = await parseResponse(await fetch('/api/sessions', { method: 'DELETE' }));
        activateSession(crypto.randomUUID(), 1);
        await refreshSessions();
        showStatus(`Reset complete. Deleted ${payload.deleted_session_count} saved sessions.`, 'success');
    } catch (error) {
        showStatus(`Could not reset measurements: ${error.message}`, 'error');
    } finally {
        elements.resetAllSessions.disabled = false;
    }
}

async function deleteCurrentSession() {
    const confirmed = window.confirm('Delete all saved audio and transcript data for this session?');
    if (!confirmed) return;

    elements.deleteSession.disabled = true;
    try {
        const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
        if (response.status !== 404) await parseResponse(response);

        activateSession(crypto.randomUUID(), 1);
        await refreshSessions();
        showStatus('The saved session was deleted. A new empty session is ready.', 'success');
    } catch (error) {
        showStatus(`Could not delete the session: ${error.message}`, 'error');
    } finally {
        elements.deleteSession.disabled = false;
    }
}

elements.recordButton.addEventListener('click', () => {
    if (isRecording) stopRecording();
    else startRecording();
});
elements.submitTurn.addEventListener('click', submitTurn);
elements.discardTurn.addEventListener('click', resetCapture);
elements.deleteSession.addEventListener('click', deleteCurrentSession);
elements.resetAllSessions.addEventListener('click', resetAllSessions);
elements.language.addEventListener('change', updateLanguagePrompts);
elements.testCase.addEventListener('change', updateLanguagePrompts);
elements.exportJson.addEventListener('click', () => downloadExport('json'));
elements.exportCsv.addEventListener('click', () => downloadExport('csv'));
window.addEventListener('beforeunload', () => {
    if (mediaStream) mediaStream.getTracks().forEach((track) => track.stop());
    audioObjectUrls.forEach((url) => URL.revokeObjectURL(url));
});

updateSupportBadge();
updateLanguagePrompts();
void refreshSessions();
