import { ref, computed, onMounted } from 'vue';
import { use } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components';
import { api } from '@/api/client';
import { useIntervalFn } from '@vueuse/core';
import { modelShortName as shortName } from '@/utils/model';
use([CanvasRenderer, BarChart, GridComponent, TooltipComponent, LegendComponent]);
// Constants
const windows = ['1h', '6h', '24h', '7d'];
const MODEL_COLORS = ['#00e5ff', '#a78bfa', '#3fb950', '#f0883e'];
const COLORS = { axis: '#484f58', grid: '#21262d' };
// Reactive states
const data = ref(null);
const loading = ref(false);
const error = ref(null);
const window = ref('24h');
const lastUpdated = ref(null);
async function refresh() {
    loading.value = true;
    error.value = null;
    try {
        const res = await api.metrics(window.value);
        data.value = res.data;
        lastUpdated.value = new Date().toLocaleTimeString();
    }
    catch {
        error.value = 'Failed to fetch metrics — is observability running?';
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
const modelColor = (model) => {
    const idx = (data.value?.models ?? []).findIndex((m) => m.model === model);
    return MODEL_COLORS[idx % MODEL_COLORS.length] ?? '#00e5ff';
};
const latencyChartOption = computed(() => ({
    backgroundColor: 'transparent',
    tooltip: {
        trigger: 'axis',
        backgroundColor: '#161b22',
        borderColor: '#30363d',
        textStyle: { color: '#e6edf3', fontFamily: 'DM Mono', fontSize: 12 },
        formatter: (params) => params
            .map((p) => `<span style="color:${p.color}">●</span> ${p.seriesName}: ${p.value}ms`)
            .join('<br/>'),
    },
    legend: {
        data: data.value?.models.map((m) => shortName(m.model)) ?? [],
        textStyle: { color: '#7d8590', fontFamily: 'DM Mono', fontSize: 11 },
        bottom: 0,
    },
    grid: { top: 16, right: 16, bottom: 40, left: 60 },
    xAxis: {
        type: 'category',
        data: ['p50', 'p95', 'p99'],
        axisLine: { lineStyle: { color: COLORS.grid } },
        axisLabel: { color: COLORS.axis, fontFamily: 'DM Mono', fontSize: 11 },
    },
    yAxis: {
        type: 'value',
        name: 'ms',
        nameTextStyle: { color: COLORS.axis, fontSize: 10 },
        axisLine: { show: false },
        splitLine: { lineStyle: { color: COLORS.grid } },
        axisLabel: { color: COLORS.axis, fontFamily: 'DM Mono', fontSize: 11 },
    },
    series: data.value?.models.map((m) => ({
        name: shortName(m.model),
        type: 'bar',
        barMaxWidth: 40,
        data: [m.latency.p50_ms, m.latency.p95_ms, m.latency.p99_ms],
        itemStyle: { color: modelColor(m.model), borderRadius: [3, 3, 0, 0] },
    })) ?? [],
}));
const errorChartOption = computed(() => ({
    backgroundColor: 'transparent',
    tooltip: {
        trigger: 'axis',
        backgroundColor: '#161b22',
        borderColor: '#30363d',
        textStyle: { color: '#e6edf3', fontFamily: 'DM Mono', fontSize: 12 },
    },
    grid: { top: 16, right: 16, bottom: 40, left: 60 },
    xAxis: {
        type: 'category',
        data: data.value?.models.map((m) => shortName(m.model)) ?? [],
        axisLine: { lineStyle: { color: COLORS.grid } },
        axisLabel: { color: COLORS.axis, fontFamily: 'DM Mono', fontSize: 11 },
    },
    yAxis: {
        type: 'value',
        name: '%',
        nameTextStyle: { color: COLORS.axis, fontSize: 10 },
        axisLine: { show: false },
        splitLine: { lineStyle: { color: COLORS.grid } },
        axisLabel: {
            color: COLORS.axis,
            fontFamily: 'DM Mono',
            fontSize: 11,
            formatter: (v) => `${(v * 100).toFixed(0)}%`,
        },
    },
    series: [
        {
            type: 'bar',
            barMaxWidth: 60,
            data: data.value?.models.map((m) => ({
                value: m.error_rate,
                itemStyle: {
                    color: m.error_rate === 0 ? '#3fb950' : m.error_rate < 0.05 ? '#d29922' : '#f85149',
                    borderRadius: [3, 3, 0, 0],
                },
            })) ?? [],
        },
    ],
}));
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
const __VLS_dotValueBindings = () => ({
    window: {},
    lastUpdated: {},
    loading: {},
    data: {},
    error: {},
});
const __VLS_template = () => {
    const { window, lastUpdated, loading, data, error } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['window-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['window-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "metrics-view" },
    });
    /** @type {__VLS_StyleScopedClasses['metrics-view']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "page-header" },
    });
    /** @type {__VLS_StyleScopedClasses['page-header']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "header-left" },
    });
    /** @type {__VLS_StyleScopedClasses['header-left']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.h1, __VLS_intrinsics.h1)({
        ...{ class: "page-title" },
    });
    /** @type {__VLS_StyleScopedClasses['page-title']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "window-selector" },
    });
    /** @type {__VLS_StyleScopedClasses['window-selector']} */ ;
    const __VLS_0 = __VLS_tryAsConstant((__VLS_unwrap(windows, {})[0]));
    for (const [w] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
            ...{ onClick: (() => {
                    window.value = w;
                    refresh();
                }) },
            key: (w),
            ...{ class: "window-btn" },
            ...{ class: ({ active: window.value === w }) },
        });
        /** @type {__VLS_StyleScopedClasses['window-btn']} */ ;
        /** @type {__VLS_StyleScopedClasses['active']} */ ;
        (w);
        // @ts-ignore
        [windows, window, window,];
    }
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
        __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({});
    }
    else if (error.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "error-state" },
        });
        /** @type {__VLS_StyleScopedClasses['error-state']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({});
        (error.value);
    }
    else if (data.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "metrics-content" },
        });
        /** @type {__VLS_StyleScopedClasses['metrics-content']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "model-cards" },
        });
        /** @type {__VLS_StyleScopedClasses['model-cards']} */ ;
        const __VLS_1 = __VLS_tryAsConstant((data.value.models));
        for (const [model] of __VLS_vFor(__VLS_nonNull(__VLS_1))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (model.model),
                ...{ class: "model-card" },
            });
            /** @type {__VLS_StyleScopedClasses['model-card']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "card-header" },
            });
            /** @type {__VLS_StyleScopedClasses['card-header']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "model-name" },
            });
            /** @type {__VLS_StyleScopedClasses['model-name']} */ ;
            (__VLS_unwrap(shortName, {})[0](model.model));
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "request-count" },
            });
            /** @type {__VLS_StyleScopedClasses['request-count']} */ ;
            (model.request_count);
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "card-stats" },
            });
            /** @type {__VLS_StyleScopedClasses['card-stats']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-val" },
                ...{ class: (errorClass(model.error_rate)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
            ((model.error_rate * 100).toFixed(1));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-val" },
                ...{ class: (latencyClass(model.latency.p50_ms)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
            (model.latency.p50_ms);
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-val" },
                ...{ class: (latencyClass(model.latency.p95_ms)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
            (model.latency.p95_ms);
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "stat" },
            });
            /** @type {__VLS_StyleScopedClasses['stat']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-label" },
            });
            /** @type {__VLS_StyleScopedClasses['stat-label']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "stat-val" },
                ...{ class: (latencyClass(model.latency.p99_ms)) },
            });
            /** @type {__VLS_StyleScopedClasses['stat-val']} */ ;
            (model.latency.p99_ms);
            // @ts-ignore
            [lastUpdated, lastUpdated, loading, loading, data, data, data, error, error, shortName,];
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-section" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-section']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "section-title" },
        });
        /** @type {__VLS_StyleScopedClasses['section-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-container" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-container']} */ ;
        let __VLS_2;
        /** @ts-ignore @type { | typeof __VLS_components.vChart | typeof VChart | typeof __VLS_components['v-chart']} */
        vChart;
        // @ts-ignore
        const __VLS_3 = __VLS_asFunctionalComponent1(__VLS_2, new {}({
            // @ts-ignore
            option: (__VLS_unwrap(latencyChartOption, {})[0]),
            // @ts-ignore
            autoresize: true,
            // @ts-ignore
            ...{ class: "chart" },
        }));
        const __VLS_4 = __VLS_3({
            option: (__VLS_unwrap(latencyChartOption, {})[0]),
            autoresize: true,
            ...{ class: "chart" },
        }, ...__VLS_functionalComponentArgsRest(__VLS_3));
        /** @type {__VLS_StyleScopedClasses['chart']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-section" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-section']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "section-title" },
        });
        /** @type {__VLS_StyleScopedClasses['section-title']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "chart-container chart-container--sm" },
        });
        /** @type {__VLS_StyleScopedClasses['chart-container']} */ ;
        /** @type {__VLS_StyleScopedClasses['chart-container--sm']} */ ;
        let __VLS_7;
        /** @ts-ignore @type { | typeof __VLS_components.vChart | typeof VChart | typeof __VLS_components['v-chart']} */
        vChart;
        // @ts-ignore
        const __VLS_8 = __VLS_asFunctionalComponent1(__VLS_7, new {}({
            // @ts-ignore
            option: (__VLS_unwrap(errorChartOption, {})[0]),
            // @ts-ignore
            autoresize: true,
            // @ts-ignore
            ...{ class: "chart" },
        }));
        const __VLS_9 = __VLS_8({
            option: (__VLS_unwrap(errorChartOption, {})[0]),
            autoresize: true,
            ...{ class: "chart" },
        }, ...__VLS_functionalComponentArgsRest(__VLS_8));
        /** @type {__VLS_StyleScopedClasses['chart']} */ ;
    }
    // @ts-ignore
    [latencyChartOption, errorChartOption,];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
