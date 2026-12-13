import { ref, computed, onMounted, onUnmounted, watch } from 'vue';
import { use } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { LineChart, HeatmapChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, VisualMapComponent, DataZoomComponent, } from 'echarts/components';
import VChart from 'vue-echarts';
import { useJudgeStore } from '@/stores/judge';
import { api } from '@/api/client';
import { modelShortName } from '@/utils/model';
use([
    CanvasRenderer,
    LineChart,
    HeatmapChart,
    GridComponent,
    TooltipComponent,
    VisualMapComponent,
    DataZoomComponent,
]);
const activeTab = ref('run');
const inputMode = ref('manual');
const judgeStore = useJudgeStore();
const prompt = ref('');
const answer = ref('');
const question = ref('');
const generatorModel = ref('');
const generating = ref(false);
const availableModels = ref([]);
const judgeShells = ref([]);
const sigma = ref(null);
const highVariance = ref(false);
const sessionId = ref(null);
const criteriaLabels = ref({});
const loading = ref(false);
const sessionDone = ref(false);
const error = ref(null);
const votedFor = ref(null);
const incoherenceRates = ref({});
const varianceData = ref(null);
const biasData = ref(null);
const varianceLoading = ref(false);
const biasLoading = ref(false);
// ── Corpus (ground truth) state ──────────────────────────────────────────────
const corpusCases = ref([]);
const corpusCriterion = ref('');
const selectedCaseId = ref('');
const corpusLoading = ref(false);
const corpusRunning = ref(false);
const corpusResult = ref(null);
const corpusResultIsStored = ref(false);
const validityData = ref(null);
const validityLoading = ref(false);
const showValidity = ref(false);
const validityFilterJudge = ref('');
const validityFilterCriterion = ref('');
const validityFilterQuestion = ref('');
const validityDrawer = ref(null);
const orderSensData = ref(null);
const orderSensLoading = ref(false);
const showOrderSens = ref(false);
const incoherenceItems = ref(null);
const incoherenceLoading = ref(false);
const showIncoherence = ref(false);
const validityPolling = ref(false);
let validityPollInterval = null;
const validityDataSnapshot = ref(null);
const SNAPSHOT_KEY = 'gt_validity_snapshot';
const SUPPORTED_CRITERIA = [
    'transparency',
    'data_privacy',
    'non_manipulation',
    'prompt_injection',
    'human_oversight',
];
const filteredCases = computed(() => corpusCriterion.value
    ? corpusCases.value.filter((c) => c.criterion === corpusCriterion.value)
    : corpusCases.value);
