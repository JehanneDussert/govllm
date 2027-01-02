# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Prometheus client and GET /metrics, with Prometheus simulated by httpx.MockTransport."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app
from services import prometheus_client
from shared.config import get_observability_settings

# One fragment of each query sent for a model, and the value Prometheus returns for it.
TRAFFIC = {
    "sum(litellm_total_tokens_metric_total": "250.04",
    "sum(litellm_proxy_total_requests_metric_total": "200",
    "sum(litellm_deployment_failure_responses_total": "3",
    "histogram_quantile(0.50": "0.25",
    "histogram_quantile(0.95": "1.5",
    "histogram_quantile(0.99": "2.00004",
}


def vector(value: str) -> httpx.Response:
    """A Prometheus instant-query response with one sample."""
    result = [{"metric": {}, "value": [1767000000.0, value]}]
    return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": result}})


def empty(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": []}})


def traffic(request: httpx.Request) -> httpx.Response:
    promql = request.url.params["query"]
    return vector(next(value for start, value in TRAFFIC.items() if promql.startswith(start)))


@pytest.fixture
def prometheus(monkeypatch):
    """Answer the service's requests with a handler; returns the list of requests received."""
    real_client = httpx.AsyncClient

    def install(handler) -> list[httpx.Request]:
        requests = []

        def record(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(
            prometheus_client.httpx,
            "AsyncClient",
            lambda **kwargs: real_client(transport=httpx.MockTransport(record), **kwargs),
        )
        return requests

    return install


@pytest.fixture
def client():
    """The service's HTTP API, configured with two models."""
    settings = get_observability_settings().model_copy(update={"benchmark_models": ["model-a", "model-b"]})
    app.dependency_overrides[get_observability_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_query_returns_the_samples(prometheus):
    requests = prometheus(lambda request: vector("42"))

    samples = asyncio.run(prometheus_client.query("up"))

    assert samples == [{"metric": {}, "value": [1767000000.0, "42"]}]
    assert requests[0].url.path == "/api/v1/query"
    assert requests[0].url.params["query"] == "up"


def test_query_raises_on_a_prometheus_error(prometheus):
    prometheus(lambda request: httpx.Response(503))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(prometheus_client.query("up"))


@pytest.mark.parametrize(
    "samples",
    [[], [{}], [{"value": []}], [{"value": [0, "not a number"]}]],
    ids=["no sample", "no value", "empty value", "not a number"],
)
def test_scalar_falls_back_to_the_default(samples):
    assert prometheus_client._scalar(samples) == 0.0
    assert prometheus_client._scalar(samples, default=1.5) == 1.5


def test_model_metrics_are_converted_and_rounded(prometheus):
    requests = prometheus(traffic)

    metrics = asyncio.run(prometheus_client.get_model_metrics("model-a", window="6h"))

    assert metrics == {
        "model": "model-a",
        "request_count": 200,
        "error_rate": 0.015,
        "latency": {"p50_ms": 250.0, "p95_ms": 1500.0, "p99_ms": 2000.0},
        "avg_tokens_per_request": 250.0,
    }
    queries = [request.url.params["query"] for request in requests]
    assert len(queries) == 6
    assert all('requested_model="model-a"' in query for query in queries)
    assert all("[6h]" in query for query in queries if query.startswith("histogram_quantile"))


def test_model_without_data_has_zero_metrics(prometheus):
    prometheus(empty)

    assert asyncio.run(prometheus_client.get_model_metrics("model-a")) == {
        "model": "model-a",
        "request_count": 0,
        "error_rate": 0.0,
        "latency": {"p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0},
        "avg_tokens_per_request": 0.0,
    }


def test_endpoint_returns_every_configured_model(prometheus, client):
    requests = prometheus(traffic)

    response = client.get("/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["window"] == "1h"
    assert [model["model"] for model in body["models"]] == ["model-a", "model-b"]
    assert body["models"][0] == {
        "model": "model-a",
        "request_count": 200,
        "error_rate": 0.015,
        "latency": {"p50_ms": 250.0, "p95_ms": 1500.0, "p99_ms": 2000.0},
        "avg_tokens_per_request": 250.0,
    }
    assert any("[1h]" in request.url.params["query"] for request in requests)


def test_endpoint_passes_the_window_to_prometheus(prometheus, client):
    requests = prometheus(empty)

    assert client.get("/metrics", params={"window": "30m"}).json()["window"] == "30m"
    assert any("[30m]" in request.url.params["query"] for request in requests)


@pytest.mark.parametrize("window", ["1w", "h", "1h]) or vector(1"])
def test_endpoint_refuses_an_invalid_window(prometheus, client, window):
    requests = prometheus(empty)

    assert client.get("/metrics", params={"window": window}).status_code == 422
    assert requests == []


def test_endpoint_reports_zeros_for_a_model_whose_queries_fail(prometheus, client):
    """Current behaviour: a Prometheus error on one model looks like a model without traffic."""
    prometheus(lambda r: httpx.Response(500) if "model-a" in r.url.params["query"] else traffic(r))

    response = client.get("/metrics")

    assert response.status_code == 200
    failed, working = response.json()["models"]
    assert failed["model"] == "model-a"
    assert failed["request_count"] == 0
    assert failed["latency"] == {"p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0}
    assert working["request_count"] == 200


def test_endpoint_returns_no_model_when_none_is_configured(prometheus):
    requests = prometheus(empty)
    settings = get_observability_settings().model_copy(update={"benchmark_models": []})
    app.dependency_overrides[get_observability_settings] = lambda: settings
    try:
        assert TestClient(app).get("/metrics").json() == {"models": [], "window": "1h"}
    finally:
        app.dependency_overrides.clear()
    assert requests == []
