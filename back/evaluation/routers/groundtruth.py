# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from typing import Literal
from fastapi import APIRouter, HTTPException, Query

from services import groundtruth as gt_service
from fastapi import Body
from shared.schemas.groundtruth import (
    GroundTruthCase,
    GroundTruthCaseCreate,
    GroundTruthRunResult,
    IncoherenceItem,
    OrderSensitivityEntry,
    ValidityReport,
)

router = APIRouter(prefix="/groundtruth", tags=["groundtruth"])


@router.post("/corpus", response_model=GroundTruthCase, status_code=201)
async def add_corpus_case(req: GroundTruthCaseCreate):
    """Add a case to the ground truth corpus."""
    if req.criterion not in gt_service.SUPPORTED_CRITERIA:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported criterion '{req.criterion}'. Supported: {gt_service.SUPPORTED_CRITERIA}",
        )
    try:
        return await gt_service.add_case(req)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/corpus", response_model=list[GroundTruthCase])
async def get_corpus(
    criterion: str | None = Query(None, description="Filter by criterion ID"),
):
    """List corpus cases, optionally filtered by criterion."""
    return await gt_service.list_cases(criterion)


@router.post("/run/{case_id}", response_model=GroundTruthRunResult)
async def run_groundtruth(
    case_id: str,
    judge_models: list[str] | None = Query(
        None, description="Override judge model list"
    ),
    question_order: Literal["original", "reversed", "permuted"] = Query(
        "original",
        description="Question presentation order: 'original', 'reversed', or 'permuted' (q2→q4→q1→q3)",
    ),
    run_label: str = Query(
        "main",
        description="Run label stored with the results; only 'main' is read by the analyses",
    ),
):
    """Submit a corpus case to configured judges in checklist mode. Stores results."""
    try:
        return await gt_service.run_checklist(
            case_id,
            judge_models=judge_models,
            question_order=question_order,
            run_label=run_label,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/results/{case_id}")
async def get_case_results(
    case_id: str,
    question_order: str | None = Query(None, description="Filter by question_order"),
    run_label: str = Query("main", description="Run label to return; 'all' for every run"),
) -> list[dict]:
    """Stored judge results for a case, optionally filtered by question_order and run label."""
    return await gt_service.get_case_results(case_id, question_order, run_label)


@router.get("/validity/best-judges", response_model=dict[str, str])
async def get_best_judges():
    """Best judge per criterion based on mean agreement against ground truth corpus.
    Returns {criterion_id: judge_model}. Only includes criteria with ≥3 evaluated cases."""
    return await gt_service.get_best_judges_per_criterion()


@router.get("/validity", response_model=ValidityReport)
async def get_validity():
    """Validity report: agreement rate per judge × criterion × sub-question."""
    return await gt_service.get_validity()


@router.get("/order-sensitivity", response_model=list[OrderSensitivityEntry])
async def get_order_sensitivity():
    """Flip rate and delta agreement per judge × criterion (original vs reversed question order)."""
    return await gt_service.get_order_sensitivity()


@router.get("/incoherence", response_model=list[IncoherenceItem])
async def get_incoherence_items():
    """All result rows where incoherence pattern B is detected (compliant answer + negative reason)."""
    return await gt_service.get_incoherence_items()


@router.patch("/results/{result_id}/validate")
async def validate_incoherence(
    result_id: str,
    validated: bool | None = Body(default=None, embed=True),
):
    """Set incoherence_validated on a result row. Pass null to reset."""
    try:
        await gt_service.set_incoherence_validation(result_id, validated)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"result_id": result_id, "incoherence_validated": validated}