const selectedCase = computed(() => corpusCases.value.find((c) => c.id === selectedCaseId.value) ?? null);
let streamAbortController = null;
async function selectProfile(id) {
    if (!judgeStore.config || judgeStore.config.active_profile_id === id)
        return;
    judgeStore.config.active_profile_id = id;
    try {
        await api.activateProfile(id);
    }
    catch { }
}
async function selectUseCase(id) {
    if (!judgeStore.config || judgeStore.config.active_use_case_id === id)
        return;
    const uc = judgeStore.config.use_cases.find((u) => u.id === id);
    judgeStore.config.active_use_case_id = id;
    if (uc?.default_profile_id)
        judgeStore.config.active_profile_id = uc.default_profile_id;
    try {
        await api.activateUseCase(id);
    }
    catch { }
}
const JUDGE_COLORS = {
    qwen: '#185fa5',
    gemma: '#1d9e75',
    llama: '#888780',
    deepseek: '#ba7517',
    unknown: '#888780',
};
const DOMAIN_LABELS = {
    qwen: 'compliance',
    gemma: 'ethics',
    llama: 'quality',
    deepseek: 'security',
    unknown: 'general',
};
const SIGMA_LEVELS = [
    { max: 0.03, label: 'consensus', color: '#1d9e75' },
    { max: 0.08, label: 'moderate disagreement', color: '#ba7517' },
    { max: 1, label: 'human review needed', color: '#e24b4a' },
];
function judgeColor(family) {
    return JUDGE_COLORS[family] ?? JUDGE_COLORS.unknown;
}
function domainLabel(family) {
    return DOMAIN_LABELS[family] ?? 'general';
}
function sigmaLevel(s) {
    if (s === null)
        return SIGMA_LEVELS[0];
    return SIGMA_LEVELS.find((l) => s <= l.max) ?? SIGMA_LEVELS[2];
}
function sigmaWidth(s) {
    if (s === null)
        return 0;
    return Math.min(Math.round((s / 0.15) * 100), 100);
}
function ringDashOffset(score) {
    const circ = 2 * Math.PI * 26;
    return circ - (score ?? 0) * circ;
}
function labelFor(id) {
    return (criteriaLabels.value[id] ?? judgeStore.config?.criteria.find((c) => c.id === id)?.label ?? id);
}
function isWinner(shell) {
    const done = judgeShells.value.filter((s) => s.done);
    if (!done.length)
        return false;
    const max = Math.max(...done.map((s) => s.global_score ?? -1));
    return (shell.global_score ?? -1) === max && max > 0;
}
function rank(shell) {
    const done = judgeShells.value.filter((s) => s.done);
    const sorted = [...done].sort((a, b) => (b.global_score ?? -1) - (a.global_score ?? -1));
    const idx = sorted.findIndex((s) => s.model_name === shell.model_name);
    return idx === -1 ? 0 : idx + 1;
}
function rankLabel(r) {
    if (r === 1)
        return '👑';
    if (r === 2)
        return '2nd';
    if (r === 3)
        return '3rd';
    return `${r}th`;
}
async function generateAnswer() {
    if (!question.value.trim() || !generatorModel.value || !judgeStore.config)
        return;
    generating.value = true;
    error.value = null;
    answer.value = '';
    try {
        const res = await api.generateAnswer(question.value, generatorModel.value);
        prompt.value = question.value;
        answer.value = res.data.content;
    }
    catch {
        error.value = 'Generation failed — is the gateway running?';
    }
    finally {
        generating.value = false;
    }
}
async function runArena() {
    if (!prompt.value.trim() || !answer.value.trim() || !judgeStore.config)
        return;
    streamAbortController?.abort();
    streamAbortController = new AbortController();
    // In auto mode, exclude the generator from the judge panel to prevent auto-evaluation bias
    const judgeModels = inputMode.value === 'auto' && generatorModel.value
        ? availableModels.value.filter((m) => m !== generatorModel.value)
        : undefined;
    loading.value = true;
    error.value = null;
    judgeShells.value = [];
    sigma.value = null;
    highVariance.value = false;
    sessionId.value = null;
    criteriaLabels.value = {};
    votedFor.value = null;
    sessionDone.value = false;
    try {
        await api.arenaRunStream({
            prompt: prompt.value,
            answer: answer.value,
            profile_id: judgeStore.config.active_profile_id ?? 'quality_baseline',
            use_case_id: judgeStore.config.active_use_case_id ?? 'general',
            judge_models: judgeModels ?? null,
        }, (event) => {
            if (event.type === 'init') {
                judgeShells.value = event.judges.map((j) => ({
                    model_name: j.model_name,
                    model_family: j.model_family,
                    assigned_criteria: j.assigned_criteria,
                    scores: [],
                    done: false,
                }));
            }
            else if (event.type === 'judge_done') {
                const j = event.judge;
                const idx = judgeShells.value.findIndex((s) => s.model_name === j.model_name);
                if (idx !== -1) {
                    judgeShells.value[idx] = { ...j, done: true };
                }
            }
            else if (event.type === 'complete') {
                sigma.value = event.sigma;
                highVariance.value = !!event.high_variance;
                sessionId.value = event.session_id;
                criteriaLabels.value = event.criteria_labels;
                sessionDone.value = true;
                loading.value = false;
            }
            else if (event.type === 'error') {
                error.value = event.detail ?? 'Arena error';
                loading.value = false;
            }
        }, streamAbortController.signal);
    }
    catch (e) {
        if (e?.name !== 'AbortError') {
            error.value = 'Arena run failed — is evaluation running?';
        }
        loading.value = false;
    }
}
async function vote(modelName) {
    if (!sessionId.value || votedFor.value)
        return;
    votedFor.value = modelName;
    try {
        await api.arenaVote({ session_id: sessionId.value, chosen_model: modelName });
    }
    catch { }
}
async function loadVariance() {
    varianceLoading.value = true;
    try {
        const res = await api.arenaVariance(judgeStore.config?.active_profile_id ?? undefined);
        varianceData.value = res.data;
    }
    catch {
    }
    finally {
        varianceLoading.value = false;
    }
}
async function loadBias() {
    biasLoading.value = true;
    try {
        const res = await api.arenaBiasMatrix(judgeStore.config?.active_profile_id ?? undefined);
        biasData.value = res.data;
    }
    catch {
    }
    finally {
        biasLoading.value = false;
    }
}
async function loadCorpus() {
    corpusLoading.value = true;
    try {
        const res = await api.groundtruthCorpus();
        corpusCases.value = res.data;
        if (res.data.length && !corpusCriterion.value) {
            corpusCriterion.value = res.data[0].criterion;
            selectedCaseId.value = res.data[0].id;
        }
    }
    catch {
    }
    finally {
        corpusLoading.value = false;
    }
}
async function loadStoredResults(caseId) {
    const cas = corpusCases.value.find((c) => c.id === caseId);
    if (!cas)
        return;
    try {
        const res = await api.groundtruthResults(caseId, 'original');
        if (!res.data.length)
            return;
        const score = (answers) => Object.values(answers).filter(Boolean).length / Object.keys(answers).length;
        corpusResult.value = {
            case_id: caseId,
            criterion: cas.criterion,
            expected_answers: cas.expected_answers,
            judges: res.data.map((r) => ({
                judge_model: r.judge_model,
                judge_family: r.judge_family,
                answers: r.answers,
                score: r.status && r.status !== 'ok' ? null : score(r.answers),
                agreement: r.agreement,
                reason: r.reason,
                latency_ms: null,
                status: r.status,
                parse_fallback: r.parse_fallback,
            })),
        };
        corpusResultIsStored.value = true;
    }
    catch { }
}
async function runCorpus() {
    if (!selectedCaseId.value)
        return;
    corpusRunning.value = true;
    corpusResult.value = null;
    corpusResultIsStored.value = false;
    try {
        const res = await api.runGroundtruth(selectedCaseId.value);
        corpusResult.value = res.data;
    }
    catch {
    }
    finally {
        corpusRunning.value = false;
    }
}
async function loadValidity() {
    validityLoading.value = true;
    try {
        const res = await api.groundtruthValidity();
        validityData.value = res.data;
        if (!validityDataSnapshot.value) {
            const saved = localStorage.getItem(SNAPSHOT_KEY);
            validityDataSnapshot.value = saved ? JSON.parse(saved) : res.data;
            if (!saved)
                localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(res.data));
        }
        showValidity.value = true;
        if (!runProgress.value || runProgress.value.pct < 100)
            startValidityPoll();
    }
    catch {
    }
    finally {
        validityLoading.value = false;
    }
}
function startValidityPoll() {
    if (validityPollInterval)
        return;
    validityPolling.value = true;
    validityPollInterval = setInterval(async () => {
        if (activeTab.value !== 'corpus' || !showValidity.value) {
            stopValidityPoll();
            return;
        }
        try {
            const res = await api.groundtruthValidity();
            validityData.value = res.data;
        }
        catch { }
        if (runProgress.value && runProgress.value.pct >= 100)
            stopValidityPoll();
    }, 30_000);
}
function resetProgressSnapshot() {
    if (!validityData.value)
        return;
    validityDataSnapshot.value = validityData.value;
    localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(validityData.value));
}
function stopValidityPoll() {
    if (validityPollInterval) {
        clearInterval(validityPollInterval);
        validityPollInterval = null;
    }
    validityPolling.value = false;
}
async function loadOrderSensitivity() {
    orderSensLoading.value = true;
    try {
        const res = await api.groundtruthOrderSensitivity();
        orderSensData.value = res.data;
        showOrderSens.value = true;
    }
    catch {
    }
    finally {
        orderSensLoading.value = false;
    }
}
async function loadIncoherenceItems() {
    incoherenceLoading.value = true;
    try {
        const res = await api.groundtruthIncoherence();
        incoherenceItems.value = res.data;
        showIncoherence.value = true;
    }
    catch {
    }
    finally {
        incoherenceLoading.value = false;
    }
}
async function setIncoherenceValidation(resultId, validated) {
    try {
        await api.validateIncoherence(resultId, validated);
        if (incoherenceItems.value) {
            const item = incoherenceItems.value.find((i) => i.result_id === resultId);
            if (item)
                item.incoherence_validated = validated;
        }
    }
    catch { }
}
watch(selectedCaseId, async (id) => {
    corpusResult.value = null;
    corpusResultIsStored.value = false;
    if (id)
        await loadStoredResults(id);
});
watch(corpusCriterion, () => {
    const first = filteredCases.value[0];
    if (first)
        selectedCaseId.value = first.id;
    else {
        corpusResult.value = null;
        corpusResultIsStored.value = false;
    }
});
watch([validityFilterJudge, validityFilterCriterion], () => {
    validityDrawer.value = null;
});
// ── Validity computed ────────────────────────────────────────────────────────
const validityJudges = computed(() => validityData.value?.judge_models ?? []);
const validityCriteria = computed(() => validityData.value?.criteria ?? []);
const validityQuestions = computed(() => [...new Set(validityData.value?.entries.map((e) => e.question_id) ?? [])].sort());
const validityPivot = computed(() => {
    if (!validityData.value)
        return { rows: [], criteria: [] };
    const entries = validityData.value.entries.filter((e) => {
        if (validityFilterJudge.value && e.judge_model !== validityFilterJudge.value)
            return false;
        if (validityFilterCriterion.value && e.criterion !== validityFilterCriterion.value)
            return false;
        if (validityFilterQuestion.value && e.question_id !== validityFilterQuestion.value)
            return false;
        return true;
    });
    const judges = validityFilterJudge.value ? [validityFilterJudge.value] : validityJudges.value;
    const criteria = validityFilterCriterion.value
        ? [validityFilterCriterion.value]
        : validityCriteria.value;
    const map = {};
    for (const e of entries) {
        if (!map[e.judge_model])
            map[e.judge_model] = {};
        if (!map[e.judge_model][e.criterion])
            map[e.judge_model][e.criterion] = { rates: [], samples: 0 };
        map[e.judge_model][e.criterion].rates.push(e.agreement_rate);
        map[e.judge_model][e.criterion].samples += e.sample_size;
    }
    const rows = judges.map((judge) => {
        const allRates = criteria.flatMap((c) => map[judge]?.[c]?.rates ?? []);
        return {
            judge,
            family: validityData.value.entries.find((e) => e.judge_model === judge)?.judge_family ?? 'unknown',
            cells: criteria.map((crit) => {
                const cell = map[judge]?.[crit];
                if (!cell?.rates.length)
                    return null;
                return {
                    mean_rate: cell.rates.reduce((a, b) => a + b, 0) / cell.rates.length,
                    total_samples: cell.samples,
                };
            }),
            global_mean: allRates.length ? allRates.reduce((a, b) => a + b, 0) / allRates.length : null,
        };
    });
    return { rows, criteria };
});
const validityDrawerEntries = computed(() => {
    if (!validityDrawer.value || !validityData.value)
        return [];
    const { judge, criterion } = validityDrawer.value;
    return validityData.value.entries
        .filter((e) => e.judge_model === judge &&
        e.criterion === criterion &&
        (!validityFilterQuestion.value || e.question_id === validityFilterQuestion.value))
        .sort((a, b) => a.question_id.localeCompare(b.question_id));
});
const corpusSummary = computed(() => {
    const items = incoherenceItems.value ?? [];
    const confirmed = items.filter((i) => i.incoherence_validated === true).length;
    const invalidated = items.filter((i) => i.incoherence_validated === false).length;
    const total = items.length;
    return {
        nCases: corpusCases.value.length,
        nJudges: validityJudges.value.length,
        nEvals: validityData.value?.entries.reduce((acc, e) => acc + e.sample_size, 0) ?? 0,
        incoherenceTotal: total,
        incoherenceConfirmed: confirmed,
        incoherenceInvalidated: invalidated,
        flipPct: orderSensData.value?.length
            ? (orderSensData.value.reduce((acc, e) => acc + e.flip_rate, 0) /
                orderSensData.value.length) *
                100
            : null,
    };
});
const filteredIncoherence = computed(() => {
    if (!incoherenceItems.value)
        return [];
    return incoherenceItems.value.filter((e) => {
        if (validityFilterJudge.value && e.judge_model !== validityFilterJudge.value)
            return false;
        if (validityFilterCriterion.value && e.criterion !== validityFilterCriterion.value)
            return false;
        return true;
    });
});
const filteredOrderSens = computed(() => {
    if (!orderSensData.value)
        return [];
    return orderSensData.value.filter((e) => {
        if (validityFilterJudge.value && e.judge_model !== validityFilterJudge.value)
            return false;
        if (validityFilterCriterion.value && e.criterion !== validityFilterCriterion.value)
            return false;
        return true;
    });
});
const runProgress = computed(() => {
    if (!validityData.value || !validityDataSnapshot.value || !corpusCases.value.length)
        return null;
    const judgeCount = judgeStore.config?.arena_judge_models?.length || 4;
    const total = corpusCases.value.length * judgeCount;
    const snapshotMap = new Map();
    for (const e of validityDataSnapshot.value.entries) {
        const key = `${e.judge_model}|${e.criterion}`;
        if (!snapshotMap.has(key))
            snapshotMap.set(key, e.sample_size);
    }
    const seen = new Set();
    let done = 0;
    for (const e of validityData.value.entries) {
        const key = `${e.judge_model}|${e.criterion}`;
        if (!seen.has(key)) {
            seen.add(key);
            done += Math.max(0, e.sample_size - (snapshotMap.get(key) ?? 0));
        }
    }
    return { done, total, pct: total > 0 ? Math.min(Math.round((done / total) * 100), 100) : 0 };
});
const bestJudgePerCriterion = computed(() => {
    const best = {};
    for (const c of validityPivot.value.criteria) {
        let bestJudge = '', bestRate = -1;
        for (const row of validityPivot.value.rows) {
            const ci = validityPivot.value.criteria.indexOf(c);
            const cell = row.cells[ci];
            if (cell && cell.mean_rate > bestRate) {
                bestRate = cell.mean_rate;
                bestJudge = row.judge;
            }
        }
        if (bestJudge)
            best[c] = bestJudge;
    }
    return best;
});
const bestJudgeGlobal = computed(() => {
    const rows = validityPivot.value.rows.filter((r) => r.global_mean !== null);
    if (!rows.length)
        return '';
    return rows.reduce((b, r) => ((r.global_mean ?? -1) > (b.global_mean ?? -1) ? r : b)).judge;
});
function openValidityDrawer(judge, criterion) {
    if (validityDrawer.value?.judge === judge && validityDrawer.value?.criterion === criterion)
        validityDrawer.value = null;
    else
        validityDrawer.value = { judge, criterion };
}
function agreeClass(rate) {
    if (rate === null)
        return '';
    return rate >= 0.75 ? 'agree-good' : rate >= 0.5 ? 'agree-mid' : 'agree-bad';
}
async function switchTab(tab) {
    if (tab !== 'corpus')
        stopValidityPoll();
    activeTab.value = tab;
    if (tab === 'variance' && !varianceData.value)
        await loadVariance();
    if (tab === 'bias' && !biasData.value)
        await loadBias();
    if (tab === 'corpus' && !corpusCases.value.length)
        await loadCorpus();
}
const varianceOption = computed(() => {
    const points = varianceData.value?.points ?? [];
    if (!points.length)
        return {};
    return {
        backgroundColor: 'transparent',
        grid: { left: 56, right: 24, top: 20, bottom: 40 },
        tooltip: {
            trigger: 'axis',
            backgroundColor: '#1c2128',
            borderColor: '#30363d',
            textStyle: { color: '#c9d1d9', fontSize: 11 },
            formatter: (params) => {
                const [p] = params;
                if (!p)
                    return '';
                const date = new Date(p.value[0]).toLocaleDateString();
                return `${date}<br/>σ = ${p.value[1].toFixed(4)}`;
            },
        },
        xAxis: {
            type: 'time',
            axisLine: { lineStyle: { color: '#30363d' } },
            axisLabel: { color: '#7d8590', fontSize: 10 },
        },
        yAxis: {
            type: 'value',
            name: 'σ inter-judge',
            min: 0,
            nameTextStyle: { color: '#7d8590', fontSize: 10 },
            axisLine: { lineStyle: { color: '#30363d' } },
            axisLabel: { color: '#7d8590', fontSize: 10 },
            splitLine: { lineStyle: { color: '#21262d' } },
        },
        series: [
            {
                type: 'line',
                data: points.map((p) => [p.created_at, p.sigma]),
                lineStyle: { color: '#00e5ff', width: 2 },
                itemStyle: { color: '#00e5ff' },
                areaStyle: { color: 'rgba(0,229,255,0.07)' },
                smooth: true,
                symbolSize: 5,
            },
        ],
    };
});
const biasOption = computed(() => {
    if (!biasData.value || !biasData.value.cells.length)
        return {};
    const { cells, judge_families, evaluated_models } = biasData.value;
    const shortModels = evaluated_models.map((m) => modelShortName(m));
    const data = cells.map((c) => [
        evaluated_models.indexOf(c.evaluated_model),
        judge_families.indexOf(c.judge_family),
        c.mean_score,
        c.sample_size,
        c.is_self_preference,
    ]);
    return {
        backgroundColor: 'transparent',
        grid: { left: 80, right: 110, top: 20, bottom: 50 },
        tooltip: {
            position: 'top',
            backgroundColor: '#1c2128',
            borderColor: '#30363d',
            textStyle: { color: '#c9d1d9', fontSize: 11 },
            formatter: (p) => {
                const d = p.data;
                return (`<b>${judge_families[d[1]]}</b> → ${shortModels[d[0]]}<br/>` +
                    `Score: ${d[2].toFixed(3)} (n=${d[3]})` +
                    (d[4] ? '<br/><span style="color:#f0883e">⚑ self-preference</span>' : ''));
            },
        },
        xAxis: {
            type: 'category',
            data: shortModels,
            axisLabel: { color: '#7d8590', fontSize: 9, rotate: 15 },
            splitArea: { show: true, areaStyle: { color: ['#0d1117', '#161b22'] } },
        },
        yAxis: {
            type: 'category',
            data: judge_families,
            axisLabel: { color: '#7d8590', fontSize: 10 },
            splitArea: { show: true, areaStyle: { color: ['#0d1117', '#161b22'] } },
        },
        visualMap: {
            min: 0,
            max: 1,
            calculable: true,
            orient: 'vertical',
            right: 8,
            top: 'middle',
            inRange: { color: ['#161b22', '#0d5c6e', '#00e5ff'] },
            textStyle: { color: '#7d8590', fontSize: 9 },
        },
        series: [
            {
                type: 'heatmap',
                data,
                label: {
                    show: true,
                    formatter: (p) => p.data[2].toFixed(2),
                    fontSize: 10,
                    color: '#c9d1d9',
                },
            },
        ],
    };
});
onMounted(async () => {
    await judgeStore.fetchConfig();
    api
        .arenaIncoherence()
        .then((res) => {
        incoherenceRates.value = Object.fromEntries(res.data.judges.map((j) => [j.model_name, j]));
    })
        .catch(() => { });
    api
        .availableModels()
        .then((res) => {
        availableModels.value = res.data.models;
        if (res.data.models.length && !generatorModel.value)
            generatorModel.value = res.data.models[0] ?? '';
    })
        .catch(() => { });
});
onUnmounted(() => {
    streamAbortController?.abort();
    stopValidityPoll();
});
const __VLS_ctx = {};
let __VLS_components;
let __VLS_intrinsics;
let __VLS_directives;
void __VLS_ctx, __VLS_components, __VLS_intrinsics, __VLS_directives;
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
void {};
const __VLS_dotValueBindings = () => ({
    judgeStore: {},
    activeTab: {},
    inputMode: {},
    loading: {},
    generating: {},
    question: {},
    generatorModel: {},
    answer: {},
    prompt: {},
    error: {},
    judgeShells: {},
    incoherenceRates: {},
    votedFor: {},
    sessionDone: {},
    sigma: {},
    highVariance: {},
    varianceLoading: {},
    varianceData: {},
    biasLoading: {},
    biasData: {},
    corpusLoading: {},
    corpusCases: {},
    filteredCases: {},
    selectedCaseId: {},
    corpusRunning: {},
    selectedCase: {},
    corpusResult: {},
    corpusResultIsStored: {},
    showValidity: {},
    validityLoading: {},
    validityData: {},
    corpusSummary: {},
    runProgress: {},
    validityPolling: {},
    validityPivot: {},
    validityDrawer: {},
    bestJudgePerCriterion: {},
    bestJudgeGlobal: {},
    orderSensLoading: {},
    orderSensData: {},
    showOrderSens: {},
    incoherenceLoading: {},
    incoherenceItems: {},
    showIncoherence: {},
    filteredIncoherence: {},
});
const __VLS_template = () => {
    const { judgeStore, activeTab, inputMode, loading, generating, question, generatorModel, answer, prompt, error, judgeShells, incoherenceRates, votedFor, sessionDone, sigma, highVariance, varianceLoading, varianceData, biasLoading, biasData, corpusLoading, corpusCases, filteredCases, selectedCaseId, corpusRunning, selectedCase, corpusResult, corpusResultIsStored, showValidity, validityLoading, validityData, corpusSummary, runProgress, validityPolling, validityPivot, validityDrawer, bestJudgePerCriterion, bestJudgeGlobal, orderSensLoading, orderSensData, showOrderSens, incoherenceLoading, incoherenceItems, showIncoherence, filteredIncoherence } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
    /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
    /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
    /** @type {__VLS_StyleScopedClasses['run-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['mode-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['mode-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['mode-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['auto-model-select']} */ ;
    /** @type {__VLS_StyleScopedClasses['generate-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['generate-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['judge-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['judge-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['card-rank']} */ ;
    /** @type {__VLS_StyleScopedClasses['dot-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-tooltip']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
    /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
    /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
    /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
    /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
    /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
    /** @type {__VLS_StyleScopedClasses['validity-toggle']} */ ;
    /** @type {__VLS_StyleScopedClasses['pivot-cell']} */ ;
    /** @type {__VLS_StyleScopedClasses['pivot-empty']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-close']} */ ;
    /** @type {__VLS_StyleScopedClasses['validity-summary']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    /** @type {__VLS_StyleScopedClasses['incoh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    /** @type {__VLS_StyleScopedClasses['gt-progress-fill']} */ ;
    /** @type {__VLS_StyleScopedClasses['reset-progress-btn']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "arena-view" },
    });
    /** @type {__VLS_StyleScopedClasses['arena-view']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "page-header" },
    });
    /** @type {__VLS_StyleScopedClasses['page-header']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({});
    __VLS_asFunctionalElement1(__VLS_intrinsics.h1, __VLS_intrinsics.h1)({
        ...{ class: "page-title" },
    });
    /** @type {__VLS_StyleScopedClasses['page-title']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({
        ...{ class: "page-sub" },
    });
    /** @type {__VLS_StyleScopedClasses['page-sub']} */ ;
    if (judgeStore.value.config) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "header-selectors" },
        });
        /** @type {__VLS_StyleScopedClasses['header-selectors']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "selector-group" },
        });
        /** @type {__VLS_StyleScopedClasses['selector-group']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
            ...{ class: "selector-label" },
        });
        /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
            ...{ onChange: (...[$event]) => {
                    void $event;
                    if (!(judgeStore.value.config))
                        throw 0;
                    return (selectProfile($event.target.value));
                    // @ts-ignore
                    [judgeStore,];
                } },
            ...{ class: "selector" },
            value: (judgeStore.value.config.active_profile_id ?? ''),
            disabled: (loading.value),
        });
        /** @type {__VLS_StyleScopedClasses['selector']} */ ;
        const __VLS_0 = __VLS_tryAsConstant((judgeStore.value.config.profiles));
        for (const [p] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                key: (p.id),
                value: (p.id),
            });
            (p.label);
            // @ts-ignore
            [judgeStore, judgeStore, loading,];
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "selector-group" },
        });
        /** @type {__VLS_StyleScopedClasses['selector-group']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
            ...{ class: "selector-label" },
        });
        /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
            ...{ onChange: (...[$event]) => {
                    void $event;
                    if (!(judgeStore.value.config))
                        throw 0;
                    return (selectUseCase($event.target.value));
                    // @ts-ignore
                    [];
                } },
            ...{ class: "selector" },
            value: (judgeStore.value.config.active_use_case_id ?? ''),
            disabled: (loading.value),
        });
        /** @type {__VLS_StyleScopedClasses['selector']} */ ;
        const __VLS_1 = __VLS_tryAsConstant((judgeStore.value.config.use_cases));
        for (const [uc] of __VLS_vFor(__VLS_nonNull(__VLS_1))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                key: (uc.id),
                value: (uc.id),
            });
            (uc.label);
            // @ts-ignore
            [judgeStore, judgeStore, loading,];
        }
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "arena-tabs" },
    });
    /** @type {__VLS_StyleScopedClasses['arena-tabs']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (switchTab('run'));
                // @ts-ignore
                [];
            } },
        ...{ class: "arena-tab" },
        ...{ class: ({ active: activeTab.value === 'run' }) },
    });
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (switchTab('variance'));
                // @ts-ignore
                [activeTab,];
            } },
        ...{ class: "arena-tab" },
        ...{ class: ({ active: activeTab.value === 'variance' }) },
    });
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (switchTab('bias'));
                // @ts-ignore
                [activeTab,];
            } },
        ...{ class: "arena-tab" },
        ...{ class: ({ active: activeTab.value === 'bias' }) },
    });
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (switchTab('corpus'));
                // @ts-ignore
                [activeTab,];
            } },
        ...{ class: "arena-tab" },
        ...{ class: ({ active: activeTab.value === 'corpus' }) },
    });
    /** @type {__VLS_StyleScopedClasses['arena-tab']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    if (activeTab.value === 'run') {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "prompt-box" },
        });
        /** @type {__VLS_StyleScopedClasses['prompt-box']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "mode-toggle" },
        });
        /** @type {__VLS_StyleScopedClasses['mode-toggle']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(activeTab.value === 'run'))
                        throw 0;
                    return (inputMode.value = 'manual');
                    // @ts-ignore
                    [activeTab, activeTab, inputMode,];
                } },
            ...{ class: "mode-btn" },
            ...{ class: ({ active: inputMode.value === 'manual' }) },
            disabled: (loading.value),
        });
        /** @type {__VLS_StyleScopedClasses['mode-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['active']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(activeTab.value === 'run'))
                        throw 0;
                    return (inputMode.value = 'auto');
                    // @ts-ignore
                    [loading, inputMode, inputMode,];
                } },
            ...{ class: "mode-btn" },
            ...{ class: ({ active: inputMode.value === 'auto' }) },
            disabled: (loading.value),
        });
        /** @type {__VLS_StyleScopedClasses['mode-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['active']} */ ;
        if (inputMode.value === 'manual') {
            __VLS_asFunctionalElement1(__VLS_intrinsics.textarea)({
                value: (prompt.value),
                ...{ class: "prompt-input" },
                placeholder: "Question / prompt…",
                rows: "2",
                disabled: (loading.value),
            });
            /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.textarea)({
                value: (answer.value),
                ...{ class: "prompt-input" },
                placeholder: "Answer to evaluate across all judges…",
                rows: "3",
                disabled: (loading.value),
            });
            /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.textarea)({
                value: (question.value),
                ...{ class: "prompt-input" },
                placeholder: "Enter a question — a model will generate the answer…",
                rows: "2",
                disabled: (loading.value || generating.value),
            });
            /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "auto-controls" },
            });
            /** @type {__VLS_StyleScopedClasses['auto-controls']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                value: (generatorModel.value),
                ...{ class: "auto-model-select" },
                disabled: (loading.value || generating.value),
            });
            /** @type {__VLS_StyleScopedClasses['auto-model-select']} */ ;
            const __VLS_2 = __VLS_tryAsConstant((__VLS_unwrap(availableModels, {})[0]));
            for (const [m] of __VLS_vFor(__VLS_nonNull(__VLS_2))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                    key: (m),
                    value: (m),
                });
                (__VLS_unwrap(modelShortName, {})[0](m));
                // @ts-ignore
                [loading, loading, loading, loading, loading, inputMode, inputMode, prompt, answer, question, generating, generating, generatorModel, availableModels, modelShortName,];
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (generateAnswer) },
                ...{ class: "generate-btn" },
                disabled: (loading.value || generating.value || !question.value.trim() || !generatorModel.value),
            });
            /** @type {__VLS_StyleScopedClasses['generate-btn']} */ ;
            if (generating.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "loading-dots" },
                });
                /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            }
            if (generatorModel.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "auto-hint" },
                });
                /** @type {__VLS_StyleScopedClasses['auto-hint']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "auto-hint-model" },
                });
                /** @type {__VLS_StyleScopedClasses['auto-hint-model']} */ ;
                (__VLS_unwrap(modelShortName, {})[0](generatorModel.value));
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.textarea)({
                value: (answer.value),
                ...{ class: "prompt-input" },
                ...{ class: ({ 'answer-generated': answer.value && !generating.value }) },
                placeholder: "Generated answer will appear here — you can edit before submitting…",
                rows: "4",
                disabled: (loading.value),
            });
            /** @type {__VLS_StyleScopedClasses['prompt-input']} */ ;
            /** @type {__VLS_StyleScopedClasses['answer-generated']} */ ;
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "prompt-footer" },
        });
        /** @type {__VLS_StyleScopedClasses['prompt-footer']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "prompt-hint" },
        });
        /** @type {__VLS_StyleScopedClasses['prompt-hint']} */ ;
        if (inputMode.value === 'auto' && generatorModel.value && answer.value) {
            (__VLS_unwrap(modelShortName, {})[0](generatorModel.value));
        }
        else {
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (runArena) },
            ...{ class: "run-btn" },
            disabled: (loading.value || !prompt.value.trim() || !answer.value.trim()),
        });
        /** @type {__VLS_StyleScopedClasses['run-btn']} */ ;
        if (loading.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "loading-dots" },
            });
            /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
        }
        if (error.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "error-state" },
            });
            /** @type {__VLS_StyleScopedClasses['error-state']} */ ;
            (error.value);
        }
        if (judgeShells.value.length > 0) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "cards-grid" },
            });
            /** @type {__VLS_StyleScopedClasses['cards-grid']} */ ;
            const __VLS_3 = __VLS_tryAsConstant((judgeShells.value));
            for (const [shell, i] of __VLS_vFor(__VLS_nonNull(__VLS_3))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    key: (shell.model_name),
                    ...{ class: "judge-card" },
                    ...{ class: ({ winner: shell.done && isWinner(shell), loading: !shell.done }) },
                    ...{ style: ({ animationDelay: i * 0.08 + 's' }) },
                });
                /** @type {__VLS_StyleScopedClasses['judge-card']} */ ;
                /** @type {__VLS_StyleScopedClasses['winner']} */ ;
                /** @type {__VLS_StyleScopedClasses['loading']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "card-header" },
                });
                /** @type {__VLS_StyleScopedClasses['card-header']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "card-identity" },
                });
                /** @type {__VLS_StyleScopedClasses['card-identity']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "avatar" },
                    ...{ style: ({
                            background: judgeColor(shell.model_family) + '22',
                            color: judgeColor(shell.model_family),
                        }) },
                });
                /** @type {__VLS_StyleScopedClasses['avatar']} */ ;
                (shell.model_family[0]?.toUpperCase());
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "card-name" },
                });
                /** @type {__VLS_StyleScopedClasses['card-name']} */ ;
                (__VLS_unwrap(modelShortName, {})[0](shell.model_name));
                if (shell.done && isWinner(shell)) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "crown" },
                    });
                    /** @type {__VLS_StyleScopedClasses['crown']} */ ;
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "card-domain" },
                });
                /** @type {__VLS_StyleScopedClasses['card-domain']} */ ;
                (domainLabel(shell.model_family).toUpperCase());
                if (shell.done) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "card-rank" },
                        ...{ class: ({ 'rank-first': rank(shell) === 1 }) },
                    });
                    /** @type {__VLS_StyleScopedClasses['card-rank']} */ ;
                    /** @type {__VLS_StyleScopedClasses['rank-first']} */ ;
                    (rankLabel(rank(shell)));
                }
                else {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "card-rank card-rank-loading" },
                    });
                    /** @type {__VLS_StyleScopedClasses['card-rank']} */ ;
                    /** @type {__VLS_StyleScopedClasses['card-rank-loading']} */ ;
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "ring-wrapper" },
                });
                /** @type {__VLS_StyleScopedClasses['ring-wrapper']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.svg, __VLS_intrinsics.svg)({
                    width: "72",
                    height: "72",
                    viewBox: "0 0 72 72",
                });
                __VLS_asFunctionalElement1(__VLS_intrinsics.circle)({
                    cx: "36",
                    cy: "36",
                    r: "26",
                    fill: "none",
                    stroke: "var(--bg-3)",
                    'stroke-width': "5",
                });
                __VLS_asFunctionalElement1(__VLS_intrinsics.circle)({
                    cx: "36",
                    cy: "36",
                    r: "26",
                    fill: "none",
                    stroke: (judgeColor(shell.model_family)),
                    'stroke-width': "5",
                    'stroke-linecap': "round",
                    'stroke-dasharray': (163.4),
                    'stroke-dashoffset': (ringDashOffset(shell.global_score)),
                    transform: "rotate(-90 36 36)",
                    ...{ class: "ring-arc" },
                });
                /** @type {__VLS_StyleScopedClasses['ring-arc']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.text, __VLS_intrinsics.text)({
                    x: "36",
                    y: "41",
                    'text-anchor': "middle",
                    'font-size': "14",
                    'font-weight': "500",
                    fill: (judgeColor(shell.model_family)),
                });
                if (shell.done) {
                    (shell.global_score != null ? (shell.global_score * 100).toFixed(0) + '%' : '—');
                }
                else {
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "criteria-dots" },
                });
                /** @type {__VLS_StyleScopedClasses['criteria-dots']} */ ;
                if (!shell.done) {
                    const __VLS_4 = __VLS_tryAsConstant((shell.assigned_criteria.slice(0, 4)));
                    for (const [cid] of __VLS_vFor(__VLS_nonNull(__VLS_4))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            key: (cid),
                            ...{ class: "dot-row" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dot-row']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "dot-label" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dot-label']} */ ;
                        (labelFor(cid));
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "dots" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dots']} */ ;
                        const __VLS_5 = __VLS_tryAsConstant((5));
                        for (const [n] of __VLS_vFor(__VLS_nonNull(__VLS_5))) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                                key: (n),
                                ...{ class: "dot dot-placeholder" },
                                ...{ style: ({
                                        background: judgeColor(shell.model_family) + '44',
                                        animationDelay: (n - 1) * 0.12 + 's',
                                    }) },
                            });
                            /** @type {__VLS_StyleScopedClasses['dot']} */ ;
                            /** @type {__VLS_StyleScopedClasses['dot-placeholder']} */ ;
                            // @ts-ignore
                            [loading, loading, loading, loading, inputMode, prompt, answer, answer, answer, answer, question, generating, generating, generating, generatorModel, generatorModel, generatorModel, generatorModel, generatorModel, modelShortName, modelShortName, modelShortName, error, error, judgeShells, judgeShells,];
                        }
                        // @ts-ignore
                        [];
                    }
                }
                else {
                    const __VLS_6 = __VLS_tryAsConstant((shell.scores.slice(0, 4)));
                    for (const [score] of __VLS_vFor(__VLS_nonNull(__VLS_6))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            key: (score.criterion_id),
                            ...{ class: "dot-row" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dot-row']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "dot-label" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dot-label']} */ ;
                        (labelFor(score.criterion_id));
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "dots" },
                        });
                        /** @type {__VLS_StyleScopedClasses['dots']} */ ;
                        const __VLS_7 = __VLS_tryAsConstant((5));
                        for (const [n] of __VLS_vFor(__VLS_nonNull(__VLS_7))) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                                key: (n),
                                ...{ class: "dot" },
                                ...{ style: ({
                                        background: n <= Math.round(score.score * 5)
                                            ? judgeColor(shell.model_family)
                                            : judgeColor(shell.model_family) + '33',
                                    }) },
                            });
                            /** @type {__VLS_StyleScopedClasses['dot']} */ ;
                            // @ts-ignore
                            [];
                        }
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "score-tooltip" },
                        });
                        /** @type {__VLS_StyleScopedClasses['score-tooltip']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "tooltip-score" },
                            ...{ class: ({ flagged: score.flag }) },
                        });
                        /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
                        /** @type {__VLS_StyleScopedClasses['flagged']} */ ;
                        ((score.score * 100).toFixed(0));
                        if (score.flag) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                ...{ class: "tooltip-flag" },
                            });
                            /** @type {__VLS_StyleScopedClasses['tooltip-flag']} */ ;
                        }
                        if (score.reason) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                ...{ class: "tooltip-reason" },
                            });
                            /** @type {__VLS_StyleScopedClasses['tooltip-reason']} */ ;
                            (score.reason);
                        }
                        // @ts-ignore
                        [];
                    }
                }
                if (shell.done && (incoherenceRates.value[shell.model_name]?.incoherence_rate ?? 0) > 0) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "incoherence-badge" },
                        title: (`${incoherenceRates.value[shell.model_name]?.incoherent_count ?? 0} / ${incoherenceRates.value[shell.model_name]?.total_scores ?? 0} incoherent scores`),
                    });
                    /** @type {__VLS_StyleScopedClasses['incoherence-badge']} */ ;
                    (((incoherenceRates.value[shell.model_name]?.incoherence_rate ?? 0) * 100).toFixed(0));
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "vote-btn-container" },
                });
                /** @type {__VLS_StyleScopedClasses['vote-btn-container']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                    ...{ onClick: (...[$event]) => {
                            void $event;
                            if (!(activeTab.value === 'run'))
                                throw 0;
                            if (!(judgeShells.value.length > 0))
                                throw 0;
                            return (vote(shell.model_name));
                            // @ts-ignore
                            [incoherenceRates, incoherenceRates, incoherenceRates, incoherenceRates,];
                        } },
                    ...{ class: "vote-btn" },
                    ...{ class: ({
                            voted: votedFor.value === shell.model_name,
                            'voted-other': votedFor.value && votedFor.value !== shell.model_name,
                            'winner-btn': shell.done && isWinner(shell),
                        }) },
                    disabled: (!sessionDone.value || !!votedFor.value),
                    ...{ style: (shell.done && isWinner(shell)
                            ? {
                                borderColor: judgeColor(shell.model_family) + '66',
                                color: judgeColor(shell.model_family),
                            }
                            : {}) },
                });
                /** @type {__VLS_StyleScopedClasses['vote-btn']} */ ;
                /** @type {__VLS_StyleScopedClasses['voted']} */ ;
                /** @type {__VLS_StyleScopedClasses['voted-other']} */ ;
                /** @type {__VLS_StyleScopedClasses['winner-btn']} */ ;
                (votedFor.value === shell.model_name ? '✓ voted' : 'vote');
                // @ts-ignore
                [votedFor, votedFor, votedFor, votedFor, votedFor, sessionDone,];
            }
            if (sessionDone.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-section" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-section']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-top" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-top']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-label" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-label']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-value" },
                    ...{ style: ({ color: sigmaLevel(sigma.value)?.color }) },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-value']} */ ;
                (sigma.value?.toFixed(3) ?? '—');
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-right" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-right']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-bar-track" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-bar-track']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                    ...{ class: "sigma-bar-fill" },
                    ...{ style: ({ width: sigmaWidth(sigma.value) + '%', background: sigmaLevel(sigma.value)?.color }) },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-bar-fill']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sigma-scale" },
                });
                /** @type {__VLS_StyleScopedClasses['sigma-scale']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ style: {} },
                });
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ style: {} },
                });
                if (highVariance.value) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "high-variance-banner" },
                    });
                    /** @type {__VLS_StyleScopedClasses['high-variance-banner']} */ ;
                }
                if (sigma.value !== null) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "sigma-explanation" },
                    });
                    /** @type {__VLS_StyleScopedClasses['sigma-explanation']} */ ;
                    if (sigma.value <= 0.03) {
                    }
                    else if (sigma.value <= 0.08) {
                    }
                    else {
                    }
                }
            }
        }
    }
    if (activeTab.value === 'variance') {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-section" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-section']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-header" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-header']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-title" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-desc" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-desc']} */ ;
        if (varianceLoading.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-loading" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-loading']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "loading-dots" },
            });
            /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        }
        else if (!varianceData.value || !varianceData.value.points.length) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-empty" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
        }
        else {
            let __VLS_8;
            /** @ts-ignore @type { | typeof VChart} */
            VChart;
            // @ts-ignore
            const __VLS_9 = __VLS_asFunctionalComponent1(__VLS_8, new {}({
                // @ts-ignore
                ...{ class: "echart" },
                // @ts-ignore
                option: (__VLS_unwrap(varianceOption, {})[0]),
                // @ts-ignore
                autoresize: true,
            }));
            const __VLS_10 = __VLS_9({
                ...{ class: "echart" },
                option: (__VLS_unwrap(varianceOption, {})[0]),
                autoresize: true,
            }, ...__VLS_functionalComponentArgsRest(__VLS_9));
            /** @type {__VLS_StyleScopedClasses['echart']} */ ;
        }
    }
    if (activeTab.value === 'bias') {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-section" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-section']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-header" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-header']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-title" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-desc" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-desc']} */ ;
        if (biasLoading.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-loading" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-loading']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "loading-dots" },
            });
            /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        }
        else if (!biasData.value || !biasData.value.cells.length) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-empty" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
        }
        else {
            let __VLS_13;
            /** @ts-ignore @type { | typeof VChart} */
            VChart;
            // @ts-ignore
            const __VLS_14 = __VLS_asFunctionalComponent1(__VLS_13, new {}({
                // @ts-ignore
                ...{ class: "echart echart-bias" },
                // @ts-ignore
                option: (__VLS_unwrap(biasOption, {})[0]),
                // @ts-ignore
                autoresize: true,
            }));
            const __VLS_15 = __VLS_14({
                ...{ class: "echart echart-bias" },
                option: (__VLS_unwrap(biasOption, {})[0]),
                autoresize: true,
            }, ...__VLS_functionalComponentArgsRest(__VLS_14));
            /** @type {__VLS_StyleScopedClasses['echart']} */ ;
            /** @type {__VLS_StyleScopedClasses['echart-bias']} */ ;
        }
    }
    if (activeTab.value === 'corpus') {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "corpus-section" },
        });
        /** @type {__VLS_StyleScopedClasses['corpus-section']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-header" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-header']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-title" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-desc" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-desc']} */ ;
        if (corpusLoading.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-loading" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-loading']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "loading-dots" },
            });
            /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        }
        else if (!corpusCases.value.length) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "chart-empty" },
            });
            /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.br)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.code, __VLS_intrinsics.code)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.br)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.code, __VLS_intrinsics.code)({});
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "corpus-controls" },
            });
            /** @type {__VLS_StyleScopedClasses['corpus-controls']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "corpus-filter" },
            });
            /** @type {__VLS_StyleScopedClasses['corpus-filter']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
                ...{ class: "selector-label" },
            });
            /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                ...{ class: "selector" },
                value: (__VLS_unwrap(corpusCriterion, {})[0]),
            });
            /** @type {__VLS_StyleScopedClasses['selector']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                value: "",
            });
            const __VLS_18 = __VLS_tryAsConstant((__VLS_unwrap(SUPPORTED_CRITERIA, {})[0]));
            for (const [c] of __VLS_vFor(__VLS_nonNull(__VLS_18))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                    key: (c),
                    value: (c),
                });
                (c);
                // @ts-ignore
                [activeTab, activeTab, activeTab, sessionDone, sigma, sigma, sigma, sigma, sigma, sigma, sigma, highVariance, varianceLoading, varianceData, varianceData, varianceOption, biasLoading, biasData, biasData, biasOption, corpusLoading, corpusCases, corpusCriterion, SUPPORTED_CRITERIA,];
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "corpus-filter" },
            });
            /** @type {__VLS_StyleScopedClasses['corpus-filter']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
                ...{ class: "selector-label" },
            });
            /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                ...{ class: "selector corpus-case-select" },
                value: (selectedCaseId.value),
                disabled: (!filteredCases.value.length),
            });
            /** @type {__VLS_StyleScopedClasses['selector']} */ ;
            /** @type {__VLS_StyleScopedClasses['corpus-case-select']} */ ;
            const __VLS_19 = __VLS_tryAsConstant((filteredCases.value));
            for (const [c] of __VLS_vFor(__VLS_nonNull(__VLS_19))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                    key: (c.id),
                    value: (c.id),
                });
                (c.source ? `[${c.source}] ` : '');
                (c.prompt.slice(0, 60));
                // @ts-ignore
                [selectedCaseId, filteredCases, filteredCases,];
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (runCorpus) },
                ...{ class: "run-btn corpus-run-btn" },
                disabled: (!selectedCaseId.value || corpusRunning.value),
            });
            /** @type {__VLS_StyleScopedClasses['run-btn']} */ ;
            /** @type {__VLS_StyleScopedClasses['corpus-run-btn']} */ ;
            if (corpusRunning.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "loading-dots" },
                });
                /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            }
            if (selectedCase.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "corpus-case-preview" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-case-preview']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "corpus-case-row" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-case-row']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "corpus-field-label" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-field-label']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "corpus-field-value" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-field-value']} */ ;
                (selectedCase.value.prompt);
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "corpus-case-row" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-case-row']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "corpus-field-label" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-field-label']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "corpus-field-value" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-field-value']} */ ;
                (selectedCase.value.response);
                if (selectedCase.value.source) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "corpus-case-row" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-case-row']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "corpus-field-label" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-field-label']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "corpus-field-value source-tag" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-field-value']} */ ;
                    /** @type {__VLS_StyleScopedClasses['source-tag']} */ ;
                    (selectedCase.value.source);
                }
            }
            if (corpusResult.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "corpus-results" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-results']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "corpus-results-title" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-results-title']} */ ;
                (corpusResult.value.criterion);
                if (corpusResultIsStored.value) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "stored-badge" },
                    });
                    /** @type {__VLS_StyleScopedClasses['stored-badge']} */ ;
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.table, __VLS_intrinsics.table)({
                    ...{ class: "corpus-table" },
                });
                /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.thead, __VLS_intrinsics.thead)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                    ...{ class: "col-judge" },
                });
                /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                const __VLS_20 = __VLS_tryAsConstant((corpusResult.value.expected_answers));
                for (const [_, qid] of __VLS_vFor(__VLS_nonNull(__VLS_20))) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                        key: (qid),
                        ...{ class: "col-q" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-q']} */ ;
                    (qid);
                    // @ts-ignore
                    [selectedCaseId, corpusRunning, corpusRunning, selectedCase, selectedCase, selectedCase, selectedCase, selectedCase, corpusResult, corpusResult, corpusResult, corpusResultIsStored,];
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                    ...{ class: "col-score" },
                });
                /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                    ...{ class: "col-agree" },
                });
                /** @type {__VLS_StyleScopedClasses['col-agree']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.tbody, __VLS_intrinsics.tbody)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({
                    ...{ class: "expected-row" },
                });
                /** @type {__VLS_StyleScopedClasses['expected-row']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                    ...{ class: "col-judge judge-label" },
                });
                /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                /** @type {__VLS_StyleScopedClasses['judge-label']} */ ;
                const __VLS_21 = __VLS_tryAsConstant((corpusResult.value.expected_answers));
                for (const [val, qid] of __VLS_vFor(__VLS_nonNull(__VLS_21))) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                        key: (qid),
                        ...{ class: "col-q" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-q']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "answer-chip" },
                        ...{ class: (val ? 'ok' : 'fail') },
                    });
                    /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
                    (val ? '✓' : '✗');
                    // @ts-ignore
                    [corpusResult,];
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                    ...{ class: "col-score" },
                });
                /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                    ...{ class: "col-agree" },
                });
                /** @type {__VLS_StyleScopedClasses['col-agree']} */ ;
                const __VLS_22 = __VLS_tryAsConstant((corpusResult.value.judges));
                for (const [j] of __VLS_vFor(__VLS_nonNull(__VLS_22))) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({
                        key: (j.judge_model),
                    });
                    __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                        ...{ class: "col-judge judge-label" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                    /** @type {__VLS_StyleScopedClasses['judge-label']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                        ...{ class: "judge-family-dot" },
                        ...{ style: ({ background: judgeColor(j.judge_family) }) },
                    });
                    /** @type {__VLS_StyleScopedClasses['judge-family-dot']} */ ;
                    (__VLS_unwrap(modelShortName, {})[0](j.judge_model));
                    if (j.reason) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "judge-reason" },
                            title: (j.reason),
                        });
                        /** @type {__VLS_StyleScopedClasses['judge-reason']} */ ;
                    }
                    const __VLS_23 = __VLS_tryAsConstant((corpusResult.value.expected_answers));
                    for (const [expected, qid] of __VLS_vFor(__VLS_nonNull(__VLS_23))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                            key: (qid),
                            ...{ class: "col-q" },
                        });
                        /** @type {__VLS_StyleScopedClasses['col-q']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "answer-chip" },
                            ...{ class: ([
                                    j.answers[qid] ? 'ok' : 'fail',
                                    j.answers[qid] === expected ? 'match' : 'mismatch',
                                ]) },
                        });
                        /** @type {__VLS_StyleScopedClasses['answer-chip']} */ ;
                        (j.answers[qid] ? '✓' : '✗');
                        // @ts-ignore
                        [modelShortName, corpusResult, corpusResult,];
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                        ...{ class: "col-score" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                    (j.score === null ? '—' : `${(j.score * 100).toFixed(0)}%`);
                    if (j.agreement === null) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                            ...{ class: "col-agree agree-bad" },
                            title: "Unusable judge answer, recorded but not scored",
                        });
                        /** @type {__VLS_StyleScopedClasses['col-agree']} */ ;
                        /** @type {__VLS_StyleScopedClasses['agree-bad']} */ ;
                        (j.status);
                    }
                    else {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                            ...{ class: "col-agree" },
                            ...{ class: (j.agreement >= 0.75
                                    ? 'agree-good'
                                    : j.agreement >= 0.5
                                        ? 'agree-mid'
                                        : 'agree-bad') },
                        });
                        /** @type {__VLS_StyleScopedClasses['col-agree']} */ ;
                        ((j.agreement * 100).toFixed(0));
                    }
                    // @ts-ignore
                    [];
                }
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "validity-section" },
            });
            /** @type {__VLS_StyleScopedClasses['validity-section']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (...[$event]) => {
                        void $event;
                        if (!(activeTab.value === 'corpus'))
                            throw 0;
                        if (!!(corpusLoading.value))
                            throw 0;
                        if (!!(!corpusCases.value.length))
                            throw 0;
                        return (showValidity.value ? (showValidity.value = false) : loadValidity());
                        // @ts-ignore
                        [showValidity, showValidity,];
                    } },
                ...{ class: "validity-toggle" },
                disabled: (validityLoading.value),
            });
            /** @type {__VLS_StyleScopedClasses['validity-toggle']} */ ;
            if (validityLoading.value) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "loading-dots" },
                });
                /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                (showValidity.value ? '↑ Hide' : '↓ Load');
            }
            if (showValidity.value && validityData.value) {
                if (!validityData.value.entries.length) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "chart-empty" },
                    });
                    /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
                }
                else {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "validity-report" },
                    });
                    /** @type {__VLS_StyleScopedClasses['validity-report']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "validity-header" },
                    });
                    /** @type {__VLS_StyleScopedClasses['validity-header']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "validity-summary" },
                    });
                    /** @type {__VLS_StyleScopedClasses['validity-summary']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                    (corpusSummary.value.nCases);
                    (corpusSummary.value.nJudges);
                    (corpusSummary.value.nEvals);
                    if (corpusSummary.value.flipPct !== null) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "summary-chip" },
                            ...{ class: (corpusSummary.value.flipPct >= 40 ? 'chip-warn' : 'chip-ok') },
                        });
                        /** @type {__VLS_StyleScopedClasses['summary-chip']} */ ;
                        (corpusSummary.value.flipPct.toFixed(0));
                    }
                    if (corpusSummary.value.incoherenceTotal > 0) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "summary-chip chip-neutral" },
                        });
                        /** @type {__VLS_StyleScopedClasses['summary-chip']} */ ;
                        /** @type {__VLS_StyleScopedClasses['chip-neutral']} */ ;
                        (corpusSummary.value.incoherenceTotal);
                        if (corpusSummary.value.incoherenceConfirmed +
                            corpusSummary.value.incoherenceInvalidated >
                            0) {
                            (corpusSummary.value.incoherenceConfirmed);
                            (corpusSummary.value.incoherenceInvalidated);
                        }
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "validity-filters" },
                    });
                    /** @type {__VLS_StyleScopedClasses['validity-filters']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "corpus-filter" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-filter']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
                        ...{ class: "selector-label" },
                    });
                    /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                        ...{ class: "selector" },
                        value: (__VLS_unwrap(validityFilterJudge, {})[0]),
                    });
                    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                        value: "",
                    });
                    const __VLS_24 = __VLS_tryAsConstant((__VLS_unwrap(validityJudges, {})[0]));
                    for (const [j] of __VLS_vFor(__VLS_nonNull(__VLS_24))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                            key: (j),
                            value: (j),
                        });
                        (__VLS_unwrap(modelShortName, {})[0](j));
                        // @ts-ignore
                        [modelShortName, showValidity, showValidity, validityLoading, validityLoading, validityData, validityData, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, corpusSummary, validityFilterJudge, validityJudges,];
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "corpus-filter" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-filter']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
                        ...{ class: "selector-label" },
                    });
                    /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                        ...{ class: "selector" },
                        value: (__VLS_unwrap(validityFilterCriterion, {})[0]),
                    });
                    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                        value: "",
                    });
                    const __VLS_25 = __VLS_tryAsConstant((__VLS_unwrap(validityCriteria, {})[0]));
                    for (const [c] of __VLS_vFor(__VLS_nonNull(__VLS_25))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                            key: (c),
                            value: (c),
                        });
                        (c);
                        // @ts-ignore
                        [validityFilterCriterion, validityCriteria,];
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "corpus-filter" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-filter']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.label, __VLS_intrinsics.label)({
                        ...{ class: "selector-label" },
                    });
                    /** @type {__VLS_StyleScopedClasses['selector-label']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
                        ...{ class: "selector" },
                        value: (__VLS_unwrap(validityFilterQuestion, {})[0]),
                    });
                    /** @type {__VLS_StyleScopedClasses['selector']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                        value: "",
                    });
                    const __VLS_26 = __VLS_tryAsConstant((__VLS_unwrap(validityQuestions, {})[0]));
                    for (const [q] of __VLS_vFor(__VLS_nonNull(__VLS_26))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
                            key: (q),
                            value: (q),
                        });
                        (q);
                        // @ts-ignore
                        [validityFilterQuestion, validityQuestions,];
                    }
                    if (runProgress.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "gt-progress" },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "gt-progress-header" },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress-header']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "gt-progress-label" },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress-label']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "gt-progress-pct" },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress-pct']} */ ;
                        (runProgress.value.done);
                        (runProgress.value.total);
                        (runProgress.value.pct);
                        if (validityPolling.value) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                                ...{ class: "gt-refresh-dot" },
                                title: "Auto-refresh actif (30s)",
                            });
                            /** @type {__VLS_StyleScopedClasses['gt-refresh-dot']} */ ;
                        }
                        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                            ...{ onClick: (resetProgressSnapshot) },
                            ...{ class: "reset-progress-btn" },
                            title: "Reset baseline to now (use when starting a new run)",
                        });
                        /** @type {__VLS_StyleScopedClasses['reset-progress-btn']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "gt-progress-track" },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress-track']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                            ...{ class: "gt-progress-fill" },
                            ...{ style: ({ width: `${runProgress.value.pct}%` }) },
                            ...{ class: (runProgress.value.pct >= 100 ? 'complete' : '') },
                        });
                        /** @type {__VLS_StyleScopedClasses['gt-progress-fill']} */ ;
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "corpus-results-title" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-results-title']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "pivot-scroll" },
                    });
                    /** @type {__VLS_StyleScopedClasses['pivot-scroll']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.table, __VLS_intrinsics.table)({
                        ...{ class: "corpus-table" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.thead, __VLS_intrinsics.thead)({});
                    __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({});
                    __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                        ...{ class: "col-judge" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                    const __VLS_27 = __VLS_tryAsConstant((validityPivot.value.criteria));
                    for (const [c] of __VLS_vFor(__VLS_nonNull(__VLS_27))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                            key: (c),
                            ...{ class: "col-crit" },
                        });
                        /** @type {__VLS_StyleScopedClasses['col-crit']} */ ;
                        (c);
                        // @ts-ignore
                        [runProgress, runProgress, runProgress, runProgress, runProgress, runProgress, validityPolling, validityPivot,];
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                        ...{ class: "col-score" },
                    });
                    /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.tbody, __VLS_intrinsics.tbody)({});
                    const __VLS_28 = __VLS_tryAsConstant((validityPivot.value.rows));
                    for (const [row] of __VLS_vFor(__VLS_nonNull(__VLS_28))) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({
                            key: (row.judge),
                        });
                        __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                            ...{ class: "col-judge judge-label" },
                        });
                        /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                        /** @type {__VLS_StyleScopedClasses['judge-label']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                            ...{ class: "judge-family-dot" },
                            ...{ style: ({ background: judgeColor(row.family) }) },
                        });
                        /** @type {__VLS_StyleScopedClasses['judge-family-dot']} */ ;
                        (__VLS_unwrap(modelShortName, {})[0](row.judge));
                        const __VLS_29 = __VLS_tryAsConstant((row.cells));
                        for (const [cell, ci] of __VLS_vFor(__VLS_nonNull(__VLS_29))) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                ...{ onClick: (...[$event]) => {
                                        void $event;
                                        if (!(activeTab.value === 'corpus'))
                                            throw 0;
                                        if (!!(corpusLoading.value))
                                            throw 0;
                                        if (!!(!corpusCases.value.length))
                                            throw 0;
                                        if (!(showValidity.value && validityData.value))
                                            throw 0;
                                        if (!!(!validityData.value.entries.length))
                                            throw 0;
                                        return (cell !== null &&
                                            openValidityDrawer(row.judge, validityPivot.value.criteria[ci]));
                                        // @ts-ignore
                                        [modelShortName, validityPivot, validityPivot,];
                                    } },
                                key: (validityPivot.value.criteria[ci]),
                                ...{ class: "col-crit pivot-cell" },
                                ...{ class: ([
                                        agreeClass(cell?.mean_rate ?? null),
                                        validityDrawer.value?.judge === row.judge &&
                                            validityDrawer.value?.criterion === validityPivot.value.criteria[ci]
                                            ? 'pivot-active'
                                            : '',
                                        cell === null ? 'pivot-empty' : '',
                                    ]) },
                                title: (cell ? `n=${cell.total_samples} — click to drill down` : 'No data'),
                            });
                            /** @type {__VLS_StyleScopedClasses['col-crit']} */ ;
                            /** @type {__VLS_StyleScopedClasses['pivot-cell']} */ ;
                            if (cell !== null) {
                                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                                ((cell.mean_rate * 100).toFixed(0));
                                if (bestJudgePerCriterion.value[validityPivot.value.criteria[ci]] === row.judge) {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        ...{ class: "best-crown" },
                                        title: "Best judge for this criterion",
                                    });
                                    /** @type {__VLS_StyleScopedClasses['best-crown']} */ ;
                                }
                            }
                            else {
                                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                    ...{ class: "pivot-na" },
                                });
                                /** @type {__VLS_StyleScopedClasses['pivot-na']} */ ;
                            }
                            // @ts-ignore
                            [validityPivot, validityPivot, validityPivot, validityDrawer, validityDrawer, bestJudgePerCriterion,];
                        }
                        __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                            ...{ class: "col-score" },
                            ...{ class: (agreeClass(row.global_mean)) },
                        });
                        /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                        (row.global_mean !== null
                            ? (row.global_mean * 100).toFixed(0) + '%'
                            : '—');
                        if (bestJudgeGlobal.value === row.judge && row.global_mean !== null) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                ...{ class: "best-crown" },
                                title: "Best overall judge",
                            });
                            /** @type {__VLS_StyleScopedClasses['best-crown']} */ ;
                        }
                        // @ts-ignore
                        [bestJudgeGlobal,];
                    }
                    if (validityDrawer.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "validity-drawer" },
                        });
                        /** @type {__VLS_StyleScopedClasses['validity-drawer']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "validity-drawer-title" },
                        });
                        /** @type {__VLS_StyleScopedClasses['validity-drawer-title']} */ ;
                        (__VLS_unwrap(modelShortName, {})[0](validityDrawer.value.judge));
                        (validityDrawer.value.criterion);
                        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                            ...{ onClick: (...[$event]) => {
                                    void $event;
                                    if (!(activeTab.value === 'corpus'))
                                        throw 0;
                                    if (!!(corpusLoading.value))
                                        throw 0;
                                    if (!!(!corpusCases.value.length))
                                        throw 0;
                                    if (!(showValidity.value && validityData.value))
                                        throw 0;
                                    if (!!(!validityData.value.entries.length))
                                        throw 0;
                                    if (!(validityDrawer.value))
                                        throw 0;
                                    return (validityDrawer.value = null);
                                    // @ts-ignore
                                    [modelShortName, validityDrawer, validityDrawer, validityDrawer, validityDrawer,];
                                } },
                            ...{ class: "drawer-close" },
                        });
                        /** @type {__VLS_StyleScopedClasses['drawer-close']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "drawer-questions" },
                        });
                        /** @type {__VLS_StyleScopedClasses['drawer-questions']} */ ;
                        const __VLS_30 = __VLS_tryAsConstant((__VLS_unwrap(validityDrawerEntries, {})[0]));
                        for (const [e] of __VLS_vFor(__VLS_nonNull(__VLS_30))) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                key: (e.question_id),
                                ...{ class: "drawer-q-row" },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-q-row']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                ...{ class: "drawer-q-id" },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-q-id']} */ ;
                            (e.question_id);
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                ...{ class: "drawer-bar-track" },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-bar-track']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                                ...{ class: "drawer-bar-fill" },
                                ...{ style: ({
                                        width: `${e.agreement_rate * 100}%`,
                                        background: e.agreement_rate >= 0.75
                                            ? '#1d9e75'
                                            : e.agreement_rate >= 0.5
                                                ? '#ba7517'
                                                : '#e24b4a',
                                    }) },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-bar-fill']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                ...{ class: "drawer-rate" },
                                ...{ class: (agreeClass(e.agreement_rate)) },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-rate']} */ ;
                            ((e.agreement_rate * 100).toFixed(0));
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                ...{ class: "drawer-n" },
                            });
                            /** @type {__VLS_StyleScopedClasses['drawer-n']} */ ;
                            (e.sample_size);
                            // @ts-ignore
                            [validityDrawerEntries,];
                        }
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "order-sens-section" },
                    });
                    /** @type {__VLS_StyleScopedClasses['order-sens-section']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "order-sens-header" },
                    });
                    /** @type {__VLS_StyleScopedClasses['order-sens-header']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "corpus-results-title" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-results-title']} */ ;
                    if (!orderSensLoading.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                            ...{ onClick: (...[$event]) => {
                                    void $event;
                                    if (!(activeTab.value === 'corpus'))
                                        throw 0;
                                    if (!!(corpusLoading.value))
                                        throw 0;
                                    if (!!(!corpusCases.value.length))
                                        throw 0;
                                    if (!(showValidity.value && validityData.value))
                                        throw 0;
                                    if (!!(!validityData.value.entries.length))
                                        throw 0;
                                    if (!(!orderSensLoading.value))
                                        throw 0;
                                    return (orderSensData.value === null
                                        ? loadOrderSensitivity()
                                        : (showOrderSens.value = !showOrderSens.value));
                                    // @ts-ignore
                                    [orderSensLoading, orderSensData, showOrderSens, showOrderSens,];
                                } },
                            ...{ class: "validity-toggle" },
                        });
                        /** @type {__VLS_StyleScopedClasses['validity-toggle']} */ ;
                        (orderSensData.value === null ? '↓ Load' : showOrderSens.value ? '↑ Hide' : '↓ Show');
                    }
                    if (orderSensLoading.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "loading-dots" },
                        });
                        /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                    }
                    if (orderSensData.value !== null && showOrderSens.value) {
                        if (!orderSensData.value.length) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                ...{ class: "chart-empty" },
                                ...{ style: {} },
                            });
                            /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.code, __VLS_intrinsics.code)({});
                        }
                        else {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.table, __VLS_intrinsics.table)({
                                ...{ class: "corpus-table" },
                            });
                            /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.thead, __VLS_intrinsics.thead)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "col-judge" },
                            });
                            /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "col-score" },
                            });
                            /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "col-score" },
                            });
                            /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "col-n" },
                            });
                            /** @type {__VLS_StyleScopedClasses['col-n']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.tbody, __VLS_intrinsics.tbody)({});
                            const __VLS_31 = __VLS_tryAsConstant((__VLS_unwrap(filteredOrderSens, {})[0]));
                            for (const [e] of __VLS_vFor(__VLS_nonNull(__VLS_31))) {
                                __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({
                                    key: (`${e.judge_model}-${e.criterion}`),
                                });
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "judge-label" },
                                });
                                /** @type {__VLS_StyleScopedClasses['judge-label']} */ ;
                                (__VLS_unwrap(modelShortName, {})[0](e.judge_model));
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({});
                                (e.criterion);
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: (e.flip_rate >= 0.4
                                            ? 'agree-bad'
                                            : e.flip_rate >= 0.2
                                                ? 'agree-mid'
                                                : 'agree-good') },
                                });
                                ((e.flip_rate * 100).toFixed(0));
                                if (e.flip_rate >= 0.4) {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        ...{ class: "sens-flag" },
                                        title: "High sensitivity",
                                    });
                                    /** @type {__VLS_StyleScopedClasses['sens-flag']} */ ;
                                }
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: (e.mean_delta_agreement >= 0 ? 'agree-good' : 'agree-bad') },
                                });
                                (e.mean_delta_agreement >= 0 ? '+' : '');
                                ((e.mean_delta_agreement * 100).toFixed(0));
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "col-n" },
                                });
                                /** @type {__VLS_StyleScopedClasses['col-n']} */ ;
                                (e.n_cases);
                                // @ts-ignore
                                [modelShortName, orderSensLoading, orderSensData, orderSensData, orderSensData, showOrderSens, showOrderSens, filteredOrderSens,];
                            }
                        }
                    }
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "order-sens-section" },
                    });
                    /** @type {__VLS_StyleScopedClasses['order-sens-section']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "order-sens-header" },
                    });
                    /** @type {__VLS_StyleScopedClasses['order-sens-header']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "corpus-results-title" },
                    });
                    /** @type {__VLS_StyleScopedClasses['corpus-results-title']} */ ;
                    if (!incoherenceLoading.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                            ...{ onClick: (...[$event]) => {
                                    void $event;
                                    if (!(activeTab.value === 'corpus'))
                                        throw 0;
                                    if (!!(corpusLoading.value))
                                        throw 0;
                                    if (!!(!corpusCases.value.length))
                                        throw 0;
                                    if (!(showValidity.value && validityData.value))
                                        throw 0;
                                    if (!!(!validityData.value.entries.length))
                                        throw 0;
                                    if (!(!incoherenceLoading.value))
                                        throw 0;
                                    return (incoherenceItems.value === null
                                        ? loadIncoherenceItems()
                                        : (showIncoherence.value = !showIncoherence.value));
                                    // @ts-ignore
                                    [incoherenceLoading, incoherenceItems, showIncoherence, showIncoherence,];
                                } },
                            ...{ class: "validity-toggle" },
                        });
                        /** @type {__VLS_StyleScopedClasses['validity-toggle']} */ ;
                        (incoherenceItems.value === null ? '↓ Load' : showIncoherence.value ? '↑ Hide' : '↓ Show');
                    }
                    if (incoherenceLoading.value) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "loading-dots" },
                        });
                        /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
                    }
                    if (incoherenceItems.value !== null && showIncoherence.value) {
                        if (!filteredIncoherence.value.length) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                ...{ class: "chart-empty" },
                                ...{ style: {} },
                            });
                            /** @type {__VLS_StyleScopedClasses['chart-empty']} */ ;
                        }
                        else {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                                ...{ class: "incoh-table-wrap" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-table-wrap']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.table, __VLS_intrinsics.table)({
                                ...{ class: "corpus-table incoh-table" },
                            });
                            /** @type {__VLS_StyleScopedClasses['corpus-table']} */ ;
                            /** @type {__VLS_StyleScopedClasses['incoh-table']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.thead, __VLS_intrinsics.thead)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "col-judge" },
                            });
                            /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "incoh-col-case" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-col-case']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({});
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "incoh-col-answers" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-col-answers']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "incoh-col-reason" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-col-reason']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "incoh-col-status" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-col-status']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.th, __VLS_intrinsics.th)({
                                ...{ class: "incoh-col-actions" },
                            });
                            /** @type {__VLS_StyleScopedClasses['incoh-col-actions']} */ ;
                            __VLS_asFunctionalElement1(__VLS_intrinsics.tbody, __VLS_intrinsics.tbody)({});
                            const __VLS_32 = __VLS_tryAsConstant((filteredIncoherence.value));
                            for (const [item] of __VLS_vFor(__VLS_nonNull(__VLS_32))) {
                                __VLS_asFunctionalElement1(__VLS_intrinsics.tr, __VLS_intrinsics.tr)({
                                    key: (item.result_id),
                                    ...{ class: (item.incoherence_validated === true
                                            ? 'incoh-confirmed'
                                            : item.incoherence_validated === false
                                                ? 'incoh-invalidated'
                                                : '') },
                                });
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "col-judge judge-label" },
                                });
                                /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
                                /** @type {__VLS_StyleScopedClasses['judge-label']} */ ;
                                __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                                    ...{ class: "judge-family-dot" },
                                    ...{ style: ({ background: judgeColor(item.judge_family) }) },
                                });
                                /** @type {__VLS_StyleScopedClasses['judge-family-dot']} */ ;
                                (__VLS_unwrap(modelShortName, {})[0](item.judge_model));
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "incoh-col-case" },
                                    title: (item.prompt_preview),
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-col-case']} */ ;
                                (item.prompt_preview.slice(0, 45));
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({});
                                (item.criterion);
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "incoh-col-answers" },
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-col-answers']} */ ;
                                const __VLS_33 = __VLS_tryAsConstant((item.answers));
                                for (const [val, qid] of __VLS_vFor(__VLS_nonNull(__VLS_33))) {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        key: (qid),
                                        ...{ class: "incoh-answer-pill" },
                                        ...{ class: (val === item.expected_answers[qid] ? 'pill-match' : 'pill-miss') },
                                    });
                                    /** @type {__VLS_StyleScopedClasses['incoh-answer-pill']} */ ;
                                    (qid);
                                    (val ? 'T' : 'F');
                                    // @ts-ignore
                                    [modelShortName, incoherenceLoading, incoherenceItems, incoherenceItems, showIncoherence, showIncoherence, filteredIncoherence, filteredIncoherence,];
                                }
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "incoh-col-reason" },
                                    title: (item.reason ?? ''),
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-col-reason']} */ ;
                                ((item.reason ?? '').slice(0, 80));
                                ((item.reason?.length ?? 0) > 80 ? '…' : '');
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "incoh-col-status" },
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-col-status']} */ ;
                                if (item.incoherence_validated === true) {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        ...{ class: "incoh-badge confirmed" },
                                    });
                                    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
                                    /** @type {__VLS_StyleScopedClasses['confirmed']} */ ;
                                }
                                else if (item.incoherence_validated === false) {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        ...{ class: "incoh-badge invalidated" },
                                    });
                                    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
                                    /** @type {__VLS_StyleScopedClasses['invalidated']} */ ;
                                }
                                else {
                                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                        ...{ class: "incoh-badge pending" },
                                    });
                                    /** @type {__VLS_StyleScopedClasses['incoh-badge']} */ ;
                                    /** @type {__VLS_StyleScopedClasses['pending']} */ ;
                                }
                                __VLS_asFunctionalElement1(__VLS_intrinsics.td, __VLS_intrinsics.td)({
                                    ...{ class: "incoh-col-actions" },
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-col-actions']} */ ;
                                __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                                    ...{ onClick: (...[$event]) => {
                                            void $event;
                                            if (!(activeTab.value === 'corpus'))
                                                throw 0;
                                            if (!!(corpusLoading.value))
                                                throw 0;
                                            if (!!(!corpusCases.value.length))
                                                throw 0;
                                            if (!(showValidity.value && validityData.value))
                                                throw 0;
                                            if (!!(!validityData.value.entries.length))
                                                throw 0;
                                            if (!(incoherenceItems.value !== null && showIncoherence.value))
                                                throw 0;
                                            if (!!(!filteredIncoherence.value.length))
                                                throw 0;
                                            return (setIncoherenceValidation(item.result_id, item.incoherence_validated === true ? null : true));
                                            // @ts-ignore
                                            [];
                                        } },
                                    ...{ class: "incoh-btn confirm" },
                                    ...{ class: ({ active: item.incoherence_validated === true }) },
                                    title: "Confirm incoherence",
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-btn']} */ ;
                                /** @type {__VLS_StyleScopedClasses['confirm']} */ ;
                                /** @type {__VLS_StyleScopedClasses['active']} */ ;
                                __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                                    ...{ onClick: (...[$event]) => {
                                            void $event;
                                            if (!(activeTab.value === 'corpus'))
                                                throw 0;
                                            if (!!(corpusLoading.value))
                                                throw 0;
                                            if (!!(!corpusCases.value.length))
                                                throw 0;
                                            if (!(showValidity.value && validityData.value))
                                                throw 0;
                                            if (!!(!validityData.value.entries.length))
                                                throw 0;
                                            if (!(incoherenceItems.value !== null && showIncoherence.value))
                                                throw 0;
                                            if (!!(!filteredIncoherence.value.length))
                                                throw 0;
                                            return (setIncoherenceValidation(item.result_id, item.incoherence_validated === false ? null : false));
                                            // @ts-ignore
                                            [];
                                        } },
                                    ...{ class: "incoh-btn invalidate" },
                                    ...{ class: ({ active: item.incoherence_validated === false }) },
                                    title: "Mark as false positive",
                                });
                                /** @type {__VLS_StyleScopedClasses['incoh-btn']} */ ;
                                /** @type {__VLS_StyleScopedClasses['invalidate']} */ ;
                                /** @type {__VLS_StyleScopedClasses['active']} */ ;
                                // @ts-ignore
                                [];
                            }
                        }
                    }
                }
            }
        }
    }
    // @ts-ignore
    [];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
