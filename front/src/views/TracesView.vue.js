import { ref, computed, onMounted } from 'vue';
import { api } from '@/api/client';
import { modelShortName as shortName } from '@/utils/model';
import { scoreClass } from '@/utils/score';
const BENCHMARK_MODELS = [
    'ollama/phi4-mini',
    'ollama/gemma3:4b',
    'ollama/mistral:7b',
    'ollama/qwen3:1.7b',
];
const PAGE_SIZE = 20;
const allTraces = ref([]);
const loading = ref(false);
const error = ref(null);
const modelFilter = ref('');
const judgeFilter = ref('');
const page = ref(0);
const selected = ref(null);
async function refresh() {
    loading.value = true;
    error.value = null;
    selected.value = null;
    page.value = 0;
    try {
        const res = await api.traces(200, modelFilter.value || undefined);
        allTraces.value = res.data.traces;
    }
    catch {
        error.value = 'Failed to fetch traces — is observability running?';
    }
    finally {
        loading.value = false;
    }
}
const filtered = computed(() => {
    if (!judgeFilter.value)
        return allTraces.value;
    return allTraces.value.filter((t) => t.judge_model === judgeFilter.value);
});
const totalPages = computed(() => Math.ceil(filtered.value.length / PAGE_SIZE));
const pageTraces = computed(() => filtered.value.slice(page.value * PAGE_SIZE, (page.value + 1) * PAGE_SIZE));
function prevPage() {
    if (page.value > 0)
        page.value--;
}
function nextPage() {
    if (page.value < totalPages.value - 1)
        page.value++;
}
function onModelFilterChange() {
    page.value = 0;
    refresh();
}
function onJudgeFilterChange() {
    page.value = 0;
}
function formatTime(ts) {
    return new Date(ts).toLocaleTimeString('fr-FR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
    });
}
const MODEL_TAG_CLASSES = ['tag-cyan', 'tag-purple', 'tag-green', 'tag-orange'];
function modelClass(model) {
    const idx = BENCHMARK_MODELS.indexOf(model);
    return MODEL_TAG_CLASSES[idx >= 0 ? idx : 0];
}
function latencyClass(ms) {
    if (ms < 3000)
        return 'green';
    if (ms < 8000)
        return 'yellow';
    return 'red';
}
function extractText(raw) {
    if (!raw)
        return '—';
    try {
        const userMatch = raw.match(/'role':\s*'user',\s*'content':\s*'([^']+)'/i) ||
            raw.match(/"role":\s*"user",\s*"content":\s*"([^"]+)"/i);
        if (userMatch)
            return userMatch?.[1] ?? '';
        const contentMatch = raw.match(/'content':\s*'([^']{3,120})'/i) || raw.match(/"content":\s*"([^"]{3,120})"/i);
        if (contentMatch)
            return contentMatch?.[1] ?? '';
    }
    catch { }
    return raw.slice(0, 120);
}
function extractOutput(raw) {
    if (!raw)
        return '—';
    try {
        const contentMatch = raw.match(/'content':\s*["']([^"']{3,200})/i) || raw.match(/"content":\s*["']([^"']{3,200})/i);
        if (contentMatch && contentMatch[1])
            return contentMatch[1].slice(0, 200);
    }
    catch { }
    return raw.slice(0, 200);
}
onMounted(refresh);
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
const __VLS_dotValueBindings = () => ({
    loading: {},
    allTraces: {},
    error: {},
    filtered: {},
    selected: {},
    page: {},
});
const __VLS_template = () => {
    const { loading, allTraces, error, filtered, selected, page } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['filter-select']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['table-head']} */ ;
    /** @type {__VLS_StyleScopedClasses['table-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['table-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['table-row']} */ ;
    /** @type {__VLS_StyleScopedClasses['col']} */ ;
    /** @type {__VLS_StyleScopedClasses['page-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['page-btn']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "traces-view" },
    });
    /** @type {__VLS_StyleScopedClasses['traces-view']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "page-header" },
    });
    /** @type {__VLS_StyleScopedClasses['page-header']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.h1, __VLS_intrinsics.h1)({
        ...{ class: "page-title" },
    });
    /** @type {__VLS_StyleScopedClasses['page-title']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "filters" },
    });
    /** @type {__VLS_StyleScopedClasses['filters']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
        ...{ onChange: (onModelFilterChange) },
        value: (__VLS_unwrap(modelFilter, {})[0]),
        ...{ class: "filter-select" },
    });
    /** @type {__VLS_StyleScopedClasses['filter-select']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
        value: "",
    });
    const __VLS_0 = __VLS_tryAsConstant((__VLS_unwrap(BENCHMARK_MODELS, {})[0]));
    for (const [m] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
            key: (m),
            value: (m),
        });
        (__VLS_unwrap(shortName, {})[0](m));
        // @ts-ignore
        [modelFilter, BENCHMARK_MODELS, shortName,];
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.select, __VLS_intrinsics.select)({
        ...{ onChange: (onJudgeFilterChange) },
        value: (__VLS_unwrap(judgeFilter, {})[0]),
        ...{ class: "filter-select" },
    });
    /** @type {__VLS_StyleScopedClasses['filter-select']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
        value: "",
    });
    const __VLS_1 = __VLS_tryAsConstant((__VLS_unwrap(BENCHMARK_MODELS, {})[0]));
    for (const [m] of __VLS_vFor(__VLS_nonNull(__VLS_1))) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.option, __VLS_intrinsics.option)({
            key: (m),
            value: (m),
        });
        (__VLS_unwrap(shortName, {})[0](m));
        // @ts-ignore
        [BENCHMARK_MODELS, shortName, judgeFilter,];
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (refresh) },
        ...{ class: "refresh-btn" },
        ...{ class: ({ spinning: loading.value }) },
    });
    /** @type {__VLS_StyleScopedClasses['refresh-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['spinning']} */ ;
    if (loading.value && !allTraces.value.length) {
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
    else if (allTraces.value.length) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "traces-content" },
        });
        /** @type {__VLS_StyleScopedClasses['traces-content']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "table-meta" },
        });
        /** @type {__VLS_StyleScopedClasses['table-meta']} */ ;
        (filtered.value.length);
        if (__VLS_unwrap(totalPages, {})[0] > 1) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            (page.value + 1);
            (__VLS_unwrap(totalPages, {})[0]);
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "traces-table" },
        });
        /** @type {__VLS_StyleScopedClasses['traces-table']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "table-head" },
        });
        /** @type {__VLS_StyleScopedClasses['table-head']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-time" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-time']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-model" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-model']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-judge" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-latency" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-latency']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-score" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-input" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-input']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "col col-output" },
        });
        /** @type {__VLS_StyleScopedClasses['col']} */ ;
        /** @type {__VLS_StyleScopedClasses['col-output']} */ ;
        const __VLS_2 = __VLS_tryAsConstant((__VLS_unwrap(pageTraces, {})[0]));
        for (const [trace] of __VLS_vFor(__VLS_nonNull(__VLS_2))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ onClick: (...[$event]) => {
                        void $event;
                        if (!!(loading.value && !allTraces.value.length))
                            throw 0;
                        if (!!(error.value))
                            throw 0;
                        if (!(allTraces.value.length))
                            throw 0;
                        return (selected.value = selected.value?.trace_id === trace.trace_id ? null : trace);
                        // @ts-ignore
                        [loading, loading, allTraces, allTraces, error, error, filtered, totalPages, totalPages, page, pageTraces, selected, selected,];
                    } },
                key: (trace.trace_id),
                ...{ class: "table-row" },
                ...{ class: ({ expanded: selected.value?.trace_id === trace.trace_id }) },
            });
            /** @type {__VLS_StyleScopedClasses['table-row']} */ ;
            /** @type {__VLS_StyleScopedClasses['expanded']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-time" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-time']} */ ;
            (formatTime(trace.timestamp));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-model" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-model']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "model-tag" },
                ...{ class: (modelClass(trace.model)) },
            });
            /** @type {__VLS_StyleScopedClasses['model-tag']} */ ;
            (__VLS_unwrap(shortName, {})[0](trace.model));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-judge" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-judge']} */ ;
            if (trace.judge_model) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "model-tag" },
                    ...{ class: (modelClass(trace.judge_model)) },
                });
                /** @type {__VLS_StyleScopedClasses['model-tag']} */ ;
                (__VLS_unwrap(shortName, {})[0](trace.judge_model));
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "no-score" },
                });
                /** @type {__VLS_StyleScopedClasses['no-score']} */ ;
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-latency" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-latency']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "latency-val" },
                ...{ class: (latencyClass(trace.latency_ms * 1000)) },
            });
            /** @type {__VLS_StyleScopedClasses['latency-val']} */ ;
            (trace.latency_ms.toFixed(2));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-score" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-score']} */ ;
            if (trace.eval_score !== null && trace.eval_score !== undefined) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "score-val" },
                    ...{ class: (__VLS_unwrap(scoreClass, {})[0](trace.eval_score)) },
                });
                /** @type {__VLS_StyleScopedClasses['score-val']} */ ;
                (trace.eval_score.toFixed(2));
            }
            else {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "no-score" },
                });
                /** @type {__VLS_StyleScopedClasses['no-score']} */ ;
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-input col-truncate" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-input']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-truncate']} */ ;
            (extractText(trace.input_preview));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "col col-output col-truncate" },
            });
            /** @type {__VLS_StyleScopedClasses['col']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-output']} */ ;
            /** @type {__VLS_StyleScopedClasses['col-truncate']} */ ;
            (extractOutput(trace.output_preview));
            if (selected.value?.trace_id === trace.trace_id) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-content" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-content']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-row" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-row']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-block" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-block']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-label" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-label']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-text" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-text']} */ ;
                (extractText(trace.input_preview));
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-block" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-block']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-label" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-label']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-text" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-text']} */ ;
                (extractOutput(trace.output_preview));
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    ...{ class: "expanded-meta" },
                });
                /** @type {__VLS_StyleScopedClasses['expanded-meta']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                (trace.trace_id);
                if (trace.judge_model) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                    (__VLS_unwrap(shortName, {})[0](trace.judge_model));
                }
                if (trace.eval_score !== null) {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                    (trace.eval_score?.toFixed(3));
                }
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                (trace.latency_ms.toFixed(2));
            }
            // @ts-ignore
            [shortName, shortName, shortName, selected, selected, scoreClass,];
        }
        if (__VLS_unwrap(totalPages, {})[0] > 1) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "pagination" },
            });
            /** @type {__VLS_StyleScopedClasses['pagination']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (prevPage) },
                ...{ class: "page-btn" },
                disabled: (page.value === 0),
            });
            /** @type {__VLS_StyleScopedClasses['page-btn']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "page-info" },
            });
            /** @type {__VLS_StyleScopedClasses['page-info']} */ ;
            (page.value + 1);
            (__VLS_unwrap(totalPages, {})[0]);
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (nextPage) },
                ...{ class: "page-btn" },
                disabled: (page.value === __VLS_unwrap(totalPages, {})[0] - 1),
            });
            /** @type {__VLS_StyleScopedClasses['page-btn']} */ ;
        }
    }
    // @ts-ignore
    [totalPages, totalPages, totalPages, page, page, page,];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
