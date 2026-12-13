import { ref, computed, onMounted } from 'vue';
import { api } from '@/api/client';
import { useIntervalFn } from '@vueuse/core';
import { modelShortName as shortName } from '@/utils/model';
import { scoreClass } from '@/utils/score';
// Reactive state
const data = ref(null);
const loading = ref(false);
const error = ref(null);
const lastUpdated = ref(null);
async function refresh() {
    loading.value = true;
    error.value = null;
    try {
        const res = await api.abResults();
        data.value = res.data;
        lastUpdated.value = new Date().toLocaleTimeString();
    }
    catch {
        error.value = 'Failed to fetch benchmark results — is evaluation running?';
    }
    finally {
        loading.value = false;
    }
}
function latencyClass(ms) {
    if (ms < 3000)
        return 'green';
    if (ms < 8000)
        return 'yellow';
    return 'red';
}
function errorClass(rate) {
    if (rate === 0)
        return 'green';
    if (rate < 0.05)
        return 'yellow';
    return 'red';
}
const maxLatency = computed(() => Math.max(...(data.value?.models.map((m) => m.avg_latency_ms) ?? [1])));
function latencyBarWidth(ms) {
    return Math.round((ms / (maxLatency.value || 1)) * 100);
}
const MODEL_COLORS = ['#00e5ff', '#a78bfa', '#3fb950', '#f0883e'];
function modelColor(i) {
    return MODEL_COLORS[i % MODEL_COLORS.length];
}
const sortedModels = computed(() => {
    if (!data.value)
        return [];
    return [...data.value.models].sort((a, b) => {
        if (a.avg_eval_score !== null && b.avg_eval_score !== null)
            return b.avg_eval_score - a.avg_eval_score;
        return a.avg_latency_ms - b.avg_latency_ms;
    });
});
const winnerReason = computed(() => {
    if (!data.value?.winner || !sortedModels.value.length)
        return '';
    const winner = sortedModels.value.find((m) => m.model === data.value.winner);
    const second = sortedModels.value.find((m) => m.model !== data.value.winner);
    if (!winner || !second)
        return '';
    if (winner.avg_eval_score !== null && second.avg_eval_score !== null) {
        return `best eval score (${winner.avg_eval_score.toFixed(3)} vs ${second.avg_eval_score.toFixed(3)})`;
    }
    return `lowest latency (${winner.avg_latency_ms.toFixed(1)}ms)`;
});
onMounted(refresh);
useIntervalFn(refresh, 30000);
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
const __VLS_dotValueBindings = () => ({
    lastUpdated: {},
    loading: {},
    data: {},
    error: {},
});
const __VLS_template = () => {
    const { lastUpdated, loading, data, error } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['model-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['model-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['rank-badge']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "benchmark-view" },
    });
    /** @type {__VLS_StyleScopedClasses['benchmark-view']} */ ;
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
    if (loading.value && !data.value) {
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
    else if (data.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "benchmark-content" },
        });
        /** @type {__VLS_StyleScopedClasses['benchmark-content']} */ ;
        if (data.value.winner) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "winner-banner" },
            });
            /** @type {__VLS_StyleScopedClasses['winner-banner']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "winner-label" },
            });
            /** @type {__VLS_StyleScopedClasses['winner-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "winner-model" },
            });
            /** @type {__VLS_StyleScopedClasses['winner-model']} */ ;
            (__VLS_unwrap(shortName, {})[0](data.value.winner));
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "winner-reason" },
            });
            /** @type {__VLS_StyleScopedClasses['winner-reason']} */ ;
            (__VLS_unwrap(winnerReason, {})[0]);
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "no-winner-banner" },
            });
            /** @type {__VLS_StyleScopedClasses['no-winner-banner']} */ ;
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "model-grid" },
        });
        /** @type {__VLS_StyleScopedClasses['model-grid']} */ ;
        const __VLS_0 = __VLS_tryAsConstant((__VLS_unwrap(sortedModels, {})[0]));
        for (const [model, i] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (model.model),
                ...{ class: "model-card" },
                ...{ class: ({
                        'card-winner': data.value.winner === model.model,
                        'card-loser': data.value.winner && data.value.winner !== model.model,
                    }) },
            });
            /** @type {__VLS_StyleScopedClasses['model-card']} */ ;
            /** @type {__VLS_StyleScopedClasses['card-winner']} */ ;
            /** @type {__VLS_StyleScopedClasses['card-loser']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "card-header" },
            });
            /** @type {__VLS_StyleScopedClasses['card-header']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "card-name" },
                ...{ style: ({ color: modelColor(i) }) },
            });
            /** @type {__VLS_StyleScopedClasses['card-name']} */ ;
            (__VLS_unwrap(shortName, {})[0](model.model));
            if (data.value.winner === model.model) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "winner-badge" },
                });
                /** @type {__VLS_StyleScopedClasses['winner-badge']} */ ;
            }
            else if (i === 0 && !data.value.winner) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "rank-badge" },
                });
                /** @type {__VLS_StyleScopedClasses['rank-badge']} */ ;
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "rank-badge muted" },
                });
                /** @type {__VLS_StyleScopedClasses['rank-badge']} */ ;
                /** @type {__VLS_StyleScopedClasses['muted']} */ ;
                (i + 1);
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "card-stats" },
            });
            /** @type {__VLS_StyleScopedClasses['card-stats']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-value" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
            (model.sample_size);
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-value" },
                ...{ class: (latencyClass(model.avg_latency_ms)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
            (model.avg_latency_ms.toFixed(1));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-value" },
                ...{ class: (errorClass(model.error_rate)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
            ((model.error_rate * 100).toFixed(1));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-value" },
                ...{ class: (__VLS_unwrap(scoreClass, {})[0](model.avg_eval_score)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
            (model.avg_eval_score?.toFixed(3) ?? '—');
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat-value" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
            (model.avg_tokens ? model.avg_tokens.toFixed(0) : '—');
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "latency-bar-section" },
            });
            /** @type {__VLS_StyleScopedClasses['latency-bar-section']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "bar-label" },
            });
            /** @type {__VLS_StyleScopedClasses['bar-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "bar-track" },
            });
            /** @type {__VLS_StyleScopedClasses['bar-track']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div)({
                ...{ class: "bar-fill" },
                ...{ style: ({
                        width: latencyBarWidth(model.avg_latency_ms) + '%',
                        background: modelColor(i),
                    }) },
            });
            /** @type {__VLS_StyleScopedClasses['bar-fill']} */ ;
            // @ts-ignore
            [lastUpdated, lastUpdated, loading, loading, data, data, data, data, data, data, data, data, data, error, error, shortName, shortName, winnerReason, sortedModels, scoreClass,];
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "summary" },
        });
        /** @type {__VLS_StyleScopedClasses['summary']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "summary-label" },
        });
        /** @type {__VLS_StyleScopedClasses['summary-label']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "summary-value" },
        });
        /** @type {__VLS_StyleScopedClasses['summary-value']} */ ;
        (data.value.window);
    }
    // @ts-ignore
    [data,];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
