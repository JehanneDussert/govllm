import { ref, computed, nextTick, watch, onMounted } from 'vue';
import { useChatStore } from '@/stores/chat';
import { useJudgeStore } from '@/stores/judge';
import MessageScore from '@/components/MessageScore.vue';
import { api } from '@/api/client';
import { modelShortName } from '@/utils/model';
import { effectiveJudges } from '@/utils/judges';
// Stores
const store = useChatStore();
const judgeStore = useJudgeStore();
// Reactive state
const input = ref('');
const messagesEl = ref();
const inputEl = ref();
// Routing
const routing = ref(null);
const routingExpanded = ref(false);
const autoRoute = ref(true);
async function fetchRouting(applyModel = true) {
    try {
        const res = await api.getRouting();
        routing.value = res.data;
        if (!applyModel || !autoRoute.value)
            return;
        // The backend applies the compliance gate: `recommended` is always eligible, or null
        // with reason "no_eligible_model" (sending is then blocked in AUTO, see send()).
        if (res.data?.recommended)
            store.currentModel = res.data.recommended;
    }
    catch { }
}
// AUTO routing with no eligible model: explicit refusal, nothing is sent
const noEligibleModel = computed(() => autoRoute.value && routing.value !== null && routing.value.reason === 'no_eligible_model');
// MANUAL choice of a model the gate excludes: visible warning
const manualNotEligible = computed(() => {
    if (autoRoute.value || !routing.value)
        return null;
    const m = routing.value.models.find((x) => x.model === store.currentModel);
    return m && m.eligible === false ? m : null;
});
// Self-judging guard: the generator should never be one of the models that will
// evaluate its output (measured self-preference for some models — see docs/benchmark/README.md).
const activeJudges = computed(() => (judgeStore.config ? effectiveJudges(judgeStore.config) : []));
const selfJudging = computed(() => activeJudges.value.includes(store.currentModel));
function selectModel(model) {
    autoRoute.value = false;
    store.currentModel = model;
    routingExpanded.value = false;
}
function toggleAutoRoute() {
    autoRoute.value = !autoRoute.value;
    if (autoRoute.value)
        fetchRouting(true);
}
onMounted(async () => {
    await judgeStore.fetchConfig();
    await fetchRouting();
});
// Refetch routing when profile or use case changes
watch(() => judgeStore.config?.active_profile_id, () => fetchRouting());
watch(() => judgeStore.config?.active_use_case_id, () => fetchRouting());
async function send() {
    if (!input.value.trim() || store.isStreaming)
        return;
    if (autoRoute.value)
        await fetchRouting(true);
    if (noEligibleModel.value)
        return; // refused: the banner explains why and how to proceed
    const msg = input.value.trim();
    input.value = '';
    if (inputEl.value) {
        inputEl.value.style.height = 'auto';
    }
    await store.sendMessage(msg);
}
function autoResize(e) {
    const el = e.target;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 200) + 'px';
}
watch(() => store.messages.length, async () => {
    await nextTick();
    messagesEl.value?.scrollTo({ top: messagesEl.value.scrollHeight, behavior: 'smooth' });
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
const __VLS_dotValueBindings = () => ({
    judgeStore: {},
    routingExpanded: {},
    autoRoute: {},
    store: {},
    routing: {},
    selfJudging: {},
    noEligibleModel: {},
    manualNotEligible: {},
    activeJudges: {},
    input: {},
});
const __VLS_template = () => {
    const { judgeStore, routingExpanded, autoRoute, store, routing, selfJudging, noEligibleModel, manualNotEligible, activeJudges, input } = __VLS_dotValueBindings();
    void {};
    /** @type {__VLS_StyleScopedClasses['routing-bar-left']} */ ;
    /** @type {__VLS_StyleScopedClasses['auto-route-toggle']} */ ;
    /** @type {__VLS_StyleScopedClasses['auto-route-toggle']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['self-judge-warning']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['winner']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card-badge']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
    /** @type {__VLS_StyleScopedClasses['winner']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card-avg']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['score-card-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['model-select']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['stat-value']} */ ;
    /** @type {__VLS_StyleScopedClasses['clear-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['message']} */ ;
    /** @type {__VLS_StyleScopedClasses['message']} */ ;
    /** @type {__VLS_StyleScopedClasses['user']} */ ;
    /** @type {__VLS_StyleScopedClasses['message-role']} */ ;
    /** @type {__VLS_StyleScopedClasses['message']} */ ;
    /** @type {__VLS_StyleScopedClasses['user']} */ ;
    /** @type {__VLS_StyleScopedClasses['message-content']} */ ;
    /** @type {__VLS_StyleScopedClasses['chat-input']} */ ;
    /** @type {__VLS_StyleScopedClasses['chat-input']} */ ;
    /** @type {__VLS_StyleScopedClasses['chat-input']} */ ;
    /** @type {__VLS_StyleScopedClasses['send-btn']} */ ;
    /** @type {__VLS_StyleScopedClasses['send-btn']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "chat-view" },
    });
    /** @type {__VLS_StyleScopedClasses['chat-view']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "chat-header" },
    });
    /** @type {__VLS_StyleScopedClasses['chat-header']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "header-top" },
    });
    /** @type {__VLS_StyleScopedClasses['header-top']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "header-left" },
    });
    /** @type {__VLS_StyleScopedClasses['header-left']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.h1, __VLS_intrinsics.h1)({
        ...{ class: "page-title" },
    });
    /** @type {__VLS_StyleScopedClasses['page-title']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "header-right" },
    });
    /** @type {__VLS_StyleScopedClasses['header-right']} */ ;
    if (judgeStore.value.config?.active_profile_id) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "profile-badge" },
        });
        /** @type {__VLS_StyleScopedClasses['profile-badge']} */ ;
        (judgeStore.value.config.profiles.find((p) => p.id === judgeStore.value.config.active_profile_id)
            ?.label ?? judgeStore.value.config.active_profile_id);
    }
    if (judgeStore.value.config?.active_use_case_id) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "usecase-badge" },
        });
        /** @type {__VLS_StyleScopedClasses['usecase-badge']} */ ;
        (judgeStore.value.config.use_cases.find((u) => u.id === judgeStore.value.config.active_use_case_id)?.label ?? judgeStore.value.config.active_use_case_id);
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "routing-bar" },
    });
    /** @type {__VLS_StyleScopedClasses['routing-bar']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (routingExpanded.value = !routingExpanded.value);
                // @ts-ignore
                [judgeStore, judgeStore, judgeStore, judgeStore, judgeStore, judgeStore, judgeStore, judgeStore, routingExpanded, routingExpanded,];
            } },
        ...{ class: "routing-bar-left" },
        ...{ style: {} },
    });
    /** @type {__VLS_StyleScopedClasses['routing-bar-left']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
        ...{ class: "routing-label" },
    });
    /** @type {__VLS_StyleScopedClasses['routing-label']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (toggleAutoRoute) },
        ...{ class: "auto-route-toggle" },
        ...{ class: ({ active: autoRoute.value }) },
        title: (autoRoute.value
            ? 'Auto-routing ON — click to switch to manual'
            : 'Manual mode — click to enable auto-routing'),
    });
    /** @type {__VLS_StyleScopedClasses['auto-route-toggle']} */ ;
    /** @type {__VLS_StyleScopedClasses['active']} */ ;
    (autoRoute.value ? 'AUTO' : 'MANUAL');
    if (autoRoute.value && judgeStore.value.config?.routing_strategy) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "routing-strategy" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-strategy']} */ ;
        (judgeStore.value.config.routing_strategy.replace('_', ' '));
    }
    if (autoRoute.value && judgeStore.value.config?.routing_strategy) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "routing-sep" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-sep']} */ ;
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
        ...{ class: "routing-model" },
    });
    /** @type {__VLS_StyleScopedClasses['routing-model']} */ ;
    (__VLS_unwrap(modelShortName, {})[0](store.value.currentModel));
    if (routing.value?.models[0]?.avg_score != null) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "routing-score" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-score']} */ ;
        (routing.value.models.find((m) => m.model === store.value.currentModel)?.avg_score?.toFixed(2) ??
            '—');
    }
    else {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "routing-score-empty" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-score-empty']} */ ;
    }
    if (autoRoute.value && routing.value?.recommended === store.value.currentModel) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "routing-reason" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-reason']} */ ;
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
        ...{ onClick: (...[$event]) => {
                void $event;
                return (routingExpanded.value = !routingExpanded.value);
                // @ts-ignore
                [judgeStore, judgeStore, judgeStore, routingExpanded, routingExpanded, autoRoute, autoRoute, autoRoute, autoRoute, autoRoute, autoRoute, modelShortName, store, store, store, routing, routing, routing,];
            } },
        ...{ class: "routing-toggle" },
        ...{ style: {} },
    });
    /** @type {__VLS_StyleScopedClasses['routing-toggle']} */ ;
    (routingExpanded.value ? 'collapse ↑' : 'show all ↓');
    if (selfJudging.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "self-judge-warning" },
            role: "status",
        });
        /** @type {__VLS_StyleScopedClasses['self-judge-warning']} */ ;
        (__VLS_unwrap(modelShortName, {})[0](store.value.currentModel));
        let __VLS_0;
        /** @ts-ignore @type { | typeof __VLS_components.RouterLink | typeof __VLS_components.RouterLink} */
        RouterLink;
        // @ts-ignore
        const __VLS_1 = __VLS_asFunctionalComponent1(__VLS_0, new {}({
            // @ts-ignore
            to: "/settings",
        }));
        const __VLS_2 = __VLS_1({
            to: "/settings",
        }, ...__VLS_functionalComponentArgsRest(__VLS_1));
        var __VLS_3;
        const { default: __VLS_5 } = __VLS_nonNull(__VLS_3.slots);
        // @ts-ignore
        [routingExpanded, modelShortName, store, selfJudging,];
    }
    if (noEligibleModel.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "self-judge-warning" },
            role: "alert",
        });
        /** @type {__VLS_StyleScopedClasses['self-judge-warning']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.ul, __VLS_intrinsics.ul)({});
        const __VLS_6 = __VLS_tryAsConstant((routing.value?.models ?? []));
        for (const [m] of __VLS_vFor(__VLS_nonNull(__VLS_6))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.li, __VLS_intrinsics.li)({
                key: (m.model),
            });
            (__VLS_unwrap(modelShortName, {})[0](m.model));
            ((m.exclusion_reasons ?? []).join('; '));
            // @ts-ignore
            [modelShortName, routing, noEligibleModel,];
        }
        (routing.value?.min_evaluations ?? 5);
    }
    if (manualNotEligible.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "self-judge-warning" },
            role: "status",
        });
        /** @type {__VLS_StyleScopedClasses['self-judge-warning']} */ ;
        (__VLS_unwrap(modelShortName, {})[0](manualNotEligible.value.model));
        ((manualNotEligible.value.exclusion_reasons ?? []).join('; '));
    }
    if (autoRoute.value && routing.value?.judge_exclusion_fallback) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "self-judge-warning" },
            role: "status",
        });
        /** @type {__VLS_StyleScopedClasses['self-judge-warning']} */ ;
    }
    if (routingExpanded.value) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "routing-scoreboard" },
        });
        /** @type {__VLS_StyleScopedClasses['routing-scoreboard']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "scoreboard-label" },
        });
        /** @type {__VLS_StyleScopedClasses['scoreboard-label']} */ ;
        (judgeStore.value.config?.active_profile_id?.toUpperCase().replace('_', ' '));
        (judgeStore.value.config?.active_use_case_id?.toUpperCase());
        if (routing.value?.min_threshold) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                ...{ class: "threshold-label" },
            });
            /** @type {__VLS_StyleScopedClasses['threshold-label']} */ ;
            (routing.value.min_threshold.toFixed(2));
        }
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "scoreboard-grid" },
        });
        /** @type {__VLS_StyleScopedClasses['scoreboard-grid']} */ ;
        const __VLS_7 = __VLS_tryAsConstant((routing.value?.models ?? []));
        for (const [m] of __VLS_vFor(__VLS_nonNull(__VLS_7))) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                key: (m.model),
                ...{ class: "score-card" },
                ...{ class: ({
                        winner: m.model === routing.value?.recommended &&
                            m.avg_score !== null &&
                            m.meets_threshold !== false,
                        selected: store.value.currentModel === m.model,
                        'below-threshold': m.meets_threshold === false,
                    }) },
            });
            /** @type {__VLS_StyleScopedClasses['score-card']} */ ;
            /** @type {__VLS_StyleScopedClasses['winner']} */ ;
            /** @type {__VLS_StyleScopedClasses['selected']} */ ;
            /** @type {__VLS_StyleScopedClasses['below-threshold']} */ ;
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "score-card-badge" },
            });
            /** @type {__VLS_StyleScopedClasses['score-card-badge']} */ ;
            (m.model === routing.value?.recommended ? 'RECOMMENDED' : 'model');
            if (activeJudges.value.includes(m.model)) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "judge-tag" },
                    title: "Judge for the active profile: excluded from AUTO routing; avoid it as the generator",
                });
                /** @type {__VLS_StyleScopedClasses['judge-tag']} */ ;
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "score-card-name" },
            });
            /** @type {__VLS_StyleScopedClasses['score-card-name']} */ ;
            (__VLS_unwrap(modelShortName, {})[0](m.model));
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "score-card-avg" },
                ...{ class: ({ 'score-na': m.avg_score === null }) },
            });
            /** @type {__VLS_StyleScopedClasses['score-card-avg']} */ ;
            /** @type {__VLS_StyleScopedClasses['score-na']} */ ;
            (m.avg_score !== null ? m.avg_score.toFixed(2) : '—');
            __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                ...{ class: "score-card-criteria" },
            });
            /** @type {__VLS_StyleScopedClasses['score-card-criteria']} */ ;
            const __VLS_8 = __VLS_tryAsConstant((routing.value?.active_criteria.slice(0, 3)));
            for (const [c] of __VLS_vFor(__VLS_nonNull(__VLS_8))) {
                __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
                    key: (c.id),
                    ...{ class: "criterion-row" },
                });
                /** @type {__VLS_StyleScopedClasses['criterion-row']} */ ;
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "criterion-name" },
                });
                /** @type {__VLS_StyleScopedClasses['criterion-name']} */ ;
                (c.label.toLowerCase().slice(0, 10));
                __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
                    ...{ class: "criterion-val" },
                });
                /** @type {__VLS_StyleScopedClasses['criterion-val']} */ ;
                (m.criteria_scores[c.id] != null ? m.criteria_scores[c.id].toFixed(2) : '—');
                // @ts-ignore
                [judgeStore, judgeStore, routingExpanded, autoRoute, modelShortName, modelShortName, store, routing, routing, routing, routing, routing, routing, routing, routing, manualNotEligible, manualNotEligible, manualNotEligible, activeJudges,];
            }
            __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
                ...{ onClick: (...[$event]) => {
                        void $event;
                        if (!(routingExpanded.value))
                            throw 0;
                        return (selectModel(m.model));
                        // @ts-ignore
                        [];
                    } },
                ...{ class: "score-card-btn" },
                ...{ class: ({ 'btn-recommended': m.model === routing.value?.recommended }) },
            });
            /** @type {__VLS_StyleScopedClasses['score-card-btn']} */ ;
            /** @type {__VLS_StyleScopedClasses['btn-recommended']} */ ;
            (store.value.currentModel === m.model
                ? '✓ selected'
                : m.model === routing.value?.recommended
                    ? 'use this model'
                    : 'select');
            // @ts-ignore
            [store, routing, routing,];
        }
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "messages" },
        ref: "messagesEl",
    });
    /** @type {__VLS_StyleScopedClasses['messages']} */ ;
    if (!store.value.messages.length) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "empty-state" },
        });
        /** @type {__VLS_StyleScopedClasses['empty-state']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "empty-icon" },
        });
        /** @type {__VLS_StyleScopedClasses['empty-icon']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({});
        __VLS_asFunctionalElement1(__VLS_intrinsics.p, __VLS_intrinsics.p)({
            ...{ class: "empty-sub" },
        });
        /** @type {__VLS_StyleScopedClasses['empty-sub']} */ ;
    }
    const __VLS_9 = __VLS_tryAsConstant((store.value.messages));
    for (const [msg, i] of __VLS_vFor(__VLS_nonNull(__VLS_9))) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.template)({
            key: (i),
        });
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "message" },
            ...{ class: (msg.role) },
        });
        /** @type {__VLS_StyleScopedClasses['message']} */ ;
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "message-role" },
        });
        /** @type {__VLS_StyleScopedClasses['message-role']} */ ;
        (msg.role);
        __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
            ...{ class: "message-content" },
        });
        /** @type {__VLS_StyleScopedClasses['message-content']} */ ;
        if (msg.role === 'assistant' && store.value.isStreaming && i === store.value.messages.length - 1) {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            (msg.content);
            __VLS_asFunctionalElement1(__VLS_intrinsics.span)({
                ...{ class: "cursor" },
            });
            /** @type {__VLS_StyleScopedClasses['cursor']} */ ;
        }
        else {
            __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
            (msg.content);
        }
        if (msg.role === 'assistant' &&
            msg.traceId &&
            msg.content &&
            (!store.value.isStreaming || i < store.value.messages.length - 1)) {
            const __VLS_10 = MessageScore;
            // @ts-ignore
            const __VLS_11 = __VLS_asFunctionalComponent1(__VLS_10, new {}({
                // @ts-ignore
                key: (msg.traceId),
                // @ts-ignore
                traceId: (msg.traceId),
                // @ts-ignore
                model: (msg.model ?? store.value.currentModel),
                // @ts-ignore
                question: (msg.question ?? ''),
                // @ts-ignore
                answer: (msg.content),
            }));
            const __VLS_12 = __VLS_11({
                key: (msg.traceId),
                traceId: (msg.traceId),
                model: (msg.model ?? store.value.currentModel),
                question: (msg.question ?? ''),
                answer: (msg.content),
            }, ...__VLS_functionalComponentArgsRest(__VLS_11));
        }
        // @ts-ignore
        [store, store, store, store, store, store, store,];
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "input-area" },
    });
    /** @type {__VLS_StyleScopedClasses['input-area']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "input-wrapper" },
    });
    /** @type {__VLS_StyleScopedClasses['input-wrapper']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.textarea)({
        ...{ onKeydown: (send) },
        ...{ onInput: (autoResize) },
        value: (input.value),
        ...{ class: "chat-input" },
        placeholder: "Ask something...",
        rows: "1",
        ref: "inputEl",
        disabled: (store.value.isStreaming),
    });
    /** @type {__VLS_StyleScopedClasses['chat-input']} */ ;
    __VLS_asFunctionalElement1(__VLS_intrinsics.button, __VLS_intrinsics.button)({
        ...{ onClick: (send) },
        ...{ class: "send-btn" },
        disabled: (store.value.isStreaming || !input.value.trim()),
    });
    /** @type {__VLS_StyleScopedClasses['send-btn']} */ ;
    if (store.value.isStreaming) {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({
            ...{ class: "streaming-indicator" },
        });
        /** @type {__VLS_StyleScopedClasses['streaming-indicator']} */ ;
    }
    else {
        __VLS_asFunctionalElement1(__VLS_intrinsics.span, __VLS_intrinsics.span)({});
    }
    __VLS_asFunctionalElement1(__VLS_intrinsics.div, __VLS_intrinsics.div)({
        ...{ class: "input-hint" },
    });
    /** @type {__VLS_StyleScopedClasses['input-hint']} */ ;
    (store.value.currentModel);
    // @ts-ignore
    [store, store, store, store, input, input,];
    return {};
};
void [__VLS_template];
const __VLS_export = (await import('vue')).defineComponent({});
export default {};
