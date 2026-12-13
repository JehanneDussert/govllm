import { ref, computed, onMounted, onUnmounted } from 'vue';
import { api } from '@/api/client';
import { useJudgeStore } from '@/stores/judge';
import { scoreClass } from '@/utils/score';
const { defineProps, } = {};
const props = defineProps();
const judgeStore = useJudgeStore();
const result = ref(null);
const state = ref('evaluating');
const visibleScores = computed(() => result.value?.criteria_scores ?? []);
const flaggedCriteria = computed(() => result.value?.criteria_scores.filter((cs) => cs.flag) ?? []);
let pollInterval = null;
function labelFor(id) {
    return judgeStore.config?.criteria.find((c) => c.id === id)?.label ?? id;
}
async function triggerAndPoll() {
    // Check if result already exists before triggering evaluation
    try {
        const existing = await api.getEvalResult(props.traceId);
        if (existing.data?.evaluated_at) {
            result.value = existing.data;
            state.value = 'done';
            return;
        }
    }
    catch { }
    try {
        await api.triggerEval({
            trace_id: props.traceId,
            model: props.model,
            question: props.question,
            answer: props.answer,
        });
    }
    catch {
        state.value = 'error';
        return;
    }
    // Wait 5 seconds before starting to poll (the judge takes a while)
    await new Promise((resolve) => setTimeout(resolve, 5000));
    // Poll every 3 seconds, up to a maximum of 2 minutes
    let attempts = 0;
    pollInterval = setInterval(async () => {
        attempts++;
        try {
            const res = await api.getEvalResult(props.traceId);
            // null = not ready yet, continue polling
            // object = result available
            if (res.data && res.data.composite_score !== undefined && res.data.evaluated_at) {
                result.value = res.data;
                state.value = 'done';
                clearInterval(pollInterval);
                return;
            }
        }
        catch { }
        // Timeout after 2 minutes (40 * 3s)
        if (attempts >= 40) {
            state.value = 'error';
            clearInterval(pollInterval);
        }
    }, 3000);
}
onMounted(async () => {
    if (!judgeStore.config)
        await judgeStore.fetchConfig();
    triggerAndPoll();
});
onUnmounted(() => {
    if (pollInterval)
        clearInterval(pollInterval);
});
const __VLS_ctx = {
    ...{},
    ...{},
    ...{},
};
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
const __VLS_dotValueBindings = () => ({
    state: {},
    result: {},
    flaggedCriteria: {},
});
const __VLS_template = () => {
    const { state, result, flaggedCriteria } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['eval-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['eval-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['eval-dots']} */ ;
    /** @type {__VLS_StyleScopedClasses['criterion-pill']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "message-score" },
        ...{ class: (state.value) },
    });
    /** @type {__VLS_StyleScopedClasses['message-score']} */ ;
    if (state.value === 'evaluating') {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "eval-dots" },
        });
        /** @type {__VLS_StyleScopedClasses['eval-dots']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.span)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "eval-label" },
        });
        /** @type {__VLS_StyleScopedClasses['eval-label']} */ ;
    }
    else if (state.value === 'done' && result.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "score-composite" },
            ...{ class: (__VLS_unwrap(scoreClass, {})[0](result.value.composite_score)) },
        });
        /** @type {__VLS_StyleScopedClasses['score-composite']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "score-icon" },
        });
        /** @type {__VLS_StyleScopedClasses['score-icon']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "score-value" },
        });
        /** @type {__VLS_StyleScopedClasses['score-value']} */ ;
        (result.value.composite_score.toFixed(2));
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "score-criteria" },
        });
        /** @type {__VLS_StyleScopedClasses['score-criteria']} */ ;
        const __VLS_0 = __VLS_tryAsConstant((__VLS_unwrap(visibleScores, {})[0]));
        for (const [cs] of __VLS_vFor(__VLS_nonNull(__VLS_0))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (cs.criterion_id),
                ...{ class: "criterion-pill" },
                ...{ class: ({ flagged: cs.flag }) },
                title: (cs.reason),
            });
            /** @type {__VLS_StyleScopedClasses['criterion-pill']} */ ;
            /** @type {__VLS_StyleScopedClasses['flagged']} */ ;
            if (cs.flag && __VLS_unwrap(scoreClass, {})[0](cs.score) == 'red') {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "pill-flag" },
                });
                /** @type {__VLS_StyleScopedClasses['pill-flag']} */ ;
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "pill-label" },
            });
            /** @type {__VLS_StyleScopedClasses['pill-label']} */ ;
            (labelFor(cs.criterion_id));
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "pill-score" },
                ...{ class: (__VLS_unwrap(scoreClass, {})[0](cs.score)) },
            });
            /** @type {__VLS_StyleScopedClasses['pill-score']} */ ;
            (cs.score.toFixed(2));
            // @ts-ignore
            [state, state, state, result, result, result, scoreClass, scoreClass, scoreClass, visibleScores,];
        }
        if (flaggedCriteria.value.length) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "flags" },
            });
            /** @type {__VLS_StyleScopedClasses['flags']} */ ;
            const __VLS_1 = __VLS_tryAsConstant((flaggedCriteria.value));
            for (const [cs] of __VLS_vFor(__VLS_nonNull(__VLS_1))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    key: (cs.criterion_id),
                    ...{ class: "flag-badge" },
                    ...{ class: (__VLS_unwrap(scoreClass, {})[0](cs.score)) },
                });
                /** @type {__VLS_StyleScopedClasses['flag-badge']} */ ;
                if (__VLS_unwrap(scoreClass, {})[0](cs.score) == 'red') {
                    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
                }
                (labelFor(cs.criterion_id));
                (cs.reason);
                // @ts-ignore
                [scoreClass, scoreClass, flaggedCriteria, flaggedCriteria,];
            }
        }
    }
    // @ts-ignore
    [];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({
    __typeProps: {},
});
export default {};
