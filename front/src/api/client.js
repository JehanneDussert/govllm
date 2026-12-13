// SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
// SPDX-License-Identifier: EUPL-1.2
// TODO: split & extract types
import axios from 'axios';
const GATEWAY_URL = import.meta.env.VITE_GATEWAY_URL ?? 'http://localhost:8001';
const OBSERVABILITY_URL = import.meta.env.VITE_OBSERVABILITY_URL ?? 'http://localhost:8002';
const EVALUATION_URL = import.meta.env.VITE_EVALUATION_URL ?? 'http://localhost:8003';
export const gateway = axios.create({ baseURL: GATEWAY_URL });
export const observability = axios.create({ baseURL: OBSERVABILITY_URL });
export const evaluation = axios.create({ baseURL: EVALUATION_URL });
// ── API calls ─────────────────────────────────────────────────
export const api = {
    generateAnswer: (question, model) => gateway.post('/chat', {
        messages: [{ role: 'user', content: question }],
        model,
        stream: false,
    }),
    metrics: (window = '1h') => observability.get(`/metrics?window=${window}`),
    traces: (limit = 200, model) => observability.get(`/traces?limit=${limit}${model ? `&model=${model}` : ''}`),
    abResults: () => evaluation.get('/benchmark/results'),
    health: () => Promise.all([
        gateway
            .get('/health')
            .then(() => true)
            .catch(() => false),
        observability
            .get('/health')
            .then(() => true)
            .catch(() => false),
        evaluation
            .get('/health')
            .then(() => true)
            .catch(() => false),
    ]),
    // Judge config
    getJudgeConfig: () => evaluation.get('/config/judge'),
    getJudgeDefaults: () => evaluation.get('/config/judge/defaults'),
    saveJudgeConfig: (config) => evaluation.put('/config/judge', config),
    // Matrix
    getMatrix: () => evaluation.get('/matrix'),
    // Arena
    arenaRun: (req) => evaluation.post('/arena/run', req),
    arenaRunStream: async (req, onEvent, signal) => {
        const url = (import.meta.env.VITE_EVALUATION_URL ?? 'http://localhost:8003') + '/arena/run/stream';
        const resp = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(req),
            signal,
        });
        if (!resp.ok || !resp.body)
            throw new Error(`HTTP ${resp.status}`);
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
            const { done, value } = await reader.read();
            if (done)
                break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() ?? '';
            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        onEvent(JSON.parse(line.slice(6)));
                    }
                    catch { }
                }
            }
        }
    },
    arenaVote: (req) => evaluation.post('/arena/vote', req),
    arenaSessions: (profileId, highVariance) => {
        const params = new URLSearchParams();
        if (profileId)
            params.set('profile_id', profileId);
        if (highVariance)
            params.set('high_variance', 'true');
        const qs = params.toString();
        return evaluation.get('/arena/sessions' + (qs ? `?${qs}` : ''));
    },
    arenaVariance: (profileId, windowDays) => {
        const params = new URLSearchParams();
        if (profileId)
            params.set('profile_id', profileId);
        if (windowDays)
            params.set('window_days', String(windowDays));
        const qs = params.toString();
        return evaluation.get('/arena/variance' + (qs ? `?${qs}` : ''));
    },
    arenaBiasMatrix: (profileId, criterionId) => {
        const params = new URLSearchParams();
        if (profileId)
            params.set('profile_id', profileId);
        if (criterionId)
            params.set('criterion_id', criterionId);
        const qs = params.toString();
        return evaluation.get('/arena/bias-matrix' + (qs ? `?${qs}` : ''));
    },
    arenaIncoherence: (profileId) => {
        const qs = profileId ? `?profile_id=${profileId}` : '';
        return evaluation.get('/arena/incoherence' + qs);
    },
    // Available models
    availableModels: () => evaluation.get('/config/models/available'),
    // Lifecycle
    lifecycleStatus: () => evaluation.get('/lifecycle/status'),
    lifecycleHistory: (model) => evaluation.get('/lifecycle/history' + (model ? `?model=${encodeURIComponent(model)}` : '')),
    lifecycleValidate: (model, note) => evaluation.post(`/lifecycle/validate/${encodeURIComponent(model)}` +
        (note ? `?note=${encodeURIComponent(note)}` : '')),
    lifecycleQuarantine: (model, note) => evaluation.post(`/lifecycle/quarantine/${encodeURIComponent(model)}` +
        (note ? `?note=${encodeURIComponent(note)}` : '')),
    lifecycleSas: (model, profileId) => evaluation.post('/lifecycle/sas', { model, profile_id: profileId ?? null }),
    lifecycleSasLmsys: (model, profileId, nPrompts = 10) => evaluation.post(`/lifecycle/sas/lmsys?n_prompts=${nPrompts}`, {
        model,
        profile_id: profileId ?? null,
    }),
    // Ground truth corpus
    groundtruthCorpus: (criterion) => evaluation.get('/groundtruth/corpus' + (criterion ? `?criterion=${encodeURIComponent(criterion)}` : '')),
    addGroundTruthCase: (req) => evaluation.post('/groundtruth/corpus', req),
    runGroundtruth: (caseId) => evaluation.post(`/groundtruth/run/${encodeURIComponent(caseId)}`),
    groundtruthResults: (caseId, questionOrder) => evaluation.get(`/groundtruth/results/${encodeURIComponent(caseId)}` +
        (questionOrder ? `?question_order=${encodeURIComponent(questionOrder)}` : '')),
    groundtruthBestJudges: () => evaluation.get('/groundtruth/validity/best-judges'),
    groundtruthValidity: () => evaluation.get('/groundtruth/validity'),
    groundtruthOrderSensitivity: () => evaluation.get('/groundtruth/order-sensitivity'),
    groundtruthIncoherence: () => evaluation.get('/groundtruth/incoherence'),
    validateIncoherence: (resultId, validated) => evaluation.patch(`/groundtruth/results/${encodeURIComponent(resultId)}/validate`, { validated }),
    // Routing
    getRouting: () => evaluation.get('/matrix/routing'),
    // Profile activation
    activateProfile: (profileId) => evaluation.post(`/config/judge/profile/${profileId}`),
    // Use case activation (auto-applies default profile)
    activateUseCase: (useCaseId) => evaluation.post(`/config/judge/use-case/${useCaseId}`),
    // Eval scoring
    triggerEval: (payload) => evaluation.post('/eval/score', payload),
    getEvalResult: (traceId) => evaluation.get(`/eval/result/${traceId}`),
};
