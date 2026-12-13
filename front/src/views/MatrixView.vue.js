import { ref, computed, onMounted } from 'vue';
import { api } from '@/api/client';
import { useJudgeStore } from '@/stores/judge';
import { useIntervalFn } from '@vueuse/core';
import { modelShortName as shortName } from '@/utils/model';
import { scoreClass } from '@/utils/score';
// Stores
const judgeStore = useJudgeStore();
// Constants
const SPARK_COLORS = ['#00e5ff', '#a78bfa'];
// Reactive state
const matrix = ref(null);
const loading = ref(false);
const error = ref(null);
const lastUpdated = ref(null);
// Lifecycle
const lifecycleStatus = ref([]);
const drawerModel = ref(null);
const drawerHistory = ref([]);
const drawerLoading = ref(false);
const sasRunning = ref(false);
const sasResult = ref(null);
const lmsysRunning = ref(false);
const lmsysResult = ref(null);
const lmsysError = ref(null);
const ZONE_LABEL = {
    test: 'TEST',
    validation: 'VALIDATION',
    production: 'PROD',
    quarantine: 'QUARANTINE',
};
function zoneClass(zone) {
    return `zone-${zone}`;
}
function modelZone(model) {
    return lifecycleStatus.value.find((s) => s.model === model)?.zone ?? 'test';
}
async function loadLifecycle() {
    try {
        const res = await api.lifecycleStatus();
        lifecycleStatus.value = res.data;
    }
    catch {
        // lifecycle endpoint optional — silently ignore if DB not migrated yet
    }
}
async function openDrawer(model) {
    drawerModel.value = model;
    drawerLoading.value = true;
    sasResult.value = null;
    try {
        const res = await api.lifecycleHistory(model);
        drawerHistory.value = res.data.transitions;
    }
    finally {
        drawerLoading.value = false;
    }
}
function closeDrawer() {
    drawerModel.value = null;
    drawerHistory.value = [];
    sasResult.value = null;
    lmsysResult.value = null;
    lmsysError.value = null;
}
async function validate(model) {
    await api.lifecycleValidate(model, 'Human validation via Matrix UI');
    await loadLifecycle();
    await openDrawer(model);
}
async function quarantine(model) {
    await api.lifecycleQuarantine(model, 'Manual quarantine via Matrix UI');
    await loadLifecycle();
    await openDrawer(model);
}
async function runSas(model) {
    sasRunning.value = true;
    lmsysResult.value = null;
    lmsysError.value = null;
    try {
        const res = await api.lifecycleSas(model);
        sasResult.value = res.data;
        await loadLifecycle();
        await openDrawer(model);
    }
    finally {
        sasRunning.value = false;
    }
}
async function runLmsysSas(model) {
    lmsysRunning.value = true;
    sasResult.value = null;
    lmsysError.value = null;
    try {
        const res = await api.lifecycleSasLmsys(model);
        lmsysResult.value = res.data;
        await loadLifecycle();
        await openDrawer(model);
    }
    catch (e) {
        // 409: the model is the global judge and no other judge is available (#36)
        const detail = e.response?.data?.detail;
        lmsysError.value = detail ?? 'LMSYS SAS failed';
    }
    finally {
        lmsysRunning.value = false;
    }
}
const models = computed(() => {
    if (!matrix.value)
        return [];
    const first = Object.values(matrix.value)[0];
    if (!first)
        return [];
    return Object.keys(first.models);
});
async function refresh() {
    loading.value = true;
    error.value = null;
    try {
        if (!judgeStore.config)
            await judgeStore.fetchConfig();
        const res = await api.getMatrix();
        matrix.value = res.data;
        lastUpdated.value = new Date().toLocaleTimeString();
    }
    catch {
        error.value = 'Failed to fetch matrix — is evaluation running?';
    }
    finally {
        loading.value = false;
    }
}
const gridStyle = computed(() => ({
    gridTemplateColumns: `180px repeat(${models.value.length}, 1fr)`,
}));
function cellClass(cell) {
    if (!cell || cell.avg_score === null)
        return 'cell-empty';
    if (cell.avg_score >= 0.7)
        return 'cell-good';
    if (cell.avg_score >= 0.4)
        return 'cell-medium';
    return 'cell-bad';
}
function trendIcon(trend) {
    if (trend === 'up')
        return '↑';
    if (trend === 'down')
        return '↓';
    if (trend === 'stable')
        return '→';
    return '';
}
function sparklinePoints(scores) {
    if (!scores.length)
        return '';
    const w = 60, h = 20, pad = 2;
    const min = Math.min(...scores);
    const max = Math.max(...scores);
    const range = max - min || 1;
    return scores
        .map((s, i) => {
        const x = pad + (i / (scores.length - 1 || 1)) * (w - pad * 2);
        const y = h - pad - ((s - min) / range) * (h - pad * 2);
        return `${x},${y}`;
    })
        .join(' ');
}
function sparklineColor(modelIndex) {
    return SPARK_COLORS[modelIndex] ?? '#7d8590';
}
const matrixWithWinner = computed(() => {
    if (!matrix.value)
        return {};
    const result = {};
    for (const [id, data] of Object.entries(matrix.value)) {
        let winner = null;
        let winnerScore = null;
        let winnerIndex = -1;
        models.value.forEach((model, i) => {
            const cell = data.models[model];
            if (cell?.avg_score !== null && cell?.avg_score !== undefined) {
                if (winnerScore === null || cell.avg_score > winnerScore) {
                    winner = model;
                    winnerScore = cell.avg_score;
                    winnerIndex = i;
                }
            }
        });
        result[id] = { ...data, winner, winnerScore, winnerIndex };
    }
    return result;
});
onMounted(() => {
    refresh();
    loadLifecycle();
});
useIntervalFn(refresh, 60000);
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
const __VLS_dotValueBindings = () => ({
    lastUpdated: {},
    loading: {},
    matrix: {},
    error: {},
    ZONE_LABEL: {},
    drawerModel: {},
    sasResult: {},
    lmsysError: {},
    lmsysResult: {},
    sasRunning: {},
    lmsysRunning: {},
    drawerLoading: {},
    drawerHistory: {},
});
const __VLS_template = () => {
    const { lastUpdated, loading, matrix, error, ZONE_LABEL, drawerModel, sasResult, lmsysError, lmsysResult, sasRunning, lmsysRunning, drawerLoading, drawerHistory } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['legend-dot']} */ ;
    /** @type {__VLS_StyleScopedClasses['legend-dot']} */ ;
    /** @type {__VLS_StyleScopedClasses['legend-dot']} */ ;
    /** @type {__VLS_StyleScopedClasses['legend-dot']} */ ;
    /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
    /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
    /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
    /** @type {__VLS_StyleScopedClasses['matrix-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['matrix-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['cell']} */ ;
    /** @type {__VLS_StyleScopedClasses['cell-tooltip']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-trend']} */ ;
    /** @type {__VLS_StyleScopedClasses['up']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-trend']} */ ;
    /** @type {__VLS_StyleScopedClasses['down']} */ ;
    /** @type {__VLS_StyleScopedClasses['tooltip-trend']} */ ;
    /** @type {__VLS_StyleScopedClasses['stable']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-pill']} */ ;
    /** @type {__VLS_StyleScopedClasses['green']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-pill']} */ ;
    /** @type {__VLS_StyleScopedClasses['yellow']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-pill']} */ ;
    /** @type {__VLS_StyleScopedClasses['red']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-num']} */ ;
    /** @type {__VLS_StyleScopedClasses['green']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-num']} */ ;
    /** @type {__VLS_StyleScopedClasses['yellow']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-num']} */ ;
    /** @type {__VLS_StyleScopedClasses['red']} */ ;
    /** @type {__VLS_StyleScopedClasses['reco-model']} */ ;
    /** @type {__VLS_StyleScopedClasses['reco-model']} */ ;
    /** @type {__VLS_StyleScopedClasses['reco-model']} */ ;
    /** @type {__VLS_StyleScopedClasses['reco-model']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-close']} */ ;
    /** @type {__VLS_StyleScopedClasses['action-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['breakdown-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['green']} */ ;
    /** @type {__VLS_StyleScopedClasses['breakdown-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['yellow']} */ ;
    /** @type {__VLS_StyleScopedClasses['breakdown-score']} */ ;
    /** @type {__VLS_StyleScopedClasses['red']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-enter-active']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-leave-active']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-enter-from']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer-leave-to']} */ ;
    /** @type {__VLS_StyleScopedClasses['drawer']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "matrix-view" },
    });
    /** @type {__VLS_StyleScopedClasses['matrix-view']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "page-header" },
    });
    /** @type {__VLS_StyleScopedClasses['page-header']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.h1, __VLS_intrinsics.h1)({
        ...{ class: "page-title" },
    });
    /** @type {__VLS_StyleScopedClasses['page-title']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "header-right" },
    });
    /** @type {__VLS_StyleScopedClasses['header-right']} */ ;
    if (lastUpdated.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "last-updated" },
        });
        /** @type {__VLS_StyleScopedClasses['last-updated']} */ ;
        (lastUpdated.value);
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (refresh) },
        ...{ class: "refresh-btn" },
        ...{ class: ({ spinning: loading.value }) },
    });
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['spinning']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({
        ...{ class: "page-desc" },
    });
    /** @type {__VLS_StyleScopedClasses['page-desc']} */ ;
    if (loading.value && !matrix.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "loading-state" },
        });
        /** @type {__VLS_StyleScopedClasses['loading-state']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "loading-dots" },
        });
        /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
    }
    else if (error.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "error-state" },
        });
        /** @type {__VLS_StyleScopedClasses['error-state']} */ ;
        (error.value);
    }
    else if (matrix.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "matrix-content" },
        });
        /** @type {__VLS_StyleScopedClasses['matrix-content']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "legend" },
        });
        /** @type {__VLS_StyleScopedClasses['legend']} */ ;
        const __VLS_0 = __VLS_tryAsConstant((__VLS_unwrap(models, {})[0]));
        for (const [model, i] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "legend-item" },
                key: (model),
            });
            /** @type {__VLS_StyleScopedClasses['legend-item']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                ...{ class: "legend-dot" },
                ...{ class: (`color-${i}`) },
            });
            /** @type {__VLS_StyleScopedClasses['legend-dot']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            (__VLS_unwrap(shortName, {})[0](model));
            // @ts-ignore
            [lastUpdated, lastUpdated, loading, loading, matrix, matrix, error, error, models, shortName,];
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
            ...{ class: "legend-sep" },
        });
        /** @type {__VLS_StyleScopedClasses['legend-sep']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "legend-item" },
        });
        /** @type {__VLS_StyleScopedClasses['legend-item']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "trend-icon up" },
        });
        /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
        /** @type {__VLS_StyleScopedClasses['up']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "legend-item" },
        });
        /** @type {__VLS_StyleScopedClasses['legend-item']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "trend-icon down" },
        });
        /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
        /** @type {__VLS_StyleScopedClasses['down']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "legend-item" },
        });
        /** @type {__VLS_StyleScopedClasses['legend-item']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "trend-icon stable" },
        });
        /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
        /** @type {__VLS_StyleScopedClasses['stable']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "matrix-table" },
        });
        /** @type {__VLS_StyleScopedClasses['matrix-table']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "matrix-header" },
            ...{ style: (__VLS_unwrap(gridStyle, {})[0]) },
        });
        /** @type {__VLS_StyleScopedClasses['matrix-header']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "cell cell-label" },
        });
        /** @type {__VLS_StyleScopedClasses['cell']} */ ;
        /** @type {__VLS_StyleScopedClasses['cell-label']} */ ;
        const __VLS_1 = __VLS_tryAsConstant((__VLS_unwrap(models, {})[0]));
        for (const [model] of __VLS_vFor(__VLS_nonNull(__VLS_1))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ onClick: (...[$event]) => {
                        void $event;
                        if (!!(loading.value && !matrix.value))
                            throw 0;
                        if (!!(error.value))
                            throw 0;
                        if (!(matrix.value))
                            throw 0;
                        return (openDrawer(model));
                        // @ts-ignore
                        [models, gridStyle,];
                    } },
                ...{ class: "cell cell-model" },
                key: (model),
                ...{ style: {} },
            });
            /** @type {__VLS_StyleScopedClasses['cell']} */ ;
            /** @type {__VLS_StyleScopedClasses['cell-model']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            (__VLS_unwrap(shortName, {})[0](model));
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "zone-badge" },
                ...{ class: (zoneClass(modelZone(model))) },
            });
            /** @type {__VLS_StyleScopedClasses['zone-badge']} */ ;
            (ZONE_LABEL.value[modelZone(model)]);
            // @ts-ignore
            [shortName, ZONE_LABEL,];
        }
        const __VLS_2 = __VLS_tryAsConstant((matrix.value));
        for (const [data, useCaseId] of __VLS_vFor(__VLS_nonNull(__VLS_2))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (useCaseId),
                ...{ class: "matrix-row" },
                ...{ style: (__VLS_unwrap(gridStyle, {})[0]) },
            });
            /** @type {__VLS_StyleScopedClasses['matrix-row']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "cell cell-label" },
            });
            /** @type {__VLS_StyleScopedClasses['cell']} */ ;
            /** @type {__VLS_StyleScopedClasses['cell-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "uc-label" },
            });
            /** @type {__VLS_StyleScopedClasses['uc-label']} */ ;
            (data.label);
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "uc-id" },
            });
            /** @type {__VLS_StyleScopedClasses['uc-id']} */ ;
            (useCaseId);
            const __VLS_3 = __VLS_tryAsConstant((__VLS_unwrap(models, {})[0]));
            for (const [model, i] of __VLS_vFor(__VLS_nonNull(__VLS_3))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "cell cell-score" },
                    key: (model),
                    ...{ class: (cellClass(data.models[model])) },
                });
                /** @type {__VLS_StyleScopedClasses['cell']} */ ;
                /** @type {__VLS_StyleScopedClasses['cell-score']} */ ;
                if (data.models[model]?.avg_score !== null &&
                    data.models[model]?.avg_score !== undefined) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "score-main" },
                    });
                    /** @type {__VLS_StyleScopedClasses['score-main']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "score-num" },
                        ...{ class: (__VLS_unwrap(scoreClass, {})[0](data.models[model].avg_score)) },
                    });
                    /** @type {__VLS_StyleScopedClasses['score-num']} */ ;
                    (data.models[model].avg_score.toFixed(2));
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "trend-icon" },
                        ...{ class: (data.models[model].trend ?? '') },
                    });
                    /** @type {__VLS_StyleScopedClasses['trend-icon']} */ ;
                    (trendIcon(data.models[model].trend));
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "score-sub" },
                    });
                    /** @type {__VLS_StyleScopedClasses['score-sub']} */ ;
                    (data.models[model].sample_size);
                    __VLS_asFunctionalElement1(__VLS_intrinsics.svg, __VLS_intrinsics.svg)({
                        ...{ class: "sparkline" },
                        viewBox: "0 0 60 20",
                        preserveAspectRatio: "none",
                    });
                    /** @type {__VLS_StyleScopedClasses['sparkline']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.polyline)({
                        points: (sparklinePoints(data.models[model].scores)),
                        fill: "none",
                        stroke: (sparklineColor(i)),
                        'stroke-width': "1.5",
                        'stroke-linecap': "round",
                        'stroke-linejoin': "round",
                    });
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "cell-tooltip" },
                    });
                    /** @type {__VLS_StyleScopedClasses['cell-tooltip']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "tooltip-header" },
                    });
                    /** @type {__VLS_StyleScopedClasses['tooltip-header']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: (['tooltip-score', __VLS_unwrap(scoreClass, {})[0](data.models[model].avg_score)]) },
                    });
                    /** @type {__VLS_StyleScopedClasses['tooltip-score']} */ ;
                    (data.models[model].avg_score.toFixed(3));
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "tooltip-trend" },
                        ...{ class: (data.models[model].trend ?? '') },
                    });
                    /** @type {__VLS_StyleScopedClasses['tooltip-trend']} */ ;
                    (trendIcon(data.models[model].trend));
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "tooltip-meta" },
                    });
                    /** @type {__VLS_StyleScopedClasses['tooltip-meta']} */ ;
                    (data.models[model].sample_size);
                    (__VLS_unwrap(shortName, {})[0](model));
                    if (data.models[model].scores.length) {
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "tooltip-scores" },
                        });
                        /** @type {__VLS_StyleScopedClasses['tooltip-scores']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                            ...{ class: "tooltip-scores-label" },
                        });
                        /** @type {__VLS_StyleScopedClasses['tooltip-scores-label']} */ ;
                        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                            ...{ class: "tooltip-score-pills" },
                        });
                        /** @type {__VLS_StyleScopedClasses['tooltip-score-pills']} */ ;
                        const __VLS_4 = __VLS_tryAsConstant((data.models[model].scores.slice(-5)));
                        for (const [s, idx] of __VLS_vFor(__VLS_nonNull(__VLS_4))) {
                            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                                key: (idx),
                                ...{ class: "score-pill" },
                                ...{ class: (__VLS_unwrap(scoreClass, {})[0](s)) },
                            });
                            /** @type {__VLS_StyleScopedClasses['score-pill']} */ ;
                            (s.toFixed(2));
                            // @ts-ignore
                            [matrix, models, shortName, gridStyle, scoreClass, scoreClass, scoreClass,];
                        }
                    }
                }
                else {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "no-data" },
                    });
                    /** @type {__VLS_StyleScopedClasses['no-data']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "no-data-sub" },
                    });
                    /** @type {__VLS_StyleScopedClasses['no-data-sub']} */ ;
                }
                // @ts-ignore
                [];
            }
            // @ts-ignore
            [];
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "recommendations" },
        });
        /** @type {__VLS_StyleScopedClasses['recommendations']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "section-title" },
        });
        /** @type {__VLS_StyleScopedClasses['section-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "reco-grid" },
        });
        /** @type {__VLS_StyleScopedClasses['reco-grid']} */ ;
        const __VLS_5 = __VLS_tryAsConstant((__VLS_unwrap(matrixWithWinner, {})[0]));
        for (const [data, useCaseId] of __VLS_vFor(__VLS_nonNull(__VLS_5))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (useCaseId),
                ...{ class: "reco-card" },
            });
            /** @type {__VLS_StyleScopedClasses['reco-card']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "reco-usecase" },
            });
            /** @type {__VLS_StyleScopedClasses['reco-usecase']} */ ;
            (data.label);
            if (data.winner) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "reco-winner" },
                });
                /** @type {__VLS_StyleScopedClasses['reco-winner']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "reco-arrow" },
                });
                /** @type {__VLS_StyleScopedClasses['reco-arrow']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "reco-model" },
                    ...{ class: ('model-color-' + data.winnerIndex) },
                });
                /** @type {__VLS_StyleScopedClasses['reco-model']} */ ;
                (__VLS_unwrap(shortName, {})[0](data.winner));
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "reco-score" },
                });
                /** @type {__VLS_StyleScopedClasses['reco-score']} */ ;
                (data.winnerScore?.toFixed(2));
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "reco-nodata" },
                });
                /** @type {__VLS_StyleScopedClasses['reco-nodata']} */ ;
            }
            // @ts-ignore
            [shortName, matrixWithWinner,];
        }
    }
    let __VLS_6;
    /** @ts-ignore @type { | typeof __VLS_components.Transition | typeof __VLS_components.Transition} */
    Transition;
    // @ts-ignore
    const __VLS_7 = __VLS_asFunctionalComponent1(__VLS_6, new {}({
        // @ts-ignore
        name: "drawer",
    }));
    const __VLS_8 = __VLS_7({
        name: "drawer",
    }, ...__VLS_functionalComponentArgsRest(__VLS_7));
    var __VLS_9;
    const { default: __VLS_11 } = __VLS_nonNull(__VLS_9.slots);
    if (drawerModel.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ onClick: (closeDrawer) },
            ...{ class: "drawer-overlay" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-overlay']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "drawer" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "drawer-header" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-header']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "drawer-title" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "drawer-model" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-model']} */ ;
        (__VLS_unwrap(shortName, {})[0](drawerModel.value));
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "zone-badge" },
            ...{ class: (zoneClass(modelZone(drawerModel.value))) },
        });
        /** @type {__VLS_StyleScopedClasses['zone-badge']} */ ;
        (ZONE_LABEL.value[modelZone(drawerModel.value)]);
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (closeDrawer) },
            ...{ class: "drawer-close" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-close']} */ ;
        if (sasResult.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-result" },
                ...{ class: (`sas-${sasResult.value.decision}`) },
            });
            /** @type {__VLS_StyleScopedClasses['sas-result']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-decision" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-decision']} */ ;
            (sasResult.value.decision === 'promote'
                ? '↑ Promoted'
                : sasResult.value.decision === 'quarantine'
                    ? '⚠ Quarantined'
                    : '— No data');
            if (sasResult.value.avg_score !== null) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sas-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
                (sasResult.value.avg_score.toFixed(3));
                (sasResult.value.threshold);
                (sasResult.value.sample_size);
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sas-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
            }
        }
        if (lmsysError.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-result sas-no_data" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-result']} */ ;
            /** @type {__VLS_StyleScopedClasses['sas-no_data']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-decision" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-decision']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-meta" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
            (lmsysError.value);
        }
        if (lmsysResult.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-result" },
                ...{ class: (`sas-${lmsysResult.value.decision}`) },
            });
            /** @type {__VLS_StyleScopedClasses['sas-result']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-decision" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-decision']} */ ;
            (lmsysResult.value.decision === 'promote'
                ? '↑ Promoted'
                : lmsysResult.value.decision === 'quarantine'
                    ? '⚠ Quarantined'
                    : '— No data');
            if (lmsysResult.value.avg_score !== null) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sas-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
                (lmsysResult.value.avg_score.toFixed(3));
                (lmsysResult.value.prompts_tested);
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "sas-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "sas-meta" },
            });
            /** @type {__VLS_StyleScopedClasses['sas-meta']} */ ;
            (lmsysResult.value.judge_model);
            if (lmsysResult.value.judge_substitution) {
                (lmsysResult.value.judge_substitution.requested_judge);
            }
            if (Object.keys(lmsysResult.value.criteria_breakdown).length) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "lmsys-breakdown" },
                });
                /** @type {__VLS_StyleScopedClasses['lmsys-breakdown']} */ ;
                const __VLS_12 = __VLS_tryAsConstant((lmsysResult.value.criteria_breakdown));
                for (const [score, cid] of __VLS_vFor(__VLS_nonNull(__VLS_12))) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        key: (cid),
                        ...{ class: "breakdown-row" },
                    });
                    /** @type {__VLS_StyleScopedClasses['breakdown-row']} */ ;
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "breakdown-cid" },
                    });
                    /** @type {__VLS_StyleScopedClasses['breakdown-cid']} */ ;
                    (String(cid).replace('_', ' '));
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "breakdown-score" },
                        ...{ class: (__VLS_unwrap(scoreClass, {})[0](score)) },
                    });
                    /** @type {__VLS_StyleScopedClasses['breakdown-score']} */ ;
                    (score.toFixed(2));
                    // @ts-ignore
                    [shortName, ZONE_LABEL, scoreClass, drawerModel, drawerModel, drawerModel, drawerModel, sasResult, sasResult, sasResult, sasResult, sasResult, sasResult, sasResult, sasResult, lmsysError, lmsysError, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult, lmsysResult,];
                }
            }
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "drawer-actions" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-actions']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(drawerModel.value))
                        throw 0;
                    return (validate(drawerModel.value));
                    // @ts-ignore
                    [drawerModel,];
                } },
            ...{ class: "action-btn btn-validate" },
        });
        /** @type {__VLS_StyleScopedClasses['action-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['btn-validate']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(drawerModel.value))
                        throw 0;
                    return (quarantine(drawerModel.value));
                    // @ts-ignore
                    [drawerModel,];
                } },
            ...{ class: "action-btn btn-quarantine" },
        });
        /** @type {__VLS_StyleScopedClasses['action-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['btn-quarantine']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(drawerModel.value))
                        throw 0;
                    return (runSas(drawerModel.value));
                    // @ts-ignore
                    [drawerModel,];
                } },
            ...{ class: "action-btn btn-sas" },
            disabled: (sasRunning.value || lmsysRunning.value),
        });
        /** @type {__VLS_StyleScopedClasses['action-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['btn-sas']} */ ;
        (sasRunning.value ? 'Running…' : '▶ SAS');
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (...[$event]) => {
                    void $event;
                    if (!(drawerModel.value))
                        throw 0;
                    return (runLmsysSas(drawerModel.value));
                    // @ts-ignore
                    [drawerModel, sasRunning, sasRunning, lmsysRunning,];
                } },
            ...{ class: "action-btn btn-lmsys" },
            disabled: (sasRunning.value || lmsysRunning.value),
        });
        /** @type {__VLS_StyleScopedClasses['action-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['btn-lmsys']} */ ;
        (lmsysRunning.value ? 'Running…' : '▶ LMSYS');
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "drawer-section-title" },
        });
        /** @type {__VLS_StyleScopedClasses['drawer-section-title']} */ ;
        if (drawerLoading.value) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "drawer-loading" },
            });
            /** @type {__VLS_StyleScopedClasses['drawer-loading']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "loading-dots" },
            });
            /** @type {__VLS_StyleScopedClasses['loading-dots']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        }
        else if (!drawerHistory.value.length) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "drawer-empty" },
            });
            /** @type {__VLS_StyleScopedClasses['drawer-empty']} */ ;
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "timeline" },
            });
            /** @type {__VLS_StyleScopedClasses['timeline']} */ ;
            const __VLS_13 = __VLS_tryAsConstant((drawerHistory.value));
            for (const [t] of __VLS_vFor(__VLS_nonNull(__VLS_13))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    key: (t.id),
                    ...{ class: "timeline-item" },
                });
                /** @type {__VLS_StyleScopedClasses['timeline-item']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "zone-badge" },
                    ...{ class: (zoneClass(t.zone)) },
                });
                /** @type {__VLS_StyleScopedClasses['zone-badge']} */ ;
                (ZONE_LABEL.value[t.zone]);
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "timeline-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['timeline-meta']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "tl-operator" },
                });
                /** @type {__VLS_StyleScopedClasses['tl-operator']} */ ;
                (t.operator);
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "tl-date" },
                });
                /** @type {__VLS_StyleScopedClasses['tl-date']} */ ;
                (new Date(t.created_at).toLocaleString());
                if (t.score !== null) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                        ...{ class: "tl-score" },
                    });
                    /** @type {__VLS_StyleScopedClasses['tl-score']} */ ;
                    (t.score.toFixed(3));
                }
                if (t.note) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                        ...{ class: "tl-note" },
                    });
                    /** @type {__VLS_StyleScopedClasses['tl-note']} */ ;
                    (t.note);
                }
                // @ts-ignore
                [ZONE_LABEL, sasRunning, lmsysRunning, lmsysRunning, drawerLoading, drawerHistory, drawerHistory,];
            }
        }
    }
    // @ts-ignore
    [];
    // @ts-ignore
    [];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
